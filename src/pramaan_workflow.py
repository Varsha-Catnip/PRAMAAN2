"""
PRAMAAN LangGraph workflow.

   ingest -> fetch_invoices -> validate -> analyse -> review (PAUSE) -> apply -> post -> (back to review | finish)

 ingest          reads the raw bank file, extracts the rows, stores them in the database
 fetch_invoices  makes sure the ERP can be reached (retried on temporary errors)
 validate        runs the seven checks in batches, stores every result and registers the UTRs
 analyse         CrewAI agents explain every UNMATCHED row in plain words (plain rules if the AI is unavailable)
 review          PAUSES. The run waits for Finance. Nothing is posted yet. The process may end; the checkpoint is in
                 the database, so a new process (the web app) can resume it
 apply           stores Finance's decisions (approve / reject)
 post            posts ONLY approved rows to the ERP (through the injected `poster`), once each
 finish          closes the run

Everything that talks to the outside (Odoo, Bedrock, CrewAI, the ERP poster) is passed in as `Deps`, so the same
workflow runs with the real services and with test doubles. Phase 5 supplies the real ERP poster.
"""
import json
import os
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, interrupt
from sqlalchemy import select, update

from odoo_client import OdooError
from pramaan_db import (DbUtrRegister, Run, Txn, UtrRegisterRow, apply_decisions, get_sessionmaker, result_to_values,
                        run_counts)
from pramaan_engine import ValidationEngine
from pramaan_ingest import read_statement
from pramaan_llm import ROOT

BATCH = 5000


class TransientError(Exception):
    """A temporary problem (network, Odoo restarting). The step is retried."""


class DryRunPoster:
    """Placeholder ERP poster that touches nothing (used when no ERP is connected)."""
    is_dry = True

    def __init__(self):
        self.posted = []

    def __call__(self, items):
        self.posted.extend(i["id"] for i in items)
        return {i["id"]: f"DRYRUN-{i['id']}" for i in items}


@dataclass
class Deps:
    book_factory: Callable[[], Any]                 # () -> invoice book (OdooBook / DictBook)
    session_factory: Any = None                     # SQLAlchemy sessionmaker
    ai_reader: Optional[Callable] = None            # narration -> [invoice numbers]   (LangChain + Bedrock)
    header_hook: Optional[Callable] = None          # unknown column headings -> mapping (LangChain + Bedrock)
    explainer: Any = None                           # .explain_many(items) -> {id: {explanation, advice, by}}
    poster: Callable = field(default_factory=DryRunPoster)  # approved rows -> {id: reference}
    max_explain_per_run: int = 5000
    odoo: Any = None                                # the Odoo client (used by the web app to show invoice PDFs)


class State(TypedDict, total=False):
    file_path: str
    run_id: int
    summary: dict
    decisions: dict
    posted_now: int


def post_approved_rows(sf, poster, run_id):
    """Posts APPROVED rows that are not yet posted. The ONLY place that writes to the ERP, and only for approved rows.
    Dry poster: nothing is sent, the rows stay 'approved, not posted'. A row that fails keeps its error text and is retried next time."""
    with sf() as s:
        rows = s.execute(select(Txn).where(Txn.run_id == run_id, Txn.decision == "APPROVED", Txn.posted == False)  # noqa: E712
                         .order_by(Txn.id)).scalars().all()
        items = [dict(id=t.id, row_no=t.row_no, txn_date=t.txn_date, utr=t.utr, credit=t.credit, invoice=t.invoice,
                      description=t.description, cls=t.cls) for t in rows]
    if not items:
        return dict(posted=0, errors=0, dry=getattr(poster, "is_dry", False))
    refs = poster(items)
    errs = dict(getattr(poster, "errors", {}) or {})
    dry = bool(getattr(poster, "is_dry", False))
    posted = 0
    with sf() as s:
        for i in items:
            if i["id"] in refs:
                if dry:
                    s.execute(update(Txn).where(Txn.id == i["id"]).values(post_ref="DRY RUN: not sent to the ERP"))
                else:
                    s.execute(update(Txn).where(Txn.id == i["id"]).values(posted=True, post_ref=str(refs[i["id"]])))
                    posted += 1
            elif i["id"] in errs:
                s.execute(update(Txn).where(Txn.id == i["id"]).values(post_ref="ERROR: " + errs[i["id"]]))
        s.commit()
    return dict(posted=posted, errors=len(errs), dry=dry)


def build_graph(deps: Deps, checkpointer):
    sf = deps.session_factory or get_sessionmaker()
    state_book = {}

    # ---------------------------------------------------------------- nodes
    def ingest(state: State, config: RunnableConfig):
        tid = config["configurable"]["thread_id"]
        with sf() as s:
            run = s.execute(select(Run).where(Run.thread_id == tid)).scalar_one_or_none()
            if run:  # node was re-run (retry or resume): do not insert twice
                return {"run_id": run.id}
        rows, report = read_statement(state["file_path"], mapper_hook=deps.header_hook)
        with sf() as s:
            run = Run(thread_id=tid, file_name=os.path.basename(state["file_path"]), rows_total=len(rows),
                      note=f"header line {report['header_row']}; columns {json.dumps(report['columns'])}")
            s.add(run)
            s.flush()
            s.add_all([Txn(run_id=run.id, row_no=r["row_no"], txn_date=r["txn_date"], utr=r["utr"],
                           description=r["description"], credit=r["credit"], debit=r["debit"], currency=r["currency"],
                           balance=r["balance"]) for r in rows])
            s.commit()
            rid = run.id
        from pramaan_audit import log as audit_log
        audit_log(sf, "system", "system", "Run", "run.start", f"{os.path.basename(state['file_path'])}: run {rid}, {len(rows)} row(s) read")
        return {"run_id": rid}

    def fetch_invoices(state: State):
        try:
            state_book["book"] = deps.book_factory()
        except TransientError:
            raise
        except Exception as e:
            if "Cannot reach Odoo" in str(e) or "HTTP 5" in str(e):
                raise TransientError(str(e)) from e
            raise
        return {}

    def validate(state: State):
        rid = state["run_id"]
        book = state_book.get("book") or deps.book_factory()
        engine = ValidationEngine(book, utr_register=DbUtrRegister(sf), ai_assist=deps.ai_reader)
        last_id = 0
        while True:
            with sf() as s:
                batch = s.execute(select(Txn).where(Txn.run_id == rid, Txn.cls == "NEW", Txn.id > last_id)
                                  .order_by(Txn.id).limit(BATCH)).scalars().all()
                if not batch:
                    break
                rows = [dict(row_no=t.row_no, txn_date=t.txn_date, utr=t.utr, description=t.description, credit=t.credit,
                             debit=t.debit, currency=t.currency) for t in batch]
                try:
                    results = list(engine.process(rows, batch_size=len(rows)))
                except OdooError as e:
                    if "Cannot reach Odoo" in str(e) or "HTTP 5" in str(e):
                        raise TransientError(str(e)) from e
                    raise
                s.execute(update(Txn), [dict(id=t.id, **result_to_values(r)) for t, r in zip(batch, results)])
                for u in engine.new_utrs:
                    s.add(UtrRegisterRow(utr=u, run_id=rid, status="PROPOSED"))
                engine.new_utrs.clear()
                s.commit()
                last_id = batch[-1].id
        with sf() as s:
            run = s.get(Run, rid)
            run.ai_reads = getattr(deps.ai_reader, "calls", 0)
            run.ai_errors = getattr(deps.ai_reader, "errors", 0)
            s.commit()
            return {"summary": run_counts(s, rid)}

    def analyse(state: State):
        rid = state["run_id"]
        if deps.explainer is None:
            return {}
        with sf() as s:
            rows = s.execute(select(Txn).where(Txn.run_id == rid, Txn.cls == "UNMATCHED", Txn.explanation == "")
                             .order_by(Txn.id).limit(deps.max_explain_per_run)).scalars().all()
            items = [dict(id=t.id, row_no=t.row_no, txn_date=str(t.txn_date), utr=t.utr, credit=t.credit,
                          description=t.description, reason=t.reason, action=t.action, invoice=t.invoice,
                          balance_before=t.balance_before, checks=json.loads(t.checks_json)) for t in rows]
        if not items:
            return {}
        out = deps.explainer.explain_many(items)
        with sf() as s:
            for i in items:
                o = out[i["id"]]
                s.execute(update(Txn).where(Txn.id == i["id"]).values(explanation=o["explanation"], advice=o["advice"],
                                                                      explained_by=o["by"]))
            s.commit()
        return {}

    def review(state: State):
        rid = state["run_id"]
        with sf() as s:
            counts = run_counts(s, rid)
            if counts["pending"] == 0:  # nothing for Finance to decide
                return {"decisions": {"final": True}, "summary": counts}
            run = s.get(Run, rid)
            run.status = "WAITING_APPROVAL"
            s.commit()
        decisions = interrupt({"run_id": rid, "waiting_for": "Finance approval", "pending": counts["pending"],
                               "summary": counts})  # <- the workflow stops here until it is resumed
        return {"decisions": decisions, "summary": counts}

    def apply(state: State):
        d = state.get("decisions") or {}
        with sf() as s:
            apply_decisions(s, state["run_id"], d, user=d.get("user", "finance"))
        return {}

    def post(state: State):
        return {"posted_now": post_approved_rows(sf, deps.poster, state["run_id"])["posted"]}

    def route(state: State):
        with sf() as s:
            pending = run_counts(s, state["run_id"])["pending"]
        final = (state.get("decisions") or {}).get("final", False)
        return "review" if pending > 0 and not final else "finish"

    def finish(state: State):
        with sf() as s:
            run = s.get(Run, state["run_id"])
            run.status = "DONE"
            run.finished_at = datetime.now()
            s.commit()
            summary = run_counts(s, state["run_id"])
        from pramaan_audit import log as audit_log
        audit_log(sf, "system", "system", "Run", "run.done", f"run {state['run_id']}: approved {summary.get('approved', 0)}, rejected {summary.get('rejected', 0)}, unmatched {summary.get('unmatched', 0)}")
        return {"summary": summary}

    # ---------------------------------------------------------------- graph
    retry = RetryPolicy(max_attempts=3, initial_interval=1.0, backoff_factor=2.0, retry_on=TransientError)
    g = StateGraph(State)
    g.add_node("ingest", ingest)
    g.add_node("fetch_invoices", fetch_invoices, retry_policy=retry)
    g.add_node("validate", validate, retry_policy=retry)
    g.add_node("analyse", analyse)
    g.add_node("review", review)
    g.add_node("apply", apply)
    g.add_node("post", post)
    g.add_node("finish", finish)
    g.add_edge(START, "ingest")
    g.add_edge("ingest", "fetch_invoices")
    g.add_edge("fetch_invoices", "validate")
    g.add_edge("validate", "analyse")
    g.add_edge("analyse", "review")
    g.add_edge("review", "apply")
    g.add_edge("apply", "post")
    g.add_conditional_edges("post", route, {"review": "review", "finish": "finish"})
    g.add_edge("finish", END)
    return g.compile(checkpointer=checkpointer)


# ---------------------------------------------------------------- how the outside world starts and resumes a run
def checkpointer(path=None):
    """Workflow pause points. Stored in the same PostgreSQL database as everything else; a file path is used only by tests."""
    url = os.getenv("PRAMAAN_DB_URL", "")
    if not path and url.startswith("postgresql"):
        import psycopg
        from psycopg.rows import dict_row
        from langgraph.checkpoint.postgres import PostgresSaver
        conn = psycopg.connect(url.replace("+psycopg", "", 1), autocommit=True, prepare_threshold=0, row_factory=dict_row)
        saver = PostgresSaver(conn)
        saver.setup()
        return saver
    if not path and not os.getenv("PRAMAAN_CHECKPOINT_DB"):
        raise RuntimeError("Set PRAMAAN_DB_URL to your PostgreSQL database in .env")
    path = path or os.getenv("PRAMAAN_CHECKPOINT_DB") or os.path.join(ROOT, "data", "checkpoints.db")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    return SqliteSaver(sqlite3.connect(path, check_same_thread=False))


def _outcome(result):
    intr = result.get("__interrupt__")
    if intr:
        return {"status": "WAITING_APPROVAL", "waiting": intr[0].value, "run_id": result.get("run_id")}
    return {"status": "DONE", "summary": result.get("summary"), "run_id": result.get("run_id")}


def start_run(graph, file_path, thread_id=None):
    thread_id = thread_id or f"run-{uuid.uuid4().hex[:12]}"
    res = graph.invoke({"file_path": file_path}, {"configurable": {"thread_id": thread_id}})
    return {"thread_id": thread_id, **_outcome(res)}


def resume_run(graph, thread_id, decisions):
    """decisions: {"approve": [ids], "reject": [ids], "approve_all": bool, "final": bool, "user": "name"}"""
    cfg = {"configurable": {"thread_id": thread_id}}
    st = graph.get_state(cfg)
    if not st.next:  # unknown thread id, or the run already finished
        raise ValueError(f"No paused run with thread id '{thread_id}'. "
                         "(the thread id looks like run-1a2b3c4d5e6f); a finished run cannot be resumed.")
    res = graph.invoke(Command(resume=decisions), cfg)
    return {"thread_id": thread_id, **_outcome(res)}


def build_real_deps(use_ai=True, use_agents=True, post_mode="dry"):
    """The real services: Odoo, Bedrock (LangChain), CrewAI. post_mode "dry" only checks, "live" creates the payments in Odoo."""
    from odoo_client import Odoo
    from pramaan_agents import AgentExplainer, RulesExplainer
    from pramaan_ai import RefReader, map_headers_with_ai
    from pramaan_engine import OdooBook
    from pramaan_poster import OdooPoster
    odoo = Odoo()
    odoo.use_company()
    return Deps(book_factory=lambda: OdooBook(odoo), session_factory=get_sessionmaker(), odoo=odoo,
                ai_reader=RefReader() if use_ai else None, header_hook=map_headers_with_ai if use_ai else None,
                explainer=AgentExplainer() if use_agents else RulesExplainer(),
                poster=OdooPoster(odoo, execute=(post_mode == "live"), journal_code=os.getenv("ODOO_BANK_JOURNAL") or None))
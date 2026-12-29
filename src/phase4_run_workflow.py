"""
PRAMAAN Phase 4: run the workflow for real (Odoo + Bedrock + CrewAI). The ERP posting is still a DRY RUN until Phase 5.

    python src/phase4_run_workflow.py start                       newest file in data/inbox
    python src/phase4_run_workflow.py start data/inbox/BankA_Statement_Jul-Dec_2026.xlsx
    python src/phase4_run_workflow.py start --no-ai --no-agents   plain rules only (no Bedrock calls)
    python src/phase4_run_workflow.py runs                        list runs
    python src/phase4_run_workflow.py show 1                      rows of run 1 (add --unmatched or --pending)
    python src/phase4_run_workflow.py resume run-abc123 --approve-all --final
    python src/phase4_run_workflow.py resume run-abc123 --approve 3,5 --reject 7

The run PAUSES after validation and waits for Finance. `start` prints the thread id to use with `resume`.
"""
import argparse
import glob
import os
import sys

from sqlalchemy import select

from odoo_client import OdooError
from pramaan_db import Run, Txn, get_sessionmaker, run_counts
from pramaan_llm import ROOT
from pramaan_workflow import build_graph, build_real_deps, checkpointer, resume_run, start_run


def ids(text):
    return [int(x) for x in text.split(",") if x.strip()] if text else []


def cmd_start(a):
    path = a.file
    if not path:
        files = [f for f in glob.glob(os.path.join(ROOT, "data", "inbox", "*")) if f.lower().endswith((".csv", ".xlsx"))]
        if not files:
            sys.exit("No file given and data/inbox is empty.")
        path = max(files, key=os.path.getmtime)
    print(f"Statement: {path}")
    deps = build_real_deps(use_ai=not a.no_ai, use_agents=not a.no_agents)
    out = start_run(build_graph(deps, checkpointer()), path)
    print(f"\nThread id : {out['thread_id']}   Run id: {out['run_id']}")
    print(f"Status    : {out['status']}")
    if out["status"] == "WAITING_APPROVAL":
        w = out["waiting"]
        print(f"Waiting   : {w['pending']} payments need Finance approval. Nothing has been posted.")
        print("Counts    :", w["summary"])
        print(f"Next      : python src/phase4_run_workflow.py show {out['run_id']}")
        print(f"            python src/phase4_run_workflow.py resume {out['thread_id']} --approve-all --final")
    else:
        print("Counts    :", out["summary"])
    ai = getattr(deps.ai_reader, "calls", None)
    if ai is not None:
        print(f"AI reader : {ai} narration(s) sent to Bedrock, {deps.ai_reader.errors} error(s)")
        if deps.ai_reader.errors:
            print("            last error:", deps.ai_reader.last_error)


def cmd_resume(a):
    deps = build_real_deps(use_ai=False, use_agents=False)
    d = {"approve_all": a.approve_all, "approve": ids(a.approve), "reject": ids(a.reject), "final": a.final, "user": a.user}
    out = resume_run(build_graph(deps, checkpointer()), a.thread, d)
    print(f"Status: {out['status']}")
    print("Counts:", out["waiting"]["summary"] if out["status"] == "WAITING_APPROVAL" else out.get("summary"))
    print("(ERP posting is a dry run until Phase 5.)")


def cmd_runs(a):
    sf = get_sessionmaker()
    with sf() as s:
        for r in s.execute(select(Run).order_by(Run.id.desc()).limit(20)).scalars():
            c = run_counts(s, r.id)
            print(f"run {r.id:>3}  {r.status:<17} {r.thread_id}  {r.file_name}  rows={c['total']} fully={c['fully']} "
                  f"partial={c['partial']} unmatched={c['unmatched']} pending={c['pending']} approved={c['approved']}")


def cmd_show(a):
    sf = get_sessionmaker()
    with sf() as s:
        q = select(Txn).where(Txn.run_id == a.run_id).order_by(Txn.row_no)
        if a.unmatched:
            q = q.where(Txn.cls == "UNMATCHED")
        if a.pending:
            q = q.where(Txn.decision == "PENDING")
        for t in s.execute(q).scalars():
            if t.cls == "SKIPPED_DEBIT" and not (a.unmatched or a.pending):
                continue
            print(f"id {t.id:>4} row {t.row_no:>3} {t.txn_date} {t.credit:>12,.2f} {t.cls:<14} {t.reason or '-':<22} {t.invoice or '-':<15} {t.decision}")
            if t.explanation:
                print(f"        why   : {t.explanation}\n        advice: {t.advice}  [{t.explained_by}]")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start"); s.add_argument("file", nargs="?"); s.add_argument("--no-ai", action="store_true"); s.add_argument("--no-agents", action="store_true")
    r = sub.add_parser("resume"); r.add_argument("thread"); r.add_argument("--approve-all", action="store_true")
    r.add_argument("--approve", default=""); r.add_argument("--reject", default=""); r.add_argument("--final", action="store_true"); r.add_argument("--user", default="finance")
    sub.add_parser("runs")
    h = sub.add_parser("show"); h.add_argument("run_id", type=int); h.add_argument("--unmatched", action="store_true"); h.add_argument("--pending", action="store_true")
    a = ap.parse_args()
    try:
        {"start": cmd_start, "resume": cmd_resume, "runs": cmd_runs, "show": cmd_show}[a.cmd](a)
    except (OdooError, ValueError) as e:
        sys.exit(f"STOP: {e}")


if __name__ == "__main__":
    main()

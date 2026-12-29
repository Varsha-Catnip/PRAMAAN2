"""
PRAMAAN Phase 4 test: the LangGraph workflow, with test doubles instead of Odoo, Bedrock and CrewAI.

Run from the project folder:
    python src/phase4_test_workflow.py

It uses a temporary database, so your real data is not touched. It proves:
  1. the run reads a RAW bank file, validates it and PAUSES for Finance; the stored results equal the answer key
  2. nothing is posted before approval
  3. a SEPARATE process can resume the paused run (approve some, reject one); only approved rows are posted
  4. approving the rest finishes the run; no row is ever posted twice
  5. a rejected row's UTR is released; running the same file again proposes ONLY that row (all others are duplicates)
  6. a temporary Odoo failure is retried and the run still completes
  7. the AI reader is called only for narrations the plain rules cannot read, and its answer is still checked
  8. a file with nothing to approve finishes without pausing
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile

import pandas as pd
from sqlalchemy import func, select

from phase3_test_engine import check, fails, master_book
from pramaan_db import Txn, UtrRegisterRow, get_sessionmaker
from pramaan_engine import DictBook, Invoice
from pramaan_workflow import Deps, TransientError, build_graph, checkpointer, resume_run, start_run
from pramaan_llm import ROOT

INBOX = os.path.join(ROOT, "data", "inbox")
RAW_A = os.path.join(INBOX, "BankA_Statement_Jul-Dec_2026.xlsx")


class FilePoster:
    """Test ERP poster: appends the posted ids to a file, so another process can be inspected too."""

    def __init__(self, path):
        self.path = path

    def __call__(self, items):
        with open(self.path, "a") as f:
            for i in items:
                f.write(f"{i['id']}\n")
        return {i["id"]: f"TEST-{i['id']}" for i in items}

    def posted(self):
        return [int(x) for x in open(self.path).read().split()] if os.path.exists(self.path) else []


class FakeExplainer:
    def __init__(self):
        self.seen = []

    def explain_many(self, items):
        self.seen.extend(i["id"] for i in items)
        return {i["id"]: dict(explanation=f"Because {i['reason']}.", advice=i["action"], by="AGENT") for i in items}


def deps_for(db_url, poster_path, book=None, ai_reader=None, explainer=None):
    return Deps(book_factory=(lambda: book or master_book()), session_factory=get_sessionmaker(db_url), ai_reader=ai_reader,
                explainer=explainer, poster=FilePoster(poster_path))


# ------------------------------------------------------------------ child process: resume a paused run
def child(a):
    graph = build_graph(deps_for(a.db, a.poster, explainer=FakeExplainer()), checkpointer(a.ckpt))
    print("CHILD_RESULT " + json.dumps(resume_run(graph, a.thread, json.loads(a.decisions)), default=str))


def resume_in_new_process(db, ckpt, poster, thread, decisions):
    out = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", "--db", db, "--ckpt", ckpt, "--poster", poster,
                          "--thread", thread, "--decisions", json.dumps(decisions)], capture_output=True, text=True, timeout=240)
    line = [l for l in out.stdout.splitlines() if l.startswith("CHILD_RESULT ")]
    if not line:
        print(out.stdout[-800:], out.stderr[-1500:])
        return {"status": "CHILD FAILED"}
    return json.loads(line[0][len("CHILD_RESULT "):])


def small_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"])
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--child", action="store_true")
    ap.add_argument("--db"); ap.add_argument("--ckpt"); ap.add_argument("--poster"); ap.add_argument("--thread"); ap.add_argument("--decisions")
    a = ap.parse_args()
    if a.child:
        return child(a)
    if not os.path.exists(RAW_A):
        sys.exit("Raw statement missing: run src/phase1b_make_raw_statements.py first.")

    tmp = tempfile.mkdtemp(prefix="pramaan_test_")
    db = f"sqlite:///{tmp}/test.db"
    ckpt, pfile = os.path.join(tmp, "ck.db"), os.path.join(tmp, "posted.txt")
    sf = get_sessionmaker(db)
    poster = FilePoster(pfile)
    explainer = FakeExplainer()
    graph = build_graph(deps_for(db, pfile, explainer=explainer), checkpointer(ckpt))

    print("\n1. Start a run and pause for Finance")
    r1 = start_run(graph, RAW_A)
    check("the run stops and waits for Finance approval", r1["status"] == "WAITING_APPROVAL", str(r1))
    check("18 payments wait for a decision (11 fully + 7 partly paid)", r1["waiting"]["pending"] == 18, str(r1.get("waiting")))
    rid, thread = r1["run_id"], r1["thread_id"]
    key = pd.read_excel(os.path.join(ROOT, "data", "answer_key.xlsx"), sheet_name="AnswerKey")
    with sf() as s:
        rows = s.execute(select(Txn).where(Txn.run_id == rid).order_by(Txn.row_no)).scalars().all()
    bad = []
    for t, k in zip(rows, key.to_dict("records")):
        exp_reason = "" if pd.isna(k["expected_reason"]) else k["expected_reason"]
        exp_inv = "" if pd.isna(k["expected_invoice"]) else k["expected_invoice"]
        exp_fc = "" if pd.isna(k["failed_checks"]) else k["failed_checks"]
        if (t.cls, t.reason, t.invoice, t.failed_checks) != (k["expected_class"], exp_reason, exp_inv, exp_fc):
            bad.append(f"row {t.row_no}: {t.cls}/{t.reason}")
    check("all 31 stored results equal the answer key", len(rows) == len(key) and not bad, "; ".join(bad[:3]))
    check("every credit has its 7 check results stored", all(len(json.loads(t.checks_json)) == 7 for t in rows if t.cls != "SKIPPED_DEBIT"))
    check("agents explained all 10 unmatched rows", len(explainer.seen) == 10 and all(t.explanation for t in rows if t.cls == "UNMATCHED"))
    check("NOTHING is posted before approval", poster.posted() == [])
    with sf() as s:
        n_reg = s.execute(select(func.count()).select_from(UtrRegisterRow)).scalar()
    check("26 UTRs registered (28 credits minus the invalid one and the duplicate)", n_reg == 26, str(n_reg))
    check("the checkpoint is stored in a file", os.path.exists(ckpt))

    print("\n2. A different process resumes: approve 2, reject 1")
    with sf() as s:
        pend = [i for (i,) in s.execute(select(Txn.id).where(Txn.run_id == rid, Txn.decision == "PENDING").order_by(Txn.id)).all()]
        rej_utr = s.get(Txn, pend[2]).utr.upper()
    r2 = resume_in_new_process(db, ckpt, pfile, thread, {"approve": pend[:2], "reject": [pend[2]], "user": "tester"})
    check("the new process resumed it and it waits again for the other 15", r2.get("status") == "WAITING_APPROVAL" and r2["waiting"]["pending"] == 15, str(r2))
    check("exactly the 2 approved rows were posted", sorted(poster.posted()) == sorted(pend[:2]), str(poster.posted()))
    with sf() as s:
        rejected_t = s.get(Txn, pend[2])
        released = s.get(UtrRegisterRow, rej_utr) is None
        confirmed = s.execute(select(func.count()).select_from(UtrRegisterRow).where(UtrRegisterRow.status == "CONFIRMED")).scalar()
    check("the rejected row is marked REJECTED, not posted, and its UTR is released", rejected_t.decision == "REJECTED" and not rejected_t.posted and released)
    check("the 2 approved UTRs are CONFIRMED", confirmed == 2, str(confirmed))

    print("\n3. Approve the rest and finish")
    r3 = resume_in_new_process(db, ckpt, pfile, thread, {"approve_all": True, "final": True, "user": "tester"})
    check("the run is DONE", r3.get("status") == "DONE", str(r3))
    p = poster.posted()
    check("17 rows posted in total (18 minus the rejected one)", len(p) == 17, str(len(p)))
    check("no row was posted twice", len(p) == len(set(p)))
    with sf() as s:
        undecided = s.execute(select(func.count()).select_from(Txn).where(Txn.run_id == rid, Txn.decision == "PENDING")).scalar()
    check("no payment is left undecided", undecided == 0)

    print("\n4. Same file again")
    r4 = start_run(graph, RAW_A)
    with sf() as s:
        rows2 = s.execute(select(Txn).where(Txn.run_id == r4["run_id"]).order_by(Txn.row_no)).scalars().all()
    proposed = [t for t in rows2 if t.cls in ("FULLY_PAID", "PARTIALLY_PAID")]
    dups = [t for t in rows2 if t.reason == "UTR_DUPLICATE"]
    check("only the rejected payment is proposed again", len(proposed) == 1 and proposed[0].utr.upper() == rej_utr, f"{len(proposed)} proposed")
    check("every other credit with a valid UTR is a duplicate (27 valid-UTR credits minus the one re-proposed = 26)", len(dups) == 26, str(len(dups)))
    check("still 17 posted: re-running posted nothing", len(poster.posted()) == 17)

    print("\n5. A temporary Odoo failure is retried")
    tmp2 = tempfile.mkdtemp(prefix="pramaan_test_")
    db2, ck2, pf2 = f"sqlite:///{tmp2}/t.db", os.path.join(tmp2, "ck.db"), os.path.join(tmp2, "p.txt")
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise TransientError("Cannot reach Odoo (simulated)")
        return master_book()
    g2 = build_graph(Deps(book_factory=flaky, session_factory=get_sessionmaker(db2), explainer=FakeExplainer(), poster=FilePoster(pf2)), checkpointer(ck2))
    r5 = start_run(g2, RAW_A)
    check("failed twice, succeeded the third time, run continues", calls["n"] == 3 and r5["status"] == "WAITING_APPROVAL", f"{calls} {r5.get('status')}")

    print("\n6. AI reader only for narrations the rules cannot read")
    tmp3 = tempfile.mkdtemp(prefix="pramaan_test_")
    db3, ck3, pf3 = f"sqlite:///{tmp3}/t.db", os.path.join(tmp3, "ck.db"), os.path.join(tmp3, "p.txt")
    book = DictBook([Invoice("INV/2026/00001", "Alpha Traders", pd.Timestamp("2026-07-01").date(), 1000.0, "posted", "INR", 1000.0),
                     Invoice("INV/2026/00002", "Alpha Traders", pd.Timestamp("2026-07-01").date(), 2000.0, "posted", "INR", 2000.0)])
    csv3 = os.path.join(tmp3, "s.csv")
    small_csv(csv3, [["05/07/2026", "NEFT-ALPHA TRADERS-INV/2026/00001", "SBIN202607050001", "", "1,000.00", "1,000.00"],
                     ["06/07/2026", "NEFT-ALPHA TRADERS-INVOICE 2026 00002 PAYMENT", "SBIN202607060002", "", "2,000.00", "3,000.00"]])

    class FakeReader:
        calls = 0
        errors = 0

        def __call__(self, narration):
            FakeReader.calls += 1
            return ["INV/2026/00002"]
    g3 = build_graph(deps_for(db3, pf3, book=book, ai_reader=FakeReader(), explainer=FakeExplainer()), checkpointer(ck3))
    r6 = start_run(g3, csv3)
    sf3 = get_sessionmaker(db3)
    with sf3() as s:
        t2 = s.execute(select(Txn).where(Txn.run_id == r6["run_id"], Txn.row_no == 2)).scalar_one()
    check("the reader was called once (only for the unreadable narration)", FakeReader.calls == 1, str(FakeReader.calls))
    check("that payment is matched, and the AI help is visible in the check result",
          t2.cls == "FULLY_PAID" and "AI assist" in t2.checks_json, t2.cls)

    print("\n7. Nothing to approve finishes without pausing")
    tmp4 = tempfile.mkdtemp(prefix="pramaan_test_")
    db4, ck4, pf4 = f"sqlite:///{tmp4}/t.db", os.path.join(tmp4, "ck.db"), os.path.join(tmp4, "p.txt")
    csv4 = os.path.join(tmp4, "s.csv")
    small_csv(csv4, [["05/07/2026", "NEFT-SOMEONE-PAYMENT", "SBIN202607050009", "", "500.00", "500.00"]])
    g4 = build_graph(deps_for(db4, pf4, book=book, explainer=FakeExplainer()), checkpointer(ck4))
    r7 = start_run(g4, csv4)
    check("a file with only unmatched payments ends DONE with no pause", r7["status"] == "DONE", str(r7))

    print("\n" + ("ALL TESTS PASSED" if not fails else f"{len(fails)} TEST(S) FAILED: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

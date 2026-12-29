"""
PRAMAAN Phase 8 test: the Robot Framework robot, with Odoo and the AI workflow replaced by test doubles (Chrome is not needed).

Run from the project folder:
    python src/phase8_test_robot.py

Part 1 tests the robot's keywords one by one. Part 2 starts the REAL web app and logs in as the robot user. Part 3 runs the REAL
Robot Framework suite (robot/pramaan_rpa.robot, browser test excluded) against a fake Odoo and fake workflow: a normal day, the same
file arriving again, and an Odoo that disagrees. The browser steps themselves need Chrome and are checked by running the robot on your computer.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "robot"))
from PramaanRpa import PramaanRpa, ROOT  # noqa: E402
from phase3_test_engine import check, fails  # noqa: E402
from pramaan_db import Run, Txn, get_sessionmaker  # noqa: E402


class FakeOdoo:
    company_id = 7

    def __init__(self, residuals=None, missing=()):
        self.residuals, self.missing, self.calls = residuals or {}, set(missing), []

    def search_count(self, model, domain=None):
        self.calls.append((model, domain))
        return {"account.payment": 4}.get(model, 25 if not any(isinstance(d, list) and d[0] == "amount_residual" for d in (domain or [])) else 18)

    def search_read(self, model, domain=None, fields=None, limit=None, order=None):
        names = next(d[2] for d in domain if d[0] == "name")
        return [dict(name=n, state="posted", amount_residual=self.residuals.get(n, 1000.0)) for n in names if n not in self.missing]


def add_run(sf, rows):
    """rows: (cls, invoice, balance_before). Returns the run id."""
    with sf() as s:
        r = Run(thread_id=f"t{time.time_ns()}", file_name="x.csv", status="WAITING_APPROVAL", rows_total=len(rows))
        s.add(r); s.flush()
        for i, (cls, inv, bb) in enumerate(rows, 1):
            s.add(Txn(run_id=r.id, row_no=i, txn_date=date(2026, 12, 1), credit=100.0, cls=cls, invoice=inv, balance_before=bb, decision="PENDING" if cls != "UNMATCHED" else "NA"))
        s.commit()
        return r.id


def main():
    tmp = tempfile.mkdtemp(prefix="pramaan_rpa_")
    dburl = f"sqlite:///{tmp}/t.db"
    os.environ["PRAMAAN_DB_URL"] = dburl
    os.environ["PRAMAAN_CHECKPOINT_DB"] = os.path.join(tmp, "ck.db")
    sf = get_sessionmaker(dburl)
    inbox, archive, ev = (os.path.join(tmp, d) for d in ("inbox", "archive", "evidence"))
    os.makedirs(inbox)

    def put(name, text, age=60):
        p = os.path.join(inbox, name)
        with open(p, "w") as f:
            f.write(text)
        os.utime(p, (time.time() - age, time.time() - age))
        return p

    print("\n1. The robot's keywords")
    a = put("b_second.csv", "date,credit\n2026-12-02,100\n", 300)
    b = put("a_first.xlsx", "FAKE XLSX BYTES", 600)
    put("~$a_first.xlsx", "lock", 900); put(".hidden.csv", "x", 900); put("notes.txt", "x", 900); put("empty.csv", "", 900)
    lib = PramaanRpa(inbox, archive, ev, odoo_factory=FakeOdoo, session_factory=sf, settle_seconds=0.05)
    got = [os.path.basename(p) for p in lib.list_inbox_statements()]
    check("the inbox lists only real statements, oldest first (no lock files, hidden files, other types or empty files)", got == ["a_first.xlsx", "b_second.csv"], str(got))
    grow = put("c_growing.csv", "abc", 5)
    orig = lib._is_stable
    import threading
    stop = threading.Event()
    def keep_writing():
        for _ in range(60):
            with open(grow, "a") as fh:
                fh.write("x" * 10)
            time.sleep(0.02)
    t = threading.Thread(target=keep_writing, daemon=True); t.start(); time.sleep(0.03)
    check("a file that is still being copied is left for the next run", "c_growing.csv" not in [os.path.basename(p) for p in lib.list_inbox_statements()])
    t.join(); os.remove(grow)
    sha = lib.statement_fingerprint(a)
    check("the fingerprint is a sha256 of the content", len(sha) == 64 and sha == lib.statement_fingerprint(a) and sha != lib.statement_fingerprint(b))
    check("a new file is not 'already processed'", lib.statement_already_processed(sha) is False)
    dest = lib.archive_statement(a, 5, sha)
    check("archiving moves the file out of the inbox and remembers it", os.path.exists(dest) and not os.path.exists(a) and lib.statement_already_processed(sha) and json.load(open(os.path.join(archive, "index.json")))[sha]["run_id"] == 5)
    again = put("b_second_copy.csv", "date,credit\n2026-12-02,100\n")
    check("the same content under a new name is recognised as a duplicate", lib.statement_already_processed(lib.statement_fingerprint(again)))
    moved = lib.skip_duplicate_statement(again, sha)
    check("a duplicate is parked in archive/duplicates and removed from the inbox", os.path.exists(moved) and "duplicates" in moved and not os.path.exists(again))

    snap = lib.odoo_snapshot()
    check("the Odoo snapshot counts invoices and payments (company filtered, read only)", snap["payments"] == 4 and snap["posted_invoices"] == 25 and snap["open_invoices"] == 18 and all(["company_id", "=", 7] in c[1] for c in lib._odoo.calls))

    rid = add_run(sf, [("FULLY_PAID", "INV/1", 1000.0), ("PARTIALLY_PAID", "INV/2", 800.0), ("PARTIALLY_PAID", "INV/2", 300.0), ("UNMATCHED", "", None)])
    lib2 = PramaanRpa(inbox, archive, ev, odoo_factory=lambda: FakeOdoo(residuals={"INV/1": 1000.0, "INV/2": 800.0}), session_factory=sf)
    r = lib2.check_run_against_odoo(rid)
    check("matched invoices that Odoo still owes as the run saw are fine (two payments on one invoice use the first balance)", r == dict(checked=2, problems=[], ok=True), str(r))
    r = PramaanRpa(odoo_factory=lambda: FakeOdoo(residuals={"INV/1": 1000.0, "INV/2": 50.0}, missing=()), session_factory=sf).check_run_against_odoo(rid)
    check("an invoice whose balance changed in Odoo is reported", not r["ok"] and r["problems"][0]["invoice"] == "INV/2" and "50.00" in r["problems"][0]["problem"])
    r = PramaanRpa(odoo_factory=lambda: FakeOdoo(missing=("INV/1",)), session_factory=sf).check_run_against_odoo(rid)
    check("an invoice missing in Odoo is reported", not r["ok"] and r["problems"][0] == dict(invoice="INV/1", problem="not found in Odoo"))
    empty_id = add_run(sf, [("UNMATCHED", "", None)])
    check("a run with no matched invoices passes with nothing to check (and never calls Odoo)", PramaanRpa(odoo_factory=lambda: (_ for _ in ()).throw(AssertionError("Odoo called")), session_factory=sf).check_run_against_odoo(empty_id) == dict(checked=0, problems=[], ok=True))
    check("latest run id and the counts come from the database", lib.latest_run_id() == empty_id and lib.run_summary(rid)["pending"] == 3)

    folder = lib.new_evidence_folder()
    lib.save_evidence("statement_9", dict(file="x.csv", sha256="ab" * 32, run_id=9, status="WAITING_APPROVAL", counts=dict(total=4, fully=1, partial=2, unmatched=1, skipped=0, pending=3),
                                           odoo_before=dict(payments=4), odoo_after=dict(payments=4), odoo_check=dict(checked=2, problems=[])))
    open(os.path.join(folder, "02_review.png"), "wb").write(b"png")
    md = open(lib.write_evidence_report(), encoding="utf-8").read()
    check("the evidence report names the file, run, counts, the before/after payments and the screenshots", all(x in md for x in ("x.csv", "run 9", "fully paid 1", "4 / 4", "02_review.png", "approved nothing")))
    check("no password or key can end up in the evidence", not re.search(r"password|api[_-]?key|secret", md + open(os.path.join(folder, "statement_9.json")).read(), re.I))

    print("\n2. The real web app, signed in by the robot")
    lib3 = PramaanRpa(inbox, archive, ev, session_factory=sf)
    lib3.new_evidence_folder()
    url = lib3.start_web_app()
    user, pw = lib3.robot_credentials_for_tests()
    s = requests.Session()
    page = s.get(url + "/login").text
    r = s.post(url + "/login", data={"username": user, "password": pw}, allow_redirects=False)
    check("the robot has its own user and can sign in (password is random, per run)", r.status_code == 303 and len(pw) >= 20 and user == "rpa-robot")
    rv = s.get(url + f"/review?run={rid}")
    check("the review page opens and shows the waiting count that the database holds", rv.status_code == 200 and 'data-pending="3"' in rv.text and "Payment review" in rv.text)
    check("the overdue page and dashboard open for the robot (titles the suite checks)", "<title>PRAMAAN - Overdue invoices</title>" in s.get(url + "/overdue").text and "<title>PRAMAAN - Dashboard</title>" in s.get(url + "/dashboard").text)
    check("a wrong password is refused", requests.post(url + "/login", data={"username": user, "password": "nope"}, allow_redirects=False).status_code != 303)
    port = lib3._port
    lib3.stop_web_app()
    time.sleep(0.5)
    try:
        requests.get(url + "/login", timeout=1); alive = True
    except requests.RequestException:
        alive = False
    check("stopping the robot's web app really stops it, and forgets the password", not alive and lib3._password is None and lib3._proc is None)
    check("the web app log stays with the evidence", os.path.exists(os.path.join(lib3.evidence, "web_app.log")))

    print("\n3. The real Robot Framework suite (browser test excluded)")
    fake = os.path.join(tmp, "FakeRpa.py")
    open(fake, "w").write(f'''import os, sys, time
sys.path.insert(0, {os.path.join(ROOT, "robot")!r}); sys.path.insert(0, {os.path.join(ROOT, "src")!r})
from PramaanRpa import PramaanRpa
from phase8_test_robot import FakeOdoo, add_run
from pramaan_db import get_sessionmaker
class FakeRpa(PramaanRpa):
    def __init__(self):
        sf = get_sessionmaker({dburl!r})
        mism = os.environ.get("FAKE_ODOO_MISMATCH") == "1"
        def starter(path, ai, agents):
            rid = add_run(sf, [("FULLY_PAID", "INV/1", 1000.0), ("UNMATCHED", "", None)])
            return dict(thread_id="run-fake", status="WAITING_APPROVAL", run_id=rid, waiting=dict(pending=1))
        super().__init__({inbox!r}, {archive!r}, {os.path.join(tmp, "evidence_robot")!r}, odoo_factory=lambda: FakeOdoo(residuals={{"INV/1": 5.0 if mism else 1000.0}}),
                         run_starter=starter, session_factory=sf, settle_seconds=0.05)
''')
    suite = open(os.path.join(ROOT, "robot", "pramaan_rpa.robot"), encoding="utf-8").read().replace("${CURDIR}${/}PramaanRpa.py", fake.replace("\\", "/"))
    suite_path = os.path.join(tmp, "pramaan_rpa.robot")
    open(suite_path, "w", encoding="utf-8").write(suite)
    env = dict(os.environ, PYTHONPATH=os.path.dirname(os.path.abspath(__file__)))

    def robot(tag):
        out = os.path.join(tmp, "out_" + tag)
        p = subprocess.run([sys.executable, "-m", "robot", "--outputdir", out, "--exclude", "browser", "--variable", "USE_AI:False", suite_path], capture_output=True, text=True, env=env, timeout=240)
        return p, out

    for f in os.listdir(inbox):
        os.remove(os.path.join(inbox, f))
    shutil.rmtree(archive, ignore_errors=True)
    runs0 = lib.latest_run_id()
    put("BankA.csv", "date,credit\n1,1\n", 400); put("BankB.xlsx", "BANK B CONTENT", 300)
    p, out = robot("day1")
    ev_dirs = sorted(os.listdir(os.path.join(tmp, "evidence_robot")))
    ev1 = os.path.join(tmp, "evidence_robot", ev_dirs[0]) if ev_dirs else ""
    check("day 1: the suite passes", p.returncode == 0, p.stdout[-600:])
    from sqlalchemy import select
    with sf() as s2:
        decisions = [t.decision for t in s2.execute(select(Txn).where(Txn.run_id > runs0)).scalars()]
    check("day 1: two runs were started (one per statement) and nothing was approved by the robot", lib.latest_run_id() == runs0 + 2 and decisions and set(decisions) <= {"PENDING", "NA"})
    check("day 1: the inbox is empty and both files are in the archive with an index", os.listdir(inbox) == [] and len([f for f in os.listdir(archive) if f != "index.json"]) == 2 and len(json.load(open(os.path.join(archive, "index.json")))) == 2)
    check("day 1: evidence has one JSON per statement and the EVIDENCE.md report", ev1 and sum(f.startswith("statement_") for f in os.listdir(ev1)) == 2 and "EVIDENCE.md" in os.listdir(ev1))
    check("day 1: Robot's own log and report exist", os.path.exists(os.path.join(out, "log.html")) and os.path.exists(os.path.join(out, "report.html")))
    put("BankA_again.csv", "date,credit\n1,1\n", 100)
    before = lib.latest_run_id()
    p, out = robot("day2")
    check("day 2: the same statement arriving again passes, starts NO new run and is parked as a duplicate", p.returncode == 0 and lib.latest_run_id() == before and len(os.listdir(os.path.join(archive, "duplicates"))) == 1 and os.listdir(inbox) == [], p.stdout[-400:])
    p, out = robot("day3")
    check("day 3: an empty inbox is skipped, not failed", p.returncode == 0 and "SKIP" in p.stdout, p.stdout[-400:])
    put("BankC.csv", "date,credit\n9,9\n", 100)
    before = lib.latest_run_id()
    p2 = subprocess.run([sys.executable, "-m", "robot", "--outputdir", os.path.join(tmp, "out_bad"), "--exclude", "browser", "--variable", "USE_AI:False", suite_path], capture_output=True, text=True, env=dict(env, FAKE_ODOO_MISMATCH="1"), timeout=240)
    check("day 4: when Odoo disagrees with the run the suite FAILS", p2.returncode != 0 and "Odoo does not agree" in p2.stdout, p2.stdout[-500:])
    check("day 4: the statement stays in the inbox (not archived) so it is looked at, and it is not recorded as processed", os.path.exists(os.path.join(inbox, "BankC.csv")) and len(json.load(open(os.path.join(archive, "index.json")))) == 2)

    dry = subprocess.run([sys.executable, "-m", "robot", "--dryrun", "--outputdir", os.path.join(tmp, "out_dry"), os.path.join(ROOT, "robot", "pramaan_rpa.robot")], capture_output=True, text=True, timeout=120)
    check("the real suite file (browser steps included) passes Robot's dry run: every keyword exists with the right arguments", dry.returncode == 0, dry.stdout[-400:])
    shutil.rmtree(tmp, ignore_errors=True)
    print("\nALL TESTS PASSED" if not fails else f"\n{len(fails)} TEST(S) FAILED: " + "; ".join(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

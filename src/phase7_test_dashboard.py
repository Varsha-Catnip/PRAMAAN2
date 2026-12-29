"""
PRAMAAN Phase 7 test: the Dashboard numbers and page, with no Odoo needed (Odoo is replaced by a list of invoices).

Run from the project folder:
    python src/phase7_test_dashboard.py

A small database is filled with known statements, transactions, approvals and follow-ups, so every number on the page can be checked
against a count made by hand here.
"""
import os
import re
import socket
import sys
import tempfile
import threading
import time
from datetime import date, datetime

import requests
import uvicorn

from phase3_test_engine import check, fails
from pramaan_app import create_app
from pramaan_dashboard import build_dashboard, compact, invoice_figures
from pramaan_db import Followup, Run, Txn, create_user, get_sessionmaker

TODAY = date(2026, 12, 22)


def mk_inv(n, total, balance, due):
    return dict(number=f"INV/{n}", total=total, balance=balance, due=due)


def main():
    print("\n1. Invoice figures")
    invs = [mk_inv(1, 1000, 0, date(2026, 8, 1)), mk_inv(2, 2000, 500, date(2026, 8, 1)), mk_inv(3, 3000, 3000, date(2026, 10, 1)), mk_inv(4, 4000, 4000, date(2027, 1, 31))]
    f = invoice_figures(invs, TODAY)
    check("count, billed, still to collect and collected", f["count"] == 4 and f["billed"] == 10000 and f["owed"] == 7500 and f["collected"] == 2500 and f["collected_pct"] == 25)
    check("paid, partly paid and open are counted", f["paid"] == 1 and f["partly"] == 1 and f["open"] == 3)
    check("overdue = open balance past its due date (the invoice due next month is not)", f["late_count"] == 2 and f["late_amount"] == 3500)
    check("the buckets add up to the open balance", abs(sum(b["amount"] for b in f["buckets"]) - 7500) < 0.01 and [b["count"] for b in f["buckets"]] == [1, 0, 0, 1, 1])
    check("short amounts for chart labels", compact(1270772.5) == "12.7 L" and compact(25000000) == "2.50 Cr" and compact(4500) == "4.5 K" and compact(80) == "80")

    print("\n2. Numbers from the database")
    tmp = tempfile.mkdtemp(prefix="pramaan_dash_")
    sf = get_sessionmaker(f"sqlite:///{tmp}/t.db")
    create_user(sf, "Varsha", "S3cret-pass!")
    with sf() as s:
        s.add_all([Run(thread_id="a", file_name="a.csv", status="WAITING_APPROVAL", rows_total=10), Run(thread_id="b", file_name="b.csv", status="DONE", rows_total=8)])
        s.flush()
        n = [0]

        def tx(cls, credit, dec, posted, d, run=1, debit=0.0):
            n[0] += 1
            s.add(Txn(run_id=run, row_no=n[0], txn_date=d, credit=credit, debit=debit, cls=cls, decision=dec, posted=posted))
        for i in range(5):
            tx("FULLY_PAID", 100.0, "APPROVED" if i < 3 else "PENDING", i < 2, date(2026, 11, 5))
        for i in range(3):
            tx("PARTIALLY_PAID", 50.0, ["APPROVED", "REJECTED", "PENDING"][i], False, date(2026, 12, 9), run=2)
        for _ in range(2):
            tx("UNMATCHED", 10.0, "NA", False, date(2026, 12, 20), run=2)
        for _ in range(2):
            tx("SKIPPED_DEBIT", 0.0, "NA", False, date(2026, 12, 21), debit=75.0)
        for k, st in (("c1", "SENT"), ("c2", "SENT"), ("c2", "SENT"), ("c3", "DRY"), ("c4", "FAILED")):
            s.add(Followup(customer_key=k, customer=k, email="x@gmail.com", status=st, created_at=datetime(2026, 12, 22, 10, 30)))
        s.commit()
    d = build_dashboard(sf, invs, TODAY)
    check("statements: 2, one waiting, one done, 18 rows read", d["statements"] == dict(count=2, waiting=1, done=1, failed=0, rows=18))
    m = d["matches"]
    check("credits: 10 (5 fully, 3 partly, 2 unmatched), debits shown apart", m["credits"] == 10 and [g["count"] for g in m["segments"]] == [5, 3, 2] and m["debits"] == 2)
    check("percentages and money by class", [g["pct"] for g in m["segments"]] == [50, 30, 20] and [g["amount"] for g in m["segments"]] == [500.0, 150.0, 20.0] and m["amount"] == 670.0)
    check("the donut segments add up to the full circle and do not overlap", abs(sum(g["dash"] for g in m["segments"]) - 100) < 0.05 and [g["offset"] for g in m["segments"]] == [0, -50.0, -80.0])
    a = d["approvals"]
    check("approvals: 4 approved, 3 waiting, 1 rejected", (a["approved"], a["pending"], a["rejected"], a["total"]) == (4, 3, 1, 8))
    check("approved money, waiting money and posting", a["approved_amount"] == 350.0 and a["pending_amount"] == 250.0 and a["posted"] == 2 and a["not_posted"] == 2)
    check("months: Nov 2026 and Dec 2026 with the right totals, the biggest bar at 100%", [(x["label"], x["amount"]) for x in d["months"]] == [("Nov 26", 500.0), ("Dec 26", 170.0)] and d["months"][0]["pct"] == 100)
    fu = d["followups"]
    check("follow-ups: 3 sent emails to 2 customers, 1 dry, 1 failed", (fu["sent"], fu["customers"], fu["dry"], fu["failed"]) == (2 + 1, 2, 1, 1) and fu["last"] == datetime(2026, 12, 22, 10, 30))
    empty = build_dashboard(get_sessionmaker(f"sqlite:///{tmp}/empty.db"), [], TODAY)
    check("an empty system gives zeros, not errors", empty["matches"]["credits"] == 0 and empty["statements"]["count"] == 0 and empty["months"] == [] and empty["inv"]["count"] == 0)

    print("\n3. The Dashboard page (over HTTP)")
    state = {"boom": False}

    def all_invoices():
        if state["boom"]:
            raise RuntimeError("Odoo is down")
        return invs

    app = create_app(deps_factory=lambda: None, session_factory=sf, checkpoint_path=os.path.join(tmp, "ck.db"), secret="test-secret", post_mode="dry",
                     all_invoices_provider=all_invoices, today_provider=lambda: TODAY)
    s_ = socket.socket(); s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]; s_.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    http = requests.Session()
    check("the dashboard needs a sign-in", http.get(base + "/dashboard", allow_redirects=False).status_code == 303)
    http.post(base + "/login", data={"username": "Varsha", "password": "S3cret-pass!"}, allow_redirects=False)
    r = http.get(base + "/dashboard"); html = r.text
    check("the page opens", r.status_code == 200 and "Still to collect" in html and "Bank credits by class" in html and "Review and posting" in html and "Overdue ageing" in html)
    check("the Dashboard link in the navigation is active and no longer says Soon", re.search(r'<a class="on" href="/dashboard">', html) is not None and "Soon" not in html)
    check("the headline numbers are on the page", "7,500.00" in html and "10,000.00" in html and "3,500.00" in html and "18 rows read" in html and "&#8377; 350.00" in html)
    check("the donut has one ring per class that has data", html.count('<circle class="f"') == 1 and html.count('<circle class="p"') == 1 and html.count('<circle class="u"') == 1)
    check("the monthly chart has one column per month", html.count('class="col2"') == 2 and "Nov 26" in html)
    check("the follow-up numbers and the Overdue link are shown", "Emails sent" in html and "22 Dec 2026, 10:30" in html and 'href="/overdue"' in html)
    check("no inline script on the page", not re.search(r"<script(?![^>]*\bsrc=)", html))
    state["boom"] = True
    r = http.get(base + "/dashboard")
    check("when Odoo cannot be read the page still opens with PRAMAAN's own numbers and explains", r.status_code == 200 and "could not be read from Odoo" in r.text and "Bank credits by class" in r.text and "Not available while Odoo cannot be read" in r.text)

    print("\n4. Theme")
    css = http.get(base + "/static/pramaan.css").text
    hexes = {h.lower() for h in re.findall(r"#[0-9a-fA-F]{6}\b", css)}
    PAL = {"#1c1c1c", "#202020", "#5fd34a", "#a4ff1a", "#f1f1ee", "#9b9b96", "#31522c", "#2e4f29"}
    check("only the senior's eight colours are used", hexes <= PAL, str(hexes - PAL))
    check("no animation anywhere", not re.search(r"@keyframes|animation:|transition:", css))
    server.should_exit = True
    print("\nALL TESTS PASSED" if not fails else f"\n{len(fails)} TEST(S) FAILED: " + "; ".join(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

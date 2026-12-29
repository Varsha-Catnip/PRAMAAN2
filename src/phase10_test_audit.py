"""
PRAMAAN Phase 10 test: the two logins (Finance Review and Support) and the Audit Log, with Odoo, the AI and Gmail replaced by test doubles.

Run from the project folder:
    python src/phase10_test_audit.py

Checks that each team can only sign in through its own option, that only the Finance Review team can approve, post or send emails, that only the
Support team can open the audit log, and that every login, failure, approval, posting, email, download, user change and access
attempt is written to the audit log with the right user, team, time, IP and result, that the log cannot be altered, and that its page filters,
search, paging and CSV download work.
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
from sqlalchemy import select, text

from phase3_test_engine import check, fails, master_book
from phase4_test_workflow import FakeExplainer, FilePoster
from phase5_test_app import PALETTE, RAW_A, local_pdf
from phase6_test_overdue import TODAY, master_invoices
from pramaan_app import create_app
from pramaan_audit import CATEGORIES, csv_bytes, log, query
from pramaan_db import AuditEvent, Txn, create_user, get_sessionmaker
from pramaan_overdue import inr_text
from pramaan_workflow import Deps, build_graph, checkpointer, start_run

PW = "S3cret-pass!"


def events(sf, **kw):
    with sf() as s:
        rows = s.execute(select(AuditEvent).order_by(AuditEvent.id)).scalars().all()
    return [e for e in rows if all(getattr(e, k) == v for k, v in kw.items())]


def main():
    tmp = tempfile.mkdtemp(prefix="pramaan_audit_")
    db, ckpt = f"sqlite:///{tmp}/t.db", os.path.join(tmp, "ck.db")
    sf = get_sessionmaker(db)
    make_deps = lambda: Deps(book_factory=master_book, session_factory=sf, explainer=FakeExplainer(), poster=FilePoster(os.path.join(tmp, "posted.txt")))
    create_user(sf, "fin1", PW, "finance")
    create_user(sf, "admin1", PW, "admin")
    start_run(build_graph(make_deps(), checkpointer(ckpt)), RAW_A)
    mails = []
    invs = master_invoices()

    def mail_sender(to, subject, body, html=None):
        mails.append(to)
        return dict(status="SENT", sent_to=to, detail="")

    app = create_app(deps_factory=make_deps, session_factory=sf, checkpoint_path=ckpt, secret="test-secret", post_mode="dry", pdf_provider=local_pdf, utr_provider=lambda u: {},
                     invoice_provider=lambda: invs, all_invoices_provider=lambda: invs, mail_sender=mail_sender, today_provider=lambda: TODAY)
    s_ = socket.socket(); s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]; s_.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    csrf_of = lambda html: re.search(r'name="csrf" content="([0-9a-f]+)"', html).group(1)

    def signin(user, team=None, pw=PW):
        s = requests.Session()
        data = {"username": user, "password": pw}
        if team:
            data["team"] = team
        r = s.post(base + "/login", data=data, allow_redirects=False)
        return s, r

    print("\n1. The two logins")
    page = requests.get(base + "/login").text
    check("the login page offers both teams, Finance Review selected first", 'value="finance" checked' in page and 'value="admin"' in page and "Finance Review" in page and "Support" in page)
    fin, r = signin("fin1", "finance")
    check("a Finance Review user signs in through Finance Review and lands on Payment review", r.status_code == 303 and r.headers["location"] == "/review")
    adm, r = signin("admin1", "admin")
    check("a Support user signs in through Support and lands on the Audit log", r.status_code == 303 and r.headers["location"] == "/audit")
    s, r = signin("fin1", "admin")
    check("a Finance user choosing Support is refused (401) with no session", r.status_code == 401 and "Wrong username, password or team" in r.text and s.get(base + "/audit", allow_redirects=False).status_code == 303)
    s, r = signin("admin1", "finance")
    check("a Support user choosing Finance Review is refused (401)", r.status_code == 401 and s.get(base + "/review", allow_redirects=False).status_code == 303)
    s, r = signin("fin1")
    check("with no team sent (the robot, old forms) Finance Review is the default", r.status_code == 303 and r.headers["location"] == "/review")
    s, r = signin("admin1")
    check("with no team sent a Support user is refused", r.status_code == 401)
    s, r = signin("fin1", "nonsense")
    check("an unknown team name is refused", r.status_code == 401)
    s, r = signin("fin1", "finance", pw="wrong")
    check("a wrong password is refused with the same message", r.status_code == 401 and "Wrong username, password or team" in r.text)
    check("the page after a failed login keeps the chosen team", 'value="admin" checked' in signin("fin1", "admin")[1].text)

    print("\n2. What each team may do")
    rv = fin.get(base + "/review"); csrf_f = csrf_of(rv.text)
    check("Finance sees the approve buttons and no Audit log link", 'data-act="approve-all"' in rv.text and 'data-act="approve-one"' in rv.text and 'href="/audit"' not in rv.text and "Finance Review" in rv.text)
    ra = adm.get(base + "/review"); csrf_a = csrf_of(ra.text)
    check("Support sees the Payment review page read-only: a notice and no action buttons", ra.status_code == 200 and "View only" in ra.text and 'data-act="approve' not in ra.text and 'data-act="reject' not in ra.text and 'data-act="close"' not in ra.text and "Waiting for Finance" in ra.text)
    check("Support sees the Audit log link and its team name", 'href="/audit"' in ra.text and "Support" in ra.text)
    ro = adm.get(base + "/overdue").text
    check("Overdue is read-only for Support (no Send buttons) but the Excel button stays", "View only" in ro and 'data-act="send-mail"' not in ro and "Download Excel report" in ro)
    check("the dashboard opens for both teams", adm.get(base + "/dashboard").status_code == 200 and fin.get(base + "/dashboard").status_code == 200)
    with sf() as s:
        pend0 = s.execute(select(Txn.id).where(Txn.decision == "PENDING")).scalars().all()
    H_A, H_F = {"X-CSRF-Token": csrf_a}, {"X-CSRF-Token": csrf_f}
    n_before = len(mails)
    r1 = adm.post(base + "/api/decide", json={"run_id": 1, "action": "approve_all", "ids": []}, headers=H_A)
    r2 = adm.post(base + "/api/post-approved", json={"run_id": 1}, headers=H_A)
    r3 = adm.post(base + "/api/followup/send", json={"customer_key": "c1"}, headers=H_A)
    with sf() as s:
        pend1 = s.execute(select(Txn.id).where(Txn.decision == "PENDING")).scalars().all()
    check("Support cannot approve, post or email: all three refused (403), nothing changed, no mail sent", (r1.status_code, r2.status_code, r3.status_code) == (403, 403, 403) and pend0 == pend1 and len(mails) == n_before)
    check("Finance cannot open the Audit log or its CSV (403 page) ", fin.get(base + "/audit").status_code == 403 and fin.get(base + "/audit.csv").status_code == 403 and "Support team" in fin.get(base + "/audit").text)
    check("signed-out visitors are sent to the login page for the audit pages", requests.get(base + "/audit", allow_redirects=False).status_code == 303 and requests.get(base + "/audit.csv", allow_redirects=False).status_code == 303)
    check("the audit log is a page only: no API accepts a write to it", all(requests.post(base + p, allow_redirects=False).status_code in (404, 405) for p in ("/audit", "/api/audit")))
    ex = adm.get(base + "/audit").text
    check("the Audit log page opens for Support with the filter bar", 'name="q"' in ex and 'name="category"' in ex and "Download CSV" in ex and "Refresh" in ex and "Audit log" in ex)

    print("\n3. What the log records")
    with sf() as s:
        ids = [t.id for t in s.execute(select(Txn).where(Txn.decision == "PENDING").order_by(Txn.id)).scalars().all()]
    r = fin.post(base + "/api/decide", json={"run_id": 1, "action": "approve", "ids": [ids[0]]}, headers=H_F)
    ap = events(sf, category="Approval", action="approve")
    with sf() as s:
        t0 = s.get(Txn, ids[0])
    check("approving one payment works and is logged: who, team, run, count, amount, UTR, IP, OK", r.status_code == 200 and len(ap) == 1 and ap[0].username == "fin1" and ap[0].role == "finance" and ap[0].ok and ap[0].ip == "127.0.0.1"
          and "run 1, 1 payment(s)" in ap[0].detail and t0.utr in ap[0].detail and inr_text(t0.credit) in ap[0].detail)
    check("the posting that followed is logged as its own event", any(e.action == "post" and "run 1" in e.detail for e in events(sf, category="Posting")))
    r = fin.post(base + "/api/decide", json={"run_id": 1, "action": "reject", "ids": [ids[1]]}, headers=H_F)
    rj = events(sf, category="Approval", action="reject")
    check("a rejection is logged with the same detail", r.status_code == 200 and len(rj) == 1 and "1 payment(s)" in rj[0].detail and rj[0].username == "fin1")
    r = fin.post(base + "/api/decide", json={"run_id": 1, "action": "approve_all", "ids": []}, headers=H_F)
    aa = events(sf, category="Approval", action="approve_all")
    with sf() as s:
        left = s.execute(select(Txn).where(Txn.run_id == 1, Txn.decision == "APPROVED")).scalars().all()
    check("approve-all is logged once with the count of rows it covered", r.status_code == 200 and len(aa) == 1 and re.search(r"run 1, (\d+) payment", aa[0].detail) is not None and int(re.search(r"run 1, (\d+) payment", aa[0].detail).group(1)) == len(left) - 1)
    listed = aa[0].detail.split("UTR ")[1].split(" +")[0]
    check("a long list of UTRs is cut at 10 with '+N more'", listed.count(",") == 9 and re.search(r" \+\d+ more", aa[0].detail) is not None, aa[0].detail[:200])
    r = fin.post(base + "/api/post-approved", json={"run_id": 1}, headers=H_F)
    check("posting approved rows is logged", r.status_code == 200 and any(e.action == "post_approved" and e.username == "fin1" for e in events(sf, category="Posting")))
    r = fin.post(base + "/api/followup/send", json={"customer_key": "c1"}, headers=H_F)
    fu = events(sf, category="Follow-up")
    check("a follow-up email is logged with the customer, address, result, invoices, amount and subject", r.status_code == 200 and fu and fu[-1].ok and "SENT" in fu[-1].detail and "invoice(s)" in fu[-1].detail and fu[-1].username == "fin1" and "@" in fu[-1].detail)
    r = fin.post(base + "/api/followup/send", json={"customer_key": "c1"}, headers=H_F)
    check("the refused second send is logged as FAILED", r.status_code == 409 and not events(sf, category="Follow-up")[-1].ok and "refused" in events(sf, category="Follow-up")[-1].detail)
    fin.get(base + "/overdue/report.xlsx")
    check("the Excel download is logged as a report", any(e.action == "overdue.xlsx" and e.username == "fin1" for e in events(sf, category="Report")))
    check("the workflow logged the run start and finish as System events", any(e.action == "run.start" and e.role == "system" and "BankA" in e.detail for e in events(sf, category="Run")))
    check("user creation is logged with the team and no password", [e.detail for e in events(sf, category="User", action="user.create")] == ["user fin1, team finance", "user admin1, team admin"] and all(PW not in e.detail for e in events(sf)))
    create_user(sf, "fin1", PW, "finance")
    create_user(sf, "fin1", PW, "admin")
    pr = events(sf, category="User", action="user.password_reset")
    check("a password reset and a team change are logged", len(pr) == 2 and pr[1].detail == "user fin1, team admin (was finance)")
    create_user(sf, "fin1", PW, "finance")
    time.sleep(0.2)
    fin, _ = signin("fin1", "finance")
    csrf_f = csrf_of(fin.get(base + "/review").text); H_F = {"X-CSRF-Token": csrf_f}

    lg = events(sf, category="Login")
    check("successful logins are logged with the team, the IP and OK", any(e.action == "login" and e.ok and e.username == "fin1" and e.role == "finance" and e.detail == "team: Finance Review" and e.ip == "127.0.0.1" for e in lg)
          and any(e.username == "admin1" and e.role == "admin" and e.detail == "team: Support" for e in lg))
    check("a wrong-team attempt is logged as FAILED and says which team was chosen and which the user belongs to", any((not e.ok) and e.username == "fin1" and "chose Support but belongs to Finance Review" in e.detail for e in lg)
          and any((not e.ok) and e.username == "admin1" and "chose Finance Review but belongs to Support" in e.detail for e in lg))
    check("a wrong password is logged as FAILED", any((not e.ok) and e.detail == "wrong username or password" and e.username == "fin1" for e in lg))
    s, r = signin("<script>alert(1)</script>", "finance")
    s, r = signin("=HYPERLINK(\"http://evil\")", "finance")
    r = requests.post(base + "/login", data={"username": "ghost", "password": "guess", "team": "admin"})
    check("an unknown name typed at login is logged as typed, with no password", any((not e.ok) and e.username == "ghost" for e in events(sf, category="Login")) and all("guess" not in e.detail for e in events(sf)))
    codes = [requests.post(base + "/login", data={"username": "locky", "password": f"g{i}", "team": "finance"}, allow_redirects=False).status_code for i in range(7)]
    check("after 5 failures the name is locked (429)", codes[:5] == [401] * 5 and codes[5:] == [429, 429])
    check("the lockout and each blocked attempt are logged", any(e.action == "lockout" and e.category == "Security" and e.username == "locky" for e in events(sf)) and sum(e.action == "login.blocked" for e in events(sf)) == 2)
    c2 = signin("fin1", "finance")[0]; csrf2 = csrf_of(c2.get(base + "/review").text)
    c2.post(base + "/logout", data={"csrf_token": csrf2}, allow_redirects=False)
    check("sign-out is logged", any(e.action == "logout" and e.username == "fin1" for e in events(sf, category="Login")))
    denied = events(sf, category="Security", action="access.denied")
    check("every refused attempt by the wrong team is logged as FAILED (approve, post, email, open audit, download audit)", len(denied) >= 5 and all((not e.ok) for e in denied)
          and any("approve or reject" in e.detail and e.username == "admin1" for e in denied) and any("open the audit log" in e.detail and e.username == "fin1" for e in denied))

    print("\n4. The Audit log page")
    total_db = len(events(sf)); failed_db = len([e for e in events(sf) if not e.ok])
    html = adm.get(base + "/audit").text
    check("the header shows the event count and the failed count from the database", f"<b>{total_db}</b> events" in html.replace("\n", "") or re.search(rf"<b>{total_db}</b>\s*events", html) is not None)
    check("the failed count is right and links to the failed-only view", re.search(rf'<a class="afail hot" href="/audit\?[^"]*result=failed">{failed_db} failed</a>', html) is not None)
    check("the table has the columns When, User, Team, Category, Action, Detail, IP, Result", all(f"<th>{c}</th>" in html for c in ("When", "User", "Team", "Category", "Action", "Detail", "IP", "Result")))
    check("a hostile user name is shown as text, never run", "<script>alert(1)</script>" not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html and not re.search(r"<script(?![^>]*\bsrc=)", html))
    body_rows = html.split("<tbody>")[1]
    check("the newest event is at the top and the oldest (the first user created) is below it", body_rows.index("logout") < body_rows.index("user.create") if "user.create" in body_rows else True)
    h2 = adm.get(base + "/audit?category=Approval").text
    check("the category filter shows only that category", set(re.findall(r'<span class="cat">([^<]+)</span>', h2)) == {"Approval"} and "approve_all" in h2)
    h3 = adm.get(base + "/audit?result=failed").text
    check("'failed only' shows no OK rows", 'class="res ok"' not in h3 and 'class="res fail"' in h3)
    h4 = adm.get(base + "/audit?q=FIN1").text
    body4 = h4.split("<tbody>")[1]
    check("search is not case sensitive and finds by user", "fin1" in body4 and "<td>admin1</td>" not in body4)
    h5 = adm.get(base + "/audit?q=chose+Support").text
    check("search looks inside the detail", "chose Support but belongs" in h5)
    log(sf, "tester", "finance", "Security", "probe", "discount 100% done_ok", "127.0.0.1")
    log(sf, "tester", "finance", "Security", "probe", "discount 100X done", "127.0.0.1")
    h6 = adm.get(base + "/audit?q=100%25").text
    check("a % or _ typed in the search is taken literally, not as a wildcard", "100% done_ok" in h6 and "100X done" not in h6)
    today = date.today().isoformat()
    check("the date filter keeps today and drops a past range", "login" in adm.get(base + f"/audit?date_from={today}&date_to={today}").text and "No events match" in adm.get(base + "/audit?date_from=2020-01-01&date_to=2020-01-31").text)
    check("a broken date or page number is ignored, not an error", adm.get(base + "/audit?date_from=notadate&page=abc").status_code == 200)
    for i in range(70):
        log(sf, "bulk", "finance", "Report", "bulk.test", f"event {i}", "127.0.0.1")
    p1, p3 = adm.get(base + "/audit?q=bulk.test").text, adm.get(base + "/audit?q=bulk.test&page=3").text
    check("the list is paged by 30: 70 events make 3 pages, page 3 has 10 rows", p1.count("bulk.test</td>") == 30 and p3.count("bulk.test</td>") == 10 and 'class="pager"' in p1)
    check("a page number past the end shows the last page", adm.get(base + "/audit?q=bulk.test&page=99").text.count("bulk.test</td>") == 10)
    check("the pager keeps the filters", "q=bulk.test&amp;page=2" in p1 or "q=bulk.test&page=2" in p1)

    print("\n5. The CSV download")
    r = adm.get(base + "/audit.csv")
    body = r.content.decode("utf-8-sig")
    lines = body.strip().splitlines()
    check("the CSV downloads with the right header and a dated file name", r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and "audit-log-" in r.headers["content-disposition"] and lines[0] == "When,User,Team,Category,Action,Detail,IP,Result")
    check("the CSV has one line for every event that existed at the download", len(lines) - 1 == len(events(sf)) - 1)
    check("a formula-like user name is neutralised in the CSV", "'=HYPERLINK" in body and ",=HYPERLINK" not in body and '"=HYPERLINK' not in body)
    check("the CSV respects the filters", adm.get(base + "/audit.csv?category=Approval").content.decode("utf-8-sig").count("approve") >= 2 and "login" not in adm.get(base + "/audit.csv?category=Approval").content.decode("utf-8-sig").split("\n", 1)[1])
    check("the download itself is logged with the number of events", any(e.action == "audit.export" and e.username == "admin1" and "event(s)" in e.detail for e in events(sf, category="Report")))

    print("\n6. The log cannot be altered")
    errs = []
    for stmt in ("UPDATE audit_log SET detail='x' WHERE id=1", "DELETE FROM audit_log WHERE id=1", "DELETE FROM audit_log"):
        try:
            with sf() as s:
                s.execute(text(stmt)); s.commit()
            errs.append(None)
        except Exception as e:
            errs.append(str(e))
    check("the database itself refuses UPDATE and DELETE on the audit log", all(e and "append-only" in e for e in errs), str(errs))
    n = len(events(sf))
    log(sf, "x" * 500, "finance\nadmin", "Report", "a" * 200, "line1\nline2\x00end " + "d" * 900, "1.2.3.4" * 20)
    last = events(sf)[-1]
    check("long or hostile text is cut to size and cleaned of line breaks", len(events(sf)) == n + 1 and len(last.username) == 80 and "\n" not in last.role + last.detail and "\x00" not in last.detail and len(last.detail) <= 600 and len(last.action) == 60 and len(last.ip) <= 45)

    class Broken:
        def __call__(self):
            raise RuntimeError("database is down")
    log(Broken(), "u", "finance", "Report", "x")
    check("a failing audit write never raises, so it can never stop the action it describes", True)
    data, cnt = csv_bytes(sf, q="bulk.test")
    check("the query helper counts what it returns", cnt == 70 and query(sf, q="bulk.test")["total"] == 70 and query(sf, q="bulk.test", per_page=30, page=3)["page"] == 3)

    print("\n7. Look")
    css = requests.get(base + "/static/pramaan.css").text
    hexes = {h.lower() for h in re.findall(r"#[0-9a-fA-F]{6}\b", css)}
    check("only the eight theme colours are used", hexes <= PALETTE, str(hexes - PALETTE))
    check("no animation anywhere", not re.search(r"@keyframes|animation:|transition:", css))
    check("every category the pages use is a known category", {e.category for e in events(sf)} <= set(CATEGORIES))
    server.should_exit = True
    print("\nALL TESTS PASSED" if not fails else f"\n{len(fails)} TEST(S) FAILED: " + "; ".join(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

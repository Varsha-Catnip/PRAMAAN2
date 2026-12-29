"""
PRAMAAN Phase 6 test: overdue report, follow-up drafts, the mail sender and the Overdue page, with no Odoo and no Gmail needed.

Run from the project folder:
    python src/phase6_test_overdue.py

Real data comes from data/master_invoices.xlsx; Odoo and Gmail are replaced by test doubles (the mail goes to a fake SMTP server
object, nothing leaves this computer). Checks the ageing maths, the wording, who may be mailed, that the mail is always built on the
server from Odoo's data (not from anything the browser sends), that mail is never sent twice by a double click, and that the password
never appears in a message.
"""
import os
import re
import socket
import smtplib
import sys
import tempfile
import threading
import time
from datetime import date

import pandas as pd
import requests
import uvicorn
from sqlalchemy import select

from phase3_test_engine import check, fails
from pramaan_app import create_app
from pramaan_db import Followup, create_user, get_sessionmaker
from pramaan_llm import ROOT
from pramaan_mail import MailSettings, send_mail
from pramaan_overdue import BUCKETS, bucket_of, build_report, draft_followup, email_problem, fetch_open_invoices, inr_text

TODAY = date(2026, 12, 22)


def master_invoices():
    """The 25 invoices of the master sheet as 'open invoices'. C01-C03 get Gmail-like addresses, C04 a placeholder, C05 none."""
    df = pd.read_excel(os.path.join(ROOT, "data", "master_invoices.xlsx"), sheet_name="Invoices")
    mail = {"C01": "sri.lakshmi.demo@gmail.com", "C02": "kaveri.demo@gmail.com", "C03": "sandal.demo@gmail.com", "C04": "c04.sample@example.com", "C05": ""}
    out = []
    for r in df.itertuples():
        due = pd.to_datetime(r.due_date).date()
        out.append(dict(number=r.invoice_number, customer_id=int(r.customer_code[1:]), customer=r.customer_name, email=mail.get(r.customer_code, "x%s@gmail.com" % r.customer_code),
                        invoice_date=pd.to_datetime(r.invoice_date).date(), due=due, total=float(r.total), balance=float(r.total), days=(TODAY - due).days))
    return out


class FakeOdoo:
    company_id = 7

    def __init__(self):
        self.calls = []

    def search_read(self, model, domain=None, fields=None, limit=None, order=None):
        self.calls.append((model, domain))
        if model == "account.move":
            return [dict(name="INV/2026/00001", partner_id=[3, "Acme Ltd"], invoice_date="2026-07-01", invoice_date_due="2026-07-31", amount_total=1000.0, amount_residual=400.0),
                    dict(name="INV/2026/00002", partner_id=[3, "Acme Ltd"], invoice_date="2026-12-01", invoice_date_due="2027-01-15", amount_total=50.0, amount_residual=50.0)]
        return [dict(id=3, name="Acme Ltd", email="acme@gmail.com")]


class FakeSMTP:
    sent, logins, quit_called = [], [], False

    def __init__(self, host, port):
        FakeSMTP.sent, FakeSMTP.logins, FakeSMTP.quit_called = [], [], False
        self.host, self.port = host, port

    def login(self, user, pw):
        FakeSMTP.logins.append((user, pw))

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)

    def quit(self):
        FakeSMTP.quit_called = True


def main():
    inv = master_invoices()
    print("\n1. Ageing maths")
    check("Indian digit grouping", inr_text(1270772.5) == "12,70,772.50" and inr_text(999) == "999.00" and inr_text(100000) == "1,00,000.00")
    check("bucket edges: 0 not due, 1, 30, 31, 60, 61, 90, 91", [bucket_of(d) for d in (-5, 0, 1, 30, 31, 60, 61, 90, 91)] == ["current", "current", "d1_30", "d1_30", "d31_60", "d31_60", "d61_90", "d61_90", "d90"])
    rep = build_report(inv, TODAY)
    late = [i for i in inv if i["days"] > 0]
    check("only invoices past their due date are chased", rep["late_count"] == len(late) and sum(g["count"] for g in rep["groups"]) == len(late))
    check("the buckets add up to all open money", abs(sum(b["amount"] for b in rep["buckets"]) - sum(i["balance"] for i in inv)) < 0.01)
    check("overdue amount is the sum of the late balances", abs(rep["late_amount"] - sum(i["balance"] for i in late)) < 0.01)
    check("customers are listed oldest first", [g["oldest"] for g in rep["groups"]] == sorted((g["oldest"] for g in rep["groups"]), reverse=True))
    check("each customer's amount is the sum of its invoices", all(abs(g["amount"] - sum(i["balance"] for i in g["invoices"])) < 0.01 for g in rep["groups"]))
    check("the report does not depend on the 'days' a caller passes in (dates decide)", build_report([dict(i, days=0) for i in inv], TODAY)["late_amount"] == rep["late_amount"])
    check("an invoice due today is not late", build_report([dict(inv[0], due=TODAY)], TODAY)["late_count"] == 0)

    print("\n2. Reading Odoo (read only)")
    o = FakeOdoo()
    got = fetch_open_invoices(o, TODAY)
    check("posted customer invoices with a balance, for this company only", ("move_type", "=", "out_invoice") in [tuple(x) for x in o.calls[0][1]] and ["amount_residual", ">", 0] in o.calls[0][1] and ["company_id", "=", 7] in o.calls[0][1])
    check("the balance (not the total) is what is owed", got[0]["balance"] == 400.0 and got[0]["total"] == 1000.0)
    check("the customer's email and the days late are read", got[0]["email"] == "acme@gmail.com" and got[0]["days"] == (TODAY - date(2026, 7, 31)).days and got[1]["days"] < 0)

    print("\n3. Who may be mailed")
    check("a normal address is fine", email_problem("sri@gmail.com") == "")
    check("empty, malformed, line-break and placeholder addresses are refused", all(email_problem(x) for x in ("", "nobody", "a@b", "a@gmail.com\nBcc: x@y.com", "c04.sample@example.com", "x@test")))

    print("\n4. The email wording")
    by = {g["key"]: g for g in rep["groups"]}
    for g in rep["groups"]:
        d = g["draft"]
        assert all(i["number"] in d["body"] for i in g["invoices"])
    check("every invoice number and the total are in the email", all(all(i["number"] in g["draft"]["body"] for i in g["invoices"]) and inr_text(g["amount"]) in g["draft"]["body"] for g in rep["groups"]))
    check("the tone follows the age: friendly up to 30, firm to 60, urgent beyond", {draft_followup(dict(name="A", count=1, amount=1.0, oldest=d, invoices=[dict(number="I", due=TODAY, days=d, balance=1.0)]))["tone"] for d in (10, 45, 99)} == {"friendly", "firm", "urgent"})
    check("the email asks for the UTR and invoice number and has no leftover template marks", all("UTR" in g["draft"]["body"] and not re.search(r"[{}]|None|nan", g["draft"]["body"]) for g in rep["groups"]))
    check("the subject is one line", all("\n" not in g["draft"]["subject"] for g in rep["groups"]))

    print("\n5. The mail sender")
    FakeSMTP.sent = []
    r = send_mail("a@gmail.com", "Hello", "Body", None, MailSettings(pramaan_mail_mode="dry", gmail_user="u@gmail.com", gmail_app_password="pw"), FakeSMTP)
    check("dry mode builds the mail but sends nothing", r["status"] == "DRY" and not FakeSMTP.sent and not FakeSMTP.logins)
    r = send_mail("a@gmail.com", "Hello", "Body", None, MailSettings(pramaan_mail_mode="live", gmail_user="", gmail_app_password=""), FakeSMTP)
    check("live mode without Gmail settings fails clearly and sends nothing", r["status"] == "FAILED" and "GMAIL" in r["detail"] and not FakeSMTP.sent)
    r = send_mail("a@gmail.com", "Hello", "Body", None, MailSettings(pramaan_mail_mode="live", gmail_user="u@gmail.com", gmail_app_password="abcd efgh ijkl mnop"), FakeSMTP)
    m = FakeSMTP.sent[0] if FakeSMTP.sent else None
    check("live mode sends one mail with the right headers", r["status"] == "SENT" and len(FakeSMTP.sent) == 1 and m["To"] == "a@gmail.com" and m["Subject"] == "Hello" and "u@gmail.com" in m["From"])
    check("the app password is used without spaces and the connection is closed", FakeSMTP.logins == [("u@gmail.com", "abcdefghijklmnop")] and FakeSMTP.quit_called)
    r = send_mail("customer@gmail.com", "Hi", "Body", None, MailSettings(pramaan_mail_mode="live", gmail_user="u@gmail.com", gmail_app_password="pw", pramaan_mail_redirect="test@gmail.com"), FakeSMTP)
    m = FakeSMTP.sent[-1]
    check("a redirect sends to the test address only and says who it was meant for", m["To"] == "test@gmail.com" and m["X-PRAMAAN-Intended-To"] == "customer@gmail.com" and "customer@gmail.com" in m.get_content())
    ghost = dict(name="<b>Evil</b> & Co", count=1, amount=5.0, oldest=40, invoices=[dict(number="INV/1", due=TODAY, days=40, balance=5.0)])
    dd = draft_followup(ghost)
    r = send_mail("a@gmail.com", dd["subject"], dd["body"], dd["html"], MailSettings(pramaan_mail_mode="live", gmail_user="u@gmail.com", gmail_app_password="pw"), FakeSMTP)
    m = FakeSMTP.sent[-1]
    check("the mail has a plain-text part and an HTML part with the invoice table", r["status"] == "SENT" and m.is_multipart() and [p.get_content_type() for p in m.iter_parts()] == ["text/plain", "text/html"] and "<table" in m.get_body(("html",)).get_content())
    check("a customer name with HTML in it is escaped in the HTML part", "&lt;b&gt;Evil&lt;/b&gt;" in dd["html"] and "<b>Evil</b>" not in dd["html"])
    n = len(FakeSMTP.sent)
    r1 = send_mail("a@gmail.com\nBcc: evil@x.com", "Hi", "B", None, MailSettings(pramaan_mail_mode="live", gmail_user="u", gmail_app_password="p"), FakeSMTP)
    r2 = send_mail("a@gmail.com", "Hi\nBcc: evil@x.com", "B", None, MailSettings(pramaan_mail_mode="live", gmail_user="u", gmail_app_password="p"), FakeSMTP)
    check("a line break in the recipient or subject is refused (no header injection)", r1["status"] == r2["status"] == "FAILED" and len(FakeSMTP.sent) == n)

    class BadAuth(FakeSMTP):
        def login(self, u, p):
            raise smtplib.SMTPAuthenticationError(535, b"bad creds pw-secret-123")

    class Boom(FakeSMTP):
        def send_message(self, msg):
            raise RuntimeError("connection broke, password pw-secret-123 rejected")

    st = MailSettings(pramaan_mail_mode="live", gmail_user="u@gmail.com", gmail_app_password="pw-secret-123")
    r1 = send_mail("a@gmail.com", "Hi", "B", None, st, BadAuth); r2 = send_mail("a@gmail.com", "Hi", "B", None, st, Boom)
    check("a login failure gives a plain message and never shows the password", r1["status"] == "FAILED" and "app password" in r1["detail"] and "pw-secret-123" not in r1["detail"])
    check("any other failure hides the password too", r2["status"] == "FAILED" and "pw-secret-123" not in r2["detail"])

    import pramaan_mail
    live = MailSettings(pramaan_mail_mode="live", gmail_user="u@gmail.com", gmail_app_password="pw-secret-123")
    real = pramaan_mail._connect
    calls = []

    def cut_then_ok(host, port, use_ssl):
        calls.append((port, use_ssl))
        if port == 587:
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
        return FakeSMTP(host, port)

    pramaan_mail._connect = cut_then_ok
    FakeSMTP.sent = []
    r = send_mail("a@gmail.com", "Hi", "Body", None, live)
    check("if port 587 is cut, the SSL port 465 is tried and the mail goes out once", r["status"] == "SENT" and calls == [(587, False), (465, True)] and len(FakeSMTP.sent) == 1)

    def always_cut(host, port, use_ssl):
        raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed pw-secret-123")

    pramaan_mail._connect = always_cut
    r = send_mail("a@gmail.com", "Hi", "Body", None, live)
    check("if both ports are cut the message explains firewall/antivirus and the check script, with no password", r["status"] == "FAILED" and "587 or 465" in r["detail"] and "firewall" in r["detail"] and "phase6_check_mail" in r["detail"] and "pw-secret-123" not in r["detail"])

    class CutAtSend(FakeSMTP):
        count = 0

        def send_message(self, msg):
            CutAtSend.count += 1
            raise smtplib.SMTPServerDisconnected("dropped while sending")

    pramaan_mail._connect = lambda h, p, u: CutAtSend(h, p)
    r = send_mail("a@gmail.com", "Hi", "Body", None, live)
    check("a failure while sending is not retried, so no customer gets the mail twice", r["status"] == "FAILED" and CutAtSend.count == 1)
    class CutAtLogin(FakeSMTP):
        def login(self, u, p):
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

    pramaan_mail._connect = lambda h, p, u: CutAtLogin(h, p)
    r = send_mail("a@gmail.com", "Hi", "Body", None, live)
    check("when Gmail is reached but drops the connection at login, the message says so (not 'could not connect')", r["status"] == "FAILED" and "while logging in" in r["detail"] and "antivirus" in r["detail"] and "Could not connect" not in r["detail"] and "pw-secret-123" not in r["detail"])
    check("a password pasted with spaces, a non-breaking space or quotes is cleaned", MailSettings(gmail_app_password='"abcd\u00a0efgh ijkl mnop"').password == "abcdefghijklmnop")
    pramaan_mail._connect = real

    print("\n6. The Overdue page and the Send button (over HTTP)")
    tmp = tempfile.mkdtemp(prefix="pramaan_ov_")
    sf = get_sessionmaker(f"sqlite:///{tmp}/t.db")
    create_user(sf, "Varsha", "S3cret-pass!")
    state = {"ms": MailSettings(pramaan_mail_mode="live", gmail_user="u@gmail.com", gmail_app_password="pw"), "invoices": inv, "mails": [], "htmls": [], "mode": "SENT", "boom": False}
    hostile = dict(inv[0], customer="<script>alert(1)</script> Traders", email="a@gmail.com", customer_id=9999, number="INV/2026/09999", due=date(2026, 11, 1), days=51, balance=1.0)

    def invoices():
        if state["boom"]:
            raise RuntimeError("Odoo is down")
        return state["invoices"] + [hostile]

    def mail_sender(to, subject, body, html=None):
        state["mails"].append((to, subject, body))
        state["htmls"].append(html)
        return dict(status=state["mode"], sent_to=to, detail="" if state["mode"] != "FAILED" else "Gmail refused the login.")

    app = create_app(deps_factory=lambda: None, session_factory=sf, checkpoint_path=os.path.join(tmp, "ck.db"), secret="test-secret", post_mode="dry",
                     invoice_provider=invoices, mail_sender=mail_sender, today_provider=lambda: TODAY, mail_settings=lambda: state["ms"])
    s_ = socket.socket(); s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]; s_.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    http = requests.Session()
    csrf_of = lambda html: re.search(r'name="csrf" content="([0-9a-f]+)"', html).group(1)

    r = http.get(base + "/overdue", allow_redirects=False)
    check("the page needs a sign-in", r.status_code == 303 and r.headers["location"] == "/login")
    check("the send API needs a sign-in (401)", http.post(base + "/api/followup/send", json={"customer_key": "c1"}).status_code == 401)
    http.post(base + "/login", data={"username": "Varsha", "password": "S3cret-pass!"}, allow_redirects=False)
    r = http.get(base + "/overdue"); html = r.text; csrf = csrf_of(html); H = {"X-CSRF-Token": csrf}
    check("the page opens", r.status_code == 200 and "Overdue amount" in html and "Ageing" in html and "Follow-ups" in html)
    check("the Overdue link in the navigation is the active one", re.search(r'<a class="on" href="/overdue">', html) is not None)
    total_late = sum(i["balance"] for i in inv if i["days"] > 0) + 1.0
    check("the overdue total on the page matches the data", inr_text(total_late) in html)
    check("one card per late customer", html.count('data-act="send-mail"') + html.count('class="state problem"') == len(rep["groups"]) + 1)
    check("customers without a usable email show why, with no Send button", "placeholder" in html and "no email address" in html.lower())
    check("a hostile customer name is shown as text, not run", "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html)
    check("no inline script on the page", not re.search(r"<script(?![^>]*\bsrc=)", html))
    r = http.post(base + "/api/followup/send", json={"customer_key": "c1"}); check("a send without the CSRF token is refused (403)", r.status_code == 403 and not state["mails"])
    check("a bad customer key is refused (400)", http.post(base + "/api/followup/send", json={"customer_key": "1; DROP"}, headers=H).status_code == 400)
    check("an unknown customer is refused (404)", http.post(base + "/api/followup/send", json={"customer_key": "c424242"}, headers=H).status_code == 404)
    check("a customer with a placeholder email cannot be mailed (422), nothing sent", http.post(base + "/api/followup/send", json={"customer_key": "c4"}, headers=H).status_code == 422 and not state["mails"])
    check("a customer with no email cannot be mailed (422)", http.post(base + "/api/followup/send", json={"customer_key": "c5"}, headers=H).status_code == 422 and not state["mails"])

    want = next(g for g in build_report(state["invoices"] + [hostile], TODAY)["groups"] if g["key"] == "c1")
    r = http.post(base + "/api/followup/send", json={"customer_key": "c1", "email": "evil@x.com", "subject": "pwned", "body": "pwned"}, headers=H)
    check("sending works and says who it went to", r.status_code == 200 and r.json()["status"] == "SENT" and "sri.lakshmi.demo@gmail.com" in r.json()["message"], r.text)
    check("exactly one mail, built on the server: Odoo's address, subject and body, whatever the browser sent",
          len(state["mails"]) == 1 and state["mails"][0] == ("sri.lakshmi.demo@gmail.com", want["draft"]["subject"], want["draft"]["body"]) and state["htmls"][0] == want["draft"]["html"])
    with sf() as s:
        rows = s.execute(select(Followup)).scalars().all()
    check("the follow-up is recorded with who sent it, when, and exactly what was sent", len(rows) == 1 and rows[0].status == "SENT" and rows[0].sent_by == "Varsha" and rows[0].body == want["draft"]["body"] and rows[0].amount == want["amount"])
    r = http.post(base + "/api/followup/send", json={"customer_key": "c1"}, headers=H)
    check("a second click right away is refused (409) and sends nothing", r.status_code == 409 and len(state["mails"]) == 1)
    html = http.get(base + "/overdue").text
    check("the card now says Sent, to whom and by whom, and offers Send again", "Sent</b> to sri.lakshmi.demo@gmail.com" in html and "Send again" in html and "by Varsha" in html)

    state["mode"] = "FAILED"
    r = http.post(base + "/api/followup/send", json={"customer_key": "c2"}, headers=H)
    check("when the mail cannot be sent the error is shown (502) and recorded as FAILED", r.status_code == 502 and "Gmail refused" in r.json()["error"])
    html = http.get(base + "/overdue").text
    check("a failed card shows the failure and still says Send follow-up mail (not Send again)", "Failed</b>" in html and "Send follow-up mail" in html)
    state["mode"] = "DRY"
    r = http.post(base + "/api/followup/send", json={"customer_key": "c3"}, headers=H)
    html = http.get(base + "/overdue").text
    check("a dry run is reported as not sent", r.status_code == 200 and r.json()["status"] == "DRY" and "not sent" in r.json()["message"] and "Checked, not sent" in html)
    state["boom"] = True
    r = http.post(base + "/api/followup/send", json={"customer_key": "c3"}, headers=H); html = http.get(base + "/overdue").text
    check("when Odoo cannot be read nothing is sent and the page explains", r.status_code == 502 and "could not be read from Odoo" in html and len(state["mails"]) == 3)
    state["boom"] = False

    print("\n6b. Dry mode and the test address (so the button works before real emails are in Odoo)")
    state["ms"] = MailSettings(pramaan_mail_mode="dry"); state["mode"] = "DRY"; n0 = len(state["mails"])
    html = http.get(base + "/overdue").text
    check("in dry mode every customer has a Send button and the page says nothing is sent", html.count('data-act="send-mail"') == len(rep["groups"]) + 1 and "Mail mode is dry" in html and 'class="state problem"' not in html)
    r = http.post(base + "/api/followup/send", json={"customer_key": "c4"}, headers=H)
    check("a placeholder address can be dry-run (nothing leaves)", r.status_code == 200 and r.json()["status"] == "DRY" and len(state["mails"]) == n0 + 1)
    state["ms"] = MailSettings(pramaan_mail_mode="live", gmail_user="u@gmail.com", gmail_app_password="pw", pramaan_mail_redirect="test.me@gmail.com"); state["mode"] = "SENT"
    html = http.get(base + "/overdue").text
    check("with a test address every card can send and the page names the test address", html.count('data-act="send-mail"') == len(rep["groups"]) + 1 and "every email goes to test.me@gmail.com" in html)
    r = http.post(base + "/api/followup/send", json={"customer_key": "c5"}, headers=H)
    check("a customer with no email can be sent to the test address", r.status_code == 200 and state["mails"][-1][0] == "(no email in Odoo)")
    state["ms"] = MailSettings(pramaan_mail_mode="live", gmail_user="u@gmail.com", gmail_app_password="pw")
    n1 = len(state["mails"])
    r = http.post(base + "/api/followup/send", json={"customer_key": "c4"}, headers=H)
    check("live mode without a test address still refuses a placeholder (422) and says how to fix it", r.status_code == 422 and "PRAMAAN_MAIL_REDIRECT" in r.json()["error"] and len(state["mails"]) == n1)

    print("\n6c. The Excel report")
    state["ms"] = MailSettings(pramaan_mail_mode="dry")
    r = http.get(base + "/overdue", allow_redirects=False)
    check("the page has the Download Excel report button", "/overdue/report.xlsx" in r.text and "Download Excel report" in r.text)
    anon = requests.get(base + "/overdue/report.xlsx", allow_redirects=False)
    check("the Excel report needs a sign-in", anon.status_code == 303)
    r = http.get(base + "/overdue/report.xlsx")
    check("the Excel report downloads as an .xlsx file", r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats") and "overdue-report-2026-12-22.xlsx" in r.headers["content-disposition"] and r.content[:2] == b"PK")
    import io
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(r.content))
    check("it has the four sheets", wb.sheetnames == ["Summary", "Ageing", "Customers", "Invoices"])
    want_rep = build_report(state["invoices"] + [hostile], TODAY)
    inv_rows = [row for row in wb["Invoices"].iter_rows(min_row=2, values_only=True) if row[0]]
    check("the Invoices sheet lists every late invoice and its balances add up to the overdue amount", len(inv_rows) == want_rep["late_count"] and abs(sum(row[6] for row in inv_rows) - want_rep["late_amount"]) < 0.01)
    summ = {row[0]: row[1] for row in wb["Summary"].iter_rows(min_row=2, values_only=True)}
    check("the Summary sheet matches the page", abs(summ["Overdue amount (INR)"] - want_rep["late_amount"]) < 0.01 and summ["Customers to follow up"] == want_rep["customers"])
    check("the Ageing sheet has the five buckets", [row[0] for row in wb["Ageing"].iter_rows(min_row=2, values_only=True)] == [b[1] for b in BUCKETS])
    evil = dict(inv[0], customer='=HYPERLINK("http://evil","click")', customer_id=7777, number="INV/2026/07777", due=date(2026, 11, 1), days=51, balance=2.0, email="e@gmail.com")
    rep2 = build_report([evil], TODAY)
    from pramaan_overdue import report_workbook
    wb2 = load_workbook(io.BytesIO(report_workbook(rep2)))
    cells = [c for ws in wb2 for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    check("a customer name that looks like a formula is stored as text, never as a formula", cells and all(c.data_type == "s" for c in cells))

    print("\n7. Theme")
    css = http.get(base + "/static/pramaan.css").text
    hexes = {h.lower() for h in re.findall(r"#[0-9a-fA-F]{6}\b", css)}
    PAL = {"#1c1c1c", "#202020", "#5fd34a", "#a4ff1a", "#f1f1ee", "#9b9b96", "#31522c", "#2e4f29"}
    check("the new styles use only the senior's colours", hexes <= PAL, str(hexes - PAL))
    check("no motion was added", not re.search(r"@keyframes|animation:", css))

    server.should_exit = True
    print("\nALL TESTS PASSED" if not fails else f"\n{len(fails)} TEST(S) FAILED: " + "; ".join(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

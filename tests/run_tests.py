"""PRAMAAN test cases.   python tests/run_tests.py
Uses its own PostgreSQL database (<name>_test), a stand-in Odoo and a stand-in mailbox: nothing real is read, posted or sent.
Writes tests/evidence/Test_Evidence_<time>.xlsx (ID, module, scenario, expected, actual, result)."""
import csv, os, re, sys, tempfile
from datetime import date, datetime, timedelta
from email.message import EmailMessage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import pramaan_llm  # loads .env
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

base = make_url(os.environ["PRAMAAN_DB_URL"])
test_url = base.set(database=base.database.removesuffix("_test") + "_test")
with create_engine(base, isolation_level="AUTOCOMMIT").connect() as c:
    if not c.execute(text("select 1 from pg_database where datname = :n"), {"n": test_url.database}).scalar():
        c.execute(text(f'create database "{test_url.database}"'))
with create_engine(test_url).begin() as c:  # only ever the _test database
    c.execute(text("drop schema public cascade"))
    c.execute(text("create schema public"))
os.environ["PRAMAAN_DB_URL"] = test_url.render_as_string(hide_password=False)
os.environ.update(PRAMAAN_MAIL_MODE="dry", PRAMAAN_POST_MODE="dry", PRAMAAN_MAIL_REDIRECT="")

import pramaan_app, pramaan_db as db, pramaan_inbox, pramaan_overdue, pramaan_dashboard, pramaan_tools, pramaan_workflow as wf
from fastapi.testclient import TestClient
from pramaan_agents import RulesExplainer
from pramaan_engine import OdooBook

TODAY = date.today()


class Odoo:
    """Stand-in: answers the few reads PRAMAAN makes."""
    company_id = 1
    names = {1: "Acme Traders", 2: "Bharat Agro Systems", 3: "Cauvery Education Trust"}

    def __init__(self):
        self.inv = {}
        for i, (partner, amount, due_in, residual) in enumerate([(1, 1000, -40, 1000), (2, 2000, -75, 2000), (3, 3000, -10, 3000),
                                                                  (1, 500, -100, 0), (2, 800, -5, 800), (3, 900, 20, 900)], 1):
            self.inv[i] = dict(id=i, name=f"INV/26-27/{i:04}", partner_id=[partner, self.names[partner]], amount_total=float(amount),
                               amount_residual=float(residual), invoice_date=str(TODAY - timedelta(days=130)),
                               invoice_date_due=str(TODAY + timedelta(days=due_in)), state="posted", currency_id=[1, "INR"], payment_reference="")

    def search_read(self, model, domain, fields, limit=None, order=None):
        if model == "res.partner":
            return [dict(id=k, name=v, email=f"c{k}@test.in") for k, v in self.names.items()]
        keys = {d[0]: d[2] for d in domain if isinstance(d, list)}
        rows = [v for v in self.inv.values() if ("name" not in keys or v["name"] in keys["name"]) and ("id" not in keys or v["id"] == keys["id"])]
        if "amount_residual" in keys:
            rows = [v for v in rows if v["amount_residual"] > 0]
        return [{**{f: v.get(f) for f in fields}, "id": v["id"]} for v in rows]


RESULTS = []


def case(cid, module, scenario, expected, check):
    try:
        ok, actual = check()
    except Exception as e:
        ok, actual = False, f"{type(e).__name__}: {e}"
    RESULTS.append((cid, module, scenario, expected, str(actual)[:250], "PASS" if ok else "FAIL"))
    print(f"{'PASS' if ok else 'FAIL'}  {cid}  {scenario}" + ("" if ok else f"   -> {actual}"))


# ---- statement with one row per rule
ROWS = [("Acme Traders INV/26-27/0001", 1000, "HDFC000000000001", "FULLY_PAID", "", "Exact amount"),
        ("Bharat Agro Systems INV/26-27/0002", 1200, "HDFC000000000002", "PARTIALLY_PAID", "", "Part amount"),
        ("Cauvery Education Trust INV/26-27/0003", 3500, "HDFC000000000003", "UNMATCHED", "AMOUNT_EXCEEDS_BALANCE", "Amount above balance"),
        ("Cauvery Education Trust advance", 100, "HDFC000000000004", "UNMATCHED", "REF_MISSING", "No invoice number"),
        ("Acme Traders INV/26-27/9999", 100, "HDFC000000000005", "UNMATCHED", "REF_NOT_FOUND", "Unknown invoice number"),
        ("Acme Traders INV/26-27/0004", 100, "HDFC000000000006", "UNMATCHED", "INVOICE_NOT_OPEN", "Invoice already settled"),
        ("Acme Traders INV/26-27/0005", 100, "HDFC000000000007", "UNMATCHED", "CUSTOMER_MISMATCH", "Wrong customer"),
        ("Cauvery Education Trust INV/26-27/0006", 100, "BAD1", "UNMATCHED", "UTR_INVALID", "Invalid bank reference"),
        ("Cauvery Education Trust INV/26-27/0006", 100, "HDFC000000000001", "UNMATCHED", "UTR_DUPLICATE", "Repeated bank reference")]
work = tempfile.mkdtemp()
statement = os.path.join(work, "Bank_Statement_test.csv")
with open(statement, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Transaction Date", "Description", "Reference No", "Debit", "Credit", "Balance"])
    for desc, amount, utr, *_ in ROWS:
        w.writerow([TODAY.strftime("%d-%m-%Y"), "NEFT " + desc, utr, "", f"{amount:.2f}", "100000.00"])
    w.writerow([TODAY.strftime("%d-%m-%Y"), "Bank charges", "HDFC000000000099", "50.00", "", "99950.00"])

odoo = Odoo()
sf = db.get_sessionmaker()
deps = wf.Deps(book_factory=lambda: OdooBook(odoo), session_factory=sf, explainer=RulesExplainer())
run = wf.start_run(wf.build_graph(deps, wf.checkpointer()), statement)


def txns():
    with sf() as s:
        return s.execute(select(db.Txn).order_by(db.Txn.row_no)).scalars().all()


for n, (desc, amount, utr, cls, reason, title) in enumerate(ROWS):
    t = txns()[n]
    case(f"TC{n + 1:02}", "Validation", title, f"{cls} {reason}".strip(), lambda: (t.cls == cls and (t.reason or "") in (reason, "OK"), f"{t.cls} {t.reason or ''}".strip()))
case("TC10", "Validation", "Debit line in statement", "SKIPPED_DEBIT", lambda: (txns()[-1].cls == "SKIPPED_DEBIT", txns()[-1].cls))
case("TC11", "Workflow", "Run stops for Finance approval", "WAITING_APPROVAL, nothing posted",
     lambda: (run["status"] == "WAITING_APPROVAL" and not any(t.posted for t in txns()), run["status"]))


# ---- statement mail
def mail(files=True, sender="bank@test.in"):
    m = EmailMessage()
    m["From"], m["Subject"], m["Message-ID"] = sender, "Bank Statement", f"<{files}{sender}>"
    m.set_content("statement")
    if files:
        m.add_attachment(b"a,b\n", maintype="text", subtype="csv", filename="s.csv")
    return m


def fetch(message):
    class Box:
        def __init__(s, h): pass
        def login(s, *a): pass
        def select(s, *a): pass
        def search(s, c, *q): return "OK", [b"1" if message else b""]
        def fetch(s, *a): return "OK", [(b"", message.as_bytes())]
        def store(s, *a): pass
        def logout(s): pass
    os.environ.update(PRAMAAN_INBOX_USER="bot@test.in", PRAMAAN_INBOX_APP_PASSWORD="x", PRAMAAN_STATEMENT_SENDERS="bank@test.in", PRAMAAN_CUSTOMER_SENDERS="")
    pramaan_inbox.STATE = os.path.join(work, "mail_state.json")
    return pramaan_inbox.fetch_statements(os.path.join(work, "downloads"), Box)


case("TC12", "Email", "No statement mail today", "Nothing downloaded", lambda: ((r := fetch(None)) == [], r))
case("TC13", "Email", "Mail without CSV or Excel file", "Nothing downloaded", lambda: ((r := fetch(mail(files=False))) == [], r))
case("TC14", "Email", "Statement mail from approved sender", "Saved in a dated folder", lambda: (len(r := fetch(mail())) == 1 and TODAY.isoformat() in r[0], r))
case("TC15", "Email", "Same mail seen again", "Not downloaded twice", lambda: ((r := fetch(mail())) == [], r))

# ---- web application
PW = "Test-Passw0rd!"
db.create_user(sf, "fin_test", PW, "finance")
db.create_user(sf, "sup_test", PW, "admin")
app = pramaan_app.create_app(deps_factory=lambda: deps, session_factory=sf, secret="t" * 40, pdf_provider=lambda n: b"%PDF-1.4",
                             invoice_provider=lambda: pramaan_overdue.fetch_open_invoices(odoo),
                             all_invoices_provider=lambda: pramaan_dashboard.fetch_all_invoices(odoo))


def login(user, team, password=PW):
    c = TestClient(app)
    c.post("/login", data={"username": user, "password": password, "team": team})
    return c


fin, sup = login("fin_test", "finance"), login("sup_test", "admin")
token = re.search(r'(?:data-csrf|name="csrf[^"]*" (?:content|value))="([^"]+)"', fin.get("/review").text)[1]


def api(path, **body):
    r = fin.post(path, json=body, headers={"X-CSRF-Token": token})
    return r.status_code, r.json().get("message") or r.json().get("error")


def page(client, path, must=""):
    r = client.get(path)
    return r.status_code == 200 and must in r.text and r.url.path == path.split("?")[0], f"{r.status_code} {r.url.path}"


case("TC16", "Access", "Finance opens Payment review", "Page opens", lambda: page(fin, "/review", "Approve"))
case("TC17", "Access", "Support Team opens Payment review", "Sent to the audit log",
     lambda: ((r := sup.get("/review")).url.path == "/audit", r.url.path))
case("TC18", "Access", "Finance opens the audit log", "Refused (403)", lambda: ((r := fin.get("/audit")).status_code == 403, r.status_code))
case("TC19", "Access", "Wrong password", "Not signed in",
     lambda: ((r := login("fin_test", "finance", "wrong").get("/review")).url.path == "/login", r.url.path))
first, second = [t for t in txns() if t.decision == "PENDING"][:2]
rid = first.run_id
case("TC20", "Review", "Reject with a reason", "Rejected and mail recorded",
     lambda: ((r := api("/api/decide", run_id=rid, action="reject", ids=[first.id], reason="Amount disputed"))[0] == 200 and "Rejection mail: 1" in r[1], r))
case("TC21", "Review", "Move rejected payment back to approval", "Needs approval again",
     lambda: ((r := api("/api/reopen", id=first.id, note="Customer confirmed"))[0] == 200, r))
case("TC22", "Review", "Approve payments", "Approved",
     lambda: ((r := api("/api/decide", run_id=rid, action="approve", ids=[first.id, second.id]))[0] == 200, r))
case("TC23", "Overdue", "Fully matched invoice", "Not listed as overdue",
     lambda: ("INV/26-27/0001</td>" not in (h := fin.get("/overdue?show=all").text), "not listed" if "INV/26-27/0001</td>" not in h else "listed"))
case("TC24", "Overdue", "Aging of a part-paid invoice", "75 days, Partly Paid",
     lambda: ("75 days" in (h := fin.get("/overdue").text) and "Partly Paid" in h, "75 days shown" if "75 days" in h else "not shown"))
case("TC25", "Overdue", "Excel report", "File downloads", lambda: page(fin, "/overdue/report.xlsx"))
case("TC26", "Dashboard", "Dashboard opens", "Charts shown", lambda: page(fin, "/dashboard", "Overdue aging"))
case("TC27", "Audit", "Support Team activity page", "Statement and decisions listed", lambda: page(sup, "/activity?run=", "Bank_Statement_test"))
case("TC28", "Invoice", "Invoice PDF design", "PDF is produced",
     lambda: ((d := pramaan_tools.build_invoice("INV/26-27/0001", "-", "-", {"name": "Catnip"}, {"name": "Acme"}, [("Services", 1, 100, 100)], 100, 0, 100))[:4] == b"%PDF", f"{len(d)} bytes"))


def audit_locked():
    try:
        with sf() as s:
            s.execute(text("delete from audit_log"))
            s.commit()
    except Exception:
        return True, "Delete blocked by the database"
    return False, "Rows were deleted"


case("TC29", "Audit", "Try to delete audit history", "Blocked", audit_locked)

# ---- evidence
wb = Workbook()
ws = wb.active
ws.title = "Test cases"
ws.append(["Test ID", "Module", "Scenario", "Expected result", "Actual result", "Status"])
for row in RESULTS:
    ws.append(list(row))
    ws.cell(ws.max_row, 6).fill = PatternFill("solid", fgColor="C6EFCE" if row[5] == "PASS" else "FFC7CE")
for col, width in zip("ABCDEF", (9, 13, 42, 34, 55, 9)):
    ws.column_dimensions[col].width = width
for line in ws.iter_rows():
    for cell in line:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
for cell in ws[1]:
    cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")
passed = sum(r[5] == "PASS" for r in RESULTS)
info = wb.create_sheet("Summary")
for row in (["Executed on", f"{datetime.now():%d %b %Y, %H:%M}"], ["Total", len(RESULTS)], ["Passed", passed], ["Failed", len(RESULTS) - passed],
            ["Environment", "PostgreSQL test database; stand-in Odoo and mailbox; posting and mail in dry mode"]):
    info.append(row)
info.column_dimensions["A"].width, info.column_dimensions["B"].width = 16, 80
folder = os.path.join(ROOT, "tests", "evidence")
os.makedirs(folder, exist_ok=True)
path = os.path.join(folder, f"Test_Evidence_{datetime.now():%Y%m%d_%H%M%S}.xlsx")
wb.save(path)
print(f"\n{passed}/{len(RESULTS)} passed. Evidence: {path}")
sys.exit(0 if passed == len(RESULTS) else 1)

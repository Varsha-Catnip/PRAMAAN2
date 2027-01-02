"""Helpers used by manage.py: the invoice PDF design, sample data, a clean start and the mail check."""
import base64, csv, email, glob, imaplib, io, os, random, re, shutil, sys
from datetime import date, datetime, timedelta
from email.utils import parseaddr
from xml.sax.saxutils import escape

import pramaan_llm  # loads .env
import pramaan_inbox as inbox
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import create_engine, text

from odoo_client import OdooError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------- invoice PDF
GREEN, DARK, PALE, GREY = colors.HexColor("#2E7D32"), colors.HexColor("#1B5E20"), colors.HexColor("#EEF7EE"), colors.HexColor("#666666")


def words(n):
    """Whole rupees in words, Indian numbering."""
    one = "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen Sixteen Seventeen Eighteen Nineteen".split()
    ten = "_ _ Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()
    if n < 20:
        return one[n]
    if n < 100:
        return ten[n // 10] + (" " + one[n % 10] if n % 10 else "")
    for size, name in ((10000000, "Crore"), (100000, "Lakh"), (1000, "Thousand"), (100, "Hundred")):
        if n >= size:
            return f"{words(n // size)} {name}" + (" " + words(n % size) if n % size else "")


def inr(v):
    whole, frac = f"{v:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    return (head + "," if head else "") + tail + "." + frac


def build_invoice(number, inv_date, due, seller, buyer, lines, untaxed, tax, total):
    """seller / buyer: dict(name, address, vat, email). lines: [(description, qty, unit price, amount)]. Returns PDF bytes."""
    st = lambda **k: ParagraphStyle("p", **{"fontName": "Helvetica", "fontSize": 10, "leading": 14, **k})
    body, small, right = st(), st(fontSize=9, textColor=GREY), st(alignment=2)
    p = lambda t, s=body: Paragraph(t, s)
    party = lambda d: "<br/>".join(x for x in [f"<b>{escape(d['name'])}</b>", escape(d.get("address") or ""),
                                              f"GSTIN: {escape(d['vat'])}" if d.get("vat") else "", escape(d.get("email") or "")] if x)
    width = A4[0] - 30 * mm
    head = Table([[p(escape(seller["name"]), st(fontName="Helvetica-Bold", fontSize=17, leading=22, textColor=colors.white)),
                   p("TAX INVOICE", st(fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=colors.white, alignment=2))]],
                 colWidths=[width * .6, width * .4], style=[("BACKGROUND", (0, 0), (-1, -1), GREEN), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), 14), ("BOTTOMPADDING", (0, 0), (-1, -1), 14), ("LEFTPADDING", (0, 0), (-1, -1), 12)])
    meta = Table([["Invoice No.", number], ["Invoice Date", inv_date], ["Due Date", due]], colWidths=[28 * mm, 40 * mm],
                 style=[("FONT", (0, 0), (0, -1), "Helvetica-Bold", 10), ("FONT", (1, 0), (1, -1), "Helvetica", 10), ("TEXTCOLOR", (0, 0), (0, -1), DARK),
                        ("BACKGROUND", (0, 0), (-1, -1), PALE), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)])
    title = st(fontName="Helvetica-Bold", textColor=GREEN, spaceAfter=4)
    parties = Table([[[p("BILL TO", title), p(party(buyer))], meta]], colWidths=[width - 70 * mm, 70 * mm],
                    style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)])
    white = st(fontName="Helvetica-Bold", textColor=colors.white)
    rows = [[p("#", white), p("Description", white), p("Qty", white), p("Rate (INR)", white), p("Amount (INR)", white)]]
    rows += [[str(i), p(escape(d)), f"{q:g}", inr(rate), inr(amt)] for i, (d, q, rate, amt) in enumerate(lines, 1)]
    items = Table(rows, colWidths=[10 * mm, width - 96 * mm, 16 * mm, 32 * mm, 38 * mm], repeatRows=1,
                  style=[("BACKGROUND", (0, 0), (-1, 0), DARK), ("GRID", (0, 0), (-1, -1), .5, colors.HexColor("#C8DCC8")),
                         ("ALIGN", (2, 1), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                         ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)])
    totals = Table([["Subtotal", inr(untaxed)], ["Tax", inr(tax)], ["Total (INR)", inr(total)]], colWidths=[38 * mm, 38 * mm], hAlign="RIGHT",
                   style=[("ALIGN", (1, 0), (1, -1), "RIGHT"), ("BACKGROUND", (0, 2), (-1, 2), GREEN), ("TEXTCOLOR", (0, 2), (-1, 2), colors.white),
                          ("FONT", (0, 2), (-1, 2), "Helvetica-Bold", 11), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)])
    paise = int(round(total * 100)) % 100
    said = f"Rupees {words(int(round(total * 100)) // 100)}" + (f" and {words(paise)} Paise" if paise else "") + " Only"
    story = [head, Spacer(1, 8 * mm), parties, Spacer(1, 8 * mm), items, Spacer(1, 3 * mm), totals, Spacer(1, 5 * mm),
             p(f"<b>Amount in words:</b> {said}"), Spacer(1, 8 * mm), p("PAYMENT INSTRUCTIONS", title),
             p(f"Please pay by {due}. Quote invoice number <b>{escape(number)}</b> as the payment reference and share the UTR with us."),
             Spacer(1, 18 * mm), p(f"For {escape(seller['name'])}<br/><br/><br/>Authorised Signatory", right), Spacer(1, 10 * mm),
             p("This is a computer-generated invoice.", small)]
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=12 * mm, bottomMargin=12 * mm, title=number).build(story)
    return out.getvalue()


FIELDS = ["name", "street", "city", "zip", "vat", "email"]


def party(row):
    return dict(name=row["name"], vat=row.get("vat") or "", email=row.get("email") or "",
                address=", ".join(x for x in (row.get("street"), row.get("city"), row.get("zip")) if x))


def attach_new_pdf(odoo, move_id):
    inv = odoo.search_read("account.move", [["id", "=", move_id]], ["name", "partner_id", "invoice_date", "invoice_date_due",
                                                                    "amount_untaxed", "amount_tax", "amount_total"])[0]
    seller = party(odoo.search_read("res.company", [["id", "=", odoo.company_id]], FIELDS)[0])
    buyer = party(odoo.search_read("res.partner", [["id", "=", inv["partner_id"][0]]], FIELDS)[0])
    lines = [(r["name"] or "Services", r["quantity"], r["price_unit"], r["price_subtotal"]) for r in odoo.search_read(
        "account.move.line", [["move_id", "=", move_id], ["display_type", "=", "product"]], ["name", "quantity", "price_unit", "price_subtotal"])]
    day = lambda d: date.fromisoformat(d).strftime("%d %b %Y") if d else "-"
    data = build_invoice(inv["name"], day(inv["invoice_date"]), day(inv["invoice_date_due"]), seller, buyer, lines,
                         inv["amount_untaxed"], inv["amount_tax"], inv["amount_total"])
    old = odoo.search_read("ir.attachment", [["res_model", "=", "account.move"], ["res_id", "=", move_id], ["mimetype", "=", "application/pdf"]], ["name"])
    odoo.create("ir.attachment", {"name": inv["name"].replace("/", "_") + ".pdf", "type": "binary", "mimetype": "application/pdf",
                                  "res_model": "account.move", "res_id": move_id, "datas": base64.b64encode(data).decode()})
    if old:
        odoo.call("ir.attachment", "unlink", ids=[a["id"] for a in old])
    return inv["name"]


# ---------------------------------------------------------------- sample data and clean start
def remove_from_odoo(odoo):
    """Payments first, then invoices, newest first. Returns what Odoo refused to delete."""
    left = []
    for model, domain, to_draft in (
            ("account.payment", [["partner_type", "=", "customer"]], "action_draft"),
            ("account.move", [["move_type", "=", "out_invoice"]], "button_draft")):
        rows = odoo.search_read(model, domain + [["company_id", "=", odoo.company_id]], ["name", "state"], order="id desc")
        print(f"Removing {len(rows)} records from {model} ...")
        for r in rows:
            try:
                if r["state"] != "draft":
                    odoo.call(model, to_draft, ids=[r["id"]])
                odoo.call(model, "unlink", ids=[r["id"]])
            except OdooError as e:
                left.append(f"{r['name']}: {str(e).splitlines()[-1]}")
    return left


def clear_pramaan():
    url = os.getenv("PRAMAAN_DB_URL", "")
    if not url.startswith("postgresql"):
        sys.exit("PRAMAAN_DB_URL must point to PostgreSQL.")
    with create_engine(url).begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    for folder in ("data/inbox", "data/archive", "downloads", "new_statements", "robot/evidence"):
        shutil.rmtree(os.path.join(ROOT, folder), ignore_errors=True)
        os.makedirs(os.path.join(ROOT, folder))
    for name in ("mail_state.json",):
        for f in glob.glob(os.path.join(ROOT, "data", name)):
            os.remove(f)


def customers(odoo):
    found = odoo.search_read("res.partner", [["customer_rank", ">", 0], ["email", "!=", False]], ["name"], limit=10)
    if not found:
        sys.exit("Odoo has no customers with an email address. Add some first.")
    return found


def create_data(odoo, people, today=None):
    today = today or date.today()
    people = random.sample(people, len(people))  # shuffled copy
    made = []
    for n, pays in enumerate(["full"] * 4 + ["part"] * 3 + ["none"] * 2 + ["over"]):
        amount = random.randrange(10000, 85001, 500)
        late = random.randint(5, 120)
        p = people[n % len(people)]
        due = today - timedelta(days=late)
        inv_date = due - timedelta(days=30)
        mid = odoo.create("account.move", {"move_type": "out_invoice", "partner_id": p["id"], "company_id": odoo.company_id,
                                           "invoice_date": str(inv_date), "invoice_date_due": str(due),
                                           "invoice_line_ids": [[0, 0, {"name": "Software services", "quantity": 1,
                                                                        "price_unit": float(amount), "tax_ids": [[6, 0, []]]}]]})
        odoo.call("account.move", "action_post", ids=[mid])
        inv = odoo.search_read("account.move", [["id", "=", mid]], ["name", "amount_total"])[0]
        attach_new_pdf(odoo, mid)
        made.append((inv["name"], p["name"], float(inv["amount_total"]), pays))
        print("Created", inv["name"], p["name"], amount)
    return made


def write_statement(made, today=None):
    today = today or date.today()
    rows = []
    for number, name, total, pays in made:
        if pays == "full":
            rows.append((f"NEFT {name} {number}", "", total))
        elif pays == "part":
            rows.append((f"NEFT {name} {number}", "", round(total * random.uniform(0.4, 0.8), 2)))
        elif pays == "over":
            rows.append((f"NEFT {name} {number}", "", total + random.randrange(500, 10001, 500)))
    rows += [(f"IMPS {made[7][1]} advance payment", "", float(random.randrange(2000, 20001, 500))),
             (f"NEFT {made[8][1]} INV/{today.year}/99999", "", float(random.randrange(5000, 30001, 500))),
             ("Bank service charges", 295.0, "")]
    folder = os.path.join(ROOT, "new_statements")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"Bank_Statement_{datetime.now():%Y%m%d_%H%M%S}.csv")
    balance = float(random.randrange(200000, 900001, 500))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Transaction Date", "Description", "Reference No", "Debit", "Credit", "Balance"])
        for desc, debit, credit in rows:
            balance += (credit or 0) - (debit or 0)
            utr = "HDFC" + "".join(random.choice("0123456789") for _ in range(12))
            w.writerow([today.strftime("%d-%m-%Y"), desc, utr, debit and f"{debit:.2f}", credit and f"{credit:.2f}", f"{balance:.2f}"])
    return path


# ---------------------------------------------------------------- mail check
def why_mail():
    """Prints why each of today's mails is or is not picked up. Changes nothing."""
    user = (os.getenv("PRAMAAN_INBOX_USER") or os.getenv("GMAIL_USER", "")).strip()
    password = re.sub(r"\s", "", os.getenv("PRAMAAN_INBOX_APP_PASSWORD") or os.getenv("GMAIL_APP_PASSWORD", ""))
    senders = inbox._senders("PRAMAAN_STATEMENT_SENDERS")
    subject = os.getenv("PRAMAAN_STATEMENT_SUBJECT", "").strip() or "Bank Statement"
    done = inbox._state()["statements"]
    print(f"Mailbox: {user}\nAccepted senders: {senders}\nSubject must contain: {subject}\n")
    today = date.today()
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[today.month - 1]
    box = imaplib.IMAP4_SSL(os.getenv("PRAMAAN_IMAP_HOST", "imap.gmail.com"))
    box.login(user, password)
    for folder in ("INBOX", '"[Gmail]/Spam"'):
        if box.select(folder, readonly=True)[0] != "OK":
            continue
        nums = box.search(None, "SINCE", f"{today.day:02d}-{month}-{today.year}")[1][0].split()[-10:]
        print(f"{folder}: {len(nums)} mail(s) today (newest 10 shown)")
        for num in nums:
            data = box.fetch(num, "(FLAGS BODY.PEEK[])")[1]
            msg = email.message_from_bytes(data[0][1])
            seen = b"\\Seen" in b" ".join(x[0] if isinstance(x, tuple) else x for x in data)
            sender = parseaddr(msg.get("From", ""))[1].lower()
            title = str(email.header.make_header(email.header.decode_header(msg.get("Subject", ""))))
            files = [name for _n, name, _d in inbox._attachments(msg)]
            why = []
            if folder != "INBOX": why.append("it is in Spam: mark it Not spam")
            if sender not in senders: why.append(f"sender {sender} is not in PRAMAAN_STATEMENT_SENDERS")
            if subject.lower() not in title.lower(): why.append("subject does not match")
            if not files: why.append("no CSV/XLSX attachment")
            if msg.get("Message-ID") in done: why.append("already downloaded")
            elif seen: why.append("already READ (opened, or sent from this same account)")
            print(f"  '{title}' from {sender} {files}\n     -> " + ("; ".join(why) or "OK, will be picked up on the next run"))
    box.logout()

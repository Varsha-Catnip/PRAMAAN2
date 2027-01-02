"""
PRAMAAN Phase 6: the overdue invoice report and the follow-up email drafts.

Reads open customer invoices from Odoo (read only), groups them by ageing bucket and by customer, and writes the
follow-up email for each late customer. The wording comes from fixed templates: the tone (friendly, firm, urgent)
depends on how late the oldest invoice is. Nothing here sends mail or writes to Odoo.
"""
import html as _html
import re
from datetime import date, datetime

BUCKETS = [("current", "Not yet due", None, 0), ("d1_30", "1 to 30 days", 1, 30), ("d31_60", "31 to 60 days", 31, 60),
           ("d61_90", "61 to 90 days", 61, 90), ("d90", "Over 90 days", 91, None)]
PLACEHOLDER_DOMAINS = {"example.com", "example.org", "example.net", "invalid", "test", "localhost"}
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-']+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")


def inr_text(x):
    """Indian digit grouping, two decimals: 1270772.5 -> 12,70,772.50"""
    whole, frac = f"{abs(float(x)):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts) + "," + tail
    return ("-" if float(x) < 0 else "") + whole + "." + frac


def _d(v):
    if not v:
        return None
    if isinstance(v, date):
        return v
    return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()


def bucket_of(days):
    """Ageing bucket key for a number of days overdue (0 or less = not yet due)."""
    for key, _label, lo, hi in BUCKETS:
        if days <= 0 and key == "current":
            return key
        if lo is not None and days >= lo and (hi is None or days <= hi):
            return key
    return "current"


def payment_status(total, balance):
    """Fully Paid: nothing left. Partly Paid: something received. Unmatched: no payment matched to the invoice yet."""
    if balance <= 0.005:
        return "Fully Paid"
    return "Partly Paid" if balance < total - 0.005 else "Unmatched"


def matched_payments(sf):
    """Money already matched to an invoice by PRAMAAN but not yet posted to Odoo: {invoice number: amount}. Rejected matches do not count."""
    from sqlalchemy import select
    from pramaan_db import Txn
    out = {}
    with sf() as s:
        q = select(Txn).where(Txn.cls.in_(("FULLY_PAID", "PARTIALLY_PAID")), Txn.decision != "REJECTED", Txn.posted.is_(False))
        for t in s.execute(q).scalars():
            out[t.invoice] = out.get(t.invoice, 0.0) + float(t.credit or 0)
    return out


def apply_matched(invoices, matched):
    return [dict(i, balance=round(max(i["balance"] - matched.get(i["number"], 0), 0), 2)) for i in invoices]


def email_problem(email):
    """'' when the address can be used, otherwise the reason it cannot."""
    e = (email or "").strip()
    if not e:
        return "The customer has no email address in Odoo."
    if "\n" in e or "\r" in e or not EMAIL_RE.match(e):
        return "The email address in Odoo is not valid."
    if e.rsplit("@", 1)[1].lower() in PLACEHOLDER_DOMAINS:
        return "The email address in Odoo is a placeholder. Put the sample Gmail address on the customer in Odoo."
    return ""


def fetch_open_invoices(odoo, today=None):
    """Every posted customer invoice that still has a balance, with the customer's email. Read only."""
    today = today or date.today()
    dom = [["move_type", "=", "out_invoice"], ["state", "=", "posted"], ["amount_residual", ">", 0]]
    if getattr(odoo, "company_id", None):
        dom.append(["company_id", "=", odoo.company_id])
    rows = odoo.search_read("account.move", dom, ["name", "partner_id", "invoice_date", "invoice_date_due", "amount_total", "amount_residual"],
                            order="invoice_date_due asc, name asc")
    pids = sorted({r["partner_id"][0] for r in rows if r.get("partner_id")})
    emails = {}
    if pids:
        for p in odoo.search_read("res.partner", [["id", "in", pids]], ["name", "email"]):
            emails[p["id"]] = (p.get("email") or "").strip()
    out = []
    for r in rows:
        if not r.get("partner_id"):
            continue
        due = _d(r.get("invoice_date_due")) or _d(r.get("invoice_date"))
        out.append(dict(number=r["name"], customer_id=r["partner_id"][0], customer=r["partner_id"][1], email=emails.get(r["partner_id"][0], ""),
                        invoice_date=_d(r.get("invoice_date")), due=due, total=float(r["amount_total"] or 0), balance=float(r["amount_residual"] or 0),
                        days=(today - due).days if due else 0))
    return out


def build_report(invoices, today=None, matched=None):
    """Ageing buckets, headline numbers and one group per late customer (oldest first). Only invoices past their due date are chased."""
    today = today or date.today()
    invoices = apply_matched(invoices, matched or {})
    settled = [i for i in invoices if i["balance"] <= 0.005]
    invoices = [i for i in invoices if i["balance"] > 0.005]
    inv = [dict(i, days=(today - i["due"]).days if i.get("due") else i.get("days", 0)) for i in invoices]
    late = [i for i in inv if i["days"] > 0]
    for i in late:
        i["status"] = payment_status(i["total"], i["balance"])
        i["bucket_key"] = bucket_of(i["days"])
    table = sorted(late, key=lambda i: (-i["days"], i["number"]))
    total_late = sum(i["balance"] for i in late)
    buckets = []
    for key, label, _lo, _hi in BUCKETS:
        items = [i for i in inv if bucket_of(i["days"]) == key]
        amt = sum(i["balance"] for i in items)
        buckets.append(dict(key=key, label=label, count=len(items), amount=round(amt, 2),
                            pct=round(100 * amt / total_late) if (total_late and key != "current") else 0))
    groups = {}
    for i in late:
        g = groups.setdefault(i["customer_id"], dict(key=f"c{i['customer_id']}", name=i["customer"], email=i["email"], invoices=[]))
        g["invoices"].append(i)
    out = []
    for g in groups.values():
        g["invoices"].sort(key=lambda x: (-x["days"], x["number"]))
        g["count"] = len(g["invoices"])
        g["amount"] = round(sum(x["balance"] for x in g["invoices"]), 2)
        g["oldest"] = g["invoices"][0]["days"]
        g["bucket"] = next(b[1] for b in BUCKETS if b[0] == bucket_of(g["oldest"]))
        g["email_problem"] = email_problem(g["email"])
        g["draft"] = draft_followup(g, today)
        out.append(g)
    out.sort(key=lambda g: (-g["oldest"], -g["amount"], g["name"]))
    return dict(today=today, settled=len(settled), rows=table, buckets=buckets, groups=out, late_count=len(late), late_amount=round(total_late, 2),
                customers=len(out), oldest=max((i["days"] for i in late), default=0),
                not_due_amount=round(sum(i["balance"] for i in inv if i["days"] <= 0), 2))


def tone_for(days):
    return "friendly" if days <= 30 else "firm" if days <= 60 else "urgent"


def draft_followup(g, today=None, company="Catnip Infotech Private Limited"):
    """The follow-up email for one customer group: subject, body (plain text) and tone."""
    n, total, tone = g["count"], g["amount"], tone_for(g["oldest"])
    what = "invoice" if n == 1 else f"{n} invoices"
    subject = f"Outstanding {'invoice' if n == 1 else 'invoices'}: INR {inr_text(total)} due | {company}"
    ask = {"friendly": "We request you to arrange the payment at your earliest convenience.",
           "firm": "We request you to arrange the payment within seven days.",
           "urgent": "As the amount has been outstanding for a considerable period, we request you to arrange the payment immediately or confirm the expected payment date."}[tone]
    opening = (f"This is with reference to the {'invoice' if n == 1 else 'invoices'} listed below, which {'is' if n == 1 else 'are'} outstanding beyond the due date as per our records. "
               f"{ask} A copy of {'the invoice' if n == 1 else 'each invoice'} is attached for your reference.")
    w = max(len(i["number"]) for i in g["invoices"])
    lines = [f"{'Invoice'.ljust(w)}  {'Due date':<12}  {'Aging':>9}  {'Balance (INR)':>15}"]
    for i in g["invoices"]:
        lines.append(f"{i['number'].ljust(w)}  {i['due'].strftime('%d %b %Y') if i['due'] else '-':<12}  {i['days']:>9}  {inr_text(i['balance']):>15}")
    lines.append(f"{'Total'.ljust(w)}  {'':<12}  {'':>9}  {inr_text(total):>15}")
    para1 = "Kindly quote the invoice number as the payment reference and share the UTR once the payment is made. If it has already been made, please share the payment details."
    para2 = "For any clarification regarding the above, please reply to this email."
    body = f"Dear {g['name']},\n\n{opening}\n\n" + "\n".join(lines) + f"\n\n{para1}\n{para2}\n\nYours sincerely,\nAccounts Receivable Team\n{company}\n"
    e = _html.escape
    th = "padding:6px 12px;border:1px solid #cccccc;background:#f2f2f2;text-align:%s"
    td = "padding:6px 12px;border:1px solid #cccccc;text-align:%s"
    rows = "".join(f"<tr><td style=\"{td % 'left'}\">{e(i['number'])}</td><td style=\"{td % 'left'}\">{e(i['due'].strftime('%d %b %Y') if i['due'] else '-')}</td>"
                   f"<td style=\"{td % 'right'}\">{i['days']}</td><td style=\"{td % 'right'}\">{inr_text(i['balance'])}</td></tr>" for i in g["invoices"])
    html = (f"<div style=\"font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#222222\"><p>Dear {e(g['name'])},</p><p>{e(opening)}</p>"
            f"<table style=\"border-collapse:collapse\"><tr><th style=\"{th % 'left'}\">Invoice</th><th style=\"{th % 'left'}\">Due date</th><th style=\"{th % 'right'}\">Days overdue</th>"
            f"<th style=\"{th % 'right'}\">Balance (INR)</th></tr>{rows}<tr><td colspan=\"3\" style=\"{td % 'right'}\"><b>Total</b></td><td style=\"{td % 'right'}\"><b>{inr_text(total)}</b></td></tr></table>"
            f"<p>{e(para1)}<br>{e(para2)}</p><p>Yours sincerely,<br>Accounts Receivable Team<br>{e(company)}</p></div>")
    return dict(subject=subject, body=body, html=html, tone=tone)


def report_workbook(rep, company="Catnip Infotech Private Limited"):
    """The overdue report as an Excel file (bytes): Summary, Ageing, Customers and Invoices sheets. Text cells are always stored as text,
    so a customer name that starts with = + - or @ can never run as a formula when the file is opened."""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    head_font, head_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="2E4F29")
    money = "#,##0.00"

    def sheet(ws, title, header, rows, widths, money_cols=()):
        ws.title = title
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill, c.alignment = head_font, head_fill, Alignment(horizontal="center", vertical="center")
        for r in rows:
            ws.append(list(r))
        for row in ws.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value, str):
                    c.data_type = "s"
                if c.column in money_cols:
                    c.number_format = money
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[chr(64 + i)].width = w
        ws.freeze_panes = "A2"

    sheet(wb.active, "Summary", ["Item", "Value"], [
        ("Company", company), ("Report date", rep["today"].strftime("%d %b %Y")), ("Overdue amount (INR)", rep["late_amount"]),
        ("Overdue invoices", rep["late_count"]), ("Customers to follow up", rep["customers"]), ("Oldest invoice (aging, days)", rep["oldest"]),
        ("Not yet due (INR)", rep["not_due_amount"])], [30, 34], money_cols=(2,))
    sheet(wb.create_sheet(), "Ageing", ["Bucket", "Invoices", "Balance (INR)"], [(b["label"], b["count"], b["amount"]) for b in rep["buckets"]], [22, 12, 18], money_cols=(3,))
    day = lambda d: d.strftime("%d %b %Y") if d else ""
    sheet(wb.create_sheet(), "Overdue invoices", ["INVOICE NO.", "VENDOR NAME", "DUE DATE", "INVOICE AMOUNT (INR)", "INVOICE DUE AMOUNT (INR)", "AGING (DAYS)", "PAYMENT STATUS"],
          [(i["number"], i["customer"], day(i["due"]), i["total"], i["balance"], i["days"], i["status"]) for i in rep["rows"]], [18, 34, 14, 24, 28, 14, 18], money_cols=(4, 5))
    sheet(wb.create_sheet(), "Follow-ups", ["VENDOR NAME", "EMAIL", "INVOICES", "PAYMENT STATUS", "DUE AMOUNT (INR)", "AGING (DAYS)", "LAST FOLLOW-UP"],
          [(g["name"], g["email"], ", ".join(i["number"] for i in g["invoices"]), ", ".join(f"{i['number']}: {i['status']}" for i in g["invoices"]),
            g["amount"], g["oldest"], g.get("last", "Not sent")) for g in rep["groups"]], [34, 30, 50, 70, 20, 14, 30], money_cols=(5,))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

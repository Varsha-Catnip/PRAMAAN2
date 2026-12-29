"""
PRAMAAN Phase 1, step 1+2: make 25 fictional sample invoice IMAGES and the MASTER SHEET.

Run from the project folder:
    python src/phase1_make_invoices.py

Creates
    data/invoice_images/INV_2026_00001.png ... (one image per invoice)
    data/master_invoices.xlsx   (sheets: Invoices, Lines, Customers)

All customers, GSTINs, bank details and e-mails are FICTIONAL sample data.
Change SELLER below to match your Odoo company, then run again if you want.
The script is repeatable: same seed, same invoices every time.
"""
import os
import random
from datetime import date, timedelta

import pandas as pd
from PIL import Image, ImageDraw, ImageFont

# ------------------------------------------------------------------ settings
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG_DIR = os.path.join(ROOT, "data", "invoice_images")
MASTER = os.path.join(ROOT, "data", "master_invoices.xlsx")

SELLER = {
    "name": "Catnip Infotech",
    "address": "No. 12, Technology Park Road, Bengaluru, Karnataka 560001",
    "gstin": "29ABCDE1234F1ZW",          # the GSTIN set in your Odoo company
    "state": "Karnataka", "state_code": "29",
    "email": "accounts@catnipinfotech.example",
    "bank": "Demo Bank of India, Bengaluru Branch",
    "account": "000123456789", "ifsc": "DEMO0000123",
}
N_INVOICES = 25
SEED = 2026
TODAY = date(2026, 12, 16)

_GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def with_gstin_checksum(first14: str) -> str:
    """GSTIN = 14 characters + 1 check character (same rule Odoo's India accounting validates)."""
    total = 0
    for i, ch in enumerate(first14):
        p = _GST_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return first14 + _GST_CHARS[(36 - total % 36) % 36]


CUSTOMERS = [
    # code, name, city, state, state code, gstin, e-mail (placeholder, replace with real sample Gmail later)
    ("C01", "Sri Lakshmi Traders", "Mysuru", "Karnataka", "29", with_gstin_checksum("29AABFS2345K1Z")),
    ("C02", "Kaveri Digital Solutions Pvt Ltd", "Bengaluru", "Karnataka", "29", with_gstin_checksum("29AACCK3456L1Z")),
    ("C03", "Mysore Sandal Crafts LLP", "Mysuru", "Karnataka", "29", with_gstin_checksum("29AAFFM4567M1Z")),
    ("C04", "Bharat Agro Systems Pvt Ltd", "Hyderabad", "Telangana", "36", with_gstin_checksum("36AABCB5678N1Z")),
    ("C05", "Nilgiri Healthcare Services", "Coimbatore", "Tamil Nadu", "33", with_gstin_checksum("33AAGFN6789P1Z")),
    ("C06", "Malabar Logistics Pvt Ltd", "Kochi", "Kerala", "32", with_gstin_checksum("32AACCM7890Q1Z")),
    ("C07", "Deccan Precision Tools", "Pune", "Maharashtra", "27", with_gstin_checksum("27AAHFD8901R1Z")),
    ("C08", "Aarav Retail Ventures", "Mumbai", "Maharashtra", "27", with_gstin_checksum("27AAJFA9012S1Z")),
    ("C09", "Cauvery Education Trust", "Mangaluru", "Karnataka", "29", with_gstin_checksum("29AAATC0123T1Z")),
    ("C10", "Rajdhani Software Hub", "New Delhi", "Delhi", "07", with_gstin_checksum("07AAKCR1234U1Z")),
]

# description, HSN/SAC, unit price (whole rupees), GST rate %
CATALOG = [
    ("Odoo ERP implementation services", "998314", 45000, 18),
    ("Annual maintenance contract", "998313", 30000, 18),
    ("Cloud hosting (per month)", "998315", 8000, 18),
    ("Software licence (per user)", "997331", 6500, 18),
    ("RPA bot development", "998314", 55000, 18),
    ("Data migration services", "998314", 25000, 18),
    ("Training session (per day)", "999293", 12000, 18),
    ("Laptop 14 inch business class", "847130", 52000, 18),
    ("Barcode scanner (handheld)", "847330", 9500, 18),
    ("Network switch 24 port", "851762", 14000, 18),
    ("Printed user manuals (set)", "490110", 2500, 5),
    ("Computer stationery pack", "482010", 3000, 12),
]


# ------------------------------------------------------------------ helpers
def amount_in_words(n: int) -> str:
    ones = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven",
            "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def below100(x):
        return ones[x] if x < 20 else tens[x // 10] + (" " + ones[x % 10] if x % 10 else "")

    def below1000(x):
        s = ""
        if x >= 100:
            s += ones[x // 100] + " Hundred"
            x %= 100
            if x:
                s += " "
        return s + (below100(x) if x else "")

    if n == 0:
        return "Zero"
    parts = []
    for div, name in ((10000000, "Crore"), (100000, "Lakh"), (1000, "Thousand")):
        if n >= div:
            parts.append(below1000(n // div) + " " + name)
            n %= div
    if n:
        parts.append(below1000(n))
    return " ".join(parts)


def inr(x) -> str:
    """Indian digit grouping: 1,23,456.00"""
    s = f"{x:.2f}"
    whole, dec = s.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{whole}.{dec}"


def find_font(bold=False):
    names = (["arialbd.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"] if bold
             else ["arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"])
    folders = ["C:/Windows/Fonts", "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/dejavu",
               "/Library/Fonts", "/System/Library/Fonts/Supplemental"]
    for n in names:
        for f in folders:
            p = os.path.join(f, n)
            if os.path.exists(p):
                return p
    raise SystemExit("No usable font found. Install Arial or Liberation Sans.")


FONT_R, FONT_B = find_font(False), find_font(True)


def F(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT_R, size)


# ------------------------------------------------------------------ build the data
def build_data():
    rnd = random.Random(SEED)
    start, end = date(2026, 7, 1), date(2026, 12, 10)
    span = (end - start).days
    dates = sorted(start + timedelta(days=rnd.randint(0, span)) for _ in range(N_INVOICES))
    invoices, lines = [], []
    for i, d in enumerate(dates, start=1):
        cust = CUSTOMERS[(i * 3 + rnd.randint(0, 9)) % len(CUSTOMERS)]
        code, cname, city, state, scode, cgstin = cust
        terms = rnd.choice([15, 30, 30, 45])
        due = d + timedelta(days=terms)
        number = f"INV/2026/{i:05d}"
        rate = rnd.choice([18, 18, 18, 18, 12, 5])
        pool = [c for c in CATALOG if c[3] == rate] or [c for c in CATALOG if c[3] == 18]
        rate = pool[0][3]
        chosen = rnd.sample(pool, k=min(len(pool), rnd.randint(1, 3)))
        subtotal = 0
        for n, (desc, hsn, price, r) in enumerate(chosen, start=1):
            qty = rnd.randint(1, 5) if price < 20000 else rnd.randint(1, 2)
            amt = qty * price
            subtotal += amt
            lines.append(dict(invoice_number=number, line_no=n, description=desc, hsn_sac=hsn,
                              quantity=qty, unit_price=price, gst_rate=r, line_amount=amt))
        intra = scode == SELLER["state_code"]
        tax_total = subtotal * rate / 100
        cgst = sgst = tax_total / 2 if intra else 0.0
        igst = 0.0 if intra else tax_total
        total = subtotal + tax_total
        invoices.append(dict(
            invoice_number=number, invoice_date=d, due_date=due, payment_terms_days=terms,
            customer_code=code, customer_name=cname, customer_city=city, customer_state=state,
            customer_gstin=cgstin, place_of_supply=f"{state} ({scode})",
            subtotal=float(subtotal), gst_rate=rate, cgst=cgst, sgst=sgst, igst=igst,
            total=float(total), currency="INR", payment_reference=number,
            image_file=number.replace("/", "_") + ".png"))
    return invoices, lines


# ------------------------------------------------------------------ draw one invoice image
GREEN = (30, 90, 60)
INK = (25, 25, 30)
GREY = (110, 110, 115)
LIGHT = (238, 243, 240)


def draw_invoice(inv, inv_lines, path):
    W, H = 1240, 1754
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    M = 70

    # header
    d.rectangle([0, 0, W, 170], fill=GREEN)
    d.text((M, 42), SELLER["name"].upper(), font=F(46, True), fill=(255, 255, 255))
    d.text((M, 104), "Enterprise software and IT services", font=F(22), fill=(210, 230, 220))
    d.text((W - M, 52), "TAX INVOICE", font=F(40, True), fill=(255, 255, 255), anchor="ra")
    d.text((W - M, 108), "Original for recipient", font=F(20), fill=(210, 230, 220), anchor="ra")

    # seller block + invoice meta
    y = 205
    d.text((M, y), SELLER["name"], font=F(26, True), fill=INK)
    d.text((M, y + 36), SELLER["address"], font=F(21), fill=GREY)
    d.text((M, y + 66), f"GSTIN: {SELLER['gstin']}", font=F(21, True), fill=INK)
    d.text((M, y + 96), f"State: {SELLER['state']} ({SELLER['state_code']})   Email: {SELLER['email']}",
           font=F(21), fill=GREY)

    meta = [("Invoice No.", inv["invoice_number"]), ("Invoice Date", inv["invoice_date"].strftime("%d-%m-%Y")),
            ("Due Date", inv["due_date"].strftime("%d-%m-%Y")), ("Terms", f"Net {inv['payment_terms_days']} days")]
    mx = 800
    for k, (lab, val) in enumerate(meta):
        yy = y + k * 34
        d.text((mx, yy), lab, font=F(21), fill=GREY)
        d.text((W - M, yy), val, font=F(23, True), fill=INK, anchor="ra")

    # bill to
    y = 365
    d.rectangle([M, y, W - M, y + 36], fill=LIGHT)
    d.text((M + 14, y + 6), "BILL TO", font=F(21, True), fill=GREEN)
    d.text((W // 2 + 14, y + 6), "PLACE OF SUPPLY", font=F(21, True), fill=GREEN)
    d.text((M + 14, y + 52), inv["customer_name"], font=F(28, True), fill=INK)
    d.text((M + 14, y + 92), f"{inv['customer_city']}, {inv['customer_state']}", font=F(22), fill=GREY)
    d.text((M + 14, y + 124), f"GSTIN: {inv['customer_gstin']}", font=F(22, True), fill=INK)
    d.text((W // 2 + 14, y + 52), inv["place_of_supply"], font=F(24, True), fill=INK)
    d.text((W // 2 + 14, y + 92), "Currency: INR (Indian Rupee)", font=F(22), fill=GREY)

    # items table
    y = 560
    x_sl, x_desc, x_hsn = M + 10, M + 70, M + 540
    right = {"Qty": M + 680, "Rate": M + 830, "GST": M + 905, "Amount": W - M - 10}
    d.rectangle([M, y, W - M, y + 44], fill=GREEN)
    white = (255, 255, 255)
    d.text((x_sl, y + 10), "#", font=F(21, True), fill=white)
    d.text((x_desc, y + 10), "Description", font=F(21, True), fill=white)
    d.text((x_hsn, y + 10), "HSN/SAC", font=F(21, True), fill=white)
    for h, xr in right.items():
        d.text((xr, y + 10), h, font=F(21, True), fill=white, anchor="ra")
    y += 44
    for ln in inv_lines:
        d.line([M, y + 56, W - M, y + 56], fill=(220, 225, 222), width=2)
        d.text((x_sl, y + 16), str(ln["line_no"]), font=F(22), fill=INK)
        d.text((x_desc, y + 16), ln["description"], font=F(22), fill=INK)
        d.text((x_hsn, y + 16), ln["hsn_sac"], font=F(22), fill=INK)
        vals = [str(ln["quantity"]), inr(ln["unit_price"]), f"{ln['gst_rate']}%", inr(ln["line_amount"])]
        for v, xr in zip(vals, right.values()):
            d.text((xr, y + 16), v, font=F(22), fill=INK, anchor="ra")
        y += 56
    d.line([M, y, W - M, y], fill=GREEN, width=3)

    # totals
    y += 30
    tx = W - M
    rows = [("Sub total", inv["subtotal"])]
    half = inv["gst_rate"] / 2
    if inv["igst"]:
        rows.append((f"IGST @ {inv['gst_rate']}%", inv["igst"]))
    else:
        rows += [(f"CGST @ {half:g}%", inv["cgst"]), (f"SGST @ {half:g}%", inv["sgst"])]
    for lab, val in rows:
        d.text((tx - 330, y), lab, font=F(23), fill=GREY)
        d.text((tx, y), inr(val), font=F(23), fill=INK, anchor="ra")
        y += 38
    d.rectangle([tx - 420, y + 6, tx, y + 62], fill=GREEN)
    d.text((tx - 405, y + 19), "TOTAL (INR)", font=F(24, True), fill=(255, 255, 255))
    d.text((tx - 14, y + 17), inr(inv["total"]), font=F(30, True), fill=(255, 255, 255), anchor="ra")
    y += 100
    d.text((M, y), "Amount in words:", font=F(21), fill=GREY)
    d.text((M, y + 30), f"Indian Rupees {amount_in_words(int(round(inv['total'])))} Only",
           font=F(24, True), fill=INK)

    # payment box
    y = 1230
    d.rectangle([M, y, W - M, y + 250], outline=GREEN, width=3)
    d.text((M + 20, y + 16), "PAYMENT DETAILS", font=F(22, True), fill=GREEN)
    d.text((M + 20, y + 60), f"Bank: {SELLER['bank']}", font=F(23), fill=INK)
    d.text((M + 20, y + 98), f"Account No.: {SELLER['account']}     IFSC: {SELLER['ifsc']}", font=F(23), fill=INK)
    d.text((M + 20, y + 136), "Payment reference to quote while paying:", font=F(22), fill=GREY)
    d.text((M + 20, y + 172), inv["payment_reference"], font=F(34, True), fill=INK)
    d.text((W - M - 20, y + 190), f"Pay by {inv['due_date'].strftime('%d-%m-%Y')}",
           font=F(24, True), fill=GREEN, anchor="ra")

    # footer
    y = 1540
    d.text((M, y), "Terms and conditions", font=F(21, True), fill=INK)
    for k, t in enumerate(["1. Payment is due on or before the due date shown above.",
                           "2. Please quote the invoice number as the payment reference in your bank transfer.",
                           "3. Interest at 18% per annum may be charged on overdue amounts.",
                           "4. Subject to Bengaluru jurisdiction."]):
        d.text((M, y + 32 + k * 28), t, font=F(19), fill=GREY)
    d.text((W - M, y + 20), f"For {SELLER['name']}", font=F(22, True), fill=INK, anchor="ra")
    d.line([W - M - 280, y + 110, W - M, y + 110], fill=GREY, width=2)
    d.text((W - M, y + 120), "Authorised signatory", font=F(19), fill=GREY, anchor="ra")
    d.text((W // 2, H - 28), "This is a computer generated sample invoice (fictional data).",
           font=F(17), fill=GREY, anchor="ms")
    img.save(path)


# ------------------------------------------------------------------ main
def main():
    os.makedirs(IMG_DIR, exist_ok=True)
    invoices, lines = build_data()
    by_inv = {}
    for ln in lines:
        by_inv.setdefault(ln["invoice_number"], []).append(ln)
    for inv in invoices:
        draw_invoice(inv, by_inv[inv["invoice_number"]], os.path.join(IMG_DIR, inv["image_file"]))

    cust_rows = [dict(customer_code=c[0], customer_name=c[1], city=c[2], state=c[3], state_code=c[4],
                      gstin=c[5], email=f"{c[0].lower()}.sample@example.com  (REPLACE with sample Gmail)")
                 for c in CUSTOMERS]
    inv_df = pd.DataFrame(invoices)
    inv_df["days_overdue_on_16_dec_2026"] = [max((TODAY - r["due_date"]).days, 0) for r in invoices]
    with pd.ExcelWriter(MASTER, engine="openpyxl") as xw:
        inv_df.to_excel(xw, sheet_name="Invoices", index=False)
        pd.DataFrame(lines).to_excel(xw, sheet_name="Lines", index=False)
        pd.DataFrame(cust_rows).to_excel(xw, sheet_name="Customers", index=False)
        for ws in xw.book.worksheets:
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(
                    max(len(str(c.value)) if c.value is not None else 0 for c in col) + 3, 45)
    print(f"Made {len(invoices)} invoice images in {IMG_DIR}")
    print(f"Made master sheet {MASTER}")


if __name__ == "__main__":
    main()
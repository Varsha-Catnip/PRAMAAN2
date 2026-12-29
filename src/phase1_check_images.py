"""
PRAMAAN Phase 1 check: read every invoice IMAGE with OCR (Tesseract) and compare with the master sheet.
Needs Tesseract installed:  https://github.com/UB-Mannheim/tesseract/wiki  (Windows) and  pip install pytesseract
Run:  python src/phase1_check_images.py
"""
import os, re, subprocess, sys
import pandas as pd
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, "data", "invoice_images")
inv = pd.read_excel(os.path.join(ROOT, "data", "master_invoices.xlsx"), sheet_name="Invoices")
lines = pd.read_excel(os.path.join(ROOT, "data", "master_invoices.xlsx"), sheet_name="Lines")

def ocr(path):
    try:
        import pytesseract
        return pytesseract.image_to_string(Image.open(path), config="--psm 6")
    except ImportError:
        return subprocess.run(["tesseract", path, "-", "--psm", "6"], capture_output=True, text=True).stdout

def inr(x):
    s = f"{x:.2f}"; w, d = s.split(".")
    if len(w) > 3:
        h, t = w[:-3], w[-3:]; g = []
        while len(h) > 2: g.insert(0, h[-2:]); h = h[:-2]
        if h: g.insert(0, h)
        w = ",".join(g + [t])
    return f"{w}.{d}"

bad = 0
for _, r in inv.iterrows():
    text = ocr(os.path.join(IMG, r["image_file"]))
    flat = re.sub(r"\s+", " ", text)
    need = {
        "invoice number": r["invoice_number"],
        "invoice date": pd.Timestamp(r["invoice_date"]).strftime("%d-%m-%Y"),
        "due date": pd.Timestamp(r["due_date"]).strftime("%d-%m-%Y"),
        "customer": r["customer_name"],
        "customer GSTIN": r["customer_gstin"],
        "total": inr(r["total"]),
        "subtotal": inr(r["subtotal"]),
    }
    for _, ln in lines[lines.invoice_number == r["invoice_number"]].iterrows():
        need[f"line {ln.line_no} amount"] = inr(ln["line_amount"])
        need[f"line {ln.line_no} text"] = ln["description"]
    def found(k, v):
        v = str(v)
        if v in flat:
            return True
        if k == "customer GSTIN":  # OCR often confuses 0/O; allow one slip
            import difflib
            return any(difflib.SequenceMatcher(None, v, w).ratio() >= 0.93 for w in re.findall(r"[0-9A-Z]{14,16}", flat))
        return False
    miss = [k for k, v in need.items() if not found(k, v)]
    print(("OK   " if not miss else "FAIL ") + r["invoice_number"] + ("" if not miss else "  missing: " + ", ".join(miss)))
    bad += bool(miss)
print("\nAll invoices match their images." if not bad else f"\n{bad} invoice(s) need a look.")
sys.exit(1 if bad else 0)

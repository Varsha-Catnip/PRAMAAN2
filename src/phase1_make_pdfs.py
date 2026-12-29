"""
PRAMAAN Phase 1, step 3: turn every invoice IMAGE into an A4 PDF and check the result.

Run from the project folder (the one that contains src and data):
    python src/phase1_make_pdfs.py

Reads   data/invoice_images/*.png  and  data/master_invoices.xlsx
Creates data/invoice_pdfs/INV_2026_00001.pdf ...   (one page, A4, same file name as the image)
Then checks every PDF: opens, exactly 1 page, A4 size, and the file name matches an invoice in the master sheet.
Safe to run again: existing PDFs are rebuilt, nothing else is touched.
Needs:  pip install img2pdf pypdf   (img2pdf is already in requirements.txt; pypdf is used for the check)
"""
import os
import sys

import img2pdf
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG_DIR = os.path.join(ROOT, "data", "invoice_images")
PDF_DIR = os.path.join(ROOT, "data", "invoice_pdfs")
MASTER = os.path.join(ROOT, "data", "master_invoices.xlsx")

A4 = (img2pdf.mm_to_pt(210), img2pdf.mm_to_pt(297))


def main():
    inv = pd.read_excel(MASTER, sheet_name="Invoices")
    os.makedirs(PDF_DIR, exist_ok=True)
    layout = img2pdf.get_layout_fun(A4, fit=img2pdf.FitMode.into)

    # ---- make
    made = 0
    for _, r in inv.iterrows():
        png = os.path.join(IMG_DIR, r["image_file"])
        if not os.path.exists(png):
            sys.exit(f"Missing image: {png}. Run src/phase1_make_invoices.py first.")
        pdf = os.path.join(PDF_DIR, r["image_file"].replace(".png", ".pdf"))
        with open(pdf, "wb") as f:
            f.write(img2pdf.convert(
                png, layout_fun=layout,
                title=f"Tax Invoice {r['invoice_number']}",
                author="Catnip Infotech",
                subject=f"{r['customer_name']}, total INR {r['total']:.2f}",
                creationdate=pd.Timestamp(r["invoice_date"]).to_pydatetime(),
            ))
        made += 1
    print(f"Made {made} PDFs in {PDF_DIR}")

    # ---- check
    try:
        from pypdf import PdfReader
    except ImportError:
        sys.exit("PDFs are made, but the check needs pypdf:  python -m pip install pypdf   then run this again.")
    expected = {r["image_file"].replace(".png", ".pdf"): r["invoice_number"] for _, r in inv.iterrows()}
    found = {f for f in os.listdir(PDF_DIR) if f.lower().endswith(".pdf")}
    problems = []
    for name in sorted(expected):
        if name not in found:
            problems.append(f"{name}: missing")
            continue
        path = os.path.join(PDF_DIR, name)
        try:
            rd = PdfReader(path)
            pages = len(rd.pages)
            w, h = float(rd.pages[0].mediabox.width), float(rd.pages[0].mediabox.height)
        except Exception as e:  # unreadable file
            problems.append(f"{name}: cannot open ({e})")
            continue
        if pages != 1:
            problems.append(f"{name}: {pages} pages, expected 1")
        if abs(w - A4[0]) > 2 or abs(h - A4[1]) > 2:
            problems.append(f"{name}: size {w:.0f}x{h:.0f} pt, expected A4")
        if (rd.metadata.title or "") != f"Tax Invoice {expected[name]}":
            problems.append(f"{name}: title does not match invoice number")
        if os.path.getsize(path) < 20_000:
            problems.append(f"{name}: file looks too small")
    for extra in sorted(found - set(expected)):
        problems.append(f"{extra}: not in master sheet (extra file)")
    if problems:
        print("\nPROBLEMS:")
        print("\n".join("  " + p for p in problems))
        sys.exit(1)
    print(f"Check passed: {len(expected)} PDFs, 1 page each, A4, names match the master sheet.")


if __name__ == "__main__":
    main()

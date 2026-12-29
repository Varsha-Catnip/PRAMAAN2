"""
PRAMAAN Phase 3b test: raw bank statement -> extracted fields -> validation engine -> answer key.

Run from the project folder (needs `python src/phase1b_make_raw_statements.py` to have been run once):
    python src/phase3b_test_ingest.py                  invoices from the master sheet (offline)
    python src/phase3b_test_ingest.py --source odoo    invoices from your Odoo

For each raw file in data/inbox (two different bank layouts) it checks that
  1. the header row and the columns are found
  2. every transaction is extracted with the right date, UTR, amount and description (compared with the clean statement)
  3. junk lines (bank header, totals, footer) are skipped, not read as transactions
  4. the engine, fed ONLY with the extracted rows, reproduces the answer key for all 31 rows
Then a few small tests of odd formats.
"""
import argparse
import os
import sys

import pandas as pd

from odoo_client import ROOT, Odoo, OdooError
from phase3_test_engine import check, fails, load_rows, master_book, test_answer_key
from pramaan_engine import OdooBook
from pramaan_ingest import IngestError, parse_amount, parse_date, read_statement

INBOX = os.path.join(ROOT, "data", "inbox")
FILES = ["BankA_Statement_Jul-Dec_2026.xlsx", "BankB_Statement_Jul-Dec_2026.csv"]


def compare_with_clean(rows):
    clean = load_rows()
    if len(rows) != len(clean):
        check("transaction count", False, f"{len(rows)} extracted vs {len(clean)} in the clean statement")
        return
    bad = []
    for e, c in zip(rows, clean):
        if e["txn_date"] != c["txn_date"]: bad.append(f"row {c['row_no']} date {e['txn_date']} vs {c['txn_date']}")
        if e["utr"] != str(c["utr"]): bad.append(f"row {c['row_no']} utr {e['utr']} vs {c['utr']}")
        if abs(e["credit"] - float(c["credit"])) > 0.005: bad.append(f"row {c['row_no']} credit {e['credit']} vs {c['credit']}")
        if abs(e["debit"] - float(c["debit"])) > 0.005: bad.append(f"row {c['row_no']} debit {e['debit']} vs {c['debit']}")
        if not e["description"].startswith(c["description"]): bad.append(f"row {c['row_no']} description differs")
    check(f"all {len(clean)} rows extracted exactly (date, UTR, amount, description)", not bad, "; ".join(bad[:4]))


def test_file(book, name):
    path = os.path.join(INBOX, name)
    print(f"\n=== {name}")
    if not os.path.exists(path):
        check("file exists", False, f"{path} not found: run src/phase1b_make_raw_statements.py first")
        return
    rows, rep = read_statement(path)
    print(f"  header found on line {rep['header_row']}; columns used: {rep['columns']}")
    print(f"  {rep['transactions']} transactions ({rep['credits']} credits, {rep['debits']} debits); "
          f"{rep['utr_from_narration']} UTRs taken from the narration; {len(rep['skipped'])} non-transaction lines skipped")
    for ln, txt_ in rep["skipped"][:6]:
        print(f"     skipped line {ln}: {txt_}")
    check("junk lines were skipped, not read as payments", len(rep["skipped"]) >= 1)
    check("some UTRs came from the narration", rep["utr_from_narration"] >= 3)
    compare_with_clean(rows)
    test_answer_key(book, rows=rows, title=f"   engine on the extracted rows of {name}", quiet=True)


def small_tests():
    print("\n=== Odd formats")
    check("amounts", [parse_amount(x) for x in ["1,08,560.00", "108560", " Rs. 5,000.50 ", "1,000.00 Cr", "(500.00)", "", None, 25000]]
          == [108560.0, 108560.0, 5000.5, 1000.0, -500.0, None, None, 25000.0])
    d = parse_date
    from datetime import date
    check("dates", all(d(x) == date(2026, 12, 9) for x in ["09/12/26", "09/12/2026", "09-12-2026", "09-Dec-2026", "09 Dec 2026", "2026-12-09", "09.12.2026"]))
    check("not a date", d("Opening Balance") is None and d("") is None and d(None) is None)

    import tempfile
    def csv_file(text):
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
        f.write(text); f.close(); return f.name
    # different heading names, semicolons, credit/debit columns, utr column
    p = csv_file("Txn Date;Transaction Remarks;UTR No;Debit;Credit;Balance\n"
                 "10/12/2026;NEFT-ALPHA TRADERS-INV/2026/00001;SBIN202612100001;;1,000.00;1,000.00\n"
                 "11/12/2026;BANK CHARGES;;25.00;;975.00\n")
    rows, rep = read_statement(p)
    check("other heading names and semicolon file", len(rows) == 2 and rows[0]["credit"] == 1000.0 and rows[0]["utr"] == "SBIN202612100001"
          and rows[1]["debit"] == 25.0)
    p = csv_file("Date,Details,Amount\n10/12/2026,UPI-123456789012-ALPHA TRADERS-INV/2026/00001,\"2,000.00\"\n")
    rows, _ = read_statement(p)
    check("one signed amount column, UTR found in narration", rows[0]["credit"] == 2000.0 and rows[0]["utr"] == "123456789012")
    p = csv_file("Foo,Bar,Baz\n1,2,3\n")
    try:
        read_statement(p)
        check("unknown headings give a clear error", False)
    except IngestError as e:
        check("unknown headings give a clear error", "column headings" in str(e))
    # mapper hook (the Bedrock step in Phase 4) is used only when the rules fail
    p = csv_file("Foo,Bar,Baz\n10/12/2026,ALPHA TRADERS INV/2026/00001,\"3,000.00\"\n")
    rows, _ = read_statement(p, mapper_hook=lambda g: (0, {"date": 0, "description": 1, "amount": 2}))
    check("mapping hook can supply unknown columns", len(rows) == 1 and rows[0]["credit"] == 3000.0)
    try:
        read_statement(os.path.join(INBOX, "x.pdf"))
    except Exception as e:
        check("unsupported file type is refused clearly", isinstance(e, IngestError) and "not supported" in str(e))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["master", "odoo"], default="master")
    a = ap.parse_args()
    if a.source == "odoo":
        try:
            odoo = Odoo(); odoo.use_company()
        except OdooError as e:
            sys.exit(f"STOP: {e}")
        book = OdooBook(odoo)
        print("Invoices are read from Odoo.")
    else:
        book = master_book()
        print("Invoices are read from the master sheet.")
    for f in FILES:
        test_file(book, f)
    small_tests()
    print("\n" + ("ALL TESTS PASSED" if not fails else f"{len(fails)} TEST(S) FAILED: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

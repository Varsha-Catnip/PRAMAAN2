"""
PRAMAAN Phase 3 test: proves the validation engine against the answer key.

Run from the project folder (the one that contains src and data):
    python src/phase3_test_engine.py                  invoices taken from the master sheet (works offline)
    python src/phase3_test_engine.py --source odoo    invoices taken from your real Odoo (end-to-end proof)

Four test groups:
  A. Answer key     all 31 statement rows must come out exactly as the key says (class, reason, failed checks,
                    invoice, balance before/after, suggested action)
  B. Small cases    reference formats, shortened names, amount edges, draft invoice, USD, AI-assist hook
  C. Repeatable     running the same statement a second time must propose nothing twice (UTR register)
  D. Speed          200,000 synthetic payments against 100,000 invoices, rows per second
"""
import argparse
import os
import random
import sys
import time
from datetime import date

import pandas as pd

from odoo_client import ROOT, Odoo, OdooError
from pramaan_engine import (ACTIONS, DictBook, Invoice, OdooBook, ValidationEngine, customer_score,
                            find_invoice_numbers)

DATA = os.path.join(ROOT, "data")
fails = []


def check(name, cond, extra=""):
    if not cond:
        fails.append(name)
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"   {extra}" if extra and not cond else ""))


def num(x):
    return None if x is None or (isinstance(x, float) and pd.isna(x)) or x == "" else round(float(x), 2)


def txt(x):
    return "" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x)


def load_rows():
    s = pd.read_csv(os.path.join(DATA, "bank_statement.csv"), dtype={"utr": str})
    rows = []
    for i, r in enumerate(s.to_dict("records"), start=1):
        rows.append(dict(row_no=i, txn_date=pd.to_datetime(r["txn_date"], format="%d-%m-%Y").date(), utr=r["utr"],
                         description=r["description"], debit=0 if pd.isna(r["debit"]) else r["debit"],
                         credit=0 if pd.isna(r["credit"]) else r["credit"], currency=r["currency"]))
    return rows


def master_book():
    inv = pd.read_excel(os.path.join(DATA, "master_invoices.xlsx"), sheet_name="Invoices")
    return DictBook([Invoice(r["invoice_number"], r["customer_name"], pd.Timestamp(r["invoice_date"]).date(),
                             float(r["total"]), "posted", "INR", float(r["total"]), pd.Timestamp(r["due_date"]).date(), str(r["payment_reference"])) for _, r in inv.iterrows()])


# ------------------------------------------------------------------ A
def test_answer_key(book, rows=None, title="A. Answer key", quiet=False):
    print("\n" + title)
    rows = rows if rows is not None else load_rows()
    key = pd.read_excel(os.path.join(DATA, "answer_key.xlsx"), sheet_name="AnswerKey")
    eng = ValidationEngine(book)
    results = list(eng.process(rows))
    if len(results) != len(key):
        check("row count", False, f"{len(results)} results vs {len(key)} key rows")
        return None
    bad = 0
    for res, k in zip(results, key.to_dict("records")):
        problems = []
        if res.cls != k["expected_class"]: problems.append(f"class {res.cls} vs {k['expected_class']}")
        if res.reason != txt(k["expected_reason"]): problems.append(f"reason {res.reason} vs {txt(k['expected_reason'])}")
        if ",".join(res.failed_checks) != txt(k["failed_checks"]): problems.append(f"checks {res.failed_checks} vs {txt(k['failed_checks'])}")
        if res.invoice != txt(k["expected_invoice"]): problems.append(f"invoice {res.invoice} vs {txt(k['expected_invoice'])}")
        if num(res.balance_before) != num(k["balance_before"]): problems.append(f"before {res.balance_before} vs {k['balance_before']}")
        if num(res.balance_after) != num(k["balance_after"]): problems.append(f"after {res.balance_after} vs {k['balance_after']}")
        if res.action != k["expected_action"]: problems.append("action text")
        flag = "ok  " if not problems else "FAIL"
        reason = res.reason or "-"
        if not quiet or problems:
            print(f"  {flag} row {res.row_no:>2}  {str(res.txn_date)}  {res.credit:>11,.2f}  {res.cls:<14} {reason:<22}" +
                  ("" if not problems else "  <- " + "; ".join(problems)))
        bad += bool(problems)
    check(f"all {len(key)} rows match the answer key", bad == 0, f"{bad} row(s) differ")
    # every credit must have the per-check results stored
    check("every credit row stores all seven checks", all(len(r.checks) == 7 for r in results if r.cls != "SKIPPED_DEBIT"))
    return eng, results, rows


# ------------------------------------------------------------------ B
def small_cases():
    print("\nB. Small cases")
    check("ref formats", all(find_invoice_numbers(t) == ["INV/2026/00010"] for t in
                             ["INV/2026/00010", "INV-2026-00010", "INV 2026 00010", "INV202600010", "pay inv 2026/00010 now"]))
    check("two references found", find_invoice_numbers("FOR INV/2026/00023 AND INV-2026-00025") == ["INV/2026/00023", "INV/2026/00025"])
    check("same reference twice counts once", find_invoice_numbers("INV/2026/00010 INV 2026 00010") == ["INV/2026/00010"])
    check("year is kept", find_invoice_numbers("INV/2025/00017") == ["INV/2025/00017"])
    check("shortened names match", customer_score("NEFT-KAVERI DIGITAL SOL-PAYMENT", "Kaveri Digital Solutions Pvt Ltd") >= 0.6
          and customer_score("CAUVERY EDU TRUST", "Cauvery Education Trust") >= 0.6
          and customer_score("SRI LAKSHMI TRDRS", "Sri Lakshmi Traders") >= 0.6)
    check("other names do not match", customer_score("DECCAN PRECISION TOOLS", "Bharat Agro Systems Pvt Ltd") < 0.6)

    inv = [Invoice("INV/2026/00001", "Alpha Traders", date(2026, 7, 1), 1000.0, "posted", "INR", 1000.0),
           Invoice("INV/2026/00002", "Alpha Traders", date(2026, 7, 1), 500.0, "draft", "INR", 500.0)]

    def one(credit, desc="NEFT-ALPHA TRADERS-INV/2026/00001", utr="SBIN202607010001", cur="INR", d=date(2026, 7, 5), engine=None):
        e = engine or ValidationEngine(DictBook(inv))
        return e.validate_row(dict(row_no=1, txn_date=d, utr=utr, description=desc, credit=credit, debit=0, currency=cur))

    check("amount = balance -> FULLY_PAID", one(1000.0).cls == "FULLY_PAID")
    check("amount below balance -> PARTIALLY_PAID", one(999.99).cls == "PARTIALLY_PAID")
    r = one(1000.01)
    check("amount above balance by 1 paisa -> AMOUNT_EXCEEDS_BALANCE", r.cls == "UNMATCHED" and r.reason == "AMOUNT_EXCEEDS_BALANCE")
    check("draft invoice -> INVOICE_NOT_OPEN", one(500.0, "ALPHA TRADERS INV/2026/00002").reason == "INVOICE_NOT_OPEN")
    check("USD -> CURRENCY_NOT_INR", one(1000.0, cur="USD").reason == "CURRENCY_NOT_INR")
    check("same UTR in lower case is a duplicate", (lambda e: (one(10.0, engine=e), one(10.0, utr="sbin202607010001", engine=e))[1].reason)(
        ValidationEngine(DictBook(inv))) == "UTR_DUPLICATE")
    e = ValidationEngine(DictBook(inv))
    a = one(400.0, utr="SBIN202607010002", engine=e)
    b = one(600.0, utr="SBIN202607010003", engine=e)
    check("part payment then the rest -> PARTIALLY_PAID then FULLY_PAID",
          (a.cls, b.cls, b.balance_before, b.balance_after) == ("PARTIALLY_PAID", "FULLY_PAID", 600.0, 0.0))
    # AI assist: only used when no reference is found, and its answer is still checked
    ai_ok = ValidationEngine(DictBook(inv), ai_assist=lambda d: ["INV/2026/00001"])
    r = one(1000.0, desc="NEFT-ALPHA TRADERS-PAYMENT", engine=ai_ok)
    check("AI assist can supply a reference, checks still run", r.cls == "FULLY_PAID" and "AI assist" in r.checks[1].detail)
    ai_bad = ValidationEngine(DictBook(inv), ai_assist=lambda d: ["INV/2026/00099"])
    r = one(1000.0, desc="NEFT-ALPHA TRADERS-PAYMENT", engine=ai_bad)
    check("AI assist cannot make an unknown invoice match", r.cls == "UNMATCHED" and r.reason == "REF_NOT_FOUND")
    ai_wrong = ValidationEngine(DictBook(inv), ai_assist=lambda d: ["INV/2026/00001"])
    r = one(1000.0, desc="NEFT-SOMEONE ELSE LTD-PAYMENT", engine=ai_wrong)
    check("AI assist cannot override the customer check", r.reason == "CUSTOMER_MISMATCH")
    check("every reason code has a suggested action", all(ACTIONS.get(k) for k in
          ["UTR_DUPLICATE", "UTR_INVALID", "REF_MISSING", "REF_NOT_FOUND", "INVOICE_NOT_OPEN", "CUSTOMER_MISMATCH",
           "AMOUNT_EXCEEDS_BALANCE", "DATE_INVALID", "AMBIGUOUS_REFERENCE", "CURRENCY_NOT_INR"]))


# ------------------------------------------------------------------ C
def rerun(book, first_engine, results, rows):
    print("\nC. Repeatable run (no double proposals)")
    second = ValidationEngine(book, utr_register=set(first_engine.utr_register))
    again = list(second.process(rows))
    proposed_before = sum(1 for r in results if r.cls in ("FULLY_PAID", "PARTIALLY_PAID"))
    proposed_again = sum(1 for r in again if r.cls in ("FULLY_PAID", "PARTIALLY_PAID"))
    check(f"first run proposed {proposed_before} entries, second run proposes {proposed_again}", proposed_again == 0)
    dup = sum(1 for r in again if r.reason == "UTR_DUPLICATE")
    check("every earlier credit with a valid UTR is now UTR_DUPLICATE", dup == sum(1 for r in results if r.cls != "SKIPPED_DEBIT" and r.reason != "UTR_INVALID"))


# ------------------------------------------------------------------ D
def speed(n_invoices=100_000, n_rows=200_000):
    print(f"\nD. Speed ({n_rows:,} payments, {n_invoices:,} invoices, in memory)")
    rnd = random.Random(1)
    names = ["Alpha Traders", "Beta Digital Solutions Pvt Ltd", "Gamma Logistics", "Delta Retail Ventures", "Omega Healthcare Services"]
    inv = [Invoice(f"INV/2026/{i:06d}", names[i % 5], date(2026, 7, 1), 10000.0 + i % 500, "posted", "INR", 0) for i in range(1, n_invoices + 1)]
    book = DictBook(inv)
    rows = []
    for k in range(n_rows):
        i = rnd.randint(1, n_invoices)
        inv_ = inv[i - 1]
        rows.append(dict(row_no=k + 1, txn_date=date(2026, 8, 1), utr=f"{k + 100000000000:012d}",
                         description=f"NEFT-{inv_.customer.upper()}-PAYMENT FOR INV-2026-{i:06d}",
                         credit=round(inv_.balance * rnd.choice([1, 0.5, 1.2]), 2), debit=0, currency="INR"))
    eng = ValidationEngine(book)
    t = time.time()
    n = sum(1 for _ in eng.process(rows))
    dt = time.time() - t
    print(f"  {n:,} rows in {dt:.1f} s = {n / dt:,.0f} rows per second")
    check("speed: at least 5,000 rows per second", n / dt >= 5000)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["master", "odoo"], default="master")
    ap.add_argument("--no-speed", action="store_true")
    a = ap.parse_args()
    if a.source == "odoo":
        try:
            odoo = Odoo()
            odoo.use_company()
        except OdooError as e:
            sys.exit(f"STOP: {e}")
        book = OdooBook(odoo)
        print(f"Invoices are read from Odoo ({odoo.db}).")
    else:
        book = master_book()
        print("Invoices are read from the master sheet.")
    out = test_answer_key(book)
    small_cases()
    if out:
        rerun(book, *out)
    if not a.no_speed:
        speed()
    print("\n" + ("ALL TESTS PASSED" if not fails else f"{len(fails)} TEST(S) FAILED: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
"""
PRAMAAN Phase 1, step 4: make the BANK STATEMENT and the ANSWER KEY, only from the invoice master sheet.

Run from the project folder (the one that contains src and data):
    python src/phase1_make_statement.py

Reads    data/master_invoices.xlsx
Creates  data/bank_statement.csv      the statement (also saved as data/bank_statement.xlsx)
         data/answer_key.xlsx         expected class, reason, failed checks and action for EVERY row
                                      (sheets: AnswerKey, InvoiceBalances, Notes)
Same seed = same files every time.

How the answer key is made: every statement row starts as a planned scenario (full payment, part
payment, wrong customer, ...). The script then runs its OWN independent copy of the seven checks
(V1..V7 from the brief) over the finished statement, in file order, and stops with an error if the
result differs from what the scenario intended. So the key is proven consistent with the rules.
"""
import os
import random
import re
import sys
from datetime import date, timedelta

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
MASTER = os.path.join(DATA, "master_invoices.xlsx")
SEED = 2026
OPENING_BALANCE = 500000.00
UTR_RE = re.compile(r"^([A-Z]{4}\d{12}|\d{12})$")  # NEFT/RTGS: 4 letters + 12 digits, IMPS/UPI: 12 digits

# how each customer's name looks in a bank narration (some are shortened, as in real life)
NARRATION_NAMES = {
    "C01": ["SRI LAKSHMI TRADERS", "SRI LAKSHMI TRDRS"],
    "C02": ["KAVERI DIGITAL SOLUTIONS PVT LTD", "KAVERI DIGITAL SOL"],
    "C03": ["MYSORE SANDAL CRAFTS LLP", "MYSORE SANDAL CRAFTS"],
    "C04": ["BHARAT AGRO SYSTEMS PVT LTD", "BHARAT AGRO SYSTEMS"],
    "C05": ["NILGIRI HEALTHCARE SERVICES", "NILGIRI HEALTHCARE"],
    "C06": ["MALABAR LOGISTICS PVT LTD", "MALABAR LOGISTICS"],
    "C07": ["DECCAN PRECISION TOOLS", "DECCAN PRECISION"],
    "C08": ["AARAV RETAIL VENTURES", "AARAV RETAIL"],
    "C09": ["CAUVERY EDUCATION TRUST", "CAUVERY EDU TRUST"],
    "C10": ["RAJDHANI SOFTWARE HUB", "RAJDHANI SOFTWARE"],
}

ACTIONS = {
    "": "Prepare reconciliation entry for Finance approval",
    "UTR_DUPLICATE": "Hold, this UTR was already processed",
    "UTR_INVALID": "Ask the bank for the correct UTR",
    "REF_MISSING": "Ask the customer for a remittance advice",
    "REF_NOT_FOUND": "Check the invoice number with the customer",
    "INVOICE_NOT_OPEN": "Invoice already paid: treat as advance or refund",
    "CUSTOMER_MISMATCH": "Confirm with the customer who actually paid",
    "AMOUNT_EXCEEDS_BALANCE": "Accept the excess as an advance or refund it",
    "DATE_INVALID": "Check the payment and invoice dates",
    "AMBIGUOUS_REFERENCE": "Ask the customer to split the payment per invoice",
}
REASON_BY_CHECK = {  # first failing check decides the reason code
    "V1": None, "V2": None, "V3": "INVOICE_NOT_OPEN", "V4": "CUSTOMER_MISMATCH",
    "V5": "AMOUNT_EXCEEDS_BALANCE", "V6": "DATE_INVALID", "V7": "CURRENCY_NOT_INR",
}


def inv_no(n):
    return f"INV/2026/{n:05d}"


# ---------------------------------------------------------------- the planned scenarios
# kind, invoice number, fraction of the ORIGINAL total (or fixed amount), days after invoice date
# Each tuple is one CREDIT row. "intended" is what the row is designed to be.
def scenarios():
    full = lambda n, lag: dict(inv=[n], frac=1.0, lag=lag, intended="FULLY_PAID")
    part = lambda n, f, lag: dict(inv=[n], frac=f, lag=lag, intended="PARTIALLY_PAID")
    S = []
    # fully paid
    for n, lag in [(1, 28), (2, 20), (3, 12), (4, 33), (5, 15), (6, 9), (8, 30), (10, 25), (11, 41), (17, 22)]:
        S.append(full(n, lag))
    # paid in two steps: first part, then the remaining balance = FULLY_PAID
    S.append(part(16, 0.5, 8))
    S.append(dict(inv=[16], frac=0.5, lag=21, intended="FULLY_PAID"))
    # part payments
    S += [part(7, 0.40, 40), part(7, 0.30, 75), part(9, 0.60, 50), part(14, 0.50, 30), part(18, 0.50, 20),
          part(21, 0.25, 14)]
    # deliberate UNMATCHED cases
    S += [
        dict(kind="dup", inv=[5], payer_inv=5, frac=1.0, abs_date=date(2026, 8, 21), intended="UNMATCHED",
             reason="UTR_DUPLICATE"),
        dict(inv=[23], frac=1.0, abs_date=date(2026, 12, 10), utr="NA", intended="UNMATCHED",
             reason="UTR_INVALID"),
        dict(inv=[], payer_inv=9, amount=50000.00, abs_date=date(2026, 11, 5), intended="UNMATCHED",
             reason="REF_MISSING"),
        dict(inv=["INV/2026/00099"], payer_inv=10, amount=13125.00, abs_date=date(2026, 10, 2),
             intended="UNMATCHED", reason="REF_NOT_FOUND"),
        dict(inv=["INV/2025/00017"], payer_inv=17, amount=5250.00, abs_date=date(2026, 11, 30),
             intended="UNMATCHED", reason="REF_NOT_FOUND"),
        dict(inv=[23, 25], payer_inv=23, amount=166610.00, abs_date=date(2026, 12, 12), intended="UNMATCHED",
             reason="AMBIGUOUS_REFERENCE"),
        dict(inv=[1], frac=1.0, abs_date=date(2026, 9, 5), intended="UNMATCHED", reason="INVOICE_NOT_OPEN"),
        dict(inv=[22], payer_inv=6, amount=108560.00, abs_date=date(2026, 12, 9), intended="UNMATCHED",
             reason="CUSTOMER_MISMATCH"),
        dict(inv=[20], amount=75000.00, abs_date=date(2026, 12, 11), intended="UNMATCHED",
             reason="AMOUNT_EXCEEDS_BALANCE"),
        dict(inv=[25], frac=1.0, abs_date=date(2026, 12, 3), intended="UNMATCHED", reason="DATE_INVALID"),
    ]
    return S


DEBITS = [
    (date(2026, 9, 30), "BANK CHARGES QTR ENDED SEP 2026", 1180.00, "CHG20260930"),
    (date(2026, 10, 15), "NEFT-CLOUD HOSTING PROVIDER-VENDOR PAYMENT", 25000.00, "VND20261015"),
    (date(2026, 11, 20), "GST PAYMENT CHALLAN NOV 2026", 45000.00, "GST20261120"),
]


# ---------------------------------------------------------------- build the statement rows
def ref_text(rnd, number_str):
    """Write the invoice number the way customers really type it."""
    n = number_str.split("/")  # INV, 2026, 00010
    style = rnd.choice(["canon", "canon", "canon", "dash", "space", "joined"])
    s = {"canon": number_str, "dash": "-".join(n), "space": " ".join(n), "joined": "".join(n)}[style]
    return rnd.choice(["PAYMENT FOR {}", "{} PAYMENT", "AGAINST {}", "BILL {}", "{}"]).format(s)


def build():
    inv = pd.read_excel(MASTER, sheet_name="Invoices")
    inv["n"] = inv["invoice_number"].str[-5:].astype(int)
    by_n = inv.set_index("n")
    rnd = random.Random(SEED)
    used_utr, rows, utr_of_inv = set(), [], {}

    def new_utr(amount):
        while True:
            if amount <= 100000 and rnd.random() < 0.5:
                u = "".join(rnd.choices("0123456789", k=12))
            else:
                u = rnd.choice(["HDFC", "SBIN", "ICIC", "UTIB", "KARB", "CNRB"]) + "".join(rnd.choices("0123456789", k=12))
            if u not in used_utr:
                used_utr.add(u)
                return u

    for idx, sc in enumerate(scenarios()):
        first = sc["inv"][0] if sc["inv"] else None
        pay_n = sc.get("payer_inv", first)
        payer_row = by_n.loc[pay_n]
        if "abs_date" in sc:
            d = sc["abs_date"]
        else:
            d = pd.Timestamp(by_n.loc[first, "invoice_date"]).date() + timedelta(days=sc["lag"])
        if "amount" in sc:
            amount = sc["amount"]
        else:
            amount = round(float(by_n.loc[first, "total"]) * sc["frac"], 2)
        assert d <= date(2026, 12, 14), f"row {idx}: date after statement end"
        # UTR
        if sc.get("kind") == "dup":
            utr = utr_of_inv[5]
        elif "utr" in sc:
            utr = sc["utr"]
        else:
            utr = new_utr(amount)
        if sc["intended"] != "UNMATCHED" and sc["inv"][0] not in utr_of_inv:
            utr_of_inv[sc["inv"][0]] = utr
        # narration
        payer = rnd.choice(NARRATION_NAMES[payer_row["customer_code"]])
        mode = "UPI" if re.fullmatch(r"\d{12}", utr) else "NEFT"
        refs = []
        for r in sc["inv"]:
            refs.append(r if isinstance(r, str) else inv_no(r))
        if not refs:
            tail = "PAYMENT"
        elif len(refs) == 1:
            tail = ref_text(rnd, refs[0])
        else:
            tail = "PAYMENT FOR " + " AND ".join(refs)
        rows.append(dict(order=idx, txn_date=d, utr=utr, description=f"{mode}-{payer}-{tail}",
                         debit=0.0, credit=amount, currency="INR",
                         _refs=refs, _payer_code=payer_row["customer_code"], _intended=sc["intended"],
                         _intended_reason=sc.get("reason", "")))
    for k, (d, desc, amt, ref) in enumerate(DEBITS):
        rows.append(dict(order=100 + k, txn_date=d, utr=ref, description=desc, debit=amt, credit=0.0,
                         currency="INR", _refs=[], _payer_code="", _intended="SKIPPED_DEBIT", _intended_reason=""))
    rows.sort(key=lambda r: (r["txn_date"], r["order"]))
    bal = OPENING_BALANCE
    for i, r in enumerate(rows, start=1):
        bal = round(bal + r["credit"] - r["debit"], 2)
        r["row_no"], r["balance"] = i, bal
    return inv, rows


# ---------------------------------------------------------------- independent run of the seven checks
def run_checks(inv, rows):
    by_no = inv.set_index("invoice_number")
    balance = {k: float(v) for k, v in by_no["total"].items()}
    seen, out = set(), []
    for r in rows:
        if r["debit"] > 0:
            out.append(dict(cls="SKIPPED_DEBIT", reason="", failed=[], invoice="", before="", after=""))
            continue
        failed, reason, invoice, before = [], "", "", ""
        # V1 UTR
        if not UTR_RE.match(r["utr"]):
            failed.append("V1"); reason = "UTR_INVALID"
        elif r["utr"] in seen:
            failed.append("V1"); reason = "UTR_DUPLICATE"
        else:
            seen.add(r["utr"])
        # V2 reference
        refs = r["_refs"]
        target = None
        if not refs:
            failed.append("V2"); reason = reason or "REF_MISSING"
        elif len(refs) > 1:
            failed.append("V2"); reason = reason or "AMBIGUOUS_REFERENCE"
        elif refs[0] not in by_no.index:
            failed.append("V2"); reason = reason or "REF_NOT_FOUND"
        else:
            target = refs[0]
        if target:
            invoice, before = target, round(balance[target], 2)
            row_inv = by_no.loc[target]
            if before <= 0.005:
                failed.append("V3"); reason = reason or "INVOICE_NOT_OPEN"
            if row_inv["customer_code"] != r["_payer_code"]:
                failed.append("V4"); reason = reason or "CUSTOMER_MISMATCH"
            if not (0 < r["credit"] <= before + 0.005):
                failed.append("V5"); reason = reason or "AMOUNT_EXCEEDS_BALANCE"
            if r["txn_date"] < pd.Timestamp(row_inv["invoice_date"]).date():
                failed.append("V6"); reason = reason or "DATE_INVALID"
        if r["currency"] != "INR":
            failed.append("V7"); reason = reason or "CURRENCY_NOT_INR"
        if failed:
            out.append(dict(cls="UNMATCHED", reason=reason, failed=failed, invoice=invoice, before=before, after=before))
        else:
            after = round(before - r["credit"], 2)
            cls = "FULLY_PAID" if abs(after) < 0.005 else "PARTIALLY_PAID"
            balance[target] = after
            out.append(dict(cls=cls, reason="", failed=[], invoice=invoice, before=before, after=after))
    return out, balance


def main():
    if not os.path.exists(MASTER):
        sys.exit("Missing data/master_invoices.xlsx. Run src/phase1_make_invoices.py first.")
    inv, rows = build()
    results, final_balance = run_checks(inv, rows)

    # the independent run must agree with the planned scenario of every row
    errors = []
    for r, res in zip(rows, results):
        if res["cls"] != r["_intended"] or res["reason"] != r["_intended_reason"]:
            errors.append(f"row {r['row_no']}: planned {r['_intended']}/{r['_intended_reason']} "
                          f"but checks say {res['cls']}/{res['reason']}")
    if errors:
        sys.exit("Answer key does not match the plan:\n  " + "\n  ".join(errors))

    # ---- statement files
    stmt = pd.DataFrame([dict(
        txn_date=r["txn_date"].strftime("%d-%m-%Y"), utr=r["utr"], description=r["description"],
        debit=r["debit"] or "", credit=r["credit"] or "", balance=r["balance"], currency=r["currency"]) for r in rows])
    stmt.to_csv(os.path.join(DATA, "bank_statement.csv"), index=False, encoding="utf-8")
    stmt.to_excel(os.path.join(DATA, "bank_statement.xlsx"), index=False, sheet_name="Statement")

    # ---- answer key
    key = []
    for r, res in zip(rows, results):
        key.append(dict(
            row_no=r["row_no"], txn_date=r["txn_date"].strftime("%d-%m-%Y"), utr=r["utr"], credit=r["credit"] or "",
            debit=r["debit"] or "", expected_class=res["cls"], expected_reason=res["reason"],
            failed_checks=",".join(res["failed"]), expected_invoice=res["invoice"],
            balance_before=res["before"], balance_after=res["after"],
            expected_action=("Ignore: debit, not a customer payment" if res["cls"] == "SKIPPED_DEBIT"
                             else ACTIONS[res["reason"]])))
    key_df = pd.DataFrame(key)
    inv_bal = inv[["invoice_number", "customer_name", "due_date", "total"]].copy()
    inv_bal["expected_balance_after_all_approved"] = [round(final_balance[n], 2) for n in inv_bal["invoice_number"]]
    inv_bal["days_overdue_on_16_dec_2026"] = [
        max((date(2026, 12, 16) - pd.Timestamp(d).date()).days, 0) if b > 0.005 else 0
        for d, b in zip(inv_bal["due_date"], inv_bal["expected_balance_after_all_approved"])]
    notes = pd.DataFrame({"Notes": [
        "Opening balance before row 1: INR 5,00,000.00.",
        "Rows are checked in statement order. Part payments reduce the invoice balance for LATER rows of the same run (running balance).",
        "Debit rows are not customer payments: expected_class SKIPPED_DEBIT (they are filtered out, not one of the three classes).",
        "UTR is valid if it matches ^([A-Z]{4}[0-9]{12}|[0-9]{12})$ and was never seen before. Duplicates only count after the first use.",
        "Reason = the FIRST failing check in the order V1, V2, V3, V4, V5, V6, V7. failed_checks lists every check that failed.",
        "When no single invoice is identified (REF_MISSING, REF_NOT_FOUND, AMBIGUOUS_REFERENCE) V3 to V6 are not evaluated.",
        "Invoice numbers in narrations appear as INV/2026/00010, INV-2026-00010, INV 2026 00010 or INV202600010: all four mean the same invoice. A different year (INV/2025/...) is a different, unknown invoice.",
        "Customer names in narrations may be shortened (for example KAVERI DIGITAL SOL). V4 must accept these.",
        "All amounts are INR, so V7 passes for every row.",
    ]})
    with pd.ExcelWriter(os.path.join(DATA, "answer_key.xlsx"), engine="openpyxl") as xw:
        key_df.to_excel(xw, sheet_name="AnswerKey", index=False)
        inv_bal.to_excel(xw, sheet_name="InvoiceBalances", index=False)
        notes.to_excel(xw, sheet_name="Notes", index=False)
        for ws in xw.book.worksheets:
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(
                    max(len(str(c.value)) if c.value is not None else 0 for c in col) + 3, 90)

    # ---- summary
    counts = key_df["expected_class"].value_counts().to_dict()
    print(f"Statement: {len(rows)} rows ({sum(1 for r in rows if r['credit'])} credits, "
          f"{sum(1 for r in rows if r['debit'])} debits), closing balance {rows[-1]['balance']:,.2f}")
    print("Answer key:", counts)
    print("UNMATCHED reasons:", key_df[key_df.expected_class == "UNMATCHED"]["expected_reason"].value_counts().to_dict())
    open_inv = inv_bal[inv_bal.expected_balance_after_all_approved > 0.005]
    print(f"Invoices still open after all approvals: {len(open_inv)} "
          f"({(open_inv.days_overdue_on_16_dec_2026 > 0).sum()} overdue), "
          f"outstanding INR {open_inv.expected_balance_after_all_approved.sum():,.2f}")
    print("Check passed: the independent run of V1 to V7 agrees with the plan for every row.")


if __name__ == "__main__":
    main()

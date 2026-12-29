"""
PRAMAAN Phase 1b: make RAW bank statements that look like real bank downloads, from the clean statement.

Run from the project folder:
    python src/phase1b_make_raw_statements.py

Reads    data/bank_statement.csv            (the clean statement; the answer key still applies to it)
Creates  data/inbox/BankA_Statement_Jul-Dec_2026.xlsx   Excel, HDFC-like: bank header lines, Date / Narration /
                                                        Chq./Ref.No. / Value Dt / Withdrawal Amt. / Deposit Amt. /
                                                        Closing Balance / Branch, dates 09/12/26, amounts 1,08,560.00
         data/inbox/BankB_Statement_Jul-Dec_2026.csv    CSV, ICICI-like: S No. / Transaction Date / Value Date /
                                                        Particulars / Cheque/Reference No / Amount (INR) / Dr/Cr /
                                                        Balance (INR), dates 09-Dec-2026, one amount column + Dr/Cr
In some rows the UTR is NOT in the reference column, only inside the narration (as in real statements).
"""
import csv
import os
from datetime import datetime

import pandas as pd
from openpyxl import Workbook

from odoo_client import ROOT
from pramaan_engine import UTR_RE

DATA = os.path.join(ROOT, "data")
INBOX = os.path.join(DATA, "inbox")


def inr(x):
    s = f"{abs(float(x)):.2f}"
    whole, dec = s.split(".")
    if len(whole) > 3:
        head, tail, groups = whole[:-3], whole[-3:], []
        while len(head) > 2:
            groups.insert(0, head[-2:]); head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{whole}.{dec}"


def load_clean():
    s = pd.read_csv(os.path.join(DATA, "bank_statement.csv"), dtype={"utr": str})
    out = []
    for i, r in enumerate(s.to_dict("records"), start=1):
        out.append(dict(n=i, date=datetime.strptime(r["txn_date"], "%d-%m-%Y"), utr=str(r["utr"]), desc=r["description"],
                        debit=0.0 if pd.isna(r["debit"]) else float(r["debit"]),
                        credit=0.0 if pd.isna(r["credit"]) else float(r["credit"]), balance=float(r["balance"])))
    return out


def make_a(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "Statement"
    for line in (["HDFC BANK LIMITED"], ["Account Statement"], ["Account Name : CATNIP INFOTECH PRIVATE LIMITED"],
                 ["Account No : 00123456789012    Branch : BENGALURU MAIN    IFSC : HDFC0000123"],
                 ["Statement period : 01/07/2026 To 15/12/2026"], ["Opening Balance : 5,00,000.00"], [], []):
        ws.append(line)
    ws.append(["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance", "Branch"])
    for r in rows:
        in_narr = r["credit"] > 0 and r["n"] % 4 == 0 and UTR_RE.match(r["utr"])
        narr = r["desc"] + (f" UTR:{r['utr']}" if in_narr else "")
        ws.append([r["date"].strftime("%d/%m/%y"), narr, "" if in_narr else r["utr"], r["date"].strftime("%d/%m/%y"),
                   inr(r["debit"]) if r["debit"] else "", inr(r["credit"]) if r["credit"] else "", inr(r["balance"]),
                   "0123"])
    ws.append([])
    ws.append(["STATEMENT SUMMARY :-"])
    ws.append(["Closing Balance", inr(rows[-1]["balance"])])
    ws.append(["Generated On: 16-Dec-2026 09:30:00", "This is a computer generated statement and needs no signature."])
    path = os.path.join(INBOX, "BankA_Statement_Jul-Dec_2026.xlsx")
    wb.save(path)
    return path


def make_b(rows):
    path = os.path.join(INBOX, "BankB_Statement_Jul-Dec_2026.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["ICICI BANK LIMITED - Detailed Statement"])
        w.writerow(["Account Number:", "000123456789", "Customer:", "CATNIP INFOTECH PRIVATE LIMITED"])
        w.writerow(["Period:", "01-Jul-2026 to 15-Dec-2026"])
        w.writerow([])
        w.writerow(["S No.", "Transaction Date", "Value Date", "Particulars", "Cheque/Reference No", "Amount (INR)",
                    "Dr/Cr", "Balance (INR)"])
        for r in rows:
            in_narr = r["credit"] > 0 and r["n"] % 5 == 0 and UTR_RE.match(r["utr"])
            narr = r["desc"] + (f" UTR NO {r['utr']}" if in_narr else "")
            amt = r["credit"] or r["debit"]
            w.writerow([r["n"], r["date"].strftime("%d-%b-%Y"), r["date"].strftime("%d-%b-%Y"), narr,
                        "" if in_narr else r["utr"], inr(amt), "CR" if r["credit"] else "DR", inr(r["balance"])])
        w.writerow([])
        w.writerow(["Total credits", inr(sum(r["credit"] for r in rows)), "Total debits", inr(sum(r["debit"] for r in rows))])
        w.writerow(["*** End of statement ***"])
    return path


def main():
    os.makedirs(INBOX, exist_ok=True)
    rows = load_clean()
    for p in (make_a(rows), make_b(rows)):
        print("Made", p)


if __name__ == "__main__":
    main()

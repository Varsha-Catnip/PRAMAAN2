"""
PRAMAAN statement ingest: reads a RAW bank statement (CSV or Excel) and extracts only what the use case needs:

    transaction date, UTR / reference number, amount (credit or debit), payment description  (+ balance, currency)

A real statement has bank headers, account details, extra columns (value date, branch, cheque no ...), debit and
credit in separate columns or one amount column with Dr/Cr, amounts like 1,08,560.00 and dates in many styles,
and the UTR is sometimes only inside the narration. This module handles all of that with plain rules:

  1. find the header row (the first row that looks like a column header line)
  2. map each column to a role (date, description, reference, debit, credit, amount, Dr/Cr, balance) by its title
  3. read only the transaction rows (rows with a readable date); everything else is reported as skipped
  4. take the UTR from the reference column if it holds one, otherwise find it inside the narration

If the column titles are unknown, a `mapper_hook` (the AWS Bedrock step, wired in Phase 4) may propose the mapping.
Without it the module stops with a clear message instead of guessing.
"""
import csv
import io
import os
import re
from datetime import date, datetime

from pramaan_engine import UTR_RE


class IngestError(Exception):
    pass


def norm(h):
    return re.sub(r"[^a-z0-9]+", " ", str(h or "").lower()).strip()


ALIASES = {
    "date": {"date", "txn date", "transaction date", "tran date", "trans date", "posting date", "booking date"},
    "value_date": {"value date", "value dt", "val date"},
    "description": {"narration", "description", "particulars", "transaction remarks", "remarks", "details",
                    "transaction description", "transaction details"},
    "ref": {"chq ref no", "chq no", "cheque no", "cheque ref no", "cheque reference no", "reference no",
            "reference number", "ref no", "utr", "utr no", "utr number", "transaction id", "txn id",
            "transaction ref no", "cheque reference number", "chq ref number"},
    "debit": {"withdrawal amt", "withdrawal", "withdrawals", "withdrawal amount", "debit", "debit amount",
              "dr amount", "debits", "debit amt"},
    "credit": {"deposit amt", "deposit", "deposits", "deposit amount", "credit", "credit amount", "cr amount",
               "credits", "credit amt"},
    "amount": {"amount", "amount inr", "transaction amount", "amt", "txn amount"},
    "drcr": {"dr cr", "cr dr", "type", "txn type", "transaction type", "debit credit"},
    "balance": {"closing balance", "balance", "running balance", "balance inr", "available balance"},
    "currency": {"currency", "ccy"},
}
KEYWORDS = [("description", ("narration", "particular", "description")), ("debit", ("withdraw",)),
            ("credit", ("deposit",)), ("balance", ("balance",)), ("ref", ("utr", "ref no", "reference")),
            ("date", ("date",))]


def map_headers(row):
    """{role: column index} for one candidate header row."""
    roles = {}
    for i, cell in enumerate(row):
        n = norm(cell)
        if not n:
            continue
        role = next((r for r, names in ALIASES.items() if n in names), None)
        if role is None:
            for r, kws in KEYWORDS:
                if any(k in n for k in kws) and not (r == "date" and "value" in n):
                    role = r
                    break
        if role and role not in roles:
            roles[role] = i
    return roles


def header_ok(roles):
    return "date" in roles and "description" in roles and ("credit" in roles or "amount" in roles)


# ------------------------------------------------------------------ cell parsing
DATE_FORMATS = ["%d/%m/%y", "%d/%m/%Y", "%d-%m-%Y", "%d-%m-%y", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d %b %y",
                "%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y"]


def parse_date(v):
    """Indian banks write day first (09/12/26 = 9 December 2026)."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v or "").strip()
    if not s:
        return None
    s = s.split(" ")[0] if re.match(r"^\d{4}-\d{2}-\d{2} \d", s) else s
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def parse_amount(v):
    """1,08,560.00 / 108560 / '1,08,560.00 Cr' / '(500.00)' / 'Rs. 500' -> float, or None when empty."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().upper()
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-")
    s = re.sub(r"(RS\.?|INR|₹|CR|DR|[,\s()\-])", "", s)
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def cell(row, idx):
    return row[idx] if idx is not None and idx < len(row) else None


def clean_text(v):
    return re.sub(r"\s+", " ", str(v or "")).strip()


# ------------------------------------------------------------------ reading files
def read_grids(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        return [[list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets]
    if ext in (".csv", ".txt"):
        raw = open(path, "rb").read()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        sample = "\n".join(text.splitlines()[:40])
        delim = max([",", ";", "\t", "|"], key=sample.count)
        return [[r for r in csv.reader(io.StringIO(text), delimiter=delim)]]
    raise IngestError(f"File type '{ext}' is not supported. Use .csv or .xlsx (save .xls files as .xlsx).")


def find_utr(text):
    t = (text or "").upper()
    m = re.search(r"(?<![A-Z0-9])([A-Z]{4}\d{12}|\d{12})(?![A-Z0-9])", t)
    return m.group(1) if m else ""


def read_statement(path, mapper_hook=None):
    """Returns (rows, report). rows: list of dicts ready for the validation engine."""
    grids = read_grids(path)
    grid = header_row = roles = None
    for g in grids:
        for i, row in enumerate(g[:80]):
            r = map_headers(row)
            if header_ok(r):
                grid, header_row, roles = g, i, r
                break
        if grid:
            break
    if grid is None and mapper_hook:
        grid = grids[0]
        header_row, roles = mapper_hook(grid[:80])
    if grid is None or not header_ok(roles or {}):
        seen = [[clean_text(c) for c in r if clean_text(c)] for r in grids[0][:30]] if grids and grids[0] else []
        raise IngestError("Could not find the column headings (need date, narration/description and credit or amount). "
                          f"First lines of the file: {seen[:8]}. Add the new heading names to ALIASES in pramaan_ingest.py "
                          "or use the AI mapping step.")

    rows, skipped, from_narr = [], [], 0
    for ri in range(header_row + 1, len(grid)):
        raw = grid[ri]
        d = parse_date(cell(raw, roles["date"]))
        if d is None:
            if any(clean_text(c) for c in raw):
                skipped.append((ri + 1, " | ".join(clean_text(c) for c in raw if clean_text(c))[:90]))
            continue
        desc = clean_text(cell(raw, roles["description"]))
        debit = credit = 0.0
        if "credit" in roles or "debit" in roles:
            credit = parse_amount(cell(raw, roles.get("credit"))) or 0.0
            debit = parse_amount(cell(raw, roles.get("debit"))) or 0.0
        else:
            amt = parse_amount(cell(raw, roles["amount"]))
            if amt is not None:
                flag = clean_text(cell(raw, roles.get("drcr"))).upper()
                is_credit = flag.startswith("C") if flag else amt > 0
                credit, debit = (abs(amt), 0.0) if is_credit else (0.0, abs(amt))
        if credit == 0 and debit == 0:
            skipped.append((ri + 1, "no amount: " + desc[:60]))
            continue
        ref = clean_text(cell(raw, roles.get("ref")))
        if ref.upper() and UTR_RE.match(ref.upper()):
            utr = ref.upper()
        else:
            utr = find_utr(desc)
            if utr:
                from_narr += 1
            else:
                utr = ref  # whatever is there ('NA', a cheque no ...); the engine decides if it is valid
        rows.append(dict(row_no=len(rows) + 1, txn_date=d, utr=utr, description=desc, debit=debit, credit=credit,
                         currency=clean_text(cell(raw, roles.get("currency"))).upper() or "INR",
                         balance=parse_amount(cell(raw, roles.get("balance")))))
    if not rows:
        raise IngestError("The headings were found but no transaction rows could be read.")
    report = dict(file=os.path.basename(path), header_row=header_row + 1,
                  columns={r: clean_text(grid[header_row][i]) for r, i in roles.items()},
                  transactions=len(rows), credits=sum(1 for r in rows if r["credit"] > 0),
                  debits=sum(1 for r in rows if r["debit"] > 0), utr_from_narration=from_narr, skipped=skipped)
    return rows, report

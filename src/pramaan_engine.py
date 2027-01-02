"""
PRAMAAN validation engine (Phase 3).

Every bank CREDIT goes through seven checks. The result of each check is stored, and the class and the reason
code come ONLY from those checks, never from AI.

    V1 UTR        present, valid format, never used before (register of processed UTRs)
    V2 Reference  exactly one invoice number in the narration, and that invoice exists in the ERP
    V3 Status     the invoice is posted and still has a balance
    V4 Customer   the payer named in the narration matches the invoice's customer
    V5 Amount     greater than 0 and not more than the invoice balance
    V6 Date       payment date is not before the invoice date
    V7 Currency   INR

    all pass and amount = balance -> FULLY_PAID    all pass and amount < balance -> PARTIALLY_PAID
    anything else                 -> UNMATCHED with a reason code (the FIRST failing check) and a suggested action

Built for large data: no Odoo or database calls inside the checks. Rows are processed in batches; the invoices a
batch needs are fetched once per batch (book.prefetch), looked up by invoice number in a dict, and the UTR register
is a set. The same statement run twice produces no double proposals, because the second run finds every UTR in the
register.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher
from functools import lru_cache

UTR_RE = re.compile(r"^([A-Z]{4}\d{12}|\d{12})$")  # NEFT/RTGS: 4 letters + 12 digits, IMPS/UPI: 12 digits
REF_RE = re.compile(r"INV[\s/\-_]*(\d{2}-\d{2}|\d{4})[\s/\-_]*(\d{3,8})", re.I)  # INV/2026/00010, INV-2026-00010, INV 2026 00010, INV202600010
NAME_STOP = {"PVT", "LTD", "PRIVATE", "LIMITED", "LLP", "LLC", "CO", "COMPANY", "AND", "THE", "OF"}

CHECK_NAMES = {"V1": "UTR", "V2": "Reference", "V3": "Invoice status", "V4": "Customer", "V5": "Amount",
               "V6": "Date", "V7": "Currency"}
REASON_BY_CHECK = {"V3": "INVOICE_NOT_OPEN", "V4": "CUSTOMER_MISMATCH", "V5": "AMOUNT_EXCEEDS_BALANCE",
                   "V6": "DATE_INVALID", "V7": "CURRENCY_NOT_INR"}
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
    "CURRENCY_NOT_INR": "Hold: only INR payments are handled, check with the bank",
}
SKIP_ACTION = "Ignore: debit, not a customer payment"


# ------------------------------------------------------------------ data
@dataclass
class Invoice:
    number: str
    customer: str
    invoice_date: date
    balance: float
    state: str = "posted"
    currency: str = "INR"
    total: float = 0.0
    due_date: object = None
    payment_reference: str = ""


@dataclass
class Check:
    code: str
    name: str
    passed: object  # True / False / None (not evaluated)
    detail: str


@dataclass
class Result:
    row_no: object
    txn_date: object
    utr: str
    credit: float
    description: str
    cls: str
    reason: str
    action: str
    failed_checks: list
    checks: list
    invoice: str = ""
    balance_before: object = None
    balance_after: object = None
    customer_score: object = None
    invoice_customer: str = ""
    invoice_date: object = None
    invoice_due: object = None
    invoice_total: object = None
    invoice_ref: str = ""


# ------------------------------------------------------------------ invoice books (where invoices come from)
class DictBook:
    """Invoices held in memory (used by tests and for small runs)."""

    def __init__(self, invoices):
        self.items = {i.number: i for i in invoices}

    def prefetch(self, numbers):
        pass

    def get(self, number):
        return self.items.get(number)


class OdooBook:
    """Invoices read from Odoo, only the ones a batch needs, 200 numbers per call, cached."""

    def __init__(self, odoo, chunk=200):
        self.odoo, self.chunk, self.cache = odoo, chunk, {}

    def prefetch(self, numbers):
        need = sorted(n for n in numbers if n not in self.cache)
        for i in range(0, len(need), self.chunk):
            part = need[i:i + self.chunk]
            rows = self.odoo.search_read(
                "account.move", [["move_type", "=", "out_invoice"], ["company_id", "=", self.odoo.company_id],
                                 ["name", "in", part]],
                ["name", "partner_id", "invoice_date", "invoice_date_due", "payment_reference", "amount_total", "amount_residual", "state", "currency_id"])
            found = set()
            for r in rows:
                found.add(r["name"])
                d = r["invoice_date"]
                self.cache[r["name"]] = Invoice(
                    number=r["name"], customer=r["partner_id"][1] if r["partner_id"] else "",
                    invoice_date=datetime.strptime(d, "%Y-%m-%d").date() if isinstance(d, str) else d,
                    balance=float(r["amount_residual"]), state=r["state"], total=float(r["amount_total"]),
                    due_date=(datetime.strptime(r["invoice_date_due"], "%Y-%m-%d").date() if isinstance(r.get("invoice_date_due"), str) else None),
                    payment_reference=(r.get("payment_reference") or "") or "",
                    currency=(r["currency_id"][1] if isinstance(r.get("currency_id"), list) else "INR"))
            for n in part:
                if n not in found:
                    self.cache[n] = None  # remember "does not exist"

    def get(self, number):
        if number not in self.cache:
            self.prefetch([number])
        return self.cache[number]


# ------------------------------------------------------------------ text helpers
def find_invoice_numbers(text):
    """All invoice numbers in a narration, as Odoo writes them (INV/26-27/0001 or INV/2026/00001), no duplicates."""
    out = []
    for y, s in REF_RE.findall(text or ""):
        n = f"INV/{y}/{s}"
        if n not in out:
            out.append(n)
    return out


@lru_cache(maxsize=100000)
def _tokens(text):
    return tuple(t for t in re.sub(r"[^A-Z0-9]+", " ", text.upper()).split() if t not in NAME_STOP)


def _tok_match(a, b):
    if a == b:
        return True
    if min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)):
        return True  # SOL ~ SOLUTIONS, EDU ~ EDUCATION
    return len(a) >= 4 and len(b) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.8  # TRDRS ~ TRADERS


def customer_score(description, customer):
    """Share (0 to 1) of the customer's name words that appear in the narration. Handles shortened names."""
    want = _tokens(customer)
    have = _tokens(REF_RE.sub(" ", description or ""))
    if not want:
        return 0.0
    hit = sum(1 for w in want if any(_tok_match(w, h) for h in have))
    return hit / len(want)


NAME_THRESHOLD = 0.6


# ------------------------------------------------------------------ the engine
class ValidationEngine:
    def __init__(self, book, utr_register=None, ai_assist=None):
        """
        book          where invoices come from (DictBook / OdooBook)
        utr_register  set of UTRs already processed in earlier runs
        ai_assist     optional function(narration) -> list of invoice numbers; used ONLY when the plain reading
                      finds no invoice number. Its answer is still checked by V2 to V6 like any other reference.
        """
        self.book = book
        # a plain collection is copied; anything else with `in` and `.add` (for example a database-backed register) is used as is
        self.utr_register = utr_register if (utr_register is not None and not isinstance(utr_register, (set, frozenset, list, tuple))) else set(utr_register or ())
        self.ai_assist = ai_assist
        self.balances = {}   # running balance of invoices touched in this engine's life (part payments)
        self.new_utrs = []   # UTRs registered by this engine, in order, so the caller can store them

    # ---- batches
    def process(self, rows, batch_size=5000):
        batch = []
        for r in rows:
            batch.append(r)
            if len(batch) >= batch_size:
                yield from self._run_batch(batch)
                batch = []
        if batch:
            yield from self._run_batch(batch)

    def _run_batch(self, batch):
        refs = set()
        for r in batch:
            refs.update(find_invoice_numbers(r.get("description")))
        self.book.prefetch(refs)
        for r in batch:
            yield self.validate_row(r)

    # ---- one row
    def validate_row(self, row):
        credit = float(row.get("credit") or 0)
        debit = float(row.get("debit") or 0)
        base = dict(row_no=row.get("row_no"), txn_date=row.get("txn_date"), utr=str(row.get("utr") or ""),
                    credit=credit, description=row.get("description") or "")
        if credit <= 0 and debit > 0:
            return Result(cls="SKIPPED_DEBIT", reason="", action=SKIP_ACTION, failed_checks=[], checks=[], **base)

        checks, failed, reason = [], [], ""

        def add(code, ok, detail):
            nonlocal reason
            checks.append(Check(code, CHECK_NAMES[code], ok, detail))
            if ok is False:
                failed.append(code)

        def fail_reason(r):
            nonlocal reason
            reason = reason or r

        # V1 UTR
        utr = base["utr"].strip().upper()
        if not UTR_RE.match(utr):
            add("V1", False, f"'{base['utr']}' is not a valid UTR"); fail_reason("UTR_INVALID")
        elif utr in self.utr_register:
            add("V1", False, f"UTR {utr} was already processed"); fail_reason("UTR_DUPLICATE")
        else:
            self.utr_register.add(utr)
            self.new_utrs.append(utr)
            add("V1", True, "valid and new")

        # V2 reference
        desc = base["description"]
        refs = find_invoice_numbers(desc)
        via = ""
        if not refs and self.ai_assist:
            refs = find_invoice_numbers(" ".join(self.ai_assist(desc) or []))
            via = " (read by AI assist)"
        invoice = None
        if not refs:
            add("V2", False, "no invoice number in the narration"); fail_reason("REF_MISSING")
        elif len(refs) > 1:
            add("V2", False, "several invoices named: " + ", ".join(refs)); fail_reason("AMBIGUOUS_REFERENCE")
        else:
            invoice = self.book.get(refs[0])
            if invoice is None:
                add("V2", False, f"{refs[0]} does not exist in the ERP"); fail_reason("REF_NOT_FOUND")
            else:
                add("V2", True, f"{refs[0]} found{via}")

        before = after = score = None
        if invoice is None:
            for code in ("V3", "V4", "V5", "V6"):
                add(code, None, "not evaluated: no single invoice identified")
        else:
            before = round(self.balances.get(invoice.number, invoice.balance), 2)
            # V3 status
            if invoice.state != "posted":
                add("V3", False, f"invoice is {invoice.state}"); fail_reason("INVOICE_NOT_OPEN")
            elif before <= 0.005:
                add("V3", False, "invoice has no balance left"); fail_reason("INVOICE_NOT_OPEN")
            else:
                add("V3", True, f"posted, balance {before:,.2f}")
            # V4 customer
            score = round(customer_score(desc, invoice.customer), 2)
            if score >= NAME_THRESHOLD:
                add("V4", True, f"payer matches {invoice.customer} ({score:.0%})")
            else:
                add("V4", False, f"payer does not match {invoice.customer} ({score:.0%})"); fail_reason("CUSTOMER_MISMATCH")
            # V5 amount
            if credit <= 0:
                add("V5", False, "amount is not above 0"); fail_reason("AMOUNT_EXCEEDS_BALANCE")
            elif credit > before + 0.005:
                add("V5", False, f"amount {credit:,.2f} is more than the balance {before:,.2f}")
                fail_reason("AMOUNT_EXCEEDS_BALANCE")
            else:
                add("V5", True, f"amount {credit:,.2f} within balance {before:,.2f}")
            # V6 date
            d = row.get("txn_date")
            if isinstance(d, datetime):
                d = d.date()
            if d is not None and d < invoice.invoice_date:
                add("V6", False, f"paid on {d} before the invoice date {invoice.invoice_date}"); fail_reason("DATE_INVALID")
            else:
                add("V6", True, "not before the invoice date")

        # V7 currency
        cur = (row.get("currency") or "INR").upper()
        if cur != "INR":
            add("V7", False, f"currency {cur}"); fail_reason("CURRENCY_NOT_INR")
        else:
            add("V7", True, "INR")

        info = dict(invoice_customer=invoice.customer, invoice_date=invoice.invoice_date, invoice_due=invoice.due_date,
                    invoice_total=invoice.total, invoice_ref=invoice.payment_reference or invoice.number) if invoice else {}
        if failed:
            return Result(cls="UNMATCHED", reason=reason, action=ACTIONS[reason], failed_checks=failed, checks=checks,
                          invoice=invoice.number if invoice else "", balance_before=before, balance_after=before,
                          customer_score=score, **info, **base)
        after = round(before - credit, 2)
        cls = "FULLY_PAID" if abs(after) < 0.005 else "PARTIALLY_PAID"
        self.balances[invoice.number] = after
        return Result(cls=cls, reason="", action=ACTIONS[""], failed_checks=[], checks=checks,
                      invoice=invoice.number, balance_before=before, balance_after=after, customer_score=score, **info, **base)
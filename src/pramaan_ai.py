"""
PRAMAAN AI helpers (LangChain + AWS Bedrock). The AI only PROPOSES; the engine and the ingest rules still check.

  RefReader        reads an invoice number out of a messy narration, used by the engine ONLY when the plain rules
                   find none. Whatever it returns still goes through checks V2 to V6.
  map_headers_with_ai   proposes which column is date / narration / amount ... when the bank's headings are unknown.
                   The result is validated before use.

If Bedrock is unreachable these helpers return "nothing found" and count the error; a run never crashes because of AI.
"""
import re
from collections import OrderedDict

from pydantic import BaseModel

SYSTEM_REFS = ("You read Indian bank statement narrations. Return the customer invoice numbers that are actually written "
               "in the text, in the form INV/YYYY/NNNNN (4-digit year, 5-digit zero-padded number). If the text gives only "
               "a number and says 'of 2026', use that year. If no invoice number is written, return an empty list. "
               "Never guess and never invent a number.")
SYSTEM_HEADERS = ("You help read Indian bank statements. You get the first rows of a statement file, numbered from 0, "
                  "with each cell numbered from 0. Find the row that holds the column headings and say which column "
                  "index holds each field. Use null for a field that does not exist. 'amount' is a single amount column "
                  "used together with a Dr/Cr column ('drcr'); if the statement has separate debit and credit columns "
                  "use those instead. Never guess a column you cannot see.")


class InvoiceRefs(BaseModel):
    invoice_numbers: list[str]


class HeaderMap(BaseModel):
    header_row: int
    date: int | None = None
    description: int | None = None
    ref: int | None = None
    debit: int | None = None
    credit: int | None = None
    amount: int | None = None
    drcr: int | None = None
    balance: int | None = None


class RefReader:
    def __init__(self, llm=None, cache_size=50000):
        self._llm = llm
        self.reader = None
        self.cache = OrderedDict()
        self.cache_size = cache_size
        self.calls = 0
        self.errors = 0
        self.last_error = ""

    def _structured(self):
        if self.reader is None:
            if self._llm is None:
                from pramaan_llm import get_llm
                self._llm = get_llm("reader", max_tokens=300)
            self.reader = self._llm.with_structured_output(InvoiceRefs)
        return self.reader

    def __call__(self, narration):
        key = re.sub(r"\s+", " ", (narration or "").strip().upper())
        if key in self.cache:
            return self.cache[key]
        try:
            self.calls += 1
            out = self._structured().invoke([("system", SYSTEM_REFS), ("human", narration)]).invoice_numbers
        except Exception as e:  # network, permissions, throttling: degrade to "nothing found"
            self.errors += 1
            self.last_error = f"{type(e).__name__}: {str(e)[:200]}"
            return []
        self.cache[key] = out
        if len(self.cache) > self.cache_size:
            self.cache.popitem(last=False)
        return out


def map_headers_with_ai(grid_head, llm=None):
    """mapper_hook for pramaan_ingest.read_statement: (header_row_index, {role: column index})."""
    from pramaan_ingest import IngestError, header_ok
    if llm is None:
        from pramaan_llm import get_llm
        llm = get_llm("reader", max_tokens=400)
    lines = []
    for i, row in enumerate(grid_head[:30]):
        cells = [f"{j}={str(c).strip()[:25]}" for j, c in enumerate(row) if c is not None and str(c).strip()]
        lines.append(f"row {i}: " + " | ".join(cells))
    m = llm.with_structured_output(HeaderMap).invoke([("system", SYSTEM_HEADERS), ("human", "\n".join(lines))])
    roles = {k: v for k, v in m.model_dump().items() if k != "header_row" and v is not None}
    width = max((len(r) for r in grid_head), default=0)
    if not (0 <= m.header_row < len(grid_head)) or any(not (0 <= v < width) for v in roles.values()) or not header_ok(roles):
        raise IngestError(f"The AI could not map the statement columns reliably (it proposed {m.model_dump()}).")
    return m.header_row, roles

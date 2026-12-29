"""
PRAMAAN Phase 5 test: the Odoo poster (creates customer payments and matches them to invoices).

Run from the project folder:
    python src/phase5_test_poster.py

It uses an in-memory STAND-IN for Odoo, so it proves the poster's logic (order of steps, no double payment, partial
payments, safety checks, dry run). It cannot prove how your real Odoo behaves: that is what the one-payment trial
with src/phase5_verify_posting.py is for.
"""
import sys
from datetime import date

from phase3_test_engine import check, fails
from pramaan_poster import OdooPoster, attach_invoice_pdf


class FakeOdoo:
    company_id = 1

    def __init__(self, memo_field="memo", forget_to_reduce=False):
        self.memo_field, self.forget = memo_field, forget_to_reduce
        self.move, self.lines, self.payments, self.attach, self.notes = {}, {}, {}, {}, []
        self.fail_attach = False
        self.n = 100
        self.fail_reconcile_once = False
        self.writes = []
        self.add_invoice("INV/2026/00001", 1000.0)
        self.add_invoice("INV/2026/00002", 500.0, state="draft")

    def _id(self):
        self.n += 1
        return self.n

    def add_invoice(self, name, total, state="posted", with_pdf=True):
        i, l = self._id(), self._id()
        self.move[i] = dict(id=i, name=name, state=state, move_type="out_invoice", partner_id=[7, "Alpha Traders"],
                            amount_residual=total, payment_state="not_paid", company_id=[1, "C"])
        self.lines[l] = {"id": l, "move_id": i, "account_id.account_type": "asset_receivable", "amount_residual": total, "reconciled": False}
        if with_pdf:
            a = self._id()
            self.attach[a] = dict(id=a, name=name.replace("/", "_") + ".pdf", datas="JVBERi0xLjQ=", mimetype="application/pdf",
                                  res_model="account.move", res_id=i)

    # ---- the little part of the Odoo API the poster uses
    @staticmethod
    def _match(rec, dom):
        for f, op, v in dom:
            x = rec.get(f)
            if isinstance(x, list) and len(x) == 2 and isinstance(v, int):
                x = x[0]
            if op == "=" and x != v: return False
            if op == "ilike" and str(v).lower() not in str(x or "").lower(): return False
        return True

    def search_read(self, model, domain=None, fields=None, limit=None, order=None):
        pool = {"account.journal": {1: dict(id=1, name="Bank", code="BNK1", type="bank", company_id=[1, "C"])},
                "account.move": self.move, "account.move.line": self.lines, "account.payment": self.payments,
                "ir.attachment": self.attach}[model]
        out = [dict(r) for r in pool.values() if self._match(r, domain or [])]
        return out[:limit] if limit else out

    def call(self, model, method, **kw):
        if method == "fields_get":
            return {self.memo_field: {}, "amount": {}}
        if model == "account.payment" and method == "action_post":
            self.writes.append("post")
            for pid in kw["ids"]:
                self.payments[pid]["state"] = "in_process"
            return True
        if model == "account.payment" and method == "message_post":
            self.notes.append(kw)
            return 1
        if model == "account.move.line" and method == "reconcile":
            self.writes.append("reconcile")
            if self.fail_reconcile_once:
                self.fail_reconcile_once = False
                raise RuntimeError("Odoo exploded during reconcile")
            a, b = [self.lines[i] for i in kw["ids"]]
            amt = min(abs(a["amount_residual"]), abs(b["amount_residual"]))
            a["amount_residual"] = round(a["amount_residual"] - (amt if a["amount_residual"] > 0 else -amt), 2)
            b["amount_residual"] = round(b["amount_residual"] - (amt if b["amount_residual"] > 0 else -amt), 2)
            for l in (a, b):
                l["reconciled"] = abs(l["amount_residual"]) < 0.005
            inv_line = a if a["move_id"] in self.move else b
            if not self.forget:
                self.move[inv_line["move_id"]]["amount_residual"] = inv_line["amount_residual"]
            return {}
        raise RuntimeError(f"unsupported {model}.{method}")

    def create(self, model, vals):
        if model == "ir.attachment":
            if self.fail_attach:
                raise RuntimeError("attachment refused")
            a = self._id()
            self.attach[a] = dict(id=a, **vals)
            return a
        assert model == "account.payment"
        self.writes.append("create")
        pid, mid, l = self._id(), self._id(), self._id()
        self.payments[pid] = dict(id=pid, name=f"BNK1/2026/{len(self.payments) + 1:05d}", state="draft", move_id=[mid, "m"],
                                  amount=vals["amount"], **{self.memo_field: vals[self.memo_field]}, _vals=vals)
        self.lines[l] = {"id": l, "move_id": mid, "account_id.account_type": "asset_receivable",
                         "amount_residual": -vals["amount"], "reconciled": False}
        return pid


def item(i, utr, amount, inv="INV/2026/00001"):
    return dict(id=i, row_no=i, txn_date=date(2026, 7, 5), utr=utr, credit=amount, invoice=inv, description="x", cls="X")


def main():
    print("\nPoster, live mode (against the stand-in)")
    o = FakeOdoo()
    p = OdooPoster(o, execute=True)
    r = p([item(1, "SBIN202607050001", 400.0)])
    inv = o.move[[k for k, v in o.move.items() if v["name"] == "INV/2026/00001"][0]]
    pay = list(o.payments.values())[0]
    check("a part payment creates ONE payment and leaves the invoice partly paid (1000 - 400 = 600)", len(r) == 1 and not p.errors and inv["amount_residual"] == 600.0 and len(o.payments) == 1, str((r, p.errors, inv["amount_residual"])))
    check("the payment is an inbound customer payment with the UTR in its memo, on the statement date and amount",
          pay["_vals"]["payment_type"] == "inbound" and pay["_vals"]["partner_type"] == "customer" and "SBIN202607050001" in pay["memo"]
          and pay["_vals"]["date"] == "2026-07-05" and pay["_vals"]["amount"] == 400.0 and pay["_vals"]["partner_id"] == 7)
    check("the payment was posted and then reconciled", o.writes == ["create", "post", "reconcile"], str(o.writes))
    r = p([item(2, "SBIN202607050002", 600.0)])
    check("the second payment clears the invoice (600 - 600 = 0)", inv["amount_residual"] == 0.0 and not p.errors)

    print("\nInvoice PDF on the payment")
    o = FakeOdoo(); p = OdooPoster(o, execute=True)
    r = p([item(1, "SBIN202607050020", 300.0)])
    pay_id = list(o.payments)[0]
    on_pay = [a for a in o.attach.values() if a["res_model"] == "account.payment"]
    check("the invoice PDF is attached to the new payment (same file, on the payment record)",
          len(on_pay) == 1 and on_pay[0]["res_id"] == pay_id and on_pay[0]["name"] == "INV_2026_00001.pdf" and on_pay[0]["datas"] == "JVBERi0xLjQ=" and 1 in r and "WARNING" not in r[1])
    check("a note with the PDF is also posted in the payment's chatter", len(o.notes) == 1 and o.notes[0]["attachment_ids"] == [on_pay[0]["id"]])
    p([item(1, "SBIN202607050020", 300.0)])
    check("posting the same payment again does not attach the PDF twice", len([a for a in o.attach.values() if a["res_model"] == "account.payment"]) == 1)
    o = FakeOdoo(); o.attach.clear(); p = OdooPoster(o, execute=True)
    r = p([item(1, "SBIN202607050021", 300.0)])
    check("an invoice without a PDF still gets its payment, with a visible warning", 1 in r and len(o.payments) == 1 and "WARNING" in r[1] and "no PDF" in r[1], str(r))
    o = FakeOdoo(); o.fail_attach = True; p = OdooPoster(o, execute=True)
    r = p([item(1, "SBIN202607050022", 300.0)])
    check("if Odoo refuses the attachment, the payment is still posted and the warning says why", 1 in r and "WARNING" in r[1] and not p.errors, str(r))
    o = FakeOdoo(); p = OdooPoster(o, execute=True)
    p([item(1, "SBIN202607050023", 100.0)])
    inv_id = [k for k, v in o.move.items() if v["name"] == "INV/2026/00001"][0]
    for a in [a for a in o.attach.values() if a["res_model"] == "account.payment"]:
        del o.attach[a["id"]]
    pid = list(o.payments)[0]
    st, _ = attach_invoice_pdf(o, inv_id, "INV/2026/00001", pid, execute=False)
    n_dry = len([a for a in o.attach.values() if a["res_model"] == "account.payment"])
    st2, _ = attach_invoice_pdf(o, inv_id, "INV/2026/00001", pid, execute=True)
    check("the backfill helper: dry run attaches nothing, then it attaches once", st == "would_attach" and n_dry == 0 and st2 == "attached")

    print("\nSafety")
    o = FakeOdoo(); p = OdooPoster(o, execute=True)
    r = p([item(1, "SBIN202607050003", 1000.01)])
    check("more than the invoice owes: refused, nothing written", not r and 1 in p.errors and o.writes == [], str(p.errors))
    r = p([item(2, "SBIN202607050004", 100.0, inv="INV/2026/00002")])
    check("draft invoice: refused", not r and "not posted" in p.errors[2])
    r = p([item(3, "SBIN202607050005", 100.0, inv="INV/2026/00099")])
    check("unknown invoice: refused", not r and "not found" in p.errors[3])
    r = p([item(4, "SBIN202607050006", 100.0, inv="INV/2026/00099"), item(5, "SBIN202607050007", 100.0)])
    check("one failing row does not stop the next one", 5 in r and 4 in p.errors)

    print("\nNo double payment")
    o = FakeOdoo(); p = OdooPoster(o, execute=True)
    o.fail_reconcile_once = True
    r = p([item(1, "SBIN202607050008", 250.0)])
    check("if Odoo fails after creating the payment, the row is reported as failed", not r and 1 in p.errors and len(o.payments) == 1)
    r = p([item(1, "SBIN202607050008", 250.0)])
    inv = [v for v in o.move.values() if v["name"] == "INV/2026/00001"][0]
    check("posting it again REUSES the payment (still exactly 1 payment) and finishes the reconciliation",
          1 in r and not p.errors and len(o.payments) == 1 and inv["amount_residual"] == 750.0, f"{len(o.payments)} payments, residual {inv['amount_residual']}")
    r = p([item(1, "SBIN202607050008", 250.0)])
    check("and a third time changes nothing", 1 in r and len(o.payments) == 1 and inv["amount_residual"] == 750.0)
    o = FakeOdoo(forget_to_reduce=True); p = OdooPoster(o, execute=True)
    r = p([item(1, "SBIN202607050009", 100.0)])
    check("if the invoice balance does not fall as expected, it is flagged for checking", not r and "expected" in p.errors[1], str(p.errors))

    print("\nOther Odoo variants and dry run")
    o = FakeOdoo(memo_field="ref"); p = OdooPoster(o, execute=True)
    r = p([item(1, "SBIN202607050010", 100.0)])
    check("works when the payment field is called 'ref' instead of 'memo'", 1 in r and "SBIN202607050010" in list(o.payments.values())[0]["ref"])
    o = FakeOdoo(); p = OdooPoster(o, execute=False)
    r = p([item(1, "SBIN202607050011", 100.0), item(2, "SBIN202607050012", 5000.0)])
    check("dry run writes NOTHING, says which payments would work and which would not", o.writes == [] and 1 in r and 2 in p.errors and p.is_dry)

    print("\n" + ("ALL TESTS PASSED" if not fails else f"{len(fails)} TEST(S) FAILED: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
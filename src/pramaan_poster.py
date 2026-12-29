"""
PRAMAAN ERP poster (Phase 5): registers each APPROVED payment in Odoo as a customer payment matched to its invoice.

For every approved row it
  1. reads the invoice and checks it is posted and still owes at least the payment amount (the balance may have changed)
  2. looks for a payment that already carries this UTR; if one exists it is reused, so nothing can be created twice
  3. creates the customer payment (inbound, bank journal, the statement date and amount) and posts it
  4. reconciles the payment with the invoice (a part payment leaves the invoice partly paid)
  5. reads the invoice back and checks the balance fell by exactly the payment amount
  6. copies the invoice's PDF onto the payment (attachment and chatter), so the PDF is visible on the payment in Odoo

Safe by design: dry run unless `execute=True`; write calls are never retried automatically; a row that fails is
reported (poster.errors) and stays "approved, not posted" so it can be posted again after the cause is fixed.
Only account.payment and the reconciliation are written. No journal entries are typed by hand.
"""
from datetime import date, datetime


class PostingError(Exception):
    pass


def attach_invoice_pdf(o, inv_id, inv_name, pay_id, execute=True):
    """Copies the invoice's PDF onto the customer payment (attachment + a note in the payment's chatter).
    Returns (status, detail): attached / exists / would_attach / no_pdf / failed. Safe to repeat: never attaches twice."""
    try:
        pdfs = o.search_read("ir.attachment", [["res_model", "=", "account.move"], ["res_id", "=", inv_id],
                                               ["mimetype", "=", "application/pdf"]], ["name", "datas"], limit=1)
        if not pdfs or not pdfs[0].get("datas"):
            return "no_pdf", f"invoice {inv_name} has no PDF attached in Odoo"
        a = pdfs[0]
        have = o.search_read("ir.attachment", [["res_model", "=", "account.payment"], ["res_id", "=", pay_id],
                                               ["name", "=", a["name"]]], ["name"], limit=1)
        if have:
            return "exists", a["name"]
        if not execute:
            return "would_attach", a["name"]
        aid = o.create("ir.attachment", {"name": a["name"], "type": "binary", "datas": a["datas"], "mimetype": "application/pdf",
                                         "res_model": "account.payment", "res_id": pay_id})
        try:  # also show it in the payment's chatter; not essential
            o.call("account.payment", "message_post", ids=[pay_id], body=f"Invoice {inv_name} (PDF) attached by PRAMAAN.",
                   attachment_ids=[aid])
        except Exception:
            pass
        return "attached", a["name"]
    except Exception as e:
        return "failed", f"{type(e).__name__}: {str(e)[:200]}"


class OdooPoster:
    is_dry = False

    def __init__(self, odoo, execute=False, journal_code=None):
        self.odoo, self.execute, self.journal_code = odoo, execute, journal_code
        self.is_dry = not execute
        self.errors = {}
        self._journal = self._memo_field = None

    # ---- discovery (read only)
    def _discover(self):
        if self._journal:
            return
        dom = [["type", "=", "bank"], ["company_id", "=", self.odoo.company_id]]
        if self.journal_code:
            dom.append(["code", "=", self.journal_code])
        js = self.odoo.search_read("account.journal", dom, ["name", "code"], order="sequence, id")
        if not js:
            raise PostingError("No bank journal found in Odoo (Accounting > Configuration > Journals).")
        self._journal = js[0]
        fields = self.odoo.call("account.payment", "fields_get", attributes=["string"])
        self._memo_field = "memo" if "memo" in fields else "ref"

    # ---- one payment
    def _post_one(self, item):
        o = self.odoo
        amount = round(float(item["credit"]), 2)
        invs = o.search_read("account.move", [["name", "=", item["invoice"]], ["move_type", "=", "out_invoice"],
                                              ["company_id", "=", o.company_id]],
                             ["name", "state", "partner_id", "amount_residual", "payment_state"])
        if not invs:
            raise PostingError(f"Invoice {item['invoice']} not found in Odoo.")
        inv = invs[0]
        if inv["state"] != "posted":
            raise PostingError(f"Invoice {inv['name']} is {inv['state']}, not posted.")
        utr = str(item["utr"]).strip().upper()
        existing = o.search_read("account.payment", [[self._memo_field, "ilike", utr]], ["name", "state", "move_id", "amount"], limit=1)
        before = round(float(inv["amount_residual"]), 2)
        if existing:
            pay = existing[0]
        else:
            if amount > before + 0.005:
                raise PostingError(f"Invoice {inv['name']} now owes only {before:,.2f}; the payment is {amount:,.2f}. Nothing was posted.")
            if before <= 0.005:
                raise PostingError(f"Invoice {inv['name']} has no balance left. Nothing was posted.")
            d = item["txn_date"]
            d = d.isoformat() if isinstance(d, (date, datetime)) else str(d)
            vals = {"payment_type": "inbound", "partner_type": "customer", "partner_id": inv["partner_id"][0],
                    "amount": amount, "date": d, "journal_id": self._journal["id"],
                    self._memo_field: f"{utr} | {inv['name']} | PRAMAAN bank reconciliation"}
            pid = o.create("account.payment", vals)           # never retried
            o.call("account.payment", "action_post", ids=[pid])  # never retried
            pay = o.search_read("account.payment", [["id", "=", pid]], ["name", "state", "move_id", "amount"])[0]
        # reconcile payment line with the invoice line (skip when it is already reconciled)
        pay_lines = o.search_read("account.move.line", [["move_id", "=", pay["move_id"][0]],
                                                        ["account_id.account_type", "=", "asset_receivable"]],
                                  ["id", "amount_residual", "reconciled"])
        open_pay = [l for l in pay_lines if not l["reconciled"] and abs(l["amount_residual"]) > 0.005]
        if open_pay:
            inv_lines = o.search_read("account.move.line", [["move_id", "=", inv["id"]],
                                                           ["account_id.account_type", "=", "asset_receivable"],
                                                           ["reconciled", "=", False]], ["id"])
            if not inv_lines:
                raise PostingError(f"Payment {pay['name']} exists but invoice {inv['name']} has no open receivable line.")
            o.call("account.move.line", "reconcile", ids=[open_pay[0]["id"], inv_lines[0]["id"]])
        after = round(float(o.search_read("account.move", [["id", "=", inv["id"]]], ["amount_residual"])[0]["amount_residual"]), 2)
        expected = round(before - amount, 2) if not existing else None
        if expected is not None and abs(after - expected) > 0.01:
            raise PostingError(f"Payment {pay['name']} was created, but the invoice balance is {after:,.2f}, expected {expected:,.2f}. Check it in Odoo.")
        status, detail = attach_invoice_pdf(o, inv["id"], inv["name"], pay["id"])  # the payment carries the invoice PDF
        ref = pay["name"] or f"payment {pay['id']}"
        return ref if status in ("attached", "exists") else f"{ref} (WARNING: invoice PDF not attached: {detail})"

    def _dry_check(self, item):
        """Dry run: only reads. Says whether the posting WOULD work."""
        o = self.odoo
        invs = o.search_read("account.move", [["name", "=", item["invoice"]], ["move_type", "=", "out_invoice"],
                                              ["company_id", "=", o.company_id]], ["state", "amount_residual"])
        if not invs:
            raise PostingError(f"Invoice {item['invoice']} not found in Odoo.")
        if invs[0]["state"] != "posted" or float(item["credit"]) > float(invs[0]["amount_residual"]) + 0.005:
            raise PostingError(f"Invoice {item['invoice']} could not take this payment (state {invs[0]['state']}, balance {invs[0]['amount_residual']}).")

    def __call__(self, items):
        self.errors = {}
        refs = {}
        if self.execute:
            self._discover()
        for it in items:
            try:
                if self.execute:
                    refs[it["id"]] = self._post_one(it)
                else:
                    self._dry_check(it)
                    refs[it["id"]] = f"DRYRUN-{it['id']}"
            except Exception as e:  # one failing row must not stop the others
                self.errors[it["id"]] = f"{type(e).__name__}: {str(e)[:280]}"
        return refs
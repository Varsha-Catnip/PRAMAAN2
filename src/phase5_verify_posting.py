"""
PRAMAAN Phase 5: READ-ONLY check that what PRAMAAN says it posted is really in Odoo.

    python src/phase5_verify_posting.py

For every payment marked "posted" in the PRAMAAN database it looks in Odoo for the customer payment (found by its UTR),
compares the amount, and for every affected invoice compares the amount paid in Odoo with the total PRAMAAN posted.
Changes nothing.
"""
import sys
from collections import defaultdict

from sqlalchemy import select

from odoo_client import Odoo, OdooError
from pramaan_db import Txn, get_sessionmaker


def main():
    try:
        odoo = Odoo()
        odoo.use_company()
    except OdooError as e:
        sys.exit(f"STOP: {e}")
    sf = get_sessionmaker()
    with sf() as s:
        rows = s.execute(select(Txn).where(Txn.posted == True).order_by(Txn.id)).scalars().all()  # noqa: E712
    if not rows:
        print("Nothing is marked as posted yet.")
        return
    fields = odoo.call("account.payment", "fields_get", attributes=["string"])
    memo = "memo" if "memo" in fields else "ref"
    bad, per_inv = 0, defaultdict(float)
    print(f"{len(rows)} payment(s) marked as posted. Checking Odoo ({odoo.db})...\n")
    for t in rows:
        pay = odoo.search_read("account.payment", [[memo, "ilike", t.utr.upper()]], ["name", "state", "amount", "partner_id"], limit=1)
        if not pay:
            print(f"  MISSING  {t.utr}  {t.credit:,.2f}  {t.invoice}: no payment found in Odoo"); bad += 1; continue
        p = pay[0]
        ok = abs(p["amount"] - t.credit) < 0.01
        bad += not ok
        per_inv[t.invoice] += t.credit
        print(f"  {'ok     ' if ok else 'AMOUNT '} {p['name']}  {p['amount']:,.2f}  ({p['state']})  UTR {t.utr}  -> {t.invoice}")
    print()
    for inv, posted in per_inv.items():
        r = odoo.search_read("account.move", [["name", "=", inv], ["move_type", "=", "out_invoice"]], ["amount_total", "amount_residual", "payment_state"], limit=1)
        if not r:
            print(f"  MISSING invoice {inv}"); bad += 1; continue
        paid = round(r[0]["amount_total"] - r[0]["amount_residual"], 2)
        same = abs(paid - posted) < 0.01
        bad += not same
        print(f"  {'ok     ' if same else 'DIFFERS'} {inv}: PRAMAAN posted {posted:,.2f}; Odoo shows {paid:,.2f} paid, {r[0]['amount_residual']:,.2f} still owed ({r[0]['payment_state']})"
              + ("" if same else "   (another payment may exist on this invoice)"))
    print("\n" + ("ALL POSTED PAYMENTS ARE IN ODOO" if not bad else f"{bad} PROBLEM(S): send me this output"))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

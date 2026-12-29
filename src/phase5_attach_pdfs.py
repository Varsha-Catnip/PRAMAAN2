"""
PRAMAAN Phase 5: puts the invoice PDF onto customer payments that PRAMAAN already created in Odoo.

    python src/phase5_attach_pdfs.py              DRY RUN: shows what would be attached, changes nothing
    python src/phase5_attach_pdfs.py --execute    attaches the PDFs

New payments get their PDF automatically. This is only for payments posted before that was added.
Safe to run again: a PDF that is already on the payment is never attached twice.
"""
import argparse
import sys

from sqlalchemy import select

from odoo_client import Odoo, OdooError
from pramaan_db import Txn, get_sessionmaker
from pramaan_poster import attach_invoice_pdf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args()
    try:
        odoo = Odoo()
        odoo.use_company()
    except OdooError as e:
        sys.exit(f"STOP: {e}")
    with get_sessionmaker()() as s:
        rows = s.execute(select(Txn).where(Txn.posted == True).order_by(Txn.id)).scalars().all()  # noqa: E712
    if not rows:
        print("No payment is marked as posted yet.")
        return
    memo = "memo" if "memo" in odoo.call("account.payment", "fields_get", attributes=["string"]) else "ref"
    print(f"{'EXECUTE' if a.execute else 'DRY RUN'}: {len(rows)} posted payment(s)\n")
    bad = 0
    for t in rows:
        pay = odoo.search_read("account.payment", [[memo, "ilike", t.utr.upper()]], ["name"], limit=1)
        inv = odoo.search_read("account.move", [["name", "=", t.invoice], ["move_type", "=", "out_invoice"]], ["name"], limit=1)
        if not pay or not inv:
            print(f"  skipped  {t.utr}: payment or invoice not found in Odoo"); bad += 1; continue
        status, detail = attach_invoice_pdf(odoo, inv[0]["id"], inv[0]["name"], pay[0]["id"], execute=a.execute)
        bad += status in ("failed", "no_pdf")
        print(f"  {status:<12} {pay[0]['name']}  <- {t.invoice}  {detail}")
    print("\n" + ("Done." if a.execute else "Dry run only. Add --execute to attach.") + (f"  {bad} problem(s)." if bad else ""))


if __name__ == "__main__":
    main()

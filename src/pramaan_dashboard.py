"""
PRAMAAN Phase 7: the numbers for the Dashboard page.

Everything comes from two places: the PRAMAAN database (statements, transactions, approvals, follow-ups) and one read-only list of
customer invoices from Odoo. Nothing here writes anywhere.
"""
from collections import OrderedDict
from datetime import date

from sqlalchemy import func, select

from pramaan_db import Followup, Run, Txn
from pramaan_overdue import BUCKETS, bucket_of, inr_text  # noqa: F401


def fetch_all_invoices(odoo, today=None):
    """Every posted customer invoice (paid or not): number, total, balance, due date. Read only."""
    from pramaan_overdue import _d
    dom = [["move_type", "=", "out_invoice"], ["state", "=", "posted"]]
    if getattr(odoo, "company_id", None):
        dom.append(["company_id", "=", odoo.company_id])
    rows = odoo.search_read("account.move", dom, ["name", "partner_id", "invoice_date", "invoice_date_due", "amount_total", "amount_residual"], order="invoice_date_due asc, name asc")
    return [dict(number=r["name"], customer=r["partner_id"][1] if r.get("partner_id") else "Unknown customer", total=float(r["amount_total"] or 0), balance=float(r["amount_residual"] or 0),
                 due=_d(r.get("invoice_date_due")) or _d(r.get("invoice_date"))) for r in rows]


def compact(v):
    """12.7 L / 1.27 Cr style short amount for chart labels (Indian units)."""
    v = float(v)
    return f"{v / 1e7:.2f} Cr" if v >= 1e7 else f"{v / 1e5:.1f} L" if v >= 1e5 else f"{v / 1e3:.1f} K" if v >= 1e3 else f"{v:.0f}"


def _pct(part, whole):
    return round(100 * part / whole) if whole else 0


def invoice_figures(invoices, today):
    n = len(invoices)
    billed = round(sum(i["total"] for i in invoices), 2)
    owed = round(sum(i["balance"] for i in invoices), 2)
    paid = [i for i in invoices if i["balance"] <= 0.005]
    partly = [i for i in invoices if 0.005 < i["balance"] < i["total"] - 0.005]
    late = [i for i in invoices if i["balance"] > 0.005 and i.get("due") and (today - i["due"]).days > 0]
    late_amt = round(sum(i["balance"] for i in late), 2)
    buckets = []
    for key, label, _lo, _hi in BUCKETS:
        items = [i for i in invoices if i["balance"] > 0.005 and i.get("due") and bucket_of((today - i["due"]).days) == key]
        amt = round(sum(i["balance"] for i in items), 2)
        buckets.append(dict(key=key, label=label, count=len(items), amount=amt, pct=_pct(amt, late_amt) if key != "current" else 0))
    return dict(count=n, billed=billed, owed=owed, collected=round(billed - owed, 2), collected_pct=_pct(billed - owed, billed), paid=len(paid), partly=len(partly),
                open=n - len(paid), late_count=len(late), late_amount=late_amt, buckets=buckets)


def _listing(lines, limit=10):
    more = [f"+ {len(lines) - limit} more"] if len(lines) > limit else []
    return "\n".join(lines[:limit] + more)


def board(invoices, txns, today):
    """Chart series; every item carries the detail text shown on hover."""
    rs = lambda v: f"Rs {v:,.2f}"
    line = lambda i: f"{i['number']}  {i['customer']}  {rs(i['balance'])}"
    groups = [("Fully paid", "#5ED34A", [i for i in invoices if i["balance"] <= 0.005]),
              ("Partly paid", "#FFC93C", [i for i in invoices if 0.005 < i["balance"] < i["total"] - 0.005]),
              ("Unmatched", "#F0453A", [i for i in invoices if i["balance"] >= i["total"] - 0.005 and i["balance"] > 0.005])]
    status = [dict(label=l, color=c, value=len(x), tip=_listing([f"{i['number']}  {i['customer']}" for i in x]) or "None") for l, c, x in groups]
    match = []
    for key, label, color in (("FULLY_PAID", "Fully paid", "#5ED34A"), ("PARTIALLY_PAID", "Partly paid", "#FFC93C"), ("UNMATCHED", "Unmatched", "#F0453A")):
        x = [t for t in txns if t.cls == key]
        match.append(dict(label=label, color=color, value=len(x), tip=_listing([f"{t.utr or 'No UTR'}  {t.invoice or '-'}  {rs(float(t.credit or 0))}" for t in x]) or "None"))
    late = [i for i in invoices if i["balance"] > 0.005 and i.get("due") and (today - i["due"]).days > 0]
    colors = {"d1_30": "#5ED34A", "d31_60": "#FFC93C", "d61_90": "#FF8A3D", "d90": "#F0453A"}
    aging = []
    for key, label, _lo, _hi in BUCKETS:
        if key in colors:
            x = [i for i in late if bucket_of((today - i["due"]).days) == key]
            aging.append(dict(label=label, color=colors[key], value=len(x), tip=_listing([line(i) for i in x]) or "No invoices"))
    who = {}
    for i in late:
        who.setdefault(i["customer"], []).append(i)
    top = sorted(who.items(), key=lambda kv: -sum(i["balance"] for i in kv[1]))[:5]
    customers = [dict(label=n, value=round(sum(i["balance"] for i in x), 2), count=len(x), tip=_listing([line(i) for i in x])) for n, x in top]
    months = {}
    for t in txns:
        if t.txn_date:
            months.setdefault(t.txn_date.strftime("%Y-%m"), []).append(t)
    monthly = [dict(label=x[0].txn_date.strftime("%b %y"), color="#5ED34A", value=len(x),
                    tip=f"{len(x)} payments\n{rs(sum(float(t.credit or 0) for t in x))}\n{sum(t.cls == 'UNMATCHED' for t in x)} unmatched") for _k, x in sorted(months.items())]
    return dict(invoices=len(invoices), lines=len(txns), with_payment=len({t.invoice for t in txns if t.cls != "UNMATCHED" and t.invoice}),
                late=len(late), late_tip=_listing([line(i) for i in late]) or "None", status=status, match=match, aging=aging, customers=customers, monthly=monthly)


def build_dashboard(sf, invoices, today=None, invoice_error=None):
    """Returns one dict with every figure and chart series the page shows. `invoices` may be None if Odoo could not be read."""
    today = today or date.today()
    from pramaan_overdue import apply_matched, matched_payments
    if invoices is not None:
        invoices = apply_matched(invoices, matched_payments(sf))
    out = dict(today=today, invoice_error=invoice_error, inv=invoice_figures(invoices, today) if invoices is not None else None)
    with sf() as s:
        runs = dict(s.execute(select(Run.status, func.count()).group_by(Run.status)).all())
        out["statements"] = dict(count=sum(runs.values()), waiting=runs.get("WAITING_APPROVAL", 0), done=runs.get("DONE", 0), failed=runs.get("FAILED", 0),
                                 rows=int(s.execute(select(func.coalesce(func.sum(Run.rows_total), 0))).scalar() or 0))
        # one payment counts once, even when the same statement is read again (for example as .xlsx and then .csv)
        rank = {"FULLY_PAID": 0, "PARTIALLY_PAID": 1, "UNMATCHED": 2}
        uniq, seen = {}, {}
        for t in s.execute(select(Txn).where(Txn.cls != "SKIPPED_DEBIT").order_by(Txn.run_id, Txn.row_no)).scalars():
            k = (t.txn_date, t.credit) if t.reason == "UTR_INVALID" or not t.utr else t.utr.strip().upper()
            seen[(t.run_id, k)] = n = seen.get((t.run_id, k), 0) + 1  # a repeated line inside one statement stays visible
            if (k, n) not in uniq or rank.get(t.cls, 3) < rank.get(uniq[(k, n)].cls, 3):
                uniq[(k, n)] = t
        cls, why = {}, {}
        for t in uniq.values():
            n, a = cls.get(t.cls, (0, 0.0))
            cls[t.cls] = (n + 1, a + float(t.credit or 0))
            if t.cls == "UNMATCHED":
                why[t.reason] = why.get(t.reason, 0) + 1
        out["reasons"] = sorted(why.items(), key=lambda x: -x[1])
        credits = len(uniq)
        total_amt = sum(a for _n, a in cls.values())
        seg = []
        for key, label in (("FULLY_PAID", "Fully paid"), ("PARTIALLY_PAID", "Partly paid"), ("UNMATCHED", "Unmatched")):
            n, a = cls.get(key, (0, 0.0))
            seg.append(dict(key=key, css={"FULLY_PAID": "f", "PARTIALLY_PAID": "p", "UNMATCHED": "u"}[key], label=label, count=n, amount=round(a, 2), pct=_pct(n, credits)))
        # donut geometry: circumference of r=15.9155 is 100, so a segment's length equals its percentage
        pos = 0.0
        for g in seg:
            share = 100 * g["count"] / credits if credits else 0
            g["dash"], g["offset"] = round(share, 2), round(-pos, 2)
            pos += share
        out["matches"] = dict(segments=seg, credits=credits, amount=round(total_amt, 2), debits=0)
        dec = {k: (n, float(a or 0)) for k, n, a in s.execute(select(Txn.decision, func.count(), func.sum(Txn.credit)).where(Txn.decision != "NA").group_by(Txn.decision)).all()}
        posted = s.execute(select(func.count()).where(Txn.posted.is_(True))).scalar() or 0
        decided = sum(dec.get(k, (0, 0))[0] for k in ("PENDING", "APPROVED", "REJECTED"))
        out["approvals"] = dict(pending=dec.get("PENDING", (0, 0))[0], approved=dec.get("APPROVED", (0, 0))[0], rejected=dec.get("REJECTED", (0, 0))[0],
                                approved_amount=round(dec.get("APPROVED", (0, 0))[1], 2), pending_amount=round(dec.get("PENDING", (0, 0))[1], 2), total=decided, posted=posted,
                                not_posted=max(dec.get("APPROVED", (0, 0))[0] - posted, 0))
        for k in ("pending", "approved", "rejected"):
            out["approvals"][k + "_pct"] = _pct(out["approvals"][k], decided)
        months = OrderedDict()
        for d, c in s.execute(select(Txn.txn_date, Txn.credit).where(Txn.credit > 0).order_by(Txn.txn_date)).all():
            if d:
                months[d.strftime("%Y-%m")] = months.get(d.strftime("%Y-%m"), 0.0) + float(c or 0)
        top = max(months.values(), default=0)
        out["months"] = [dict(label=date(int(k[:4]), int(k[5:]), 1).strftime("%b %y"), amount=round(v, 2), short=compact(v), pct=max(_pct(v, top), 2) if v else 0) for k, v in months.items()][-12:]
        out["board"] = board(invoices or [], list(uniq.values()), today)
        from pramaan_inbox import received_count
        fu = dict(s.execute(select(Followup.status, func.count()).group_by(Followup.status)).all())
        last = s.execute(select(func.max(Followup.created_at)).where(Followup.status == "SENT")).scalar()
        out["followups"] = dict(received=received_count(), sent=fu.get("SENT", 0), dry=fu.get("DRY", 0), failed=fu.get("FAILED", 0), last=last,
                                customers=s.execute(select(func.count(func.distinct(Followup.customer_key))).where(Followup.status == "SENT")).scalar() or 0)
    return out

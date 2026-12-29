"""
PRAMAAN Phase 2, step 1: READ-ONLY look at your Odoo. Changes nothing.

Run from the project folder:
    python src/phase2_check_odoo.py

It shows: connection, your company (GSTIN, state, currency), the GST taxes, sales journals, payment terms,
fiscal positions, the Indian states we need, and whether the sample customers or invoices already exist.
Copy everything it prints and send it back; the loader script is built from this.
"""
import os
import sys

from odoo_client import Odoo, OdooError

STATES_NEEDED = ["Karnataka", "Telangana", "Tamil Nadu", "Kerala", "Maharashtra", "Delhi"]
CUSTOMERS = ["Sri Lakshmi Traders", "Kaveri Digital Solutions Pvt Ltd", "Mysore Sandal Crafts LLP",
             "Bharat Agro Systems Pvt Ltd", "Nilgiri Healthcare Services", "Malabar Logistics Pvt Ltd",
             "Deccan Precision Tools", "Aarav Retail Ventures", "Cauvery Education Trust", "Rajdhani Software Hub"]
problems = []


def section(title):
    print(f"\n=== {title}")


def safe(label, fn):
    try:
        return fn()
    except OdooError as e:
        print(f"  could not read {label}: {str(e).splitlines()[0]}")
        problems.append(label)
    except Exception as e:  # keep going, show what we can
        print(f"  could not read {label}: {e}")
        problems.append(label)


def main():
    try:
        odoo = Odoo()
    except OdooError as e:
        sys.exit(f"STOP: {e}")
    print(f"Odoo: {odoo.url}   database: {odoo.db}")

    section("1. Connection and company")
    try:
        comp = odoo.use_company()
    except OdooError as e:
        sys.exit(f"STOP: {e}")
    full = odoo.search_read("res.company", [("id", "=", comp["id"])],
                            ["name", "vat", "state_id", "country_id", "currency_id", "street", "city", "zip"])[0]
    print(f"  connected OK. Company id {full['id']}: {full['name']}")
    print(f"  GSTIN (vat): {full['vat'] or '(EMPTY, set it in Odoo > Settings > Companies)'}")
    print(f"  state: {full['state_id']}   country: {full['country_id']}   currency: {full['currency_id']}")
    print(f"  address: {full['street']}, {full['city']} {full['zip']}")
    if not full["vat"]:
        problems.append("company GSTIN empty")
    if not full["currency_id"] or full["currency_id"][1] != "INR":
        problems.append("company currency is not INR")

    section("2. Installed accounting modules")
    mods = safe("modules", lambda: odoo.search_read(
        "ir.module.module", [("name", "in", ["account", "l10n_in", "l10n_in_edi", "base_vat", "account_payment"]),
                             ("state", "=", "installed")], ["name"]))
    if mods is not None:
        print("  installed:", ", ".join(sorted(m["name"] for m in mods)) or "none of the expected ones")
        if "l10n_in" not in [m["name"] for m in mods]:
            problems.append("l10n_in (India accounting) not installed")

    section("3. Sales taxes and accounting chart (company " + str(comp["id"]) + ")")
    chart = safe("chart template", lambda: odoo.search_read("res.company", [("id", "=", comp["id"])], ["chart_template"]))
    if chart:
        print(f"  chart of accounts loaded: {chart[0].get('chart_template')}")
    n_acc = safe("accounts", lambda: odoo.search_count("account.account", [("company_ids", "in", [comp["id"]])]))
    print(f"  number of accounts: {n_acc}")
    taxes = safe("taxes", lambda: odoo.search_read(
        "account.tax", [("type_tax_use", "=", "sale"), ("company_id", "=", comp["id"]), ("active", "in", [True, False])],
        ["name", "amount", "amount_type", "children_tax_ids", "active", "tax_group_id"], order="amount, name"))
    if taxes is not None:
        for t in taxes:
            print(f"  id {t['id']:>4}  {t['name']:<32} {t['amount']:>5}%  {t['amount_type']}  "
                  f"children={len(t['children_tax_ids'])}  active={t.get('active')}  group={t.get('tax_group_id')}")
        gst_markers = ("gst", "cgst", "sgst", "igst", "central tax", "state tax", "integrated tax")

        def is_gst_tax(tax):
            text = tax["name"].lower()
            tax_group = tax.get("tax_group_id")
            if isinstance(tax_group, (list, tuple)) and len(tax_group) > 1:
                text += " " + str(tax_group[1]).lower()
            return any(marker in text for marker in gst_markers)

        gst = [t for t in taxes if is_gst_tax(t)]
        print(f"  ({len(taxes)} sale taxes in total, {len(gst)} of them GST)")
        if not gst:
            problems.append("no GST taxes")
    pur = safe("purchase taxes", lambda: odoo.search_count(
        "account.tax", [("type_tax_use", "=", "purchase"), ("company_id", "=", comp["id"])]))
    print(f"  purchase taxes: {pur}")

    section("4. Sales and bank journals")
    js = safe("journals", lambda: odoo.search_read(
        "account.journal", [("company_id", "=", comp["id"]), ("type", "in", ["sale", "bank", "cash"])],
        ["name", "type", "code"]))
    for j in js or []:
        print(f"  id {j['id']:>4}  {j['type']:<5} {j['code']:<6} {j['name']}")

    section("5. Payment terms")
    pts = safe("payment terms", lambda: odoo.search_read("account.payment.term", [], ["name"]))
    for p in pts or []:
        print(f"  id {p['id']:>4}  {p['name']}")

    section("6. Fiscal positions")
    fps = safe("fiscal positions", lambda: odoo.search_read(
        "account.fiscal.position", [("company_id", "=", comp["id"])], ["name", "auto_apply"]))
    for f in fps or []:
        print(f"  id {f['id']:>4}  {f['name']}  auto_apply={f['auto_apply']}")
    if fps is not None and not fps:
        print("  none")

    section("7. India: currency and states")
    cur = safe("currency", lambda: odoo.search_read("res.currency", [("name", "=", "INR"), ("active", "in", [True, False])],
                                                    ["name", "active"]))
    print("  INR currency:", cur)
    india = safe("country", lambda: odoo.search_read("res.country", [("code", "=", "IN")], ["name"]))
    if india:
        states = odoo.search_read("res.country.state", [("country_id", "=", india[0]["id"])], ["name", "code"])
        have = {s["name"]: s["code"] for s in states}
        for n in STATES_NEEDED:
            hit = [k for k in have if k.lower() == n.lower() or n.lower() in k.lower()]
            print(f"  {n:<14} -> {hit if hit else 'NOT FOUND'}")
            if not hit:
                problems.append(f"state {n}")

    section("8. Existing sample data (should be 0 before loading)")
    n_inv = safe("invoices", lambda: odoo.search_count("account.move", [("move_type", "=", "out_invoice"),
                                                                          ("company_id", "=", comp["id"])]))
    n_cust = safe("customers", lambda: odoo.search_count("res.partner", [("name", "in", CUSTOMERS)]))
    print(f"  customer invoices already in this company: {n_inv}")
    print(f"  sample customers already present: {n_cust}")

    section("Summary")
    if problems:
        print("  To look at before loading:", "; ".join(problems))
    else:
        print("  Everything needed was found.")
    print("  Copy the whole output above and send it back.")


if __name__ == "__main__":
    main()
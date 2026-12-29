"""
PRAMAAN Phase 2: load the 10 customers and 25 invoices into Odoo, post them, and attach every PDF.

Run from the project folder (the one that contains src and data):
    python src/phase2_load_odoo.py                      DRY RUN: shows the plan, changes nothing
    python src/phase2_load_odoo.py --execute --limit 2  create only the first 2 invoices (a safe trial)
    python src/phase2_load_odoo.py --execute            create everything that is still missing
    python src/phase2_load_odoo.py --verify             read-only: compare Odoo with the master sheet

Safe to run again: customers and invoices that already exist are skipped (found by GSTIN/name and by invoice
number), an invoice that was created but not posted is posted, a missing PDF is attached. Nothing is deleted.
Needs data/master_invoices.xlsx and data/invoice_pdfs/*.pdf from Phase 1, and the .env settings.
"""
import argparse
import base64
import json
import os
import re
import sys

import pandas as pd

from odoo_client import ROOT, Odoo, OdooError

DATA = os.path.join(ROOT, "data")
MASTER = os.path.join(DATA, "master_invoices.xlsx")
PDF_DIR = os.path.join(DATA, "invoice_pdfs")
MAP_FILE = os.path.join(DATA, "odoo_map.json")

# taxes we never want to pick for a normal sale
SKIP_WORDS = ("rc", "reverse", "import", "export", "sez", "lut", "exempt", "nil", "composition", "cess", "inclusive",
              "tcs", "tds", "rcm")


def die(msg):
    sys.exit("STOP: " + msg)


# ------------------------------------------------------------------ discovery
def resolve_taxes(odoo, needed):
    """needed = set of (kind, rate) with kind 'GST' (CGST+SGST group) or 'IGST'. Returns {(kind, rate): tax}."""
    taxes = odoo.search_read(
        "account.tax", [["type_tax_use", "=", "sale"], ["company_id", "=", odoo.company_id], ["active", "=", True]],
        ["name", "amount", "amount_type", "price_include"])
    cands = {}
    for t in taxes:
        n = t["name"].lower()
        if t.get("price_include") or any(re.search(r"\b" + w + r"\b", n) for w in SKIP_WORDS):
            continue
        if "igst" in n:
            kind = "IGST"
        elif "gst" in n and (t["amount_type"] == "group" or not any(x in n for x in ("sgst", "cgst", "utgst"))):
            kind = "GST"
        else:
            continue
        m = re.search(r"(\d+(?:\.\d+)?)\s*%", t["name"])
        rate = float(m.group(1)) if m else float(t["amount"] or 0)
        cands.setdefault((kind, rate), []).append(t)
    found, missing = {}, []
    for key in sorted(needed):
        opts = cands.get(key, [])
        if not opts:
            missing.append(key)
            continue
        opts.sort(key=lambda t: (len(t["name"]), t["id"]))
        found[key] = opts[0]
        if len(opts) > 1:
            print(f"  note: several taxes fit {key}: {[o['name'] for o in opts]}; using '{opts[0]['name']}'")
    if missing:
        names = sorted(t["name"] for t in taxes)
        die(f"No sales tax found for {missing}. Sale taxes in this company: {names}")
    return found


def discover(odoo, customers, invoices, lines):
    ctx = {}
    comp = odoo.search_read("res.company", [["id", "=", odoo.company_id]], ["name", "vat", "state_id"])[0]
    ctx["company"] = comp
    state_code = (comp["vat"] or "")[:2]
    india = odoo.search_read("res.country", [["code", "=", "IN"]], ["name"])
    if not india:
        die("Country India not found in Odoo.")
    ctx["india"] = india[0]["id"]
    ctx["states"] = {}
    for st in sorted(set(customers["state"])):
        rows = odoo.search_read("res.country.state", [["country_id", "=", ctx["india"]], ["name", "=", st]], ["name"])
        if not rows:
            die(f"State '{st}' not found in Odoo.")
        ctx["states"][st] = rows[0]["id"]
    journals = odoo.search_read("account.journal", [["type", "=", "sale"], ["company_id", "=", odoo.company_id]],
                                ["name", "code"], order="sequence, id")
    if not journals:
        die("No sales journal found for the company.")
    ctx["journal"] = journals[0]
    needed = set()
    for _, inv in invoices.iterrows():
        kind = "GST" if str(inv["customer_gstin"])[:2] == state_code else "IGST"
        needed.add((kind, float(inv["gst_rate"])))
    ctx["taxes"] = resolve_taxes(odoo, needed)
    ctx["state_code"] = state_code
    pf = odoo.call("res.partner", "fields_get", attributes=["string"])
    ctx["partner_fields"] = set(pf)
    return ctx


# ------------------------------------------------------------------ small helpers
def tax_for(ctx, inv):
    kind = "GST" if str(inv["customer_gstin"])[:2] == ctx["state_code"] else "IGST"
    return ctx["taxes"][(kind, float(inv["gst_rate"]))]


def find_partner(odoo, row):
    rows = odoo.search_read("res.partner", [["vat", "=", row["gstin"]]], ["name", "vat"], limit=1)
    if not rows:
        rows = odoo.search_read("res.partner", [["name", "=", row["customer_name"]]], ["name", "vat"], limit=1)
    return rows[0]["id"] if rows else None


def find_invoice(odoo, number):
    rows = odoo.search_read(
        "account.move", [["move_type", "=", "out_invoice"], ["company_id", "=", odoo.company_id],
                         "|", ["name", "=", number], ["payment_reference", "=", number]],
        ["name", "state", "partner_id"], limit=1)
    return rows[0] if rows else None


def find_attachment(odoo, move_id, fname):
    rows = odoo.search_read("ir.attachment", [["res_model", "=", "account.move"], ["res_id", "=", move_id],
                                              ["name", "=", fname]], ["name"], limit=1)
    return rows[0]["id"] if rows else None


def clean_email(text):
    return str(text).split()[0].strip() if str(text).strip() else ""


# ------------------------------------------------------------------ load
def load(odoo, ctx, customers, invoices, lines, execute, limit):
    cmap = {}
    print("\nCustomers")
    for _, c in customers.iterrows():
        pid = find_partner(odoo, c)
        if pid:
            print(f"  exists   {c['customer_name']} (id {pid})")
        elif not execute:
            print(f"  WOULD CREATE  {c['customer_name']}  GSTIN {c['gstin']}  {c['city']}, {c['state']}")
        else:
            vals = {"name": c["customer_name"], "is_company": True, "company_type": "company", "vat": c["gstin"],
                    "email": clean_email(c["email"]), "city": c["city"], "country_id": ctx["india"],
                    "state_id": ctx["states"][c["state"]]}
            if "l10n_in_gst_treatment" in ctx["partner_fields"]:
                vals["l10n_in_gst_treatment"] = "regular"
            try:
                pid = odoo.create("res.partner", vals)
            except OdooError as e:
                die(f"Could not create customer {c['customer_name']}:\n{e}")
            print(f"  created  {c['customer_name']} (id {pid})")
        cmap[c["customer_code"]] = pid

    print("\nInvoices")
    todo = invoices.head(limit) if limit else invoices
    imap, created = {}, 0
    for _, inv in todo.iterrows():
        num = inv["invoice_number"]
        fname = os.path.basename(inv["image_file"]).replace(".png", ".pdf")
        pdf_path = os.path.join(PDF_DIR, fname)
        if not os.path.exists(pdf_path):
            die(f"Missing PDF {pdf_path}. Run src/phase1_make_pdfs.py first.")
        tax = tax_for(ctx, inv)
        ex = find_invoice(odoo, num)
        if not execute:
            if ex:
                print(f"  exists   {num} ({ex['state']})")
            else:
                print(f"  WOULD CREATE  {num}  {inv['customer_name']}  total {inv['total']:,.2f}  tax '{tax['name']}'")
            continue
        pid = cmap.get(inv["customer_code"])
        if not pid:
            die(f"No customer id for {inv['customer_code']}")
        if ex:
            mid, state = ex["id"], ex["state"]
        else:
            ilines = []
            for _, ln in lines[lines["invoice_number"] == num].iterrows():
                ilines.append([0, 0, {"name": f"{ln['description']} (HSN/SAC {ln['hsn_sac']})",
                                      "quantity": float(ln["quantity"]), "price_unit": float(ln["unit_price"]),
                                      "tax_ids": [[6, 0, [tax["id"]]]]}])
            vals = {"move_type": "out_invoice", "name": num, "partner_id": pid,
                    "invoice_date": str(pd.Timestamp(inv["invoice_date"]).date()),
                    "invoice_date_due": str(pd.Timestamp(inv["due_date"]).date()),
                    "journal_id": ctx["journal"]["id"], "company_id": odoo.company_id,
                    "payment_reference": inv["payment_reference"], "invoice_line_ids": ilines}
            try:
                mid = odoo.create("account.move", vals)
            except OdooError as e:
                die(f"Could not create invoice {num}:\n{e}")
            state, created = "draft", created + 1
        if state == "draft":
            try:
                odoo.call("account.move", "action_post", ids=[mid])
            except OdooError as e:
                die(f"Invoice {num} was created (id {mid}) but posting failed:\n{e}\nFix the cause and run again; "
                    "the script will post it.")
        got = odoo.search_read("account.move", [["id", "=", mid]], ["name", "state"])[0]
        if got["name"] != num:
            die(f"Odoo numbered the invoice '{got['name']}' instead of '{num}' (id {mid}). Stopping so numbers do not drift. "
                "Send me this message.")
        aid = find_attachment(odoo, mid, fname)
        if not aid:
            with open(pdf_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            try:
                aid = odoo.create("ir.attachment", {"name": fname, "type": "binary", "datas": b64,
                                                    "mimetype": "application/pdf", "res_model": "account.move",
                                                    "res_id": mid})
            except OdooError as e:
                die(f"Could not attach PDF to {num}:\n{e}")
            try:  # also show it in the invoice's chatter; not essential
                odoo.call("account.move", "message_post", ids=[mid], body="Customer invoice PDF attached by PRAMAAN.",
                          attachment_ids=[aid])
            except OdooError as e:
                print(f"  (note) chatter message for {num} not posted: {str(e).splitlines()[0]}")
        imap[num] = {"move_id": mid, "partner_id": pid, "attachment_id": aid}
        print(f"  {'created ' if not ex else 'resumed '} {num} -> id {mid}, posted, PDF attached")

    if not execute:
        print("\nDRY RUN: nothing was changed. Add --execute to create these.")
        return None
    old = json.load(open(MAP_FILE)) if os.path.exists(MAP_FILE) else {"customers": {}, "invoices": {}}
    old["customers"].update({k: v for k, v in cmap.items() if v})
    old["invoices"].update(imap)
    json.dump(old, open(MAP_FILE, "w"), indent=2)
    print(f"\nCreated {created} new invoice(s). Ids saved in {MAP_FILE}")
    return old


# ------------------------------------------------------------------ verify
def verify(odoo, invoices, limit=None):
    print("\nVerifying Odoo against the master sheet")
    todo = invoices.head(limit) if limit else invoices
    problems, ok = [], 0
    names = {}
    for _, inv in todo.iterrows():
        num = inv["invoice_number"]
        ex = find_invoice(odoo, num)
        if not ex:
            problems.append(f"{num}: not found in Odoo")
            continue
        rec = odoo.search_read(
            "account.move", [["id", "=", ex["id"]]],
            ["name", "state", "partner_id", "invoice_date", "invoice_date_due", "amount_untaxed", "amount_tax",
             "amount_total", "amount_residual", "payment_state", "payment_reference"])[0]
        bad = []
        if rec["name"] != num: bad.append(f"name {rec['name']}")
        if rec["state"] != "posted": bad.append(f"state {rec['state']}")
        if rec["partner_id"][1] != inv["customer_name"]: bad.append(f"customer {rec['partner_id'][1]}")
        if rec["invoice_date"] != str(pd.Timestamp(inv["invoice_date"]).date()): bad.append(f"date {rec['invoice_date']}")
        if rec["invoice_date_due"] != str(pd.Timestamp(inv["due_date"]).date()): bad.append(f"due {rec['invoice_date_due']}")
        for fld, col in (("amount_untaxed", "subtotal"), ("amount_total", "total")):
            if abs(rec[fld] - float(inv[col])) > 0.01:
                bad.append(f"{fld} {rec[fld]} vs {inv[col]}")
        tax_sheet = float(inv["cgst"]) + float(inv["sgst"]) + float(inv["igst"])
        if abs(rec["amount_tax"] - tax_sheet) > 0.01: bad.append(f"tax {rec['amount_tax']} vs {tax_sheet}")
        if rec["payment_reference"] != inv["payment_reference"]: bad.append("payment reference")
        if abs(rec["amount_residual"] - float(inv["total"])) > 0.01 and rec["payment_state"] == "not_paid":
            bad.append("residual differs from total")
        fname = os.path.basename(inv["image_file"]).replace(".png", ".pdf")
        if not find_attachment(odoo, ex["id"], fname): bad.append("PDF not attached")
        if bad:
            problems.append(f"{num}: " + "; ".join(bad))
        else:
            ok += 1
    print(f"  {ok} of {len(todo)} invoices match the master sheet exactly "
          "(number, customer, dates, subtotal, tax, total, posted, PDF attached).")
    if problems:
        print("  PROBLEMS:")
        for p in problems:
            print("   -", p)
    return not problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true", help="really create records in Odoo")
    ap.add_argument("--verify", action="store_true", help="only compare Odoo with the master sheet")
    ap.add_argument("--limit", type=int, default=0, help="only the first N invoices")
    a = ap.parse_args()
    if not os.path.exists(MASTER):
        die("data/master_invoices.xlsx not found. Run the Phase 1 scripts first.")
    customers = pd.read_excel(MASTER, sheet_name="Customers").rename(
        columns={"customer_name": "customer_name", "city": "city", "state": "state"})
    invoices = pd.read_excel(MASTER, sheet_name="Invoices")
    lines = pd.read_excel(MASTER, sheet_name="Lines")
    customers["gstin"] = customers["gstin"].astype(str)
    try:
        odoo = Odoo()
        comp = odoo.use_company()
        print(f"Odoo {odoo.url}  db {odoo.db}  company {comp['name']}  mode: "
              f"{'VERIFY' if a.verify else 'EXECUTE' if a.execute else 'DRY RUN'}")
        if a.verify:
            sys.exit(0 if verify(odoo, invoices, a.limit) else 1)
        ctx = discover(odoo, customers, invoices, lines)
        print(f"  sales journal: {ctx['journal']['code']} {ctx['journal']['name']}")
        for (kind, rate), t in sorted(ctx["taxes"].items()):
            print(f"  tax {kind} {rate:g}% -> '{t['name']}' (id {t['id']})")
        load(odoo, ctx, customers, invoices, lines, a.execute, a.limit)
        if a.execute:
            sys.exit(0 if verify(odoo, invoices, a.limit) else 1)
    except OdooError as e:
        die(str(e))


if __name__ == "__main__":
    main()

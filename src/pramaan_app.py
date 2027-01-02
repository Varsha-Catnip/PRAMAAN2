"""
PRAMAAN Finance web app (FastAPI).

  /login, /logout      username and password (bcrypt hashes), signed session cookie, lockout after repeated failures
  /review              Payment review. Each payment is one slim row (customer, invoice, amount, class). A drop-down opens the
                       matched details: UTR / reference, customer name and amount, bank statement against invoice, side by side.
                       The invoice number opens the invoice PDF inside the page. Approve / Reject per row or in bulk; an
                       approval RESUMES the paused LangGraph run and only then is the payment posted to Odoo
  /invoice/<no>/pdf    the invoice PDF (read from Odoo), for the in-page viewer

Bank statements are not uploaded here: they arrive through the bank-statement folder (the Robot, Phase 8) or
the daily robot run.

Settings (.env):  PRAMAAN_POST_MODE=dry|live (default dry; printed in the terminal, not shown on the page)
                  PRAMAAN_USE_AI=on|off   PRAMAAN_AGENTS=on|off   PRAMAAN_SECRET_KEY (created in data/secret.key when missing)
Security: CSRF token on every POST, no inline JavaScript (Content-Security-Policy), all text escaped, every page except
/login needs a signed-in user, decisions are stored with the user's name.
"""
import base64
import hmac
from urllib.parse import urlencode
import json
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from datetime import date, datetime

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from jinja2 import DictLoader, Environment, select_autoescape
from markupsafe import Markup
from sqlalchemy import delete, func, select
from starlette.middleware.sessions import SessionMiddleware
from starlette.templating import Jinja2Templates

from pramaan_audit import CATEGORIES, TEAMS, csv_bytes, log as audit_log, query as audit_query
from pramaan_audit import users as audit_users
from pramaan_db import UtrRegisterRow, apply_decisions, Followup, Run, Txn, get_sessionmaker, login_info, run_counts
from pramaan_mail import MailSettings, send_mail
from pramaan_dashboard import build_dashboard, fetch_all_invoices
from pramaan_engine import find_invoice_numbers
from pramaan_overdue import email_problem, matched_payments, build_report, fetch_open_invoices, inr_text, report_workbook
from pramaan_engine import ACTIONS, REF_RE, find_invoice_numbers
from pramaan_llm import ROOT
from pramaan_web_assets import CSS, ICONS, JS, TEMPLATES
from pramaan_workflow import build_graph, build_real_deps, checkpointer, post_approved_rows, resume_run

PER_PAGE = 30
RS = "\u20b9"
LABELS = {"FULLY_PAID": "Fully paid", "PARTIALLY_PAID": "Partly paid", "UNMATCHED": "Unmatched", "SKIPPED_DEBIT": "Debit"}
LOCK_AFTER, LOCK_SECONDS = 5, 300
REASON_TITLES = {
    "UTR_DUPLICATE": "This payment was already processed", "UTR_INVALID": "Bank reference missing or invalid",
    "REF_MISSING": "No invoice number given", "REF_NOT_FOUND": "Invoice number not found in Odoo",
    "AMBIGUOUS_REFERENCE": "More than one invoice named", "INVOICE_NOT_OPEN": "Invoice is already settled",
    "CUSTOMER_MISMATCH": "Paid by a different customer", "AMOUNT_EXCEEDS_BALANCE": "Paid more than is owed",
    "DATE_INVALID": "Paid before the invoice date", "CURRENCY_NOT_INR": "Not paid in rupees"}
CUSTOMER_PROBLEMS = {
    "UTR_DUPLICATE": "The bank reference matches a payment that was already processed.", "UTR_INVALID": "The bank reference is missing or not valid.",
    "REF_MISSING": "No invoice number was quoted.", "REF_NOT_FOUND": "The invoice number quoted does not exist in our records.",
    "AMBIGUOUS_REFERENCE": "More than one invoice number was quoted.", "INVOICE_NOT_OPEN": "The invoice quoted is already settled.",
    "CUSTOMER_MISMATCH": "The invoice quoted belongs to a different customer name.", "AMOUNT_EXCEEDS_BALANCE": "The amount is more than the balance due.",
    "DATE_INVALID": "The payment date is before the invoice date.", "CURRENCY_NOT_INR": "The payment was not made in Indian rupees."}
NOISE = {"NEFT", "UPI", "IMPS", "RTGS", "PAYMENT", "PAYMENTS", "FOR", "AGAINST", "BILL", "NO", "UTR", "INVOICE", "INV", "REF", "PART",
         "SETTLEMENT", "OF", "AND", "TO", "FROM", "CR", "TRANSFER", "DR", "BEING"}


def greeting_for(hour):
    """Morning 5-11, afternoon 12-16, evening 17-20, night 21-4. (The browser also updates it from the viewer's own clock.)"""
    return "Good night" if hour < 5 else "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening" if hour < 21 else "Good night"


def inr(x):
    if x is None:
        return "-"
    whole, dec = f"{abs(float(x)):.2f}".split(".")
    if len(whole) > 3:
        head, tail, groups = whole[:-3], whole[-3:], []
        while len(head) > 2:
            groups.insert(0, head[-2:]); head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return ("-" if float(x) < 0 else "") + f"{whole}.{dec}"


def fdate(d):
    return d.strftime("%d %b %Y") if isinstance(d, (date, datetime)) else (str(d) if d else "-")


def payer_text(description):
    """The payer's name as written in a bank narration: the narration without bank words, invoice numbers and references."""
    t = REF_RE.sub(" ", description or "")
    t = re.sub(r"\bUTR\b[:\s]*(?:NO\b[:\s]*)?[A-Z0-9]{8,}", " ", t, flags=re.I)
    words = [w for w in re.sub(r"[^A-Za-z0-9 ]+", " ", t).split() if w.upper() not in NOISE and not any(ch.isdigit() for ch in w)]
    return " ".join(words).upper() or "-"


def build_fields(t, checks, cust, inv_date, inv_ref, odoo_pay):
    """What was compared, in plain words. core = UTR / reference, customer name, amount (bank statement against invoice);
    pills = the other checks (invoice open, payment date, currency). odoo_pay: None = not looked up, "" = no payment with this UTR, else its name."""
    ck = {c["code"]: c for c in checks}
    st = lambda code: "na" if code not in ck or ck[code]["passed"] is None else ("ok" if ck[code]["passed"] else "bad")
    detail = lambda code: (ck.get(code) or {}).get("detail", "").lower()
    # ---- UTR / reference
    refs = find_invoice_numbers(t.description or "")
    if refs:
        quoted = " and ".join(refs)
    elif t.invoice and "ai assist" in detail("V2"):
        quoted = f"{t.invoice} (read from the text by AI)"
    else:
        quoted = "no invoice number written"
    bank = [f"UTR {t.utr or '-'}", f"Quoted reference: {quoted}"]
    inv = [f"Payment reference: {inv_ref or t.invoice}" if t.invoice else "No invoice identified"]
    if odoo_pay is not None:
        inv.append(f"UTR in Odoo: recorded on {odoo_pay}" if odoo_pay else "UTR in Odoo: not recorded yet")
    s1, s2 = st("V1"), st("V2")
    parts = []
    if s1 == "ok":
        parts.append("UTR is new")
    elif s1 == "bad":
        parts.append("UTR already processed earlier" if "already" in detail("V1") else "UTR is not valid")
    if s2 == "ok":
        parts.append("reference matches the invoice")
    elif s2 == "bad":
        d2 = detail("V2")
        parts.append("no invoice number in the statement" if "no invoice" in d2 else "more than one invoice named" if "several" in d2 else "invoice does not exist in Odoo")
    state = "bad" if "bad" in (s1, s2) else "ok" if (s1 == "ok" and s2 == "ok") else "na"
    note = ("Matched: " + ", ".join(parts)) if state == "ok" else (" \u00b7 ".join(parts) or "Not checked")
    if odoo_pay and not t.posted and s1 == "ok":  # Odoo already holds a payment with this UTR
        state, note = "bad", f"This UTR is already recorded in Odoo ({odoo_pay})"
    core = [dict(label="UTR / reference", bank=bank, invoice=inv, state=state, note=note)]
    # ---- customer
    core.append(dict(label="Customer name", bank=[payer_text(t.description)], invoice=[cust or "-"], state=st("V4"),
                     note={"ok": "Matched", "bad": "A different customer", "na": "Not checked"}[st("V4")]))
    # ---- amount
    credit, before = float(t.credit or 0), t.balance_before
    if st("V5") == "ok":
        anote = "Matches the amount due" if abs((before or 0) - credit) < 0.005 else f"Part payment, {RS} {inr((before or 0) - credit)} will remain"
    elif st("V5") == "bad":
        anote = f"{RS} {inr(credit - (before or 0))} more than is due" if before is not None and credit > before else "Not a valid amount"
    else:
        anote = "Not checked"
    core.append(dict(label="Amount", bank=[f"{RS} {inr(credit)}"], invoice=[f"{RS} {inr(before)} due" if before is not None else "-"], state=st("V5"), note=anote))
    # ---- the other checks, as short plain pills
    pills = []
    s3 = st("V3")
    pills.append(dict(state=s3, text={"ok": "Invoice is open for payment", "bad": "Invoice is already paid or not open", "na": "Invoice status not checked"}[s3]))
    s6 = st("V6")
    pills.append(dict(state=s6, text={"ok": f"Paid on or after the invoice date ({fdate(inv_date)})", "bad": f"Paid before the invoice date ({fdate(inv_date)})", "na": "Payment date not checked"}[s6]))
    if st("V7") == "bad":
        pills.append(dict(state="bad", text="Not paid in rupees"))
    return dict(core=core, pills=pills)


class NeedLogin(Exception):
    pass


def secret_key():
    k = os.getenv("PRAMAAN_SECRET_KEY")
    if k:
        return k
    path = os.path.join(ROOT, "data", "secret.key")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    return open(path).read().strip()


def create_app(deps_factory=None, session_factory=None, checkpoint_path=None, secret=None, post_mode=None, pdf_provider=None, utr_provider=None,
               invoice_provider=None, mail_sender=None, today_provider=None, mail_settings=None, all_invoices_provider=None):
    sf = session_factory or get_sessionmaker()
    mode = "live" if (post_mode or os.getenv("PRAMAAN_POST_MODE", "dry")).lower() == "live" else "dry"
    use = lambda name: os.getenv(name, "on").lower() != "off"
    deps_factory = deps_factory or (lambda: build_real_deps(use_ai=use("PRAMAAN_USE_AI"), use_agents=use("PRAMAAN_AGENTS"), post_mode=mode))
    holder, fails, run_locks, pdf_cache = {}, {}, {}, OrderedDict()
    init_lock = threading.Lock()

    def graph():
        with init_lock:
            if "g" not in holder:
                holder["deps"] = deps_factory()
                holder["g"] = build_graph(holder["deps"], checkpointer(checkpoint_path))
        return holder["g"]

    def lookup(numbers):
        """Invoice facts for rows stored before they were recorded with the payment (read from Odoo, cached)."""
        try:
            graph()
            book = holder.get("book") or holder.setdefault("book", holder["deps"].book_factory())
            book.prefetch(set(numbers))
            return {n: book.get(n) for n in numbers}
        except Exception:
            return {}

    def default_utr_lookup(utrs):
        """{UTR: payment name} for UTRs that Odoo already holds on a customer payment; None when Odoo cannot be asked."""
        try:
            graph()
            odoo = getattr(holder["deps"], "odoo", None)
            if not odoo or not utrs:
                return None
            if "memo" not in holder:
                holder["memo"] = "memo" if "memo" in odoo.call("account.payment", "fields_get", attributes=["string"]) else "ref"
            f = holder["memo"]
            dom = ["|"] * (len(utrs) - 1) + [[f, "ilike", u] for u in utrs]
            out = {}
            for r in odoo.search_read("account.payment", dom, ["name", f], limit=500):
                text = (r.get(f) or "").upper()
                for u in utrs:
                    if u in text:
                        out[u] = r["name"]
            return out
        except Exception:
            return None

    def default_pdf(number):
        graph()
        odoo = getattr(holder["deps"], "odoo", None)
        if odoo:
            mv = odoo.search_read("account.move", [["name", "=", number], ["move_type", "=", "out_invoice"], ["company_id", "=", odoo.company_id]], ["id"], limit=1)
            if mv:
                at = odoo.search_read("ir.attachment", [["res_model", "=", "account.move"], ["res_id", "=", mv[0]["id"]], ["mimetype", "=", "application/pdf"]], ["datas"], limit=1)
                if at and at[0].get("datas"):
                    return base64.b64decode(at[0]["datas"])
        local = os.path.join(ROOT, "data", "invoice_pdfs", number.replace("/", "_") + ".pdf")
        return open(local, "rb").read() if os.path.exists(local) else None

    def default_invoices():
        graph()
        odoo = getattr(holder["deps"], "odoo", None)
        if not odoo:
            raise RuntimeError("Odoo is not connected.")
        return fetch_open_invoices(odoo)

    def default_all_invoices():
        graph()
        odoo = getattr(holder["deps"], "odoo", None)
        if not odoo:
            raise RuntimeError("Odoo is not connected.")
        return fetch_all_invoices(odoo)

    get_invoices = invoice_provider or default_invoices
    get_all_invoices = all_invoices_provider or default_all_invoices
    send = mail_sender or (lambda to, subject, body, html=None, attachments=None: send_mail(to, subject, body, html, attachments=attachments))
    today_of = today_provider or date.today
    mail_cfg = mail_settings or MailSettings  # read on every request, so a change in .env needs only a restart

    def mail_rules():
        # a customer's address is only checked when a mail would really go to it (live mode, no test redirect)
        m = mail_cfg()
        return dict(dry=m.mode != "live", redirect=m.redirect, strict=(m.mode == "live" and not m.redirect))
    send_lock = threading.Lock()
    get_pdf = pdf_provider or default_pdf
    get_utrs = utr_provider or default_utr_lookup
    print(f"PRAMAAN app: posting mode is {'LIVE (writes to Odoo)' if mode == 'live' else 'DRY RUN (nothing is written to Odoo)'}")

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=secret or secret_key(), same_site="lax", https_only=False, max_age=8 * 3600)
    env = Environment(loader=DictLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
    env.filters["inr"] = inr
    env.globals["icon"] = lambda name: Markup(ICONS[name])
    templates = Jinja2Templates(env=env)

    @app.middleware("http")
    async def headers(request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"  # the invoice PDF is shown in a frame of our own page
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Cache-Control"] = "no-store"
        if resp.headers.get("content-type", "").startswith("application/pdf"):
            resp.headers["Content-Security-Policy"] = "frame-ancestors 'self'"  # a PDF needs no script policy; the browser's PDF viewer must not be blocked
            return resp
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                                                   "font-src https://fonts.gstatic.com; img-src 'self' data:; script-src 'self'; connect-src 'self'; frame-ancestors 'self'")
        return resp

    @app.exception_handler(NeedLogin)
    async def need_login(request, exc):
        return RedirectResponse("/login", status_code=303)

    # ---------------------------------------------------------------- helpers
    user_of = lambda request: request.session.get("user")

    ip_of = lambda request: request.client.host if request.client else ""
    role_of = lambda request: request.session.get("role", "")

    def audit(request, category, action, detail="", ok=True, user=None, role=None):
        audit_log(sf, user_of(request) or "" if user is None else user, role_of(request) if role is None else role, category, action, detail, ip_of(request), ok)

    def page_user(request):
        u = user_of(request)
        if not u or not request.session.get("role"):  # a session from before the two-team login must sign in again
            request.session.clear()
            raise NeedLogin()
        if "csrf" not in request.session:
            request.session["csrf"] = secrets.token_hex(16)
        return u

    def api_user(request):
        u = user_of(request)
        if not u or not request.session.get("role"):
            raise HTTPException(401, "Please sign in again.")
        return u

    def need_finance(request, what):
        """None when the signed-in user belongs to the Finance Review team; otherwise a 403 answer, and the attempt is written to the audit log."""
        if role_of(request) == "finance":
            return None
        audit(request, "Security", "access.denied", f"{TEAMS.get(role_of(request), '?')} team tried to {what}", ok=False)
        return JSONResponse({"error": "Only the Finance Review team can do this."}, 403)

    home_of = lambda request: "/audit" if role_of(request) == "admin" else "/review"

    def csrf_ok(request, token):
        good = request.session.get("csrf", "")
        return bool(good) and bool(token) and hmac.compare_digest(good, token)

    def base_ctx(request, **kw):
        u = user_of(request) or ""
        role = role_of(request)
        return dict(csrf=request.session.get("csrf", ""), user=u.capitalize(), initials=u[:2].upper(), role=role, team=TEAMS.get(role, ""), can_act=(role == "finance"), **kw)

    render = lambda request, name, ctx, status=200: templates.TemplateResponse(request, name, ctx, status_code=status)

    # ---------------------------------------------------------------- static
    @app.get("/static/pramaan.css")
    async def css():
        return PlainTextResponse(CSS, media_type="text/css")

    @app.get("/static/pramaan.js")
    async def js():
        return PlainTextResponse(JS, media_type="application/javascript")

    @app.get("/healthz")
    async def health():
        return {"ok": True}

    # ---------------------------------------------------------------- login
    @app.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request):
        if user_of(request) and request.session.get("role"):
            return RedirectResponse(home_of(request), status_code=303)
        return render(request, "login.html", {})

    @app.post("/login")
    async def login(request: Request, username: str = Form(...), password: str = Form(...), team: str = Form("finance")):
        name = username.strip()
        key = (ip_of(request) or "?", name.lower())
        recent = [t for t in fails.get(key, []) if time.time() - t < LOCK_SECONDS]
        if len(recent) >= LOCK_AFTER:
            audit(request, "Login", "login.blocked", f"locked after too many failed attempts (chose {TEAMS.get(team, team)})", ok=False, user=name, role="")
            return render(request, "login.html", {"error": "Too many failed attempts. Try again in a few minutes.", "team": team}, 429)
        info = login_info(sf, name, password)
        if not info or info["role"] != team or team not in ("finance", "admin"):
            fails[key] = recent + [time.time()]
            why = "wrong username or password" if not info else f"chose {TEAMS.get(team, team)} but belongs to {TEAMS.get(info['role'], info['role'])}"
            audit(request, "Login", "login", why, ok=False, user=name, role="")
            if len(fails[key]) >= LOCK_AFTER:
                audit(request, "Security", "lockout", f"{name}: locked for {LOCK_SECONDS // 60} minutes after {LOCK_AFTER} failed logins", ok=False, user=name, role="")
            return render(request, "login.html", {"error": "Wrong username, password or team.", "team": team}, 401)
        fails.pop(key, None)
        request.session.clear()
        request.session["user"] = info["username"]
        request.session["role"] = info["role"]
        request.session["csrf"] = secrets.token_hex(16)
        audit(request, "Login", "login", f"team: {TEAMS[info['role']]}")
        return RedirectResponse(home_of(request), status_code=303)

    @app.post("/logout")
    async def logout(request: Request, csrf_token: str = Form("")):
        if user_of(request) and csrf_ok(request, csrf_token):
            audit(request, "Login", "logout")
            request.session.clear()
        return RedirectResponse("/login", status_code=303)

    @app.get("/")
    async def home(request: Request):
        page_user(request)
        return RedirectResponse(home_of(request), status_code=303)

    def support_block(request, what):
        """Support team sees only the Audit Log: any finance page sends them back to it, and the attempt is logged."""
        if role_of(request) != "admin":
            return None
        audit(request, "Security", "access.denied", f"Support team tried to {what}", ok=False)
        return RedirectResponse("/audit", status_code=303)

    def pdf_files(numbers):
        """(attachments, numbers whose PDF is missing in Odoo)."""
        files, missing = [], []
        for number in numbers:
            try:
                data = get_pdf(number)
            except Exception:
                data = None
            if data:
                files.append((number.replace("/", "_") + ".pdf", data))
            else:
                missing.append(number)
        return files, missing

    # ---------------------------------------------------------------- invoice PDF
    @app.get("/invoice/{ref}/pdf")
    def invoice_pdf(request: Request, ref: str):
        page_user(request)
        if (deny := support_block(request, "open an invoice PDF")):
            return deny
        m = re.fullmatch(r"INV-(\d{2}-\d{2}|\d{4})-(\d{3,8})", ref)
        if not m:
            raise HTTPException(404, "Not found")
        number = f"INV/{m.group(1)}/{m.group(2)}"
        if number not in pdf_cache:
            data = get_pdf(number)
            if not data:
                raise HTTPException(404, "No PDF is attached to this invoice in Odoo.")
            pdf_cache[number] = data
            while len(pdf_cache) > 64:
                pdf_cache.popitem(last=False)
        return Response(pdf_cache[number], media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{ref}.pdf"'})

    # ---------------------------------------------------------------- review
    @app.get("/review", response_class=HTMLResponse)
    async def review(request: Request, run: int | None = None, tab: str = "pending", page: int = 1):
        user = page_user(request)
        if (deny := support_block(request, "open Payment review")):
            return deny
        with sf() as s:
            runs = s.execute(select(Run).order_by(Run.id.desc()).limit(30)).scalars().all()
            cur = s.get(Run, run) if run else (next((r for r in runs if r.status == "WAITING_APPROVAL"), None) or (runs[0] if runs else None))
            hello = dict(greeting=greeting_for(datetime.now().hour), display_name=user.capitalize())
            if not cur:
                return render(request, "review.html", base_ctx(request, run=None, c=None, **hello))
            c = run_counts(s, cur.id)
            one = lambda q: s.execute(q).scalar()
            amt = dict(s.execute(select(Txn.cls, func.coalesce(func.sum(Txn.credit), 0.0)).where(Txn.run_id == cur.id).group_by(Txn.cls)).all())
            pending_amount = float(one(select(func.coalesce(func.sum(Txn.credit), 0.0)).where(Txn.run_id == cur.id, Txn.decision == "PENDING")))
            posted = one(select(func.count()).select_from(Txn).where(Txn.run_id == cur.id, Txn.posted == True))  # noqa: E712
            unposted = one(select(func.count()).select_from(Txn).where(Txn.run_id == cur.id, Txn.decision == "APPROVED", Txn.posted == False))  # noqa: E712
            reasons = s.execute(select(Txn.reason, func.count(), func.coalesce(func.sum(Txn.credit), 0.0)).where(Txn.run_id == cur.id, Txn.cls == "UNMATCHED").group_by(Txn.reason)).all()
            filters = {"pending": [Txn.decision == "PENDING"], "approved": [Txn.decision == "APPROVED"], "rejected": [Txn.decision == "REJECTED"],
                       "unmatched": [Txn.cls == "UNMATCHED"], "all": [Txn.cls != "SKIPPED_DEBIT"]}
            tab = tab if tab in filters else "pending"
            total_rows = one(select(func.count()).select_from(Txn).where(Txn.run_id == cur.id, *filters[tab]))
            pages = max(1, (total_rows + PER_PAGE - 1) // PER_PAGE)
            page = min(max(1, page), pages)
            rows = s.execute(select(Txn).where(Txn.run_id == cur.id, *filters[tab]).order_by(Txn.row_no).limit(PER_PAGE).offset((page - 1) * PER_PAGE)).scalars().all()
            tick_rows = s.execute(select(Txn).where(Txn.run_id == cur.id, Txn.cls != "SKIPPED_DEBIT").order_by(Txn.row_no).limit(14)).scalars().all()
            missing = {t.invoice for t in rows if t.invoice and t.inv_customer is None}
            late = lookup(sorted(missing)) if missing else {}
            utrs = sorted({t.utr.strip().upper() for t in rows if t.utr})
            pays = get_utrs(utrs) if utrs else {}
            view = []
            try:
                open_inv = get_invoices() if any(t.cls == "UNMATCHED" for t in rows) else []
            except Exception:
                open_inv = []
            for t in rows:
                inv = late.get(t.invoice)
                cust = t.inv_customer or (inv.customer if inv else "")
                idate = t.inv_date or (inv.invoice_date if inv else None)
                iref = t.inv_ref or ((inv.payment_reference or inv.number) if inv else "") or t.invoice
                odoo_pay = None if pays is None else pays.get((t.utr or "").strip().upper(), "")
                checks = json.loads(t.checks_json or "[]")
                if t.decision == "APPROVED":
                    if t.posted:
                        status, err = f"Posted to Odoo \u00b7 {t.post_ref}", False
                    elif (t.post_ref or "").startswith("ERROR"):
                        status, err = "Could not be posted: " + t.post_ref[7:], True
                    else:
                        status, err = "Approved \u00b7 waiting to be posted", False
                else:
                    status, err = "", False
                d = {k: getattr(t, k) for k in ("id", "txn_date", "utr", "credit", "cls", "reason", "invoice", "balance_before", "balance_after", "decision",
                                                "decided_by", "description", "explanation", "advice", "explained_by", "action", "posted")}
                f = build_fields(type("T", (), d), checks, cust, idate, iref, odoo_pay)
                d.update(checks=checks, status_text=status, status_err=err, reason_title=REASON_TITLES.get(t.reason, "") if t.cls == "UNMATCHED" else "",
                         pdf_url=("/invoice/" + t.invoice.replace("/", "-") + "/pdf") if t.invoice else None,
                         name=cust or payer_text(t.description), core=f["core"], pills=f["pills"])
                if t.cls == "UNMATCHED":
                    d["mail"] = unmatched_mail(t, open_inv)
                view.append(type("T", (), d))
            ticker = [dict(cls=t.cls, amount=t.credit, name=t.inv_customer or payer_text(t.description), label=LABELS[t.cls]) for t in tick_rows]
            proposed = c["fully"] + c["partial"]
            f_, p_, u_ = float(amt.get("FULLY_PAID", 0)), float(amt.get("PARTIALLY_PAID", 0)), float(amt.get("UNMATCHED", 0))
            tot = (f_ + p_ + u_) or 1.0
            if cur.status == "WAITING_APPROVAL" and c["pending"]:
                lead = "Each payment is already checked against the bank statement and Odoo. Open the details of any row to see exactly what was compared."
            elif cur.status == "DONE":
                lead = "This batch is finished. Open any row to see what was matched."
            else:
                lead = "The bank statement is being checked against the invoices in Odoo."
            attention = sorted([dict(title=REASON_TITLES.get(r, r or "Other"), n=n, amount=a, advice=ACTIONS.get(r, "")) for r, n, a in reasons], key=lambda x: -x["n"])
            more = max(0, len(attention) - 6)
            attention = attention[:6]
            tabs = [("pending", "Needs approval", c["pending"]), ("approved", "Approved", c["approved"]), ("rejected", "Rejected", c["rejected"]),
                    ("unmatched", "Unmatched", c["unmatched"]), ("all", "All credits", proposed + c["unmatched"])]
            ctx = base_ctx(request, run=cur, runs=runs, c=type("C", (), c), tab=tab, rows=view, tabs=tabs, labels=LABELS, pending_amount=round(pending_amount, 2),
                           unposted=unposted if mode == "live" else 0, pages=pages, pg=page, posted=posted, lead=lead, attention=attention, more=more,
                           ticker=ticker, amounts=dict(f=f_, p=p_, u=u_),
                           split=dict(f=round(100 * f_ / tot, 1), p=round(100 * p_ / tot, 1), u=round(100 * u_ / tot, 1)), **hello)
        return render(request, "review.html", ctx)

    # ---------------------------------------------------------------- overdue and follow-ups
    @app.get("/overdue", response_class=HTMLResponse)
    def overdue(request: Request, show: str = "partly"):
        user = page_user(request)
        if (deny := support_block(request, "open Overdue invoices")):
            return deny
        rep, error, last = None, None, {}
        try:
            rep = build_report(get_invoices(), today_of(), matched_payments(sf))
        except Exception as e:
            error = f"The invoices could not be read from Odoo ({type(e).__name__}: {str(e)[:160]})."
        if rep and rep["groups"]:
            with sf() as s:
                newest = select(func.max(Followup.id)).group_by(Followup.customer_key)
                last = {f.customer_key: f for f in s.execute(select(Followup).where(Followup.id.in_(newest))).scalars().all()}
        ctx = base_ctx(request, show=show if show in ("partly", "unmatched", "all") else "partly", active="overdue", rep=rep, error=error, last=last, rules=mail_rules(),
                       greeting=greeting_for(datetime.now().hour), display_name=user.capitalize())
        return render(request, "overdue.html", ctx)

    @app.get("/overdue/report.xlsx")
    def overdue_report(request: Request):
        page_user(request)
        if (deny := support_block(request, "download the overdue report")):
            return deny
        try:
            rep = build_report(get_invoices(), today_of(), matched_payments(sf))
        except Exception as e:
            raise HTTPException(502, f"The invoices could not be read from Odoo ({type(e).__name__}).")
        with sf() as s:
            newest = select(func.max(Followup.id)).group_by(Followup.customer_key)
            last = {f.customer_key: f for f in s.execute(select(Followup).where(Followup.id.in_(newest))).scalars()}
        for g in rep["groups"]:
            f = last.get(g["key"])
            if f:
                g["last"] = f"{f.status} {f.created_at:%d %b %Y, %H:%M}"
        audit(request, "Report", "overdue.xlsx", f"{rep['late_count']} invoice(s), {rep['customers']} customer(s), INR {inr_text(rep['late_amount'])}")
        return Response(report_workbook(rep), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="overdue-report-{rep["today"].isoformat()}.xlsx"', "Cache-Control": "no-store"})

    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard(request: Request):
        user = page_user(request)
        if (deny := support_block(request, "open the Dashboard")):
            return deny
        invoices, error = None, None
        try:
            invoices = get_all_invoices()
        except Exception as e:
            error = f"The invoices could not be read from Odoo ({type(e).__name__}: {str(e)[:160]})."
        data = build_dashboard(sf, invoices, today_of(), error)
        ctx = base_ctx(request, active="dashboard", d=data, reason_titles=REASON_TITLES, greeting=greeting_for(datetime.now().hour), display_name=user.capitalize())
        return render(request, "dashboard.html", ctx)

    @app.post("/api/followup/send")
    async def followup_send(request: Request):
        user = api_user(request)
        if not csrf_ok(request, request.headers.get("X-CSRF-Token", "")):
            return JSONResponse({"error": "Security check failed. Reload the page."}, 403)
        key = str((await request.json()).get("customer_key", ""))
        if not re.fullmatch(r"c\d{1,9}", key):
            return JSONResponse({"error": "Unknown customer."}, 400)
        denied = need_finance(request, "send a follow-up email")
        if denied:
            return denied
        return await run_in_threadpool(send_followup, request, user, key)

    def send_followup(request, user, key):
        # the email is always rebuilt here from the invoices in Odoo; nothing the browser sends is used in the mail
        try:
            rep = build_report(get_invoices(), today_of(), matched_payments(sf))
        except Exception as e:
            audit(request, "Follow-up", "followup.send", f"{key}: invoices could not be read from Odoo ({type(e).__name__})", ok=False)
            return JSONResponse({"error": f"The invoices could not be read from Odoo ({type(e).__name__})."}, 502)
        g = next((x for x in rep["groups"] if x["key"] == key), None)
        if not g:
            audit(request, "Follow-up", "followup.send", f"{key}: no overdue invoices any more", ok=False)
            return JSONResponse({"error": "This customer has no overdue invoices any more. Reload the page."}, 404)
        if g["email_problem"] and mail_rules()["strict"]:
            audit(request, "Follow-up", "followup.send", f"{g['name']}: blocked, {g['email_problem']}", ok=False)
            return JSONResponse({"error": g["email_problem"] + " Fix it in Odoo, or set PRAMAAN_MAIL_REDIRECT in .env to send to a test address."}, 422)
        with send_lock:
            with sf() as s:
                prev = s.execute(select(Followup).where(Followup.customer_key == key, Followup.status.in_(("SENT", "DRY"))).order_by(Followup.id.desc()).limit(1)).scalar_one_or_none()
                if prev and (datetime.now() - prev.created_at).total_seconds() < 120:
                    audit(request, "Follow-up", "followup.send", f"{g['name']}: refused, one was handled less than two minutes ago", ok=False)
                    return JSONResponse({"error": "A follow-up for this customer was just handled. Wait two minutes before sending another."}, 409)
            d = g["draft"]
            files, missing = pdf_files([i["number"] for i in g["invoices"]])
            if missing:
                return JSONResponse({"error": "Mail not sent. No PDF is attached in Odoo for " + ", ".join(missing)}, 422)
            res = send(g["email"] or "(no email in Odoo)", d["subject"], d["body"], d["html"], **({"attachments": files} if mail_sender is None else {}))
            with sf() as s:
                s.add(Followup(customer_key=key, customer=g["name"], email=g["email"], sent_to=res.get("sent_to", ""), invoices=", ".join(i["number"] for i in g["invoices"]),
                               amount=g["amount"], oldest_days=g["oldest"], subject=d["subject"], body=d["body"], status=res["status"], detail=res.get("detail", ""), sent_by=user))
                s.commit()
        audit(request, "Follow-up", "followup.send", f"{g['name']} ({res.get('sent_to', '')}): {res['status']}, {len(g['invoices'])} invoice(s), INR {inr_text(g['amount'])}; {d['subject']}", ok=res["status"] != "FAILED")
        if res["status"] == "FAILED":
            return JSONResponse({"error": res["detail"]}, 502)
        msg = f"Follow-up sent to {res['sent_to']}." if res["status"] == "SENT" else f"Dry run: the email to {res['sent_to']} was checked but not sent."
        return {"ok": True, "status": res["status"], "message": msg}

    # ---------------------------------------------------------------- unmatched payment mails
    def unmatched_mail(t, invoices):
        text = " ".join((t.description or "").upper().split())
        hit = next((i for i in invoices if t.inv_customer and i["customer"] == t.inv_customer), None) or \
              next((i for i in invoices if i["customer"].upper() in text), None)
        name = t.inv_customer or (hit["customer"] if hit else payer_text(t.description))
        problem = CUSTOMER_PROBLEMS.get(t.reason, "We could not match this payment to an open invoice.")
        day = t.txn_date.strftime("%d %b %Y") if t.txn_date else "-"
        mine = [i["number"] for i in invoices if hit and i["customer"] == hit["customer"]]
        related = [t.invoice] if t.invoice in mine else mine
        enclosed = ("\n\nAttached for your reference: " + ", ".join(related) + ".") if related else ""
        subject = f"Payment of INR {inr_text(t.credit)} dated {day}: clarification required | Catnip Infotech Private Limited"
        body = (f"Dear {name},\n\nWe acknowledge receipt of your payment of INR {inr_text(t.credit)} on {day} (bank reference {t.utr or 'not available'}).\n\n"
                f"We are unable to apply this payment to your account for the following reason: {problem}\n\n"
                f"We request you to share the invoice number(s) and payment advice at your earliest convenience, so that the payment can be applied correctly.{enclosed}\n\n"
                f"Yours sincerely,\nAccounts Receivable Team\nCatnip Infotech Private Limited\n")
        return dict(name=name, email=hit["email"] if hit else "", subject=subject, body=body, invoices=related)

    @app.post("/api/unmatched/send")
    async def unmatched_send(request: Request):
        user = api_user(request)
        denied = need_finance(request, "send an unmatched payment email")
        if denied:
            return denied
        if not csrf_ok(request, request.headers.get("x-csrf-token", "")):
            return JSONResponse({"error": "Reload the page and try again."}, 403)
        try:
            tid = int((await request.json())["id"])
        except Exception:
            return JSONResponse({"error": "Bad request."}, 400)
        return await run_in_threadpool(send_unmatched, request, user, tid)

    def send_unmatched(request, user, tid):
        with sf() as s:
            t = s.get(Txn, tid)
        if not t or t.cls != "UNMATCHED":
            return JSONResponse({"error": "That payment is not unmatched."}, 404)
        try:
            m = unmatched_mail(t, get_invoices())
        except Exception as e:
            return JSONResponse({"error": f"The customer email could not be read from Odoo ({type(e).__name__})."}, 502)
        bad = email_problem(m["email"])
        if bad and (mail_rules()["strict"] or not m["email"]):
            return JSONResponse({"error": bad}, 422)
        key = f"t{tid}"
        with send_lock:
            with sf() as s:
                prev = s.execute(select(Followup).where(Followup.customer_key == key, Followup.status.in_(("SENT", "DRY"))).order_by(Followup.id.desc()).limit(1)).scalar_one_or_none()
            if prev and (datetime.now() - prev.created_at).total_seconds() < 120:
                return JSONResponse({"error": "This mail was just handled. Wait two minutes."}, 409)
            files, missing = pdf_files(m["invoices"])
            if missing:
                return JSONResponse({"error": "Mail not sent. No PDF is attached in Odoo for " + ", ".join(missing)}, 422)
            res = send(m["email"], m["subject"], m["body"], None, **({"attachments": files} if mail_sender is None else {}))
            with sf() as s:
                s.add(Followup(customer_key=key, customer=m["name"], email=m["email"], sent_to=res.get("sent_to", ""), invoices=", ".join(m["invoices"]),
                               amount=t.credit, oldest_days=0, subject=m["subject"], body=m["body"], status=res["status"], detail=res.get("detail", ""), sent_by=user))
                s.commit()
        audit(request, "Follow-up", "unmatched.send", f"{m['name']}: {res['status']}, INR {inr_text(t.credit)}", ok=res["status"] != "FAILED")
        if res["status"] == "FAILED":
            return JSONResponse({"error": res.get("detail", "Mail failed.")}, 502)
        return {"ok": True, "message": f"Mail sent with {len(files)} invoice PDF(s)." if res["status"] == "SENT" else "Dry run: checked but not sent."}

    # ---------------------------------------------------------------- rejection mails and re-opening
    def rejection_mails(request, user, ids, reason):
        try:
            invoices = get_invoices()
        except Exception:
            invoices = []
        done = failed = 0
        with sf() as s:
            rows = s.execute(select(Txn).where(Txn.id.in_(ids), Txn.decision == "REJECTED")).scalars().all()
        for t in rows:
            hit = next((i for i in invoices if i["number"] == t.invoice), None) or next((i for i in invoices if i["customer"] == t.inv_customer), None)
            name, to = t.inv_customer or (hit["customer"] if hit else "Customer"), hit["email"] if hit else ""
            day = t.txn_date.strftime("%d %b %Y") if t.txn_date else "-"
            subject = f"Payment of INR {inr_text(t.credit)} dated {day} could not be accepted | Catnip Infotech Private Limited"
            body = (f"Dear {name},\n\nWe are unable to accept your payment of INR {inr_text(t.credit)} dated {day} (bank reference {t.utr or 'not available'})"
                    f"{' against invoice ' + t.invoice if t.invoice else ''} for the following reason:\n\n{reason}\n\n"
                    f"We request you to review this and clear it at the earliest by sharing the correct payment details."
                    f"{' A copy of the invoice is attached for your reference.' if t.invoice else ''}\n\n"
                    f"Yours sincerely,\nAccounts Receivable Team\nCatnip Infotech Private Limited\n")
            files, missing = pdf_files([t.invoice] if t.invoice else [])
            if not to or missing or (email_problem(to) and mail_rules()["strict"]):
                res = dict(status="FAILED", detail="No usable email address or invoice PDF.")
            else:
                res = send(to, subject, body, None, **({"attachments": files} if mail_sender is None else {}))
            done, failed = done + (res["status"] != "FAILED"), failed + (res["status"] == "FAILED")
            with sf() as s:
                s.add(Followup(customer_key=f"r{t.id}", customer=name, email=to, sent_to=res.get("sent_to", ""), invoices=t.invoice or "", amount=t.credit,
                               oldest_days=0, subject=subject, body=body, status=res["status"], detail=res.get("detail", ""), sent_by=user))
                s.commit()
            audit(request, "Follow-up", "rejection.send", f"{name}, {t.invoice or 'no invoice'}: {res['status']}; reason: {reason}", ok=res["status"] != "FAILED")
        dry = " (dry run, not sent)" if mail_rules().get("mode") == "dry" else ""
        return f". Rejection mail: {done} handled{dry}, {failed} failed."

    @app.post("/api/reopen")
    async def reopen(request: Request):
        user = api_user(request)
        denied = need_finance(request, "move a payment back to approval")
        if denied:
            return denied
        if not csrf_ok(request, request.headers.get("X-CSRF-Token", "")):
            return JSONResponse({"error": "Security check failed. Reload the page."}, 403)
        body = await request.json()
        return await run_in_threadpool(do_reopen, request, user, body)

    def do_reopen(request, user, body):
        no = lambda msg: JSONResponse({"error": msg}, 409)
        note = " ".join(str(body.get("note") or "").split())[:400]
        if not note:
            return no("Enter the clarification received.")
        with sf() as s:
            t = s.get(Txn, int(body.get("id") or 0))
            if not t or t.cls == "SKIPPED_DEBIT" or t.decision == "PENDING":
                return no("This payment cannot be moved.")
            if t.posted:
                return no("This payment is already recorded in Odoo. Reverse it in Odoo first.")
            utr = (t.utr or "").strip().upper()
            if not utr or t.reason == "UTR_INVALID":
                return no("The bank reference is missing or invalid. Ask for a corrected statement.")
            if s.execute(select(Txn.id).where(func.upper(Txn.utr) == utr, Txn.id != t.id, Txn.decision.in_(("PENDING", "APPROVED")))).first():
                return no("This bank reference is already used by another payment.")
            if t.cls == "UNMATCHED":
                found = find_invoice_numbers(str(body.get("invoice") or ""))
                try:
                    inv = next((i for i in get_invoices() if found and i["number"] == found[0]), None)
                except Exception:
                    return no("Odoo could not be reached.")
                if not inv:
                    return no("That invoice is not an open invoice in Odoo.")
                held = s.execute(select(func.coalesce(func.sum(Txn.credit), 0.0)).where(Txn.invoice == inv["number"], Txn.id != t.id, Txn.posted == False,  # noqa: E712
                                                                                         Txn.decision.in_(("PENDING", "APPROVED")))).scalar()
                due = round(inv["balance"] - float(held), 2)
                if float(t.credit) > due + 0.005:
                    return no(f"The amount is more than the balance still open on {inv['number']} (INR {inr_text(max(due, 0))}).")
                t.invoice, t.inv_customer, t.inv_total = inv["number"], inv["customer"], inv["total"]
                t.balance_before, t.balance_after = due, round(due - float(t.credit), 2)
                t.cls = "FULLY_PAID" if abs(due - float(t.credit)) <= 0.005 else "PARTIALLY_PAID"
                t.reason, t.failed_checks, t.checks_json = "", "", "[]"
            t.decision, t.decided_by, t.decided_at, t.post_ref = "PENDING", "", None, ""
            t.explanation = f"Moved to approval by {user} after clarification: {note}"
            s.execute(delete(UtrRegisterRow).where(UtrRegisterRow.utr == utr))
            s.add(UtrRegisterRow(utr=utr, run_id=t.run_id, status="PROPOSED"))
            r = s.get(Run, t.run_id)
            r.status, r.finished_at = "WAITING_APPROVAL", None
            what = f"run {t.run_id}, {t.invoice}, UTR {utr}, INR {inr_text(t.credit)}; {note}"
            run_id = t.run_id
            s.commit()
        audit(request, "Approval", "reopen", what)
        return {"ok": True, "message": "Moved to Needs approval.", "run": run_id}

    # ---------------------------------------------------------------- activity (Support Team)
    @app.get("/activity", response_class=HTMLResponse)
    def activity(request: Request, run: str = ""):
        run = int(run) if run.isdigit() else None  # "All statements" sends an empty value
        user = page_user(request)
        if role_of(request) != "admin":
            return RedirectResponse("/review", status_code=303)
        with sf() as s:
            runs = s.execute(select(Run).order_by(Run.id.desc())).scalars().all()
            blocks = []
            for r in runs:
                if run and r.id != run:
                    continue
                rows = s.execute(select(Txn).where(Txn.run_id == r.id, Txn.cls != "SKIPPED_DEBIT").order_by(Txn.row_no)).scalars().all()
                count = lambda f: sum(1 for t in rows if f(t))
                blocks.append(dict(run=r, rows=rows, total=sum(float(t.credit or 0) for t in rows),
                                   full=count(lambda t: t.cls == "FULLY_PAID"), part=count(lambda t: t.cls == "PARTIALLY_PAID"), unmatched=count(lambda t: t.cls == "UNMATCHED"),
                                   approved=count(lambda t: t.decision == "APPROVED"), rejected=count(lambda t: t.decision == "REJECTED"),
                                   waiting=count(lambda t: t.decision == "PENDING"), posted=count(lambda t: t.posted)))
            mails = s.execute(select(Followup).order_by(Followup.id.desc()).limit(200)).scalars().all()
        events = [e for e in audit_query(sf, "", "", "", 1, 200)["rows"] if e.username != user and e.category != "Login"]
        return render(request, "activity.html", base_ctx(request, active="activity", runs=runs, chosen=run, blocks=blocks, mails=mails, events=events, labels=LABELS))

    def audit_filters(q, category, result, date_from, date_to, user="", team=""):
        def d(v):
            try:
                return datetime.strptime(v, "%Y-%m-%d").date() if v else None
            except ValueError:
                return None
        f = dict(q=(q or "").strip()[:100], category=category if category in CATEGORIES else "", result=result if result in ("failed", "ok") else "",
                 date_from=date_from if d(date_from) else "", date_to=date_to if d(date_to) else "", user=(user or "")[:80], team=team if team in TEAMS else "")
        return f, d(f["date_from"]), d(f["date_to"])

    def admin_only(request, what):
        page_user(request)
        if role_of(request) == "admin":
            return None
        audit(request, "Security", "access.denied", f"{TEAMS.get(role_of(request), '?')} team tried to {what}", ok=False)
        return render(request, "forbidden.html", base_ctx(request, active="audit"), 403)

    @app.get("/audit", response_class=HTMLResponse)
    def audit_page(request: Request, q: str = "", category: str = "", result: str = "", page: str = "1", date_from: str = "", date_to: str = "", user: str = "", team: str = ""):
        deny = admin_only(request, "open the audit log")
        if deny:
            return deny
        f, df, dt = audit_filters(q, category, result, date_from, date_to, user, team)
        try:
            pg = int(page)
        except ValueError:
            pg = 1
        ev = audit_query(sf, f["q"], f["category"], f["result"], pg, 30, df, dt, f["user"], f["team"])
        qs = urlencode({k: v for k, v in f.items() if v})
        failed_qs = urlencode({k: v for k, v in dict(f, result="failed").items() if v})
        near = sorted({1, ev["pages"], *range(ev["page"] - 2, ev["page"] + 3)} & set(range(1, ev["pages"] + 1)))
        ctx = base_ctx(request, active="audit", ev=ev, f=f, qs=qs, failed_qs=failed_qs, near=near, categories=CATEGORIES, teams=TEAMS, users=audit_users(sf), now=datetime.now())
        return render(request, "audit.html", ctx)

    @app.get("/audit.csv")
    def audit_csv(request: Request, q: str = "", category: str = "", result: str = "", date_from: str = "", date_to: str = "", user: str = "", team: str = ""):
        deny = admin_only(request, "download the audit log")
        if deny:
            return deny
        f, df, dt = audit_filters(q, category, result, date_from, date_to, user, team)
        data, n = csv_bytes(sf, f["q"], f["category"], f["result"], df, dt, user=f["user"], team=f["team"])
        audit(request, "Report", "audit.export", f"{n} event(s)" + (", filters: " + ", ".join(f"{k}={v}" for k, v in f.items() if v) if any(f.values()) else ""))
        return Response(data, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="audit-log-{date.today().isoformat()}.csv"', "Cache-Control": "no-store"})

    # ---------------------------------------------------------------- decisions
    @app.post("/api/decide")
    async def decide(request: Request):
        user = api_user(request)
        if not csrf_ok(request, request.headers.get("X-CSRF-Token", "")):
            return JSONResponse({"error": "Security check failed. Reload the page."}, 403)
        denied = need_finance(request, "approve or reject payments")
        if denied:
            return denied
        body = await request.json()
        run_id, action, ids = body.get("run_id"), body.get("action"), [int(i) for i in body.get("ids", [])]
        with sf() as s:
            run = s.get(Run, run_id) if isinstance(run_id, int) else None
            if not run:
                return JSONResponse({"error": "Run not found."}, 404)
            if run.status != "WAITING_APPROVAL":
                return JSONResponse({"error": f"This run is {run.status.replace('_', ' ').lower()}, so it cannot take decisions."}, 409)
            thread = run.thread_id
            pend = {i for (i,) in s.execute(select(Txn.id).where(Txn.run_id == run_id, Txn.decision == "PENDING")).all()}
        if action == "approve":
            dec = {"approve": [i for i in ids if i in pend]}
        elif action == "reject":
            dec = {"reject": [i for i in ids if i in pend]}
        elif action == "approve_all":
            dec = {"approve_all": True}
        elif action == "close":
            dec = {"reject": sorted(pend), "final": True}
        else:
            return JSONResponse({"error": "Unknown action."}, 400)
        if action in ("approve", "reject") and not dec[action]:
            return JSONResponse({"error": "None of those payments is waiting for a decision (already decided?)."}, 409)
        dec["user"] = user
        acted = dec.get("approve") or dec.get("reject") or sorted(pend)
        with sf() as s:
            rows_a = s.execute(select(Txn.utr, Txn.credit).where(Txn.id.in_(acted))).all() if acted else []
        utrs = [u for u, _c in rows_a if u]
        what = (f"run {run_id}, {len(rows_a)} payment(s), INR {inr_text(sum(float(c or 0) for _u, c in rows_a))}"
                + (("; UTR " + ", ".join(utrs[:10]) + (f" +{len(utrs) - 10} more" if len(utrs) > 10 else "")) if utrs else ""))
        act_name = {"approve": "approve", "reject": "reject", "approve_all": "approve_all", "close": "close_run"}[action]
        lock = run_locks.setdefault(thread, threading.Lock())
        if not lock.acquire(blocking=False):
            return JSONResponse({"error": "Another decision on this run is still being processed."}, 409)
        try:
            try:
                out = resume_run(graph(), thread, dec)
            except ValueError:  # the run had already finished and a payment was moved back to approval
                with sf() as s:
                    apply_decisions(s, run_id, dec, user=user)
                if action in ("approve", "approve_all"):
                    post_approved_rows(sf, holder["deps"].poster, run_id)
                with sf() as s:
                    r = s.get(Run, run_id)
                    if not run_counts(s, run_id)["pending"]:
                        r.status, r.finished_at = "DONE", datetime.now()
                    out = {"status": r.status}
                    s.commit()
        except Exception as e:
            audit(request, "Approval", act_name, f"{what}; failed: {type(e).__name__}", ok=False)
            return JSONResponse({"error": f"{type(e).__name__}: {str(e)[:300]}"}, 500)
        finally:
            lock.release()
        audit(request, "Approval", act_name, what)
        reason = " ".join(str(body.get("reason") or "").split())[:400]
        mailed = ""
        if action in ("reject", "close") and reason:
            mailed = await run_in_threadpool(rejection_mails, request, user, acted, reason)
        with sf() as s:
            c = run_counts(s, run_id)
            errs = s.execute(select(func.count()).select_from(Txn).where(Txn.run_id == run_id, Txn.decision == "APPROVED", Txn.posted == False, Txn.post_ref.like("ERROR%"))).scalar()  # noqa: E712
            posted = s.execute(select(func.count()).select_from(Txn).where(Txn.run_id == run_id, Txn.posted == True)).scalar()  # noqa: E712
        msg = {"approve": "Approved", "approve_all": "Approved", "reject": "Rejected", "close": "Run closed"}[action] + mailed
        if action in ("approve", "approve_all"):
            msg += f". {posted} payment(s) recorded in Odoo so far."
            audit(request, "Posting", "post", f"run {run_id}: {posted} payment(s) recorded in Odoo so far, {errs} could not be posted", ok=not errs)
            if errs:
                msg += f" {errs} could not be posted: the row shows why."
        return {"ok": True, "message": msg, "status": out["status"], "counts": c}

    @app.post("/api/post-approved")
    async def post_approved(request: Request):
        api_user(request)
        if not csrf_ok(request, request.headers.get("X-CSRF-Token", "")):
            return JSONResponse({"error": "Security check failed. Reload the page."}, 403)
        denied = need_finance(request, "post payments to Odoo")
        if denied:
            return denied
        run_id = (await request.json()).get("run_id")
        with sf() as s:
            if not (isinstance(run_id, int) and s.get(Run, run_id)):
                return JSONResponse({"error": "Run not found."}, 404)
        graph()
        try:
            r = post_approved_rows(sf, holder["deps"].poster, run_id)
        except Exception as e:
            audit(request, "Posting", "post_approved", f"run {run_id}: failed, {type(e).__name__}", ok=False)
            return JSONResponse({"error": f"{type(e).__name__}: {str(e)[:300]}"}, 500)
        audit(request, "Posting", "post_approved", f"run {run_id}: {r['posted']} payment(s) recorded in Odoo, {r['errors']} could not be posted", ok=not r["errors"])
        return {"ok": True, "message": f"{r['posted']} payment(s) recorded in Odoo, {r['errors']} could not be posted.", **r}

    return app
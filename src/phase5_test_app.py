"""
PRAMAAN Phase 5 test: the Finance web app, tested over real HTTP against a temporary database.

Run from the project folder (needs data/inbox/BankA_Statement_Jul-Dec_2026.xlsx from src/phase1b_make_raw_statements.py
and the invoice PDFs from src/phase1_make_pdfs.py):
    python src/phase5_test_app.py

Checks login and lockout, that every page and action needs a signed-in user, CSRF protection, approve / reject / bulk /
close, that a payment is posted exactly once and only after approval, the plain-language "what matched" panel, the invoice
PDF viewer, that hostile text in a bank narration cannot run as a script, and that the theme uses only the senior's colours.
"""
import os
import re
import socket
import sys
import tempfile
import threading
import time

import pandas as pd
import requests
import uvicorn
from sqlalchemy import select

from phase3_test_engine import check, fails, master_book
from phase4_test_workflow import FakeExplainer, FilePoster, small_csv
from pramaan_app import create_app, greeting_for, payer_text
from pramaan_db import Run, Txn, User, UtrRegisterRow, create_user, get_sessionmaker
from pramaan_llm import ROOT
from pramaan_workflow import Deps, build_graph, checkpointer, start_run

RAW_A = os.path.join(ROOT, "data", "inbox", "BankA_Statement_Jul-Dec_2026.xlsx")
PALETTE = {"#1c1c1c", "#202020", "#5fd34a", "#a4ff1a", "#f1f1ee", "#9b9b96", "#31522c", "#2e4f29"}
RGB = {(95, 211, 74), (164, 255, 26), (28, 28, 28), (46, 79, 41), (49, 82, 44), (32, 32, 32), (241, 241, 238), (155, 155, 150)}


def local_pdf(number):
    p = os.path.join(ROOT, "data", "invoice_pdfs", number.replace("/", "_") + ".pdf")
    return open(p, "rb").read() if os.path.exists(p) else None


def main():
    if not os.path.exists(RAW_A) or not os.path.exists(os.path.join(ROOT, "data", "invoice_pdfs", "INV_2026_00002.pdf")):
        sys.exit("Missing the raw statement or the invoice PDFs: run src/phase1b_make_raw_statements.py and src/phase1_make_pdfs.py first.")
    tmp = tempfile.mkdtemp(prefix="pramaan_app_")
    db, ckpt, pfile = f"sqlite:///{tmp}/t.db", os.path.join(tmp, "ck.db"), os.path.join(tmp, "posted.txt")
    sf = get_sessionmaker(db)
    poster = FilePoster(pfile)
    make_deps = lambda: Deps(book_factory=master_book, session_factory=sf, explainer=FakeExplainer(), poster=poster)
    create_user(sf, "Varsha", "S3cret-pass!")
    graph0 = build_graph(make_deps(), checkpointer(ckpt))
    start_run(graph0, RAW_A)  # a paused run for the app to show

    extra = {}

    def utr_provider(utrs):  # stands in for "which UTRs does Odoo already hold on a payment?"
        with sf() as s:
            posted = {u.upper(): ref for u, ref in s.execute(select(Txn.utr, Txn.post_ref).where(Txn.posted == True)).all()}  # noqa: E712
        posted.update(extra)
        return {u: posted[u] for u in utrs if u in posted}

    app = create_app(deps_factory=make_deps, session_factory=sf, checkpoint_path=ckpt, secret="test-secret", post_mode="live", pdf_provider=local_pdf, utr_provider=utr_provider)
    s_ = socket.socket(); s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]; s_.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    http = requests.Session()
    get = lambda path, **k: http.get(base + path, allow_redirects=False, **k)
    csrf_of = lambda html: re.search(r'name="csrf" content="([0-9a-f]+)"', html).group(1)

    print("\n1. Nothing works without signing in")
    r = get("/review"); check("page redirects to the login page", r.status_code == 303 and r.headers["location"] == "/login")
    r = get("/invoice/INV-2026-00002/pdf"); check("the invoice PDF needs a sign-in too", r.status_code == 303)
    r = http.post(base + "/api/decide", json={"run_id": 1, "action": "approve_all"}); check("the approval API answers 401", r.status_code == 401)
    r = http.post(base + "/api/post-approved", json={"run_id": 1}); check("the posting API answers 401", r.status_code == 401)
    check("there is no upload page or runs page any more", get("/upload").status_code == 404 and get("/runs").status_code == 404)

    print("\n2. Login page and lockout")
    r = get("/login"); html = r.text
    check("the login page shows the same headings as inside the app",
          "PRAMAAN" in html and "Customer Payment Tracking &amp; Bank Reconciliation" in html and "Catnip Infotech &middot; Finance" in html or "Catnip Infotech · Finance" in html)
    r = http.post(base + "/login", data={"username": "Varsha", "password": "wrong"}, allow_redirects=False); check("wrong password is refused (401)", r.status_code == 401 and "Wrong username, password or team" in r.text)
    codes = [http.post(base + "/login", data={"username": "attacker", "password": f"guess{i}"}, allow_redirects=False).status_code for i in range(7)]
    check("after 5 wrong attempts the name is locked (429)", codes[:5] == [401] * 5 and codes[5:] == [429, 429], str(codes))
    r = http.post(base + "/login", data={"username": "Varsha", "password": "S3cret-pass!"}, allow_redirects=False)
    check("the right password signs in", r.status_code == 303 and r.headers["location"] == "/review")
    with sf() as s:
        hashed = s.execute(select(User.password_hash)).scalars().first()
    check("the password is stored only as a bcrypt hash", hashed.startswith("$2") and "S3cret" not in hashed)

    print("\n3. The review page")
    r = get("/review"); html = r.text; csrf = csrf_of(html)
    check("the page opens with the 18 payments waiting", r.status_code == 200 and 'data-pending="18"' in html)
    check("the headings are shown inside the page", "Customer Payment Tracking &amp; Bank Reconciliation" in html and "Catnip Infotech" in html and "Varsha" in html)
    check("the greeting follows the time of day (server fallback and the viewer's own clock)",
          [greeting_for(h) for h in (3, 5, 11, 12, 16, 17, 20, 21, 23)] == ["Good night", "Good morning", "Good morning", "Good afternoon", "Good afternoon", "Good evening", "Good evening", "Good night", "Good night"]
          and "data-greet" in html and "getHours" in http.get(base + "/static/pramaan.js").text)
    check("no upload option, no dry-run or live label, no statement file name",
          not re.search(r"upload|dry run|live:|posts to odoo|BankA_Statement|\.xlsx", html, re.I))
    check("no date in the navigation bar", not re.search(r"\b\d{2} [A-Z][a-z]{2} 2026\b", html.split('<header class="nav"')[1].split("</header>")[0]))
    check("no sidebar, no 'Need a hand' box, no round progress, no step timeline",
          not re.search(r'class="side"|Need a hand|ringbox|class="step|class="tl"', html))
    check("the page has the summary cards, pill tabs and one card per payment", 'class="sumrow"' in html and 'class="tabs2"' in html and html.count('class="p2 card') >= 18)
    check("no floating objects or ticker in the page markup", not re.search(r'class="(orbs|stage|ticker|rail|fc|fl)\b|id="(ring|cursor)"', html))
    check("no V1 to V7 codes anywhere on the page", not re.search(r"\bV[1-7]\b", html))
    check("each payment is a slim row with a drop-down button for its details", html.count("data-toggle") >= 18 and "Matched details" in html)
    check("the details are CLOSED until the button is clicked", not re.search(r'class="p2[^"]* open', html))
    check("the details compare UTR / reference, customer name and amount, bank statement against invoice",
          html.count("UTR / reference") >= 18 and html.count("Customer name") >= 18 and html.count(">Amount<") >= 18 and html.count("Bank statement") >= 18 and html.count("Invoice (Odoo)") >= 18)
    check("the invoice side of the UTR row is filled: its payment reference, and whether Odoo holds this UTR yet",
          html.count("Payment reference: INV/2026/") >= 18 and html.count("UTR in Odoo: not recorded yet") >= 18)
    check("the invoice customer's real name appears next to the statement's (Aarav Retail Ventures)", "Aarav Retail Ventures" in html and "AARAV RETAIL" in html)
    check("part payments say how much will remain", "Part payment" in html and "will remain" in html)
    check("the other checks are short plain pills, not codes", "Invoice is open for payment" in html and "Paid on or after the invoice date" in html)
    check("each invoice number is a button that opens its PDF", html.count('data-pdf="/invoice/INV-2026-') >= 18 and 'id="pdf-frame"' in html)
    check("one Approve and one Reject button per pending payment", html.count('data-act="approve-one"') == 18 and html.count('data-act="reject-one"') == 18)
    un = get("/review?tab=unmatched").text
    check("unmatched payments show a plain title, the reason and what to do (no codes)", "Paid more than is owed" in un and "What to do" in un and "Because" in un and not re.search(r'class="ttl">[^<]*[A-Z]{3,}_[A-Z_]+', un))
    check("no inline JavaScript and no inline event handlers", not re.findall(r"<script(?![^>]*\bsrc=)", html) and "onclick=" not in html)
    check("the security policy header allows only our own scripts and frames", "script-src 'self'" in r.headers.get("Content-Security-Policy", "") and "frame-ancestors 'self'" in r.headers.get("Content-Security-Policy", ""))
    check("payer names are read from narrations", payer_text("NEFT-KAVERI DIGITAL SOL-PAYMENT FOR INV-2026-00017 UTR:SBIN202607010001") == "KAVERI DIGITAL SOL")

    print("\n4. The invoice PDF viewer")
    r = get("/invoice/INV-2026-00002/pdf")
    check("a signed-in user gets the invoice as a real PDF", r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:4] == b"%PDF")
    check("it can be shown inside our own page (frame allowed for our own origin only)", r.headers.get("X-Frame-Options") == "SAMEORIGIN")
    check("the PDF carries only the frame rule, so the browser's own PDF viewer is not blocked", r.headers.get("Content-Security-Policy") == "frame-ancestors 'self'")
    check("a made-up name is refused", get("/invoice/..%2F..%2Fetc%2Fpasswd/pdf").status_code == 404 and get("/invoice/abc/pdf").status_code == 404)
    check("an invoice with no PDF answers 404", get("/invoice/INV-2026-09999/pdf").status_code == 404)

    print("\n5. Approvals")
    h = {"X-CSRF-Token": csrf}
    with sf() as s:
        rid = s.execute(select(Run.id)).scalars().first()
        pend = [i for (i,) in s.execute(select(Txn.id).where(Txn.run_id == rid, Txn.decision == "PENDING").order_by(Txn.id)).all()]
        reject_utr = s.get(Txn, pend[1]).utr.upper()
    r = http.post(base + "/api/decide", json={"run_id": rid, "action": "approve", "ids": pend[:1]}); check("a decision without the security token is refused (403)", r.status_code == 403 and poster.posted() == [])
    r = http.post(base + "/api/decide", json={"run_id": rid, "action": "approve", "ids": pend[:1]}, headers={"X-CSRF-Token": "0" * 32}); check("a wrong token is refused (403)", r.status_code == 403)
    r = http.post(base + "/api/decide", json={"run_id": rid, "action": "approve", "ids": pend[:1]}, headers=h)
    check("approving one payment works", r.status_code == 200 and r.json()["ok"], r.text[:200])
    with sf() as s:
        t = s.get(Txn, pend[0])
    check("it is stored as approved by the user and posted exactly once", t.decision == "APPROVED" and t.decided_by == "Varsha" and t.posted and poster.posted() == [pend[0]])
    r = http.post(base + "/api/decide", json={"run_id": rid, "action": "approve", "ids": pend[:1]}, headers=h)
    check("sending the same approval again changes nothing (409, still 1 posted)", r.status_code == 409 and len(poster.posted()) == 1)
    r = http.post(base + "/api/decide", json={"run_id": rid, "action": "reject", "ids": pend[1:2]}, headers=h)
    with sf() as s:
        released = s.get(UtrRegisterRow, reject_utr) is None
    check("rejecting works: not posted, UTR released", r.status_code == 200 and released and len(poster.posted()) == 1)
    r = http.post(base + "/api/decide", json={"run_id": rid, "action": "approve", "ids": pend[2:5] + [999999]}, headers=h)
    check("bulk approval (unknown ids ignored) posts exactly those 3", r.status_code == 200 and sorted(poster.posted()) == sorted(pend[:1] + pend[2:5]))
    r = http.post(base + "/api/decide", json={"run_id": rid, "action": "bogus"}, headers=h); check("an unknown action is refused", r.status_code == 400)
    r = http.post(base + "/api/decide", json={"run_id": rid, "action": "approve_all"}, headers=h)
    p = poster.posted()
    check("approve all finishes the run: 17 posted in total, none twice", r.status_code == 200 and r.json()["status"] == "DONE" and len(p) == 17 and len(set(p)) == 17, f"{r.text[:150]} {len(p)}")
    r = http.post(base + "/api/decide", json={"run_id": rid, "action": "approve_all"}, headers=h); check("a finished run takes no more decisions (409)", r.status_code == 409)
    html = get(f"/review?run={rid}&tab=approved").text
    check("approved rows show who approved and where it was posted (no mode wording)", "Approved</b> by Varsha" in html and "Posted to Odoo" in html and "TEST-" in html)
    check("after posting, the invoice side shows the UTR as recorded in Odoo", "UTR in Odoo: recorded on TEST-" in html)
    check("the summary shows the run as fully reviewed", "All reviewed" in html)

    print("\n6. A second statement, then close the run")
    tmp2 = tempfile.mkdtemp(prefix="pramaan_app2_")
    start_run(graph0, RAW_A)  # same file again: only the rejected payment comes back
    with sf() as s:
        rid2 = s.execute(select(Run.id).order_by(Run.id.desc())).scalars().first()
    extra[reject_utr] = "BNK1/2026/00099"
    html2 = get(f"/review?run={rid2}").text
    check("a pending payment whose UTR Odoo already holds is flagged", "This UTR is already recorded in Odoo (BNK1/2026/00099)" in html2)
    extra.clear()
    r = http.post(base + "/api/decide", json={"run_id": rid2, "action": "close"}, headers=h)
    with sf() as s:
        run2 = s.get(Run, rid2)
    check("closing the run rejects what is left and ends it", r.status_code == 200 and run2.status == "DONE" and len(poster.posted()) == 17)

    print("\n7. Hostile text in a bank narration")
    evil = os.path.join(tmp2, "s.csv")
    small_csv(evil, [["05/07/2026", "NEFT-<script>alert(1)</script>-PAYMENT <img src=x onerror=alert(2)>", "SBIN202607059999", "", "500.00", "500.00"]])
    start_run(graph0, evil)
    with sf() as s:
        rid3 = s.execute(select(Run.id).order_by(Run.id.desc())).scalars().first()
    html = get(f"/review?run={rid3}&tab=unmatched").text
    check("the bank description is shown as plain text, not executed", "&lt;script&gt;" in html and "Bank description" in html and "<script>alert" not in html and "<img src=x" not in html)

    print("\n8. Theme and motion")
    css = http.get(base + "/static/pramaan.css").text
    js = http.get(base + "/static/pramaan.js").text
    decoration = [w for w in ("@keyframes", "animation", "conic-gradient", "backdrop-filter", "#ring", "#cursor", ".orbs", ".ticker", ".rail", ".reveal") if w in css]
    check("no floating objects, mouse circle, moving payment line or other motion in the styles", not decoration, str(decoration))
    check("no pointer-following, scroll or timed animation in the script", not re.search(r"pointermove|requestAnimationFrame|burst|data-count|IntersectionObserver|getAnimations", js))
    hexes = {x.lower() for x in re.findall(r"#[0-9a-fA-F]{6}\b", css + js)}
    rgbs = {tuple(int(v) for v in m) for m in re.findall(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", css + js)}
    check("only the senior's eight colours are used (hex)", hexes <= PALETTE, str(hexes - PALETTE))
    check("only those colours are used (glows and shadows)", rgbs <= RGB, str(rgbs - RGB))
    check("all eight colours are present", PALETTE <= hexes)
    check("Barlow font", "Barlow" in css and "Barlow" in html)

    print("\n9. Logout")
    r = http.post(base + "/logout", data={"csrf_token": "bad"}, allow_redirects=False); check("logout without the token does not log out", get("/review").status_code == 200)
    r = http.post(base + "/logout", data={"csrf_token": csrf}, allow_redirects=False)
    check("logout ends the session", r.status_code == 303 and get("/review").status_code == 303)

    server.should_exit = True
    print("\n" + ("ALL TESTS PASSED" if not fails else f"{len(fails)} TEST(S) FAILED: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
"""
PRAMAAN Phase 8: the Robot Framework library (keywords) for the RPA robot.

The robot does what a person on the Finance team would do every morning, but without help:
  1. looks in data/inbox for new bank statements (.csv / .xlsx), skipping half-copied files and Excel lock files
  2. starts the PRAMAAN reconciliation run for each one (the same LangGraph workflow the web app uses)
  3. checks Odoo before and after (no payment may be created before Finance approves) and checks that every matched invoice is still
     open in Odoo with the balance the run saw
  4. opens the web app in Chrome, signs in as its own user and takes screenshots of the review page, the overdue page and the dashboard
  5. moves the statement to data/archive and writes the evidence (JSON per statement, a summary, the screenshots)
The robot NEVER approves or rejects anything. Approval is Finance's job, in the web app.

Nothing secret is written to the evidence: the robot's password exists only in memory and is typed into the page by this library,
so it never appears in the Robot log.
"""
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

ROBOT_USER = "rpa-robot"
STATEMENT_TYPES = (".csv", ".xlsx")


def _flag(v):
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on")


class PramaanRpa:
    ROBOT_LIBRARY_SCOPE = "SUITE"

    def __init__(self, inbox=None, archive=None, evidence_root=None, odoo_factory=None, run_starter=None, session_factory=None, settle_seconds=1.0, downloads=None):
        # downloaded mail attachments wait here; not used when a test supplies its own inbox
        self.downloads = os.path.abspath(downloads) if downloads else (None if inbox else os.path.join(ROOT, "downloads"))
        self.inbox = os.path.abspath(inbox or os.path.join(ROOT, "data", "inbox"))
        self.archive = os.path.abspath(archive or os.path.join(ROOT, "data", "archive"))
        self.evidence_root = os.path.abspath(evidence_root or os.path.join(ROOT, "robot", "evidence"))
        self._odoo_factory = odoo_factory
        self._run_starter = run_starter
        self._sf = session_factory
        self.settle = float(settle_seconds)
        self.evidence = None
        self._odoo = None
        self._proc = None
        self._port = None
        self._password = None

    # ------------------------------------------------------------------ small helpers
    def _sessions(self):
        if self._sf is None:
            from pramaan_db import get_sessionmaker
            self._sf = get_sessionmaker()
        return self._sf

    def _odoo_client(self):
        if self._odoo is None:
            if self._odoo_factory:
                self._odoo = self._odoo_factory()
            else:
                from odoo_client import Odoo
                self._odoo = Odoo()
                self._odoo.use_company()
        return self._odoo

    def _index_path(self):
        return os.path.join(self.archive, "index.json")

    def _index(self):
        try:
            with open(self._index_path(), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    # ------------------------------------------------------------------ 0. the mailbox
    def fetch_statements_from_email(self):
        from pramaan_inbox import fetch_statements
        return fetch_statements(self.downloads)

    # ------------------------------------------------------------------ 1. the inbox
    def list_inbox_statements(self):
        """Statements waiting in the inbox, oldest first. Skips Excel lock files (~$...), hidden files, other file types and files still being copied."""
        os.makedirs(self.inbox, exist_ok=True)
        folders = [self.inbox]
        if self.downloads and os.path.isdir(self.downloads):  # includes files left over from a day that failed
            folders += [e.path for e in os.scandir(self.downloads) if e.is_dir()]
        found = []
        for folder in folders:
            for name in os.listdir(folder):
                p = os.path.join(folder, name)
                if os.path.isfile(p) and not name.startswith(("~$", ".")) and name.lower().endswith(STATEMENT_TYPES):
                    found.append(p)
        stable = [p for p in found if self._is_stable(p)]
        return sorted(stable, key=lambda p: (os.path.getmtime(p), p))

    def _is_stable(self, path):
        """A file that is still growing (being copied or saved) is left for the next run."""
        try:
            a = os.path.getsize(path)
            time.sleep(self.settle)
            return a == os.path.getsize(path) and a > 0
        except OSError:
            return False

    def statement_fingerprint(self, path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    def statement_already_processed(self, sha256):
        return sha256 in self._index()

    def skip_duplicate_statement(self, path, sha256):
        """The same file was processed before: it is moved to archive/duplicates and nothing is run."""
        d = os.path.join(self.archive, "duplicates")
        os.makedirs(d, exist_ok=True)
        dest = os.path.join(d, f"{datetime.now():%Y%m%d_%H%M%S}__{os.path.basename(path)}")
        shutil.move(path, dest)
        return dest

    def archive_statement(self, path, run_id, sha256):
        """After the run started: the statement leaves the inbox for good, and its fingerprint is remembered."""
        os.makedirs(self.archive, exist_ok=True)
        dest = os.path.join(self.archive, f"{datetime.now():%Y%m%d_%H%M%S}__{os.path.basename(path)}")
        shutil.move(path, dest)
        idx = self._index()
        idx[sha256] = dict(file=os.path.basename(dest), run_id=int(run_id), archived_at=datetime.now().isoformat(timespec="seconds"))
        tmp = self._index_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(idx, f, indent=2)
        os.replace(tmp, self._index_path())
        return dest

    # ------------------------------------------------------------------ 2. Odoo
    def odoo_snapshot(self):
        """Counts in Odoo right now (read only): posted customer invoices, those still open, and customer payments."""
        o = self._odoo_client()
        co = [["company_id", "=", o.company_id]] if getattr(o, "company_id", None) else []
        inv = [["move_type", "=", "out_invoice"], ["state", "=", "posted"]] + co
        return dict(posted_invoices=o.search_count("account.move", inv), open_invoices=o.search_count("account.move", inv + [["amount_residual", ">", 0]]),
                    payments=o.search_count("account.payment", [["payment_type", "=", "inbound"]] + co), taken_at=datetime.now().isoformat(timespec="seconds"))

    def check_run_against_odoo(self, run_id):
        """Every invoice the run matched must exist in Odoo, be posted, and still owe what the run saw (balance before this payment)."""
        from sqlalchemy import select
        from pramaan_db import Txn
        with self._sessions()() as s:
            rows = s.execute(select(Txn).where(Txn.run_id == int(run_id), Txn.cls.in_(("FULLY_PAID", "PARTIALLY_PAID")), Txn.invoice != "")).scalars().all()
        seen = {}
        for t in rows:  # several payments can hit one invoice; the first one saw the real balance
            seen[t.invoice] = max(seen.get(t.invoice, 0.0), float(t.balance_before or 0.0))
        problems = []
        if seen:
            o = self._odoo_client()
            got = {r["name"]: r for r in o.search_read("account.move", [["name", "in", sorted(seen)], ["move_type", "=", "out_invoice"]], ["name", "state", "amount_residual"])}
            for inv, before in sorted(seen.items()):
                r = got.get(inv)
                if not r:
                    problems.append(dict(invoice=inv, problem="not found in Odoo"))
                elif r["state"] != "posted":
                    problems.append(dict(invoice=inv, problem=f"is {r['state']}, not posted"))
                elif abs(float(r["amount_residual"]) - before) > 0.01:
                    problems.append(dict(invoice=inv, problem=f"Odoo now owes {float(r['amount_residual']):.2f} but the run saw {before:.2f}"))
        return dict(checked=len(seen), problems=problems, ok=not problems)

    # ------------------------------------------------------------------ 3. the run
    def start_reconciliation_run(self, path, use_ai=True, use_agents=True):
        """Starts the LangGraph workflow on one statement. It stops at WAITING_APPROVAL (or ends DONE if nothing needs approval)."""
        starter = self._run_starter or self._default_starter
        out = starter(path, _flag(use_ai), _flag(use_agents))
        out = dict(out)
        out["counts"] = self.run_summary(out["run_id"]) if out.get("run_id") else {}
        out["file"] = os.path.basename(path)
        return out

    @staticmethod
    def _default_starter(path, use_ai, use_agents):
        from pramaan_workflow import build_graph, build_real_deps, checkpointer, start_run
        deps = build_real_deps(use_ai=use_ai, use_agents=use_agents)
        return start_run(build_graph(deps, checkpointer()), path)

    def run_summary(self, run_id):
        from pramaan_db import run_counts
        with self._sessions()() as s:
            return run_counts(s, int(run_id))

    def latest_run_id(self):
        from sqlalchemy import func, select
        from pramaan_db import Run
        with self._sessions()() as s:
            return int(s.execute(select(func.max(Run.id))).scalar() or 0)

    # ------------------------------------------------------------------ 4. evidence
    def new_evidence_folder(self):
        self.evidence = os.path.join(self.evidence_root, datetime.now().strftime("%Y%m%d_%H%M%S"))
        os.makedirs(self.evidence, exist_ok=True)
        return self.evidence

    def save_evidence(self, name, data):
        os.makedirs(self.evidence, exist_ok=True)
        p = os.path.join(self.evidence, f"{name}.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str, ensure_ascii=False)
        return p

    def write_evidence_report(self):
        """EVIDENCE.md: one readable page for the auditor, built from the JSON files and the screenshots in the evidence folder."""
        files = sorted(f for f in os.listdir(self.evidence) if f.startswith("statement_") and f.endswith(".json"))
        lines = [f"# PRAMAAN robot evidence {os.path.basename(self.evidence)}", "", f"Written {datetime.now():%d %b %Y %H:%M:%S}. The robot started the runs; it approved nothing.", ""]
        if not files:
            lines.append("No statement was processed in this run.")
        for f in files:
            with open(os.path.join(self.evidence, f), encoding="utf-8") as fh:
                d = json.load(fh)
            c = d.get("counts", {})
            lines += [f"## {d.get('file')}  (run {d.get('run_id')})", "",
                      f"- Status: **{d.get('status')}**  |  sha256 `{str(d.get('sha256', ''))[:16]}...`",
                      f"- Transactions: {c.get('total', 0)}  (fully paid {c.get('fully', 0)}, partly paid {c.get('partial', 0)}, unmatched {c.get('unmatched', 0)}, debits skipped {c.get('skipped', 0)})",
                      f"- Waiting for Finance: {c.get('pending', 0)}",
                      f"- Odoo payments before / after the run: {d.get('odoo_before', {}).get('payments')} / {d.get('odoo_after', {}).get('payments')}  (must be equal)",
                      f"- Matched invoices checked in Odoo: {d.get('odoo_check', {}).get('checked')}  problems: {len(d.get('odoo_check', {}).get('problems', []))}", ""]
        shots = sorted(f for f in os.listdir(self.evidence) if f.lower().endswith(".png"))
        if shots:
            lines += ["## Screenshots", ""] + [f"- {s}" for s in shots] + [""]
        p = os.path.join(self.evidence, "EVIDENCE.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return p

    # ------------------------------------------------------------------ 5. the web app and the browser
    def start_web_app(self, port=0):
        """Starts the PRAMAAN web app in the background (own user, own port) and waits until the login page answers. Returns its address."""
        import requests
        from pramaan_db import create_user
        if self._proc:
            return f"http://127.0.0.1:{self._port}"
        if not port:
            s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        self._password = secrets.token_urlsafe(18)
        create_user(self._sessions(), ROBOT_USER, self._password, "finance", actor="robot")  # the robot has its own user; the password lives in memory only
        log = open(os.path.join(self.evidence or self.evidence_root, "web_app.log"), "ab") if (self.evidence and os.path.isdir(self.evidence)) else subprocess.DEVNULL
        self._proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "manage.py"), "run", "--port", str(port)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        self._port = port
        url = f"http://127.0.0.1:{port}"
        for _ in range(120):
            if self._proc.poll() is not None:
                raise RuntimeError("The web app stopped while starting. See web_app.log in the evidence folder.")
            try:
                if requests.get(url + "/login", timeout=2).status_code == 200:
                    return url
            except requests.RequestException:
                pass
            time.sleep(0.5)
        self.stop_web_app()
        raise RuntimeError("The web app did not answer within 60 seconds.")

    def log_in_to_pramaan_as_robot(self):
        """Types the robot's user name and password into the open login page (through SeleniumLibrary, so the password never reaches the Robot log)."""
        from robot.libraries.BuiltIn import BuiltIn
        sl = BuiltIn().get_library_instance("SeleniumLibrary")
        sl.input_text("id:u", ROBOT_USER)
        sl.input_password("id:p", self._password)
        sl.click_button("css:button[type=submit]")

    def robot_credentials_for_tests(self):
        return ROBOT_USER, self._password

    def stop_web_app(self):
        if self._proc:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._proc = None
        self._password = None

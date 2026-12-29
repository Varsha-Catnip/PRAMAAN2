"""
PRAMAAN audit log: who did what, when, from where, and whether it worked.

Every event is one row in the audit_log table. The application can only ADD rows: there is no edit or delete anywhere, and on SQLite
the database itself refuses UPDATE and DELETE (triggers). Writing an event never stops the action it describes: if the log cannot be
written, the problem is printed and the action goes on. Passwords are never written. Text from outside (a typed user name, a bank
narration) is cleaned of line breaks and cut to a safe length; the pages show it as plain escaped text.
"""
import csv
import io
import re
import sys
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select

from pramaan_db import AuditEvent

CATEGORIES = ["Login", "Approval", "Posting", "Follow-up", "Report", "Run", "User", "Security"]
TEAMS = {"finance": "Finance Review", "admin": "Support Team", "system": "System"}
_CTRL = re.compile(r"[\x00-\x1f\x7f]+")


def _clean(v, n):
    return _CTRL.sub(" ", str(v or "")).strip()[:n]


def log(sf, user, role, category, action, detail="", ip="", ok=True):
    """Adds one event. Never raises."""
    try:
        with sf() as s:
            s.add(AuditEvent(ts=datetime.now(), username=_clean(user, 80), role=_clean(role, 20), category=_clean(category, 20), action=_clean(action, 60),
                             detail=_clean(detail, 600), ip=_clean(ip, 45), ok=bool(ok)))
            s.commit()
    except Exception as e:  # the action itself must go on
        print(f"AUDIT LOG WARNING: could not write '{action}': {type(e).__name__}: {str(e)[:120]}", file=sys.stderr)


def _filters(q="", category="", result="", date_from=None, date_to=None, user="", team=""):
    cond = []
    q = (q or "").strip()
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        cond.append(or_(*(c.ilike(like, escape="\\") for c in (AuditEvent.username, AuditEvent.action, AuditEvent.detail, AuditEvent.category, AuditEvent.ip))))
    if user:
        cond.append(AuditEvent.username == user)
    if team:
        cond.append(AuditEvent.role == team)
    if category in CATEGORIES:
        cond.append(AuditEvent.category == category)
    if result == "failed":
        cond.append(AuditEvent.ok.is_(False))
    elif result == "ok":
        cond.append(AuditEvent.ok.is_(True))
    if date_from:
        cond.append(AuditEvent.ts >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        cond.append(AuditEvent.ts < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    return cond


def query(sf, q="", category="", result="", page=1, per_page=30, date_from=None, date_to=None, user="", team=""):
    """One page of events (newest first) with the number of events and failed events that match the filters."""
    cond = _filters(q, category, result, date_from, date_to, user, team)
    with sf() as s:
        total = s.execute(select(func.count()).select_from(AuditEvent).where(*cond)).scalar() or 0
        failed = s.execute(select(func.count()).select_from(AuditEvent).where(*cond, AuditEvent.ok.is_(False))).scalar() or 0
        pages = max(1, -(-total // per_page))
        page = min(max(1, int(page or 1)), pages)
        rows = s.execute(select(AuditEvent).where(*cond).order_by(AuditEvent.id.desc()).limit(per_page).offset((page - 1) * per_page)).scalars().all()
    return dict(rows=rows, total=total, failed=failed, pages=pages, page=page)


def users(sf):
    with sf() as s:
        return [u for u in s.execute(select(AuditEvent.username).distinct().order_by(AuditEvent.username)).scalars() if u]


def _safe_cell(v):
    v = str(v if v is not None else "")
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v  # a value that starts like a formula can never run as one in Excel


def csv_bytes(sf, q="", category="", result="", date_from=None, date_to=None, limit=100000, user="", team=""):
    cond = _filters(q, category, result, date_from, date_to, user, team)
    with sf() as s:
        rows = s.execute(select(AuditEvent).where(*cond).order_by(AuditEvent.id.desc()).limit(limit)).scalars().all()
    out = io.StringIO(newline="")
    w = csv.writer(out)
    w.writerow(["When", "User", "Team", "Category", "Action", "Detail", "IP", "Result"])
    for e in rows:
        w.writerow([_safe_cell(x) for x in (e.ts.strftime("%Y-%m-%d %H:%M:%S"), e.username, TEAMS.get(e.role, e.role), e.category, e.action, e.detail, e.ip, "OK" if e.ok else "FAILED")])
    return ("\ufeff" + out.getvalue()).encode("utf-8"), len(rows)

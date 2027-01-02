"""
PRAMAAN database layer (SQLAlchemy). SQLite now, PostgreSQL later: change only PRAMAAN_DB_URL in .env.

    PRAMAAN_DB_URL=postgresql+psycopg://user:password@localhost:5433/pramaan
    PRAMAAN_DB_URL=postgresql+psycopg://user:pass@host/pramaan

Tables
  runs           one row per statement run (file, status, counts, the LangGraph thread id)
  transactions   every statement row with its class, reason, action, the result of EVERY check, the AI/agent
                 explanation and the Finance decision. Indexed on run, UTR and invoice for large volumes.
  utr_register   every UTR already processed, so the same payment can never be proposed or posted twice
                 (PROPOSED when found, CONFIRMED when Finance approves, released when Finance rejects)
"""
import json
import os
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Index, Integer, String, Text, create_engine, delete, func, select, update
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from pramaan_llm import ROOT  # also loads .env


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String(80), unique=True)
    file_name: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(30), default="RUNNING")  # RUNNING, WAITING_APPROVAL, DONE, FAILED
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    finished_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    rows_total: Mapped[int] = mapped_column(Integer, default=0)
    ai_reads: Mapped[int] = mapped_column(Integer, default=0)
    ai_errors: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(Text, default="")


class Txn(Base):
    __tablename__ = "transactions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer)
    row_no: Mapped[int] = mapped_column(Integer)
    txn_date: Mapped[date] = mapped_column(Date)
    utr: Mapped[str] = mapped_column(String(60), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    credit: Mapped[float] = mapped_column(Float, default=0.0)
    debit: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    balance: Mapped[float] = mapped_column(Float, nullable=True)
    cls: Mapped[str] = mapped_column(String(20), default="NEW")  # NEW, FULLY_PAID, PARTIALLY_PAID, UNMATCHED, SKIPPED_DEBIT
    reason: Mapped[str] = mapped_column(String(40), default="")
    action: Mapped[str] = mapped_column(Text, default="")
    invoice: Mapped[str] = mapped_column(String(40), default="")
    balance_before: Mapped[float] = mapped_column(Float, nullable=True)
    balance_after: Mapped[float] = mapped_column(Float, nullable=True)
    customer_score: Mapped[float] = mapped_column(Float, nullable=True)
    failed_checks: Mapped[str] = mapped_column(String(60), default="")
    checks_json: Mapped[str] = mapped_column(Text, default="[]")
    explanation: Mapped[str] = mapped_column(Text, default="")
    advice: Mapped[str] = mapped_column(Text, default="")
    explained_by: Mapped[str] = mapped_column(String(20), default="")  # AGENT or RULES
    inv_customer: Mapped[str] = mapped_column(String(200), nullable=True)  # facts of the matched invoice at the time of matching
    inv_date: Mapped[date] = mapped_column(Date, nullable=True)
    inv_due: Mapped[date] = mapped_column(Date, nullable=True)
    inv_total: Mapped[float] = mapped_column(Float, nullable=True)
    inv_ref: Mapped[str] = mapped_column(String(80), nullable=True)  # the payment reference printed on the invoice
    decision: Mapped[str] = mapped_column(String(12), default="NA")  # NA, PENDING, APPROVED, REJECTED
    decided_by: Mapped[str] = mapped_column(String(60), default="")
    decided_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    posted: Mapped[bool] = mapped_column(Boolean, default=False)
    post_ref: Mapped[str] = mapped_column(String(80), default="")
    __table_args__ = (Index("ix_txn_run_row", "run_id", "row_no"), Index("ix_txn_utr", "utr"),
                      Index("ix_txn_invoice", "invoice"), Index("ix_txn_run_decision", "run_id", "decision"))


class UtrRegisterRow(Base):
    __tablename__ = "utr_register"
    utr: Mapped[str] = mapped_column(String(60), primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer)
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    status: Mapped[str] = mapped_column(String(12), default="PROPOSED")  # PROPOSED, CONFIRMED


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(60), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="finance")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Followup(Base):
    """One row per follow-up email Finance asked for: what was drafted, to whom, whether it was sent, and by whom."""
    __tablename__ = "followups"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_key: Mapped[str] = mapped_column(String(40))  # c<Odoo partner id>
    customer: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200), default="")
    sent_to: Mapped[str] = mapped_column(String(200), default="")
    invoices: Mapped[str] = mapped_column(Text, default="")
    amount: Mapped[float] = mapped_column(Float, default=0.0)
    oldest_days: Mapped[int] = mapped_column(Integer, default=0)
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="DRY")  # SENT, DRY, FAILED
    detail: Mapped[str] = mapped_column(Text, default="")
    sent_by: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    __table_args__ = (Index("ix_followup_customer", "customer_key", "created_at"),)


_engines = {}


class AuditEvent(Base):
    """One row for every event worth remembering: who did what, when, from where, and whether it worked. Append-only (see the triggers below)."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    username: Mapped[str] = mapped_column(String(80), default="")
    role: Mapped[str] = mapped_column(String(20), default="")  # finance, admin, system or empty (an unknown name at a failed login)
    category: Mapped[str] = mapped_column(String(20))  # Login, Approval, Posting, Follow-up, Report, Run, User, Security
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text, default="")
    ip: Mapped[str] = mapped_column(String(45), default="")
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (Index("ix_audit_ts", "ts"), Index("ix_audit_cat_ts", "category", "ts"))


def _audit_triggers():
    from sqlalchemy import DDL, event
    for name, op in (("audit_log_no_update", "UPDATE"), ("audit_log_no_delete", "DELETE")):
        ddl = DDL(f"CREATE TRIGGER IF NOT EXISTS {name} BEFORE {op} ON audit_log BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;")
        event.listen(AuditEvent.__table__, "after_create", ddl.execute_if(dialect="sqlite"))


    fn = DDL("CREATE OR REPLACE FUNCTION pramaan_audit_ro() RETURNS trigger LANGUAGE plpgsql AS $$ "
             "BEGIN RAISE EXCEPTION 'the audit log is append-only'; END $$")
    tr = DDL("CREATE TRIGGER audit_log_read_only BEFORE UPDATE OR DELETE ON audit_log FOR EACH ROW EXECUTE FUNCTION pramaan_audit_ro()")
    for ddl in (fn, tr):
        event.listen(AuditEvent.__table__, "after_create", ddl.execute_if(dialect="postgresql"))


_audit_triggers()


def _add_missing_columns(eng):
    """Older databases get the new columns added in place (nothing is deleted)."""
    from sqlalchemy import inspect, text
    insp = inspect(eng)
    with eng.begin() as conn:
        for table in Base.metadata.sorted_tables:
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(dialect=eng.dialect)}'))


def get_sessionmaker(url=None):
    url = url or os.getenv("PRAMAAN_DB_URL")
    if not url:
        raise RuntimeError("Set PRAMAAN_DB_URL in .env, for example postgresql+psycopg://pramaan:PASSWORD@localhost:5433/pramaan")
    if url not in _engines:
        if url.startswith("sqlite:///"):
            os.makedirs(os.path.dirname(os.path.abspath(url[len("sqlite:///"):])), exist_ok=True)
        kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
        eng = create_engine(url, future=True, **kw)
        Base.metadata.create_all(eng)
        _add_missing_columns(eng)
        _engines[url] = sessionmaker(eng, expire_on_commit=False)
    return _engines[url]


class DbUtrRegister:
    """Behaves like a set for the engine (`in` and `add`) but looks UTRs up in the database, so it works at any size."""

    def __init__(self, session_factory):
        self.sf = session_factory
        self.local = set()

    def __contains__(self, utr):
        if utr in self.local:
            return True
        with self.sf() as s:
            return s.get(UtrRegisterRow, utr) is not None

    def add(self, utr):
        self.local.add(utr)


# ------------------------------------------------------------------ helpers
def result_to_values(r):
    return dict(cls=r.cls, reason=r.reason, action=r.action, invoice=r.invoice, balance_before=r.balance_before,
                balance_after=r.balance_after, customer_score=r.customer_score, failed_checks=",".join(r.failed_checks),
                checks_json=json.dumps([dict(code=c.code, name=c.name, passed=c.passed, detail=c.detail) for c in r.checks]),
                inv_customer=r.invoice_customer or None, inv_date=r.invoice_date, inv_due=r.invoice_due, inv_total=r.invoice_total, inv_ref=r.invoice_ref or None,
                decision="PENDING" if r.cls in ("FULLY_PAID", "PARTIALLY_PAID") else "NA")


def run_counts(s, run_id):
    rows = s.execute(select(Txn.cls, func.count()).where(Txn.run_id == run_id).group_by(Txn.cls)).all()
    c = {k: v for k, v in rows}
    dec = dict(s.execute(select(Txn.decision, func.count()).where(Txn.run_id == run_id).group_by(Txn.decision)).all())
    return dict(total=sum(c.values()), fully=c.get("FULLY_PAID", 0), partial=c.get("PARTIALLY_PAID", 0),
                unmatched=c.get("UNMATCHED", 0), skipped=c.get("SKIPPED_DEBIT", 0), pending=dec.get("PENDING", 0),
                approved=dec.get("APPROVED", 0), rejected=dec.get("REJECTED", 0))


def apply_decisions(s, run_id, decisions, user="finance"):
    """decisions: {"approve": [txn ids], "reject": [txn ids], "approve_all": bool, "final": bool}. Only PENDING rows change."""
    now = datetime.now()
    pend = select(Txn.id).where(Txn.run_id == run_id, Txn.decision == "PENDING")
    pending_ids = {i for (i,) in s.execute(pend).all()}
    approve = pending_ids if decisions.get("approve_all") else pending_ids & set(decisions.get("approve", []))
    reject = pending_ids & set(decisions.get("reject", [])) - approve
    for ids, dec in ((approve, "APPROVED"), (reject, "REJECTED")):
        if ids:
            s.execute(update(Txn).where(Txn.id.in_(ids)).values(decision=dec, decided_by=user, decided_at=now))
    # UTR register: approved -> CONFIRMED, rejected -> released so a corrected statement can be processed again
    if approve:
        utrs = [u for (u,) in s.execute(select(Txn.utr).where(Txn.id.in_(approve))).all()]
        s.execute(update(UtrRegisterRow).where(UtrRegisterRow.utr.in_([u.strip().upper() for u in utrs])).values(status="CONFIRMED"))
    if reject:
        utrs = [u for (u,) in s.execute(select(Txn.utr).where(Txn.id.in_(reject))).all()]
        s.execute(delete(UtrRegisterRow).where(UtrRegisterRow.utr.in_([u.strip().upper() for u in utrs])))
    s.commit()
    return len(approve), len(reject)


# ------------------------------------------------------------------ users (passwords are stored only as bcrypt hashes)
def create_user(sf, username, password, role="finance", actor="cli"):
    import bcrypt
    h = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")
    with sf() as s:
        u = s.execute(select(User).where(User.username == username)).scalar_one_or_none()
        was = u.role if u else None
        if u:
            u.password_hash, u.role, u.active = h, role, True
        else:
            s.add(User(username=username, password_hash=h, role=role))
        s.commit()
    from pramaan_audit import log  # the password itself is never written anywhere except as a bcrypt hash
    if was is None:
        log(sf, actor, "system", "User", "user.create", f"user {username}, team {role}")
    else:
        log(sf, actor, "system", "User", "user.password_reset", f"user {username}, team {role}" + (f" (was {was})" if was != role else ""))


def login_info(sf, username, password):
    """{'username', 'role'} if the password is right and the user is active, else None. Same work for unknown users (no timing hint)."""
    import bcrypt
    with sf() as s:
        u = s.execute(select(User).where(User.username == username)).scalar_one_or_none()
    hashed = (u.password_hash if u else "$2b$12$C6UzMDM.H6dfI/f/IKcEeO5aWpt8p4bY7k0wU3z6X7R8r4Rk3sQhW").encode("ascii")
    try:
        ok = bcrypt.checkpw(password.encode("utf-8"), hashed)
    except ValueError:
        ok = False
    return dict(username=u.username, role=u.role) if (u and u.active and ok) else None


def check_login(sf, username, password):
    """The user's name if the password is right and the user is active, else None."""
    info = login_info(sf, username, password)
    return info["username"] if info else None

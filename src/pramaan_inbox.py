"""Fetch bank statements from email (IMAP) into data/inbox, and count emails received from customers.
.env: GMAIL_USER, GMAIL_APP_PASSWORD (the mailbox), PRAMAAN_STATEMENT_SENDERS, PRAMAAN_CUSTOMER_SENDERS (comma separated addresses)."""
import email
import imaplib
import json
import os
import re
from datetime import date, timedelta
from email.header import decode_header, make_header
from email.utils import parseaddr

from pramaan_llm import ROOT  # also loads .env

STATE = os.path.join(ROOT, "data", "mail_state.json")


def _state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"statements": [], "customers": []}


def received_count():
    return len(_state()["customers"])


def _senders(name):
    return [a.strip().lower() for a in os.getenv(name, "").split(",") if a.strip()]


def _attachments(msg):
    for n, part in enumerate(msg.walk()):
        name = str(make_header(decode_header(part.get_filename() or "")))
        name = re.sub(r"[^A-Za-z0-9._ -]", "_", os.path.basename(name))
        data = part.get_payload(decode=True)
        if data and name.lower().endswith((".csv", ".xlsx")):
            yield n, name, data


def _save_state(state):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(STATE + ".tmp", STATE)


def fetch_statements(downloads=None, imap_factory=imaplib.IMAP4_SSL, today=None):
    """Unread statement mails received today -> downloads/YYYY-MM-DD/. A mail is marked read only after its file is saved."""
    today = today or date.today()
    downloads = downloads or os.path.join(ROOT, "downloads")
    user = (os.getenv("PRAMAAN_INBOX_USER") or os.getenv("GMAIL_USER", "")).strip()
    password = re.sub(r"\s", "", os.getenv("PRAMAAN_INBOX_APP_PASSWORD") or os.getenv("GMAIL_APP_PASSWORD", ""))
    banks, customers = _senders("PRAMAAN_STATEMENT_SENDERS"), _senders("PRAMAAN_CUSTOMER_SENDERS")
    subject = os.getenv("PRAMAAN_STATEMENT_SUBJECT", "").strip() or "Bank Statement"
    days_back = int(os.getenv("PRAMAAN_DAYS_BACK") or 0)
    if not (user and password and banks):
        raise RuntimeError("Set PRAMAAN_INBOX_USER, PRAMAAN_INBOX_APP_PASSWORD and PRAMAAN_STATEMENT_SENDERS in .env")
    since = today - timedelta(days=days_back)
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[since.month - 1]
    state, saved = _state(), []
    box = imap_factory(os.getenv("PRAMAAN_IMAP_HOST", "imap.gmail.com"))
    try:
        box.login(user, password)
        box.select("INBOX")
        for sender in banks:
            query = ["UNSEEN", "SINCE", f"{since.day:02d}-{month}-{since.year}", "FROM", f'"{sender}"']
            if subject:
                query += ["SUBJECT", f'"{subject}"']
            for num in box.search(None, *query)[1][0].split():
                msg = email.message_from_bytes(box.fetch(num, "(BODY.PEEK[])")[1][0][1])
                mid = msg.get("Message-ID") or f"{sender}|{msg.get('Date')}"
                if parseaddr(msg.get("From", ""))[1].lower() != sender:
                    continue
                if mid not in state["statements"]:
                    files = list(_attachments(msg))
                    if not files:
                        print(f"Mail from {sender} has no CSV/Excel attachment; left unread.")
                        continue
                    folder = os.path.join(downloads, today.isoformat())
                    os.makedirs(folder, exist_ok=True)
                    for n, name, data in files:
                        path = os.path.join(folder, f"mail{len(state['statements'])}_{n}_{name}")
                        with open(path + ".part", "wb") as f:
                            f.write(data)
                        os.replace(path + ".part", path)
                        saved.append(path)
                    state["statements"].append(mid)
                    _save_state(state)
                box.store(num, "+FLAGS", "\\Seen")
        for sender in customers:  # only counted for the dashboard; these mails are not touched
            for num in box.search(None, "FROM", f'"{sender}"')[1][0].split():
                msg = email.message_from_bytes(box.fetch(num, "(BODY.PEEK[])")[1][0][1])
                mid = msg.get("Message-ID") or f"{sender}|{msg.get('Date')}"
                if mid not in state["customers"]:
                    state["customers"].append(mid)
        _save_state(state)
    finally:
        box.logout()
    return saved


if __name__ == "__main__":
    print(fetch_statements() or "No bank statement received today")

"""Fetch bank statements from email (IMAP) into data/inbox, and count emails received from customers.
.env: GMAIL_USER, GMAIL_APP_PASSWORD (the mailbox), PRAMAAN_STATEMENT_SENDERS, PRAMAAN_CUSTOMER_SENDERS (comma separated addresses)."""
import email
import imaplib
import json
import os
import re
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


def fetch_statements(inbox=None, imap_factory=imaplib.IMAP4_SSL):
    """Saves new .csv/.xlsx attachments from approved senders. Mail is left unread. Returns the saved paths."""
    inbox = inbox or os.path.join(ROOT, "data", "inbox")
    user = os.getenv("GMAIL_USER", "").strip()
    password = re.sub(r"\s", "", os.getenv("GMAIL_APP_PASSWORD", ""))
    banks, customers = _senders("PRAMAAN_STATEMENT_SENDERS"), _senders("PRAMAAN_CUSTOMER_SENDERS")
    if not (user and password and banks):
        raise RuntimeError("Set GMAIL_USER, GMAIL_APP_PASSWORD and PRAMAAN_STATEMENT_SENDERS in .env")
    state, saved = _state(), []
    os.makedirs(inbox, exist_ok=True)
    box = imap_factory(os.getenv("PRAMAAN_IMAP_HOST", "imap.gmail.com"))
    try:
        box.login(user, password)
        box.select("INBOX", readonly=True)
        for kind, senders in (("statements", banks), ("customers", customers)):
            for sender in senders:
                for num in box.search(None, "FROM", f'"{sender}"')[1][0].split():
                    msg = email.message_from_bytes(box.fetch(num, "(BODY.PEEK[])")[1][0][1])
                    mid = msg.get("Message-ID") or f"{sender}|{msg.get('Date')}"
                    if parseaddr(msg.get("From", ""))[1].lower() != sender or mid in state[kind]:
                        continue
                    if kind == "statements":
                        for n, part in enumerate(msg.walk()):
                            name = str(make_header(decode_header(part.get_filename() or "")))
                            name = re.sub(r"[^A-Za-z0-9._ -]", "_", os.path.basename(name))
                            data = part.get_payload(decode=True)
                            if data and name.lower().endswith((".csv", ".xlsx")):
                                path = os.path.join(inbox, f"mail{len(state[kind])}_{n}_{name}")
                                with open(path, "wb") as f:
                                    f.write(data)
                                saved.append(path)
                    state[kind].append(mid)
    finally:
        box.logout()
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(state, f)
    return saved


if __name__ == "__main__":
    print(fetch_statements())

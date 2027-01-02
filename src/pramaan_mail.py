"""
PRAMAAN Phase 6: sends the follow-up email through Gmail SMTP.

Settings (.env):
    PRAMAAN_MAIL_MODE=dry          dry (default): the email is built and checked but NOT sent;  live: it is really sent
    GMAIL_USER=catnip.accounts.demo@gmail.com
    GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx     a Google "app password" (needs 2-step verification), never the normal password
    PRAMAAN_MAIL_REDIRECT=         optional: send EVERY mail to this one address instead (the intended customer is shown in the mail)
    PRAMAAN_SMTP_HOST=smtp.gmail.com   PRAMAAN_SMTP_PORT=587
The password is never printed, stored in the database or put in an error message.
"""
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from pramaan_llm import ROOT  # also loads .env  # noqa: F401


class MailSettings:
    def __init__(self, **kw):
        g = lambda k, d="": kw.get(k, os.getenv(k.upper(), d))
        self.mode = "live" if str(g("pramaan_mail_mode", "dry")).strip().lower() == "live" else "dry"
        self.user = re.sub(r"[\s\"']", "", str(g("gmail_user")))
        self.password = re.sub(r"[\s\"']", "", str(g("gmail_app_password")))  # spaces, tab, non-breaking space and quotes pasted by mistake
        self.redirect = str(g("pramaan_mail_redirect")).strip()
        self.host = str(g("pramaan_smtp_host", "smtp.gmail.com")).strip()
        self.port = int(g("pramaan_smtp_port", "587") or 587)
        self.from_name = str(g("pramaan_mail_from_name", "Catnip Infotech Accounts")).strip()


def _attempts(port):
    """(port, uses_ssl_from_the_start). The configured port first, then the other Gmail port."""
    first = (port, port == 465)
    other = (465, True) if not first[1] else (587, False)
    return [first, other]


def _connect(host, port, use_ssl):
    ctx = ssl.create_default_context()
    if use_ssl:
        return smtplib.SMTP_SSL(host, port, timeout=30, context=ctx)
    server = smtplib.SMTP(host, port, timeout=30)
    try:
        server.ehlo()
        server.starttls(context=ctx)
        server.ehlo()
    except Exception:
        _close(server)
        raise
    return server


def _close(server):
    try:
        if server is not None:
            server.quit()
    except Exception:
        pass


def send_mail(to, subject, body, html=None, settings=None, smtp_factory=None, attachments=None):
    """Returns {status: SENT | DRY | FAILED, sent_to, detail}. Never raises, never includes the password."""
    st = settings or MailSettings()
    for label, v in (("recipient", to), ("subject", subject)):
        if "\n" in v or "\r" in v:
            return dict(status="FAILED", sent_to="", detail=f"The {label} contains a line break, so it was refused.")
    actual = st.redirect or to
    text = body if not st.redirect else f"[Test mode: this mail was meant for {to}]\n\n{body}"
    if html and st.redirect:
        import html as _h
        html = f"<p><i>[Test mode: this mail was meant for {_h.escape(to)}]</i></p>" + html
    if st.mode != "live":
        return dict(status="DRY", sent_to=actual, detail="Mail mode is dry: the email was checked but not sent. Set PRAMAAN_MAIL_MODE=live in .env to send it.")
    if not st.user or not st.password:
        return dict(status="FAILED", sent_to=actual, detail="GMAIL_USER or GMAIL_APP_PASSWORD is empty in .env.")
    msg = EmailMessage()
    msg["From"] = formataddr((st.from_name, st.user))
    msg["To"] = actual
    msg["Subject"] = subject
    if st.redirect:
        msg["X-PRAMAAN-Intended-To"] = to
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    for name, data in attachments or []:
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    connect = (lambda host, port, use_ssl: smtp_factory(host, port)) if smtp_factory else _connect
    server, tried, last, stage = None, [], None, "connect"
    for port, use_ssl in _attempts(st.port):  # step 1: reach Gmail and log in; if the connection is cut, the other Gmail port is tried
        tried.append(port)
        stage = "connect"
        try:
            server = connect(st.host, port, use_ssl)
            stage = "login"
            server.login(st.user, st.password)
            break
        except smtplib.SMTPAuthenticationError:
            _close(server)
            return dict(status="FAILED", sent_to=actual, detail="Gmail refused the login. Use a Google app password (2-step verification must be on), not the normal password.")
        except (smtplib.SMTPException, OSError) as e:  # includes SMTPServerDisconnected, timeouts, refused connections, TLS errors
            last = e
            _close(server)
            server = None
    if server is None:
        why = str(last).replace(st.password, "***")[:120]
        if stage == "login":
            return dict(status="FAILED", sent_to=actual, detail=f"Gmail was reached but closed the connection while logging in ({type(last).__name__}: {why}). "
                        "Most likely causes: the antivirus 'email scanning' (it sits between this computer and Gmail), or the app password is wrong or was revoked. "
                        "Create a new app password and check GMAIL_USER and GMAIL_APP_PASSWORD in .env")
        return dict(status="FAILED", sent_to=actual, detail=f"Could not connect to Gmail on port {' or '.join(map(str, tried))} ({type(last).__name__}: {why}). "
                    "Your network, firewall or antivirus is probably blocking mail. Try another network (for example a phone hotspot), switch off the antivirus 'email scanning' option, "
                    "or check GMAIL_USER and GMAIL_APP_PASSWORD in .env")
    try:  # step 2: send. A failure here is never retried, so a customer cannot get the same mail twice.
        server.send_message(msg)
        return dict(status="SENT", sent_to=actual, detail="Sent through Gmail SMTP.")
    except smtplib.SMTPRecipientsRefused:
        return dict(status="FAILED", sent_to=actual, detail="Gmail refused the recipient address.")
    except Exception as e:
        return dict(status="FAILED", sent_to=actual, detail=f"{type(e).__name__}: {str(e).replace(st.password, '***')[:200]}")
    finally:
        _close(server)

"""
PRAMAAN Phase 6 mail check: finds out why Gmail mail does not work on this computer. Sends NOTHING.

Run from the project folder:
    python src/phase6_check_mail.py

For port 587 (STARTTLS) and port 465 (SSL) it shows: whether Gmail answers, WHO issued the security certificate you receive
(Google, or an antivirus / proxy sitting in between), and whether the login from .env is accepted. The password is never printed.
"""
import smtplib
import socket

from pramaan_mail import MailSettings, _close, _connect


def issuer_of(server):
    try:
        cert = server.sock.getpeercert()
        d = {k: v for part in cert["issuer"] for k, v in part}
        return d.get("organizationName", ""), d.get("commonName", "")
    except Exception as e:
        return "", f"(could not read: {type(e).__name__})"


def main():
    st = MailSettings()
    print(f"Mail mode: {st.mode}   Gmail user: {st.user or '(empty)'}   Test address: {st.redirect or '(none)'}")
    pw = st.password
    print(f"App password: {len(pw)} characters" + ("  (Google app passwords are exactly 16 letters)" if len(pw) != 16 else "  (looks right)")
          + ("  WARNING: it has characters that are not letters or digits" if pw and not pw.isalnum() else ""))
    if "@" not in st.user:
        print("WARNING: GMAIL_USER must be the full address, for example name@gmail.com\n")
    try:
        print(f"Internet name lookup for {st.host}: {socket.gethostbyname(st.host)}\n")
    except OSError as e:
        print(f"Cannot find {st.host} ({e}). There is no internet connection or DNS is blocked.")
        return
    intercepted = False
    for port, use_ssl in ((587, False), (465, True)):
        label = f"Port {port} ({'SSL' if use_ssl else 'STARTTLS'})"
        server = None
        try:
            server = _connect(st.host, port, use_ssl)
        except Exception as e:
            print(f"{label}: could not connect, {type(e).__name__}: {e}")
            continue
        org, cn = issuer_of(server)
        google = "google" in (org + cn).lower()
        intercepted = intercepted or not google
        print(f"{label}: Gmail answered. Security certificate issued by: {org or '?'} / {cn or '?'}  -> " + ("Google, good" if google else "NOT GOOGLE: an antivirus or proxy is intercepting the connection"))
        print(f"   login methods offered: {server.esmtp_features.get('auth', '(none)')}")
        if not st.user or not pw:
            print("   login not tried: GMAIL_USER or GMAIL_APP_PASSWORD is empty in .env")
        else:
            try:
                server.login(st.user, pw)
                print("   Login: OK. Mail will work on this port. (Nothing was sent.)")
            except smtplib.SMTPAuthenticationError as e:
                print(f"   Login: Gmail refused it ({e.smtp_code}). Create a new Google app password (2-step verification must be on).")
            except Exception as e:
                print(f"   Login: FAILED, {type(e).__name__}: {str(e).replace(pw, '***')[:150]}")
        _close(server)
    if intercepted:
        print("\nYour antivirus or a proxy is intercepting mail (the certificate is not Google's). Switch off its 'email scanning' / 'mail shield' / 'SSL scanning' for a minute and run this again, or use a phone hotspot.")


if __name__ == "__main__":
    main()

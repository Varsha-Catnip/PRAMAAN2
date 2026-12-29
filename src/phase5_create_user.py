"""
PRAMAAN Phase 5: create (or reset the password of) a Finance user for the web app.

    python src/phase5_create_user.py finance1
    python src/phase5_create_user.py finance1 --role finance     (Finance Review team: approves payments)
    python src/phase5_create_user.py admin1 --role admin         (Support Team: audit log only)

The password is typed at a hidden prompt, so it never appears on screen or in the command history.
It is stored only as a bcrypt hash. Run it again for the same name to set a new password.
"""
import argparse
import getpass
import sys

from pramaan_db import create_user, get_sessionmaker


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("username")
    ap.add_argument("--role", default="finance", choices=["finance", "admin"])
    a = ap.parse_args()
    pw = getpass.getpass(f"Password for {a.username}: ")
    if len(pw) < 8:
        sys.exit("STOP: use at least 8 characters.")
    if pw != getpass.getpass("Type it again: "):
        sys.exit("STOP: the two passwords differ.")
    create_user(get_sessionmaker(), a.username.strip(), pw, a.role)
    print(f"User '{a.username}' is ready. Start the app with:  python src/phase5_run_app.py")


if __name__ == "__main__":
    main()

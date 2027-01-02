"""All PRAMAAN commands.   python manage.py <command>

  run            start the web app (http://127.0.0.1:8000)
  user NAME      create a user or reset the password (--role finance | admin)
  users          change the usernames and passwords of existing users
  check-mail     fetch new statement mail (used by run_daily.bat)
  why-mail       show why a mail is or is not picked up
  sample         add 10 new invoices in Odoo and a matching statement
  fresh-start    DELETE all old data, then create new sample data
  invoice-pdfs   redo the PDF of every posted customer invoice in Odoo
"""
import argparse, getpass, os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))
import pramaan_llm  # loads .env
import uvicorn
from sqlalchemy import select
from pramaan_app import create_app
from pramaan_db import User, get_sessionmaker
from pramaan_db import create_user, get_sessionmaker


def run_app():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    sf = get_sessionmaker()
    with sf() as s:
        names = [u for (u,) in s.execute(select(User.username)).all()]
    n = len(names)
    print(f"Database: {sf.kw['bind'].url}   users: {', '.join(names) or 'none'}")
    if not n:
        print("No user exists yet. Create one first:  python manage.py user finance1")
        return
    mode = os.getenv("PRAMAAN_POST_MODE", "dry").lower()
    print(f"PRAMAAN Finance app  http://{a.host}:{a.port}   posting mode: {'LIVE (writes to Odoo)' if mode == 'live' else 'DRY RUN (nothing is written to Odoo)'}")
    uvicorn.run(create_app(session_factory=sf), host=a.host, port=a.port, log_level="warning")


def add_user():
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
    print(f"User '{a.username}' is ready. Start the app with:  python manage.py run")


def change_users():
    from sqlalchemy import select
    from pramaan_db import User, create_user, get_sessionmaker
    sf = get_sessionmaker()
    with sf() as s:
        users = [(u.username, u.role) for u in s.execute(select(User).where(User.role.in_(("finance", "admin")))).scalars() if u.username != "rpa-robot"]
    for old, role in users:
        print(f"\n{'Finance Review' if role == 'finance' else 'Support Team'} user '{old}'")
        new = input("New username (Enter keeps it): ").strip() or old
        while True:
            pw = getpass.getpass("New password (8 or more characters): ")
            if len(pw) >= 8 and pw == getpass.getpass("Type it again: "):
                break
            print("Too short or not the same. Try again.")
        with sf() as s:
            if new != old and s.execute(select(User).where(User.username == new)).scalar_one_or_none():
                print("That username is taken. Nothing changed for this user.")
                continue
            s.execute(select(User).where(User.username == old)).scalar_one().username = new
            s.commit()
        create_user(sf, new, pw, role)
        print("Saved:", new)


def check_mail():
    from PramaanRpa import PramaanRpa
    bot = PramaanRpa()
    bot.fetch_statements_from_email()
    if not bot.list_inbox_statements():
        print("No bank statement received today")
        sys.exit(10)  # run_daily.bat then skips the robot


def sample_data(wipe):
    import pramaan_tools as tools
    from odoo_client import Odoo
    from sqlalchemy import create_engine
    from pramaan_db import create_user, get_sessionmaker
    odoo = Odoo()
    odoo.use_company()
    people = tools.customers(odoo)
    if wipe:
        print(f"This DELETES every customer invoice and payment of '{os.getenv('ODOO_COMPANY')}' in Odoo, and all PRAMAAN data.")
        if input("Type YES to continue: ") != "YES":
            sys.exit("Nothing changed.")
        with create_engine(os.getenv("PRAMAAN_DB_URL", "")).connect():  # stop before deleting if the database is down
            pass
        left = tools.remove_from_odoo(odoo)
        if left:
            sys.exit("Odoo refused to delete these:\n  " + "\n  ".join(left))
        tools.clear_pramaan()
        sf = get_sessionmaker()
        for name, role in (("finance1", "finance"), ("admin1", "admin")):
            create_user(sf, name, getpass.getpass(f"New password for {name}: "), role)
    path = tools.write_statement(tools.create_data(odoo, people))
    print("\nEmail this file with subject 'Bank Statement':", path)


def invoice_pdfs():
    import pramaan_tools as tools
    from odoo_client import Odoo
    odoo = Odoo()
    odoo.use_company()
    moves = odoo.search_read("account.move", [["move_type", "=", "out_invoice"], ["state", "=", "posted"], ["company_id", "=", odoo.company_id]], ["name"])
    for m in moves:
        print("Updated", tools.attach_new_pdf(odoo, m["id"]))


def why_mail():
    import pramaan_tools as tools
    tools.why_mail()


COMMANDS = {"run": run_app, "user": add_user, "users": change_users, "check-mail": check_mail, "why-mail": why_mail,
            "sample": lambda: sample_data(False), "fresh-start": lambda: sample_data(True), "invoice-pdfs": invoice_pdfs}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    command = sys.argv.pop(1)  # the rest (such as --port or --role) is read by the command itself
    COMMANDS[command]()

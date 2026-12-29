"""
PRAMAAN Phase 5: start the Finance web app.

    python src/phase5_run_app.py                  then open http://127.0.0.1:8000
    python src/phase5_run_app.py --port 8080

Posting to Odoo is controlled by PRAMAAN_POST_MODE in .env:
    dry   (default)  approvals are saved, payments are only CHECKED against Odoo, nothing is written
    live             approved payments are created in Odoo as customer payments matched to their invoices
Optional: PRAMAAN_USE_AI=off and PRAMAAN_AGENTS=off turn off the Bedrock reader and the CrewAI agents.
"""
import argparse
import os

import uvicorn
from sqlalchemy import func, select

from pramaan_app import create_app
from pramaan_db import User, get_sessionmaker


def main():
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
        print("No user exists yet. Create one first:  python src/phase5_create_user.py finance1")
        return
    mode = os.getenv("PRAMAAN_POST_MODE", "dry").lower()
    print(f"PRAMAAN Finance app  http://{a.host}:{a.port}   posting mode: {'LIVE (writes to Odoo)' if mode == 'live' else 'DRY RUN (nothing is written to Odoo)'}")
    uvicorn.run(create_app(session_factory=sf), host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
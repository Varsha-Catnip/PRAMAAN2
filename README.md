# PRAMAAN: Customer Payment Tracking and Bank Reconciliation (Catnip Infotech)

Bank statements arrive by email, are checked against Odoo invoices, reviewed by Finance and posted to Odoo after approval.

## Start (PowerShell, in this folder)
Docker Desktop and Odoo must be running.

    docker start pramaan-db
    .venv\Scripts\Activate.ps1
    python manage.py run

Open http://127.0.0.1:8000

## Automation (once)
    powershell -ExecutionPolicy Bypass -File .\setup_schedule.ps1
Checks the mailbox every 5 minutes. Log: logs\daily.log

## Commands
    python manage.py                 lists all commands
    python manage.py user NAME --role finance|admin
    python manage.py users           change usernames and passwords
    python manage.py why-mail        why a statement mail was not picked up
    python manage.py sample          add sample invoices and a statement
    python manage.py fresh-start     DELETES all data, then creates sample data
    python manage.py invoice-pdfs    redo invoice PDFs in Odoo

## Folders
- src/    application code
- robot/  Robot Framework suite
- data/   mail state, processed statements, session key (never commit)
- docs/   project brief and progress
- tests/  test cases: `python tests/run_tests.py` writes the evidence sheet to tests/evidence/

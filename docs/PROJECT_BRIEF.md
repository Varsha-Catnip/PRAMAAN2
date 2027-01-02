# PRAMAAN: Project Brief (single source of truth)
Customer Payment Tracking and Bank Reconciliation, a Catnip Infotech finance product. Updated 02 January 2027.

## 1. Use case
1. Read bank statement data from CSV/Excel.
2. Extract date, UTR/reference, amount and description.
3. Retrieve outstanding customer invoices from the ERP.
4. Match by customer, reference and amount.
5. Identify fully paid, partly paid and unmatched.
6. Prepare reconciliation entries for Finance review.
7. Overdue report and follow-up mails.
8. Update the ERP only after approval.

## 2. Stack
Python, FastAPI, Odoo 19 Community (Docker), PostgreSQL 16 (Docker container pramaan-db, port 5433), Robot Framework,
LangGraph, LangChain, CrewAI, AWS Bedrock.

## 3. Flow
Task Scheduler (every 5 minutes) -> run_daily.bat -> `manage.py check-mail` -> Robot -> LangGraph
(ingest, fetch invoices, validate, analyse, review pause, apply, post) -> web app -> Odoo.

## 4. Statement mail rules
Unread, received today (plus PRAMAAN_DAYS_BACK), from PRAMAAN_STATEMENT_SENDERS, subject "Bank Statement",
CSV or XLSX attached. Marked read after saving. Do not send from the mailbox's own address.

## 5. Validation (all checks per credit; the reason is the first failure)
| Check | Passes when |
|---|---|
| V1 UTR | present, valid, not used before |
| V2 Reference | one invoice number (INV/26-27/0001 or INV/2026/00001) that exists in Odoo |
| V3 Status | posted with a balance |
| V4 Customer | payer matches the invoice customer |
| V5 Amount | above 0, not above the balance |
| V6 Date | not before the invoice date |
| V7 Currency | INR |
All pass: FULLY_PAID (amount = balance) or PARTIALLY_PAID. Otherwise UNMATCHED. AI never changes the class.

## 6. Web app
**Finance Review**
- Payment review: statement dropdown, column headings, approve, reject (reason required, mailed with invoice PDF),
  Move to Needs approval (not for payments already posted), unmatched mail with preview.
- Overdue: aging = today minus due date (green 1-30, yellow 31-60, orange 61-90, red over 90); tabs Partly Paid
  (default), Unmatched, All; fully matched invoices are not listed; follow-up mails; Excel report.
- Dashboard: count tiles, invoice status, review and follow-ups, overdue aging, payments per month. No hover details.

**Support Team**: Audit log (filters, CSV) and Activity (statements, decisions, mails, actions).

All customer mails are formal and carry the invoice PDF (green invoice design built from Odoo data).

## 7. Settings (.env)
Odoo and AWS keys, ODOO_COMPANY, PRAMAAN_DB_URL, PRAMAAN_POST_MODE (dry|live), PRAMAAN_MAIL_MODE (dry|live),
PRAMAAN_MAIL_REDIRECT, GMAIL_USER, GMAIL_APP_PASSWORD, PRAMAAN_INBOX_USER, PRAMAAN_INBOX_APP_PASSWORD,
PRAMAAN_STATEMENT_SENDERS, PRAMAAN_STATEMENT_SUBJECT, PRAMAAN_DAYS_BACK, PRAMAAN_CUSTOMER_SENDERS.

## 8. Code map
manage.py (commands); src: pramaan_app (routes), pramaan_web_assets (pages), pramaan_workflow, pramaan_engine,
pramaan_ingest, pramaan_ai, pramaan_agents, pramaan_llm, pramaan_db, pramaan_audit, pramaan_inbox, pramaan_mail,
pramaan_overdue, pramaan_dashboard, pramaan_poster, odoo_client, pramaan_tools (invoice PDF, sample data, mail
check), PramaanRpa (robot keywords). robot/pramaan_rpa.robot.

## 9. Lessons
- Odoo numbers invoices by financial year (INV/26-27/0001).
- Keep .venv created inside this folder; never copy it from another project.
- Scheduled task must be allowed to run on battery.
- The PC must be on, signed in, with Docker and Odoo running.

## 10. Open points
- src/phase*_test_*.py are the earlier phase tests, kept for history; several expect old screens.
  Current evidence comes from `python tests/run_tests.py`.
- PDD, SDD and user manual still mention the old script names and need a refresh.
- Confirm the "Vendor Name" heading (these are customers).
- Production hosting, HTTPS, backups and retention.

## 11. To continue in a new chat
Attach this file, PROGRESS.md and a zip of the folder without .venv and .env.

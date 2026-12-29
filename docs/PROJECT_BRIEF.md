# PRAMAAN: Project Brief (the single source of truth)

Product: **PRAMAAN, Customer Payment Tracking and Bank Reconciliation**, a Catnip Infotech finance product (not a throw-away demo).
Owner: the developer building Use Case 2. Reviewer: the senior. Keep this file updated when decisions change.

## 1. The use case (from the senior's sheet)
Objective: automate customer payment identification, outstanding invoice tracking and bank reconciliation preparation.
1. Read bank statement data from CSV/Excel.
2. Extract transaction date, UTR/reference number, amount and payment description.
3. Retrieve outstanding customer invoices from ERP.
4. Match bank transactions with invoices using customer, reference and amount.
5. Identify fully paid, partially paid and unmatched transactions.
6. Prepare reconciliation entries for Finance review.
7. Generate overdue invoice reports and payment follow-up notifications.
8. Update/reconcile transactions in ERP only after approval.

## 2. Decisions from the senior's review (this restart replaces all earlier work)
- Delete everything built so far (Odoo and VS Code) and start from scratch.
- **Customer invoices are real-looking PDF documents in Odoo.** Each sample invoice image is turned into a PDF and attached to its invoice in Odoo.
- **The bank statement is created only from those invoices.** Both the invoice and the statement must contain every field the use case names:
  invoice: customer, invoice number, date, due date, line items, tax (GST), total, payment reference;
  statement: transaction date, UTR/reference number, amount, payment description (plus credit/debit and balance).
- **Matching must be validated properly**, never by name + amount alone. Validate by customer, reference number / UTR, amount and the other checks in section 5.
- **Only three classes:** FULLY_PAID, PARTIALLY_PAID, UNMATCHED. For every UNMATCHED row give the **reason** and a **suggested action**.
- Do not rely on plain rules alone or on AI alone. Use the whole required stack, and design for **very large client data** in future.
- Required technologies: **Odoo Community 19 (Docker) for ERP, Robot Framework for RPA, AWS Bedrock for AI, LangChain + LangGraph + CrewAI for agents.**
- **A web app for Finance** (name: PRAMAAN): Finance logs in with credentials, reviews and approves there, and sees the overdue invoice report and the follow-up notifications there.
  Each follow-up notification has a **button that sends the follow-up email** for real. For now, create sample customer Gmail accounts and send to them.
- **Only after Finance approves** are the reconciliation entries updated in the ERP.
- **Odoo is only the ERP backend and integration point.** Everything is shown in the web app, in a premium, attractive, unique style with effects, using exactly the theme colours in section 7.
- A **separate dashboard** page showcasing the use case: how many invoices, statements, matches, follow-ups and so on.
- Everything is built in VS Code and connects to Odoo as backend.

## 3. Architecture
```
Robot Framework (RPA)           picks the bank statement from data/inbox, starts the run, checks Odoo, saves evidence
        |
LangGraph workflow              steps in order, retries, PAUSES for Finance approval, resumes
   ingest (raw bank file -> date, UTR, amount, description) -> fetch invoices (Odoo) -> validate -> classify (3 classes) -> analyse unmatched (CrewAI)
   -> review queue (database)  == Finance approves in the web app ==>  post to ERP -> overdue report -> follow-up drafts (CrewAI)
        |
LangChain + AWS Bedrock         understanding messy narrations, structured outputs, tools for the agents
CrewAI agents                   Exception Analyst, Action Advisor, Follow-up Writer
        |
FastAPI web app + database      login, Finance Review, Overdue and Follow-ups (send mail), Dashboard
Odoo 19 Community               customers, invoices (+ PDF attached), payments, reconciliation
```
Scale rules: process in batches, keep an index on invoice number and UTR, store every result in the database, every run must be repeatable without double posting (UTR register), SQLite now and PostgreSQL later through SQLAlchemy.

## 4. Data
- 25 fictional sample invoice images (the developer chose this instead of the senior's real photos; script-made, repeatable) -> a master sheet (one row per invoice) -> PDFs -> Odoo invoices with the PDF attached.
- Bank statement generated only from that master sheet: full payments, part payments and several deliberate unmatched cases (wrong or missing reference, wrong customer, amount more than balance, repeated UTR, paid before invoice date, unknown invoice number).
- An answer key (expected class and reason for every row) is created together with the statement. It becomes the test cases.

## 5. Validation (each credit goes through every check, the result is stored per check)
| # | Check | Passes when |
|---|-------|-------------|
| V1 | UTR | present, valid format, never used before (register of processed UTRs) |
| V2 | Reference | an invoice number is found in the description and that invoice exists in the ERP |
| V3 | Invoice status | invoice is posted and still has a balance |
| V4 | Customer | the payer named in the description matches the invoice's customer |
| V5 | Amount | greater than 0 and not more than the invoice balance |
| V6 | Date | payment date is not before the invoice date |
| V7 | Currency | INR |

Rules fixed in Phase 1 and 3: the reason code is the FIRST failing check in the order V1 to V7 (failed_checks lists all failures); when no single invoice is identified V3 to V6 are not evaluated; part payments reduce the invoice balance for later rows of the same run; debit rows are filtered out as SKIPPED_DEBIT (not a fourth class); a UTR is registered when first processed, so a repeat is UTR_DUPLICATE; V7 failure gives CURRENCY_NOT_INR. The AI may only supply an invoice number when the plain reading finds none, and V2 to V6 still check it.

Class: all checks pass and amount = balance -> **FULLY_PAID**; all pass and amount < balance -> **PARTIALLY_PAID**; anything else -> **UNMATCHED**.
Reason codes and actions for UNMATCHED: UTR_DUPLICATE (hold, already processed), UTR_INVALID (ask the bank), REF_MISSING (ask customer for remittance advice), REF_NOT_FOUND (check invoice number with customer), INVOICE_NOT_OPEN (invoice already paid, treat as advance or refund), CUSTOMER_MISMATCH (confirm who paid), AMOUNT_EXCEEDS_BALANCE (accept as advance or refund the excess), DATE_INVALID (check dates), AMBIGUOUS_REFERENCE (several invoices named, ask customer to split).
CrewAI agents explain each UNMATCHED row in plain words and suggest the action, but the class and reason code come from the checks, never from the AI.

## 6. Web app
- Login with username and password (hashed), session cookie. A demo Finance user is created by a script.
- **PRAMAAN Finance Review**: transactions with the per-check result, class, reason and suggested action, Approve / Reject per row and in bulk. After approval the entry is posted to Odoo.
- **Overdue and Follow-ups**: overdue invoice report (ageing) and one notification card per late customer with a **Send follow-up mail** button (Gmail SMTP, sent to the sample customer Gmail accounts), status shown after sending.
- **Dashboard** (separate page): invoices, statements, transactions, matches by class, approvals, overdue amount, follow-ups sent.

### Workflow and database rules (Phase 4)
- Every statement row, its class, reason, the result of all seven checks, the agent explanation and the Finance decision are stored in the database (tables runs, transactions, utr_register). SQLite now; set PRAMAAN_DB_URL for PostgreSQL later.
- UTR register: a valid UTR is registered as PROPOSED when first processed, becomes CONFIRMED when Finance approves, and is RELEASED when Finance rejects (so a corrected statement can be processed again). Unmatched rows keep their UTR registered.
- The workflow pauses after validation (LangGraph interrupt, checkpoint in data/checkpoints.db). A different process (the web app) resumes it with approve / reject decisions, possibly several times, until a final decision. Only APPROVED rows are posted, once each, through an injected poster (dry run until Phase 5).
- AI roles: Bedrock reads narrations only when the plain rules find no invoice number and proposes column mappings for unknown bank headings; CrewAI agents only explain UNMATCHED rows. Neither can change a class or reason code. Bank narrations are treated as untrusted text. If AI fails, plain-rules text is used and the run continues.
- Models are set only in .env (BEDROCK_MODEL_ID, optional BEDROCK_AGENT_MODEL_ID, AWS_REGION).

### Phase 5 decisions (web app and posting)
- Posting method (confirmed by the developer): each approved payment is registered in Odoo as a customer payment (account.payment, inbound, bank journal, statement date and amount, UTR in the memo) and reconciled with its invoice; a part payment leaves the invoice partly paid. No hand-made journal entries.
- PRAMAAN_POST_MODE=dry (default) only checks against Odoo; live writes. The page header always shows the mode. Approved rows that fail to post keep the error text and can be posted again; a payment is found by its UTR before creating a new one, so nothing is created twice.
- Web app: FastAPI, bcrypt passwords, signed session cookie, CSRF token on every POST, lockout after 5 wrong passwords, no inline JavaScript (CSP), all text escaped, decisions stored with the user's name. An approval resumes the paused LangGraph run.
- Review page, design 3 (after the developer's second review; this replaces the earlier sidebar design): slim row per payment (customer, invoice link, amount, class) with a drop-down button that opens the matched details; the details compare UTR / reference, customer name and amount, bank statement against invoice (invoice side: its payment reference, plus whether Odoo already holds this UTR on a payment), with short plain pills for invoice open and payment date. Earlier rule kept: no check codes; each payment shows, field by field, what the bank statement says, what the invoice in Odoo says and whether they match (invoice number, customer name, invoice status, UTR, amount, payment date, payment description). The invoice number opens the invoice PDF inside the page. The page shows no posting-mode label, no file name and no upload option: statements arrive through data/inbox (Robot, Phase 8) or `python src/phase4_run_workflow.py start <file>`. The posting mode is printed in the terminal when the app starts.
- Odoo payments carry the invoice PDF as an attachment (and a chatter note). Payments created earlier are fixed with src/phase5_attach_pdfs.py.
- Design 6 (developer's decision, replaces designs 3, 4 and 5 and the effects asked for in sections 2 and 7): keep the look of the developer's screenshot (rounded navigation bar, pill tabs, one rounded card per payment with a Details drop-down, Barlow Semi Condensed headings, uppercase buttons). Remove floating objects, cursor circle, moving ticker, attention rail, giant amount and all scroll or entrance animation. Same eight theme colours. Later pages (overdue, dashboard) follow the same style.
- Files: src/pramaan_app.py (routes), src/pramaan_web_assets.py (theme CSS, JS, pages), src/pramaan_poster.py, run with src/phase5_run_app.py, users with src/phase5_create_user.py.


### Phase 6 decisions (overdue and follow-ups)
- Overdue = posted customer invoice with a balance (amount_residual > 0) and a due date before today, read live from Odoo (read only). Ageing buckets: not yet due, 1-30, 31-60, 61-90, over 90 days. One follow-up card per late customer, oldest first.
- The email is always built on the server from Odoo's data; the browser only says which customer. Tone follows the oldest invoice: friendly up to 30 days, firm to 60, urgent beyond. Sent as plain text plus an HTML table.
- Mail settings in .env: PRAMAAN_MAIL_MODE=dry (default, nothing is sent) or live; GMAIL_USER; GMAIL_APP_PASSWORD (a Google app password, 2-step verification must be on); optional PRAMAAN_MAIL_REDIRECT (send every mail to one test address, the intended customer is written in the mail).
- The address mailed is the email on the customer in Odoo (replace the placeholders with the sample Gmail addresses there). A missing or placeholder (example.com) address is refused ONLY when a mail would really go to the customer (live mode and no PRAMAAN_MAIL_REDIRECT); in dry mode, or with a test redirect, every card can send.
- Every send is stored in the followups table (who, when, to whom, subject, body, SENT / DRY / FAILED). A second send to the same customer within two minutes is refused. The password never appears in a message or in the database.
- Files: src/pramaan_overdue.py, src/pramaan_mail.py, route /overdue and /api/followup/send in src/pramaan_app.py, test src/phase6_test_overdue.py. The follow-up wording is by fixed templates for now; the CrewAI Follow-up Writer is the next step.


### Phase 7 decisions (dashboard) and the Excel report
- Dashboard page /dashboard, same style as the other pages, no scripts or animation (charts are plain SVG and CSS). Numbers come from the PRAMAAN database (statements, transactions, approvals, follow-ups) plus one read-only list of customer invoices from Odoo. If Odoo cannot be read, the page still opens and says so.
- Cards: still to collect, invoices, bank statements, overdue amount, bank credits, fully paid matches, approved payments, follow-ups sent. Charts: bank credits by class, review and posting, invoice collection, overdue ageing, credits per month, follow-ups.
- Excel report: button on the Overdue page, /overdue/report.xlsx, sheets Summary, Ageing, Customers, Invoices; sign-in required.
- Files: src/pramaan_dashboard.py, routes /dashboard and /overdue/report.xlsx in src/pramaan_app.py, tests src/phase7_test_dashboard.py and src/phase6_test_overdue.py.


### Phase 8 decisions (Robot Framework)
- Robot suite robot/pramaan_rpa.robot with keywords in robot/PramaanRpa.py. Run from the project folder: python -m robot --outputdir robot\results robot\pramaan_rpa.robot (add --exclude browser to skip Chrome, --variable HEADLESS:False to watch it, --variable USE_AI:False --variable USE_AGENTS:False for a quick run without Bedrock).
- The robot never approves or rejects. It stops each run at WAITING_APPROVAL; Finance approves in the web app.
- Per statement: fingerprint (sha256), duplicate check against data/archive/index.json, Odoo snapshot before and after (customer payments must be equal), run, check every matched invoice in Odoo (exists, posted, balance as the run saw it), evidence JSON, then the file moves to data/archive. A duplicate file goes to data/archive/duplicates with no run. A failed check leaves the file in the inbox and fails the suite.
- Browser test (tag browser): starts the web app on a free port, signs in as its own user rpa-robot with a random per-run password kept only in memory (typed by the library, so it is never in the Robot log), checks the waiting count on the review page equals the database, checks the Overdue and Dashboard pages, screenshots each.
- Evidence goes to robot/evidence/<timestamp>/: statement_<run>.json, screenshots 01..04, web_app.log, EVIDENCE.md. Robot's own log.html and report.html go to robot/results.


### Phase 10 decisions (two logins and the audit log)
- The login page has two options. Finance Review (role finance) reviews, approves, posts to Odoo and sends follow-up emails. Product Development (role admin) opens the Audit Log and sees Payment review, Overdue and Dashboard read-only. A user can sign in only through the option that matches their role; a wrong option fails like a wrong password and is logged.
- Users are created with: python src/phase5_create_user.py <name> --role finance   or   --role admin. The robot's own user is a finance user and does not use the team option (Finance Review is the default).
- The audit_log table records: time, user, team, category (Login, Approval, Posting, Follow-up, Report, Run, User, Security), action, detail, IP and result (OK or FAILED). It is append-only: the app has no edit or delete, and on SQLite the database refuses UPDATE and DELETE. Passwords are never written.
- Audit page /audit (Product Development only): search, category, result and date filters, 30 rows to a page, event and failed counts, CSV download (formula-safe). Every CSV download is itself logged.
- Wrong-team attempts to approve, post, email or open the audit log are refused (403) and logged as FAILED.

## 7. Theme (exact colours taken from the senior's SANMAR dashboard image)
| Use | Colour |
|-----|--------|
| Page background | `#1C1C1C` |
| Cards and panels | `#202020` |
| Primary green (header bars, buttons, outlines) | `#5FD34A` |
| Bright lime accent (logo, glow) | `#A4FF1A` |
| Main text | `#F1F1EE` |
| Muted text | `#9B9B96` |
| Card border | `#31522C` |
| Divider lines | `#2E4F29` |
| Text on green | `#1C1C1C` |
Font looks like **Barlow** / Barlow Semi Condensed (Google Fonts), bold uppercase titles, big heavy numbers.
Layout: dark page, rounded cards inside a rounded column panel with a green header bar, thin green outlines, a header with logo, title, date and a Logout button.
Effects to add (keeping to this palette only): animated counters, soft green glow on hover, staggered fade-in, animated gradient border on cards, subtle particle or grid background, smooth page transitions, animated progress bars, charts in the same greens.

## 8. Phases (tick them in PROGRESS.md)
0 Clean start. 1 Data (images to master sheet, PDFs, bank statement + answer key). 2 Load Odoo (customers, invoices, attach PDFs). 3 Validation engine + tests.
4 LangGraph workflow + CrewAI/LangChain/Bedrock agents. 5 Web app login + Finance Review + post to ERP after approval. 6 Overdue + follow-ups with Send mail.
7 Dashboard. 8 Robot Framework robot. 9 Documents (PDD, TDD, wireframes, test cases) and demo.

## 9. Environment and lessons already learned (do not rediscover)
- Windows, PowerShell, VS Code, Python 3.12, Docker Desktop. Docker and Odoo must be running before any script. PowerShell: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned` then `.venv\Scripts\Activate.ps1`.
- Odoo 19 Community at http://localhost:8069, database `Pramaan2` (capital P). API: `POST {ODOO_URL}/json/2/<model>/<method>` with headers `Authorization: bearer <API key>` and `X-Odoo-Database: <db>`; body = the method's keyword arguments (domain, fields, limit, vals_list for create, ids for record methods, context). Many2one values come back as [id, name].
- If several companies exist, pass `context: {allowed_company_ids: [id]}` and filter taxes and journals by company.
- Odoo Community has only Invoicing: no bank reconciliation screen. Payments are registered with the `account.payment.register` wizard (context active_model=account.move, active_ids) or as a draft `account.payment` then `account.move.line.reconcile`.
- `message_post` shows HTML as raw text; create a `mail.message` record to write HTML notes. Never retry write calls blindly; reads can be retried.
- AWS Bedrock region ap-southeast-2 (Sydney), model `au.anthropic.claude-haiku-4-5-20251001-v1:0` (inference profile). Use IAM access keys; the long-term Bedrock API key was rejected.
- Install libraries with the pinned `requirements.txt` (crewai[bedrock]==1.15.47 with langchain-aws==1.7.0 and boto3 1.43.x). CrewAI: `LLM(model="bedrock/<id>", region_name=...)`; set `CREWAI_TRACING_ENABLED=false` and disable telemetry so customer data is never uploaded.
- LangGraph: `interrupt()` pauses, `SqliteSaver` lets a new process resume, `RetryPolicy(retry_on=<custom error>)` retries a step.
- Robot Framework with SeleniumLibrary needs Chrome (Selenium Manager downloads the driver).
- Odoo's database manager is at /web/database/manager (master password is `admin` unless changed).

- Project folder is pramaan2\pramaan2 with Python files in `src`; settings are read from `.env` (copy `.env.example` to `.env`, never share the API key). Files are handed over as individual .py files, no zips.

## 10. How the assistant should work with this project
- Work in small phases. Each reply: what we build, exact commands, how to check it, then update PROGRESS.md.
- Every script that changes Odoo or sends email is a dry run unless `--execute` is given.
- Test before handing over. Say clearly what was tested for real and what was only simulated.
- Never delete or overwrite the developer's files without saying so first.

## 11. Open points to confirm with the senior
- "Do not use plain rules or AI alone": this brief reads it as validated checks orchestrated by LangGraph, with CrewAI/Bedrock used for understanding narrations and for explaining and advising on unmatched rows. Confirm.
- Source of the invoice images, number of invoices for the demo, and the list of sample customer Gmail accounts.
- Which Finance users and passwords to create.

## 12. If the chat ever stops or is cut off
Open a new chat, attach this file, PROGRESS.md and a zip of the project folder (without `.venv` and without `.env`), and send:
> I am building PRAMAAN (Catnip Infotech). Read the attached PROJECT_BRIEF.md and PROGRESS.md and my project zip. Continue from the first unchecked item in PROGRESS.md. Work in small steps, give me exact commands, test before handing over, and update PROGRESS.md at the end.
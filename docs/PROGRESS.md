# PRAMAAN: Progress checklist
Tick a box when it is finished AND checked. Add one line to the log at the bottom each day.

## Phase 0: Clean start
- [x] Keys saved (.env copied to a safe place) and old project folder deleted
- [x] Old Odoo database deleted, new database `pramaan` created (India, no demo data)
- [x] Invoicing app installed, company set up (Catnip Infotech, GSTIN), new API key created
- [x] New project folder from the starter, `pip install -r requirements.txt` finished, `.env` filled
- [x] Check passed: all libraries import, one call to Odoo works, one call to Bedrock works

## Phase 1: Data
- [x] Sample invoice images collected: 25 fictional invoices in data/invoice_images (made by src/phase1_make_invoices.py)
- [x] Master sheet of invoices: data/master_invoices.xlsx (Invoices, Lines, Customers); every field checked against the images with OCR (src/phase1_check_images.py)
- [x] PDF created for every invoice: 25 one-page A4 PDFs in data/invoice_pdfs (src/phase1_make_pdfs.py, built-in check passed)
- [x] Bank statement created from the master sheet + answer key: data/bank_statement.csv/.xlsx (31 rows) and data/answer_key.xlsx (src/phase1_make_statement.py, key proven by an independent run of V1 to V7)

## Phase 2: Odoo
- [x] Customers created, invoices created with the right numbers, dates and amounts (src/phase2_load_odoo.py; trial of 2 invoices checked by eye in Odoo, then all 25 loaded)
- [x] Every PDF attached to its invoice, checked in Odoo (`python src/phase2_load_odoo.py --verify` reads it back and compares with the master sheet)

## Phase 3: Validation engine
- [x] Seven checks, three classes, reason codes and suggested actions (src/pramaan_engine.py)
- [x] Tests pass against the answer key (every row correct): src/phase3_test_engine.py passed on the developer's machine

## Phase 4: Workflow and agents
- [x] LangGraph workflow with pause for Finance approval and resume (src/pramaan_workflow.py; src/phase4_test_workflow.py passed on the developer's machine; real run paused with 18 pending)
- [x] CrewAI Exception Analyst and Action Advisor, LangChain + Bedrock nodes (confirmed working by the developer, 2026-12-23)

## Phase 5: Web app
- [x] Login, Finance Review page in the PRAMAAN theme (confirmed working by the developer, 2026-12-23)
- [x] Approve / Reject, and post to Odoo only after approval (confirmed working by the developer, 2026-12-23)

## Phase 6: Overdue and follow-ups
- [x] Overdue report page, follow-up cards, Send mail button, sample Gmail accounts receive mail (real test mail received by the developer, 2026-12-22; src/phase6_test_overdue.py passed)

## Phase 7: Dashboard
- [x] Separate dashboard page with the numbers and charts (confirmed by the developer, 2026-12-23)

## Phase 8: Robot Framework
- [x] Robot picks up the statement, runs the workflow, checks Odoo, saves evidence

## Phase 10: Two logins and the Audit Log (added by the developer's senior's request)
- [ ] Login page with two options (Finance Review, Product Development), role checks on every page and action, Audit Log page (search, category, result and date filters, paging, CSV download), append-only audit table: written 2026-12-27, src/pramaan_audit.py, src/phase10_test_audit.py; waiting for the developer's run

## Phase 9: Documents and demo
- [ ] PDD (AS-IS, in the style of the colleague's RFQ PDD): written 2026-12-26 as a Claude Doc, waiting for the developer's and the senior's review
- [ ] TDD: written 2026-12-26 as a Claude Doc (15 sections, 3 figures), waiting for the developer's review
- [ ] Wireframes
- [ ] User manual
- [ ] Test cases (from the answer key and the phase test files)
- [ ] Final demo (script and run order)

## Phase 11: Senior's review changes
- [x] Support Team role (audit log and activity only), new headings, aging colours, dashboard redesign
- [x] PostgreSQL instead of SQLite; statement by email; robot every 5 minutes (a real statement mail was processed)
- [x] Financial-year invoice numbers (INV/26-27/0001) recognised
- [x] Statement dropdown, formal mails with invoice PDF, green invoice design
- [ ] Check with real mail: rejection mail and Move to Needs approval
- [x] Folder cleanup: one manage.py, unused scripts removed
- [x] Current test cases: tests/run_tests.py, 29 cases, writes an evidence sheet
- [ ] Refresh PDD, SDD and user manual

## Log
| Date | What was done |
|------|---------------|
| 2026-12-16 | Phase 1 steps 1 and 2: 25 invoice images and master sheet created; OCR check passed for all 25; sheet arithmetic (lines, GST, totals) verified |
| 2026-12-16 | Phase 1 step 3: 25 invoice PDFs created and checked (1 page, A4, names match master sheet) |
| 2026-12-16 | Phase 1 step 4: bank statement (28 credits, 3 debits) and answer key created; Phase 1 complete |
| 2026-12-16 | Phase 2: Indian chart of accounts set in Odoo, 10 customers and 25 invoices loaded and posted with PDFs (reported done by developer) |
| 2026-12-16 | Phase 3 written: src/pramaan_engine.py and src/phase3_test_engine.py. Passed here against the master sheet and a simulated Odoo; waiting for the run on the developer's machine |
| 2026-12-16 | Phase 3 tests passed on the developer's machine (master sheet and Odoo) |
| 2026-12-16 | Phase 3b added after review: src/pramaan_ingest.py extracts date, UTR, amount, description from RAW bank statements (two bank layouts in data/inbox); passed here, waiting for the run on the developer's machine |
| 2026-12-16 | Bedrock check passed on the developer's machine (5 of 5 narrations read correctly, no invented invoice). Model kept: Claude Haiku 4.5 (au.anthropic.claude-haiku-4-5-20251001-v1:0) |
| 2026-12-16 | Phase 4 written: database (pramaan_db), AI helpers (pramaan_ai), CrewAI agents (pramaan_agents), LangGraph workflow with Finance pause (pramaan_workflow), runner (phase4_run_workflow). Workflow tests passed here with test doubles; waiting for the real run on the developer's machine |
| 2026-12-16 | Phase 4 workflow tests passed on the developer's machine; real run (Odoo + Bedrock) paused for approval with 18 pending. Agents check failed only because my check script set placeholder AWS keys before .env was loaded (fixed) |
| 2026-12-16 | Phase 5 written: Odoo payment poster, Finance web app (login, review, approve/reject, upload), user and verify scripts. Poster, workflow and web app tests pass here (HTTP tests, security checks, screenshots reviewed); waiting for the developer's run and the one-payment live trial in Odoo |
| 2026-12-19 | Phase 5 redesign after review: sidebar layout with animated hero, timeline and effects; plain-language field-by-field match panel (no V1 to V7 codes); invoice number opens the PDF in the page; upload page, mode label, header date and file names removed; login shows the same headings; Odoo payments now get the invoice PDF attached (src/phase5_attach_pdfs.py fixes older payments). All test suites pass here; waiting for the developer's run |
| 2026-12-19 | Phase 5 design 3 after second review: original layout (floating navigation pill, giant animated amount, floating glass cards, ticker, attention rail, slim rows); no sidebar, round progress or timeline; greeting follows the time of day; matched details are in a drop-down per payment and compare UTR / reference, customer name and amount on both sides (invoice side shows its payment reference and whether Odoo already holds the UTR). All test suites pass here; waiting for the developer's run |
| 2026-12-21 | Phase 5 design 4 after third review: all effects removed (floating cards, cursor ring, ticker, attention rail, giant amount); plain professional layout with top bar, summary strip, tabs and payments table. Web app, poster and workflow tests passed in the assistant's sandbox with test doubles, screenshots reviewed; waiting for the developer's run |
| 2026-12-22 | Phase 5 design 5 from the developer's reference images: left menu, search, summary cards, payment list rows, right panel (approval, progress, why unmatched). No effects. Same eight colours and Barlow. Tests passed in the assistant's sandbox with test doubles; screenshots reviewed at 1280 px; waiting for the developer's run |
| 2026-12-22 | Phase 5 design 6, the look in the developer's own screenshot (rounded nav bar, pill tabs, one card per payment, Barlow Semi Condensed, uppercase buttons), with ONLY the floating objects, mouse circle, moving payment line, attention rail, giant amount and scroll animations removed. Short summary (amount waiting plus three counts) replaces the hero. Tests passed in the assistant's sandbox with test doubles; screenshots checked at 1280 px and on a phone; waiting for the developer's run |
| 2026-12-22 | Phase 6 written: overdue report with ageing (src/pramaan_overdue.py), Gmail SMTP sender, dry by default (src/pramaan_mail.py), followups table, /overdue page with one card per late customer and a Send follow-up mail button. Test src/phase6_test_overdue.py passed here with Odoo and Gmail replaced by test doubles (nothing was sent); waiting for the developer's run, the sample Gmail addresses on the customers in Odoo, and one real send |
| 2026-12-22 | Phase 6 fix: developer saw SMTPServerDisconnected on the first real send. Mail now tries port 587 then 465 if the connection is cut (never retries after a send), gives a plain explanation, and src/phase6_check_mail.py shows which Gmail port works on the developer's computer. Tests passed here (no real Gmail reachable from the sandbox); waiting for the developer's run |
| 2026-12-23 | Phase 6 confirmed by the developer: a real follow-up mail was sent through Gmail and received (the first failure was the wrong GMAIL_USER, the right account fixed it). Phase 6 ticked |
| 2026-12-23 | Phases 4 and 5 ticked on the developer's confirmation. Added: Download Excel report on the Overdue page (/overdue/report.xlsx: Summary, Ageing, Customers, Invoices; text always stored as text). Phase 7 written: /dashboard with 8 number cards, bank credits by class (donut), review and posting, invoice collection, overdue ageing, credits per month, follow-ups (src/pramaan_dashboard.py, test src/phase7_test_dashboard.py). All suites passed in the assistant's sandbox with test doubles; waiting for the developer's run, then Phase 7 gets ticked |
| 2026-12-23 | Phase 7 ticked on the developer's confirmation. Phase 8 written: robot/PramaanRpa.py (keywords) and robot/pramaan_rpa.robot. The robot lists the inbox, starts a run per statement, proves no payment reached Odoo before approval, checks the matched invoices in Odoo, opens the web app as its own user (rpa-robot), screenshots review / overdue / dashboard, archives the file and writes evidence. Test src/phase8_test_robot.py passed here (real Robot suite against a fake Odoo and fake workflow; Chrome steps cannot run in the assistant's sandbox and are checked by the dry run only); waiting for the developer's run with Chrome |
| 2026-12-26 | Phase 8 put on hold by the developer (the dry-run check of the real robot suite failed on his computer with 'No keyword with name Write Evidence Report found'; cause not yet found, output needed). Phase 9 started: PDD written as a Claude Doc in the structure of the colleague's PDD (purpose, objective, scope, at a glance, workflow figure, steps, data table, outputs, conclusion). AS-IS manual steps are the assistant's reading of the use-case sheet and need confirming |
| 2026-12-26 | TDD written as a Claude Doc from the real code: architecture, components, data model, workflow, 7 checks and reason codes, AI roles and guardrails, approval and posting, overdue and follow-up, dashboard, robot, web app, security, error handling, scalability, configuration, testing (302 automated checks in 8 suites), operations, limitations |
| 2026-12-26 | Phase 8 resumed. Cause of the dry-run failure found and reproduced: robot/PramaanRpa.py was not in the robot folder when the check ran (the test had found another copy), so Robot could not load its keywords. phase8_test_robot.py now stops with a plain message if the file is missing or a second copy exists. Waiting for the developer to rerun the test and do the first real robot run |
| 2026-12-27 | Phase 10 added. Login has two options. Product Development (role admin) opens the Audit Log and sees Payment review, Overdue and Dashboard read-only; Finance Review (role finance) approves, posts and sends emails. Every login (OK and failed, with the team chosen), logout, lockout, approval, rejection, posting, follow-up email, report download, audit export, run start and finish, user creation or password reset, and every refused attempt is written to the audit_log table, which the database refuses to update or delete. All suites passed in the assistant's sandbox with test doubles; waiting for the developer's run. TDD and PDD still to be updated with this |
| 2026-12-29 | Senior's changes: overdue and dashboard screens, Support Team, email statement fetch |
| 2026-12-31 | PostgreSQL, 5-minute schedule, subject and sender filter, sample data; robot processed a mailed statement |
| 2027-01-01 | Invoice number fix, Activity page, statement picker, rejection mails, re-open, invoice design, Activity filter fix |
| 2027-01-02 | Folder cleanup: helper scripts merged into manage.py; tested with a stand-in Odoo |

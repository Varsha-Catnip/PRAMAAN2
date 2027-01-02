*** Settings ***
Documentation     PRAMAAN RPA robot (Phase 8). Picks bank statements from data/inbox, starts the reconciliation run, checks Odoo, opens the web app,
...               and saves evidence (JSON, screenshots, EVIDENCE.md). It never approves or rejects: Finance does that in the web app.
...
...               Run from the project folder:
...                   robot --outputdir robot\results robot\pramaan_rpa.robot
...               Without Chrome (skips the browser test):   robot --outputdir robot\results --exclude browser robot\pramaan_rpa.robot
...               Watch the browser:                          robot --outputdir robot\results --variable HEADLESS:False robot\pramaan_rpa.robot
Library           SeleniumLibrary    timeout=30s
Library           ${CURDIR}${/}..${/}src${/}PramaanRpa.py
Suite Setup       Prepare Evidence Folder
Suite Teardown    Finish Robot Run

*** Variables ***
${HEADLESS}       True
${USE_AI}         True
${USE_AGENTS}     True
${EVIDENCE}       ${EMPTY}

*** Test Cases ***
Process Every Statement In The Inbox
    [Documentation]    For each new statement: start the run, prove nothing was posted to Odoo, check the matched invoices in Odoo, save evidence, archive the file.
    [Tags]    rpa
    Fetch Statements From Email
    ${files}=    List Inbox Statements
    ${count}=    Get Length    ${files}
    IF    ${count} == 0
        Log    No bank statement received today    console=True
    ELSE
        FOR    ${file}    IN    @{files}
            Process One Statement    ${file}
        END
    END

Finance Review Page Shows The Latest Run
    [Documentation]    Opens the web app in Chrome as the robot user and checks the review page, the overdue page and the dashboard, with a screenshot of each.
    [Tags]    browser
    ${run_id}=    Latest Run Id
    Skip If    ${run_id} == 0    No run exists yet.
    ${counts}=    Run Summary    ${run_id}
    ${url}=    Start Web App
    Open PRAMAAN In Chrome    ${url}/login
    Capture Page Screenshot    ${EVIDENCE}${/}01_login.png
    Log In To Pramaan As Robot
    Wait Until Page Contains    Payment review
    Go To    ${url}/review?run=${run_id}
    Wait Until Page Contains    Payment review
    ${pending}=    Get Element Attribute    css:body    data-pending
    Should Be Equal As Integers    ${pending}    ${counts}[pending]    The review page must show the same waiting count as the database
    Capture Page Screenshot    ${EVIDENCE}${/}02_review.png
    Go To    ${url}/overdue
    Title Should Be    PRAMAAN - Overdue invoices
    Capture Page Screenshot    ${EVIDENCE}${/}03_overdue.png
    Go To    ${url}/dashboard
    Title Should Be    PRAMAAN - Dashboard
    Capture Page Screenshot    ${EVIDENCE}${/}04_dashboard.png
    [Teardown]    Run Keywords    Close All Browsers    AND    Stop Web App

*** Keywords ***
Prepare Evidence Folder
    ${folder}=    New Evidence Folder
    Set Suite Variable    ${EVIDENCE}    ${folder}
    Log    Evidence folder: ${folder}    console=True

Process One Statement
    [Arguments]    ${file}
    ${sha}=    Statement Fingerprint    ${file}
    ${duplicate}=    Statement Already Processed    ${sha}
    IF    ${duplicate}
        ${moved}=    Skip Duplicate Statement    ${file}    ${sha}
        Log    Already processed before, moved to ${moved}    WARN
        RETURN
    END
    ${before}=    Odoo Snapshot
    ${run}=    Start Reconciliation Run    ${file}    ${USE_AI}    ${USE_AGENTS}
    ${after}=    Odoo Snapshot
    Should Be Equal As Integers    ${before}[payments]    ${after}[payments]    No payment may reach Odoo before Finance approves
    Should Be True    $run['status'] in ('WAITING_APPROVAL', 'DONE')    The run ended in an unexpected state: ${run}[status]
    ${check}=    Check Run Against Odoo    ${run}[run_id]
    Should Be True    ${check}[ok]    Odoo does not agree with the run: ${check}[problems]
    ${evidence}=    Create Dictionary    file=${run}[file]    sha256=${sha}    run_id=${run}[run_id]    thread_id=${run}[thread_id]    status=${run}[status]
    ...    counts=${run}[counts]    odoo_before=${before}    odoo_after=${after}    odoo_check=${check}
    Save Evidence    statement_${run}[run_id]    ${evidence}
    Archive Statement    ${file}    ${run}[run_id]    ${sha}
    Log    Run ${run}[run_id]: ${run}[status], ${run}[counts]    console=True

Open PRAMAAN In Chrome
    [Arguments]    ${url}
    ${options}=    Set Variable If    ${HEADLESS}    add_argument("--headless=new");add_argument("--window-size=1366,900")    add_argument("--window-size=1366,900")
    Open Browser    ${url}    chrome    options=${options}

Finish Robot Run
    Run Keyword And Ignore Error    Close All Browsers
    Run Keyword And Ignore Error    Stop Web App
    ${report}=    Write Evidence Report
    Log    Evidence report: ${report}    console=True

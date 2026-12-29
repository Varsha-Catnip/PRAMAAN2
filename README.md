# PRAMAAN: Customer Payment Tracking and Bank Reconciliation (Catnip Infotech)

A finance product built on Odoo 19 Community, AWS Bedrock, LangChain, LangGraph, CrewAI and Robot Framework,
with a web app where the Finance team reviews and approves.

## Set up (once)
1. Docker Desktop running, Odoo 19 Community up at http://localhost:8069 with a database called `pramaan`.
2. In this folder (PowerShell):
       python -m venv .venv
       .venv\Scripts\Activate.ps1
       python -m pip install --upgrade pip
       pip install -r requirements.txt
       copy .env.example .env
3. Open `.env` and fill in the Odoo API key and the AWS keys.
4. Check:  python -c "import fastapi, crewai, langgraph, langchain_aws; print('all libraries OK')"

## Where things are
- docs/PROJECT_BRIEF.md  : everything we decided (paste it into a new chat if you ever need to continue)
- docs/PROGRESS.md       : the checklist, tick items as we finish them
- app/     web app (Finance Review page, Dashboard, login)
- engine/  validation engine and the LangGraph workflow
- agents/  CrewAI and LangChain agents (Bedrock)
- erp/     Odoo connection
- robot/   Robot Framework robot
- data/    invoice images, invoice PDFs, bank statements
- tests/   tests

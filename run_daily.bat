@echo off
cd /d "%~dp0"
if not exist logs mkdir logs
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
echo ==== %date% %time% >> logs\daily.log
%PY% manage.py check-mail >> logs\daily.log 2>&1
if %errorlevel%==10 exit /b 0
if not %errorlevel%==0 exit /b %errorlevel%
%PY% -m robot --outputdir robot\results --exclude browser robot\pramaan_rpa.robot >> logs\daily.log 2>&1
exit /b %errorlevel%

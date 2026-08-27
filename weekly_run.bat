@echo off
REM Weekly Identify SGRT watch - run by Windows Task Scheduler.
REM Searches, keeps state so only NEW hits are reported, and emails them.
REM
REM Setup:
REM   1. Fill in .env (Google API key + SMTP settings - see .env.example).
REM   2. Test once by hand:  weekly_run.bat
REM   3. Create a scheduled task (run in an Administrator command prompt),
REM      weekly on Monday at 08:00 - use the FULL path to this file:
REM
REM      schtasks /Create /TN "IdentifySGRTWatch" /SC WEEKLY /D MON /ST 08:00 ^
REM          /TR "C:\full\path\to\LinkedIn-Search\weekly_run.bat"

cd /d "%~dp0"

REM If you use a virtualenv, uncomment:
REM call .venv\Scripts\activate.bat

echo ===== Identify SGRT weekly run: %date% %time% =====
python search_identify.py --backend google --state seen_state.json --email --out results >> weekly.log 2>&1
echo ===== done: %date% %time% =====

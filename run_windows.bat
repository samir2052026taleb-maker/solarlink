@echo off
rem Runs SolarLink from source. Needs Python 3.10+ from python.org (tick "Add to PATH").
cd /d "%~dp0"
if not exist .venv (
  python -m venv .venv
  .venv\Scripts\pip install -r requirements.txt
)
.venv\Scripts\python -m solarlink.server

@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Creo lambiente Python...
  py -3 -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r requirements.txt
)
.venv\Scripts\python -m streamlit run app.py --server.address 0.0.0.0 --server.port 8502
pause

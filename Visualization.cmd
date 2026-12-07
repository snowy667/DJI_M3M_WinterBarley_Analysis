@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The .venv environment has not been created yet. Please set up the environment first.
  echo Press any key to exit...
  pause >nul
  exit /b 1
)
".venv\Scripts\python.exe" -m streamlit run app/streamlit_app.py --server.address 127.0.0.1 --server.port 8501 --server.headless false
echo Press any key to exit...
pause >nul

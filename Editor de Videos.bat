@echo off
rem Abre o aplicativo do editor (janela). Requer ter rodado instalar.bat uma vez.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo O ambiente ainda nao foi instalado. Rode instalar.bat primeiro.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m editor.app

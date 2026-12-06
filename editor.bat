@echo off
rem Atalho: editor.bat <comando> [opcoes]   (ex.: editor.bat formatos)
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set "RAIZ=%~dp0"
if exist "%RAIZ%.venv\Scripts\python.exe" (
  "%RAIZ%.venv\Scripts\python.exe" -m editor %*
) else (
  echo Ambiente nao preparado. Rode instalar.bat primeiro.
  exit /b 1
)

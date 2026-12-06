@echo off
rem Prepara o ambiente no Windows (Python venv, dependencias, FFmpeg e modelo de transcricao).
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ferramentas\instalar.ps1" %*
pause

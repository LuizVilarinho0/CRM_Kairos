@echo off
title Kairos web - desenvolvimento
cd /d "%~dp0"
rem Desenvolvimento: API com recarga automatica (8080) + site com recarga ao salvar (http://localhost:5173)
start "API Kairos" cmd /k "cd api && .venv\Scripts\python.exe -m uvicorn kairos.principal:app --host 127.0.0.1 --port 8080 --reload"
cd web
start "" http://localhost:5173
call npm run dev

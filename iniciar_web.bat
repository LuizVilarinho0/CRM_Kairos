@echo off
title Kairos web
cd /d "%~dp0"
rem Abre o Kairos web neste computador: http://localhost:8080
rem (so este computador acessa; a equipe usa o site publicado no Render)
if not exist "api\.env" (
    echo Falta o arquivo api\.env. Copie api\.env.exemplo para api\.env e preencha.
    pause
    exit /b 1
)
if not exist "api\.venv\Scripts\python.exe" (
    echo Preparando a API pela primeira vez...
    py -3 -m venv api\.venv || python -m venv api\.venv
    api\.venv\Scripts\python.exe -m pip install -q -r api\requirements.txt
)
if not exist "web\node_modules" (
    echo Preparando o site pela primeira vez...
    pushd web & call npm ci & popd
)
echo Compilando o site...
pushd web & call npm run build --silent & popd
if errorlevel 1 ( pause & exit /b 1 )
start "" http://localhost:8080
cd api
.venv\Scripts\python.exe -m uvicorn kairos.principal:app --host 127.0.0.1 --port 8080
pause

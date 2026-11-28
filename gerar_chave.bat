@echo off
cd /d "%~dp0"
rem Gera uma MFA_CHAVE nova (32 bytes). Trocar a chave obriga todos a cadastrar o app autenticador de novo.
api\.venv\Scripts\python.exe -c "import os,base64;print(\"MFA_CHAVE=\"+base64.b64encode(os.urandom(32)).decode())"
pause

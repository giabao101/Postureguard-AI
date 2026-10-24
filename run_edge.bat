@echo off
title PostureGuard Edge Client (PC Mini)
color 0B
cd /d "%~dp0"
echo ========================================
echo   POSTUREGUARD EDGE CLIENT (PC MINI)
echo ========================================
if not exist .env (
    echo [LOI] Chua co file .env — copy .env.example thanh .env roi dien CLOUD_URL va DEVICE_TOKEN
    pause
    exit /b 1
)
:loop
python edge_client.py
echo [!] Edge client da dung. Tu khoi dong lai sau 5 giay... (Ctrl+C de thoat)
timeout /t 5 /nobreak >nul
goto loop

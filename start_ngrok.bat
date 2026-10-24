@echo off
title Ngrok Tunnel
color 0E

echo ========================================
echo   STARTING NGROK TUNNEL
echo ========================================
echo.

cd /d "C:\ngrok"

:: Kiểm tra ngrok.exe
if not exist ngrok.exe (
    echo ❌ ngrok.exe not found!
    echo 📥 Download from: https://ngrok.com/download
    pause
    exit /b
)

echo 🔗 Đang kết nối ngrok...
echo.

:: Chạy ngrok tunnel
ngrok http 8080

pause
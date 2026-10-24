@echo off
title Posture Guard Server
color 0A

echo ========================================
echo   POSTURE GUARD SERVER
echo ========================================
echo.

:: Chuyển đến thư mục hiện tại
cd /d "%~dp0"

:: Kiểm tra Python
python --version
echo.

:: Hiển thị IP
echo 📍 IP Address:
ipconfig | findstr "IPv4"
echo.

:: Chạy server
echo 🚀 Starting server...
echo 📌 Truy cập: http://localhost:8080
echo ========================================
echo.

python app_hybrid.py

pause
@echo off
:: Run as Administrator on each Windows PC to trust "Pranav Khandelwal"
set CERT_FILE=%~dp0akfd-code-signing.cer

if not exist "%CERT_FILE%" (
    echo ERROR: akfd-code-signing.cer not found next to this script!
    pause
    exit /b 1
)

echo Installing AKFD Code Signing Certificate (Pranav Khandelwal)...
certutil -addstore -f "Root" "%CERT_FILE%"
if %errorlevel% neq 0 (
    echo Failed to add to Trusted Root. Please right-click and "Run as administrator".
    pause
    exit /b 1
)

certutil -addstore -f "TrustedPublisher" "%CERT_FILE%"
if %errorlevel% neq 0 (
    echo Failed to add to Trusted Publishers. Please right-click and "Run as administrator".
    pause
    exit /b 1
)

echo.
echo Unblocking installer executable...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -Path '%~dp0' -Filter '*.exe' | Unblock-File -ErrorAction SilentlyContinue"

echo.
echo SUCCESS! This PC now trusts apps signed by Pranav Khandelwal.

set EXE_FILE=%~dp0AKFD Tally ERP Setup 1.0.0.exe
if exist "%EXE_FILE%" (
    echo Launching AKFD Tally ERP Setup...
    start "" "%EXE_FILE%"
) else (
    pause
)

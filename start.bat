@echo off
title Khizer Construct360 - Civil Billing & Contractor ERP
cd /d "%~dp0"
echo Starting Khizer Construct360...
start "" http://127.0.0.1:5050
python app.py
pause

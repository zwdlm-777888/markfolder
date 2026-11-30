@echo off
title MarkFolder
cd /d %~dp0
start "" http://127.0.0.1:8620
python server.py
pause

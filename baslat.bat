@echo off
title GanyanAI - TJK At Yarisi Tahmin Sistemi
echo GanyanAI sunucusu baslatiliyor...
start "" http://127.0.0.1:8765
python "%~dp0server.py"
pause

@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title Relaybench - Phase 0 console
echo Relaybench - Phase 0 console
python -B dispatch.py list
echo.
echo Type python -B dispatch.py --help to see available commands.
echo Close this window or type exit when you are done.
cmd.exe /d /k

@echo off
title Skeletrix Island
cd /d "%~dp0"
where py >nul 2>nul && (py -3 play.py & goto end)
where python >nul 2>nul && (python play.py & goto end)
echo Python is needed for online play: https://www.python.org/downloads/
:end
pause

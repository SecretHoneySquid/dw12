@echo off
rem Double-click to play the modded native build (work/tools/native_play.py); pass "vanilla" for the unmodded game.
cd /d "%~dp0..\.."
if "%~1"=="" (python work\tools\native_play.py --name g3_wipe --detach) else (python work\tools\native_play.py --name %1 --detach)
if errorlevel 1 pause

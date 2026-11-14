@echo off
rem Double-click to play the G11 play disc (the full mod, secret egg at 20 %%) from a fresh New Game: its own exe and its own saves folder, started with a new empty card.
cd /d "%~dp0..\.."
python work\tools\native_play.py --name g11_play --no-import --detach
if errorlevel 1 pause

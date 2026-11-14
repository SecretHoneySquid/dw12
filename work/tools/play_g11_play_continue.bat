@echo off
rem Double-click to continue your g3_wipe save in the G11 play disc: on the first run copies it into the g11_play saves folder (never over a card already there), then plays.
cd /d "%~dp0..\.."
set "SAVES=%APPDATA%\DW1-Native\saves\g11_play"
set "WIPE=%APPDATA%\DW1-Native\saves\g3_wipe\card1.mcd"
if not exist "%SAVES%\card1.mcd" (
    if exist "%WIPE%" (
        if not exist "%SAVES%" mkdir "%SAVES%"
        copy "%WIPE%" "%SAVES%\card1.mcd" >nul
        echo Copied your g3_wipe save into %SAVES%
    ) else (
        echo No g3_wipe save found at %WIPE%: starting with a new empty card.
    )
)
python work\tools\native_play.py --name g11_play --no-import --detach
if errorlevel 1 pause

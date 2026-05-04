@echo off
setlocal

title Firewall Monitor - Starter
color 0A

cd /d "%~dp0"

echo.
echo  ============================================
echo    FIREWALL MONITOR  -  Windows 11
echo  ============================================
echo.

:: Admin-Check
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo  [WARNUNG] Nicht als Administrator gestartet!
    echo  Starte automatisch mit Admin-Rechten...
    echo.
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -WorkingDirectory '%~dp0' -Verb RunAs"
    exit /b
)

echo  [OK] Administrator-Rechte vorhanden
echo.

:: Python-Check
python --version >nul 2>&1
if %errorLevel% neq 0 (
    echo  [FEHLER] Python nicht gefunden!
    echo  Bitte Python 3.10+ installieren: https://python.org
    pause
    exit /b
)

echo  [OK] Python gefunden
echo.

:: Pakete installieren falls noetig
echo  Pruefe Abhaengigkeiten...
python -m pip show customtkinter >nul 2>&1
if %errorLevel% neq 0 (
    echo  Installiere customtkinter...
    if exist "%~dp0requirements.txt" (
        python -m pip install -r "%~dp0requirements.txt" -q
    ) else (
        python -m pip install customtkinter pillow -q
    )
)

echo  [OK] Alle Pakete vorhanden
echo.
echo  Starte Firewall Monitor...
echo.

python "%~dp0firewall_monitor.py"

if %errorLevel% neq 0 (
    echo.
    echo  [FEHLER] Programm mit Fehler beendet.
    pause
)

endlocal

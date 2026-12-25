@echo off
cd /d "%~dp0"
if exist "%~dp03D CAD.exe" (
    start "3D CAD" "%~dp03D CAD.exe"
) else (
    start "3D CAD" "%~dp0.venv\Scripts\pythonw.exe" -m cad_app.main
)

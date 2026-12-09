@echo off
cd /d "%~dp0"
where uv >nul 2>nul || (echo Install uv: https://docs.astral.sh/uv/ & pause & exit /b 1)
uv sync
if not exist .env copy .env.example .env >nul
echo.
echo Done. Paste the Discord webhook URL into the .env file
pause

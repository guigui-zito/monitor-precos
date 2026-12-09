@echo off
cd /d "%~dp0"
where uv >nul 2>nul || (echo Instale o uv: https://docs.astral.sh/uv/ & pause & exit /b 1)
uv sync
if not exist .env copy .env.example .env >nul
echo.
echo Pronto. Cole a URL do webhook do Discord no arquivo .env
pause

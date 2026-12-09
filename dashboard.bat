@echo off
cd /d "%~dp0"
uv run streamlit run src\price_monitor\dashboard.py

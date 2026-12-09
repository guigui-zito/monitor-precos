@echo off
cd /d "%~dp0"
uv run streamlit run src\monitor_precos\dashboard.py

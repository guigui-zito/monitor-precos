@echo off
rem Cria uma tarefa no Agendador de Tarefas do Windows que roda a coleta todo dia as 10h.
rem Para remover: schtasks /Delete /TN "Monitor de precos" /F
cd /d "%~dp0"
schtasks /Create /TN "Monitor de precos" /TR "\"%~dp0coletar.bat\"" /SC DAILY /ST 10:00 /F
pause

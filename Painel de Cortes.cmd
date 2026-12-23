@echo off
rem Abre a janela com os botoes Ligar e Parar do programa de cortes.
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" painel.py

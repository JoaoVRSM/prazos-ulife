@echo off
chcp 65001 >nul
title Prazos Ulife 2.0 - Windows Desktop, Cloud & Android Mobile (Projeto A3)
echo ============================================================================
echo   PRAZOS ULIFE 2.0 - PLATAFORMA MULTIPLATAFORMA (WINDOWS + ANDROID + NUVEM)
echo ============================================================================
echo.
echo [1/2] Iniciando servico em nuvem/API (porta 8055) e banco de dados...
echo [2/2] Abrindo aplicativo Desktop para Windows e gerando CSV para o Orange...
echo.
cd /d "%~dp0"
python pc_desktop\windows_app.py
pause

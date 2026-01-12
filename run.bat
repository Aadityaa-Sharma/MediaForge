@echo off
setlocal

echo =========================================
echo MediaForge - Unified Media Tool
echo =========================================

:: 1. ENSURE PYTHON
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found.
    echo Please install Python 3.10+ from python.org
    pause
    exit /b 1
)

:: 2. RUN UNIFIED SETUP ENGINE
python setup.py
if %errorlevel% neq 0 pause

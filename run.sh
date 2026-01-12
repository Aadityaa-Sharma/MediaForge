#!/bin/bash
# MediaForge - Bootstrap Launcher (macOS/Linux)

set -e

echo "========================================="
echo "MediaForge - Unified Media Tool"
echo "========================================="

# 1. ENSURE PYTHON 3
if ! command -v python3 &> /dev/null; then
    echo "[ERROR] Python 3 not found."
    echo "Please install Python 3.10+ from python.org or 'brew install python'"
    exit 1
fi

# 2. RUN UNIFIED SETUP ENGINE
# This handles venv, dependencies, and system checks deterministically
python3 setup.py

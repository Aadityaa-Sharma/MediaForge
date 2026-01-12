"""Configuration for MediaForge FastAPI application"""  # FIX M-7: Updated from Flask
import os
import secrets
from pathlib import Path

# Base directory
BASE_DIR = Path(__file__).parent.parent

# FastAPI configuration - SECURITY: Generate random key if not provided
SECRET_KEY = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
DEBUG = os.environ.get('DEBUG', 'True').lower() == 'true'

# Server configuration
HOST = os.environ.get('HOST', '0.0.0.0')
PORT = int(os.environ.get('PORT', 5000))

# CORS configuration
CORS_ORIGINS = os.environ.get('CORS_ORIGINS', 'http://localhost:5000,http://127.0.0.1:5000,http://localhost:3000').split(',')

# File paths
UPLOAD_FOLDER = BASE_DIR / 'uploads'
DOWNLOAD_FOLDER = BASE_DIR / 'downloads'
TEMP_FOLDER = BASE_DIR / 'temp'
LOG_FOLDER = BASE_DIR / 'backend' / 'logs'

# Create directories if they don't exist
for folder in [UPLOAD_FOLDER, DOWNLOAD_FOLDER, TEMP_FOLDER, LOG_FOLDER]:
    folder.mkdir(parents=True, exist_ok=True)

# Logging configuration
LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')
LOG_FILE = LOG_FOLDER / 'mediaforge.log'
LOG_MAX_BYTES = 10 * 1024 * 1024  # 10MB
LOG_BACKUP_COUNT = 5

# Task configuration
MAX_CONCURRENT_TASKS = 5
TASK_TIMEOUT = 3600  # 1 hour

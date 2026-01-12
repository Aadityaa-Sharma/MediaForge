#!/usr/bin/env python3
"""
MediaForge - Unified Setup Engine
Strict, deterministic, OS-independent verification and startup.
"""

import os
import sys
import subprocess
import shutil
from pathlib import Path

# -------------------------------------------------
# UTILITIES
# -------------------------------------------------

def fail(msg):
    print(f"\033[0;31m[ERROR]\033[0m {msg}")
    sys.exit(1)

def ok(msg):
    print(f"\033[0;32m[OK]\033[0m {msg}")

def warn(msg):
    print(f"\033[1;33m[WARN]\033[0m {msg}")

def run(cmd, *, shell=False):
    """Run a command and fail on error"""
    try:
        subprocess.run(cmd, shell=shell, check=True)
    except subprocess.CalledProcessError:
        fail(f"Command failed: {' '.join(cmd) if isinstance(cmd, list) else cmd}")

def command_exists(cmd):
    """Check if a system command exists in PATH"""
    return shutil.which(cmd) is not None

# -------------------------------------------------
# 1. ENVIRONMENT VALIDATION
# -------------------------------------------------

print("\n--- Phase 1: Environment Validation ---")

if sys.version_info < (3, 10):
    fail("Python 3.10+ required. Please update your Python installation.")

ok(f"Python found: {sys.version.split()[0]}")

# -------------------------------------------------
# 2. VIRTUAL ENVIRONMENT MANAGEMENT
# -------------------------------------------------

print("\n--- Phase 2: Virtual Environment ---")
venv_dir = Path("venv")

if not venv_dir.exists():
    warn("Virtual environment not found. Creating...")
    run([sys.executable, "-m", "venv", "venv"])
    ok("Virtual environment created")
else:
    ok("Virtual environment exists")

# Resolve venv python path accurately across OS
if os.name == "nt":
    venv_python = venv_dir / "Scripts" / "python.exe"
else:
    venv_python = venv_dir / "bin" / "python"

if not venv_python.exists():
    fail("Virtual environment corruption: python binary missing in venv.")

# --- Injection: "Enter" the virtual environment in the current process ---
os.environ["VIRTUAL_ENV"] = str(venv_dir.absolute())
venv_bin = venv_dir / ("Scripts" if os.name == "nt" else "bin")
os.environ["PATH"] = str(venv_bin.absolute()) + os.pathsep + os.environ.get("PATH", "")
# -------------------------------------------------------------------------

# -------------------------------------------------
# 3. DEPENDENCY ENFORCEMENT
# -------------------------------------------------

print("\n--- Phase 3: Dependency Enforcement ---")
# Ensure pip is up to date in venv
subprocess.run([str(venv_python), "-m", "pip", "install", "--upgrade", "pip"], 
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# Core dependencies to check for 
core_deps = ["fastapi", "uvicorn", "socketio", "jinja2", "aiofiles", "spotify_scraper", "yt_dlp"]
missing = False

for d in core_deps:
    try:
        subprocess.run(
            [str(venv_python), "-c", f"import {d.replace('-', '_')}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    except subprocess.CalledProcessError:
        missing = True
        break

if missing:
    warn("Python dependencies missing or incomplete. Installing requirements.txt...")
    run([str(venv_python), "-m", "pip", "install", "-r", "requirements.txt"])
    ok("All Python dependencies installed")
else:
    ok("Python dependencies verified")

# -------------------------------------------------
# 4. SYSTEM BINARY AUDIT
# -------------------------------------------------

print("\n--- Phase 4: System Binary Audit ---")
tools_missing = False

if command_exists("ffmpeg"):
    ok("FFmpeg: Detected")
else:
    warn("FFmpeg: Missing (Required for conversion)")
    tools_missing = True

if command_exists("aria2c"):
    ok("aria2c: Detected")
else:
    warn("aria2c: Missing (Required for high-speed downloads)")
    tools_missing = True

if tools_missing:
    print("\n---------------------------------------------------------")
    print("\033[1;31mCRITICAL: System binaries missing.\033[0m")
    
    if os.name == "nt":
        print("Install using: winget install ffmpeg aria2")
        print("---------------------------------------------------------")
        # For Windows, suggesting the command is safer than auto-running
        input("\nPress Enter after installing to retry, or Ctrl+C to exit...")
        os.execv(sys.executable, ['python'] + sys.argv) # Restart script
    else:
        print("Requirements: brew install ffmpeg aria2")
        print("---------------------------------------------------------")
        
        if command_exists("brew"):
            choice = input("\nWould you like to auto-install via Homebrew? (y/n): ").lower()
            if choice == 'y':
                print("Installing FFmpeg and aria2...")
                try:
                    subprocess.run(["brew", "install", "ffmpeg", "aria2"], check=True)
                    ok("System tools installed. Restarting setup...")
                    os.execv(sys.executable, ['python3'] + sys.argv) # Restart script
                except Exception as e:
                    fail(f"Auto-install failed: {str(e)}")
        
        fail("MediaForge cannot start without the binaries above.")

# -------------------------------------------------
# 5. INFRASTRUCTURE SETUP
# -------------------------------------------------

for d in ["uploads", "downloads", "temp", "backend/logs"]:
    Path(d).mkdir(parents=True, exist_ok=True)

ok("Infrastructure ready")

# -------------------------------------------------
# 6. ENGINE STARTUP
# -------------------------------------------------

if not Path("backend/main.py").exists():
    fail("Entry point 'backend/main.py' not found. Ensure you are in the project root.")

print("\n=========================================")
print("Starting MediaForge Engine (FastAPI)...")
print("=========================================\n")
print("Studio available at: http://localhost:5000")
print("Logs: backend/logs/mediaforge.log")
print("\nPress Ctrl+C to safely stop the engine\n")

try:
    # Use venv python to launch the app
    subprocess.run([str(venv_python), "-m", "backend.main"])
except KeyboardInterrupt:
    print("\n[INFO] Engine stopped by user.")
    sys.exit(0)
except Exception as e:
    fail(f"Engine crash: {str(e)}")

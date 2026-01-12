# MediaForge: High-Performance Unified Media Architecture

MediaForge is a professional-grade media processing and acquisition suite. It provides a web-based interface for low-level system utilities including FFmpeg, yt-dlp, and aria2c. The platform is engineered for high-throughput media operations, featuring a non-blocking asynchronous architecture built with FastAPI and Socket.IO.

---

## Quick Start & Installation Guide

This section is for users who have just cloned the repository. MediaForge requires **Python 3.10 or higher**.

### 1. Environment Prerequisites

If you do not have Python installed:
- **macOS**: `brew install python` or download from [python.org](https://www.python.org/downloads/macos/)
- **Windows**: Download the installer from [python.org](https://www.python.org/downloads/windows/). 
  > [!IMPORTANT]
  > **You MUST check the box that says "Add Python to PATH"** during the installation process. If you skip this, the launcher will not be able to find Python.
- **Linux**: `sudo apt update && sudo apt install python3 python3-venv`

### 2. Automated Setup

MediaForge includes a unified **Setup Engine** (`setup.py`) that handles virtual environment creation, dependency installation, and system tool verification deterministically across all operating systems.

- **On macOS / Linux**: `chmod +x run.sh && ./run.sh`
- **On Windows**: Run `run.bat`

*Note: Both scripts are simple bootstrappers that hand off execution to the core `setup.py` logic.*

### 3. System Dependencies

MediaForge depends on **FFmpeg** and **aria2c** for high-performance operations. 
- **macOS**: `run.sh` will offering auto-installation via Homebrew.
- **Windows**: Use winget: `winget install ffmpeg aria2`
- **Manual**: Download the binaries and add them to your system PATH.

### 4. Accessing the Studio

Once launched, the Studio Interface is available at: [http://localhost:5000](http://localhost:5000)

---

## Detailed Module Specifications

### Module 1: YouTube Video Downloader
The YouTube module provides comprehensive video acquisition capabilities with a focus on high resolution and reliability.
- **Resolution Control**: Granular selection from 480p up to 4K (Best) quality.
- **High-Speed Fragments**: Each download is split into 8 concurrent fragments to maximize bandwidth utilization.
- **Bot Detection Bypass**: Integration with Brave browser cookies and advanced client spoofing to minimize interruptions.

### Module 2: Unified Music Studio
A sophisticated audio acquisition engine that handles diverse input sources through an intelligent fallback architectural pattern.
- **Spotify Integration**: Automated metadata scraping for tracks, albums, and playlists.
- **Intelligent Fallback**: Automatic fuzzy-logic search on YouTube Music if a direct source is unavailable.
- **Metadata Embedding**: Automated ID3 tag injection including high-resolution cover art and artist details.
- **Playlist Concurrency**: 3-way parallel processing for large playlists.

### Module 3: FFmpeg Processing Suite
A professional media transformation engine providing granular control over encoding parameters.
- **Advanced Video Compression**: Preset-based encoding for mobile and web platforms with automated CRF management.
- **Image-to-Video Synthesis**: Convert high-resolution image sequences into MP4 videos with custom FPS controls.
- **Batch Image Optimization**: Multi-threaded processing for simultaneous format conversion and size reduction.

### Module 4: Accelerated Warp Downloader (aria2c)
A specialized module for transferring massive files via multi-source, multi-threaded downloading.
- **Connection Multiplexing**: Up to 16 concurrent connections per server for maximum speed saturation.
- **Control File Management**: Automatic tracking of .aria2 control files for resume-capable transfers.
- **Process Isolation**: Launched in discrete process groups for immediate system-wide termination.

---

## Technical Architecture

### 1. Asynchronous Task Orchestration
The system utilizes a custom Task Manager that offloads blocking I/O operations to a managed thread pool. Real-time progress is delivered via Socket.IO with a smart-throttling mechanism that prioritizes state changes while capping high-frequency updates.

### 2. Parallel Acquisition Engine
MediaForge implements a 3-way parallel processing strategy for playlists. Items are processed using a `ThreadPoolExecutor` with 3 concurrent workers, each utilizing 8 multi-threaded connections.

### 3. Robust Security and Stability
- **Shell Hardening**: All system binary calls are sanitized using `shlex` to prevent injection.
- **Process Group Isolation**: Sub-processes launched in new sessions for reliable termination of entire process trees.
- **Memory Protection**: Automated task eviction policy to prevent memory leaks from long-running sessions.

---

## Operational Notes \& Technologies

- **Output Management**: Intelligent filename generation for directory-based outputs.
- **Engine Logs**: Web-based console with frame-by-frame diagnostics.
- **Technologies**: FastAPI, Python, Socket.IO, FFmpeg, yt-dlp, aria2c, Vanilla JS.

*Documentation updated: January 2026*

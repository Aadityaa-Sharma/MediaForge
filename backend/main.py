import os
import uvicorn
import socketio
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from pathlib import Path

# Import configuration and logging
try:
    from backend import config
    from backend.utils.logger import setup_logging, get_logger
except ImportError:
    # If running from backend directory
    import sys
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from backend import config
    from backend.utils.logger import setup_logging, get_logger

# Setup logging
logger = setup_logging(
    log_file=config.LOG_FILE,
    log_level=config.LOG_LEVEL,
    max_bytes=config.LOG_MAX_BYTES,
    backup_count=config.LOG_BACKUP_COUNT
)

# Initialize Socket.IO async server - SECURITY: Restrict CORS in production
# Initialize Socket.IO async server - SECURITY: Centralized CORS
sio = socketio.AsyncServer(
    async_mode='asgi', 
    cors_allowed_origins=config.CORS_ORIGINS,
    logger=True, 
    engineio_logger=True
)
sio_app = socketio.ASGIApp(sio)

from contextlib import asynccontextmanager

# ... existing imports ...
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("MediaForge Engine Starting...")
    yield
    # Shutdown
    if task_manager:
        await task_manager.cleanup_on_shutdown()
    logger.info("MediaForge Engine Shutting Down...")

# Initialize FastAPI app with lifespan
app = FastAPI(title="MediaForge API", version="2.0.0", lifespan=lifespan)

# Mount Socket.IO
app.mount("/socket.io", sio_app)

# CORS configuration - SECURITY: Centralized config
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files
app.mount("/static", StaticFiles(directory=str(config.BASE_DIR / 'frontend' / 'static')), name="static")

# Initialize Task Manager
from backend.utils.async_tasks import init_task_manager
task_manager = init_task_manager(sio)

# Import and include routers
from backend.routers import ffmpeg, youtube, aria2, files, music

app.include_router(ffmpeg.router, prefix="/api/ffmpeg", tags=["FFmpeg"])
app.include_router(youtube.router, prefix="/api/youtube", tags=["YouTube"])
app.include_router(aria2.router, prefix="/api/aria2", tags=["Aria2"])
app.include_router(music.router, prefix="/api/music", tags=["Music"])  # Unified music downloader
app.include_router(files.router, prefix="/api/files", tags=["Files"])


@app.get("/", response_class=HTMLResponse)
async def index():
    """Serve the main page"""
    return FileResponse(str(config.BASE_DIR / 'frontend' / 'index.html'))

@app.get("/api/health")
async def health():
    """Health check endpoint"""
    return {"status": "healthy", "service": "MediaForge"}

@app.post("/api/tasks/stop/{task_id}")
async def stop_task(task_id: str):
    """Stop a running task"""
    success = await task_manager.cancel_task(task_id)
    if success:
        return {"status": "stopped", "task_id": task_id}
    else:
        raise HTTPException(status_code=400, detail="Task not found or not running")

# Socket.IO Events
@sio.event
async def connect(sid, environ):
    logger.info(f"Client connected: {sid}")

@sio.event
async def disconnect(sid):
    logger.info(f"Client disconnected: {sid}")

if __name__ == "__main__":
    port = config.PORT
    logger.info(f"Starting MediaForge FastAPI on 0.0.0.0:{port}")
    uvicorn.run("backend.main:app", host="0.0.0.0", port=port, reload=config.DEBUG)

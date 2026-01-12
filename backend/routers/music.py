"""
Unified Music Router - Handles YouTube, YouTube Music, and Spotify downloads
"""
from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
import logging
import asyncio
import json
from backend.utils import async_tasks
from backend.services.music_downloader import download_music, MusicDownloader, InputType

router = APIRouter()
logger = logging.getLogger('mediaforge.music')


class MusicRequest(BaseModel):
    url: str
    output_path: str


class FallbackRequest(BaseModel):
    output_path: str
    playlist_data: Dict[str, Any]  # Pre-scraped tracks


# Store pending fallback data per task
pending_fallbacks: Dict[str, Dict] = {}


async def music_runner(task_id: str, request: MusicRequest):
    """Main music download handler with fallback detection"""
    loop = asyncio.get_running_loop()
    fallback_data = None
    
    def progress_callback(message: str):
        # Check for fallback signal
        nonlocal fallback_data
        
        if message == "FALLBACK_AVAILABLE":
            return  # Skip emitting this marker
        
        if message.startswith('{') and '"tracks"' in message:
            try:
                fallback_data = json.loads(message)
                pending_fallbacks[task_id] = fallback_data
                
                # Send the JSON data and set status to awaiting_confirmation in ONE go
                async def notify_fallback():
                    await async_tasks.task_manager.update_task(
                        task_id, 
                        message=message,
                        status="awaiting_confirmation"
                    )
                
                asyncio.run_coroutine_threadsafe(notify_fallback(), loop)
                return
            except Exception as e:
                logger.error(f"Fallback callback error: {e}")

        
        asyncio.run_coroutine_threadsafe(
            async_tasks.task_manager.update_task(task_id, message=message),
            loop
        )

    def process_callback(process):
        async_tasks.task_manager.register_handle(task_id, process)

    # Start the synchronous download in an async-friendly way
    await asyncio.to_thread(
        download_music,
        url=request.url,
        output_path=request.output_path,
        callback=progress_callback,
        process_callback=process_callback
    )
    
    # If no fallback was triggered, we're done
    if fallback_data is None:
        return {"status": "success", "output": request.output_path}
    else:
        return {"status": "fallback_available", "tracks": fallback_data}


async def fallback_runner(task_id: str, request: FallbackRequest):
    """Execute YouTube fallback download"""
    loop = asyncio.get_running_loop()
    
    def progress_callback(message: str):
        asyncio.run_coroutine_threadsafe(
            async_tasks.task_manager.update_task(task_id, message=message),
            loop
        )

    def process_callback(process):
        async_tasks.task_manager.register_handle(task_id, process)

    # Convert dict tracks back to Track objects for downloader
    from backend.services.music_downloader import Track
    tracks_data = {
        "playlist_name": request.playlist_data.get("playlist_name", "Downloads"),
        "tracks": [
            Track(
                title=t.get("title", "Unknown"),
                artist=t.get("artist", "Unknown"),
                duration_sec=t.get("duration", 0)
            )
            for t in request.playlist_data.get("tracks", [])
        ]
    }
    
    # Execute fallback download in async-friendly thread
    await asyncio.to_thread(
        download_music,
        url="",  # Not needed for fallback
        output_path=request.output_path,
        callback=progress_callback,
        process_callback=process_callback,
        use_fallback=True,
        fallback_tracks=tracks_data
    )
    
    return {"status": "success", "output": request.output_path}


@router.post("/download")
async def download(request: MusicRequest, background_tasks: BackgroundTasks):
    """
    Universal music download endpoint.
    Accepts YouTube, YouTube Music, or Spotify URLs.
    """
    # Quick classification for user feedback
    downloader = MusicDownloader()
    classification = downloader.classify_input(request.url)
    
    if classification['type'] == InputType.UNSUPPORTED:
        raise HTTPException(status_code=400, detail="Unsupported URL format")
    
    task_id = async_tasks.task_manager.create_task(
        f"music_download_{classification['type'].value.lower()}", 
        request.dict(), 
        output_path=request.output_path
    )
    background_tasks.add_task(
        async_tasks.task_manager.run_in_background, 
        task_id, 
        music_runner, 
        request
    )
    
    return {
        "task_id": task_id, 
        "status": "started",
        "detected_type": classification['type'].value
    }


@router.post("/fallback")
async def fallback(request: FallbackRequest, background_tasks: BackgroundTasks):
    """
    Execute YouTube fallback for failed Spotify download.
    Requires pre-scraped playlist data.
    """
    task_id = async_tasks.task_manager.create_task(
        "music_youtube_fallback",
        {"output_path": request.output_path, "track_count": len(request.playlist_data.get("tracks", []))},
        output_path=request.output_path
    )
    background_tasks.add_task(
        async_tasks.task_manager.run_in_background,
        task_id,
        fallback_runner,
        request
    )
    
    return {"task_id": task_id, "status": "started"}


@router.post("/classify")
async def classify(request: Dict[str, str]):
    """Quick URL classification without downloading"""
    url = request.get("url", "")
    downloader = MusicDownloader()
    classification = downloader.classify_input(url)
    
    return {
        "type": classification['type'].value,
        "url": url
    }

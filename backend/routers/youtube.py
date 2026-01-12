from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel
from typing import Optional
import logging
import asyncio
from backend.utils import async_tasks
from backend.services.ytdlp_wrapper import download_youtube_video

router = APIRouter()
logger = logging.getLogger('mediaforge.youtube')

class YouTubeRequest(BaseModel):
    url: str
    output_path: str
    is_audio_only: bool = False
    is_playlist: bool = False
    quality: str = "best"

async def youtube_runner(task_id: str, request: YouTubeRequest):
    loop = asyncio.get_running_loop()
    
    def progress_callback(message: str):
        asyncio.run_coroutine_threadsafe(
            async_tasks.task_manager.update_task(task_id, message=message),
            loop
        )

    def process_callback(handle):
        async_tasks.task_manager.register_handle(task_id, handle)

    def filename_callback(filepath: str):
        asyncio.run_coroutine_threadsafe(
            async_tasks.task_manager.update_task(task_id, output_path=filepath),
            loop
        )

    # Run the synchronous downloader in a separate thread managed by asyncio
    await asyncio.to_thread(
        download_youtube_video,
        url=request.url,
        output_path=request.output_path,
        is_audio_only=request.is_audio_only,
        is_playlist=request.is_playlist,
        quality=request.quality,
        callback=progress_callback,
        process_callback=process_callback,
        filename_callback=filename_callback
    )
    
    return {"status": "success", "output": request.output_path}

@router.post("/download")
async def download(request: YouTubeRequest, background_tasks: BackgroundTasks):
    task_id = async_tasks.task_manager.create_task("youtube_download", request.dict(), output_path=request.output_path)
    background_tasks.add_task(async_tasks.task_manager.run_in_background, task_id, youtube_runner, request)
    return {"task_id": task_id, "status": "started"}

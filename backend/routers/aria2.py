from fastapi import APIRouter, BackgroundTasks, HTTPException
import os
from pydantic import BaseModel, field_validator
from typing import Optional
import logging
import asyncio
from backend.utils import async_tasks
from backend.services.aria2_wrapper import download_with_aria2

router = APIRouter()
logger = logging.getLogger('mediaforge.aria2')

class Aria2Request(BaseModel):
    url: str
    output_dir: str
    filename: Optional[str] = None
    connections: int = 4
    
    @field_validator('connections')
    @classmethod
    def validate_connections(cls, v):
        if v < 1 or v > 16:
            raise ValueError('connections must be between 1 and 16')
        return v

async def aria2_runner(task_id: str, request: Aria2Request):
    loop = asyncio.get_running_loop()
    
    def progress_callback(message: str):
        asyncio.run_coroutine_threadsafe(
            async_tasks.task_manager.update_task(task_id, message=message),
            loop
        )

    def process_callback(process):
        async_tasks.task_manager.register_handle(task_id, process)

    def filename_callback(filepath: str):
        asyncio.run_coroutine_threadsafe(
            async_tasks.task_manager.update_task(task_id, output_path=filepath),
            loop
        )

    thread = download_with_aria2(
        url=request.url,
        output_dir=request.output_dir,
        filename=request.filename,
        connections=request.connections,
        callback=progress_callback,
        process_callback=process_callback,
        filename_callback=filename_callback
    )
    
    while thread.is_alive():
        await asyncio.sleep(0.5)
    
    return {"status": "success", "output": request.output_dir}

@router.post("/download")
async def download(request: Aria2Request, background_tasks: BackgroundTasks):
    # If filename is provided, track the specific file path
    output_path = os.path.join(request.output_dir, request.filename) if request.filename else request.output_dir
    task_id = async_tasks.task_manager.create_task("aria2_download", request.dict(), output_path=output_path)
    background_tasks.add_task(async_tasks.task_manager.run_in_background, task_id, aria2_runner, request)
    return {"task_id": task_id, "status": "started"}

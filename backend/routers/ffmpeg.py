from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict, Any
import os
import logging
import asyncio
from backend.utils import async_tasks
from backend.services.ffmpeg_wrapper import (
    compress_video, compress_image, images_to_video, batch_process, 
    extract_audio, get_video_metadata
)

router = APIRouter()
logger = logging.getLogger('mediaforge.ffmpeg')

class FFmpegRequest(BaseModel):
    input_path: str
    output_path: str
    operation: str = "compress_video"
    batch_mode: bool = False
    codec: str = "libx264" # Default to x264 for better compatibility
    crf: int = 23
    preset: str = "medium"
    quality: int = 80
    fps: int = 24
    
    # New fields for spec v2.0
    target_size_mb: Optional[float] = None
    resolution: Optional[str] = "original"
    audio_mode: str = "copy"
    audio_format: str = "mp3"
    audio_bitrate: str = "128k"
    audio_mono: bool = False
    video_format: str = "mp4"  # mp4, mov, mkv, webm
    image_format: str = "same" # same, webp, jpg, png
    strip_metadata: bool = False
    width: Optional[int] = None
    height: Optional[int] = None

async def ffmpeg_runner(task_id: str, request: FFmpegRequest):
    """Bridge between CLI-wrapper and async task manager"""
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

    if request.batch_mode:
        final_output = request.output_path
        if os.path.isdir(request.output_path):
            parent_name = os.path.basename(request.input_path.rstrip('/'))
            final_output = os.path.join(request.output_path, f"compressed_{parent_name}")
            logger.info(f"Batch mode: Resolved output root to: {final_output}")
            
            # Update task manager with resolved path
            asyncio.run_coroutine_threadsafe(
                async_tasks.task_manager.update_task(task_id, output_path=final_output),
                loop
            )

        options = {
            'codec': request.codec,
            'crf': request.crf,
            'preset': request.preset,
            'quality': request.quality,
            'target_size_mb': request.target_size_mb,
            'resolution': request.resolution,
            'audio_mode': request.audio_mode,
            'audio_format': request.audio_format,
            'audio_bitrate': request.audio_bitrate,
            'audio_mono': request.audio_mono,
            'image_format': request.image_format,
            'strip_metadata': request.strip_metadata,
            'width': request.width,
            'height': request.height
        }
        return_code = await asyncio.to_thread(
            batch_process,
            request.input_path, final_output,
            operation=request.operation,
            options=options,
            callback=progress_callback,
            process_callback=process_callback,
            filename_callback=filename_callback
        )
    else:
        # Intelligent Path Resolution for single files
        final_output = request.output_path
        if os.path.isdir(request.output_path):
            input_name = os.path.basename(request.input_path)
            name_no_ext = os.path.splitext(input_name)[0]
            
            if request.operation == 'compress_video':
                ext = f'.{request.video_format}'  # Use selected format
                final_output = os.path.join(request.output_path, f"compressed_{name_no_ext}{ext}")
            elif request.operation == 'compress_image':
                ext = os.path.splitext(input_name)[1] or '.jpg'
                final_output = os.path.join(request.output_path, f"opt_{name_no_ext}{ext}")
            elif request.operation == 'extract_audio':
                ext = f".{request.audio_format}"
                final_output = os.path.join(request.output_path, f"{name_no_ext}{ext}")
            elif request.operation == 'images_to_video':
                final_output = os.path.join(request.output_path, f"sequence_{name_no_ext}.mp4")
                
            logger.info(f"Output path was directory, resolved to: {final_output}")
            # Update task manager with resolved path
            asyncio.run_coroutine_threadsafe(
                async_tasks.task_manager.update_task(task_id, output_path=final_output),
                loop
            )

        if request.operation == 'compress_video':
            return_code = await asyncio.to_thread(
                compress_video,
                request.input_path, final_output,
                codec=request.codec,
                crf=request.crf,
                preset=request.preset,
                target_size_mb=request.target_size_mb,
                resolution=request.resolution,
                audio_mode=request.audio_mode,
                callback=progress_callback,
                process_callback=process_callback,
                filename_callback=filename_callback
            )
        elif request.operation == 'extract_audio':
            return_code = await asyncio.to_thread(
                extract_audio,
                request.input_path, final_output,
                format=request.audio_format,
                bitrate=request.audio_bitrate,
                mono=request.audio_mono,
                callback=progress_callback,
                process_callback=process_callback,
                filename_callback=filename_callback
            )
        elif request.operation == 'compress_image':
            return_code = await asyncio.to_thread(
                compress_image,
                request.input_path, final_output,
                quality=request.quality,
                target_format=request.image_format,
                width=request.width,
                height=request.height,
                strip_metadata=request.strip_metadata,
                callback=progress_callback,
                process_callback=process_callback,
                filename_callback=filename_callback
            )
        elif request.operation == 'images_to_video':
            return_code = await asyncio.to_thread(
                images_to_video,
                request.input_path, final_output,
                fps=request.fps,
                codec=request.codec,
                crf=request.crf,
                callback=progress_callback,
                process_callback=process_callback,
                filename_callback=filename_callback
            )
        else:
            raise ValueError(f"Unknown operation: {request.operation}")

    # Check execution result
    # For batch_process, result is a dict. For others, it's a return code.
    if isinstance(return_code, dict):
        if return_code.get('failed_count', 0) > 0 and return_code.get('processed_count', 0) == 0:
            raise Exception("Batch processing failed for all files.")
    elif return_code != 0:
        logger.error(f"FFmpeg process failed with return code {return_code}")
        raise Exception(f"FFmpeg execution failed (Code {return_code}). Check logs for details.")
    
    return {"status": "success", "output": request.output_path}

@router.post("/convert")
async def convert(request: FFmpegRequest, background_tasks: BackgroundTasks):
    task_id = async_tasks.task_manager.create_task(f"ffmpeg_{request.operation}", request.dict(), output_path=request.output_path)
    background_tasks.add_task(async_tasks.task_manager.run_in_background, task_id, ffmpeg_runner, request)
    return {"task_id": task_id, "status": "started"}

@router.post("/estimate")
async def estimate(request: Dict[str, str]):
    """Probe file and provide size estimations"""
    try:
        path = request.get('path', '').strip()
        
        # Gracefully handle missing or invalid paths
        if not path:
            return {"metadata": None, "estimates": None}
        
        if not os.path.exists(path):
            return {"metadata": None, "estimates": None, "error": "File not found"}
        
        meta = get_video_metadata(path)
        if not meta:
            return {"metadata": None, "estimates": None, "error": "Could not probe file"}
        
        return {
            "metadata": meta,
            "estimates": {
                "crf23": int(meta.get('size', 0) * 0.5),
                "crf28": int(meta.get('size', 0) * 0.3),
                "h265_gain": 0.3
            }
        }
    except Exception as e:
        logger.error(f"Estimate endpoint error: {e}")
        return {"metadata": None, "estimates": None, "error": str(e)}

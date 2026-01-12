import asyncio
import uuid
import logging
import os
import time
from datetime import datetime
from typing import Dict, Any, Callable, Optional

logger = logging.getLogger('mediaforge.tasks')

class TaskStatus:
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"

class Task:
    def __init__(self, task_id: str, task_type: str, data: Dict[str, Any], output_path: Optional[str] = None):
        self.id = task_id
        self.type = task_type
        self.data = data
        self.output_paths = [output_path] if output_path else []
        self.status = TaskStatus.PENDING
        self.progress = 0
        self.message = "Task initialized"
        self.created_at = datetime.now()
        self.updated_at = datetime.now()
        self.result = None
        self.error = None

    def to_dict(self):
        return {
            "id": self.id,
            "type": self.type,
            "status": self.status,
            "progress": self.progress,
            "message": self.message,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "result": self.result,
            "error": self.error,
            "output_paths": self.output_paths
        }

class AsyncTaskManager:
    def __init__(self, sio):
        self.tasks: Dict[str, Task] = {}
        self.handles: Dict[str, set] = {} # Track multiple processes or handles per task
        self.last_emit_times: Dict[str, float] = {} # Throttling tracking
        self.sio = sio

    def create_task(self, task_type: str, data: Dict[str, Any], output_path: Optional[str] = None) -> str:
        # FIX M-1: Prevent memory leak by capping task history
        if len(self.tasks) > 100:
            # Find and remove oldest completed or failed tasks
            task_ids = sorted(self.tasks.keys(), key=lambda x: self.tasks[x].created_at)
            removed = 0
            for tid in task_ids:
                if self.tasks[tid].status in [TaskStatus.COMPLETED, TaskStatus.FAILED]:
                    self.cleanup_completed_task(tid)
                    removed += 1
                if removed >= 10: break # Remove 10 at a time
        
        task_id = str(uuid.uuid4())
        task = Task(task_id, task_type, data, output_path)
        self.tasks[task_id] = task
        self.handles[task_id] = set()
        return task_id

    def register_handle(self, task_id: str, handle: Any):
        """Register a handle (process, thread, etc.) that can be cancelled"""
        if task_id in self.handles:
            self.handles[task_id].add(handle)
        else:
            self.handles[task_id] = {handle}

    def unregister_handle(self, task_id: str, handle: Any):
        """Remove a handle after it completes to keep tracking clean"""
        if task_id in self.handles and handle in self.handles[task_id]:
            self.handles[task_id].remove(handle)

    def register_output(self, task_id: str, output_path: str):
        """Register an output file for cleanup tracking"""
        if task_id in self.tasks:
            task = self.tasks[task_id]
            if output_path not in task.output_paths:
                task.output_paths.append(output_path)

    async def cleanup_on_shutdown(self):
        """Clean up incomplete files on server shutdown"""
        logger.info("Server shutting down, cleaning up incomplete tasks...")
        for task_id, task in list(self.tasks.items()):
            if task.status in [TaskStatus.RUNNING, TaskStatus.PENDING]:
                # Stop process first
                await self.cancel_task(task_id)
                
                # Delete files if path is known
                for path in task.output_paths:
                    if path and os.path.exists(path):
                        try:
                            if os.path.isfile(path):
                                os.remove(path)
                                logger.info(f"Cleaned up partial file: {path}")
                                # FIX L-5: Clean up aria2 control file if exists
                                aria2_control = path + ".aria2"
                                if os.path.exists(aria2_control):
                                    os.remove(aria2_control)
                            # FIX L-6: Skip directory cleanup for safety
                        except Exception as e:
                            logger.error(f"Failed to cleanup {path}: {e}")

    async def cancel_task(self, task_id: str):
        """Attempt to stop a running task and all its sub-processes"""
        if task_id not in self.tasks:
            return False
            
        task = self.tasks[task_id]
        if task.status != TaskStatus.RUNNING and task.status != "awaiting_confirmation":
            return False

        logger.info(f"Cancelling task {task_id}")
        
        handles = self.handles.get(task_id, set())
        for handle in list(handles):
            try:
                if hasattr(handle, 'terminate'):
                    # If it's a subprocess.Popen object and we used start_new_session=True
                    if hasattr(handle, 'pid') and hasattr(os, 'killpg'):
                        import signal
                        try:
                            os.killpg(os.getpgid(handle.pid), signal.SIGTERM)
                            logger.info(f"Killed process group {handle.pid} for task {task_id}")
                        except Exception as e:
                            logger.debug(f"killpg failed (already dead?): {e}")
                            handle.terminate()
                    else:
                        handle.terminate()
            except Exception as e:
                logger.error(f"Error terminating handle for task {task_id}: {e}")

        task.status = TaskStatus.FAILED
        task.message = "Task stopped by user"
        await self.update_task(task_id, message="✖ Process terminated by user", status=TaskStatus.FAILED)
        
        # Clean up handles
        self.handles[task_id] = set()
        
        return True

    async def update_task(self, task_id: str, progress: Optional[int] = None, message: Optional[str] = None, 
                          status: Optional[str] = None, output_path: Optional[str] = None):
        if task_id not in self.tasks:
            return
        
        task = self.tasks[task_id]
        if progress is not None:
            task.progress = progress
        if message is not None:
            task.message = message
        if status is not None:
            task.status = status
        if output_path is not None:
            if output_path not in task.output_paths:
                task.output_paths.append(output_path)
        
        task.updated_at = datetime.now()
        
        task.updated_at = datetime.now()
        
        # Throttling logic (UI stability)
        now = time.time()
        last_emit = self.last_emit_times.get(task_id, 0)
        
        # Determine if this update is "important" enough to bypass the 500ms throttle
        # Status changes, 100% progress, or messages that don't look like recurring progress strings
        is_progress_update = message and ("%" in message or "MB/s" in message)
        is_important = status is not None or progress == 100 or not is_progress_update
        
        if is_important or (now - last_emit) > 0.5:
            await self.sio.emit('task_update', task.to_dict())
            self.last_emit_times[task_id] = now

    def cleanup_completed_task(self, task_id: str):
        """Remove completed task from all tracking dicts to prevent memory leak"""
        if task_id in self.tasks:
            del self.tasks[task_id]
        if task_id in self.handles:
            del self.handles[task_id]
        if task_id in self.last_emit_times:
            del self.last_emit_times[task_id]

    def cleanup_orphans(self):
        """Emergency sweep for stray .aria2 files in downloads and uploads"""
        import glob
        from pathlib import Path
        
        # Check standard locations
        paths_to_sweep = ['downloads', 'uploads', 'temp']
        for base in paths_to_sweep:
            if os.path.exists(base):
                # Remove all .aria2 files
                for f in glob.glob(f"{base}/**/*.aria2", recursive=True):
                    try:
                        os.remove(f)
                        logger.info(f"Purged orphaned control file: {f}")
                    except Exception as e:
                        logger.debug(f"Failed to remove orphan {f}: {e}")
                
                # Remove empty temp directories
                if base == 'temp':
                    for d in glob.glob(f"{base}/*/", recursive=True):
                        try:
                            if not os.listdir(d):
                                os.rmdir(d)
                        except Exception:  # FIX L-7: Avoid bare except
                            pass

    def get_task(self, task_id: str) -> Optional[Task]:
        return self.tasks.get(task_id)

    async def run_in_background(self, task_id: str, coro_func: Callable, *args, **kwargs):
        task = self.get_task(task_id)
        if not task:
            return

        try:
            task.status = TaskStatus.RUNNING
            await self.update_task(task_id, message="Task started")
            
            # Execute the actual task logic
            result = await coro_func(task_id, *args, **kwargs)
            
            # If the task set itself to awaiting_confirmation, don't overwrite it
            if task.status == "awaiting_confirmation":
                task.result = result
                # We don't call update_task here because it would overwrite the JSON message 
                # that triggers the fallback dialog on the frontend.
            else:
                task.status = TaskStatus.COMPLETED
                task.progress = 100
                task.result = result
                await self.update_task(task_id, message="Task completed successfully")
            
        except Exception as e:
            logger.error(f"Task {task_id} failed: {e}")
            task.status = TaskStatus.FAILED
            task.error = str(e)
            await self.update_task(task_id, message=f"Task failed: {e}")

# Global instance will be initialized in main.py
task_manager = None

def init_task_manager(sio):
    global task_manager
    task_manager = AsyncTaskManager(sio)
    # Perform startup cleanup
    task_manager.cleanup_orphans()
    return task_manager

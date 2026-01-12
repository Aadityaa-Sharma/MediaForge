from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List
import os
from pathlib import Path

router = APIRouter()

# SECURITY: Define allowed base directories
ALLOWED_ROOTS = [
    str(Path.home()),
    str(Path.home() / 'Downloads'),
    str(Path.home() / 'Documents'),
    str(Path.home() / 'Desktop'),
    '/tmp',
    '/var/tmp'
]

def is_path_allowed(path: str) -> bool:
    """Security check: Ensure path is within allowed directories"""
    try:
        resolved = os.path.realpath(path)
        return any(resolved.startswith(root) for root in ALLOWED_ROOTS)
    except Exception:  # FIX H-4: Avoid bare except
        return False

class BrowseRequest(BaseModel):
    path: Optional[str] = None

class SelectRequest(BaseModel):
    path: str

@router.post("/browse")
async def browse_directory(request: BrowseRequest):
    try:
        current_path = request.path or str(Path.home())
        
        # SECURITY: Validate path is allowed
        if not is_path_allowed(current_path):
            raise HTTPException(status_code=403, detail="Access denied: Path outside allowed directories")
        
        # Validate path exists
        if not os.path.exists(current_path):
            current_path = str(Path.home())
        
        path_obj = Path(current_path)
        
        # Get parent directory
        parent = str(path_obj.parent) if path_obj.parent != path_obj else None
        
        # List items
        items = []
        try:
            for item in sorted(path_obj.iterdir()):
                if item.name.startswith('.'):
                    continue
                
                # Filter out aria2 control files
                if item.name.endswith('.aria2'):
                    continue
                    
                if item.is_dir():
                    items.append({
                        'name': item.name,
                        'path': str(item),
                        'type': 'directory'
                    })
                elif item.is_file():
                    items.append({
                        'name': item.name,
                        'path': str(item),
                        'type': 'file'
                    })
        except PermissionError:
            pass
        
        return {
            'current_path': str(path_obj),
            'parent': parent,
            'items': items
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/select")
async def select_directory(request: SelectRequest):
    # FIX H-2: Add security check for path traversal
    if not is_path_allowed(request.path):
        raise HTTPException(status_code=403, detail="Access denied: Path outside allowed directories")
    
    if not os.path.exists(request.path):
        raise HTTPException(status_code=400, detail="Invalid path")
    
    if not os.path.isdir(request.path):
        raise HTTPException(status_code=400, detail="Not a directory")
    
    return {
        'path': request.path,
        'valid': True
    }

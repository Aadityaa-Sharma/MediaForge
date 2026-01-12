"""Utility functions for MediaForge"""
import tempfile
import shutil
import os


class TempDirManager:
    """Manages temporary directory for MediaForge operations"""
    
    def __init__(self):
        self.temp_dir = None
    
    def create_temp_dir(self):
        """Create a temporary directory for this session"""
        self.temp_dir = tempfile.mkdtemp(prefix="mediaforge_")
        return self.temp_dir
    
    def cleanup(self):
        """Clean up the temporary directory"""
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = None
    
    def get_temp_path(self, filename):
        """Get a path within the temp directory"""
        if not self.temp_dir:
            self.create_temp_dir()
        return os.path.join(self.temp_dir, filename)


def format_file_size(size_bytes):
    """Format bytes to human-readable size"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"


def validate_url(url):
    """Basic URL validation"""
    return url.startswith(('http://', 'https://'))

"""aria2c wrapper for accelerated downloads"""
import subprocess
import os
from threading import Thread


def download_with_aria2(url, output_dir, filename=None, connections=4, callback=None, process_callback=None, filename_callback=None):
    """
    Downloads a file using aria2c with multiple connections.
    
    Args:
        url: Direct download URL
        output_dir: Directory to save the file
        filename: Custom filename (optional, will use server filename if None)
        connections: Number of parallel connections (1-16)
        callback: Function to receive progress updates
        process_callback: Function to receive the process handle
    
    Returns:
        Thread object for the running download
    """
    # Ensure output directory exists
    os.makedirs(output_dir, exist_ok=True)
    
    # Build aria2c command
    cmd = [
        'aria2c',
        url,
        '-d', output_dir,
        '-x', str(connections),  # Max connections per server
        '-s', str(connections),  # Split download into N parts
        '--summary-interval=1',  # Update progress every second
        '--console-log-level=notice',
    ]
    
    # Add custom filename if provided
    if filename:
        cmd.extend(['-o', filename])
    
    def execute():
        try:
            if callback:
                callback(f"Starting aria2c download: {url}\n")
                callback(f"Connections: {connections}\n")
            
            # Run process, capturing stdout and stderr
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                bufsize=1,
                start_new_session=True # FIX: Allow killing entire process group
            )
            
            if process_callback:
                process_callback(process)
            
            # If we already know the filename, report it immediately
            if filename_callback and filename:
                filename_callback(os.path.join(output_dir, filename))
            
            for line in process.stdout:
                if callback:
                    # Parse aria2c output for progress
                    if line.strip():
                        # Try to detect dynamic filename if not provided
                        # Example: [ NOTICE] Downloading 1 item(s) to /path/to/file
                        if 'to ' in line and output_dir in line:
                            try:
                                detected_path = line.split('to ')[1].strip()
                                if filename_callback:
                                    filename_callback(detected_path)
                            except Exception:  # FIX H-5: Avoid bare except
                                pass

                        
                        callback(line.strip())
            
            process.wait()
            
            if callback:
                if process.returncode == 0:
                    output_path = os.path.join(output_dir, filename) if filename else output_dir
                    callback(f"\n✓ Download completed successfully!\nSaved to: {output_path}")
                else:
                    callback(f"\n✗ Download failed with return code {process.returncode}")
                    
        except FileNotFoundError:
            if callback:
                callback("✗ Error: aria2c not found. Please install aria2 and add it to your PATH.")
        except Exception as e:
            if callback:
                callback(f"\n✗ Error: {str(e)}")
    
    # Run in a separate thread
    thread = Thread(target=execute, daemon=True)
    thread.start()
    return thread

"""yt-dlp wrapper for YouTube video/playlist downloads"""
import yt_dlp
import os
from threading import Thread


def download_youtube_video(url, output_path, is_audio_only=False, is_playlist=False, 
                           quality='best', callback=None, process_callback=None, filename_callback=None):
    """
    Downloads a YouTube video or playlist using yt-dlp.
    
    Args:
        url: YouTube URL (video or playlist)
        output_path: Directory to save downloads
        is_audio_only: Download audio only (MP3)
        is_playlist: Allow playlist downloads
        quality: Video quality ('best', '1080p', '720p', '480p')
        callback: Function to receive progress updates
        process_callback: Function to receive a cancellation handle
        filename_callback: Function to receive the actual filename being downloaded
    
    Returns:
        Thread object for the running download
    """
    # Ensure output directory exists
    os.makedirs(output_path, exist_ok=True)
    
    # Configure yt-dlp options
    ydl_opts = {
        'outtmpl': os.path.join(output_path, '%(title)s.%(ext)s'),
        'quiet': False, # Allow extraction logs for better hook data
        'no_warnings': False,
        # Anti-bot measures: Fetch cookies from Brave and spoof client
        'cookiesfrombrowser': ('brave', None, None, None),
        'extractor_args': {'youtube': {'player_client': ['web_safari', 'ios']}},
        # Performance: 8 multi-thread fragmented downloads as requested
        'concurrent_fragment_downloads': 8,
        # Aria2c delegation for faster multi-connection downloads
        'external_downloader': 'aria2c',
        'external_downloader_args': {
            'default': [
                '--min-split-size=1M',
                '--max-connection-per-server=8', # Boosted to 8
                '--split=8', 
                '--max-concurrent-downloads=8',
                '--continue=true',
                '--file-allocation=none',
                '--console-log-level=warn',
            ]
        },
    }

    
    # Progress hook for callback
    cancelled = False
    
    def progress_hook(d):
        nonlocal cancelled
        if cancelled:
            raise Exception("Download cancelled by user")
            
        if callback:
            if d['status'] == 'downloading':
                # Report filename to manager for cleanup tracking
                if filename_callback and d.get('filename'):
                    filename_callback(d.get('filename'))

                # Extract progress information
                downloaded = d.get('downloaded_bytes', 0)
                total = d.get('total_bytes') or d.get('total_bytes_estimate', 0)
                speed = d.get('speed', 0)
                eta = d.get('eta', 0)
                
                # Format progress message
                if total > 0:
                    percent = (downloaded / total) * 100
                    downloaded_mb = downloaded / (1024 * 1024)
                    total_mb = total / (1024 * 1024)
                    speed_mb = speed / (1024 * 1024) if speed else 0
                    
                    progress_msg = f"Progress: {percent:.1f}% ({downloaded_mb:.1f}/{total_mb:.1f} MB)"
                    if speed_mb > 0:
                        progress_msg += f" | Speed: {speed_mb:.2f} MB/s"
                    if eta:
                        mins, secs = divmod(eta, 60)
                        progress_msg += f" | ETA: {int(mins)}m {int(secs)}s"
                    
                    callback(progress_msg)
                else:
                    # Fallback for when total size is unknown
                    percent = d.get('_percent_str', 'N/A')
                    speed_str = d.get('_speed_str', 'N/A')
                    eta_str = d.get('_eta_str', 'N/A')
                    callback(f"Downloading: {percent} | Speed: {speed_str} | ETA: {eta_str}")
                    
            elif d['status'] == 'finished':
                filename = d.get('filename', 'Unknown')
                callback(f"✓ Download finished: {os.path.basename(filename)}")
            elif d['status'] == 'error':
                callback(f"✗ Download error occurred")
    
    ydl_opts['progress_hooks'] = [progress_hook]
    
    # Audio-only configuration
    if is_audio_only:
        ydl_opts['format'] = 'bestaudio/best'
        ydl_opts['postprocessors'] = [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }]
    else:
        # Video quality selection - PREFER MP4 FORMAT
        ydl_opts['merge_output_format'] = 'mp4'  # Force mp4 output
        
        if quality == 'best':
            ydl_opts['format'] = 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best'
        elif quality == '1080p':
            ydl_opts['format'] = 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best[height<=1080]'
        elif quality == '720p':
            ydl_opts['format'] = 'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best[height<=720]'
        elif quality == '480p':
            ydl_opts['format'] = 'bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=480]+bestaudio/best[height<=480]'
    
    # Run Synchronously
    from concurrent.futures import ThreadPoolExecutor
    import time
    import random

    # Update progress hooks to be cleaner
    def progress_hook(d):
        nonlocal cancelled
        if cancelled: raise Exception("Download cancelled by user")
        if callback and d['status'] == 'downloading':
            percent = d.get('_percent_str', 'N/A')
            speed = d.get('_speed_str', 'N/A')
            filename = os.path.basename(d.get('filename', 'Unknown'))
            callback(f"Downloading: {percent} | Speed: {speed} | {filename}")

    ydl_opts['progress_hooks'] = [progress_hook]

    class Terminator:
        def terminate(self):
            nonlocal cancelled
            cancelled = True

    if process_callback:
        process_callback(Terminator())

    try:
        # Extraction & Download Phase
        if is_playlist:
            if callback: callback("🔍 Extracting playlist entries...")
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                # process=False prevents it from actually starting the download
                info = ydl.extract_info(url, download=False, process=False)
                if 'entries' not in info:
                    entries = [url]
                else:
                    # Filter out none entries and get URLs
                    entries = []
                    for entry in info['entries']:
                        if entry:
                            entry_url = entry.get('url') or entry.get('webpage_url')
                            if entry_url: entries.append(entry_url)
            
            if callback: callback(f"🚀 Found {len(entries)} items. Starting 3-way parallel download...")
            
            def download_single(item_url, index):
                nonlocal cancelled
                if cancelled: return
                time.sleep(random.uniform(0.1, 0.5)) # Slight random stagger
                try:
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        ydl.download([item_url])
                    return True
                except Exception as e:
                    if callback and not cancelled: 
                        callback(f"⚠️ Item {index} failed: {str(e)}")
                    return False

            with ThreadPoolExecutor(max_workers=3) as executor:
                list(executor.map(lambda x: download_single(x[1], x[0]+1), enumerate(entries)))
        else:
            # Single Video
            if callback: callback("🚀 Starting YouTube download engine...")
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])

        if callback and not cancelled:
            callback("\n✓ All tasks completed successfully!")
        return 0
            
    except Exception as e:
        if "cancelled" in str(e).lower():
            if callback: callback("\n✖ Process stopped by user.")
            return 1
        if callback: callback(f"\n✗ Error: {str(e)}")
        return 1


def get_video_info(url, callback=None):
    """Get information about a YouTube video without downloading"""
    try:
        ydl_opts = {
            'quiet': True,
            'cookiesfrombrowser': ('brave', None, None, None),
            'extractor_args': {'youtube': {'player_client': ['web_safari', 'ios']}},
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if callback:
                title = info.get('title', 'Unknown')
                duration = info.get('duration', 0)
                uploader = info.get('uploader', 'Unknown')
                callback(f"Title: {title}\nDuration: {duration}s\nUploader: {uploader}")
            return info
    except Exception as e:
        if callback:
            callback(f"Error getting video info: {e}")
        return None

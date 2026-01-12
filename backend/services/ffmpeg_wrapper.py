import subprocess
import os
import json
import glob
import logging
import shlex
import shutil
import math
import time


def get_ffmpeg_path():
    """Get FFmpeg executable path (local or system)"""
    # Check for local binary first
    local_path = os.path.join(os.path.dirname(__file__), '..', '..', 'tools', 'ffmpeg')
    if os.path.exists(local_path):
        return local_path
    # Fallback to system PATH
    return 'ffmpeg'


import logging
logger = logging.getLogger('mediaforge.ffmpeg')

def run_ffmpeg(cmd, callback=None, process_callback=None):
    """
    Runs an arbitrary FFmpeg command. Returns the process return code.
    """
    process = None
    try:
        cmd_str = shlex.join(cmd)
        logger.info(f"Starting FFmpeg: {cmd_str}")
        if callback:
            callback(f"Executing: {cmd_str}\n")
        
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            bufsize=0,
            start_new_session=True # FIX: Allow killing entire process group
        )
        
        if process_callback:
            process_callback(process)
        
        # Real-time binary reader for \r and \n
        buffer = bytearray()
        while True:
            char = process.stdout.read(1)
            if not char:
                if process.poll() is not None:
                    break
                continue
            
            if char in (b'\n', b'\r'):
                if buffer:
                    try:
                        msg = buffer.decode('utf-8', errors='replace').strip()
                        if msg and callback:
                            callback(msg)
                    except Exception as decode_err:
                        logger.debug(f"Decode error: {decode_err}")
                    buffer.clear()
            else:
                buffer.extend(char)
                # Safety limit
                if len(buffer) > 2048:
                    buffer.clear()
        
        if buffer:
            try:
                msg = buffer.decode('utf-8', errors='replace').strip()
                if msg and callback: callback(msg)
            except Exception as e:
                logger.debug(f"Process output decode error: {e}")
        
        process.wait()
        return process.returncode
                
    except Exception as e:
        logger.error(f"FFmpeg Execution Error: {e}")
        if callback:
            callback(f"✗ Internal Error: {str(e)}")
        if process and process.poll() is None:
            process.kill()
        return 1

def preserve_metadata(src, dst):
    """
    Copy filesystem timestamps (mtime/atime) from src to dst.
    This is critical for mobile galleries to maintain chronological order.
    """
    try:
        shutil.copystat(src, dst)
        logger.debug(f"Preserved metadata/timestamps from {src} to {dst}")
    except Exception as e:
        logger.warning(f"Could not preserve timestamps: {e}")


def calculate_target_bitrate(duration_secs, target_size_mb, audio_kbps=128):
    """
    Apply formula: (Target Size * 8) / Duration
    Subtracts audio bitrate to get pure video bitrate.
    """
    if not duration_secs or duration_secs <= 0: return 0
    # (Size in bits) / seconds
    total_bitrate_kbps = (target_size_mb * 1024 * 8) / duration_secs
    video_bitrate_kbps = max(100, total_bitrate_kbps - audio_kbps)
    return int(video_bitrate_kbps)

def get_video_metadata(input_path):
    """Get metadata like duration and resolution using FFprobe"""
    ffprobe_cmd = get_ffmpeg_path().replace('ffmpeg', 'ffprobe')
    cmd = [
        ffprobe_cmd, '-v', 'quiet', '-show_streams', '-show_format',
        '-print_format', 'json', input_path
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        data = json.loads(result.stdout)
        
        format_info = data.get('format', {})
        duration = float(format_info.get('duration', 0))
        size = int(format_info.get('size', 0))
        
        video_stream = next((s for s in data.get('streams', []) if s.get('codec_type') == 'video'), {})
        width = int(video_stream.get('width', 0))
        height = int(video_stream.get('height', 0))
        
        return {
            "duration": duration,
            "size": size,
            "width": width,
            "height": height,
            "bitrate": int(format_info.get('bitrate', 0)) // 1000 if format_info.get('bitrate') else 0
        }
    except Exception as e:
        logger.error(f"Metadata probe failed: {e}")
        return None

def compress_video(input_path, output_path, codec='libx264', crf=23, preset='medium', 
                   target_size_mb=None, resolution=None, audio_mode='copy', 
                   callback=None, process_callback=None, filename_callback=None):
    """Compress a single video file with advanced options"""
    if filename_callback:
        filename_callback(output_path)
    os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
    
    ffmpeg_cmd = get_ffmpeg_path()
    cmd = [ffmpeg_cmd, '-y', '-hide_banner', '-i', input_path]
    
    # Video settings
    cmd.extend(['-c:v', codec])
    
    # Mode 1: Targeted Size
    if target_size_mb:
        meta = get_video_metadata(input_path)
        if meta and meta['duration'] > 0:
            bitrate = calculate_target_bitrate(meta['duration'], target_size_mb)
            cmd.extend(['-b:v', f"{bitrate}k", '-maxrate', f"{bitrate}k", '-bufsize', f"{bitrate*2}k"])
            # Targeted size usually needs 2-pass for best result, but we'll do 1-pass for simplicity
            # unless a high-precision mode is added.
        else:
            cmd.extend(['-crf', str(crf)])
    else:
        # Mode 2: CRF
        cmd.extend(['-crf', str(crf)])
        
    cmd.extend(['-preset', preset])
    
    # Resolution Scaling
    if resolution and resolution != 'original':
        scale_map = {'1080p': '1920:1080', '720p': '1280:720', '480p': '854:480'}
        if resolution in scale_map:
            # -2 ensures even numbers (required for many codecs)
            scale_val = scale_map[resolution].replace(':', ':-2') if resolution != 'original' else ''
            if scale_val:
                # Use scale filter while maintaining aspect ratio via -2
                w, h = scale_map[resolution].split(':')
                cmd.extend(['-vf', f'scale=w={w}:h={h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2'])

    # Audio Settings
    if audio_mode == 'copy':
        cmd.extend(['-c:a', 'copy'])
    elif audio_mode.startswith('aac'):
        bitrate = audio_mode.split('_')[1] if '_' in audio_mode else '128k'
        cmd.extend(['-c:a', 'aac', '-b:a', bitrate])

    # Compatibility
    if codec == 'libx265':
        cmd.extend(['-tag:v', 'hvc1'])
    
    # Web optimization
    cmd.extend(['-movflags', '+faststart+use_metadata_tags', '-pix_fmt', 'yuv420p'])
    
    cmd.append(output_path)
    cmd = [c for c in cmd if c]
    result = run_ffmpeg(cmd, callback, process_callback)
    if result == 0:
        preserve_metadata(input_path, output_path)
    return result

def extract_audio(input_path, output_path, format='mp3', bitrate='128k', mono=False, 
                  callback=None, process_callback=None, filename_callback=None):
    """Extract audio from video file"""
    if filename_callback:
        filename_callback(output_path)
    os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
    
    ffmpeg_cmd = get_ffmpeg_path()
    cmd = [ffmpeg_cmd, '-y', '-hide_banner', '-i', input_path, '-vn']
    
    if format == 'mp3':
        cmd.extend(['-c:a', 'libmp3lame', '-b:a', bitrate])
    elif format == 'aac':
        cmd.extend(['-c:a', 'aac', '-b:a', bitrate])
    elif format == 'opus':
        cmd.extend(['-c:a', 'libopus', '-b:a', bitrate])
        
    if mono:
        cmd.extend(['-ac', '1'])
        
    cmd.append(output_path)
    result = run_ffmpeg(cmd, callback, process_callback)
    if result == 0:
        preserve_metadata(input_path, output_path)
    return result

def images_to_video(input_pattern, output_path, fps=24, codec='libx265', crf=23, callback=None, process_callback=None, filename_callback=None):
    """Convert a sequence of images to a video file"""
    if filename_callback:
        filename_callback(output_path)
    os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
    ffmpeg_cmd = get_ffmpeg_path()
    
    # Handle directory input for pattern matching
    if os.path.isdir(input_pattern):
        # Look for common image types
        patterns = ['*.png', '*.jpg', '*.jpeg', '*.JPG', '*.JPEG']
        found = False
        for p in patterns:
            import glob
            if glob.glob(os.path.join(input_pattern, p)):
                input_pattern = os.path.join(input_pattern, p)
                found = True
                break
        if not found:
            input_pattern = os.path.join(input_pattern, '*.png') # Default fallback
            
    cmd = [
        ffmpeg_cmd, '-y', '-hide_banner', '-framerate', str(fps),
        '-pattern_type', 'glob', '-i', input_pattern,
        '-c:v', codec,
        '-crf', str(crf),
        '-pix_fmt', 'yuv420p',
        output_path
    ]
    return run_ffmpeg(cmd, callback, process_callback)


def compress_image(input_path, output_path, quality=80, target_format='same', width=None, height=None, strip_metadata=False,
                   callback=None, process_callback=None, filename_callback=None):
    """Compress a single image file with advanced options"""
    if filename_callback:
        filename_callback(output_path)
    os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
    
    # Extension Resolution
    if target_format and target_format != 'same':
        ext_map = {'webp': '.webp', 'jpg': '.jpg', 'jpeg': '.jpg', 'png': '.png'}
        target_ext = ext_map.get(target_format.lower())
        if target_ext and not output_path.lower().endswith(target_ext):
            output_path = os.path.splitext(output_path)[0] + target_ext

    ffmpeg_cmd = get_ffmpeg_path()
    cmd = [ffmpeg_cmd, '-y', '-hide_banner', '-i', input_path]
    
    filters = []
    if width or height:
        w = width or -1
        h = height or -1
        filters.append(f"scale={w}:{h}")
        
    if filters:
        cmd.extend(['-vf', ','.join(filters)])
        
    fmt = target_format.lower() if target_format else 'same'
    # FIX M-3: Removed unused source_ext variable
    
    # CRITICAL: For 'same format', detect actual format but UPGRADE lossless to lossy for real compression
    if fmt == 'same':
        ext = os.path.splitext(output_path)[1].lower()
        if ext == '.webp': fmt = 'webp'
        elif ext in ['.jpg', '.jpeg']: fmt = 'jpg'
        elif ext == '.png':
            # PNG is LOSSLESS - convert to JPG for actual compression
            fmt = 'jpg'
            output_path = os.path.splitext(output_path)[0] + '.jpg'
            if callback:
                callback(f"⚠ PNG is lossless, converting to JPG for compression")
        elif ext in ['.bmp', '.tiff']:
            # BMP/TIFF are also lossless - convert to JPG
            fmt = 'jpg'
            output_path = os.path.splitext(output_path)[0] + '.jpg'

    if fmt == 'webp':
        cmd.extend(['-c:v', 'libwebp', '-quality', str(quality)])
    elif fmt in ['jpg', 'jpeg']:
        # Map 1-100 to FFmpeg's inverse 1-31 scale for mjpeg
        # At 10% quality -> q:v 28 (heavy compression), at 80% -> q:v 8
        q_val = max(2, min(31, int(31 - (quality * 29 / 100))))
        cmd.extend(['-q:v', str(q_val)])
    elif fmt == 'png':
        # User explicitly chose PNG output - use compression level only
        comp_level = max(0, min(9, int((100 - quality) * 9 / 100)))
        cmd.extend(['-compression_level', str(comp_level)])
    else:
        # Fallback for others
        cmd.extend(['-q:v', str(max(2, int(31 - (quality * 29 / 100))))])
        
    if strip_metadata:
        cmd.extend(['-map_metadata', '-1'])
    else:
        # Explicitly map all metadata for preservation
        cmd.extend(['-map_metadata', '0'])
    
    # Force single image output to stop sequence warnings
    cmd.extend(['-frames:v', '1', '-update', '1'])
        
    cmd.append(output_path)
    result = run_ffmpeg(cmd, callback, process_callback)
    
    # SMART SIZE CHECK: If output is larger than input, keep original
    if result == 0 and os.path.exists(output_path) and os.path.exists(input_path):
        input_size = os.path.getsize(input_path)
        output_size = os.path.getsize(output_path)
        
        if output_size >= input_size:
            # Output is same or larger - copy original instead
            os.remove(output_path)
            shutil.copy2(input_path, output_path)  # copy2 preserves metadata
            if callback:
                callback(f"⚠ Output was larger, kept original ({format_size(input_size)})")
        else:
            if not strip_metadata:
                preserve_metadata(input_path, output_path)
    
    return result


def format_size(size_bytes):
    """Helper to format bytes to human readable format"""
    if size_bytes <= 0:
        return "0B" if size_bytes == 0 else f"-{format_size(abs(size_bytes))}"
    size_name = ("B", "KB", "MB", "GB", "TB")
    i = int(math.floor(math.log(size_bytes, 1024)))
    i = min(i, len(size_name) - 1)  # Prevent index out of bounds
    p = math.pow(1024, i)
    s = round(size_bytes / p, 2)
    return f"{s} {size_name[i]}"



def batch_process(input_dir, output_dir, operation, options=None, callback=None, process_callback=None, filename_callback=None):
    """
    Process files in a directory with multi-extension support and size comparison.
    """
    if not os.path.exists(input_dir):
        if callback: callback(f"✗ Input directory not found: {input_dir}")
        return
    
    os.makedirs(output_dir, exist_ok=True)
    options = options or {}
    
    # Define extensions based on operation
    if operation == 'compress_video':
        valid_exts = {'.mp4', '.mkv', '.mov', '.avi', '.webm', '.m4v'}
    elif operation == 'extract_audio':
        valid_exts = {'.mp4', '.mkv', '.mov', '.avi', '.webm', '.m4v', '.wav', '.flac'}
    elif operation == 'compress_image':
        valid_exts = {'.jpg', '.jpeg', '.png', '.heic', '.heif', '.webp', '.bmp', '.tiff'}
    else:
        valid_exts = set()

    # Process synchronously
    media_files = []
    for root, dirs, files in os.walk(input_dir):
        for filename in files:
            ext = os.path.splitext(filename)[1].lower()
            if ext in valid_exts:
                abs_input = os.path.join(root, filename)
                rel_path = os.path.relpath(abs_input, input_dir)
                media_files.append((abs_input, rel_path))
    
    total = len(media_files)
    if total == 0:
        if callback: callback("No valid media files found in directory tree.")
        return
    
    metrics = {
        'total_input_size': 0,
        'total_output_size': 0,
        'processed_count': 0,
        'failed_count': 0
    }
    
    for i, (input_path, rel_path) in enumerate(media_files):
        try:
            output_subpath = os.path.join(output_dir, rel_path)
            current_output_dir = os.path.dirname(output_subpath)
            os.makedirs(current_output_dir, exist_ok=True)
            
            filename = os.path.basename(input_path)
            if callback:
                callback(f"→ ({i+1}/{total}): {rel_path}")
            
            input_size = os.path.getsize(input_path)
            metrics['total_input_size'] += input_size
            
            output_path = os.path.join(current_output_dir, filename) # Default
            
            if operation == 'compress_video':
                ext = os.path.splitext(filename)[1] or '.mp4'
                output_path = os.path.join(current_output_dir, f"{os.path.splitext(filename)[0]}{ext}")
                compress_video(
                    input_path, output_path, 
                    codec=options.get('codec', 'libx264'),
                    crf=options.get('crf', 23),
                    preset=options.get('preset', 'medium'),
                    target_size_mb=options.get('target_size_mb'),
                    resolution=options.get('resolution'),
                    audio_mode=options.get('audio_mode', 'copy'),
                    callback=callback,
                    process_callback=process_callback,
                    filename_callback=filename_callback
                )
            elif operation == 'extract_audio':
                fmt = options.get('audio_format', 'mp3')
                output_path = os.path.join(current_output_dir, f"{os.path.splitext(filename)[0]}.{fmt}")
                extract_audio(
                    input_path, output_path,
                    format=fmt,
                    bitrate=options.get('audio_bitrate', '128k'),
                    mono=options.get('audio_mono', False),
                    callback=callback,
                    process_callback=process_callback,
                    filename_callback=filename_callback
                )
            elif operation == 'compress_image':
                orig_ext = os.path.splitext(filename)[1].lower()
                fmt = options.get('image_format', 'same').lower()
                ext_map = {'webp': '.webp', 'jpg': '.jpg', 'jpeg': '.jpg', 'png': '.png'}
                target_ext = ext_map.get(fmt) if fmt != 'same' else ('.jpg' if orig_ext in ['.heic', '.heif', '.bmp', '.tiff'] else orig_ext)
                output_path = os.path.join(current_output_dir, f"{os.path.splitext(filename)[0]}{target_ext}")
                pass_fmt = fmt if fmt != 'same' else ('jpg' if orig_ext in ['.heic', '.heif', '.bmp', '.tiff'] else 'same')
                compress_image(
                    input_path, output_path,
                    quality=options.get('quality', 80),
                    target_format=pass_fmt,
                    width=options.get('width'),
                    height=options.get('height'),
                    strip_metadata=options.get('strip_metadata', False),
                    callback=callback,
                    process_callback=process_callback,
                    filename_callback=filename_callback
                )
            
            if os.path.exists(output_path):
                output_size = os.path.getsize(output_path)
                metrics['total_output_size'] += output_size
                metrics['processed_count'] += 1
                saved = input_size - output_size
                percent = (saved / input_size) * 100 if input_size > 0 else 0
                if callback:
                    callback(f"✓ Saved {format_size(saved)} ({percent:.1f}%)")
            else:
                metrics['failed_count'] += 1
        except Exception as e:
            if callback: callback(f"✗ Error processing {filename}: {str(e)}")
            metrics['failed_count'] += 1
            
    saved_total = metrics['total_input_size'] - metrics['total_output_size']
    perc_total = (saved_total / metrics['total_input_size']) * 100 if metrics['total_input_size'] > 0 else 0
    summary = (
        f"\n" + "="*40 + "\n" +
        f"BATCH COMPRESSION SUMMARY\n" +
        f"-"*40 + "\n" +
        f"Files Processed: {metrics['processed_count']}\n" +
        f"Files Failed:    {metrics['failed_count']}\n" +
        f"Initial Size:    {format_size(metrics['total_input_size'])}\n" +
        f"Final Size:      {format_size(metrics['total_output_size'])}\n" +
        f"Total Saved:     {format_size(saved_total)} ({perc_total:.1f}%)\n" +
        "="*40
    )
    if callback: callback(summary)
    return metrics


def get_video_info(input_path, callback=None):
    """Get information about a video file using FFprobe"""
    ffprobe_cmd = get_ffmpeg_path().replace('ffmpeg', 'ffprobe')
    
    cmd = [
        ffprobe_cmd,
        '-v', 'quiet',
        '-print_format', 'json',
        '-show_format',
        '-show_streams',
        input_path
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if callback:
            callback(result.stdout)
        return result.stdout
    except Exception as e:
        if callback:
            callback(f"Error getting video info: {e}")
        return None

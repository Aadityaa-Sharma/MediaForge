"""
Universal Music Downloader Service
Handles YouTube, YouTube Music, and Spotify with intelligent fallback.
"""
import subprocess
import os
import re
import json
import logging
import urllib.request
import time
import random
import shlex
from threading import Thread
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass, asdict
from enum import Enum

try:
    from spotify_scraper import SpotifyClient
    HAS_SPOTIFY_SCRAPER = True
except ImportError:
    HAS_SPOTIFY_SCRAPER = False

logger = logging.getLogger('mediaforge.music')


class InputType(Enum):
    YT_SINGLE = "YT_SINGLE"
    YT_PLAYLIST = "YT_PLAYLIST"
    SPOTIFY_PLAYLIST = "SPOTIFY_PLAYLIST"
    SPOTIFY_ALBUM = "SPOTIFY_ALBUM"
    SPOTIFY_TRACK = "SPOTIFY_TRACK"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass
class Track:
    """Represents a single track with metadata"""
    title: str
    artist: str
    duration_sec: int
    album: Optional[str] = None
    
    def search_query(self) -> str:
        """Generate YouTube search query"""
        # Limit to first 2 artists for cleaner search
        artist_part = self.artist
        if ',' in artist_part:
            artist_part = ', '.join(artist_part.split(',')[:2])
        return f"{self.title} {artist_part} audio"


@dataclass
class TrackResult:
    """Download result for a single track"""
    track: str
    status: str  # downloaded | skipped | failed
    reason: Optional[str] = None
    file_path: Optional[str] = None


class MusicDownloader:
    """Universal music downloader with YouTube fallback for Spotify"""
    
    DURATION_TOLERANCE = 7  # seconds
    
    def __init__(self, callback: Callable = None, process_callback: Callable = None):
        self.callback = callback or (lambda x: None)
        self.process_callback = process_callback
        self.results: List[TrackResult] = []
    
    # =========================================================================
    # LAYER 1: Input Classification
    # =========================================================================
    
    def classify_input(self, url: str) -> Dict:
        """
        Classify input URL into type.
        Returns: {"type": InputType, "url": str}
        """
        url = url.strip()
        
        # YouTube patterns
        yt_single_patterns = [
            r'youtube\.com/watch\?v=',
            r'youtu\.be/',
            r'music\.youtube\.com/watch\?v='
        ]
        yt_playlist_patterns = [
            r'youtube\.com/playlist\?list=',
            r'music\.youtube\.com/playlist\?list='
        ]
        
        # Spotify patterns
        spotify_playlist = r'open\.spotify\.com/playlist/'
        spotify_track = r'open\.spotify\.com/track/'
        
        for pattern in yt_playlist_patterns:
            if re.search(pattern, url):
                return {"type": InputType.YT_PLAYLIST, "url": url}
        
        for pattern in yt_single_patterns:
            if re.search(pattern, url):
                return {"type": InputType.YT_SINGLE, "url": url}
        
        if re.search(spotify_playlist, url):
            return {"type": InputType.SPOTIFY_PLAYLIST, "url": url}
        
        if re.search(r'open\.spotify\.com/album/', url):
            return {"type": InputType.SPOTIFY_ALBUM, "url": url}
            
        if re.search(spotify_track, url):
            return {"type": InputType.SPOTIFY_TRACK, "url": url}
        
        return {"type": InputType.UNSUPPORTED, "url": url}
    
    # =========================================================================
    # LAYER 2: YouTube Download (Direct Path)
    # =========================================================================
    
    def download_youtube(self, url: str, output_path: str, is_playlist: bool = False) -> bool:
        """
        Download YouTube as MP3 - downloads AUDIO STREAM ONLY (no video).
        Uses 3-way parallel processing for playlists and 5-thread fragments.
        """
        os.makedirs(output_path, exist_ok=True)
        
        base_cmd = [
            'yt-dlp',
            '-f', 'bestaudio[ext=m4a]/bestaudio/best',
            '--extract-audio',
            '--audio-format', 'mp3',
            '--audio-quality', '4',
            '--embed-metadata',
            '--embed-thumbnail',
            '--cookies-from-browser', 'brave',
            '--extractor-args', 'youtube:player_client=web_safari,ios',
            '--concurrent-fragments', '8',
            '--no-mtime',
            '--downloader', 'aria2c',
            '--downloader-args', 'aria2c:--min-split-size=1M --max-connection-per-server=8 --split=8',
        ]

        if not is_playlist:
            self.callback("🚀 Starting YouTube download engine...")
            cmd = base_cmd + ['--no-playlist', '-o', os.path.join(output_path, '%(title)s.%(ext)s'), url]
            return self._run_process(cmd, "YouTube")
        
        # Playlist Parallel logic
        self.callback("🔍 Extracting YouTube playlist entries...")
        import json
        import subprocess
        
        # Get entry URLs
        extract_cmd = [
            'yt-dlp', '--quiet', '--dump-single-json', '--flat-playlist',
            '--cookies-from-browser', 'brave',
            url
        ]
        
        try:
            result = subprocess.run(extract_cmd, capture_output=True, text=True, check=True)
            data = json.loads(result.stdout)
            entries = data.get('entries', [])
            if not entries:
                self.callback("⚠️ No entries found in playlist.")
                return False
            
            self.callback(f"🚀 Found {len(entries)} items. Starting 3-way parallel download...")
            
            from concurrent.futures import ThreadPoolExecutor
            import time
            import random

            def download_single(entry):
                video_url = entry.get('url') or entry.get('webpage_url')
                if not video_url: return False
                
                time.sleep(random.uniform(0.1, 0.5))
                entry_title = entry.get('title', 'Unknown')
                output_tmpl = os.path.join(output_path, f"{data.get('title', 'Playlist')}/%(title)s.%(ext)s")
                
                cmd = base_cmd + ['--no-playlist', '-o', output_tmpl, video_url]
                return self._run_process(cmd, f"YT:{entry_title[:10]}")

            with ThreadPoolExecutor(max_workers=3) as executor:
                results = list(executor.map(download_single, entries))
            
            return all(results)
            
        except Exception as e:
            self.callback(f"❌ Playlist extraction failed: {str(e)}")
            return False


    
    # LAYER 3: Spotify Download (Removed spotdl)
    # =========================================================================
    
    def download_spotify(self, url: str, output_path: str) -> bool:
        """
        No longer using spotdl. Returns False to trigger scraping and YouTube fallback.
        """
        return False
    
    # =========================================================================
    # LAYER 4: Spotify Fallback Flow
    # =========================================================================
    
    def scrape_spotify_playlist(self, url: str) -> Optional[Dict]:
        """
        Scrape playlist metadata without downloading.
        Uses SpotifyScraper, yt-dlp, and direct HTML as fallbacks.
        Returns: {"playlist_name": str, "tracks": [Track]}
        """
        self.callback("📋 Scraping Spotify metadata...")

        # 1. Try SpotifyScraper (Reliable library)
        if HAS_SPOTIFY_SCRAPER:
            try:
                self.callback("🔍 Attempting scrape via SpotifyScraper...")
                client = SpotifyClient()
                
                if "/playlist/" in url:
                    data = client.get_playlist_info(url)
                    playlist_name = data.get('name', 'Spotify Playlist')
                    tracks_source = data.get('tracks', [])
                elif "/album/" in url:
                    data = client.get_album_info(url)
                    playlist_name = data.get('name', 'Spotify Album')
                    tracks_source = data.get('tracks', [])
                    album_artist = data.get('artists', [{}])[0].get('name', 'Unknown') if data.get('artists') else 'Unknown'
                elif "/track/" in url:
                    track_data = client.get_track_info(url)
                    playlist_name = "Single Track"
                    tracks_source = [track_data]
                    album_artist = "Unknown"
                else:
                    playlist_name = None
                    tracks_source = []

                tracks = []
                for t in tracks_source:
                    if not t: continue
                    artists = t.get('artists', [])
                    if artists and isinstance(artists, list) and len(artists) > 0:
                        artist_name = artists[0].get('name', 'Unknown')
                    elif isinstance(artists, dict):
                        artist_name = artists.get('name', 'Unknown')
                    else:
                        artist_name = album_artist if "/album/" in url else 'Unknown'

                    tracks.append(Track(
                        title=t.get('name', 'Unknown'),
                        artist=artist_name,
                        duration_sec=int(t.get('duration_ms', 0) / 1000)
                    ))

                client.close()
                
                if tracks:
                    self.callback(f"✅ Scraped {len(tracks)} tracks via SpotifyScraper")
                    return {"playlist_name": playlist_name, "tracks": tracks}
            except Exception as e:
                logger.error(f"SpotifyScraper failed: {e}")
                self.callback(f"⚠️ SpotifyScraper failed, trying fallbacks...")

        # 2. Try yt-dlp
        data = self._scrape_via_ytdlp(url)
        if data and data.get('tracks'):
            self.callback(f"✅ Scraped {len(data['tracks'])} tracks via yt-dlp")
            return data
            
        # 3. Ultimate Fallback: Direct HTML scraping
        data = self._scrape_via_html(url)
        if data and data.get('tracks'):
            return data

        self.callback("❌ All scraping methods failed.")
        return None
    
    def _scrape_via_ytdlp(self, url: str) -> Optional[Dict]:
        """Fallback scraping via yt-dlp's Spotify support"""
        cmd = ['yt-dlp', '--flat-playlist', '-J', url]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if result.returncode == 0:
                data = json.loads(result.stdout)
                tracks = []
                
                for entry in data.get('entries', []):
                    tracks.append(Track(
                        title=entry.get('title', 'Unknown'),
                        artist=entry.get('artist', entry.get('uploader', 'Unknown')),
                        duration_sec=int(entry.get('duration', 0)),
                        album=data.get('title')
                    ))
                
                return {
                    "playlist_name": data.get('title', 'Spotify Playlist'),
                    "tracks": tracks
                }
        except Exception as e:
            logger.error(f"yt-dlp Spotify scrape failed: {e}")
        
        return None

    def _scrape_via_html(self, url: str) -> Optional[Dict]:
        """Ultimate fallback: Scrape metadata directly from Spotify HTML"""
        self.callback("🌐 Attempting direct HTML scraping...")
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'})
            with urllib.request.urlopen(req, timeout=15) as response:
                html = response.read().decode('utf-8', errors='ignore')
            
            # Get Playlist Title
            title_match = re.search(r'<title>(.*?) - playlist by (.*?) \| Spotify</title>', html)
            playlist_name = title_match.group(1) if title_match else "Spotify Playlist"
            
            tracks = []
            
            # Better regex: match "name":"..." followed by "artists":[{"name":"..."
            # Using [^}]*? ensures we stay within the same track object
            matches = re.finditer(r'"name":"([^"]+)",(?:[^}]*?)"artists":\[{"name":"([^"]+)"', html)
            seen = set()
            for m in matches:
                title, artist = m.group(1), m.group(2)
                # Filter out false positives (UI labels, country codes)
                if len(title) > 1 and len(artist) > 1:
                    if title.lower() in ["home", "search", "library", "spotify"] or "playlist" in title.lower():
                        continue
                    if len(artist) == 2 and artist.isupper(): # Country codes like IN, US
                        continue
                        
                    key = (title.lower(), artist.lower())
                    if key not in seen:
                        tracks.append(Track(title=title, artist=artist, duration_sec=0))
                        seen.add(key)
            
            # Fallback: Scrape from og:description if we found nothing (older fallback)
            if not tracks:
                desc_match = re.search(r'<meta property="og:description" content="(.*?)">', html)
                if desc_match:
                    desc = desc_match.group(1)
                    if " · " in desc and "items" not in desc:
                        items = desc.split(', ')
                        for item in items:
                            if ' · ' in item:
                                parts = item.split(' · ', 1)
                                tracks.append(Track(title=parts[0].strip(), artist=parts[1].strip(), duration_sec=0))

            if tracks:
                self.callback(f"✅ Scraped {len(tracks)} tracks via HTML!")
                return {"playlist_name": playlist_name, "tracks": tracks}
            
            return None
        except Exception as e:
            self.callback(f"⚠️ HTML scrape error: {str(e)}")
            logger.error(f"HTML scrape failed: {e}")
            return None

    
    # =========================================================================
    # LAYER 5: YouTube Search & Match Agent
    # =========================================================================
    
    def search_youtube_match(self, track: Track) -> Optional[str]:
        """
        Search YouTube for a track and return best matching video URL.
        Uses duration tolerance for matching.
        """
        query = track.search_query()
        self.callback(f"🔍 Searching: {query}")
        
        cmd = [
            'yt-dlp',
            '--flat-playlist',
            '-J',
            '--cookies-from-browser', 'brave',
            '--extractor-args', 'youtube:player_client=web_safari,ios',
            f'ytsearch5:{query}'
        ]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if result.returncode != 0:
                return None
            
            data = json.loads(result.stdout)
            entries = data.get('entries', [])
            
            best_match = None
            best_score = 0
            
            for entry in entries:
                score = self._calculate_match_score(track, entry)
                if score > best_score:
                    best_score = score
                    best_match = entry
            
            if best_match and best_score >= 50:  # Minimum 50% match
                video_id = best_match.get('id')
                return f"https://www.youtube.com/watch?v={video_id}"
            
            return None
            
        except Exception as e:
            logger.error(f"YouTube search failed: {e}")
            return None
    
    def _calculate_match_score(self, track: Track, yt_entry: Dict) -> int:
        """
        Calculate match score (0-100) based on:
        - Title similarity
        - Artist presence
        - Duration tolerance
        """
        score = 0
        yt_title = yt_entry.get('title', '').lower()
        yt_duration = yt_entry.get('duration', 0) or 0
        
        # Title contains track title (40 points)
        if track.title.lower() in yt_title:
            score += 40
        elif any(word in yt_title for word in track.title.lower().split()[:3]):
            score += 20
        
        # Artist name in title (30 points)
        if track.artist.lower() in yt_title:
            score += 30
        elif any(word in yt_title for word in track.artist.lower().split()):
            score += 15
        
        # Duration within tolerance (30 points)
        if track.duration_sec > 0 and yt_duration > 0:
            diff = abs(track.duration_sec - yt_duration)
            if diff <= self.DURATION_TOLERANCE:
                score += 30
            elif diff <= 15:
                score += 15
            elif diff <= 30:
                score += 5
        else:
            # No duration to compare, give partial credit
            score += 10
        
        return score
    
    # =========================================================================
    # LAYER 6: Download & Audio Processing Agent
    # =========================================================================
    
    def download_via_youtube_fallback(self, playlist_data: Dict, output_path: str) -> List[TrackResult]:
        """
        Download tracks in parallel (3 concurrent) for maximum speed.
        Optimized quality settings for faster conversion.
        """
        tracks = playlist_data.get('tracks', [])
        playlist_name = playlist_data.get('playlist_name', 'Downloads')
        playlist_folder = os.path.join(output_path, self._sanitize_filename(playlist_name))
        os.makedirs(playlist_folder, exist_ok=True)
        
        total = len(tracks)
        self.callback(f"🚀 Starting parallel download of {total} tracks...")
        self.results = []
        
        # Thread-safe execution for each track
        def download_track_task(item):
            i, track = item
            self.callback(f"\n→ ({i}/{total}): {track.artist} - {track.title}")
            
            # 1. Faster Search
            video_url = self.search_youtube_match(track)
            if not video_url:
                self.callback(f"❌ No match: {track.title}")
                return TrackResult(f"{track.artist} - {track.title}", "skipped", "no_match")
            
            # 2. Optimized Download Command
            filename = self._sanitize_filename(f"{track.artist} - {track.title}")
            output_file = os.path.join(playlist_folder, f"{filename}.mp3")
            
            # Shell-safe escaping for metadata
            safe_album = playlist_name.replace('"', '\\"').replace('$', '\\$')
            
            cmd = [
                'yt-dlp',
                '-f', 'bestaudio[ext=m4a]/bestaudio/best',
                '--extract-audio',
                '--audio-format', 'mp3',
                '--audio-quality', '4', # Quality 4 is ~192kbps VBR, much faster conversion than 0
                '--embed-metadata',
                '--embed-thumbnail',
                '--cookies-from-browser', 'brave',
                '--extractor-args', 'youtube:player_client=web_safari,ios',
                '--concurrent-fragments', '8', # Faster native fragmented downloads
                '--downloader', 'aria2c',
                '--downloader-args', 'aria2c:--min-split-size=1M --max-connection-per-server=8 --split=8',
                '--no-mtime',
                '-o', output_file.replace('.mp3', '.%(ext)s'),
                '--postprocessor-args', f'ffmpeg:-threads 4 -metadata album="{safe_album}" -metadata track={i}/{total}',
                video_url
            ]
            
            try:
                # Use a separate label per thread for logging if possible
                success = self._run_process(cmd, f"T{i}")
                if success:
                    return TrackResult(f"{track.artist} - {track.title}", "downloaded", file_path=output_file)
                else:
                    return TrackResult(f"{track.artist} - {track.title}", "failed", reason="yt_error")
            except Exception as e:
                return TrackResult(f"{track.artist} - {track.title}", "failed", reason=str(e))

        # Run 3 tracks at a time
        with ThreadPoolExecutor(max_workers=3) as executor:
            # Random initial stagger to avoid simultaneous search spikes
            future_to_track = []
            for item in enumerate(tracks, 1):
                if item[0] > 1: time.sleep(random.uniform(0.5, 1.5))
                future_to_track.append(executor.submit(download_track_task, item))
            
            for future in future_to_track:
                self.results.append(future.result())
        
        # Print summary
        self._print_summary(playlist_folder)
        return self.results
    
    def _sanitize_filename(self, name: str) -> str:
        """Remove invalid filename characters"""
        return re.sub(r'[<>:"/\\|?*]', '', name).strip()
    
    def _print_summary(self, output_path: str):
        """Print and save download summary"""
        downloaded = sum(1 for r in self.results if r.status == "downloaded")
        skipped = sum(1 for r in self.results if r.status == "skipped")
        failed = sum(1 for r in self.results if r.status == "failed")
        
        summary = f"""
{'='*40}
DOWNLOAD SUMMARY
{'-'*40}
Downloaded: {downloaded}
Skipped:    {skipped}
Failed:     {failed}
Total:      {len(self.results)}
{'='*40}
"""
        self.callback(summary)
        
        # Save report.json
        report_path = os.path.join(output_path, 'report.json')
        with open(report_path, 'w') as f:
            json.dump([asdict(r) for r in self.results], f, indent=2)
        
        self.callback(f"📄 Report saved: {report_path}")
    
    # =========================================================================
    # Utilities
    # =========================================================================
    
    def _run_process(self, cmd: List[str], label: str) -> bool:
        """Run a subprocess with real-time output"""
        cmd_str = shlex.join(cmd)
        self.callback(f"[{label}] Running: {cmd_str}")
        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                start_new_session=True # FIX: Allow killing entire process group
            )
            
            if self.process_callback:
                self.process_callback(process)
            
            for line in process.stdout:
                line = line.strip()
                if line:
                    # Filter noise
                    if not any(skip in line for skip in ['WARNING', 'pkg_resources']):
                        self.callback(f"[{label}] {line}")
            
            process.wait()
            
            # Unregister handle if we can
            if self.process_callback and hasattr(self.process_callback, '__self__'):
                manager = getattr(self.process_callback, '__self__', None)
                if hasattr(manager, 'unregister_handle'):
                    # We need the task_id which isn't easily accessible here without refactoring.
                    # For now, process group kill will handle orphans.
                    pass

            return process.returncode == 0
            
        except FileNotFoundError:
            self.callback(f"❌ {label} tool not found in PATH")
            return False
        except Exception as e:
            self.callback(f"❌ {label} error: {e}")
            return False


def download_music(url: str, output_path: str, callback=None, process_callback=None, 
                   use_fallback: bool = False, fallback_tracks: Dict = None):
    """
    Main entry point for music downloads. Now runs SYNCHRONOUSLY.
    Expected to be called with asyncio.to_thread in async contexts.
    """
    downloader = MusicDownloader(callback, process_callback)
    
    if use_fallback and fallback_tracks:
        # Execute fallback download
        return downloader.download_via_youtube_fallback(fallback_tracks, output_path)
    
    classification = downloader.classify_input(url)
    input_type = classification['type']
    
    if callback:
        callback(f"🎵 Detected: {input_type.value}")
    
    if input_type == InputType.YT_SINGLE:
        return downloader.download_youtube(url, output_path, is_playlist=False)
        
    elif input_type == InputType.YT_PLAYLIST:
        return downloader.download_youtube(url, output_path, is_playlist=True)
        
    elif input_type in (InputType.SPOTIFY_PLAYLIST, InputType.SPOTIFY_ALBUM, InputType.SPOTIFY_TRACK):
        # spotdl removed - go straight to scraping and YouTube matching
        playlist_data = downloader.scrape_spotify_playlist(url)
        
        if playlist_data and playlist_data.get('tracks'):
            tracks = playlist_data['tracks']
            if callback:
                callback(f"\n📋 Found {len(tracks)} tracks in playlist")
            
            # Signal frontend to show fallback confirmation dialog
            payload = {
                "playlist_name": playlist_data['playlist_name'],
                "tracks": [{"title": t.title, "artist": t.artist, "duration": t.duration_sec} for t in tracks]
            }
            if callback:
                callback(json.dumps(payload))
            return payload
        else:
            if callback:
                callback("❌ Could not scrape playlist.")
            return None
    else:
        if callback:
            callback(f"❌ Unsupported URL format")
        return None

/**
 * MediaForge - Modern Vanilla JavaScript
 * Refactored for FastAPI + Socket.IO
 */

class MediaForge {
    constructor() {
        this.socket = io({
            path: '/socket.io'
        });
        this.activeTasks = new Map();
        this.currentBrowserTarget = null;
        this.currentBrowserPath = null;

        this.init();
    }

    init() {
        this.setupNavigation();
        this.setupToolSwitching();
        this.setupFormSubmissions();
        this.setupFileBrowser();
        this.setupSocketEvents();
        this.setupUIListeners();
    }

    setupNavigation() {
        document.querySelectorAll('.nav-link').forEach(link => {
            link.addEventListener('click', (e) => {
                e.preventDefault();
                const section = link.dataset.section;
                this.switchSection(section, link);
            });
        });
    }

    switchSection(section, activeLink) {
        document.querySelectorAll('.nav-link').forEach(l => l.classList.remove('active'));
        activeLink.classList.add('active');

        // Sections to toggle
        const toolSections = ['hero', 'tools'];
        const contentSections = ['docs', 'about'];

        if (section === 'tools') {
            toolSections.forEach(s => document.getElementById(s).style.display = 'block');
            contentSections.forEach(s => document.getElementById(s).style.display = 'none');
        } else {
            toolSections.forEach(s => document.getElementById(s).style.display = 'none');
            contentSections.forEach(s => {
                document.getElementById(s).style.display = (s === section) ? 'block' : 'none';
            });
        }
        window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    setupToolSwitching() {
        document.querySelectorAll('.tool-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const toolName = btn.dataset.tool;
                document.querySelectorAll('.tool-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');

                document.querySelectorAll('.tool-panel').forEach(panel => panel.classList.remove('active'));
                document.getElementById(`${toolName}-tool`).classList.add('active');
            });
        });
    }

    setupFormSubmissions() {
        // YouTube Video Downloader
        document.getElementById('youtube-form').addEventListener('submit', (e) => this.handleTask(e, '/api/youtube/download', 'yt-progress', {
            url: 'yt-url',
            output_path: 'yt-output',
            quality: 'yt-quality',
            is_audio_only: 'yt-audio',
            is_playlist: 'yt-playlist'
        }));

        // Unified Music Downloader (YouTube Music + Spotify)
        document.getElementById('music-form').addEventListener('submit', (e) => this.handleMusicDownload(e));


        // FFmpeg
        document.getElementById('ffmpeg-form').addEventListener('submit', (e) => this.handleTask(e, '/api/ffmpeg/convert', 'ff-progress', {
            operation: 'ff-operation',
            batch_mode: 'ff-batch-mode',
            input_path: 'ff-input',
            output_path: 'ff-output',
            codec: 'ff-codec',
            crf: 'ff-crf',
            preset: 'ff-preset',
            quality: 'ff-image-quality',
            fps: 'ff-fps',
            target_size_mb: 'ff-target',
            resolution: 'ff-resolution',
            video_format: 'ff-video-format',
            audio_mode: 'ff-video-audio',
            audio_format: 'ff-audio-format',
            audio_bitrate: 'ff-audio-bitrate',
            audio_mono: 'ff-audio-mono',
            image_format: 'ff-image-format',
            strip_metadata: 'ff-strip-metadata',
            width: 'ff-img-width'
        }));

        // Aria2
        document.getElementById('aria2-form').addEventListener('submit', (e) => this.handleTask(e, '/api/aria2/download', 'ar-progress', {
            url: 'ar-url',
            output_dir: 'ar-output',
            filename: 'ar-filename',
            connections: 'ar-connections'
        }));

        // URL auto-detection for music input
        const musicUrlInput = document.getElementById('music-url');
        if (musicUrlInput) {
            musicUrlInput.addEventListener('input', (e) => this.detectMusicSource(e.target.value));
        }

        // Fallback confirmation buttons
        document.getElementById('fallback-confirm')?.addEventListener('click', () => this.executeFallback());
        document.getElementById('fallback-cancel')?.addEventListener('click', () => this.cancelFallback());
    }

    // =========================================================================
    // UNIFIED MUSIC DOWNLOADER
    // =========================================================================

    async handleMusicDownload(e) {
        e.preventDefault();
        const url = document.getElementById('music-url').value;
        const output_path = document.getElementById('music-output').value;

        try {
            const response = await fetch('/api/music/download', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ url, output_path })
            });
            const result = await response.json();

            if (response.ok) {
                this.activeTasks.set(result.task_id, { progressId: 'music-progress' });
                this.showProgress('music-progress', result.task_id);
                this.addLog('music-progress', `🎵 Detected: ${result.detected_type}`, 'success');
                this.addLog('music-progress', `Task started: ${result.task_id}`, 'success');

                // Store for potential fallback
                this.currentMusicTask = { taskId: result.task_id, outputPath: output_path };
            } else {
                this.addLog('music-progress', `Error: ${result.detail || 'Failed to start'}`, 'error');
            }
        } catch (error) {
            this.addLog('music-progress', `Network Error: ${error.message}`, 'error');
        }
    }

    detectMusicSource(url) {
        const badge = document.getElementById('music-source-badge');
        if (!badge) return;

        if (!url || url.length < 10) {
            badge.style.display = 'none';
            return;
        }

        let source = null;
        if (url.includes('youtube.com') || url.includes('youtu.be')) {
            source = url.includes('playlist') ? 'YT Playlist' : 'YouTube';
        } else if (url.includes('music.youtube.com')) {
            source = url.includes('playlist') ? 'YT Music Playlist' : 'YT Music';
        } else if (url.includes('open.spotify.com')) {
            source = url.includes('playlist') ? 'Spotify Playlist' : 'Spotify';
        }

        if (source) {
            badge.textContent = source;
            badge.style.display = 'inline-block';
            badge.className = `source-badge ${source.toLowerCase().includes('spotify') ? 'spotify' : 'youtube'}`;
        } else {
            badge.style.display = 'none';
        }
    }

    showFallbackDialog(tracks) {
        this.pendingFallbackTracks = tracks;
        const dialog = document.getElementById('music-fallback-dialog');
        const preview = document.getElementById('fallback-track-preview');

        // Show first 5 tracks as preview
        const trackList = tracks.tracks.slice(0, 5).map(t => `• ${t.artist} - ${t.title}`).join('\n');
        preview.innerHTML = `<pre>${trackList}${tracks.tracks.length > 5 ? `\n... and ${tracks.tracks.length - 5} more` : ''}</pre>`;

        dialog.style.display = 'block';
    }

    async executeFallback() {
        const dialog = document.getElementById('music-fallback-dialog');
        dialog.style.display = 'none';

        if (!this.pendingFallbackTracks || !this.currentMusicTask) return;

        try {
            const response = await fetch('/api/music/fallback', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    output_path: this.currentMusicTask.outputPath,
                    playlist_data: this.pendingFallbackTracks
                })
            });
            const result = await response.json();

            if (response.ok) {
                this.activeTasks.set(result.task_id, { progressId: 'music-progress' });
                this.showProgress('music-progress', result.task_id);
                this.addLog('music-progress', '🔄 Starting YouTube fallback download...', 'success');
            }
        } catch (error) {
            this.addLog('music-progress', `Fallback Error: ${error.message}`, 'error');
        }
    }

    cancelFallback() {
        document.getElementById('music-fallback-dialog').style.display = 'none';
        this.pendingFallbackTracks = null;
    }

    async handleTask(e, endpoint, progressId, fieldMap) {
        e.preventDefault();
        const data = {};

        for (const [key, selector] of Object.entries(fieldMap)) {
            if (typeof selector === 'function') {
                data[key] = selector();
                continue;
            }

            const el = document.getElementById(selector);
            if (!el) continue;

            if (el.type === 'checkbox') {
                data[key] = el.checked;
            } else if (el.type === 'number' || el.type === 'range') {
                data[key] = parseFloat(el.value);
            } else {
                data[key] = el.value;
            }
        }

        try {
            const response = await fetch(endpoint, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(data)
            });
            const result = await response.json();

            if (response.ok) {
                this.activeTasks.set(result.task_id, { progressId });
                this.showProgress(progressId, result.task_id);
                this.addLog(progressId, `Task initialized: ${result.task_id}`, 'success');
            } else {
                this.addLog(progressId, `Error: ${result.detail || 'Failed to start task'}`, 'error');
            }
        } catch (error) {
            this.addLog(progressId, `Network Error: ${error.message}`, 'error');
        }
    }

    setupFileBrowser() {
        document.querySelectorAll('.btn-browse').forEach(btn => {
            btn.addEventListener('click', () => {
                this.currentBrowserTarget = btn.dataset.target;
                const currentValue = document.getElementById(this.currentBrowserTarget).value;
                this.openFileBrowser(currentValue);
            });
        });

        document.getElementById('browser-select').addEventListener('click', () => {
            if (this.currentBrowserTarget && this.currentBrowserPath) {
                document.getElementById(this.currentBrowserTarget).value = this.currentBrowserPath;
            }
            this.closeFileBrowser();
        });

        document.getElementById('browser-cancel').addEventListener('click', () => this.closeFileBrowser());
        document.querySelector('.modal-close').addEventListener('click', () => this.closeFileBrowser());
    }

    async openFileBrowser(initialPath) {
        const modal = document.getElementById('file-browser-modal');
        modal.classList.add('active');
        await this.loadDirectory(initialPath || '');
    }

    closeFileBrowser() {
        document.getElementById('file-browser-modal').classList.remove('active');
    }

    async loadDirectory(path) {
        const fileList = document.getElementById('file-list');
        fileList.innerHTML = '<div class="loading">Scanning system...</div>';

        try {
            const response = await fetch('/api/files/browse', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ path })
            });
            const data = await response.json();

            this.currentBrowserPath = data.current_path;
            document.getElementById('browser-path').value = this.currentBrowserPath;
            fileList.innerHTML = '';

            if (data.parent) {
                this.addFileItem(fileList, '..', data.parent, '↩', true);
            }

            data.items.forEach(item => {
                const icon = item.type === 'directory' ? '📁' : '📄';
                this.addFileItem(fileList, item.name, item.path, icon, item.type === 'directory');
            });

        } catch (error) {
            fileList.innerHTML = '<div class="loading">Failed to load directory</div>';
        }
    }


    addFileItem(container, name, path, icon, isParent = false) {
        const item = document.createElement('div');
        item.className = 'file-item';
        item.innerHTML = `<span class="file-icon">${icon}</span> <span class="file-name">${name}</span>`;

        if (isParent) {
            item.onclick = () => this.loadDirectory(path);
        } else {
            item.onclick = () => {
                document.querySelectorAll('.file-item').forEach(i => i.classList.remove('selected'));
                item.classList.add('selected');
                this.currentBrowserPath = path;
                document.getElementById('browser-path').value = path;
            };
            if (!isParent) {
                item.ondblclick = () => {
                    const isDir = item.querySelector('.file-icon').textContent === '📁';
                    if (isDir) {
                        this.loadDirectory(path);
                    } else {
                        // For files, just select and close on double click
                        document.getElementById('browser-select').click();
                    }
                };
            }
        }
        container.appendChild(item);
    }

    setupSocketEvents() {
        this.socket.on('connect', () => {
            console.log('⚡ WebSocket Connected');
            document.querySelector('.status-dot').style.background = 'var(--success)';
        });

        this.socket.on('disconnect', () => {
            console.log('❌ WebSocket Disconnected');
            document.querySelector('.status-dot').style.background = 'var(--error)';
        });

        this.socket.on('task_update', (data) => {
            const task = this.activeTasks.get(data.id);
            if (!task) return;

            // Parse file progress from message (e.g., "→ (5/100): path/to/file.jpg")
            const fileMatch = data.message?.match(/→ \((\d+)\/(\d+)\): (.+)/);
            if (fileMatch) {
                const countEl = document.getElementById(`${task.progressId}-count`);
                const currentEl = document.getElementById(`${task.progressId}-current`);
                if (countEl) countEl.textContent = `${fileMatch[1]}/${fileMatch[2]}`;
                if (currentEl) currentEl.textContent = fileMatch[3].split('/').pop();

                // Calculate percentage from file count
                const percent = (parseInt(fileMatch[1]) / parseInt(fileMatch[2])) * 100;
                this.updateProgressBar(task.progressId, percent);
            }

            if (data.message) {
                // Spotify Fallback Logic: Detect track list (JSON) in the message
                if (data.status === 'awaiting_confirmation' && data.message.trim().startsWith('{')) {
                    try {
                        const fallbackData = JSON.parse(data.message);
                        if (fallbackData.tracks) {
                            console.log("Showing Spotify fallback dialog with", fallbackData.tracks.length, "tracks");
                            this.showFallbackDialog(fallbackData);
                            return;
                        }
                    } catch (e) {
                        console.error("Failed to parse fallback JSON:", e);
                    }
                }

                this.addLog(task.progressId, data.message);
            }

            // If the message contains a percentage, update the bar
            const percentMatch = data.message?.match(/(\d+\.?\d*)%/);
            if (percentMatch) {
                this.updateProgressBar(task.progressId, parseFloat(percentMatch[1]));
            } else if (data.progress) {
                this.updateProgressBar(task.progressId, data.progress);
            }


            if (data.status === 'completed') {
                this.addLog(task.progressId, '✔ Task Finished Successfully', 'success');
                this.updateProgressBar(task.progressId, 100);
                const statusEl = document.getElementById(`${task.progressId}-status`);
                if (statusEl) { statusEl.textContent = 'Completed'; statusEl.className = 'status-badge success'; }
            } else if (data.status === 'failed') {
                this.addLog(task.progressId, `✘ Task Failed: ${data.error}`, 'error');
                const statusEl = document.getElementById(`${task.progressId}-status`);
                if (statusEl) { statusEl.textContent = 'Failed'; statusEl.className = 'status-badge error'; }
            }
        });
    }

    showProgress(progressId, taskId) {
        const el = document.getElementById(progressId);
        el.classList.add('active');
        el.innerHTML = `
            <div class="progress-header">
                <h3 class="progress-title">Processing Task</h3>
                <div class="progress-controls">
                    <button class="btn-stop" onclick="mediaForge.stopTask('${taskId}', '${progressId}')">⏹ Stop</button>
                    <span id="${progressId}-status" class="status-badge running">Running</span>
                </div>
            </div>
            <div class="progress-stats" id="${progressId}-stats">
                <span class="stat-item">Files: <strong id="${progressId}-count">0/0</strong></span>
                <span class="stat-item">Current: <strong id="${progressId}-current">-</strong></span>
            </div>
            <div class="progress-bar">
                <div class="progress-fill" id="${progressId}-fill"></div>
            </div>
            <div class="log-output" id="${progressId}-logs"></div>
        `;
    }

    async stopTask(taskId, progressId) {
        const btn = document.querySelector(`#${progressId} .btn-stop`);
        if (btn) btn.disabled = true;

        this.addLog(progressId, "Attempting to stop process...", "warning");

        try {
            const response = await fetch(`/api/tasks/stop/${taskId}`, { method: 'POST' });
            if (response.ok) {
                this.addLog(progressId, "Stop signal sent to engine", "success");
            } else {
                const data = await response.json();
                this.addLog(progressId, `Stop failed: ${data.detail}`, "error");
            }
        } catch (error) {
            this.addLog(progressId, `Network Error: ${error.message}`, "error");
        }
    }

    addLog(progressId, message, type = '') {
        const logEl = document.getElementById(`${progressId}-logs`);
        if (!logEl) return;

        const line = document.createElement('div');
        line.className = `log-line ${type}`;
        line.textContent = `[${new Date().toLocaleTimeString()}] ${message}`;
        logEl.appendChild(line);
        logEl.scrollTop = logEl.scrollHeight;
    }

    updateProgressBar(progressId, percent) {
        const fill = document.getElementById(`${progressId}-fill`);
        if (fill) fill.style.width = `${percent}%`;
    }

    setupUIListeners() {
        // CRF slider
        const crfInput = document.getElementById('ff-crf');
        if (crfInput) {
            crfInput.oninput = (e) => {
                const label = document.getElementById('crf-value');
                if (label) label.textContent = e.target.value;
            };
        }

        // Image Quality slider
        const imgQualityInput = document.getElementById('ff-image-quality');
        if (imgQualityInput) {
            imgQualityInput.oninput = (e) => {
                const label = document.getElementById('image-quality-value');
                if (label) label.textContent = e.target.value;
            };
        }

        // FFmpeg operation switch
        document.getElementById('ff-operation').onchange = (e) => {
            const op = e.target.value;
            document.getElementById('ff-options-video').style.display = (op === 'compress_video' || op === 'images_to_video') ? 'grid' : 'none';
            document.getElementById('ff-options-audio').style.display = (op === 'extract_audio') ? 'grid' : 'none';
            document.getElementById('ff-options-image').style.display = (op === 'compress_image') ? 'grid' : 'none';
            document.getElementById('ff-fps-container').style.display = (op === 'images_to_video') ? 'flex' : 'none';
        };

        // Compression Mode switch
        document.getElementById('ff-comp-mode').onchange = (e) => {
            const mode = e.target.value;
            document.getElementById('ff-crf-container').style.display = (mode === 'crf') ? 'flex' : 'none';
            document.getElementById('ff-target-container').style.display = (mode === 'target') ? 'flex' : 'none';
            this.updateEstimation();
        };

        // Device Preset logic
        document.getElementById('ff-device-preset').onchange = (e) => {
            const preset = e.target.value;
            const codec = document.getElementById('ff-codec');
            const res = document.getElementById('ff-resolution');
            const compMode = document.getElementById('ff-comp-mode');
            const target = document.getElementById('ff-target');
            const audio = document.getElementById('ff-video-audio');

            if (preset === 'whatsapp') {
                compMode.value = 'target';
                target.value = 15;
                res.value = '720p';
                codec.value = 'libx264';
                audio.value = 'aac_64k';
            } else if (preset === 'samsung') {
                compMode.value = 'target';
                target.value = 10;
                res.value = '1080p';
                codec.value = 'libx264';
                audio.value = 'aac_128k';
            } else if (preset === 'iphone') {
                compMode.value = 'crf';
                res.value = 'original';
                codec.value = 'libx265'; // iOS 11+ supports HEVC
                audio.value = 'aac_128k';
            } else if (preset === 'email') {
                compMode.value = 'target';
                target.value = 25;
                res.value = '480p';
                codec.value = 'libx264';
                audio.value = 'aac_64k';
            } else if (preset === 'web') {
                compMode.value = 'crf';
                codec.value = 'libx264';
                audio.value = 'aac_128k';
            }
            compMode.dispatchEvent(new Event('change'));
            this.updateEstimation();
        };

        // Estimation triggers
        const triggerEstimate = () => this.updateEstimation();
        document.getElementById('ff-input').onchange = triggerEstimate;
        document.getElementById('ff-codec').onchange = triggerEstimate;
        document.getElementById('ff-target').oninput = triggerEstimate;
        document.getElementById('ff-crf').oninput = (e) => {
            const label = document.getElementById('crf-value');
            if (label) label.textContent = e.target.value;
            this.updateEstimation();
        };
    }

    async updateEstimation() {
        const inputPath = document.getElementById('ff-input').value;
        if (!inputPath || inputPath.includes('*')) return;

        const estPanel = document.getElementById('ff-estimation');

        // Add timeout to prevent hanging
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 3000);

        try {
            const response = await fetch('/api/ffmpeg/estimate', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ path: inputPath }),
                signal: controller.signal
            });

            clearTimeout(timeoutId);

            if (response.ok) {
                const data = await response.json();

                // Skip if no valid metadata (file not selected or invalid)
                if (!data.metadata) {
                    estPanel.style.display = 'none';
                    return;
                }

                estPanel.style.display = 'block';
                document.getElementById('est-current-size').textContent = this.formatBytes(data.metadata.size);

                // Real-time calculation based on UI settings
                const crf = parseInt(document.getElementById('ff-crf').value);
                const codec = document.getElementById('ff-codec').value;
                const mode = document.getElementById('ff-comp-mode').value;
                const targetSize = parseFloat(document.getElementById('ff-target').value) || 0;

                let predicted = 0;
                if (mode === 'target' && targetSize > 0) {
                    predicted = targetSize * 1024 * 1024;
                } else {
                    // Complexity math: Base is CRF 23 = ~50%
                    let ratio = 0.5;
                    if (crf > 23) ratio -= (crf - 23) * 0.05;
                    if (crf < 23) ratio += (23 - crf) * 0.05;
                    if (codec === 'libx265') ratio *= 0.7; // x265 is ~30% better
                    predicted = data.metadata.size * Math.max(0.1, ratio);
                }

                document.getElementById('est-future-size').textContent = `~${this.formatBytes(predicted)}`;
            }
        } catch (e) {
            console.warn("Estimation failed", e);
        }
    }

    formatBytes(bytes) {
        if (bytes === 0) return '0 B';
        const k = 1024;
        const sizes = ['B', 'KB', 'MB', 'GB'];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
    }
}

// Initialize App
document.addEventListener('DOMContentLoaded', () => {
    window.mediaForge = new MediaForge();
});

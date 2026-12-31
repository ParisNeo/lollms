
// frontend/webui/src/composables/useVisualizerPlayer.js
/**
 * Play + video export for a self-contained visualizer artefact.
 *
 * The visualizer HTML is served from our own origin (`/api/discussions/.../serve_html`),
 * so the parent document can reach the iframe's `contentDocument`. That unlocks the
 * two things the studio needs:
 *
 *  - `play()` starts the page's own audio element after a real user gesture, which is
 *    what browsers require before autoplay is allowed.
 *  - `recordVideo()` composites the page's `<canvas>` onto a FIXED-SIZE recorder
 *    canvas (drawn on a timer, independent of how the page paints) together with
 *    the page audio, and records the resulting MediaStream with `MediaRecorder`.
 *
 * Why a fixed recorder canvas instead of `canvas.captureStream()` directly:
 *  - A page may resize its own `<canvas>` mid-run (responsive layouts, devicePixelRatio
 *    changes, a "full page" reflow). Resizing a canvas that is currently being
 *    captured stops the track and freezes/truncates the recording.
 *  - A page that only repaints when its animation loop ticks (or when the iframe is
 *    scrolled/hidden) leaves the captured track silent → the exported video stalls
 *    at the point the repaint stopped. A recorder canvas is repainted by US every
 *    tick, so the recording never stalls and always spans the whole timeline.
 */
import { ref } from 'vue';

const MIME_CANDIDATES = [
    'video/webm;codecs=vp9,opus',
    'video/webm;codecs=vp8,opus',
    'video/webm',
    'video/mp4',
];

/** Recorder canvas is capped so a 4K stage does not exhaust memory. */
const MAX_RECORD_WIDTH = 1920;
const MAX_RECORD_HEIGHT = 1920;

function pickMimeType() {
    if (typeof MediaRecorder === 'undefined') return '';
    return MIME_CANDIDATES.find(type => MediaRecorder.isTypeSupported(type)) || '';
}

/** Pull the iframe's document; throws a readable error when it is not ready. */
function docOf(iframe) {
    if (!iframe) throw new Error('Player is not mounted.');
    let doc = null;
    try {
        doc = iframe.contentDocument || iframe.contentWindow?.document || null;
    } catch {
        doc = null; // Cross-origin — should not happen with serve_html.
    }
    if (!doc) throw new Error('The visualizer frame is not accessible on this origin.');
    return doc;
}

function findCanvas(doc) {
    const canvases = Array.from(doc.querySelectorAll('canvas'));
    return canvases.find(c => c.width > 0 && c.height > 0) || canvases[0] || null;
}

function findAudio(doc) {
    return doc.querySelector('audio') || null;
}

/** Natural size of the captured stage, clamped to the recorder cap. */
function stageSize(canvas) {
    let w = Number(canvas?.width) || 1280;
    let h = Number(canvas?.height) || 720;
    const scale = Math.min(1, MAX_RECORD_WIDTH / w, MAX_RECORD_HEIGHT / h);
    w = Math.max(2, Math.round(w * scale));
    h = Math.max(2, Math.round(h * scale));
    // Hardware encoders dislike odd dimensions.
    if (w % 2) w -= 1;
    if (h % 2) h -= 1;
    return { width: w, height: h };
}

/** How many seconds of timeline the page declares (if it does). */
function declaredDuration(doc, audio) {
    for (const key of ['__vizDuration', 'VIZ_DURATION', 'duration']) {
        try {
            const value = doc.defaultView?.[key];
            if (typeof value === 'number' && Number.isFinite(value) && value > 0) return value;
        } catch { /* cross-origin guard */ }
    }
    try {
        const attr = doc.body?.dataset?.duration;
        if (attr) {
            const value = Number(attr);
            if (Number.isFinite(value) && value > 0) return value;
        }
    } catch { /* noop */ }
    if (audio && Number.isFinite(audio.duration) && audio.duration > 0) return audio.duration;
    return 0;
}

export function useVisualizerPlayer() {
    const playerOpen = ref(false);
    const playerUrl = ref('');
    const exportBusy = ref(false);
    /** 0..100 while recording; null when idle. */
    const exportProgress = ref(null);
    let cancelRequested = false;

    /** Open the modal player for a given serve_html URL. */
    function openPlayer(url) {
        if (!url) return false;
        playerUrl.value = url;
        playerOpen.value = true;
        return true;
    }

    function closePlayer() {
        playerOpen.value = false;
        playerUrl.value = '';
    }

    /**
     * Start the page's audio from the parent gesture (autoplay policy).
     * Returns true when an audio element was found and told to play.
     */
    async function startAudio(iframe) {
        try {
            const audio = findAudio(docOf(iframe));
            if (!audio) return false;
            audio.muted = false;
            audio.preload = 'auto';
            try {
                audio.currentTime = 0;
            } catch { /* not seekable yet */ }
            await audio.play();
            return true;
        } catch {
            return false;
        }
    }

    /** Restart the page (reloads the iframe) so a capture starts from frame 0. */
    function reloadFrame(iframe) {
        try {
            iframe?.contentWindow?.location?.reload();
        } catch { /* best-effort */ }
    }

    /** Wait until the iframe document has a usable canvas (or the timeout fires). */
    function waitForCanvas(iframe, timeoutMs = 8000) {
        const started = Date.now();
        return new Promise((resolve, reject) => {
            const tick = () => {
                try {
                    const doc = docOf(iframe);
                    const canvas = findCanvas(doc);
                    if (canvas) return resolve({ doc, canvas });
                } catch (e) {
                    return reject(e);
                }
                if (Date.now() - started > timeoutMs) {
                    return reject(new Error('This visualizer has no canvas to record.'));
                }
                setTimeout(tick, 120);
            };
            tick();
        });
    }

    /**
     * Route the page audio into the recording stream.
     * Returns { tracks, context, element } or null when routing is impossible.
     */
    function attachAudio(audio) {
        if (!audio) return null;
        try {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            const audioCtx = new Ctx();
            const source = audioCtx.createMediaElementSource(audio);
            const dest = audioCtx.createMediaStreamDestination();
            source.connect(dest);
            source.connect(audioCtx.destination); // keep it audible while recording
            return {
                tracks: dest.stream.getAudioTracks(),
                context: audioCtx,
            };
        } catch {
            // The page already owns a MediaElementSource for this element, or the
            // context could not be created: record video only (audio plays live).
            return null;
        }
    }

    /**
     * Record the running visualizer to a video file.
     *
     * @param {HTMLIFrameElement} iframe Live preview iframe (must be visible).
     * @param {object} [opts]
     * @param {number} [opts.fps=30]
     * @param {number} [opts.duration] Explicit timeline length in seconds.
     * @param {number} [opts.maxSeconds=3600] Hard safety cap.
     * @param {number} [opts.tailMs=600] Extra tail recorded after the audio ends.
     * @param {(percent:number)=>void} [opts.onProgress]
     * @returns {Promise<Blob>} recorded video blob
     */
    async function recordVideo(iframe, opts = {}) {
        const fps = opts.fps || 30;
        const maxSeconds = opts.maxSeconds || 3600;
        const tailMs = opts.tailMs ?? 600;
        const mimeType = pickMimeType();
        if (!mimeType) throw new Error('This browser cannot record video (MediaRecorder is unavailable).');

        const { doc, canvas } = await waitForCanvas(iframe);
        const audio = findAudio(doc);

        // The recorder canvas has FIXED dimensions for the whole capture, so the
        // page resizing its own canvas can never interrupt the recorded stream.
        const { width, height } = stageSize(canvas);
        const recorderCanvas = document.createElement('canvas');
        recorderCanvas.width = width;
        recorderCanvas.height = height;
        const ctx2d = recorderCanvas.getContext('2d', { alpha: false });
        if (!ctx2d) throw new Error('Could not allocate a recording canvas.');
        ctx2d.fillStyle = '#000';
        ctx2d.fillRect(0, 0, width, height);

        const stream = recorderCanvas.captureStream(fps);
        const audioRouting = attachAudio(audio);
        (audioRouting?.tracks || []).forEach(track => stream.addTrack(track));

        const recorder = new MediaRecorder(stream, { mimeType });
        const chunks = [];
        recorder.ondataavailable = event => {
            if (event.data && event.data.size > 0) chunks.push(event.data);
        };

        const finished = new Promise((resolve, reject) => {
            recorder.onstop = () => resolve(new Blob(chunks, { type: mimeType }));
            recorder.onerror = event => reject(event?.error || new Error('Recording failed.'));
        });

        // Paint loop: copy the (possibly resized / cleared) source canvas onto our
        // fixed recorder canvas every frame, on OUR timer. Even if the page stops
        // repainting, the last frame keeps being fed to the encoder — the stream
        // never starves and the video keeps its full length.
        let painting = true;
        const paint = () => {
            if (!painting) return;
            try {
                const live = findCanvas(doc) || canvas;
                if (live && live.width > 0 && live.height > 0) {
                    ctx2d.drawImage(live, 0, 0, width, height);
                }
            } catch { /* a transient bad frame must never kill the capture */ }
        };
        const paintTimer = setInterval(paint, Math.max(16, Math.round(1000 / fps)));
        paint();

        // Restart the page timeline and start the audio + recorder together.
        cancelRequested = false;
        exportBusy.value = true;
        exportProgress.value = 0;

        const startedAt = Date.now();
        const hardLimitMs = maxSeconds * 1000;
        let declared = Number(opts.duration) || declaredDuration(doc, audio);
        if (declared > maxSeconds) declared = maxSeconds;
        const declaredMs = declared > 0 ? declared * 1000 : 0;

        await startAudio(iframe);
        recorder.start(200);

        await new Promise(resolve => {
            let settled = false;
            let watchdog = null;
            const finish = () => {
                if (settled) return;
                settled = true;
                if (watchdog) clearInterval(watchdog);
                resolve();
            };

            if (audio) {
                audio.addEventListener('ended', () => setTimeout(finish, tailMs), { once: true });
            }

            watchdog = setInterval(() => {
                const elapsed = Date.now() - startedAt;
                // Progress from the declared duration when known, else from the
                // live audio clock, else from the hard cap.
                let current = audio && Number.isFinite(audio.currentTime) ? audio.currentTime : elapsed / 1000;
                if (declared > 0) current = Math.min(current, declared);
                const total = declared > 0 ? declared : (Number.isFinite(audio?.duration) ? audio.duration : maxSeconds);
                const percent = total > 0 ? Math.max(0, Math.min(99, (current / total) * 100)) : 0;
                exportProgress.value = percent;
                try { opts.onProgress?.(percent); } catch { /* consumer error */ }

                if (cancelRequested) return finish();
                // Audio reported ended but the event was missed (element replaced).
                if (audio && audio.ended && audio.duration && Number.isFinite(audio.duration)) {
                    return setTimeout(finish, tailMs);
                }
                if (declaredMs && elapsed > declaredMs + tailMs + 400) return finish();
                if (elapsed > hardLimitMs) return finish();
            }, 250);
        });

        // One last paint so the final frame is captured before we stop.
        paint();
        await new Promise(resolve => setTimeout(resolve, 60));

        try { if (recorder.state !== 'inactive') recorder.stop(); } catch { /* already stopped */ }
        const blob = await finished;

        painting = false;
        clearInterval(paintTimer);
        try { stream.getTracks().forEach(track => track.stop()); } catch { /* noop */ }
        try { await audioRouting?.context?.close(); } catch { /* noop */ }

        exportBusy.value = false;
        exportProgress.value = null;
        return blob;
    }

    /** Ask an in-flight recording to stop early (keeps the frames captured so far). */
    function cancelRecording() {
        cancelRequested = true;
    }

    /** Trigger a browser download for the recorded blob. */
    function downloadBlob(blob, filename) {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 2000);
    }

    return {
        playerOpen,
        playerUrl,
        exportBusy,
        exportProgress,
        openPlayer,
        closePlayer,
        startAudio,
        recordVideo,
        cancelRecording,
        downloadBlob,
        reloadFrame,
    };
}

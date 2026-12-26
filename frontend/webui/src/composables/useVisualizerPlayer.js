
// frontend/webui/src/composables/useVisualizerPlayer.js
/**
 * Play + video export for a self-contained visualizer artefact.
 *
 * The visualizer HTML is served from our own origin (`/api/discussions/.../serve_html`),
 * so the parent document can reach the iframe's `contentDocument`. That unlocks the
 * two things the studio needs:
 *
 *  - `play()` starts the page's own audio element after a real user gesture, which is
 *    what browsers require before autoplay is allowed (the reason the bare iframe
 *    looked "dead").
 *  - `exportVideo()` composites the page's `<canvas>` (via `captureStream`) with its
 *    audio (routed through an `AudioContext` destination) into one MediaStream and
 *    records it with `MediaRecorder`. The page keeps driving its own animation clock,
 *    so audio and visuals stay frame-accurate — no play button needed in the output.
 */
import { ref } from 'vue';

const MIME_CANDIDATES = [
    'video/webm;codecs=vp9,opus',
    'video/webm;codecs=vp8,opus',
    'video/webm',
    'video/mp4',
];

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

export function useVisualizerPlayer() {
    const playerOpen = ref(false);
    const playerUrl = ref('');
    const exportBusy = ref(false);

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
     * Record the running visualizer to a video file.
     * @param {HTMLIFrameElement} iframe Live preview iframe.
     * @param {object} [opts]
     * @param {number} [opts.fps=30]
     * @param {number} [opts.maxSeconds=120]
     * @returns {Promise<Blob>} recorded video blob
     */
    async function recordVideo(iframe, opts = {}) {
        const fps = opts.fps || 30;
        const maxSeconds = opts.maxSeconds || 120;
        const mimeType = pickMimeType();
        if (!mimeType) throw new Error('This browser cannot record video (MediaRecorder is unavailable).');

        const { doc, canvas } = await waitForCanvas(iframe);
        const stream = canvas.captureStream(fps);

        // Route the page audio into the recording through an AudioContext.
        const audio = findAudio(doc);
        let audioCtx = null;
        if (audio) {
            try {
                const Ctx = window.AudioContext || window.webkitAudioContext;
                audioCtx = new Ctx();
                const source = audioCtx.createMediaElementSource(audio);
                const dest = audioCtx.createMediaStreamDestination();
                source.connect(dest);
                source.connect(audioCtx.destination); // keep it audible while recording
                dest.stream.getAudioTracks().forEach(track => stream.addTrack(track));
            } catch {
                // Audio could not be routed (already connected / blocked): record video only.
                audioCtx = null;
            }
        }

        const recorder = new MediaRecorder(stream, { mimeType });
        const chunks = [];
        recorder.ondataavailable = event => {
            if (event.data && event.data.size > 0) chunks.push(event.data);
        };

        const finished = new Promise((resolve, reject) => {
            recorder.onstop = () => resolve(new Blob(chunks, { type: mimeType }));
            recorder.onerror = event => reject(event?.error || new Error('Recording failed.'));
        });

        // Start playback, then record — the page drives its own timeline so
        // the recorded audio and animation stay in sync.
        await startAudio(iframe);
        recorder.start(200);

        const durationMs = audio?.duration && Number.isFinite(audio.duration)
            ? Math.min(audio.duration * 1000, maxSeconds * 1000)
            : maxSeconds * 1000;

        await new Promise(resolve => {
            let done = false;
            const finish = () => {
                if (done) return;
                done = true;
                resolve();
            };
            if (audio) {
                audio.addEventListener('ended', finish, { once: true });
            }
            setTimeout(finish, durationMs + 400);
        });

        try { recorder.stop(); } catch { /* already stopped */ }
        const blob = await finished;

        try { stream.getTracks().forEach(track => track.stop()); } catch { /* noop */ }
        try { await audioCtx?.close(); } catch { /* noop */ }
        return blob;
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
        openPlayer,
        closePlayer,
        startAudio,
        recordVideo,
        downloadBlob,
        reloadFrame,
    };
}

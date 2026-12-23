
// frontend/webui/src/composables/useChatVoiceInput.js
// In-chat voice input controller for the main discussion composer.
//
// Responsibilities:
//  * Capture microphone audio with MediaRecorder.
//  * Track elapsed recording time (for the live timer UI).
//  * Expose a rolling audio level (0..1) + a small bar-level history so the
//    composer can render a lively waveform animation while recording.
//  * Auto-detect end-of-speech using a WebAudio analyser (RMS below a
//    threshold for a sustained window) when auto-stop is enabled.
//  * Hand the finished Blob to a caller-supplied ``transcribe`` callback and
//    return the resulting text (insert mode is decided by the caller).
//
// It owns NO UI and NO text insertion: the composer decides whether the
// transcript appends to the existing prompt ("edit") or replaces it ("full").
import { ref, onUnmounted } from 'vue';

const SILENCE_RMS_THRESHOLD = 0.015; // below this the frame counts as silence
const LEVEL_BAR_COUNT = 24;          // waveform bars kept in history
const LEVEL_UPDATE_MS = 60;          // analyser sampling cadence

export function useChatVoiceInput() {
    const isRecording = ref(false);
    // Settable by the caller after construction (the composer wires it once its
    // transcribe helper exists). Called when a silence auto-stop fires.
    let onAutoStop = null;
    function setAutoStopHandler(fn) { onAutoStop = typeof fn === 'function' ? fn : null; }
    const isTranscribing = ref(false);
    const elapsedMs = ref(0);
    const levelHistory = ref(Array(LEVEL_BAR_COUNT).fill(0)); // 0..1 per bar
    const currentLevel = ref(0);

    let mediaRecorder = null;
    let mediaStream = null;
    let audioChunks = [];
    let audioContext = null;
    let analyser = null;
    let levelTimer = null;
    let startedAt = 0;
    let silenceAccumMs = 0;
    let lastSampleAt = 0;
    // One in-flight stop per recording: concurrent stop() callers (manual
    // click + silence auto-stop) share the same promise instead of overwriting
    // the recorder's onstop handler and stranding the first promise forever.
    let stopPromise = null;
    // Ensures the silence auto-stop callback fires exactly once per recording.
    let autoStopFired = false;
    // True once the analyser has seen at least one non-silent frame. Silence
    // must NOT accumulate before speech has started, otherwise the very first
    // words of an utterance can be cut by an early auto-stop.
    let hasSpeech = false;
    // Upper bound on how long to wait for speech to begin before auto-stopping
    // an idle recording (a user who tapped the mic and said nothing).
    const SPEECH_ONSET_TIMEOUT_MS = 6000;

    function _tick() {
        const now = performance.now();
        elapsedMs.value = Math.max(0, Math.round(now - startedAt));

        let rms = 0;
        if (analyser) {
            const buf = new Float32Array(analyser.fftSize);
            analyser.getFloatTimeDomainData(buf);
            let sum = 0;
            for (let i = 0; i < buf.length; i += 1) sum += buf[i] * buf[i];
            rms = Math.sqrt(sum / buf.length);
        }
        const level = Math.max(0, Math.min(1, rms * 4));
        currentLevel.value = level;
        // Shift the bar history and push the new sample.
        const next = levelHistory.value.slice(1);
        next.push(level);
        levelHistory.value = next;

        // Silence-based end-of-speech detection. Speech onset gates the
        // accumulator: before any non-silent frame is seen, silence does not
        // accumulate (so the opening words can never be cut by an early stop).
        const dt = lastSampleAt ? now - lastSampleAt : LEVEL_UPDATE_MS;
        lastSampleAt = now;
        if (rms >= SILENCE_RMS_THRESHOLD) {
            hasSpeech = true;
            silenceAccumMs = 0;
        } else if (hasSpeech) {
            silenceAccumMs += dt;
        }
        return { rms, dt };
    }

    function _cleanupMedia() {
        if (levelTimer) { clearInterval(levelTimer); levelTimer = null; }
        if (audioContext) {
            try { audioContext.close(); } catch (_) { /* noop */ }
            audioContext = null;
            analyser = null;
        }
        if (mediaStream) {
            mediaStream.getTracks().forEach((t) => { try { t.stop(); } catch (_) { /* noop */ } });
            mediaStream = null;
        }
    }

    function _resetVisuals() {
        elapsedMs.value = 0;
        currentLevel.value = 0;
        levelHistory.value = Array(LEVEL_BAR_COUNT).fill(0);
    }

    /**
     * Start a recording.
     * @param {Object} opts
     * @param {number} opts.silenceMs  sustained-silence window that triggers an auto-stop (0 disables).
     * @param {number} opts.minMs      minimum recording length before auto-stop may fire.
     */
    async function start({ silenceMs = 1500, minMs = 600 } = {}) {
        if (isRecording.value) return;
        if (!navigator.mediaDevices?.getUserMedia) {
            throw new Error('Microphone is not available on this device.');
        }
        mediaStream = await navigator.mediaDevices.getUserMedia({
            audio: { echoCancellation: true, noiseSuppression: true },
        });

        // Build the WebAudio analyser BEFORE starting the recorder: creating an
        // AudioContext can momentarily suspend the capture graph on some
        // platforms, and doing it first guarantees the MediaRecorder captures
        // the very first syllable.
        try {
            const AC = window.AudioContext || window.webkitAudioContext;
            audioContext = new AC();
            const source = audioContext.createMediaStreamSource(mediaStream);
            analyser = audioContext.createAnalyser();
            analyser.fftSize = 1024;
            source.connect(analyser);
        } catch (_) { audioContext = null; analyser = null; }

        audioChunks = [];
        mediaRecorder = new MediaRecorder(mediaStream);
        mediaRecorder.ondataavailable = (e) => { if (e.data && e.data.size > 0) audioChunks.push(e.data); };
        // Stream 250 ms chunks: audio is flushed continuously so a stop can
        // never lose the buffered beginning of the recording.
        mediaRecorder.start(250);

        startedAt = performance.now();
        lastSampleAt = 0;
        silenceAccumMs = 0;
        stopPromise = null;
        autoStopFired = false;
        hasSpeech = false;
        _resetVisuals();
        isRecording.value = true;

        levelTimer = setInterval(() => {
            if (!isRecording.value) return;
            _tick();
            if (autoStopFired || silenceMs <= 0) return;
            // End-of-speech: require actual speech to have occurred and the
            // sustained-silence window to be met (gated by minMs so a very
            // short utterance is never truncated).
            const sustainedSilence = hasSpeech && elapsedMs.value >= minMs && silenceAccumMs >= silenceMs;
            // Idle timeout: the user tapped mic and never spoke.
            const idleTimeout = !hasSpeech && elapsedMs.value >= SPEECH_ONSET_TIMEOUT_MS;
            if (sustainedSilence || idleTimeout) {
                // Notify the caller exactly once. The caller owns the single
                // stop() call (it awaits the blob and transcribes it); we must
                // NOT call stop() here as well, or the two concurrent stops
                // would race on recorder.onstop.
                autoStopFired = true;
                if (typeof onAutoStop === 'function') onAutoStop();
            }
        }, LEVEL_UPDATE_MS);
    }

    /** Stop the active recording and resolve with the captured Blob (or null).
     *
     * Idempotent: concurrent callers (manual stop + auto-stop) share the same
     * in-flight promise. Without this, a second stop() overwrote
     * `recorder.onstop`, so the first promise never resolved and the
     * transcription flow silently died.
     */
    function stop() {
        if (stopPromise) return stopPromise;
        stopPromise = new Promise((resolve) => {
            const settle = (blob) => {
                stopPromise = null;
                resolve(blob);
            };
            if (!isRecording.value || !mediaRecorder) {
                isRecording.value = false;
                _cleanupMedia();
                settle(null);
                return;
            }
            const recorder = mediaRecorder;
            const finalize = () => {
                const type = recorder.mimeType || 'audio/webm';
                const blob = audioChunks.length ? new Blob(audioChunks, { type }) : null;
                isRecording.value = false;
                _cleanupMedia();
                mediaRecorder = null;
                audioChunks = [];
                settle(blob);
            };
            recorder.onstop = finalize;
            // Guard against a recorder already in an inactive state.
            if (recorder.state === 'inactive') {
                finalize();
            } else {
                // Flush any buffered audio before stopping so no trailing (or
                // leading, timeslice-pending) chunk is lost.
                try { recorder.requestData(); } catch (_) { /* noop */ }
                recorder.stop();
            }
        });
        return stopPromise;
    }

    /** Abort recording without producing a Blob (cancel button / cancel token). */
    function cancel() {
        if (levelTimer) { clearInterval(levelTimer); levelTimer = null; }
        isRecording.value = false;
        // Detach the stop handler so the aborted recorder cannot resolve a
        // pending stopPromise with a stale blob.
        if (mediaRecorder) {
            mediaRecorder.onstop = null;
            try { mediaRecorder.stop(); } catch (_) { /* noop */ }
        }
        mediaRecorder = null;
        audioChunks = [];
        stopPromise = null;
        _cleanupMedia();
        _resetVisuals();
    }

    onUnmounted(() => { cancel(); });

    return {
        isRecording,
        isTranscribing,
        elapsedMs,
        currentLevel,
        levelHistory,
        start,
        stop,
        cancel,
        setAutoStopHandler,
    };
}

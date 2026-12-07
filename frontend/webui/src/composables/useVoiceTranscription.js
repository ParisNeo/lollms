
// frontend/webui/src/composables/useVoiceTranscription.js
// Shared transcription controller for the Voices Studio (Text Visualizer +
// Meeting Memo). Wraps recording/upload + the asynchronous STT job pipeline
// (with a real, live progress bar) so both components share identical,
// non-silent-failure behaviour.
import { ref, computed } from 'vue';
import { useVoicesStore } from '../stores/voices';
import { useUiStore } from '../stores/ui';

export function useVoiceTranscription() {
    const voicesStore = useVoicesStore();
    const uiStore = useUiStore();

    // --- Capture state ---
    const mediaRecorder = ref(null);
    const audioChunks = ref([]);
    const isRecording = ref(false);
    const recordedAudioBlob = ref(null);
    const recordedAudioUrl = ref(null);

    // --- Transcription state ---
    const isTranscribing = ref(false);
    const progress = ref(0);          // 0..100
    const progressStage = ref('');
    const error = ref('');
    // Controller for the in-flight STT job so the UI can cancel it.
    const transcribeAbort = ref(null);
    const isCancelled = ref(false);

    // --- Result state ---
    const transcript = ref('');
    const segments = ref([]);

    const isBusy = computed(() => isRecording.value || isTranscribing.value);
    const hasTranscript = computed(() => transcript.value.trim().length > 0);

    function _setBlob(blob) {
        if (recordedAudioUrl.value) {
            try { URL.revokeObjectURL(recordedAudioUrl.value); } catch (_) { /* noop */ }
        }
        recordedAudioBlob.value = blob;
        recordedAudioUrl.value = blob ? URL.createObjectURL(blob) : null;
    }

    function toggleRecording() {
        if (isRecording.value) stopRecording();
        else startRecording();
    }

    async function startRecording() {
        if (!navigator.mediaDevices?.getUserMedia) {
            uiStore.addNotification('Microphone is not available on this device.', 'error');
            return;
        }
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            mediaRecorder.value = new MediaRecorder(stream);
            audioChunks.value = [];
            mediaRecorder.value.ondataavailable = e => {
                if (e.data.size > 0) audioChunks.value.push(e.data);
            };
            mediaRecorder.value.onstop = () => {
                const type = mediaRecorder.value?.mimeType || 'audio/webm';
                _setBlob(new Blob(audioChunks.value, { type }));
                stream.getTracks().forEach(t => t.stop());
            };
            mediaRecorder.value.start();
            isRecording.value = true;
        } catch (err) {
            uiStore.addNotification('Microphone access denied.', 'error');
        }
    }

    function stopRecording() {
        if (mediaRecorder.value && isRecording.value) {
            mediaRecorder.value.stop();
            isRecording.value = false;
        }
    }

    function handleFileUpload(file) {
        if (!file) return;
        _setBlob(file);
        return file;
    }

    function reset() {
        _setBlob(null);
        transcript.value = '';
        segments.value = [];
        progress.value = 0;
        progressStage.value = '';
        error.value = '';
        isCancelled.value = false;
    }

    /**
     * Cancel the in-flight transcription. Aborts the polling loop in the store
     * so the UI stops waiting immediately. The background STT thread may keep
     * running server-side, but its result is discarded and never applied.
     */
    function stopTranscription() {
        if (transcribeAbort.value) {
            isCancelled.value = true;
            try { transcribeAbort.value.abort(); } catch (_) { /* noop */ }
            transcribeAbort.value = null;
        }
        isTranscribing.value = false;
        progressStage.value = 'Cancelled';
        progress.value = 0;
    }

    function _formatDiarized(result) {
        const list = Array.isArray(result?.segments) ? result.segments : [];
        if (!list.length) return result?.text || '';
        return list
            .map(seg => {
                const label = seg.speaker || 'Speaker';
                const body = (seg.text || '').trim();
                return body ? `${label}: ${body}` : `${label}:`;
            })
            .join('\n\n')
            .trim();
    }

    /**
     * Transcribe the current audio blob via the async STT job pipeline.
     *
     * @param {Object} opts
     * @param {'text'|'timestamps'|'diarize'} opts.mode
     * @param {string|null} opts.language
     * @param {File[]} opts.voiceSamples  (diarize only)
     * @returns {Promise<{text:string, segments:Array}>}
     */
    async function transcribe({ mode = 'timestamps', language = null, voiceSamples = [] } = {}) {
        if (!recordedAudioBlob.value) {
            uiStore.addNotification('Record or upload audio first.', 'warning');
            return { text: '', segments: [] };
        }
        isTranscribing.value = true;
        progress.value = 0;
        progressStage.value = 'Starting…';
        error.value = '';
        isCancelled.value = false;
        transcript.value = '';
        segments.value = [];
        const controller = new AbortController();
        transcribeAbort.value = controller;
        try {
            const result = await voicesStore.transcribeJob(recordedAudioBlob.value, {
                mode,
                language,
                voiceSamples,
                signal: controller.signal,
                onProgress: ({ fraction, stage }) => {
                    // Reserve the first 4% for the upload/queue phase so the
                    // bar starts moving before the engine reports its first
                    // fraction.
                    progress.value = Math.max(progress.value, Math.round((fraction || 0) * 100));
                    progressStage.value = stage || 'Transcribing…';
                },
            });

            const resultSegments = Array.isArray(result?.segments) ? result.segments : [];
            segments.value = resultSegments;
            if (mode === 'diarize') {
                transcript.value = _formatDiarized(result);
            } else if (mode === 'timestamps') {
                const joined = resultSegments
                    .map(s => (s.text || '').trim())
                    .filter(Boolean)
                    .join('\n');
                transcript.value = (result?.text && result.text.trim()) || joined || '';
            } else {
                transcript.value = (result?.text || '').trim();
            }

            progress.value = 100;
            progressStage.value = 'Done';

            if (!transcript.value) {
                uiStore.addNotification(
                    'Transcription returned no text. You can still type the transcript manually.',
                    'warning'
                );
            }
            return { text: transcript.value, segments: segments.value };
        } catch (e) {
            // A user-initiated cancel is not an error: discard silently.
            if (e?.name === 'AbortError' || isCancelled.value) {
                progressStage.value = 'Cancelled';
                progress.value = 0;
                return { text: '', segments: [], cancelled: true };
            }
            error.value = e?.message || 'Transcription failed.';
            console.error('[useVoiceTranscription] STT job failed:', e);
            // Surface the real error instead of failing silently.
            uiStore.addNotification(`Transcription failed: ${error.value}`, 'error');
            return { text: '', segments: [] };
        } finally {
            isTranscribing.value = false;
            transcribeAbort.value = null;
        }
    }

    return {
        // capture
        isRecording,
        recordedAudioBlob,
        recordedAudioUrl,
        toggleRecording,
        startRecording,
        stopRecording,
        handleFileUpload,
        reset,
        // transcription
        isTranscribing,
        progress,
        progressStage,
        error,
        isBusy,
        hasTranscript,
        transcript,
        segments,
        transcribe,
        stopTranscription,
        isCancelled,
    };
}

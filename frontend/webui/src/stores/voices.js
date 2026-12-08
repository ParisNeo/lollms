import { defineStore } from 'pinia';
import { ref } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';
import { useAuthStore } from './auth';
import useEventBus from '../services/eventBus';

export const useVoicesStore = defineStore('voices', () => {
    const voices = ref([]);
    const isLoading = ref(false);
    const uiStore = useUiStore();
    const authStore = useAuthStore();
    const { emit } = useEventBus();

    async function fetchVoices() {
        isLoading.value = true;
        try {
            const response = await apiClient.get('/api/voices-studio');
            voices.value = response.data || [];
        } catch (error) {
            console.error("Failed to fetch voices:", error);
            voices.value = [];
        } finally {
            isLoading.value = false;
        }
    }

    async function fetchVoiceAudio(voiceId) {
        try {
            const response = await apiClient.get(`/api/voices-studio/${voiceId}/audio`, {
                responseType: 'blob'
            });
            return URL.createObjectURL(response.data);
        } catch (error) {
            console.error(`Failed to fetch audio for voice ${voiceId}:`, error);
            uiStore.addNotification('Could not load voice audio waveform.', 'error');
            return null;
        }
    }

    async function uploadVoice(formData) {
        try {
            const response = await apiClient.post('/api/voices-studio/upload', formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            voices.value.push(response.data);
            emit('user-voices-changed');
            uiStore.addNotification(`Voice profile '${response.data.alias}' created!`, 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to create voice profile.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function updateVoice(voiceId, formData) {
        try {
            const response = await apiClient.put(`/api/voices-studio/${voiceId}`, formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            const index = voices.value.findIndex(v => v.id === voiceId);
            if (index !== -1) {
                voices.value[index] = response.data;
            }
            emit('user-voices-changed');
            uiStore.addNotification('Voice parameters updated successfully!', 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to update voice profile.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function replaceVoiceAudio(voiceId, audioBlob) {
        const formData = new FormData();
        formData.append('file', audioBlob, 'new_reference.wav');
        try {
            const response = await apiClient.post(`/api/voices-studio/${voiceId}/replace_audio`, formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            await fetchVoices();
            emit('user-voices-changed');
            uiStore.addNotification('Voice reference audio updated.', 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to replace reference audio.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function deleteVoice(voiceId) {
        try {
            await apiClient.delete(`/api/voices-studio/${voiceId}`);
            voices.value = voices.value.filter(v => v.id !== voiceId);
            emit('user-voices-changed');
            uiStore.addNotification('Voice profile deleted.', 'success');
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to delete voice profile.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function setActiveVoice(voiceId) {
        try {
            const response = await apiClient.post(`/api/voices-studio/set-active/${voiceId}`);
            if (authStore.user) {
                authStore.user.active_voice_id = response.data.active_voice_id;
            }
            uiStore.addNotification('Global active speech voice updated!', 'success');
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to set active voice.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function testVoice(payload) {
        try {
            const response = await apiClient.post('/api/voices-studio/test', payload);
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Text-to-Speech synthesis failed.';
            uiStore.addNotification(msg, 'error');
            return null;
        }
    }

    async function synthesizeSpeech(payload) {
        try {
            const response = await apiClient.post('/api/voices-studio/synthesize', payload);
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Speech synthesis failed.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function applyEffects(payload) {
        try {
            const response = await apiClient.post('/api/voices-studio/apply-effects', payload);
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Audio effects processing failed.';
            uiStore.addNotification(msg, 'error');
            return null;
        }
    }

    async function audioToAudioTranslate(formData) {
        try {
            const response = await apiClient.post('/api/voices-studio/audio-to-audio', formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Audio translation pipeline failed.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function duplicateVoice(voiceId) {
        try {
            const response = await apiClient.post(`/api/voices-studio/${voiceId}/duplicate`);
            voices.value.push(response.data);
            emit('user-voices-changed');
            uiStore.addNotification(`Voice duplicated as '${response.data.alias}'`, 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to duplicate voice.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    // ── Voices Studio shared UI state ─────────────────────────────────────
    // The sub-app mode AND the selected project are owned here (not in the
    // view) so the global sidebar's VoicesStudioList and the VoicesStudioView
    // stay perfectly in sync: selecting a project in the sidebar switches the
    // main view, and switching mode in either place updates both.
    // studioMode: 'generator' | 'library' | 'stt' | 'meeting' | 'visualizer' | 'translation'
    const studioMode = ref('generator');
    const activeVoiceProjectId = ref(null);

    // ── Voice Projects (dedicated workspace space) ────────────────────────
    // Every visualizer / meeting project is a real discussion on the backend
    // but tagged with a `voice_project_kind`, so it is kept OUT of the normal
    // chat sidebar and lives inside this Voices Studio space only.
    const voiceProjects = ref([]);
    const isLoadingProjects = ref(false);

    async function fetchVoiceProjects() {
        isLoadingProjects.value = true;
        try {
            const response = await apiClient.get('/api/voices-studio/projects');
            voiceProjects.value = Array.isArray(response.data) ? response.data : [];
            return voiceProjects.value;
        } catch (error) {
            console.error('Failed to fetch voice projects:', error);
            voiceProjects.value = [];
            return [];
        } finally {
            isLoadingProjects.value = false;
        }
    }

    async function createVoiceProject(title, kind = 'visualizer') {
        const formData = new FormData();
        formData.append('title', title || 'Voice Project');
        formData.append('kind', kind);
        try {
            const response = await apiClient.post('/api/voices-studio/projects', formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            const project = response.data;
            voiceProjects.value.unshift(project);
            return project;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to create voice project.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function deleteVoiceProject(projectId) {
        try {
            await apiClient.delete(`/api/voices-studio/projects/${projectId}`);
            voiceProjects.value = voiceProjects.value.filter(p => p.id !== projectId);
            uiStore.addNotification('Voice project deleted.', 'success');
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to delete voice project.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    // ── Asynchronous STT jobs with LIVE progress ──────────────────────────
    // Uploads the audio, returns {job_id}, then polls GET /stt/jobs/{job_id}
    // for a real fraction/stage until completion. Avoids the HTTP request
    // timeout that made long transcriptions fail silently.
    function buildSttForm(audioBlob, language, voiceSamples = []) {
        const formData = new FormData();
        const ext = (audioBlob.type || '').includes('webm') ? 'webm'
            : (audioBlob.type || '').includes('ogg') ? 'ogg'
            : (audioBlob.type || '').includes('mp4') ? 'm4a'
            : (audioBlob.type || '').includes('mpeg') ? 'mp3'
            : 'wav';
        formData.append('file', audioBlob, `voice_input.${ext}`);
        if (language) formData.append('language', language);
        (voiceSamples || []).forEach(sample => {
            formData.append('voice_samples', sample, sample.name || 'voice_sample.wav');
        });
        return formData;
    }

    const STT_JOB_PATH = {
        text: '/api/voices-studio/stt/jobs',
        timestamps: '/api/voices-studio/stt/jobs/timestamps',
        diarize: '/api/voices-studio/stt/jobs/diarize',
    };

    /**
     * Run an asynchronous STT job and resolve with its final result.
     *
     * @param {Blob} audioBlob
     * @param {Object} opts { mode: 'text'|'timestamps'|'diarize', language,
     *   voiceSamples: File[], onProgress: fn({fraction, stage}) }
     * @returns {Promise<Object>} the job's `result` payload
     */
    async function transcribeJob(audioBlob, {
        mode = 'timestamps',
        language = null,
        voiceSamples = [],
        onProgress = null,
        signal = null,
        pollIntervalMs = 900,
        timeoutMs = 30 * 60 * 1000,
    } = {}) {
        const path = STT_JOB_PATH[mode] || STT_JOB_PATH.text;
        const formData = buildSttForm(audioBlob, language, mode === 'diarize' ? voiceSamples : []);
        const throwIfAborted = () => {
            if (signal && signal.aborted) {
                const err = new Error('Transcription cancelled.');
                err.name = 'AbortError';
                throw err;
            }
        };
        throwIfAborted();
        // Starting the job returns instantly (202); the heavy work runs in a
        // background thread, so a short timeout is safe here.
        const startResp = await apiClient.post(path, formData, {
            headers: { 'Content-Type': 'multipart/form-data' },
            timeout: 120000,
            signal: signal || undefined,
        });
        const jobId = startResp.data?.job_id;
        if (!jobId) throw new Error('Transcription job was not created.');

        const startedAt = Date.now();
        // Poll until completed/failed, cancelled by the caller, or the hard cap.
        // A 404 right after creation can occur if the worker already finished
        // and the TTL pruned it — treat a missing job after grace as an error.
        while (true) {
            throwIfAborted();
            if (Date.now() - startedAt > timeoutMs) {
                throw new Error('Transcription timed out.');
            }
            const pollResp = await apiClient.get(`/api/voices-studio/stt/jobs/${jobId}`, {
                timeout: 30000,
                signal: signal || undefined,
            });
            const job = pollResp.data || {};
            if (typeof onProgress === 'function') {
                onProgress({
                    fraction: typeof job.fraction === 'number' ? job.fraction : 0,
                    stage: job.stage || 'Transcribing…',
                    status: job.status,
                });
            }
            if (job.status === 'completed') {
                return job.result;
            }
            if (job.status === 'failed') {
                throw new Error(job.error || 'Transcription failed.');
            }
            await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
        }
    }

    async function registerMemoArtefacts(projectId, { transcript, transcriptTitle = 'transcript.md', audioBlob = null, audioTitle = null, segmentsJson = null, segmentsTitle = 'viz_segments.json' } = {}) {
        // Persist the transcript (and original audio / timed-segments) as real,
        // versioned, FULL-visible artefacts inside the project discussion
        // instead of pasting the transcript as chat text. Shared by both the
        // Meeting Memo and the Text Visualizer. Returns the resolved titles.
        const formData = new FormData();
        formData.append('transcript', transcript || '');
        formData.append('transcript_title', transcriptTitle || 'transcript.md');
        if (audioBlob) {
            const name = audioTitle || 'meeting_audio.webm';
            formData.append('file', audioBlob, name);
            if (audioTitle) formData.append('audio_title', audioTitle);
        }
        if (segmentsJson) {
            formData.append('segments_json', segmentsJson);
            formData.append('segments_title', segmentsTitle || 'viz_segments.json');
        }
        try {
            const response = await apiClient.post(
                `/api/voices-studio/projects/${projectId}/memo-artefacts`,
                formData,
                { headers: { 'Content-Type': 'multipart/form-data' } }
            );
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to register memo artefacts.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function saveVoiceProjectSettings(projectId, settings) {
        if (!projectId) return null;
        try {
            const response = await apiClient.put(
                `/api/voices-studio/projects/${projectId}/settings`,
                settings || {}
            );
            const saved = response.data?.settings || null;
            const project = voiceProjects.value.find(p => p.id === projectId);
            if (project && saved) project.settings = saved;
            return saved;
        } catch (error) {
            // Best-effort: authoring state persistence must never break the studio.
            console.warn('Could not save voice project settings:', error);
            return null;
        }
    }

    return {
        voices,
        isLoading,
        // Voices Studio shared UI state
        studioMode,
        activeVoiceProjectId,
        fetchVoices,
        fetchVoiceAudio,
        uploadVoice,
        updateVoice,
        replaceVoiceAudio,
        deleteVoice,
        setActiveVoice,
        testVoice,
        synthesizeSpeech,
        applyEffects,
        audioToAudioTranslate,
        duplicateVoice,
        // Voice projects
        voiceProjects,
        isLoadingProjects,
        fetchVoiceProjects,
        createVoiceProject,
        deleteVoiceProject,
        // Async STT jobs
        transcribeJob,
        // Memo artefact materialization
        registerMemoArtefacts,
        saveVoiceProjectSettings,
    };
});
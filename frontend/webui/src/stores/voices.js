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

    // ── Local audio engine capabilities (audio.cpp shared daemon & friends) ──
    // Every call degrades gracefully: a non-audio.cpp binding simply reports
    // fewer capabilities instead of throwing, so the engine panel can hide the
    // controls that don't apply.
    async function getEngineStatus() {
        try {
            const response = await apiClient.get('/api/voices-studio/engine/status');
            return response.data || { available: false };
        } catch (error) {
            console.warn('Could not read TTS engine status:', error);
            return { available: false };
        }
    }

    async function getSttEngineStatus() {
        try {
            const response = await apiClient.get('/api/voices-studio/engine/stt-status');
            return response.data || { available: false };
        } catch (error) {
            console.warn('Could not read STT engine status:', error);
            return { available: false };
        }
    }

    async function getEngineVoices(model = null) {
        try {
            const response = await apiClient.get('/api/voices-studio/engine/voices', {
                params: model ? { model } : {}
            });
            return response.data || { voices: [] };
        } catch (error) {
            console.warn('Could not list engine preset voices:', error);
            return { voices: [] };
        }
    }

    async function getEngineModels(includeZooDetails = false) {
        try {
            const response = await apiClient.get('/api/voices-studio/engine/models', {
                params: includeZooDetails ? { include_zoo_details: true } : {}
            });
            return response.data || { models: [], installed: [], zoo: [] };
        } catch (error) {
            console.warn('Could not list engine models:', error);
            return { models: [], installed: [], zoo: [] };
        }
    }

    async function getEngineDevices() {
        try {
            const response = await apiClient.get('/api/voices-studio/engine/devices');
            return response.data || { supported: false, devices: {} };
        } catch (error) {
            console.warn('Could not list engine devices:', error);
            return { supported: false, devices: {} };
        }
    }

    async function checkEngineRuntime() {
        try {
            const response = await apiClient.get('/api/voices-studio/engine/check');
            return response.data || { supported: false };
        } catch (error) {
            const msg = error.response?.data?.detail || 'Runtime check failed.';
            uiStore.addNotification(msg, 'error');
            return { supported: false, ok: false };
        }
    }

    async function installEngineRuntime({ accelerator = null, force = false } = {}) {
        try {
            const response = await apiClient.post('/api/voices-studio/engine/runtime/install', { accelerator, force });
            if (response.data?.ok) uiStore.addNotification('Audio runtime installed.', 'success');
            else uiStore.addNotification('Audio runtime installation did not complete.', 'warning');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to install audio runtime.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function installEngineModel({ model = null, index = null } = {}) {
        try {
            const payload = {};
            if (index !== null && index !== undefined) payload.index = index;
            if (model) payload.model = model;
            const response = await apiClient.post('/api/voices-studio/engine/models/install', payload);
            if (response.data?.ok) uiStore.addNotification('Model installed.', 'success');
            else uiStore.addNotification('Model installation did not complete.', 'warning');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to install model.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function installEngineEspeak() {
        try {
            const response = await apiClient.post('/api/voices-studio/engine/espeak/install');
            if (response.data?.ok) uiStore.addNotification('eSpeak-ng installed.', 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to install eSpeak-ng.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function setEngineDevice(payload) {
        try {
            const response = await apiClient.post('/api/voices-studio/engine/device', payload || {});
            if (response.data?.ok) uiStore.addNotification('Engine device updated.', 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to set engine device.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function startEngineDaemon(model = null) {
        try {
            const response = await apiClient.post('/api/voices-studio/engine/daemon/start', model ? { model } : {});
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to start shared daemon.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function stopEngineDaemon() {
        try {
            const response = await apiClient.post('/api/voices-studio/engine/daemon/stop');
            if (response.data?.ok) uiStore.addNotification('Resident model unloaded.', 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to stop shared daemon.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function setEngineVoice(voice, profile = null) {
        try {
            const payload = { voice };
            if (profile) payload.profile = profile;
            const response = await apiClient.post('/api/voices-studio/engine/voice', payload);
            if (response.data?.status === false) {
                uiStore.addNotification(response.data?.message || 'The engine rejected the voice selection.', 'warning');
            }
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to set the engine voice.';
            uiStore.addNotification(msg, 'error');
            return null;
        }
    }

    async function uploadEngineVoice(formData) {
        try {
            const response = await apiClient.post('/api/voices-studio/engine/voices/upload', formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            if (response.data?.ok) uiStore.addNotification('Voice registered with the TTS engine.', 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to register the voice with the engine.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function deleteEngineVoice(name) {
        try {
            const response = await apiClient.delete(`/api/voices-studio/engine/voices/${encodeURIComponent(name)}`);
            if (response.data?.ok) uiStore.addNotification('Voice removed from the TTS engine.', 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to remove the voice from the engine.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function unloadEngineModel(modelName = null) {
        try {
            const response = await apiClient.post('/api/voices-studio/engine/unload', modelName ? { model: modelName } : {});
            if (response.data?.ok) uiStore.addNotification('Model unloaded from memory.', 'success');
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to unload the model.';
            uiStore.addNotification(msg, 'error');
            throw error;
        }
    }

    async function cloneVoiceWithEngine(payload) {
        try {
            const response = await apiClient.post('/api/voices-studio/engine/clone', payload || {});
            return response.data;
        } catch (error) {
            const msg = error.response?.data?.detail || 'Voice cloning synthesis failed.';
            uiStore.addNotification(msg, 'error');
            throw error;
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
        // Local audio engine capabilities
        getEngineStatus,
        getSttEngineStatus,
        getEngineVoices,
        getEngineModels,
        getEngineDevices,
        checkEngineRuntime,
        installEngineRuntime,
        installEngineModel,
        installEngineEspeak,
        setEngineDevice,
        startEngineDaemon,
        stopEngineDaemon,
        setEngineVoice,
        uploadEngineVoice,
        deleteEngineVoice,
        unloadEngineModel,
        cloneVoiceWithEngine,
    };
});
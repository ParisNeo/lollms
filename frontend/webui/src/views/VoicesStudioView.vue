<script setup>
import { ref, onMounted, onUnmounted, computed, watch } from 'vue';
import { useRoute } from 'vue-router';
import { storeToRefs } from 'pinia';
import { useVoicesStore } from '../stores/voices';
import { useAuthStore } from '../stores/auth';
import { useUiStore } from '../stores/ui';
import { useDataStore } from '../stores/data';
import { useDiscussionsStore } from '../stores/discussions';

import PageViewLayout from '../components/layout/PageViewLayout.vue';
import VoiceEditor from '../components/voices/VoiceEditor.vue';
import MeetingMemo from '../components/voices/MeetingMemo.vue';
import TextVisualizer from '../components/voices/TextVisualizer.vue';

// Icons
import IconMicrophone from '../assets/icons/IconMicrophone.vue';
import IconSpeakerWave from '../assets/icons/IconSpeakerWave.vue';
import IconSparkles from '../assets/icons/IconSparkles.vue';
import IconPlus from '../assets/icons/IconPlus.vue';
import IconStopCircle from '../assets/icons/IconStopCircle.vue';
import IconAnimateSpin from '../assets/icons/IconAnimateSpin.vue';
import IconCopy from '../assets/icons/IconCopy.vue';
import IconCheckCircle from '../assets/icons/IconCheckCircle.vue';
import IconArrowDownTray from '../assets/icons/IconArrowDownTray.vue';
import IconArrowUpTray from '../assets/icons/IconArrowUpTray.vue';

const voicesStore = useVoicesStore();
const authStore = useAuthStore();
const uiStore = useUiStore();
const dataStore = useDataStore();
const discussionsStore = useDiscussionsStore();

const { voices } = storeToRefs(voicesStore);
const { user } = storeToRefs(authStore);
const route = useRoute();

// Active studio mode and the selected project are SHARED with the global
// sidebar (VoicesStudioList.vue) through the voices store, so the list column
// and this workbench always agree. The mode switcher + project list live in the
// sidebar — exactly like every other studio — leaving this view as the purely
// full-width workbench.
const { studioMode: activeMode, activeVoiceProjectId } = storeToRefs(voicesStore);

// Only these modes are project-based; the sidebar lists their projects.
const PROJECT_KINDS = { meeting: 'meeting', visualizer: 'visualizer' };

// Reset the project selection when leaving a project-based mode so a meeting
// project never lingers as selected under the visualizer tab.
watch(activeMode, (mode) => {
    if (!PROJECT_KINDS[mode]) {
        voicesStore.activeVoiceProjectId = null;
    }
});

// A sub-app may auto-create a project internally (e.g. recording + transcribing
// before any manual selection). Re-sync the sidebar list and selection when it
// reports back so the shared list never drifts from the sub-app state.
async function handleProjectAutoCreated(projectId) {
    if (!projectId) return;
    try {
        await voicesStore.fetchVoiceProjects();
    } catch (_) { /* noop */ }
    voicesStore.activeVoiceProjectId = projectId;
}

const isTtsActive = computed(() => !!user.value?.tts_binding_model_name);
const isSttActive = computed(() => !!user.value?.stt_binding_model_name);
const hasNeither = computed(() => !isTtsActive.value && !isSttActive.value);
// Speech-to-speech translation needs BOTH a TTS and an STT engine.
const canTranslate = computed(() => isTtsActive.value && isSttActive.value);

// The set of modes the current bindings actually support. The sidebar and the
// main viewport are both driven by this list, so an STT-only install never
// shows the TTS generator (or vice-versa), and the combined audio-to-audio
// mode only appears when both engines are present.
const availableModes = computed(() => {
    const modes = [];
    if (isTtsActive.value) {
        modes.push('generator', 'library');
    }
    if (isSttActive.value) {
        modes.push('stt', 'meeting', 'visualizer');
    }
    if (canTranslate.value) {
        modes.push('translation');
    }
    return modes;
});


// --- Mode 1: Interactive TTS Speech Generator Console State ---
const synthText = ref('Welcome to LoLLMs Voices Studio. You can synthesize high-fidelity speech, craft voice cloning profiles, and transcribe audio.');
const synthSelectedVoiceId = ref('');
const synthLanguage = ref(user.value?.ai_response_language && user.value.ai_response_language !== 'auto' ? user.value.ai_response_language : 'en');
const synthSpeed = ref(1.0);
const isSynthesizing = ref(false);
const synthAudioB64 = ref(null);
const synthAudioUrl = ref(null);

// --- Local audio engine capabilities (audio.cpp shared daemon & friends) ---
// Loaded lazily in generator mode. Every field degrades gracefully for bindings
// that don't implement the audio.cpp extras (preset voices, cloning, daemon).
const engineStatus = ref(null);          // result of getEngineStatus()
const engineVoices = ref([]);            // preset voices of the active TTS model
const enginePresetVoice = ref('');       // chosen preset voice id
const engineCloningMode = ref(false);    // use the selected profile as a cloning reference
const engineReferenceText = ref('');     // optional transcript of the reference clip
const engineDevices = ref({ supported: false, devices: {} });
const engineBusy = ref(false);           // any daemon/runtime/model action in flight
const enginePanelOpen = ref(false);      // show the collapsible engine panel
const engineModelsInfo = ref({ models: [], installed: [], zoo: [] });
const engineDeviceSelection = ref({ backend: '', device: '', threads: null });
// Active model reported by the binding + extra synthesis controls exposed by
// the binding contract (voxtral/vllm_omni `instructions`, `response_format`).
const engineActiveModel = ref('');
const synthInstructions = ref('');
const synthResponseFormat = ref('');
const engineVoiceUploadName = ref('');
const engineVoiceUploadFile = ref(null);
const engineVoiceUploadInput = ref(null);
const engineSetVoiceBusy = ref(false);

const engineSupportsCloning = computed(() => {
    const caps = engineStatus.value?.capabilities || {};
    return !!caps.clone_voice || (engineModelsInfo.value.cloning_models || []).length > 0;
});
const engineDaemon = computed(() => engineStatus.value?.daemon || { supported: false });
const engineIsAudioCpp = computed(() => !!engineStatus.value?.is_audio_cpp);
const engineCapabilities = computed(() => engineStatus.value?.capabilities || {});
const engineSupportsBindingVoices = computed(() => !!(engineCapabilities.value.upload_voice || engineCapabilities.value.delete_voice));
const engineInstalledModels = computed(() => {
    const installed = engineModelsInfo.value.installed || [];
    const models = engineModelsInfo.value.models || [];
    return Array.from(new Set([...(installed || []), ...(models || [])]));
});

async function refreshEngineInfo() {
    if (!isTtsActive.value) return;
    const [status, voicesInfo] = await Promise.all([
        voicesStore.getEngineStatus(),
        voicesStore.getEngineVoices(engineActiveModel.value || null),
    ]);
    engineStatus.value = status;
    engineVoices.value = voicesInfo?.voices || [];
    // Preset voice is only meaningful when the model advertises voices and the
    // user isn't in cloning mode.
    if (!engineVoices.value.includes(enginePresetVoice.value)) {
        enginePresetVoice.value = '';
    }
    // Adopt the binding's currently loaded model when we have none selected.
    if (!engineActiveModel.value) {
        const loaded = status?.loaded_models || [];
        if (loaded.length) engineActiveModel.value = loaded[0];
    }
}

async function refreshEnginePanelDetails() {
    if (!engineStatus.value?.available) return;
    engineBusy.value = true;
    try {
        const [models, devices] = await Promise.all([
            voicesStore.getEngineModels(true),
            voicesStore.getEngineDevices(),
        ]);
        engineModelsInfo.value = models || { models: [], installed: [], zoo: [] };
        engineDevices.value = devices || { supported: false, devices: {} };
        // Refresh preset voices scoped to the adopted active model.
        await refreshEngineInfo();
    } finally {
        engineBusy.value = false;
    }
}

function toggleEnginePanel() {
    enginePanelOpen.value = !enginePanelOpen.value;
    if (enginePanelOpen.value) refreshEnginePanelDetails();
}

async function handleEngineStartDaemon() {
    engineBusy.value = true;
    try {
        await voicesStore.startEngineDaemon();
        await refreshEngineInfo();
    } finally {
        engineBusy.value = false;
    }
}

async function handleEngineStopDaemon() {
    engineBusy.value = true;
    try {
        await voicesStore.stopEngineDaemon();
        await refreshEngineInfo();
    } finally {
        engineBusy.value = false;
    }
}

async function handleEngineCheckRuntime() {
    engineBusy.value = true;
    try {
        const result = await voicesStore.checkEngineRuntime();
        if (result?.supported) {
            uiStore.addNotification(
                result.ok ? 'Audio runtime is installed and ready.' : 'Audio runtime is missing — install it from this panel.',
                result.ok ? 'success' : 'warning'
            );
        } else {
            uiStore.addNotification('This TTS binding does not expose a local runtime check.', 'info');
        }
        await refreshEngineInfo();
    } finally {
        engineBusy.value = false;
    }
}

async function handleEngineInstallRuntime() {
    engineBusy.value = true;
    try {
        await voicesStore.installEngineRuntime();
        await refreshEngineInfo();
    } catch (_) { /* notification already shown by the store */ } finally {
        engineBusy.value = false;
    }
}

async function handleEngineInstallModel(modelEntry) {
    engineBusy.value = true;
    try {
        await voicesStore.installEngineModel({
            model: modelEntry?.id || modelEntry?.model || null,
            index: modelEntry?.index ?? null,
        });
        await refreshEnginePanelDetails();
    } catch (_) { /* store shows the notification */ } finally {
        engineBusy.value = false;
    }
}

async function handleEngineApplyDevice() {
    engineBusy.value = true;
    try {
        await voicesStore.setEngineDevice({
            backend: engineDeviceSelection.value.backend || null,
            device: engineDeviceSelection.value.device === '' ? null : Number(engineDeviceSelection.value.device),
            threads: engineDeviceSelection.value.threads === null || engineDeviceSelection.value.threads === ''
                ? null : Number(engineDeviceSelection.value.threads),
        });
        await refreshEngineInfo();
    } catch (_) { /* store shows the notification */ } finally {
        engineBusy.value = false;
    }
}

// --- Binding-contract controls (docs §1.2/§1.3) ---------------------------
async function handleEngineSetVoice() {
    if (!enginePresetVoice.value) {
        uiStore.addNotification('Choose a preset voice first.', 'warning');
        return;
    }
    engineSetVoiceBusy.value = true;
    try {
        const result = await voicesStore.setEngineVoice(enginePresetVoice.value);
        // The set_voice command can refresh the catalogue via its outputs block.
        const optionsBlock = Array.isArray(result?.outputs)
            ? result.outputs.find(o => o && o.type === 'options' && Array.isArray(o.options))
            : null;
        if (optionsBlock) {
            const values = optionsBlock.options.map(o => o.value).filter(Boolean);
            if (values.length) engineVoices.value = values;
            enginePresetVoice.value = optionsBlock.selected || enginePresetVoice.value;
        }
        if (result?.status !== false) {
            uiStore.addNotification(`Default engine voice set to "${enginePresetVoice.value}".`, 'success');
        }
    } finally {
        engineSetVoiceBusy.value = false;
    }
}

function triggerEngineVoiceUpload() {
    engineVoiceUploadInput.value?.click();
}

function handleEngineVoiceFileChange(event) {
    const file = event.target.files?.[0] || null;
    engineVoiceUploadFile.value = file;
    if (file && !engineVoiceUploadName.value.trim()) {
        engineVoiceUploadName.value = file.name.replace(/\.[^.]+$/, '');
    }
    event.target.value = '';
}

async function handleEngineUploadVoice() {
    const name = engineVoiceUploadName.value.trim();
    if (!name || !engineVoiceUploadFile.value) {
        uiStore.addNotification('Provide a voice name and a reference clip.', 'warning');
        return;
    }
    engineBusy.value = true;
    try {
        const formData = new FormData();
        formData.append('name', name);
        formData.append('file', engineVoiceUploadFile.value);
        await voicesStore.uploadEngineVoice(formData);
        engineVoiceUploadName.value = '';
        engineVoiceUploadFile.value = null;
        await refreshEngineInfo();
    } catch (_) { /* store shows the notification */ } finally {
        engineBusy.value = false;
    }
}

async function handleEngineDeleteVoice(name) {
    if (!name) return;
    engineBusy.value = true;
    try {
        await voicesStore.deleteEngineVoice(name);
        await refreshEngineInfo();
    } catch (_) { /* store shows the notification */ } finally {
        engineBusy.value = false;
    }
}

async function handleEngineUnloadModel() {
    engineBusy.value = true;
    try {
        await voicesStore.unloadEngineModel(engineActiveModel.value || null);
        await refreshEngineInfo();
    } catch (_) { /* store shows the notification */ } finally {
        engineBusy.value = false;
    }
}

// --- Mode 2: Voice Cloning Library State ---
const selectedVoiceId = ref(null);
const isAddFormVisible = ref(false);
const newVoiceForm = ref({ alias: '', language: 'en', file: null });
const isSubmittingNew = ref(false);
const isRecording = ref(false);
const mediaRecorder = ref(null);
const audioChunks = ref([]);
const recordedAudioUrl = ref(null);
const recordedAudioBlob = ref(null);

const selectedVoice = computed(() => {
    if (!selectedVoiceId.value) return null;
    return voices.value.find(v => v.id === selectedVoiceId.value);
});

// --- Mode 3: STT Transcription State ---
const isRecordingForStt = ref(false);
const isTranscribing = ref(false);
const transcribedText = ref('');
const sttMediaRecorder = ref(null);
const sttAudioChunks = ref([]);

// --- Mode 4: Speech-to-Speech Translation State ---
const isRecordingForS2S = ref(false);
const isProcessingS2S = ref(false);
const s2sSourceAudioBlob = ref(null);
const s2sSourceAudioUrl = ref(null);
const s2sTargetLanguage = ref('en');
const s2sSelectedVoiceId = ref('');
const s2sTranslateText = ref(true);
const s2sResult = ref(null);
const s2sMediaRecorder = ref(null);
const s2sAudioChunks = ref([]);

// Single source of truth: mirror the persisted `active_voice_id` into the
// synthesis and s2s selectors. This is what fixes the "selected Aristotle but
// still displaying Architect Pro" mismatch — the previous code initialized the
// selector once at setup time and never re-synced when the store updated the
// user's selection, so the select remained stale until a full page reload.
watch(
    () => user.value?.active_voice_id,
    (newVoiceId) => {
        if (!newVoiceId) return;
        synthSelectedVoiceId.value = newVoiceId;
        if (!s2sSelectedVoiceId.value) {
            s2sSelectedVoiceId.value = newVoiceId;
        }
    },
    { immediate: true }
);

// Keep the active mode valid for the current bindings. Runs immediately and
// whenever the user's TTS/STT bindings change (e.g. after configuring them),
// so the viewport never sits on a mode the install cannot render.
watch(
    availableModes,
    (modes) => {
        if (modes.length === 0) return;
        if (!modes.includes(activeMode.value)) {
            activeMode.value = modes[0];
        }
    },
    { immediate: true }
);

const availableLanguages = [
    { code: 'en', name: 'English' },
    { code: 'fr', name: 'French' },
    { code: 'es', name: 'Spanish' },
    { code: 'de', name: 'German' },
    { code: 'it', name: 'Italian' },
    { code: 'pt', name: 'Portuguese' },
    { code: 'zh', name: 'Chinese' },
    { code: 'ja', name: 'Japanese' },
    { code: 'ko', name: 'Korean' },
    { code: 'ru', name: 'Russian' },
    { code: 'ar', name: 'Arabic' }
];

async function handleGenerateSpeech() {
    if (!synthText.value.trim()) {
        uiStore.addNotification('Please enter text to synthesize.', 'warning');
        return;
    }

    isSynthesizing.value = true;
    synthAudioB64.value = null;
    synthAudioUrl.value = null;

    try {
        const useCloning = engineCloningMode.value && !!synthSelectedVoiceId.value;
        const payload = {
            text: synthText.value.trim(),
            voice_id: synthSelectedVoiceId.value || null,
            preset_voice: (!useCloning && enginePresetVoice.value) ? enginePresetVoice.value : null,
            use_reference: useCloning ? true : null,
            reference_text: useCloning && engineReferenceText.value.trim() ? engineReferenceText.value.trim() : null,
            model: engineActiveModel.value || null,
            language: synthLanguage.value || 'en',
            speed: synthSpeed.value,
            instructions: synthInstructions.value.trim() || null,
            response_format: synthResponseFormat.value || null,
        };

        const result = await voicesStore.synthesizeSpeech(payload);
        if (result && result.audio_b64) {
            synthAudioB64.value = result.audio_b64;
            synthAudioUrl.value = `data:audio/wav;base64,${result.audio_b64}`;
            uiStore.addNotification('Speech generated successfully!', 'success');
        }
    } finally {
        isSynthesizing.value = false;
    }
}

function downloadSynthesizedAudio() {
    if (!synthAudioB64.value) return;
    const byteChars = atob(synthAudioB64.value);
    const byteNumbers = new Array(byteChars.length);
    for (let i = 0; i < byteChars.length; i++) {
        byteNumbers[i] = byteChars.charCodeAt(i);
    }
    const byteArray = new Uint8Array(byteNumbers);
    const blob = new Blob([byteArray], { type: 'audio/wav' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `speech_synthesis_${Date.now()}.wav`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

// --- Voice Library CRUD & Methods ---
function showAddForm() {
    selectedVoiceId.value = null;
    isAddFormVisible.value = true;
    newVoiceForm.value = { alias: '', language: 'en', file: null };
    recordedAudioUrl.value = null;
    recordedAudioBlob.value = null;
}

function cancelAddForm() {
    isAddFormVisible.value = false;
    stopRecording();
}

function handleNewFileChange(event) {
    const f = event.target.files[0];
    if (f) {
        newVoiceForm.value.file = f;
        recordedAudioUrl.value = URL.createObjectURL(f);
        recordedAudioBlob.value = f;
    }
}

async function startRecording() {
    if (navigator.mediaDevices?.getUserMedia) {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            mediaRecorder.value = new MediaRecorder(stream);
            audioChunks.value = [];
            mediaRecorder.value.ondataavailable = e => audioChunks.value.push(e.data);
            mediaRecorder.value.onstop = () => {
                recordedAudioBlob.value = new Blob(audioChunks.value, { type: 'audio/wav' });
                recordedAudioUrl.value = URL.createObjectURL(recordedAudioBlob.value);
            };
            mediaRecorder.value.start();
            isRecording.value = true;
        } catch (err) {
            uiStore.addNotification('Microphone access denied.', 'error');
        }
    }
}

function stopRecording() {
    if (mediaRecorder.value && isRecording.value) {
        mediaRecorder.value.stop();
        isRecording.value = false;
    }
}

async function handleAddNewVoice() {
    isSubmittingNew.value = true;
    try {
        const fileToUpload = newVoiceForm.value.file || recordedAudioBlob.value;
        if (!fileToUpload) {
            uiStore.addNotification('An audio reference file or microphone recording is required.', 'warning');
            return;
        }
        const formData = new FormData();
        formData.append('alias', newVoiceForm.value.alias);
        formData.append('language', newVoiceForm.value.language);
        formData.append('file', fileToUpload, "recorded_voice.wav");

        const newVoice = await voicesStore.uploadVoice(formData);
        if (newVoice) {
            cancelAddForm();
            selectVoice(newVoice.id);
        }
    } finally {
        isSubmittingNew.value = false;
    }
}

function selectVoice(voiceId) {
    isAddFormVisible.value = false;
    selectedVoiceId.value = voiceId;
    activeMode.value = 'library';
}


// --- STT Methods ---
async function startSttRecording() {
    if (navigator.mediaDevices?.getUserMedia) {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            sttMediaRecorder.value = new MediaRecorder(stream);
            sttAudioChunks.value = [];
            sttMediaRecorder.value.ondataavailable = e => sttAudioChunks.value.push(e.data);
            sttMediaRecorder.value.onstop = async () => {
                isTranscribing.value = true;
                transcribedText.value = '';
                const audioBlob = new Blob(sttAudioChunks.value, { type: 'audio/wav' });
                try {
                    const text = await discussionsStore.transcribeAudio(audioBlob);
                    transcribedText.value = text;
                } finally {
                    isTranscribing.value = false;
                }
            };
            sttMediaRecorder.value.start();
            isRecordingForStt.value = true;
        } catch (err) {
            uiStore.addNotification('Microphone access denied.', 'error');
        }
    }
}

function stopSttRecording() {
    if (sttMediaRecorder.value && isRecordingForStt.value) {
        sttMediaRecorder.value.stop();
        isRecordingForStt.value = false;
    }
}

function toggleSttRecording() {
    if (isRecordingForStt.value) stopSttRecording();
    else startSttRecording();
}

async function handleSttFileUpload(event) {
    const file = event.target.files[0];
    if (!file) return;
    isTranscribing.value = true;
    transcribedText.value = '';
    try {
        const text = await discussionsStore.transcribeAudio(file);
        transcribedText.value = text;
    } finally {
        isTranscribing.value = false;
        event.target.value = '';
    }
}

function copyTranscription() {
    if (transcribedText.value) {
        navigator.clipboard.writeText(transcribedText.value);
        uiStore.addNotification('Transcription copied!', 'success');
    }
}

// --- Audio-to-Audio Translation Methods ---
async function startS2SRecording() {
    if (navigator.mediaDevices?.getUserMedia) {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            s2sMediaRecorder.value = new MediaRecorder(stream);
            s2sAudioChunks.value = [];
            s2sMediaRecorder.value.ondataavailable = e => s2sAudioChunks.value.push(e.data);
            s2sMediaRecorder.value.onstop = () => {
                s2sSourceAudioBlob.value = new Blob(s2sAudioChunks.value, { type: 'audio/wav' });
                s2sSourceAudioUrl.value = URL.createObjectURL(s2sSourceAudioBlob.value);
            };
            s2sMediaRecorder.value.start();
            isRecordingForS2S.value = true;
        } catch (err) {
            uiStore.addNotification('Microphone access denied.', 'error');
        }
    }
}

function stopS2SRecording() {
    if (s2sMediaRecorder.value && isRecordingForS2S.value) {
        s2sMediaRecorder.value.stop();
        isRecordingForS2S.value = false;
    }
}

function toggleS2SRecording() {
    if (isRecordingForS2S.value) stopS2SRecording();
    else startS2SRecording();
}

function handleS2SFileUpload(event) {
    const file = event.target.files[0];
    if (!file) return;
    s2sSourceAudioBlob.value = file;
    s2sSourceAudioUrl.value = URL.createObjectURL(file);
    event.target.value = '';
}

async function executeAudioToAudio() {
    if (!s2sSourceAudioBlob.value) {
        uiStore.addNotification('Please record speech or upload an audio file.', 'warning');
        return;
    }
    isProcessingS2S.value = true;
    s2sResult.value = null;

    try {
        const formData = new FormData();
        formData.append('file', s2sSourceAudioBlob.value, 'speech_input.wav');
        if (s2sSelectedVoiceId.value) formData.append('voice_id', s2sSelectedVoiceId.value);
        formData.append('target_language', s2sTargetLanguage.value);
        formData.append('translate', s2sTranslateText.value ? 'true' : 'false');

        const result = await voicesStore.audioToAudioTranslate(formData);
        s2sResult.value = result;
        uiStore.addNotification('Speech translation and re-synthesis complete!', 'success');
    } catch (e) {
        console.error(e);
    } finally {
        isProcessingS2S.value = false;
    }
}

// Sidebar interactions land here through the shared query/events: selecting a
// voice profile pushes ?voiceId=…, and the "New" button dispatches
// lollms:new-voice-profile. Both simply drive the workbench's own state.
function openVoiceFromQuery() {
    const voiceId = route.query.voiceId;
    if (typeof voiceId === 'string' && voiceId) {
        selectVoice(voiceId);
    }
}

function handleNewVoiceProfileEvent() {
    activeMode.value = 'library';
    showAddForm();
}

watch(() => route.query.voiceId, openVoiceFromQuery);

onMounted(() => {
    voicesStore.fetchVoices();
    voicesStore.fetchVoiceProjects();
    dataStore.fetchAvailableTtsModels();
    dataStore.fetchAvailableSttModels();
    openVoiceFromQuery();
    refreshEngineInfo();
    window.addEventListener('lollms:new-voice-profile', handleNewVoiceProfileEvent);
});

// Refresh preset voices whenever the TTS engine changes and the generator is
// the active view (e.g. after the user configures a download in settings).
watch(
    () => user.value?.tts_binding_model_name,
    () => { if (activeMode.value === 'generator') refreshEngineInfo(); }
);

onUnmounted(() => {
    window.removeEventListener('lollms:new-voice-profile', handleNewVoiceProfileEvent);
});
</script>

<template>
    <PageViewLayout title="Voices Studio" :title-icon="IconMicrophone" :show-sidebar="false">
        <!-- MAIN VIEWPORT (full width — the list lives in the global sidebar) -->
        <template #main>
            <!-- Mode 0: Fallback -->
            <div v-if="hasNeither" class="h-full flex flex-col items-center justify-center text-center p-8">
                <div class="w-20 h-20 bg-gray-100 dark:bg-gray-800 rounded-3xl flex items-center justify-center mb-6 text-gray-400">
                    <IconMicrophone class="w-10 h-10" />
                </div>
                <h2 class="text-2xl font-black text-gray-900 dark:text-white uppercase tracking-tight mb-2">Voices Studio Inactive</h2>
                <p class="text-sm text-gray-500 max-w-md mb-8">
                    To use Text-to-Speech synthesis or transcription, configure an active <strong>TTS</strong> or <strong>STT</strong> binding in settings.
                </p>
                <router-link to="/settings" class="btn btn-primary px-8 py-3 rounded-2xl shadow-xl">
                    Configure Voice Bindings
                </router-link>
            </div>

            <!-- Mode 1: TTS SPEECH GENERATION STUDIO -->
            <div v-else-if="activeMode === 'generator' && isTtsActive" class="p-6 h-full overflow-y-auto custom-scrollbar">
                <div class="max-w-4xl mx-auto space-y-6">
                    <div class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-6">
                        <div class="flex items-center justify-between border-b dark:border-gray-700 pb-4">
                            <div>
                                <h3 class="text-xl font-black text-gray-900 dark:text-white flex items-center gap-2">
                                    <IconSpeakerWave class="w-6 h-6 text-blue-500" />
                                    <span>Neural Text-to-Speech Console</span>
                                </h3>
                                <p class="text-xs text-gray-500 mt-0.5">Synthesize natural speech from text using your active TTS binding and custom cloned voice profiles.</p>
                            </div>
                            <div class="flex items-center gap-2">
                                <span class="text-xs font-bold text-gray-400 font-mono">Engine: {{ user?.tts_binding_model_name || 'Active Binding' }}</span>
                                <button
                                    v-if="engineStatus?.available"
                                    @click="toggleEnginePanel"
                                    class="btn btn-secondary btn-xs"
                                    :title="enginePanelOpen ? 'Hide engine panel' : 'Show engine capabilities'"
                                >
                                    {{ enginePanelOpen ? 'Hide Engine' : 'Engine' }}
                                </button>
                            </div>
                        </div>

                        <!-- Collapsible Engine Capabilities Panel -->
                        <div v-if="engineStatus?.available" class="border border-gray-200 dark:border-gray-700 rounded-2xl overflow-hidden">
                            <button @click="toggleEnginePanel" class="w-full flex items-center justify-between px-4 py-3 bg-gray-50 dark:bg-gray-900/40 text-left">
                                <span class="text-xs font-black uppercase tracking-wider text-gray-600 dark:text-gray-300 flex items-center gap-2">
                                    <span>{{ engineStatus?.binding || 'Audio Engine' }}</span>
                                    <span v-if="engineDaemon.supported" class="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase" :class="engineDaemon.running ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300' : 'bg-gray-200 text-gray-600 dark:bg-gray-700 dark:text-gray-300'">
                                        {{ engineDaemon.running ? 'Daemon running' : 'Daemon stopped' }}<span v-if="engineDaemon.port"> :{{ engineDaemon.port }}</span>
                                    </span>
                                </span>
                                <span class="text-xs text-gray-400">{{ enginePanelOpen ? '▲' : '▼' }}</span>
                            </button>

                            <div v-if="enginePanelOpen" class="p-4 space-y-4 border-t dark:border-gray-700 animate-in fade-in">
                                <!-- Resource contract: loaded models, unload, runtime -->
                                <div class="flex flex-wrap items-center gap-2">
                                    <template v-if="engineDaemon.supported">
                                        <button @click="handleEngineStartDaemon" :disabled="engineBusy" class="btn btn-secondary btn-xs">Attach / Start Daemon</button>
                                        <button @click="handleEngineStopDaemon" :disabled="engineBusy" class="btn btn-secondary btn-xs">Stop Daemon</button>
                                    </template>
                                    <button
                                        v-if="(engineStatus?.capabilities?.unload_model || engineStatus?.capabilities?.release_resources) && (engineStatus?.has_active_resources || engineStatus?.model_loaded)"
                                        @click="handleEngineUnloadModel"
                                        :disabled="engineBusy"
                                        class="btn btn-secondary btn-xs"
                                        title="Free the loaded model's memory (binding resource contract)"
                                    >Unload Model</button>
                                    <template v-if="engineCapabilities.check_installation">
                                        <button @click="handleEngineCheckRuntime" :disabled="engineBusy" class="btn btn-secondary btn-xs">Check Runtime</button>
                                        <button @click="handleEngineInstallRuntime" :disabled="engineBusy" class="btn btn-secondary btn-xs">Install Runtime</button>
                                    </template>
                                    <router-link to="/settings" class="btn btn-secondary btn-xs">Configure Binding</router-link>
                                </div>
                                <div v-if="(engineStatus?.loaded_models || []).length" class="text-[10px] text-gray-500 font-mono">
                                    Loaded: {{ engineStatus.loaded_models.join(', ') }}
                                </div>

                                <!-- Device pinning -->
                                <div v-if="engineDevices.supported" class="grid grid-cols-1 sm:grid-cols-4 gap-2 items-end">
                                    <div>
                                        <label class="block text-[10px] font-bold uppercase text-gray-500 mb-1">Backend</label>
                                        <input v-model="engineDeviceSelection.backend" type="text" placeholder="auto / cuda / vulkan" class="input-field text-xs w-full">
                                    </div>
                                    <div>
                                        <label class="block text-[10px] font-bold uppercase text-gray-500 mb-1">Device</label>
                                        <input v-model="engineDeviceSelection.device" type="number" placeholder="0" class="input-field text-xs w-full">
                                    </div>
                                    <div>
                                        <label class="block text-[10px] font-bold uppercase text-gray-500 mb-1">Threads</label>
                                        <input v-model="engineDeviceSelection.threads" type="number" placeholder="auto" class="input-field text-xs w-full">
                                    </div>
                                    <button @click="handleEngineApplyDevice" :disabled="engineBusy" class="btn btn-secondary btn-xs h-[34px]">Apply Device</button>
                                </div>

                                <!-- Engine voice selection (binding set_voice, profile-aware) -->
                                <div v-if="engineVoices.length" class="flex flex-wrap items-end gap-2">
                                    <div class="min-w-[200px]">
                                        <label class="block text-[10px] font-bold uppercase text-gray-500 mb-1">Engine default voice</label>
                                        <select v-model="enginePresetVoice" class="input-field text-xs w-full">
                                            <option value="">Model default</option>
                                            <option v-for="voice in engineVoices" :key="voice" :value="voice">{{ voice }}</option>
                                        </select>
                                    </div>
                                    <button @click="handleEngineSetVoice" :disabled="engineSetVoiceBusy || !enginePresetVoice" class="btn btn-secondary btn-xs h-[34px]">
                                        Set as default
                                    </button>
                                </div>

                                <!-- Binding-registered (custom/cloned) voices -->
                                <div v-if="engineSupportsBindingVoices" class="space-y-2">
                                    <span class="block text-[10px] font-bold uppercase text-gray-500">Engine registered voices</span>
                                    <div class="flex flex-wrap items-center gap-2">
                                        <input v-model="engineVoiceUploadName" type="text" placeholder="voice name" class="input-field text-xs flex-1 min-w-[140px]">
                                        <input ref="engineVoiceUploadInput" type="file" accept="audio/*,.wav,.mp3,.flac,.ogg" class="hidden" @change="handleEngineVoiceFileChange">
                                        <button @click="triggerEngineVoiceUpload" class="btn btn-secondary btn-xs">{{ engineVoiceUploadFile ? engineVoiceUploadFile.name : 'Choose clip' }}</button>
                                        <button v-if="engineCapabilities.upload_voice" @click="handleEngineUploadVoice" :disabled="engineBusy || !engineVoiceUploadName.trim() || !engineVoiceUploadFile" class="btn btn-primary btn-xs">Register voice</button>
                                    </div>
                                    <div v-if="engineVoices.length" class="flex flex-wrap gap-1.5">
                                        <span v-for="voice in engineVoices" :key="'reg-' + voice" class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-gray-100 dark:bg-gray-700 text-[10px] font-mono text-gray-700 dark:text-gray-200">
                                            {{ voice }}
                                            <button v-if="engineCapabilities.delete_voice" @click="handleEngineDeleteVoice(voice)" :disabled="engineBusy" class="text-red-500 hover:text-red-700" title="Remove from engine">✕</button>
                                        </span>
                                    </div>
                                </div>

                                <!-- Model zoo install -->
                                <div v-if="(engineModelsInfo.zoo || []).length" class="space-y-2">
                                    <span class="block text-[10px] font-bold uppercase text-gray-500">Model Zoo</span>
                                    <div class="max-h-48 overflow-y-auto custom-scrollbar space-y-1">
                                        <div v-for="entry in engineModelsInfo.zoo" :key="entry.id || entry.index" class="flex items-center justify-between gap-2 px-3 py-2 bg-gray-50 dark:bg-gray-900/40 rounded-lg">
                                            <div class="text-xs">
                                                <span class="font-bold text-gray-800 dark:text-gray-100">{{ entry.id || entry.name }}</span>
                                                <span v-if="entry.cloning" class="ml-1.5 px-1.5 py-0.5 rounded bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300 text-[9px] font-bold uppercase">cloning</span>
                                                <span v-if="entry.voices && entry.voices.length" class="ml-2 text-[10px] text-gray-400">{{ entry.voices.length }} voices</span>
                                            </div>
                                            <button @click="handleEngineInstallModel(entry)" :disabled="engineBusy" class="btn btn-secondary btn-xs shrink-0">Install</button>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>

                        <!-- Text Input Area -->
                        <div class="space-y-2">
                            <label class="block text-xs font-bold uppercase tracking-wider text-gray-500">Text to Synthesize</label>
                            <textarea 
                                v-model="synthText" 
                                rows="5" 
                                class="input-field w-full text-sm leading-relaxed" 
                                placeholder="Type or paste any text to convert to high-fidelity spoken audio..."
                            ></textarea>
                        </div>

                        <!-- Synthesis Modifiers -->
                        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 p-4 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700">
                            <div>
                                <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Voice Profile (Cloning Reference)</label>
                                <select v-model="synthSelectedVoiceId" class="input-field text-xs w-full">
                                    <option value="">Default AI Voice</option>
                                    <option v-for="v in voices" :key="v.id" :value="v.id">{{ v.alias }} ({{ v.language.toUpperCase() }})</option>
                                </select>
                            </div>

                            <div v-if="engineVoices.length">
                                <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Preset Voice ({{ engineVoices.length }})</label>
                                <select v-model="enginePresetVoice" class="input-field text-xs w-full" :disabled="engineCloningMode && !!synthSelectedVoiceId">
                                    <option value="">Model default</option>
                                    <option v-for="voice in engineVoices" :key="voice" :value="voice">{{ voice }}</option>
                                </select>
                            </div>

                            <div>
                                <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Language</label>
                                <select v-model="synthLanguage" class="input-field text-xs w-full">
                                    <option v-for="l in availableLanguages" :key="l.code" :value="l.code">{{ l.name }} ({{ l.code }})</option>
                                </select>
                            </div>

                            <div class="space-y-1">
                                <div class="flex justify-between text-xs font-bold">
                                    <span>Speech Cadence</span>
                                    <span class="font-mono text-blue-500">{{ synthSpeed.toFixed(2) }}x</span>
                                </div>
                                <input type="range" v-model.number="synthSpeed" min="0.5" max="2.0" step="0.05" class="w-full h-1.5 bg-gray-200 dark:bg-gray-700 rounded-lg appearance-none cursor-pointer accent-blue-500">
                            </div>

                            <div v-if="engineInstalledModels.length">
                                <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Model</label>
                                <select v-model="engineActiveModel" class="input-field text-xs w-full">
                                    <option value="">Binding default</option>
                                    <option v-for="m in engineInstalledModels" :key="m" :value="m">{{ m }}</option>
                                </select>
                            </div>

                            <div v-if="engineCapabilities.stream || engineCapabilities.generate_audio" class="sm:col-span-2 lg:col-span-2">
                                <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Voice instructions (voice design / tone)</label>
                                <input v-model="synthInstructions" type="text" class="input-field text-xs w-full" placeholder="e.g. Speak calmly with a warm, friendly tone">
                            </div>

                            <div>
                                <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Audio Format</label>
                                <select v-model="synthResponseFormat" class="input-field text-xs w-full">
                                    <option value="">Binding default</option>
                                    <option value="wav">wav</option>
                                    <option value="mp3">mp3</option>
                                    <option value="opus">opus</option>
                                    <option value="flac">flac</option>
                                </select>
                            </div>
                        </div>

                        <!-- Voice cloning options -->
                        <div v-if="engineSupportsCloning" class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 space-y-3">
                            <label class="flex items-center gap-2 text-xs font-bold text-gray-700 dark:text-gray-300">
                                <input type="checkbox" v-model="engineCloningMode" class="h-4 w-4 rounded text-blue-600 focus:ring-blue-500" :disabled="!synthSelectedVoiceId">
                                <span>Clone the selected voice profile (zero-shot reference)</span>
                            </label>
                            <p v-if="!synthSelectedVoiceId" class="text-[10px] text-gray-400 italic">Select a voice profile above to enable cloning.</p>
                            <div v-if="engineCloningMode && synthSelectedVoiceId">
                                <label class="block text-[10px] font-bold uppercase text-gray-500 mb-1">Reference Transcript (optional, improves cloning)</label>
                                <input v-model="engineReferenceText" type="text" class="input-field text-xs w-full" placeholder="Exact words spoken in the reference clip">
                            </div>
                        </div>

                        <!-- Generate Action Button -->
                        <div class="flex justify-end items-center gap-3">
                            <button @click="handleGenerateSpeech" :disabled="isSynthesizing || !synthText.trim()" class="btn btn-primary px-8 py-3 rounded-2xl shadow-lg flex items-center gap-2">
                                <IconAnimateSpin v-if="isSynthesizing" class="w-5 h-5 animate-spin" />
                                <IconSparkles v-else class="w-5 h-5" />
                                <span>{{ isSynthesizing ? 'Synthesizing Speech...' : 'Generate Spoken Audio' }}</span>
                            </button>
                        </div>

                        <!-- Audio Output Preview Player -->
                        <div v-if="synthAudioUrl" class="p-5 bg-blue-50/50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-900/40 rounded-2xl space-y-3 animate-in fade-in">
                            <div class="flex items-center justify-between">
                                <span class="text-xs font-black uppercase tracking-wider text-blue-600 dark:text-blue-400 flex items-center gap-2">
                                    <IconCheckCircle class="w-4 h-4 text-emerald-500" />
                                    <span>Generated Spoken Audio</span>
                                </span>
                                <button @click="downloadSynthesizedAudio" class="btn btn-secondary btn-xs flex items-center gap-1.5">
                                    <IconArrowDownTray class="w-3.5 h-3.5" />
                                    <span>Download .wav</span>
                                </button>
                            </div>
                            <audio :src="synthAudioUrl" controls class="w-full h-10 rounded-xl" autoplay></audio>
                        </div>
                    </div>
                </div>
            </div>

            <!-- Mode 2: VOICE CLONING & CUSTOM PROFILES LIBRARY -->
            <div v-else-if="activeMode === 'library' && isTtsActive" class="h-full flex flex-col overflow-hidden">
                <!-- Add New Voice Modal/Card -->
                <div v-if="isAddFormVisible" class="p-6 h-full overflow-y-auto">
                    <div class="bg-white dark:bg-gray-800 p-6 rounded-3xl border dark:border-gray-700 shadow-xl space-y-6 max-w-3xl mx-auto">
                        <div class="flex items-center justify-between border-b dark:border-gray-700 pb-3">
                            <h3 class="text-lg font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                <span>🎙️</span>
                                <span>Create New Voice Profile</span>
                            </h3>
                            <button @click="cancelAddForm" class="btn btn-secondary btn-xs">Cancel</button>
                        </div>
                        <form @submit.prevent="handleAddNewVoice" class="space-y-4">
                            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                                <div><label class="label">Voice Alias / Name</label><input type="text" v-model="newVoiceForm.alias" class="input-field mt-1" placeholder="e.g., British Narrator" required></div>
                                <div>
                                    <label class="label">Language</label>
                                    <select v-model="newVoiceForm.language" class="input-field mt-1">
                                        <option v-for="l in availableLanguages" :key="l.code" :value="l.code">{{ l.name }} ({{ l.code }})</option>
                                    </select>
                                </div>
                            </div>
                            <div class="p-4 bg-gray-50 dark:bg-gray-700/50 rounded-xl border dark:border-gray-600 space-y-3">
                                <h4 class="font-bold text-xs uppercase tracking-widest text-primary">Reference Voice Sample</h4>
                                <p class="text-xs text-gray-500">Upload 5-15 seconds of clean, noise-free speech for zero-shot neural cloning.</p>
                                <div class="flex flex-col sm:flex-row items-center gap-4 pt-1">
                                    <button type="button" @click="isRecording ? stopRecording() : startRecording()" class="btn btn-secondary w-full sm:w-auto" :class="{'bg-red-500 text-white hover:bg-red-600 animate-pulse': isRecording}">
                                        <IconStopCircle v-if="isRecording" class="w-4 h-4 mr-2" />
                                        <IconMicrophone v-else class="w-4 h-4 mr-2" />
                                        {{ isRecording ? 'Stop Recording' : 'Record from Mic' }}
                                    </button>
                                    <span class="text-xs font-bold text-gray-400 uppercase">OR</span>
                                    <input type="file" @change="handleNewFileChange" class="input-field-file text-xs" accept="audio/*,.wav,.mp3,.ogg">
                                </div>
                                <div v-if="recordedAudioUrl" class="mt-3 p-3 bg-white dark:bg-gray-800 rounded-xl border dark:border-gray-600">
                                    <audio :src="recordedAudioUrl" controls class="w-full h-8"></audio>
                                </div>
                            </div>
                            <div class="flex justify-end gap-3 pt-2">
                                <button type="button" @click="cancelAddForm" class="btn btn-secondary">Cancel</button>
                                <button type="submit" class="btn btn-primary" :disabled="isSubmittingNew || isRecording">
                                    <IconAnimateSpin v-if="isSubmittingNew" class="w-4 h-4 mr-2 animate-spin" />
                                    <span>{{ isSubmittingNew ? 'Saving...' : 'Save Voice Profile' }}</span>
                                </button>
                            </div>
                        </form>
                    </div>
                </div>

                <!-- Active Voice Inspector / Waveform Editor -->
                <VoiceEditor v-else-if="selectedVoice" :key="selectedVoice.id" :voice-id="selectedVoice.id" :voice-data="selectedVoice" @updated="voicesStore.fetchVoices" />

                <!-- Empty Voice Prompt -->
                <div v-else class="h-full flex flex-col items-center justify-center text-center p-8">
                    <div class="w-16 h-16 bg-blue-50 dark:bg-blue-900/30 text-blue-500 rounded-2xl flex items-center justify-center mb-4">
                        <IconSpeakerWave class="w-8 h-8" />
                    </div>
                    <h3 class="text-lg font-bold text-gray-900 dark:text-white uppercase tracking-tight">Voice Cloning Library</h3>
                    <p class="text-xs text-gray-500 max-w-sm mt-1 mb-6">
                        Select a voice profile from the sidebar to inspect waveforms and customize pitch, speed, and reverb.
                    </p>
                    <button @click="showAddForm" class="btn btn-primary btn-sm flex items-center gap-2">
                        <IconPlus class="w-4 h-4" />
                        <span>Create New Voice</span>
                    </button>
                </div>
            </div>

            <!-- Mode 3: STT TRANSCRIPTION STUDIO -->
            <div v-else-if="activeMode === 'stt' && isSttActive" class="p-6 h-full overflow-y-auto custom-scrollbar">
                <div class="max-w-4xl mx-auto space-y-6">
                    <div class="bg-white dark:bg-gray-800 p-6 rounded-3xl border dark:border-gray-700 shadow-md space-y-4">
                        <div class="flex items-center justify-between border-b dark:border-gray-700 pb-3">
                            <div>
                                <h3 class="text-lg font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                    <IconMicrophone class="w-5 h-5 text-teal-500" />
                                    <span>Speech-to-Text Transcription</span>
                                </h3>
                                <p class="text-xs text-gray-500">Record from your microphone or upload audio files to transcribe speech to text.</p>
                            </div>
                        </div>

                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div class="p-5 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 flex flex-col items-center justify-center text-center space-y-3">
                                <span class="text-xs font-bold uppercase tracking-wider text-gray-400">Microphone Input</span>
                                <button @click="toggleSttRecording" class="btn btn-sm w-full py-2.5 flex items-center justify-center gap-2" :class="isRecordingForStt ? 'btn-danger animate-pulse' : 'btn-primary'" :disabled="isTranscribing">
                                    <IconStopCircle v-if="isRecordingForStt" class="w-4 h-4" />
                                    <IconMicrophone v-else class="w-4 h-4" />
                                    <span>{{ isRecordingForStt ? 'Stop & Transcribe' : 'Start Recording' }}</span>
                                </button>
                                <span v-if="isRecordingForStt" class="text-[10px] text-red-500 font-bold uppercase tracking-widest animate-pulse">Recording audio stream...</span>
                            </div>

                            <div class="p-5 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 flex flex-col items-center justify-center text-center space-y-3">
                                <span class="text-xs font-bold uppercase tracking-wider text-gray-400">Upload Audio File</span>
                                <label class="btn btn-secondary btn-sm w-full py-2.5 flex items-center justify-center gap-2 cursor-pointer" :class="{'opacity-50 pointer-events-none': isTranscribing}">
                                    <IconArrowUpTray class="w-4 h-4" />
                                    <span>Select Audio File</span>
                                    <input type="file" @change="handleSttFileUpload" class="hidden" accept="audio/*,.wav,.mp3,.ogg,.m4a">
                                </label>
                                <span class="text-[10px] text-gray-400">Supports WAV, MP3, OGG, M4A</span>
                            </div>
                        </div>

                        <div v-if="isTranscribing" class="p-6 bg-teal-50/50 dark:bg-teal-900/20 rounded-xl border border-teal-100 dark:border-teal-900/40 text-center space-y-2 animate-in fade-in">
                            <IconAnimateSpin class="w-8 h-8 text-teal-500 animate-spin mx-auto" />
                            <p class="text-xs font-bold text-teal-600 dark:text-teal-400 uppercase tracking-widest">Neural Transcription in progress...</p>
                        </div>

                        <div v-if="transcribedText" class="space-y-3 pt-2 animate-in fade-in">
                            <div class="flex items-center justify-between">
                                <span class="text-xs font-black uppercase tracking-widest text-primary">Transcript Output</span>
                                <button @click="copyTranscription" class="btn btn-secondary btn-xs flex items-center gap-1.5">
                                    <IconCopy class="w-3.5 h-3.5" /> Copy Text
                                </button>
                            </div>
                            <textarea
                                v-model="transcribedText"
                                rows="10"
                                class="w-full p-4 bg-gray-50 dark:bg-gray-900 rounded-xl border dark:border-gray-700 text-sm leading-relaxed font-sans text-gray-800 dark:text-gray-200 resize-y focus:outline-none focus:ring-2 focus:ring-teal-500/40"
                                placeholder="Your editable transcript will appear here..."
                            ></textarea>
                            <p class="text-[10px] text-gray-400 italic">You can edit the transcript directly before copying or reusing it.</p>
                        </div>
                    </div>
                </div>
            </div>

            <!-- Mode 3b: MEETING MEMO (transcribe + editable + generate documents) -->
            <div v-else-if="activeMode === 'meeting' && isSttActive" class="h-full overflow-hidden">
                <MeetingMemo :project-id="activeVoiceProjectId" @project-created="handleProjectAutoCreated" />
            </div>

            <!-- Mode 3c: TEXT VISUALIZER (timestamped transcript → synced animated HTML) -->
            <div v-else-if="activeMode === 'visualizer' && isSttActive" class="h-full overflow-hidden">
                <TextVisualizer :project-id="activeVoiceProjectId" @project-created="handleProjectAutoCreated" />
            </div>

            <!-- Mode 4: AUDIO-TO-AUDIO TRANSLATION -->
            <div v-else-if="activeMode === 'translation' && canTranslate" class="p-6 h-full overflow-y-auto custom-scrollbar">
                <div class="max-w-4xl mx-auto space-y-6">
                    <div class="bg-white dark:bg-gray-800 p-6 rounded-3xl border dark:border-gray-700 shadow-md space-y-6">
                        <div class="border-b dark:border-gray-700 pb-3">
                            <h3 class="text-lg font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                <span class="text-xl">⚡</span>
                                <span>Speech-to-Speech Translation</span>
                            </h3>
                            <p class="text-xs text-gray-500">Record or upload speech to transcribe, translate, and synthesize back in real-time.</p>
                        </div>

                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-xl border dark:border-gray-700 text-center space-y-3">
                                <span class="text-xs font-bold uppercase tracking-wider text-gray-400">Step 1: Record Voice</span>
                                <button @click="toggleS2SRecording" class="btn btn-sm w-full py-2.5 flex items-center justify-center gap-2" :class="isRecordingForS2S ? 'btn-danger animate-pulse' : 'btn-primary'" :disabled="isProcessingS2S">
                                    <IconStopCircle v-if="isRecordingForS2S" class="w-4 h-4" />
                                    <IconMicrophone v-else class="w-4 h-4" />
                                    <span>{{ isRecordingForS2S ? 'Stop Recording' : 'Record Speech' }}</span>
                                </button>
                            </div>

                            <div class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-xl border dark:border-gray-700 text-center space-y-3">
                                <span class="text-xs font-bold uppercase tracking-wider text-gray-400">Step 1: Or Upload Audio</span>
                                <label class="btn btn-secondary btn-sm w-full py-2.5 flex items-center justify-center gap-2 cursor-pointer" :class="{'opacity-50 pointer-events-none': isProcessingS2S}">
                                    <IconArrowUpTray class="w-4 h-4" />
                                    <span>Select Audio</span>
                                    <input type="file" @change="handleS2SFileUpload" class="hidden" accept="audio/*,.wav,.mp3">
                                </label>
                            </div>
                        </div>

                        <div v-if="s2sSourceAudioUrl" class="p-3 bg-gray-50 dark:bg-gray-900/50 rounded-xl border dark:border-gray-700 space-y-1">
                            <span class="text-[10px] font-bold text-gray-400 uppercase">Input Audio</span>
                            <audio :src="s2sSourceAudioUrl" controls class="w-full h-8"></audio>
                        </div>

                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4 p-4 bg-gray-50 dark:bg-gray-900/50 rounded-xl border dark:border-gray-700">
                            <div>
                                <label class="label text-xs">Target Language</label>
                                <select v-model="s2sTargetLanguage" class="input-field mt-1 !text-xs">
                                    <option v-for="l in availableLanguages" :key="l.code" :value="l.code">{{ l.name }} ({{ l.code }})</option>
                                </select>
                            </div>
                            <div>
                                <label class="label text-xs">Target Cloned Voice</label>
                                <select v-model="s2sSelectedVoiceId" class="input-field mt-1 !text-xs">
                                    <option value="">Default AI Voice</option>
                                    <option v-for="v in voices" :key="v.id" :value="v.id">{{ v.alias }} ({{ v.language.toUpperCase() }})</option>
                                </select>
                            </div>
                            <div class="col-span-full flex items-center justify-between pt-2">
                                <span class="text-xs font-medium text-gray-700 dark:text-gray-300">Translate Text via Neural LLM (uncheck for pure voice conversion)</span>
                                <input type="checkbox" v-model="s2sTranslateText" class="h-4 w-4 rounded text-purple-600 focus:ring-purple-500">
                            </div>
                        </div>

                        <div class="flex justify-end">
                            <button @click="executeAudioToAudio" :disabled="isProcessingS2S || !s2sSourceAudioBlob" class="btn btn-primary px-8 py-3 rounded-xl shadow-lg flex items-center gap-2">
                                <IconAnimateSpin v-if="isProcessingS2S" class="w-5 h-5 animate-spin" />
                                <IconSparkles v-else class="w-5 h-5" />
                                <span>{{ isProcessingS2S ? 'Processing...' : 'Process Audio to Audio' }}</span>
                            </button>
                        </div>

                        <div v-if="s2sResult" class="space-y-4 pt-4 border-t dark:border-gray-700 animate-in fade-in">
                            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                <div class="p-3 bg-gray-50 dark:bg-gray-900 rounded-xl border dark:border-gray-700 space-y-1">
                                    <span class="text-[9px] font-black uppercase text-gray-400">Transcribed Original</span>
                                    <p class="text-xs text-gray-700 dark:text-gray-300">{{ s2sResult.source_text }}</p>
                                </div>
                                <div class="p-3 bg-purple-50 dark:bg-purple-950/20 rounded-xl border border-purple-200 dark:border-purple-900/40 space-y-1">
                                    <span class="text-[9px] font-black uppercase text-purple-600 dark:text-purple-400">Translated Speech Text ({{ s2sResult.target_language.toUpperCase() }})</span>
                                    <p class="text-xs font-bold text-gray-900 dark:text-white">{{ s2sResult.translated_text }}</p>
                                </div>
                            </div>

                            <div v-if="s2sResult.audio_b64" class="p-4 bg-emerald-50/50 dark:bg-emerald-950/20 border border-emerald-200 dark:border-emerald-900/40 rounded-xl space-y-3">
                                <span class="text-xs font-black uppercase tracking-wider text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5">
                                    <IconCheckCircle class="w-4 h-4" /> Synthesized Translated Audio Stream
                                </span>
                                <audio :src="`data:audio/wav;base64,${s2sResult.audio_b64}`" controls class="w-full h-10 rounded-xl"></audio>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </template>
    </PageViewLayout>
</template>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>
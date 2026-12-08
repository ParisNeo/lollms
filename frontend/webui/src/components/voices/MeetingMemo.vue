
<script setup>
import { ref, computed, watch, onUnmounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useDiscussionsStore } from '../../stores/discussions';
import { useVoicesStore } from '../../stores/voices';
import { useUiStore } from '../../stores/ui';
import { useVoiceTranscription } from '../../composables/useVoiceTranscription';
import apiClient from '../../services/api';

import IconMicrophone from '../../assets/icons/IconMicrophone.vue';
import IconStopCircle from '../../assets/icons/IconStopCircle.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconArrowUpTray from '../../assets/icons/IconArrowUpTray.vue';
import IconDocumentText from '../../assets/icons/IconDocumentText.vue';
import IconArrowDownTray from '../../assets/icons/IconArrowDownTray.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconSend from '../../assets/icons/IconSend.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';

const props = defineProps({
    // Selected meeting project, owned by the Voices Studio sidebar (the shared
    // project list lives there so every sub-app presents its items the same way).
    projectId: { type: String, default: null }
});
const emit = defineEmits(['project-created']);

const discussionsStore = useDiscussionsStore();
const voicesStore = useVoicesStore();
const uiStore = useUiStore();
const { activeDiscussionArtefacts, generationInProgress, currentDiscussionId } = storeToRefs(discussionsStore);

// Meeting projects are dedicated spaces via /api/voices-studio/projects tagged
// kind='meeting'. The LIST itself is rendered by the studio sidebar; this
// component only resolves the active project from the prop it is handed.
const { voiceProjects } = storeToRefs(voicesStore);
const meetingProjects = computed(() =>
    (voiceProjects.value || []).filter(p => p && p.kind === 'meeting')
);
const activeProjectId = computed(() => props.projectId || null);
const activeProject = computed(() =>
    meetingProjects.value.find(p => p.id === activeProjectId.value) || null
);

// Shared recording + async-STT controller (real live progress bar).
const {
    isRecording,
    recordedAudioBlob,
    recordedAudioUrl,
    toggleRecording: _toggleRecording,
    handleFileUpload: _handleFileUpload,
    reset: resetCapture,
    isTranscribing,
    progress: transcribeProgress,
    progressStage: transcribeStage,
    error: transcribeError,
    isBusy,
    transcript,
    segments: transcriptSegments,
    transcribe,
    stopTranscription,
} = useVoiceTranscription();

// --- Meeting-specific state ---
const enableDiarization = ref(false);
const voiceSampleFiles = ref([]);
const meetingTitle = ref('');
const memoLanguage = ref('auto');

const MEMO_LANGUAGES = [
    { code: 'auto', name: 'Auto-detect' },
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
    { code: 'ar', name: 'Arabic' },
    { code: 'nl', name: 'Dutch' },
    { code: 'tr', name: 'Turkish' },
    { code: 'hi', name: 'Hindi' }
];

// The meeting discussion currently loaded as the working project. Synchronised
// with the selected meeting project, created on demand when needed.
const meetingDiscussionId = ref(null);
const memoPrompt = ref('');
const isSending = ref(false);
const transcriptArtefactTitle = ref('');
const audioArtefactTitle = ref('');

const artefacts = computed(() => {
    if (!Array.isArray(activeDiscussionArtefacts.value)) return [];
    const latest = {};
    activeDiscussionArtefacts.value.forEach(art => {
        if (!latest[art.title] || (art.version || 1) > (latest[art.title].version || 1)) {
            latest[art.title] = art;
        }
    });
    return Object.values(latest).sort(
        (a, b) => new Date(b.updated_at || 0) - new Date(a.updated_at || 0)
    );
});

const hasTranscript = computed(() => transcript.value.trim().length > 0);

function audioExtensionForBlob(blobOrFile) {
    const type = (blobOrFile && blobOrFile.type || '').toLowerCase();
    if (type.includes('webm')) return 'webm';
    if (type.includes('ogg')) return 'ogg';
    if (type.includes('mp4') || type.includes('m4a') || type.includes('aac')) return 'm4a';
    if (type.includes('mpeg') || type.includes('mp3')) return 'mp3';
    if (type.includes('wav')) return 'wav';
    const name = blobOrFile && blobOrFile.name;
    if (name && name.includes('.')) {
        const ext = name.split('.').pop().toLowerCase();
        if (['webm', 'ogg', 'm4a', 'mp3', 'wav'].includes(ext)) return ext;
    }
    return 'webm';
}

const QUICK_FORMATS = [
    { label: 'Markdown', ext: 'md' },
    { label: 'Word', ext: 'docx' },
    { label: 'Excel', ext: 'xlsx' },
    { label: 'PowerPoint', ext: 'pptx' },
    { label: 'PDF', ext: 'pdf' }
];

// --- Active project synchronisation (the sidebar owns the project LIST) ---
/**
 * Load the workspace for a project id handed down by the studio sidebar:
 * select its discussion, then restore the persisted editable transcript.
 */
async function openProject(projectId) {
    if (!projectId) return;
    const project = meetingProjects.value.find(p => p.id === projectId);
    meetingDiscussionId.value = projectId;
    meetingTitle.value = project?.title || meetingTitle.value || '';
    resetCaptureState();
    try {
        await discussionsStore.selectDiscussion(projectId);
    } catch (e) {
        console.warn('Could not load the meeting workspace:', e);
    }
    await restorePersistedTranscript(projectId);
}

// React to the sidebar selection (including resets to null).
watch(
    () => props.projectId,
    (newId, oldId) => {
        if (newId === oldId) return;
        if (!newId) {
            meetingDiscussionId.value = null;
            resetCaptureState();
            return;
        }
        openProject(newId);
    },
    { immediate: true }
);

/**
 * Restore the editable transcript from the project's persisted transcript
 * artefact (*_transcript.md). Silent no-op when absent or unreadable.
 */
async function restorePersistedTranscript(discussionId) {
    if (!discussionId) return;
    if (typeof discussionsStore.fetchArtefacts === 'function') {
        try { await discussionsStore.fetchArtefacts(discussionId); } catch (_) { /* noop */ }
    }
    const list = Array.isArray(activeDiscussionArtefacts.value) ? activeDiscussionArtefacts.value : [];
    const transcriptArt = list
        .filter(a => a && typeof a.title === 'string' && /_transcript\.md$/i.test(a.title))
        .sort((a, b) => (b.version || 1) - (a.version || 1))[0];
    if (!transcriptArt) return;
    try {
        const raw = await discussionsStore.fetchArtefactContent(discussionId, transcriptArt.title);
        if (typeof raw === 'string' && raw.trim()) {
            transcript.value = raw;
            transcriptArtefactTitle.value = transcriptArt.title;
        }
    } catch (e) {
        console.warn('Could not restore persisted transcript:', e);
    }
}


function resetCaptureState() {
    resetCapture();
    transcriptArtefactTitle.value = '';
    audioArtefactTitle.value = '';
}

// --- Recording helpers ---
async function toggleRecording() {
    if (!activeProjectId.value) {
        uiStore.addNotification('Create or select a meeting project first.', 'warning');
        return;
    }
    await _toggleRecording();
}

async function handleFileUpload(event) {
    const file = event.target.files[0];
    if (file) {
        if (!activeProjectId.value) {
            uiStore.addNotification('Create or select a meeting project first.', 'warning');
            event.target.value = '';
            return;
        }
        _handleFileUpload(file);
        if (!meetingTitle.value) {
            meetingTitle.value = file.name.replace(/\.[^.]+$/, '');
        }
    }
    event.target.value = '';
}

function handleVoiceSamplesChange(event) {
    voiceSampleFiles.value = Array.from(event.target.files || []);
    event.target.value = '';
}

async function runTranscription() {
    if (!recordedAudioBlob.value) {
        uiStore.addNotification('Record or upload a meeting audio first.', 'warning');
        return;
    }
    const lang = memoLanguage.value === 'auto' ? null : memoLanguage.value;
    await transcribe({
        mode: enableDiarization.value ? 'diarize' : 'text',
        language: lang,
        voiceSamples: voiceSampleFiles.value,
    });
    if (transcript.value) {
        await ensureMeetingDiscussion();
        await persistMemoArtefacts();
    }
}

async function persistMemoArtefacts() {
    const projectId = meetingDiscussionId.value || currentDiscussionId.value;
    if (!projectId || !transcript.value.trim()) return;
    const base = (meetingTitle.value || 'meeting').trim().replace(/[^\w.-]+/g, '_') || 'meeting';
    try {
        const result = await voicesStore.registerMemoArtefacts(projectId, {
            transcript: transcript.value,
            transcriptTitle: `${base}_transcript.md`,
            audioBlob: recordedAudioBlob.value,
            audioTitle: recordedAudioBlob.value ? `${base}_audio.${audioExtensionForBlob(recordedAudioBlob.value)}` : null,
        });
        transcriptArtefactTitle.value = result?.transcript || '';
        audioArtefactTitle.value = result?.audio || '';
        if (Array.isArray(result?.warnings)) {
            result.warnings.forEach(w => uiStore.addNotification(w, 'warning'));
        }
        if (typeof discussionsStore.fetchArtefacts === 'function') {
            try { await discussionsStore.fetchArtefacts(projectId); } catch (_) { /* noop */ }
        }
    } catch (e) {
        console.error('Failed to persist memo artefacts:', e);
    }
}

/**
 * Ensure a meeting project/discussion exists for the current work. Prefers the
 * selected project; only creates a fresh one when none is selected (fallback so
 * a direct record → transcribe flow still works).
 */
async function ensureMeetingDiscussion() {
    if (meetingDiscussionId.value) {
        if (currentDiscussionId.value !== meetingDiscussionId.value) {
            try { await discussionsStore.selectDiscussion(meetingDiscussionId.value); } catch (_) { /* noop */ }
        }
        return meetingDiscussionId.value;
    }
    const title = (meetingTitle.value || 'Meeting Memo').trim();
    const project = await voicesStore.createVoiceProject(title, 'meeting');
    meetingDiscussionId.value = project.id;
    // Tell the studio sidebar so it refreshes its list and mirrors the selection.
    emit('project-created', project.id);
    try {
        await discussionsStore.selectDiscussion(project.id);
    } catch (_) { /* noop */ }
    return project.id;
}

function buildMemoRequest(userInstruction) {
    const languageInstruction = resolveLanguageInstruction();
    const transcriptRef = transcriptArtefactTitle.value
        ? `the loaded transcript artefact "${transcriptArtefactTitle.value}"`
        : 'the loaded transcript artefact';
    const audioRef = audioArtefactTitle.value
        ? ` and the original audio artefact "${audioArtefactTitle.value}"`
        : '';
    return (
        `You are my meeting-memo assistant. The meeting is titled "${meetingTitle.value || 'Untitled Meeting'}".\n\n` +
        `The meeting transcript is available as ${transcriptRef}${audioRef}, both loaded in your context.\n` +
        `Use that transcript as the editable source of truth. Based on it, ${userInstruction}${languageInstruction}`
    );
}

function resolveLanguageInstruction() {
    if (memoLanguage.value === 'auto') {
        return '\n\nWrite all output in the SAME language as the meeting transcript.';
    }
    const entry = MEMO_LANGUAGES.find(l => l.code === memoLanguage.value);
    const name = entry ? entry.name : memoLanguage.value;
    return `\n\nWrite all output (documents, tables, slides) in ${name}.`;
}

async function sendMemoRequest(userInstruction) {
    if (!hasTranscript.value) {
        uiStore.addNotification('Transcribe or paste a meeting transcript first.', 'warning');
        return;
    }
    if (isSending.value) return;
    isSending.value = true;
    try {
        await ensureMeetingDiscussion();
        await persistMemoArtefacts();
        await discussionsStore.sendMessage({ prompt: buildMemoRequest(userInstruction) });
    } catch (e) {
        console.error(e);
        uiStore.addNotification('Failed to send the memo request.', 'error');
    } finally {
        isSending.value = false;
    }
}

function sendFreeformMemo() {
    const instruction = memoPrompt.value.trim();
    if (!instruction) {
        uiStore.addNotification('Type what you want the assistant to produce.', 'warning');
        return;
    }
    const text = instruction;
    memoPrompt.value = '';
    sendMemoRequest(text);
}

function requestFormat(ext) {
    const instructions = {
        md: 'produce a clean, well-structured Markdown meeting memo with a summary, key decisions, action items (owner + due), and the full minutes.',
        docx: 'produce a polished Word (.docx) meeting minutes document with a title, attendees, agenda recap, decisions, and a numbered action-items table.',
        xlsx: 'produce an Excel (.xlsx) workbook with an action-items sheet (task, owner, due date, status) and a decisions sheet.',
        pptx: 'produce a PowerPoint (.pptx) deck summarizing the meeting: title slide, agenda, key discussion points, decisions, and next steps.',
        pdf: 'produce a print-ready PDF meeting memo with a summary, decisions, and action items.'
    };
    sendMemoRequest(`${instructions[ext] || `produce a ${ext} artefact of the meeting.`} Save it as an artefact file in the correct format.`);
}

// Downloads go through apiClient so the JWT Authorization header is attached.
async function downloadArtefact(art) {
    const discId = meetingDiscussionId.value || currentDiscussionId.value;
    if (!discId) return;
    const encoded = encodeURIComponent(art.title);
    try {
        const response = await apiClient.get(
            `/api/discussions/${discId}/artefacts/${encoded}/download`,
            { responseType: 'blob' }
        );
        const blobUrl = URL.createObjectURL(response.data);
        const link = document.createElement('a');
        link.href = blobUrl;
        link.download = art.title;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(blobUrl);
    } catch (error) {
        console.error('Artefact download failed:', error);
        uiStore.addNotification('Failed to download the artefact.', 'error');
    }
}

const hasBundleSources = computed(() =>
    Array.isArray(activeDiscussionArtefacts.value) && activeDiscussionArtefacts.value.length > 0
);

function collectBundlePaths() {
    const paths = [];
    const seen = new Set();
    const list = Array.isArray(activeDiscussionArtefacts.value) ? activeDiscussionArtefacts.value : [];
    list.forEach(art => {
        if (!art || !art.title) return;
        const hasExt = /\.[A-Za-z0-9]+$/.test(art.title);
        const filename = hasExt ? art.title : `${art.title}${art.file_ext || ''}`;
        const p = `workspace_data/${filename}`;
        if (!seen.has(p)) { seen.add(p); paths.push(p); }
    });
    return paths;
}

async function downloadProjectBundle() {
    const discId = meetingDiscussionId.value || currentDiscussionId.value;
    if (!discId) return;
    const paths = collectBundlePaths();
    if (paths.length === 0) {
        uiStore.addNotification('Nothing to bundle yet — transcribe or generate a document first.', 'warning');
        return;
    }
    try {
        await discussionsStore.exportLinkedBundle({
            discussionId: discId,
            paths,
            includeVersions: false
        });
    } catch (error) {
        console.error('Bundle export failed:', error);
        uiStore.addNotification('Failed to export the bundle.', 'error');
    }
}


onUnmounted(() => {
    if (recordedAudioUrl.value) {
        try { URL.revokeObjectURL(recordedAudioUrl.value); } catch (_) { /* noop */ }
    }
});


</script>

<template>
    <div class="p-6 h-full w-full overflow-y-auto custom-scrollbar">
        <div class="w-full max-w-6xl mx-auto">
            <div class="w-full space-y-6">
                    <!-- No project selected -->
                    <div v-if="!activeProject" class="text-center py-10 text-sm text-gray-400 italic">
                        Select or create a meeting project in the sidebar to begin.
                    </div>

                    <!-- ACTIVE PROJECT -->
                    <template v-else>
                        <!-- Header + capture -->
                        <div class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-4">
                            <div class="flex items-center justify-between border-b dark:border-gray-700 pb-3 gap-4 flex-wrap">
                                <div>
                                    <h3 class="text-lg font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                        <IconDocumentText class="w-5 h-5 text-amber-500" />
                                        <span>{{ activeProject.title }}</span>
                                    </h3>
                                    <p class="text-xs text-gray-500">Record or upload a meeting, transcribe it (optionally with speaker diarization), then chat to generate downloadable documents.</p>
                                </div>
                                <div class="flex items-center gap-2">
                                    <label class="text-[10px] font-bold uppercase tracking-wider text-gray-400 flex items-center gap-1">
                                        <IconDocumentText class="w-3.5 h-3.5" /> Language
                                    </label>
                                    <select v-model="memoLanguage" class="input-field !text-xs max-w-[170px]">
                                        <option v-for="lang in MEMO_LANGUAGES" :key="lang.code" :value="lang.code">{{ lang.name }}</option>
                                    </select>
                                    <input v-model="meetingTitle" type="text" placeholder="Meeting title…" class="input-field !text-xs max-w-xs" />
                                </div>
                            </div>

                            <!-- Capture row -->
                            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                <div class="p-5 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 flex flex-col items-center justify-center text-center space-y-3">
                                    <span class="text-xs font-bold uppercase tracking-wider text-gray-400">Record Meeting</span>
                                    <button @click="toggleRecording" class="btn btn-sm w-full py-2.5 flex items-center justify-center gap-2" :class="isRecording ? 'btn-danger animate-pulse' : 'btn-primary'" :disabled="isTranscribing">
                                        <IconStopCircle v-if="isRecording" class="w-4 h-4" />
                                        <IconMicrophone v-else class="w-4 h-4" />
                                        <span>{{ isRecording ? 'Stop Recording' : 'Start Recording' }}</span>
                                    </button>
                                </div>
                                <div class="p-5 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 flex flex-col items-center justify-center text-center space-y-3">
                                    <span class="text-xs font-bold uppercase tracking-wider text-gray-400">Upload Meeting Audio</span>
                                    <label class="btn btn-secondary btn-sm w-full py-2.5 flex items-center justify-center gap-2 cursor-pointer" :class="{'opacity-50 pointer-events-none': isTranscribing}">
                                        <IconArrowUpTray class="w-4 h-4" />
                                        <span>Select Audio File</span>
                                        <input type="file" @change="handleFileUpload" class="hidden" accept="audio/*,.wav,.mp3,.ogg,.m4a">
                                    </label>
                                </div>
                            </div>

                            <div v-if="recordedAudioUrl" class="p-3 bg-gray-50 dark:bg-gray-900/50 rounded-xl border dark:border-gray-700 space-y-1">
                                <span class="text-[10px] font-bold text-gray-400 uppercase">Meeting Audio</span>
                                <audio :src="recordedAudioUrl" controls class="w-full h-8"></audio>
                            </div>

                            <!-- Diarization options -->
                            <div class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 space-y-3">
                                <label class="flex items-center justify-between gap-4 cursor-pointer">
                                    <span class="text-xs font-bold uppercase tracking-wider text-gray-500 flex items-center gap-2">
                                        <IconSparkles class="w-4 h-4 text-teal-500" /> Speaker Diarization
                                    </span>
                                    <input type="checkbox" v-model="enableDiarization" class="h-4 w-4 rounded text-teal-600 focus:ring-teal-500" />
                                </label>
                                <div v-if="enableDiarization" class="space-y-2">
                                    <p class="text-[11px] text-gray-500">Optionally attach per-speaker voice samples so the engine can label speakers by name.</p>
                                    <label class="btn btn-secondary btn-xs inline-flex items-center gap-2 cursor-pointer">
                                        <IconArrowUpTray class="w-3.5 h-3.5" />
                                        <span>Add Voice Samples ({{ voiceSampleFiles.length }})</span>
                                        <input type="file" multiple @change="handleVoiceSamplesChange" class="hidden" accept="audio/*,.wav,.mp3">
                                    </label>
                                </div>
                            </div>

                            <!-- Live transcription progress bar + Stop -->
                            <div v-if="isTranscribing || (transcribeProgress > 0 && transcribeProgress < 100)" class="space-y-1">
                                <div class="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider gap-2">
                                    <span class="text-teal-500 truncate">{{ transcribeStage || 'Transcribing…' }}</span>
                                    <div class="flex items-center gap-2 shrink-0">
                                        <span class="text-gray-400">{{ Math.round(transcribeProgress) }}%</span>
                                        <button
                                            v-if="isTranscribing"
                                            @click="stopTranscription"
                                            class="btn btn-danger btn-xs flex items-center gap-1"
                                            title="Stop transcription"
                                        >
                                            <IconStopCircle class="w-3 h-3" />
                                            <span>Stop</span>
                                        </button>
                                    </div>
                                </div>
                                <div class="w-full h-2 rounded-full bg-gray-200 dark:bg-gray-700 overflow-hidden">
                                    <div
                                        class="h-full rounded-full bg-gradient-to-r from-teal-500 to-emerald-500 transition-all duration-300"
                                        :style="{ width: Math.max(2, transcribeProgress) + '%' }"
                                    ></div>
                                </div>
                            </div>
                            <div v-if="transcribeError" class="text-[11px] font-medium text-red-500 flex items-center gap-1.5">
                                <IconStopCircle class="w-3.5 h-3.5" /> {{ transcribeError }}
                            </div>

                            <div class="flex justify-end">
                                <button @click="runTranscription" :disabled="isBusy || !recordedAudioBlob" class="btn btn-primary px-8 py-3 rounded-2xl shadow-lg flex items-center gap-2">
                                    <IconAnimateSpin v-if="isTranscribing" class="w-5 h-5 animate-spin" />
                                    <IconCheckCircle v-else class="w-5 h-5" />
                                    <span>{{ isTranscribing ? 'Transcribing…' : 'Transcribe Meeting' }}</span>
                                </button>
                            </div>
                        </div>

                        <!-- Editable transcript -->
                        <div v-if="hasTranscript" class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-3">
                            <div class="flex items-center justify-between">
                                <span class="text-xs font-black uppercase tracking-widest text-primary flex items-center gap-2">
                                    <IconPencil class="w-4 h-4" /> Editable Transcript
                                </span>
                                <span class="text-[10px] text-gray-400">{{ transcriptSegments.length ? transcriptSegments.length + ' segments' : 'editable source of truth' }}</span>
                            </div>
                            <textarea
                                v-model="transcript"
                                rows="14"
                                class="w-full p-4 bg-gray-50 dark:bg-gray-900 rounded-xl border dark:border-gray-700 text-sm leading-relaxed font-sans text-gray-800 dark:text-gray-200 resize-y focus:outline-none focus:ring-2 focus:ring-amber-500/40"
                                placeholder="Your editable transcript will appear here…"
                            ></textarea>
                        </div>

                        <!-- Memo chat / generation area -->
                        <div v-if="hasTranscript" class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-4">
                            <div class="border-b dark:border-gray-700 pb-3">
                                <h3 class="text-base font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                    <IconSparkles class="w-5 h-5 text-amber-500" /> Memo Assistant
                                </h3>
                                <p class="text-xs text-gray-500">Ask for what you need — pick a format below or type a custom instruction. Generated files appear below and can be viewed or downloaded.</p>
                            </div>

                            <div class="flex flex-wrap gap-2">
                                <button
                                    v-for="fmt in QUICK_FORMATS"
                                    :key="fmt.ext"
                                    @click="requestFormat(fmt.ext)"
                                    :disabled="isSending || generationInProgress"
                                    class="btn btn-secondary btn-xs flex items-center gap-1.5"
                                >
                                    <IconArrowDownTray class="w-3.5 h-3.5" />
                                    <span>{{ fmt.label }}</span>
                                </button>
                            </div>

                            <div class="flex items-end gap-2">
                                <textarea
                                    v-model="memoPrompt"
                                    rows="2"
                                    class="input-field flex-1 text-sm resize-none"
                                    placeholder="e.g. Summarize decisions and list action items with owners and due dates…"
                                    @keydown.enter.exact.prevent="sendFreeformMemo"
                                ></textarea>
                                <button @click="sendFreeformMemo" :disabled="isSending || generationInProgress || !memoPrompt.trim()" class="btn btn-primary px-5 py-3 rounded-xl flex items-center gap-2">
                                    <IconAnimateSpin v-if="isSending || generationInProgress" class="w-4 h-4 animate-spin" />
                                    <IconSend v-else class="w-4 h-4" />
                                    <span>Ask</span>
                                </button>
                            </div>

                            <!-- Generated artefacts -->
                            <div v-if="artefacts.length || hasBundleSources" class="space-y-2 pt-2">
                                <div class="flex items-center justify-between">
                                    <span class="text-[10px] font-black uppercase tracking-widest text-gray-400">Generated Files</span>
                                    <button @click="downloadProjectBundle" :disabled="!hasBundleSources"
                                            class="btn btn-primary btn-xs flex items-center gap-1.5">
                                        <IconArrowDownTray class="w-3.5 h-3.5" /> Download Bundle (.lab)
                                    </button>
                                </div>
                                <ul class="divide-y dark:divide-gray-700">
                                    <li v-for="art in artefacts" :key="art.title + art.version" class="py-2 flex items-center justify-between gap-3">
                                        <span class="text-xs font-mono text-gray-700 dark:text-gray-300 truncate flex items-center gap-2">
                                            <IconDocumentText class="w-4 h-4 text-emerald-500 shrink-0" />
                                            {{ art.title }}
                                        </span>
                                        <button @click="downloadArtefact(art)" class="btn btn-secondary btn-xs flex items-center gap-1.5 shrink-0">
                                            <IconArrowDownTray class="w-3.5 h-3.5" /> Download
                                        </button>
                                    </li>
                                </ul>
                            </div>
                        </div>
                    </template>
            </div><!-- /work area -->
        </div>
    </div>
</template>

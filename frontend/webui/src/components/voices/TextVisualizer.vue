
<script setup>
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue';
import { storeToRefs } from 'pinia';
import { useDiscussionsStore } from '../../stores/discussions';
import { useVoicesStore } from '../../stores/voices';
import { useUiStore } from '../../stores/ui';
import { useVoiceTranscription } from '../../composables/useVoiceTranscription';
import apiClient from '../../services/api';
import WaitingIndicator from '../chat/WaitingIndicator.vue';
import VisualizerCompanion from './VisualizerCompanion.vue';
import WorkspaceFilesPanel from './WorkspaceFilesPanel.vue';
import { useVisualizerPlayer } from '../../composables/useVisualizerPlayer';

import IconMicrophone from '../../assets/icons/IconMicrophone.vue';
import IconStopCircle from '../../assets/icons/IconStopCircle.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconArrowUpTray from '../../assets/icons/IconArrowUpTray.vue';

import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconCode from '../../assets/icons/IconCode.vue';
import IconPlayCircle from '../../assets/icons/IconPlayCircle.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconWeb from '../../assets/icons/ui/IconWeb.vue';
import IconPaperclip from '../../assets/icons/ui/IconPaperclip.vue';
import IconArrowDownTray from '../../assets/icons/IconArrowDownTray.vue';
import IconChatBubbleLeftRight from '../../assets/icons/IconChatBubbleLeftRight.vue';
import VisualizerStage from './VisualizerStage.vue';

const props = defineProps({
    // Selected voice project, owned by the Voices Studio sidebar (the shared
    // project list lives there so every sub-app presents its items the same way).
    projectId: { type: String, default: null }
});
const emit = defineEmits(['project-created']);

const discussionsStore = useDiscussionsStore();
const voicesStore = useVoicesStore();
const uiStore = useUiStore();
const { activeDiscussionArtefacts, generationInProgress, messages } = storeToRefs(discussionsStore);

// Voice projects are dedicated spaces via /api/voices-studio/projects tagged
// kind='visualizer'. The LIST is rendered by the studio sidebar; this component
// only resolves the active project from the prop it is handed.
const { voiceProjects: projects, voices } = storeToRefs(voicesStore);
const activeProjectId = computed(() => props.projectId || null);

const activeProject = computed(() =>
    projects.value.find(p => p.id === activeProjectId.value) || null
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
    segments: timedSegments,
    transcribe,
    stopTranscription,
} = useVoiceTranscription();

const sourceAudioUploaded = ref(false);
const sourceMode = ref('audio'); // 'audio' | 'text'
const manualText = ref('');
const vizLanguage = ref('auto');
// Guard so restoring persisted settings never triggers a redundant save loop.
const isHydratingSettings = ref(false);
let settingsSaveTimer = null;

// Visual design instruction state
const visualStyle = ref('Cyberpunk neon equalizer with glowing bars');
const library = ref('gsap');
const syncFocus = ref('Highlight key words in large kinetic typography that pop when spoken, matching the audio rhythm.');
// Dedicated "refine the generated visualizer" instruction (separate from the
// initial build brief above) so users can iterate on an existing HTML output.
const updatePrompt = ref('');

// AI text helper: create text from a prompt (empty) or rewrite existing text.
const aiTextOpen = ref(false);
const aiTextInstruction = ref('');
const aiTextBusy = ref(false);
const aiTextHadExisting = ref(false);
const AI_REWRITE_PLACEHOLDER = 'e.g. Make it more dramatic and shorter, keep every key point.';
const AI_CREATE_PLACEHOLDER = 'e.g. A short story about two chip-making agents who fall in love and train a new model for their wedding.';

// Text-to-speech: synthesize the transcript text with a chosen voice and use
// the resulting audio as the workflow's source audio.
const synthVoiceId = ref('');
const synthBusy = ref(false);

// Conversation / artefact state
const isSending = ref(false);
const vizDiscussionId = ref(null);

// Live preview
const showPreview = ref(false);
const previewNonce = ref(Date.now());
const playerIframe = ref(null);
const { playerOpen, playerUrl, exportBusy, openPlayer, closePlayer, recordVideo, downloadBlob } =
    useVisualizerPlayer();

// Companion side panel (mirrors the Apps Studio companion overlay).
const companionOpen = ref(true);
// Two-step workspace: 'source' (audio import / text→audio) vs. 'workspace'
// (design brief, preview, refine, material, files).
const workspaceTab = ref('source');
// When the user plays a specific HTML file from the workspace list, this title
// overrides the auto-detected latest HTML artefact for the preview iframe.
const previewOverrideTitle = ref('');
// File currently opened in the center stage (owned here so BOTH the file rail
// and the stage stay in sync, and the stage iframe can be recorded for export).
const selectedFile = ref('');
const transcribingFile = ref('');

const companionTabs = [
    { id: 'chat', label: 'Chat' },
    { id: 'settings', label: 'Settings' },
    { id: 'material', label: 'Material' },
];


const VIZ_LANGUAGES = [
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

const ANIMATION_LIBRARIES = [
    { value: 'gsap', label: 'GSAP (timeline animation)' },
    { value: 'anime', label: 'anime.js (lightweight)' },
    { value: 'd3', label: 'D3.js (data-driven / charts)' },
    { value: 'three', label: 'three.js (WebGL 3D)' },
    { value: 'vanilla', label: 'Vanilla JS / CSS (no deps)' }
];

const AUDIO_ASSET_BASENAME = 'viz_audio';
const SEGMENTS_ASSET_NAME = 'viz_segments.json';
const TRANSCRIPT_ASSET_NAME = 'viz_transcript.md';

const VISUALIZER_PERSONA =
    'You are a senior motion-graphics & front-end engineer specialising in single-file, ' +
    'offline HTML visualizers that synchronise kinetic typography and animation to an audio track. ' +
    'You always:\n' +
    '- Emit ONE complete self-contained HTML document (inline CSS + JS), wrapped in a single html code block, with no prose outside it besides a one-line summary.\n' +
    '- Read the timed transcript artefact to drive every visual element from each segment start/end time inside a requestAnimationFrame loop that reads audio.currentTime - never setTimeout for sync.\n' +
    '- Load the bundled audio via a relative <audio id="viz-audio" src="AUDIO_FILENAME" preload="auto"> element (the filename is given to you) and provide a visible play/pause control.\n' +
    '- You MAY reference OTHER artefacts already living in the SAME workspace by their plain RELATIVE filename/path (e.g. images, css, js, json via fetch). These sibling assets are served next to your HTML - never absolute paths, never a CDN, never base64-inline them.\n' +
    '- Keep everything offline: no external CDN, no base64-inlined audio, no server calls beyond the relative sibling files in the workspace.\n' +
    '- Respect the requested visual style, animation library, and sync focus exactly.\n';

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

const sourceAudioAssetName = ref(AUDIO_ASSET_BASENAME + '.webm');

// Latest HTML artefact produced in the active project (the visualizer output).
const latestHtmlArtefact = computed(() => {
    if (!Array.isArray(activeDiscussionArtefacts.value)) return null;
    const latest = {};
    activeDiscussionArtefacts.value.forEach(art => {
        if (!latest[art.title] || (art.version || 1) > (latest[art.title].version || 1)) {
            latest[art.title] = art;
        }
    });
    const htmls = Object.values(latest).filter(art => {
        const ext = (art.file_ext || '').toLowerCase();
        return ext === '.html' || ext === '.htm' || /\.html?$/i.test(art.title || '');
    });
    return htmls.sort((a, b) => new Date(b.updated_at || 0) - new Date(a.updated_at || 0));
});



// Every artefact in the project (deduped to latest version, newest first).
const allProjectArtefacts = computed(() => {
    if (!Array.isArray(activeDiscussionArtefacts.value)) return [];
    const latest = {};
    activeDiscussionArtefacts.value.forEach(art => {
        const prev = latest[art.title];
        if (!prev || (art.version || 1) >= (prev.version || 1)) {
            latest[art.title] = art;
        }
    });
    return Object.values(latest).sort(
        (a, b) => new Date(b.updated_at || 0) - new Date(a.updated_at || 0)
    );
});

const hasTranscript = computed(() => {
    if (sourceMode.value === 'text') return manualText.value.trim().length > 0;
    return transcript.value.trim().length > 0 || timedSegments.value.length > 0;
});

const hasSource = computed(() => {
    if (sourceMode.value === 'text') return manualText.value.trim().length > 0;
    return !!recordedAudioBlob.value || transcript.value.trim().length > 0 || timedSegments.value.length > 0;
});

const previewArtefact = computed(() => {
    if (previewOverrideTitle.value) {
        const list = Array.isArray(latestHtmlArtefact.value) ? latestHtmlArtefact.value : [];
        const match = list.find(a => a && a.title === previewOverrideTitle.value);
        if (match) return match;
    }
    return Array.isArray(latestHtmlArtefact.value) ? latestHtmlArtefact.value[0] || null : null;
});

const previewUrl = computed(() => {
    if (!vizDiscussionId.value || !previewArtefact.value) return null;
    const title = previewArtefact.value.title || '';
    const version = previewArtefact.value.version;
    // serve_artefact_html reads the HTML from the artefact store (always present)
    // and injects a <base href> pointing at the workspace file server, so the
    // generated page can resolve its relative sibling assets (the source audio,
    // transcript JSON, images, css/js) instead of 404ing. The JWT is passed as a
    // query token because browser iframe/asset requests cannot send the
    // Authorization header; the endpoint mints a scoped cookie so the page's
    // relative <audio>/<img> child requests authenticate too.
    const params = new URLSearchParams();
    params.set('v', String(previewNonce.value));
    if (version) params.set('version', String(version));
    const token = localStorage.getItem('lollms-token');
    if (token) params.set('token', token);
    return `/api/discussions/${vizDiscussionId.value}/artefacts/${encodeURIComponent(title)}/serve_html?${params.toString()}`;
});

// --- Active project synchronisation (the sidebar owns the project LIST) ---
/**
 * Load the workspace for a project id handed down by the studio sidebar:
 * select its discussion, then restore persisted transcript + timing segments.
 */
async function openProject(projectId) {
    if (!projectId) return;
    vizDiscussionId.value = projectId;
    resetCaptureState();
    showPreview.value = false;
    try {
        await discussionsStore.selectDiscussion(projectId);
    } catch (e) {
        console.warn('Could not load the project workspace:', e);
    }
    await hydrateSettings();
    await restorePersistedSegments(projectId);
}

// React to the sidebar selection (including resets to null).
watch(
    () => props.projectId,
    (newId, oldId) => {
        if (newId === oldId) return;
        if (!newId) {
            vizDiscussionId.value = null;
            resetCaptureState();
            showPreview.value = false;
            return;
        }
        openProject(newId);
    },
    { immediate: true }
);

/**
 * Restore timedSegments + transcript from the project's persisted
 * viz_segments.json artefact. Silent no-op when absent or unreadable.
 */
async function restorePersistedSegments(discussionId) {
    if (!discussionId) return;
    if (typeof discussionsStore.fetchArtefacts === 'function') {
        try { await discussionsStore.fetchArtefacts(discussionId); } catch (_) { /* noop */ }
    }
    const artifacts = Array.isArray(activeDiscussionArtefacts.value) ? activeDiscussionArtefacts.value : [];
    const audioArt = artifacts.find(a => a && typeof a.title === 'string' && a.title.startsWith(AUDIO_ASSET_BASENAME));
    if (audioArt) sourceAudioAssetName.value = audioArt.title;
    const hasSegments = artifacts.some(a => a && a.title === SEGMENTS_ASSET_NAME);
    if (!hasSegments) return;
    try {
        const raw = await discussionsStore.fetchArtefactContent(
            { discussionId, artefactTitle: SEGMENTS_ASSET_NAME, strategy: 'raw' }
        );
        const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (Array.isArray(parsed) && parsed.length > 0) {
            timedSegments.value = parsed.map(seg => ({
                start: Number(seg.start) || 0,
                end: seg.end != null ? Number(seg.end) : null,
                text: (seg.text || '').trim()
            }));
            transcript.value = timedSegments.value.map(seg => seg.text).filter(Boolean).join('\n');
        }
    } catch (e) {
        console.warn('Could not restore persisted timing segments:', e);
    }
}


function resetCaptureState() {
    resetCapture();
    manualText.value = '';
    sourceAudioUploaded.value = false;
}

// --- Authoring-state persistence (survives closing the app) ---
/**
 * Restore the visualizer authoring state (source mode, pasted text, design
 * brief, library, language) from the project's discussion metadata. This is
 * what lets a user close the app and resume refining the SAME visualization
 * days later instead of re-typing the whole brief. Best-effort: any missing
 * field keeps its current default.
 */
async function hydrateSettings() {
    const project = activeProject.value;
    const settings = project && project.settings;
    if (!settings || typeof settings !== 'object') return;
    isHydratingSettings.value = true;
    try {
        if (settings.sourceMode === 'text' || settings.sourceMode === 'audio') {
            sourceMode.value = settings.sourceMode;
        }
        if (typeof settings.manualText === 'string') manualText.value = settings.manualText;
        if (typeof settings.visualStyle === 'string' && settings.visualStyle) visualStyle.value = settings.visualStyle;
        if (typeof settings.library === 'string' && ANIMATION_LIBRARIES.some(l => l.value === settings.library)) {
            library.value = settings.library;
        }
        if (typeof settings.syncFocus === 'string' && settings.syncFocus) syncFocus.value = settings.syncFocus;
        if (typeof settings.language === 'string' && VIZ_LANGUAGES.some(l => l.code === settings.language)) {
            vizLanguage.value = settings.language;
        }
    } finally {
        isHydratingSettings.value = false;
    }
}

/**
 * Persist the current authoring state back onto the project. Debounced so a
 * typist in the textarea does not hammer the API; always best-effort.
 */
function scheduleSettingsSave() {
    if (isHydratingSettings.value) return;
    if (!activeProjectId.value) return;
    if (settingsSaveTimer) clearTimeout(settingsSaveTimer);
    settingsSaveTimer = setTimeout(() => {
        settingsSaveTimer = null;
        persistSettingsNow();
    }, 900);
}

function persistSettingsNow() {
    const projectId = activeProjectId.value;
    if (!projectId) return;
    voicesStore.saveVoiceProjectSettings(projectId, {
        sourceMode: sourceMode.value,
        manualText: manualText.value,
        visualStyle: visualStyle.value,
        library: library.value,
        syncFocus: syncFocus.value,
        language: vizLanguage.value,
    });
}

watch([sourceMode, manualText, visualStyle, library, syncFocus, vizLanguage], scheduleSettingsSave);

// --- Stop an in-flight visualizer build/update ---
const isGenerating = computed(() => isSending.value || generationInProgress.value);

// Live "the agent is working" feedback. Reuses the chat WaitingIndicator so the
// visualizer studio reads exactly like the chat when the assistant is building
// or patching the HTML. Phase/detail are derived from the last assistant
// message's streamed events when available, else from a generic build detail.
const ARTEFACT_EVENT_RE = /artefact|document|file/i;
function classifyPendingOp(evt) {
    const kind = String(
        evt?.artefact_op?.kind ?? evt?.artefactOp?.kind ?? evt?.op?.kind ?? evt?.kind ?? ''
    ).toLowerCase();
    if (kind.includes('patch') || kind.includes('edit') || kind.includes('update')) return 'patch';
    if (kind.includes('rewrite') || kind.includes('replace')) return 'rewrite';
    return 'build';
}
const generatingActivity = computed(() => {
    const list = Array.isArray(messages.value) ? messages.value : [];
    for (let i = list.length - 1; i >= 0; i -= 1) {
        const m = list[i];
        if (!m || m.role === 'user') continue;
        const events = Array.isArray(m.events) ? m.events : [];
        for (let j = events.length - 1; j >= 0; j -= 1) {
            const evt = events[j];
            const type = String(evt?.type || '').toLowerCase();
            if (!type) continue;
            if (type === 'step_end' || type === 'tool_output') continue;
            if (type === 'tool_call') {
                const name = evt?.tool_name || evt?.name || '';
                return { phase: 'tool', detail: name ? `Executing tool: ${name}` : 'Executing a tool…' };
            }
            if (type === 'search') return { phase: 'search', detail: 'Searching the web…' };
            if (type === 'code_exec') return { phase: 'code', detail: 'Running code…' };
            if (type === 'step_start') {
                const name = evt?.summary || evt?.name || '';
                return { phase: 'step', detail: name ? `Working: ${name}` : 'Working on the next step…' };
            }
            if (ARTEFACT_EVENT_RE.test(type)) {
                const op = classifyPendingOp(evt);
                const title = evt?.artefact_title || evt?.title || evt?.tool_name || '';
                const suffix = title ? `: ${title}` : '';
                if (op === 'patch') return { phase: 'patch', detail: `Patching artefact${suffix}` };
                if (op === 'rewrite') return { phase: 'rewrite', detail: `Rewriting artefact${suffix}` };
                return { phase: 'build', detail: `Writing artefact${suffix}` };
            }
        }
        // No granular events yet: infer from the streamed content.
        const raw = String(m.content || '');
        if (/<artefact\b/i.test(raw)) return { phase: 'build', detail: 'Forging the HTML artefact…' };
        if (m.isStreaming) return { phase: '', detail: '' };
    }
    return { phase: '', detail: '' };
});

function stopVisualizerGeneration() {
    if (!isGenerating.value) return;
    discussionsStore.stopGeneration();
    isSending.value = false;
    // Re-sync artefacts so any partial HTML the model already emitted shows up.
    if (vizDiscussionId.value && typeof discussionsStore.fetchArtefacts === 'function') {
        discussionsStore.fetchArtefacts(vizDiscussionId.value).catch(() => { /* noop */ });
    }
}

// --- Add more material to the backing discussion (reuses chat-input modals) ---
const isAddingMaterial = ref(false);
const materialFileInput = ref(null);

function ensureProject() {
    if (!activeProjectId.value) {
        uiStore.addNotification('Create or select a voice project first.', 'warning');
        return false;
    }
    return true;
}

function openCreateMaterial() {
    if (!ensureProject()) return;
    uiStore.openModal('createArtefact', { discussionId: vizDiscussionId.value });
}

function openImportFromInternet() {
    if (!ensureProject()) return;
    uiStore.openModal('importFromInternet', { discussionId: vizDiscussionId.value, mode: 'url' });
}

function triggerMaterialUpload() {
    if (!ensureProject()) return;
    materialFileInput.value?.click();
}

async function handleMaterialFiles(event) {
    const files = Array.from(event.target.files || []);
    event.target.value = '';
    if (files.length === 0 || !ensureProject()) return;
    isAddingMaterial.value = true;
    try {
        await Promise.all(files.map(file =>
            discussionsStore.addArtefact({
                discussionId: vizDiscussionId.value,
                file,
                extractImages: true,
                auto_load: true,
                pdfMode: 'text_and_embedded_images'
            })
        ));
        await discussionsStore.fetchArtefacts(vizDiscussionId.value);
        uiStore.addNotification(
            files.length === 1 ? `Added "${files[0].name}" to the project.` : `Added ${files.length} files to the project.`,
            'success'
        );
    } catch (e) {
        console.warn('Could not add material files:', e);
        uiStore.addNotification('Some files could not be added.', 'error');
    } finally {
        isAddingMaterial.value = false;
    }
}

// Recording helpers
async function toggleRecording() {
    if (!activeProjectId.value) {
        uiStore.addNotification('Create or select a voice project first.', 'warning');
        return;
    }
    sourceMode.value = 'audio';
    await _toggleRecording();
}

async function handleFileUpload(event) {
    const file = event.target.files[0];
    if (file) {
        if (!activeProjectId.value) {
            uiStore.addNotification('Create or select a voice project first.', 'warning');
            event.target.value = '';
            return;
        }
        _handleFileUpload(file);
        sourceMode.value = 'audio';
        await persistSourceAudio();
    }
    event.target.value = '';
}

watch(recordedAudioBlob, async (blob, prev) => {
    if (blob && blob !== prev && activeProjectId.value) {
        await persistSourceAudio();
    }
});

/**
 * Persist ONLY the source audio into the project workspace under a deterministic
 * name, so the generated HTML's relative <audio src> resolves. Runs immediately
 * on upload/record-stop; transcript + segments come later via persistVizArtefacts.
 */
async function persistSourceAudio() {
    if (!vizDiscussionId.value || !recordedAudioBlob.value) return;
    sourceAudioUploaded.value = false;
    const ext = audioExtensionForBlob(recordedAudioBlob.value);
    const assetName = `${AUDIO_ASSET_BASENAME}.${ext}`;
    const file = new File([recordedAudioBlob.value], assetName, {
        type: recordedAudioBlob.value.type || 'application/octet-stream'
    });
    try {
        const info = await discussionsStore.addArtefact({
            discussionId: vizDiscussionId.value,
            file,
            auto_load: false
        });
        const storedTitle = (info && info.title) || assetName;
        sourceAudioAssetName.value = storedTitle;
        sourceAudioUploaded.value = true;
        if (typeof discussionsStore.fetchArtefacts === 'function') {
            try { await discussionsStore.fetchArtefacts(vizDiscussionId.value); } catch (_) { /* noop */ }
        }
    } catch (e) {
        console.warn('Could not save the source audio as an artefact:', e);
        uiStore.addNotification('Could not save the source audio to the project.', 'error');
    }
}

/**
 * Persist transcript + audio + timed-segment JSON as FULL-visible artefacts
 * using the SAME unified endpoint the Meeting Memo uses (registerMemoArtefacts).
 */
async function persistVizArtefacts() {
    if (!vizDiscussionId.value) return;
    const block = buildTimedTranscriptBlock();
    if (!block || !block.trim()) return;

    // Text mode: there is no audio and no timed segments. Persist the pasted
    // text as the transcript artefact so the LLM always has it in context, and
    // so it survives an app restart (it is also mirrored into project settings).
    if (sourceMode.value === 'text') {
        try {
            await voicesStore.registerMemoArtefacts(vizDiscussionId.value, {
                transcript: `# Transcript\n\n${block}`,
                transcriptTitle: TRANSCRIPT_ASSET_NAME,
            });
            if (typeof discussionsStore.fetchArtefacts === 'function') {
                try { await discussionsStore.fetchArtefacts(vizDiscussionId.value); } catch (_) { /* noop */ }
            }
        } catch (e) {
            console.warn('Could not persist the pasted transcript artefact:', e);
        }
        return;
    }

    const normalized = Array.isArray(timedSegments.value) && timedSegments.value.length > 0
        ? JSON.stringify(timedSegments.value.map(seg => ({
            start: Number(seg.start) || 0,
            end: seg.end != null ? (Number(seg.end) || 0) : null,
            text: (seg.text || '').trim()
        })))
        : null;

    const audioExt = recordedAudioBlob.value ? audioExtensionForBlob(recordedAudioBlob.value) : 'webm';
    const audioTitle = recordedAudioBlob.value ? `${AUDIO_ASSET_BASENAME}.${audioExt}` : null;

    try {
        const result = await voicesStore.registerMemoArtefacts(vizDiscussionId.value, {
            transcript: `# Timed Transcript\n\n${block}`,
            transcriptTitle: TRANSCRIPT_ASSET_NAME,
            audioBlob: recordedAudioBlob.value,
            audioTitle,
            segmentsJson: normalized,
            segmentsTitle: SEGMENTS_ASSET_NAME,
        });
        if (result?.audio) {
            sourceAudioAssetName.value = result.audio;
            sourceAudioUploaded.value = !!recordedAudioBlob.value;
        }
        if (Array.isArray(result?.warnings)) {
            result.warnings.forEach(w => uiStore.addNotification(w, 'warning'));
        }
        if (typeof discussionsStore.fetchArtefacts === 'function') {
            try { await discussionsStore.fetchArtefacts(vizDiscussionId.value); } catch (_) { /* noop */ }
        }
    } catch (e) {
        console.warn('Could not persist visualizer artefacts:', e);
        uiStore.addNotification('Could not save the visualizer inputs to the project.', 'error');
    }
}

async function runTranscription() {
    if (!recordedAudioBlob.value) {
        uiStore.addNotification('Record or upload audio first.', 'warning');
        return;
    }
    const lang = vizLanguage.value === 'auto' ? null : vizLanguage.value;
    await transcribe({ mode: 'timestamps', language: lang });

    if (timedSegments.value.length > 0) {
        await persistVizArtefacts();
    }
    if (hasSource.value) {
        workspaceTab.value = 'workspace';
    }
    if (transcript.value && timedSegments.value.length <= 1 && transcript.value.length > 40) {
        uiStore.addNotification(
            'The STT engine returned a single un-timed segment. The visualizer will pace the animation from the text instead of exact timestamps.',
            'info'
        );
    }
}

function formatTimestamp(seconds) {
    const s = Math.max(0, Number(seconds) || 0);
    const m = Math.floor(s / 60);
    const rem = Math.floor(s % 60);
    const ms = Math.round((s - Math.floor(s)) * 1000);
    return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}.${String(ms).padStart(3, '0')}`;
}

/**
 * Transcribe ANY audio file living in the project workspace with timestamps.
 *
 * Workspace files are separate artefacts (uploaded wav/mp3/m4a/ogg/webm/…), not
 * necessarily the project's source audio. We download the selected artefact as
 * a Blob, run the same async STT job pipeline the record/upload flow uses
 * (`voicesStore.transcribeJob({ mode: 'timestamps' })`), then persist the timed
 * transcript + segments as sibling artefacts named after the audio file so the
 * project can reference them (e.g. `<basename>.transcript.md`). The returned
 * promise resolves with the transcript artefact title so the file panel can
 * immediately open the result.
 */
async function handleWorkspaceAudioTranscribe({ title, resolve } = {}) {
    const discussionId = vizDiscussionId.value;
    const finish = (payload) => { if (typeof resolve === 'function') resolve(payload); };
    if (!discussionId || !title) return finish(null);
    const lang = vizLanguage.value === 'auto' ? null : vizLanguage.value;
    try {
        uiStore.addNotification(`Transcribing "${title}" with timestamps…`, 'info', 2500);
        const encoded = encodeURIComponent(title);
        const response = await apiClient.get(
            `/api/discussions/${discussionId}/artefacts/${encoded}/download`,
            { responseType: 'blob' }
        );
        const blob = response.data;
        if (!blob || !blob.size) {
            uiStore.addNotification('The selected file is empty or could not be downloaded.', 'warning');
            return finish(null);
        }
        const result = await voicesStore.transcribeJob(blob, {
            mode: 'timestamps',
            language: lang,
        });
        const resultSegments = Array.isArray(result?.segments) ? result.segments : [];
        const text = (result?.text || resultSegments.map(s => (s.text || '').trim()).filter(Boolean).join('\n') || '').trim();
        if (!text && !resultSegments.length) {
            uiStore.addNotification('Transcription returned no text for this audio file.', 'warning');
            return finish(null);
        }

        // Derive sibling artefact names from the audio file basename so a project
        // holding several audio files keeps each transcript/segments pair distinct.
        const base = title.replace(/\.[A-Za-z0-9]+$/, '');
        const transcriptTitle = title === sourceAudioAssetName.value
            ? TRANSCRIPT_ASSET_NAME
            : `${base}.transcript.md`;
        const segmentsTitle = title === sourceAudioAssetName.value
            ? SEGMENTS_ASSET_NAME
            : `${base}.segments.json`;

        const normalizedSegments = resultSegments.map(seg => ({
            start: Number(seg.start) || 0,
            end: seg.end != null ? Number(seg.end) : null,
            text: (seg.text || '').trim(),
        }));
        const block = normalizedSegments.length
            ? normalizedSegments.map((seg, i) => {
                const start = (Number(seg.start) || 0).toFixed(3);
                const end = seg.end != null ? (Number(seg.end) || 0).toFixed(3) : '?';
                return `${i + 1}. [${start}s to ${end}s] ${seg.text}`;
            }).join('\n')
            : text;

        const segmentsJson = normalizedSegments.length ? JSON.stringify(normalizedSegments) : null;
        // registerMemoArtefacts persists BOTH the transcript and (when present)
        // the timed-segments JSON as real versioned artefacts in one call.
        await voicesStore.registerMemoArtefacts(discussionId, {
            transcript: `# Timed Transcript — ${title}\n\n${block}`,
            transcriptTitle,
            audioBlob: null,
            audioTitle: null,
            segmentsJson,
            segmentsTitle: segmentsJson ? segmentsTitle : null,
        });

        if (typeof discussionsStore.fetchArtefacts === 'function') {
            try { await discussionsStore.fetchArtefacts(discussionId); } catch (_) { /* noop */ }
        }
        uiStore.addNotification(
            `Transcription complete — ${normalizedSegments.length || 1} segment(s) saved.`,
            'success'
        );
        return finish({ transcriptTitle, segmentsTitle, segments: normalizedSegments.length });
    } catch (e) {
        console.error('Workspace audio transcription failed:', e);
        const detail = e?.response?.data?.detail;
        uiStore.addNotification(
            typeof detail === 'string' && detail ? detail : 'Could not transcribe the audio file.',
            'error'
        );
        return finish(null);
    }
}

function buildTimedTranscriptBlock() {
    if (sourceMode.value === 'text') {
        return manualText.value.trim();
    }
    if (timedSegments.value.length > 0) {
        // Human-readable transcript ONLY. The machine-readable start/end/text
        // JSON is persisted separately as viz_segments.json, so it must never be
        // embedded in the .md artefact (it would leak a raw JSON blob into the doc).
        return timedSegments.value.map((seg, i) => {
            const start = (Number(seg.start) || 0).toFixed(3);
            const end = seg.end != null ? (Number(seg.end) || 0).toFixed(3) : '?';
            return `${i + 1}. [${start}s to ${end}s] ${(seg.text || '').trim()}`;
        }).join('\n');
    }
    return transcript.value.trim();
}

function resolveLanguageInstruction() {
    if (vizLanguage.value === 'auto') {
        const source = sourceMode.value === 'text' ? 'the provided text' : 'the transcript';
        return ` Keep any overlay text in the SAME language as ${source}.`;
    }
    const entry = VIZ_LANGUAGES.find(l => l.code === vizLanguage.value);
    return ` Render all on-screen text in ${entry ? entry.name : vizLanguage.value}.`;
}

function buildVisualizerPrompt(userInstruction) {
    const langInstr = resolveLanguageInstruction();
    const hasAudioArtefact = Array.isArray(activeDiscussionArtefacts.value)
        && activeDiscussionArtefacts.value.some(
            a => a && typeof a.title === 'string' && a.title.startsWith(AUDIO_ASSET_BASENAME)
        );
    const hasAudio = sourceMode.value === 'audio' && (!!recordedAudioBlob.value || hasAudioArtefact);

    const audioFile = sourceAudioAssetName.value;
    const syncClause = hasAudio
        ? `1. Produce a SINGLE self-contained HTML file (inline CSS + JS) that plays the audio and animates in lock-step with the spoken text using the provided timestamps. Drive all animation from a requestAnimationFrame loop reading audio.currentTime; do NOT rely on setTimeout for timing.\n` +
          `2. The source audio is ALREADY available next to this HTML file under the filename "${audioFile}". Reference it with exactly this relative path and nothing else: <audio id="viz-audio" src="${audioFile}" preload="auto"></audio>. Do NOT invent a different filename, do NOT use an absolute path, and do NOT base64-inline the audio. Wire a visible play/pause control that calls play() on that element.\n` +
          `3. Snap every visual element (kinetic typography, bars, charts, words) to each segment's start/end times from the timed transcript artefact. Each segment's start and end are absolute seconds from the beginning of the audio file.\n`
        : `1. Produce a SINGLE self-contained HTML file (inline CSS + JS). There is NO audio file: render the text as a timed animation paced by an internal clock (requestAnimationFrame elapsed ms). Use the provided segment start/end times (in seconds) as the schedule for when each phrase becomes active.\n` +
          `2. Include a visible Play/Restart control that starts (and loops) the animation timeline. Do NOT reference any audio element or external audio file.\n` +
          `3. Snap every visual element (kinetic typography, bars, charts, words) to each segment's start/end times.\n`;

    const siblingFiles = (Array.isArray(allProjectArtefacts.value) ? allProjectArtefacts.value : [])
        .map(a => a && a.title)
        .filter(t => typeof t === 'string' && t
            && t !== TRANSCRIPT_ASSET_NAME
            && t !== SEGMENTS_ASSET_NAME
            && !/\.html?$/i.test(t));
    const siblingsBlock = siblingFiles.length
        ? `\n=== AVAILABLE WORKSPACE FILES ===\n` +
          `These artefacts already exist in the SAME workspace and can be referenced by plain relative filename:\n` +
          siblingFiles.map(t => `- ${t}`).join('\n') +
          `\n=== END AVAILABLE WORKSPACE FILES ===\n`
        : '';
    return (
        `${VISUALIZER_PERSONA}\n` +
        `=== TIMED TRANSCRIPT ===\n` +
        `The human-readable timed transcript is loaded in your context as the artefact "${TRANSCRIPT_ASSET_NAME}". The machine-readable schedule (strict JSON array of {start, end, text} in absolute seconds) is the artefact "${SEGMENTS_ASSET_NAME}". Use them as the source of truth for the demo schedule - do NOT expect either inline here.\n` +
        `=== END TIMED TRANSCRIPT ===\n` +
        siblingsBlock + `\n` +
        `DESIGN BRIEF:\n` +
        `- Visual style: ${visualStyle.value || 'modern, clean equalizer'}.\n` +
        `- Animation library to use: ${library.value}.\n` +
        `- Sync focus: ${syncFocus.value || 'Highlight each spoken phrase as it is said.'}\n\n` +
        `REQUIREMENTS:\n` +
        syncClause +
        `4. ${userInstruction}${langInstr}\n` +
        `5. Save the result as an HTML artefact file named clearly (e.g. "visualizer.html"). Keep it fully offline: no external CDN if avoidable; if a library is essential, inline a minimal implementation or note the dependency in a comment.\n`
    );
}

async function sendVisualizerRequest(userInstruction) {
    if (!activeProjectId.value) {
        uiStore.addNotification('Create or select a voice project first.', 'warning');
        return;
    }
    if (!hasTranscript.value) {
        uiStore.addNotification(
            'Add transcript text before building - transcribe the audio or type the text to visualize.',
            'warning'
        );
        return;
    }
    if (isGenerating.value) return;
    persistSettingsNow();
    isSending.value = true;
    try {
        await persistVizArtefacts();
        await discussionsStore.sendMessage({
            prompt: buildVisualizerPrompt(userInstruction),
            personality_id: null,
            discussionId: vizDiscussionId.value
        });
        const hasHtml = () => Array.isArray(latestHtmlArtefact.value)
            && latestHtmlArtefact.value.length > 0;
        if (typeof discussionsStore.fetchArtefacts === 'function') {
            for (let attempt = 0; attempt < 14 && !hasHtml(); attempt += 1) {
                try { await discussionsStore.fetchArtefacts(vizDiscussionId.value); } catch (_) { /* noop */ }
                if (hasHtml()) break;
                await new Promise(resolve => setTimeout(resolve, 1500));
            }
        }
        previewNonce.value = Date.now();
        showPreview.value = hasHtml();
        workspaceTab.value = 'workspace';
        if (!showPreview.value) {
            uiStore.addNotification('The visualizer HTML is still generating - check Workspace Files shortly.', 'info');
        }
    } catch (e) {
        console.error(e);
        uiStore.addNotification('Failed to send the visualizer request.', 'error');
    } finally {
        isSending.value = false;
    }
}

function generateVisualizer() {
    sendVisualizerRequest('Build the complete synchronized HTML visualizer described above.');
}

function updateVisualizer() {
    const instruction = updatePrompt.value.trim();
    if (!instruction) {
        uiStore.addNotification('Describe the change you want in the visualizer.', 'warning');
        return;
    }
    updatePrompt.value = '';
    sendVisualizerRequest(`Revise/upgrade the EXISTING HTML visualizer in place per this feedback: "${instruction}". Keep the audio in sync, preserve the current overall look unless the feedback says otherwise, and return the updated single HTML file.`);
}

function openAiTextModal() {
    aiTextHadExisting.value = manualText.value.trim().length > 0;
    aiTextInstruction.value = '';
    aiTextOpen.value = true;
}

function closeAiTextModal() {
    if (aiTextBusy.value) return;
    aiTextOpen.value = false;
}

async function runAiText() {
    const instruction = aiTextInstruction.value.trim();
    if (!aiTextHadExisting.value && !instruction) {
        uiStore.addNotification('Describe what text you want to create.', 'warning');
        return;
    }
    if (aiTextBusy.value) return;
    aiTextBusy.value = true;
    try {
        const { data } = await apiClient.post('/api/voices-studio/generate-text', {
            text: aiTextHadExisting.value ? manualText.value : '',
            instruction
        });
        const result = (data && typeof data.text === 'string') ? data.text.trim() : '';
        if (!result) {
            uiStore.addNotification('The model returned no text.', 'warning');
            return;
        }
        manualText.value = result;
        aiTextOpen.value = false;
        uiStore.addNotification(
            aiTextHadExisting.value ? 'Text rewritten by AI.' : 'Text created by AI.',
            'success'
        );
    } catch (e) {
        console.error('AI text generation failed:', e);
        const detail = e?.response?.data?.detail;
        uiStore.addNotification(
            typeof detail === 'string' && detail ? detail : 'Could not generate text with AI.',
            'error'
        );
    } finally {
        aiTextBusy.value = false;
    }
}

function base64ToBlob(b64, mime = 'audio/wav') {
    const binary = atob(b64);
    const len = binary.length;
    const bytes = new Uint8Array(len);
    for (let i = 0; i < len; i += 1) bytes[i] = binary.charCodeAt(i);
    return new Blob([bytes], { type: mime });
}

function resolveSynthText() {
    if (sourceMode.value === 'text') return manualText.value.trim();
    return (transcript.value || manualText.value || '').trim();
}

async function synthesizeVoiceAsSource() {
    if (!activeProjectId.value) {
        uiStore.addNotification('Create or select a voice project first.', 'warning');
        return;
    }
    const text = resolveSynthText();
    if (!text) {
        uiStore.addNotification('Add some text (paste text or transcribe) before synthesizing a voice.', 'warning');
        return;
    }
    if (synthBusy.value) return;
    synthBusy.value = true;
    try {
        const data = await voicesStore.synthesizeSpeech({
            text,
            voice_id: synthVoiceId.value || '',
            language: vizLanguage.value && vizLanguage.value !== 'auto' ? vizLanguage.value : 'en'
        });
        const audioB64 = data && data.audio_b64;
        if (!audioB64) {
            uiStore.addNotification('Voice synthesis returned no audio.', 'warning');
            return;
        }
        const blob = base64ToBlob(audioB64, 'audio/wav');
        const file = new File([blob], `${AUDIO_ASSET_BASENAME}.wav`, { type: 'audio/wav' });
        _handleFileUpload(file);
        sourceMode.value = 'audio';
        // Seed the transcript with the exact text that was spoken so the visualizer
        // has it immediately, then transcribe the synthesized audio to derive the
        // timing waypoints (start/end per segment) the animation syncs to.
        transcript.value = text;
        timedSegments.value = [];
        uiStore.addNotification('Voice synthesized. Transcribing to get the timing waypoints…', 'info');
        await runTranscription();
        uiStore.addNotification('Audio ready - it is now the source for the project.', 'success');
    } catch (e) {
        console.error('Voice synthesis failed:', e);
        const detail = e?.response?.data?.detail;
        uiStore.addNotification(
            typeof detail === 'string' && detail ? detail : 'Could not synthesize the voice.',
            'error'
        );
    } finally {
        synthBusy.value = false;
    }
}

/**
 * Build the serve_html URL for an artefact title/version. The JWT travels as a
 * query token because iframe + child asset requests cannot send headers.
 */
function serveHtmlUrl(title, version = null) {
    if (!vizDiscussionId.value || !title) return null;
    const params = new URLSearchParams();
    params.set('v', String(Date.now()));
    if (version) params.set('version', String(version));
    const token = localStorage.getItem('lollms-token');
    if (token) params.set('token', token);
    return `/api/discussions/${vizDiscussionId.value}/artefacts/${encodeURIComponent(title)}/serve_html?${params.toString()}`;
}

/**
 * Open the modal player for the HTML file currently shown in the center stage
 * (falls back to the latest generated HTML when nothing is selected).
 */
function openPreview() {
    const title = isSelectedHtml.value ? selectedFile.value : previewArtefact.value?.title;
    if (!title) {
        uiStore.addNotification('Build the visualizer first.', 'warning');
        return;
    }
    previewOverrideTitle.value = title;
    previewNonce.value = Date.now();
    showPreview.value = true;
    openPlayer(serveHtmlUrl(title, selectedFileArtefact.value?.version));
}

const exportingVideo = ref(false);

/**
 * Pick the iframe to record: the center stage when the open file is HTML,
 * otherwise the modal player. Returns null when neither has a live frame.
 */
async function resolveRecordIframe() {
    if (isSelectedHtml.value && stageRef.value) {
        const frame = await stageRef.value.getStageIframe();
        if (frame) return { iframe: frame, title: selectedFile.value };
    }
    if (playerIframe.value) {
        return { iframe: playerIframe.value, title: previewArtefact.value?.title || '' };
    }
    return null;
}

/**
 * Record the running visualizer (canvas + audio) into a downloadable video.
 * The page keeps driving its own animation clock, so the two stay in sync
 * without any play button in the exported file.
 */
async function exportVideoFromPlayer() {
    if (exportingVideo.value || exportBusy.value) return;
    const target = await resolveRecordIframe();
    if (!target) {
        uiStore.addNotification('Open the visualizer first.', 'warning');
        return;
    }
    exportingVideo.value = true;
    try {
        const blob = await recordVideo(target.iframe);
        const base = (target.title || 'visualizer').replace(/\.[A-Za-z0-9]+$/, '');
        const ext = blob.type.includes('mp4') ? 'mp4' : 'webm';
        downloadBlob(blob, `${base}.${ext}`);
        uiStore.addNotification('Video exported.', 'success');
    } catch (e) {
        uiStore.addNotification(e?.message || 'Could not export the video.', 'error');
    } finally {
        exportingVideo.value = false;
    }
}

/** The file opened in the center stage. */
const selectedFileArtefact = computed(() =>
    (Array.isArray(allProjectArtefacts.value) ? allProjectArtefacts.value : [])
        .find(a => a && a.title === selectedFile.value) || null
);

const selectedExt = computed(() => {
    const m = /\.([A-Za-z0-9]+)$/.exec(selectedFile.value || '');
    return m ? m[1].toLowerCase() : '';
});

const isSelectedHtml = computed(() => ['html', 'htm'].includes(selectedExt.value));

/** serve_html URL for the file currently open in the stage (HTML only). */
const stageServeUrl = computed(() => {
    if (!vizDiscussionId.value || !selectedFile.value || !isSelectedHtml.value) return '';
    return serveHtmlUrl(selectedFile.value, selectedFileArtefact.value?.version) || '';
});

const stageRef = ref(null);

/** Open a file in the center stage. */
function selectWorkspaceFile(title) {
    selectedFile.value = title || '';
    if (isSelectedHtml.value) {
        previewOverrideTitle.value = selectedFile.value;
        previewNonce.value = Date.now();
    }
}

/** Refresh the project files after a stage edit/upload. */
async function refreshWorkspaceFiles() {
    if (!vizDiscussionId.value) return;
    try { await discussionsStore.fetchArtefacts(vizDiscussionId.value); } catch (_) { /* noop */ }
}

/** Transcribe the audio file opened in the stage. */
async function transcribeStageFile() {
    if (!selectedFile.value || transcribingFile.value) return;
    transcribingFile.value = true;
    try {
        const title = selectedFile.value;
        await handleWorkspaceAudioTranscribe({ title });
    } finally {
        transcribingFile.value = false;
    }
}


function collectBundlePaths() {
    const paths = [];
    const seen = new Set();
    const artefacts = Array.isArray(allProjectArtefacts.value) ? allProjectArtefacts.value : [];
    artefacts.forEach(art => {
        if (!art || !art.title) return;
        const hasExt = /\.[A-Za-z0-9]+$/.test(art.title);
        const filename = hasExt ? art.title : `${art.title}${art.file_ext || ''}`;
        const p = `workspace_data/${filename}`;
        if (!seen.has(p)) { seen.add(p); paths.push(p); }
    });
    return paths;
}

async function downloadBundle() {
    const discId = vizDiscussionId.value;
    if (!discId) return;
    const paths = collectBundlePaths();
    if (paths.length === 0) {
        uiStore.addNotification('Generate a visualizer first, then download the bundle.', 'warning');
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


/**
 * Companion-driven video export (export_visualizer_video tool).
 *
 * The backend asks the tab that owns the live visualizer to record it and upload
 * the WebM, which is then stored as a workspace artefact. Mirrors the Apps Studio
 * screenshot round-trip: WS request → window event → record → POST back.
 */
async function handleCompanionVideoExport(event) {
    const detail = event?.detail || {};
    const requestId = detail.request_id || '';
    const discussionId = detail.discussion_id || vizDiscussionId.value;
    if (!discussionId) return;
    if (exportingVideo.value || exportBusy.value) return;

    // Make sure the visualizer we are about to record is actually on stage.
    const title = detail.title
        || (isSelectedHtml.value ? selectedFile.value : '')
        || previewArtefact.value?.title
        || '';
    if (title && title !== selectedFile.value) {
        selectWorkspaceFile(title);
        await nextTick();
        // Give the stage iframe a moment to load the page before capturing.
        await new Promise(resolve => setTimeout(resolve, 800));
    }

    const target = await resolveRecordIframe();
    if (!target) return;

    exportingVideo.value = true;
    try {
        const blob = await recordVideo(target.iframe);
        const form = new FormData();
        form.append('request_id', requestId);
        form.append('title', target.title || title || 'visualizer');
        form.append('file', blob, `${(target.title || 'visualizer').replace(/\.[A-Za-z0-9]+$/, '')}.webm`);
        await apiClient.post(`/api/voices-studio/video-export/${discussionId}`, form, {
            headers: { 'Content-Type': 'multipart/form-data' },
        });
        uiStore.addNotification('Visualizer video exported to the workspace.', 'success');
        await refreshWorkspaceFiles();
        const base = (target.title || 'visualizer').replace(/\.[A-Za-z0-9]+$/, '');
        selectWorkspaceFile(`${base}.webm`);
    } catch (e) {
        console.warn('Companion video export failed:', e);
        uiStore.addNotification(e?.message || 'Could not export the visualizer video.', 'error');
    } finally {
        exportingVideo.value = false;
    }
}

onMounted(() => {
    if (Array.isArray(voices.value) && voices.value.length === 0) {
        voicesStore.fetchVoices();
    }
    window.addEventListener('lollms:visualizer-video-export', handleCompanionVideoExport);
});

onUnmounted(() => {
    window.removeEventListener('lollms:visualizer-video-export', handleCompanionVideoExport);
    if (recordedAudioUrl.value) {
        try { URL.revokeObjectURL(recordedAudioUrl.value); } catch (_) { /* noop */ }
    }
    if (settingsSaveTimer) {
        clearTimeout(settingsSaveTimer);
        settingsSaveTimer = null;
    }
});

watch(() => previewArtefact.value?.updated_at, () => {
    if (showPreview.value) previewNonce.value = Date.now();
});
</script>

<template>
    <div class="relative h-full w-full flex flex-col min-h-0 overflow-hidden bg-gray-50 dark:bg-gray-950">
        <!-- No project selected -->
        <div v-if="!activeProject" class="h-full w-full flex items-center justify-center text-sm text-gray-400 italic">
            Select or create a voice project in the sidebar to begin.
        </div>

        <!-- ACTIVE PROJECT: full-bleed studio (rail | stage | companion) -->
        <template v-else>
            <!-- Studio bar: project title + companion toggle -->
            <div class="flex items-center justify-between gap-3 px-4 py-2.5 border-b border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 shrink-0">
                <div class="min-w-0">
                    <h2 class="text-sm font-bold text-gray-900 dark:text-white truncate">
                        {{ activeProject.title }}
                    </h2>
                    <p class="text-[11px] text-gray-500 truncate">Text Visualizer workspace</p>
                </div>
                <button
                    type="button"
                    class="btn btn-secondary btn-xs flex items-center gap-1.5 shrink-0"
                    :class="companionOpen ? 'ring-2 ring-indigo-400' : ''"
                    :title="companionOpen ? 'Hide the companion' : 'Show the companion'"
                    @click="companionOpen = !companionOpen"
                >
                    <IconChatBubbleLeftRight class="w-3.5 h-3.5 text-indigo-500" />
                    <span>Companion</span>
                </button>
            </div>

            <!-- Body: file rail | center stage | companion -->
            <div class="flex-1 min-h-0 flex overflow-hidden">
                <!-- Left: file rail (fixed width) -->
                <aside class="w-[260px] shrink-0 h-full min-h-0 border-r border-gray-200 dark:border-gray-800">
                    <WorkspaceFilesPanel
                        :discussion-id="vizDiscussionId"
                        :files="allProjectArtefacts"
                        :selected="selectedFile"
                        @download-bundle="downloadBundle"
                        @select="selectWorkspaceFile"
                        @updated="refreshWorkspaceFiles"
                    />
                </aside>

                <!-- Center: the stage takes ALL remaining space -->
                <section class="flex-1 min-w-0 min-h-0 h-full overflow-hidden">
                    <VisualizerStage
                        ref="stageRef"
                        :discussion-id="vizDiscussionId"
                        :file="selectedFileArtefact"
                        :selected="selectedFile"
                        :serve-url="stageServeUrl"
                        :export-busy="exportingVideo || exportBusy"
                        :transcribing="transcribingFile"
                        @play="openPreview"
                        @export-video="exportVideoFromPlayer"
                        @transcribe-audio="transcribeStageFile"
                        @updated="refreshWorkspaceFiles"
                    />
                </section>

                <!-- Right: docked companion column -->
                <aside
                    v-if="companionOpen"
                    class="w-[440px] shrink-0 h-full min-h-0 border-l border-gray-200 dark:border-gray-800"
                >
                    <VisualizerCompanion
                        :open="companionOpen"
                        :discussion-id="vizDiscussionId"
                        :project-title="activeProject?.title || ''"
                        :tabs="companionTabs"
                        @update:open="companionOpen = $event"
                    >
                        <!-- Settings tab: source + design brief + transcript -->
                        <template #tab-settings>
                            <div class="space-y-3">
                                <!-- Source card -->
                                <div class="bg-white dark:bg-gray-800 p-4 rounded-2xl border border-gray-200 dark:border-gray-700 space-y-4">
                                    <div class="flex items-center justify-between border-b dark:border-gray-700 pb-3 gap-2 flex-wrap">
                                        <div class="flex items-center gap-2 min-w-0">
                                            <span class="text-[10px] font-black uppercase tracking-widest text-indigo-500">Project</span>
                                        </div>
                                        <div class="flex items-center gap-2">
                                            <label class="text-[10px] font-bold uppercase tracking-wider text-gray-400">Language</label>
                                            <select v-model="vizLanguage" class="input-field !text-xs max-w-[150px]">
                                                <option v-for="lang in VIZ_LANGUAGES" :key="lang.code" :value="lang.code">{{ lang.name }}</option>
                                            </select>
                                        </div>
                                    </div>

                                    <!-- Source mode toggle -->
                                    <div class="flex items-center gap-1 bg-gray-100 dark:bg-gray-900 p-1 rounded-xl w-fit">
                                        <button @click="sourceMode = 'audio'" class="px-3 py-1.5 text-[10px] font-black uppercase rounded-lg transition-all" :class="sourceMode === 'audio' ? 'bg-white dark:bg-gray-700 text-indigo-600 shadow-sm' : 'text-gray-500'">Audio</button>
                                        <button @click="sourceMode = 'text'" class="px-3 py-1.5 text-[10px] font-black uppercase rounded-lg transition-all" :class="sourceMode === 'text' ? 'bg-white dark:bg-gray-700 text-indigo-600 shadow-sm' : 'text-gray-500'">Paste Text</button>
                                    </div>

                                    <!-- Audio capture -->
                                    <div v-if="sourceMode === 'audio'" class="space-y-3">
                                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                                            <div class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 flex flex-col items-center justify-center text-center space-y-2">
                                                <span class="text-[10px] font-bold uppercase tracking-wider text-gray-400">Record</span>
                                                <button @click="toggleRecording" class="btn btn-sm w-full py-2 flex items-center justify-center gap-2" :class="isRecording ? 'btn-danger animate-pulse' : 'btn-primary'" :disabled="isTranscribing">
                                                    <IconStopCircle v-if="isRecording" class="w-4 h-4" />
                                                    <IconMicrophone v-else class="w-4 h-4" />
                                                    <span>{{ isRecording ? 'Stop Recording' : 'Start Recording' }}</span>
                                                </button>
                                            </div>
                                            <div class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 flex flex-col items-center justify-center text-center space-y-2">
                                                <span class="text-[10px] font-bold uppercase tracking-wider text-gray-400">Upload Audio</span>
                                                <label class="btn btn-secondary btn-sm w-full py-2 flex items-center justify-center gap-2 cursor-pointer" :class="{'opacity-50 pointer-events-none': isTranscribing}">
                                                    <IconArrowUpTray class="w-4 h-4" />
                                                    <span>Select Audio File</span>
                                                    <input type="file" @change="handleFileUpload" class="hidden" accept="audio/*,.wav,.mp3,.ogg,.m4a">
                                                </label>
                                            </div>
                                        </div>

                                        <!-- Synthesize a voice from text and use it as the source audio -->
                                        <div class="p-3 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 space-y-2">
                                            <span class="text-xs font-bold uppercase tracking-wider text-gray-400 flex items-center gap-1.5">
                                                <IconSparkles class="w-3.5 h-3.5 text-indigo-500" /> Synthesize Voice
                                            </span>
                                            <div class="flex flex-col gap-2">
                                                <select v-model="synthVoiceId" class="input-field !text-xs flex-1 min-w-0" :disabled="synthBusy">
                                                    <option value="">Active voice (default)</option>
                                                    <option v-for="v in voices" :key="v.id" :value="v.id">{{ v.alias }}</option>
                                                </select>
                                                <button
                                                    @click="synthesizeVoiceAsSource"
                                                    type="button"
                                                    class="btn btn-primary btn-sm py-2 px-4 flex items-center justify-center gap-2"
                                                    :disabled="synthBusy || isTranscribing || !resolveSynthText()"
                                                    title="Synthesize the current text with the chosen voice and use it as the source audio"
                                                >
                                                    <IconAnimateSpin v-if="synthBusy" class="w-4 h-4 animate-spin" />
                                                    <IconSparkles v-else class="w-4 h-4" />
                                                    <span>{{ synthBusy ? 'Synthesizing…' : 'Synthesize Audio' }}</span>
                                                </button>
                                            </div>
                                            <p class="text-[10px] text-gray-400">Uses the text above (paste text or transcribed) and the selected voice. The synthesized audio becomes the project's source audio for the rest of the workflow.</p>
                                        </div>

                                        <div v-if="recordedAudioUrl" class="p-3 bg-gray-50 dark:bg-gray-900/50 rounded-xl border dark:border-gray-700 space-y-1">
                                            <div class="flex items-center justify-between">
                                                <span class="text-[10px] font-bold text-gray-400 uppercase">Source Audio (bundled with the project)</span>
                                                <span v-if="sourceAudioUploaded" class="text-[10px] font-bold text-emerald-600 flex items-center gap-1">
                                                    <IconCheckCircle class="w-3 h-3" /> Saved to workspace
                                                </span>
                                            </div>
                                            <audio :src="recordedAudioUrl" controls class="w-full h-8"></audio>
                                        </div>

                                        <!-- Live transcription progress bar + Stop -->
                                        <div v-if="isTranscribing || (transcribeProgress > 0 && transcribeProgress < 100)" class="space-y-1">
                                            <div class="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider gap-2">
                                                <span class="text-indigo-500 truncate">{{ transcribeStage || 'Transcribing…' }}</span>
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
                                                    class="h-full rounded-full bg-gradient-to-r from-indigo-500 to-fuchsia-500 transition-all duration-300"
                                                    :style="{ width: Math.max(2, transcribeProgress) + '%' }"
                                                ></div>
                                            </div>
                                        </div>
                                        <div v-if="transcribeError" class="text-[11px] font-medium text-red-500 flex items-center gap-1.5">
                                            <IconStopCircle class="w-3.5 h-3.5" /> {{ transcribeError }}
                                        </div>

                                        <div class="flex justify-end">
                                            <button @click="runTranscription" :disabled="isBusy || !recordedAudioBlob" class="btn btn-primary px-5 py-2 rounded-2xl shadow-lg flex items-center gap-2">
                                                <IconAnimateSpin v-if="isTranscribing" class="w-4 h-4 animate-spin" />
                                                <IconCheckCircle v-else class="w-4 h-4" />
                                                <span>{{ isTranscribing ? 'Transcribing…' : 'Transcribe with Timestamps' }}</span>
                                            </button>
                                        </div>
                                    </div>

                                    <!-- Text input -->
                                    <div v-else class="space-y-2">
                                        <div class="flex items-center justify-between gap-2">
                                            <label class="text-xs font-black uppercase tracking-widest text-gray-400">Text to Visualize</label>
                                            <button
                                                @click="openAiTextModal"
                                                type="button"
                                                class="btn btn-secondary btn-xs flex items-center gap-1.5"
                                                title="Rewrite this text with AI, or create text from a prompt if empty"
                                            >
                                                <IconSparkles class="w-3.5 h-3.5 text-indigo-500" />
                                                <span>{{ manualText.trim() ? 'Rewrite with AI' : 'Write with AI' }}</span>
                                            </button>
                                        </div>
                                        <textarea v-model="manualText" rows="8" class="w-full p-3 bg-gray-50 dark:bg-gray-900 rounded-xl border dark:border-gray-700 text-sm leading-relaxed resize-y" placeholder="Paste the text you want to visualize. Without timestamps the animation will be paced evenly across the text."></textarea>

                                        <div class="p-3 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 space-y-2">
                                            <span class="text-xs font-bold uppercase tracking-wider text-gray-400 flex items-center gap-1.5">
                                                <IconSparkles class="w-3.5 h-3.5 text-indigo-500" /> Generate Audio from Text
                                            </span>
                                            <div class="flex flex-col gap-2">
                                                <select v-model="synthVoiceId" class="input-field !text-xs flex-1 min-w-0" :disabled="synthBusy || isTranscribing">
                                                    <option value="">Active voice (default)</option>
                                                    <option v-for="v in voices" :key="v.id" :value="v.id">{{ v.alias }}</option>
                                                </select>
                                                <button
                                                    @click="synthesizeVoiceAsSource"
                                                    type="button"
                                                    class="btn btn-primary btn-sm py-2 px-4 flex items-center justify-center gap-2"
                                                    :disabled="synthBusy || isTranscribing || !manualText.trim()"
                                                    title="Synthesize this text with the chosen voice, then transcribe it to get the timing waypoints"
                                                >
                                                    <IconAnimateSpin v-if="synthBusy || isTranscribing" class="w-4 h-4 animate-spin" />
                                                    <IconSparkles v-else class="w-4 h-4" />
                                                    <span>{{ synthBusy ? 'Synthesizing…' : (isTranscribing ? 'Transcribing…' : 'Generate Audio from Text') }}</span>
                                                </button>
                                            </div>
                                            <p class="text-[10px] text-gray-400">An audio track is required for this studio: the text is spoken with the selected voice, then transcribed to obtain per-word timing waypoints. The synthesized audio becomes the project's source audio.</p>
                                        </div>
                                    </div>
                                </div>

                                <!-- Design brief & generation -->
                                <div v-if="hasSource" class="bg-white dark:bg-gray-800 p-4 rounded-2xl border border-gray-200 dark:border-gray-700 space-y-3">
                                    <div class="border-b dark:border-gray-700 pb-3">
                                        <h3 class="text-sm font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                            <IconCode class="w-4 h-4 text-indigo-500" /> Animation Design Brief
                                        </h3>
                                        <p class="text-[11px] text-gray-500">Describe the look, the sync behavior, and the library. The assistant builds a self-contained HTML artefact synced to the timestamps.</p>
                                    </div>

                                    <div class="space-y-3">
                                        <div>
                                            <label class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1 block">Visual Style</label>
                                            <textarea v-model="visualStyle" rows="2" class="input-field w-full text-xs resize-none" placeholder="e.g. Retro VHS glitch with big bold words"></textarea>
                                        </div>
                                        <div>
                                            <label class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1 block">Animation Library</label>
                                            <select v-model="library" class="input-field w-full text-xs">
                                                <option v-for="lib in ANIMATION_LIBRARIES" :key="lib.value" :value="lib.value">{{ lib.label }}</option>
                                            </select>
                                        </div>
                                        <div>
                                            <label class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1 block">Sync Focus (what lights up with the words)</label>
                                            <textarea v-model="syncFocus" rows="2" class="input-field w-full text-xs resize-none" placeholder="e.g. Each spoken word scales up and fades as said; a waveform pulses to the beat."></textarea>
                                        </div>
                                    </div>

                                    <WaitingIndicator
                                        v-if="isGenerating"
                                        :detail="generatingActivity.detail"
                                        :phase="generatingActivity.phase"
                                    />

                                    <div class="flex justify-end gap-2">
                                        <button
                                            v-if="isGenerating"
                                            @click="stopVisualizerGeneration"
                                            class="btn btn-danger px-5 py-2 rounded-xl shadow-lg flex items-center gap-2"
                                            title="Stop generating the visualizer"
                                        >
                                            <IconStopCircle class="w-4 h-4" />
                                            <span>Stop</span>
                                        </button>
                                        <button v-else @click="generateVisualizer" :disabled="isGenerating" class="btn btn-primary px-5 py-2 rounded-xl shadow-lg flex items-center gap-2">
                                            <IconSparkles class="w-4 h-4" />
                                            <span>Build Visualizer</span>
                                        </button>
                                    </div>
                                </div>

                                <!-- Timed transcript -->
                                <div v-if="sourceMode === 'audio' && hasSource" class="bg-white dark:bg-gray-800 p-4 rounded-2xl border border-gray-200 dark:border-gray-700 space-y-3">
                                    <div class="flex items-center justify-between">
                                        <span class="text-xs font-black uppercase tracking-widest text-primary flex items-center gap-2">
                                            <IconPencil class="w-4 h-4" /> Timed Transcript
                                        </span>
                                        <span class="text-[10px] text-gray-400">{{ timedSegments.length }} segment(s) · editable</span>
                                    </div>
                                    <textarea v-model="transcript" rows="8" class="w-full p-3 bg-gray-50 dark:bg-gray-900 rounded-xl border dark:border-gray-700 text-sm leading-relaxed resize-y" placeholder="Editable transcript…"></textarea>
                                    <details v-if="timedSegments.length" class="text-[11px]">
                                        <summary class="cursor-pointer font-bold text-gray-500">Show timing segments</summary>
                                        <ul class="mt-2 space-y-0.5 font-mono text-gray-600 dark:text-gray-400 max-h-40 overflow-y-auto custom-scrollbar">
                                            <li v-for="(seg, i) in timedSegments" :key="i">[{{ formatTimestamp(seg.start) }} - {{ seg.end != null ? formatTimestamp(seg.end) : '…' }}] {{ seg.text }}</li>
                                        </ul>
                                    </details>
                                </div>

                                <!-- Refine an existing visualizer -->
                                <div v-if="previewArtefact" class="bg-white dark:bg-gray-800 p-4 rounded-2xl border border-gray-200 dark:border-gray-700 space-y-3">
                                    <div class="border-b dark:border-gray-700 pb-3">
                                        <h3 class="text-sm font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                            <IconPencil class="w-4 h-4 text-indigo-500" /> Refine the Visualization
                                        </h3>
                                        <p class="text-[11px] text-gray-500">Describe what to change. The assistant updates the existing HTML in place, keeping the audio in sync.</p>
                                    </div>
                                    <WaitingIndicator
                                        v-if="isGenerating"
                                        :detail="generatingActivity.detail || 'Updating the visualizer…'"
                                        :phase="generatingActivity.phase"
                                    />
                                    <div class="space-y-2">
                                        <textarea
                                            v-model="updatePrompt"
                                            rows="3"
                                            class="input-field w-full text-sm resize-none"
                                            placeholder="e.g. Make the bars blue and add a bouncing title; speed up the word transitions."
                                            @keydown.enter.exact.prevent="updateVisualizer"
                                        ></textarea>
                                        <div class="flex justify-end gap-2">
                                            <button
                                                v-if="isGenerating"
                                                @click="stopVisualizerGeneration"
                                                class="btn btn-danger px-4 py-2 rounded-xl shadow-lg flex items-center gap-2"
                                                title="Stop updating the visualizer"
                                            >
                                                <IconStopCircle class="w-4 h-4" />
                                                <span>Stop</span>
                                            </button>
                                            <button
                                                v-else
                                                @click="updateVisualizer"
                                                :disabled="isGenerating || !updatePrompt.trim()"
                                                class="btn btn-primary px-4 py-2 rounded-xl shadow-lg flex items-center gap-2"
                                            >
                                                <IconSparkles class="w-4 h-4" />
                                                <span>Update Visualizer</span>
                                            </button>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </template>

                        <!-- Material tab -->
                        <template #tab-material>
                            <div class="bg-white dark:bg-gray-800 p-4 rounded-2xl border border-gray-200 dark:border-gray-700 space-y-3">
                                <div class="border-b dark:border-gray-700 pb-3">
                                    <h3 class="text-sm font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                        <IconPaperclip class="w-4 h-4 text-indigo-500" /> Project Material
                                    </h3>
                                    <p class="text-[11px] text-gray-500">Feed the visualizer more source material — write a note, upload files as-is, or pull in a web page.</p>
                                </div>
                                <div class="grid grid-cols-2 sm:grid-cols-3 gap-2">
                                    <button @click="openCreateMaterial" class="p-2.5 rounded-xl text-left transition-colors flex items-center gap-2.5 border border-gray-200 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-900/50">
                                        <IconPencil class="w-4 h-4 text-orange-500 shrink-0" />
                                        <div class="min-w-0"><p class="text-xs font-bold truncate text-gray-800 dark:text-gray-200">Write a Note</p><p class="text-[9px] text-gray-400">Create blank artefact</p></div>
                                    </button>
                                    <button @click="triggerMaterialUpload" :disabled="isAddingMaterial" class="p-2.5 rounded-xl text-left transition-colors flex items-center gap-2.5 border border-gray-200 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-900/50" :class="{ 'opacity-60 pointer-events-none': isAddingMaterial }">
                                        <IconAnimateSpin v-if="isAddingMaterial" class="w-4 h-4 text-emerald-500 shrink-0 animate-spin" />
                                        <IconPlus v-else class="w-4 h-4 text-emerald-500 shrink-0" />
                                        <div class="min-w-0"><p class="text-xs font-bold truncate text-gray-800 dark:text-gray-200">{{ isAddingMaterial ? 'Uploading…' : 'Upload Files' }}</p><p class="text-[9px] text-gray-400">Preserve as-is</p></div>
                                    </button>
                                    <button @click="openImportFromInternet" class="p-2.5 rounded-xl text-left transition-colors flex items-center gap-2.5 border border-gray-200 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-900/50">
                                        <IconWeb class="w-4 h-4 text-cyan-500 shrink-0" />
                                        <div class="min-w-0"><p class="text-xs font-bold truncate text-gray-800 dark:text-gray-200">From the Internet</p><p class="text-[9px] text-gray-400">Web, Wiki, YouTube…</p></div>
                                    </button>
                                </div>
                                <input ref="materialFileInput" type="file" multiple class="hidden" @change="handleMaterialFiles" accept=".pdf,.docx,.doc,.txt,.md,.csv,.json,.html,.xml,.py,.js,.ts,.css,image/*">
                            </div>
                        </template>
                    </VisualizerCompanion>
                </aside>
            </div>
        </template>

        <!-- Visualizer player modal (Play + Export video) -->
        <template v-if="activeProject">
                        <div
                            v-if="playerOpen"
                            class="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4"
                            @click.self="closePlayer"
                        >
                            <div class="w-full max-w-5xl max-h-[92vh] flex flex-col rounded-2xl overflow-hidden bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-700 shadow-2xl">
                                <div class="flex items-center justify-between gap-3 px-4 py-3 border-b border-gray-200 dark:border-gray-800">
                                    <div class="min-w-0">
                                        <h3 class="text-sm font-bold text-gray-900 dark:text-white truncate">
                                            {{ previewArtefact?.title || 'Visualizer' }}
                                        </h3>
                                        <p class="text-[11px] text-gray-500">Playing with its synced audio</p>
                                    </div>
                                    <div class="flex items-center gap-2 shrink-0">
                                        <button
                                            type="button"
                                            class="btn btn-secondary btn-xs flex items-center gap-1.5"
                                            @click="playerUrl = serveHtmlUrl(previewArtefact?.title, previewArtefact?.version)"
                                            title="Restart from the beginning"
                                        >
                                            <IconPlayCircle class="w-3.5 h-3.5" /> Restart
                                        </button>
                                        <button
                                            type="button"
                                            class="btn btn-primary btn-xs flex items-center gap-1.5"
                                            :disabled="exportingVideo || exportBusy"
                                            @click="exportVideoFromPlayer"
                                            title="Record the animation with its audio into a video file"
                                        >
                                            <IconAnimateSpin v-if="exportingVideo || exportBusy" class="w-3.5 h-3.5 animate-spin" />
                                            <IconArrowDownTray v-else class="w-3.5 h-3.5" />
                                            <span>{{ exportingVideo || exportBusy ? 'Recording…' : 'Export Video' }}</span>
                                        </button>
                                        <button
                                            type="button"
                                            class="p-1.5 rounded-lg text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800"
                                            title="Close player"
                                            @click="closePlayer"
                                        ><IconStopCircle class="w-5 h-5" /></button>
                                    </div>
                                </div>
                                <iframe
                                    v-if="playerUrl"
                                    ref="playerIframe"
                                    :key="playerUrl"
                                    :src="playerUrl"
                                    class="w-full flex-1 bg-black"
                                    style="min-height: 560px; border: 0;"
                                    title="Visualizer player"
                                    allow="autoplay; fullscreen"
                                ></iframe>
                            </div>
                        </div>

                        <!-- AI text create/rewrite modal -->
                        <div v-if="aiTextOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4" @click.self="closeAiTextModal">
                            <div class="bg-white dark:bg-gray-800 rounded-2xl shadow-2xl border border-gray-200 dark:border-gray-700 w-full max-w-lg p-6 space-y-4">
                                <div class="flex items-start justify-between gap-3">
                                    <div>
                                        <h3 class="text-base font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                            <IconSparkles class="w-5 h-5 text-indigo-500" />
                                            {{ aiTextHadExisting ? 'Rewrite Text with AI' : 'Write Text with AI' }}
                                        </h3>
                                        <p class="text-xs text-gray-500 mt-1">
                                            {{ aiTextHadExisting
                                                ? 'Describe how you want the existing text changed. It will be replaced with the AI result.'
                                                : 'Describe what the text should be about. The AI will write it for you.' }}
                                        </p>
                                    </div>
                                    <button @click="closeAiTextModal" type="button" class="p-1.5 rounded-lg text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700" title="Close">
                                        <IconStopCircle class="w-5 h-5" />
                                    </button>
                                </div>
                                <textarea
                                    v-model="aiTextInstruction"
                                    rows="4"
                                    class="w-full p-3 bg-gray-50 dark:bg-gray-900 rounded-xl border dark:border-gray-700 text-sm resize-y"
                                    :placeholder="aiTextHadExisting ? AI_REWRITE_PLACEHOLDER : AI_CREATE_PLACEHOLDER"
                                    @keydown.enter.exact.prevent="runAiText"
                                ></textarea>
                                <div class="flex justify-end gap-2">
                                    <button @click="closeAiTextModal" type="button" class="btn btn-secondary px-4 py-2 rounded-xl" :disabled="aiTextBusy">Cancel</button>
                                    <button
                                        @click="runAiText"
                                        type="button"
                                        class="btn btn-primary px-5 py-2 rounded-xl shadow-lg flex items-center gap-2"
                                        :disabled="aiTextBusy || (!aiTextHadExisting && !aiTextInstruction.trim())"
                                    >
                                        <IconAnimateSpin v-if="aiTextBusy" class="w-4 h-4 animate-spin" />
                                        <IconSparkles v-else class="w-4 h-4" />
                                        <span>{{ aiTextBusy ? 'Generating…' : (aiTextHadExisting ? 'Rewrite' : 'Create') }}</span>
                                    </button>
                                </div>
                            </div>
                        </div>
                    </template>
    </div>
</template>

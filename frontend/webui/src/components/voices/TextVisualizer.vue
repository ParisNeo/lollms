
<script setup>
import { ref, computed, onUnmounted, watch } from 'vue';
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
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconCode from '../../assets/icons/IconCode.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconPlayCircle from '../../assets/icons/IconPlayCircle.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconWeb from '../../assets/icons/ui/IconWeb.vue';
import IconPaperclip from '../../assets/icons/ui/IconPaperclip.vue';

const props = defineProps({
    // Selected voice project, owned by the Voices Studio sidebar (the shared
    // project list lives there so every sub-app presents its items the same way).
    projectId: { type: String, default: null }
});
const emit = defineEmits(['project-created']);

const discussionsStore = useDiscussionsStore();
const voicesStore = useVoicesStore();
const uiStore = useUiStore();
const { activeDiscussionArtefacts, generationInProgress } = storeToRefs(discussionsStore);

// Voice projects are dedicated spaces via /api/voices-studio/projects tagged
// kind='visualizer'. The LIST is rendered by the studio sidebar; this component
// only resolves the active project from the prop it is handed.
const { voiceProjects: projects } = storeToRefs(voicesStore);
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

// Conversation / artefact state
const isSending = ref(false);
const vizDiscussionId = ref(null);

// Live preview
const showPreview = ref(false);
const previewNonce = ref(Date.now());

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

const previewArtefact = computed(() =>
    Array.isArray(latestHtmlArtefact.value) ? latestHtmlArtefact.value[0] || null : null
);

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
        if (!showPreview.value) {
            uiStore.addNotification('The visualizer HTML is still generating - check Generated Files shortly.', 'info');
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

function openPreview() {
    if (!previewArtefact.value) {
        uiStore.addNotification('Build the visualizer first.', 'warning');
        return;
    }
    previewNonce.value = Date.now();
    showPreview.value = true;
}

async function downloadArtefact(art) {
    const discId = vizDiscussionId.value;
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

async function deleteArtefact(art) {
    const discId = vizDiscussionId.value;
    if (!discId || !art || !art.title) return;
    const confirmed = await uiStore.showConfirmation({
        title: `Delete "${art.title}"?`,
        message: 'This permanently removes the generated file from the project workspace.',
        confirmText: 'Delete',
        danger: true
    });
    if (!confirmed?.confirmed && confirmed !== true) return;
    const encoded = encodeURIComponent(art.title);
    try {
        await apiClient.delete(`/api/discussions/${discId}/artefacts/${encoded}/delete`);
        if (typeof discussionsStore.fetchArtefacts === 'function') {
            await discussionsStore.fetchArtefacts(discId);
        }
        if (previewArtefact.value && previewArtefact.value.title === art.title) {
            showPreview.value = false;
        }
        uiStore.addNotification(`Deleted "${art.title}".`, 'success');
    } catch (e) {
        console.error('Failed to delete artefact:', e);
        uiStore.addNotification('Failed to delete the file.', 'error');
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


onUnmounted(() => {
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
    <div class="p-6 h-full w-full overflow-y-auto custom-scrollbar">
        <div class="w-full max-w-6xl mx-auto">
            <div class="w-full space-y-6">
                    <!-- No project selected -->
                    <div v-if="!activeProject" class="text-center py-10 text-sm text-gray-400 italic">
                        Select or create a voice project in the sidebar to begin.
                    </div>

                    <!-- ACTIVE PROJECT -->
                    <template v-else>
                        <div class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-4">
                            <div class="flex items-center justify-between border-b dark:border-gray-700 pb-3 gap-4 flex-wrap">
                                <div class="flex items-center gap-2">
                                    <span class="text-[10px] font-black uppercase tracking-widest text-indigo-500">Project</span>
                                    <span class="font-bold text-gray-900 dark:text-white">{{ activeProject.title }}</span>
                                </div>
                                <div class="flex items-center gap-2">
                                    <label class="text-[10px] font-bold uppercase tracking-wider text-gray-400">Language</label>
                                    <select v-model="vizLanguage" class="input-field !text-xs max-w-[170px]">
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
                                <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                    <div class="p-5 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 flex flex-col items-center justify-center text-center space-y-3">
                                        <span class="text-xs font-bold uppercase tracking-wider text-gray-400">Record</span>
                                        <button @click="toggleRecording" class="btn btn-sm w-full py-2.5 flex items-center justify-center gap-2" :class="isRecording ? 'btn-danger animate-pulse' : 'btn-primary'" :disabled="isTranscribing">
                                            <IconStopCircle v-if="isRecording" class="w-4 h-4" />
                                            <IconMicrophone v-else class="w-4 h-4" />
                                            <span>{{ isRecording ? 'Stop Recording' : 'Start Recording' }}</span>
                                        </button>
                                    </div>
                                    <div class="p-5 bg-gray-50 dark:bg-gray-900/50 rounded-2xl border dark:border-gray-700 flex flex-col items-center justify-center text-center space-y-3">
                                        <span class="text-xs font-bold uppercase tracking-wider text-gray-400">Upload Audio</span>
                                        <label class="btn btn-secondary btn-sm w-full py-2.5 flex items-center justify-center gap-2 cursor-pointer" :class="{'opacity-50 pointer-events-none': isTranscribing}">
                                            <IconArrowUpTray class="w-4 h-4" />
                                            <span>Select Audio File</span>
                                            <input type="file" @change="handleFileUpload" class="hidden" accept="audio/*,.wav,.mp3,.ogg,.m4a">
                                        </label>
                                    </div>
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
                                    <button @click="runTranscription" :disabled="isBusy || !recordedAudioBlob" class="btn btn-primary px-6 py-2.5 rounded-2xl shadow-lg flex items-center gap-2">
                                        <IconAnimateSpin v-if="isTranscribing" class="w-4 h-4 animate-spin" />
                                        <IconCheckCircle v-else class="w-4 h-4" />
                                        <span>{{ isTranscribing ? 'Transcribing…' : 'Transcribe with Timestamps' }}</span>
                                    </button>
                                </div>
                            </div>

                            <!-- Text input -->
                            <div v-else class="space-y-2">
                                <label class="text-xs font-black uppercase tracking-widest text-gray-400">Text to Visualize</label>
                                <textarea v-model="manualText" rows="8" class="w-full p-4 bg-gray-50 dark:bg-gray-900 rounded-xl border dark:border-gray-700 text-sm leading-relaxed resize-y" placeholder="Paste the text you want to visualize. Without timestamps the animation will be paced evenly across the text."></textarea>
                            </div>
                        </div>

                        <!-- Timed transcript -->
                        <div v-if="sourceMode === 'audio' && hasSource" class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-3">
                            <div class="flex items-center justify-between">
                                <span class="text-xs font-black uppercase tracking-widest text-primary flex items-center gap-2">
                                    <IconPencil class="w-4 h-4" /> Timed Transcript
                                </span>
                                <span class="text-[10px] text-gray-400">{{ timedSegments.length }} segment(s) · editable</span>
                            </div>
                            <textarea v-model="transcript" rows="10" class="w-full p-4 bg-gray-50 dark:bg-gray-900 rounded-xl border dark:border-gray-700 text-sm leading-relaxed resize-y" placeholder="Editable transcript…"></textarea>
                            <details v-if="timedSegments.length" class="text-[11px]">
                                <summary class="cursor-pointer font-bold text-gray-500">Show timing segments</summary>
                                <ul class="mt-2 space-y-0.5 font-mono text-gray-600 dark:text-gray-400 max-h-40 overflow-y-auto custom-scrollbar">
                                    <li v-for="(seg, i) in timedSegments" :key="i">[{{ formatTimestamp(seg.start) }} - {{ seg.end != null ? formatTimestamp(seg.end) : '…' }}] {{ seg.text }}</li>
                                </ul>
                            </details>
                        </div>

                        <!-- Design brief & generation -->
                        <div v-if="hasSource" class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-4">
                            <div class="border-b dark:border-gray-700 pb-3">
                                <h3 class="text-base font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                    <IconCode class="w-5 h-5 text-indigo-500" /> Animation Design Brief
                                </h3>
                                <p class="text-xs text-gray-500">Describe the look, the sync behavior, and the library. The assistant builds a self-contained HTML artefact synced to the timestamps.</p>
                            </div>

                            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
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
                            </div>

                            <div>
                                <label class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1 block">Sync Focus (what lights up with the words)</label>
                                <textarea v-model="syncFocus" rows="2" class="input-field w-full text-xs resize-none" placeholder="e.g. Each spoken word scales up and fades as said; a waveform pulses to the beat."></textarea>
                            </div>

                            <div class="flex justify-end gap-2">
                                <button
                                    v-if="isGenerating"
                                    @click="stopVisualizerGeneration"
                                    class="btn btn-danger px-6 py-2.5 rounded-xl shadow-lg flex items-center gap-2"
                                    title="Stop generating the visualizer"
                                >
                                    <IconStopCircle class="w-4 h-4" />
                                    <span>Stop</span>
                                </button>
                                <button v-else @click="generateVisualizer" :disabled="isGenerating" class="btn btn-primary px-6 py-2.5 rounded-xl shadow-lg flex items-center gap-2">
                                    <IconSparkles class="w-4 h-4" />
                                    <span>Build Visualizer</span>
                                </button>
                            </div>
                        </div>

                        <!-- Live preview player -->
                        <div v-if="previewArtefact" class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-3">
                            <div class="flex items-center justify-between">
                                <span class="text-xs font-black uppercase tracking-widest text-gray-400 flex items-center gap-2">
                                    <IconPlayCircle class="w-4 h-4 text-emerald-500" /> Live Preview
                                </span>
                                <button @click="openPreview" class="btn btn-primary btn-xs flex items-center gap-1.5">
                                    <IconPlayCircle class="w-3.5 h-3.5" />
                                    <span>{{ showPreview ? 'Reload Preview' : 'Play Visualizer' }}</span>
                                </button>
                            </div>
                            <div v-if="showPreview && previewUrl" class="rounded-2xl overflow-hidden border dark:border-gray-700 bg-black">
                                <iframe
                                    :key="previewNonce"
                                    :src="previewUrl"
                                    class="w-full"
                                    style="height: 520px; border: 0;"
                                    title="Visualizer preview"
                                    allow="autoplay"
                                ></iframe>
                            </div>
                            <p v-else class="text-[11px] text-gray-400 italic">
                                Click <strong>Play Visualizer</strong> to run the generated HTML with its synced audio in place.
                            </p>
                        </div>

                        <!-- Refine / update the existing visualizer -->
                        <div v-if="previewArtefact" class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-3">
                            <div class="border-b dark:border-gray-700 pb-3">
                                <h3 class="text-base font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                    <IconPencil class="w-5 h-5 text-indigo-500" /> Refine the Visualization
                                </h3>
                                <p class="text-xs text-gray-500">Describe what to change in the generated visualizer. The assistant updates the existing HTML in place, keeping the audio in sync.</p>
                            </div>
                            <div class="flex items-end gap-2">
                                <textarea
                                    v-model="updatePrompt"
                                    rows="3"
                                    class="input-field flex-1 text-sm resize-none"
                                    placeholder="e.g. Make the bars blue and add a bouncing title; slow down the word transitions; use a darker background."
                                    @keydown.enter.exact.prevent="updateVisualizer"
                                ></textarea>
                                <button
                                    v-if="isGenerating"
                                    @click="stopVisualizerGeneration"
                                    class="btn btn-danger px-5 py-3 rounded-xl shadow-lg flex items-center gap-2 shrink-0"
                                    title="Stop updating the visualizer"
                                >
                                    <IconStopCircle class="w-4 h-4" />
                                    <span>Stop</span>
                                </button>
                                <button
                                    v-else
                                    @click="updateVisualizer"
                                    :disabled="isGenerating || !updatePrompt.trim()"
                                    class="btn btn-primary px-5 py-3 rounded-xl shadow-lg flex items-center gap-2 shrink-0"
                                >
                                    <IconSparkles class="w-4 h-4" />
                                    <span>Update Visualizer</span>
                                </button>
                            </div>
                        </div>

                        <!-- Add more material to the backing discussion -->
                        <div class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-3">
                            <div class="border-b dark:border-gray-700 pb-3">
                                <h3 class="text-base font-bold text-gray-900 dark:text-white flex items-center gap-2">
                                    <IconPaperclip class="w-5 h-5 text-indigo-500" /> Project Material
                                </h3>
                                <p class="text-xs text-gray-500">Feed the visualizer more source material — write a note, upload files as-is, or pull in a web page. Everything lands in the backing discussion's workspace and becomes available to the assistant.</p>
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

                        <!-- Generated artefacts + downloads -->
                        <div v-if="allProjectArtefacts.length" class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-3">
                            <div class="flex items-center justify-between">
                                <span class="text-xs font-black uppercase tracking-widest text-gray-400">Generated Files</span>
                                <button @click="downloadBundle" class="btn btn-primary btn-xs flex items-center gap-1.5">
                                    <IconFolder class="w-3.5 h-3.5" /> Download Bundle (.lab)
                                </button>
                            </div>
                            <ul class="divide-y dark:divide-gray-700">
                                <li v-for="art in allProjectArtefacts" :key="art.title + art.version" class="py-2 flex items-center justify-between gap-3">
                                    <span class="text-xs font-mono text-gray-700 dark:text-gray-300 truncate flex items-center gap-2">
                                        <IconDocumentText class="w-4 h-4 text-emerald-500 shrink-0" />
                                        {{ art.title }}
                                    </span>
                                    <div class="flex items-center gap-1.5 shrink-0">
                                        <button @click="downloadArtefact(art)" class="btn btn-secondary btn-xs flex items-center gap-1.5">
                                            <IconArrowDownTray class="w-3.5 h-3.5" /> Download
                                        </button>
                                        <button @click="deleteArtefact(art)" class="p-1.5 rounded-lg text-red-500 hover:bg-red-100 dark:hover:bg-red-900/50" title="Delete this file">
                                            <IconTrash class="w-3.5 h-3.5" />
                                        </button>
                                    </div>
                                </li>
                            </ul>
                        </div>
                    </template>
            </div><!-- /work area -->
        </div>
    </div>
</template>

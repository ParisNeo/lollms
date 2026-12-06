

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue';
import { storeToRefs } from 'pinia';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';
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
import IconCode from '../../assets/icons/IconCode.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconPlayCircle from '../../assets/icons/IconPlayCircle.vue';

const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();
const { activeDiscussionArtefacts, generationInProgress } = storeToRefs(discussionsStore);

// ── Voice Projects registry ───────────────────────────────────────────────
// Each "voice project" is backed by a real discussion (its workspace stores
// the source audio + generated HTML), but the visualizer maintains its OWN
// curated list (persisted in localStorage) so these projects never clutter the
// main discussion sidebar. Deleting a project removes both the registry entry
// and the underlying discussion.
const PROJECTS_STORAGE_KEY = 'lollms_voice_visualizer_projects';
const projects = ref([]);          // [{ id, discussionId, title, createdAt }]
const activeProjectId = ref(null);

const activeProject = computed(() =>
    projects.value.find(p => p.id === activeProjectId.value) || null
);

function loadProjects() {
    try {
        const raw = localStorage.getItem(PROJECTS_STORAGE_KEY);
        if (raw) {
            const parsed = JSON.parse(raw);
            if (Array.isArray(parsed)) projects.value = parsed;
        }
    } catch (e) {
        console.warn('Failed to parse voice projects registry:', e);
        projects.value = [];
    }
}

function persistProjects() {
    try {
        localStorage.setItem(PROJECTS_STORAGE_KEY, JSON.stringify(projects.value));
    } catch (e) {
        console.warn('Failed to persist voice projects registry:', e);
    }
}

// --- Recording / transcription state ---
const mediaRecorder = ref(null);
const audioChunks = ref([]);
const isRecording = ref(false);
const recordedAudioBlob = ref(null);
const recordedAudioUrl = ref(null);
const sourceAudioUploaded = ref(false);   // has the source audio been persisted to the project workspace
const isTranscribing = ref(false);
const transcript = ref('');
const timedSegments = ref([]);
const sourceMode = ref('audio'); // 'audio' | 'text'
const manualText = ref('');
const vizLanguage = ref('auto');

// --- Visual design instruction state ---
const visualStyle = ref('Cyberpunk neon equalizer with glowing bars');
const library = ref('gsap'); // gsap | anime | d3 | three | vanilla
const syncFocus = ref('Highlight key words in large kinetic typography that pop when spoken, matching the audio rhythm.');
const notesPrompt = ref('');

// --- Conversation / artefact state ---
const isSending = ref(false);
const vizDiscussionId = ref(null);

// --- Live preview (served HTML + audio) ---
const showPreview = ref(false);
const previewNonce = ref(Date.now());  // cache-busts the iframe on regeneration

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

// The recorded/imported source audio is persisted into the project workspace
// under a deterministic name so the generated HTML can reference it with a
// plain relative <audio src="...">. We keep the REAL container extension
// (webm / mp4 / ogg / wav) because MediaRecorder's default blob type is not
// WAV on most browsers, and the static file server infers the Content-Type
// from the extension — a .wav name wrapping WebM bytes would fail to decode.
const AUDIO_ASSET_BASENAME = 'viz_audio';
const SEGMENTS_ASSET_NAME = 'viz_segments.json';

// The dedicated "Visualizer Engineer" persona. Voice-project generation must
// NOT inherit the user's currently-loaded chat persona (which can be playful,
// in-character, or refuse to emit raw HTML). We pin this self-contained system
// block and force `personality_id: null` on the generation request so this
// specialist instruction is the only behavioural framing the model receives.
const VISUALIZER_PERSONA =
    'You are a senior motion-graphics & front-end engineer specialising in single-file, ' +
    'offline HTML visualizers that synchronise kinetic typography and animation to an audio track. ' +
    'You always:\n' +
    '- Emit ONE complete self-contained HTML document (inline CSS + JS), wrapped in a single ```html code block, with no prose outside it besides a one-line summary.\n' +
    '- Read a JSON array of timed segments `[{start,end,text}]` (seconds, absolute from the audio start) and drive every visual element from those exact start/end times inside a requestAnimationFrame loop that reads `audio.currentTime` — never setTimeout for sync.\n' +
    '- Load the bundled audio via a relative <audio id="viz-audio" src="<AUDIO_FILENAME>" preload="auto"> element (the filename is given to you) and provide a visible play/pause control.\n' +
    '- Keep everything offline: no external CDN, no base64-inlined audio, no server calls.\n' +
    '- Respect the requested visual style, animation library, and sync focus exactly.\n';

function audioExtensionForBlob(blobOrFile) {
    const type = (blobOrFile && blobOrFile.type || '').toLowerCase();
    if (type.includes('webm')) return 'webm';
    if (type.includes('ogg')) return 'ogg';
    if (type.includes('mp4') || type.includes('m4a') || type.includes('aac')) return 'm4a';
    if (type.includes('mpeg') || type.includes('mp3')) return 'mp3';
    if (type.includes('wav')) return 'wav';
    // Fall back to the source filename's extension when available.
    const name = blobOrFile && blobOrFile.name;
    if (name && name.includes('.')) {
        const ext = name.split('.').pop().toLowerCase();
        if (['webm', 'ogg', 'm4a', 'mp3', 'wav'].includes(ext)) return ext;
    }
    return 'webm';
}

const sourceAudioAssetName = ref(`${AUDIO_ASSET_BASENAME}.webm`);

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

// The single most recent HTML artefact (for preview).
const previewArtefact = computed(() =>
    Array.isArray(latestHtmlArtefact.value) ? latestHtmlArtefact.value[0] || null : null
);

// Every artefact in the project (deduped to latest version, newest first).
// Surfaces the source audio alongside the generated HTML so both appear in
// the "Generated Files" panel and participate in bundle export.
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
    // A project restored from disk has its segments (and audio artefact)
    // persisted even though the in-memory blob is empty — treat restored
    // segments as a valid source so regeneration stays available.
    return !!recordedAudioBlob.value || transcript.value.trim().length > 0 || timedSegments.value.length > 0;
});
const isBusy = computed(() => isRecording.value || isTranscribing.value);

// The served preview URL: point the iframe at the WORKSPACE path of the HTML
// file (not the /artefacts/{title}/html endpoint) so the generated file's
// relative `<audio src="viz_audio.wav">` resolves to the sibling workspace
// audio file and plays in-sync.
const previewUrl = computed(() => {
    if (!vizDiscussionId.value || !previewArtefact.value) return null;
    const title = previewArtefact.value.title || '';
    return `/api/discussions/${vizDiscussionId.value}/workspace/${encodeURI(title)}?v=${previewNonce.value}`;
});

// ── Project management ────────────────────────────────────────────────────
async function createProject() {
    const title = (window.prompt('Name this voice project:', 'New Visualizer') || '').trim();
    if (!title) return;
    try {
        const response = await apiClient.post('/api/discussions', { group_id: null });
        const discussion = response.data;
        discussionsStore.discussions[discussion.id] = discussion;
        try {
            await apiClient.put(`/api/discussions/${discussion.id}/title`, { title });
        } catch (e) { /* non-fatal */ }

        const project = {
            id: discussion.id,
            discussionId: discussion.id,
            title,
            createdAt: new Date().toISOString()
        };
        projects.value.unshift(project);
        persistProjects();
        await selectProject(project.id);
        uiStore.addNotification(`Created voice project "${title}".`, 'success');
    } catch (e) {
        console.warn('Could not create the voice project:', e);
        uiStore.addNotification('Could not create the voice project.', 'error');
    }
}

async function selectProject(projectId) {
    const project = projects.value.find(p => p.id === projectId);
    if (!project) return;
    activeProjectId.value = projectId;
    vizDiscussionId.value = project.discussionId;
    // Reset per-project capture state.
    resetCaptureState();
    showPreview.value = false;
    try {
        await discussionsStore.selectDiscussion(project.discussionId);
    } catch (e) {
        console.warn('Could not load the project discussion:', e);
    }
    // Re-hydrate the previously persisted timing data so the transcript and
    // segments are visible immediately when returning to a project.
    await restorePersistedSegments(project.discussionId);
}

/**
 * Restore `timedSegments` + `transcript` from the project's persisted
 * `viz_segments.json` artefact (written by `persistTimedSegments`). Silent
 * no-op when the artefact is absent or unreadable.
 */
async function restorePersistedSegments(discussionId) {
    if (!discussionId) return;
    if (typeof discussionsStore.fetchArtefacts === 'function') {
        try { await discussionsStore.fetchArtefacts(discussionId); } catch (_) { /* noop */ }
    }
    const artifacts = Array.isArray(activeDiscussionArtefacts.value) ? activeDiscussionArtefacts.value : [];
    // Resolve the real stored audio filename (extension may differ from the
    // default .webm) so the prompt references the actual artefact.
    const audioArt = artifacts.find(a => a && typeof a.title === 'string' && a.title.startsWith(AUDIO_ASSET_BASENAME));
    if (audioArt) sourceAudioAssetName.value = audioArt.title;
    const hasSegments = artifacts.some(a => a && a.title === SEGMENTS_ASSET_NAME);
    if (!hasSegments) return;
    try {
        const raw = await discussionsStore.fetchArtefactContent(discussionId, SEGMENTS_ASSET_NAME);
        const parsed = JSON.parse(raw);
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

async function deleteProject(projectId) {
    const project = projects.value.find(p => p.id === projectId);
    if (!project) return;
    const confirmed = await uiStore.showConfirmation({
        title: `Delete voice project "${project.title}"?`,
        message: 'This permanently deletes the project, its source audio, and generated files.',
        confirmText: 'Delete',
        danger: true
    });
    if (!confirmed?.confirmed && confirmed !== true) return;
    try {
        await apiClient.delete(`/api/discussions/${project.discussionId}`);
    } catch (e) {
        console.warn('Failed to delete underlying discussion:', e);
    }
    projects.value = projects.value.filter(p => p.id !== projectId);
    persistProjects();
    if (activeProjectId.value === projectId) {
        activeProjectId.value = null;
        vizDiscussionId.value = null;
        resetCaptureState();
        showPreview.value = false;
    }
    uiStore.addNotification('Voice project deleted.', 'success');
}

function resetCaptureState() {
    transcript.value = '';
    timedSegments.value = [];
    manualText.value = '';
    sourceAudioUploaded.value = false;
    if (recordedAudioUrl.value) {
        try { URL.revokeObjectURL(recordedAudioUrl.value); } catch (_) { /* noop */ }
    }
    recordedAudioBlob.value = null;
    recordedAudioUrl.value = null;
}

// ── Recording helpers ─────────────────────────────────────────────────────
function toggleRecording() {
    if (isRecording.value) stopRecording();
    else startRecording();
}

async function startRecording() {
    if (!activeProjectId.value) {
        uiStore.addNotification('Create or select a voice project first.', 'warning');
        return;
    }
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
        mediaRecorder.value.onstop = async () => {
            recordedAudioBlob.value = new Blob(audioChunks.value, { type: 'audio/wav' });
            recordedAudioUrl.value = URL.createObjectURL(recordedAudioBlob.value);
            stream.getTracks().forEach(t => t.stop());
            // Persist the source audio into the project workspace so the
            // generated HTML has a stable file to sync against.
            await persistSourceAudio();
        };
        mediaRecorder.value.start();
        isRecording.value = true;
        sourceMode.value = 'audio';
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

async function handleFileUpload(event) {
    const file = event.target.files[0];
    if (file) {
        if (!activeProjectId.value) {
            uiStore.addNotification('Create or select a voice project first.', 'warning');
            event.target.value = '';
            return;
        }
        recordedAudioBlob.value = file;
        recordedAudioUrl.value = URL.createObjectURL(file);
        sourceMode.value = 'audio';
        await persistSourceAudio();
    }
    event.target.value = '';
}

/**
 * Upload the recorded/imported source audio into the active project's
 * workspace under the deterministic name `viz_audio.wav`, so the generated
 * HTML's relative `<audio src>` resolves offline and in the live preview.
 */
async function persistSourceAudio() {
    if (!vizDiscussionId.value || !recordedAudioBlob.value) return;
    sourceAudioUploaded.value = false;
    // Derive the on-disk filename from the blob's real container so the static
    // file server serves the correct Content-Type (webm/m4a/ogg/mp3/wav).
    const ext = audioExtensionForBlob(recordedAudioBlob.value);
    const assetName = `${AUDIO_ASSET_BASENAME}.${ext}`;

    // Register the audio as a FIRST-CLASS artefact (not a raw workspace file)
    // so it appears in the project's file list, is downloadable, and is
    // included in the .lab bundle — exactly like visualizer.html. auto_load is
    // false so the binary audio is not pulled into the chat context.
    const file = new File([recordedAudioBlob.value], assetName, {
        type: recordedAudioBlob.value.type || 'application/octet-stream'
    });
    try {
        const info = await discussionsStore.addArtefact(vizDiscussionId.value, file, {
            auto_load: false,
            transcribe_audio: false
        });
        // The backend may normalise/rename the stored artefact; capture whatever
        // title it actually persisted so the HTML references the real filename.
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
 * Persist the EXACT timed-segment JSON handed to the LLM as a first-class
 * `viz_segments.json` artefact, mirroring the audio persistence so the
 * project's "Generated Files" always shows the two inputs the visualizer was
 * built from: the source audio and the structured timing data.
 */
async function persistTimedSegments() {
    if (!vizDiscussionId.value) return;
    if (!Array.isArray(timedSegments.value) || timedSegments.value.length === 0) return;
    const normalized = timedSegments.value.map(seg => ({
        start: Number(seg.start) || 0,
        end: seg.end != null ? (Number(seg.end) || 0) : null,
        text: (seg.text || '').trim()
    }));
    const json = JSON.stringify(normalized);
    const file = new File([json], SEGMENTS_ASSET_NAME, { type: 'application/json' });
    try {
        await discussionsStore.addArtefact(vizDiscussionId.value, file, {
            auto_load: false,
            transcribe_audio: false
        });
        if (typeof discussionsStore.fetchArtefacts === 'function') {
            try { await discussionsStore.fetchArtefacts(vizDiscussionId.value); } catch (_) { /* noop */ }
        }
    } catch (e) {
        console.warn('Could not save the timestamped transcription as an artefact:', e);
        uiStore.addNotification('Could not save the timestamped transcription to the project.', 'error');
    }
}

async function runTranscription() {
    if (!recordedAudioBlob.value) {
        uiStore.addNotification('Record or upload audio first.', 'warning');
        return;
    }
    isTranscribing.value = true;
    transcript.value = '';
    timedSegments.value = [];
    try {
        const lang = vizLanguage.value === 'auto' ? null : vizLanguage.value;
        const result = await discussionsStore.transcribeTimestamped(recordedAudioBlob.value, lang);
        const segments = (result && Array.isArray(result.segments)) ? result.segments : [];
        timedSegments.value = segments;
        const joinedSegments = segments
            .map(seg => (seg.text || '').trim())
            .filter(Boolean)
            .join('\n');
        transcript.value = (result && result.text && result.text.trim()) || joinedSegments || '';

        if (timedSegments.value.length > 0) {
            await persistTimedSegments();
        }

        if (!transcript.value && timedSegments.value.length === 0) {
            uiStore.addNotification(
                'Transcription returned no text. You can still type the transcript below and build the visualizer.',
                'warning'
            );
        } else if (timedSegments.value.length <= 1 && transcript.value.length > 40) {
            uiStore.addNotification(
                'The STT engine returned a single un-timed segment. The visualizer will pace the animation from the text instead of exact timestamps.',
                'info'
            );
        }
    } catch (e) {
        console.warn('Timestamped transcription failed:', e);
        uiStore.addNotification('Timestamped transcription failed.', 'error');
    } finally {
        isTranscribing.value = false;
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
        // No timestamps available: give the model a clean line list and tell
        // it the timeline is unknown, so it can pace evenly.
        return manualText.value.trim();
    }
    if (timedSegments.value.length > 0) {
        // Present BOTH a readable numbered timeline and the strict JSON so the
        // model cannot miss the per-segment start/end offsets. The readable
        // form makes it obvious how many segments exist and their exact times,
        // which drives accurate on-screen positioning.
        const readable = timedSegments.value.map((seg, i) => {
            const start = (Number(seg.start) || 0).toFixed(3);
            const end = seg.end != null ? (Number(seg.end) || 0).toFixed(3) : '?';
            return `${i + 1}. [${start}s → ${end}s] ${(seg.text || '').trim()}`;
        }).join('\n');
        const strict = JSON.stringify(timedSegments.value.map(seg => ({
            start: Number(seg.start) || 0,
            end: seg.end != null ? (Number(seg.end) || 0) : null,
            text: (seg.text || '').trim()
        })));
        return `Human-readable timed segments (start → end in seconds):\n${readable}\n\nSTRICT JSON (use this to drive the timeline):\n${strict}`;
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
    const timed = buildTimedTranscriptBlock();
    const langInstr = resolveLanguageInstruction();
    // A project restored from disk has the audio persisted as an artefact even
    // though the in-memory blob is gone. Detect either the live blob OR an
    // existing source-audio artefact so the prompt keeps the audio-sync branch.
    const hasAudioArtefact = Array.isArray(activeDiscussionArtefacts.value)
        && activeDiscussionArtefacts.value.some(
            a => a && typeof a.title === 'string' && a.title.startsWith(AUDIO_ASSET_BASENAME)
        );
    const hasAudio = sourceMode.value === 'audio' && (!!recordedAudioBlob.value || hasAudioArtefact);

    const audioFile = sourceAudioAssetName.value; // e.g. viz_audio.webm
    const syncClause = hasAudio
        ? `1. Produce a SINGLE self-contained HTML file (inline CSS + JS) that plays the audio and animates in lock-step with the spoken text using the provided timestamps. Drive all animation from a requestAnimationFrame loop reading audio.currentTime; do NOT rely on setTimeout for timing.\n` +
          `2. The source audio is ALREADY available next to this HTML file under the filename "${audioFile}". Reference it with exactly this relative path and nothing else:\n   <audio id="viz-audio" src="${audioFile}" preload="auto"></audio>\n   Do NOT invent a different filename, do NOT use an absolute path, and do NOT base64-inline the audio. Wire a visible play/pause control that calls play() on that element.\n` +
          `3. Snap every visual element (kinetic typography, bars, charts, words) to each segment's start/end times from the STRICT JSON above. Each segment's start and end are absolute seconds from the beginning of the audio file.\n`
        : `1. Produce a SINGLE self-contained HTML file (inline CSS + JS). There is NO audio file: render the text as a timed animation paced by an internal clock (requestAnimationFrame elapsed ms). Use the provided segment start/end times (in seconds) as the schedule for when each phrase becomes active.\n` +
          `2. Include a visible Play/Restart control that starts (and loops) the animation timeline. Do NOT reference any <audio> element or external audio file.\n` +
          `3. Snap every visual element (kinetic typography, bars, charts, words) to each segment's start/end times.\n`;

    return (
        `${VISUALIZER_PERSONA}\n` +
        `=== TIMED TRANSCRIPT (seconds; JSON when available: [{start,end,text}]) ===\n${timed}\n=== END TIMED TRANSCRIPT ===\n\n` +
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
            'Add transcript text before building — transcribe the audio or type the text to visualize.',
            'warning'
        );
        return;
    }
    if (isSending.value) return;
    isSending.value = true;
    try {
        // Ensure the source audio is persisted before the assistant builds the
        // synced HTML (it references the bundled audio file).
        if (sourceMode.value === 'audio' && recordedAudioBlob.value && !sourceAudioUploaded.value) {
            await persistSourceAudio();
        }
        // Generation must run under the dedicated VISUALIZER_PERSONA (embedded
        // in the prompt), NOT the user's currently-loaded chat persona. Passing
        // `personality_id: null` explicitly drops the active persona so the
        // specialist instruction is the only behavioural framing the model sees.
        await discussionsStore.sendMessage({
            prompt: buildVisualizerPrompt(userInstruction),
            personality_id: null,
            discussionId: vizDiscussionId.value
        });
        // The HTML artefact is committed asynchronously as the model streams its
        // response, so a single immediate refresh can race ahead of it. Poll a
        // few times until an HTML artefact appears, then reveal the preview.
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
            uiStore.addNotification('The visualizer HTML is still generating — check Generated Files shortly.', 'info');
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

function sendNotes() {
    const instruction = notesPrompt.value.trim();
    if (!instruction) {
        uiStore.addNotification('Type a comment or modification request.', 'warning');
        return;
    }
    const text = instruction;
    notesPrompt.value = '';
    sendVisualizerRequest(`Revise/upgrade the existing HTML visualizer per this feedback: "${text}". Keep the audio in sync and return the updated file.`);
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
        // If the deleted file was the one on screen, hide the stale preview.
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
    // Use the real on-disk names of ALL project artefacts (audio + HTML). The
    // stored filename is `<title>` when the title already carries its
    // extension, otherwise `<title><file_ext>`; guard against double extension.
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

onMounted(() => {
    loadProjects();
});

onUnmounted(() => {
    if (recordedAudioUrl.value) {
        try { URL.revokeObjectURL(recordedAudioUrl.value); } catch (_) { /* noop */ }
    }
});

// When the user regenerates, auto-refresh the preview if it is open so they
// see the latest HTML without re-clicking.
watch(() => previewArtefact.value?.updated_at, () => {
    if (showPreview.value) previewNonce.value = Date.now();
});
</script>

<template>
    <div class="p-6 h-full w-full overflow-y-auto custom-scrollbar">
        <div class="w-full max-w-6xl mx-auto">
             <div class="grid grid-cols-1 md:grid-cols-[15rem_minmax(0,1fr)] gap-6 items-start">
                 <!-- ── LEFT: PROJECT LIST PANEL ──────────────────────────── -->
                 <aside class="w-full min-w-0 md:sticky md:top-0">
                     <div class="bg-white dark:bg-gray-800 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md overflow-hidden flex flex-col">
                         <div class="p-3 border-b dark:border-gray-700 bg-gray-50/60 dark:bg-gray-900/40 flex items-center justify-between">
                             <span class="text-[10px] font-black uppercase tracking-widest text-gray-500">Voice Projects ({{ projects.length }})</span>
                             <button @click="createProject" class="p-1.5 rounded-lg text-indigo-600 hover:bg-indigo-100 dark:hover:bg-indigo-900/40" title="New voice project">
                                 <IconPlus class="w-4 h-4" />
                             </button>
                         </div>

                         <div v-if="projects.length === 0" class="p-4 text-center text-[11px] text-gray-400 italic">
                             No voice projects yet.<br>Create one here.
                         </div>

                         <ul v-else class="p-1.5 space-y-0.5 max-h-[70vh] overflow-y-auto custom-scrollbar">
                             <li v-for="project in projects" :key="project.id">
                                 <div
                                     class="group flex items-center justify-between gap-1.5 px-2.5 py-2 rounded-xl border transition-all cursor-pointer"
                                     :class="activeProjectId === project.id
                                         ? 'bg-indigo-50 dark:bg-indigo-900/30 border-indigo-500/40 text-indigo-700 dark:text-indigo-300'
                                         : 'border-transparent text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800'"
                                     @click="selectProject(project.id)"
                                 >
                                     <div class="flex items-center gap-2 min-w-0">
                                         <IconFolder class="w-4 h-4 shrink-0 text-indigo-500" />
                                         <span class="truncate text-xs font-medium">{{ project.title }}</span>
                                     </div>
                                     <button
                                         @click.stop="deleteProject(project.id)"
                                         class="p-1 rounded-md text-red-500 opacity-0 group-hover:opacity-100 hover:bg-red-100 dark:hover:bg-red-900/50 shrink-0 transition-opacity"
                                         title="Delete project"
                                     >
                                         <IconTrash class="w-3.5 h-3.5" />
                                     </button>
                                 </div>
                             </li>
                         </ul>

                         <div class="p-2 border-t dark:border-gray-700">
                             <button @click="createProject" class="btn btn-primary btn-xs w-full flex items-center justify-center gap-1.5">
                                 <IconPlus class="w-3.5 h-3.5" />
                                 <span>New Voice Project</span>
                             </button>
                         </div>
                     </div>
                 </aside>

                 <!-- ── RIGHT: MAIN WORK AREA ─────────────────────────────── -->
                 <div class="w-full min-w-0 space-y-6">

             <!-- ── No project selected ──────────────────────────────────── -->
             <div v-if="!activeProject" class="text-center py-10 text-sm text-gray-400 italic">
                Select or create a voice project above to begin.
            </div>

            <!-- ── ACTIVE PROJECT ───────────────────────────────────────── -->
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
                            <li v-for="(seg, i) in timedSegments" :key="i">[{{ formatTimestamp(seg.start) }} → {{ seg.end != null ? formatTimestamp(seg.end) : '…' }}] {{ seg.text }}</li>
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

                    <div class="flex justify-end">
                        <button @click="generateVisualizer" :disabled="isSending || generationInProgress" class="btn btn-primary px-6 py-2.5 rounded-xl shadow-lg flex items-center gap-2">
                            <IconAnimateSpin v-if="isSending || generationInProgress" class="w-4 h-4 animate-spin" />
                            <IconSparkles v-else class="w-4 h-4" />
                            <span>Build Visualizer</span>
                        </button>
                    </div>

                    <div class="flex items-end gap-2 pt-2 border-t dark:border-gray-700">
                        <textarea v-model="notesPrompt" rows="2" class="input-field flex-1 text-sm resize-none" placeholder="Comment or request a change… e.g. make the bars blue and add a bouncing title" @keydown.enter.exact.prevent="sendNotes"></textarea>
                        <button @click="sendNotes" :disabled="isSending || generationInProgress || !notesPrompt.trim()" class="btn btn-secondary px-5 py-3 rounded-xl flex items-center gap-2">
                            <IconSend class="w-4 h-4" />
                            <span>Send</span>
                        </button>
                    </div>
                </div>

                <!-- Live preview player (served HTML + audio) -->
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

                </div><!-- /right work area -->
            </div><!-- /two-column layout -->
        </div>
    </div>
</template>

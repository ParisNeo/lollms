
<script setup>
import { ref, computed, onMounted, watch } from 'vue';
import { storeToRefs } from 'pinia';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';
import apiClient from '../../services/api';

import IconMicrophone from '../../assets/icons/IconMicrophone.vue';
import IconStopCircle from '../../assets/icons/IconStopCircle.vue';
import IconPlayCircle from '../../assets/icons/IconPlayCircle.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconArrowUpTray from '../../assets/icons/IconArrowUpTray.vue';
import IconDocumentText from '../../assets/icons/IconDocumentText.vue';
import IconArrowDownTray from '../../assets/icons/IconArrowDownTray.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconSend from '../../assets/icons/IconSend.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconEye from '../../assets/icons/IconEye.vue';

const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();
const { activeDiscussionArtefacts, messages, generationInProgress, currentDiscussionId } = storeToRefs(discussionsStore);

// --- Recording & transcription state ---
const mediaRecorder = ref(null);
const audioChunks = ref([]);
const isRecording = ref(false);
const recordedAudioBlob = ref(null);
const recordedAudioUrl = ref(null);
const isTranscribing = ref(false);
const transcript = ref('');
const transcriptSegments = ref([]);
const enableDiarization = ref(false);
const voiceSampleFiles = ref([]);
const meetingTitle = ref('');
const memoLanguage = ref('auto');

// Languages offered for transcription + document generation. `auto` lets the
// STT engine detect the spoken language and instructs the assistant to keep
// the transcript's original language in the generated memo.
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

// --- Conversation / memo discussion state ---
const meetingDiscussionId = ref(null);
const memoPrompt = ref('');
const isSending = ref(false);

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
const isBusy = computed(() => isRecording.value || isTranscribing.value);

const QUICK_FORMATS = [
    { label: 'Markdown', ext: 'md' },
    { label: 'Word', ext: 'docx' },
    { label: 'Excel', ext: 'xlsx' },
    { label: 'PowerPoint', ext: 'pptx' },
    { label: 'PDF', ext: 'pdf' }
];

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
            recordedAudioBlob.value = new Blob(audioChunks.value, { type: 'audio/wav' });
            recordedAudioUrl.value = URL.createObjectURL(recordedAudioBlob.value);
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

function handleFileUpload(event) {
    const file = event.target.files[0];
    if (file) {
        recordedAudioBlob.value = file;
        recordedAudioUrl.value = URL.createObjectURL(file);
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
    isTranscribing.value = true;
    transcript.value = '';
    transcriptSegments.value = [];
    try {
        const lang = memoLanguage.value === 'auto' ? null : memoLanguage.value;
        if (enableDiarization.value) {
            const result = await discussionsStore.transcribeAudioDiarized(
                recordedAudioBlob.value,
                voiceSampleFiles.value,
                lang
            );
            if (result && typeof result === 'object') {
                transcript.value = formatDiarizedTranscript(result.segments, result.text);
                transcriptSegments.value = Array.isArray(result.segments) ? result.segments : [];
            } else if (typeof result === 'string') {
                transcript.value = result;
            }
        } else {
            const text = await discussionsStore.transcribeAudio(recordedAudioBlob.value, lang);
            if (text) transcript.value = text;
        }
        if (!transcript.value) {
            uiStore.addNotification('Transcription returned no text.', 'warning');
        }
    } finally {
        isTranscribing.value = false;
    }
}

function formatDiarizedTranscript(segments, fallbackText) {
    if (!Array.isArray(segments) || segments.length === 0) {
        return fallbackText || '';
    }
    return segments
        .map(seg => {
            const label = seg.speaker || 'Speaker';
            const body = (seg.text || '').trim();
            const start = typeof seg.start === 'number' ? formatTimestamp(seg.start) : null;
            const prefix = start ? `[${start}] ${label}` : label;
            return body ? `${prefix}: ${body}` : `${prefix}:`;
        })
        .join('\n\n')
        .trim();
}

function formatTimestamp(seconds) {
    const s = Math.max(0, Math.floor(seconds));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

/**
 * Ensure a dedicated discussion exists for this meeting so its artefacts are
 * grouped together and downloadable through the standard artefacts pipeline.
 * Resolves to the discussion id (created on demand).
 */
async function ensureMeetingDiscussion() {
    if (meetingDiscussionId.value) {
        if (currentDiscussionId.value !== meetingDiscussionId.value) {
            await discussionsStore.selectDiscussion(meetingDiscussionId.value);
        }
        return meetingDiscussionId.value;
    }
    const title = (meetingTitle.value || 'Meeting Memo').trim();
    const response = await apiClient.post('/api/discussions', { group_id: null });
    const discussion = response.data;
    meetingDiscussionId.value = discussion.id;
    discussionsStore.discussions[discussion.id] = discussion;
    await discussionsStore.selectDiscussion(discussion.id);
    try {
        await apiClient.put(`/api/discussions/${discussion.id}/title`, { title });
    } catch (e) { /* non-fatal */ }
    return discussion.id;
}

function buildMemoRequest(userInstruction) {
    const transcriptBlock = transcript.value.trim();
    const languageInstruction = resolveLanguageInstruction();
    return (
        `You are my meeting-memo assistant. Below is the (possibly diarized) transcript of a meeting titled "${meetingTitle.value || 'Untitled Meeting'}".\n\n` +
        `=== MEETING TRANSCRIPT (editable source of truth) ===\n${transcriptBlock}\n=== END TRANSCRIPT ===\n\n` +
        `Based on this transcript, ${userInstruction}${languageInstruction}`
    );
}

/**
 * Build the trailing language directive appended to every memo request.
 * For a concrete language we name it explicitly so all generated artefacts
 * (documents, spreadsheets, slides) are authored in that language; for
 * `auto` we instruct the assistant to mirror the transcript's own language.
 */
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

// Downloads must go through apiClient so the JWT Authorization header is
// attached. A plain `<a href>` navigation drops the Bearer token and the
// backend answers 401 {"detail":"Not authenticated"}. We therefore fetch the
// file as a blob and save it via a temporary object URL.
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

watch(currentDiscussionId, (newId) => {
    if (newId && !meetingDiscussionId.value) {
        meetingDiscussionId.value = newId;
    }
});

onMounted(() => {
    if (currentDiscussionId.value) {
        meetingDiscussionId.value = currentDiscussionId.value;
    }
});
</script>

<template>
    <div class="p-6 h-full overflow-y-auto custom-scrollbar">
        <div class="max-w-5xl mx-auto space-y-6">
            <!-- Header -->
            <div class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-4">
                <div class="flex items-center justify-between border-b dark:border-gray-700 pb-3 gap-4 flex-wrap">
                    <div>
                        <h3 class="text-lg font-bold text-gray-900 dark:text-white flex items-center gap-2">
                            <IconDocumentText class="w-5 h-5 text-amber-500" />
                            <span>Meeting Memo</span>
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
                <div v-if="artefacts.length" class="space-y-2 pt-2">
                    <span class="text-[10px] font-black uppercase tracking-widest text-gray-400">Generated Files</span>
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
        </div>
    </div>
</template>

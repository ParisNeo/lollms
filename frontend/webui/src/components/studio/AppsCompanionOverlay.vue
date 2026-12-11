
<!-- frontend/webui/src/components/studio/AppsCompanionOverlay.vue -->
<script setup>
/**
 * Companion overlay for the Apps Studio.
 *
 * Two jobs, one surface:
 *  - **Chat**: the app's own `LollmsDiscussion`, so asking the LLM to change
 *    the code feeds straight into the same conversation the app lives in.
 *  - **Versions**: because every app file IS a discussion artefact, each save
 *    already produced a version. The overlay reads that chain back, shows a
 *    diff against the live file and can restore any version.
 *
 * The launcher is an animated SVG mascot that reacts to what is happening
 * (idle / thinking / browsing versions) instead of a plain text button.
 */
import { ref, computed, watch, nextTick, onMounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useAppsStore } from '../../stores/apps';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';

import IconChatBubbleLeftRight from '../../assets/icons/IconChatBubbleLeftRight.vue';
import IconClock from '../../assets/icons/IconClock.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconCode from '../../assets/icons/IconCode.vue';
import IconMinus from '../../assets/icons/IconMinus.vue';

const props = defineProps({
    open: { type: Boolean, default: false },
    /** File the Versions tab should open on (set by the workspace's History button). */
    initialFile: { type: String, default: '' },
    /** 'chat' | 'versions' */
    initialTab: { type: String, default: 'chat' },
});
const emit = defineEmits(['update:open', 'refresh']);

const appsStore = useAppsStore();
const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();

const { activeAppId, activeApp, files, fileList, canEdit } = storeToRefs(appsStore);
const { messages, generationInProgress } = storeToRefs(discussionsStore);

const isOpen = computed({
    get: () => props.open,
    set: (value) => emit('update:open', value),
});

const activeTab = ref('chat');

// ── Chat ────────────────────────────────────────────────────────────────────
const prompt = ref('');
const isSending = ref(false);
const chatScroll = ref(null);
const changedPaths = ref([]);

const isGenerating = computed(
    () => isSending.value || Boolean(generationInProgress?.value)
);

const canSend = computed(
    () => Boolean(activeAppId.value) && prompt.value.trim().length > 0 && !isGenerating.value
);

/**
 * What the mascot is doing right now, which drives its animation:
 * `thinking` while the model works, `reading` on the versions tab, else `idle`.
 */
const mascotMood = computed(() => {
    if (isGenerating.value) return 'thinking';
    if (activeTab.value === 'versions') return 'reading';
    return 'idle';
});

const MASCOT_HINTS = {
    idle: 'Ask me for a change',
    thinking: 'Thinking it through…',
    reading: 'Browsing the timeline',
};

const mascotHint = computed(() => MASCOT_HINTS[mascotMood.value]);

async function scrollChatToBottom() {
    await nextTick();
    const node = chatScroll.value;
    if (node) node.scrollTop = node.scrollHeight;
}

async function ensureDiscussion() {
    const id = activeAppId.value;
    if (!id) return;
    // The app's discussion is tagged `app_project_kind`, so it never appears in
    // the normal chat list while the full generation pipeline stays available.
    await discussionsStore.selectDiscussion(id, null, true);
}

function _versionSnapshot() {
    const snapshot = new Map();
    for (const entry of fileList.value || []) {
        snapshot.set(entry.path, entry.version);
    }
    return snapshot;
}

async function sendPrompt() {
    const text = prompt.value.trim();
    const appId = activeAppId.value;
    if (!text || !appId || isGenerating.value) return;

    prompt.value = '';
    isSending.value = true;
    changedPaths.value = [];
    await scrollChatToBottom();

    const before = _versionSnapshot();
    try {
        await discussionsStore.sendMessage({ prompt: text });
        // The assistant writes through the artefact system, so re-reading the
        // bundle is what makes its edits appear in the editor and the preview.
        await appsStore.loadApp(appId);
        changedPaths.value = [..._versionSnapshot().entries()]
            .filter(([path, version]) => before.get(path) !== version)
            .map(([path]) => path);
        emit('refresh');
    } catch (e) {
        uiStore.addNotification('The assistant could not answer. Check the task manager.', 'error');
    } finally {
        isSending.value = false;
        await scrollChatToBottom();
    }
}

async function stopGeneration() {
    if (typeof discussionsStore.stopGeneration !== 'function') return;
    try {
        await discussionsStore.stopGeneration();
    } catch (e) {
        // Stopping is best-effort: the generation may already have finished.
    }
}

// ── Versions ────────────────────────────────────────────────────────────────
const versionPath = ref('');
const versions = ref([]);
const isLoadingVersions = ref(false);
const selectedVersion = ref(null);
const versionContent = ref('');
const isLoadingVersionContent = ref(false);
const isReverting = ref(false);

const currentContent = computed(() => files.value[versionPath.value] ?? '');

/** What restoring the selected version would change in the live file. */
const diff = computed(() => {
    if (selectedVersion.value === null) return null;
    return computeDiff(currentContent.value, versionContent.value);
});

/**
 * Minimal, honest line diff: trim the common prefix/suffix, then report the
 * changed middle. Cheap enough to run on every selection, and it never claims
 * to be a full LCS alignment.
 */
function computeDiff(before, after) {
    const oldLines = String(before ?? '').split('\n');
    const newLines = String(after ?? '').split('\n');

    let start = 0;
    while (start < oldLines.length && start < newLines.length && oldLines[start] === newLines[start]) {
        start += 1;
    }
    let endOld = oldLines.length - 1;
    let endNew = newLines.length - 1;
    while (endOld >= start && endNew >= start && oldLines[endOld] === newLines[endNew]) {
        endOld -= 1;
        endNew -= 1;
    }

    return {
        contextBefore: oldLines.slice(Math.max(0, start - 3), start),
        removed: oldLines.slice(start, endOld + 1),
        added: newLines.slice(start, endNew + 1),
        contextAfter: oldLines.slice(endOld + 1, Math.min(oldLines.length, endOld + 4)),
        hasChanges: endOld >= start || endNew >= start,
    };
}

async function loadVersions(path = versionPath.value) {
    const appId = activeAppId.value;
    if (!appId || !path) {
        versions.value = [];
        return;
    }
    isLoadingVersions.value = true;
    selectedVersion.value = null;
    versionContent.value = '';
    try {
        const data = await appsStore.fetchFileHistory(appId, path);
        versions.value = Array.isArray(data?.versions) ? data.versions : [];
    } catch (e) {
        versions.value = [];
        uiStore.addNotification('Could not load this file’s versions.', 'error');
    } finally {
        isLoadingVersions.value = false;
    }
}

async function previewVersion(entry) {
    const appId = activeAppId.value;
    if (!appId || !versionPath.value || !entry) return;
    selectedVersion.value = entry.version;
    isLoadingVersionContent.value = true;
    try {
        const data = await appsStore.fetchFileVersion(appId, versionPath.value, entry.version);
        versionContent.value = data?.content ?? '';
    } catch (e) {
        versionContent.value = '';
        uiStore.addNotification(`Could not load version ${entry.version}.`, 'error');
    } finally {
        isLoadingVersionContent.value = false;
    }
}

async function restoreVersion(entry) {
    const appId = activeAppId.value;
    if (!appId || !versionPath.value || !entry || isReverting.value) return;

    const result = await uiStore.showConfirmation({
        title: `Restore version ${entry.version}?`,
        message: `${versionPath.value} will be rewritten with the content of version ${entry.version}. The current content stays available in the version history.`,
        confirmText: 'Restore',
    });
    const confirmed = typeof result === 'boolean' ? result : Boolean(result?.confirmed);
    if (!confirmed) return;

    isReverting.value = true;
    try {
        await appsStore.revertFile(appId, versionPath.value, entry.version);
        await loadVersions();
        emit('refresh');
    } catch (e) {
        // The store already surfaced the failure.
    } finally {
        isReverting.value = false;
    }
}

function _defaultVersionPath() {
    const list = fileList.value || [];
    const entry = activeApp.value?.entry || 'index.html';
    const preferred = list.find(item => item.path === entry && !item.binary);
    return preferred?.path || list.find(item => !item.binary)?.path || '';
}

/** Which files the version browser may offer (text artefacts only). */
const versionableFiles = computed(() => (fileList.value || []).filter(item => !item.binary));

function _formatVersionDate(value) {
    if (!value) return '—';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '—';
    return date.toLocaleString(undefined, {
        month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
    });
}

// ── Lifecycle ───────────────────────────────────────────────────────────────
watch(
    () => props.open,
    async (open) => {
        if (!open) return;
        await ensureDiscussion();
        if (props.initialTab) activeTab.value = props.initialTab;
        versionPath.value = props.initialFile || versionPath.value || _defaultVersionPath();
        await loadVersions();
        await scrollChatToBottom();
    }
);

watch(activeAppId, async (id) => {
    changedPaths.value = [];
    versions.value = [];
    selectedVersion.value = null;
    versionPath.value = id ? _defaultVersionPath() : '';
    if (props.open && id) {
        await ensureDiscussion();
        await loadVersions();
    }
});

watch(fileList, () => {
    if (versionPath.value && !versionableFiles.value.some(item => item.path === versionPath.value)) {
        versionPath.value = _defaultVersionPath();
    }
});

watch(versionPath, (path) => {
    if (path) loadVersions(path);
});

onMounted(async () => {
    if (!props.open) return;
    await ensureDiscussion();
    versionPath.value = _defaultVersionPath();
    await loadVersions();
});

function openVersionsFor(path) {
    activeTab.value = 'versions';
    versionPath.value = path;
    loadVersions(path);
}
</script>

<template>
    <!-- ── LAUNCHER: animated mascot ── -->
    <button
        v-if="!props.open"
        @click="isOpen = true"
        class="companion-launcher group"
        :class="`is-${mascotMood}`"
        :title="mascotHint"
        aria-label="Open the project companion"
    >
        <span class="companion-glow" aria-hidden="true"></span>

        <svg class="companion-mascot" viewBox="0 0 64 64" role="img" aria-hidden="true">
            <defs>
                <linearGradient id="companionBody" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stop-color="#7dd3fc" />
                    <stop offset="55%" stop-color="#3b82f6" />
                    <stop offset="100%" stop-color="#6366f1" />
                </linearGradient>
                <linearGradient id="companionVisor" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stop-color="#0b1220" />
                    <stop offset="100%" stop-color="#1e293b" />
                </linearGradient>
                <radialGradient id="companionShine" cx="0.3" cy="0.25" r="0.6">
                    <stop offset="0%" stop-color="#ffffff" stop-opacity="0.75" />
                    <stop offset="100%" stop-color="#ffffff" stop-opacity="0" />
                </radialGradient>
            </defs>

            <!-- antenna: a spark that pulses -->
            <g class="companion-antenna">
                <line x1="32" y1="14" x2="32" y2="8" stroke="#a5b4fc" stroke-width="2.5" stroke-linecap="round" />
                <circle class="companion-spark" cx="32" cy="6" r="3.2" fill="#fbbf24" />
            </g>

            <!-- floating body -->
            <g class="companion-body">
                <ellipse class="companion-shadow" cx="32" cy="56" rx="13" ry="3.2" fill="#1e293b" opacity="0.22" />
                <rect x="12" y="16" width="40" height="34" rx="13" fill="url(#companionBody)" />
                <rect x="12" y="16" width="40" height="34" rx="13" fill="url(#companionShine)" />
                <!-- side fins -->
                <rect class="companion-fin fin-left" x="8.5" y="27" width="4.5" height="11" rx="2.2" fill="#60a5fa" />
                <rect class="companion-fin fin-right" x="51" y="27" width="4.5" height="11" rx="2.2" fill="#60a5fa" />
                <!-- visor -->
                <rect x="18" y="24" width="28" height="17" rx="8.5" fill="url(#companionVisor)" />
                <!-- eyes: blink -->
                <g class="companion-eyes">
                    <rect class="companion-eye eye-left" x="24.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                    <rect class="companion-eye eye-right" x="35.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                </g>
                <!-- smile -->
                <path class="companion-mouth" d="M27 37.5q5 3.2 10 0" fill="none" stroke="#67e8f9" stroke-width="1.6" stroke-linecap="round" />
                <!-- thinking dots (only visible while generating) -->
                <g class="companion-thinking" fill="#fbbf24">
                    <circle class="think-dot dot-1" cx="26" cy="33" r="1.4" />
                    <circle class="think-dot dot-2" cx="32" cy="33" r="1.4" />
                    <circle class="think-dot dot-3" cx="38" cy="33" r="1.4" />
                </g>
            </g>

            <!-- orbiting idea particles -->
            <g class="companion-orbit">
                <circle cx="32" cy="4" r="1.5" fill="#22d3ee" />
                <circle cx="60" cy="32" r="1.2" fill="#a78bfa" />
                <circle cx="4" cy="32" r="1.2" fill="#34d399" />
            </g>
        </svg>

        <span class="companion-badge" v-if="changedPaths.length">{{ changedPaths.length }}</span>
    </button>

    <!-- ── OVERLAY ── -->
    <div
        v-else
        class="companion-panel fixed bottom-3 right-3 z-40 w-[min(94vw,470px)] h-[min(80vh,660px)] flex flex-col rounded-2xl border border-border-main bg-bg-card shadow-2xl overflow-hidden"
    >
        <!-- Header -->
        <div class="shrink-0 flex items-center justify-between gap-2 px-2.5 py-2 border-b border-border-main bg-gradient-to-r from-blue-500/10 via-indigo-500/10 to-transparent">
            <div class="flex items-center gap-2 min-w-0">
                <svg class="w-7 h-7 shrink-0" viewBox="0 0 64 64" aria-hidden="true">
                    <line x1="32" y1="14" x2="32" y2="8" stroke="#a5b4fc" stroke-width="2.5" stroke-linecap="round" />
                    <circle class="companion-spark" cx="32" cy="6" r="3" fill="#fbbf24" />
                    <rect x="12" y="16" width="40" height="34" rx="13" fill="#3b82f6" />
                    <rect x="18" y="24" width="28" height="17" rx="8.5" fill="#0b1220" />
                    <rect class="companion-eye" x="24.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                    <rect class="companion-eye" x="35.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                </svg>
                <div class="flex items-center gap-1">
                    <button
                        @click="activeTab = 'chat'"
                        class="px-2 py-1 rounded-lg text-[10px] font-bold uppercase tracking-wider flex items-center gap-1 transition-all"
                        :class="activeTab === 'chat'
                            ? 'bg-blue-600 text-white shadow-sm shadow-blue-600/40'
                            : 'text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800'"
                    >
                        <IconChatBubbleLeftRight class="w-3.5 h-3.5" />
                        Chat
                    </button>
                    <button
                        @click="activeTab = 'versions'"
                        class="px-2 py-1 rounded-lg text-[10px] font-bold uppercase tracking-wider flex items-center gap-1 transition-all"
                        :class="activeTab === 'versions'
                            ? 'bg-indigo-600 text-white shadow-sm shadow-indigo-600/40'
                            : 'text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800'"
                    >
                        <IconClock class="w-3.5 h-3.5" />
                        Versions
                        <span v-if="versions.length" class="ml-0.5 px-1 rounded bg-black/20 text-[9px]">{{ versions.length }}</span>
                    </button>
                </div>
            </div>
            <button
                @click="isOpen = false"
                class="p-1 rounded-lg text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800"
                title="Close"
            >
                <IconXMark class="w-4 h-4" />
            </button>
        </div>

        <!-- Chat tab -->
        <div v-if="activeTab === 'chat'" class="grow flex flex-col min-h-0">
            <div ref="chatScroll" class="grow overflow-y-auto p-3 space-y-2 custom-scrollbar">
                <div v-if="messages.length === 0" class="text-center py-8 space-y-2">
                    <svg class="w-10 h-10 mx-auto opacity-30" viewBox="0 0 64 64" aria-hidden="true">
                        <rect x="12" y="16" width="40" height="34" rx="13" fill="currentColor" />
                        <rect x="18" y="24" width="28" height="17" rx="8.5" fill="#0b1220" opacity="0.85" />
                        <rect x="24.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                        <rect x="35.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                    </svg>
                    <p class="text-[11px] text-gray-400 italic leading-relaxed px-6">
                        Hi! I'm your companion. Ask me to build or change this app — every edit
                        I make lands in the <strong>Versions</strong> tab.
                    </p>
                </div>

                <div
                    v-for="msg in messages"
                    :key="msg.id"
                    class="flex"
                    :class="msg.sender_type === 'user' ? 'justify-end' : 'justify-start'"
                >
                    <div
                        class="max-w-[88%] rounded-xl px-3 py-2 text-[11px] leading-relaxed whitespace-pre-wrap break-words"
                        :class="msg.sender_type === 'user'
                            ? 'bg-blue-600 text-white rounded-br-sm'
                            : 'bg-gray-100 dark:bg-gray-800 text-gray-800 dark:text-gray-200 rounded-bl-sm'"
                    >
                        <div v-if="msg.thoughts" class="text-[10px] opacity-70 mb-1">{{ msg.thoughts }}</div>
                        {{ msg.content }}
                    </div>
                </div>

                <div v-if="isGenerating" class="flex items-center gap-1.5 text-[10px] text-gray-500 font-bold uppercase tracking-wider">
                    <span class="flex gap-0.5">
                        <span class="thinking-pip"></span>
                        <span class="thinking-pip" style="animation-delay:120ms"></span>
                        <span class="thinking-pip" style="animation-delay:240ms"></span>
                    </span>
                    Working…
                </div>

                <!-- Files touched by the last assistant turn -->
                <div v-if="changedPaths.length" class="mt-2 rounded-xl border border-emerald-200 dark:border-emerald-900/40 bg-emerald-50 dark:bg-emerald-900/20 p-2">
                    <div class="text-[9px] font-black uppercase tracking-widest text-emerald-700 dark:text-emerald-400 mb-1">
                        Files updated
                    </div>
                    <button
                        v-for="path in changedPaths"
                        :key="path"
                        @click="openVersionsFor(path)"
                        class="w-full flex items-center justify-between gap-2 text-left text-[10px] font-mono text-emerald-800 dark:text-emerald-300 hover:underline"
                    >
                        <span class="truncate">{{ path }}</span>
                        <span class="shrink-0 flex items-center gap-1 opacity-70">
                            <IconClock class="w-3 h-3" />
                            versions
                        </span>
                    </button>
                </div>
            </div>

            <div class="shrink-0 p-2 border-t border-border-main flex items-end gap-1.5">
                <textarea
                    v-model="prompt"
                    rows="2"
                    class="input-field !text-[11px] grow resize-none"
                    placeholder="Describe the change you want… (Enter to send, Shift+Enter for a new line)"
                    @keydown.enter.exact.prevent="sendPrompt"
                ></textarea>
                <button
                    v-if="isGenerating"
                    @click="stopGeneration"
                    class="btn btn-secondary h-9 px-2.5 text-[10px] font-black uppercase tracking-wider shrink-0"
                    title="Stop the current generation"
                >Stop</button>
                <button
                    v-else
                    @click="sendPrompt"
                    :disabled="!canSend"
                    class="btn btn-primary h-9 px-3 text-[10px] font-black uppercase tracking-wider shrink-0"
                >Send</button>
            </div>
        </div>

        <!-- Versions tab -->
        <div v-else class="grow flex flex-col min-h-0">
            <div class="shrink-0 p-2 border-b border-border-main">
                <select v-model="versionPath" class="input-field !text-[11px] w-full font-mono">
                    <option value="">Select a file…</option>
                    <option v-for="entry in versionableFiles" :key="entry.path" :value="entry.path">
                        {{ entry.path }}
                    </option>
                </select>
            </div>

            <div v-if="!versionPath" class="grow flex items-center justify-center text-[11px] text-gray-400 italic px-6 text-center">
                This app has no editable text file yet.
            </div>

            <div v-else class="grow flex min-h-0 overflow-hidden">
                <!-- Version timeline -->
                <div class="w-[104px] shrink-0 border-r border-border-main overflow-y-auto custom-scrollbar relative">
                    <div class="absolute left-[13px] top-2 bottom-2 w-px bg-border-main" aria-hidden="true"></div>
                    <div v-if="isLoadingVersions" class="p-3 flex justify-center">
                        <IconAnimateSpin class="w-4 h-4 animate-spin text-blue-500" />
                    </div>
                    <div v-else-if="versions.length === 0" class="p-2 text-[9px] text-gray-400 italic">
                        No versions yet.
                    </div>
                    <button
                        v-for="(entry, index) in versions"
                        :key="entry.version"
                        @click="previewVersion(entry)"
                        class="relative w-full text-left pl-6 pr-1.5 py-1.5 transition-colors"
                        :class="selectedVersion === entry.version
                            ? 'bg-blue-50 dark:bg-blue-900/30'
                            : 'hover:bg-gray-50 dark:hover:bg-gray-800'"
                    >
                        <span
                            class="absolute left-[9px] top-3 w-2.5 h-2.5 rounded-full border-2 transition-colors"
                            :class="selectedVersion === entry.version
                                ? 'bg-blue-500 border-blue-500'
                                : (index === 0 ? 'bg-emerald-400 border-emerald-400' : 'bg-bg-card border-gray-300 dark:border-gray-600')"
                        ></span>
                        <div
                            class="text-[10px] font-bold font-mono"
                            :class="selectedVersion === entry.version ? 'text-blue-700 dark:text-blue-300' : 'text-gray-600 dark:text-gray-300'"
                        >v{{ entry.version }}</div>
                        <div class="text-[8px] text-gray-400 truncate">{{ _formatVersionDate(entry.created_at) }}</div>
                    </button>
                </div>

                <!-- Diff / content -->
                <div class="grow flex flex-col min-w-0 min-h-0">
                    <div v-if="selectedVersion === null" class="grow flex flex-col items-center justify-center gap-2 px-6 text-center">
                        <IconClock class="w-8 h-8 text-gray-300 dark:text-gray-600" />
                        <p class="text-[11px] text-gray-400 italic leading-relaxed">
                            Pick a version to see what restoring it would change.
                        </p>
                    </div>
                    <div v-else-if="isLoadingVersionContent" class="grow flex items-center justify-center">
                        <IconAnimateSpin class="w-4 h-4 animate-spin text-blue-500" />
                    </div>
                    <template v-else>
                        <div class="shrink-0 px-2 py-1 border-b border-border-main flex items-center justify-between gap-2">
                            <span class="text-[9px] font-mono text-gray-500 truncate">
                                v{{ selectedVersion }} → current
                            </span>
                            <button
                                v-if="canEdit"
                                @click="restoreVersion({ version: selectedVersion })"
                                :disabled="isReverting || (diff && !diff.hasChanges)"
                                class="px-2 py-0.5 rounded bg-blue-600 text-white text-[9px] font-black uppercase tracking-wider disabled:opacity-40 flex items-center gap-1 shrink-0"
                            >
                                <IconAnimateSpin v-if="isReverting" class="w-2.5 h-2.5 animate-spin" />
                                <IconArrowPath v-else class="w-2.5 h-2.5" />
                                Restore
                            </button>
                        </div>

                        <div class="grow overflow-auto custom-scrollbar text-[10px] font-mono leading-snug">
                            <div v-if="diff && !diff.hasChanges" class="p-3 text-gray-400 italic flex items-center gap-1.5">
                                <IconMinus class="w-3 h-3" />
                                Identical to the live file.
                            </div>
                            <template v-else-if="diff">
                                <pre class="px-2 py-0.5 text-gray-400 whitespace-pre-wrap break-words">{{ diff.contextBefore.join('\n') }}</pre>
                                <pre
                                    v-if="diff.removed.length"
                                    class="px-2 py-0.5 bg-red-50 dark:bg-red-900/20 text-red-700 dark:text-red-400 whitespace-pre-wrap break-words"
                                >{{ diff.removed.join('\n') }}</pre>
                                <pre
                                    v-if="diff.added.length"
                                    class="px-2 py-0.5 bg-emerald-50 dark:bg-emerald-900/20 text-emerald-700 dark:text-emerald-400 whitespace-pre-wrap break-words"
                                >{{ diff.added.join('\n') }}</pre>
                                <pre class="px-2 py-0.5 text-gray-400 whitespace-pre-wrap break-words">{{ diff.contextAfter.join('\n') }}</pre>
                            </template>
                        </div>
                    </template>
                </div>
            </div>

            <div v-if="versionPath" class="shrink-0 px-2 py-1 border-t border-border-main text-[9px] text-gray-400 flex items-center gap-1">
                <IconCode class="w-3 h-3" />
                {{ versions.length }} version{{ versions.length === 1 ? '' : 's' }} kept by the artefact history
            </div>
        </div>
    </div>
</template>

<style scoped>
.custom-scrollbar::-webkit-scrollbar { width: 4px; height: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { background-color: rgb(203 213 225); border-radius: 9999px; }

/* ── Launcher ── */
.companion-launcher {
    position: fixed;
    bottom: 1rem;
    right: 1rem;
    z-index: 40;
    width: 60px;
    height: 60px;
    display: grid;
    place-items: center;
    border-radius: 9999px;
    background: linear-gradient(140deg, rgb(30 41 59 / 0.96), rgb(15 23 42 / 0.96));
    border: 1px solid rgb(59 130 246 / 0.45);
    box-shadow: 0 10px 30px -6px rgb(37 99 235 / 0.55);
    transition: transform 0.22s cubic-bezier(0.34, 1.56, 0.64, 1), box-shadow 0.22s ease;
}
.companion-launcher:hover { transform: translateY(-3px) scale(1.06); }
.companion-launcher:active { transform: translateY(0) scale(0.97); }

.companion-mascot { width: 44px; height: 44px; overflow: visible; }

/* pulsing halo behind the mascot */
.companion-glow {
    position: absolute;
    inset: -6px;
    border-radius: 9999px;
    background: radial-gradient(circle, rgb(59 130 246 / 0.45), transparent 68%);
    animation: companion-halo 3.2s ease-in-out infinite;
    pointer-events: none;
}
@keyframes companion-halo {
    0%, 100% { opacity: 0.35; transform: scale(0.92); }
    50% { opacity: 0.8; transform: scale(1.08); }
}

/* floating body */
.companion-body { animation: companion-float 3.6s ease-in-out infinite; transform-origin: 32px 40px; }
@keyframes companion-float {
    0%, 100% { transform: translateY(0); }
    50% { transform: translateY(-2.4px); }
}
.companion-shadow { animation: companion-shadow 3.6s ease-in-out infinite; transform-origin: 32px 56px; }
@keyframes companion-shadow {
    0%, 100% { transform: scale(1); opacity: 0.22; }
    50% { transform: scale(0.86); opacity: 0.13; }
}

/* antenna spark */
.companion-spark { animation: companion-spark 1.9s ease-in-out infinite; transform-origin: 32px 6px; }
@keyframes companion-spark {
    0%, 100% { opacity: 0.55; transform: scale(0.85); }
    50% { opacity: 1; transform: scale(1.25); }
}

/* blinking eyes */
.companion-eye { animation: companion-blink 4.6s infinite; transform-origin: center; transform-box: fill-box; }
.companion-eye.eye-right { animation-delay: 0.08s; }
@keyframes companion-blink {
    0%, 92%, 100% { transform: scaleY(1); }
    95% { transform: scaleY(0.12); }
}

/* smile */
.companion-mouth { animation: companion-smile 3.6s ease-in-out infinite; transform-origin: center; transform-box: fill-box; }
@keyframes companion-smile {
    0%, 100% { transform: scaleX(1); }
    50% { transform: scaleX(1.12); }
}

/* side fins wiggle */
.companion-fin { animation: companion-fin 2.4s ease-in-out infinite; transform-origin: center; transform-box: fill-box; }
.companion-fin.fin-right { animation-delay: 0.35s; }
@keyframes companion-fin {
    0%, 100% { transform: translateY(0) scaleY(1); }
    50% { transform: translateY(1px) scaleY(0.82); }
}

/* orbital dust */
.companion-orbit { animation: companion-orbit 7s linear infinite; transform-origin: 32px 32px; opacity: 0.85; }
@keyframes companion-orbit {
    from { transform: rotate(0deg); }
    to { transform: rotate(360deg); }
}

/* thinking state: faster, warmer, dots visible */
.companion-thinking { opacity: 0; }
.companion-launcher.is-thinking .companion-thinking { opacity: 1; }
.companion-launcher.is-thinking .companion-eyes { opacity: 0; }
.companion-launcher.is-thinking .companion-body { animation-duration: 1.1s; }
.companion-launcher.is-thinking .companion-glow { animation-duration: 1s; }
.companion-launcher.is-thinking { border-color: rgb(251 191 36 / 0.65); }
.think-dot { animation: companion-dot 1.1s ease-in-out infinite; }
.think-dot.dot-2 { animation-delay: 0.16s; }
.think-dot.dot-3 { animation-delay: 0.32s; }
@keyframes companion-dot {
    0%, 100% { opacity: 0.25; transform: translateY(0); }
    50% { opacity: 1; transform: translateY(-1.2px); }
}

/* reading state: eyes glance up */
.companion-launcher.is-reading .companion-eyes { animation: companion-glance 2.8s ease-in-out infinite; }
@keyframes companion-glance {
    0%, 100% { transform: translateY(0); }
    45%, 60% { transform: translateY(-1.6px); }
}

/* change counter */
.companion-badge {
    position: absolute;
    top: 1px;
    right: 1px;
    min-width: 17px;
    height: 17px;
    padding: 0 4px;
    border-radius: 9999px;
    background: rgb(16 185 129);
    color: white;
    font-size: 9px;
    font-weight: 800;
    display: grid;
    place-items: center;
    box-shadow: 0 0 0 2px rgb(15 23 42 / 0.9);
}

/* thinking pips inside the chat */
.thinking-pip {
    display: inline-block;
    width: 4px;
    height: 4px;
    border-radius: 9999px;
    background: currentColor;
    animation: companion-dot 1.1s ease-in-out infinite;
}

/* panel entrance */
.companion-panel { animation: companion-in 0.22s cubic-bezier(0.34, 1.4, 0.64, 1); }
@keyframes companion-in {
    from { opacity: 0; transform: translateY(10px) scale(0.97); }
    to { opacity: 1; transform: translateY(0) scale(1); }
}

@media (prefers-reduced-motion: reduce) {
    .companion-glow,
    .companion-body,
    .companion-shadow,
    .companion-spark,
    .companion-eye,
    .companion-mouth,
    .companion-fin,
    .companion-orbit,
    .think-dot,
    .thinking-pip,
    .companion-panel { animation: none !important; }
}
</style>

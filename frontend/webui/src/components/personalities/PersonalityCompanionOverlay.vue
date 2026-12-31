
<!-- frontend/webui/src/components/personalities/PersonalityCompanionOverlay.vue -->
<script setup>
/**
 * Companion overlay for the Personality Studio — a faithful copy of the Apps
 * Studio companion (same animated mascot launcher, same chat surface, same
 * collapsed protocol-tag rendering) driven by the shared discussions store.
 *
 * The chat operates on a real `LollmsDiscussion` so every reply can use the
 * active personality; the panel is fully self-mounting: it renders a floating
 * launcher button when closed and a slide-over chat panel when open.
 */
import { ref, computed, watch, nextTick, onUnmounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useDiscussionsStore } from '@/stores/discussions';
import { useUiStore } from '@/stores/ui';

import apiClient from '@/services/api';
import IconChatBubbleLeftRight from '@/assets/icons/IconChatBubbleLeftRight.vue';
import IconXMark from '@/assets/icons/IconXMark.vue';
import IconAnimateSpin from '@/assets/icons/IconAnimateSpin.vue';
import IconThinking from '@/assets/icons/IconThinking.vue';
import IconChevronRight from '@/assets/icons/IconChevronRight.vue';
import IconCopy from '@/assets/icons/IconCopy.vue';
import IconTrash from '@/assets/icons/IconTrash.vue';
import CompanionAttachMenu from '@/components/studio/CompanionAttachMenu.vue';

import { parseCompanionContent } from '@/services/companionContentParser';
import { parsedMarkdown } from '@/services/markdownParser';
import { capabilityGroups } from '@/utils/capabilityRegistry';
import { companionTabsFor, resolveCompanionProfile } from '@/utils/studioCompanionProfiles';

const props = defineProps({
    scope: { type: String, default: 'personal' },
    handbagName: { type: String, required: true },
    ownerId: { type: [Number, String], default: null },
    displayName: { type: String, default: '' },
    companionTitle: { type: String, default: 'Personality Companion' },
    canWrite: { type: Boolean, default: true },
    canManageTools: { type: Boolean, default: false },
});
const emit = defineEmits(['refresh']);

const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();

const { messages, generationInProgress, currentDiscussionId } = storeToRefs(discussionsStore);

// ── Panel visibility ─────────────────────────────────────────────────────────
const isOpen = ref(false);
const activeTab = ref('chat');

// Every companion shares the same three tabs: Chat, Settings, <studio extra>.
const companionProfile = computed(() => resolveCompanionProfile('personality'));
const tabs = computed(() => companionTabsFor(companionProfile.value));
const relevantGroups = computed(() => {
    const ids = new Set(companionProfile.value.capabilityGroups || []);
    return capabilityGroups.filter((g) => ids.has(g.id));
});
const localCaps = ref(new Set(companionProfile.value.defaultCaps || []));
function isCapOn(key) {
    return localCaps.value.has(key);
}
function toggleCap(cap) {
    const next = new Set(localCaps.value);
    if (next.has(cap.key)) next.delete(cap.key); else next.add(cap.key);
    localCaps.value = next;
}

// ── Chat ─────────────────────────────────────────────────────────────────────
const prompt = ref('');
const isSending = ref(false);
const chatScroll = ref(null);

const isGenerating = computed(
    () => isSending.value || Boolean(generationInProgress?.value)
);

const canSend = computed(
    () => prompt.value.trim().length > 0 && !isGenerating.value
);

/**
 * Parsed protocol parts per message, memoised on the raw content string so a
 * re-render (or a streaming chunk that changes nothing else) never re-scans.
 */
const partsCache = new Map();

// Streaming re-parse throttle (same fix as the Apps companion): while a message
// streams, its content changes on every token — re-running the full markdown
// pipeline over the whole accumulated text each time is O(n²). Show the last
// parsed render and re-parse at most once per interval, with a trailing timer.
const STREAM_PARSE_INTERVAL_MS = 120;
const streamTick = ref(0);
const pendingStreamTimers = new Map();

function scheduleStreamReparse(key, delay) {
    if (pendingStreamTimers.has(key)) return;
    const timer = setTimeout(() => {
        pendingStreamTimers.delete(key);
        streamTick.value += 1;
    }, Math.max(0, delay));
    pendingStreamTimers.set(key, timer);
}

function partsFor(message) {
    void streamTick.value;
    const key = message?.id || '';
    const content = message?.content || '';
    const now = Date.now();
    const cached = partsCache.get(key);

    if (cached && cached.content === content) return cached.parts;

    if (cached && message?.isStreaming) {
        const elapsed = now - cached.parsedAt;
        if (elapsed < STREAM_PARSE_INTERVAL_MS) {
            scheduleStreamReparse(key, STREAM_PARSE_INTERVAL_MS - elapsed);
            return cached.parts;
        }
    }

    const parts = parseCompanionContent(content).map(part =>
        part.kind === 'text' ? { ...part, html: parsedMarkdown(part.text) } : part
    );
    partsCache.set(key, { content, parts, parsedAt: now });
    return parts;
}

/** Short, single-line reasoning preview for the collapsed thinking header. */
function thoughtPreview(text) {
    const line = String(text || '')
        .split('\n')
        .map(entry => entry.trim())
        .find(Boolean) || '';
    return line.length > 70 ? `${line.slice(0, 70)}…` : line;
}

/**
 * What the mascot is doing right now, which drives its animation:
 * `thinking` while the model works, else `idle`.
 */
const mascotMood = computed(() => (isGenerating.value ? 'thinking' : 'idle'));

const MASCOT_HINTS = {
    idle: 'Ask me to build or refine this personality',
    thinking: 'Thinking it through…',
};
const mascotHint = computed(() => MASCOT_HINTS[mascotMood.value]);

// ── Clipboard ────────────────────────────────────────────────────────────────
const copiedMessageId = ref(null);
const isCopyingDiscussion = ref(false);
const isClearingDiscussion = ref(false);
let copiedTimer = null;

/**
 * Copy text, preferring the async Clipboard API; falls back to a hidden
 * textarea selection so it keeps working on insecure origins (plain http).
 */
async function copyToClipboard(text) {
    const value = String(text ?? '');
    if (!value) return false;
    try {
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(value);
            return true;
        }
    } catch (e) {
        // Fall through to the legacy path.
    }
    try {
        const area = document.createElement('textarea');
        area.value = value;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(area);
        return ok;
    } catch (e) {
        return false;
    }
}

async function copyMessage(message) {
    const ok = await copyToClipboard(message?.content);
    if (!ok) {
        uiStore.addNotification('Could not copy this message.', 'error');
        return;
    }
    copiedMessageId.value = message?.id || null;
    uiStore.addNotification('Message copied.', 'success');
    if (copiedTimer) clearTimeout(copiedTimer);
    copiedTimer = setTimeout(() => { copiedMessageId.value = null; }, 1600);
}

async function copyDiscussion() {
    if (isCopyingDiscussion.value || !currentDiscussionId.value) return;
    isCopyingDiscussion.value = true;
    try {
        let markdown = '';
        try {
            markdown = await discussionsStore.fetchDiscussionMarkdown(currentDiscussionId.value);
        } catch (e) {
            markdown = '';
        }
        if (!markdown.trim()) {
            markdown = (messages.value || [])
                .map(msg => `${msg.sender_type === 'user' ? '**User**' : '**Assistant**'}\n\n${msg.content || ''}`)
                .join('\n\n---\n\n');
        }
        if (!markdown.trim()) {
            uiStore.addNotification('There is nothing to copy yet.', 'info');
            return;
        }
        const ok = await copyToClipboard(markdown);
        uiStore.addNotification(
            ok ? 'Conversation copied as Markdown.' : 'Could not copy the conversation.',
            ok ? 'success' : 'error'
        );
    } finally {
        isCopyingDiscussion.value = false;
    }
}

/** Wipe the conversation but keep the discussion itself. */
async function clearConversation() {
    if (isClearingDiscussion.value || isGenerating.value || !currentDiscussionId.value) return;
    const result = await uiStore.showConfirmation({
        title: 'Clear this conversation?',
        message: 'Every message will be removed. The personality itself is kept.',
        confirmText: 'Clear',
    });
    const confirmed = typeof result === 'boolean' ? result : Boolean(result?.confirmed);
    if (!confirmed) return;

    isClearingDiscussion.value = true;
    try {
        await discussionsStore.clearDiscussion(currentDiscussionId.value);
        partsCache.clear();
        pendingStreamTimers.forEach((timer) => clearTimeout(timer));
        pendingStreamTimers.clear();
        uiStore.addNotification('Conversation cleared.', 'success');
    } catch (e) {
        uiStore.addNotification(
            e?.response?.data?.detail || 'Could not clear the conversation.',
            'error'
        );
    } finally {
        isClearingDiscussion.value = false;
        await scrollChatToBottom();
    }
}

async function scrollChatToBottom() {
    await nextTick();
    const node = chatScroll.value;
    if (node) node.scrollTop = node.scrollHeight;
}

function handleAttached() {
    emit('refresh');
}

/**
 * The ONE builder discussion bound to this personality. Cached per
 * (scope, owner, handbag) so re-opening the panel never re-queries the backend.
 */
const boundDiscussionId = ref(null);
/** True while the bound discussion is being resolved/selected (shows a loader). */
const binding = ref(false);
let boundDiscussionKey = '';
let discussionRequest = null;

function targetKey() {
    return `${props.scope}:${props.ownerId ?? ''}:${props.handbagName}`;
}

/**
 * Ask the backend for the discussion bound to THIS personality.
 *
 * A single discussion per personality is a hard guarantee server-side (the
 * endpoint tags its metadata with `personality_builder_target` and reuses it),
 * so concurrent opens cannot fork duplicate histories. Concurrent calls are
 * coalesced into one in-flight request.
 */
async function resolveBoundDiscussion() {
    const key = targetKey();
    if (boundDiscussionKey === key && boundDiscussionId.value) {
        return boundDiscussionId.value;
    }
    if (discussionRequest && boundDiscussionKey === key) {
        return discussionRequest;
    }

    boundDiscussionKey = key;
    discussionRequest = (async () => {
        const params = { scope: props.scope, handbag_name: props.handbagName };
        if (props.ownerId != null && props.ownerId !== '') params.owner_id = props.ownerId;
        const response = await apiClient.post('/api/personalities/builder/discussion', null, { params });
        const id = response?.data?.discussion_id;
        if (!id) throw new Error('The builder discussion could not be resolved.');
        if (boundDiscussionKey === key) boundDiscussionId.value = id;
        return id;
    })();

    try {
        return await discussionRequest;
    } finally {
        discussionRequest = null;
    }
}

/**
 * Ensure the panel is chatting in this personality's own builder discussion and
 * that its message list is hydrated.
 *
 * The panel reads `messages` from the SHARED discussions store, so before the
 * bound discussion is selected that ref still holds whatever discussion the user
 * was last on (e.g. an Apps Studio app). We therefore:
 *   1. flag `binding` so the template shows a loader instead of foreign history,
 *   2. close the foreign discussion in the store up-front (`selectDiscussion(null)`)
 *      so its messages can never be mistaken for this personality's,
 *   3. select the bound discussion, and
 *   4. surface a real error if binding fails instead of silently showing the
 *      previous conversation.
 */
async function ensureDiscussion() {
    binding.value = true;
    try {
        // Detach from any foreign discussion first so its history cannot leak in.
        if (currentDiscussionId.value && currentDiscussionId.value !== boundDiscussionId.value) {
            await discussionsStore.selectDiscussion(null);
        }

        const id = await resolveBoundDiscussion();
        await discussionsStore.selectDiscussion(id, null, true);
    } catch (error) {
        binding.value = false;
        uiStore.addNotification(
            error?.response?.data?.detail
                || error?.message
                || 'The personality companion could not open its discussion.',
            'error'
        );
    } finally {
        binding.value = false;
    }
}


async function sendPrompt() {
    const text = prompt.value.trim();
    if (!text || isGenerating.value) return;

    prompt.value = '';
    isSending.value = true;
    await scrollChatToBottom();

    try {
        await ensureDiscussion();
        // `sendMessage()` resolves once the request is accepted; generation may
        // continue as a background task, which the `generationInProgress`
        // watcher below tracks to completion.
        await discussionsStore.sendMessage({ prompt: text });
        if (!generationInProgress?.value) emit('refresh');
    } catch (e) {
        uiStore.addNotification(
            e?.response?.data?.detail || e?.message || 'The companion could not answer.',
            'error'
        );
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
        // Stopping is best-effort: generation may already have finished.
    }
}

// ── Lifecycle ────────────────────────────────────────────────────────────────
// Switching personality while the panel is open must re-bind to the new
// personality's discussion, otherwise the chat keeps talking to the old one.
watch(targetKey, async () => {
    boundDiscussionId.value = null;
    if (!isOpen.value) return;
    messages.value = [];
    await ensureDiscussion();
    await scrollChatToBottom();
});

watch(isOpen, async (open) => {
    if (!open) return;
    await ensureDiscussion();
    await scrollChatToBottom();
});

// Falling edge of generation = the assistant finished writing.
watch(isGenerating, async (generating, wasGenerating) => {
    if (!wasGenerating || generating) return;
    emit('refresh');
    await scrollChatToBottom();
});

onUnmounted(() => {
    partsCache.clear();
    if (copiedTimer) clearTimeout(copiedTimer);
});
</script>

<template>
    <!-- ── LAUNCHER: animated mascot ── -->
    <button
        v-if="!isOpen"
        @click="isOpen = true"
        class="companion-launcher group"
        :class="`is-${mascotMood}`"
        :title="mascotHint"
        aria-label="Open the personality companion"
    >
        <span class="companion-glow" aria-hidden="true"></span>

        <svg class="companion-mascot" viewBox="0 0 64 64" role="img" aria-hidden="true">
            <defs>
                <linearGradient id="pcBody" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stop-color="#7dd3fc" />
                    <stop offset="55%" stop-color="#3b82f6" />
                    <stop offset="100%" stop-color="#6366f1" />
                </linearGradient>
                <linearGradient id="pcVisor" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stop-color="#0b1220" />
                    <stop offset="100%" stop-color="#1e293b" />
                </linearGradient>
                <radialGradient id="pcShine" cx="0.3" cy="0.25" r="0.6">
                    <stop offset="0%" stop-color="#ffffff" stop-opacity="0.75" />
                    <stop offset="100%" stop-color="#ffffff" stop-opacity="0" />
                </radialGradient>
            </defs>

            <g class="companion-antenna">
                <line x1="32" y1="14" x2="32" y2="8" stroke="#a5b4fc" stroke-width="2.5" stroke-linecap="round" />
                <circle class="companion-spark" cx="32" cy="6" r="3.2" fill="#fbbf24" />
            </g>

            <g class="companion-body">
                <ellipse class="companion-shadow" cx="32" cy="56" rx="13" ry="3.2" fill="#1e293b" opacity="0.22" />
                <rect x="12" y="16" width="40" height="34" rx="13" fill="url(#pcBody)" />
                <rect x="12" y="16" width="40" height="34" rx="13" fill="url(#pcShine)" />
                <rect class="companion-fin fin-left" x="8.5" y="27" width="4.5" height="11" rx="2.2" fill="#60a5fa" />
                <rect class="companion-fin fin-right" x="51" y="27" width="4.5" height="11" rx="2.2" fill="#60a5fa" />
                <rect x="18" y="24" width="28" height="17" rx="8.5" fill="url(#pcVisor)" />
                <g class="companion-eyes">
                    <rect class="companion-eye eye-left" x="24.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                    <rect class="companion-eye eye-right" x="35.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                </g>
                <path class="companion-mouth" d="M27 37.5q5 3.2 10 0" fill="none" stroke="#67e8f9" stroke-width="1.6" stroke-linecap="round" />
                <g class="companion-thinking" fill="#fbbf24">
                    <circle class="think-dot dot-1" cx="26" cy="33" r="1.4" />
                    <circle class="think-dot dot-2" cx="32" cy="33" r="1.4" />
                    <circle class="think-dot dot-3" cx="38" cy="33" r="1.4" />
                </g>
            </g>

            <g class="companion-orbit">
                <circle cx="32" cy="4" r="1.5" fill="#22d3ee" />
                <circle cx="60" cy="32" r="1.2" fill="#a78bfa" />
                <circle cx="4" cy="32" r="1.2" fill="#34d399" />
            </g>
        </svg>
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
                <div class="flex flex-col min-w-0">
                    <span class="text-[11px] font-bold text-gray-800 dark:text-gray-100 truncate">{{ companionTitle }}</span>
                    <span class="text-[9px] text-gray-500 truncate">{{ displayName || handbagName }}</span>
                </div>
            </div>
            <div class="flex items-center gap-0.5 shrink-0">
                <button
                    @click="copyDiscussion"
                    :disabled="isCopyingDiscussion || messages.length === 0"
                    class="p-1 rounded-lg text-gray-400 hover:text-blue-600 dark:hover:text-blue-300 hover:bg-gray-100 dark:hover:bg-gray-800 disabled:opacity-30 disabled:hover:bg-transparent"
                    title="Copy the whole conversation as Markdown"
                >
                    <IconCopy class="w-4 h-4" />
                </button>
                <button
                    @click="clearConversation"
                    :disabled="isClearingDiscussion || isGenerating || messages.length === 0"
                    class="p-1 rounded-lg text-gray-400 hover:text-red-600 dark:hover:text-red-400 hover:bg-gray-100 dark:hover:bg-gray-800 disabled:opacity-30 disabled:hover:bg-transparent"
                    title="Clear the conversation"
                >
                    <IconTrash class="w-4 h-4" />
                </button>
                <button
                    @click="isOpen = false"
                    class="p-1 rounded-lg text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800"
                    title="Close"
                >
                    <IconXMark class="w-4 h-4" />
                </button>
            </div>
        </div>

        <!-- Companion tabs — same three-tab layout as every other companion -->
        <nav class="flex items-center gap-1 px-3 pt-2 border-b border-border-main shrink-0">
            <button
                v-for="tab in tabs"
                :key="tab.id"
                type="button"
                class="px-2.5 py-1.5 text-[11px] font-bold uppercase tracking-wider rounded-t-lg transition-colors"
                :class="activeTab === tab.id
                    ? 'text-blue-600 border-b-2 border-blue-500'
                    : 'text-gray-400 hover:text-gray-600 dark:hover:text-gray-300'"
                @click="activeTab = tab.id"
            >{{ tab.label }}</button>
        </nav>

        <!-- Settings tab: capability toggles -->
        <div
            v-if="activeTab === 'settings'"
            class="grow overflow-y-auto custom-scrollbar p-4 space-y-4"
        >
            <p class="text-[11px] text-gray-500">
                Capability groups relevant to {{ companionTitle }}. Toggles apply to this companion.
            </p>
            <div v-for="group in relevantGroups" :key="group.id" class="space-y-1.5">
                <h4 class="text-[10px] font-black uppercase tracking-widest text-gray-400">{{ group.label }}</h4>
                <label
                    v-for="cap in group.items"
                    :key="cap.key"
                    class="flex items-start gap-2 p-2 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 cursor-pointer"
                >
                    <input
                        type="checkbox"
                        :checked="isCapOn(cap.key)"
                        @change="toggleCap(cap)"
                        class="mt-0.5"
                    />
                    <span class="text-xs">
                        <span class="font-semibold text-gray-700 dark:text-gray-200">{{ cap.emoji }} {{ cap.label }}</span>
                        <span class="block text-[10px] text-gray-400">{{ cap.description }}</span>
                    </span>
                </label>
            </div>
        </div>

        <!-- Extra tab: studio-specific tools -->
        <div
            v-else-if="activeTab === tabs[2]?.id"
            class="grow overflow-y-auto custom-scrollbar p-4 space-y-3"
        >
            <p class="text-[11px] text-gray-500">
                Studio-specific tools this companion owns beyond generic chat:
            </p>
            <ul class="space-y-2">
                <li
                    v-for="(tool, i) in companionProfile.extraTools"
                    :key="i"
                    class="flex items-start gap-2 text-xs px-3 py-2 rounded-xl bg-gray-50 dark:bg-gray-800"
                >
                    <span class="text-blue-600">◆</span>
                    <span class="text-gray-700 dark:text-gray-200">{{ tool }}</span>
                </li>
            </ul>
        </div>

        <!-- Chat -->
        <div v-show="activeTab === 'chat'" class="grow flex flex-col min-h-0">
            <div ref="chatScroll" class="grow overflow-y-auto p-3 space-y-2 custom-scrollbar">
                <div v-if="binding" class="flex flex-col items-center justify-center py-10 gap-2 text-gray-400">
                    <IconAnimateSpin class="w-5 h-5 animate-spin" />
                    <span class="text-[10px] font-bold uppercase tracking-wider">Opening companion…</span>
                </div>
                <div v-else-if="messages.length === 0" class="text-center py-8 space-y-2">
                    <svg class="w-10 h-10 mx-auto opacity-30" viewBox="0 0 64 64" aria-hidden="true">
                        <rect x="12" y="16" width="40" height="34" rx="13" fill="currentColor" />
                        <rect x="18" y="24" width="28" height="17" rx="8.5" fill="#0b1220" opacity="0.85" />
                        <rect x="24.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                        <rect x="35.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                    </svg>
                    <p class="text-[11px] text-gray-400 italic leading-relaxed px-6">
                        Hi! I'm your companion. Ask me to build or refine
                        <strong>{{ displayName || handbagName }}</strong> — its soul, skills, tools and details.
                    </p>
                </div>

                <div
                    v-for="msg in (binding ? [] : messages)"
                    :key="msg.id"
                    class="group/msg flex flex-col"
                    :class="msg.sender_type === 'user' ? 'items-end' : 'items-start'"
                >
                    <div
                        class="max-w-[92%] min-w-0 rounded-xl px-3 py-2 text-[11px] leading-relaxed break-words"
                        :class="msg.sender_type === 'user'
                            ? 'bg-blue-600 text-white rounded-br-sm'
                            : 'bg-gray-100 dark:bg-gray-800 text-gray-800 dark:text-gray-200 rounded-bl-sm'"
                    >
                        <p v-if="msg.sender_type === 'user'" class="whitespace-pre-wrap">{{ msg.content }}</p>

                        <template v-else>
                            <details v-if="msg.thoughts" class="tag-card tag-thinking">
                                <summary>
                                    <IconThinking class="w-3 h-3 shrink-0" />
                                    <span class="tag-label">Thinking</span>
                                    <span class="tag-preview">{{ thoughtPreview(msg.thoughts) }}</span>
                                    <IconChevronRight class="w-2.5 h-2.5 tag-arrow ml-auto shrink-0" />
                                </summary>
                                <pre class="tag-body">{{ msg.thoughts }}</pre>
                            </details>

                            <template v-for="(part, index) in partsFor(msg)" :key="`${msg.id}-${index}`">
                                <div v-if="part.kind === 'text'" class="md-body" v-html="part.html"></div>

                                <div v-else-if="part.kind === 'round'" class="round-divider">
                                    <span class="round-pill">
                                        <span>{{ part.label }}</span>
                                        <span v-if="part.preview" class="round-note">{{ part.preview }}</span>
                                    </span>
                                </div>

                                <div v-else-if="part.kind === 'end'" class="round-divider end-marker">
                                    <span class="round-pill">
                                        <span>{{ part.label }}</span>
                                    </span>
                                </div>

                                <details
                                    v-else-if="part.body"
                                    class="tag-card"
                                    :class="`tag-${part.tone}`"
                                >
                                    <summary>
                                        <IconAnimateSpin v-if="part.closed === false" class="w-3 h-3 shrink-0 animate-spin" />
                                        <span v-else class="tag-dot" aria-hidden="true"></span>
                                        <span class="tag-label">{{ part.label }}</span>
                                        <span v-if="part.meta" class="tag-meta">{{ part.meta }}</span>
                                        <span
                                            v-if="part.status"
                                            class="tag-status"
                                            :class="`status-${part.status}`"
                                        >{{ part.status }}</span>
                                        <span v-if="part.lines" class="tag-count">{{ part.lines }} line{{ part.lines === 1 ? '' : 's' }}</span>
                                        <IconChevronRight class="w-2.5 h-2.5 tag-arrow ml-auto shrink-0" />
                                    </summary>
                                    <pre class="tag-body">{{ part.body }}</pre>
                                </details>

                                <div v-else class="tag-card tag-chip" :class="`tag-${part.tone}`">
                                    <span class="tag-dot" aria-hidden="true"></span>
                                    <span class="tag-label">{{ part.label }}</span>
                                    <span v-if="part.meta" class="tag-meta">{{ part.meta }}</span>
                                </div>
                            </template>
                        </template>
                    </div>

                    <button
                        @click="copyMessage(msg)"
                        class="mt-0.5 px-1 py-0.5 rounded text-[8px] font-black uppercase tracking-wider text-gray-400 hover:text-blue-600 dark:hover:text-blue-300 transition-colors inline-flex items-center gap-1"
                        :title="copiedMessageId === msg.id ? 'Copied' : 'Copy this message'"
                    >
                        <IconCopy class="w-2.5 h-2.5" />
                        <span>{{ copiedMessageId === msg.id ? 'Copied' : 'Copy' }}</span>
                    </button>
                </div>

                <div v-if="isGenerating" class="flex items-center gap-1.5 text-[10px] text-gray-500 font-bold uppercase tracking-wider">
                    <span class="flex gap-0.5">
                        <span class="thinking-pip"></span>
                        <span class="thinking-pip" style="animation-delay:120ms"></span>
                        <span class="thinking-pip" style="animation-delay:240ms"></span>
                    </span>
                    Working…
                </div>
            </div>

            <div class="shrink-0 p-2 border-t border-border-main flex items-end gap-1.5">
                <textarea
                    v-model="prompt"
                    rows="2"
                    class="input-field !text-[11px] grow resize-none"
                    placeholder="Describe what to build or change… (Enter to send, Shift+Enter for a new line)"
                    @keydown.enter.exact.prevent="sendPrompt"
                ></textarea>

                <CompanionAttachMenu
                    v-if="currentDiscussionId"
                    :discussion-id="currentDiscussionId"
                    :disabled="isGenerating"
                    @attached="handleAttached"
                    class="shrink-0"
                />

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

.companion-spark { animation: companion-spark 1.9s ease-in-out infinite; transform-origin: 32px 6px; }
@keyframes companion-spark {
    0%, 100% { opacity: 0.55; transform: scale(0.85); }
    50% { opacity: 1; transform: scale(1.25); }
}

.companion-eye { animation: companion-blink 4.6s infinite; transform-origin: center; transform-box: fill-box; }
.companion-eye.eye-right { animation-delay: 0.08s; }
@keyframes companion-blink {
    0%, 92%, 100% { transform: scaleY(1); }
    95% { transform: scaleY(0.12); }
}

.companion-mouth { animation: companion-smile 3.6s ease-in-out infinite; transform-origin: center; transform-box: fill-box; }
@keyframes companion-smile {
    0%, 100% { transform: scaleX(1); }
    50% { transform: scaleX(1.12); }
}

.companion-fin { animation: companion-fin 2.4s ease-in-out infinite; transform-origin: center; transform-box: fill-box; }
.companion-fin.fin-right { animation-delay: 0.35s; }
@keyframes companion-fin {
    0%, 100% { transform: translateY(0) scaleY(1); }
    50% { transform: translateY(1px) scaleY(0.82); }
}

.companion-orbit { animation: companion-orbit 7s linear infinite; transform-origin: 32px 32px; opacity: 0.85; }
@keyframes companion-orbit {
    from { transform: rotate(0deg); }
    to { transform: rotate(360deg); }
}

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

.thinking-pip {
    display: inline-block;
    width: 4px;
    height: 4px;
    border-radius: 9999px;
    background: currentColor;
    animation: companion-dot 1.1s ease-in-out infinite;
}

.companion-panel { animation: companion-in 0.22s cubic-bezier(0.34, 1.4, 0.64, 1); }
@keyframes companion-in {
    from { opacity: 0; transform: translateY(10px) scale(0.97); }
    to { opacity: 1; transform: translateY(0) scale(1); }
}

/* ── Collapsed protocol tags ── */
.tag-card {
    --tag-accent: #64748b;
    margin: 4px 0;
    border-radius: 10px;
    border: 1px solid rgb(148 163 184 / 0.35);
    border-left: 3px solid var(--tag-accent);
    background: rgb(255 255 255 / 0.65);
    overflow: hidden;
}
.dark .tag-card {
    background: rgb(15 23 42 / 0.55);
    border-color: rgb(71 85 105 / 0.65);
    border-left-color: var(--tag-accent);
}

.tag-processing { --tag-accent: #6366f1; }
.tag-thinking   { --tag-accent: #3b82f6; }
.tag-tool       { --tag-accent: #8b5cf6; }
.tag-artifact   { --tag-accent: #0ea5e9; }
.tag-note       { --tag-accent: #f59e0b; }
.tag-skill      { --tag-accent: #14b8a6; }
.tag-widget     { --tag-accent: #06b6d4; }
.tag-form       { --tag-accent: #a855f7; }
.tag-image      { --tag-accent: #ec4899; }
.tag-memory     { --tag-accent: #818cf8; }
.tag-plan       { --tag-accent: #10b981; }

.tag-card > summary {
    display: flex;
    align-items: center;
    gap: 5px;
    padding: 3px 7px;
    cursor: pointer;
    list-style: none;
    user-select: none;
    font-size: 9.5px;
    font-weight: 700;
    line-height: 1.3;
}
.tag-card > summary::-webkit-details-marker { display: none; }
.tag-card[open] > summary .tag-arrow { transform: rotate(90deg); }
.tag-arrow { transition: transform 0.15s ease; opacity: 0.55; }

.tag-chip { display: flex; align-items: center; gap: 5px; padding: 3px 7px; font-size: 9.5px; font-weight: 700; line-height: 1.3; }

.tag-dot { width: 6px; height: 6px; border-radius: 9999px; flex-shrink: 0; background: var(--tag-accent); }
.tag-label { font-weight: 800; letter-spacing: 0.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 55%; }
.tag-meta, .tag-count { font-family: ui-monospace, 'SF Mono', Consolas, monospace; font-size: 9px; opacity: 0.62; white-space: nowrap; }
.tag-preview { font-style: italic; opacity: 0.6; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; max-width: 42%; }
.tag-status { font-size: 8px; font-weight: 900; text-transform: uppercase; letter-spacing: 0.06em; padding: 0 5px; border-radius: 9999px; }
.tag-status.status-success, .tag-status.status-finished { background: #10b981; color: #fff; }
.tag-status.status-failure, .tag-status.status-failed, .tag-status.status-error { background: #ef4444; color: #fff; }

.tag-body {
    margin: 0;
    padding: 6px 8px;
    max-height: 220px;
    overflow: auto;
    border-top: 1px solid rgb(148 163 184 / 0.3);
    font-family: ui-monospace, 'SF Mono', Consolas, monospace;
    font-size: 9.5px;
    line-height: 1.45;
    white-space: pre-wrap;
    word-break: break-word;
}

/* ── Markdown body ── */
.md-body { font-size: 11px; line-height: 1.55; overflow-wrap: anywhere; }
.md-body > :first-child { margin-top: 0; }
.md-body > :last-child { margin-bottom: 0; }
.md-body :deep(p) { margin: 0 0 6px; }
.md-body :deep(strong) { font-weight: 800; }
.md-body :deep(em) { font-style: italic; }
.md-body :deep(h1), .md-body :deep(h2), .md-body :deep(h3), .md-body :deep(h4) { font-weight: 800; line-height: 1.3; margin: 10px 0 4px; letter-spacing: -0.01em; }
.md-body :deep(h1) { font-size: 14px; }
.md-body :deep(h2) { font-size: 13px; }
.md-body :deep(h3) { font-size: 12px; }
.md-body :deep(h4) { font-size: 10px; text-transform: uppercase; letter-spacing: 0.05em; opacity: 0.75; }
.md-body :deep(ul), .md-body :deep(ol) { margin: 0 0 6px; padding-left: 16px; }
.md-body :deep(ul) { list-style: disc; }
.md-body :deep(ol) { list-style: decimal; }
.md-body :deep(li) { margin: 1px 0; }
.md-body :deep(li > p) { margin: 0; }
.md-body :deep(a) { color: #2563eb; text-decoration: underline; }
.dark .md-body :deep(a) { color: #93c5fd; }
.md-body :deep(code) { font-family: ui-monospace, 'SF Mono', Consolas, monospace; font-size: 9.5px; padding: 1px 4px; border-radius: 5px; background: rgb(148 163 184 / 0.22); }
.dark .md-body :deep(code) { background: rgb(51 65 85 / 0.7); }
.md-body :deep(pre) { margin: 0; font-family: ui-monospace, 'SF Mono', Consolas, monospace; font-size: 9.5px; line-height: 1.45; white-space: pre; }
.md-body :deep(.code-block-skeleton) { margin: 6px 0; padding: 6px 8px; border-radius: 8px; border: 1px solid rgb(148 163 184 / 0.3); background: rgb(148 163 184 / 0.14); overflow-x: auto; }
.dark .md-body :deep(.code-block-skeleton) { border-color: rgb(71 85 105 / 0.6); background: rgb(15 23 42 / 0.6); }
.md-body :deep(.code-block-skeleton pre) { background: transparent; }
.md-body :deep(blockquote) { margin: 6px 0; padding: 2px 0 2px 8px; border-left: 3px solid rgb(148 163 184 / 0.6); opacity: 0.85; }
.md-body :deep(hr) { margin: 8px 0; border: 0; border-top: 1px solid rgb(148 163 184 / 0.4); }
.md-body :deep(table) { display: block; width: 100%; margin: 6px 0; border-collapse: collapse; font-size: 10px; overflow-x: auto; }
.md-body :deep(th), .md-body :deep(td) { border: 1px solid rgb(148 163 184 / 0.4); padding: 3px 5px; text-align: left; vertical-align: top; }
.md-body :deep(th) { background: rgb(148 163 184 / 0.16); font-weight: 800; white-space: nowrap; }
.md-body :deep(img) { max-width: 100%; height: auto; border-radius: 8px; }
.md-body :deep(kbd) { font-family: ui-monospace, 'SF Mono', Consolas, monospace; font-size: 9px; padding: 1px 4px; border-radius: 4px; border: 1px solid rgb(148 163 184 / 0.5); background: rgb(148 163 184 / 0.16); }

/* ── Round dividers ── */
.round-divider { display: flex; align-items: center; gap: 6px; margin: 6px 0; }
.round-divider::before, .round-divider::after { content: ''; height: 1px; flex: 1 1 auto; background: currentColor; opacity: 0.18; }
.round-pill { display: inline-flex; align-items: center; gap: 4px; padding: 1px 8px; border-radius: 9999px; border: 1px solid currentColor; font-size: 8.5px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.07em; opacity: 0.75; white-space: nowrap; max-width: 80%; }
.round-note { font-weight: 600; text-transform: none; letter-spacing: 0; font-style: italic; opacity: 0.75; overflow: hidden; text-overflow: ellipsis; }

@media (prefers-reduced-motion: reduce) {
    .companion-glow, .companion-body, .companion-shadow, .companion-spark,
    .companion-eye, .companion-mouth, .companion-fin, .companion-orbit,
    .think-dot, .thinking-pip, .companion-panel { animation: none !important; }
}
</style>

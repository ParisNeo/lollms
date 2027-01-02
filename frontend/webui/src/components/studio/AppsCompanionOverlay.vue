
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
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useAppsStore } from '../../stores/apps';
import { useDiscussionsStore } from '../../stores/discussions';
import { useSkillsStore } from '../../stores/skills';
import { useDataStore } from '../../stores/data';
import { useUiStore } from '../../stores/ui';
import { useAuthStore } from '../../stores/auth';
import useEventBus from '../../services/eventBus';
import { buildContextParts } from '../../services/contextStatusParts';
import { capabilityFlags } from '../../utils/capabilityRegistry';

import IconChatBubbleLeftRight from '../../assets/icons/IconChatBubbleLeftRight.vue';
import IconClock from '../../assets/icons/IconClock.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconCode from '../../assets/icons/IconCode.vue';
import IconSettings from '../../assets/icons/IconSettings.vue';
import IconMcp from '../../assets/icons/IconMcp.vue';
import IconMinus from '../../assets/icons/IconMinus.vue';
import IconThinking from '../../assets/icons/IconThinking.vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';
import IconCopy from '../../assets/icons/IconCopy.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconPhoto from '../../assets/icons/IconPhoto.vue';
import IconAdjustmentsHorizontal from '../../assets/icons/IconAdjustmentsHorizontal.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconDatabase from '../../assets/icons/IconDatabase.vue';
import CompanionAttachMenu from './CompanionAttachMenu.vue';

// Assistant content arrives interleaved with Lollms protocol tags. The parser
// turns them into collapsible, rounded parts so the panel never prints raw
// <processing> logs, tool payloads or round markers.
import { parseCompanionContent } from '../../services/companionContentParser';
// The project-standard sanitised markdown pipeline: escapes raw HTML, strips
// script/style/link blocks, inline styles, event handlers and dangerous URL
// schemes. Markdown is rendered, never trusted.
import { parsedMarkdown } from '../../services/markdownParser';

const props = defineProps({
    open: { type: Boolean, default: false },
    /** File the Versions tab should open on (set by the workspace's History button). */
    initialFile: { type: String, default: '' },
    /** 'chat' | 'versions' */
    initialTab: { type: String, default: 'chat' },
    /**
     * When true the panel renders in-flow (fills its container) instead of
     * floating over the app preview. Default true so building never hides the
     * running app; the user can still undock to a floating panel from the header.
     */
    docked: { type: Boolean, default: true },
});
const emit = defineEmits(['update:open', 'update:docked', 'refresh']);

const appsStore = useAppsStore();
const discussionsStore = useDiscussionsStore();
const skillsStore = useSkillsStore();
const dataStore = useDataStore();
const uiStore = useUiStore();
const authStore = useAuthStore();

const { activeAppId, activeApp, files, fileList, canEdit } = storeToRefs(appsStore);
const {
    messages: storeMessages,
    generationInProgress,
    currentDiscussionId,
    activeDiscussionContextStatus,
} = storeToRefs(discussionsStore);
/**
 * Render-safe view of the discussion.
 *
 * The store array is hydrated from the server and can briefly hold holes /
 * `undefined` entries (optimistic appends, aborted streams, branch pruning).
 * The template must never dereference those, so non-objects are dropped here.
 */
const messages = computed(() => (storeMessages.value || []).filter(
    msg => msg && typeof msg === 'object',
));
const { companionConfig, isLoadingDesign } = storeToRefs(appsStore);
const { skills: availableSkills } = storeToRefs(skillsStore);

// Generation on an app discussion is announced through the event bus instead of
// a full transcript reload (see `handleGenerationStatus` in the discussions
// store). This overlay owns the light refresh: code bundle + preview only.
const { on: onBus, off: offBus } = useEventBus();
const { userMcps, systemMcps, availableRagStores } = storeToRefs(dataStore);
const activeDiscussion = computed(() => discussionsStore.activeDiscussion || null);
const availableMcps = computed(() => [
    ...(userMcps.value || []),
    ...(systemMcps.value || []),
]);
const selectedMcpTools = computed(() => activeDiscussion.value?.active_tools || []);

const isOpen = computed({
    get: () => props.open,
    set: (value) => emit('update:open', value),
});

const activeTab = ref('chat');

// -- Chat --------------------------------------------------------------------
const prompt = ref('');
const isSending = ref(false);
const chatScroll = ref(null);
const changedPaths = ref([]);

/**
 * A turn is only truly running when something is streaming.
 *
 * `generationInProgress` is also hydrated from the server's
 * `/generation_status` when the discussion is selected — so a stale server
 * flag (a crashed background task, a run killed by a restart) left the
 * companion frozen on "Working…" with a Stop button while no request was ever
 * in flight. Require a streaming message (or our own in-flight send) before
 * calling it generating, otherwise the composer stays usable.
 */
// A message is "streaming" only while its flag is set AND the server actually
// reports generation in progress. If a turn ends with an empty/errored response
// the temp bubble can be left with `isStreaming: true` while
// `generationInProgress` is already false — that combination used to freeze the
// composer on "Working…" with a Stop button and no visible output.
const hasStreamingMessage = computed(
    () => (storeMessages.value || []).some(m => m && m.isStreaming)
);

const isGenerating = computed(() => {
    if (isSending.value) return true;
    if (!generationInProgress?.value) return false;
    // While our own send is the only thing in flight (`isSending`), the store
    // may not have flipped `generationInProgress` yet; otherwise we require a
    // truly streaming message so a stuck flag cannot keep this true forever.
    return hasStreamingMessage.value || isSending.value;
});

const canSend = computed(
    () => Boolean(activeAppId.value)
        && (prompt.value.trim().length > 0 || stagedImages.value.length > 0)
        && !isGenerating.value
);

/**
 * Parsed protocol parts per message, memoised on the raw content string so a
 * re-render (or a streaming chunk that changes nothing else) never re-scans.
 */
const partsCache = new Map();

// Streaming re-parse throttle. While a message is streaming, its content grows
// on EVERY token — re-running the full markdown pipeline (fence/math/table
// protection, sanitisation…) over the whole accumulated text each time is O(n²)
// and makes the companion feel sluggish next to the main chat. We keep showing
// the last parsed render and re-parse at most once per interval (with a
// trailing timer so the final text always lands).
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

function normalizeMessageContent(rawContent) {
    // Defensive: a binding / finalize payload can deliver structured `content`
    // (array of parts or an object) instead of a plain string. The parser
    // coerces non-strings to '' — which silently rendered an EMPTY bubble while
    // the composer stayed on "Working…". Normalise here so the value is either
    // shown as JSON or parsed as text, never dropped.
    if (typeof rawContent === 'string') return rawContent;
    if (rawContent == null) return '';
    if (Array.isArray(rawContent)) {
        return rawContent
            .map(part => (typeof part === 'string' ? part : (part && typeof part.text === 'string' ? part.text : '')))
            .join('');
    }
    if (typeof rawContent === 'object') {
        return typeof rawContent.text === 'string' ? rawContent.text : JSON.stringify(rawContent);
    }
    return String(rawContent);
}

function partsFor(message) {
    // Read the tick so Vue re-renders this message when the trailing throttle
    // timer fires (the stale cache entry is then re-parsed).
    void streamTick.value;
    const key = message?.id || '';
    const content = normalizeMessageContent(message?.content);
    const now = Date.now();
    const cached = partsCache.get(key);

    if (cached && cached.content === content) return cached.parts;

    if (cached && message?.isStreaming) {
        const elapsed = now - cached.parsedAt;
        if (elapsed < STREAM_PARSE_INTERVAL_MS) {
            // Still inside the throttle window: keep the previous render and
            // schedule a single trailing re-parse so the tail is not lost.
            scheduleStreamReparse(key, STREAM_PARSE_INTERVAL_MS - elapsed);
            return cached.parts;
        }
    }

    // Only the prose parts are markdown: protocol-tag bodies stay verbatim in
    // their collapsed <pre>, because a tool payload is data, not a document.
    const parts = parseCompanionContent(content).map(part =>
        part.kind === 'text' ? { ...part, html: parsedMarkdown(part.text) } : part
    );
    partsCache.set(key, { content, parts, parsedAt: now });
    return parts;
}

/**
 * Structured callback events (lollms_client EventMode contract, section 2.2).
 *
 * Callback events are telemetry: they never enter the message content, so the
 * tag parser cannot see them. In a pure tag stream most of this already rides
 * inline as <processing>/<tool> blocks; we therefore skip the event types the
 * parser already renders (`info`, whose payload is mirrored by processing
 * blocks) to avoid showing the same step twice in MIXED streams.
 */
const CALLBACK_EVENT_META = {
    tool_call: { label: 'Tool call', tone: 'tool' },
    tool_output: { label: 'Tool output', tone: 'tool' },
    step_start: { label: 'Step start', tone: 'processing' },
    step_end: { label: 'Step end', tone: 'processing' },
    warning: { label: 'Warning', tone: 'warn' },
    error: { label: 'Error', tone: 'error' },
    exception: { label: 'Error', tone: 'error' },
    form_submitted: { label: 'Form submitted', tone: 'form' },
};

function eventBody(event) {
    const content = event?.content ?? event?.message ?? event?.detail;
    if (content == null) return '';
    if (typeof content === 'string') return content;
    try {
        return JSON.stringify(content, null, 2);
    } catch {
        return String(content);
    }
}

/** Line count of an event body (empty body => 0). */
function countLines(text) {
    if (typeof text !== 'string' || !text) return 0;
    return text.split('\n').length;
}

function eventLabel(event, descriptor) {
    const meta = event?.meta || event?.content || {};
    const name = meta.tool_name || meta.name || (typeof meta === 'object' ? meta.id : '');
    return name ? `${descriptor.label}: ${name}` : descriptor.label;
}

/** Callback telemetry worth showing in the transcript, in arrival order. */
function structuredEventsFor(message) {
    const events = Array.isArray(message?.events) ? message.events : [];
    return events
        .filter(event => event && typeof event === 'object')
        .filter(event => Object.prototype.hasOwnProperty.call(CALLBACK_EVENT_META, event.type))
        .map((event, index) => {
            const descriptor = CALLBACK_EVENT_META[event.type];
            const body = eventBody(event);
            const meta = event?.meta || {};
            return {
                key: `${message?.id || 'msg'}-ev-${index}`,
                label: eventLabel(event, descriptor),
                tone: descriptor.tone,
                meta: event?.type || '',
                status: meta.success === false || meta.status === 'error' ? 'error' : (meta.status || ''),
                body,
                lines: countLines(body),
                closed: true,
            };
        });
}

/** Forms declared by the turn (form_ready callback or recovered from tags). */
function formsFor(message) {
    const forms = Array.isArray(message?.forms) ? message.forms : [];
    return forms.filter(form => form && typeof form === 'object').map((form, index) => {
        const fields = Array.isArray(form.fields) ? form.fields : [];
        return {
            key: `${message?.id || 'msg'}-form-${index}`,
            label: form.title || form.id || 'Form',
            fields: fields.map(field => field?.label || field?.name || field?.type || '').filter(Boolean),
        };
    });
}

/** Sources & references attached to the turn (RAG / web). */
function sourcesFor(message) {
    const sources = message?.sources || message?.metadata?.sources || [];
    return (Array.isArray(sources) ? sources : []).filter(source => source && typeof source === 'object');
}

function sourceHref(source) {
    const raw = String(source?.url || source?.source || '').trim();
    return /^https?:\/\//i.test(raw) ? raw : '';
}

/** Short, single-line reasoning preview for the collapsed thinking header. */
function thoughtPreview(text) {
    const line = String(text || '')
        .split('\n')
        .map(entry => entry.trim())
        .find(Boolean) || '';
    return line.length > 70 ? `${line.slice(0, 70)}...` : line;
}

// -- Attachments -------------------------------------------------------------
// Attaching files, images, datastores, skills, notes and MCP tools is delegated
// to `CompanionAttachMenu`, which mirrors the main composer's ingest popover
// against the app's own discussion. The composer therefore ships no per-message
// effort control: the companion effort saved in the Settings tab is applied
// server-side on every app turn, so a second control here could only fight it.

/**
 * What the mascot is doing right now, which drives its animation:
 * `thinking` while the model works, `reading` on the versions tab, else `idle`.
 */
const mascotMood = computed(() => {
    if (isGenerating.value) return 'thinking';
    if (activeTab.value === 'versions') return 'reading';
    return 'idle';
});

const hasActiveApp = computed(() => Boolean(activeAppId.value));

const MASCOT_HINTS = {
    idle: 'Ask me for a change',
    thinking: 'Thinking it through...',
    reading: 'Browsing the timeline',
};

const mascotHint = computed(() => MASCOT_HINTS[mascotMood.value]);

// -- Context usage bar -------------------------------------------------------
// Mirrors the main composer's context bar (ChatInput.vue): the store already
// holds the server's `get_context_status()` report for the bound discussion,
// and the shared `buildContextParts` maps it to coloured segments so the two
// surfaces can never drift.
const showContextBar = computed(
    () => Boolean(authStore.user?.show_token_counter) && Boolean(activeDiscussionContextStatus.value)
);

const contextMaxTokens = computed(() => {
    const rawMax = activeDiscussionContextStatus.value?.max_tokens;
    if (rawMax && Number(rawMax) > 1) return Number(rawMax);
    return 4096;
});

const contextCurrentTokens = computed(() =>
    Number(activeDiscussionContextStatus.value?.current_tokens) || 0
);

function contextPercentage(tokens) {
    return contextMaxTokens.value > 0 ? (tokens / contextMaxTokens.value) * 100 : 0;
}

const contextTotalPercentage = computed(() => contextPercentage(contextCurrentTokens.value));

const contextParts = computed(() =>
    buildContextParts(activeDiscussionContextStatus.value, {}).map(part => ({
        label: part.label,
        value: part.val,
        colorClass: part.color,
    }))
);

async function refreshContextStatus(discussionId = null) {
    const id = discussionId || activeAppId.value;
    if (!id || typeof discussionsStore.fetchContextStatus !== 'function') return;
    try {
        await discussionsStore.fetchContextStatus(id);
    } catch (e) {
        // Context telemetry is best-effort: never block the companion.
    }
}

// -- Clipboard ---------------------------------------------------------------
/** Message id that was most recently copied, so its button can confirm. */
const copiedMessageId = ref(null);
const isCopyingDiscussion = ref(false);
const isClearingDiscussion = ref(false);
let copiedTimer = null;

// ?-? Message actions: edit / delete / regenerate ?-?-?-?-?-?-?-?-?-?-?-?-?-?-?-?-?-?-?-?-?-?-?-?
/** Id of the message currently being edited in place (null = editor closed). */
const editingMessageId = ref(null);
const editingDraft = ref('');
const isDeletingMessage = ref(false);
const regeneratingMessageId = ref(null);
/**
 * Images staged for the NEXT turn (pasted, dropped or picked via the attach
 * menu). Mirrors the main composer's `stagedImages`: the raw File is kept so
 * `sendMessage({ image_files })` uploads it to the chat-image endpoint and the
 * backend feeds the pixels to the vision model. Only the preview URL lives
 * client-side, so the LLM receives the real file, not a data: URL it cannot read.
 */
const stagedImages = ref([]);

function removeStagedImage(index) {
    const removed = stagedImages.value.splice(index, 1)[0];
    if (removed?.previewUrl) URL.revokeObjectURL(removed.previewUrl);
}

function clearStagedImages() {
    stagedImages.value.forEach(img => { if (img?.previewUrl) URL.revokeObjectURL(img.previewUrl); });
    stagedImages.value = [];
}

/**
 * Drain the queue WITHOUT revoking the object URLs (send path).
 *
 * The store awaits the upload before it builds the optimistic user bubble, so
 * revoking here would blank the thumbnail the bubble is about to show. The
 * detached URLs stay alive for that one render and are collected with the page.
 */
function detachStagedImages() {
    const detached = stagedImages.value;
    stagedImages.value = [];
    return detached;
}

/**
 * Images attached to a turn, in the same precedence the main chat bubble uses:
 * the local optimistic previews first, then the references the server returns
 * once the upload has been persisted. Without this the companion showed a
 * text-only bubble while the model was clearly answering about the picture.
 */
function messageImages(msg) {
    const local = Array.isArray(msg?.localImageUrls) ? msg.localImageUrls : [];
    if (local.length > 0) return local;
    return Array.isArray(msg?.image_references) ? msg.image_references : [];
}

/** Open one of a turn's images in the shared zoom/pan lightbox. */
function openMessageImage(msg, index) {
    const list = messageImages(msg).map((src, i) => ({ id: `${msg?.id || 'msg'}-img-${i}`, src }));
    if (list.length === 0) return;
    uiStore.openImageViewer({ imageList: list, startIndex: index });
}
const composerEl = ref(null);

// The companion panel has no `canChat` prop: it can always edit its own app
// discussion. (An earlier `Boolean(props.canChat - true)` evaluated `undefined
// - true` => NaN => false, silently disabling in-place editing.)
const canMutateDiscussion = computed(() => true);

/** Ceiling per image, matching the main composer's guard. */
const MAX_PASTED_IMAGE_BYTES = 8_000_000;
function startEditing(message) {
    if (!canMutateDiscussion.value || !message || message.sender_type !== 'user') return;
    editingMessageId.value = message.id;
    editingDraft.value = message.content || '';
    nextTick(() => {
        const node = document.querySelector(`[data-edit-input="${message.id}"]`);
        if (node && typeof node.focus === 'function') node.focus();
    });
}

function cancelEditing() {
    editingMessageId.value = null;
    editingDraft.value = '';
}

/** Persist an edited user turn, then rebuild the local list. */
async function saveEdit(message) {
    const appId = activeAppId.value;
    const content = editingDraft.value.trim();
    if (!appId || !message || !content || isSending.value) return;

    isSending.value = true;
    try {
        if (discussionsStore.currentDiscussionId !== appId) {
            await discussionsStore.selectDiscussion(appId, null, true);
        }
        await discussionsStore.saveMessageChanges({
            messageId: message.id,
            newContent: content,
        });
        editingMessageId.value = null;
        editingDraft.value = '';
        await reloadMessages();
        emit('refresh');
    } catch (e) {
        uiStore.addNotification('Could not save this message.', 'error');
    } finally {
        isSending.value = false;
    }
}

/**
 * Persist the edited prompt, then ask the model again from that turn.
 * The save is what makes the new text authoritative (delete + resend).
 */
async function saveAndRegenerate(message) {
    const appId = activeAppId.value;
    const content = editingDraft.value.trim();
    if (!appId || !message || !content || isSending.value || isGenerating.value) return;

    isSending.value = true;
    let saved = false;
    try {
        if (discussionsStore.currentDiscussionId !== appId) {
            await discussionsStore.selectDiscussion(appId, null, true);
        }
        await discussionsStore.saveMessageChanges({
            messageId: message.id,
            newContent: content,
        });
        saved = true;
        editingMessageId.value = null;
        editingDraft.value = '';
        await reloadMessages();
        emit('refresh');
    } catch (e) {
        uiStore.addNotification('Could not save this message.', 'error');
    } finally {
        isSending.value = false;
    }

    if (saved) {
        await regenerateFrom({ ...message, content });
    }
}

/** Delete a single turn (the backend removes its descendants too). */
async function deleteMessage(message) {
    const appId = activeAppId.value;
    if (!appId || !message || isDeletingMessage.value) return;
    const result = await uiStore.showConfirmation({
        title: 'Delete this message?',
        message: 'This message and every reply that follows it will be removed. Your app files are untouched.',
        confirmText: 'Delete',
    });
    const confirmed = typeof result === 'boolean' ? result : Boolean(result?.confirmed);
    if (!confirmed) return;

    isDeletingMessage.value = true;
    try {
        // The store deletes against `currentDiscussionId`, which a foreign chat
        // may still own. Re-bind the app's own discussion before mutating.
        if (discussionsStore.currentDiscussionId !== appId) {
            await discussionsStore.selectDiscussion(appId, null, true);
        }
        await discussionsStore.deleteMessage({ messageId: message.id });
        await reloadMessages();
    } catch (e) {
        uiStore.addNotification(
            e?.message ? `Could not delete this message: ${e.message}` : 'Could not delete this message.',
            'error'
        );
    } finally {
        isDeletingMessage.value = false;
    }
}

/**
 * Re-run generation from a user turn: the assistant replies below that turn
 * are dropped server-side, then the turn is re-sent through the normal pipeline.
 */
async function regenerateFrom(message) {
    const appId = activeAppId.value;
    if (!appId || !message || isGenerating.value || regeneratingMessageId.value) return;
    if (message.sender_type !== 'user') return;

    regeneratingMessageId.value = message.id;
    try {
        if (discussionsStore.currentDiscussionId !== appId) {
            await discussionsStore.selectDiscussion(appId, null, true);
        }
        await discussionsStore.deleteMessage({ messageId: message.id });
        await reloadMessages();
        await sendPrompt(message.content || '', { skipClear: true });
    } catch (e) {
        uiStore.addNotification('Could not regenerate from this message.', 'error');
    } finally {
        regeneratingMessageId.value = null;
    }
}

/** Snapshot the app files right after a generation, so the diff can be shown. */
/** True while the app's discussion is being fetched from the server. */
const isLoadingDiscussion = ref(false);

/** Guards against a double-invocation (rapid click, re-render) resending twice. */
const isResending = ref(false);


/**
 * Answer one of the user's own messages again.
 *
 * This is a RESEND, not a new turn: the store's `is_resend` + `parent_message_id`
 * contract re-runs generation under the existing user bubble without appending
 * a second copy (the duplicate-bubble bug) and without inserting another row
 * server-side. Passing the anchor is what makes the assistant reply land under
 * the right message; without it the turn is orphaned and the model silently
 * never answers.
 */
async function resendMessage(message) {
    if (!message || isGenerating.value || isResending.value) return;
    if (message.sender_type !== 'user') return;
    const text = String(message.content || '').trim();
    if (!text) return;
    isResending.value = true;
    try {
        await ensureDiscussion();
        // Resend is a BRANCH from this user message: point the server's active
        // branch at it and reload the truncated path first, so every stale
        // sibling branch (the old reply and anything after it) disappears from
        // the UI instead of the new reply being appended after the old one.
        if (typeof discussionsStore.switchBranch === 'function') {
            await discussionsStore.switchBranch(message.id);
        } else {
            const list = storeMessages.value || [];
            const idx = list.findIndex(m => m.id === message.id);
            if (idx >= 0) storeMessages.value = list.slice(0, idx + 1);
        }
        await sendPrompt(text, { skipClear: true, isResend: true, anchorId: message.id });
    } finally {
        isResending.value = false;
    }
}


async function reloadMessages() {
    const appId = activeAppId.value;
    if (!appId) return;
    isLoadingDiscussion.value = true;
    try {
        await discussionsStore.loadDiscussion(appId);
    } catch (e) {
        // The store already surfaced the failure.
    } finally {
        isLoadingDiscussion.value = false;
    }
}

// -- Staged vision images ----------------------------------------------------

/**
 * Stage one or more image files for the next turn (paste, drop, attach menu).
 *
 * The pixel bytes are NEVER inlined into the prompt: the raw File is kept on
 * `stagedImages` and handed to `discussionsStore.sendMessage({ image_files })`,
 * which uploads it to the chat-image endpoint and travels as
 * `image_server_paths_json` — the exact channel the main composer uses. Only
 * the object-URL preview is local to the browser.
 */
function acceptImageFiles(files) {
    const list = Array.from(files || []).filter(
        file => file && String(file.type || '').startsWith('image/')
    );
    if (list.length === 0) return;
    const accepted = [];
    for (const file of list) {
        if (file.size > MAX_PASTED_IMAGE_BYTES) {
            uiStore.addNotification(`"${file.name || 'image'}" is too large (max ~8 MB).`, 'error');
            continue;
        }
        stagedImages.value.push({ file, previewUrl: URL.createObjectURL(file) });
        accepted.push(file);
    }
    if (accepted.length > 0) {
        uiStore.addNotification(
            accepted.length === 1
                ? 'Image attached - it will be sent with your next message.'
                : `${accepted.length} images attached - they will be sent with your next message.`,
            'success'
        );
    }
}


/**
 * Copy text, preferring the async Clipboard API.
 *
 * `navigator.clipboard` is unavailable on insecure origins, so the selection
 * fallback is what keeps this working over plain http (a real deployment case).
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
        // Fall through to the legacy path (denied permission, insecure origin).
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

/** Copy one turn exactly as the model produced it (markers included). */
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

/**
 * Copy the whole conversation.
 *
 * The server exports the real active branch; falling back to the loaded
 * messages only matters while the discussion has never been persisted.
 */
async function copyDiscussion() {
    if (isCopyingDiscussion.value) return;
    isCopyingDiscussion.value = true;
    try {
        let markdown = '';
        try {
            markdown = await discussionsStore.fetchDiscussionMarkdown(activeAppId.value);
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

/** Wipe the conversation but keep the app files and the discussion itself. */
async function clearConversation() {
    if (isClearingDiscussion.value || isGenerating.value) return;
    const result = await uiStore.showConfirmation({
        title: 'Clear this conversation?',
        message: 'Every message will be removed. Your app files, versions and published app are kept.',
        confirmText: 'Clear',
    });
    const confirmed = typeof result === 'boolean' ? result : Boolean(result?.confirmed);
    if (!confirmed) return;

    isClearingDiscussion.value = true;
    try {
        await discussionsStore.clearDiscussion(activeAppId.value);
        partsCache.clear();
        changedPaths.value = [];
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

/** True while the chat view is (near) the bottom; scrolling up disables auto-follow. */
const chatFollowBottom = ref(true);

function updateChatFollowState() {
    const node = chatScroll.value;
    if (!node) return;
    const distance = node.scrollHeight - node.scrollTop - node.clientHeight;
    chatFollowBottom.value = distance < 80;
}

async function scrollChatToBottom(force = false) {
    await nextTick();
    const node = chatScroll.value;
    if (!node) return;
    if (!force && !chatFollowBottom.value) return;
    node.scrollTop = node.scrollHeight;
    chatFollowBottom.value = true;
}

// Keep the newest content in view while messages grow: new bubbles always
// jump to the bottom, streamed content follows only when the user is already
// at the bottom (so reading earlier messages is never interrupted).
watch(
    () => {
        const list = messages.value;
        const last = list[list.length - 1];
        const lastLen = last ? (last.content || '').length + (last.thoughts || '').length : 0;
        return `${list.length}:${last ? last.id : ''}:${lastLen}`;
    },
    async () => {
        const last = messages.value[messages.value.length - 1];
        if (last && last.isStreaming && !chatFollowBottom.value) return;
        await scrollChatToBottom();
    }
);

async function ensureDiscussion(force = true) {
    const id = activeAppId.value;
    if (!id) return;
    // Never reload (and thereby stop an in-flight generation) when the store
    // is already bound to this app's discussion.
    if (!force && discussionsStore.currentDiscussionId === id) return;
    // The app's discussion is tagged `app_project_kind`, so it never appears in
    // the normal chat list while the full generation pipeline stays available.
    isLoadingDiscussion.value = true;
    try {
        await discussionsStore.selectDiscussion(id, null, true);
        await refreshContextStatus(id);
    } finally {
        isLoadingDiscussion.value = false;
    }
}

// The panel stays mounted while the admin browses the studio, so selecting a
// different app (e.g. opening a zoo app to edit it) must rebind the companion
// to THAT app's discussion: otherwise the chat keeps the previous project's
// discussion — or none — and the app's discussion appears impossible to open.
watch(activeAppId, async (id, previousId) => {
    if (id === previousId) return;
    prompt.value = '';
    clearStagedImages();
    changedPaths.value = [];
    generationSnapshot.value = null;
    if (!id) return;
    await ensureDiscussion();
});

// Opening the panel must also bind the discussion when the app was selected
// while the companion was closed.
watch(isOpen, async (open) => {
    if (!open) return;
    await ensureDiscussion(false);
});

function _versionSnapshot() {
    const snapshot = new Map();
    for (const entry of fileList.value || []) {
        snapshot.set(entry.path, entry.version);
    }
    return snapshot;
}

/**
 * Clipboard paste on the composer.
 *
 * A pasted image is uploaded through the discussion-images endpoint (the same
 * one the attach menu uses) so it becomes a real attachment on the app's own
 * discussion. Inlining it as a `data:` markdown URL does not work: the server
 * refuses that payload ("This build cannot accept a pasted image.").
 */
/** The attach menu added an attachment to the discussion: refresh the app. */
function handleAttached() {
    emit('refresh');
}

/** The attach menu picked image(s): stage them as vision attachments. */
function handleAttachImages(files) {
    acceptImageFiles(files);
}

/** Clipboard paste: stage every pasted image for the next turn. */
function handleComposerPaste(event) {
    const items = event?.clipboardData?.items || [];
    const pastedFiles = [];
    for (const item of items) {
        if (item.kind !== 'file' || !String(item.type || '').startsWith('image/')) continue;
        const file = item.getAsFile();
        if (file) pastedFiles.push(file);
    }
    if (pastedFiles.length > 0) {
        event.preventDefault();
        acceptImageFiles(pastedFiles);
    }
}

async function sendPrompt(forcedText = null, options = {}) {
    const rawText = forcedText === null ? prompt.value : String(forcedText ?? '');
    const text = rawText.trim();
    const appId = activeAppId.value;
    if (!text || !appId || isGenerating.value) return;

    // The store resolves the target discussion from `currentDiscussionId`, which
    // a foreign chat may still own (the panel stays mounted across navigation).
    // Without this rebind the prompt is delivered to that other chat: the app's
    // companion shows no reply and the model appears to never answer.
    if (discussionsStore.currentDiscussionId !== appId) {
        await ensureDiscussion();
    }

    // Snapshot the staged images BEFORE draining them: the payload below reads
    // this list, and draining first silently sent an image-less turn. The
    // preview URLs are detached (not revoked) so the optimistic user bubble can
    // still paint them while the upload is in flight.
    const imageFiles = stagedImages.value.map(item => item.file);
    const localImageUrls = stagedImages.value.map(item => item.previewUrl);

    prompt.value = '';
    detachStagedImages();
    isSending.value = true;
    changedPaths.value = [];
    chatFollowBottom.value = true;
    await scrollChatToBottom(true);

    generationSnapshot.value = _versionSnapshot();
    try {
        // No thinking override is sent: `sendMessage()` then falls back to the
        // user's global thinking settings, and the companion effort level saved
        // in the Design tab is applied by the backend on every app turn.
        // `is_resend` tells the store NOT to append a second local user bubble:
        // the turn being resent already exists in the transcript, so only the
        // assistant reply is new. Without it the panel shows the same prompt
        // twice and both copies get persisted server-side.
        // Images staged in the composer travel on the same payload the main
        // ChatInput uses: `image_files` (raw Files) is uploaded by the store to
        // the chat-image endpoint and forwarded as `image_server_paths_json`,
        // which is what feeds the model's vision encoder. Resends keep the
        // existing text-only contract (the turn is replayed, not re-attached).
        const payload = options.isResend
            ? { prompt: text, is_resend: true, parent_message_id: options.anchorId || null }
            : {
                prompt: text,
                image_server_paths: [],
                localImageUrls,
                image_files: imageFiles,
            };
        await discussionsStore.sendMessage(payload);
        // `sendMessage()` resolves when the request has been accepted, not when
        // the assistant finished writing: generation usually continues as a
        // background task and the completion is handled by the
        // `generationInProgress` falling-edge watcher below. Only if no
        // generation ever starts (instant error / no background task) do we
        // fall back to syncing - and we give the WS status a moment to arrive
        // first so a normal turn is not synced twice.
        setTimeout(async () => {
            if (!generationInProgress?.value) await syncAfterGeneration(appId);
        }, 1200);
    } catch (e) {
        generationSnapshot.value = null;
        uiStore.addNotification('The assistant could not answer. Check the task manager.', 'error');
    } finally {
        isSending.value = false;
        await scrollChatToBottom();
    }
}

/** File versions captured when the prompt was sent, to diff the outcome. */
const generationSnapshot = ref(null);

/** Single-flight guard: the falling edge and the bus signal describe the SAME
 *  generation end, so only one refresh pass may run. */
let syncInFlight = null;

/**
 * Re-read the project once the assistant has written to it.
 *
 * The assistant edits through the artefact system, so the store's snapshot is
 * stale until the bundle is fetched again - that single reload is what makes
 * the editor, the file list and the preview reflect the new code. `refresh`
 * tells the workspace to reload ONLY the preview iframe; the discussion
 * transcript is not touched.
 */
async function syncAfterGeneration(appId = activeAppId.value) {
    if (!appId) return;
    if (syncInFlight) return syncInFlight;
    syncInFlight = (async () => {
        try {
            // Capture the pre-refresh fingerprint so we can tell whether the
            // assistant actually wrote anything. Without this, every turn (and
            // every agentic step, since generation status flips per step) fired
            // `refresh`, which bumps previewKey and hard-reloads the app iframe —
            // the preview was flashing on every single event.
            const beforeSig = _fileBundleSignature();
            await appsStore.refreshFiles(appId);
            await refreshContextStatus(appId);
            const snapshot = generationSnapshot.value;
            if (snapshot) {
                changedPaths.value = [..._versionSnapshot().entries()]
                    .filter(([path, version]) => snapshot.get(path) !== version)
                    .map(([path]) => path);
                generationSnapshot.value = null;
            }
            const changed = _fileBundleSignature() !== beforeSig
                || (changedPaths.value && changedPaths.value.length > 0)
                || !beforeSig;
            if (changed) {
                emit('refresh');
            }
        } finally {
            syncInFlight = null;
        }
    })();
    return syncInFlight;
}

/**
 * Cheap fingerprint of the loaded file bundle (paths + versions). Used to decide
 * whether a hard preview reload is warranted after a turn: reloading an
 * iframe destroys the running app (and breaks an in-flight screenshot capture),
 * so it must only happen when a file actually changed.
 */
function _fileBundleSignature() {
    const list = fileList.value || [];
    if (!list.length) return '';
    return list
        // Content hash, NOT `version`: a metadata-only edit (unlocking a file
        // for the context) bumps the artefact version while the served bytes
        // stay identical, which used to hard-reload the preview needlessly.
        .map((f) => `${f.path}@${f.content_hash ?? f.version ?? ''}`)
        .sort()
        .join('|');
}

const isStopping = ref(false);

async function stopGeneration() {
    if (typeof discussionsStore.stopGeneration !== 'function' || isStopping.value) return;
    isStopping.value = true;
    try {
        await discussionsStore.stopGeneration();
    } catch (e) {
        // Stopping is best-effort: the generation may already have finished.
    } finally {
        // The button only leaves the "stopping" state once generation is truly
        // over; the watcher below clears the flag if the stop resolves first.
        if (!generationInProgress?.value) isStopping.value = false;
    }
}

watch(generationInProgress, (active) => {
    if (!active) isStopping.value = false;
});

// -- Versions ----------------------------------------------------------------
const versionPath = ref('');
const versions = ref([]);
const isLoadingVersions = ref(false);
const selectedVersion = ref(null);
const versionContent = ref('');
const isLoadingVersionContent = ref(false);
const isReverting = ref(false);

const currentContent = computed(() => files.value[versionPath.value] - '');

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
        uiStore.addNotification("Could not load this file's versions.", 'error');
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
        generationSnapshot.value = null;
        changedPaths.value = [versionPath.value];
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
    if (!value) return '-';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '-';
    return date.toLocaleString(undefined, {
        month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
    });
}

// -- Design template + companion configuration -------------------------------
/**
 * Companion capability catalog for the Settings panel.
 *
 * App-build specific capabilities (backend, multi-file, console, assets, ...)
 * come first, then the FULL shared chat-flag registry so the companion can be
 * configured exactly like a normal discussion. Every key is whitelisted by the
 * backend (`CAPABILITY_KEYS` in `apps_studio_templates.py`) and applied to the
 * user's flags on every app turn.
 */
const APP_CAPABILITY_ITEMS = [
    { key: 'backend', emoji: '🗄️', label: 'Backend database', hint: 'Give the app a real SQLite database (appDB).' },
    { key: 'multi_file', emoji: '📂', label: 'Multi-file', hint: 'Split code into logical files.' },
    { key: 'a11y', emoji: '♿', label: 'Accessible', hint: 'Enforce keyboard + contrast baseline.' },
    { key: 'self_verify', emoji: '✅', label: 'Self-check', hint: 'Re-read and fix its own output before finishing.' },
    { key: 'console', emoji: '🖥️', label: 'Console access', hint: 'Read runtime errors and failed requests when debugging.' },
    { key: 'assets', emoji: '🎨', label: 'Art assets', hint: 'Generate and inspect textures and 3D models.' },
    { key: 'multiplayer', emoji: '🌐', label: 'Multiplayer', hint: 'Real-time multiplayer via platform WebSocket rooms.' },
];

/** Full chat capability flags (mirrors the composer's Generation Controls). */
const REGISTRY_CAPABILITY_ITEMS = capabilityFlags.map(flag => ({
    key: flag.key,
    emoji: flag.emoji,
    label: flag.label,
    hint: flag.description,
    group: flag.group,
}));

const CAPABILITY_ITEMS = [...APP_CAPABILITY_ITEMS, ...REGISTRY_CAPABILITY_ITEMS];

/** Reasoning effort ladder — the four levels the backend accepts, plus Default. */
const EFFORT_LEVELS = [
    { value: 'low', label: 'Low', hint: 'Quick check before answering.' },
    { value: 'medium', label: 'Medium', hint: 'Balanced multi-step work.' },
    { value: 'high', label: 'High', hint: 'Deep, deliberate reasoning.' },
    { value: 'max', label: 'Max', hint: 'Maximum effort, slowest.' },
];

/** How many capabilities are currently ON, for the header count chip. */
const enabledCapabilityCount = computed(
    () => CAPABILITY_ITEMS.filter(item => capabilities.value[item.key]).length
);

/**
 * Reasoning effort is "active" when a non-empty level is stored. `Default`
 * (null) turns the master switch off, matching ChatInput where toggling the
 * switch off falls back to the model's native behaviour.
 */
const isEffortActive = computed(() => Boolean(companionEffort.value));

/** Collapsed by default; the header row toggles it like Generation Controls. */
const isCapabilitiesOpen = ref(true);
const isSkillPickerOpen = ref(false);
const isToolPickerOpen = ref(false);

async function toggleEffortMaster() {
    // Off -> Default (null); On -> Low, the safest non-empty starter level.
    await selectCompanionEffort(isEffortActive.value ? null : 'low');
}

async function resetCompanionDefaults() {
    if (!canEdit.value) return;
    try {
        // Dropping the explicit effort hands control back to the user's global
        // reasoning settings (backend falls back to them per turn).
        await appsStore.saveCompanionConfig({ effort: null });
    } catch (e) {
        // The store already surfaced the failure.
    }
}

// -- RAG datastores (mirrors the main composer / attach menu) ----------------
// The FULL `availableRagStores` list (owned + shared) is always visible, and
// every datastore is active by default: a discussion that has never had a RAG
// selection is treated as "all selected" until the user changes it.
const ragTouchedDiscussions = new Set();

const activeDiscussionId = computed(
    () => discussionsStore.currentDiscussionId || activeAppId.value
);

/** Raw persisted selection (never the default-all fallback). */
const persistedRagIds = computed(() => {
    const raw = activeDiscussion.value?.rag_datastore_ids;
    return Array.isArray(raw) ? raw : [];
});

const ragSelectionTouched = computed(() => {
    const id = activeDiscussionId.value;
    return Boolean(id) && ragTouchedDiscussions.has(id);
});


async function persistRagSelection(ids) {
    const discussionId = activeDiscussionId.value;
    if (!discussionId) return;
    try {
        await discussionsStore.updateDiscussionRagStores({
            discussionId,
            ragDatastoreIds: ids,
        });
    } catch (e) {
        // The store already surfaced the failure.
    }
}

/** Attached datastores: only what the user explicitly selected. */
const ragStoreSelection = computed(() => persistedRagIds.value);

function isRagSelected(storeId) {
    return ragStoreSelection.value.includes(storeId);
}

async function toggleRagStore(storeId) {
    const current = new Set(ragStoreSelection.value);
    if (current.has(storeId)) current.delete(storeId);
    else current.add(storeId);
    await persistRagSelection(Array.from(current));
}

async function selectAllRagStores() {
    await persistRagSelection(availableRagStores.value.map(store => store.id));
}

async function clearAllRagStores() {
    await persistRagSelection([]);
}


/**
 * Capabilities the companion will ACTUALLY use on the next turn.
 *
 * The stored `companion_config.capabilities` map is deliberately SPARSE: an
 * absent key means "inherit the user's own chat flag" (see
 * `read_companion()` in apps_studio_templates.py). Rendering that sparse map
 * directly made every untouched switch read as OFF, so the panel disagreed
 * with the user's Generation Controls even though the backend was honouring
 * them. Resolve the effective value instead: user flag, overridden by an
 * explicit companion key when one was stored.
 */
const capabilities = computed(() => {
    const userFlags = authStore.user || {};
    const explicit = companionConfig.value?.capabilities || {};
    const resolved = {};
    for (const item of CAPABILITY_ITEMS) {
        resolved[item.key] = Object.prototype.hasOwnProperty.call(explicit, item.key)
            ? Boolean(explicit[item.key])
            : Boolean(userFlags[item.key]);
    }
    return resolved;
});

/**
 * Reasoning effort shown in the panel: the companion's explicit level, else
 * the user's global reasoning settings so the switch mirrors what the backend
 * falls back to (`COMPANION EFFORT` in backend/generation/llm.py).
 */
const companionEffort = computed(() => {
    const stored = companionConfig.value?.effort ?? null;
    if (stored) return stored;
    const user = authStore.user || {};
    if (user.reasoning_activation) return user.reasoning_effort || 'low';
    return null;
});


const attachedSkillNames = computed(() => companionConfig.value?.skills || []);

const attachedSkills = computed(() =>
    attachedSkillNames.value.map(
        name => availableSkills.value.find(skill => skill.name === name) || { name, is_system: false }
    )
);

const attachedMcpTools = computed(() =>
    availableMcps.value.filter(mcp => isMcpSelected(mcp))
);

function isMcpSelected(mcp) {
    const selected = selectedMcpTools.value || [];
    return selected.includes(mcp.name) || selected.includes(mcp.id);
}

/** Toggle one MCP toolset on the app's discussion (same path as the attach menu). */
async function toggleMcpTool(mcp) {
    const discussionId = discussionsStore.currentDiscussionId || activeAppId.value;
    if (!discussionId) return;
    const name = mcp.name || mcp.id;
    const current = new Set(selectedMcpTools.value || []);
    if (current.has(name)) current.delete(name);
    else current.add(name);
    try {
        await discussionsStore.updateDiscussionMcps({
            discussionId,
            mcp_tool_ids: Array.from(current),
        });
    } catch (e) {
        // The store already surfaced the failure.
    }
}

async function loadDesignPanel() {
    if (!activeAppId.value) return;
    await appsStore.fetchAppConfig(activeAppId.value);
    if (availableSkills.value.length === 0) {
        await skillsStore.fetchSkills();
    }
    if (availableMcps.value.length === 0) {
        await dataStore.fetchMcps();
    }
    if (availableRagStores.value.length === 0) {
        await dataStore.fetchDataStores();
    }
}

async function toggleCapability(key) {
    // Persist the FULL resolved map, not just the toggled key: once the user
    // touches one switch, every visible switch becomes an explicit companion
    // override, so the panel and the backend can never drift apart again.
    const next = { ...capabilities.value, [key]: !capabilities.value[key] };
    try {
        await appsStore.saveCompanionConfig({ capabilities: next });
    } catch (e) {
        // The store already surfaced the failure.
    }
}

async function selectCompanionEffort(value) {
    try {
        await appsStore.saveCompanionConfig({ effort: value });
    } catch (e) {
        // The store already surfaced the failure.
    }
}

async function toggleSkill(skillName) {
    const current = attachedSkillNames.value;
    const next = current.includes(skillName)
        ? current.filter(name => name !== skillName)
        : [...current, skillName];
    try {
        await appsStore.saveCompanionConfig({ skills: next });
    } catch (e) {
        // The store already surfaced the failure.
    }
}

// -- Lifecycle ---------------------------------------------------------------
// Opening the settings tab (or having the datastore list arrive while it is
// open) must re-run the default-all seeding: the creation flow can bind the
// discussion after the panel was first loaded.
watch(activeTab, async (tab) => {
    if (tab !== 'settings') return;
    await loadDesignPanel();
});



watch(
    () => props.open,
    async (open) => {
        if (!open) return;
        await ensureDiscussion();
        if (props.initialTab) activeTab.value = props.initialTab;
        versionPath.value = props.initialFile || versionPath.value || _defaultVersionPath();
        await loadVersions();
        await loadDesignPanel();
        await scrollChatToBottom();
    }
);

// Falling edge of generation = the assistant finished writing. Watch the WS
// generation status itself (not the derived `isSending || generating` combo):
// the derived flag flaps true->false at the START of a turn (isSending is
// cleared before the backend's `generation_status: true` arrives), which would
// fire this once for nothing and reload the preview/files needlessly.
watch(generationInProgress, async (generating, wasGenerating) => {
    if (!wasGenerating || generating) return;
    // End of turn: refresh the APP FILES only (never the transcript) so the
    // editor and preview show what the assistant just wrote.
    await syncAfterGeneration();
    await scrollChatToBottom();
});

// Same falling edge, announced by the discussions store for app projects where
// it deliberately skips the whole-discussion reload. Single-flight in
// `syncAfterGeneration` keeps the two signals from double-refreshing.
function handleAppGenerationFinished(payload) {
    if (payload?.discussion_id && payload.discussion_id !== activeAppId.value) return;
    syncAfterGeneration();
}
onBus('app:generation-finished', handleAppGenerationFinished);



watch(activeAppId, async (id) => {
    partsCache.clear();
    changedPaths.value = [];
    versions.value = [];
    selectedVersion.value = null;
    versionPath.value = id ? _defaultVersionPath() : '';
    if (props.open && id) {
        await ensureDiscussion();
        await loadVersions();
        await loadDesignPanel();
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
    await loadDesignPanel();
});

onUnmounted(() => {
    partsCache.clear();
    pendingStreamTimers.forEach((timer) => clearTimeout(timer));
    pendingStreamTimers.clear();
    if (copiedTimer) clearTimeout(copiedTimer);
    offBus('app:generation-finished', handleAppGenerationFinished);
});

function openVersionsFor(path) {
    activeTab.value = 'versions';
    versionPath.value = path;
    loadVersions(path);
}
</script>

<template>
    <!-- -- LAUNCHER: animated mascot -- -->
    <button
        v-if="!props.open && hasActiveApp"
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

    <!-- -- OVERLAY (docked in-flow beside the preview, or floating) -- -->
    <div
        v-else-if="hasActiveApp"
        class="companion-panel flex flex-col border border-border-main bg-bg-card overflow-hidden"
        :class="props.docked
            ? 'companion-panel--docked w-full h-full rounded-none border-0 border-l'
            : 'companion-panel--floating fixed bottom-3 right-3 z-40 w-[min(94vw,470px)] h-[min(80vh,660px)] rounded-2xl shadow-2xl overflow-visible'"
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
                        @click="activeTab = 'settings'"
                        class="px-2 py-1 rounded-lg text-[10px] font-bold uppercase tracking-wider flex items-center gap-1 transition-all"
                        :class="activeTab === 'settings'
                            ? 'bg-emerald-600 text-white shadow-sm shadow-emerald-600/40'
                            : 'text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800'"
                    >
                        <IconSettings class="w-3.5 h-3.5" />
                        Settings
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
                    title="Clear the conversation (keeps your app files)"
                >
                    <IconTrash class="w-4 h-4" />
                </button>
                <button
                    @click="emit('update:docked', !props.docked)"
                    class="p-1 rounded-lg text-gray-400 hover:text-blue-600 dark:hover:text-blue-300 hover:bg-gray-100 dark:hover:bg-gray-800"
                    :title="props.docked ? 'Float the companion panel' : 'Dock beside the preview'"
                    :aria-pressed="props.docked"
                >
                    <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                         stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                        <rect v-if="props.docked" x="3" y="4" width="18" height="16" rx="2" />
                        <path v-if="props.docked" d="M15 4v16" />
                        <template v-else>
                            <rect x="7" y="3" width="14" height="14" rx="2" />
                            <path d="M3 11V8" />
                            <rect x="3" y="11" width="4" height="4" rx="1" />
                        </template>
                    </svg>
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

        <!-- Composer -->
        <div v-if="activeTab === 'chat'" class="grow flex flex-col min-h-0">
            <div ref="chatScroll" @scroll.passive="updateChatFollowState" class="grow overflow-y-auto p-3 space-y-2 custom-scrollbar">
                <!-- Loading the app's discussion: spinner instead of a flash of empty state. -->
    <div v-if="isLoadingDiscussion" class="flex flex-col items-center justify-center gap-2 py-10 text-gray-400">
        <IconAnimateSpin class="w-5 h-5 animate-spin text-blue-500" />
        <span class="text-[11px] italic">Loading the conversation...</span>
    </div>

    <div v-else-if="messages.length === 0" class="text-center py-8 space-y-2">
                    <svg class="w-10 h-10 mx-auto opacity-30" viewBox="0 0 64 64" aria-hidden="true">
                        <rect x="12" y="16" width="40" height="34" rx="13" fill="currentColor" />
                        <rect x="18" y="24" width="28" height="17" rx="8.5" fill="#0b1220" opacity="0.85" />
                        <rect x="24.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                        <rect x="35.5" y="29" width="4" height="7" rx="2" fill="#7dd3fc" />
                    </svg>
                    <p class="text-[11px] text-gray-400 italic leading-relaxed px-6">
                        Hi! I'm your companion. Ask me to build or change this app - every edit
                        I make lands in the <strong>Versions</strong> tab.
                    </p>
                </div>

                <div
                    v-for="msg in messages"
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
                        <!-- User turn: verbatim text, never parsed. While edited
                             the bubble becomes a textarea with Save / Cancel. -->
                        <template v-if="msg.sender_type === 'user'">
                            <div v-if="editingMessageId === msg.id" class="space-y-1">
                                <textarea
                                    v-model="editingDraft"
                                    :data-edit-input="msg.id"
                                    rows="3"
                                    class="w-full rounded-lg bg-white/95 text-gray-800 text-[11px] leading-relaxed p-1.5 resize-none focus:outline-none focus:ring-2 focus:ring-blue-400"
                                    @keydown.enter.exact.prevent="saveEdit(msg)"
                                    @keydown.esc.prevent="cancelEditing"
                                ></textarea>
                                <div class="flex items-center gap-1 justify-end">
                                    <button
                                        @click="cancelEditing"
                                        class="px-1.5 py-0.5 rounded text-[8px] font-black uppercase tracking-wider text-gray-500 hover:text-gray-800 dark:hover:text-gray-200"
                                    >Cancel</button>
                                    <button
                                        @click="saveAndRegenerate(msg)"
                                        :disabled="!editingDraft.trim() || isSending || isGenerating"
                                        class="px-1.5 py-0.5 rounded bg-white/80 text-blue-700 text-[8px] font-black uppercase tracking-wider disabled:opacity-40"
                                        title="Save this prompt and regenerate the answer from it"
                                    >Save &amp; Regenerate</button>
                                    <button
                                        @click="saveEdit(msg)"
                                        :disabled="!editingDraft.trim() || isSending"
                                        class="px-1.5 py-0.5 rounded bg-white text-blue-700 text-[8px] font-black uppercase tracking-wider disabled:opacity-40"
                                    >Save</button>
                                </div>
                            </div>
                            <template v-else>
                                <div
                                    v-if="messageImages(msg).length"
                                    class="mb-1.5 flex flex-wrap gap-1.5"
                                >
                                    <button
                                        v-for="(src, index) in messageImages(msg)"
                                        :key="`${msg.id}-img-${index}`"
                                        type="button"
                                        @click="openMessageImage(msg, index)"
                                        class="rounded-lg overflow-hidden border border-white/40 cursor-zoom-in"
                                        :title="`Image ${index + 1} of ${messageImages(msg).length}`"
                                    >
                                        <img :src="src" alt="" class="w-16 h-16 object-cover" />
                                    </button>
                                </div>
                                <p class="whitespace-pre-wrap">{{ msg.content }}</p>
                            </template>
                        </template>

                        <!-- Assistant turn: reasoning + protocol tags collapsed, rounds as dividers -->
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

                            <!-- Generation failure captured client-side (survives finalize). -->
                            <details
                                v-if="msg.metadata?.generation_error?.message"
                                class="tag-card tag-error"
                                open
                            >
                                <summary>
                                    <span class="tag-dot" aria-hidden="true"></span>
                                    <span class="tag-label">Generation error</span>
                                    <span class="tag-status status-error">error</span>
                                </summary>
                                <pre class="tag-body">{{ msg.metadata.generation_error.details || msg.metadata.generation_error.message }}</pre>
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

                            <!-- Callback-mode telemetry (FULL/MIXED EventMode): these
                                 events never enter the content, so the tag parser
                                 cannot see them. Hidden when the stream already
                                 carried the same step as an inline tag block. -->
                            <template v-for="event in structuredEventsFor(msg)" :key="event.key">
                                <details v-if="event.body" class="tag-card" :class="`tag-${event.tone}`">
                                    <summary>
                                        <span class="tag-dot" aria-hidden="true"></span>
                                        <span class="tag-label">{{ event.label }}</span>
                                        <span v-if="event.meta" class="tag-meta">{{ event.meta }}</span>
                                        <span
                                            v-if="event.status"
                                            class="tag-status"
                                            :class="`status-${event.status}`"
                                        >{{ event.status }}</span>
                                        <span v-if="event.lines" class="tag-count">{{ event.lines }} line{{ event.lines === 1 ? '' : 's' }}</span>
                                        <IconChevronRight class="w-2.5 h-2.5 tag-arrow ml-auto shrink-0" />
                                    </summary>
                                    <pre class="tag-body">{{ event.body }}</pre>
                                </details>
                                <div v-else class="tag-card tag-chip" :class="`tag-${event.tone}`">
                                    <span class="tag-dot" aria-hidden="true"></span>
                                    <span class="tag-label">{{ event.label }}</span>
                                    <span v-if="event.meta" class="tag-meta">{{ event.meta }}</span>
                                </div>
                            </template>

                            <!-- Forms requested by the turn (read-only here). -->
                            <div
                                v-for="form in formsFor(msg)"
                                :key="form.key"
                                class="tag-card tag-chip tag-form"
                                :title="form.fields.length ? form.fields.join(', ') : form.label"
                            >
                                <span class="tag-dot" aria-hidden="true"></span>
                                <span class="tag-label">{{ form.label }}</span>
                                <span v-if="form.fields.length" class="tag-count">
                                    {{ form.fields.length }} field{{ form.fields.length === 1 ? '' : 's' }}
                                </span>
                            </div>

                            <!-- Sources & references returned with the answer. -->
                            <div v-if="sourcesFor(msg).length" class="mt-1 flex flex-col gap-0.5">
                                <span class="text-[8px] font-black uppercase tracking-wider text-gray-400">
                                    Sources ({{ sourcesFor(msg).length }})
                                </span>
                                <a
                                    v-for="(source, sIndex) in sourcesFor(msg)"
                                    :key="`${msg.id}-src-${sIndex}`"
                                    :href="sourceHref(source) || undefined"
                                    :target="sourceHref(source) ? '_blank' : undefined"
                                    rel="noopener noreferrer"
                                    class="text-[9.5px] truncate text-blue-600 dark:text-blue-400 hover:underline"
                                    :title="source.title || source.url || source.source || ''"
                                >{{ source.title || source.name || source.url || source.source || 'Source' }}</a>
                            </div>
                        </template>
                    </div>

                    <!-- Per-turn actions. Kept outside the bubble so they never
                         land in the copied text and stay reachable on both roles. -->
                    <div class="mt-0.5 flex items-center gap-0.5 flex-wrap">
                        <button
                            @click="copyMessage(msg)"
                            class="px-1 py-0.5 rounded text-[8px] font-black uppercase tracking-wider text-gray-400 hover:text-blue-600 dark:hover:text-blue-300 transition-colors inline-flex items-center gap-1"
                            :title="copiedMessageId === msg.id ? 'Copied' : 'Copy this message'"
                        >
                            <IconCopy class="w-2.5 h-2.5" />
                            <span>{{ copiedMessageId === msg.id ? 'Copied' : 'Copy' }}</span>
                        </button>

                        <!-- Edit the prompt in place: the composer stays free
                             and the bubble turns into a textarea. -->
                        <button
                            v-if="msg.sender_type === 'user' && editingMessageId !== msg.id"
                            @click="startEditing(msg)"
                            :disabled="isGenerating"
                            class="px-1 py-0.5 rounded text-[8px] font-black uppercase tracking-wider text-gray-400 hover:text-amber-600 dark:hover:text-amber-400 transition-colors disabled:opacity-30 inline-flex items-center gap-1"
                            title="Edit this message"
                        >
                            <IconPencil class="w-2.5 h-2.5" />
                            <span>Edit</span>
                        </button>

                        <!-- Send this user prompt again as a new turn. -->
                        <button
                            v-if="msg.sender_type === 'user'"
                            @click="resendMessage(msg)"
                            :disabled="isGenerating || isResending"
                            class="px-1 py-0.5 rounded text-[8px] font-black uppercase tracking-wider text-gray-400 hover:text-emerald-600 dark:hover:text-emerald-400 transition-colors disabled:opacity-30 inline-flex items-center gap-1"
                            title="Send this message again"
                        >
                            <IconArrowPath class="w-2.5 h-2.5" />
                            <span>Resend</span>
                        </button>

                        <!-- Redo an assistant turn: the old answer is removed
                             and the prompt right before it is sent again. -->
                        <button
                            v-if="msg.sender_type !== 'user'"
                            @click="regenerateFrom(msg)"
                            :disabled="isGenerating || Boolean(regeneratingMessageId)"
                            class="px-1 py-0.5 rounded text-[8px] font-black uppercase tracking-wider text-gray-400 hover:text-indigo-600 dark:hover:text-indigo-400 transition-colors disabled:opacity-30 inline-flex items-center gap-1"
                            title="Answer this prompt again"
                        >
                            <IconAnimateSpin v-if="regeneratingMessageId === msg.id" class="w-2.5 h-2.5 animate-spin" />
                            <IconArrowPath v-else class="w-2.5 h-2.5" />
                            <span>Regenerate</span>
                        </button>

                        <button
                            @click="deleteMessage(msg)"
                            :disabled="isDeletingMessage || isGenerating"
                            class="px-1 py-0.5 rounded text-[8px] font-black uppercase tracking-wider text-gray-400 hover:text-red-600 dark:hover:text-red-400 transition-colors disabled:opacity-30 inline-flex items-center gap-1"
                            title="Delete this message and everything after it"
                        >
                            <IconTrash class="w-2.5 h-2.5" />
                            <span>Delete</span>
                        </button>
                    </div>
                </div>

                <div v-if="isGenerating && hasStreamingMessage" class="flex items-center gap-1.5 text-[10px] text-gray-500 font-bold uppercase tracking-wider">
                    <span class="flex gap-0.5">
                        <span class="thinking-pip"></span>
                        <span class="thinking-pip" style="animation-delay:120ms"></span>
                        <span class="thinking-pip" style="animation-delay:240ms"></span>
                    </span>
                    Working...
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

            <!-- Context usage bar: same segments/total as the main composer. -->
            <div
                v-if="showContextBar"
                class="shrink-0 px-2.5 py-1.5 border-t border-border-main bg-bg-card/40"
            >
                <div class="flex items-center gap-2">
                    <span class="text-[9px] font-black uppercase tracking-widest text-gray-400 shrink-0">
                        Context
                    </span>
                    <div
                        class="grow h-2 rounded-full overflow-hidden flex border transition-all shadow-inner"
                        :class="contextTotalPercentage >= 100
                            ? 'bg-red-600/20 border-red-500'
                            : (contextTotalPercentage >= 90
                                ? 'bg-gray-200 dark:bg-gray-800 border-red-400'
                                : (contextTotalPercentage >= 75
                                    ? 'bg-gray-200 dark:bg-gray-800 border-yellow-500'
                                    : 'bg-gray-200 dark:bg-gray-800 border-border-main'))"
                        :title="`${contextCurrentTokens.toLocaleString()} / ${contextMaxTokens.toLocaleString()} tokens (${Math.round(contextTotalPercentage)}%)`"
                    >
                        <div
                            v-for="part in contextParts"
                            :key="part.label"
                            :class="[part.colorClass, 'h-full transition-all duration-300 border-r border-black/10 last:border-0 shrink-0']"
                            :style="{ width: `${Math.max(part.value > 0 ? 2 : 0, Math.min(100, contextPercentage(part.value)))}%` }"
                            :title="`${part.label}: ${Number(part.value).toLocaleString()} tokens`"
                        ></div>
                    </div>
                    <span
                        class="font-mono text-[9.5px] whitespace-nowrap shrink-0"
                        :class="contextTotalPercentage >= 90
                            ? 'text-red-500'
                            : (contextTotalPercentage >= 75 ? 'text-amber-500' : 'text-gray-500')"
                    >
                        <span class="font-bold">{{ Math.round(contextTotalPercentage) }}%</span>
                        <span class="opacity-40 mx-1">·</span>
                        <span>{{ contextCurrentTokens.toLocaleString() }}/{{ contextMaxTokens.toLocaleString() }}</span>
                    </span>
                </div>
            </div>

            <div class="shrink-0 p-2 border-t border-border-main">
                <!-- Images staged for the next turn (sent as vision attachments). -->
                <div v-if="stagedImages.length" class="mb-1.5 flex flex-wrap gap-1.5">
                    <div
                        v-for="(img, index) in stagedImages"
                        :key="`staged-${index}`"
                        class="relative group rounded-lg overflow-hidden border border-border-main"
                    >
                        <img :src="img.previewUrl" alt="" class="w-14 h-14 object-cover" />
                        <button
                            type="button"
                            @click="removeStagedImage(index)"
                            class="absolute top-0.5 right-0.5 p-0.5 rounded bg-black/55 text-white opacity-0 group-hover:opacity-100 transition-opacity"
                            :title="`Remove ${img.file?.name || 'image'}`"
                        >
                            <IconXMark class="w-3 h-3" />
                        </button>
                    </div>
                </div>

                <div class="flex items-end gap-1.5">
                    <textarea
                        v-model="prompt"
                        rows="2"
                        class="input-field !text-[11px] grow resize-none"
                        placeholder="Describe the change you want- (Enter to send, Shift+Enter for a new line, Ctrl+V to paste an image)"
                        @keydown.enter.exact.prevent="sendPrompt()"
                        @paste="handleComposerPaste"
                    ></textarea>

                    <!-- Attach: uploads, internet import, RAG, skills, notes, tools.
                         Opens upward from this bottom-anchored composer. -->
                    <CompanionAttachMenu
                        :discussion-id="currentDiscussionId"
                        :disabled="isGenerating"
                        @attached="handleAttached"
                        @attach-images="handleAttachImages"
                        class="shrink-0"
                    />

                    <button
                        v-if="isGenerating"
                        @click="stopGeneration"
                        :disabled="isStopping"
                        class="stop-btn-pulse btn h-9 px-2.5 text-[10px] font-black uppercase tracking-wider shrink-0 flex items-center gap-1 bg-red-600 hover:bg-red-700 text-white border-red-600 disabled:opacity-70"
                        title="Stop the current generation"
                    >
                        <IconAnimateSpin v-if="isStopping" class="w-3 h-3 animate-spin" />
                        {{ isStopping ? 'Stopping' : 'Stop' }}
                    </button>
                    <button
                        v-else
                        @click="sendPrompt()"
                        :disabled="!canSend"
                        class="btn btn-primary h-9 px-3 text-[10px] font-black uppercase tracking-wider shrink-0"
                    >Send</button>
                </div>
            </div>
        </div>

        <!-- Versions tab -->
        <div v-else-if="activeTab === 'versions'" class="grow flex flex-col min-h-0">
            <div class="shrink-0 p-2 border-b border-border-main">
                <select v-model="versionPath" class="input-field !text-[11px] w-full font-mono">
                    <option value="">Select a file...</option>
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
                                v{{ selectedVersion }} -> current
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

        <!-- Settings tab: mirrors the chat composer's Generation Controls popover -->
        <div v-else class="grow overflow-y-auto custom-scrollbar p-3 space-y-4">
            <div v-if="isLoadingDesign && !companionConfig" class="flex items-center justify-center py-10">
                <IconAnimateSpin class="w-4 h-4 animate-spin text-blue-500" />
            </div>
            <template v-else-if="companionConfig">
                <!-- Header -->
                <div class="flex items-center justify-between pb-2.5 border-b border-border-main">
                    <div class="flex items-center gap-2">
                        <IconAdjustmentsHorizontal class="w-4 h-4 text-purple-500" />
                        <span class="text-xs font-black uppercase tracking-wider">Generation Controls</span>
                    </div>
                    <button
                        type="button"
                        @click="resetCompanionDefaults"
                        :disabled="!canEdit"
                        class="text-[10px] font-bold text-gray-400 hover:text-red-500 hover:underline transition-colors disabled:opacity-40"
                        title="Reset the reasoning effort to the model default"
                    >Reset Defaults</button>
                </div>

                <!-- 1. Reasoning Effort -->
                <div class="space-y-2">
                    <div class="flex items-center justify-between">
                        <div class="flex items-center gap-1.5">
                            <IconThinking class="w-4 h-4 text-indigo-500" />
                            <span class="text-xs font-bold">Reasoning Effort</span>
                        </div>
                        <button
                            type="button"
                            @click="toggleEffortMaster"
                            :disabled="!canEdit"
                            :title="isEffortActive ? 'Deactivate companion reasoning' : 'Activate companion reasoning (starts at low)'"
                            :class="[isEffortActive ? 'bg-indigo-600' : 'bg-gray-300 dark:bg-gray-700', 'relative inline-flex h-5 w-9 shrink-0 rounded-full transition-colors duration-200 disabled:opacity-40']"
                        >
                            <span :class="[isEffortActive ? 'translate-x-4' : 'translate-x-0.5', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition duration-200 my-0.5']"></span>
                        </button>
                    </div>

                    <div v-if="isEffortActive" class="grid grid-cols-4 gap-1 p-1 rounded-xl bg-gray-100 dark:bg-gray-800/60 text-xs">
                        <button
                            v-for="level in EFFORT_LEVELS"
                            :key="level.value"
                            type="button"
                            @click="selectCompanionEffort(level.value)"
                            :disabled="!canEdit"
                            class="py-1 px-1.5 rounded-lg font-bold text-[10px] uppercase transition-all capitalize text-center disabled:opacity-40"
                            :class="companionEffort === level.value
                                ? 'bg-white dark:bg-gray-900 text-indigo-600 dark:text-indigo-400 shadow-sm'
                                : 'text-gray-500 hover:text-gray-800 dark:hover:text-gray-200'"
                            :title="level.hint"
                        >{{ level.label }}</button>
                    </div>
                    <p class="text-[10px] text-gray-400">
                        {{ isEffortActive
                            ? `Companion will reason with ${String(companionEffort || '').toUpperCase()} effort.`
                            : 'Deactivated. The model responds directly, with no reasoning pass.' }}
                    </p>
                </div>

                <!-- 2. Capabilities -->
                <div class="space-y-2 pt-3 border-t border-border-main">
                    <button
                        type="button"
                        @click="isCapabilitiesOpen = !isCapabilitiesOpen"
                        class="w-full flex items-center justify-between px-2 py-1.5 -mx-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
                    >
                        <div class="flex items-center gap-2">
                            <IconSparkles class="w-4 h-4 text-purple-500" />
                            <span class="text-xs font-bold">Capabilities</span>
                            <span
                                class="px-1.5 py-0.5 rounded-full text-[9px] font-mono font-bold"
                                :class="enabledCapabilityCount > 0
                                    ? 'bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300'
                                    : 'bg-gray-100 dark:bg-gray-800 text-gray-500'"
                            >{{ enabledCapabilityCount }}/{{ CAPABILITY_ITEMS.length }} on</span>
                        </div>
                        <IconChevronRight
                            class="w-3.5 h-3.5 text-gray-400 transition-transform duration-200"
                            :class="{ 'rotate-90': isCapabilitiesOpen }"
                        />
                    </button>

                    <div v-if="isCapabilitiesOpen" class="space-y-1.5">
                        <div
                            v-for="item in CAPABILITY_ITEMS"
                            :key="item.key"
                            class="flex items-center justify-between gap-2 p-2 rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900/40 hover:border-purple-400 transition-colors"
                            :title="item.hint"
                        >
                            <div class="flex items-center gap-2 min-w-0">
                                <span class="text-sm shrink-0">{{ item.emoji }}</span>
                                <span class="text-[11px] font-semibold truncate">{{ item.label }}</span>
                            </div>
                            <button
                                type="button"
                                @click="toggleCapability(item.key)"
                                :disabled="!canEdit"
                                :title="capabilities[item.key] ? `Disable ${item.label}` : `Enable ${item.label}`"
                                :class="[capabilities[item.key] ? 'bg-purple-600' : 'bg-gray-300 dark:bg-gray-700', 'relative inline-flex h-[18px] w-8 shrink-0 rounded-full transition-colors duration-200 disabled:opacity-40']"
                            >
                                <span :class="[capabilities[item.key] ? 'translate-x-3.5' : 'translate-x-0.5', 'pointer-events-none inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition duration-200 my-0.5']"></span>
                            </button>
                        </div>
                    </div>
                </div>

                <!-- 3. Skills -->
                <div class="space-y-2 pt-3 border-t border-border-main">
                    <div class="flex items-center justify-between">
                        <div class="flex items-center gap-2">
                            <IconSparkles class="w-4 h-4 text-teal-500" />
                            <span class="text-xs font-bold">Skills</span>
                            <span
                                v-if="attachedSkills.length"
                                class="px-1.5 py-0.5 rounded-full text-[9px] font-mono font-bold bg-teal-100 text-teal-700 dark:bg-teal-900/40 dark:text-teal-300"
                            >{{ attachedSkills.length }}</span>
                        </div>
                        <button
                            @click="isSkillPickerOpen = !isSkillPickerOpen"
                            :disabled="!canEdit"
                            class="text-[10px] font-black uppercase tracking-wider text-teal-600 dark:text-teal-400 hover:underline disabled:opacity-40"
                        >{{ isSkillPickerOpen ? 'Done' : 'Attach' }}</button>
                    </div>

                    <div v-if="attachedSkills.length" class="flex flex-wrap gap-1">
                        <span v-for="skill in attachedSkills" :key="skill.name" class="skill-chip">
                            {{ skill.name }}
                            <button
                                v-if="canEdit"
                                @click="toggleSkill(skill.name)"
                                class="skill-chip__remove"
                                :aria-label="`Detach ${skill.name}`"
                            >x</button>
                        </span>
                    </div>
                    <p v-else-if="!isSkillPickerOpen" class="text-[10px] text-gray-400">
                        No skill attached. Attach one to give the companion a specific technique.
                    </p>

                    <div v-if="isSkillPickerOpen" class="space-y-1.5 max-h-44 overflow-y-auto custom-scrollbar">
                        <p v-if="availableSkills.length === 0" class="p-2 text-[10px] text-gray-400 italic">
                            Your skills library is empty.
                        </p>
                        <div
                            v-for="skill in availableSkills"
                            :key="skill.id || skill.name"
                            class="flex items-center justify-between gap-2 p-2 rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900/40 hover:border-teal-400 transition-colors"
                        >
                            <div class="flex items-center gap-2 min-w-0">
                                <span class="text-sm shrink-0">✨</span>
                                <span class="text-[11px] font-semibold truncate">{{ skill.name }}</span>
                            </div>
                            <button
                                type="button"
                                @click="toggleSkill(skill.name)"
                                :disabled="!canEdit"
                                :title="attachedSkillNames.includes(skill.name) ? `Detach ${skill.name}` : `Attach ${skill.name}`"
                                :class="[attachedSkillNames.includes(skill.name) ? 'bg-teal-500' : 'bg-gray-300 dark:bg-gray-700', 'relative inline-flex h-[18px] w-8 shrink-0 rounded-full transition-colors duration-200 disabled:opacity-40']"
                            >
                                <span :class="[attachedSkillNames.includes(skill.name) ? 'translate-x-3.5' : 'translate-x-0.5', 'pointer-events-none inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition duration-200 my-0.5']"></span>
                            </button>
                        </div>
                    </div>
                </div>

                <!-- 4. RAG datastores: full list, all checked by default -->
                <div class="space-y-2 pt-3 border-t border-border-main">
                    <div class="flex items-center justify-between">
                        <div class="flex items-center gap-2">
                            <IconDatabase class="w-4 h-4 text-green-500" />
                            <span class="text-xs font-bold">RAG Datastores</span>
                            <span class="px-1.5 py-0.5 rounded-full text-[9px] font-mono font-bold bg-gray-100 dark:bg-gray-800 text-gray-500">
                                {{ ragStoreSelection.length }}/{{ availableRagStores.length }}
                            </span>
                        </div>
                        <div v-if="canEdit && availableRagStores.length" class="flex items-center gap-2">
                            <button
                                @click="selectAllRagStores"
                                class="text-[10px] font-black uppercase tracking-wider text-gray-500 hover:text-blue-600 dark:hover:text-blue-400 hover:underline"
                                title="Select every datastore"
                            >All</button>
                            <button
                                @click="clearAllRagStores"
                                class="text-[10px] font-black uppercase tracking-wider text-gray-500 hover:text-red-600 dark:hover:text-red-400 hover:underline"
                                title="Clear every datastore"
                            >None</button>
                        </div>
                    </div>

                    <p v-if="availableRagStores.length === 0" class="text-[10px] text-gray-400">
                        No datastores yet. Create one in the Data Studio to ground the companion in your knowledge.
                    </p>

                    <div v-else class="space-y-1.5 max-h-48 overflow-y-auto custom-scrollbar">
                        <div
                            v-for="store in availableRagStores"
                            :key="store.id"
                            class="flex items-center justify-between gap-2 p-2 rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900/40 hover:border-green-400 transition-colors"
                        >
                            <div class="flex items-center gap-2 min-w-0">
                                <span class="text-sm shrink-0">📚</span>
                                <span class="text-[11px] font-semibold truncate">{{ store.name }}</span>
                            </div>
                            <button
                                type="button"
                                @click="toggleRagStore(store.id)"
                                :disabled="!canEdit"
                                :title="isRagSelected(store.id) ? `Detach ${store.name}` : `Attach ${store.name}`"
                                :class="[isRagSelected(store.id) ? 'bg-green-500' : 'bg-gray-300 dark:bg-gray-700', 'relative inline-flex h-[18px] w-8 shrink-0 rounded-full transition-colors duration-200 disabled:opacity-40']"
                            >
                                <span :class="[isRagSelected(store.id) ? 'translate-x-3.5' : 'translate-x-0.5', 'pointer-events-none inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition duration-200 my-0.5']"></span>
                            </button>
                        </div>
                    </div>
                </div>

                <!-- 5. Extra tools (MCP toolsets) -->
                <div class="space-y-2 pt-3 border-t border-border-main">
                    <div class="flex items-center justify-between">
                        <div class="flex items-center gap-2">
                            <IconMcp class="w-4 h-4 text-purple-500" />
                            <span class="text-xs font-bold">Extra Tools</span>
                            <span
                                v-if="attachedMcpTools.length"
                                class="px-1.5 py-0.5 rounded-full text-[9px] font-mono font-bold bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300"
                            >{{ attachedMcpTools.length }}</span>
                        </div>
                        <button
                            @click="isToolPickerOpen = !isToolPickerOpen"
                            :disabled="!canEdit"
                            class="text-[10px] font-black uppercase tracking-wider text-purple-600 dark:text-purple-400 hover:underline disabled:opacity-40"
                        >{{ isToolPickerOpen ? 'Done' : 'Attach' }}</button>
                    </div>

                    <div v-if="attachedMcpTools.length" class="flex flex-wrap gap-1">
                        <span v-for="mcp in attachedMcpTools" :key="mcp.id || mcp.name" class="skill-chip">
                            <IconMcp class="w-2.5 h-2.5" />
                            {{ mcp.name }}
                            <button
                                v-if="canEdit"
                                @click="toggleMcpTool(mcp)"
                                class="skill-chip__remove"
                                :aria-label="`Detach ${mcp.name}`"
                            >x</button>
                        </span>
                    </div>
                    <p v-else-if="!isToolPickerOpen" class="text-[10px] text-gray-400">
                        No extra tool attached. Attach an MCP toolset to give the companion new abilities.
                    </p>

                    <div v-if="isToolPickerOpen" class="space-y-1.5 max-h-44 overflow-y-auto custom-scrollbar">
                        <p v-if="availableMcps.length === 0" class="p-2 text-[10px] text-gray-400 italic">
                            No MCP toolsets are configured.
                        </p>
                        <div
                            v-for="mcp in availableMcps"
                            :key="mcp.id || mcp.name"
                            class="flex items-center justify-between gap-2 p-2 rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900/40 hover:border-purple-400 transition-colors"
                        >
                            <div class="flex items-center gap-2 min-w-0">
                                <span class="text-sm shrink-0">🔌</span>
                                <span class="text-[11px] font-semibold truncate">{{ mcp.name }}</span>
                            </div>
                            <button
                                type="button"
                                @click="toggleMcpTool(mcp)"
                                :disabled="!canEdit"
                                :title="isMcpSelected(mcp) ? `Detach ${mcp.name}` : `Attach ${mcp.name}`"
                                :class="[isMcpSelected(mcp) ? 'bg-purple-600' : 'bg-gray-300 dark:bg-gray-700', 'relative inline-flex h-[18px] w-8 shrink-0 rounded-full transition-colors duration-200 disabled:opacity-40']"
                            >
                                <span :class="[isMcpSelected(mcp) ? 'translate-x-3.5' : 'translate-x-0.5', 'pointer-events-none inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition duration-200 my-0.5']"></span>
                            </button>
                        </div>
                    </div>
                </div>

                <p class="text-[10px] leading-snug text-gray-400 pt-3 border-t border-border-main">
                    These controls shape every message the companion writes. Reasoning effort drives how hard it
                    thinks, capabilities decide what it is allowed to use, and skills or extra tools extend what it can do.
                </p>
            </template>
        </div>
    </div>
</template>

<style scoped>
.custom-scrollbar::-webkit-scrollbar { width: 4px; height: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { background-color: rgb(203 213 225); border-radius: 9999px; }

/* -- Launcher -- */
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
/* STOP button: breathing red glow + soft pulse while a generation runs, so the
   active control reads as alive. Disabled once the stop is already in flight
   (the spinner takes over then). */
.stop-btn-pulse {
    animation: stop-btn-pulse 1.4s ease-in-out infinite;
}
.stop-btn-pulse:disabled {
    animation: none;
}
@keyframes stop-btn-pulse {
    0%, 100% {
        transform: scale(1);
        box-shadow: 0 0 0 0 rgb(220 38 38 / 0.55);
    }
    50% {
        transform: scale(1.04);
        box-shadow: 0 0 0 6px rgb(220 38 38 / 0);
    }
}
@media (prefers-reduced-motion: reduce) {
    .stop-btn-pulse {
        animation: none;
    }
}

@keyframes companion-in {
    from { opacity: 0; transform: translateY(10px) scale(0.97); }
    to { opacity: 1; transform: translateY(0) scale(1); }
}

/* -- Collapsed protocol tags (processing / tool / artifact / note / skill ...) -- */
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
.tag-warn       { --tag-accent: #f59e0b; }
.tag-error      { --tag-accent: #ef4444; }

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

.tag-chip {
    display: flex;
    align-items: center;
    gap: 5px;
    padding: 3px 7px;
    font-size: 9.5px;
    font-weight: 700;
    line-height: 1.3;
}

.tag-dot {
    width: 6px;
    height: 6px;
    border-radius: 9999px;
    flex-shrink: 0;
    background: var(--tag-accent);
}
.tag-label {
    font-weight: 800;
    letter-spacing: 0.02em;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 55%;
}
.tag-meta,
.tag-count {
    font-family: ui-monospace, 'SF Mono', Consolas, monospace;
    font-size: 9px;
    opacity: 0.62;
    white-space: nowrap;
}
.tag-preview {
    font-style: italic;
    opacity: 0.6;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
    max-width: 42%;
}
.tag-status {
    font-size: 8px;
    font-weight: 900;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    padding: 0 5px;
    border-radius: 9999px;
}
.tag-status.status-success,
.tag-status.status-finished { background: #10b981; color: #fff; }
.tag-status.status-failure,
.tag-status.status-failed,
.tag-status.status-error { background: #ef4444; color: #fff; }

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

/* -- Markdown body (assistant prose) -- */
.md-body {
    font-size: 11px;
    line-height: 1.55;
    overflow-wrap: anywhere;
}
.md-body > :first-child { margin-top: 0; }
.md-body > :last-child { margin-bottom: 0; }

.md-body :deep(p) { margin: 0 0 6px; }
.md-body :deep(strong) { font-weight: 800; }
.md-body :deep(em) { font-style: italic; }

.md-body :deep(h1),
.md-body :deep(h2),
.md-body :deep(h3),
.md-body :deep(h4) {
    font-weight: 800;
    line-height: 1.3;
    margin: 10px 0 4px;
    letter-spacing: -0.01em;
}
.md-body :deep(h1) { font-size: 14px; }
.md-body :deep(h2) { font-size: 13px; }
.md-body :deep(h3) { font-size: 12px; }
.md-body :deep(h4) {
    font-size: 10px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    opacity: 0.75;
}

.md-body :deep(ul),
.md-body :deep(ol) { margin: 0 0 6px; padding-left: 16px; }
.md-body :deep(ul) { list-style: disc; }
.md-body :deep(ol) { list-style: decimal; }
.md-body :deep(li) { margin: 1px 0; }
.md-body :deep(li > p) { margin: 0; }

.md-body :deep(a) { color: #2563eb; text-decoration: underline; }
.dark .md-body :deep(a) { color: #93c5fd; }

.md-body :deep(code) {
    font-family: ui-monospace, 'SF Mono', Consolas, monospace;
    font-size: 9.5px;
    padding: 1px 4px;
    border-radius: 5px;
    background: rgb(148 163 184 / 0.22);
}
.dark .md-body :deep(code) { background: rgb(51 65 85 / 0.7); }

.md-body :deep(pre) {
    margin: 0;
    font-family: ui-monospace, 'SF Mono', Consolas, monospace;
    font-size: 9.5px;
    line-height: 1.45;
    white-space: pre;
}
/* Fenced blocks arrive wrapped by markdownParser as .code-block-skeleton */
.md-body :deep(.code-block-skeleton) {
    margin: 6px 0;
    padding: 6px 8px;
    border-radius: 8px;
    border: 1px solid rgb(148 163 184 / 0.3);
    background: rgb(148 163 184 / 0.14);
    overflow-x: auto;
}
.dark .md-body :deep(.code-block-skeleton) {
    border-color: rgb(71 85 105 / 0.6);
    background: rgb(15 23 42 / 0.6);
}
.md-body :deep(.code-block-skeleton pre) { background: transparent; }

.md-body :deep(blockquote) {
    margin: 6px 0;
    padding: 2px 0 2px 8px;
    border-left: 3px solid rgb(148 163 184 / 0.6);
    opacity: 0.85;
}

.md-body :deep(hr) {
    margin: 8px 0;
    border: 0;
    border-top: 1px solid rgb(148 163 184 / 0.4);
}

.md-body :deep(table) {
    display: block;
    width: 100%;
    margin: 6px 0;
    border-collapse: collapse;
    font-size: 10px;
    overflow-x: auto;
}
.md-body :deep(th),
.md-body :deep(td) {
    border: 1px solid rgb(148 163 184 / 0.4);
    padding: 3px 5px;
    text-align: left;
    vertical-align: top;
}
.md-body :deep(th) {
    background: rgb(148 163 184 / 0.16);
    font-weight: 800;
    white-space: nowrap;
}

.md-body :deep(img) { max-width: 100%; height: auto; border-radius: 8px; }

.md-body :deep(kbd) {
    font-family: ui-monospace, 'SF Mono', Consolas, monospace;
    font-size: 9px;
    padding: 1px 4px;
    border-radius: 4px;
    border: 1px solid rgb(148 163 184 / 0.5);
    background: rgb(148 163 184 / 0.16);
}

/* -- Settings tab -- */
.skill-chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 6px 2px 8px;
    border-radius: 9999px;
    border: 1px solid rgb(16 185 129 / 0.45);
    background: rgb(16 185 129 / 0.1);
    font-size: 9.5px;
    font-weight: 700;
}
.skill-chip__remove {
    border: 0;
    background: none;
    color: inherit;
    opacity: 0.6;
    font-size: 11px;
    line-height: 1;
    cursor: pointer;
    padding: 0 1px;
}
.skill-chip__remove:hover { opacity: 1; color: #dc2626; }

/* -- Round dividers (<round id="..."/> markers) -- */
.round-divider {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 6px 0;
}
.round-divider::before,
.round-divider::after {
    content: '';
    height: 1px;
    flex: 1 1 auto;
    background: currentColor;
    opacity: 0.18;
}
.round-pill {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 1px 8px;
    border-radius: 9999px;
    border: 1px solid currentColor;
    font-size: 8.5px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    opacity: 0.75;
    white-space: nowrap;
    max-width: 80%;
}
.round-note {
    font-weight: 600;
    text-transform: none;
    letter-spacing: 0;
    font-style: italic;
    opacity: 0.75;
    overflow: hidden;
    text-overflow: ellipsis;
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
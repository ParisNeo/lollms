
<template>
  <aside
    v-if="open"
    class="viz-companion flex flex-col h-full w-full min-h-0
           border-l border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 overflow-hidden"
  >
      <!-- Header -->
      <header class="flex items-center gap-2 px-4 py-3 border-b border-gray-200 dark:border-gray-800 shrink-0">
        <div class="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-500 to-fuchsia-600 flex items-center justify-center text-white text-sm shrink-0">🎬</div>
        <div class="min-w-0 flex-1">
          <h3 class="text-sm font-bold text-gray-900 dark:text-gray-100 truncate">Visualizer Companion</h3>
          <p class="text-[11px] text-gray-500 truncate">{{ projectTitle || 'Project assistant' }}</p>
        </div>
        <button
          class="p-1.5 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-500"
          title="Close companion"
          @click="emit('update:open', false)"
        ><IconXMark class="w-4 h-4" /></button>
      </header>

      <!-- Companion tabs (Apps Studio style) -->
      <nav class="flex items-center gap-1.5 px-3 py-2.5 border-b border-gray-200 dark:border-gray-800 shrink-0 overflow-x-auto">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          type="button"
          class="px-3 py-1.5 rounded-lg text-[11px] font-bold uppercase tracking-wide whitespace-nowrap transition-colors"
          :class="activeTab === tab.id
            ? 'bg-indigo-50 dark:bg-indigo-900/40 text-indigo-600 dark:text-indigo-300 ring-1 ring-indigo-200 dark:ring-indigo-800'
            : 'text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800'"
          @click="activeTab = tab.id"
        >{{ tab.label }}</button>
      </nav>

      <!-- Slotted project panels (Build / Preview / Material …) -->
      <div
        v-if="activeTab !== 'chat'"
        class="flex-1 overflow-y-auto custom-scrollbar p-3"
      >
        <slot :name="`tab-${activeTab}`" />
      </div>

      <!-- Messages (rendered with the SAME pipeline as the main discussion) -->
      <div
        v-show="activeTab === 'chat'"
        ref="scrollEl"
        class="flex-1 overflow-y-auto custom-scrollbar px-4 py-3 space-y-4"
      >
        <div v-if="!messages.length" class="text-center text-xs text-gray-400 py-10">
          Ask the companion to build or refine the visualizer, tweak the animation,
          or explain a file in the workspace.
        </div>

        <div
          v-for="msg in messages"
          :key="msg.id"
          class="group"
        >
          <!-- User message -->
          <div v-if="isUserMessage(msg)" class="flex justify-end">
            <div class="max-w-[85%] space-y-1.5">
              <div v-if="messageImages(msg).length" class="flex flex-wrap gap-1.5 justify-end">
                <img
                  v-for="(img, idx) in messageImages(msg)"
                  :key="idx"
                  :src="img.url"
                  :alt="img.alt || 'attached image'"
                  class="w-16 h-16 object-cover rounded-lg border border-gray-200 dark:border-gray-700 cursor-pointer"
                  @click="openMessageImage(msg, idx)"
                >
              </div>

              <div
                v-if="editingId === msg.id"
                class="rounded-2xl border border-gray-300 dark:border-gray-700 p-2 bg-gray-50 dark:bg-gray-950 space-y-2"
              >
                <textarea v-model="editDraft" rows="4" class="w-full bg-transparent text-sm resize-y focus:outline-none"></textarea>
                <div class="flex justify-end gap-2">
                  <button class="btn btn-secondary btn-xs" @click="cancelEditing">Cancel</button>
                  <button class="btn btn-primary btn-xs" :disabled="savingEdit" @click="saveEdit(msg)">Save</button>
                </div>
              </div>
              <template v-else>
                <div
                  v-if="!hasRenderableContent(msg)"
                  class="rounded-2xl px-3 py-2 text-sm whitespace-pre-wrap break-words bg-indigo-600 text-white"
                >{{ msg.content }}</div>
                <MessageContentRenderer
                  v-else
                  :content="stringContent(msg)"
                  :thoughts="thoughtsFor(msg)"
                  :sources="msg.sources || []"
                  :forms="msg.forms || []"
                  :events="msg.events || []"
                  :inline-widgets="msg.inline_widgets || []"
                  :is-streaming="!!msg.isStreaming"
                  :is-user="true"
                  :has-images="messageImages(msg).length > 0"
                  :message-id="msg.id"
                  :discussion-id="discussionId"
                  :metadata="msg.metadata || {}"
                  @regenerate="handleTagRegeneration(msg, $event)"
                  @citation-click="handleCitationClick(msg, $event)"
                />
                <div class="flex justify-end gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                  <button class="companion-action" title="Copy" @click="copyMessage(msg)"><IconCopy class="w-3 h-3" /></button>
                  <button class="companion-action" title="Edit" @click="startEditing(msg)"><IconPencil class="w-3 h-3" /></button>
                  <button class="companion-action" title="Delete" @click="deleteMessage(msg)"><IconTrash class="w-3 h-3" /></button>
                </div>
              </template>
            </div>
          </div>

          <!-- Assistant message -->
          <div v-else class="space-y-2">
            <!-- Generation-level failure banner (stream/transport error) -->
            <details v-if="generationErrorFor(msg)" class="companion-error-block" open>
              <summary class="companion-error-summary">
                <IconError class="w-4 h-4 shrink-0" />
                <span class="companion-error-title">
                  {{ generationErrorFor(msg).message || 'Generation failed' }}
                </span>
                <span class="companion-error-badge">ERROR</span>
              </summary>
              <pre class="companion-error-details">{{ generationErrorFor(msg).details || generationErrorFor(msg).message }}</pre>
            </details>

            <!-- Main renderer: identical parsing of <processing>, artefacts,
                 tools, thoughts, forms, images, widgets, citations … -->
            <MessageContentRenderer
              :content="stringContent(msg)"
              :thoughts="thoughtsFor(msg)"
              :sources="msg.sources || []"
              :forms="msg.forms || []"
              :events="msg.events || []"
              :inline-widgets="msg.inline_widgets || []"
              :is-streaming="!!msg.isStreaming"
              :is-user="false"
              :has-images="messageImages(msg).length > 0"
              :message-id="msg.id"
              :discussion-id="discussionId"
              :metadata="msg.metadata || {}"
              @regenerate="handleTagRegeneration(msg, $event)"
              @citation-click="handleCitationClick(msg, $event)"
            />

            <!-- Inline images attached to the message -->
            <div v-if="messageImages(msg).length" class="flex flex-wrap gap-1.5">
              <img
                v-for="(img, idx) in messageImages(msg)"
                :key="idx"
                :src="img.url"
                :alt="img.alt || 'generated image'"
                class="w-20 h-20 object-cover rounded-lg border border-gray-200 dark:border-gray-700 cursor-pointer"
                @click="openMessageImage(msg, idx)"
              >
            </div>

            <!-- Sources -->
            <div v-if="sourcesFor(msg).length" class="flex flex-wrap gap-1.5">
              <a
                v-for="(source, sIdx) in sourcesFor(msg)"
                :key="`${msg.id}-s-${sIdx}`"
                :href="sourceHref(source)"
                target="_blank"
                rel="noopener noreferrer"
                class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-gray-100 dark:bg-gray-800 text-[10px] text-gray-600 dark:text-gray-300 hover:bg-indigo-50 dark:hover:bg-indigo-900/30"
              >
                <IconGlobeAlt class="w-3 h-3" />
                <span class="truncate max-w-[180px]">{{ source.title || source.url || source.name || 'source' }}</span>
              </a>
            </div>

            <!-- Warm-up / activity indicator: mirrors the main discussion exactly
                 (lollms_client MSG_TYPE_WARMUP narration + tool/artefact phases). -->
            <WaitingIndicator
              v-if="showWaitingFor(msg)"
              :detail="waitingActivityFor(msg).detail"
              :phase="waitingActivityFor(msg).phase || ''"
              :progress="typeof waitingActivityFor(msg).progress === 'number' ? waitingActivityFor(msg).progress : null"
              :stage="waitingActivityFor(msg).stage || ''"
              :completed-stages="typeof waitingActivityFor(msg).completedStages === 'number' ? waitingActivityFor(msg).completedStages : 0"
              :server-elapsed="typeof waitingActivityFor(msg).elapsedS === 'number' ? waitingActivityFor(msg).elapsedS : null"
            />

            <!-- Actions -->
            <div class="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
              <button class="companion-action" title="Copy" @click="copyMessage(msg)"><IconCopy class="w-3 h-3" /></button>
              <button class="companion-action" title="Regenerate" @click="regenerateFrom(msg)"><IconArrowPath class="w-3 h-3" /></button>
              <button class="companion-action" title="Delete" @click="deleteMessage(msg)"><IconTrash class="w-3 h-3" /></button>
            </div>
          </div>
        </div>

        <!-- Global in-progress note (subdued): the per-message WaitingIndicator
             now narrates the live activity, so this only shows when no specific
             message is streaming yet (e.g. request just accepted). -->
        <div v-if="generationInProgress && !hasStreamingMessage" class="text-xs text-gray-400 animate-pulse flex items-center gap-2">
          <IconAnimateSpin class="w-3.5 h-3.5 animate-spin" />
          Companion is working…
        </div>
      </div>

      <!-- Context usage bar (Apps Studio style) -->
      <div v-show="activeTab === 'chat'" class="px-3 pt-2 shrink-0">
        <div class="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-gray-400 mb-1">
          <span>Context</span>
          <span class="font-mono normal-case">
            {{ contextCurrentTokens.toLocaleString() }}/{{ contextMaxTokens.toLocaleString() }} · {{ Math.round(contextTotalPercentage) }}%
          </span>
        </div>
        <div class="h-1.5 w-full rounded-full bg-gray-200 dark:bg-gray-800 overflow-hidden flex">
          <span
            v-for="(part, idx) in contextParts"
            :key="idx"
            class="h-full transition-all"
            :class="part.colorClass"
            :style="{ width: Math.max(1, part.percent) + '%' }"
            :title="`${part.label}: ${part.value.toLocaleString()} tokens`"
          ></span>
        </div>
      </div>

      <!-- Composer -->
      <footer v-show="activeTab === 'chat'" class="border-t border-gray-200 dark:border-gray-800 p-3 shrink-0 space-y-2.5">
        <!-- Staged images -->
        <div v-if="stagedImages.length" class="flex flex-wrap gap-1.5">
          <div v-for="(img, index) in stagedImages" :key="index" class="relative">
            <img :src="img.previewUrl" class="w-14 h-14 object-cover rounded-lg border border-gray-200 dark:border-gray-700">
            <button
              class="absolute -top-1.5 -right-1.5 w-4 h-4 rounded-full bg-red-600 text-white text-[10px] flex items-center justify-center"
              @click="removeStagedImage(index)"
            >✕</button>
          </div>
        </div>

        <div class="flex items-end gap-2">
          <textarea
            ref="composerEl"
            v-model="draft"
            rows="2"
            placeholder="Ask the companion…"
            class="flex-1 resize-none rounded-xl border border-gray-300 dark:border-gray-700 bg-gray-50 dark:bg-gray-950 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
            @keydown.enter.exact.prevent="send"
            @paste="handleComposerPaste"
          ></textarea>
          <div class="flex flex-col gap-1.5">
            <button
              v-if="!generationInProgress"
              class="px-3 py-2 rounded-xl bg-indigo-600 text-white text-sm font-semibold disabled:opacity-40"
              :disabled="!canSend"
              @click="send"
            >Send</button>
            <button
              v-else
              class="px-3 py-2 rounded-xl bg-red-600 text-white text-sm font-semibold"
              @click="stop"
            >Stop</button>
          </div>
        </div>

        <div class="flex items-center justify-between">
          <CompanionAttachMenu
            :discussion-id="discussionId"
            @attached="handleAttached"
            @attach-images="handleAttachImages"
          />
          <button
            class="text-[10px] font-bold uppercase tracking-wider text-gray-400 hover:text-gray-600 dark:hover:text-gray-300"
            title="Clear the conversation"
            @click="clearConversation"
          >Clear</button>
        </div>
      </footer>
  </aside>
</template>

<script setup>
import { ref, computed, watch, nextTick } from 'vue';
import { storeToRefs } from 'pinia';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';

import { buildContextParts } from '../../services/contextStatusParts';

import MessageContentRenderer from '../ui/MessageContentRenderer/MessageContentRenderer.vue';
import CompanionAttachMenu from '../studio/CompanionAttachMenu.vue';
import WaitingIndicator from '../chat/WaitingIndicator.vue';

import IconXMark from '../../assets/icons/IconXMark.vue';
import IconCopy from '../../assets/icons/IconCopy.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconGlobeAlt from '../../assets/icons/IconGlobeAlt.vue';
import IconError from '../../assets/icons/IconError.vue';

const props = defineProps({
  open: { type: Boolean, default: false },
  /** Discussion id backing this visualizer project. */
  discussionId: { type: [String, Number], default: null },
  projectTitle: { type: String, default: '' },
  /** Companion tabs: [{ id, label }] — first entry is always Chat. */
  tabs: {
    type: Array,
    default: () => [
      { id: 'chat', label: 'Chat' },
      { id: 'build', label: 'Build' },
      { id: 'preview', label: 'Preview' },
      { id: 'material', label: 'Material' },
    ],
  },
});
const activeTab = ref('chat');
const emit = defineEmits(['update:open']);

const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();
const { messages, generationInProgress, activeDiscussionContextStatus } = storeToRefs(discussionsStore);

const draft = ref('');
const scrollEl = ref(null);
const composerEl = ref(null);
const stagedImages = ref([]);
const editingId = ref('');
const editDraft = ref('');
const savingEdit = ref(false);

const canSend = computed(() => (draft.value.trim().length > 0 || stagedImages.value.length > 0) && !!props.discussionId);
const hasStreamingMessage = computed(() =>
    (messages.value || []).some(m => m && m.isStreaming)
);

// --- Content helpers (identical semantics to the main discussion) ---
function isUserMessage(msg) {
    return msg?.sender_type === 'user' || msg?.role === 'user';
}

function stringContent(msg) {
    const rawContent = msg?.content;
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

function hasRenderableContent(msg) {
    const c = stringContent(msg);
    return c.trim().length > 0 || thoughtsFor(msg).length > 0 || !!msg.thoughts;
}

function thoughtsFor(msg) {
    const t = msg?.thoughts ?? msg?.metadata?.thoughts ?? msg?.metadata?.reasoning_content ?? '';
    return typeof t === 'string' ? t : String(t || '');
}

function sourcesFor(message) {
    let raw = message?.sources || message?.metadata?.sources;
    if ((!raw || !raw.length) && Array.isArray(message?.events)) {
        const srcEvt = message.events.find(e => e && e.type === 'sources');
        if (srcEvt && Array.isArray(srcEvt.content)) raw = srcEvt.content;
    }
    return (Array.isArray(raw) ? raw : []).filter(s => s && typeof s === 'object');
}

function sourceHref(source) {
    return source.url || source.href || source.source || '#';
}

function messageImages(msg) {
    const images = msg?.images || msg?.image_urls || [];
    if (!Array.isArray(images)) return [];
    return images.map(img => (typeof img === 'string' ? { url: img } : img)).filter(img => img && img.url);
}

function openMessageImage(msg, index) {
    const images = messageImages(msg);
    if (images[index] && typeof uiStore.openModal === 'function') {
        uiStore.openModal('imageViewer', { images, index });
    }
}

function generationErrorFor(msg) {
    const meta = msg?.metadata || {};
    return meta.generation_error || meta.generationError || null;
}

// ── Warm-up / activity derivation (parity with MessageBubble.vue) ──────────
// Live warm-up narration (lollms_client MSG_TYPE_WARMUP) wins: it says exactly
// what preparation stage is running and carries an optional progress hint,
// stage pips and the server's turn clock. Falls back to tool/step/artefact
// events so a running tool still reads correctly.
const PHASE_BY_STAGE = {
    memory: 'warmup', rag: 'search', web_search: 'search',
    context: 'step', tools: 'tool', prompt: 'step',
    compression: 'step', model: 'warmup',
};

function waitingActivityFor(msg) {
    if (!msg) return { phase: '', detail: '', progress: null, stage: '', completedStages: 0, elapsedS: null };
    const liveActivity = msg.activity;
    if (liveActivity && typeof liveActivity === 'object') {
        const stageKey = String(liveActivity.stage || '').toLowerCase();
        return {
            phase: liveActivity.phase || PHASE_BY_STAGE[stageKey] || 'warmup',
            detail: liveActivity.detail || '',
            progress: typeof liveActivity.progress === 'number' ? liveActivity.progress : null,
            stage: liveActivity.stage || '',
            completedStages: typeof liveActivity.completedStages === 'number' ? liveActivity.completedStages : 0,
            elapsedS: typeof liveActivity.elapsedS === 'number' ? liveActivity.elapsedS : null,
        };
    }
    const events = Array.isArray(msg.events) ? msg.events : [];
    for (let i = events.length - 1; i >= 0; i -= 1) {
        const evt = events[i];
        const type = String(evt?.type || '').toLowerCase();
        if (!type) continue;
        if (type === 'step_end' || type === 'tool_output') continue;
        if (type === 'tool_call') {
            const name = evt?.tool_name || evt?.name || '';
            return { phase: 'tool', detail: name ? `Executing tool: ${name}` : 'Executing a tool…', progress: null, stage: '', completedStages: 0, elapsedS: null };
        }
        if (type === 'search') return { phase: 'search', detail: 'Searching the web…', progress: null, stage: '', completedStages: 0, elapsedS: null };
        if (type === 'code_exec') return { phase: 'code', detail: 'Running code…', progress: null, stage: '', completedStages: 0, elapsedS: null };
        if (type === 'step_start') {
            const name = evt?.summary || evt?.name || '';
            return { phase: 'step', detail: name ? `Working: ${name}` : 'Working on the next step…', progress: null, stage: '', completedStages: 0, elapsedS: null };
        }
        if (type.includes('artefact') || type.includes('document') || type.includes('file')) {
            const kind = String(evt?.artefact_op?.kind ?? evt?.artefactOp?.kind ?? evt?.op?.kind ?? evt?.kind ?? '').toLowerCase();
            const title = evt?.artefact_title || evt?.title || evt?.tool_name || '';
            const suffix = title ? `: ${title}` : '';
            if (kind.includes('patch') || kind.includes('edit') || kind.includes('update')) {
                return { phase: 'patch', detail: `Patching artefact${suffix}`, progress: null, stage: '', completedStages: 0, elapsedS: null };
            }
            if (kind.includes('rewrite') || kind.includes('replace')) {
                return { phase: 'rewrite', detail: `Rewriting artefact${suffix}`, progress: null, stage: '', completedStages: 0, elapsedS: null };
            }
            return { phase: 'build', detail: `Writing artefact${suffix}`, progress: null, stage: '', completedStages: 0, elapsedS: null };
        }
    }
    return { phase: '', detail: '', progress: null, stage: '', completedStages: 0, elapsedS: null };
}

// Mirror MessageBubble's "has real user-readable prose" gate: scaffolding tags
// (<processing>, tool calls, comments, code fences …) do not dismiss the
// indicator; only actual prose does.
function hasAnswerContent(msg) {
    const raw = stringContent(msg);
    if (!raw) return false;
    const stripped = raw
        .replace(/<processing\b[^>]*>[\s\S]*?<\/processing>/gi, '')
        .replace(/<processing\b[^>]*>[\s\S]*$/i, '')
        .replace(/<\/?processing\b[^>]*>/gi, '')
        .replace(/<lollms_(?:working|building)\b[^>]*>/gi, '')
        .replace(/<lollms_form\b[^>]*>[\s\S]*?<\/lollms_form>/gi, '')
        .replace(/<lollms_inline\b[^>]*>[\s\S]*?<\/lollms_inline>/gi, '')
        .replace(/<lollms_widget\b[^>]*\/?>/gi, '')
        .replace(/<tool_call\b[^>]*>[\s\S]*?<\/tool_call>/gi, '')
        .replace(/<tool_call\b[^>]*>[\s\S]*$/i, '')
        .replace(/<round\b[^>]*>[\s\S]*?<\/round>/gi, '')
        .replace(/```[\s\S]*?```/g, '')
        .replace(/<!--[\s\S]*?-->/g, '')
        .replace(/<\/?(?:note|skill|annotate|generate_image|edit_image|schedule_task)\b[^>]*>/gi, '')
        .replace(/\[!\]\(\s*[^)\s]+\s*\)/g, '')
        .trim();
    return stripped.length > 0;
}

function showWaitingFor(msg) {
    if (!msg || !msg.isStreaming) return false;
    if (messageImages(msg).length > 0) return false;
    if (hasAnswerContent(msg)) return false;
    if (thoughtsFor(msg).trim().length > 0) return false;
    return true;
}

// --- Context telemetry bar (same server contract as the Apps companion) ---
const contextMaxTokens = computed(() => {
    const rawMax = activeDiscussionContextStatus.value?.max_tokens;
    if (rawMax && Number(rawMax) > 1) return Number(rawMax);
    return 4096;
});
const contextCurrentTokens = computed(() =>
    Number(activeDiscussionContextStatus.value?.current_tokens) || 0
);
const contextPercentage = (tokens) =>
    contextMaxTokens.value > 0 ? (tokens / contextMaxTokens.value) * 100 : 0;
const contextTotalPercentage = computed(() => contextPercentage(contextCurrentTokens.value));
const contextParts = computed(() =>
    buildContextParts(activeDiscussionContextStatus.value, {}).map(part => ({
        label: part.label,
        value: part.val,
        percent: contextPercentage(part.val),
        colorClass: part.color,
    }))
);

async function refreshContextStatus(discussionId = null) {
    const id = discussionId || props.discussionId;
    if (!id || typeof discussionsStore.fetchContextStatus !== 'function') return;
    try { await discussionsStore.fetchContextStatus(id); } catch (_) { /* best-effort */ }
}

// --- Attachments ---
function acceptImageFiles(files) {
    Array.from(files || []).forEach(file => {
        if (!file || !file.type?.startsWith('image/')) return;
        stagedImages.value.push({ file, previewUrl: URL.createObjectURL(file) });
    });
}

function removeStagedImage(index) {
    const removed = stagedImages.value.splice(index, 1)[0];
    if (removed?.previewUrl) URL.revokeObjectURL(removed.previewUrl);
}

function clearStagedImages() {
    stagedImages.value.forEach(img => { if (img?.previewUrl) URL.revokeObjectURL(img.previewUrl); });
    stagedImages.value = [];
}

function detachStagedImages() {
    const detached = stagedImages.value;
    stagedImages.value = [];
    return detached;
}

function handleAttached() {
    refreshContextStatus();
}

function handleAttachImages(files) {
    acceptImageFiles(files);
}

function handleComposerPaste(event) {
    const items = event.clipboardData?.items || [];
    const files = [];
    for (const item of items) {
        if (item.kind === 'file' && item.type?.startsWith('image/')) {
            const file = item.getAsFile();
            if (file) files.push(file);
        }
    }
    if (files.length) {
        event.preventDefault();
        acceptImageFiles(files);
    }
}

// --- Message actions ---
function startEditing(message) {
    editingId.value = message.id;
    editDraft.value = stringContent(message);
}

function cancelEditing() {
    editingId.value = '';
    editDraft.value = '';
}

async function saveEdit(message) {
    if (!message?.id || savingEdit.value) return;
    savingEdit.value = true;
    try {
        await discussionsStore.saveMessageChanges({ messageId: message.id, newContent: editDraft.value });
        cancelEditing();
    } catch (_) {
        uiStore.addNotification('Could not save the edited message.', 'error');
    } finally {
        savingEdit.value = false;
    }
}

async function deleteMessage(message) {
    if (!message?.id) return;
    const confirmed = await uiStore.showConfirmation({
        title: 'Delete Message',
        message: 'This will delete the message and its entire branch.',
        confirmText: 'Delete',
        danger: true,
    });
    if (!confirmed?.confirmed && confirmed !== true) return;
    try {
        await discussionsStore.deleteMessage({ messageId: message.id });
    } catch (_) {
        uiStore.addNotification('Could not delete the message.', 'error');
    }
}

async function regenerateFrom(message) {
    if (!message?.id || generationInProgress.value) return;
    try {
        if (typeof discussionsStore.initiateBranch === 'function') {
            await discussionsStore.initiateBranch(message);
        } else {
            await discussionsStore.sendMessage({ regenerate_message_id: message.id });
        }
    } catch (_) {
        uiStore.addNotification('Could not regenerate the response.', 'error');
    }
}

function handleTagRegeneration(msg, part) {
    if (generationInProgress.value) return;
    if (typeof discussionsStore.triggerTagGeneration === 'function') {
        discussionsStore.triggerTagGeneration({
            messageId: msg.id,
            tagContent: part?.prompt,
            tagType: part?.mode,
            rawTag: part?.raw,
        });
    }
}

function handleCitationClick(msg, index) {
    const sources = sourcesFor(msg);
    const numeric = Number(index);
    const target = sources.find(s => Number(s.index) === numeric)
        || (Number.isFinite(numeric) && numeric > 0 ? sources[numeric - 1] : null);
    if (target) {
        const href = sourceHref(target);
        if (href && href !== '#') window.open(href, '_blank', 'noopener,noreferrer');
    }
}

async function copyMessage(message) {
    const text = stringContent(message);
    if (!text) return;
    try {
        await navigator.clipboard.writeText(text);
        uiStore.addNotification('Message copied.', 'success', 1500);
    } catch (_) { /* clipboard may be blocked */ }
}

async function clearConversation() {
    if (!props.discussionId) return;
    const confirmed = await uiStore.showConfirmation({
        title: 'Clear Conversation',
        message: 'Delete every message in this project discussion? Files in the workspace are kept.',
        confirmText: 'Clear',
        danger: true,
    });
    if (!confirmed?.confirmed && confirmed !== true) return;
    try {
        await discussionsStore.sendMessage({ prompt: '', clear_history: true, discussionId: props.discussionId });
        await refreshContextStatus();
    } catch (_) {
        uiStore.addNotification('Could not clear the conversation.', 'error');
    }
}

// --- Sending ---
function scrollToBottom() {
    nextTick(() => {
        if (scrollEl.value) scrollEl.value.scrollTop = scrollEl.value.scrollHeight;
    });
}

async function send() {
    const text = draft.value.trim();
    if ((!text && !stagedImages.value.length) || !props.discussionId || generationInProgress.value) return;
    const imageFiles = stagedImages.value.map(item => item.file);
    draft.value = '';
    detachStagedImages();
    try {
        await discussionsStore.sendMessage({
            prompt: text,
            discussionId: props.discussionId,
            image_files: imageFiles.length ? imageFiles : undefined,
        });
        scrollToBottom();
        refreshContextStatus();
    } catch (_) {
        // Store reports its own errors.
    }
}

async function stop() {
    if (typeof discussionsStore.stopGeneration !== 'function') return;
    try { await discussionsStore.stopGeneration(); } catch (_) { /* noop */ }
}

// Bind the store's active discussion to this project on open.
watch(
    () => [props.open, props.discussionId],
    async ([isOpen, id]) => {
        if (!isOpen || !id) return;
        try {
            await discussionsStore.selectDiscussion(id, null, true);
        } catch (_) { /* may not be persisted yet */ }
        refreshContextStatus(id);
        scrollToBottom();
    },
    { immediate: true }
);

watch(messages, scrollToBottom, { deep: true });
watch(generationInProgress, (running) => { if (!running) refreshContextStatus(); });
</script>

<style scoped>
@reference "tailwindcss";
.viz-companion-enter-active,
.viz-companion-leave-active {
  transition: transform 0.18s ease, opacity 0.18s ease;
}
.viz-companion-enter-from,
.viz-companion-leave-to {
  transform: translateY(12px) scale(0.98);
  opacity: 0;
}
.companion-action {
  @apply p-1 rounded text-gray-400 hover:text-indigo-600 hover:bg-gray-100 dark:hover:bg-gray-800;
}
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { background: #cbd5e1; border-radius: 9999px; }

/* Generation-level failure block (mirrors MessageBubble) */
.companion-error-block {
  border-radius: 10px;
  border: 1px solid #fca5a5;
  border-left: 4px solid #ef4444;
  background: #fef2f2;
  overflow: hidden;
}
:global(.dark) .companion-error-block {
  border-color: rgba(239,68,68,0.45);
  border-left-color: #ef4444;
  background: rgba(239,68,68,0.10);
}
.companion-error-summary {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  list-style: none;
  padding: 8px 10px;
  font-size: 11.5px;
  font-weight: 800;
  color: #b91c1c;
  user-select: none;
}
:global(.dark) .companion-error-summary { color: #fca5a5; }
.companion-error-summary::-webkit-details-marker { display: none; }
.companion-error-title {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.companion-error-badge {
  flex-shrink: 0;
  font-size: 9px;
  font-weight: 900;
  letter-spacing: 0.05em;
  padding: 1px 7px;
  border-radius: 999px;
  background: #ef4444;
  color: #fff;
}
.companion-error-details {
  margin: 0;
  padding: 8px 10px 10px;
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 11px;
  line-height: 1.55;
  color: #991b1b;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 260px;
  overflow: auto;
  border-top: 1px solid #fca5a5;
}
:global(.dark) .companion-error-details {
  color: #fca5a5;
  border-top-color: rgba(239,68,68,0.45);
}
</style>

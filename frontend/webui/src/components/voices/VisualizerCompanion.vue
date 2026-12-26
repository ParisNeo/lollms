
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

      <!-- Messages -->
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
          <div v-if="msg.role === 'user'" class="flex justify-end">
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
              <div class="rounded-2xl px-3 py-2 text-sm whitespace-pre-wrap break-words bg-indigo-600 text-white">{{ msg.content }}</div>
              <div class="flex justify-end gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                <button class="companion-action" title="Copy" @click="copyMessage(msg)"><IconCopy class="w-3 h-3" /></button>
                <button class="companion-action" title="Edit" @click="startEditing(msg)"><IconPencil class="w-3 h-3" /></button>
                <button class="companion-action" title="Delete" @click="deleteMessage(msg)"><IconTrash class="w-3 h-3" /></button>
              </div>
            </div>
          </div>

          <!-- Assistant message -->
          <div v-else class="space-y-2">
            <div
              v-if="editingId === msg.id"
              class="rounded-xl border border-gray-300 dark:border-gray-700 p-2 bg-gray-50 dark:bg-gray-950 space-y-2"
            >
              <textarea v-model="editDraft" rows="5" class="w-full bg-transparent text-sm resize-y focus:outline-none"></textarea>
              <div class="flex justify-end gap-2">
                <button class="btn btn-secondary btn-xs" @click="cancelEditing">Cancel</button>
                <button class="btn btn-primary btn-xs" :disabled="savingEdit" @click="saveEdit(msg)">Save</button>
              </div>
            </div>

            <template v-else>
              <div
                v-for="(part, pIdx) in partsFor(msg)"
                :key="`${msg.id}-p-${pIdx}`"
                class="text-sm"
              >
                <!-- Prose -->
                <template v-if="part.kind === 'text'">
                  <div class="prose prose-sm dark:prose-invert max-w-none break-words" v-html="part.html"></div>
                </template>

                <!-- Thinking -->
                <details v-else-if="part.kind === 'thinking'" class="rounded-xl border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/50">
                  <summary class="cursor-pointer px-3 py-2 text-[11px] font-bold uppercase tracking-wider text-gray-500">
                    Thinking<span v-if="part.preview"> — {{ part.preview }}</span>
                  </summary>
                  <pre class="px-3 pb-3 text-[11px] whitespace-pre-wrap text-gray-600 dark:text-gray-400">{{ part.body }}</pre>
                </details>

                <!-- Round divider -->
                <div v-else-if="part.kind === 'round'" class="flex items-center gap-2 text-[10px] font-bold uppercase tracking-widest text-gray-400">
                  <span class="h-px flex-1 bg-gray-200 dark:bg-gray-700"></span>
                  {{ part.label }}
                  <span class="h-px flex-1 bg-gray-200 dark:bg-gray-700"></span>
                </div>

                <!-- Processing / Action blocks -->
                <details
                  v-else
                  class="rounded-xl border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/50"
                  :open="!part.closed"
                >
                  <summary class="cursor-pointer px-3 py-2 text-[11px] font-bold uppercase tracking-wider flex items-center gap-2" :class="toneClass(part.tone)">
                    <ArtefactOpGlyph v-if="part.tone === 'artifact'" :kind="part.meta || part.label" class="w-3.5 h-3.5" />
                    <span class="truncate">{{ part.label }}</span>
                    <span v-if="part.meta" class="text-gray-400 font-mono normal-case">· {{ part.meta }}</span>
                    <span v-if="part.status" class="ml-auto text-[9px] font-mono uppercase" :class="part.status === 'error' ? 'text-red-500' : 'text-emerald-600'">{{ part.status }}</span>
                  </summary>
                  <pre v-if="part.body" class="px-3 pb-3 text-[11px] whitespace-pre-wrap text-gray-600 dark:text-gray-400">{{ part.body }}</pre>
                </details>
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

              <!-- Waiting indicator while streaming with nothing yet -->
              <WaitingIndicator
                v-if="msg.isStreaming && !partsFor(msg).length"
                :detail="''"
                :phase="''"
              />

              <!-- Actions -->
              <div class="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                <button class="companion-action" title="Copy" @click="copyMessage(msg)"><IconCopy class="w-3 h-3" /></button>
                <button class="companion-action" title="Regenerate" @click="regenerateFrom(msg)"><IconArrowPath class="w-3 h-3" /></button>
                <button class="companion-action" title="Delete" @click="deleteMessage(msg)"><IconTrash class="w-3 h-3" /></button>
              </div>
            </template>
          </div>
        </div>

        <div v-if="generationInProgress" class="text-xs text-gray-400 animate-pulse flex items-center gap-2">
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

import { parseCompanionContent } from '../../services/companionContentParser';
import { parsedMarkdown } from '../../services/markdownParser';
import { buildContextParts } from '../../services/contextStatusParts';

import CompanionAttachMenu from '../studio/CompanionAttachMenu.vue';
import WaitingIndicator from '../chat/WaitingIndicator.vue';
import ArtefactOpGlyph from '../chat/ArtefactOpGlyph.vue';

import IconXMark from '../../assets/icons/IconXMark.vue';
import IconCopy from '../../assets/icons/IconCopy.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconGlobeAlt from '../../assets/icons/IconGlobeAlt.vue';
import IconChatBubbleLeftRight from '../../assets/icons/IconChatBubbleLeftRight.vue';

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

// --- Message parsing (same pipeline as the Apps Studio companion) ---
const partsCache = new Map();
function partsFor(message) {
    const key = message?.id || '';
    const rawContent = message?.content;
    let content;
    if (typeof rawContent === 'string') content = rawContent;
    else if (rawContent == null) content = '';
    else if (Array.isArray(rawContent)) {
        content = rawContent.map(part => (typeof part === 'string' ? part : (part && typeof part.text === 'string' ? part.text : ''))).join('');
    } else if (typeof rawContent === 'object') {
        content = typeof rawContent.text === 'string' ? rawContent.text : JSON.stringify(rawContent);
    } else content = String(rawContent);

    const cached = partsCache.get(key);
    if (cached && cached.content === content) return cached.parts;
    const parts = parseCompanionContent(content).map(part =>
        part.kind === 'text' ? { ...part, html: parsedMarkdown(part.text) } : part
    );
    partsCache.set(key, { content, parts });
    return parts;
}

function sourcesFor(message) {
    const sources = message?.sources || message?.metadata?.sources || [];
    return (Array.isArray(sources) ? sources : []).filter(s => s && typeof s === 'object');
}

function sourceHref(source) {
    return source.url || source.href || '#';
}

function toneClass(tone) {
    switch (tone) {
        case 'artifact': return 'text-emerald-600 dark:text-emerald-400';
        case 'tool': return 'text-amber-600 dark:text-amber-400';
        case 'thinking': return 'text-violet-600 dark:text-violet-400';
        case 'image': return 'text-pink-600 dark:text-pink-400';
        default: return 'text-gray-500 dark:text-gray-400';
    }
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
    editDraft.value = String(message.content || '');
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
        await discussionsStore.sendMessage({ regenerate_message_id: message.id });
    } catch (_) {
        uiStore.addNotification('Could not regenerate the response.', 'error');
    }
}

async function copyMessage(message) {
    const text = String(message?.content || '');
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
</style>

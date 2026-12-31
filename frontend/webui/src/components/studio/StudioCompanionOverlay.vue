
<!-- frontend/webui/src/components/studio/StudioCompanionOverlay.vue -->
<!--
  ONE shared companion overlay for every studio (except Chat).

  What is common — and therefore lives here:
    - binding the studio's discussion and streaming messages (discussionsStore)
    - message list + markdown rendering + streaming/stop indicator
    - composer with attach menu (image/file) and starter prompts
    - the "mission" banner and the contextual header
    - a Capabilities tab (only the studio's relevant capability groups)
    - a Tools tab listing the studio-specific extra tools the companion owns
    - the context-status bar (buildContextParts)

  What differs per studio — and therefore comes from a profile
  (utils/studioCompanionProfiles.js): branding, mission, relevant capability
  groups, default caps, extra tools, attach kinds, starter prompts.
-->
<template>
  <transition :name="'studio-companion'">
    <aside
      v-if="open"
      class="studio-companion flex flex-col h-full w-full max-w-md border-l border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900"
    >
      <!-- Header -->
      <header class="flex items-center gap-2 px-4 py-3 border-b border-gray-200 dark:border-gray-800 shrink-0">
        <div
          class="w-8 h-8 rounded-lg flex items-center justify-center text-white text-sm shrink-0"
          :class="accent.bg"
        >{{ profile.icon }}</div>
        <div class="min-w-0 flex-1">
          <h3 class="text-sm font-bold text-gray-900 dark:text-gray-100 truncate">{{ profile.title }}</h3>
          <p class="text-[11px] text-gray-500 truncate">{{ projectTitle || profile.projectLabel }}</p>
        </div>
        <button
          class="p-1.5 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-500"
          title="Close companion"
          @click="emit('update:open', false)"
        >✕</button>
      </header>

      <!-- Tabs -->
      <nav class="flex items-center gap-1 px-3 pt-2 border-b border-gray-200 dark:border-gray-800 shrink-0">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          class="px-2.5 py-1.5 text-[11px] font-bold uppercase tracking-wider rounded-t-lg transition-colors"
          :class="activeTab === tab.id
            ? accent.text + ' border-b-2 ' + accent.border
            : 'text-gray-400 hover:text-gray-600 dark:hover:text-gray-300'"
          @click="activeTab = tab.id"
        >{{ tab.label }}</button>
      </nav>

      <!-- CHAT TAB -->
      <template v-if="activeTab === 'chat'">
        <!-- Mission banner -->
        <div
          class="px-4 py-2 text-[11px] leading-snug border-b shrink-0"
          :class="[accent.soft, accent.text, accent.border]"
        >
          {{ profile.mission }}
        </div>

        <!-- Messages -->
        <div ref="scrollEl" class="flex-1 overflow-y-auto custom-scrollbar px-4 py-3 space-y-3">
          <div v-if="!messages.length" class="py-8 space-y-3">
            <p class="text-center text-xs text-gray-400">
              {{ profile.title }} is ready. Start with a prompt:
            </p>
            <div class="flex flex-col gap-1.5">
              <button
                v-for="(s, i) in profile.starters"
                :key="i"
                class="text-left text-xs px-3 py-2 rounded-xl border border-gray-200 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
                @click="useStarter(s)"
              >{{ s }}</button>
            </div>
          </div>

          <div
            v-for="(m, i) in messages"
            :key="m.id || i"
            class="flex"
            :class="isUserMessage(m) ? 'justify-end' : 'justify-start'"
          >
            <div
              class="max-w-[88%] rounded-2xl px-3 py-2 text-sm break-words"
              :class="isUserMessage(m)
                ? accent.bg + ' text-white'
                : 'bg-gray-100 dark:bg-gray-800 text-gray-800 dark:text-gray-100'"
            >
              <div v-if="isUserMessage(m)" class="whitespace-pre-wrap">{{ contentOf(m) }}</div>
              <MessageContentRenderer v-else :content="contentOf(m)" />
            </div>
          </div>

          <div v-if="generationInProgress" class="text-xs text-gray-400 animate-pulse">
            Companion is working…
          </div>
        </div>

        <!-- Context bar -->
        <div v-if="contextParts.length" class="px-3 py-1.5 border-t border-gray-100 dark:border-gray-800 shrink-0">
          <div class="flex h-1.5 w-full rounded-full overflow-hidden bg-gray-100 dark:bg-gray-800">
            <div
              v-for="(part, i) in contextParts.filter(p => p.val > 0)"
              :key="i"
              :class="part.color"
              :style="{ width: part.val + 'px' }"
            ></div>
          </div>
          <p class="mt-1 text-[10px] text-gray-400 font-mono truncate">
            Context: {{ formatTokens(contextUsed) }} / {{ formatTokens(contextMax) }} tokens
          </p>
        </div>

        <!-- Composer -->
        <footer class="border-t border-gray-200 dark:border-gray-800 p-3 shrink-0">
          <div v-if="stagedImages.length" class="flex gap-2 mb-2 flex-wrap">
            <div v-for="(img, i) in stagedImages" :key="i" class="relative">
              <img :src="img.src" class="w-12 h-12 rounded-lg object-cover border" />
              <button
                class="absolute -top-1.5 -right-1.5 w-4 h-4 rounded-full bg-red-500 text-white text-[10px] leading-none"
                @click="stagedImages.splice(i, 1)"
              >×</button>
            </div>
          </div>
          <div class="flex items-end gap-2">
            <label
              v-if="profile.attachKinds?.includes('image') || profile.attachKinds?.includes('file')"
              class="p-2 rounded-xl hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-400 cursor-pointer shrink-0"
              title="Attach"
            >
              <IconPaperclip class="w-5 h-5" />
              <input type="file" class="hidden" :accept="acceptAttr" @change="onAttach" />
            </label>
            <textarea
              v-model="draft"
              rows="2"
              :placeholder="`Ask the ${profile.title}…`"
              class="flex-1 resize-none rounded-xl border border-gray-300 dark:border-gray-700 bg-gray-50 dark:bg-gray-950 px-3 py-2 text-sm focus:outline-none focus:ring-2"
              :class="accent.ring"
              @keydown.enter.exact.prevent="send"
              @paste="onPaste"
            ></textarea>
            <button
              v-if="!generationInProgress"
              class="px-3 py-2 rounded-xl text-white text-sm font-semibold disabled:opacity-40 shrink-0"
              :class="accent.bg"
              :disabled="!canSend"
              @click="send"
            >Send</button>
            <button
              v-else
              class="px-3 py-2 rounded-xl bg-red-600 text-white text-sm font-semibold shrink-0"
              @click="stop"
            >Stop</button>
          </div>
        </footer>
      </template>

      <!-- SETTINGS TAB: capability toggles + toolset configuration -->
      <div v-else-if="activeTab === 'settings'" class="flex-1 overflow-y-auto custom-scrollbar p-4 space-y-4">
        <p class="text-[11px] text-gray-500">
          Capability groups relevant to {{ profile.title }}. Toggles apply to this companion.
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

        <div class="pt-3 border-t border-gray-200 dark:border-gray-800">
          <h4 class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-2">
            Toolset configuration
          </h4>
          <ToolsetConfigPanel :accent-bg="accent.bg" />
        </div>
      </div>

      <!-- EXTRA TAB (studio-specific, label from the profile) -->
      <div v-else class="flex-1 overflow-y-auto custom-scrollbar p-4 space-y-3">
        <p class="text-[11px] text-gray-500">
          Studio-specific tools this companion owns beyond generic chat:
        </p>
        <ul class="space-y-2">
          <li
            v-for="(tool, i) in profile.extraTools"
            :key="i"
            class="flex items-start gap-2 text-xs px-3 py-2 rounded-xl bg-gray-50 dark:bg-gray-800"
          >
            <span :class="accent.text">◆</span>
            <span class="text-gray-700 dark:text-gray-200">{{ tool }}</span>
          </li>
        </ul>
      </div>
    </aside>
  </transition>
</template>

<script setup>
import { ref, computed, watch, nextTick } from 'vue';
import { storeToRefs } from 'pinia';
import { useDiscussionsStore } from '../../stores/discussions';
import MessageContentRenderer from '../ui/MessageContentRenderer/MessageContentRenderer.vue';
import ToolsetConfigPanel from './ToolsetConfigPanel.vue';
import IconPaperclip from '../../assets/icons/ui/IconPaperclip.vue';
import { capabilityGroups } from '../../utils/capabilityRegistry';
import {
  resolveCompanionProfile,
  companionAccentClasses,
  companionTabsFor,
} from '../../utils/studioCompanionProfiles';
import { buildContextParts, sumContextParts } from '../../services/contextStatusParts';

const props = defineProps({
  open: { type: Boolean, default: false },
  /** Profile object or profile id (see studioCompanionProfiles.js). */
  profile: { type: [Object, String], default: 'apps' },
  /** Discussion id backing this studio project. */
  discussionId: { type: [String, Number], default: null },
  projectTitle: { type: String, default: '' },
});
const emit = defineEmits(['update:open', 'capability-change']);

const discussionsStore = useDiscussionsStore();
const { messages, generationInProgress, activeDiscussionContextStatus } = storeToRefs(discussionsStore);

const resolvedProfile = computed(() => resolveCompanionProfile(props.profile));
const accent = computed(() => companionAccentClasses(resolvedProfile.value.accent));

// Every companion shares the same three tabs: Chat, Settings, <studio extra>.
const tabs = computed(() => companionTabsFor(resolvedProfile.value));
const activeTab = ref('chat');

const draft = ref('');
const stagedImages = ref([]);
const scrollEl = ref(null);

const canSend = computed(() => (draft.value.trim().length > 0 || stagedImages.value.length > 0) && !!props.discussionId);

const relevantGroups = computed(() => {
    const ids = new Set(resolvedProfile.value.capabilityGroups || []);
    return capabilityGroups.filter((g) => ids.has(g.id));
});

const acceptAttr = computed(() => {
    const kinds = resolvedProfile.value.attachKinds || [];
    const map = { image: 'image/*', audio: 'audio/*', file: '' };
    const accepts = kinds.map((k) => map[k]).filter((v) => v !== undefined);
    return accepts.includes('') ? '' : accepts.join(',');
});

// --- Context bar (optional, only when the store has a status) --------------
const contextParts = computed(() => buildContextParts(activeDiscussionContextStatus.value));
const contextUsed = computed(() => Number(activeDiscussionContextStatus.value?.current_tokens) || sumContextParts(contextParts.value));
const contextMax = computed(() => Number(activeDiscussionContextStatus.value?.max_context_size) || 0);

function formatTokens(n) {
    if (!n && n !== 0) return '—';
    return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

// --- Message helpers --------------------------------------------------------
function isUserMessage(msg) {
    return (msg?.role || msg?.sender || '').toLowerCase() === 'user';
}
function contentOf(msg) {
    if (!msg) return '';
    return typeof msg.content === 'string' ? msg.content : (msg.text || '');
}

function _scrollToBottom() {
    nextTick(() => {
        if (scrollEl.value) scrollEl.value.scrollTop = scrollEl.value.scrollHeight;
    });
}

// --- Discussion binding -----------------------------------------------------
watch(
    () => [props.open, props.discussionId],
    async ([isOpen, id]) => {
        if (!isOpen || !id) return;
        try {
            if (typeof discussionsStore.selectDiscussion === 'function') {
                await discussionsStore.selectDiscussion(id, null, true);
            }
        } catch (_) { /* discussion may not be persisted yet */ }
    },
    { immediate: true }
);

watch(messages, _scrollToBottom, { deep: true });

// --- Composer ---------------------------------------------------------------
const STARTER_PREFIX = '';
async function send() {
    const text = draft.value.trim();
    if (!text || !props.discussionId) return;
    const payload = { content: text };
    if (stagedImages.value.length) {
        payload.images_b64 = stagedImages.value.map((i) => i.src);
    }
    draft.value = '';
    stagedImages.value = [];
    try {
        await discussionsStore.sendMessage(payload);
        _scrollToBottom();
    } catch (_) { /* the store reports its own errors */ }
}

async function stop() {
    if (typeof discussionsStore.stopGeneration !== 'function') return;
    try {
        await discussionsStore.stopGeneration();
    } catch (_) { /* noop */ }
}

function onAttach(event) {
    const files = Array.from(event.target.files || []);
    acceptImageFiles(files);
    event.target.value = '';
}
function onPaste(event) {
    const files = Array.from(event.clipboardData?.files || []);
    if (files.length) acceptImageFiles(files);
}
function acceptImageFiles(files) {
    for (const file of files) {
        if (!file.type.startsWith('image/')) continue;
        const reader = new FileReader();
        reader.onload = () => {
            if (typeof reader.result === 'string') {
                stagedImages.value.push({ src: reader.result, name: file.name });
            }
        };
        reader.readAsDataURL(file);
    }
}

function useStarter(text) {
    draft.value = text;
}

// --- Capabilities tab (local, persists via event; studio may persist) -------
const localCaps = ref(new Set(resolvedProfile.value.defaultCaps || []));
function isCapOn(key) {
    return localCaps.value.has(key);
}
function toggleCap(cap) {
    const next = new Set(localCaps.value);
    if (next.has(cap.key)) next.delete(cap.key); else next.add(cap.key);
    localCaps.value = next;
    emit('capability-change', { key: cap.key, enabled: next.has(cap.key), all: Array.from(next) });
}
</script>

<style scoped>
.studio-companion-enter-active,
.studio-companion-leave-active {
  transition: transform 0.2s ease, opacity 0.2s ease;
}
.studio-companion-enter-from,
.studio-companion-leave-to {
  transform: translateX(16px);
  opacity: 0;
}
</style>


<template>
  <transition name="music-companion">
    <aside
      v-if="open"
      class="music-companion flex flex-col h-full w-full max-w-md border-l border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900"
    >
      <!-- Header -->
      <header class="flex items-center gap-2 px-4 py-3 border-b border-gray-200 dark:border-gray-800 shrink-0">
        <div class="w-8 h-8 rounded-lg bg-gradient-to-br from-fuchsia-500 to-violet-600 flex items-center justify-center text-white text-sm">🎵</div>
        <div class="min-w-0 flex-1">
          <h3 class="text-sm font-bold text-gray-900 dark:text-gray-100 truncate">Music Companion</h3>
          <p class="text-[11px] text-gray-500 truncate">{{ projectTitle }}</p>
        </div>
        <button
          class="p-1.5 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-500"
          title="Close companion"
          @click="emit('update:open', false)"
        >✕</button>
      </header>

      <!-- Tabs — same three-tab layout as every other companion -->
      <nav class="flex items-center gap-1 px-3 pt-2 border-b border-gray-200 dark:border-gray-800 shrink-0">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          type="button"
          class="px-2.5 py-1.5 text-[11px] font-bold uppercase tracking-wider rounded-t-lg transition-colors"
          :class="activeTab === tab.id
            ? 'text-fuchsia-600 border-b-2 border-fuchsia-500'
            : 'text-gray-400 hover:text-gray-600 dark:hover:text-gray-300'"
          @click="activeTab = tab.id"
        >{{ tab.label }}</button>
      </nav>

      <!-- SETTINGS TAB -->
      <div
        v-if="activeTab === 'settings'"
        class="flex-1 overflow-y-auto custom-scrollbar p-4 space-y-4"
      >
        <p class="text-[11px] text-gray-500">
          Capability groups relevant to the Music Companion. Toggles apply to this companion.
        </p>
        <div v-for="group in relevantGroups" :key="group.id" class="space-y-1.5">
          <h4 class="text-[10px] font-black uppercase tracking-widest text-gray-400">{{ group.label }}</h4>
          <label
            v-for="cap in group.items"
            :key="cap.key"
            class="flex items-start gap-2 p-2 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 cursor-pointer"
          >
            <input type="checkbox" :checked="isCapOn(cap.key)" @change="toggleCap(cap)" class="mt-0.5" />
            <span class="text-xs">
              <span class="font-semibold text-gray-700 dark:text-gray-200">{{ cap.emoji }} {{ cap.label }}</span>
              <span class="block text-[10px] text-gray-400">{{ cap.description }}</span>
            </span>
          </label>
        </div>
      </div>

      <!-- EXTRA TAB: studio-specific tools -->
      <div
        v-else-if="activeTab === 'extra'"
        class="flex-1 overflow-y-auto custom-scrollbar p-4 space-y-3"
      >
        <p class="text-[11px] text-gray-500">
          Studio-specific tools this companion owns beyond generic chat:
        </p>
        <ul class="space-y-2">
          <li
            v-for="(tool, i) in profile.extraTools"
            :key="i"
            class="flex items-start gap-2 text-xs px-3 py-2 rounded-xl bg-gray-50 dark:bg-gray-800"
          >
            <span class="text-fuchsia-600">◆</span>
            <span class="text-gray-700 dark:text-gray-200">{{ tool }}</span>
          </li>
        </ul>
      </div>

      <!-- Messages -->
      <div
        v-show="activeTab === 'chat'"
        ref="scrollEl"
        class="flex-1 overflow-y-auto custom-scrollbar px-4 py-3 space-y-3"
      >
        <div v-if="!messages.length" class="text-center text-xs text-gray-400 py-10">
          Ask the companion to write lyrics, refine a prompt,
          or suggest a genre &amp; arrangement.
        </div>
        <div
          v-for="(m, i) in messages"
          :key="i"
          class="flex"
          :class="m.role === 'user' ? 'justify-end' : 'justify-start'"
        >
          <div
            class="max-w-[85%] rounded-2xl px-3 py-2 text-sm whitespace-pre-wrap break-words"
            :class="m.role === 'user'
              ? 'bg-fuchsia-600 text-white'
              : 'bg-gray-100 dark:bg-gray-800 text-gray-800 dark:text-gray-100'"
          >{{ m.content || m.text }}</div>
        </div>
        <div v-if="generationInProgress" class="text-xs text-gray-400 animate-pulse">Companion is typing…</div>
      </div>

      <!-- Composer -->
      <footer v-show="activeTab === 'chat'" class="border-t border-gray-200 dark:border-gray-800 p-3 shrink-0">
        <div class="flex items-end gap-2">
          <textarea
            v-model="draft"
            rows="2"
            placeholder="Ask the companion…"
            class="flex-1 resize-none rounded-xl border border-gray-300 dark:border-gray-700 bg-gray-50 dark:bg-gray-950 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-fuchsia-500"
            @keydown.enter.exact.prevent="send"
          ></textarea>
          <button
            v-if="!generationInProgress"
            class="px-3 py-2 rounded-xl bg-fuchsia-600 text-white text-sm font-semibold disabled:opacity-40"
            :disabled="!canSend"
            @click="send"
          >Send</button>
          <button
            v-else
            class="px-3 py-2 rounded-xl bg-red-600 text-white text-sm font-semibold"
            @click="stop"
          >Stop</button>
        </div>
      </footer>
    </aside>
  </transition>
</template>

<script setup>
import { ref, computed, watch, nextTick } from 'vue';
import { storeToRefs } from 'pinia';
import { useDiscussionsStore } from '../../stores/discussions';
import { capabilityGroups } from '../../utils/capabilityRegistry';
import { companionTabsFor, resolveCompanionProfile } from '../../utils/studioCompanionProfiles';

const props = defineProps({
  open: { type: Boolean, default: false },
  /** Discussion id backing this music project. */
  discussionId: { type: [String, Number], default: null },
  projectTitle: { type: String, default: '' },
});
const emit = defineEmits(['update:open']);

const discussionsStore = useDiscussionsStore();
const { messages, generationInProgress } = storeToRefs(discussionsStore);

const draft = ref('');
const scrollEl = ref(null);
const activeTab = ref('chat');

// Every companion shares the same three tabs: Chat, Settings, <studio extra>.
const profile = computed(() => resolveCompanionProfile('music'));
const tabs = computed(() => companionTabsFor(profile.value));
const relevantGroups = computed(() => {
  const ids = new Set(profile.value.capabilityGroups || []);
  return capabilityGroups.filter((g) => ids.has(g.id));
});
const localCaps = ref(new Set(profile.value.defaultCaps || []));
function isCapOn(key) {
  return localCaps.value.has(key);
}
function toggleCap(cap) {
  const next = new Set(localCaps.value);
  if (next.has(cap.key)) next.delete(cap.key); else next.add(cap.key);
  localCaps.value = next;
}

const canSend = computed(() => draft.value.trim().length > 0 && !!props.discussionId);

function _scrollToBottom() {
  nextTick(() => {
    if (scrollEl.value) scrollEl.value.scrollTop = scrollEl.value.scrollHeight;
  });
}

// Bind the store's active discussion to this project's discussion on open.
watch(
  () => [props.open, props.discussionId],
  async ([isOpen, id]) => {
    if (!isOpen || !id) return;
    try {
      await discussionsStore.selectDiscussion(id, null, true);
    } catch (_) { /* discussion may not be persisted yet */ }
  },
  { immediate: true }
);

watch(messages, _scrollToBottom, { deep: true });

async function send() {
  const text = draft.value.trim();
  if (!text || !props.discussionId) return;
  draft.value = '';
  try {
    await discussionsStore.sendMessage({ content: text });
    _scrollToBottom();
  } catch (_) {
    // Surface nothing here; the discussions store reports its own errors.
  }
}

async function stop() {
  if (typeof discussionsStore.stopGeneration !== 'function') return;
  try {
    await discussionsStore.stopGeneration();
  } catch (_) { /* noop */ }
}
</script>

<style scoped>
.music-companion-enter-active,
.music-companion-leave-active {
  transition: transform 0.2s ease, opacity 0.2s ease;
}
.music-companion-enter-from,
.music-companion-leave-to {
  transform: translateX(16px);
  opacity: 0;
}
</style>

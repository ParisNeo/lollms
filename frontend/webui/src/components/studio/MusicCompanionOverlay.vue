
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

      <!-- Messages -->
      <div ref="scrollEl" class="flex-1 overflow-y-auto custom-scrollbar px-4 py-3 space-y-3">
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
      <footer class="border-t border-gray-200 dark:border-gray-800 p-3 shrink-0">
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

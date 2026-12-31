
<template>
  <div class="h-full min-h-0 flex flex-col overflow-hidden bg-white dark:bg-gray-900">
    <!-- Rail header -->
    <div class="flex items-center justify-between gap-2 px-3 py-2.5 border-b border-gray-200 dark:border-gray-800 shrink-0">
      <span class="text-[10px] font-black uppercase tracking-widest text-gray-400 truncate">
        Files ({{ files.length }})
      </span>
      <div class="flex items-center gap-1">
        <input ref="uploadInput" type="file" class="hidden" @change="onUploadSelected">
        <button class="rail-btn" :disabled="busy" title="Upload a file" @click="uploadInput?.click()">
          <IconArrowUpTray class="w-3.5 h-3.5" />
        </button>
        <button class="rail-btn" :disabled="busy" title="New file" @click="promptNewFile">
          <IconPlus class="w-3.5 h-3.5" />
        </button>
        <button class="rail-btn rail-btn-primary" title="Download Bundle (.lab)" @click="emit('download-bundle')">
          <IconFolder class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>

    <!-- File list (fills the rail) -->
    <div class="flex-1 min-h-0 overflow-y-auto custom-scrollbar">
      <p v-if="!files.length" class="text-[11px] text-gray-400 italic px-3 py-3">
        No files yet — generate a visualizer, upload material, or create a new file.
      </p>
      <ul v-else class="py-1">
        <li
          v-for="f in files"
          :key="f.title"
          class="px-3 py-2 flex items-center gap-2 cursor-pointer text-[11px] font-mono border-l-2"
          :class="selected === f.title
            ? 'bg-indigo-50 dark:bg-indigo-900/30 text-indigo-700 dark:text-indigo-300 border-indigo-500'
            : 'border-transparent hover:bg-gray-50 dark:hover:bg-gray-900/40 text-gray-700 dark:text-gray-300'"
          @click="selectFile(f.title)"
        >
          <span class="shrink-0">{{ fileGlyph(f.title) }}</span>
          <span class="truncate flex-1" :title="f.title">{{ f.title }}</span>
          <button
            class="p-0.5 rounded text-red-500 hover:bg-red-50 dark:hover:bg-red-900/30 shrink-0"
            title="Delete this file"
            @click.stop="removeFile(f.title)"
          >
            <IconTrash class="w-3 h-3" />
          </button>
        </li>
      </ul>
    </div>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';
import IconArrowUpTray from '../../assets/icons/IconArrowUpTray.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';

const props = defineProps({
  /** Backing discussion / visualizer project id. */
  discussionId: { type: String, default: null },
  /** Files (latest artefact per title), newest first. */
  files: { type: Array, default: () => [] },
  /** Currently opened file title (owned by the parent workspace). */
  selected: { type: String, default: '' },
});
const emit = defineEmits(['download-bundle', 'select', 'updated']);

const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();

const uploadInput = ref(null);
const busy = ref(false);

function extOf(name) {
  const m = /\.([A-Za-z0-9]+)$/.exec(name || '');
  return m ? m[1].toLowerCase() : '';
}

const AUDIO_EXT = ['wav', 'mp3', 'ogg', 'm4a', 'webm', 'flac', 'aac'];
const IMAGE_EXT = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp'];

function fileGlyph(name) {
  const ext = extOf(name);
  if (['html', 'htm'].includes(ext)) return '🌐';
  if (['json'].includes(ext)) return '🧩';
  if (['md', 'txt'].includes(ext)) return '📄';
  if (['css', 'js', 'ts'].includes(ext)) return '🧾';
  if (AUDIO_EXT.includes(ext)) return '🎵';
  if (IMAGE_EXT.includes(ext)) return '🖼️';
  return '📄';
}

async function selectFile(title) {
  if (!props.discussionId || !title) return;
  emit('select', title);
}

async function removeFile(title) {
  if (!props.discussionId || !title) return;
  const confirmed = await uiStore.showConfirmation({
    title: `Delete "${title}"?`,
    message: 'This permanently removes the file from the project workspace.',
    confirmText: 'Delete',
    danger: true,
  });
  if (!confirmed) return;
  busy.value = true;
  try {
    await discussionsStore.deleteArtefact({ discussionId: props.discussionId, artefactTitle: title });
    if (props.selected === title) emit('select', '');
    emit('updated');
  } catch (e) {
    console.warn('Could not delete file:', e);
  } finally {
    busy.value = false;
  }
}

async function onUploadSelected(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file || !props.discussionId) return;
  busy.value = true;
  try {
    await discussionsStore.addArtefact({
      discussionId: props.discussionId,
      file,
      extractImages: false,
      auto_load: false,
    });
    uiStore.addNotification(`Uploaded "${file.name}".`, 'success');
    emit('updated');
  } catch (e) {
    console.warn('Could not upload file:', e);
  } finally {
    busy.value = false;
  }
}

async function promptNewFile() {
  if (!props.discussionId) return;
  const { confirmed, value } = await uiStore.showConfirmation({
    title: 'New File',
    message: 'File name (e.g. "notes.md"):',
    confirmText: 'Create',
    inputType: 'text',
    inputPlaceholder: 'notes.md',
  });
  if (!confirmed) return;
  const title = (value || '').trim();
  if (!title) return;
  busy.value = true;
  try {
    await discussionsStore.createManualArtefact({
      discussionId: props.discussionId,
      title,
      content: '',
    });
    uiStore.addNotification(`Created "${title}".`, 'success');
    emit('updated');
    await selectFile(title);
  } catch (e) {
    console.warn('Could not create file:', e);
    uiStore.addNotification(`Failed to create "${title}".`, 'error');
  } finally {
    busy.value = false;
  }
}

// Keep the selection valid when the file list changes (e.g. a new build).
watch(
  () => props.files,
  (list) => {
    const current = props.selected;
    const stillThere = current && list.some(f => f.title === current);
    if (current && !stillThere) {
      emit('select', '');
    }
    if (!current && list.length) {
      const preferred = list.find(f => /\.html?$/i.test(f.title || '')) || list[0];
      if (preferred) selectFile(preferred.title);
    }
  },
  { immediate: true }
);
</script>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { background: #cbd5e1; border-radius: 9999px; }
.rail-btn {
  @apply p-1.5 rounded-lg text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800 disabled:opacity-40;
}
.rail-btn-primary {
  @apply text-white bg-indigo-600 hover:bg-indigo-700;
}
</style>

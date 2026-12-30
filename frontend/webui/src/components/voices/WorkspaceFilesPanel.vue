
<template>
  <div class="bg-white dark:bg-gray-800 p-6 rounded-3xl border border-gray-200 dark:border-gray-700 shadow-md space-y-5">
    <div class="flex items-center justify-between gap-2 flex-wrap">
      <span class="text-xs font-black uppercase tracking-widest text-gray-400">
        Workspace Files ({{ files.length }})
      </span>
      <div class="flex items-center gap-1.5">
        <input ref="uploadInput" type="file" class="hidden" @change="onUploadSelected">
        <button class="btn btn-secondary btn-xs flex items-center gap-1.5" :disabled="busy" @click="uploadInput?.click()">
          <IconArrowUpTray class="w-3.5 h-3.5" /> Upload
        </button>
        <button class="btn btn-secondary btn-xs flex items-center gap-1.5" :disabled="busy" @click="promptNewFile">
          <IconPlus class="w-3.5 h-3.5" /> New file
        </button>
        <button class="btn btn-primary btn-xs flex items-center gap-1.5" @click="emit('download-bundle')">
          <IconFolder class="w-3.5 h-3.5" /> Download Bundle (.lab)
        </button>
      </div>
    </div>

    <p v-if="!files.length" class="text-xs text-gray-400 italic py-3">
      No files yet — generate a visualizer, upload material, or create a new file.
    </p>

    <div v-else class="grid grid-cols-1 lg:grid-cols-[250px_minmax(0,1fr)] gap-5">
      <!-- File list -->
      <ul class="divide-y dark:divide-gray-700 border border-gray-200 dark:border-gray-700 rounded-2xl overflow-hidden max-h-[520px] overflow-y-auto custom-scrollbar">
        <li
          v-for="f in files"
          :key="f.title"
          class="px-3.5 py-2.5 flex items-center gap-2 cursor-pointer text-xs font-mono"
          :class="selected === f.title
            ? 'bg-indigo-50 dark:bg-indigo-900/30 text-indigo-700 dark:text-indigo-300'
            : 'hover:bg-gray-50 dark:hover:bg-gray-900/40 text-gray-700 dark:text-gray-300'"
          @click="selectFile(f.title)"
        >
          <span class="shrink-0">{{ fileGlyph(f.title) }}</span>
          <span class="truncate flex-1" :title="f.title">{{ f.title }}</span>
          <span v-if="isDirty(f.title)" class="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0" title="Unsaved changes"></span>
          <button
            class="p-1 rounded text-red-500 hover:bg-red-50 dark:hover:bg-red-900/30 shrink-0"
            title="Delete this file"
            @click.stop="removeFile(f.title)"
          >
            <IconTrash class="w-3 h-3" />
          </button>
        </li>
      </ul>

      <!-- Viewer / editor -->
      <div class="border border-gray-200 dark:border-gray-700 rounded-2xl overflow-hidden flex flex-col min-h-[320px]">
        <div class="flex items-center gap-2 px-4 py-3 border-b border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/40">
          <span class="text-xs font-mono text-gray-600 dark:text-gray-300 truncate flex-1" :title="selected || ''">
            {{ selected || 'Select a file' }}
          </span>
          <template v-if="selected">
            <button class="btn btn-secondary btn-xs" @click="playSelected" v-if="isHtml(selected)">▶ Play</button>
            <button
              v-if="isAudio(selected)"
              class="btn btn-primary btn-xs flex items-center gap-1"
              :disabled="transcribing"
              title="Transcribe this audio file with timestamps"
              @click="transcribeSelected"
            >
              <IconAnimateSpin v-if="transcribing" class="w-3 h-3 animate-spin" />
              <IconMicrophone v-else class="w-3 h-3" />
              <span>{{ transcribing ? 'Transcribing…' : 'Transcribe with Timestamps' }}</span>
            </button>
            <button class="btn btn-secondary btn-xs" :disabled="busy" @click="downloadSelected">Download</button>
            <button
              v-if="!isBinary(selected)"
              class="btn btn-primary btn-xs"
              :disabled="busy || !dirty"
              @click="saveCurrent"
            >{{ saving ? 'Saving…' : 'Save' }}</button>
          </template>
        </div>

        <div v-if="loadingContent" class="p-6 text-xs text-gray-400 flex items-center gap-2">
          <IconAnimateSpin class="w-4 h-4 animate-spin" /> Loading…
        </div>

        <template v-else-if="selected">
          <!-- Binary previews -->
          <div v-if="isAudio(selected)" class="p-4">
            <audio v-if="previewUrl" :src="previewUrl" controls class="w-full h-10"></audio>
            <p v-else class="text-xs text-gray-400 italic">Audio preview unavailable.</p>
          </div>
          <div v-else-if="isImage(selected)" class="p-4 flex items-center justify-center bg-gray-50 dark:bg-gray-900/40">
            <img v-if="previewUrl" :src="previewUrl" :alt="selected" class="max-h-64 rounded-lg" @error="previewFailed = true">
            <p v-else class="text-xs text-gray-400 italic">Image preview unavailable.</p>
          </div>
          <div v-else-if="isBinary(selected)" class="p-6 text-xs text-gray-500 flex items-center gap-2">
            <IconDocumentText class="w-4 h-4" /> Binary asset — use Download to fetch it.
          </div>
          <!-- Text editor -->
          <div v-else class="flex-1 min-h-[240px]">
            <CodeMirrorComponent
              :model-value="draftContent"
              :language="languageFor(selected)"
              :read-only="false"
              @update:model-value="onEditorInput"
            />
          </div>
        </template>

        <div v-else class="p-6 text-xs text-gray-400 italic">Pick a file on the left to view or edit it.</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';
import { useVoicesStore } from '../../stores/voices';
import apiClient from '../../services/api';
import CodeMirrorComponent from '../ui/CodeMirrorComponent/index.vue';
import IconArrowUpTray from '../../assets/icons/IconArrowUpTray.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconDocumentText from '../../assets/icons/IconDocumentText.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconMicrophone from '../../assets/icons/IconMicrophone.vue';

const props = defineProps({
  /** Backing discussion / visualizer project id. */
  discussionId: { type: String, default: null },
  /** Files (latest artefact per title), newest first. */
  files: { type: Array, default: () => [] },
});
const emit = defineEmits(['download-bundle', 'play-html', 'transcribe-audio']);

const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();
const voicesStore = useVoicesStore();

const uploadInput = ref(null);
const selected = ref('');
const draftContent = ref('');
const savedContent = ref('');
const loadingContent = ref(false);
const saving = ref(false);
const busy = ref(false);
const transcribing = ref(false);
const previewUrl = ref(null);
const previewFailed = ref(false);

const dirty = computed(() => draftContent.value !== savedContent.value);

const AUDIO_EXT = ['wav', 'mp3', 'ogg', 'm4a', 'webm', 'flac', 'aac'];
const IMAGE_EXT = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp'];

function extOf(name) {
  const m = /\.([A-Za-z0-9]+)$/.exec(name || '');
  return m ? m[1].toLowerCase() : '';
}
const isAudio = (name) => AUDIO_EXT.includes(extOf(name));
const isImage = (name) => IMAGE_EXT.includes(extOf(name)) && extOf(name) !== 'svg';
const isHtml = (name) => ['html', 'htm'].includes(extOf(name));
const isBinary = (name) => isAudio(name) || isImage(name);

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

function languageFor(name) {
  const ext = extOf(name);
  const map = { html: 'html', htm: 'html', js: 'javascript', ts: 'javascript', json: 'json', md: 'markdown', css: 'css', py: 'python', xml: 'xml', svg: 'svg' };
  return map[ext] || 'markdown';
}

function isDirty(title) {
  return title === selected.value && dirty.value;
}

function resetPreview() {
  if (previewUrl.value) {
    try { URL.revokeObjectURL(previewUrl.value); } catch (_) { /* noop */ }
  }
  previewUrl.value = null;
  previewFailed.value = false;
}

async function selectFile(title) {
  if (!title || !props.discussionId) return;
  if (selected.value && selected.value !== title && dirty.value) {
    const ok = await uiStore.showConfirmation({
      title: 'Discard unsaved changes?',
      message: `"${selected.value}" has unsaved edits.`,
      confirmText: 'Discard',
      danger: true,
    });
    if (!ok) return;
  }
  selected.value = title;
  draftContent.value = '';
  savedContent.value = '';
  resetPreview();
  loadingContent.value = true;
  try {
    const raw = await discussionsStore.fetchArtefactContent({
      discussionId: props.discussionId,
      artefactTitle: title,
      strategy: 'raw',
    });
    if (isBinary(title)) {
      // Binary artefacts: fetch a blob URL for inline preview.
      await buildPreviewUrl(title);
      savedContent.value = '';
      draftContent.value = '';
    } else {
      const text = typeof raw === 'string' ? raw : (raw == null ? '' : JSON.stringify(raw, null, 2));
      draftContent.value = text;
      savedContent.value = text;
    }
  } catch (e) {
    console.warn('Could not load file content:', e);
    uiStore.addNotification(`Could not open "${title}".`, 'error');
  } finally {
    loadingContent.value = false;
  }
}

async function buildPreviewUrl(title) {
  if (!props.discussionId) return;
  const encoded = encodeURIComponent(title);
  const response = await apiClient.get(
    `/api/discussions/${props.discussionId}/artefacts/${encoded}/download`,
    { responseType: 'blob' }
  );
  previewUrl.value = URL.createObjectURL(response.data);
}

function onEditorInput(value) {
  draftContent.value = value;
}

async function saveCurrent() {
  if (!selected.value || !dirty.value || !props.discussionId) return;
  saving.value = true;
  try {
    const current = props.files.find(f => f.title === selected.value);
    await discussionsStore.updateArtefact({
      discussionId: props.discussionId,
      artefactTitle: selected.value,
      newContent: draftContent.value,
      version: current?.version,
      updateInPlace: true,
    });
    savedContent.value = draftContent.value;
    uiStore.addNotification(`Saved "${selected.value}".`, 'success');
  } catch (e) {
    console.warn('Could not save file:', e);
    uiStore.addNotification(`Failed to save "${selected.value}".`, 'error');
  } finally {
    saving.value = false;
  }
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
    if (selected.value === title) {
      selected.value = '';
      draftContent.value = '';
      savedContent.value = '';
      resetPreview();
    }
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
    await selectFile(title);
  } catch (e) {
    console.warn('Could not create file:', e);
    uiStore.addNotification(`Failed to create "${title}".`, 'error');
  } finally {
    busy.value = false;
  }
}

async function downloadSelected() {
  if (!props.discussionId || !selected.value) return;
  const encoded = encodeURIComponent(selected.value);
  try {
    const response = await apiClient.get(
      `/api/discussions/${props.discussionId}/artefacts/${encoded}/download`,
      { responseType: 'blob' }
    );
    const blobUrl = URL.createObjectURL(response.data);
    const link = document.createElement('a');
    link.href = blobUrl;
    link.download = selected.value;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(blobUrl);
  } catch (e) {
    console.warn('Download failed:', e);
    uiStore.addNotification('Failed to download the file.', 'error');
  }
}

function playSelected() {
  if (!selected.value) return;
  emit('play-html', selected.value);
}

/**
 * Ask the parent (TextVisualizer) to transcribe the currently selected audio
 * file with timestamps. The parent owns the STT pipeline + artefact persistence,
 * so we only resolve the selection here and keep the button in a busy state
 * until the parent signals completion via the `transcribe-audio` promise.
 */
async function transcribeSelected() {
  if (!selected.value || !isAudio(selected.value) || transcribing.value) return;
  transcribing.value = true;
  try {
    // Emit a title; the promise resolves when the parent finishes the run.
    const result = await new Promise((resolve) => {
      emit('transcribe-audio', { title: selected.value, resolve });
    });
    if (result && result.transcriptTitle) {
      // Surface the freshly generated transcript so the user sees the result.
      await selectFile(result.transcriptTitle);
    }
  } catch (e) {
    console.warn('Could not transcribe audio file:', e);
  } finally {
    transcribing.value = false;
  }
}


// Keep the selection valid when the file list changes (e.g. a new build).
watch(
  () => props.files,
  (list) => {
    if (selected.value && !list.some(f => f.title === selected.value)) {
      selected.value = '';
      draftContent.value = '';
      savedContent.value = '';
      resetPreview();
    }
    if (!selected.value && list.length) {
      const preferred = list.find(f => isHtml(f.title)) || list[0];
      if (preferred) selectFile(preferred.title);
    }
  },
  { immediate: true }
);

watch(
  () => props.discussionId,
  () => {
    selected.value = '';
    draftContent.value = '';
    savedContent.value = '';
    resetPreview();
  }
);
</script>

<style scoped>
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { background: #cbd5e1; border-radius: 9999px; }
</style>

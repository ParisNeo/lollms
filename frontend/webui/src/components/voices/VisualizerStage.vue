
<template>
  <div class="h-full min-h-0 min-w-0 flex flex-col overflow-hidden bg-white dark:bg-gray-900">
    <!-- Stage toolbar -->
    <div class="flex items-center gap-2 px-4 py-2.5 border-b border-gray-200 dark:border-gray-800 shrink-0">
      <span class="text-[11px] font-mono text-gray-600 dark:text-gray-300 truncate flex-1" :title="selected || ''">
        {{ selected || 'No file selected' }}
      </span>

      <template v-if="selected">
        <!-- HTML: live stage -->
        <template v-if="isHtml(selected)">
          <button
            class="btn btn-primary btn-xs flex items-center gap-1.5"
            :disabled="!serveUrl"
            title="Run the visualizer in the stage"
            @click="emit('play')"
          >
            <IconPlayCircle class="w-3.5 h-3.5" />
            <span>Play</span>
          </button>
          <button
            class="btn btn-secondary btn-xs flex items-center gap-1.5"
            :disabled="!serveUrl || exportBusy"
            title="Record the animation and its audio into a video file"
            @click="emit('export-video')"
          >
            <IconAnimateSpin v-if="exportBusy" class="w-3.5 h-3.5 animate-spin" />
            <IconArrowDownTray v-else class="w-3.5 h-3.5" />
            <span>{{ exportBusy ? 'Recording…' : 'Export Video' }}</span>
          </button>
        </template>

        <!-- Audio: transcribe -->
        <button
          v-if="isAudio(selected)"
          class="btn btn-primary btn-xs flex items-center gap-1"
          :disabled="transcribing"
          title="Transcribe this audio file with timestamps"
          @click="emit('transcribe-audio', selected)"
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

    <!-- Stage body: fills ALL remaining height -->
    <div class="flex-1 min-h-0 min-w-0 relative">
      <div v-if="loadingContent" class="absolute inset-0 flex items-center justify-center text-xs text-gray-400 gap-2">
        <IconAnimateSpin class="w-4 h-4 animate-spin" /> Loading…
      </div>

      <template v-else-if="selected">
        <!-- HTML: live visualizer, full-bleed -->
        <iframe
          v-if="isHtml(selected)"
          ref="stageIframe"
          :key="serveUrl"
          :src="serveUrl"
          class="w-full h-full bg-black"
          style="border: 0;"
          title="Visualizer stage"
          allow="autoplay; fullscreen"
        ></iframe>

        <!-- Audio preview -->
        <div v-else-if="isAudio(selected)" class="h-full w-full flex items-center justify-center p-8 bg-gray-50 dark:bg-gray-950">
          <div class="w-full max-w-2xl space-y-3">
            <audio v-if="previewUrl" :src="previewUrl" controls class="w-full"></audio>
            <p v-else class="text-xs text-gray-400 italic text-center">Audio preview unavailable.</p>
          </div>
        </div>

        <!-- Image preview -->
        <div v-else-if="isImage(selected)" class="h-full w-full flex items-center justify-center p-6 bg-gray-50 dark:bg-gray-950 overflow-auto">
          <img v-if="previewUrl" :src="previewUrl" :alt="selected" class="max-w-full max-h-full object-contain rounded-lg" @error="previewFailed = true">
          <p v-else class="text-xs text-gray-400 italic">Image preview unavailable.</p>
        </div>

        <!-- Binary -->
        <div v-else-if="isBinary(selected)" class="h-full w-full flex items-center justify-center text-xs text-gray-500 gap-2">
          <IconDocumentText class="w-4 h-4" /> Binary asset — use Download to fetch it.
        </div>

        <!-- Text editor: fills the stage -->
        <div v-else class="h-full w-full overflow-hidden">
          <CodeMirrorComponent
            :model-value="draftContent"
            :language="languageFor(selected)"
            :read-only="false"
            @update:model-value="onEditorInput"
          />
        </div>
      </template>

      <div v-else class="absolute inset-0 flex items-center justify-center text-xs text-gray-400 italic">
        Pick a file on the left to view or edit it.
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, nextTick } from 'vue';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';
import apiClient from '../../services/api';
import CodeMirrorComponent from '../ui/CodeMirrorComponent/index.vue';
import IconPlayCircle from '../../assets/icons/IconPlayCircle.vue';
import IconArrowDownTray from '../../assets/icons/IconArrowDownTray.vue';
import IconMicrophone from '../../assets/icons/IconMicrophone.vue';
import IconDocumentText from '../../assets/icons/IconDocumentText.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

const props = defineProps({
  /** Backing discussion / visualizer project id. */
  discussionId: { type: String, default: null },
  /** Latest artefact for the selected title (used for versioning on save). */
  file: { type: Object, default: null },
  /** File title currently opened. */
  selected: { type: String, default: '' },
  /** serve_html URL for an HTML file (built by the parent). */
  serveUrl: { type: String, default: '' },
  /** Whether a video export is running (disables the button). */
  exportBusy: { type: Boolean, default: false },
  transcribing: { type: Boolean, default: false },
});
const emit = defineEmits(['play', 'export-video', 'transcribe-audio', 'updated']);

const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();

const stageIframe = ref(null);
const draftContent = ref('');
const savedContent = ref('');
const loadingContent = ref(false);
const saving = ref(false);
const busy = ref(false);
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

function languageFor(name) {
  const ext = extOf(name);
  const map = { html: 'html', htm: 'html', js: 'javascript', ts: 'javascript', json: 'json', md: 'markdown', css: 'css', py: 'python', xml: 'xml', svg: 'svg' };
  return map[ext] || 'markdown';
}

function resetPreview() {
  if (previewUrl.value) {
    try { URL.revokeObjectURL(previewUrl.value); } catch (_) { /* noop */ }
  }
  previewUrl.value = null;
  previewFailed.value = false;
}

async function loadSelected(title) {
  if (!title || !props.discussionId) {
    draftContent.value = '';
    savedContent.value = '';
    resetPreview();
    return;
  }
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
  if (!props.selected || !dirty.value || !props.discussionId) return;
  saving.value = true;
  try {
    await discussionsStore.updateArtefact({
      discussionId: props.discussionId,
      artefactTitle: props.selected,
      newContent: draftContent.value,
      version: props.file?.version,
      updateInPlace: true,
    });
    savedContent.value = draftContent.value;
    uiStore.addNotification(`Saved "${props.selected}".`, 'success');
    emit('updated');
  } catch (e) {
    console.warn('Could not save file:', e);
    uiStore.addNotification(`Failed to save "${props.selected}".`, 'error');
  } finally {
    saving.value = false;
  }
}

async function downloadSelected() {
  if (!props.discussionId || !props.selected) return;
  const encoded = encodeURIComponent(props.selected);
  try {
    const response = await apiClient.get(
      `/api/discussions/${props.discussionId}/artefacts/${encoded}/download`,
      { responseType: 'blob' }
    );
    const blobUrl = URL.createObjectURL(response.data);
    const link = document.createElement('a');
    link.href = blobUrl;
    link.download = props.selected;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(blobUrl);
  } catch (e) {
    console.warn('Download failed:', e);
    uiStore.addNotification('Failed to download the file.', 'error');
  }
}

watch(
  () => [props.selected, props.discussionId],
  ([title]) => { loadSelected(title); },
  { immediate: true }
);

/** Live stage iframe (for video export / play). */
async function getStageIframe() {
  await nextTick();
  return stageIframe.value;
}

defineExpose({ stageIframe, getStageIframe, isDirty: () => dirty.value });
</script>

<style scoped>
@reference "tailwindcss";
.btn { @apply inline-flex items-center justify-center font-semibold rounded-lg transition-colors; }
</style>

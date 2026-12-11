
<script setup>
/**
 * Folder-tree editor for a personality skill or toolset bundle.
 *
 * A bundle is a folder (``skills/<slug>/`` or ``tools/<slug>/``) holding an
 * entry file (``SKILL.md`` / ``TOOLS.py``) plus arbitrary sub-files such as
 * ``references/*.md`` or ``scripts/*.py``. This component renders the bundle
 * tree, lets the user select a file, edit it in CodeMirror and add/delete
 * files (or the whole bundle) through the studio asset endpoints.
 */
import { ref, computed, watch } from 'vue';
import CodeMirrorEditor from '@/components/ui/CodeMirrorComponent/index.vue';
import apiClient from '@/services/api';
import { useUiStore } from '@/stores/ui';

import IconChevronRight from '@/assets/icons/IconChevronRight.vue';
import IconChevronDown from '@/assets/icons/IconChevronDown.vue';
import IconFolder from '@/assets/icons/IconFolder.vue';
import IconFileText from '@/assets/icons/IconFileText.vue';
import IconCode from '@/assets/icons/IconCode.vue';
import IconPlus from '@/assets/icons/IconPlus.vue';
import IconTrash from '@/assets/icons/IconTrash.vue';
import IconCheckCircle from '@/assets/icons/IconCheckCircle.vue';
import IconAnimateSpin from '@/assets/icons/IconAnimateSpin.vue';

const props = defineProps({
  /** 'skills' or 'tools'. */
  kind: { type: String, required: true },
  /** Handbag scope: 'personal' | 'global' | 'shared'. */
  scope: { type: String, required: true },
  /** Handbag folder name. */
  handbagName: { type: String, required: true },
  /** Owner id when the handbag is shared. */
  ownerId: { type: [Number, String], default: null },
  /** Bundle name (folder or legacy file name). */
  bundleName: { type: String, required: true },
  /** Whether the caller may mutate this bundle. */
  canEdit: { type: Boolean, default: false },
});

const emit = defineEmits(['deleted', 'bundle-loaded']);

const uiStore = useUiStore();

const bundle = ref(null);
const isLoadingTree = ref(false);
const selectedPath = ref(null);
const fileContent = ref('');
const savedContent = ref('');
const isSavingFile = ref(false);
const expanded = ref({});
const isCreatingFile = ref(false);
const newFileInput = ref('');

const entryName = computed(() => (props.kind === 'skills' ? 'SKILL.md' : 'TOOLS.py'));

/** Build a request descriptor for a bundle sub-resource. */
function assetRequest(suffix = '', extraParams = {}) {
  const base = `/api/personalities/studio/handbags/${props.scope}/${encodeURIComponent(props.handbagName)}/${props.kind}/${encodeURIComponent(props.bundleName)}`;
  const params = { ...extraParams };
  if (props.scope === 'shared' && props.ownerId != null) params.owner_id = props.ownerId;
  return { url: `${base}${suffix}`, params };
}

function describeError(error) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string' && detail) return detail;
  return error?.message || 'Request failed.';
}

const selectedFile = computed(() => findNode(bundle.value?.tree || [], selectedPath.value));
const isDirty = computed(() => fileContent.value !== savedContent.value);
const editorLanguage = computed(() => {
  const name = (selectedFile.value?.name || '').toLowerCase();
  if (name.endsWith('.py')) return 'python';
  if (name.endsWith('.json')) return 'json';
  if (name.endsWith('.html') || name.endsWith('.htm')) return 'html';
  if (name.endsWith('.svg')) return 'svg';
  return 'markdown';
});
const readOnly = computed(() => !props.canEdit || !selectedFile.value?.editable);

function findNode(nodes, path) {
  for (const node of nodes) {
    if (node.path === path) return node;
    if (node.type === 'dir' && node.children) {
      const hit = findNode(node.children, path);
      if (hit) return hit;
    }
  }
  return null;
}

function toggleDir(path) {
  expanded.value = { ...expanded.value, [path]: !expanded.value[path] };
}

function fileIcon(name) {
  return /\.py$/i.test(name) ? IconCode : IconFileText;
}

async function loadTree({ keepSelection = true } = {}) {
  isLoadingTree.value = true;
  try {
    const { url, params } = assetRequest('');
    const response = await apiClient.get(url, { params });
    bundle.value = response.data;
    emit('bundle-loaded', response.data);
    expanded.value = { ...expanded.value, references: true, scripts: true };
    if (!keepSelection || !selectedPath.value || !findNode(bundle.value.tree || [], selectedPath.value)) {
      const fallback = (bundle.value.tree || []).find((n) => n.type === 'file');
      if (fallback) await selectFile(fallback.path, { force: true });
    }
  } catch (error) {
    uiStore.addNotification(describeError(error), 'error');
    bundle.value = null;
  } finally {
    isLoadingTree.value = false;
  }
}

async function selectFile(path, { force = false } = {}) {
  if (!force && path === selectedPath.value) return;
  if (!force && isDirty.value && !window.confirm('Discard unsaved changes in the current file?')) return;
  try {
    const { url, params } = assetRequest('/file', { path });
    const response = await apiClient.get(url, { params });
    selectedPath.value = path;
    fileContent.value = response.data.content ?? '';
    savedContent.value = fileContent.value;
  } catch (error) {
    uiStore.addNotification(describeError(error), 'error');
  }
}

async function saveFile() {
  if (!selectedPath.value || readOnly.value) return;
  isSavingFile.value = true;
  try {
    const { url, params } = assetRequest('/file');
    await apiClient.put(url, { path: selectedPath.value, content: fileContent.value }, { params });
    savedContent.value = fileContent.value;
    uiStore.addNotification('File saved.', 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error), 'error');
  } finally {
    isSavingFile.value = false;
  }
}

function startCreateFile() {
  if (!props.canEdit) return;
  isCreatingFile.value = true;
  newFileInput.value = props.kind === 'skills' ? 'references/notes.md' : 'helpers/utils.py';
}

async function confirmCreateFile() {
  const raw = (newFileInput.value || '').trim();
  if (!raw) return;
  try {
    const { url, params } = assetRequest('/file');
    await apiClient.put(url, { path: raw, content: '' }, { params });
    isCreatingFile.value = false;
    newFileInput.value = '';
    await loadTree();
    await selectFile(raw, { force: true });
    uiStore.addNotification('File created.', 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error), 'error');
  }
}

async function deleteFile(node) {
  if (!props.canEdit || !node) return;
  if (!window.confirm(`Delete "${node.path}"?`)) return;
  try {
    const { url, params } = assetRequest('/file', { path: node.path });
    await apiClient.delete(url, { params });
    if (selectedPath.value === node.path) {
      selectedPath.value = null;
      fileContent.value = '';
      savedContent.value = '';
    }
    await loadTree();
    uiStore.addNotification('File deleted.', 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error), 'error');
  }
}

async function deleteBundle() {
  if (!props.canEdit) return;
  if (!window.confirm(`Delete this ${props.kind === 'skills' ? 'skill' : 'toolset'} entirely?`)) return;
  try {
    const { url, params } = assetRequest('');
    await apiClient.delete(url, { params });
    emit('deleted');
  } catch (error) {
    uiStore.addNotification(describeError(error), 'error');
  }
}

function flatten(nodes, depth = 0, acc = []) {
  for (const node of nodes) {
    acc.push({ node, depth });
    if (node.type === 'dir' && expanded.value[node.path] && node.children) {
      flatten(node.children, depth + 1, acc);
    }
  }
  return acc;
}

const flatNodes = computed(() => flatten(bundle.value?.tree || []));

watch(() => [props.scope, props.handbagName, props.bundleName, props.kind], () => {
  selectedPath.value = null;
  fileContent.value = '';
  savedContent.value = '';
  loadTree({ keepSelection: false });
}, { immediate: true });
</script>

<template>
  <div class="flex flex-1 min-w-0 min-h-0">
    <!-- File tree -->
    <div class="w-52 shrink-0 border-r border-gray-200 dark:border-gray-800 flex flex-col bg-gray-50 dark:bg-gray-800/30 min-h-0">
      <div class="p-2 border-b border-gray-200 dark:border-gray-800 flex items-center justify-between gap-2">
        <span class="text-[10px] font-bold uppercase tracking-wider text-gray-500 truncate" :title="bundleName">{{ bundleName }}</span>
        <div class="flex items-center gap-1">
          <button v-if="canEdit" @click="startCreateFile" class="p-1 text-gray-500 hover:text-blue-600 dark:hover:text-blue-400" title="Add file"><IconPlus class="w-4 h-4" /></button>
          <button v-if="canEdit" @click="deleteBundle" class="p-1 text-gray-400 hover:text-red-500" title="Delete bundle"><IconTrash class="w-3.5 h-3.5" /></button>
        </div>
      </div>
      <div class="flex-1 overflow-y-auto p-1 min-h-0">
        <div v-if="isLoadingTree" class="p-3 text-center text-xs text-gray-500"><IconAnimateSpin class="w-4 h-4 animate-spin mx-auto" /></div>
        <template v-else-if="flatNodes.length">
          <div
            v-for="{ node, depth } in flatNodes"
            :key="node.path"
            class="group flex items-center gap-1 rounded-md pr-1 cursor-pointer text-xs"
            :class="selectedPath === node.path ? 'bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 font-medium' : 'hover:bg-gray-200 dark:hover:bg-gray-700'"
            :style="{ paddingLeft: `${depth * 10 + 4}px` }"
            @click="node.type === 'dir' ? toggleDir(node.path) : selectFile(node.path)"
          >
            <component :is="expanded[node.path] ? IconChevronDown : IconChevronRight" v-if="node.type === 'dir'" class="w-3 h-3 shrink-0 opacity-60" />
            <IconFolder v-if="node.type === 'dir'" class="w-3.5 h-3.5 shrink-0 text-amber-500" />
            <component :is="fileIcon(node.name)" v-else class="w-3.5 h-3.5 shrink-0 text-gray-400" />
            <span class="truncate flex-1 py-1">{{ node.name }}</span>
            <span v-if="node.name === entryName" class="text-[8px] font-bold uppercase text-emerald-600 dark:text-emerald-400">entry</span>
            <button v-if="canEdit && node.type === 'file' && node.name !== entryName" @click.stop="deleteFile(node)" class="opacity-0 group-hover:opacity-100 p-0.5 text-gray-400 hover:text-red-500 shrink-0" title="Delete file"><IconTrash class="w-3 h-3" /></button>
          </div>
        </template>
        <p v-else class="p-3 text-xs text-gray-400 italic">Empty bundle.</p>
      </div>
      <div v-if="isCreatingFile" class="p-2 border-t border-gray-200 dark:border-gray-800 space-y-1.5">
        <input v-model="newFileInput" @keyup.enter="confirmCreateFile" placeholder="references/notes.md" class="input-field text-xs px-2 py-1 h-7 w-full" />
        <div class="flex gap-1">
          <button @click="confirmCreateFile" class="btn btn-primary btn-sm text-[11px] flex-1 justify-center">Add</button>
          <button @click="isCreatingFile = false" class="btn btn-secondary btn-sm text-[11px] flex-1 justify-center">Cancel</button>
        </div>
      </div>
    </div>

    <!-- File editor -->
    <section class="flex-1 flex flex-col min-w-0 min-h-0">
      <div class="shrink-0 px-3 py-1.5 border-b border-gray-200 dark:border-gray-800 flex items-center justify-between gap-2">
        <span class="text-xs font-mono text-gray-600 dark:text-gray-300 truncate">{{ selectedPath || 'Select a file' }}</span>
        <button
          v-if="selectedPath && selectedFile?.editable"
          @click="saveFile"
          :disabled="isSavingFile || !isDirty || readOnly"
          class="btn btn-primary btn-sm text-xs shrink-0"
        >
          <IconCheckCircle class="w-4 h-4 mr-1" /> {{ isDirty ? 'Save' : 'Saved' }}
        </button>
      </div>
      <div v-if="selectedPath" class="flex-1 relative min-h-0">
        <CodeMirrorEditor v-model="fileContent" :language="editorLanguage" class="absolute inset-0" :read-only="readOnly" />
      </div>
      <div v-else class="flex-1 flex items-center justify-center text-xs text-gray-400">
        Select a file from the tree to view or edit it.
      </div>
    </section>
  </div>
</template>
</｜DSML｜ parameter>
</｜DSML｜ invoke>
</｜DSML｜ calls>

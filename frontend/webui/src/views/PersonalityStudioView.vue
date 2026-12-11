
<script setup>
import { ref, computed, onMounted, watch, markRaw } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import PageViewLayout from '../components/layout/PageViewLayout.vue';
import PersonalityEditorModal from '@/components/modals/PersonalityEditorModal.vue';
import SharePersonalityModal from '@/components/modals/SharePersonalityModal.vue';
import PersonalityAssetTree from '@/components/studio/PersonalityAssetTree.vue';
import CodeMirrorEditor from '@/components/ui/CodeMirrorComponent/index.vue';
import apiClient from '@/services/api';
import { useUiStore } from '@/stores/ui';
import { useAuthStore } from '@/stores/auth';
import { useDataStore } from '@/stores/data';
import useEventBus from '@/services/eventBus';
import { useSettingsPolicy } from '@/composables/useSettingsPolicy';

import IconUserCircle from '../assets/icons/IconUserCircle.vue';
import IconCheckCircle from '../assets/icons/IconCheckCircle.vue';
import IconDataZone from '../assets/icons/IconDataZone.vue';
import IconSparkles from '../assets/icons/IconSparkles.vue';
import IconAnimateSpin from '../assets/icons/IconAnimateSpin.vue';
import IconShare from '../assets/icons/IconShare.vue';
import IconPlus from '../assets/icons/IconPlus.vue';
import IconTrash from '../assets/icons/IconTrash.vue';
import IconFolder from '../assets/icons/IconFolder.vue';
import IconCode from '../assets/icons/IconCode.vue';
import IconPencil from '../assets/icons/IconPencil.vue';

const route = useRoute();
const router = useRouter();
const uiStore = useUiStore();
const authStore = useAuthStore();
const dataStore = useDataStore();
const { emit } = useEventBus();
const titleIcon = markRaw(IconUserCircle);

const { isLocked } = useSettingsPolicy();
const ALLOW_USER_SKILLS_KEY = 'personality_skills_editable';
const hasGlobalAdminRights = computed(() => Boolean(authStore.user?.is_admin));
const allowUserSkills = computed(() => hasGlobalAdminRights.value || !isLocked(ALLOW_USER_SKILLS_KEY));
// Tools execute arbitrary Python, so creating/editing toolsets is admin-only,
// independent of any capability toggle. Skills remain user-editable.
const allowUserTools = computed(() => hasGlobalAdminRights.value);

const catalog = ref({ global: [], personal: [], shared: [] });
const catalogSearch = ref('');
const catalogFilter = ref('all');
const activePreference = ref(null);
const isLoading = ref(true);
const loadError = ref(null);

const selectedHandbag = ref(null);
const isLoadingDetail = ref(false);
const detail = ref(null);
const activeTab = ref('SOUL');
const tabs = ['SOUL', 'Skills', 'Tools', 'Databases', 'Metadata'];

const soulBuffer = ref('');
const savedSoul = ref('');
const isSavingContent = ref(false);

// Bundle (skill/toolset) selection state for the tree editor.
const activeBundleName = ref(null);
// Bumped whenever a bundle is created/selected so the tree editor remounts and
// (re)loads its entry file deterministically (auto-opens SKILL.md / TOOLS.py).
const bundleReloadKey = ref(0);
const bundles = ref([]);
const isLoadingBundles = ref(false);

const metaForm = ref({
  display_name: '',
  description: '',
  author: '',
  category: '',
  icon_base64: null,
});

const aiPrompt = ref('');
const isGenerating = ref(false);
const showCopilot = ref(true);
const isGeneratingIcon = ref(false);
const isTtiAvailable = computed(() => Boolean((dataStore.availableTtiModels?.length || 0) > 0));

const showEditor = ref(false);
const editorHandbag = ref(null);
const showShareModal = ref(false);
const shareHandbagName = ref(null);
const shareOwner = ref(null);

const showLibraryPicker = ref(false);
const librarySkills = ref([]);
const isLoadingLibrary = ref(false);
const selectedLibrarySkill = ref(null);

// Internal name-entry modal for creating/renaming a skill/toolset bundle
// (replaces the jarring browser window.prompt).
const bundleNameModal = ref({ open: false, mode: 'create', kind: 'skills', target: null, value: '', title: '', label: '' });

const editorContent = computed({
  get() {
    if (activeTab.value === 'SOUL') return soulBuffer.value;
    return '';
  },
  set(value) {
    if (activeTab.value === 'SOUL') soulBuffer.value = value;
  },
});

const activeResource = computed(() => {
  if (activeTab.value === 'SOUL') {
    return {
      type: 'soul',
      label: 'Soul',
      content: soulBuffer.value,
      generateEndpoint: '/api/personalities/studio/generate_soul',
      hint: 'Define the personality, tone, expertise, and behavioral boundaries.',
    };
  }
  return null;
});

const activeResourceActionLabel = computed(() => {
  const resource = activeResource.value;
  if (!resource) return 'No AI target';
  return resource.content.trim() ? `Update ${resource.label} with AI` : `Create ${resource.label} with AI`;
});

const canEdit = (item) => Boolean(item) && (
  item.scope === 'personal' || (item.scope === 'global' && hasGlobalAdminRights.value)
);

function canEditSkills(item) {
  return canEdit(item) && allowUserSkills.value;
}

function canEditTools(item) {
  return canEdit(item) && allowUserTools.value;
}

/** Whether the currently active bundle (skill/toolset) can be mutated. */
const canEditActiveBundle = computed(() => {
  if (activeTab.value === 'Skills') return canEditSkills(selectedHandbag.value);
  if (activeTab.value === 'Tools') return canEditTools(selectedHandbag.value);
  return false;
});

/** Whether the bundle list exposes per-entry rename/delete actions. */
const canMutateBundles = computed(() => canEditActiveBundle.value);

const canEditActiveResource = computed(() => {
  if (activeTab.value === 'SOUL') return canEdit(selectedHandbag.value);
  return false;
});

const identityDirty = computed(() => {
  if (!detail.value) return false;
  return (
    (metaForm.value.display_name || '') !== (detail.value.name || '') ||
    (metaForm.value.description || '') !== (detail.value.description || '') ||
    (metaForm.value.author || '') !== (detail.value.author || '') ||
    (metaForm.value.category || '') !== (detail.value.category || '') ||
    (metaForm.value.icon_base64 || null) !== (detail.value.icon || null)
  );
});
const soulDirty = computed(() => soulBuffer.value !== savedSoul.value);
const hasUnsavedChanges = computed(() => identityDirty.value || soulDirty.value);

const allCatalogItems = computed(() => [
  ...catalog.value.personal,
  ...catalog.value.global,
  ...catalog.value.shared,
]);

const catalogSections = computed(() => {
  const query = catalogSearch.value.trim().toLowerCase();
  const scopes = catalogFilter.value === 'all'
    ? ['personal', 'global', 'shared']
    : [catalogFilter.value];
  const labels = { personal: 'My Personalities', global: 'Global', shared: 'Shared with Me' };
  return scopes.map((scope) => ({
    scope,
    label: labels[scope],
    items: catalog.value[scope].filter((item) => {
      if (!query) return true;
      return [item.name, item.handbag_name, item.description, item.author, item.category]
        .some((value) => String(value || '').toLowerCase().includes(query));
    }),
  })).filter((section) => section.items.length > 0);
});

const visibleCatalogCount = computed(() => catalogSections.value.reduce((total, section) => total + section.items.length, 0));

function itemKey(item) {
  if (!item) return '';
  return `${item.scope}:${item.owner_id ?? ''}:${item.handbag_name}`;
}

function isSameHandbag(left, right) {
  return Boolean(left && right) && itemKey(left) === itemKey(right);
}

function isActive(item) {
  if (!activePreference.value || !item) return false;
  return activePreference.value.scope === item.scope &&
    activePreference.value.handbag_name === item.handbag_name &&
    (item.scope !== 'shared' || (activePreference.value.owner_id ?? null) === (item.owner_id ?? null));
}

function describeError(error) {
  const detailValue = error?.response?.data?.detail;
  if (typeof detailValue === 'string' && detailValue) return detailValue;
  if (detailValue) return JSON.stringify(detailValue);
  return error?.message || null;
}

function initials(name) {
  const value = String(name || '?').trim();
  if (!value) return '?';
  return value.split(/\s+/).slice(0, 2).map((word) => word[0]).join('').toUpperCase();
}

function hashColor(value) {
  let hash = 0;
  const text = String(value || '');
  for (let index = 0; index < text.length; index += 1) {
    hash = (hash * 31 + text.charCodeAt(index)) >>> 0;
  }
  return `hsl(${hash % 360}, 65%, 45%)`;
}

function detailParams(item, extra = {}) {
  const params = { ...extra };
  if (item?.scope === 'shared' && item.owner_id != null) params.owner_id = item.owner_id;
  return params;
}

function confirmDiscardChanges() {
  return !hasUnsavedChanges.value || window.confirm('Discard unsaved changes and switch personality?');
}

function handbagQuery(item) {
  const query = { scope: item.scope, handbag: item.handbag_name };
  if (item.scope === 'shared' && item.owner_id != null) query.owner = String(item.owner_id);
  return query;
}

function itemFromRoute() {
  if (!route.query.handbag) return null;
  return allCatalogItems.value.find((item) =>
    item.scope === route.query.scope &&
    item.handbag_name === route.query.handbag &&
    (item.scope !== 'shared' || String(item.owner_id ?? '') === String(route.query.owner ?? ''))
  ) || null;
}

function notifyCatalogChanged() {
  window.dispatchEvent(new CustomEvent('lollms:personalities-changed'));
}

function itemFromSharedPreference() {
  const preference = dataStore.activePersonalityPreference;
  if (!preference?.handbag_name) return null;
  return allCatalogItems.value.find((item) =>
    item.handbag_name === preference.handbag_name &&
    (!preference.scope || item.scope === preference.scope) &&
    (preference.scope !== 'shared' || (preference.owner_id ?? null) === (item.owner_id ?? null))
  ) || null;
}

watch(
  () => dataStore.activePersonalityPreference,
  (preference) => {
    activePreference.value = preference || null;
    if (!preference?.handbag_name) return;
    const item = itemFromSharedPreference();
    if (item && !isSameHandbag(item, selectedHandbag.value)) fetchHandbagDetail(item);
  },
  { deep: true, immediate: true, flush: 'sync' }
);

async function fetchCatalog() {
  isLoading.value = true;
  loadError.value = null;
  const [catalogResult, preferenceResult] = await Promise.allSettled([
    apiClient.get('/api/personalities/catalog'),
    apiClient.get('/api/personalities/preference'),
  ]);

  if (catalogResult.status === 'fulfilled') {
    const raw = catalogResult.value?.data ?? {};
    catalog.value = {
      global: Array.isArray(raw.global) ? raw.global : [],
      personal: Array.isArray(raw.personal) ? raw.personal : [],
      shared: Array.isArray(raw.shared) ? raw.shared : [],
    };
  } else {
    loadError.value = describeError(catalogResult.reason) || 'Failed to load the personality catalog.';
  }

  activePreference.value = preferenceResult.status === 'fulfilled' ? (preferenceResult.value?.data ?? null) : null;
  if (activePreference.value) dataStore.setActivePersonalityPreference(activePreference.value);
  isLoading.value = false;

  const requested = itemFromRoute();
  if (requested) {
    selectedHandbag.value = requested;
    if (!detail.value || !isSameHandbag(requested, selectedHandbag.value)) {
      await fetchHandbagDetail(requested, { force: true });
    } else if (!detail.value) {
      await fetchHandbagDetail(requested, { force: true });
    }
    return;
  }

  if (selectedHandbag.value) {
    const refreshed = allCatalogItems.value.find((item) => isSameHandbag(item, selectedHandbag.value));
    if (refreshed) selectedHandbag.value = refreshed;
    return;
  }

  const target = allCatalogItems.value.find((item) => isActive(item)) ||
    catalog.value.personal[0] || catalog.value.global[0] || catalog.value.shared[0];
  if (target) {
    router.replace({ name: 'PersonalityStudio', query: handbagQuery(target) });
    await fetchHandbagDetail(target, { force: true });
  }
}

async function fetchHandbagDetail(item, { force = false } = {}) {
  if (!item || isLoadingDetail.value) return;
  if (isSameHandbag(item, selectedHandbag.value) && detail.value && !force) return;
  if (!force && !confirmDiscardChanges()) return;

  selectedHandbag.value = item;
  isLoadingDetail.value = true;
  detail.value = null;
  soulBuffer.value = '';
  savedSoul.value = '';
  activeBundleName.value = null;
  bundles.value = [];

  try {
    const response = await apiClient.get(
      `/api/personalities/studio/handbags/${item.scope}/${encodeURIComponent(item.handbag_name)}`,
      { params: detailParams(item) }
    );
    detail.value = response.data;
    activeTab.value = 'SOUL';
    soulBuffer.value = response.data.prompt_text || '';
    savedSoul.value = soulBuffer.value;
    metaForm.value = {
      display_name: response.data.name || '',
      description: response.data.description || '',
      author: response.data.author || '',
      category: response.data.category || '',
      icon_base64: response.data.icon || null,
    };
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Failed to load personality details.', 'error');
    selectedHandbag.value = null;
    detail.value = null;
  } finally {
    isLoadingDetail.value = false;
  }
}

async function refreshDetail() {
  if (!selectedHandbag.value) return;
  try {
    const response = await apiClient.get(
      `/api/personalities/studio/handbags/${selectedHandbag.value.scope}/${encodeURIComponent(selectedHandbag.value.handbag_name)}`,
      { params: detailParams(selectedHandbag.value) }
    );
    detail.value = response.data;
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Failed to refresh details.', 'error');
  }
}

async function selectHandbag(item) {
  const payload = { scope: item.scope, handbag_name: item.handbag_name };
  if (item.scope === 'shared') payload.owner_id = item.owner_id ?? null;
  try {
    await apiClient.put('/api/personalities/preference', payload);
    activePreference.value = payload;
    dataStore.setActivePersonalityPreference(payload);
    emit('personality:changed', {
      ...payload,
      name: item.name || item.handbag_name,
      icon: item.icon || null,
    });
    uiStore.addNotification(`"${item.name}" is now your active personality.`, 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Failed to set the active personality.', 'error');
  }
}

function openCreateEditor() {
  editorHandbag.value = null;
  showEditor.value = true;
}

function closeEditor() {
  showEditor.value = false;
  editorHandbag.value = null;
  if (route.query.create) {
    const query = { ...route.query };
    delete query.create;
    router.replace({ query });
  }
}

async function handleEditorSaved(saved) {
  closeEditor();
  await fetchCatalog();

  const targetScope = saved?.scope || 'personal';
  const targetName = saved?.handbag_name || saved?.name || null;
  const savedItem = targetName
    ? catalog.value[targetScope]?.find((item) => item.handbag_name === targetName)
    : null;

  if (savedItem) {
    await fetchHandbagDetail(savedItem, { force: true });
    router.replace({ name: 'PersonalityStudio', query: handbagQuery(savedItem) });
    notifyCatalogChanged();
    return;
  }

  if (selectedHandbag.value) {
    await refreshDetail();
    return;
  }

  const fallback = allCatalogItems.value.find((item) => isActive(item)) ||
    catalog.value.personal[0] || catalog.value.global[0] || catalog.value.shared[0];
  if (fallback) {
    await fetchHandbagDetail(fallback, { force: true });
    router.replace({ name: 'PersonalityStudio', query: handbagQuery(fallback) });
  }
}

function openShare(item) {
  shareHandbagName.value = item.handbag_name;
  shareOwner.value = item.owner;
  showShareModal.value = true;
}

async function exportHandbag(item) {
  if (!item) return;
  try {
    const response = await apiClient.get(
      `/api/personalities/studio/handbags/${item.scope}/${encodeURIComponent(item.handbag_name)}/export`,
      { params: detailParams(item), responseType: 'blob' }
    );
    const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/zip' }));
    const link = document.createElement('a');
    link.href = url;
    let filename = `personality_${item.handbag_name}.zip`;
    const contentDisposition = response.headers?.['content-disposition'];
    const match = contentDisposition?.match(/filename="?([^"]+)"?/);
    if (match) filename = match[1];
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
    uiStore.addNotification(`"${item.name}" exported.`, 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Export failed.', 'error');
  }
}

async function deleteHandbag(item) {
  if (!item || !window.confirm(`Delete personality "${item.name}"? This cannot be undone.`)) return;
  try {
    await apiClient.delete(
      `/api/personalities/studio/handbags/${item.scope}/${encodeURIComponent(item.handbag_name)}`
    );
    uiStore.addNotification(`"${item.name}" deleted.`, 'success');
    notifyCatalogChanged();
    if (isSameHandbag(selectedHandbag.value, item)) {
      selectedHandbag.value = null;
      detail.value = null;
      soulBuffer.value = '';
      savedSoul.value = '';
      activeBundleName.value = null;
      bundles.value = [];
    }
    await fetchCatalog();
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Delete failed.', 'error');
  }
}

async function handleUploadZip(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  if (!file.name.toLowerCase().endsWith('.zip')) {
    uiStore.addNotification('Only ZIP personality archives are supported.', 'warning');
    return;
  }
  const form = new FormData();
  form.append('file', file);
  try {
    const response = await apiClient.post('/api/personalities/studio/upload', form, {
      params: { scope: 'personal' },
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    const installedName = response?.data?.handbag_name;
    uiStore.addNotification(installedName ? `Personality "${installedName}" imported.` : 'Personality imported.', 'success');
    await fetchCatalog();
    if (installedName) {
      const item = catalog.value.personal.find((handbag) => handbag.handbag_name === installedName);
      if (item) await fetchHandbagDetail(item, { force: true });
    }
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Import failed.', 'error');
  }
}

async function saveSoul() {
  if (!selectedHandbag.value || !canEdit(selectedHandbag.value)) return;
  isSavingContent.value = true;
  try {
    await apiClient.put(
      `/api/personalities/studio/handbags/${selectedHandbag.value.scope}/${encodeURIComponent(selectedHandbag.value.handbag_name)}`,
      { prompt_text: soulBuffer.value }
    );
    savedSoul.value = soulBuffer.value;
    if (detail.value) detail.value.prompt_text = soulBuffer.value;
    uiStore.addNotification('Soul prompt saved.', 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Save failed.', 'error');
  } finally {
    isSavingContent.value = false;
  }
}

// The backend accepts a data URI or bare base64, but sending the bare payload
// keeps the request body small and matches what other editors send.
function stripDataUrl(value) {
  if (typeof value !== 'string' || !value) return value ?? null;
  const comma = value.indexOf(',');
  return value.startsWith('data:') && comma !== -1 ? value.slice(comma + 1) : value;
}

function handleIconUpload(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => { metaForm.value.icon_base64 = reader.result; };
  reader.readAsDataURL(file);
}

async function saveMetadata() {
  if (!selectedHandbag.value || !canEdit(selectedHandbag.value)) return;
  isSavingContent.value = true;
  try {
    await apiClient.put(
      `/api/personalities/studio/handbags/${selectedHandbag.value.scope}/${encodeURIComponent(selectedHandbag.value.handbag_name)}`,
      {
        display_name: metaForm.value.display_name,
        description: metaForm.value.description,
        author: metaForm.value.author,
        category: metaForm.value.category,
        icon_base64: stripDataUrl(metaForm.value.icon_base64),
      }
    );
    await refreshDetail();
    await fetchCatalog();
    notifyCatalogChanged();
    if (isActive(selectedHandbag.value)) {
      const payload = {
        scope: selectedHandbag.value.scope,
        handbag_name: selectedHandbag.value.handbag_name,
        name: metaForm.value.display_name || selectedHandbag.value.name,
        icon: metaForm.value.icon_base64 || detail.value?.icon || null,
      };
      if (selectedHandbag.value.scope === 'shared') payload.owner_id = selectedHandbag.value.owner_id ?? null;
      emit('personality:changed', payload);
    }
    uiStore.addNotification('Personality details saved.', 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Save failed.', 'error');
  } finally {
    isSavingContent.value = false;
  }
}

async function generateIcon() {
  if (!isTtiAvailable.value || isGeneratingIcon.value || !canEdit(selectedHandbag.value)) return;
  isGeneratingIcon.value = true;
  try {
    const name = metaForm.value.display_name || 'AI Assistant';
    const category = metaForm.value.category || 'General';
    const description = metaForm.value.description || '';
    const prompt = `Profile icon/avatar of ${name}, ${category}. ${description}. High quality digital art, centered, portrait.`;
    const response = await apiClient.post('/api/personalities/generate_icon', { prompt });
    const icon = response?.data?.icon_base64;
    if (typeof icon !== 'string' || !icon) throw new Error('Icon endpoint returned an unexpected response.');
    metaForm.value.icon_base64 = icon;
    uiStore.addNotification('Icon generated. Review it and save Metadata to keep it.', 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Icon generation failed.', 'error');
  } finally {
    isGeneratingIcon.value = false;
  }
}

// ---------------------------------------------------------------------------
// Skill / toolset bundle management
// ---------------------------------------------------------------------------

function bundlesEndpoint(kind) {
  return `/api/personalities/studio/handbags/${selectedHandbag.value.scope}/${encodeURIComponent(selectedHandbag.value.handbag_name)}/${kind}`;
}

async function fetchBundles(kind) {
  if (!selectedHandbag.value) return;
  isLoadingBundles.value = true;
  try {
    const response = await apiClient.get(bundlesEndpoint(kind), { params: detailParams(selectedHandbag.value) });
    bundles.value = Array.isArray(response.data?.bundles) ? response.data.bundles : [];
  } catch (error) {
    bundles.value = [];
    uiStore.addNotification(describeError(error) || 'Failed to load bundles.', 'error');
  } finally {
    isLoadingBundles.value = false;
  }
}

/** Reload the bundle list for the active tab and keep/refresh the selection. */
async function reloadActiveBundles() {
  const kind = activeTab.value === 'Skills' ? 'skills' : 'tools';
  await fetchBundles(kind);
  if (activeBundleName.value && !bundles.value.some((bundle) => bundle.name === activeBundleName.value)) {
    activeBundleName.value = null;
  }
}

function selectBundle(bundle) {
  activeBundleName.value = bundle.name;
}

/** Open the internal name modal for creating a skill/toolset bundle. */
function createBundle() {
  const kind = activeTab.value === 'Skills' ? 'skills' : 'tools';
  const label = kind === 'skills' ? 'skill' : 'toolset';
  bundleNameModal.value = {
    open: true,
    mode: 'create',
    kind,
    target: null,
    value: kind === 'skills' ? 'new_skill' : 'new_toolset',
    title: `New ${label}`,
    label: `Name for the new ${label} folder`,
  };
}

async function handleBundleDeleted() {
  uiStore.addNotification('Bundle deleted.', 'success');
  activeBundleName.value = null;
  await reloadActiveBundles();
}

/** Open the internal name modal for renaming a skill/toolset bundle. */
function renameBundle(bundle) {
  if (!canMutateBundles.value) return;
  const kind = activeTab.value === 'Skills' ? 'skills' : 'tools';
  const label = kind === 'skills' ? 'skill' : 'toolset';
  bundleNameModal.value = {
    open: true,
    mode: 'rename',
    kind,
    target: bundle.name,
    value: bundle.name,
    title: `Rename ${label}`,
    label: `New name for "${bundle.name}"`,
  };
}

/** Execute the create/rename action confirmed from the name modal. */
async function submitBundleName() {
  const modal = bundleNameModal.value;
  const name = (modal.value || '').trim();
  if (!name) {
    uiStore.addNotification('A name is required.', 'warning');
    return;
  }
  const kind = modal.kind;
  const label = kind === 'skills' ? 'skill' : 'toolset';
  try {
    if (modal.mode === 'create') {
      const response = await apiClient.post(bundlesEndpoint(kind), { name });
      await reloadActiveBundles();
      activeBundleName.value = response.data?.name || name;
      bundleReloadKey.value += 1;
      uiStore.addNotification(`${label} created - its entry file is ready to edit.`, 'success');
    } else {
      const response = await apiClient.post(`${bundlesEndpoint(kind)}/${encodeURIComponent(modal.target)}/rename`, { new_name: name });
      const finalName = response.data?.name || name;
      await reloadActiveBundles();
      if (activeBundleName.value === modal.target) {
        activeBundleName.value = finalName;
        bundleReloadKey.value += 1;
      }
      uiStore.addNotification(`${label} renamed.`, 'success');
    }
    bundleNameModal.value.open = false;
  } catch (error) {
    uiStore.addNotification(describeError(error) || `${modal.mode === 'create' ? 'Create' : 'Rename'} failed.`, 'error');
  }
}

/** Delete a skill/toolset bundle (removes the entire folder). */
async function deleteBundle(bundle) {
  if (!canMutateBundles.value) return;
  const label = activeTab.value === 'Skills' ? 'skill' : 'toolset';
  if (!window.confirm(`Delete the ${label} "${bundle.name}" and its entire folder? This cannot be undone.`)) return;
  const kind = activeTab.value === 'Skills' ? 'skills' : 'tools';
  try {
    await apiClient.delete(`${bundlesEndpoint(kind)}/${encodeURIComponent(bundle.name)}`, { params: detailParams(selectedHandbag.value) });
    if (activeBundleName.value === bundle.name) activeBundleName.value = null;
    await reloadActiveBundles();
    uiStore.addNotification(`${label} deleted.`, 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Delete failed.', 'error');
  }
}

async function openLibraryPicker() {
  if (!canEditSkills(selectedHandbag.value)) return;
  showLibraryPicker.value = true;
  selectedLibrarySkill.value = null;
  isLoadingLibrary.value = true;
  try {
    const response = await apiClient.get('/api/personalities/studio/skills-library');
    librarySkills.value = Array.isArray(response.data?.skills) ? response.data.skills : [];
  } catch (error) {
    librarySkills.value = [];
    uiStore.addNotification(describeError(error) || 'Could not load the skills library.', 'error');
  } finally {
    isLoadingLibrary.value = false;
  }
}

async function confirmImportFromLibrary() {
  const chosen = selectedLibrarySkill.value;
  if (!chosen || !selectedHandbag.value) return;
  const lookupName = chosen.source === 'db' ? chosen.name : (chosen.stem || chosen.name);
  try {
    await apiClient.post(
      `/api/personalities/studio/handbags/${selectedHandbag.value.scope}/${encodeURIComponent(selectedHandbag.value.handbag_name)}/skills/from-library`,
      { name: lookupName }
    );
    showLibraryPicker.value = false;
    await reloadActiveBundles();
    uiStore.addNotification(`Skill "${chosen.name}" imported.`, 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'Import failed.', 'error');
  }
}

async function applyPromptToActiveResource() {
  const resource = activeResource.value;
  if (!resource || !aiPrompt.value.trim() || isGenerating.value || !canEditActiveResource.value) return;
  isGenerating.value = true;
  try {
    const payload = { prompt: aiPrompt.value };
    if (resource.content.trim()) payload.existing_content = resource.content;
    const response = await apiClient.post(resource.generateEndpoint, payload);
    const raw = response?.data;
    const content = typeof raw === 'string' ? raw : raw?.content;
    if (typeof content !== 'string' || !content) {
      throw new Error('The AI endpoint returned an unexpected response. Verify that a model is configured.');
    }
    soulBuffer.value = content;
    aiPrompt.value = '';
    uiStore.addNotification(`AI drafted the ${resource.label.toLowerCase()}. Review it, then save.`, 'success');
  } catch (error) {
    uiStore.addNotification(describeError(error) || 'AI generation failed.', 'error');
  } finally {
    isGenerating.value = false;
  }
}

watch(activeTab, (newTab) => {
  if (!detail.value) return;
  if (newTab === 'Skills' || newTab === 'Tools') {
    activeBundleName.value = null;
    fetchBundles(newTab === 'Skills' ? 'skills' : 'tools');
  }
});

watch(
  () => [route.query.scope, route.query.handbag, route.query.owner],
  async () => {
    const item = itemFromRoute();
    if (item && (!isSameHandbag(item, selectedHandbag.value) || !detail.value)) {
      await fetchHandbagDetail(item, { force: true });
    }
  }
);

// The "New" button in the sidebar navigates to this same route with `create=1`.
// When we're already mounted there, `onMounted` won't fire again, so we must
// watch the query flag to open the creation editor on demand.
watch(
  () => route.query.create,
  (create) => {
    if (create === '1' && !showEditor.value) openCreateEditor();
  }
);

onMounted(() => {
  if (typeof authStore.fetchSettingsPolicy === 'function') authStore.fetchSettingsPolicy().catch(() => {});
  fetchCatalog().finally(() => {
    if (route.query.create === '1') openCreateEditor();
  });
});
</script>

<template>
  <PageViewLayout title="Personality Studio" :title-icon="titleIcon" :show-sidebar="false">
    <template #main>
      <div class="flex flex-col xl:flex-row h-full w-full overflow-hidden bg-gray-50 dark:bg-gray-950 text-gray-900 dark:text-gray-100">
        <main class="flex-1 flex flex-col min-w-0 min-h-0 bg-white dark:bg-gray-900">
          <div v-if="selectedHandbag" class="shrink-0 px-4 py-3 border-b border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900">
            <div class="flex items-center gap-3">
              <div class="w-11 h-11 rounded-xl overflow-hidden shrink-0 flex items-center justify-center text-white font-bold" :style="{ backgroundColor: hashColor(selectedHandbag.handbag_name) }">
                <img v-if="metaForm.icon_base64 || selectedHandbag.icon" :src="metaForm.icon_base64 || selectedHandbag.icon" class="w-full h-full object-cover" :alt="`${selectedHandbag.name} icon`" />
                <span v-else>{{ initials(selectedHandbag.name) }}</span>
              </div>
              <div class="min-w-0 flex-1">
                <div class="flex items-center gap-2 flex-wrap">
                  <h1 class="font-bold truncate">{{ detail?.name || selectedHandbag.name }}</h1>
                  <span class="text-[10px] uppercase font-bold px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-500">{{ selectedHandbag.scope }}</span>
                  <span v-if="!canEdit(selectedHandbag)" class="text-[10px] font-semibold text-amber-600 dark:text-amber-400">Read only</span>
                </div>
                <p class="text-xs text-gray-500 truncate">{{ detail?.description || 'Configure how this personality thinks, works, and responds.' }}</p>
              </div>
              <div class="flex items-center gap-1.5 shrink-0 flex-wrap justify-end">
                <span v-if="hasUnsavedChanges" class="hidden xl:inline text-[10px] font-semibold text-amber-600 dark:text-amber-400 mr-1">Unsaved changes</span>
                <button v-if="!isActive(selectedHandbag)" @click="selectHandbag(selectedHandbag)" class="btn btn-primary btn-sm text-xs">Set Active</button>
                <span v-else class="hidden sm:flex items-center gap-1 text-xs text-emerald-600 dark:text-emerald-400 font-bold px-2"><IconCheckCircle class="w-4 h-4" /> Active</span>
                <button @click="showCopilot = !showCopilot" class="btn btn-secondary btn-sm text-xs" :class="{ '!text-purple-600 dark:!text-purple-400': showCopilot }" title="Toggle AI Copilot">
                  <IconSparkles class="w-3.5 h-3.5 sm:mr-1" /><span class="hidden sm:inline">Copilot</span>
                </button>
                <button @click="exportHandbag(selectedHandbag)" class="btn btn-secondary btn-sm text-xs" title="Export personality">Export</button>
                <button v-if="selectedHandbag.scope === 'personal'" @click="openShare(selectedHandbag)" class="btn btn-secondary btn-sm text-xs" title="Share personality"><IconShare class="w-3.5 h-3.5" /></button>
                <button v-if="canEdit(selectedHandbag)" @click="deleteHandbag(selectedHandbag)" class="p-2 text-red-500 hover:bg-red-50 dark:hover:bg-red-950/30 rounded-lg" title="Delete personality"><IconTrash class="w-4 h-4" /></button>
              </div>
            </div>
          </div>

          <div v-if="!selectedHandbag && !isLoadingDetail" class="flex-1 flex flex-col items-center justify-center text-center p-8 text-gray-400">
            <div class="w-20 h-20 rounded-3xl bg-blue-50 dark:bg-blue-950/30 flex items-center justify-center mb-5">
              <IconUserCircle class="w-10 h-10 text-blue-400" />
            </div>
            <h2 class="text-xl font-bold text-gray-800 dark:text-gray-100">Build your ideal AI personality</h2>
            <p class="text-sm max-w-md mt-2">Select a personality from the library, or create one to define its soul, reusable skills, tools, and knowledge.</p>
            <button @click="openCreateEditor" class="btn btn-primary mt-5"><IconPlus class="w-4 h-4 mr-1" /> Create Personality</button>
          </div>
          <div v-else-if="isLoadingDetail" class="flex-1 flex items-center justify-center text-gray-500">
            <IconAnimateSpin class="w-5 h-5 animate-spin mr-2" /> Loading workspace…
          </div>

          <template v-else-if="detail">
            <div class="shrink-0 flex items-center justify-between gap-2 border-b border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-800/40 px-3">
              <nav class="flex gap-1 overflow-x-auto" aria-label="Personality sections">
                <button
                  v-for="tab in tabs"
                  :key="tab"
                  @click="activeTab = tab"
                  class="relative px-3 sm:px-4 py-3 text-xs sm:text-sm font-medium border-b-2 whitespace-nowrap transition-colors"
                  :class="activeTab === tab ? 'border-blue-500 text-blue-600 dark:text-blue-400' : 'border-transparent text-gray-500 hover:text-gray-800 dark:hover:text-gray-200'"
                >
                  {{ tab }}
                  <span v-if="(tab === 'SOUL' && soulDirty) || (tab === 'Metadata' && identityDirty)" class="absolute top-2 right-1 w-1.5 h-1.5 rounded-full bg-amber-500"></span>
                </button>
              </nav>
              <span class="hidden md:block text-[10px] text-gray-400 pr-2">{{ detail.skills?.length || 0 }} skills · {{ detail.tools?.length || 0 }} tools</span>
            </div>

            <div class="flex-1 flex min-h-0 relative">
              <section v-if="activeTab === 'SOUL'" class="flex-1 flex flex-col min-w-0">
                <div class="shrink-0 px-4 py-2 border-b border-gray-200 dark:border-gray-800 flex items-center justify-between gap-3">
                  <div>
                    <h3 class="text-sm font-semibold">Soul prompt</h3>
                    <p class="text-[11px] text-gray-500">The core instructions that shape this personality’s behavior.</p>
                  </div>
                  <button @click="saveSoul" :disabled="isSavingContent || !canEdit(selectedHandbag) || !soulDirty" class="btn btn-primary btn-sm text-xs shrink-0">
                    <IconCheckCircle class="w-4 h-4 mr-1" /> {{ soulDirty ? 'Save Soul' : 'Saved' }}
                  </button>
                </div>
                <div class="flex-1 relative min-h-0">
                  <CodeMirrorEditor v-model="editorContent" language="markdown" class="absolute inset-0" :read-only="!canEdit(selectedHandbag)" />
                </div>
              </section>

              <section v-else-if="activeTab === 'Metadata'" class="flex-1 overflow-y-auto bg-gray-50 dark:bg-gray-950/40">
                <div class="max-w-3xl mx-auto p-5 sm:p-8 space-y-6">
                  <div>
                    <h3 class="text-lg font-bold">Personality details</h3>
                    <p class="text-sm text-gray-500 mt-1">These details appear in your library, chats, and shared catalog entries.</p>
                  </div>
                  <div class="bg-white dark:bg-gray-900 rounded-2xl border border-gray-200 dark:border-gray-800 p-5 sm:p-6 space-y-6 shadow-sm">
                    <div class="flex flex-col sm:flex-row items-start gap-6">
                      <div class="relative shrink-0">
                        <label class="block w-28 h-28 rounded-2xl overflow-hidden border-2 border-gray-200 dark:border-gray-700 bg-gray-100 dark:bg-gray-800" :class="canEdit(selectedHandbag) ? 'cursor-pointer' : 'cursor-not-allowed opacity-70'">
                          <img v-if="metaForm.icon_base64" :src="metaForm.icon_base64" class="w-full h-full object-cover" alt="Personality icon" />
                          <div v-else class="w-full h-full flex items-center justify-center text-3xl font-bold text-gray-400">{{ initials(metaForm.display_name) }}</div>
                          <input v-if="canEdit(selectedHandbag)" type="file" accept="image/*" class="hidden" @change="handleIconUpload" />
                        </label>
                        <button v-if="isTtiAvailable && canEdit(selectedHandbag)" @click.stop="generateIcon" :disabled="isGeneratingIcon" class="absolute -bottom-2 -right-2 w-9 h-9 rounded-full bg-purple-600 text-white flex items-center justify-center shadow-lg ring-2 ring-white dark:ring-gray-900 hover:bg-purple-700 disabled:opacity-60" title="Generate icon with AI">
                          <IconSparkles v-if="!isGeneratingIcon" class="w-4 h-4" />
                          <IconAnimateSpin v-else class="w-4 h-4 animate-spin" />
                        </button>
                      </div>
                      <div class="flex-1 w-full min-w-0 space-y-4">
                        <div>
                          <label class="block text-xs font-semibold text-gray-600 dark:text-gray-300 mb-1">Display name</label>
                          <input v-model="metaForm.display_name" type="text" class="input-field w-full text-lg font-semibold" :disabled="!canEdit(selectedHandbag)" placeholder="e.g. Research Assistant" />
                        </div>
                        <div>
                          <label class="block text-xs font-semibold text-gray-600 dark:text-gray-300 mb-1">Description</label>
                          <textarea v-model="metaForm.description" rows="3" class="input-field w-full text-sm resize-none" :disabled="!canEdit(selectedHandbag)" placeholder="What is this personality best at?"></textarea>
                        </div>
                      </div>
                    </div>
                    <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div>
                        <label class="block text-xs font-semibold text-gray-600 dark:text-gray-300 mb-1">Author</label>
                        <input v-model="metaForm.author" type="text" class="input-field w-full text-sm" :disabled="!canEdit(selectedHandbag)" />
                      </div>
                      <div>
                        <label class="block text-xs font-semibold text-gray-600 dark:text-gray-300 mb-1">Category</label>
                        <input v-model="metaForm.category" type="text" class="input-field w-full text-sm" :disabled="!canEdit(selectedHandbag)" placeholder="e.g. Productivity" />
                      </div>
                    </div>
                    <div v-if="canEdit(selectedHandbag)" class="flex flex-wrap items-center gap-2 pt-2 border-t border-gray-200 dark:border-gray-800">
                      <label class="btn btn-secondary btn-sm text-xs cursor-pointer mt-3">Upload Icon<input type="file" accept="image/*" class="hidden" @change="handleIconUpload" /></label>
                      <button v-if="isTtiAvailable" @click="generateIcon" :disabled="isGeneratingIcon" class="btn btn-secondary btn-sm text-xs mt-3"><IconSparkles class="w-3.5 h-3.5 mr-1" /> Generate with AI</button>
                    </div>
                  </div>
                  <div v-if="canEdit(selectedHandbag)" class="flex items-center gap-3">
                    <button @click="saveMetadata" :disabled="isSavingContent || !identityDirty" class="btn btn-primary"><IconCheckCircle class="w-4 h-4 mr-1" /> {{ identityDirty ? 'Save Details' : 'Details Saved' }}</button>
                    <span v-if="identityDirty" class="text-xs text-amber-600 dark:text-amber-400 font-semibold">You have unsaved changes</span>
                  </div>
                </div>
              </section>

              <template v-else-if="activeTab === 'Skills' || activeTab === 'Tools'">
                <!-- Bundle (folder) list -->
                <div class="w-48 sm:w-56 shrink-0 border-r border-gray-200 dark:border-gray-800 flex flex-col bg-gray-50 dark:bg-gray-800/30 min-h-0">
                  <div class="p-3 border-b border-gray-200 dark:border-gray-800">
                    <div class="flex justify-between items-center gap-2">
                      <div>
                        <h3 class="text-xs font-bold uppercase tracking-wider text-gray-500">{{ activeTab }}</h3>
                        <p class="text-[10px] text-gray-400 mt-0.5">{{ activeTab === 'Skills' ? 'Skills & references' : 'Toolsets & helpers' }}</p>
                      </div>
                      <button
                        v-if="activeTab === 'Skills' ? canEditSkills(selectedHandbag) : canEditTools(selectedHandbag)"
                        @click="createBundle"
                        class="btn btn-secondary btn-sm px-2 text-xs"
                        title="Create bundle"
                      ><IconPlus class="w-3.5 h-3.5" /> New</button>
                    </div>
                  </div>
                  <div class="flex-1 overflow-y-auto p-2 min-h-0">
                    <div v-if="isLoadingBundles" class="p-3 text-center text-xs text-gray-500"><IconAnimateSpin class="w-4 h-4 animate-spin mx-auto" /></div>
                    <template v-else>
                      <div
                        v-for="bundle in bundles"
                        :key="bundle.name"
                        @click="selectBundle(bundle)"
                        class="group px-3 py-2 text-sm cursor-pointer rounded-lg flex items-center gap-2"
                        :class="activeBundleName === bundle.name ? 'bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 font-medium' : 'hover:bg-gray-200 dark:hover:bg-gray-700'"
                      >
                        <IconFolder class="w-4 h-4 shrink-0 text-amber-500" />
                        <span class="truncate flex-1">{{ bundle.name }}</span>
                        <div v-if="canMutateBundles" class="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 shrink-0">
                          <button @click.stop="renameBundle(bundle)" class="p-1 text-gray-400 hover:text-blue-600 dark:hover:text-blue-400" title="Rename"><IconPencil class="w-3.5 h-3.5" /></button>
                          <button @click.stop="deleteBundle(bundle)" class="p-1 text-gray-400 hover:text-red-500" title="Delete"><IconTrash class="w-3.5 h-3.5" /></button>
                        </div>
                        <span class="text-[9px] uppercase font-bold px-1 rounded" :class="bundle.kind === 'folder' ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300' : 'bg-gray-200 text-gray-500 dark:bg-gray-700'">{{ bundle.kind }}</span>
                      </div>
                      <p v-if="!bundles.length" class="p-3 text-xs text-gray-400 italic">No {{ activeTab.toLowerCase() }} yet.</p>
                    </template>
                  </div>
                  <div v-if="activeTab === 'Skills' && canEditSkills(selectedHandbag)" class="p-2 border-t border-gray-200 dark:border-gray-800 space-y-1.5">
                    <button @click="openLibraryPicker" class="btn btn-secondary btn-sm w-full text-xs">Browse Library</button>
                  </div>
                  <div v-if="activeTab === 'Tools' && !allowUserTools" class="p-3 border-t border-gray-200 dark:border-gray-800 text-[10px] text-amber-600 dark:text-amber-400">Tools can only be created or edited by administrators. Use external MCP servers to add capabilities.</div>
                </div>

                <section class="flex-1 flex flex-col min-w-0 min-h-0">
                  <PersonalityAssetTree
                    v-if="activeBundleName"
                    :key="`${activeTab}-${activeBundleName}-${bundleReloadKey}`"
                    :kind="activeTab === 'Skills' ? 'skills' : 'tools'"
                    :scope="selectedHandbag.scope"
                    :handbag-name="selectedHandbag.handbag_name"
                    :owner-id="selectedHandbag.owner_id ?? null"
                    :bundle-name="activeBundleName"
                    :can-edit="canEditActiveBundle"
                    @deleted="handleBundleDeleted"
                  />
                  <div v-else class="flex-1 flex flex-col items-center justify-center text-center p-8 text-gray-400">
                    <IconCode v-if="activeTab === 'Tools'" class="w-12 h-12 mb-3 text-gray-300 dark:text-gray-600" />
                    <IconFolder v-else class="w-12 h-12 mb-3 text-gray-300 dark:text-gray-600" />
                    <h3 class="text-sm font-semibold text-gray-600 dark:text-gray-300">Select a {{ activeTab === 'Skills' ? 'skill' : 'toolset' }}</h3>
                    <p class="text-xs mt-1 max-w-xs">Each {{ activeTab === 'Skills' ? 'skill is a folder with a SKILL.md entry point plus optional references and scripts' : 'toolset is a folder with a TOOLS.py entry point plus optional helper files' }}.</p>
                    <button
                      v-if="activeTab === 'Skills' ? canEditSkills(selectedHandbag) : canEditTools(selectedHandbag)"
                      @click="createBundle"
                      class="btn btn-primary btn-sm text-xs mt-4"
                    ><IconPlus class="w-3.5 h-3.5 mr-1" /> New {{ activeTab === 'Skills' ? 'Skill' : 'Toolset' }}</button>
                  </div>
                </section>
              </template>

              <section v-else-if="activeTab === 'Databases'" class="flex-1 overflow-y-auto bg-gray-50 dark:bg-gray-950/40">
                <div class="max-w-3xl mx-auto p-5 sm:p-8">
                  <div class="mb-6">
                    <h3 class="text-lg font-bold">Knowledge databases</h3>
                    <p class="text-sm text-gray-500 mt-1">Retrieval-augmented knowledge available to this personality during conversations.</p>
                  </div>
                  <div v-if="detail.databases?.length" class="grid gap-3 sm:grid-cols-2">
                    <div v-for="database in detail.databases" :key="database" class="p-4 bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 flex items-center gap-3 shadow-sm">
                      <div class="w-10 h-10 rounded-lg bg-blue-50 dark:bg-blue-950/40 flex items-center justify-center"><IconDataZone class="w-5 h-5 text-blue-500" /></div>
                      <div class="min-w-0"><p class="font-mono text-sm truncate">{{ database }}</p><p class="text-[11px] text-gray-500">Attached knowledge source</p></div>
                    </div>
                  </div>
                  <div v-else class="p-8 text-center rounded-2xl border border-dashed border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-900">
                    <IconDataZone class="w-10 h-10 mx-auto text-gray-300 dark:text-gray-600 mb-3" />
                    <h4 class="font-semibold text-sm">No databases attached</h4>
                    <p class="text-xs text-gray-500 mt-1 max-w-sm mx-auto">This personality will rely on its soul, skills, and tools without additional retrieval knowledge.</p>
                  </div>
                  <div v-if="!allowUserTools" class="mt-6 p-4 rounded-xl border border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-900/20">
                    <p class="text-sm font-semibold text-amber-800 dark:text-amber-200 mb-1">In-persona code tools are restricted</p>
                    <p class="text-xs text-amber-700 dark:text-amber-300">You can still extend this personality with external MCP servers configured in MCP settings.</p>
                  </div>
                </div>
              </section>
            </div>
          </template>
        </main>

        <aside v-if="showCopilot" class="w-full xl:w-80 shrink-0 flex flex-col border-t xl:border-t-0 xl:border-l border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-900 max-h-96 xl:max-h-none">
          <div class="p-4 border-b border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 flex items-center justify-between">
            <div>
              <h3 class="font-bold text-sm text-gray-800 dark:text-gray-200 flex items-center gap-2"><IconSparkles class="w-4 h-4 text-purple-500" /> LoLLMs Copilot</h3>
              <p class="text-[11px] text-gray-500 mt-0.5">Draft and refine the open resource.</p>
            </div>
            <button @click="showCopilot = false" class="text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 xl:hidden">✕</button>
          </div>
          <div class="p-4 space-y-4 flex-1 overflow-y-auto">
            <div class="p-3 rounded-xl border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-800/50">
              <div class="flex items-center justify-between gap-2">
                <span class="text-[10px] font-bold text-gray-400 uppercase tracking-wider">Current target</span>
                <span v-if="activeResource" class="px-2 py-0.5 rounded-full bg-purple-50 dark:bg-purple-950/40 text-purple-700 dark:text-purple-300 text-[10px] font-bold">{{ activeResource.label }}</span>
              </div>
              <p class="text-xs text-gray-500 mt-2 leading-relaxed">{{ activeResource?.hint || 'Open the Soul tab to generate content with AI. Skills, tools, metadata, and databases are edited directly.' }}</p>
            </div>
            <div>
              <label class="block text-xs font-bold text-gray-500 uppercase tracking-wider mb-1.5">What should the AI do?</label>
              <textarea v-model="aiPrompt" rows="5" class="input-field w-full text-sm resize-none" :placeholder="activeResource ? 'e.g. Make the tone concise and add a verification checklist…' : 'Open the Soul tab first.'" :disabled="!activeResource || !canEditActiveResource"></textarea>
            </div>
            <button @click="applyPromptToActiveResource" :disabled="!aiPrompt.trim() || isGenerating || !activeResource || !canEditActiveResource" class="btn btn-primary w-full text-sm justify-center">
              <IconSparkles v-if="!isGenerating" class="w-4 h-4 mr-2" /><IconAnimateSpin v-else class="w-4 h-4 mr-2 animate-spin" />
              {{ isGenerating ? 'Generating…' : activeResourceActionLabel }}
            </button>
            <p v-if="activeResource && !canEditActiveResource" class="text-xs text-amber-600 dark:text-amber-400">This resource is read-only or restricted by administrator policy.</p>
            <div class="text-[11px] text-gray-500 leading-relaxed border-t border-gray-200 dark:border-gray-800 pt-3">
              Existing content is sent as context. The draft replaces the editor buffer only; nothing is persisted until you click <strong>Save</strong>.
            </div>
          </div>
        </aside>
      </div>

      <PersonalityEditorModal v-if="showEditor" :personality="editorHandbag" @close="closeEditor" @saved="handleEditorSaved" />

      <Teleport to="body">
        <!-- Internal name modal for creating / renaming a skill or toolset -->
      <div v-if="bundleNameModal.open" class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm" @click.self="bundleNameModal.open = false">
        <div class="w-full max-w-sm rounded-2xl shadow-2xl bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700" @keydown.enter="submitBundleName">
          <div class="px-5 py-4 border-b border-gray-200 dark:border-gray-700">
            <h3 class="text-sm font-semibold text-gray-800 dark:text-gray-100">{{ bundleNameModal.title }}</h3>
            <p class="text-[11px] text-gray-500 mt-0.5">{{ bundleNameModal.label }}</p>
          </div>
          <div class="px-5 py-4">
            <input
              v-model="bundleNameModal.value"
              type="text"
              autofocus
              @keyup.enter="submitBundleName"
              placeholder="e.g. math_algebra"
              class="w-full px-3 py-2 text-sm rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-900 text-gray-800 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <p class="text-[10px] text-gray-400 mt-1.5">This becomes the folder name. Only letters, numbers, dashes and underscores are recommended.</p>
          </div>
          <div class="px-5 py-3 border-t border-gray-200 dark:border-gray-700 flex justify-end gap-2">
            <button class="btn btn-secondary btn-sm text-xs" @click="bundleNameModal.open = false">Cancel</button>
            <button class="btn btn-primary btn-sm text-xs" :disabled="!bundleNameModal.value.trim()" @click="submitBundleName">
              {{ bundleNameModal.mode === 'create' ? 'Create' : 'Rename' }}
            </button>
          </div>
        </div>
      </div>

      <div v-if="showLibraryPicker" class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm" @click.self="showLibraryPicker = false">
          <div class="w-full max-w-md bg-white dark:bg-gray-800 rounded-xl shadow-2xl overflow-hidden flex flex-col max-h-[80vh]">
            <div class="flex items-center justify-between px-4 py-3 border-b border-gray-200 dark:border-gray-700">
              <div><h3 class="text-sm font-semibold">Import Skill from Library</h3><p class="text-[11px] text-gray-500 mt-0.5">Add a reusable skill to {{ selectedHandbag?.name }}.</p></div>
              <button @click="showLibraryPicker = false" class="p-1 text-gray-400 hover:text-gray-600 dark:hover:text-gray-200">✕</button>
            </div>
            <div class="flex-1 overflow-y-auto p-2">
              <div v-if="isLoadingLibrary" class="p-6 text-center text-xs text-gray-500"><IconAnimateSpin class="w-4 h-4 animate-spin mx-auto mb-2" />Loading skills…</div>
              <div v-else-if="!librarySkills.length" class="p-6 text-center text-xs text-gray-500 italic">No skills are available in your library.</div>
              <div v-else class="space-y-1">
                <button v-for="skill in librarySkills" :key="`${skill.source || 'file'}:${skill.name}`" @click="selectedLibrarySkill = skill" class="w-full text-left px-3 py-2 rounded-lg text-sm transition-colors flex items-start justify-between gap-2" :class="selectedLibrarySkill?.name === skill.name && selectedLibrarySkill?.source === skill.source ? 'bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 font-medium' : 'hover:bg-gray-100 dark:hover:bg-gray-700'">
                  <span class="min-w-0 flex flex-col"><span class="truncate font-mono">{{ skill.name }}</span><span v-if="skill.description" class="text-[10px] text-gray-500 truncate">{{ skill.description }}</span></span>
                  <span class="flex items-center gap-1 shrink-0"><span class="text-[9px] font-bold uppercase px-1.5 py-0.5 rounded" :class="skill.source === 'db' ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300' : 'bg-gray-200 text-gray-600 dark:bg-gray-700 dark:text-gray-300'">{{ skill.source === 'db' ? 'DB' : 'FILE' }}</span><IconCheckCircle v-if="selectedLibrarySkill?.name === skill.name && selectedLibrarySkill?.source === skill.source" class="w-4 h-4" /></span>
                </button>
              </div>
            </div>
            <div class="px-4 py-3 border-t border-gray-200 dark:border-gray-700 flex justify-end gap-2"><button class="btn btn-secondary btn-sm text-xs" @click="showLibraryPicker = false">Cancel</button><button class="btn btn-primary btn-sm text-xs" :disabled="!selectedLibrarySkill" @click="confirmImportFromLibrary">Import Skill</button></div>
          </div>
        </div>
      </Teleport>

      <SharePersonalityModal v-if="showShareModal" :handbag-name="shareHandbagName" :owner="shareOwner" @close="showShareModal = false" @shared="fetchCatalog" />
    </template>
  </PageViewLayout>
</template>
</｜DSML｜ parameter>
</｜DSML｜ invoke>
</｜DSML｜ calls>

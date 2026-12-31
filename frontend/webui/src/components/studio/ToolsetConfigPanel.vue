
<!-- frontend/webui/src/components/studio/ToolsetConfigPanel.vue -->
<!--
  Configure LCP toolsets exposed to the companion / chat.

  The panel is driven entirely by the backend schema (/api/toolsets): each
  field renders as an input, and `secret: true` fields render as password
  inputs. Secret values are written straight to the tenant secret vault by the
  backend and are NEVER returned by the API — a stored secret shows as a
  "stored" badge, not as a value.
-->
<template>
  <div class="space-y-3">
    <p class="text-[11px] text-gray-500">
      Configure the toolsets available to your assistant. Secrets are stored in the vault, not in config.
    </p>

    <div v-if="loading" class="text-xs text-gray-400 animate-pulse">Loading toolsets…</div>
    <div v-else-if="error" class="text-xs text-red-500">{{ error }}</div>
    <div v-else-if="!toolsets.length" class="text-xs text-gray-400">
      No configurable toolsets are available.
    </div>

    <div v-for="ts in toolsets" :key="ts.library" class="rounded-xl border border-gray-200 dark:border-gray-700">
      <button
        class="w-full flex items-center gap-2 px-3 py-2 text-left"
        @click="toggle(ts.library)"
      >
        <span class="text-xs font-bold text-gray-800 dark:text-gray-100 flex-1">{{ ts.library }}</span>
        <span
          v-if="hasConfig(ts.library)"
          class="text-[10px] px-1.5 py-0.5 rounded-full bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"
        >configured</span>
        <span class="text-gray-400 text-xs">{{ expanded === ts.library ? '▾' : '▸' }}</span>
      </button>

      <div v-if="expanded === ts.library" class="px-3 pb-3 space-y-2.5">
        <p v-if="ts.description" class="text-[10px] text-gray-400">{{ ts.description }}</p>

        <div v-for="f in ts.fields" :key="f.name" class="space-y-1">
          <label class="block text-[11px] font-semibold text-gray-600 dark:text-gray-300">
            {{ f.name }}
            <span v-if="f.required" class="text-red-500">*</span>
            <span
              v-if="f.secret && ts.stored_secrets?.[f.name]"
              class="ml-1 text-[10px] text-emerald-600"
            >(stored)</span>
          </label>

          <select
            v-if="f.type === 'bool'"
            v-model="drafts[ts.library][f.name]"
            class="w-full rounded-lg border border-gray-300 dark:border-gray-700 bg-gray-50 dark:bg-gray-950 px-2 py-1.5 text-xs"
          >
            <option :value="undefined">default</option>
            <option :value="true">true</option>
            <option :value="false">false</option>
          </select>

          <input
            v-else
            v-model="drafts[ts.library][f.name]"
            :type="f.secret ? 'password' : 'text'"
            :placeholder="f.secret ? (ts.stored_secrets?.[f.name] ? '•••• (stored)' : 'enter secret') : (f.default ?? '')"
            class="w-full rounded-lg border border-gray-300 dark:border-gray-700 bg-gray-50 dark:bg-gray-950 px-2 py-1.5 text-xs"
          />
          <p v-if="f.description" class="text-[10px] text-gray-400">{{ f.description }}</p>
        </div>

        <div class="flex items-center gap-2 pt-1">
          <button
            class="px-3 py-1.5 rounded-lg text-white text-xs font-semibold disabled:opacity-40"
            :class="accentBg"
            :disabled="saving[ts.library]"
            @click="save(ts)"
          >{{ saving[ts.library] ? 'Saving…' : 'Save' }}</button>
          <button
            class="px-3 py-1.5 rounded-lg text-xs font-semibold border border-gray-300 dark:border-gray-700 text-gray-600 dark:text-gray-300"
            :disabled="saving[ts.library]"
            @click="clear(ts)"
          >Clear</button>
          <span v-if="saved[ts.library]" class="text-[10px] text-emerald-600">Saved ✓</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue';
import apiClient from '../../services/api';

const props = defineProps({
  accentBg: { type: String, default: 'bg-violet-600' },
});

const toolsets = ref([]);
const loading = ref(false);
const error = ref('');
const expanded = ref(null);
const drafts = reactive({});
const saving = reactive({});
const saved = reactive({});

function _seedDrafts(ts) {
  const d = {};
  for (const f of ts.fields || []) {
    // Secret fields start empty: the API never returns stored secret values.
    d[f.name] = f.secret ? '' : (ts.values?.[f.name] ?? undefined);
  }
  drafts[ts.library] = d;
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const res = await apiClient.get('/api/toolsets');
    toolsets.value = res.data?.toolsets || [];
    for (const ts of toolsets.value) _seedDrafts(ts);
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Failed to load toolsets.';
  } finally {
    loading.value = false;
  }
}

function toggle(library) {
  expanded.value = expanded.value === library ? null : library;
}

function hasConfig(library) {
  const ts = toolsets.value.find((t) => t.library === library);
  if (!ts) return false;
  const hasValues = Object.keys(ts.values || {}).length > 0;
  const hasSecrets = Object.keys(ts.stored_secrets || {}).length > 0;
  return hasValues || hasSecrets;
}

async function save(ts) {
  saving[ts.library] = true;
  saved[ts.library] = false;
  try {
    const values = {};
    const secrets = {};
    for (const f of ts.fields || []) {
      const raw = drafts[ts.library]?.[f.name];
      if (raw === undefined || raw === null || raw === '') continue;
      if (f.secret) secrets[f.name] = raw;
      else values[f.name] = raw;
    }
    await apiClient.put(`/api/toolsets/${encodeURIComponent(ts.library)}`, { values, secrets });
    saved[ts.library] = true;
    await load();
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Failed to save configuration.';
  } finally {
    saving[ts.library] = false;
  }
}

async function clear(ts) {
  saving[ts.library] = true;
  try {
    await apiClient.delete(`/api/toolsets/${encodeURIComponent(ts.library)}`);
    _seedDrafts(ts);
    await load();
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Failed to clear configuration.';
  } finally {
    saving[ts.library] = false;
  }
}

onMounted(load);
</script>

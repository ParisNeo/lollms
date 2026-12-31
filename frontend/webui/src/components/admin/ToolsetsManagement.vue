
<!-- frontend/webui/src/components/admin/ToolsetsManagement.vue -->
<!--
  Admin — Toolsets.

  Configure LCP toolsets server-wide (defaults every user inherits) or inspect
  a specific user's effective configuration (server defaults merged with that
  user's overrides). The panel is driven by the schema the backend returns
  (`/api/admin/toolsets`): `secret: true` fields render as password inputs and
  their values are written straight to the secret vault — never displayed again.
-->
<template>
  <div class="p-4 space-y-4">
    <header class="flex flex-wrap items-center gap-3">
      <div class="flex-1 min-w-0">
        <h2 class="text-lg font-black text-gray-900 dark:text-gray-100">Toolset configuration</h2>
        <p class="text-xs text-gray-500">
          Server-wide defaults for LCP toolsets. Credentials go to the secret vault and are never shown.
        </p>
      </div>

      <label class="flex items-center gap-2 text-xs">
        <span class="text-gray-500">Scope</span>
        <select
          v-model="scopeUsername"
          class="rounded-lg border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-900 px-2 py-1.5 text-xs min-w-[200px]"
          @change="load"
        >
          <option :value="null">Server defaults (all users)</option>
          <option v-for="u in users" :key="u" :value="u">{{ u }} (effective)</option>
        </select>
      </label>

      <button
        class="px-3 py-1.5 rounded-lg text-xs font-semibold border border-gray-300 dark:border-gray-700 text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800"
        :disabled="loading"
        @click="refresh"
      >{{ loading ? 'Loading…' : 'Refresh' }}</button>
    </header>

    <div
      v-if="view && view.secrets_backend_available === false"
      class="text-xs px-3 py-2 rounded-xl bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800"
    >
      Secret vault unavailable — credentials cannot be stored.
      <span v-if="view.error"> ({{ view.error }})</span>
    </div>

    <div v-if="error" class="text-xs px-3 py-2 rounded-xl bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300">
      {{ error }}
    </div>

    <div v-if="!loading && view && !view.toolsets.length" class="text-sm text-gray-400">
      No configurable toolsets are installed.
    </div>

    <div class="grid gap-3 lg:grid-cols-2">
      <section
        v-for="ts in view?.toolsets || []"
        :key="ts.library"
        class="rounded-2xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900"
      >
        <header class="flex items-center gap-2 px-4 py-3 border-b border-gray-100 dark:border-gray-800">
          <div class="flex-1 min-w-0">
            <h3 class="text-sm font-bold text-gray-900 dark:text-gray-100 flex items-center gap-2">
              <IconAdjustmentsHorizontal class="w-4 h-4 text-gray-400" />
              <span class="truncate">{{ ts.library }}</span>
              <span
                v-if="ts.configured"
                class="text-[10px] px-1.5 py-0.5 rounded-full bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"
              >configured</span>
            </h3>
          </div>
        </header>

        <div class="px-4 py-3 space-y-3">
          <div v-for="f in ts.fields" :key="f.name" class="space-y-1">
            <label class="block text-[11px] font-semibold text-gray-600 dark:text-gray-300">
              {{ f.name }}
              <span v-if="f.required" class="text-red-500">*</span>
              <span v-if="f.secret && ts.secrets_set?.includes(f.name)" class="ml-1 text-[10px] text-emerald-600">(stored)</span>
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
              :placeholder="f.secret
                ? (ts.secrets_set?.includes(f.name) ? '•••• (stored — leave blank to keep)' : 'enter secret')
                : (f.default ?? '')"
              class="w-full rounded-lg border border-gray-300 dark:border-gray-700 bg-gray-50 dark:bg-gray-950 px-2 py-1.5 text-xs"
            />
            <p v-if="f.description" class="text-[10px] text-gray-400">{{ f.description }}</p>
          </div>
        </div>

        <footer class="flex items-center gap-2 px-4 py-3 border-t border-gray-100 dark:border-gray-800">
          <button
            class="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-semibold disabled:opacity-40"
            :disabled="saving[ts.library] || scopeUsername"
            :title="scopeUsername ? 'Pick “Server defaults” to edit' : ''"
            @click="save(ts)"
          >{{ saving[ts.library] ? 'Saving…' : 'Save' }}</button>
          <button
            class="px-3 py-1.5 rounded-lg text-xs font-semibold border border-gray-300 dark:border-gray-700 text-gray-600 dark:text-gray-300 disabled:opacity-40"
            :disabled="saving[ts.library] || scopeUsername"
            @click="clear(ts)"
          >Clear</button>
          <span v-if="saved[ts.library]" class="text-[10px] text-emerald-600">Saved ✓</span>
          <span v-if="scopeUsername" class="text-[10px] text-gray-400">
            read-only — a user's effective config is edited from their profile
          </span>
        </footer>
      </section>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue';
import apiClient from '../../services/api';
import IconAdjustmentsHorizontal from '../../assets/icons/IconAdjustmentsHorizontal.vue';

const view = ref(null);
const users = ref([]);
const scopeUsername = ref(null);
const loading = ref(false);
const error = ref('');
const drafts = reactive({});
const saving = reactive({});
const saved = reactive({});

function seedDrafts(list) {
  for (const ts of list || []) {
    const d = {};
    for (const f of ts.fields || []) {
      d[f.name] = f.secret ? '' : (ts.values?.[f.name] ?? undefined);
    }
    drafts[ts.library] = d;
  }
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const params = scopeUsername.value ? { username: scopeUsername.value } : {};
    const res = await apiClient.get('/api/admin/toolsets', { params });
    view.value = res.data;
    seedDrafts(res.data?.toolsets);
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Failed to load toolsets.';
  } finally {
    loading.value = false;
  }
}

async function refresh() {
  loading.value = true;
  error.value = '';
  try {
    const params = scopeUsername.value ? { username: scopeUsername.value } : {};
    const res = await apiClient.post('/api/admin/toolsets/refresh', null, { params });
    view.value = res.data;
    seedDrafts(res.data?.toolsets);
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Failed to refresh toolsets.';
  } finally {
    loading.value = false;
  }
}

async function loadUsers() {
  try {
    const res = await apiClient.get('/api/admin/users');
    const list = res.data?.users || res.data || [];
    users.value = list.map((u) => u.username).filter(Boolean).sort();
  } catch (_) { /* non-fatal: scope stays on server defaults */ }
}

async function save(ts) {
  saving[ts.library] = true;
  saved[ts.library] = false;
  try {
    const values = {};
    for (const f of ts.fields || []) {
      const raw = drafts[ts.library]?.[f.name];
      if (raw === undefined || raw === null || raw === '') continue;
      values[f.name] = raw;
    }
    const res = await apiClient.put(`/api/admin/toolsets/${encodeURIComponent(ts.library)}`, { values });
    view.value = res.data;
    seedDrafts(res.data?.toolsets);
    saved[ts.library] = true;
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Failed to save configuration.';
  } finally {
    saving[ts.library] = false;
  }
}

async function clear(ts) {
  saving[ts.library] = true;
  try {
    await apiClient.delete(`/api/admin/toolsets/${encodeURIComponent(ts.library)}`);
    await load();
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Failed to clear configuration.';
  } finally {
    saving[ts.library] = false;
  }
}

onMounted(async () => {
  await Promise.all([loadUsers(), load()]);
});
</script>

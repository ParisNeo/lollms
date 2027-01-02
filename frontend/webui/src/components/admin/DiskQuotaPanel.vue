
<script setup>
import { ref, computed, watch } from 'vue';
import { useAdminStore } from '../../stores/admin';
import { useUiStore } from '../../stores/ui';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

const props = defineProps({
  userId: { type: Number, required: true },
  username: { type: String, required: true },
});

const adminStore = useAdminStore();
const uiStore = useUiStore();

const quota = ref(null);
const isLoading = ref(true);
const isSaving = ref(false);

// ``limit_bytes`` is edited in megabytes for human-friendliness; the backend
// stores raw bytes. ``null`` = inherit the global default, 0 = unlimited.
const form = ref({
  exempt: false,
  enabled: null,
  limit_mb: null,
});

const CATEGORY_ORDER = [
  'discussion_assets', 'discussions', 'projects', 'images', 'voices',
  'safestores', 'notebook_assets', 'flow_artefacts', 'dm_assets',
  'social_assets', 'temp_uploads',
];
const CATEGORY_LABELS = {
  discussion_assets: 'Workspaces & artefacts',
  discussions: 'Discussions',
  projects: 'Projects',
  images: 'Images',
  voices: 'Voices',
  safestores: 'Datastores',
  notebook_assets: 'Notebooks',
  flow_artefacts: 'Flow artefacts',
  dm_assets: 'Direct messages',
  social_assets: 'Social uploads',
  temp_uploads: 'Temporary uploads',
};

function hydrate(src) {
  if (!src) return;
  form.value = {
    exempt: Boolean(src.exempt),
    enabled: src.enabled === null || src.enabled === undefined ? null : Boolean(src.enabled),
    limit_mb: src.limit_bytes === null || src.limit_bytes === undefined ? null : Math.round(Number(src.limit_bytes) / (1024 * 1024)),
  };
}

async function load() {
  isLoading.value = true;
  try {
    const data = await adminStore.fetchUserDiskQuota(props.userId);
    quota.value = data;
    hydrate(data);
  } catch (e) {
    uiStore.addNotification('Failed to load disk quota for this user.', 'error');
    quota.value = null;
  } finally {
    isLoading.value = false;
  }
}

function normalizeLimitMb(v) {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) && n >= 0 ? n : null;
}

async function save() {
  isSaving.value = true;
  try {
    const limitMb = normalizeLimitMb(form.value.limit_mb);
    const payload = {
      exempt: form.value.exempt,
      enabled: form.value.enabled,
      limit_bytes: limitMb === null ? null : Math.round(limitMb * 1024 * 1024),
    };
    const updated = await adminStore.updateUserDiskQuota(props.userId, payload);
    quota.value = updated;
    hydrate(updated);
    uiStore.addNotification('Disk quota updated.', 'success');
  } catch (e) {
    const detail = e?.response?.data?.detail || 'Failed to update disk quota.';
    uiStore.addNotification(detail, 'error');
  } finally {
    isSaving.value = false;
  }
}

const percent = computed(() => {
  const p = Number(quota.value?.percent_used) || 0;
  return Math.min(100, Math.round(p));
});

// Green → red as the quota fills.
const barColor = computed(() => {
  const p = percent.value;
  if (p >= 100) return '#ef4444';
  if (p >= 85) return '#f97316';
  if (p >= 60) return '#f59e0b';
  if (p >= 30) return '#84cc16';
  return '#22c55e';
});

const categoryRows = computed(() => {
  const cats = quota.value?.categories || {};
  const keys = [
    ...CATEGORY_ORDER.filter((k) => cats[k] !== undefined),
    ...Object.keys(cats).filter((k) => !CATEGORY_ORDER.includes(k)),
  ];
  return keys.map((k) => ({
    key: k,
    label: CATEGORY_LABELS[k] || k,
    bytes: cats[k],
  }));
});

function formatBytes(num) {
  let v = Number(num) || 0;
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return i === 0 ? `${Math.round(v)} B` : `${v.toFixed(1)} ${units[i]}`;
}

watch(() => props.userId, () => load(), { immediate: true });
</script>

<template>
  <div class="rounded-2xl border p-4" style="border-color: var(--border-main); background-color: var(--bg-card);">
    <div class="flex items-center justify-between mb-3">
      <h4 class="text-sm font-black tracking-tight flex items-center gap-2" style="color: var(--text-main);">
        Disk quota
        <span v-if="quota?.exempt" class="text-[9px] font-black uppercase px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300">Exempt</span>
        <span v-else-if="quota?.enforced" class="text-[9px] font-black uppercase px-1.5 py-0.5 rounded bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300">Enforced</span>
        <span v-else-if="quota?.limit_bytes > 0" class="text-[9px] font-black uppercase px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300">Limit set (not enforced)</span>
        <span v-else class="text-[9px] font-black uppercase px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300">Unlimited</span>
      </h4>
    </div>

    <div v-if="isLoading" class="flex justify-center py-6">
      <IconAnimateSpin class="w-6 h-6 text-blue-500" />
    </div>

    <div v-else class="space-y-4">
      <!-- Live usage bar -->
      <div v-if="quota">
        <div class="flex justify-between text-[10px] font-bold mb-1" style="color: var(--text-dim);">
          <span>Current disk usage</span>
          <span class="font-mono">
            {{ quota.used_label }}
            <template v-if="Number(quota.limit_bytes) > 0"> / {{ quota.limit_label }}</template>
            <template v-else> · unlimited</template>
          </span>
        </div>
        <div class="h-2.5 rounded-full overflow-hidden" style="background-color: var(--bg-input, rgba(0,0,0,0.08));">
          <div
            class="h-full transition-all"
            :style="{ width: (Number(quota.limit_bytes) > 0 ? percent + '%' : '0%'), backgroundColor: barColor }"
          ></div>
        </div>
        <p v-if="Number(quota.limit_bytes) <= 0" class="mt-1 text-[11px]" style="color: var(--text-dim);">
          No disk limit configured — usage is reported for information only.
        </p>
        <p v-else-if="quota.exhausted" class="mt-1 text-[11px] text-rose-500 font-semibold">
          {{ quota.message }}
        </p>
      </div>

      <!-- Category breakdown -->
      <div v-if="categoryRows.length" class="space-y-1.5">
        <div class="text-[10px] font-bold uppercase tracking-wide" style="color: var(--text-dim);">Usage by category</div>
        <div v-for="c in categoryRows" :key="c.key" class="flex items-center justify-between text-[11px]" style="color: var(--text-main);">
          <span>{{ c.label }}</span>
          <span class="font-mono" style="color: var(--text-dim);">{{ formatBytes(c.bytes) }}</span>
        </div>
      </div>

      <!-- Editing controls -->
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
        <label class="flex items-center gap-2 cursor-pointer font-bold" style="color: var(--text-main);">
          <input type="checkbox" v-model="form.exempt" class="rounded text-emerald-600 focus:ring-emerald-500 w-4 h-4">
          Exempt from quota
        </label>

        <div class="flex items-center gap-2">
          <span class="font-bold" style="color: var(--text-dim);">Enforcement</span>
          <select v-model="form.enabled" class="form-select text-xs py-1 px-2 rounded" style="background-color: var(--bg-input); color: var(--text-main);">
            <option :value="null">Inherit global</option>
            <option :value="true">Force ON</option>
            <option :value="false">Force OFF</option>
          </select>
        </div>

        <div class="flex items-center gap-2 sm:col-span-2">
          <span class="font-bold w-28" style="color: var(--text-dim);">Limit (MB)</span>
          <input
            type="number" min="0" v-model.number="form.limit_mb"
            placeholder="Inherit (blank) · 0 = unlimited"
            class="form-input text-xs py-1 px-2 rounded w-full"
            style="background-color: var(--bg-input); color: var(--text-main);"
          >
        </div>
      </div>

      <div class="flex items-center justify-between pt-1">
        <p class="text-[10px] italic" style="color: var(--text-dim);">
          Blank inherits the global default. 0 means unlimited. Admins are always exempt.
        </p>
        <button @click="save" class="btn btn-primary btn-sm" :disabled="isSaving">
          {{ isSaving ? 'Saving...' : 'Save quota' }}
        </button>
      </div>
    </div>
  </div>
</template>

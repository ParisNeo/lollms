
<script setup>
import { computed, onMounted, ref } from 'vue';
import { useAdminStore } from '../../stores/admin';
import { useUiStore } from '../../stores/ui';
import apiClient from '../../services/api';
import { groupLandingPages } from '../../utils/landingPages';
import IconCpuChip from '../../assets/icons/IconCpuChip.vue';
import IconHome from '../../assets/icons/IconHome.vue';
import IconCog from '../../assets/icons/IconCog.vue';
import IconShieldCheck from '../../assets/icons/IconShieldCheck.vue';
import IconLock from '../../assets/icons/IconLock.vue';
import IconLockOpen from '../../assets/icons/IconLockOpen.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconMagnifyingGlass from '../../assets/icons/IconMagnifyingGlass.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

const adminStore = useAdminStore();
const uiStore = useUiStore();

// ── Model bindings (default models for new users) ───────────────────────────
const MODEL_MODALITIES = [
    { key: 'lollms_model_name', label: 'LLM (Text)', endpoint: '/api/config/llm-models' },
    { key: 'tti_binding_model_name', label: 'TTI (Image)', endpoint: '/api/config/tti-models' },
    { key: 'tts_binding_model_name', label: 'TTS (Speech)', endpoint: '/api/config/tts-models' },
    { key: 'stt_binding_model_name', label: 'STT (Transcription)', endpoint: '/api/config/stt-models' },
    { key: 'ttv_binding_model_name', label: 'TTV (Video)', endpoint: '/api/config/ttv-models' },
    // TTM (music) has no per-user model column — omitted on purpose.
];
const MODALITY_KEYS = new Set(MODEL_MODALITIES.map((m) => m.key));

const landingGroups = groupLandingPages();

// ── Loading / saving state ──────────────────────────────────────────────────
const loading = ref(true);
const saving = ref(false);
const applying = ref(false);
const loadError = ref('');

const modelsByKey = ref({});

// Persisted snapshots.
const savedDefaults = ref({});
const savedPolicies = ref({}); // { key: { locked, pinned, forcedValue } }

// Working copies (edited then diffed on save).
const defaultsDraft = ref({}); // { key: value }
const policyDraft = ref({});   // { key: { locked, pinned, forcedValue } }

// Merged catalog rows: { key, label, type, group, choices }.
const rows = ref([]);

const searchTerm = ref('');
const activeStatus = ref('all'); // all | pinned | locked | custom
const collapsedGroups = ref({});

// ── Merge the two catalogs ──────────────────────────────────────────────────
function policyOf(map, key) {
    return map[key] || { locked: false, pinned: false, forcedValue: null };
}

function buildRows(defaultsCatalog, policyFields) {
    const byKey = {};

    // Start from the settings-policy field list (has label/category/type/choices).
    for (const f of policyFields || []) {
        byKey[f.field_name] = {
            key: f.field_name,
            label: f.label || f.field_name,
            type: f.type || 'string',
            group: f.category || 'General',
            choices: f.choices || null,
        };
    }
    // Fill in any default-catalog entries not already present.
    for (const key of Object.keys(defaultsCatalog || {})) {
        if (byKey[key]) continue;
        const c = defaultsCatalog[key];
        byKey[key] = {
            key,
            label: c.label || key,
            type: c.type || 'string',
            group: c.group_label || 'Other',
            choices: null,
        };
    }
    // Model-pointer rows are handled by the dedicated "Default models" section,
    // so drop them from the generic matrix to avoid duplicate controls.
    return Object.values(byKey)
        .filter((r) => !MODALITY_KEYS.has(r.key))
        .sort((a, b) => (a.group === b.group
            ? (a.label || a.key).localeCompare(b.label || b.key)
            : a.group.localeCompare(b.group)));
}

// ── Derived groups for rendering ────────────────────────────────────────────
const filteredGroups = computed(() => {
    const q = searchTerm.value.trim().toLowerCase();
    const grouped = {};
    for (const row of rows.value) {
        const pol = policy(row.key);
        if (activeStatus.value === 'pinned' && !pol.pinned) continue;
        if (activeStatus.value === 'locked' && !(pol.locked && !pol.pinned)) continue;
        if (activeStatus.value === 'custom' && !pol.pinned && !pol.locked) continue;

        if (q) {
            const hay = `${row.label} ${row.key} ${row.group}`.toLowerCase();
            if (!hay.includes(q)) continue;
        }
        (grouped[row.group] = grouped[row.group] || []).push(row);
    }
    return Object.entries(grouped)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([group, items]) => ({ group, items }));
});

const visibleCount = computed(() => filteredGroups.value.reduce((s, g) => s + g.items.length, 0));

function toggleGroup(group) {
    collapsedGroups.value[group] = !collapsedGroups.value[group];
}

// ── Default-value draft helpers ─────────────────────────────────────────────
function currentDefault(key) {
    return key in defaultsDraft.value ? defaultsDraft.value[key] : savedDefaults.value?.[key];
}
function setDefault(key, value) {
    defaultsDraft.value[key] = value;
}

// Option list for a default-model picker. The live profile catalog is
// authoritative, but a persisted value may reference a profile that is
// temporarily unavailable or renamed; without a synthetic option the native
// <select> would render blank even though a model IS configured.
function defaultModelOptions(key) {
    const models = modelsByKey.value[key] || [];
    const options = models.map((m) => ({ id: m.id, label: m.name || m.id }));
    const current = currentDefault(key);
    if (current && !options.some((o) => o.id === current)) {
        options.unshift({ id: current, label: `${current} (unavailable)` });
    }
    return options;
}

// ── Policy draft helpers ────────────────────────────────────────────────────
// Display state: the drafted value if the admin touched it, otherwise the
// SAVED policy — so an already-pinned/locked field renders correctly before any
// edit is made.
function policy(key) {
    if (key in policyDraft.value) return policyDraft.value[key];
    return policyOf(savedPolicies.value, key);
}
function ensurePolicy(key) {
    if (!policyDraft.value[key]) {
        const s = policyOf(savedPolicies.value, key);
        policyDraft.value[key] = { locked: s.locked, pinned: s.pinned, forcedValue: s.forcedValue };
    }
    return policyDraft.value[key];
}
function toggleLocked(key) {
    const p = ensurePolicy(key);
    p.locked = !p.locked;
}
function togglePinned(row) {
    const p = ensurePolicy(row.key);
    p.pinned = !p.pinned;
    if (p.pinned && (p.forcedValue === null || p.forcedValue === undefined)) {
        // Seed a sensible starting forced value from the current default/type.
        const def = currentDefault(row.key);
        if (def !== undefined && def !== null) p.forcedValue = def;
        else if (row.type === 'boolean') p.forcedValue = false;
        else if (row.type === 'integer' || row.type === 'int' || row.type === 'float') p.forcedValue = 0;
        else if (row.type === 'enum' && row.choices?.length) p.forcedValue = row.choices[0];
        else p.forcedValue = '';
    }
    if (!p.pinned) p.forcedValue = null;
}
function setForcedValue(row, value) {
    const p = ensurePolicy(row.key);
    if (['int', 'integer', 'float'].includes(row.type)) {
        const n = parseFloat(value);
        p.forcedValue = Number.isNaN(n) ? 0 : n;
    } else {
        p.forcedValue = value;
    }
}

// ── Dirty tracking ──────────────────────────────────────────────────────────
function defaultsDirty(key) {
    return key in defaultsDraft.value && JSON.stringify(defaultsDraft.value[key]) !== JSON.stringify(savedDefaults.value?.[key]);
}
function policyDirty(key) {
    if (!(key in policyDraft.value)) return false;
    const a = policyOf(savedPolicies.value, key);
    const b = policyDraft.value[key];
    return a.locked !== b.locked || a.pinned !== b.pinned || JSON.stringify(a.forcedValue) !== JSON.stringify(b.forcedValue);
}
const dirtyDefaultsCount = computed(() => Object.keys(defaultsDraft.value).filter(defaultsDirty).length);
const dirtyPolicyCount = computed(() => Object.keys(policyDraft.value).filter(policyDirty).length);
const dirtyCount = computed(() => dirtyDefaultsCount.value + dirtyPolicyCount.value);

const pinnedCount = computed(() => rows.value.filter((r) => policy(r.key).pinned).length);
const lockedCount = computed(() => rows.value.filter((r) => policy(r.key).locked && !policy(r.key).pinned).length);

// ── API ─────────────────────────────────────────────────────────────────────
async function loadModels(endpoint) {
    try {
        const res = await apiClient.get(endpoint);
        return Array.isArray(res.data) ? res.data : [];
    } catch {
        return [];
    }
}

async function loadAll() {
    loading.value = true;
    loadError.value = '';
    try {
        const [defaultsRes, policyRes] = await Promise.all([
            apiClient.get('/api/admin/user-defaults'),
            apiClient.get('/api/admin/settings-policy'),
            Promise.all(MODEL_MODALITIES.map(async (m) => {
                modelsByKey.value[m.key] = await loadModels(m.endpoint);
            })),
        ]);

        const defaultsData = defaultsRes.data || {};
        savedDefaults.value = defaultsData.defaults || {};
        defaultsDraft.value = {};

        const policyData = policyRes.data || {};
        const polMap = {};
        for (const [key, p] of Object.entries(policyData.policies || {})) {
            polMap[key] = { locked: !!p.locked, pinned: !!p.forced, forcedValue: p.forced_value };
        }
        savedPolicies.value = polMap;
        policyDraft.value = {};

        rows.value = buildRows(defaultsData.catalog || {}, policyData.fields || []);
    } catch (e) {
        loadError.value = e.response?.data?.detail || 'Failed to load configuration.';
        uiStore.addNotification(loadError.value, 'error');
    } finally {
        loading.value = false;
    }
}

async function saveAll() {
    if (dirtyCount.value === 0) {
        uiStore.addNotification('No changes to save.', 'info');
        return;
    }
    saving.value = true;
    try {
        // 1) Persist new-user defaults (only changed keys merged onto the doc).
        if (dirtyDefaultsCount.value > 0) {
            const merged = { ...savedDefaults.value };
            for (const key of Object.keys(defaultsDraft.value)) {
                if (defaultsDirty(key)) merged[key] = defaultsDraft.value[key];
            }
            await adminStore.updateNewUserDefaults(merged);
            savedDefaults.value = merged;
            defaultsDraft.value = {};
        }

        // 2) Persist policies (only changed keys).
        if (dirtyPolicyCount.value > 0) {
            const payload = { policies: {} };
            for (const key of Object.keys(policyDraft.value)) {
                if (!policyDirty(key)) continue;
                const p = policyDraft.value[key];
                payload.policies[key] = {
                    locked: p.locked,
                    forced: p.pinned,
                    forced_value: p.pinned ? p.forcedValue : null,
                };
            }
            const res = await apiClient.put('/api/admin/settings-policy', payload);
            const polMap = {};
            for (const [key, p] of Object.entries(res.data.policies || {})) {
                polMap[key] = { locked: !!p.locked, pinned: !!p.forced, forcedValue: p.forced_value };
            }
            savedPolicies.value = polMap;
            policyDraft.value = {};
        }

        uiStore.addNotification('Configuration saved.', 'success');
    } catch (e) {
        uiStore.addNotification(e.response?.data?.detail || 'Failed to save configuration.', 'error');
    } finally {
        saving.value = false;
    }
}

async function applyToAllUsers() {
    applying.value = true;
    try {
        const res = await apiClient.post('/api/admin/settings-policy/apply');
        const updated = res.data.updated_users ?? 0;
        const forcedFields = res.data.forced_fields ?? 0;
        uiStore.addNotification(
            `Pinned values applied — ${forcedFields} field(s), ${updated} user(s) updated.`,
            'success'
        );
    } catch (e) {
        uiStore.addNotification(e.response?.data?.detail || 'Failed to apply pinned values.', 'error');
    } finally {
        applying.value = false;
    }
}

function discardAll() {
    defaultsDraft.value = {};
    policyDraft.value = {};
}

const landingValue = computed(() => currentDefault('first_page') || 'feed');

onMounted(loadAll);
</script>

<template>
    <div class="h-full flex flex-col overflow-hidden">
        <!-- Sticky toolbar -->
        <div class="shrink-0 px-4 sm:px-6 py-4 border-b space-y-3" style="border-color: var(--border-main); background-color: var(--bg-card);">
            <div class="flex items-start justify-between gap-4 flex-wrap">
                <div class="min-w-0">
                    <h3 class="text-base font-black uppercase tracking-wider flex items-center gap-2" style="color: var(--text-main);">
                        <IconShieldCheck class="w-5 h-5 text-indigo-500" />
                        Default Behavior &amp; Policy
                    </h3>
                    <p class="text-[11px] mt-0.5" style="color: var(--text-dim);">
                        The single place to control <strong>everything user-related</strong>: each setting's default value for
                        new users, plus whether users may edit it (free/locked) or have it pinned to an admin value.
                    </p>
                </div>
                <div class="flex items-center gap-2 shrink-0 flex-wrap">
                    <span class="px-2.5 py-1 rounded-lg text-[10px] font-black uppercase bg-amber-100 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300">
                        {{ pinnedCount }} pinned
                    </span>
                    <span class="px-2.5 py-1 rounded-lg text-[10px] font-black uppercase bg-blue-100 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300">
                        {{ lockedCount }} locked
                    </span>
                    <button type="button" @click="applyToAllUsers"
                            class="btn btn-secondary btn-sm flex items-center gap-1.5"
                            :disabled="applying || loading"
                            title="Push every pinned value onto all existing users now">
                        <IconCheckCircle class="w-4 h-4" />
                        <span>{{ applying ? 'Applying…' : 'Apply pinned to all users' }}</span>
                    </button>
                    <button v-if="dirtyCount > 0" type="button" @click="discardAll"
                            class="btn btn-secondary btn-sm flex items-center gap-1.5" :disabled="saving">
                        <IconArrowPath class="w-4 h-4" />
                        <span>Discard ({{ dirtyCount }})</span>
                    </button>
                    <button type="button" @click="saveAll"
                            class="btn btn-primary btn-sm"
                            :disabled="saving || dirtyCount === 0">
                        {{ saving ? 'Saving…' : `Save${dirtyCount > 0 ? ` (${dirtyCount})` : ''}` }}
                    </button>
                </div>
            </div>

            <!-- Filters -->
            <div class="flex items-center gap-2 flex-wrap">
                <div class="relative flex-1 min-w-[200px] max-w-md">
                    <IconMagnifyingGlass class="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" style="color: var(--text-dim);" />
                    <input v-model="searchTerm" type="text" placeholder="Search settings…"
                           class="input-field pl-9 w-full text-sm" />
                </div>
                <div class="flex items-center gap-1">
                    <button v-for="st in [
                            { id: 'all', label: 'All' },
                            { id: 'custom', label: 'Customized' },
                            { id: 'pinned', label: 'Pinned' },
                            { id: 'locked', label: 'Locked' },
                        ]" :key="st.id" type="button" @click="activeStatus = st.id"
                        class="px-2.5 py-1 rounded-lg text-[11px] font-bold whitespace-nowrap transition-colors cursor-pointer border"
                        :class="activeStatus === st.id ? 'bg-emerald-600 text-white border-emerald-600 shadow-sm' : 'themed-btn-surface'">
                        {{ st.label }}
                    </button>
                </div>
                <span class="text-[11px] font-mono ml-auto shrink-0" style="color: var(--text-dim);">
                    {{ visibleCount }} / {{ rows.length }} settings
                </span>
            </div>
        </div>

        <!-- Body -->
        <div class="flex-1 min-h-0 overflow-y-auto custom-scrollbar p-4 sm:p-6 space-y-5">
            <!-- Loading spinner -->
            <div v-if="loading" class="flex flex-col items-center justify-center py-24 gap-4">
                <IconAnimateSpin class="w-10 h-10 text-indigo-500" />
                <p class="text-sm font-bold" style="color: var(--text-dim);">Loading configuration…</p>
            </div>

            <div v-else-if="loadError" class="text-center py-16">
                <p class="text-sm font-bold text-red-500">{{ loadError }}</p>
                <button @click="loadAll" class="btn btn-secondary btn-sm mt-3">Retry</button>
            </div>

            <template v-else>
                <!-- ─── Landing page ─── -->
                <section class="rounded-2xl border overflow-hidden" style="border-color: var(--border-main);">
                    <header class="px-4 py-3 border-b flex items-center gap-2" style="border-color: var(--border-main); background-color: var(--bg-app);">
                        <IconHome class="w-4 h-4 text-emerald-500" />
                        <h4 class="text-sm font-black uppercase tracking-wider" style="color: var(--text-main);">Landing page</h4>
                    </header>
                    <div class="p-4 space-y-2">
                        <div v-for="group in landingGroups" :key="group.label" class="flex items-start gap-2">
                            <span class="w-16 shrink-0 pt-2 text-[9px] font-black uppercase tracking-widest" style="color: var(--text-dim);">{{ group.label }}</span>
                            <div class="flex flex-wrap gap-1.5">
                                <button v-for="opt in group.options" :key="opt.value"
                                        @click="setDefault('first_page', opt.value)"
                                        class="px-2.5 py-1.5 rounded-lg border text-[11px] font-bold text-center transition-all"
                                        :class="landingValue === opt.value ? 'ring-2 ring-indigo-400' : ''"
                                        :style="{
                                            borderColor: 'var(--border-main)',
                                            backgroundColor: landingValue === opt.value ? 'var(--brand-primary)' : 'var(--bg-app)',
                                            color: landingValue === opt.value ? 'var(--brand-text-on-primary)' : 'var(--text-main)'
                                        }">
                                    {{ opt.label }}
                                </button>
                            </div>
                        </div>
                    </div>
                </section>

                <!-- ─── Default models ─── -->
                <section class="rounded-2xl border overflow-hidden" style="border-color: var(--border-main);">
                    <header class="px-4 py-3 border-b flex items-center gap-2" style="border-color: var(--border-main); background-color: var(--bg-app);">
                        <IconCpuChip class="w-4 h-4 text-indigo-500" />
                        <h4 class="text-sm font-black uppercase tracking-wider" style="color: var(--text-main);">Default models</h4>
                    </header>
                    <div class="p-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <div v-for="m in MODEL_MODALITIES" :key="m.key"
                             class="flex flex-col gap-1.5 px-3 py-2.5 rounded-xl border"
                             style="border-color: var(--border-main); background-color: var(--bg-app);">
                            <label class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">{{ m.label }}</label>
                            <select class="input-field text-xs flex-1"
                                    :value="currentDefault(m.key) || ''"
                                    @change="setDefault(m.key, $event.target.value || null)">
                                <option value="">- Binding default -</option>
                                <option v-for="opt in defaultModelOptions(m.key)" :key="opt.id" :value="opt.id">
                                    {{ opt.label }}
                                </option>
                            </select>
                        </div>
                    </div>
                </section>

                <!-- ─── Fused per-setting matrix ─── -->
                <section class="rounded-2xl border overflow-hidden" style="border-color: var(--border-main);">
                    <header class="px-4 py-3 border-b flex items-center gap-2" style="border-color: var(--border-main); background-color: var(--bg-app);">
                        <IconCog class="w-4 h-4 text-amber-500" />
                        <h4 class="text-sm font-black uppercase tracking-wider" style="color: var(--text-main);">Settings · default &amp; policy</h4>
                    </header>

                    <div v-if="filteredGroups.length === 0" class="text-center py-10 text-sm italic" style="color: var(--text-dim);">
                        No settings match the current filters.
                    </div>

                    <div v-for="grp in filteredGroups" :key="grp.group" class="border-t first:border-t-0" style="border-color: var(--border-main);">
                        <button type="button" @click="toggleGroup(grp.group)"
                                class="w-full flex items-center justify-between px-4 py-2.5 hover:bg-black/5 dark:hover:bg-white/5 transition-colors text-left">
                            <span class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">{{ grp.group }}</span>
                            <span class="text-[10px] font-mono px-1.5 py-0.5 rounded-full" style="background-color: var(--bg-hover); color: var(--text-dim);">
                                {{ grp.items.length }}
                            </span>
                        </button>

                        <div v-if="!collapsedGroups[grp.group]" class="divide-y" style="border-color: var(--border-muted);">
                            <div v-for="row in grp.items" :key="row.key"
                                 class="px-4 py-3 grid grid-cols-1 lg:grid-cols-12 gap-3 items-center"
                                 style="border-color: var(--border-muted);">
                                <!-- Label -->
                                <div class="lg:col-span-3 min-w-0">
                                    <div class="text-sm font-bold truncate" :title="row.key" style="color: var(--text-main);">{{ row.label }}</div>
                                    <div class="text-[10px] font-mono truncate" style="color: var(--text-dim);">{{ row.key }}</div>
                                </div>

                                <!-- Default value control -->
                                <div class="lg:col-span-3 min-w-0">
                                    <label class="text-[9px] font-black uppercase tracking-widest block mb-0.5" style="color: var(--text-dim);">Default (new users)</label>
                                    <input v-if="row.type === 'boolean'" type="checkbox" class="checkbox"
                                           :checked="!!currentDefault(row.key)"
                                           @change="setDefault(row.key, $event.target.checked)" />
                                    <select v-else-if="row.type === 'enum' && row.choices?.length" class="input-field !py-1 text-xs w-full"
                                            :value="currentDefault(row.key) ?? ''"
                                            @change="setDefault(row.key, $event.target.value)">
                                        <option value="">—</option>
                                        <option v-for="ch in row.choices" :key="ch" :value="ch">{{ ch }}</option>
                                    </select>
                                    <input v-else-if="['int','integer','float'].includes(row.type)" type="number"
                                           :step="row.type === 'float' ? '0.1' : '1'"
                                           class="input-field !py-1 text-xs w-full font-mono"
                                           :value="currentDefault(row.key) ?? ''"
                                           @input="setDefault(row.key, $event.target.value)" />
                                    <input v-else type="text" class="input-field !py-1 text-xs w-full"
                                           placeholder="—"
                                           :value="currentDefault(row.key) ?? ''"
                                           @input="setDefault(row.key, $event.target.value)" />
                                    <span v-if="defaultsDirty(row.key)" class="text-[9px] font-bold text-amber-500">● changed</span>
                                </div>

                                <!-- Lock toggle -->
                                <div class="lg:col-span-2 flex items-center gap-2">
                                    <button type="button" @click="toggleLocked(row.key)"
                                            class="relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors duration-200"
                                            :class="policy(row.key).locked ? 'bg-red-600' : 'bg-bg-hover'"
                                            :title="policy(row.key).locked ? 'Unlock (user may edit)' : 'Lock (user cannot edit)'">
                                        <span :class="[policy(row.key).locked ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 my-[2px] ml-[2px]']"></span>
                                    </button>
                                    <span class="text-[10px] font-bold uppercase flex items-center gap-1" :class="policy(row.key).locked ? 'text-red-600 dark:text-red-400' : ''" style="color: var(--text-dim);">
                                        <IconLock v-if="policy(row.key).locked" class="w-3 h-3" />
                                        <IconLockOpen v-else class="w-3 h-3" />
                                        {{ policy(row.key).locked ? 'Locked' : 'Free' }}
                                    </span>
                                </div>

                                <!-- Pin toggle -->
                                <div class="lg:col-span-2 flex items-center gap-2">
                                    <button type="button" @click="togglePinned(row)"
                                            class="relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors duration-200"
                                            :class="policy(row.key).pinned ? 'bg-amber-500' : 'bg-bg-hover'"
                                            :title="policy(row.key).pinned ? 'Unpin the forced value' : 'Pin to an admin-forced value'">
                                        <span :class="[policy(row.key).pinned ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 my-[2px] ml-[2px]']"></span>
                                    </button>
                                    <span class="text-[10px] font-bold uppercase" :class="policy(row.key).pinned ? 'text-amber-600 dark:text-amber-400' : ''" style="color: var(--text-dim);">
                                        {{ policy(row.key).pinned ? 'Pinned' : 'User' }}
                                    </span>
                                </div>

                                <!-- Forced value editor -->
                                <div class="lg:col-span-2 min-w-0">
                                    <div v-if="policy(row.key).pinned" class="flex items-center gap-2">
                                        <input v-if="row.type === 'boolean'" type="checkbox" class="checkbox"
                                               :checked="!!policy(row.key).forcedValue"
                                               @change="setForcedValue(row, $event.target.checked)" />
                                        <select v-else-if="row.type === 'enum' && row.choices?.length" class="input-field !py-1 text-xs w-full"
                                                :value="policy(row.key).forcedValue ?? ''"
                                                @change="setForcedValue(row, $event.target.value)">
                                            <option v-for="ch in row.choices" :key="ch" :value="ch">{{ ch }}</option>
                                        </select>
                                        <input v-else-if="['int','integer','float'].includes(row.type)" type="number"
                                               :step="row.type === 'float' ? '0.01' : '1'"
                                               class="input-field !py-1 text-xs w-full font-mono"
                                               :value="policy(row.key).forcedValue ?? 0"
                                               @input="setForcedValue(row, $event.target.value)" />
                                        <input v-else type="text" class="input-field !py-1 text-xs w-full font-mono"
                                               placeholder="Forced value…"
                                               :value="policy(row.key).forcedValue ?? ''"
                                               @input="setForcedValue(row, $event.target.value)" />
                                    </div>
                                    <span v-else class="text-[10px] italic" style="color: var(--text-dim);">user may edit</span>
                                    <span v-if="policyDirty(row.key)" class="text-[9px] font-bold text-amber-500">● changed</span>
                                </div>
                            </div>
                        </div>
                    </div>
                </section>
            </template>
        </div>
    </div>
</template>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
.themed-btn-surface { background-color: var(--brand-bg-elevated); border-color: var(--brand-border-main); color: var(--brand-text-dim); }
.themed-btn-surface:hover { background-color: var(--brand-bg-hover); color: var(--brand-text-main); }
</style>

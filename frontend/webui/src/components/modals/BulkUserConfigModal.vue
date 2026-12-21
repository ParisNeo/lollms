
<script setup>
import { computed, onMounted, ref } from 'vue';
import { storeToRefs } from 'pinia';
import { useAdminStore } from '../../stores/admin';
import { useUiStore } from '../../stores/ui';
import apiClient from '../../services/api';
import { groupLandingPages } from '../../utils/landingPages';
import IconUserGroup from '../../assets/icons/IconUserGroup.vue';
import IconXCircle from '../../assets/icons/IconXCircle.vue';
import IconCog from '../../assets/icons/IconCog.vue';
import IconHome from '../../assets/icons/IconHome.vue';
import IconCpuChip from '../../assets/icons/IconCpuChip.vue';
import IconMagnifyingGlass from '../../assets/icons/IconMagnifyingGlass.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';

const adminStore = useAdminStore();
const uiStore = useUiStore();
const { userDefaultsCatalog } = storeToRefs(adminStore);

const props = defineProps({
    userIds: { type: Array, default: () => [] },
    users: { type: Array, default: () => [] },
});

const emit = defineEmits(['close', 'applied']);

const MODEL_MODALITIES = [
    { key: 'lollms_model_name', label: 'LLM (Text)', endpoint: '/api/config/llm-models' },
    { key: 'tti_binding_model_name', label: 'TTI (Image)', endpoint: '/api/config/tti-models' },
    { key: 'tts_binding_model_name', label: 'TTS (Speech)', endpoint: '/api/config/tts-models' },
    { key: 'stt_binding_model_name', label: 'STT (Transcription)', endpoint: '/api/config/stt-models' },
    { key: 'ttv_binding_model_name', label: 'TTV (Video)', endpoint: '/api/config/ttv-models' },
    // TTM (music) has no per-user model column — a picker here could not persist.
];
const MODALITY_KEYS = new Set(MODEL_MODALITIES.map((m) => m.key));

const landingGroups = groupLandingPages();

// Enum columns the generic settings registry reports as plain strings.
const ENUM_CHOICES = {
    reasoning_effort: ['low', 'medium', 'high', 'max'],
};

// ── Loading state ───────────────────────────────────────────────────────────
const isLoading = ref(true);
const isApplying = ref(false);
const loadError = ref('');

const modelsByKey = ref({});
const isLoadingModels = ref(true);
const seedUser = ref(null);
const seedConfig = ref({});

// ── Staging ─────────────────────────────────────────────────────────────────
// ``staged`` holds ONLY the fields the admin explicitly chose to force. A key
// absent from it is left untouched on every target user — that is the whole
// point of this modal: surgical overrides, not a full config replacement.
const staged = ref({});
// 'surgical' → start empty, stage field by field.
// 'clone'    → pre-stage the seed user's whole config (then unstage what you
//              do not want to copy).
const mode = ref('surgical');

const searchTerm = ref('');
const statusFilter = ref('all'); // 'all' | 'staged'
const collapsedGroups = ref({});
const jsonDrafts = ref({});
const jsonErrors = ref({});

const selectedUsernames = computed(() => (props.users || []).slice(0, 12).map((u) => u.username));
const selectedCount = computed(() => (props.userIds || []).length);
const seedUsername = computed(
    () => seedUser.value?.username || (props.users || [])[0]?.username || ''
);

// ── Catalog → renderable rows ───────────────────────────────────────────────
// Model pointers and the landing destination get dedicated sections, so they
// are excluded from the generic matrix. Flags that are not real ``User``
// columns (``persistable === false``) cannot be written per-user and are hidden.
const rows = computed(() => {
    const catalog = userDefaultsCatalog.value || {};
    return Object.values(catalog)
        .filter((entry) => entry && entry.key)
        .filter((entry) => entry.persistable !== false)
        .filter((entry) => !MODALITY_KEYS.has(entry.key) && entry.key !== 'first_page')
        .map((entry) => ({
            key: entry.key,
            label: entry.label || entry.key,
            type: ENUM_CHOICES[entry.key] ? 'enum' : (entry.type || 'string'),
            choices: ENUM_CHOICES[entry.key] || null,
            group: entry.group_label || 'Other',
        }))
        .sort((a, b) => (a.group === b.group
            ? a.label.localeCompare(b.label)
            : a.group.localeCompare(b.group)));
});

const filteredGroups = computed(() => {
    const query = searchTerm.value.trim().toLowerCase();
    const grouped = {};
    for (const row of rows.value) {
        if (statusFilter.value === 'staged' && !isStaged(row.key)) continue;
        if (query) {
            const haystack = `${row.label} ${row.key} ${row.group}`.toLowerCase();
            if (!haystack.includes(query)) continue;
        }
        (grouped[row.group] ||= []).push(row);
    }
    return Object.entries(grouped)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([group, items]) => ({ group, items }));
});

const visibleCount = computed(
    () => filteredGroups.value.reduce((total, group) => total + group.items.length, 0)
);

function toggleGroup(group) {
    collapsedGroups.value[group] = !collapsedGroups.value[group];
}

// ── Staging helpers ─────────────────────────────────────────────────────────
function isStaged(key) {
    return key in staged.value;
}

function stageValue(key, value) {
    staged.value[key] = value;
}

// Picking a model is itself the act of "forcing" that modality: an admin who
// changes the LLM model has clearly changed it, so staging the value on change
// keeps the select usable without a mandatory pre-click on the Force chip.
function onModalityChange(key, value) {
    stageValue(key, value || null);
}

function unstage(key) {
    delete staged.value[key];
    delete jsonDrafts.value[key];
    delete jsonErrors.value[key];
}

function toggleStage(row) {
    if (isStaged(row.key)) {
        unstage(row.key);
        return;
    }
    stageValue(row.key, defaultStageValue(row));
    if (row.type === 'json') syncJsonDraft(row.key);
}

// Seed a freshly staged field from the seed user's live value so the admin
// starts from something realistic instead of a blank control.
function defaultStageValue(row) {
    const seed = seedConfig.value?.[row.key];
    if (seed !== undefined && seed !== null) return seed;
    if (row.type === 'boolean') return false;
    if (row.type === 'integer' || row.type === 'float' || row.type === 'int') return 0;
    if (row.type === 'json') return {};
    if (row.type === 'enum' && row.choices?.length) return row.choices[0];
    return '';
}

function stageNumber(row, raw) {
    if (raw === '' || raw === null || raw === undefined) {
        stageValue(row.key, null);
        return;
    }
    const parsed = row.type === 'float' ? parseFloat(raw) : parseInt(raw, 10);
    if (Number.isNaN(parsed)) return;
    stageValue(row.key, parsed);
}

function syncJsonDraft(key) {
    jsonDrafts.value[key] = JSON.stringify(staged.value[key] ?? {}, null, 2);
    delete jsonErrors.value[key];
}

function updateJsonDraft(row, text) {
    jsonDrafts.value[row.key] = text;
    try {
        stageValue(row.key, JSON.parse(text));
        delete jsonErrors.value[row.key];
    } catch {
        jsonErrors.value[row.key] = 'Invalid JSON — this field will not be applied.';
    }
}

// ── Mode switching ──────────────────────────────────────────────────────────
function seedJsonDrafts() {
    for (const row of rows.value) {
        if (row.type === 'json' && isStaged(row.key)) syncJsonDraft(row.key);
    }
}

function stageFullSeedConfig() {
    const next = {};
    for (const modality of MODEL_MODALITIES) {
        const value = seedConfig.value?.[modality.key];
        if (value !== undefined) next[modality.key] = value;
    }
    if (seedConfig.value?.first_page !== undefined) {
        next.first_page = seedConfig.value.first_page;
    }
    for (const row of rows.value) {
        const value = seedConfig.value?.[row.key];
        if (value !== undefined) next[row.key] = value;
    }
    staged.value = next;
    seedJsonDrafts();
}

function discardStaged() {
    staged.value = {};
    jsonDrafts.value = {};
    jsonErrors.value = {};
}

function setMode(nextMode) {
    if (mode.value === nextMode) return;
    if (nextMode === 'clone' && Object.keys(seedConfig.value).length === 0) {
        // Never enter clone mode without a template: it would silently stage
        // nothing and look like a no-op Apply.
        uiStore.addNotification('The reference user configuration is not loaded yet.', 'warning');
        return;
    }
    mode.value = nextMode;
    discardStaged();
    if (nextMode === 'clone') stageFullSeedConfig();
}

// ── Display helpers ─────────────────────────────────────────────────────────
function labelFor(key) {
    const modality = MODEL_MODALITIES.find((m) => m.key === key);
    if (modality) return modality.label;
    if (key === 'first_page') return 'Landing page';
    return userDefaultsCatalog.value?.[key]?.label || key;
}

function formatSeed(key) {
    const value = seedConfig.value?.[key];
    if (value === undefined) return 'not set';
    if (value === null) return 'null';
    if (typeof value === 'object') return JSON.stringify(value);
    return String(value);
}

const stagedEntries = computed(
    () => Object.keys(staged.value).map((key) => ({ key, label: labelFor(key) }))
);
const stagedCount = computed(() => stagedEntries.value.length);
const hasJsonError = computed(() => Object.keys(jsonErrors.value).length > 0);
const landingValue = computed(() => (isStaged('first_page') ? staged.value.first_page : null));
const disposedMode = computed(() => (mode.value === 'clone' ? 'full clone' : 'surgical override'));

// ── Data loading ────────────────────────────────────────────────────────────
async function loadModels(endpoint) {
    try {
        const res = await apiClient.get(endpoint);
        return Array.isArray(res.data) ? res.data : [];
    } catch {
        return [];
    }
}

// The currently-selected profile id for a modality picker: the staged override
// when the admin forced the field, otherwise the seed user's live value.
function modalitySelectValue(key) {
    const raw = isStaged(key) ? staged.value[key] : seedConfig.value?.[key];
    return raw ?? '';
}

// Option list for a modality picker. The live profile catalog is authoritative,
// but the currently-selected value may point at a profile that is temporarily
// unavailable or renamed (legacy id). Without a synthetic option the native
// <select> would render blank even though a model is actually configured, so we
// always surface the current value as a selectable entry when it is missing.
function modalityOptions(key) {
    const models = modelsByKey.value[key] || [];
    const options = models.map((m) => ({ id: m.id, label: m.name || m.id }));
    const current = modalitySelectValue(key);
    if (current && !options.some((o) => o.id === current)) {
        options.unshift({ id: current, label: `${current} (unavailable)` });
    }
    return options;
}

async function loadAllModels() {
    try {
        await Promise.all(MODEL_MODALITIES.map(async (modality) => {
            modelsByKey.value[modality.key] = await loadModels(modality.endpoint);
        }));
    } finally {
        isLoadingModels.value = false;
    }
}

// Load the FIRST selected user's live configuration. It is used purely as a
// reference (and as the clone template) — it never pre-stages anything while in
// surgical mode.
async function loadSeed() {
    const firstId = (props.userIds || [])[0];
    if (!firstId) return;
    try {
        const res = await adminStore.fetchUserConfig(firstId);
        seedUser.value = res;
        seedConfig.value = res?.config || {};
    } catch (e) {
        loadError.value = e.response?.data?.detail || 'Failed to load the seed user configuration.';
    }
}

// ── Apply ───────────────────────────────────────────────────────────────────
async function apply() {
    if (hasJsonError.value) {
        uiStore.addNotification('Fix the invalid JSON field(s) before applying.', 'warning');
        return;
    }
    if (stagedCount.value === 0) {
        uiStore.addNotification('Force at least one setting first.', 'warning');
        return;
    }
    const confirmed = await uiStore.showConfirmation({
        title: `Force ${stagedCount.value} setting(s) on ${selectedCount.value} user(s)?`,
        message: `Only the ${stagedCount.value} staged setting(s) will be written. Every other setting on each user stays exactly as it is.`,
        confirmText: 'Apply',
        danger: true,
    });
    if (!confirmed.confirmed) return;

    isApplying.value = true;
    try {
        await adminStore.bulkApplyUserConfig([...props.userIds], { ...staged.value });
        emit('applied');
        emit('close');
    } catch (e) {
        uiStore.addNotification(e.response?.data?.detail || 'Bulk apply failed.', 'error');
    } finally {
        isApplying.value = false;
    }
}

onMounted(async () => {
    try {
        await Promise.all([
            adminStore.fetchNewUserDefaults(),
            loadAllModels(),
            loadSeed(),
        ]);
    } finally {
        isLoading.value = false;
    }
});
</script>

<template>
    <div class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm"
         @click.self="emit('close')">
        <div class="w-full max-w-5xl max-h-[92vh] rounded-2xl shadow-2xl overflow-hidden border flex flex-col"
             style="background-color: var(--bg-card); border-color: var(--border-main);">
            <!-- Header -->
            <div class="px-5 py-3 border-b flex items-start justify-between gap-3 shrink-0"
                 style="border-color: var(--border-main);">
                <div class="min-w-0">
                    <h3 class="text-sm font-black uppercase tracking-wider flex items-center gap-2" style="color: var(--text-main);">
                        <IconUserGroup class="w-4 h-4 text-emerald-500" />
                        Force settings on {{ selectedCount }} user(s)
                    </h3>
                    <p class="text-[11px] mt-0.5 truncate" style="color: var(--text-dim);">
                        <template v-if="seedUsername">Reference: <strong>{{ seedUsername }}</strong> · </template>
                        {{ selectedUsernames.join(', ') }}<template v-if="(users || []).length > 12"> …</template>
                    </p>
                </div>
                <button @click="emit('close')" class="p-1.5 rounded-lg themed-btn-surface" title="Close">
                    <IconXCircle class="w-5 h-5" />
                </button>
            </div>

            <!-- Mode selector -->
            <div class="px-5 py-2.5 border-b flex items-center gap-2 flex-wrap shrink-0"
                 style="border-color: var(--border-main); background-color: var(--bg-app);">
                <span class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">Mode</span>
                <button type="button" @click="setMode('surgical')"
                        class="px-3 py-1.5 rounded-lg text-[11px] font-bold border transition-colors"
                        :class="mode === 'surgical' ? 'bg-indigo-600 text-white border-indigo-600' : 'themed-btn-surface'">
                    Only what I change
                </button>
                <button type="button" @click="setMode('clone')"
                        :disabled="!seedUsername"
                        class="px-3 py-1.5 rounded-lg text-[11px] font-bold border transition-colors disabled:opacity-40"
                        :class="mode === 'clone' ? 'bg-indigo-600 text-white border-indigo-600' : 'themed-btn-surface'">
                    Clone full config of {{ seedUsername || 'seed user' }}
                </button>
                <button v-if="stagedCount > 0" type="button" @click="discardStaged"
                        class="ml-auto btn btn-secondary btn-sm flex items-center gap-1.5">
                    <IconArrowPath class="w-3.5 h-3.5" />
                    <span>Discard ({{ stagedCount }})</span>
                </button>
            </div>

            <!-- Body -->
            <div class="flex-1 min-h-0 overflow-y-auto custom-scrollbar p-5 space-y-5">
                <div v-if="isLoading" class="text-sm text-center py-12" style="color: var(--text-dim);">
                    Loading configuration catalog…
                </div>

                <div v-else-if="loadError" class="text-center py-12">
                    <p class="text-sm font-bold text-red-500">{{ loadError }}</p>
                    <button @click="emit('close')" class="btn btn-secondary btn-sm mt-3">Close</button>
                </div>

                <template v-else>
                    <p class="text-[11px] rounded-xl border px-3 py-2"
                       style="border-color: var(--border-main); background-color: var(--bg-app); color: var(--text-dim);">
                        <strong>Nothing is written unless you stage it.</strong>
                        Use the <em>Force</em> switch on each row to pin that one parameter on the selected users;
                        everything else keeps each user's current value. This writes values only — to also prevent
                        users from changing them afterwards, pin the same field in
                        <strong>Default Behavior → Settings Policy</strong>.
                    </p>

                    <!-- Landing page -->
                    <section class="space-y-2">
                        <div class="flex items-center justify-between gap-2 flex-wrap">
                            <h4 class="text-[11px] font-black uppercase tracking-widest flex items-center gap-1.5" style="color: var(--text-dim);">
                                <IconHome class="w-3.5 h-3.5 text-emerald-500" /> Landing page
                            </h4>
                            <button v-if="isStaged('first_page')" type="button" @click="unstage('first_page')"
                                    class="text-[10px] font-bold uppercase text-amber-500">leave unchanged</button>
                        </div>
                        <div class="space-y-2">
                            <div v-for="group in landingGroups" :key="group.label" class="flex items-start gap-2">
                                <span class="w-16 shrink-0 pt-2 text-[9px] font-black uppercase tracking-widest" style="color: var(--text-dim);">{{ group.label }}</span>
                                <div class="flex flex-wrap gap-1.5">
                                    <button v-for="opt in group.options" :key="opt.value" type="button"
                                            @click="stageValue('first_page', opt.value)"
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
                        <p class="text-[10px]" style="color: var(--text-dim);">
                            Seed value: <span class="font-mono">{{ formatSeed('first_page') }}</span>
                        </p>
                    </section>

                    <!-- Default models -->
                    <section class="space-y-2">
                        <h4 class="text-[11px] font-black uppercase tracking-widest flex items-center gap-1.5" style="color: var(--text-dim);">
                            <IconCpuChip class="w-3.5 h-3.5 text-indigo-500" /> Default models
                        </h4>
                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                            <div v-for="modality in MODEL_MODALITIES" :key="modality.key"
                                 class="flex flex-col gap-1.5 px-3 py-2 rounded-xl border"
                                 style="border-color: var(--border-main); background-color: var(--bg-app);"
                                 :class="isStaged(modality.key) ? 'ring-1 ring-indigo-400' : ''">
                                <div class="flex items-center justify-between gap-2">
                                    <label class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">
                                        {{ modality.label }}
                                    </label>
                                    <button type="button"
                                            @click="isStaged(modality.key) ? unstage(modality.key) : stageValue(modality.key, seedConfig[modality.key] ?? null)"
                                            class="px-2 py-0.5 rounded text-[9px] font-black uppercase border"
                                            :class="isStaged(modality.key) ? 'bg-amber-500 text-white border-amber-500' : 'themed-btn-surface'">
                                        {{ isStaged(modality.key) ? 'Forced' : 'Force' }}
                                    </button>
                                </div>
                                <select class="input-field text-xs"
                                        :value="modalitySelectValue(modality.key)"
                                        @change="onModalityChange(modality.key, $event.target.value)">
                                    <option value="">– Binding default –</option>
                                    <option v-for="opt in modalityOptions(modality.key)" :key="opt.id" :value="opt.id">
                                        {{ opt.label }}
                                    </option>
                                </select>
                                <span v-if="isLoadingModels" class="text-[9px]" style="color: var(--text-dim);">Loading models…</span>
                            </div>
                        </div>
                    </section>

                    <!-- Settings matrix -->
                    <section class="space-y-2">
                        <div class="flex items-center justify-between gap-2 flex-wrap">
                            <h4 class="text-[11px] font-black uppercase tracking-widest flex items-center gap-1.5" style="color: var(--text-dim);">
                                <IconCog class="w-3.5 h-3.5" /> Capabilities &amp; preferences
                            </h4>
                            <div class="flex items-center gap-2 flex-wrap">
                                <div class="relative">
                                    <IconMagnifyingGlass class="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" style="color: var(--text-dim);" />
                                    <input v-model="searchTerm" type="text" class="input-field !py-1 pl-8 text-xs w-56"
                                           placeholder="Filter settings…" />
                                </div>
                                <button v-for="filter in [{ id: 'all', label: 'All' }, { id: 'staged', label: `Staged (${stagedCount})` }]"
                                        :key="filter.id" type="button" @click="statusFilter = filter.id"
                                        class="px-2.5 py-1 rounded-lg text-[10px] font-bold border transition-colors"
                                        :class="statusFilter === filter.id ? 'bg-emerald-600 text-white border-emerald-600' : 'themed-btn-surface'">
                                    {{ filter.label }}
                                </button>
                                <span class="text-[10px] font-mono" style="color: var(--text-dim);">
                                    {{ visibleCount }} / {{ rows.length }}
                                </span>
                            </div>
                        </div>

                        <div v-if="filteredGroups.length === 0" class="text-center py-8 text-xs italic"
                             style="color: var(--text-dim);">
                            No settings match the current filters.
                        </div>

                        <div v-for="grp in filteredGroups" :key="grp.group" class="rounded-xl border overflow-hidden"
                             style="border-color: var(--border-main);">
                            <button type="button" @click="toggleGroup(grp.group)"
                                    class="w-full flex items-center justify-between px-3 py-2 hover:bg-black/5 dark:hover:bg-white/5 transition-colors text-left"
                                    style="background-color: var(--bg-app);">
                                <span class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">
                                    {{ grp.group }}
                                </span>
                                <span class="text-[10px] font-mono px-1.5 py-0.5 rounded-full"
                                      style="background-color: var(--bg-hover); color: var(--text-dim);">
                                    {{ grp.items.length }}
                                </span>
                            </button>

                            <div v-if="!collapsedGroups[grp.group]" class="divide-y" style="border-color: var(--border-muted);">
                                <div v-for="row in grp.items" :key="row.key"
                                     class="px-3 py-2.5 grid grid-cols-1 lg:grid-cols-12 gap-2 items-center"
                                     :style="{
                                         borderColor: 'var(--border-muted)',
                                         backgroundColor: isStaged(row.key) ? 'var(--bg-app)' : 'transparent'
                                     }">
                                    <!-- Label -->
                                    <div class="lg:col-span-4 min-w-0">
                                        <div class="text-xs font-bold truncate" :title="row.key" style="color: var(--text-main);">
                                            {{ row.label }}
                                        </div>
                                        <div class="text-[9px] font-mono truncate" style="color: var(--text-dim);">
                                            {{ row.key }} · seed {{ formatSeed(row.key) }}
                                        </div>
                                    </div>

                                    <!-- Force toggle -->
                                    <div class="lg:col-span-2">
                                        <button type="button" @click="toggleStage(row)"
                                                class="px-2.5 py-1 rounded-lg text-[10px] font-black uppercase border w-full transition-colors"
                                                :class="isStaged(row.key) ? 'bg-amber-500 text-white border-amber-500' : 'themed-btn-surface'"
                                                :title="isStaged(row.key) ? 'Stop forcing this field' : 'Force this field on the selected users'">
                                            {{ isStaged(row.key) ? 'Forced' : 'Force' }}
                                        </button>
                                    </div>

                                    <!-- Value editor -->
                                    <div class="lg:col-span-6 min-w-0">
                                        <input v-if="row.type === 'boolean'" type="checkbox" class="checkbox"
                                               :disabled="!isStaged(row.key)"
                                               :checked="isStaged(row.key) ? !!staged[row.key] : !!seedConfig[row.key]"
                                               @change="stageValue(row.key, $event.target.checked)" />

                                        <select v-else-if="row.type === 'enum' && row.choices?.length"
                                                class="input-field !py-1 text-xs w-full"
                                                :disabled="!isStaged(row.key)"
                                                :value="isStaged(row.key) ? (staged[row.key] ?? '') : (seedConfig[row.key] ?? '')"
                                                @change="stageValue(row.key, $event.target.value)">
                                            <option value="">—</option>
                                            <option v-for="choice in row.choices" :key="choice" :value="choice">{{ choice }}</option>
                                        </select>

                                        <input v-else-if="['int', 'integer', 'float'].includes(row.type)" type="number"
                                               :step="row.type === 'float' ? '0.1' : '1'"
                                               class="input-field !py-1 text-xs w-full font-mono"
                                               :disabled="!isStaged(row.key)"
                                               :value="isStaged(row.key) ? (staged[row.key] ?? '') : (seedConfig[row.key] ?? '')"
                                               @input="stageNumber(row, $event.target.value)" />

                                        <div v-else-if="row.type === 'json'" class="space-y-1">
                                            <textarea rows="3" class="input-field !py-1 text-[10px] w-full font-mono"
                                                      :disabled="!isStaged(row.key)"
                                                      :value="jsonDrafts[row.key] ?? ''"
                                                      :placeholder="isStaged(row.key) ? '{}' : 'Leave unchanged — press Force to edit'"
                                                      @input="updateJsonDraft(row, $event.target.value)"></textarea>
                                            <p v-if="jsonErrors[row.key]" class="text-[9px] font-bold text-red-500">
                                                {{ jsonErrors[row.key] }}
                                            </p>
                                        </div>

                                        <input v-else type="text" class="input-field !py-1 text-xs w-full"
                                               :disabled="!isStaged(row.key)"
                                               :placeholder="isStaged(row.key) ? '—' : 'Leave unchanged — press Force to edit'"
                                               :value="isStaged(row.key) ? (staged[row.key] ?? '') : (seedConfig[row.key] ?? '')"
                                               @input="stageValue(row.key, $event.target.value)" />
                                    </div>
                                </div>
                            </div>
                        </div>
                    </section>
                </template>
            </div>

            <!-- Footer -->
            <div class="px-5 py-3 border-t shrink-0 space-y-2"
                 style="border-color: var(--border-main); background-color: var(--bg-app);">
                <div v-if="stagedCount > 0" class="flex items-center gap-1.5 flex-wrap max-h-20 overflow-y-auto custom-scrollbar">
                    <span class="text-[9px] font-black uppercase tracking-widest" style="color: var(--text-dim);">Staged</span>
                    <span v-for="entry in stagedEntries" :key="entry.key"
                          class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border"
                          style="border-color: var(--border-main); background-color: var(--bg-card); color: var(--text-main);">
                        {{ entry.label }}
                        <button type="button" @click="unstage(entry.key)" class="text-red-500 font-black" title="Stop forcing">×</button>
                    </span>
                </div>
                <div class="flex items-center justify-between gap-2">
                    <span class="text-[10px] font-bold uppercase tracking-widest" style="color: var(--text-dim);">
                        {{ disposedMode }} · {{ stagedCount }} field(s) staged
                    </span>
                    <div class="flex items-center gap-2">
                        <button @click="emit('close')" class="btn btn-secondary btn-sm" :disabled="isApplying">Cancel</button>
                        <button @click="apply" class="btn btn-primary btn-sm"
                                :disabled="isApplying || stagedCount === 0 || hasJsonError">
                            {{ isApplying ? 'Applying…' : `Apply to ${selectedCount}` }}
                        </button>
                    </div>
                </div>
            </div>
        </div>
    </div>
</template>

<style scoped>
@reference "tailwindcss";
.themed-btn-surface { background-color: var(--brand-bg-elevated); border-color: var(--brand-border-main); color: var(--brand-text-dim); }
.themed-btn-surface:hover { background-color: var(--brand-bg-hover); color: var(--brand-text-main); }
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>

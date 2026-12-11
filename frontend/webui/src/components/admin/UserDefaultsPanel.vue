
<script setup>
import { computed, onMounted, ref } from 'vue';
import { storeToRefs } from 'pinia';
import { useAdminStore } from '../../stores/admin';
import { useUiStore } from '../../stores/ui';
import IconCog from '../../assets/icons/IconCog.vue';
import IconUserGroup from '../../assets/icons/IconUserGroup.vue';

const props = defineProps({
    selectedUserIds: { type: Array, default: () => [] },
    users: { type: Array, default: () => [] },
    // When embedded in the Default Behavior tab the bulk-apply section is
    // redundant (a dedicated seeded modal handles it), so it can be hidden.
    hideBulk: { type: Boolean, default: false },
});

const adminStore = useAdminStore();
const uiStore = useUiStore();
const { newUserDefaults, userDefaultsCatalog, isLoadingUserDefaults } = storeToRefs(adminStore);

// ── New-user defaults editor ────────────────────────────────────────────────
// A local draft mirrors the store document so the admin can edit freely before
// pressing Save. Only fields the operator touches are written back, so a field
// left untouched keeps whatever the backend already had.
const defaultsDraft = ref({});
const isSavingDefaults = ref(false);

// ── Bulk apply editor ───────────────────────────────────────────────────────
// `bulkDraft` holds the partial config to push onto the selected users. Each
// entry is `{ field, value }` so "no change" (field unset) is distinguishable
// from "set to null".
const bulkDraft = ref({});
const isApplyingBulk = ref(false);

// Human-friendly type label for a catalog entry.
function fieldType(entry) {
    return entry?.type || 'string';
}

// Group the catalog by its `group_label` for a tidy accordion-less layout.
const groupedCatalog = computed(() => {
    const catalog = userDefaultsCatalog.value || {};
    const groups = {};
    for (const key of Object.keys(catalog)) {
        const entry = catalog[key];
        const group = entry.group_label || 'Other';
        if (!groups[group]) groups[group] = [];
        groups[group].push(entry);
    }
    // Sort inside each group alphabetically by label.
    for (const group of Object.keys(groups)) {
        groups[group].sort((a, b) => (a.label || a.key).localeCompare(b.label || b.key));
    }
    return groups;
});

const groupNames = computed(() => Object.keys(groupedCatalog.value).sort((a, b) => a.localeCompare(b)));

// Search filter so an operator can jump to a specific capability quickly.
const defaultSearch = ref('');
function matchesSearch(entry) {
    if (!defaultSearch.value) return true;
    const q = defaultSearch.value.toLowerCase();
    return (entry.label || '').toLowerCase().includes(q) || (entry.key || '').toLowerCase().includes(q);
}

function getDefaultValue(key) {
    if (key in defaultsDraft.value) return defaultsDraft.value[key];
    return newUserDefaults.value?.[key] ?? null;
}

function setDefaultValue(key, value, type) {
    defaultsDraft.value[key] = coerce(value, type);
}

function coerce(value, type) {
    if (value === '' || value === undefined) return null;
    if (type === 'boolean') {
        if (typeof value === 'boolean') return value;
        return String(value).toLowerCase() === 'true';
    }
    if (type === 'integer') {
        const n = parseInt(value, 10);
        return Number.isNaN(n) ? null : n;
    }
    if (type === 'float') {
        const n = parseFloat(value);
        return Number.isNaN(n) ? null : n;
    }
    return value;
}

function dirtyDefaultCount() {
    return Object.keys(defaultsDraft.value).length;
}

function resetDefaultsDraft() {
    defaultsDraft.value = {};
}

async function saveDefaults() {
    if (dirtyDefaultCount() === 0) {
        uiStore.addNotification('No changes to save.', 'info');
        return;
    }
    isSavingDefaults.value = true;
    try {
        const merged = { ...(newUserDefaults.value || {}), ...defaultsDraft.value };
        await adminStore.updateNewUserDefaults(merged);
        defaultsDraft.value = {};
    } catch (e) {
        uiStore.addNotification(e.response?.data?.detail || 'Failed to save defaults.', 'error');
    } finally {
        isSavingDefaults.value = false;
    }
}

// ── Bulk apply ──────────────────────────────────────────────────────────────
function getBulkValue(key) {
    return bulkDraft.value[key];
}

function setBulkValue(key, value, type) {
    bulkDraft.value[key] = coerce(value, type);
}

function removeBulkField(key) {
    delete bulkDraft.value[key];
}

const bulkFieldCount = computed(() => Object.keys(bulkDraft.value).length);
const selectedCount = computed(() => (props.selectedUserIds || []).length);

const selectedUsernames = computed(() => {
    const idSet = new Set(props.selectedUserIds || []);
    return (props.users || []).filter((u) => idSet.has(u.id)).map((u) => u.username);
});

async function applyBulk() {
    if (selectedCount.value === 0) {
        uiStore.addNotification('Select at least one user in the Users tab first.', 'warning');
        return;
    }
    if (bulkFieldCount.value === 0) {
        uiStore.addNotification('Pick at least one setting to apply.', 'warning');
        return;
    }
    const confirmed = await uiStore.showConfirmation({
        title: `Apply to ${selectedCount.value} user(s)?`,
        message: `This will overwrite ${bulkFieldCount.value} setting(s) on the selected users.`,
        confirmText: 'Apply',
        danger: true,
    });
    if (!confirmed.confirmed) return;

    isApplyingBulk.value = true;
    try {
        await adminStore.bulkApplyUserConfig([...props.selectedUserIds], { ...bulkDraft.value });
        bulkDraft.value = {};
    } catch (e) {
        uiStore.addNotification(e.response?.data?.detail || 'Bulk apply failed.', 'error');
    } finally {
        isApplyingBulk.value = false;
    }
}

// ── Field picker: which catalog field to add to the bulk draft ──────────────
const bulkFieldToAdd = ref('');
const flatCatalog = computed(() => {
    const catalog = userDefaultsCatalog.value || {};
    return Object.values(catalog)
        .filter((e) => !(e.key in bulkDraft.value))
        .sort((a, b) => (a.label || a.key).localeCompare(b.label || b.key));
});

function addBulkField() {
    if (!bulkFieldToAdd.value) return;
    const entry = userDefaultsCatalog.value?.[bulkFieldToAdd.value];
    if (entry) {
        bulkDraft.value[entry.key] = entry.type === 'boolean' ? true : null;
    }
    bulkFieldToAdd.value = '';
}

onMounted(() => {
    adminStore.fetchNewUserDefaults(true);
});
</script>

<template>
    <div class="p-4 sm:p-6 space-y-6">
        <!-- ─── Section 1: New-user defaults ─── -->
        <section class="rounded-2xl border overflow-hidden" style="border-color: var(--border-main);">
            <header class="px-4 py-3 border-b flex items-center justify-between gap-3 flex-wrap"
                    style="border-color: var(--border-main); background-color: var(--bg-app);">
                <div class="flex items-center gap-2">
                    <IconCog class="w-4 h-4 text-indigo-500" />
                    <h3 class="text-sm font-black uppercase tracking-wider" style="color: var(--text-main);">
                        New-user defaults
                    </h3>
                </div>
                <div class="flex items-center gap-2">
                    <button v-if="dirtyDefaultCount() > 0" @click="resetDefaultsDraft"
                            class="btn btn-secondary btn-sm" :disabled="isSavingDefaults">
                        Discard ({{ dirtyDefaultCount() }})
                    </button>
                    <button @click="saveDefaults"
                            class="btn btn-primary btn-sm" :disabled="isSavingDefaults || dirtyDefaultCount() === 0">
                        {{ isSavingDefaults ? 'Saving…' : 'Save defaults' }}
                    </button>
                </div>
            </header>

            <div class="p-4 space-y-4">
                <p class="text-[11px]" style="color: var(--text-dim);">
                    These values are applied to <strong>every newly created user</strong> for any field the
                    create-user form leaves empty. Model pointers resolve against the configured bindings.
                </p>

                <input v-model="defaultSearch" type="text" class="input-field w-full max-w-sm"
                       placeholder="Filter settings…" />

                <div v-if="isLoadingUserDefaults" class="text-sm text-center py-6" style="color: var(--text-dim);">
                    Loading catalog…
                </div>

                <div v-else class="space-y-4">
                    <div v-for="groupName in groupNames" :key="groupName" class="space-y-2">
                        <template v-if="groupedCatalog[groupName].some(matchesSearch)">
                            <h4 class="text-[10px] font-black uppercase tracking-widest pt-2"
                                style="color: var(--text-dim);">{{ groupName }}</h4>
                            <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                                <div v-for="entry in groupedCatalog[groupName].filter(matchesSearch)"
                                     :key="entry.key"
                                     class="flex items-center justify-between gap-2 px-3 py-2 rounded-xl border"
                                     style="border-color: var(--border-main); background-color: var(--bg-app);"
                                     :class="(entry.key in defaultsDraft) ? 'ring-1 ring-indigo-400' : ''">
                                    <label :title="entry.key" class="text-xs font-semibold truncate" style="color: var(--text-main);">
                                        {{ entry.label || entry.key }}
                                    </label>

                                    <!-- Boolean -->
                                    <input v-if="fieldType(entry) === 'boolean'"
                                           type="checkbox"
                                           class="checkbox shrink-0"
                                           :checked="!!getDefaultValue(entry.key)"
                                           @change="setDefaultValue(entry.key, $event.target.checked, 'boolean')" />
                                    <!-- Integer / float -->
                                    <input v-else-if="fieldType(entry) === 'integer' || fieldType(entry) === 'float'"
                                           type="number"
                                           :step="fieldType(entry) === 'float' ? '0.1' : '1'"
                                           class="input-field w-24 shrink-0 text-xs"
                                           :value="getDefaultValue(entry.key)"
                                           @input="setDefaultValue(entry.key, $event.target.value, fieldType(entry))" />
                                    <!-- JSON -->
                                    <input v-else-if="fieldType(entry) === 'json'"
                                           type="text"
                                           class="input-field w-32 shrink-0 text-xs font-mono"
                                           placeholder="JSON"
                                           :value="getDefaultValue(entry.key)"
                                           @input="setDefaultValue(entry.key, $event.target.value, 'string')" />
                                    <!-- String -->
                                    <input v-else
                                           type="text"
                                           class="input-field w-32 shrink-0 text-xs"
                                           placeholder="—"
                                           :value="getDefaultValue(entry.key)"
                                           @input="setDefaultValue(entry.key, $event.target.value, 'string')" />
                                </div>
                            </div>
                        </template>
                    </div>
                </div>
            </div>
        </section>

        <!-- ─── Section 2: Bulk apply to selected users ─── -->
        <section v-if="!hideBulk" class="rounded-2xl border overflow-hidden" style="border-color: var(--border-main);">
            <header class="px-4 py-3 border-b flex items-center justify-between gap-3 flex-wrap"
                    style="border-color: var(--border-main); background-color: var(--bg-app);">
                <div class="flex items-center gap-2">
                    <IconUserGroup class="w-4 h-4 text-emerald-500" />
                    <h3 class="text-sm font-black uppercase tracking-wider" style="color: var(--text-main);">
                        Apply configuration to selected users
                    </h3>
                </div>
                <button @click="applyBulk"
                        class="btn btn-primary btn-sm"
                        :disabled="isApplyingBulk || selectedCount === 0 || bulkFieldCount === 0">
                    {{ isApplyingBulk ? 'Applying…' : `Apply to ${selectedCount} user(s)` }}
                </button>
            </header>

            <div class="p-4 space-y-4">
                <p class="text-[11px]" style="color: var(--text-dim);">
                    Select users in the <strong>Users</strong> tab, then add the settings to force onto them here
                    (e.g. force an LLM model or toggle a capability). Only the fields you add are changed.
                </p>

                <div v-if="selectedCount === 0"
                     class="px-3 py-2 rounded-xl border text-xs font-semibold"
                     style="border-color: var(--border-main); color: var(--text-dim); background-color: var(--bg-app);">
                    No users selected. Go to the Users tab and tick the users you want to configure.
                </div>
                <div v-else class="text-[11px] font-semibold" style="color: var(--text-main);">
                    Selected ({{ selectedCount }}):
                    <span class="font-normal" style="color: var(--text-dim);">
                        {{ selectedUsernames.slice(0, 12).join(', ') }}{{ selectedUsernames.length > 12 ? ' …' : '' }}
                    </span>
                </div>

                <!-- Field picker -->
                <div class="flex items-center gap-2 flex-wrap">
                    <select v-model="bulkFieldToAdd" class="input-field max-w-xs text-xs">
                        <option value="">Add a setting…</option>
                        <option v-for="entry in flatCatalog" :key="entry.key" :value="entry.key">
                            {{ entry.label || entry.key }}
                        </option>
                    </select>
                    <button @click="addBulkField" class="btn btn-secondary btn-sm" :disabled="!bulkFieldToAdd">
                        Add
                    </button>
                    <span v-if="bulkFieldCount > 0" class="text-[10px] font-bold uppercase" style="color: var(--text-dim);">
                        {{ bulkFieldCount }} field(s) staged
                    </span>
                </div>

                <!-- Staged fields -->
                <div v-if="bulkFieldCount > 0" class="space-y-2">
                    <div v-for="(value, key) in bulkDraft" :key="key"
                         class="flex items-center gap-3 px-3 py-2 rounded-xl border"
                         style="border-color: var(--border-main); background-color: var(--bg-app);">
                        <label class="text-xs font-semibold flex-1 truncate" :title="key" style="color: var(--text-main);">
                            {{ userDefaultsCatalog[key]?.label || key }}
                        </label>
                        <input v-if="fieldType(userDefaultsCatalog[key] || {}) === 'boolean'"
                               type="checkbox"
                               class="checkbox"
                               :checked="!!value"
                               @change="setBulkValue(key, $event.target.checked, 'boolean')" />
                        <input v-else
                               type="text"
                               class="input-field w-40 text-xs"
                               :value="value"
                               @input="setBulkValue(key, $event.target.value, fieldType(userDefaultsCatalog[key] || {}))" />
                        <button @click="removeBulkField(key)" class="text-[10px] font-bold uppercase text-red-500 hover:text-red-700">
                            Remove
                        </button>
                    </div>
                </div>
            </div>
        </section>
    </div>
</template>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>

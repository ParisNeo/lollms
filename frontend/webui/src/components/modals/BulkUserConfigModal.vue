
<script setup>
import { computed, onMounted, ref } from 'vue';
import { storeToRefs } from 'pinia';
import { useAdminStore } from '../../stores/admin';
import { useUiStore } from '../../stores/ui';
import apiClient from '../../services/api';
import IconUserGroup from '../../assets/icons/IconUserGroup.vue';
import IconXCircle from '../../assets/icons/IconXCircle.vue';
import IconCog from '../../assets/icons/IconCog.vue';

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
    // TTM (music) is intentionally omitted: the User model has no per-user TTM
    // model column yet, so a selector here could not be persisted.
];

const LANDING_OPTIONS = [
    { value: 'feed', label: 'Social Feed' },
    { value: 'chat', label: 'Chat (empty)' },
    { value: 'last_discussion', label: 'Last discussion' },
    { value: 'new_discussion', label: 'New discussion' },
];

const modelsByKey = ref({});
const seedUser = ref(null);
const isLoadingSeed = ref(false);
const isApplying = ref(false);

// `staged` only contains the fields the admin actually chose to change. A field
// absent from it is left untouched on every target user.
const staged = ref({});

const selectedUsernames = computed(() => (props.users || []).slice(0, 12).map(u => u.username));
const selectedCount = computed(() => (props.userIds || []).length);
// The seed user's display name. Falls back to the first selected user's
// username so the header never shows an empty "Seeded from".
const seedUsername = computed(() => seedUser.value?.username || (props.users || [])[0]?.username || '');
// The seed user's display name. Falls back to the first selected user's
// username so the header never shows an empty "Seeded from" even if the
// snapshot endpoint omits the username.
const seedUsername = computed(() => seedUser.value?.username || (props.users || [])[0]?.username || '');

async function loadModels(endpoint) {
    try {
        const res = await apiClient.get(endpoint);
        return Array.isArray(res.data) ? res.data : [];
    } catch {
        return [];
    }
}

async function loadAllModels() {
    await Promise.all(MODEL_MODALITIES.map(async (m) => {
        modelsByKey.value[m.key] = await loadModels(m.endpoint);
    }));
}

// Seed from the FIRST selected user's live configuration so the admin edits a
// realistic starting point rather than a blank form.
async function loadSeed() {
    const firstId = (props.userIds || [])[0];
    if (!firstId) return;
    isLoadingSeed.value = true;
    try {
        const res = await adminStore.fetchUserConfig(firstId);
        seedUser.value = res;
        const cfg = res?.config || {};
        const initial = {};
        for (const m of MODEL_MODALITIES) {
            if (cfg[m.key] !== undefined) initial[m.key] = cfg[m.key];
        }
        if (cfg.first_page !== undefined) initial.first_page = cfg.first_page;
        staged.value = initial;
    } catch (e) {
        uiStore.addNotification(e.response?.data?.detail || 'Failed to load seed config.', 'error');
    } finally {
        isLoadingSeed.value = false;
    }
}

// ── Capability toggles ──────────────────────────────────────────────────────
const booleanGroups = computed(() => {
    const catalog = userDefaultsCatalog.value || {};
    const groups = {};
    for (const entry of Object.values(catalog)) {
        if (entry.type !== 'boolean') continue;
        const group = entry.group_label || 'Other';
        (groups[group] ||= []).push(entry);
    }
    for (const g of Object.keys(groups)) {
        groups[g].sort((a, b) => (a.label || a.key).localeCompare(b.label || b.key));
    }
    return groups;
});
const capabilityGroupNames = computed(() => Object.keys(booleanGroups.value).sort((a, b) => a.localeCompare(b)));

const capabilitySearch = ref('');
function matchesCapability(entry) {
    if (!capabilitySearch.value) return true;
    const q = capabilitySearch.value.toLowerCase();
    return (entry.label || '').toLowerCase().includes(q) || (entry.key || '').toLowerCase().includes(q);
}

function seedValue(key) {
    return seedUser.value?.config?.[key];
}

function setField(key, value) {
    staged.value[key] = value;
}

function clearField(key) {
    delete staged.value[key];
}

function isStaged(key) {
    return key in staged.value;
}

function toggleCapability(entry) {
    if (isStaged(entry.key)) {
        clearField(entry.key);
        return;
    }
    // Stage the OPPOSITE of the seed value so one click flips it for every user.
    setField(entry.key, !seedValue(entry.key));
}

function setModel(key, value) {
    if (!value) {
        // '' clears the model pin on the targets.
        setField(key, null);
    } else {
        setField(key, value);
    }
}

const stagedCount = computed(() => Object.keys(staged.value).length);
const landingValue = computed(() => (isStaged('first_page') ? staged.value.first_page : seedValue('first_page')) || 'feed');

async function apply() {
    if (stagedCount.value === 0) {
        uiStore.addNotification('Pick at least one setting to change.', 'warning');
        return;
    }
    const confirmed = await uiStore.showConfirmation({
        title: `Apply to ${selectedCount.value} user(s)?`,
        message: `This will overwrite ${stagedCount.value} setting(s) on the selected users with the values staged here.`,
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
    await adminStore.fetchNewUserDefaults();
    await Promise.all([loadAllModels(), loadSeed()]);
});
</script>

<template>
    <div class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm"
         @click.self="emit('close')">
        <div class="w-full max-w-4xl max-h-[90vh] rounded-2xl shadow-2xl overflow-hidden border flex flex-col"
             style="background-color: var(--bg-card); border-color: var(--border-main);">
            <!-- Header -->
            <div class="px-5 py-3 border-b flex items-center justify-between gap-3 shrink-0"
                 style="border-color: var(--border-main);">
                <div class="min-w-0">
                    <h3 class="text-sm font-black uppercase tracking-wider flex items-center gap-2" style="color: var(--text-main);">
                        <IconUserGroup class="w-4 h-4 text-emerald-500" />
                        Apply configuration to {{ selectedCount }} user(s)
                    </h3>
                    <p class="text-[11px] mt-0.5 truncate" style="color: var(--text-dim);">
                        <template v-if="seedUsername">Seeded from <strong>{{ seedUsername }}</strong> · </template>
                        {{ selectedUsernames.join(', ') }}<template v-if="(users || []).length > 12"> …</template>
                    </p>
                </div>
                <button @click="emit('close')" class="p-1.5 rounded-lg themed-btn-surface" title="Close">
                    <IconXCircle class="w-5 h-5" />
                </button>
            </div>

            <!-- Body -->
            <div class="flex-1 min-h-0 overflow-y-auto custom-scrollbar p-5 space-y-5">
                <div v-if="isLoadingSeed" class="text-sm text-center py-8" style="color: var(--text-dim);">
                    Loading configuration for the first selected user…
                </div>


                    <section class="space-y-2">
                        <h4 class="text-[11px] font-black uppercase tracking-widest" style="color: var(--text-dim);">Landing page</h4>
                        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2">
                            <button v-for="opt in LANDING_OPTIONS" :key="opt.value"
                                    @click="setField('first_page', opt.value)"
                                    class="px-3 py-2.5 rounded-xl border text-xs font-bold text-center transition-all"
                                    :class="isStaged('first_page') && staged.first_page === opt.value ? 'ring-2 ring-indigo-400' : ''"
                                    :style="{
                                        borderColor: 'var(--border-main)',
                                        backgroundColor: (isStaged('first_page') ? staged.first_page : seedValue('first_page')) === opt.value ? 'var(--brand-primary)' : 'var(--bg-app)',
                                        color: (isStaged('first_page') ? staged.first_page : seedValue('first_page')) === opt.value ? 'var(--brand-text-on-primary)' : 'var(--text-main)'
                                    }">
                                {{ opt.label }}
                            </button>
                        </div>
                    </section>

                    <!-- Models -->
                    <section class="space-y-2">
                        <h4 class="text-[11px] font-black uppercase tracking-widest" style="color: var(--text-dim);">Default models</h4>
                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                            <div v-for="m in MODEL_MODALITIES" :key="m.key"
                                 class="flex flex-col gap-1.5 px-3 py-2 rounded-xl border"
                                 style="border-color: var(--border-main); background-color: var(--bg-app);"
                                 :class="isStaged(m.key) ? 'ring-1 ring-indigo-400' : ''">
                                <label class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">{{ m.label }}</label>
                                <select class="input-field text-xs"
                                        :value="isStaged(m.key) ? (staged[m.key] || '') : (seedValue(m.key) || '')"
                                        @change="setModel(m.key, $event.target.value)">
                                    <option value="">— Binding default —</option>
                                    <option v-for="model in modelsByKey[m.key] || []" :key="model.id" :value="model.id">
                                        {{ model.name || model.id }}
                                    </option>
                                </select>
                            </div>
                        </div>
                    </section>

                    <!-- Capabilities -->
                    <section class="space-y-2">
                        <div class="flex items-center justify-between gap-2 flex-wrap">
                            <h4 class="text-[11px] font-black uppercase tracking-widest flex items-center gap-1.5" style="color: var(--text-dim);">
                                <IconCog class="w-3.5 h-3.5" /> Capabilities
                            </h4>
                            <input v-model="capabilitySearch" type="text" class="input-field text-xs max-w-[14rem]"
                                   placeholder="Filter capabilities…" />
                        </div>
                        <p class="text-[10px]" style="color: var(--text-dim);">
                            Toggling a capability <strong>flips it</strong> on every selected user (relative to the seed
                            user's value). Leave it untouched to keep each user's current value.
                        </p>
                        <div class="space-y-3">
                            <div v-for="groupName in capabilityGroupNames" :key="groupName" class="space-y-1.5">
                                <template v-if="booleanGroups[groupName].some(matchesCapability)">
                                    <h5 class="text-[10px] font-black uppercase tracking-widest pt-1" style="color: var(--text-dim);">{{ groupName }}</h5>
                                    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                                        <label v-for="entry in booleanGroups[groupName].filter(matchesCapability)"
                                               :key="entry.key"
                                               class="flex items-center justify-between gap-2 px-3 py-2 rounded-xl border cursor-pointer select-none"
                                               style="border-color: var(--border-main); background-color: var(--bg-app);"
                                               :class="isStaged(entry.key) ? 'ring-1 ring-indigo-400' : ''">
                                            <span class="text-xs font-semibold truncate" :title="entry.key" style="color: var(--text-main);">
                                                {{ entry.label || entry.key }}
                                            </span>
                                            <input type="checkbox"
                                                   class="checkbox shrink-0"
                                                   :checked="isStaged(entry.key) ? !!staged[entry.key] : !!seedValue(entry.key)"
                                                   @change="toggleCapability(entry)" />
                                        </label>
                                    </div>
                                </template>
                            </div>
                        </div>
                    </section>
                </template>
            </div>

            <!-- Footer -->
            <div class="px-5 py-3 border-t flex items-center justify-between gap-2 shrink-0"
                 style="border-color: var(--border-main); background-color: var(--bg-app);">
                <span class="text-[10px] font-bold uppercase tracking-widest" style="color: var(--text-dim);">
                    {{ stagedCount }} field(s) staged
                </span>
                <div class="flex items-center gap-2">
                    <button @click="emit('close')" class="btn btn-secondary btn-sm" :disabled="isApplying">Cancel</button>
                    <button @click="apply" class="btn btn-primary btn-sm" :disabled="isApplying || stagedCount === 0">
                        {{ isApplying ? 'Applying…' : `Apply to ${selectedCount}` }}
                    </button>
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


<!-- frontend/webui/src/components/admin/bindings/ModelZooPanel.vue -->
<script setup>
import { ref, computed, watch, onMounted } from 'vue';
import { useUiStore } from '../../../stores/ui';
import { useAdminStore } from '../../../stores/admin';
import IconAnimateSpin from '../../../assets/icons/IconAnimateSpin.vue';
import IconArrowDownTray from '../../../assets/icons/IconArrowDownTray.vue';
import IconSparkles from '../../../assets/icons/IconSparkles.vue';
import IconCpuChip from '../../../assets/icons/IconCpuChip.vue';

const props = defineProps({
    modality: { type: String, default: 'llm' },
    // Binding alias inside the modality (llama_cpp_server, sdcpp…). When set we
    // keep entries whose runtime/binding matches so the panel fits the card.
    bindingName: { type: String, default: '' },
});

const uiStore = useUiStore();
const adminStore = useAdminStore();

const hardware = ref(null);
const entries = ref([]);
const recommendedId = ref(null);
const isLoading = ref(false);
const loadError = ref('');
const onlyFitting = ref(true);
const activeCapability = ref('');
const searchTerm = ref('');
const installingId = ref(null);
const planByEntry = ref({});
const planOpenId = ref(null);
const planningId = ref(null);

const CAPABILITY_LABELS = {
    vision: 'Vision',
    tools: 'Tools',
    reasoning: 'Reasoning',
    coding: 'Coding',
    moe: 'MoE',
};

const hardwareLabel = computed(() => {
    const hw = hardware.value;
    if (!hw) return '';
    const parts = [];
    if (hw.gpu_name) parts.push(hw.gpu_name);
    if (hw.vram_gb != null) parts.push(`${Number(hw.vram_gb).toFixed(0)} GB VRAM`);
    else if (hw.system_ram_gb != null) parts.push(`${Number(hw.system_ram_gb).toFixed(0)} GB RAM`);
    if (hw.tier) parts.push(`tier ${hw.tier}`);
    return parts.join(' · ');
});

const filteredEntries = computed(() => {
    const term = searchTerm.value.trim().toLowerCase();
    return entries.value.filter((entry) => {
        if (!term) return true;
        return (
            (entry.title || '').toLowerCase().includes(term) ||
            (entry.family || '').toLowerCase().includes(term) ||
            (entry.description || '').toLowerCase().includes(term)
        );
    });
});

function isRecommended(entry) {
    return Boolean(recommendedId.value) && entry.id === recommendedId.value;
}

function capabilityList(entry) {
    return (entry?.capabilities || []).map((cap) => ({
        key: cap,
        label: CAPABILITY_LABELS[cap] || cap,
    }));
}

async function loadHardware() {
    try {
        const hw = await adminStore.fetchModelZooHardware();
        hardware.value = hw || null;
    } catch (e) {
        // Hardware detection is best-effort; the list endpoint also returns it.
        hardware.value = null;
    }
}

async function loadEntries() {
    if (!adminStore.fetchModelZooEntries) {
        loadError.value = 'Model zoo API is unavailable.';
        return;
    }
    isLoading.value = true;
    loadError.value = '';
    try {
        const data = await adminStore.fetchModelZooEntries({
            modality: props.modality,
            onlyFitting: onlyFitting.value,
            capabilities: activeCapability.value || null,
        });
        hardware.value = data.hardware || hardware.value;
        recommendedId.value = data.recommended_id || null;
        entries.value = Array.isArray(data.entries) ? data.entries : [];
    } catch (e) {
        loadError.value = e?.response?.data?.detail || 'Failed to load the live model zoo.';
        entries.value = [];
        uiStore.addNotification(loadError.value, 'error');
    } finally {
        isLoading.value = false;
    }
}

async function togglePlan(entry) {
    if (planOpenId.value === entry.id) {
        planOpenId.value = null;
        return;
    }
    planOpenId.value = entry.id;
    if (planByEntry.value[entry.id] || planningId.value === entry.id) return;
    planningId.value = entry.id;
    try {
        const plan = await adminStore.fetchModelZooPlan(entry.id, props.modality);
        planByEntry.value = { ...planByEntry.value, [entry.id]: plan };
    } catch (e) {
        uiStore.addNotification(e?.response?.data?.detail || 'Failed to build the install plan.', 'error');
        planOpenId.value = null;
    } finally {
        planningId.value = null;
    }
}

async function installEntry(entry) {
    if (installingId.value) return;
    installingId.value = entry.id;
    try {
        await adminStore.installModelZooEntry(entry.id, { modality: props.modality });
        uiStore.addNotification(`Installation of "${entry.title}" started.`, 'success');
    } catch (e) {
        uiStore.addNotification(e?.response?.data?.detail || 'Failed to start installation.', 'error');
    } finally {
        installingId.value = null;
    }
}

function fitsLabel(entry) {
    if (entry.fits === true) return { text: 'Fits this machine', cls: 'bg-emerald-100 dark:bg-emerald-900/40 text-emerald-700 dark:text-emerald-300' };
    if (entry.fits === false) return { text: 'May not fit', cls: 'bg-amber-100 dark:bg-amber-900/40 text-amber-700 dark:text-amber-300' };
    return null;
}

watch(onlyFitting, () => loadEntries());
watch(activeCapability, () => loadEntries());
watch(() => props.modality, () => { planByEntry.value = {}; planOpenId.value = null; loadEntries(); });
onMounted(async () => {
    await loadHardware();
    await loadEntries();
});
</script>

<template>
    <div class="rounded-lg border border-gray-200 dark:border-gray-600 bg-gray-50/60 dark:bg-gray-900/30 p-3 mb-4">
        <div class="flex items-start justify-between flex-wrap gap-2 mb-3">
            <div class="flex items-center gap-2">
                <IconCpuChip class="w-5 h-5 text-indigo-500" />
                <div>
                    <h4 class="font-bold text-sm text-gray-800 dark:text-gray-100">Local Model Zoo</h4>
                    <p class="text-[11px] text-gray-500 dark:text-gray-400">
                        One-click hardware-adapted installation
                        <span v-if="hardwareLabel"> — detected: {{ hardwareLabel }}</span>
                    </p>
                </div>
            </div>
            <div class="flex items-center gap-3">
                <label class="flex items-center gap-1.5 text-xs text-gray-600 dark:text-gray-300 cursor-pointer select-none">
                    <input type="checkbox" v-model="onlyFitting" class="h-4 w-4 rounded border-gray-300 text-indigo-600 focus:ring-indigo-500" />
                    <span>Only models that fit my hardware</span>
                </label>
                <button type="button" class="text-blue-600 hover:underline text-xs" :disabled="isLoading" @click="loadEntries">
                    Refresh
                </button>
            </div>
        </div>

        <input
            v-model="searchTerm"
            type="text"
            placeholder="Search live zoo…"
            class="input-field w-full mb-2 text-sm"
        />

        <div class="flex flex-wrap gap-1.5 mb-3">
            <button
                type="button"
                class="text-[11px] px-2 py-0.5 rounded-full border font-bold"
                :class="activeCapability === '' ? 'bg-indigo-600 text-white border-indigo-600' : 'bg-white dark:bg-gray-800 text-gray-600 dark:text-gray-300 border-gray-300 dark:border-gray-600'"
                @click="activeCapability = ''"
            >
                All
            </button>
            <button
                v-for="(label, key) in CAPABILITY_LABELS"
                :key="key"
                type="button"
                class="text-[11px] px-2 py-0.5 rounded-full border font-bold"
                :class="activeCapability === key ? 'bg-indigo-600 text-white border-indigo-600' : 'bg-white dark:bg-gray-800 text-gray-600 dark:text-gray-300 border-gray-300 dark:border-gray-600'"
                @click="activeCapability = activeCapability === key ? '' : key"
            >
                {{ label }}
            </button>
        </div>

        <div v-if="isLoading" class="flex items-center justify-center py-6">
            <IconAnimateSpin class="w-6 h-6 text-indigo-500 animate-spin" />
        </div>

        <div v-else-if="loadError" class="text-sm text-rose-600 dark:text-rose-400 py-3 text-center">
            {{ loadError }}
        </div>

        <div v-else-if="filteredEntries.length === 0" class="text-xs text-gray-500 dark:text-gray-400 py-3 text-center">
            No live zoo entries for {{ modality.toUpperCase() }}
            <span v-if="onlyFitting"> that fit this machine</span>.
        </div>

        <div v-else class="space-y-2 max-h-96 overflow-y-auto pr-1">
            <div
                v-for="entry in filteredEntries"
                :key="entry.id"
                class="bg-white dark:bg-gray-800/70 rounded-lg border border-gray-200 dark:border-gray-600 p-3"
                :class="isRecommended(entry) ? 'ring-2 ring-indigo-400/70' : ''"
            >
                <div class="flex items-start gap-3">
                    <div class="grow min-w-0">
                        <div class="flex items-center gap-2 flex-wrap">
                            <span class="font-bold text-sm text-gray-900 dark:text-white break-words">{{ entry.title }}</span>
                            <span
                                v-if="isRecommended(entry)"
                                class="inline-flex items-center gap-1 text-[10px] font-black uppercase tracking-wider bg-indigo-600 text-white px-1.5 py-0.5 rounded"
                            >
                                <IconSparkles class="w-3 h-3" /> Recommended
                            </span>
                            <span
                                v-if="fitsLabel(entry)"
                                class="text-[10px] font-bold px-1.5 py-0.5 rounded"
                                :class="fitsLabel(entry).cls"
                            >
                                {{ fitsLabel(entry).text }}
                            </span>
                        </div>
                        <p v-if="entry.description" class="text-xs text-gray-600 dark:text-gray-300 mt-1 line-clamp-2">
                            {{ entry.description }}
                        </p>
                        <div class="flex flex-wrap gap-1.5 mt-2 text-[10px]">
                            <span v-if="entry.size_gb != null" class="bg-gray-100 dark:bg-gray-700 px-1.5 py-0.5 rounded">
                                {{ Number(entry.size_gb).toFixed(1) }} GB
                            </span>
                            <span v-if="entry.context_size" class="bg-gray-100 dark:bg-gray-700 px-1.5 py-0.5 rounded">
                                ctx {{ Number(entry.context_size).toLocaleString() }}
                            </span>
                            <span v-if="entry.min_vram_gb != null" class="bg-gray-100 dark:bg-gray-700 px-1.5 py-0.5 rounded">
                                min {{ entry.min_vram_gb }} GB VRAM
                            </span>
                            <span
                                v-for="cap in capabilityList(entry)"
                                :key="cap.key"
                                class="bg-indigo-50 dark:bg-indigo-900/40 text-indigo-700 dark:text-indigo-300 px-1.5 py-0.5 rounded font-bold"
                            >
                                {{ cap.label }}
                            </span>
                        </div>
                    </div>
                    <div class="shrink-0 flex flex-col items-end gap-1.5">
                        <button
                            type="button"
                            class="btn btn-primary btn-sm flex items-center gap-1.5"
                            :disabled="installingId !== null || entry.fits === false"
                            :title="entry.fits === false ? 'This model exceeds the detected hardware budget' : 'Install runtime, weights and profile'"
                            @click="installEntry(entry)"
                        >
                            <IconAnimateSpin v-if="installingId === entry.id" class="w-3.5 h-3.5 animate-spin" />
                            <IconArrowDownTray v-else class="w-3.5 h-3.5" />
                            <span>{{ installingId === entry.id ? 'Starting…' : 'Install' }}</span>
                        </button>
                        <button
                            type="button"
                            class="text-[11px] text-blue-600 hover:underline"
                            @click="togglePlan(entry)"
                        >
                            {{ planOpenId === entry.id ? 'Hide plan' : 'Install plan' }}
                        </button>
                    </div>
                </div>

                <div v-if="planOpenId === entry.id" class="border-t border-gray-200 dark:border-gray-600 mt-2 pt-2 text-xs">
                    <div v-if="planningId === entry.id" class="flex items-center gap-1.5 text-gray-500">
                        <IconAnimateSpin class="w-3.5 h-3.5 animate-spin" /> Building plan…
                    </div>
                    <template v-else-if="planByEntry[entry.id]">
                        <ul class="space-y-1">
                            <li
                                v-for="(step, i) in planByEntry[entry.id].steps"
                                :key="i"
                                class="flex items-center gap-1.5 text-gray-700 dark:text-gray-300"
                            >
                                <span class="text-gray-400">{{ i + 1 }}.</span>
                                <span>{{ step.label }}</span>
                            </li>
                        </ul>
                        <p
                            v-for="(warn, i) in planByEntry[entry.id].warnings || []"
                            :key="'w' + i"
                            class="text-amber-600 dark:text-amber-400 mt-1"
                        >
                            ⚠ {{ warn }}
                        </p>
                    </template>
                </div>
            </div>
        </div>
    </div>
</template>

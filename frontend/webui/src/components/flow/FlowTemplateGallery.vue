
<script setup>
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { useFlowStore } from '../../stores/flow';
import { useDataStore } from '../../stores/data';
import { useUiStore } from '../../stores/ui';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';

/**
 * Capability-aware template gallery.
 * Templates whose required bindings are missing stay visible but are marked
 * "needs <capability>", so the user learns what the studio could do once the
 * binding is configured.
 */
const emit = defineEmits(['created']);

const flowStore = useFlowStore();
const dataStore = useDataStore();
const uiStore = useUiStore();
const router = useRouter();

const activeCategory = ref('All');
const creatingId = ref(null);

const CAP_LABELS = {
    llm: 'LLM',
    tti: 'Image (TTI)',
    tts: 'Speech (TTS)',
    stt: 'Transcription (STT)',
    ttv: 'Video (TTV)',
    ttm: 'Music (TTM)',
    rag: 'Datastore',
};

const categories = computed(() => {
    const set = new Set(['All']);
    flowStore.templates.forEach((t) => set.add(t.category));
    return Array.from(set);
});

const filteredTemplates = computed(() => {
    const list = activeCategory.value === 'All'
        ? flowStore.templates
        : flowStore.templates.filter((t) => t.category === activeCategory.value);
    // Available templates first, then by title.
    return [...list].sort((a, b) => {
        const aa = flowStore.templateAvailability(a).available ? 0 : 1;
        const bb = flowStore.templateAvailability(b).available ? 0 : 1;
        return aa - bb || a.title.localeCompare(b.title);
    });
});

onMounted(async () => {
    await flowStore.fetchTemplates();
    // Make sure capability lists are populated even on a cold landing.
    if (dataStore.availableLollmsModels.length === 0) {
        dataStore.loadAllInitialData?.();
    }
});

async function useTemplate(template) {
    if (creatingId.value) return;
    const state = flowStore.templateAvailability(template);
    if (!state.available) {
        const missing = state.missing.map((c) => CAP_LABELS[c] || c).join(', ');
        uiStore.addNotification(`This template needs: ${missing}.`, 'warning');
        return;
    }
    creatingId.value = template.id;
    try {
        const created = await flowStore.instantiateTemplate(template.id);
        if (created) {
            emit('created', created);
            if (router.currentRoute.value.path !== '/flow-studio') {
                await router.push('/flow-studio');
            }
        }
    } finally {
        creatingId.value = null;
    }
}

function requirementChips(template) {
    return (template.required || []).map((cap) => ({
        key: cap,
        label: CAP_LABELS[cap] || cap,
        ok: !!flowStore.capabilities[cap],
    }));
}
</script>

<template>
    <div class="flow-template-gallery flex flex-col h-full overflow-hidden">
        <div class="px-4 py-3 border-b border-border-main flex items-center justify-between shrink-0">
            <div class="flex items-center gap-2">
                <IconSparkles class="w-4 h-4 text-cyan-500" />
                <h3 class="text-sm font-bold">Start from a template</h3>
            </div>
            <div class="flex gap-1 flex-wrap justify-end">
                <button
                    v-for="cat in categories"
                    :key="cat"
                    class="px-2 py-0.5 text-[10px] rounded-full border transition-colors"
                    :class="activeCategory === cat
                        ? 'bg-cyan-600 text-white border-cyan-600'
                        : 'border-border-main text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800'"
                    @click="activeCategory = cat"
                >
                    {{ cat }}
                </button>
            </div>
        </div>

        <div class="grow overflow-y-auto p-4 custom-scrollbar">
            <div v-if="flowStore.isLoadingTemplates" class="flex items-center justify-center py-16 text-gray-400 gap-2">
                <IconAnimateSpin class="w-5 h-5 animate-spin" />
                <span class="text-sm">Loading templates...</span>
            </div>

            <div v-else class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                <button
                    v-for="tpl in filteredTemplates"
                    :key="tpl.id"
                    class="text-left rounded-xl border border-border-main bg-bg-card p-3 flex flex-col gap-2 transition-all hover:shadow-md hover:border-cyan-400 disabled:opacity-60"
                    :disabled="creatingId !== null"
                    @click="useTemplate(tpl)"
                >
                    <div class="flex items-start justify-between gap-2">
                        <div class="flex items-center gap-2 min-w-0">
                            <span class="text-lg leading-none">{{ tpl.icon || '🧩' }}</span>
                            <span class="text-sm font-bold truncate">{{ tpl.title }}</span>
                        </div>
                        <span class="text-[9px] uppercase tracking-wider text-gray-400 shrink-0">{{ tpl.category }}</span>
                    </div>

                    <p class="text-[11px] text-gray-500 dark:text-gray-400 leading-snug line-clamp-3">
                        {{ tpl.description }}
                    </p>

                    <div class="flex flex-wrap gap-1 mt-auto pt-1">
                        <span
                            v-for="chip in requirementChips(tpl)"
                            :key="chip.key"
                            class="text-[9px] px-1.5 py-0.5 rounded"
                            :class="chip.ok
                                ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300'
                                : 'bg-red-100 text-red-600 dark:bg-red-900/40 dark:text-red-300'"
                        >
                            {{ chip.ok ? '✓' : '!' }} {{ chip.label }}
                        </span>
                    </div>

                    <div v-if="creatingId === tpl.id" class="text-[10px] text-cyan-600 flex items-center gap-1">
                        <IconAnimateSpin class="w-3 h-3 animate-spin" /> Creating workflow...
                    </div>
                </button>
            </div>
        </div>
    </div>
</template>

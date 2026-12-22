
<script setup>
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { useFlowStore } from '../../stores/flow';
import { useUiStore } from '../../stores/ui';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconShare from '../../assets/icons/IconShare.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';

const emit = defineEmits(['close']);
const router = useRouter();
const flowStore = useFlowStore();
const uiStore = useUiStore();

const mode = ref('template'); // 'blank' | 'template'
const name = ref('');
const description = ref('');
const isCreating = ref(false);
const creatingTemplateId = ref(null);

const CAP_LABELS = {
    llm: 'LLM', tti: 'TTI', tts: 'TTS', stt: 'STT', ttv: 'TTV', ttm: 'TTM', rag: 'RAG',
};

const templates = computed(() => flowStore.templates);

onMounted(() => {
    flowStore.fetchTemplates();
});

async function handleCreate() {
    if (!name.value.trim()) {
        uiStore.addNotification('Please enter a flow name', 'warning');
        return;
    }
    isCreating.value = true;
    try {
        const newFlow = await flowStore.createFlow(name.value.trim(), description.value);
        if (newFlow) {
            uiStore.addNotification('Flow created successfully', 'success');
            emit('close');
            if (router.currentRoute.value.path !== '/flow-studio') {
                router.push('/flow-studio');
            }
        }
    } finally {
        isCreating.value = false;
    }
}

async function handleUseTemplate(tpl) {
    if (creatingTemplateId.value) return;
    const state = flowStore.templateAvailability(tpl);
    if (!state.available) {
        uiStore.addNotification(
            `This template needs: ${state.missing.map((c) => CAP_LABELS[c] || c).join(', ')}`,
            'warning',
        );
        return;
    }
    creatingTemplateId.value = tpl.id;
    try {
        const created = await flowStore.instantiateTemplate(tpl.id);
        if (created) {
            emit('close');
            if (router.currentRoute.value.path !== '/flow-studio') {
                router.push('/flow-studio');
            }
        }
    } finally {
        creatingTemplateId.value = null;
    }
}
</script>

<template>
    <div class="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-200">
        <div class="bg-bg-card rounded-xl shadow-2xl w-full max-w-2xl max-h-[90vh] flex flex-col border border-border-main overflow-hidden">
            <!-- Header -->
            <div class="p-4 border-b border-border-main flex justify-between items-center bg-gray-50 dark:bg-gray-800/60">
                <div class="flex items-center gap-3">
                    <div class="p-2 bg-cyan-100 dark:bg-cyan-900/30 rounded-lg text-cyan-600 dark:text-cyan-400">
                        <IconShare class="w-5 h-5" />
                    </div>
                    <h3 class="text-lg font-bold">New Workflow</h3>
                </div>
                <button @click="$emit('close')" class="text-gray-400 hover:text-red-500 transition-colors p-1 hover:bg-gray-100 dark:hover:bg-gray-700 rounded-full">
                    <IconXMark class="w-5 h-5" />
                </button>
            </div>

            <!-- Mode switch -->
            <div class="flex border-b border-border-main shrink-0">
                <button
                    class="flex-1 py-2 text-xs font-bold transition-colors flex items-center justify-center gap-1.5"
                    :class="mode === 'template' ? 'text-cyan-600 border-b-2 border-cyan-600' : 'text-gray-500 hover:bg-gray-50 dark:hover:bg-gray-800/40'"
                    @click="mode = 'template'"
                >
                    <IconSparkles class="w-3.5 h-3.5" /> Start from a template
                </button>
                <button
                    class="flex-1 py-2 text-xs font-bold transition-colors"
                    :class="mode === 'blank' ? 'text-cyan-600 border-b-2 border-cyan-600' : 'text-gray-500 hover:bg-gray-50 dark:hover:bg-gray-800/40'"
                    @click="mode = 'blank'"
                >
                    Blank workflow
                </button>
            </div>

            <!-- Body -->
            <div class="grow overflow-y-auto p-4 custom-scrollbar">
                <!-- Template list -->
                <div v-if="mode === 'template'">
                    <div v-if="flowStore.isLoadingTemplates" class="flex items-center justify-center py-10 text-gray-400 gap-2">
                        <IconAnimateSpin class="w-5 h-5 animate-spin" /><span class="text-sm">Loading templates...</span>
                    </div>
                    <div v-else class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <button
                            v-for="tpl in templates"
                            :key="tpl.id"
                            class="text-left rounded-xl border border-border-main p-3 flex flex-col gap-1.5 transition-all hover:border-cyan-400 hover:shadow-md disabled:opacity-60"
                            :disabled="creatingTemplateId !== null"
                            @click="handleUseTemplate(tpl)"
                        >
                            <div class="flex items-center gap-2">
                                <span class="text-lg leading-none">{{ tpl.icon || '🧩' }}</span>
                                <span class="text-sm font-bold truncate">{{ tpl.title }}</span>
                            </div>
                            <p class="text-[11px] text-gray-500 leading-snug line-clamp-2">{{ tpl.description }}</p>
                            <div class="flex flex-wrap gap-1 mt-auto pt-1">
                                <span
                                    v-for="cap in (tpl.required || [])"
                                    :key="cap"
                                    class="text-[9px] px-1.5 py-0.5 rounded"
                                    :class="flowStore.capabilities[cap]
                                        ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300'
                                        : 'bg-red-100 text-red-600 dark:bg-red-900/40 dark:text-red-300'"
                                >
                                    {{ flowStore.capabilities[cap] ? '✓' : '!' }} {{ CAP_LABELS[cap] || cap }}
                                </span>
                            </div>
                            <div v-if="creatingTemplateId === tpl.id" class="text-[10px] text-cyan-600 flex items-center gap-1">
                                <IconAnimateSpin class="w-3 h-3 animate-spin" /> Creating...
                            </div>
                        </button>
                    </div>
                </div>

                <!-- Blank form -->
                <div v-else class="space-y-4">
                    <div>
                        <label class="block text-sm font-bold mb-1.5">Flow Name</label>
                        <input
                            v-model="name"
                            type="text"
                            class="input-field w-full"
                            placeholder="e.g. Text Summarization Pipeline"
                            @keydown.enter="handleCreate"
                            autofocus
                        >
                    </div>
                    <div>
                        <label class="block text-sm font-bold mb-1.5">
                            Description <span class="font-normal text-gray-400 text-xs">(Optional)</span>
                        </label>
                        <textarea
                            v-model="description"
                            class="input-field w-full h-28 resize-none py-2"
                            placeholder="Describe what this workflow does..."
                        ></textarea>
                    </div>
                </div>
            </div>

            <!-- Footer -->
            <div class="p-4 border-t border-border-main bg-gray-50 dark:bg-gray-800/40 flex justify-end gap-3 shrink-0">
                <button class="btn btn-secondary" :disabled="isCreating" @click="$emit('close')">Cancel</button>
                <button
                    v-if="mode === 'blank'"
                    class="btn btn-primary min-w-[120px]"
                    :disabled="isCreating || !name.trim()"
                    @click="handleCreate"
                >
                    <span v-if="!isCreating">Create Flow</span>
                    <span v-else class="flex items-center gap-2">
                        <IconAnimateSpin class="w-4 h-4 animate-spin" /> Creating...
                    </span>
                </button>
            </div>
        </div>
    </div>
</template>

<style scoped>
@reference "tailwindcss";

.input-field {
    @apply bg-white dark:bg-gray-950 border border-gray-300 dark:border-gray-700 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500 focus:border-transparent transition-all;
}
</style>

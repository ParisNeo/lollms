
<script setup>
import { computed, defineAsyncComponent, markRaw, onMounted, ref } from 'vue';
import { useFlowStore } from '../stores/flow';
import { useUiStore } from '../stores/ui';
import { useAuthStore } from '../stores/auth';
import IconShare from '../assets/icons/IconShare.vue';
import IconPlayCircle from '../assets/icons/IconPlayCircle.vue';
import IconSave from '../assets/icons/IconSave.vue';
import IconPlus from '../assets/icons/IconPlus.vue';
import IconInfo from '../assets/icons/IconInfo.vue';
import IconSparkles from '../assets/icons/IconSparkles.vue';

const FlowEditor = defineAsyncComponent(() => import('../components/flow/FlowEditor.vue'));
const NodeCreatorModal = defineAsyncComponent(() => import('../components/flow/NodeCreatorModal.vue'));
const FlowTemplateGallery = defineAsyncComponent(() => import('../components/flow/FlowTemplateGallery.vue'));
const FlowHelpDrawer = defineAsyncComponent(() => import('../components/flow/FlowHelpDrawer.vue'));

const flowStore = useFlowStore();
const uiStore = useUiStore();
const authStore = useAuthStore();

const showCreator = ref(false);
const showHelp = ref(false);
const editorRef = ref(null);
const isAdmin = computed(() => authStore.isAdmin);
const currentFlow = computed(() => flowStore.currentFlow);

const CAP_BADGES = [
    { key: 'llm', label: 'LLM', emoji: '💬' },
    { key: 'tti', label: 'Image', emoji: '🎨' },
    { key: 'tts', label: 'Speech', emoji: '🔊' },
    { key: 'stt', label: 'STT', emoji: '🎙️' },
    { key: 'ttv', label: 'Video', emoji: '🎥' },
    { key: 'ttm', label: 'Music', emoji: '🎵' },
    { key: 'rag', label: 'RAG', emoji: '📚' },
];

onMounted(() => {
    flowStore.fetchNodeDefinitions();
    flowStore.fetchTemplates();
    uiStore.setPageTitle({ title: 'Flow Studio', icon: markRaw(IconShare) });
});

async function saveCurrentFlow() {
    if (!flowStore.currentFlow) return;
    const flow = flowStore.currentFlow;
    await flowStore.saveFlow(flow.id, flow.data, { name: flow.name, description: flow.description });
}

async function runFlow() {
    if (!flowStore.currentFlow) return;
    await saveCurrentFlow();
    editorRef.value?.openRunner();
}

function openNewFlow() {
    uiStore.openModal('flowWizard');
}
</script>

<template>
    <!-- Inject Actions into Global Header -->
    <Teleport to="#global-header-actions-target">
        <div class="flex items-center gap-2">
            <button v-if="isAdmin" @click="showCreator = true" class="btn btn-secondary btn-sm gap-2" title="Define New Node Type">
                <IconPlus class="w-4 h-4" /> Define Node
            </button>
        </div>
    </Teleport>

    <!-- Main Content -->
    <div class="h-full flex flex-col relative bg-gray-50 dark:bg-gray-900">
        <!-- Top bar -->
        <div class="h-12 border-b dark:border-gray-700 flex items-center px-4 gap-2 bg-white dark:bg-gray-800 shrink-0 justify-between">
            <div class="flex items-center gap-2">
                <button @click="saveCurrentFlow" class="btn btn-secondary btn-sm gap-2" :disabled="!currentFlow">
                    <IconSave class="w-4 h-4" /> Save
                </button>
                <button @click="runFlow" class="btn btn-primary btn-sm gap-2" :disabled="!currentFlow">
                    <IconPlayCircle class="w-4 h-4" /> Run Flow
                </button>
                <button @click="openNewFlow" class="btn btn-secondary btn-sm gap-2" title="New workflow">
                    <IconPlus class="w-4 h-4" /> New
                </button>
            </div>

            <div class="flex items-center gap-3">
                <!-- Capability badges -->
                <div class="hidden lg:flex items-center gap-1">
                    <span
                        v-for="cap in CAP_BADGES"
                        :key="cap.key"
                        class="text-[10px] px-1.5 py-0.5 rounded-full border"
                        :class="flowStore.capabilities[cap.key]
                            ? 'border-emerald-300 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-900/20 text-emerald-700 dark:text-emerald-300'
                            : 'border-gray-200 dark:border-gray-700 text-gray-400'"
                        :title="flowStore.capabilities[cap.key] ? `${cap.label} binding is ready` : `${cap.label} binding not configured`"
                    >
                        {{ cap.emoji }} {{ cap.label }}
                    </span>
                </div>

                <div class="text-xs text-gray-500 font-mono hidden sm:block" v-if="currentFlow">
                    <span class="font-bold mr-2">{{ currentFlow.name }}</span>
                </div>

                <button
                    @click="showHelp = true"
                    class="btn btn-secondary btn-sm gap-1"
                    title="Flow Studio guide"
                >
                    <IconInfo class="w-4 h-4" /> Guide
                </button>
            </div>
        </div>

        <div class="grow relative bg-gray-100 dark:bg-gray-900 overflow-hidden">
            <Suspense>
                <template #default>
                    <FlowEditor
                        v-if="currentFlow"
                        ref="editorRef"
                        :key="currentFlow.id"
                        :flow="currentFlow"
                    />
                    <!-- Empty state: template gallery -->
                    <div v-else class="h-full flex flex-col">
                        <div class="px-6 py-5 border-b border-border-main bg-bg-card flex items-start gap-4 shrink-0">
                            <div class="p-3 rounded-xl bg-cyan-100 dark:bg-cyan-900/30 text-cyan-600 dark:text-cyan-400">
                                <IconSparkles class="w-6 h-6" />
                            </div>
                            <div class="min-w-0">
                                <h1 class="text-lg font-bold">Build multimodal workflows</h1>
                                <p class="text-sm text-gray-500 dark:text-gray-400 max-w-2xl">
                                    Chain LLM, image, speech, video, music and RAG nodes on a visual canvas.
                                    Pick a template below to start from a working graph, or create a blank
                                    workflow from the sidebar. Templates are filtered by the bindings you
                                    have configured.
                                </p>
                            </div>
                        </div>
                        <div class="grow min-h-0">
                            <FlowTemplateGallery @created="() => {}" />
                        </div>
                    </div>
                </template>
                <template #fallback>
                    <div class="flex items-center justify-center h-full text-gray-500">Loading...</div>
                </template>
            </Suspense>
        </div>
    </div>

    <Teleport to="body">
        <NodeCreatorModal v-if="showCreator" @close="showCreator = false" />
        <FlowHelpDrawer v-if="showHelp" @close="showHelp = false" />
    </Teleport>
</template>

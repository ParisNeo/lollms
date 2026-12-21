
<!-- frontend/webui/src/components/studio/AppsOnboarding.vue -->
<!--
  First-run onboarding for Apps Studio.

  A lightweight, dismissible 4-step modal shown once per browser (localStorage
  flag). It explains the studio in one screen and gives the user two obvious
  actions: create their first app, or open the full guide in-place. It is also
  reachable later from the "?" button, so nothing is lost once dismissed.
-->
<script setup>
import { ref, computed } from 'vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconBookOpen from '../../assets/icons/IconBookOpen.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';

const props = defineProps({
    open: { type: Boolean, default: false },
});
const emit = defineEmits(['close', 'create-app', 'open-guide']);

const STORAGE_KEY = 'lollms.apps.onboarding.v1';

const stepIndex = ref(0);

const steps = [
    {
        icon: '1',
        title: 'Start from a template',
        body: 'Click + to open the New App wizard. Pick a foundation (Chat, Dashboard, To-Do, 3D game...) and tick the features you want. Every choice becomes a requirement the Companion always honours.',
        hint: 'Blank apps work too - you are never locked into a template.',
    },
    {
        icon: '2',
        title: 'Build by chatting',
        body: 'Describe what you want in the Companion chat on the left. It writes real HTML/CSS/JS files, and the preview on the right refreshes live. Ask it to read the console or take a screenshot when something is off.',
        hint: 'Every edit is versioned - open History to diff or restore any file.',
    },
    {
        icon: '3',
        title: 'Backend & AI powers for free',
        body: 'Declare tables in app.backend.json and use window.appDB for SQLite persistence. Call window.lollmsPowers for text, vision (webcam/photo Q&A), image, speech, transcription and RAG - no API keys to manage.',
        hint: 'Data can be private per viewer (scope: "user") or shared (scope: "shared").',
    },
    {
        icon: '4',
        title: 'Publish, share or export',
        body: 'Publish puts the app in your app menu. Share grants a friend read-only use. Export downloads a standalone FastAPI, Node.js or PHP project - or a WordPress plugin - that runs without LoLLMs.',
        hint: 'Apps with auth required ship a built-in login when exported.',
    },
];

const currentStep = computed(() => steps[stepIndex.value]);
const isLastStep = computed(() => stepIndex.value === steps.length - 1);

function next() {
    if (isLastStep.value) {
        dismiss();
        return;
    }
    stepIndex.value += 1;
}

function back() {
    if (stepIndex.value > 0) stepIndex.value -= 1;
}

function dismiss() {
    try { localStorage.setItem(STORAGE_KEY, '1'); } catch (e) { /* storage may be disabled */ }
    emit('close');
}

function startCreating() {
    dismiss();
    emit('create-app');
}

function openGuide() {
    dismiss();
    emit('open-guide');
}
</script>

<template>
    <div v-if="open" class="fixed inset-0 z-[80] flex items-center justify-center p-4">
        <div class="absolute inset-0 bg-black/50 backdrop-blur-sm" @click="dismiss"></div>

        <div
            class="relative w-full max-w-lg rounded-2xl border border-border-main bg-bg-card shadow-2xl overflow-hidden"
            role="dialog"
            aria-modal="true"
            aria-label="Welcome to Apps Studio"
        >
            <!-- Header -->
            <div class="px-5 pt-5 pb-3 flex items-start justify-between gap-3">
                <div class="flex items-center gap-2.5">
                    <div class="w-9 h-9 rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 text-white flex items-center justify-center shadow">
                        <IconSparkles class="w-4.5 h-4.5" />
                    </div>
                    <div>
                        <h2 class="text-sm font-black tracking-tight text-gray-900 dark:text-white">Welcome to Apps Studio</h2>
                        <p class="text-[11px] text-gray-500">Describe it - the Companion builds it.</p>
                    </div>
                </div>
                <button
                    @click="dismiss"
                    class="btn btn-secondary btn-xs h-7"
                    title="Dismiss"
                >
                    <IconXMark class="w-3.5 h-3.5" />
                </button>
            </div>

            <!-- Step progress -->
            <div class="px-5 flex items-center gap-1.5">
                <button
                    v-for="(step, i) in steps"
                    :key="i"
                    @click="stepIndex = i"
                    class="h-1.5 rounded-full transition-all"
                    :class="i === stepIndex
                        ? 'w-8 bg-blue-600'
                        : i < stepIndex
                            ? 'w-4 bg-blue-300 dark:bg-blue-700'
                            : 'w-4 bg-gray-200 dark:bg-gray-700'"
                    :title="`Step ${i + 1}`"
                ></button>
            </div>

            <!-- Body -->
            <div class="px-5 py-4">
                <div class="flex items-start gap-3">
                    <div class="w-8 h-8 shrink-0 rounded-lg bg-blue-50 dark:bg-blue-900/30 text-blue-600 flex items-center justify-center text-sm font-black border border-blue-200 dark:border-blue-800">
                        {{ currentStep.icon }}
                    </div>
                    <div class="min-w-0">
                        <h3 class="text-sm font-bold text-gray-900 dark:text-white mb-1">{{ currentStep.title }}</h3>
                        <p class="text-[12.5px] leading-relaxed text-gray-600 dark:text-gray-300">{{ currentStep.body }}</p>
                        <p class="mt-2 text-[11px] text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-900/20 border border-blue-100 dark:border-blue-800 rounded-lg px-2.5 py-1.5">
                            {{ currentStep.hint }}
                        </p>
                    </div>
                </div>
            </div>

            <!-- Footer actions -->
            <div class="px-5 pb-5 pt-1 flex items-center justify-between gap-2 flex-wrap">
                <button
                    @click="openGuide"
                    class="btn btn-secondary btn-xs h-8 flex items-center gap-1 text-[11px] font-bold"
                    title="Open the full guide"
                >
                    <IconBookOpen class="w-3.5 h-3.5" />
                    Read the guide
                </button>

                <div class="flex items-center gap-1.5">
                    <button
                        v-if="stepIndex > 0"
                        @click="back"
                        class="btn btn-secondary btn-xs h-8 text-[11px] font-bold"
                    >Back</button>
                    <button
                        v-if="!isLastStep"
                        @click="next"
                        class="btn btn-primary btn-xs h-8 text-[11px] font-bold"
                    >Next</button>
                    <button
                        v-else
                        @click="startCreating"
                        class="btn btn-primary btn-xs h-8 flex items-center gap-1 text-[11px] font-bold"
                    >
                        <IconPlus class="w-3.5 h-3.5" />
                        Create your first app
                    </button>
                </div>
            </div>
        </div>
    </div>
</template>

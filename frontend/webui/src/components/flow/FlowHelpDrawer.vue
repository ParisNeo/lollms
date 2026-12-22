
<script setup>
import { computed } from 'vue';
import { useFlowStore } from '../../stores/flow';
import IconXMark from '../../assets/icons/IconXMark.vue';

/**
 * Capability-aware Flow Studio help drawer.
 * Shows (1) which bindings are active for the current user, (2) the node
 * reference grouped by category, (3) recipes built from the nodes that are
 * actually usable right now.
 */
const emit = defineEmits(['close']);
const flowStore = useFlowStore();

const CAP_INFO = [
    { key: 'llm', label: 'LLM', emoji: '💬', hint: 'Text generation, reasoning, JSON extraction.' },
    { key: 'tti', label: 'Image (TTI)', emoji: '🎨', hint: 'Text-to-image generation.' },
    { key: 'tts', label: 'Speech (TTS)', emoji: '🔊', hint: 'Text-to-speech narration.' },
    { key: 'stt', label: 'Transcription (STT)', emoji: '🎙️', hint: 'Speech-to-text transcription.' },
    { key: 'ttv', label: 'Video (TTV)', emoji: '🎥', hint: 'Text-to-video generation.' },
    { key: 'ttm', label: 'Music (TTM)', emoji: '🎵', hint: 'Text-to-music / song generation.' },
    { key: 'rag', label: 'Datastore (RAG)', emoji: '📚', hint: 'Retrieval from a datastore of documents.' },
];

const RECIPES = [
    { title: 'Prompt enhancer', caps: ['llm'], steps: 'Text Input → LLM Text → Text Output' },
    { title: 'Grounded Q&A', caps: ['llm', 'rag'], steps: 'Text Input → RAG Query → Prompt Template → LLM Text → Text Output' },
    { title: 'Idea to image', caps: ['llm', 'tti'], steps: 'Text Input → LLM Text (prompt) → Image Generation → Image Output' },
    { title: 'Text to narration', caps: ['llm', 'tts'], steps: 'Text Input → LLM Text (script) → Text to Speech → Audio Output' },
    { title: 'Transcribe & summarize', caps: ['stt', 'llm'], steps: 'Speech to Text → LLM Text (summary) → Text Output' },
    { title: 'Poem to song', caps: ['llm', 'ttm'], steps: 'Text Input → LLM Text (lyrics) → Music Generation → Audio Output' },
    { title: 'Idea to video', caps: ['llm', 'ttv'], steps: 'Text Input → LLM Text (prompt) → Video Generation → Video Output' },
    { title: 'Sentiment router', caps: ['llm'], steps: 'Text Input → LLM JSON → JSON Pick → Condition → Text Output' },
];

const nodeGroups = computed(() => {
    const groups = {};
    flowStore.nodeDefinitions.forEach((def) => {
        const cat = def.category || 'General';
        (groups[cat] ||= []).push(def);
    });
    return Object.entries(groups)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([category, items]) => ({
            category,
            items: items.sort((a, b) => a.label.localeCompare(b.label)),
        }));
});

function recipeAvailable(recipe) {
    return recipe.caps.every((c) => flowStore.capabilities[c]);
}

function missingCaps(recipe) {
    return recipe.caps.filter((c) => !flowStore.capabilities[c]);
}
</script>

<template>
    <div class="fixed inset-0 z-50 bg-black/50 backdrop-blur-sm flex justify-end" @click.self="emit('close')">
        <aside class="h-full w-full max-w-md bg-bg-card border-l border-border-main flex flex-col shadow-2xl">
            <!-- Header -->
            <div class="px-4 py-3 border-b border-border-main flex items-center justify-between shrink-0">
                <div>
                    <h2 class="text-base font-bold">Flow Studio Guide</h2>
                    <p class="text-[11px] text-gray-500">What your bindings can do right now.</p>
                </div>
                <button class="p-1 rounded-full hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-400 hover:text-red-500" @click="emit('close')">
                    <IconXMark class="w-5 h-5" />
                </button>
            </div>

            <div class="grow overflow-y-auto p-4 space-y-6 custom-scrollbar">
                <!-- Capabilities -->
                <section>
                    <h3 class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-2">Active capabilities</h3>
                    <div class="space-y-1.5">
                        <div
                            v-for="cap in CAP_INFO"
                            :key="cap.key"
                            class="flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs"
                            :class="flowStore.capabilities[cap.key]
                                ? 'border-emerald-200 dark:border-emerald-800 bg-emerald-50/60 dark:bg-emerald-900/20'
                                : 'border-border-main opacity-60'"
                        >
                            <span class="text-base leading-none">{{ cap.emoji }}</span>
                            <div class="min-w-0 flex-1">
                                <div class="font-semibold flex items-center gap-1.5">
                                    {{ cap.label }}
                                    <span
                                        class="text-[9px] px-1.5 rounded"
                                        :class="flowStore.capabilities[cap.key]
                                            ? 'bg-emerald-600 text-white'
                                            : 'bg-gray-200 dark:bg-gray-700 text-gray-500'"
                                    >
                                        {{ flowStore.capabilities[cap.key] ? 'ready' : 'not configured' }}
                                    </span>
                                </div>
                                <p class="text-[10px] text-gray-500 leading-tight">{{ cap.hint }}</p>
                            </div>
                        </div>
                    </div>
                    <p class="text-[10px] text-gray-400 mt-2">
                        Bindings are configured per user in Settings → Bindings.
                    </p>
                </section>

                <!-- Recipes -->
                <section>
                    <h3 class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-2">Recipes you can build now</h3>
                    <div class="space-y-2">
                        <div
                            v-for="recipe in RECIPES"
                            :key="recipe.title"
                            class="rounded-lg border p-2.5"
                            :class="recipeAvailable(recipe)
                                ? 'border-border-main'
                                : 'border-dashed border-border-main opacity-55'"
                        >
                            <div class="flex items-center justify-between gap-2">
                                <span class="text-xs font-bold">{{ recipe.title }}</span>
                                <span
                                    v-if="recipeAvailable(recipe)"
                                    class="text-[9px] px-1.5 py-0.5 rounded bg-cyan-100 text-cyan-700 dark:bg-cyan-900/40 dark:text-cyan-300"
                                >ready</span>
                                <span v-else class="text-[9px] text-red-400">needs {{ missingCaps(recipe).join(', ') }}</span>
                            </div>
                            <p class="text-[10px] text-gray-500 mt-1 font-mono leading-snug">{{ recipe.steps }}</p>
                        </div>
                    </div>
                </section>

                <!-- Node reference -->
                <section>
                    <h3 class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-2">Node reference</h3>
                    <div class="space-y-3">
                        <div v-for="group in nodeGroups" :key="group.category">
                            <h4 class="text-[11px] font-bold text-gray-600 dark:text-gray-300 mb-1">{{ group.category }}</h4>
                            <div class="space-y-1">
                                <div v-for="node in group.items" :key="node.id" class="text-[11px] leading-tight">
                                    <span class="font-semibold">{{ node.label }}</span>
                                    <span class="text-gray-500"> — {{ node.description }}</span>
                                </div>
                            </div>
                        </div>
                    </div>
                </section>

                <!-- Tips -->
                <section>
                    <h3 class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-2">Tips</h3>
                    <ul class="text-[11px] text-gray-600 dark:text-gray-300 space-y-1 list-disc pl-4">
                        <li>Double-click a node in the palette to drop it on the canvas.</li>
                        <li>Drag from an output dot to an input dot to connect nodes.</li>
                        <li>Click a connection line to delete it.</li>
                        <li>Use <b>Run Flow</b> to fill in the runner form and watch each node execute.</li>
                        <li>Unconnected inputs become fields in the runner form.</li>
                    </ul>
                </section>
            </div>
        </aside>
    </div>
</template>

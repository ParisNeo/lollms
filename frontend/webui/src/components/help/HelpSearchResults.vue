
<!-- frontend/webui/src/components/help/HelpSearchResults.vue -->
<!--
  Search results as anchored cards: each hit shows its document, section and a
  snippet with the query terms highlighted so the reader can jump straight to
  the relevant paragraph.
-->
<script setup>
import { computed } from 'vue';
import IconMagnifyingGlass from '../../assets/icons/IconMagnifyingGlass.vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

const props = defineProps({
    query: { type: String, default: '' },
    hits: { type: Array, default: () => [] },
    total: { type: Number, default: 0 },
    loading: { type: Boolean, default: false },
    error: { type: String, default: '' },
});
const emit = defineEmits(['select', 'back']);

/** Escape HTML before injecting the highlight marks. */
function escapeHtml(text) {
    return String(text || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

const terms = computed(() => props.query.trim().split(/\s+/).filter(t => t.length >= 2));

function highlight(snippet) {
    let html = escapeHtml(snippet);
    for (const term of terms.value) {
        const escaped = escapeHtml(term).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        html = html.replace(new RegExp(`(${escaped})`, 'gi'), '<mark class="bg-amber-200 dark:bg-amber-500/40 text-inherit rounded px-0.5">$1</mark>');
    }
    return html;
}
</script>

<template>
    <div class="max-w-3xl mx-auto px-5 py-8 md:px-10 md:py-12">
        <button
            type="button"
            @click="emit('back')"
            class="text-xs font-semibold text-gray-500 hover:text-blue-600 transition-colors mb-5"
        >← Back to documentation</button>

        <h1 class="text-2xl md:text-3xl font-black tracking-tight text-gray-900 dark:text-white flex items-center gap-2">
            <IconMagnifyingGlass class="w-6 h-6 text-blue-500" />
            Results for “{{ query }}”
        </h1>

        <p v-if="!loading && !error" class="mt-1 text-sm text-gray-500">
            {{ total }} {{ total === 1 ? 'match' : 'matches' }} across the documentation.
        </p>

        <div v-if="loading" class="flex items-center justify-center gap-2 py-16 text-blue-500">
            <IconAnimateSpin class="w-5 h-5 animate-spin" />
            <span class="text-xs font-black uppercase tracking-widest">Searching…</span>
        </div>

        <div v-else-if="error" class="mt-6 p-4 rounded-2xl bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-sm text-red-700 dark:text-red-300">
            {{ error }}
        </div>

        <div v-else-if="hits.length === 0" class="mt-8 p-8 rounded-2xl border border-dashed border-border-main text-center">
            <p class="text-sm font-bold text-gray-700 dark:text-gray-200">No documentation matches “{{ query }}”.</p>
            <p class="mt-1 text-xs text-gray-500">Try a shorter term, or browse the topics in the sidebar.</p>
        </div>

        <ul v-else class="mt-6 space-y-3">
            <li v-for="hit in hits" :key="`${hit.slug}-${hit.anchor}`">
                <button
                    type="button"
                    @click="emit('select', hit)"
                    class="w-full text-left p-4 rounded-2xl border border-border-main bg-bg-card hover:border-blue-400 dark:hover:border-blue-600 hover:shadow-md transition-all group"
                >
                    <div class="flex items-center justify-between gap-2">
                        <span class="text-sm font-bold text-gray-900 dark:text-white group-hover:text-blue-600 dark:group-hover:text-blue-400">
                            {{ hit.title }}
                        </span>
                        <IconChevronRight class="w-4 h-4 text-gray-300 group-hover:text-blue-500 shrink-0 transition-colors" />
                    </div>
                    <p class="mt-0.5 text-[11px] font-bold uppercase tracking-wider text-gray-400">
                        {{ hit.group }}<template v-if="hit.section && hit.section !== hit.title"> · {{ hit.section }}</template>
                    </p>
                    <p class="mt-2 text-sm leading-relaxed text-gray-600 dark:text-gray-300" v-html="highlight(hit.snippet)"></p>
                </button>
            </li>
        </ul>
    </div>
</template>

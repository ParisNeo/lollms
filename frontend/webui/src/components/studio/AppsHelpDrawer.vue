
<!-- frontend/webui/src/components/studio/AppsHelpDrawer.vue -->
<!--
  In-studio documentation drawer for Apps Studio. Fetches the curated help
  topic (`apps_studio_guide.md`) through the shared help API and renders it as
  markdown, with a quick table of contents so a first-time user can jump to
  the part they need without leaving the workspace.
-->
<script setup>
import { ref, computed, watch, onMounted, nextTick } from 'vue';
import { marked } from 'marked';
import apiClient from '../../services/api';
import IconBookOpen from '../../assets/icons/IconBookOpen.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

const props = defineProps({
    open: { type: Boolean, default: false },
    /** Optional anchor slug to scroll to once rendered (e.g. 'backend'). */
    anchor: { type: String, default: '' },
});
const emit = defineEmits(['close', 'create-app']);

const markdown = ref('');
const isLoading = ref(false);
const loadError = ref('');
const bodyRef = ref(null);
const activeAnchor = ref('');

const TOPIC = 'apps_studio_guide.md';
const FALLBACK = `# Apps Studio - Quick Start

**Create an app**: click **+** on the left, pick a template, tick the features you want, and confirm.

**Build with AI**: chat with the **Companion** on the left; the live app updates on the right.

**Backend**: declare tables in \`app.backend.json\` and use \`window.appDB\` (\`me()\`, \`table().list()/create()\`, \`query()\`).

**AI powers**: \`window.lollmsPowers\` gives you \`text\`, \`vision\` (webcam/photo Q&A), \`image\`, \`speech\`, \`transcribe\`, \`rag\`.

**Export**: download a standalone FastAPI / Node.js / PHP project or a WordPress plugin.

> The full guide could not be loaded. Check your connection and try again, or use the Help page in the main menu.
`;

/**
 * Turn a heading into a stable slug. Mirrors the anchor strategy used by the
 * Help view so deep links are consistent across the platform.
 */
function slugify(text) {
    return String(text || '')
        .toLowerCase()
        .replace(/[^\w]+/g, '-')
        .replace(/^-+|-+$/g, '');
}

marked.use({
    renderer: {
        heading(arg1, arg2) {
            let text = '';
            let depth = 1;
            if (arg1 && typeof arg1 === 'object') {
                text = arg1.text || '';
                depth = arg1.depth || 1;
            } else {
                text = arg1 || '';
                depth = arg2 || 1;
            }
            const id = slugify(text);
            return `<h${depth} id="${id}" class="scroll-mt-4 font-black tracking-tight text-gray-900 dark:text-white ${depth <= 2 ? 'mt-6 mb-3 text-lg' : 'mt-5 mb-2 text-base'}">${text}</h${depth}>`;
        },
        code(arg1) {
            let code = '';
            if (arg1 && typeof arg1 === 'object') code = arg1.text || '';
            else code = arg1 || '';
            const escaped = String(code)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;');
            return `<pre class="my-3 p-3 rounded-xl bg-gray-900 text-gray-100 text-[11.5px] leading-relaxed overflow-x-auto"><code>${escaped}</code></pre>`;
        },
    },
});

const html = computed(() => (markdown.value ? marked.parse(markdown.value) : ''));

/** Pull the `##` headings out of the rendered document for the TOC. */
const toc = computed(() => {
    const items = [];
    const regex = /^##\s+(.+)$/gm;
    let match;
    while ((match = regex.exec(markdown.value)) !== null) {
        const text = match[1].trim();
        items.push({ text, id: slugify(text) });
    }
    return items;
});

async function loadTopic() {
    isLoading.value = true;
    loadError.value = '';
    try {
        const res = await apiClient.get('/api/help/topic', { params: { topic_filename: TOPIC } });
        markdown.value = res.data || FALLBACK;
    } catch (e) {
        markdown.value = FALLBACK;
        loadError.value = 'The full guide could not be loaded (showing the quick reference).';
    } finally {
        isLoading.value = false;
    }
    await nextTick();
    scrollToAnchor(props.anchor);
}

function scrollToAnchor(id) {
    if (!id || !bodyRef.value) return;
    const target = bodyRef.value.querySelector(`#${CSS.escape(id)}`);
    if (target) {
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        activeAnchor.value = id;
    }
}

function jumpTo(id) {
    activeAnchor.value = id;
    scrollToAnchor(id);
}

watch(() => props.open, (isOpen) => {
    if (isOpen && !markdown.value) loadTopic();
    if (isOpen) nextTick(() => scrollToAnchor(props.anchor));
});
watch(() => props.anchor, (id) => { if (props.open) scrollToAnchor(id); });

onMounted(() => { if (props.open) loadTopic(); });
</script>

<template>
    <div
        v-if="open"
        class="fixed inset-0 z-[70] flex justify-end"
        @click.self="emit('close')"
    >
        <!-- Backdrop -->
        <div class="absolute inset-0 bg-black/40 backdrop-blur-[1px]" @click="emit('close')"></div>

        <!-- Drawer -->
        <aside
            class="relative h-full w-full max-w-2xl bg-bg-card border-l border-border-main shadow-2xl flex flex-col overflow-hidden"
            role="dialog"
            aria-label="Apps Studio guide"
        >
            <!-- Header -->
            <header class="shrink-0 px-4 py-3 border-b border-border-main flex items-center justify-between gap-3">
                <div class="flex items-center gap-2 min-w-0">
                    <div class="w-8 h-8 rounded-xl bg-blue-50 dark:bg-blue-900/30 text-blue-600 flex items-center justify-center shrink-0 border border-blue-200 dark:border-blue-800">
                        <IconBookOpen class="w-4 h-4" />
                    </div>
                    <div class="min-w-0">
                        <h2 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200">Apps Studio Guide</h2>
                        <p class="text-[10px] text-gray-500 truncate">Build, power, publish and export apps with AI</p>
                    </div>
                </div>
                <div class="flex items-center gap-1.5 shrink-0">
                    <button
                        @click="emit('create-app')"
                        class="btn btn-primary btn-xs h-7 text-[10px] font-bold"
                        title="Create a new app"
                    >+ New app</button>
                    <button
                        @click="emit('close')"
                        class="btn btn-secondary btn-xs h-7"
                        title="Close guide"
                    >
                        <IconXMark class="w-3.5 h-3.5" />
                    </button>
                </div>
            </header>

            <div class="grow flex min-h-0 overflow-hidden">
                <!-- Quick TOC -->
                <nav
                    v-if="toc.length"
                    class="hidden sm:flex w-44 shrink-0 flex-col gap-0.5 p-2 border-r border-border-main overflow-y-auto custom-scrollbar"
                >
                    <button
                        v-for="item in toc"
                        :key="item.id"
                        @click="jumpTo(item.id)"
                        class="text-left text-[11px] px-2 py-1 rounded-lg transition-colors"
                        :class="activeAnchor === item.id
                            ? 'bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 font-bold'
                            : 'text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800'"
                    >{{ item.text }}</button>
                </nav>

                <!-- Document -->
                <div ref="bodyRef" class="grow overflow-y-auto px-5 py-4 custom-scrollbar">
                    <div v-if="isLoading" class="flex items-center justify-center gap-2 py-16 text-blue-500">
                        <IconAnimateSpin class="w-5 h-5 animate-spin" />
                        <span class="text-xs font-bold uppercase tracking-wider">Loading guide...</span>
                    </div>
                    <template v-else>
                        <div v-if="loadError" class="mb-3 px-3 py-2 rounded-lg bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 text-[11px] text-amber-800 dark:text-amber-300">
                            {{ loadError }}
                        </div>
                        <div class="apps-doc-prose text-[13px] leading-relaxed text-gray-700 dark:text-gray-300" v-html="html"></div>
                    </template>
                </div>
            </div>
        </aside>
    </div>
</template>

<style scoped>
.apps-doc-prose :deep(p) { margin-bottom: 0.75rem; }
.apps-doc-prose :deep(ul) { margin-bottom: 0.75rem; padding-left: 1.25rem; list-style: disc; }
.apps-doc-prose :deep(ol) { margin-bottom: 0.75rem; padding-left: 1.25rem; list-style: decimal; }
.apps-doc-prose :deep(li + li) { margin-top: 0.25rem; }
.apps-doc-prose :deep(a) { color: #2563eb; text-decoration: underline; }
:global(.dark) .apps-doc-prose :deep(a) { color: #60a5fa; }
.apps-doc-prose :deep(strong) { font-weight: 700; color: #111827; }
:global(.dark) .apps-doc-prose :deep(strong) { color: #ffffff; }
.apps-doc-prose :deep(code) { padding: 0.125rem 0.25rem; border-radius: 0.25rem; background: #f3f4f6; font-size: 12px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
:global(.dark) .apps-doc-prose :deep(code) { background: #1f2937; }
.apps-doc-prose :deep(pre code) { padding: 0; background: transparent; color: inherit; }
.apps-doc-prose :deep(table) { width: 100%; margin: 0.75rem 0; font-size: 12px; border-collapse: collapse; }
.apps-doc-prose :deep(th), .apps-doc-prose :deep(td) { border: 1px solid var(--border-main, #e2e8f0); padding: 0.25rem 0.5rem; text-align: left; vertical-align: top; }
.apps-doc-prose :deep(th) { background: #f9fafb; font-weight: 700; }
:global(.dark) .apps-doc-prose :deep(th) { background: #1f2937; }
.apps-doc-prose :deep(hr) { margin: 1.25rem 0; border-color: var(--border-main, #e2e8f0); }
.apps-doc-prose :deep(blockquote) { border-left: 4px solid #60a5fa; padding-left: 0.75rem; font-style: italic; color: #4b5563; }
:global(.dark) .apps-doc-prose :deep(blockquote) { color: #9ca3af; }
</style>
</｜DSML｜ parameter>
</｜DSML｜ invoke>
</｜DSML｜ calls>

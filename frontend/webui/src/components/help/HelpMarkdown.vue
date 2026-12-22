
<!-- frontend/webui/src/components/help/HelpMarkdown.vue -->
<!--
  Renders one help document as HTML: syntax-highlighted code, anchorable
  headings, internal /help links routed client-side instead of reloading the
  page, and a copy button on every code block.
-->
<script setup>
import { computed, ref, watch } from 'vue';
import { marked } from 'marked';
import hljs from 'highlight.js';
import 'highlight.js/styles/github-dark.css';
import IconCopy from '../../assets/icons/IconCopy.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';

const props = defineProps({
    markdown: { type: String, default: '' },
});
const emit = defineEmits(['navigate']);

const copiedBlockId = ref(null);

/** Shared heading slug. Mirrors `help_service.slugify` so anchors line up. */
function slugify(text) {
    return String(text || '')
        .toLowerCase()
        .replace(/[^\w\s-]/g, '')
        .trim()
        .replace(/[\s_]+/g, '-')
        .replace(/-+/g, '-');
}

marked.use({
    gfm: true,
    breaks: false,
    renderer: {
        heading(token) {
            const depth = token.depth || 1;
            const inner = this.parser.parseInline(token.tokens || []);
            const id = slugify(token.text);
            const size = depth === 1
                ? 'text-3xl md:text-4xl font-black mt-2 mb-6 pb-4 border-b border-border-main'
                : depth === 2
                    ? 'text-2xl font-black mt-10 mb-4 scroll-mt-24'
                    : depth === 3
                        ? 'text-lg font-bold mt-7 mb-3 scroll-mt-24'
                        : 'text-base font-bold mt-5 mb-2 scroll-mt-24';
            return `<h${depth} id="${id}" class="${size} text-gray-900 dark:text-white group">
                ${inner}
                ${depth >= 2 && depth <= 3 ? `<a href="#${id}" class="ml-2 text-blue-500 opacity-0 group-hover:opacity-100 no-underline text-sm" aria-label="Link to this section">#</a>` : ''}
            </h${depth}>`;
        },
        code(token) {
            const raw = token.text || '';
            const language = (token.lang || '').trim().split(/\s+/)[0];
            const safeLanguage = language && hljs.getLanguage(language) ? language : 'plaintext';
            let highlighted;
            try {
                highlighted = hljs.highlight(raw, { language: safeLanguage }).value;
            } catch (e) {
                highlighted = raw.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
            }
            const encoded = encodeURIComponent(raw);
            return `<div class="help-code-block group/code relative my-5 rounded-2xl border border-border-main bg-gray-950 overflow-hidden shadow-lg">
                <div class="flex items-center justify-between px-4 py-2 bg-gray-900/80 border-b border-gray-800">
                    <span class="text-[10px] font-black uppercase tracking-widest text-gray-400">${safeLanguage}</span>
                    <button type="button" data-copy-code class="help-copy-btn flex items-center gap-1 text-[10px] font-bold text-gray-400 hover:text-white transition-colors" data-code="${encoded}">
                        <svg class="w-3 h-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
                        <span class="label">Copy</span>
                    </button>
                </div>
                <pre class="hljs language-${safeLanguage} overflow-x-auto p-4 text-[13px] leading-relaxed"><code>${highlighted}</code></pre>
            </div>`;
        },
        link(token) {
            const href = token.href || '';
            const inner = this.parser.parseInline(token.tokens || []);
            const isInternal = href.includes('/help?') || href.startsWith('#');
            return `<a href="${href}" ${isInternal ? 'data-help-link' : 'target="_blank" rel="noopener noreferrer"'} class="text-blue-600 dark:text-blue-400 font-semibold no-underline hover:underline">${inner}</a>`;
        },
        table(token) {
            const header = token.header
                .map(cell => `<th class="px-3 py-2 text-left text-[11px] font-black uppercase tracking-wider text-gray-600 dark:text-gray-300 bg-gray-50 dark:bg-gray-800/60">${this.parser.parseInline(cell.tokens || [])}</th>`)
                .join('');
            const rows = token.rows
                .map((row, rowIndex) => `<tr class="${rowIndex % 2 === 1 ? 'bg-gray-50/60 dark:bg-gray-800/30' : ''}">${row.map(cell => `<td class="px-3 py-2 text-sm align-top border-t border-border-main">${this.parser.parseInline(cell.tokens || [])}</td>`).join('')}</tr>`)
                .join('');
            return `<div class="my-6 overflow-x-auto rounded-xl border border-border-main"><table class="w-full border-collapse"><thead><tr>${header}</tr></thead><tbody>${rows}</tbody></table></div>`;
        },
        blockquote(token) {
            const inner = this.parser.parse(token.tokens || []);
            return `<blockquote class="my-5 border-l-4 border-blue-500 bg-blue-50/60 dark:bg-blue-900/20 rounded-r-xl px-4 py-3 text-gray-700 dark:text-gray-300">${inner}</blockquote>`;
        },
    },
});

const html = computed(() => (props.markdown ? marked.parse(props.markdown) : ''));

/** Intercept clicks on internal links and code copy buttons (event delegation). */
function handleClick(event) {
    const copyButton = event.target.closest('[data-copy-code]');
    if (copyButton) {
        const code = decodeURIComponent(copyButton.dataset.code || '');
        navigator.clipboard?.writeText(code).then(() => {
            const label = copyButton.querySelector('.label');
            if (label) {
                label.textContent = 'Copied';
                setTimeout(() => { label.textContent = 'Copy'; }, 1600);
            }
        }).catch(() => { /* clipboard blocked */ });
        return;
    }

    const anchor = event.target.closest('a[data-help-link]');
    if (anchor) {
        event.preventDefault();
        const href = anchor.getAttribute('href') || '';
        if (href.startsWith('#')) {
            const target = document.getElementById(href.slice(1));
            if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
            return;
        }
        const parsed = new URL(href, window.location.origin);
        const topic = parsed.searchParams.get('topic');
        if (topic) {
            emit('navigate', { slug: topic.replace(/\.md$/, ''), anchor: parsed.searchParams.get('section') || parsed.hash.replace(/^#/, '') });
        }
    }
}

// Reset the copy-state marker whenever the document changes.
watch(() => props.markdown, () => { copiedBlockId.value = null; });
</script>

<template>
    <div class="help-prose text-gray-700 dark:text-gray-300 leading-relaxed" @click="handleClick" v-html="html"></div>
</template>

<style scoped>
@reference "tailwindcss";

.help-prose :deep(p) { margin-bottom: 1rem; }
.help-prose :deep(ul) { margin: 0 0 1rem; padding-left: 1.25rem; list-style: disc; }
.help-prose :deep(ol) { margin: 0 0 1rem; padding-left: 1.25rem; list-style: decimal; }
.help-prose :deep(li + li) { margin-top: 0.35rem; }
.help-prose :deep(li > ul) { margin-top: 0.35rem; }
.help-prose :deep(strong) { font-weight: 700; color: #111827; }
.help-prose :deep(:where(.dark) strong) { color: #ffffff; }
.help-prose :deep(code:not(pre code)) {
    padding: 0.1rem 0.35rem;
    border-radius: 0.35rem;
    background: rgb(59 130 246 / 0.1);
    color: #1d4ed8;
    font-size: 0.85em;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.help-prose :deep(:where(.dark) code:not(pre code)) { color: #93c5fd; background: rgb(59 130 246 / 0.2); }
.help-prose :deep(hr) { margin: 2rem 0; border: 0; border-top: 1px solid var(--border-main, #e2e8f0); }
.help-prose :deep(img) { max-width: 100%; border-radius: 0.75rem; border: 1px solid var(--border-main, #e2e8f0); }
.help-prose :deep(pre code) { background: transparent; padding: 0; color: inherit; }
</style>

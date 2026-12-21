
<script setup>
import { ref, computed, watch, nextTick } from 'vue';
import { marked } from 'marked';
import GenericModal from './GenericModal.vue';
import { useUiStore } from '../../stores/ui';
import { useDataStore } from '../../stores/data';
import JsonRenderer from '../ui/JsonRenderer.vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';

const uiStore = useUiStore();
const dataStore = useDataStore();
const props = computed(() => uiStore.modalData('sourceViewer'));

const title = computed(() => props.value?.title || 'Source');
const sourceFilename = computed(() => props.value?.filename || '');
const sourceFilePath = computed(() => props.value?.file_path || '');
const datasourceName = computed(() => props.value?.datasource_name || '');

const chunkContent = computed(() => {
    if (!props.value) return '';
    const candidates = [
        props.value.content,
        props.value.chunk_text,
        props.value.text,
        props.value.full_text,
        props.value.body,
        props.value.chunk_content,
        props.value.snippet,
        props.value.text_snippet,
        props.value.preview,
        props.value.passage,
        props.value.excerpt,
        props.value.body_text,
    ].filter(Boolean).map(String);
    return candidates.length ? candidates.reduce((a, b) => (b.length > a.length ? b : a)) : '';
});

// Resolve the datastore id: explicit field first, otherwise look the datastore
// up by its name (`datasource_name` survives lollms_client's source projection
// as the RAGDataSource name, which is the datastore's name).
const resolvedDatastoreId = computed(() => {
    if (props.value?.datastore_id) return props.value.datastore_id;
    const name = datasourceName.value;
    if (!name) return null;
    const all = [...(dataStore.ownedDataStores || []), ...(dataStore.sharedDataStores || [])];
    const hit = all.find(s => s.name === name) || all.find(s => String(s.name || '').toLowerCase() === name.toLowerCase());
    return hit?.id || null;
});

const canLoadFullDocument = computed(() => Boolean(resolvedDatastoreId.value && sourceFilename.value));

const fullDocumentContent = ref('');
const isLoadingFullDocument = ref(false);
const fullDocumentError = ref('');
const showingFullDocument = ref(false);

async function loadFullDocument() {
    if (!canLoadFullDocument.value || isLoadingFullDocument.value) return;
    if (fullDocumentContent.value) { showingFullDocument.value = true; return; }
    isLoadingFullDocument.value = true;
    fullDocumentError.value = '';
    try {
        const text = await dataStore.fetchFileContent(resolvedDatastoreId.value, sourceFilename.value);
        fullDocumentContent.value = text || '';
        if (fullDocumentContent.value) {
            showingFullDocument.value = true;
        } else {
            fullDocumentError.value = 'The document appears to be empty.';
        }
    } catch (e) {
        fullDocumentError.value = `Could not load the full document: ${e?.response?.data?.detail || e?.message || 'unknown error'}`;
    } finally {
        isLoadingFullDocument.value = false;
    }
}

const score = computed(() => {
    const raw = props.value?.score;
    if (raw === undefined || raw === null || raw === '') return null;
    const num = Number(raw);
    if (!Number.isFinite(num)) return null;
    return Math.round(num > 1 ? num : num * 100);
});
const metadata = computed(() => (props.value?.metadata && Object.keys(props.value.metadata).length > 0) ? props.value.metadata : null);

const searchTerm = ref('');
const searchResults = ref({ count: 0, positions: [], currentIndex: -1 });
const contentRef = ref(null);

// When the modal is opened for a new source, reset and immediately pull the
// complete document — the matched chunk is only a slice of it. The viewer
// defaults to the FULL document with the chunk highlighted inside.
watch(() => props.value, (val) => {
    fullDocumentContent.value = '';
    fullDocumentError.value = '';
    showingFullDocument.value = false;
    searchTerm.value = '';
    if (val && canLoadFullDocument.value) {
        loadFullDocument();
    }
}, { immediate: true });

const activeContent = computed(() => {
    if (showingFullDocument.value && fullDocumentContent.value) return fullDocumentContent.value;
    return chunkContent.value;
});

const scoreColor = computed(() => {
    if (score.value === null) return 'bg-gray-400';
    if (score.value < 50) return 'bg-red-500';
    if (score.value < 80) return 'bg-yellow-500';
    return 'bg-green-500';
});

const parsedSource = computed(() => {
    const raw = activeContent.value || '';
    const metaBlockRegex = /^---\s*(?:Document Context|Metadata|Context)\s*---([\s\S]*?)(?:---[-]*|\n\n)/i;
    const match = raw.match(metaBlockRegex);

    // Only treat it as a metadata header when there's real body text left over;
    // otherwise the entire chunk IS the content and must not be hidden.
    if (match && raw.slice(match[0].length).trim().length > 0) {
        const rawMeta = match[1].trim();
        const metaEntries = [];
        const lines = rawMeta.split('\n');

        for (const line of lines) {
            const colonIdx = line.indexOf(':');
            if (colonIdx > -1) {
                const key = line.substring(0, colonIdx).trim();
                let val = line.substring(colonIdx + 1).trim();
                if (val.startsWith('[') && val.endsWith(']')) {
                    try {
                        const parsed = JSON.parse(val.replace(/'/g, '"'));
                        if (Array.isArray(parsed)) val = parsed.join(', ');
                    } catch (e) {
                        val = val.slice(1, -1).replace(/'/g, '').trim();
                    }
                }
                metaEntries.push({ key, value: val });
            }
        }
        return {
            extractedMetadata: metaEntries.length > 0 ? metaEntries : null,
            bodyContent: raw.slice(match[0].length).trim()
        };
    }
    return { extractedMetadata: null, bodyContent: raw };
});

// Build the phrase to highlight inside the full document: the matched chunk
// text (longest sensible prefix so we match even when headers were stripped).
const highlightPhrase = computed(() => {
    const chunk = chunkContent.value.trim();
    if (!chunk) return '';
    const lines = chunk.split('\n').map(l => l.trim()).filter(l => l.length > 30);
    const candidate = (lines[0] || chunk).slice(0, 160);
    return candidate.length >= 20 ? candidate : '';
});

function escapeHtml(s) {
    return String(s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function highlightChunkInHtml(html) {
    const phrase = highlightPhrase.value;
    if (!phrase || !html) return html;
    const needle = escapeHtml(phrase);
    const regex = new RegExp(`(?![^<]*>)(${needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'i');
    if (regex.test(html)) {
        return html.replace(regex, '<mark class="chunk-match bg-yellow-200 dark:bg-yellow-700/60 rounded px-0.5">$1</mark>');
    }
    // fall back to the first distinctive token of the chunk
    const token = phrase.split(/\s+/).slice(0, 4).join(' ').slice(0, 60);
    if (token.length >= 12) {
        const tEsc = escapeHtml(token).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const re2 = new RegExp(`(?![^<]*>)(${tEsc})`, 'i');
        if (re2.test(html)) {
            return html.replace(re2, '<mark class="chunk-match bg-yellow-200 dark:bg-yellow-700/60 rounded px-0.5">$1</mark>');
        }
    }
    return html;
}

function highlightSearchTerms(html, term) {
    if (!html || !term || !term.trim()) return html;
    const cleanTerm = term.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const regex = new RegExp(`(?![^<]*>)(${cleanTerm})`, 'gi');
    return html.replace(regex, '<mark class="bg-yellow-300 dark:bg-yellow-600 rounded px-0.5">$1</mark>');
}

const renderedMarkdownContent = computed(() => {
    const text = parsedSource.value.bodyContent || '';
    if (!text) return '';
    let html = '';
    try {
        html = marked.parse(text, { gfm: true, breaks: true, mangle: false, headerIds: false });
    } catch (e) {
        html = `<p>${text}</p>`;
    }
    if (showingFullDocument.value) {
        html = highlightChunkInHtml(html);
    }
    if (searchTerm.value) {
        html = highlightSearchTerms(html, searchTerm.value);
    }
    return html;
});

// Scroll to the highlighted chunk (or the top) after the full doc renders.
watch(renderedMarkdownContent, () => {
    nextTick(() => {
        if (!contentRef.value) return;
        const mark = contentRef.value.querySelector('mark.chunk-match');
        if (mark) {
            mark.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
    });
});

watch(searchTerm, (newTerm) => {
    if (!newTerm) {
        searchResults.value = { count: 0, positions: [], currentIndex: -1 };
        return;
    }
    const regex = new RegExp(newTerm.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
    const positions = [];
    let match;
    while ((match = regex.exec(activeContent.value)) !== null) {
        positions.push(match.index);
    }
    searchResults.value = { count: positions.length, positions, currentIndex: positions.length > 0 ? 0 : -1 };
    if (positions.length > 0) {
        nextTick(() => scrollToMatch(0));
    }
});

function scrollToMatch(index) {
    if (!contentRef.value) return;
    const marks = contentRef.value.querySelectorAll('mark');
    if (marks[index]) {
        marks.forEach(mark => mark.classList.remove('current-search-highlight'));
        marks[index].classList.add('current-search-highlight');
        marks[index].scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
}

function navigateSearch(direction) {
    if (searchResults.value.count === 0) return;
    let newIndex = searchResults.value.currentIndex + direction;
    if (newIndex < 0) newIndex = searchResults.value.count - 1;
    if (newIndex >= searchResults.value.count) newIndex = 0;
    searchResults.value.currentIndex = newIndex;
    scrollToMatch(newIndex);
}

const copyState = ref('idle');
let copyResetTimer = null;

async function copyContent() {
    const text = activeContent.value || '';
    if (!text) return;
    try {
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(text);
        } else {
            const ta = document.createElement('textarea');
            ta.value = text;
            ta.style.position = 'fixed';
            ta.style.opacity = '0';
            document.body.appendChild(ta);
            ta.select();
            document.execCommand('copy');
            document.body.removeChild(ta);
        }
        copyState.value = 'copied';
    } catch (e) {
        copyState.value = 'error';
    }
    clearTimeout(copyResetTimer);
    copyResetTimer = setTimeout(() => { copyState.value = 'idle'; }, 1800);
}

function switchToChunk() { showingFullDocument.value = false; }
function switchToFullDocument() { loadFullDocument(); }

const displayFileName = computed(() => sourceFilename.value || (sourceFilePath.value ? sourceFilePath.value.split(/[\\/]/).pop() : ''));
</script>
<template>
    <GenericModal modalName="sourceViewer" :title="title" maxWidthClass="max-w-4xl">
        <template #body>
            <div class="space-y-4 p-4">
                <div v-if="score !== null" class="flex items-center gap-3">
                    <span class="text-sm font-medium shrink-0">Similarity:</span>
                    <div class="w-full bg-gray-200 dark:bg-gray-700 rounded-full h-4 relative overflow-hidden">
                        <div class="h-4 rounded-full text-white text-xs flex items-center justify-center transition-all duration-300" :class="scoreColor" :style="{ width: score + '%' }">
                            <span v-if="score > 10">{{ score }}%</span>
                        </div>
                        <span v-if="score <= 10" class="absolute inset-0 flex items-center justify-center text-xs font-semibold" :class="score > 50 ? 'text-white' : 'text-gray-800 dark:text-gray-200'">{{score}}%</span>
                    </div>
                </div>

                <!-- Original file identity + link -->
                <div v-if="displayFileName || sourceFilePath" class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                    <span class="text-gray-500 dark:text-gray-400">Original file:</span>
                    <a
                        v-if="canLoadFullDocument"
                        href="#"
                        @click.prevent="switchToFullDocument"
                        class="font-semibold text-accent hover:underline break-all"
                        :title="sourceFilePath || displayFileName"
                    >{{ displayFileName || sourceFilePath }}</a>
                    <span v-else class="font-semibold text-gray-700 dark:text-gray-200 break-all">{{ sourceFilePath || displayFileName }}</span>
                    <span v-if="sourceFilePath && displayFileName && sourceFilePath !== displayFileName" class="font-mono text-[10px] text-gray-400 dark:text-gray-500 break-all">{{ sourceFilePath }}</span>
                </div>

                <div v-if="parsedSource.extractedMetadata" 
                     class="p-4 rounded-xl bg-gradient-to-br from-blue-50/80 to-indigo-50/40 dark:from-blue-950/30 dark:to-indigo-950/20 border border-blue-100 dark:border-blue-950/50 space-y-2.5">

                    <div class="flex items-center gap-1.5 text-[10px] font-black uppercase tracking-wider text-blue-600 dark:text-blue-400">
                        <span>Document Context Header</span>
                    </div>

                    <div class="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                        <div v-for="(meta, mIdx) in parsedSource.extractedMetadata" :key="mIdx" 
                             :class="meta.key.toLowerCase() === 'title' ? 'sm:col-span-2' : ''"
                             class="flex flex-col gap-0.5">
                            <span class="text-[10px] font-bold uppercase text-gray-400 dark:text-gray-500">{{ meta.key }}</span>
                            <span class="font-medium text-gray-800 dark:text-gray-200" 
                                  :class="meta.key.toLowerCase() === 'title' ? 'font-bold text-gray-900 dark:text-white' : ''">
                                {{ meta.value }}
                            </span>
                        </div>
                    </div>
                </div>

                <details v-if="metadata" class="p-3 bg-gray-50 dark:bg-gray-800/50 rounded-xl border dark:border-gray-700">
                    <summary class="font-semibold cursor-pointer text-xs uppercase tracking-wider text-gray-500">Raw JSON Metadata</summary>
                    <div class="mt-2">
                        <JsonRenderer :json="metadata" />
                    </div>
                </details>

                <div>
                    <div class="flex flex-wrap items-center justify-between gap-3 mb-2">
                        <div class="flex items-center gap-1">
                            <button
                                v-if="canLoadFullDocument"
                                @click="switchToFullDocument"
                                class="px-3 py-1 text-xs font-semibold rounded-lg border transition-colors flex items-center gap-1.5"
                                :class="showingFullDocument ? 'bg-accent text-white border-transparent' : 'bg-transparent text-gray-600 dark:text-gray-300 border-gray-300 dark:border-gray-700 hover:bg-gray-100 dark:hover:bg-gray-800'"
                                :disabled="isLoadingFullDocument"
                            >
                                <span v-if="isLoadingFullDocument">Loading full document…</span>
                                <span v-else>Full document</span>
                            </button>
                            <button
                                @click="switchToChunk"
                                class="px-3 py-1 text-xs font-semibold rounded-lg border transition-colors"
                                :class="!showingFullDocument ? 'bg-accent text-white border-transparent' : 'bg-transparent text-gray-600 dark:text-gray-300 border-gray-300 dark:border-gray-700 hover:bg-gray-100 dark:hover:bg-gray-800'"
                            >Matched chunk</button>
                        </div>
                        <button
                            @click="copyContent"
                            class="px-3 py-1 text-xs font-semibold rounded-lg border border-gray-300 dark:border-gray-700 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
                            :disabled="!activeContent"
                        >
                            {{ copyState === 'copied' ? 'Copied!' : (copyState === 'error' ? 'Copy failed' : 'Copy') }}
                        </button>
                    </div>

                    <div v-if="fullDocumentError" class="mb-2 text-xs text-red-600 dark:text-red-400">
                        {{ fullDocumentError }}
                    </div>

                    <div class="relative">
                        <input type="text" v-model="searchTerm" placeholder="Search in content..." class="input-field w-full pr-32" />
                        <div v-if="searchTerm" class="absolute inset-y-0 right-0 flex items-center pr-3 text-sm">
                            <span>{{ searchResults.count > 0 ? searchResults.currentIndex + 1 : 0 }} / {{ searchResults.count }}</span>
                            <button @click="navigateSearch(-1)" class="ml-2 p-1 rounded hover:bg-gray-200 dark:hover:bg-gray-600" :disabled="searchResults.count === 0"><IconChevronRight class="w-4 h-4 transform rotate-180" /></button>
                            <button @click="navigateSearch(1)" class="p-1 rounded hover:bg-gray-200 dark:hover:bg-gray-600" :disabled="searchResults.count === 0"><IconChevronRight class="w-4 h-4" /></button>
                        </div>
                    </div>
                    <div ref="contentRef" class="mt-2 p-4 bg-gray-50 dark:bg-gray-900/60 rounded-xl border dark:border-gray-800 max-h-[70vh] overflow-y-auto break-words prose prose-sm dark:prose-invert max-w-none text-xs">
                        <div v-html="renderedMarkdownContent"></div>
                    </div>
                </div>
            </div>
        </template>
        <template #footer>
            <button @click="uiStore.closeModal('sourceViewer')" type="button" class="btn btn-secondary">Close</button>
        </template>
    </GenericModal>
</template>
<style>
.current-search-highlight {
    background-color: #FFA500 !important;
    border-radius: 2px;
}
</style>

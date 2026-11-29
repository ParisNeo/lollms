
<script setup>
import { ref, computed } from 'vue';
import { useNotebookStore } from '../../stores/notebooks';
import { useUiStore } from '../../stores/ui';
import GenericModal from './GenericModal.vue';

// Icons
import IconFileText from '../../assets/icons/IconFileText.vue';
import IconWeb from '../../assets/icons/IconWeb.vue';
import IconBookOpen from '../../assets/icons/IconBookOpen.vue';
import IconVideoCamera from '../../assets/icons/IconVideoCamera.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconMagnifyingGlass from '../../assets/icons/IconMagnifyingGlass.vue';
import IconDocumentText from '../../assets/icons/IconDocumentText.vue';

const notebookStore = useNotebookStore();
const uiStore = useUiStore();

const modalData = computed(() => uiStore.modalData('artefactImportWizard'));
const notebookId = computed(() => modalData.value?.notebookId);

const activeTab = ref('files');
const isProcessing = ref(false);
const isSearchingArxiv = ref(false);

// ── Import progress (whole-import bar) ───────────────────────────────────
// The import walks start → read → parse → transcribe → add → commit → done
// stages. We surface them here as a live bar/label so a slow PDF/DOCX/audio/
// bundle import never looks frozen. `null` means idle (nothing shown).
const progress = ref(null); // { stage, fraction, info } | null

// Human-readable label for each stage the backend/stores can report.
const STAGE_LABELS = {
    start: 'Starting import…',
    read: 'Reading source…',
    parse: 'Parsing content…',
    transcribe: 'Transcribing audio…',
    add: 'Registering artefact…',
    commit: 'Saving versions…',
    done: 'Import complete',
    error: 'Import failed',
};

function onImportProgress(evt) {
    if (!evt || typeof evt !== 'object') return;
    const fraction = Number.isFinite(Number(evt.fraction))
        ? Math.max(0, Math.min(1, Number(evt.fraction)))
        : 0;
    progress.value = {
        stage: evt.stage || 'working',
        fraction,
        info: evt.info || STAGE_LABELS[evt.stage] || '',
    };
}

const progressPercent = computed(() => {
    const f = progress.value?.fraction;
    if (!Number.isFinite(f)) return 0;
    return Math.round(Math.max(0, Math.min(1, f)) * 100);
});

const progressLabel = computed(() => {
    if (!progress.value) return '';
    const stageText = STAGE_LABELS[progress.value.stage] || progress.value.stage;
    const info = progress.value.info;
    // Avoid duplicating the stage label when info already says the same thing.
    return info && info !== stageText ? `${stageText} · ${info}` : (info || stageText);
});

// Arxiv search state
const arxivQuery = ref('');
const arxivResults = ref([]);
const arxivSelected = ref([]);

const form = ref({
    urls: [],
    wikipedia_urls: [],
    youtube_configs: [], // { url: '', lang: 'en' }
    files: [],
    manual_title: '',
    manual_content: ''
});

const languages = [
    { code: 'en', name: 'English' },
    { code: 'fr', name: 'French' },
    { code: 'es', name: 'Spanish' },
    { code: 'de', name: 'German' },
    { code: 'it', name: 'Italian' },
    { code: 'pt', name: 'Portuguese' },
    { code: 'zh', name: 'Chinese' },
    { code: 'ja', name: 'Japanese' },
    { code: 'ru', name: 'Russian' }
];

// Temp inputs
const tempUrl = ref('');
const tempWiki = ref('');
const tempYt = ref({ url: '', lang: 'en' });
const fileInput = ref(null);

const addUrl = () => { if (tempUrl.value.trim()) { form.value.urls.push(tempUrl.value.trim()); tempUrl.value = ''; } };
const addWiki = () => { if (tempWiki.value.trim()) { form.value.wikipedia_urls.push(tempWiki.value.trim()); tempWiki.value = ''; } };
const addYt = () => { if (tempYt.value.url.trim()) { form.value.youtube_configs.push({ ...tempYt.value }); tempYt.value.url = ''; } };
const onFileChange = (e) => { form.value.files.push(...Array.from(e.target.files)); e.target.value = ''; };

// Arxiv functions
async function handleArxivSearch() {
    const q = arxivQuery.value.trim();
    if (!q) return;
    isSearchingArxiv.value = true;
    arxivResults.value = [];
    try {
        const results = await notebookStore.searchArxiv(q);
        arxivResults.value = results.map(r => ({
            ...r,
            selected: false,
            ingest_full: false
        }));
    } catch (e) {
        console.error(e);
    } finally {
        isSearchingArxiv.value = false;
    }
}

function toggleArxivSelection(result) {
    result.selected = !result.selected;
    updateArxivSelected();
}

function toggleArxivFullText(result) {
    result.ingest_full = !result.ingest_full;
    updateArxivSelected();
}

function updateArxivSelected() {
    // Update the selected list based on current results
    arxivSelected.value = arxivResults.value
        .filter(r => r.selected)
        .map(r => ({
            entry_id: r.entry_id,
            title: r.title,
            authors: r.authors,
            summary: r.summary,
            pdf_url: r.pdf_url,
            ingest_full: r.ingest_full
        }));
}

function isArxivSelected(id) {
    return arxivSelected.value.some(i => i.entry_id === id);
}

const hasContent = computed(() => {
    return form.value.urls.length > 0 ||
           form.value.wikipedia_urls.length > 0 ||
           form.value.youtube_configs.length > 0 ||
           form.value.files.length > 0 ||
           (form.value.manual_title.trim() && form.value.manual_content.trim()) ||
           arxivSelected.value.length > 0;
});

async function handleImport() {
    if (!notebookId.value) return;
    isProcessing.value = true;
    // Prime the progress bar before any network I/O so the wizard instantly
    // acknowledges the click (the first stage will overwrite this).
    progress.value = { stage: 'start', fraction: 0.0, info: STAGE_LABELS.start };

    // The total item count drives a smooth global fraction. Each unit of work
    // (one file, one URL, one manual entry, one arxiv selection) maps to one
    // slice of [0.0, 0.95]; the final 5% is reserved for the "done" beat so
    // the bar reaches the right edge only when everything has finished.
    const totalUnits =
        form.value.urls.length +
        form.value.wikipedia_urls.length +
        form.value.youtube_configs.length +
        form.value.files.length +
        ((form.value.manual_title.trim() && form.value.manual_content.trim()) ? 1 : 0) +
        arxivSelected.value.length;

    let doneUnits = 0;
    const advance = (extra = {}) => {
        doneUnits += 1;
        const frac = totalUnits > 0
            ? Math.min(0.95, (doneUnits / totalUnits) * 0.95)
            : 0.5;
        progress.value = {
            stage: extra.stage || 'add',
            fraction: frac,
            info: extra.info || `Processed ${doneUnits} of ${totalUnits} item(s)…`,
        };
    };

    try {
        // 1. Process List-based imports (URLs, Wiki, YouTube)
        if (form.value.urls.length || form.value.wikipedia_urls.length || form.value.youtube_configs.length) {
            progress.value = { stage: 'read', fraction: progress.value.fraction, info: 'Fetching web sources…' };
            await notebookStore.importSources({
                urls: form.value.urls,
                wikipedia_urls: form.value.wikipedia_urls,
                youtube_configs: form.value.youtube_configs
            });
            // The store batches URLs/wiki/youtube in a single call; advance the
            // bar by however many units that batch covered.
            const batchUnits =
                form.value.urls.length +
                form.value.wikipedia_urls.length +
                form.value.youtube_configs.length;
            for (let i = 0; i < batchUnits; i++) advance({ info: 'Web sources queued…' });
        }

        // 2. Process Files
        for (let i = 0; i < form.value.files.length; i++) {
            const file = form.value.files[i];
            progress.value = {
                stage: 'read',
                fraction: progress.value.fraction,
                info: `Reading ${file.name} (${i + 1}/${form.value.files.length})…`,
            };
            await notebookStore.uploadSource(file, true);
            advance({ info: `${file.name} queued…` });
        }

        // 3. Process Manual Text
        if (form.value.manual_title && form.value.manual_content) {
            progress.value = { stage: 'add', fraction: progress.value.fraction, info: 'Saving manual notes…' };
            await notebookStore.createManualArtefact(form.value.manual_title, form.value.manual_content);
            advance({ info: 'Manual entry saved…' });
        }

        // 4. Process Arxiv selections
        if (arxivSelected.value.length > 0) {
            progress.value = { stage: 'parse', fraction: progress.value.fraction, info: 'Importing arXiv papers…' };
            await notebookStore.importSources({
                arxiv_selected: arxivSelected.value
            });
            for (let i = 0; i < arxivSelected.value.length; i++) advance({ info: 'arXiv papers queued…' });
        }

        // Finish: reach the right edge only after everything succeeded.
        progress.value = { stage: 'done', fraction: 1.0, info: STAGE_LABELS.done };
        uiStore.addNotification("Knowledge import tasks started.", "success");
        // Small delay so the "done" state is visible before the modal closes.
        setTimeout(() => {
            uiStore.closeModal('artefactImportWizard');
        }, 250);
    } catch (e) {
        progress.value = {
            stage: 'error',
            fraction: progress.value?.fraction || 0,
            info: e?.response?.data?.detail || e?.message || 'Import failed.',
        };
        uiStore.addNotification("Import failed.", "error");
    } finally {
        isProcessing.value = false;
    }
}

const tabs = [
    { id: 'files', label: 'Documents', icon: IconFileText },
    { id: 'web', label: 'Links', icon: IconWeb },
    { id: 'wiki', label: 'Wikipedia', icon: IconBookOpen },
    { id: 'youtube', label: 'YouTube', icon: IconVideoCamera },
    { id: 'arxiv', label: 'Arxiv', icon: IconDocumentText },
    { id: 'manual', label: 'Manual Text', icon: IconPencil }
];
</script>

<template>
    <GenericModal modalName="artefactImportWizard" title="Knowledge Import Wizard" maxWidthClass="max-w-2xl">
        <template #body>
            <div class="flex flex-col h-[500px]">
                <!-- Tab Navigation -->
                <div class="flex border-b dark:border-gray-700 overflow-x-auto no-scrollbar bg-gray-50 dark:bg-gray-800/50 p-1">
                    <button v-for="tab in tabs" :key="tab.id" @click="activeTab = tab.id"
                        class="flex items-center gap-2 px-4 py-2 text-[10px] font-black uppercase tracking-widest transition-all rounded-lg"
                        :class="activeTab === tab.id ? 'bg-white dark:bg-gray-700 text-blue-600 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'">
                        <component :is="tab.icon" class="w-4 h-4" />
                        {{ tab.label }}
                    </button>
                </div>

                <!-- Tab Content -->
                <div class="grow p-6 overflow-y-auto custom-scrollbar">

                    <!-- FILES -->
                    <div v-if="activeTab === 'files'" class="space-y-4">
                        <div @click="fileInput.click()" class="border-2 border-dashed border-gray-200 dark:border-gray-700 rounded-3xl p-12 text-center cursor-pointer hover:bg-blue-50 dark:hover:bg-blue-900/10 transition-all group">
                            <IconPlus class="w-12 h-12 mx-auto text-gray-300 group-hover:text-blue-500 mb-4 transition-colors" />
                            <p class="text-sm font-black uppercase tracking-tighter text-gray-500">Drop Documents Here</p>
                            <p class="text-[10px] text-gray-400 mt-1 uppercase tracking-widest">PDF, DOCX, PPTX, TXT, MD</p>
                            <input type="file" ref="fileInput" @change="onFileChange" multiple class="hidden" />
                        </div>
                        <div class="flex flex-wrap gap-2">
                            <div v-for="(f, i) in form.files" :key="i" class="px-3 py-1.5 bg-purple-50 dark:bg-purple-900/30 text-purple-700 dark:text-purple-300 rounded-xl text-[10px] font-bold flex items-center gap-2 border border-purple-100 dark:border-purple-800">
                                <span class="truncate max-w-[200px]">{{ f.name }}</span>
                                <button @click="form.files.splice(i,1)" class="hover:text-red-500"><IconXMark class="w-3 h-3"/></button>
                            </div>
                        </div>
                    </div>

                    <!-- WEB URLS -->
                    <div v-if="activeTab === 'web'" class="space-y-4">
                        <div class="flex gap-2">
                            <input v-model="tempUrl" @keyup.enter="addUrl" placeholder="Enter link (https://...)" class="input-field grow" />
                            <button @click="addUrl" class="btn btn-secondary"><IconPlus class="w-5 h-5" /></button>
                        </div>
                        <div class="space-y-2">
                            <div v-for="(u, i) in form.urls" :key="i" class="flex items-center justify-between p-3 bg-gray-50 dark:bg-gray-800 rounded-xl text-xs border dark:border-gray-700">
                                <span class="truncate pr-4 font-medium">{{ u }}</span>
                                <button @click="form.urls.splice(i,1)" class="text-red-500 hover:scale-110 transition-transform"><IconXMark class="w-4 h-4"/></button>
                            </div>
                        </div>
                    </div>

                    <!-- WIKIPEDIA -->
                    <div v-if="activeTab === 'wiki'" class="space-y-4">
                        <div class="p-4 bg-blue-50 dark:bg-blue-900/10 rounded-2xl border border-blue-100 dark:border-blue-900/30 text-[10px] text-blue-700 dark:text-blue-300 font-bold uppercase tracking-widest">
                            Ground your notebook with full Wikipedia articles.
                        </div>
                        <div class="flex gap-2">
                            <input v-model="tempWiki" @keyup.enter="addWiki" placeholder="Article Title or Wiki URL..." class="input-field grow" />
                            <button @click="addWiki" class="btn btn-secondary"><IconPlus class="w-5 h-5" /></button>
                        </div>
                        <div class="space-y-2">
                            <div v-for="(u, i) in form.wikipedia_urls" :key="i" class="flex items-center justify-between p-3 bg-gray-100 dark:bg-gray-850 rounded-xl text-xs border-l-4 border-gray-400">
                                <span class="truncate pr-4 font-bold">{{ u }}</span>
                                <button @click="form.wikipedia_urls.splice(i,1)" class="text-red-500 hover:scale-110"><IconXMark class="w-4 h-4"/></button>
                            </div>
                        </div>
                    </div>

                    <!-- YOUTUBE -->
                    <div v-if="activeTab === 'youtube'" class="space-y-4">
                        <div class="flex gap-2">
                            <input v-model="tempYt.url" placeholder="YouTube Video URL..." class="input-field grow" />
                            <select v-model="tempYt.lang" class="input-field w-32">
                                <option v-for="l in languages" :key="l.code" :value="l.code">{{ l.name }}</option>
                            </select>
                            <button @click="addYt" class="btn btn-secondary"><IconPlus class="w-5 h-5" /></button>
                        </div>
                        <div class="space-y-2">
                            <div v-for="(y, i) in form.youtube_configs" :key="i" class="flex items-center justify-between p-3 bg-red-50 dark:bg-red-900/10 rounded-xl text-xs border-l-4 border-red-500">
                                <span class="truncate pr-4 font-bold text-red-700 dark:text-red-400">{{ y.url }}</span>
                                <div class="flex items-center gap-3">
                                    <span class="text-[9px] font-black uppercase px-2 py-1 bg-white dark:bg-gray-800 rounded border border-red-200">{{ y.lang }}</span>
                                    <button @click="form.youtube_configs.splice(i,1)" class="text-red-500 hover:scale-110"><IconXMark class="w-4 h-4"/></button>
                                </div>
                            </div>
                        </div>
                    </div>

                    <!-- ARXIV -->
                    <div v-if="activeTab === 'arxiv'" class="space-y-4">
                        <div class="p-4 bg-orange-50 dark:bg-orange-900/10 rounded-2xl border border-orange-100 dark:border-orange-900/30 text-[10px] text-orange-700 dark:text-orange-300 font-bold uppercase tracking-widest">
                            Search and import research papers from Arxiv.
                        </div>

                        <div class="flex gap-2">
                            <input v-model="arxivQuery" @keyup.enter="handleArxivSearch" placeholder="Search Arxiv (e.g. 'transformer attention')..." class="input-field grow" />
                            <button @click="handleArxivSearch" class="btn btn-secondary" :disabled="isSearchingArxiv">
                                <IconAnimateSpin v-if="isSearchingArxiv" class="w-4 h-4 animate-spin"/>
                                <IconMagnifyingGlass v-else class="w-4 h-4"/>
                            </button>
                        </div>

                        <!-- Search Results -->
                        <div v-if="arxivResults.length > 0" class="space-y-2 max-h-80 overflow-y-auto custom-scrollbar border-t dark:border-gray-700 pt-2">
                            <div v-for="res in arxivResults" :key="res.entry_id" class="p-3 bg-white dark:bg-gray-700 rounded-lg text-xs shadow-sm border border-transparent hover:border-blue-300 transition-colors">
                                <div class="flex justify-between items-start gap-2">
                                    <div class="flex items-start gap-2 grow">
                                        <input type="checkbox" :checked="isArxivSelected(res.entry_id)" @change="toggleArxivSelection(res)" class="mt-1 rounded text-blue-600 focus:ring-blue-500" />
                                        <div>
                                            <p class="font-bold text-gray-900 dark:text-white leading-tight">{{ res.title }}</p>
                                            <p class="text-[10px] text-gray-500 mt-0.5">{{ res.authors.slice(0,2).join(', ') }}{{ res.authors.length > 2 ? ' et al.' : '' }} • {{ res.published }}</p>
                                        </div>
                                    </div>
                                </div>
                                <div class="mt-2 pl-6 flex items-center justify-between">
                                    <label class="flex items-center gap-2 cursor-pointer select-none">
                                        <div class="relative inline-block w-8 h-4 align-middle select-none transition duration-200 ease-in">
                                            <input type="checkbox" v-model="res.ingest_full" class="toggle-checkbox absolute block w-4 h-4 rounded-full bg-white border-4 appearance-none cursor-pointer" :class="res.ingest_full ? 'right-0 border-blue-600' : 'left-0 border-gray-300'"/>
                                            <div class="toggle-label block overflow-hidden h-4 rounded-full cursor-pointer bg-gray-300" :class="res.ingest_full ? 'bg-blue-600' : ''"></div>
                                        </div>
                                        <span class="text-[10px] font-bold uppercase" :class="res.ingest_full ? 'text-blue-600' : 'text-gray-400'">{{ res.ingest_full ? 'Full PDF' : 'Abstract' }}</span>
                                    </label>
                                    <a :href="res.pdf_url" target="_blank" class="text-blue-500 hover:underline text-[10px]">View PDF ↗</a>
                                </div>
                            </div>
                        </div>

                        <!-- Selected List -->
                        <div v-if="arxivSelected.length > 0" class="border-t dark:border-gray-700 pt-2">
                            <p class="text-[10px] uppercase font-bold text-gray-500 mb-1">Selected Papers ({{ arxivSelected.length }})</p>
                            <ul class="space-y-1 max-h-32 overflow-y-auto custom-scrollbar">
                                <li v-for="item in arxivSelected" :key="item.entry_id" class="flex justify-between items-center text-xs bg-blue-50 dark:bg-blue-900/20 px-2 py-1.5 rounded">
                                    <span class="truncate pr-2 font-medium">{{ item.title }} <span v-if="item.ingest_full" class="text-[9px] bg-blue-200 text-blue-800 px-1 rounded ml-1">PDF</span></span>
                                    <button @click="toggleArxivSelection(arxivResults.find(r => r.entry_id === item.entry_id))" class="text-red-500 hover:text-red-700"><IconXMark class="w-3 h-3"/></button>
                                </li>
                            </ul>
                        </div>
                    </div>

                    <!-- MANUAL TEXT -->
                    <div v-if="activeTab === 'manual'" class="space-y-4 h-full flex flex-col">
                        <input v-model="form.manual_title" placeholder="Artefact Title (e.g. Brainstorming Notes)" class="input-field font-bold" />
                        <textarea v-model="form.manual_content" placeholder="Paste or type content here..." class="grow input-field text-sm leading-relaxed min-h-[200px] resize-none"></textarea>
                    </div>

                </div>

                <!-- Footer -->
                <div class="p-6 border-t dark:border-gray-700 bg-gray-50 dark:bg-gray-800/30 flex flex-col gap-3">
                    <!-- Live import progress: only shown while the ingestion is in flight.
                         Renders the whole-import stage (start -> read -> parse -> transcribe
                         -> add -> commit -> done) with a monotonic fill so long PDF/DOCX/
                         audio/bundle imports never feel frozen. -->
                    <div v-if="isProcessing" class="w-full">
                        <div class="flex items-center justify-between mb-1.5 gap-3">
                            <span class="text-[10px] font-bold uppercase tracking-widest text-blue-600 dark:text-blue-400 flex items-center gap-1.5 min-w-0">
                                <IconAnimateSpin class="w-3.5 h-3.5 animate-spin shrink-0" />
                                <span class="truncate">{{ progressLabel }}</span>
                            </span>
                            <span class="text-[10px] font-mono font-black text-gray-500 dark:text-gray-400 shrink-0">
                                {{ progressPercent }}%
                            </span>
                        </div>
                        <div class="w-full h-1.5 rounded-full bg-gray-200 dark:bg-gray-700 overflow-hidden">
                            <div
                                class="h-full rounded-full transition-all duration-200 ease-out"
                                :class="progress?.stage === 'error'
                                    ? 'bg-rose-500'
                                    : (progress?.stage === 'done' ? 'bg-emerald-500' : 'bg-blue-500')"
                                :style="{ width: progressPercent + '%' }"
                            ></div>
                        </div>
                    </div>

                    <div class="flex justify-end items-center gap-3">
                        <button @click="uiStore.closeModal('artefactImportWizard')" class="btn btn-secondary px-6" :disabled="isProcessing">Cancel</button>
                        <button @click="handleImport" :disabled="!hasContent || isProcessing" class="btn btn-primary px-10 relative shadow-lg shadow-blue-500/20 font-black uppercase text-xs tracking-widest">
                            <IconAnimateSpin v-if="isProcessing" class="w-4 h-4 mr-2 animate-spin" />
                            {{ isProcessing ? 'Ingesting…' : 'Start Ingestion' }}
                        </button>
                    </div>
                </div>
            </div>
        </template>
    </GenericModal>
</template>

<style scoped>
@reference "tailwindcss";

.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }

/* Toggle Checkbox Styling */
.toggle-checkbox:checked {
  right: 0;
  border-color: #2563EB;
}
.toggle-checkbox:checked + .toggle-label {
  background-color: #2563EB;
}
</style>

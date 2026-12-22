
<!-- frontend/webui/src/views/HelpView.vue -->
<!--
  Documentation portal. A search-first landing page, a grouped sidebar, an
  article view with an "on this page" outline, and anchored search results.

  Deep links: /help?topic=<slug>&section=<anchor>. The panel opens as a drawer
  below the md breakpoint; a "/" shortcut focuses the search input anywhere.
-->
<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '../stores/auth';
import PageViewLayout from '../components/layout/PageViewLayout.vue';
import HelpSidebar from '../components/help/HelpSidebar.vue';
import HelpLanding from '../components/help/HelpLanding.vue';
import HelpArticle from '../components/help/HelpArticle.vue';
import HelpSearchResults from '../components/help/HelpSearchResults.vue';
import IconBookOpen from '../assets/icons/IconBookOpen.vue';
import IconMagnifyingGlass from '../assets/icons/IconMagnifyingGlass.vue';
import IconXMark from '../assets/icons/IconXMark.vue';
import IconAnimateSpin from '../assets/icons/IconAnimateSpin.vue';
import apiClient from '../services/api';

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

// --- State --------------------------------------------------------------
const groups = ref([]);
const isLoadingCatalog = ref(true);
const catalogError = ref('');

const document = ref(null);
const isLoadingDocument = ref(false);
const documentError = ref('');
const pendingAnchor = ref('');

const searchQuery = ref('');
const searchResults = ref(null);
const isSearching = ref(false);
const searchError = ref('');

const sidebarFilter = ref('');
const collapsedGroups = ref({});
const mobileNavOpen = ref(false);
const viewMode = ref('home'); // 'home' | 'article' | 'search'

const activeSlug = computed(() => document.value?.slug || '');
const isAdmin = computed(() => Boolean(authStore.isAdmin));

// --- Catalog ------------------------------------------------------------

async function loadCatalog() {
    isLoadingCatalog.value = true;
    catalogError.value = '';
    try {
        const response = await apiClient.get('/api/help/catalog');
        groups.value = response.data?.groups || [];
    } catch (error) {
        console.error('[Help] catalog load failed:', error);
        catalogError.value = error.response?.data?.detail || 'The documentation catalog could not be loaded.';
    } finally {
        isLoadingCatalog.value = false;
    }
}

// --- Documents ----------------------------------------------------------

async function loadDocument(slug, anchor = '') {
    if (!slug) return;
    isLoadingDocument.value = true;
    documentError.value = '';
    try {
        const response = await apiClient.get(`/api/help/doc/${encodeURIComponent(slug)}`);
        document.value = response.data;
        pendingAnchor.value = anchor;
        viewMode.value = 'article';
        searchResults.value = null;
    } catch (error) {
        console.error('[Help] document load failed:', error);
        documentError.value = error.response?.data?.detail || 'This documentation topic could not be loaded.';
        document.value = null;
    } finally {
        isLoadingDocument.value = false;
    }
}

function goHome() {
    document.value = null;
    searchResults.value = null;
    viewMode.value = 'home';
    router.push({ query: {} });
}

function selectTopic(topic, anchor = '') {
    mobileNavOpen.value = false;
    const slug = topic?.slug || topic;
    if (!slug) return;
    router.push({ query: anchor ? { topic: slug, section: anchor } : { topic: slug } });
}

function handleNavigate(payload) {
    if (!payload?.slug) {
        goHome();
        return;
    }
    selectTopic(payload.slug, payload.anchor || '');
}

// --- Search -------------------------------------------------------------

async function runSearch() {
    const query = searchQuery.value.trim();
    if (query.length < 2) {
        searchResults.value = null;
        viewMode.value = document.value ? 'article' : 'home';
        return;
    }
    isSearching.value = true;
    searchError.value = '';
    viewMode.value = 'search';
    try {
        const response = await apiClient.get('/api/help/search', { params: { q: query } });
        searchResults.value = response.data || { hits: [], total: 0, query };
    } catch (error) {
        console.error('[Help] search failed:', error);
        searchError.value = error.response?.data?.detail || 'Search is unavailable right now.';
        searchResults.value = { hits: [], total: 0, query };
    } finally {
        isSearching.value = false;
    }
}

function selectSearchHit(hit) {
    searchQuery.value = '';
    selectTopic(hit.slug, hit.anchor && hit.anchor !== 'top' ? hit.anchor : '');
}

function clearSearch() {
    searchQuery.value = '';
    searchResults.value = null;
    viewMode.value = document.value ? 'article' : 'home';
    if (route.query.topic) {
        router.push({ query: { topic: route.query.topic } });
    } else {
        router.push({ query: {} });
    }
}

let searchTimer = null;
watch(searchQuery, (value) => {
    const trimmed = value.trim();
    if (trimmed.length < 2) return;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { runSearch(); }, 350);
});

// --- Group collapse ----------------------------------------------------

function toggleGroup(groupId) {
    collapsedGroups.value = { ...collapsedGroups.value, [groupId]: !collapsedGroups.value[groupId] };
}

// --- Keyboard shortcut ("/" focuses search) -----------------------------

function isEditableTarget(target) {
    if (!target) return false;
    const tag = target.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || target.isContentEditable;
}

function handleGlobalKeydown(event) {
    if (event.key === '/' && !isEditableTarget(event.target)) {
        event.preventDefault();
        const input = window.document.getElementById('help-search-input');
        input?.focus();
    }
}

// --- Routing sync ------------------------------------------------------

function syncFromRoute() {
    const topic = route.query.topic;
    const section = route.query.section;
    if (topic) {
        const slug = Array.isArray(topic) ? topic[0] : String(topic);
        loadDocument(slug.replace(/\.md$/, ''), section ? String(section) : '');
    } else {
        document.value = null;
        viewMode.value = 'home';
    }
}

watch(() => [route.query.topic, route.query.section], () => {
    if (viewMode.value !== 'search') syncFromRoute();
});

onMounted(async () => {
    await loadCatalog();
    syncFromRoute();
    window.addEventListener('keydown', handleGlobalKeydown);
});

onBeforeUnmount(() => {
    window.removeEventListener('keydown', handleGlobalKeydown);
    clearTimeout(searchTimer);
});
</script>

<template>
  <PageViewLayout title="Help & Documentation" :title-icon="IconBookOpen" :show-sidebar="true">
    <template #sidebar>
        <!-- Search -->
        <div class="px-2 mb-4">
            <div class="relative group">
                <div class="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
                    <IconMagnifyingGlass class="h-4 w-4 text-gray-400 group-focus-within:text-blue-500 transition-colors" />
                </div>
                <input
                    id="help-search-input"
                    v-model="searchQuery"
                    @keyup.enter="runSearch"
                    type="search"
                    placeholder="Search documentation…"
                    aria-label="Search documentation"
                    class="w-full rounded-xl border border-border-main bg-bg-card py-2 pl-9 pr-9 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
                <button
                    v-if="searchQuery"
                    type="button"
                    @click="clearSearch"
                    class="absolute inset-y-0 right-0 pr-3 flex items-center"
                    title="Clear search"
                >
                    <IconXMark class="h-4 w-4 text-gray-400 hover:text-red-500 transition-colors" />
                </button>
            </div>
        </div>

        <!-- Filter -->
        <div v-if="!isLoadingCatalog && groups.length" class="px-2 mb-3">
            <input
                v-model="sidebarFilter"
                type="text"
                placeholder="Filter topics…"
                aria-label="Filter topics"
                class="w-full rounded-xl border border-border-main bg-bg-card px-3 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
        </div>

        <!-- Catalog -->
        <div class="grow overflow-y-auto custom-scrollbar px-1 pb-10">
            <div v-if="isLoadingCatalog" class="space-y-3 p-3 animate-pulse">
                <div class="h-8 bg-gray-200 dark:bg-gray-700 rounded-lg w-1/2"></div>
                <div class="h-10 bg-gray-100 dark:bg-gray-800 rounded-xl"></div>
                <div class="h-10 bg-gray-100 dark:bg-gray-800 rounded-xl"></div>
                <div class="h-10 bg-gray-100 dark:bg-gray-800 rounded-xl"></div>
            </div>

            <div v-else-if="catalogError" class="mx-2 p-3 rounded-xl bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-xs text-red-700 dark:text-red-300">
                {{ catalogError }}
                <button type="button" @click="loadCatalog" class="mt-2 block font-bold underline">Retry</button>
            </div>

            <HelpSidebar
                v-else
                :groups="groups"
                :active-slug="activeSlug"
                :filter="sidebarFilter"
                :collapsed-groups="collapsedGroups"
                @select="selectTopic"
                @home="goHome"
                @toggle-group="toggleGroup"
            />
        </div>
    </template>

    <template #main>
        <div class="h-full flex flex-col min-h-0 bg-bg-app">
            <!-- Mobile toolbar -->
            <div class="md:hidden shrink-0 flex items-center gap-2 px-3 py-2 border-b border-border-main bg-bg-card">
                <button
                    type="button"
                    @click="mobileNavOpen = true"
                    class="btn btn-secondary btn-xs h-8 text-[11px] font-bold"
                >☰ Topics</button>
                <div class="relative grow">
                    <input
                        v-model="searchQuery"
                        @keyup.enter="runSearch"
                        type="search"
                        placeholder="Search documentation…"
                        aria-label="Search documentation"
                        class="w-full rounded-lg border border-border-main bg-bg-card py-1.5 pl-3 pr-3 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                </div>
            </div>

            <!-- Mobile navigation drawer -->
            <div v-if="mobileNavOpen" class="md:hidden fixed inset-0 z-40 flex">
                <div class="absolute inset-0 bg-black/40" @click="mobileNavOpen = false"></div>
                <nav class="relative w-72 max-w-[85vw] h-full bg-bg-card border-r border-border-main overflow-y-auto custom-scrollbar p-3">
                    <div class="flex items-center justify-between mb-3">
                        <span class="text-xs font-black uppercase tracking-widest text-gray-500">Documentation</span>
                        <button type="button" @click="mobileNavOpen = false" class="btn btn-secondary btn-xs h-7">
                            <IconXMark class="w-3.5 h-3.5" />
                        </button>
                    </div>
                    <HelpSidebar
                        :groups="groups"
                        :active-slug="activeSlug"
                        :filter="sidebarFilter"
                        :collapsed-groups="collapsedGroups"
                        @select="selectTopic"
                        @home="goHome"
                        @toggle-group="toggleGroup"
                    />
                </nav>
            </div>

            <!-- Content -->
            <div class="grow min-h-0 flex">
                <!-- Document loading -->
                <div v-if="isLoadingDocument" class="grow flex flex-col items-center justify-center py-24">
                    <IconAnimateSpin class="w-10 h-10 text-blue-500 animate-spin mb-3" />
                    <p class="text-xs font-black uppercase tracking-widest text-gray-400">Loading documentation…</p>
                </div>

                <!-- Search results -->
                <div v-else-if="viewMode === 'search'" class="grow overflow-y-auto custom-scrollbar">
                    <HelpSearchResults
                        :query="searchQuery"
                        :hits="searchResults?.hits || []"
                        :total="searchResults?.total || 0"
                        :loading="isSearching"
                        :error="searchError"
                        @select="selectSearchHit"
                        @back="clearSearch"
                    />
                </div>

                <!-- Document error -->
                <div v-else-if="documentError" class="grow flex items-center justify-center p-6">
                    <div class="max-w-md w-full p-6 rounded-2xl border border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-900/20 text-center">
                        <h2 class="text-lg font-black text-red-700 dark:text-red-300">Could not load this topic</h2>
                        <p class="mt-1 text-sm text-red-600 dark:text-red-300">{{ documentError }}</p>
                        <button type="button" @click="goHome" class="btn btn-primary btn-xs mt-4 h-8 text-[11px] font-bold">
                            Back to documentation
                        </button>
                    </div>
                </div>

                <!-- Article -->
                <HelpArticle
                    v-else-if="document && viewMode === 'article'"
                    :document="document"
                    :initial-anchor="pendingAnchor"
                    :key="`${document.slug}-${pendingAnchor}`"
                    class="grow"
                    @navigate="handleNavigate"
                    @back="goHome"
                />

                <!-- Landing -->
                <div v-else class="grow overflow-y-auto custom-scrollbar">
                    <HelpLanding
                        :groups="groups"
                        v-model:query="searchQuery"
                        :is-admin="isAdmin"
                        @select="selectTopic"
                        @submit-search="runSearch"
                    />
                </div>
            </div>
        </div>
    </template>
  </PageViewLayout>
</template>

<style scoped>
@reference "tailwindcss";

.custom-scrollbar::-webkit-scrollbar { width: 5px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-600 rounded-full; }
</style>

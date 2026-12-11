
<!-- frontend/webui/src/components/studio/AppsWorkspace.vue -->
<template>
    <div class="h-full flex flex-col min-h-0 overflow-hidden bg-bg-app">
        <!-- No app selected -->
        <div v-if="!activeAppId" class="h-full w-full flex flex-col items-center justify-center text-gray-400 space-y-3 px-6">
            <span class="text-6xl opacity-20">🧩</span>
            <p class="text-sm font-black uppercase tracking-widest text-gray-500">No app selected</p>
            <p class="text-xs max-w-md text-center">
                Pick an app from the list on the left, or create a new one with the <strong>+</strong> button.
                Each app is a folder that keeps its own HTML/CSS/JS files and a companion chat about its code.
            </p>
        </div>

        <div v-else-if="isLoadingApp" class="h-full w-full flex items-center justify-center text-blue-500 gap-2">
            <IconAnimateSpin class="w-6 h-6 animate-spin" />
            <span class="text-xs font-bold uppercase tracking-wider">Loading app…</span>
        </div>

        <div v-else class="h-full flex flex-col min-h-0 overflow-hidden">
            <!-- ── TOP BAR ── -->
            <div class="shrink-0 px-4 py-2.5 border-b border-border-main bg-bg-card/70 backdrop-blur-md flex items-center justify-between gap-3 flex-wrap">
                <div class="flex items-center gap-2.5 min-w-0">
                    <div class="w-8 h-8 rounded-xl bg-blue-50 dark:bg-blue-900/30 text-blue-600 flex items-center justify-center shrink-0 border border-blue-200 dark:border-blue-800">
                        <IconCode class="w-4 h-4" />
                    </div>
                    <div class="min-w-0">
                        <h2 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200 truncate">
                            {{ activeApp?.title || 'Untitled App' }}
                        </h2>
                        <p class="text-[10px] text-gray-500 dark:text-gray-400 truncate font-mono">
                            {{ serveUrl(activeApp) }}
                        </p>
                    </div>
                    <span
                        v-if="isZooApp"
                        class="text-[9px] font-black uppercase tracking-widest px-1.5 py-0.5 rounded bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400 shrink-0"
                        title="Installed from the Apps Zoo"
                    >Zoo</span>
                    <span
                        v-if="!canEdit"
                        class="text-[9px] font-black uppercase tracking-widest px-1.5 py-0.5 rounded bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-400 shrink-0"
                        title="Read-only: only an administrator can modify a zoo app"
                    >Read-only</span>
                </div>

                <div class="flex items-center gap-1.5 shrink-0">
                    <button
                        @click="companionOpen = true"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        title="Open the project companion: chat about the code and browse file versions"
                    >
                        <IconChatBubbleLeftRight class="w-3 h-3" />
                        <span class="hidden md:inline text-[10px] font-bold">Companion</span>
                    </button>
                    <button
                        @click="openAppInNewTab"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        title="Open the running app in a new browser tab"
                    >
                        <IconLink class="w-3 h-3" />
                        <span class="hidden md:inline text-[10px] font-bold">Open App</span>
                    </button>
                    <button
                        v-if="canEdit && !isZooApp"
                        @click="openShareDialog"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        title="Share this app with friends (read-only access)"
                    >
                        <IconUserGroup class="w-3 h-3" />
                        <span class="hidden md:inline text-[10px] font-bold">Share</span>
                    </button>
                    <button
                        @click="downloadExport"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        :disabled="isExporting"
                        title="Download a self-contained FastAPI project"
                    >
                        <IconArrowDownTray class="w-3 h-3" :class="{ 'animate-pulse': isExporting }" />
                        <span class="hidden md:inline text-[10px] font-bold">Export</span>
                    </button>
                    <button
                        @click="refreshPreview"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        title="Reload the preview"
                    >
                        <IconArrowPath class="w-3 h-3" />
                    </button>
                    <button
                        v-if="canEdit && isZooApp"
                        @click="syncFromZoo"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        title="Re-import this app's files from the Apps Zoo source"
                    >
                        <IconArrowDownTray class="w-3 h-3" />
                        <span class="hidden md:inline text-[10px] font-bold">Sync</span>
                    </button>
                    <button
                        v-if="canEdit"
                        @click="openSettings"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        title="App settings"
                    >
                        <IconAdjustmentsHorizontal class="w-3 h-3" />
                    </button>
                    <button
                        v-if="canEdit && dirtyPaths.size"
                        @click="saveAll"
                        class="btn btn-primary btn-xs h-7 flex items-center gap-1"
                        :disabled="isSaving"
                    >
                        <IconAnimateSpin v-if="isSaving" class="w-3 h-3 animate-spin" />
                        <IconCheckCircle v-else class="w-3 h-3" />
                        <span class="text-[10px] font-bold">Save {{ dirtyPaths.size }}</span>
                    </button>
                </div>
            </div>

            <!-- ── MAIN: FILES | EDITOR | PREVIEW ── -->
            <div class="grow flex min-h-0 overflow-hidden">
                <!-- FILE TREE -->
                <aside class="w-56 shrink-0 border-r border-border-main bg-white dark:bg-gray-900 flex flex-col overflow-hidden">
                    <div class="px-2.5 py-2 border-b border-border-main flex items-center justify-between shrink-0">
                        <span class="text-[10px] font-black uppercase tracking-widest text-gray-400">
                            Files ({{ fileList.length }})
                        </span>
                        <button
                            v-if="canEdit"
                            @click="promptNewFile"
                            class="p-1 text-blue-500 hover:bg-blue-50 dark:hover:bg-blue-900/30 rounded"
                            title="New file"
                        >
                            <IconPlus class="w-3.5 h-3.5" />
                        </button>
                    </div>
                    <div class="grow overflow-y-auto custom-scrollbar p-1.5 space-y-0.5">
                        <div
                            v-for="entry in fileList"
                            :key="entry.path"
                            @click="selectFile(entry.path)"
                            class="group flex items-center justify-between gap-1 px-2 py-1.5 rounded-lg cursor-pointer transition-colors"
                            :class="selectedPath === entry.path
                                ? 'bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300'
                                : 'hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-700 dark:text-gray-300'"
                        >
                            <div class="flex items-center gap-1.5 min-w-0">
                                <IconFileText class="w-3.5 h-3.5 shrink-0 opacity-60" />
                                <span class="truncate text-[11px] font-medium">{{ entry.path }}</span>
                                <span
                                    v-if="isDirty(entry.path)"
                                    class="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0"
                                    title="Unsaved changes"
                                ></span>
                            </div>
                            <button
                                v-if="canEdit"
                                @click.stop="removeFile(entry.path)"
                                class="p-0.5 text-gray-400 hover:text-red-500 opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
                                title="Delete file"
                            >
                                <IconTrash class="w-3 h-3" />
                            </button>
                        </div>
                        <div v-if="fileList.length === 0" class="p-3 text-center text-[10px] text-gray-400 italic">
                            No files yet.
                        </div>
                    </div>
                    <div v-if="canEdit" class="p-1.5 border-t border-border-main shrink-0">
                        <input ref="assetInput" type="file" class="hidden" @change="onAssetSelected" />
                        <button
                            @click="assetInput?.click()"
                            class="w-full py-1.5 rounded-lg border border-dashed border-gray-300 dark:border-gray-700 text-[10px] font-bold text-gray-500 hover:border-blue-400 hover:text-blue-500 transition-colors flex items-center justify-center gap-1"
                        >
                            <IconArrowUpTray class="w-3 h-3" />
                            Upload asset
                        </button>
                    </div>
                </aside>

                <!-- EDITOR + PREVIEW -->
                <section class="grow flex flex-col min-w-0 min-h-0 overflow-hidden">
                    <div class="shrink-0 flex items-center justify-between gap-2 px-2 py-1.5 border-b border-border-main bg-bg-card/50">
                        <span class="text-[10px] font-mono font-bold text-gray-500 truncate">
                            {{ selectedPath || 'No file selected' }}
                        </span>
                        <div class="flex items-center gap-1 shrink-0">
                            <button
                                v-if="selectedPath"
                                @click="openCompanionVersions(selectedPath)"
                                class="px-2 py-1 rounded bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 text-[10px] font-bold uppercase tracking-wider flex items-center gap-1"
                                title="See this file's version history"
                            >
                                <IconClock class="w-3 h-3" />
                                History
                            </button>
                            <button
                                @click="showPreview = !showPreview"
                                class="px-2 py-1 rounded text-[10px] font-bold uppercase tracking-wider transition-colors"
                                :class="showPreview
                                    ? 'bg-blue-500 text-white'
                                    : 'bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300'"
                                :title="showPreview ? 'Hide the live preview' : 'Show the live preview'"
                            >
                                {{ showPreview ? 'Split' : 'Editor' }}
                            </button>
                            <button
                                v-if="canEdit && selectedPath && !isBinarySelected"
                                @click="saveCurrent"
                                class="px-2 py-1 rounded bg-blue-600 text-white text-[10px] font-bold uppercase tracking-wider disabled:opacity-40"
                                :disabled="isSaving || !isDirty(selectedPath)"
                            >Save</button>
                        </div>
                    </div>

                    <div class="grow flex min-h-0 overflow-hidden">
                        <!-- Code editor -->
                        <div
                            class="flex flex-col min-h-0 overflow-hidden"
                            :class="showPreview ? 'w-1/2 border-r border-border-main' : 'w-full'"
                        >
                            <div v-if="isBinarySelected" class="h-full flex flex-col items-center justify-center text-gray-400 gap-2 p-6 text-center">
                                <IconPhoto class="w-10 h-10 opacity-30" />
                                <p class="text-xs font-bold">Binary asset</p>
                                <p class="text-[10px] max-w-xs">
                                    This file is served as-is. It cannot be edited as text — delete and
                                    re-upload it to replace it.
                                </p>
                                <img v-if="isImageSelected" :src="assetUrl(selectedPath)" class="max-w-xs max-h-56 rounded-lg border border-border-main mt-2" />
                            </div>
                            <CodeMirrorComponent
                                v-else-if="selectedPath"
                                :key="selectedPath"
                                :model-value="files[selectedPath] ?? ''"
                                :language="editorLanguage"
                                :read-only="!canEdit"
                                class="h-full w-full"
                                @update:model-value="onEditorInput"
                            />
                            <div v-else class="h-full flex items-center justify-center text-[11px] text-gray-400 italic">
                                Select a file to start editing.
                            </div>
                        </div>

                        <!-- Live preview -->
                        <div v-if="showPreview" class="w-1/2 flex flex-col min-h-0 overflow-hidden bg-white dark:bg-gray-950">
                            <div class="shrink-0 px-2 py-1 border-b border-border-main bg-gray-50 dark:bg-gray-900 text-[9px] font-mono text-gray-500 truncate">
                                {{ previewUrl }}
                            </div>
                            <iframe
                                :key="previewKey"
                                :src="previewUrl"
                                class="grow w-full border-0 bg-white"
                                sandbox="allow-scripts allow-same-origin allow-forms allow-modals allow-popups"
                                title="App preview"
                            ></iframe>
                        </div>
                    </div>
                </section>
            </div>

            <!-- ── BOTTOM: CONTRACT & BACKEND ── -->
            <div class="shrink-0 border-t border-border-main bg-bg-card/60">
                <button
                    @click="backendOpen = !backendOpen"
                    class="w-full px-3 py-1.5 flex items-center justify-between text-[10px] font-black uppercase tracking-widest text-gray-500 hover:text-gray-700 dark:hover:text-gray-300"
                >
                    <span class="flex items-center gap-1.5">
                        <IconCog class="w-3.5 h-3.5" />
                        App contract &amp; backend
                        <span
                            v-if="backendSchema.declared"
                            class="px-1.5 py-0.5 rounded bg-emerald-100 dark:bg-emerald-900/30 text-emerald-700 dark:text-emerald-400 font-bold normal-case tracking-normal"
                        >{{ backendSchema.tables.length }} table{{ backendSchema.tables.length === 1 ? '' : 's' }}</span>
                    </span>
                    <IconChevronDown class="w-3.5 h-3.5 transition-transform" :class="backendOpen ? '' : '-rotate-90'" />
                </button>

                <div v-if="backendOpen" class="border-t border-border-main px-3 py-2 space-y-2">
                    <div
                        v-for="warning in layoutWarnings"
                        :key="warning"
                        class="text-[10px] leading-snug px-2 py-1.5 rounded-lg bg-amber-50 dark:bg-amber-900/20 text-amber-700 dark:text-amber-400 border border-amber-200 dark:border-amber-900/40"
                    >{{ warning }}</div>

                    <div class="text-[10px] text-gray-500 dark:text-gray-400 leading-relaxed">
                        One <code class="font-mono">index.html</code> (+ optional
                        <code class="font-mono">icon.png</code>,
                        <code class="font-mono">README.md</code>,
                        <code class="font-mono">LICENSE.md</code>). Styles and script must be inlined.
                    </div>

                    <div v-if="backendSchema.error" class="text-[10px] px-2 py-1.5 rounded-lg bg-red-50 dark:bg-red-900/20 text-red-700 dark:text-red-400 border border-red-200 dark:border-red-900/40">
                        {{ backendSchema.error }}
                    </div>

                    <div v-else-if="backendSchema.declared" class="space-y-1">
                        <div class="text-[9px] font-black uppercase tracking-widest text-gray-400">
                            Database — {{ backendSchema.scope }} scope
                        </div>
                        <div
                            v-for="table in backendSchema.tables"
                            :key="table.name"
                            class="flex items-start gap-1.5 text-[10px] font-mono text-gray-600 dark:text-gray-300"
                        >
                            <span class="text-blue-500 shrink-0">{{ table.name }}</span>
                            <span class="text-gray-400 truncate">
                                {{ table.columns.map(c => c.name + ':' + c.type).join(', ') }}
                            </span>
                        </div>
                    </div>

                    <div v-else class="text-[10px] text-gray-400 italic">
                        No database declared. Add <code class="font-mono">app.backend.json</code>
                        (ask the assistant) to store data.
                    </div>

                    <div v-if="dataUrl" class="text-[9px] font-mono text-gray-400 truncate" :title="dataUrl">
                        {{ dataUrl }}
                    </div>
                </div>
            </div>
        </div>

        <!-- ── SETTINGS MODAL ── -->
        <div v-if="settingsOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4" @click.self="settingsOpen = false">
            <div class="bg-white dark:bg-gray-900 rounded-2xl shadow-2xl w-full max-w-md border border-gray-200 dark:border-gray-700 overflow-hidden">
                <div class="px-4 py-3 border-b border-gray-200 dark:border-gray-800 flex items-center justify-between">
                    <h3 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200">App Settings</h3>
                    <button @click="settingsOpen = false" class="text-gray-400 hover:text-gray-700 text-lg leading-none">×</button>
                </div>
                <div class="p-4 space-y-3">
                    <div>
                        <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block mb-1">Title</label>
                        <input v-model="settingsForm.title" type="text" class="input-field !text-xs w-full" />
                    </div>
                    <div>
                        <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block mb-1">URL slug</label>
                        <input v-model="settingsForm.slug" type="text" class="input-field !text-xs w-full font-mono" />
                        <p class="text-[9px] text-gray-400 mt-1">Served at <code>/api/apps-studio/serve/{{ activeApp?.owner }}/&lt;slug&gt;/</code></p>
                    </div>
                    <div>
                        <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block mb-1">Entry document</label>
                        <input v-model="settingsForm.entry" type="text" class="input-field !text-xs w-full font-mono" placeholder="index.html" />
                    </div>
                    <div>
                        <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block mb-1">Description</label>
                        <textarea v-model="settingsForm.description" rows="3" class="input-field !text-xs w-full resize-none"></textarea>
                    </div>
                </div>
                <div class="px-4 py-3 border-t border-gray-200 dark:border-gray-800 flex justify-end gap-2">
                    <button @click="settingsOpen = false" class="btn btn-secondary btn-sm text-[11px] font-bold">Cancel</button>
                    <button @click="saveSettings" class="btn btn-primary btn-sm text-[11px] font-bold">Save</button>
                </div>
            </div>
        </div>

        <!-- Share with friends -->
        <div
            v-if="shareOpen"
            class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
            @click.self="shareOpen = false"
        >
            <div class="w-full max-w-md bg-bg-card rounded-2xl border border-border-main shadow-xl overflow-hidden">
                <div class="flex items-center justify-between px-4 py-3 border-b border-border-main">
                    <h3 class="text-sm font-bold flex items-center gap-2">
                        <IconUserGroup class="w-4 h-4" />
                        Share "{{ activeApp?.title }}"
                    </h3>
                    <button class="p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-800" @click="shareOpen = false">
                        <IconXMark class="w-4 h-4" />
                    </button>
                </div>

                <div class="p-4 space-y-3 max-h-[60vh] overflow-y-auto custom-scrollbar">
                    <p class="text-[11px] text-gray-500 dark:text-gray-400 leading-relaxed">
                        Friends you pick can open and use this app — they can never edit it.
                        Each friend gets their own private copy of its data.
                    </p>

                    <div v-if="isLoadingShares" class="text-[11px] text-gray-400 py-4 text-center">
                        Loading friends…
                    </div>

                    <div v-else-if="shareFriends.length === 0" class="text-[11px] text-gray-400 italic py-4 text-center">
                        You have no friends to share with yet. Add friends from the Friends page.
                    </div>

                    <label
                        v-for="name in shareFriends"
                        :key="name"
                        class="flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 cursor-pointer"
                    >
                        <span class="text-xs font-medium truncate">{{ name }}</span>
                        <input
                            type="checkbox"
                            class="rounded"
                            :value="name"
                            :checked="pendingShares.includes(name)"
                            @change="togglePendingShare(name)"
                        />
                    </label>

                    <div v-if="staleShares.length" class="pt-2 border-t border-border-main">
                        <div class="text-[9px] font-black uppercase tracking-widest text-gray-400 mb-1">
                            No longer a friend (still has access)
                        </div>
                        <div
                            v-for="name in staleShares"
                            :key="name"
                            class="flex items-center justify-between gap-2 text-[11px] text-amber-600 dark:text-amber-400"
                        >
                            <span class="truncate">{{ name }}</span>
                            <button class="text-[10px] underline" @click="revokeFriendShare(name)">Revoke</button>
                        </div>
                    </div>

                    <input
                        v-if="shareUrl"
                        :value="shareUrl"
                        readonly
                        class="w-full text-[10px] font-mono px-2 py-1.5 rounded-lg bg-gray-50 dark:bg-gray-800 border border-border-main text-gray-500"
                        @focus="$event.target.select()"
                    />
                </div>

                <div class="flex items-center justify-end gap-2 px-4 py-3 border-t border-border-main bg-bg-card/60">
                    <button class="btn btn-secondary btn-sm" @click="shareOpen = false">Close</button>
                    <button class="btn btn-primary btn-sm" :disabled="isSavingShares" @click="applyShares">
                        {{ isSavingShares ? 'Saving…' : 'Save access' }}
                    </button>
                </div>
            </div>
        </div>

        <!-- ── COMPANION OVERLAY (chat + file versions) ── -->
        <AppsCompanionOverlay
            v-model:open="companionOpen"
            :initial-file="companionFile"
            :initial-tab="companionTab"
            @refresh="refreshPreview"
        />
    </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useAppsStore } from '../../stores/apps';
import { useUiStore } from '../../stores/ui';
import CodeMirrorComponent from '../ui/CodeMirrorComponent/index.vue';
import AppsCompanionOverlay from './AppsCompanionOverlay.vue';

import IconPlus from '../../assets/icons/IconPlus.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconFileText from '../../assets/icons/IconFileText.vue';
import IconCode from '../../assets/icons/IconCode.vue';
import IconPhoto from '../../assets/icons/IconPhoto.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';
import IconArrowDownTray from '../../assets/icons/IconArrowDownTray.vue';
import IconArrowUpTray from '../../assets/icons/IconArrowUpTray.vue';
import IconLink from '../../assets/icons/IconLink.vue';
import IconAdjustmentsHorizontal from '../../assets/icons/IconAdjustmentsHorizontal.vue';
import IconChevronDown from '../../assets/icons/IconChevronDown.vue';
import IconChatBubbleLeftRight from '../../assets/icons/IconChatBubbleLeftRight.vue';
import IconCog from '../../assets/icons/IconCog.vue';
import IconUserGroup from '../../assets/icons/IconUserGroup.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconClock from '../../assets/icons/IconClock.vue';

const appsStore = useAppsStore();
const uiStore = useUiStore();

const {
    activeAppId, activeApp, files, fileList, canEdit, isLoadingApp, dirtyPaths, isSaving,
} = storeToRefs(appsStore);

const appStore = appsStore;

const selectedPath = ref('');
const showPreview = ref(true);
const previewKey = ref(0);
const assetInput = ref(null);
const settingsOpen = ref(false);
const companionOpen = ref(false);
const companionFile = ref('');
const companionTab = ref('chat');
const backendOpen = ref(false);

// The app contract is one `index.html` (plus optional icon/README/LICENSE and an
// `app.backend.json` declaration). Warnings and the schema come from the server
// so the author sees exactly the rules the platform enforces.
const layoutWarnings = computed(() => activeApp.value?.layout_warnings || []);
const backendSchema = computed(
    () => activeApp.value?.backend || { declared: false, tables: [], error: null }
);
const dataUrl = computed(() => activeApp.value?.data_url || '');

// ── Sharing ─────────────────────────────────────────────────────────────────
const shareOpen = ref(false);
const isLoadingShares = ref(false);
const isSavingShares = ref(false);
const shareFriends = ref([]);
const staleShares = ref([]);
const pendingShares = ref([]);
const shareUrl = ref('');
const isExporting = ref(false);

async function openShareDialog() {
    if (!activeAppId.value) return;
    shareOpen.value = true;
    isLoadingShares.value = true;
    try {
        const data = await appStore.fetchShares(activeAppId.value);
        shareFriends.value = data.friends || [];
        pendingShares.value = [...(data.shared_with || [])].filter(
            (name) => (data.friends || []).includes(name)
        );
        staleShares.value = data.non_friends || [];
        shareUrl.value = data.share_url || '';
    } catch (e) {
        uiStore.addNotification('Could not load the sharing settings.', 'error');
        shareOpen.value = false;
    } finally {
        isLoadingShares.value = false;
    }
}

function togglePendingShare(name) {
    const index = pendingShares.value.indexOf(name);
    if (index > -1) pendingShares.value.splice(index, 1);
    else pendingShares.value.push(name);
}

async function applyShares() {
    if (!activeAppId.value) return;
    isSavingShares.value = true;
    try {
        const data = await appStore.saveShares(activeAppId.value, pendingShares.value);
        pendingShares.value = [...(data.shared_with || [])];
        shareOpen.value = false;
    } finally {
        isSavingShares.value = false;
    }
}

async function revokeFriendShare(name) {
    if (!activeAppId.value) return;
    await appStore.revokeShare(activeAppId.value, name);
    staleShares.value = staleShares.value.filter((entry) => entry !== name);
    pendingShares.value = pendingShares.value.filter((entry) => entry !== name);
}

async function downloadExport() {
    if (!activeAppId.value || isExporting.value) return;
    isExporting.value = true;
    try {
        await appStore.exportApp(activeAppId.value);
    } finally {
        isExporting.value = false;
    }
}

const settingsForm = ref({ title: '', slug: '', entry: '', description: '' });

const isZooApp = computed(() => activeApp.value?.source === 'zoo');

function serveUrl(app, path = '') {
    return appStore.serveUrl(app, path);
}

/**
 * Attach the session token to a served-app URL.
 *
 * An `<iframe>`/`<img>` cannot send an `Authorization` header, so the very first
 * document request carries `?token=`; the serve endpoint validates it and mints
 * the path-scoped `access_token` cookie that authenticates every sub-resource
 * (css/js/icons) the document then loads.
 */
function authenticatedUrl(url) {
    if (!url) return url;
    const token = localStorage.getItem('lollms-token');
    if (!token) return url;
    const separator = url.includes('?') ? '&' : '?';
    return `${url}${separator}token=${encodeURIComponent(token)}`;
}

const previewUrl = computed(() => {
    if (!activeApp.value) return 'about:blank';
    // Cache-bust on every explicit refresh so an edited file is re-fetched.
    const base = appStore.serveUrl(activeApp.value, activeApp.value.entry || 'index.html');
    return authenticatedUrl(`${base}${base.includes('?') ? '&' : '?'}v=${previewKey.value}`);
});

const isBinarySelected = computed(() => {
    if (!selectedPath.value) return false;
    const entry = fileList.value.find(f => f.path === selectedPath.value);
    return !!entry?.binary;
});

const isImageSelected = computed(() => {
    const ext = (selectedPath.value || '').split('.').pop()?.toLowerCase();
    return ['png', 'jpg', 'jpeg', 'gif', 'webp', 'avif', 'svg', 'bmp'].includes(ext);
});

function assetUrl(path) {
    if (!activeApp.value || !path) return '';
    return authenticatedUrl(appStore.serveUrl(activeApp.value, path));
}

const editorLanguage = computed(() => {
    const ext = (selectedPath.value || '').split('.').pop()?.toLowerCase();
    const map = {
        html: 'html', htm: 'html', svg: 'xml', xml: 'xml',
        css: 'css', js: 'javascript', mjs: 'javascript', jsx: 'javascript',
        ts: 'typescript', tsx: 'typescript', json: 'json',
        md: 'markdown', py: 'python', sh: 'bash', sql: 'sql',
        yml: 'yaml', yaml: 'yaml', vue: 'html',
    };
    return map[ext] || 'markdown';
});

function isDirty(path) {
    return dirtyPaths.value.has(path);
}

function selectFile(path) {
    selectedPath.value = path;
}

function onEditorInput(value) {
    if (!selectedPath.value || !canEdit.value) return;
    appsStore.updateFileContent(selectedPath.value, value);
}

async function saveCurrent() {
    if (!selectedPath.value) return;
    await appsStore.saveFile(selectedPath.value);
    previewKey.value += 1;
}

async function saveAll() {
    await appsStore.saveAllDirty();
    previewKey.value += 1;
}

function refreshPreview() {
    previewKey.value += 1;
}

/** Open the companion straight on one file's version history. */
function openCompanionVersions(path) {
    companionFile.value = path;
    companionTab.value = 'versions';
    companionOpen.value = true;
}

function openAppInNewTab() {
    if (!activeApp.value) return;
    const base = appStore.serveUrl(activeApp.value, activeApp.value.entry || 'index.html');
    window.open(authenticatedUrl(base), '_blank');
}

async function promptNewFile() {
    const { confirmed, value } = await uiStore.showConfirmation({
        title: 'New File',
        message: 'Relative path (e.g. "js/app.js"):',
        confirmText: 'Create',
        inputType: 'text',
        inputPlaceholder: 'app.js',
    });
    if (!confirmed) return;
    const path = (value || '').trim();
    if (!path) return;
    try {
        await appsStore.createFile(path, '');
        selectFile(path);
    } catch (e) {
        // Notification already surfaced by the store.
    }
}

async function removeFile(path) {
    const confirmed = await uiStore.showConfirmation({
        title: `Delete "${path}"?`,
        message: 'The file is moved to the project trash and stops being served.',
        confirmText: 'Delete',
        danger: true,
    });
    if (!confirmed) return;
    try {
        await appsStore.deleteFile(path);
        if (selectedPath.value === path) selectedPath.value = fileList.value[0]?.path || '';
    } catch (e) {
        // Notification already surfaced by the store.
    }
}

async function onAssetSelected(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
        await appsStore.uploadAsset(file, file.name);
        refreshPreview();
    } catch (e) {
        // Notification already surfaced by the store.
    } finally {
        if (event.target) event.target.value = '';
    }
}

async function syncFromZoo() {
    try {
        await appsStore.syncFromZoo();
        previewKey.value += 1;
    } catch (e) {
        // Notification already surfaced by the store.
    }
}

function openSettings() {
    settingsForm.value = {
        title: activeApp.value?.title || '',
        slug: activeApp.value?.slug || '',
        entry: activeApp.value?.entry || 'index.html',
        description: activeApp.value?.description || '',
    };
    settingsOpen.value = true;
}

async function saveSettings() {
    try {
        await appsStore.updateSettings({ ...settingsForm.value });
        settingsOpen.value = false;
        previewKey.value += 1;
    } catch (e) {
        // Notification already surfaced by the store.
    }
}

// ── React to project selection ──
watch(activeAppId, async (id) => {
    selectedPath.value = '';
    if (!id) return;
    await appsStore.loadApp(id);
    if (!selectedPath.value) {
        const preferred = fileList.value.find(f => f.path === (activeApp.value?.entry || 'index.html'));
        selectedPath.value = preferred?.path || fileList.value[0]?.path || '';
    }
    previewKey.value += 1;
});

async function onCreateAppEvent() {
    const { confirmed, value } = await uiStore.showConfirmation({
        title: 'New App',
        message: 'Name your app:',
        confirmText: 'Create',
        inputType: 'text',
        inputPlaceholder: 'My App',
    });
    if (!confirmed) return;
    try {
        const created = await appsStore.createApp((value || '').trim() || 'My App');
        if (created?.id) appsStore.activeAppId = created.id;
    } catch (e) {
        // Notification already surfaced by the store.
    }
}

onMounted(async () => {
    window.addEventListener('lollms:new-app', onCreateAppEvent);
    if (!appsStore.apps.length) await appsStore.fetchApps();
    if (activeAppId.value) {
        await appsStore.loadApp(activeAppId.value);
        if (!selectedPath.value) {
            const preferred = fileList.value.find(f => f.path === (activeApp.value?.entry || 'index.html'));
            selectedPath.value = preferred?.path || fileList.value[0]?.path || '';
        }
    }
});

onUnmounted(() => {
    window.removeEventListener('lollms:new-app', onCreateAppEvent);
});
</script>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>

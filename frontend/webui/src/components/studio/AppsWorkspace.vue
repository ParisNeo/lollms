
<!-- frontend/webui/src/components/studio/AppsWorkspace.vue -->
<template>
    <div class="relative h-full flex flex-col min-h-0 overflow-hidden bg-bg-app">
        <!-- No app selected -->
        <div v-if="!activeAppId" class="h-full w-full flex flex-col items-center justify-center text-gray-400 space-y-3 px-6">
            <span class="text-6xl opacity-20"></span>
            <p class="text-sm font-black uppercase tracking-widest text-gray-500">No app selected</p>
            <p class="text-xs max-w-md text-center">
                Pick an app from the list on the left, or create a new one with the <strong>+</strong> button.
                Each app is a folder that keeps its own HTML/CSS/JS files and a companion chat about its code.
            </p>
            <div v-if="!appsStore.apps.length" class="flex items-center gap-2 pt-1">
                <button @click="isNewAppWizardOpen = true" class="btn btn-primary btn-xs h-8 flex items-center gap-1 text-[11px] font-bold">
                    <IconPlus class="w-3.5 h-3.5" />
                    Create your first app
                </button>
                <button @click="openHelp()" class="btn btn-secondary btn-xs h-8 flex items-center gap-1 text-[11px] font-bold">
                    <IconBookOpen class="w-3.5 h-3.5" />
                    Read the guide
                </button>
                <button @click="openOnboarding" class="btn btn-secondary btn-xs h-8 flex items-center gap-1 text-[11px] font-bold">
                    <IconSparkles class="w-3.5 h-3.5" />
                    Tour
                </button>
            </div>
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
                        @click="openCompanion"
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
                    <div class="relative">
                        <button
                            @click.stop="toggleExportMenu"
                            class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                            :disabled="isExporting"
                            title="Download a self-contained project (pick a server stack)"
                        >
                            <IconArrowDownTray class="w-3 h-3" :class="{ 'animate-pulse': isExporting }" />
                            <span class="hidden md:inline text-[10px] font-bold">Export</span>
                            <IconChevronDown class="w-2.5 h-2.5 opacity-70" />
                        </button>
                        <div
                            v-if="exportMenuOpen"
                            class="absolute right-0 mt-1 z-50 w-56 rounded-xl border border-border-main bg-bg-card shadow-xl p-1"
                        >
                            <button
                                v-for="target in exportTargets"
                                :key="target.id"
                                @click="downloadExport(target.id)"
                                class="w-full text-left px-2 py-1.5 rounded-lg text-[11px] hover:bg-gray-100 dark:hover:bg-gray-800 flex flex-col"
                            >
                                <span class="font-bold text-gray-700 dark:text-gray-200">{{ target.label }}</span>
                                <span class="text-[9.5px] text-gray-500">
                                    {{ target.default ? 'FastAPI + SQLite (default)' : `Standalone ${target.id} project` }}
                                </span>
                            </button>
                            <div v-if="!exportTargets.length" class="px-2 py-1.5 text-[10px] text-gray-400 italic">
                                No targets available.
                            </div>
                        </div>
                    </div>
                    <button
                        @click="refreshAll"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        :disabled="isRefreshing"
                        title="Re-read the file list from the server and reload the preview"
                    >
                        <IconArrowPath class="w-3 h-3" :class="{ 'animate-spin': isRefreshing }" />
                        <span class="hidden md:inline text-[10px] font-bold">Refresh</span>
                    </button>
                    <button
                        @click="runChecks"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        :disabled="isTesting"
                        title="Statically validate the app before publishing"
                    >
                        <IconAnimateSpin v-if="isTesting" class="w-3 h-3 animate-spin" />
                        <IconCheckCircle v-else class="w-3 h-3" />
                        <span class="hidden md:inline text-[10px] font-bold">Test</span>
                    </button>
                    <button
                        @click="openHelp()"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        title="Open the Apps Studio guide: templates, backend, AI powers, vision, multiplayer, export"
                    >
                        <IconBookOpen class="w-3 h-3" />
                        <span class="hidden md:inline text-[10px] font-bold">Guide</span>
                    </button>
                    <button
                        @click="runAssetAudit"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        :disabled="isAuditingAssets"
                        title="Check that every CSS, JS, image, audio and font file loads when the app is opened full-page"
                    >
                        <IconAnimateSpin v-if="isAuditingAssets" class="w-3 h-3 animate-spin" />
                        <IconLink v-else class="w-3 h-3" />
                        <span class="hidden md:inline text-[10px] font-bold">Full Page</span>
                    </button>
                    <button
                        v-if="canEdit || publishState.is_admin"
                        @click="openPublishDialog"
                        class="btn btn-xs h-7 flex items-center gap-1"
                        :class="publishState.published ? 'btn-secondary' : 'btn-primary'"
                        :disabled="isPublishing"
                        :title="publishState.published
                            ? 'App is published — manage visibility'
                            : 'Publish this app into your app menu'"
                    >
                        <IconAnimateSpin v-if="isPublishing" class="w-3 h-3 animate-spin" />
                        <IconShare v-else class="w-3 h-3" />
                        <span class="hidden md:inline text-[10px] font-bold">
                            {{ publishState.published ? 'Published' : 'Publish' }}
                        </span>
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
                        v-if="githubStatus.can_submit || githubStatus.has_github_source"
                        @click="openGithubDialog"
                        class="btn btn-secondary btn-xs h-7 flex items-center gap-1"
                        title="Fork this app to your GitHub and submit changes back to the zoo"
                    >
                        <IconGitBranch class="w-3 h-3" />
                        <span class="hidden md:inline text-[10px] font-bold">Contribute</span>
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
                        <template v-for="row in fileRows" :key="row.type === 'folder' ? `dir:${row.dir}` : row.entry.path">
                        <div
                            v-if="row.type === 'folder'"
                            @click="toggleFolder(row.dir)"
                            class="flex items-center gap-1.5 px-2 py-1.5 rounded-lg cursor-pointer select-none text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800"
                        >
                            <svg
                                viewBox="0 0 24 24" width="11" height="11" fill="currentColor" aria-hidden="true"
                                class="shrink-0 transition-transform"
                                :class="row.collapsed ? '' : 'rotate-90'"
                            >
                                <path d="M8 5l8 7-8 7z" />
                            </svg>
                            <IconFolder class="w-3.5 h-3.5 shrink-0 opacity-70 text-amber-500" />
                            <span class="truncate text-[11px] font-semibold">{{ row.name }}</span>
                        </div>
                        <div
                            v-else
                            @click="selectFile(row.entry.path)"
                            class="group relative flex items-center justify-between gap-1 py-1.5 pr-2 rounded-lg cursor-pointer transition-colors"
                            :class="[
                                row.entry.path.includes('/') ? 'pl-6' : 'pl-2',
                                selectedPath === row.entry.path
                                    ? 'bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300'
                                    : 'hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-700 dark:text-gray-300',
                            ]"
                        >
                            <div class="flex items-center gap-1.5 min-w-0">
                                <IconFileText class="w-3.5 h-3.5 shrink-0 opacity-60" />
                                <span class="truncate text-[11px] font-medium">{{ row.name }}</span>
                                <span
                                    v-if="row.entry.visibility && row.entry.visibility !== 'FULL'"
                                    class="text-[8px] font-black uppercase tracking-wider px-1 rounded shrink-0"
                                    :class="visibilityBadgeClass(row.entry.visibility)"
                                    :title="`Context visibility: ${visibilityLabel(row.entry.visibility)}`"
                                >{{ visibilityShort(row.entry.visibility) }}</span>
                                <span
                                    v-if="row.entry.binary && row.entry.available === false"
                                    class="text-[8px] font-black uppercase tracking-wider px-1 rounded shrink-0 bg-red-100 text-red-600 dark:bg-red-900/40 dark:text-red-300"
                                    title="This asset is registered but its file is missing on disk — regenerate or re-upload it."
                                >MISSING</span>
                                <span
                                    v-if="isDirty(row.entry.path)"
                                    class="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0"
                                    title="Unsaved changes"
                                ></span>
                            </div>
                            <button
                                v-if="canEdit"
                                @click.stop="toggleFileMenu(row.entry.path, $event)"
                                class="p-0.5 text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 transition-opacity shrink-0"
                                :class="fileMenuPath === row.entry.path ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'"
                                title="File actions"
                                aria-label="File actions"
                            >
                                <svg viewBox="0 0 24 24" width="13" height="13" fill="currentColor" aria-hidden="true">
                                    <circle cx="5" cy="12" r="1.7" />
                                    <circle cx="12" cy="12" r="1.7" />
                                    <circle cx="19" cy="12" r="1.7" />
                                </svg>
                            </button>
                            <div
                                v-if="canEdit && fileMenuPath === row.entry.path"
                                class="file-menu absolute right-1 top-full mt-1 z-40 w-44 rounded-xl border border-border-main bg-bg-card shadow-xl p-1 text-left"
                                @click.stop
                            >
                                <button
                                    class="w-full text-left px-2 py-1.5 rounded-lg text-[11px] hover:bg-gray-100 dark:hover:bg-gray-800"
                                    @click="promptRenameFile(row.entry)"
                                >Rename…</button>
                                <div class="px-2 pt-1.5 pb-1 text-[8px] font-black uppercase tracking-widest text-gray-400">
                                    Context visibility
                                </div>
                                <button
                                    v-for="level in VISIBILITY_LEVELS"
                                    :key="level.id"
                                    class="w-full text-left px-2 py-1.5 rounded-lg text-[11px] hover:bg-gray-100 dark:hover:bg-gray-800 flex items-center justify-between gap-2"
                                    :class="(row.entry.visibility || 'FULL') === level.id ? 'font-bold text-blue-600 dark:text-blue-400' : ''"
                                    :title="level.hint"
                                    @click="setFileVisibility(row.entry.path, level.id)"
                                >
                                    <span>{{ level.label }}</span>
                                    <span v-if="(row.entry.visibility || 'FULL') === level.id" aria-hidden="true">✓</span>
                                </button>
                                <div class="my-1 border-t border-border-main"></div>
                                <button
                                    class="w-full text-left px-2 py-1.5 rounded-lg text-[11px] text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-900/20"
                                    @click="removeFile(row.entry.path)"
                                >Delete</button>
                            </div>
                        </div>
                        </template>
                        <div v-if="fileList.length === 0" class="p-3 text-center text-[10px] text-gray-400 italic">
                            No files yet.
                        </div>
                    </div>
                    <div v-if="canEdit" class="relative p-1.5 border-t border-border-main shrink-0">
                        <input
                            ref="assetInput"
                            type="file"
                            class="hidden"
                            multiple
                            @change="handleUploadedFiles"
                        />
                        <button
                            @click.stop="addMenuOpen = !addMenuOpen"
                            class="w-full py-1.5 rounded-lg border border-dashed text-[10px] font-bold transition-colors flex items-center justify-center gap-1"
                            :class="addMenuOpen
                                ? 'border-blue-400 text-blue-500'
                                : 'border-gray-300 dark:border-gray-700 text-gray-500 hover:border-blue-400 hover:text-blue-500'"
                            title="Add a file or artefact from any source"
                        >
                            <IconPlus class="w-3 h-3" />
                            Add file / artefact
                        </button>
                        <div
                            v-if="addMenuOpen"
                            class="add-menu absolute left-1.5 right-1.5 bottom-full mb-1 z-50 rounded-xl border border-border-main bg-bg-card shadow-xl p-1 space-y-0.5"
                            @click.stop
                        >
                            <button
                                @click="promptNewFileFromMenu"
                                class="add-menu-item"
                            >
                                <IconPlus class="w-3.5 h-3.5 text-blue-500 shrink-0" />
                                <span class="min-w-0">
                                    <span class="block text-[11px] font-bold">New file</span>
                                    <span class="block text-[9px] text-gray-400 leading-tight">Blank text file at a chosen path</span>
                                </span>
                            </button>
                            <button
                                @click="openCreateDocumentModal"
                                class="add-menu-item"
                            >
                                <IconFileText class="w-3.5 h-3.5 text-indigo-500 shrink-0" />
                                <span class="min-w-0">
                                    <span class="block text-[11px] font-bold">Create document</span>
                                    <span class="block text-[9px] text-gray-400 leading-tight">Write a file with the code editor</span>
                                </span>
                            </button>
                            <button
                                @click="openImportFromInternetModal"
                                class="add-menu-item"
                            >
                                <IconLink class="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                                <span class="min-w-0">
                                    <span class="block text-[11px] font-bold">Import from the Internet</span>
                                    <span class="block text-[9px] text-gray-400 leading-tight">URL, Wikipedia, GitHub, arXiv…</span>
                                </span>
                            </button>
                            <button
                                @click="triggerAssetUpload"
                                class="add-menu-item"
                            >
                                <IconArrowUpTray class="w-3.5 h-3.5 text-amber-500 shrink-0" />
                                <span class="min-w-0">
                                    <span class="block text-[11px] font-bold">Upload file(s)</span>
                                    <span class="block text-[9px] text-gray-400 leading-tight">Text files become app files, media become assets</span>
                                </span>
                            </button>
                        </div>
                    </div>
                </aside>

                <!-- EDITOR + PREVIEW -->
                <section class="grow flex flex-col min-w-0 min-h-0 overflow-hidden">
                    <div class="shrink-0 flex items-center justify-between gap-2 px-2 py-1.5 border-b border-border-main bg-bg-card/50">
                        <span class="text-[10px] font-mono font-bold text-gray-500 truncate">
                            {{ selectedPath || 'No file selected' }}
                        </span>
                        <div class="flex items-center gap-1 shrink-0">
                            <!-- Pane tabs: one full-width pane at a time (Editor /
                                 Preview / Companion) so the common case does not
                                 squeeze three columns into one row. -->
                            <div class="flex items-center gap-0.5 p-0.5 rounded-lg bg-gray-100 dark:bg-gray-800">
                                <button
                                    v-for="tab in paneTabs"
                                    :key="tab.id"
                                    @click="selectPaneTab(tab.id)"
                                    class="px-2 py-1 rounded-md text-[10px] font-bold uppercase tracking-wider transition-colors flex items-center gap-1"
                                    :class="paneTab === tab.id
                                        ? 'bg-blue-500 text-white shadow-sm'
                                        : 'text-gray-600 dark:text-gray-300 hover:text-gray-800 dark:hover:text-gray-100'"
                                    :title="tab.title"
                                >
                                    <component :is="tab.icon" class="w-3 h-3" />
                                    <span>{{ tab.label }}</span>
                                </button>
                            </div>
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
                                v-if="canEdit && selectedPath && !isBinarySelected"
                                @click="saveCurrent"
                                class="px-2 py-1 rounded bg-blue-600 text-white text-[10px] font-bold uppercase tracking-wider disabled:opacity-40"
                                :disabled="isSaving || !isDirty(selectedPath)"
                            >Save</button>
                        </div>
                    </div>

                    <div class="grow flex min-h-0 overflow-hidden">
                        <!-- Code editor (kept mounted so tab switches are instant) -->
                        <div
                            v-show="paneTab === 'editor'"
                            class="flex-1 min-w-0 flex flex-col min-h-0 overflow-hidden"
                        >
                            <div v-if="isBinarySelected" class="h-full flex flex-col items-center justify-center text-gray-400 gap-2 p-6 text-center">
                                <template v-if="isImageSelected">
                                    <img
                                        v-if="!assetPreviewError"
                                        :src="assetPreviewUrl"
                                        @error="assetPreviewError = true"
                                        @load="onAssetPreviewLoad"
                                        :alt="selectedPath"
                                        class="max-w-full max-h-[70%] rounded-lg border border-border-main object-contain shadow-sm"
                                        style="image-rendering: auto;"
                                    />
                                    <div v-else class="flex flex-col items-center gap-1.5 text-red-500 dark:text-red-400">
                                        <IconPhoto class="w-10 h-10 opacity-40" />
                                        <p class="text-xs font-bold">Image not available</p>
                                        <p class="text-[10px] max-w-xs text-gray-500">
                                            {{ selectedEntryMissing
                                                ? 'This asset is registered but its file is missing on disk.'
                                                : 'The file is listed but the server returned no image bytes.' }}
                                            Ask the companion to regenerate it, or upload it again.
                                        </p>
                                    </div>
                                    <p v-if="!assetPreviewError" class="text-[10px] font-mono text-gray-500 mt-1">
                                        {{ selectedPath }}<span v-if="assetPreviewMeta"> · {{ assetPreviewMeta }}</span>
                                    </p>
                                </template>
                                <template v-else>
                                    <IconPhoto class="w-10 h-10 opacity-30" />
                                    <p class="text-xs font-bold">Binary asset</p>
                                    <p class="text-[10px] max-w-xs">
                                        This file is served as-is. It cannot be edited as text — delete and
                                        re-upload it to replace it.
                                    </p>
                                </template>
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

                        <!-- Live preview (v-show keeps the iframe alive across tabs).
                             Also visible in the Companion + UI ("build") mode,
                             where it shares the row with the companion pane. -->
                        <div
                            v-show="paneTab === 'preview' || paneTab === 'build'"
                            class="min-w-0 flex flex-col min-h-0 overflow-hidden bg-white dark:bg-gray-950"
                            :class="paneTab === 'build' ? 'w-1/2 border-r border-border-main' : 'flex-1'"
                        >
                            <div class="shrink-0 px-2 py-1 border-b border-border-main bg-gray-50 dark:bg-gray-900 text-[9px] font-mono text-gray-500 truncate">
                                {{ previewUrl }}
                            </div>
                            <iframe
                                ref="previewFrame"
                                :key="previewKey"
                                :src="previewUrl"
                                class="grow w-full border-0 bg-white"
                                sandbox="allow-scripts allow-same-origin allow-forms allow-modals allow-popups"
                                allow="camera; microphone"
                                title="App preview"
                            ></iframe>
                        </div>

                        <!-- Companion pane: a full-width tab, or half the row in
                             Companion + UI mode. Undocking still moves it to the
                             root floating mount. -->
                        <div
                            v-if="paneTab === 'companion' || (paneTab === 'build' && companionDocked)"
                            class="min-w-0 min-h-0 flex flex-col overflow-hidden"
                            :class="paneTab === 'build' ? 'w-1/2' : 'flex-1'"
                        >
                            <AppsCompanionOverlay
                                v-model:open="companionOpen"
                                v-model:docked="companionDocked"
                                :initial-file="companionFile"
                                :initial-tab="companionTab"
                                @refresh="refreshPreview({ refetch: false })"
                            />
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

        <!-- ── PRE-FLIGHT CHECK REPORT ── -->
        <div
            v-if="checksOpen"
            class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
            @click.self="checksOpen = false"
        >
            <div class="w-full max-w-lg bg-bg-card rounded-2xl border border-border-main shadow-xl overflow-hidden">
                <div class="flex items-center justify-between px-4 py-3 border-b border-border-main">
                    <h3 class="text-sm font-bold flex items-center gap-2">
                        <IconCheckCircle class="w-4 h-4" />
                        Pre-flight checks
                    </h3>
                    <button class="p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-800" @click="checksOpen = false">
                        <IconXMark class="w-4 h-4" />
                    </button>
                </div>

                <div class="p-4 space-y-2 max-h-[60vh] overflow-y-auto custom-scrollbar">
                    <div v-if="isTesting" class="flex items-center justify-center gap-2 py-6 text-xs text-gray-400">
                        <IconAnimateSpin class="w-4 h-4 animate-spin" />
                        Running static checks…
                    </div>

                    <template v-else-if="testReport">
                        <div class="flex items-center gap-2 pb-2 mb-1 border-b border-border-main">
                            <span
                                class="px-2 py-0.5 rounded text-[9px] font-black uppercase tracking-widest"
                                :class="testReport.ok
                                    ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300'
                                    : 'bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300'"
                            >{{ testReport.ok ? 'Ready to publish' : 'Blocking issues' }}</span>
                            <span class="text-[10px] text-gray-400 font-mono">
                                {{ testReport.file_count }} file(s) · entry {{ testReport.entry }}
                            </span>
                        </div>

                        <div
                            v-for="check in testReport.checks"
                            :key="check.id"
                            class="flex items-start gap-2 px-2 py-1.5 rounded-lg border"
                            :class="check.status === 'fail'
                                ? 'bg-red-50 dark:bg-red-950/30 border-red-200 dark:border-red-900/50'
                                : (check.status === 'warn'
                                    ? 'bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-900/50'
                                    : 'bg-emerald-50/60 dark:bg-emerald-950/20 border-emerald-200/70 dark:border-emerald-900/40')"
                        >
                            <span class="text-xs shrink-0 mt-px">
                                {{ check.status === 'fail' ? '✕' : (check.status === 'warn' ? '!' : '✓') }}
                            </span>
                            <div class="min-w-0">
                                <p class="text-[11px] font-bold text-gray-700 dark:text-gray-200">{{ check.label }}</p>
                                <p class="text-[10px] text-gray-500 dark:text-gray-400 break-words">{{ check.detail }}</p>
                            </div>
                        </div>
                    </template>

                    <p v-else class="text-[11px] text-gray-400 italic text-center py-4">
                        No report yet — run the checks.
                    </p>
                </div>

                <div class="flex items-center justify-between gap-2 px-4 py-3 border-t border-border-main bg-bg-card/60">
                    <button class="btn btn-secondary btn-sm" :disabled="isTesting" @click="runChecks">
                        Re-run
                    </button>
                    <div class="flex items-center gap-2">
                        <button class="btn btn-secondary btn-sm" @click="checksOpen = false">Close</button>
                        <button
                            v-if="canEdit || publishState.is_admin"
                            class="btn btn-primary btn-sm"
                            @click="openPublishFromChecks"
                        >
                            Publish…
                        </button>
                    </div>
                </div>
            </div>
        </div>

        <!-- ── FULL-PAGE ASSET AUDIT ── -->
        <div
            v-if="assetsOpen"
            class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
            @click.self="assetsOpen = false"
        >
            <div class="w-full max-w-2xl bg-bg-card rounded-2xl border border-border-main shadow-xl overflow-hidden flex flex-col max-h-[85vh]">
                <div class="flex items-center justify-between px-4 py-3 border-b border-border-main shrink-0">
                    <h3 class="text-sm font-bold flex items-center gap-2">
                        <IconLink class="w-4 h-4" />
                        Full-page asset check
                    </h3>
                    <button class="p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-800" @click="assetsOpen = false">
                        <IconXMark class="w-4 h-4" />
                    </button>
                </div>

                <div class="p-4 space-y-2 overflow-y-auto custom-scrollbar grow">
                    <div v-if="isAuditingAssets" class="flex items-center justify-center gap-2 py-8 text-xs text-gray-400">
                        <IconAnimateSpin class="w-4 h-4 animate-spin" />
                        Walking the bundle and every stylesheet…
                    </div>

                    <template v-else-if="assetReport">
                        <!-- Verdict -->
                        <div
                            class="flex items-start gap-2 px-3 py-2 rounded-lg border"
                            :class="assetReport.ok
                                ? 'bg-emerald-50 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-900/50'
                                : 'bg-red-50 dark:bg-red-950/30 border-red-200 dark:border-red-900/50'"
                        >
                            <span class="text-xs shrink-0 mt-0.5">{{ assetReport.ok ? '✓' : '✕' }}</span>
                            <div class="min-w-0">
                                <p class="text-[11px] font-bold text-gray-700 dark:text-gray-200">
                                    {{ assetReport.ok ? 'Safe to open full-page' : 'Would break full-page' }}
                                </p>
                                <p class="text-[10px] text-gray-500 dark:text-gray-400 break-words">
                                    {{ assetReport.summary }}
                                </p>
                            </div>
                        </div>

                        <!-- Counts -->
                        <div class="grid grid-cols-4 gap-1.5">
                            <div class="px-2 py-1.5 rounded-lg bg-gray-50 dark:bg-gray-800/60 border border-border-main text-center">
                                <div class="text-[13px] font-black text-gray-700 dark:text-gray-200">{{ assetReport.counts.total }}</div>
                                <div class="text-[8px] font-bold uppercase tracking-wider text-gray-400">Audited</div>
                            </div>
                            <div class="px-2 py-1.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200/70 dark:border-emerald-900/40 text-center">
                                <div class="text-[13px] font-black text-emerald-700 dark:text-emerald-300">{{ assetReport.counts.ok }}</div>
                                <div class="text-[8px] font-bold uppercase tracking-wider text-emerald-600 dark:text-emerald-400">OK</div>
                            </div>
                            <div
                                class="px-2 py-1.5 rounded-lg border text-center"
                                :class="assetReport.counts.missing
                                    ? 'bg-red-50 dark:bg-red-950/30 border-red-200 dark:border-red-900/50'
                                    : 'bg-gray-50 dark:bg-gray-800/60 border-border-main'"
                            >
                                <div class="text-[13px] font-black" :class="assetReport.counts.missing ? 'text-red-600 dark:text-red-400' : 'text-gray-400'">{{ assetReport.counts.missing }}</div>
                                <div class="text-[8px] font-bold uppercase tracking-wider text-gray-400">Missing</div>
                            </div>
                            <div
                                class="px-2 py-1.5 rounded-lg border text-center"
                                :class="assetReport.counts.wrong_type
                                    ? 'bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-900/50'
                                    : 'bg-gray-50 dark:bg-gray-800/60 border-border-main'"
                            >
                                <div class="text-[13px] font-black" :class="assetReport.counts.wrong_type ? 'text-amber-600 dark:text-amber-400' : 'text-gray-400'">{{ assetReport.counts.wrong_type }}</div>
                                <div class="text-[8px] font-bold uppercase tracking-wider text-gray-400">Bad type</div>
                            </div>
                        </div>

                        <!-- Per-family breakdown -->
                        <div v-if="assetKindRows.length" class="flex flex-wrap items-center gap-1 pt-1">
                            <span class="text-[8px] font-black uppercase tracking-widest text-gray-400">Contains</span>
                            <span
                                v-for="row in assetKindRows"
                                :key="row.kind"
                                class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-[9px] font-bold text-gray-600 dark:text-gray-300"
                            >{{ row.kind }} {{ row.count }}</span>
                        </div>

                        <!-- Problems first, then everything else -->
                        <div v-if="assetReport.assets.length" class="space-y-1 pt-1">
                            <div class="text-[8px] font-black uppercase tracking-widest text-gray-400">
                                Assertions
                            </div>
                            <div
                                v-for="asset in sortedAssets"
                                :key="asset.path + '@' + asset.declared_in"
                                class="flex items-start gap-2 px-2 py-1.5 rounded-lg border"
                                :class="asset.status === 'missing'
                                    ? 'bg-red-50 dark:bg-red-950/30 border-red-200 dark:border-red-900/50'
                                    : (asset.status === 'wrong_type'
                                        ? 'bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-900/50'
                                        : 'bg-gray-50/60 dark:bg-gray-800/40 border-border-main')"
                            >
                                <span class="text-[10px] shrink-0 mt-0.5 w-3 text-center">
                                    {{ asset.status === 'missing' ? '✕' : (asset.status === 'wrong_type' ? '!' : '✓') }}
                                </span>
                                <div class="min-w-0 grow">
                                    <div class="flex items-center gap-1.5 flex-wrap">
                                        <span class="text-[10px] font-mono font-bold text-gray-700 dark:text-gray-200 break-all">{{ asset.path }}</span>
                                        <span class="text-[8px] font-black uppercase tracking-wider px-1 rounded bg-gray-200 dark:bg-gray-700 text-gray-500 dark:text-gray-300">{{ asset.kind }}</span>
                                    </div>
                                    <p class="text-[9px] text-gray-500 dark:text-gray-400 break-words">
                                        <span v-if="asset.detail">{{ asset.detail }}</span>
                                        <span v-else>
                                            {{ asset.content_type }}<template v-if="asset.size"> · {{ formatBytes(asset.size) }}</template>
                                        </span>
                                    </p>
                                    <p class="text-[8px] text-gray-400 font-mono truncate">
                                        declared in {{ asset.declared_in }}
                                    </p>
                                </div>
                            </div>
                        </div>

                        <p v-else class="text-[11px] text-gray-400 italic text-center py-4">
                            This app references no assets at all.
                        </p>
                    </template>

                    <p v-else class="text-[11px] text-gray-400 italic text-center py-4">
                        No audit yet — run the check.
                    </p>
                </div>

                <div class="flex items-center justify-between gap-2 px-4 py-3 border-t border-border-main bg-bg-card/60 shrink-0">
                    <button class="btn btn-secondary btn-sm" :disabled="isAuditingAssets" @click="runAssetAudit">
                        Re-run
                    </button>
                    <div class="flex items-center gap-2">
                        <button class="btn btn-secondary btn-sm" @click="assetsOpen = false">Close</button>
                        <button class="btn btn-primary btn-sm flex items-center gap-1" @click="openFullPageVerified">
                            <IconLink class="w-3 h-3" />
                            Open full page
                        </button>
                    </div>
                </div>
            </div>
        </div>

        <!-- ── PUBLISH ── -->
        <div
            v-if="publishOpen"
            class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
            @click.self="publishOpen = false"
        >
            <div class="w-full max-w-md bg-bg-card rounded-2xl border border-border-main shadow-xl overflow-hidden">
                <div class="flex items-center justify-between px-4 py-3 border-b border-border-main">
                    <h3 class="text-sm font-bold flex items-center gap-2">
                        <IconShare class="w-4 h-4" />
                        Publish "{{ activeApp?.title }}"
                    </h3>
                    <button class="p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-800" @click="publishOpen = false">
                        <IconXMark class="w-4 h-4" />
                    </button>
                </div>

                <div class="p-4 space-y-3">
                    <p class="text-[11px] text-gray-500 dark:text-gray-400 leading-relaxed">
                        Publishing adds this app to an app menu. It keeps running from its own
                        project path, so later edits are live immediately — no copy is made.
                    </p>

                    <div
                        v-if="checkFailures"
                        class="text-[10px] leading-snug px-2 py-1.5 rounded-lg bg-red-50 dark:bg-red-950/30 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-900/50"
                    >
                        {{ checkFailures }} blocking issue(s) from the last check run. You can still
                        publish, but the app may not work.
                    </div>

                    <label class="flex items-start gap-2 p-2 rounded-lg border border-border-main cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-800/60">
                        <input v-model="publishPublic" type="checkbox" class="mt-0.5 rounded" />
                        <span class="min-w-0">
                            <span class="text-[11px] font-bold block">Publish for every user</span>
                            <span class="text-[10px] text-gray-400 block leading-snug">
                                <template v-if="publishState.is_admin">
                                    Makes this app appear in every user's app menu.
                                </template>
                                <template v-else>
                                    Only an administrator can publish an app for every user.
                                </template>
                            </span>
                        </span>
                    </label>

                    <p class="text-[10px] text-gray-400 leading-snug">
                        <template v-if="publishPublic">
                            Visibility: <strong>everyone</strong> on this instance.
                        </template>
                        <template v-else>
                            Visibility: <strong>your account only</strong> — reachable from your
                            user menu under "Running Apps".
                        </template>
                    </p>
                </div>

                <div class="flex items-center justify-between gap-2 px-4 py-3 border-t border-border-main bg-bg-card/60">
                    <button
                        v-if="publishState.published"
                        class="btn btn-secondary btn-sm text-red-600 dark:text-red-400"
                        :disabled="isPublishing"
                        @click="confirmUnpublish"
                    >Unpublish</button>
                    <span v-else></span>

                    <div class="flex items-center gap-2">
                        <button class="btn btn-secondary btn-sm" @click="publishOpen = false">Cancel</button>
                        <button class="btn btn-primary btn-sm" :disabled="isPublishing" @click="confirmPublish">
                            {{ isPublishing ? 'Publishing�?�' : (publishState.published ? 'Update' : 'Publish') }}
                        </button>
                    </div>
                </div>
            </div>
        </div>

        <!-- ── CONTRIBUTE TO ZOO (GitHub fork + PR / direct push) ── -->
        <div
            v-if="githubOpen"
            class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
            @click.self="githubOpen = false"
        >
            <div class="w-full max-w-md bg-bg-card rounded-2xl border border-border-main shadow-xl overflow-hidden">
                <div class="flex items-center justify-between px-4 py-3 border-b border-border-main">
                    <h3 class="text-sm font-bold flex items-center gap-2">
                        <IconGitBranch class="w-4 h-4" />
                        Contribute to the Apps Zoo
                    </h3>
                    <button class="p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-800" @click="githubOpen = false">
                        <IconXMark class="w-4 h-4" />
                    </button>
                </div>

                <div class="p-4 space-y-3">
                    <p class="text-[11px] text-gray-500 dark:text-gray-400 leading-relaxed">
                        Fork this zoo app into your own GitHub project to edit it freely, then send
                        your changes back to the official repository.
                    </p>

                    <div
                        v-if="githubStatus.upstream"
                        class="text-[10px] px-2 py-1.5 rounded-lg bg-gray-50 dark:bg-gray-800/60 border border-border-main font-mono"
                    >
                        {{ githubStatus.upstream.owner }}/{{ githubStatus.upstream.repo }}
                    </div>
                    <div v-else class="text-[10px] px-2 py-1.5 rounded-lg bg-amber-50 dark:bg-amber-950/30 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-900/50">
                        This app is not linked to a GitHub zoo repository, so changes cannot be submitted.
                    </div>

                    <div
                        v-if="githubStatus.fork && !githubStatus.fork.error"
                        class="text-[10px] px-2 py-1.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/30 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-900/50"
                    >
                        Fork: {{ githubStatus.fork.owner }}/{{ githubStatus.fork.repo }}
                    </div>

                    <div v-if="githubResult" class="text-[10px] px-2 py-1.5 rounded-lg bg-blue-50 dark:bg-blue-950/30 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-900/50 break-all">
                        <template v-if="githubResult.direct_push">
                            Pushed {{ githubResult.files }} file(s) directly to
                            <span class="font-mono">{{ githubResult.branch }}</span>.
                        </template>
                        <template v-else-if="githubResult.pull_request">
                            Pull request
                            <a :href="githubResult.pull_request.url" target="_blank" class="underline">
                                #{{ githubResult.pull_request.number }}
                            </a>
                            opened from <span class="font-mono">{{ githubResult.branch }}</span>.
                        </template>
                    </div>

                    <p v-if="!githubStatus.has_token" class="text-[10px] text-amber-600 dark:text-amber-400 leading-snug">
                        GITHUB_TOKEN is not configured on the server: local forks still work,
                        but pushing or opening a pull request requires it.
                    </p>
                    <p v-else-if="githubStatus.direct_push" class="text-[10px] text-emerald-600 dark:text-emerald-400 leading-snug">
                        You are the zoo owner: your changes are pushed straight to the repository.
                    </p>
                    <p v-else class="text-[10px] text-gray-500 dark:text-gray-400 leading-snug">
                        Your changes are pushed to your fork and a pull request is opened
                        against the official repository.
                    </p>
                </div>

                <div class="flex items-center justify-between gap-2 px-4 py-3 border-t border-border-main bg-bg-card/60">
                    <button
                        class="btn btn-secondary btn-sm flex items-center gap-1"
                        :disabled="isGithubBusy"
                        @click="forkCurrentApp"
                    >
                        <IconGitBranch class="w-3 h-3" />
                        Fork to my GitHub
                    </button>
                    <div class="flex items-center gap-2">
                        <button class="btn btn-secondary btn-sm" @click="githubOpen = false">Close</button>
                        <button
                            class="btn btn-primary btn-sm"
                            :disabled="isGithubBusy || !githubStatus.has_github_source || !githubStatus.has_token"
                            @click="submitCurrentChanges"
                        >
                            {{ isGithubBusy ? 'Working...' : (githubStatus.direct_push ? 'Push to zoo' : 'Open pull request') }}
                        </button>
                    </div>
                </div>
            </div>
        </div>

        <!-- Floating companion launcher: only while an app is open (store-bound discussion). -->
        <CompanionLauncher
            :visible="!!activeAppId && !companionOpen"
            label="Open app companion"
            glyph="🧩"
            accent="#6d5efc"
            @open="openCompanion"
        />

        <!-- Companion overlay in FLOATING mode only (docked mode renders inline
             beside the preview above so it never covers the running app). -->
        <AppsCompanionOverlay
            v-if="companionOpen && !companionDocked"
            v-model:open="companionOpen"
            v-model:docked="companionDocked"
            :initial-file="companionFile"
            :initial-tab="companionTab"
            @refresh="refreshPreview({ refetch: false })"
        />

        <!-- New-app wizard: the only place a template can be picked. -->
        <NewAppWizard
            :open="isNewAppWizardOpen"
            @close="isNewAppWizardOpen = false"
            @created="onAppCreated"
        />

        <!-- In-studio documentation drawer -->
        <AppsHelpDrawer
            :open="isHelpOpen"
            :anchor="helpAnchor"
            @close="isHelpOpen = false"
            @create-app="isNewAppWizardOpen = true; isHelpOpen = false"
        />

        <!-- First-run onboarding (shown once per browser) -->
        <AppsOnboarding
            :open="onboardingOpen"
            @close="closeOnboarding"
            @create-app="isNewAppWizardOpen = true"
            @open-guide="openHelp()"
        />
    </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue';
import { useRoute } from 'vue-router';
import { storeToRefs } from 'pinia';
import { useAppsStore } from '../../stores/apps';
import { useUiStore } from '../../stores/ui';
import { useDataStore } from '../../stores/data';
import CodeMirrorComponent from '../ui/CodeMirrorComponent/index.vue';
import AppsCompanionOverlay from './AppsCompanionOverlay.vue';
import CompanionLauncher from '../common/CompanionLauncher.vue';
import NewAppWizard from './NewAppWizard.vue';
import AppsHelpDrawer from './AppsHelpDrawer.vue';
import AppsOnboarding from './AppsOnboarding.vue';

import IconPlus from '../../assets/icons/IconPlus.vue';
import IconBookOpen from '../../assets/icons/IconBookOpen.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconFileText from '../../assets/icons/IconFileText.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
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
import IconShare from '../../assets/icons/IconShare.vue';
import IconGitBranch from '../../assets/icons/ui/IconGitBranch.vue';
import IconPlayCircle from '../../assets/icons/IconPlayCircle.vue';

const appsStore = useAppsStore();
const uiStore = useUiStore();
// Router access must be obtained in setup scope: `useRoute()` calls inject(),
// which is only legal while the component is being set up (not in onMounted).
const route = useRoute();
const dataStore = useDataStore();

const {
    activeAppId, activeApp, files, fileList, canEdit, isLoadingApp, dirtyPaths, isSaving,
    testReport, isTesting, publishState, isPublishing,
    assetReport, isAuditingAssets,
    githubStatus, isGithubBusy,
} = storeToRefs(appsStore);

const appStore = appsStore;

const selectedPath = ref('');
const previewKey = ref(0);
const previewFrame = ref(null);
const assetInput = ref(null);
const settingsOpen = ref(false);
/**
 * The companion opens by default in the side-by-side "Companion + UI" pane so
 * an app is always shown next to the chat that is building it.
 */
const companionOpen = ref(true);
/** Docked in the tab row by default; floating mode uses the root overlay mount. */
const companionDocked = ref(true);
/**
 * Active main pane. Defaults to the side-by-side `build` view (companion + live
 * app preview); the other tabs show a single full-width surface.
 */
const paneTab = ref('build');
/**
 * Set once the user picks a pane (or closes/undocks the companion). Cleared
 * app activation must not fight an explicit choice, so auto-defaulting only
 * happens while this is false.
 */
const paneTouched = ref(false);
const paneTabs = computed(() => {
    const tabs = [
        { id: 'editor', label: 'Editor', title: 'Edit the selected file', icon: IconFileText },
        { id: 'preview', label: 'Preview', title: 'Run the app live', icon: IconPlayCircle },
    ];
    if (activeAppId.value) {
        tabs.push({ id: 'companion', label: 'Companion', title: 'Chat with the app companion', icon: IconChatBubbleLeftRight });
        tabs.push({ id: 'build', label: 'Companion + UI', title: 'Chat with the companion beside the running app', icon: IconAdjustmentsHorizontal });
    }
    return tabs;
});

function selectPaneTab(id) {
    paneTouched.value = true;
    if (id === 'companion' || id === 'build') {
        companionDocked.value = true;
        companionOpen.value = true;
        paneTab.value = id;
        return;
    }
    paneTab.value = id;
}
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
// Apps route through the unified ShareDialog (shareUnified) like every other
// studio: friend search, live access list, per-recipient revoke. The app
// adapter in useResourceSharing.js drives appsStore.fetchShares/saveShares/
// revokeShare, so no local share modal is needed here.
const isExporting = ref(false);
/** Export target picker (FastAPI / Node.js / PHP / Desktop / WordPress plugin). */
const exportMenuOpen = ref(false);
const exportTargets = ref([]);

async function loadExportTargets() {
    if (exportTargets.value.length) return;
    try {
        exportTargets.value = await appStore.fetchExportTargets();
    } catch (e) {
        exportTargets.value = [];
    }
}

async function toggleExportMenu() {
    exportMenuOpen.value = !exportMenuOpen.value;
    if (exportMenuOpen.value) await loadExportTargets();
}

function clampExportMenu() {
    // Close the picker when the user clicks elsewhere.
    if (exportMenuOpen.value) exportMenuOpen.value = false;
}

function openShareDialog() {
    if (!activeAppId.value) return;
    uiStore.openModal('shareUnified', {
        type: 'app',
        id: activeAppId.value,
        name: activeApp.value?.title || 'App',
    });
}

async function downloadExport(target = 'fastapi') {
    exportMenuOpen.value = false;
    if (!activeAppId.value || isExporting.value) return;
    isExporting.value = true;
    try {
        await appStore.exportApp(activeAppId.value, target);
    } finally {
        isExporting.value = false;
    }
}

// ── Refresh (file list + preview) ───────────────────────────────────────────
const isRefreshing = ref(false);

/**
 * Re-read the project from the server, then reload the preview.
 *
 * The companion's assistant edits files through the artefact system, so the
 * store's snapshot goes stale after every generation; this is the manual
 * counterpart of the automatic refresh the overlay triggers on success.
 */
async function refreshAll() {
    if (!activeAppId.value || isRefreshing.value) return;
    isRefreshing.value = true;
    try {
        // Silent: the workspace stays mounted. Only the artefact list and the
        // open file's content are re-read; the preview iframe reloads below.
        await appStore.refreshFiles(activeAppId.value);
        ensureSelectedPathValid();
        previewKey.value += 1;
    } finally {
        isRefreshing.value = false;
    }
}

/**
 * Keep `selectedPath` pointing at a file that still exists.
 *
 * A background refresh (companion turn, external add, manual refresh) swaps
 * the file list in place, so a file the assistant renamed or removed would
 * leave the editor bound to a ghost path. Fall back to the entry document,
 * then to the first file.
 */
function ensureSelectedPathValid() {
    if (!selectedPath.value) return;
    if (fileList.value.some(f => f.path === selectedPath.value)) return;
    const entry = activeApp.value?.entry || 'index.html';
    const preferred = fileList.value.find(f => f.path === entry);
    selectedPath.value = preferred?.path || fileList.value[0]?.path || '';
}

watch(fileList, () => {
    ensureSelectedPathValid();
});

// ── Pre-flight checks ───────────────────────────────────────────────────────
const checksOpen = ref(false);

async function runChecks() {
    if (!activeAppId.value) return;
    checksOpen.value = true;
    try {
        await appStore.testApp(activeAppId.value);
    } catch (e) {
        // Notification already surfaced by the store.
    }
}

const checkFailures = computed(
    () => (testReport.value?.checks || []).filter(c => c.status === 'fail').length
);
const checkWarnings = computed(
    () => (testReport.value?.checks || []).filter(c => c.status === 'warn').length
);

// ── Full-page asset audit ───────────────────────────────────────────────────

const assetsOpen = ref(false);

/**
 * Verify the app can be opened full-page.
 *
 * The iframe preview hides a whole class of bugs: an asset referenced at the
 * wrong relative depth, a font declared inside a stylesheet, or a `.js` served
 * with a non-script content type. The server walks the entry document *and*
 * every stylesheet it reaches, then reports each asset's resolved path, family
 * and predicted content type.
 */
async function runAssetAudit() {
    if (!activeAppId.value) return;
    assetsOpen.value = true;
    try {
        await appStore.testAssets(activeAppId.value);
    } catch (e) {
        // Notification already surfaced by the store.
    }
}

/** Problems first, then healthy assets — the eye should land on the breakage. */
const sortedAssets = computed(() => {
    const items = assetReport.value?.assets || [];
    const rank = { missing: 0, wrong_type: 1, ok: 2 };
    return [...items].sort((a, b) => (rank[a.status] ?? 3) - (rank[b.status] ?? 3));
});

/** Per-family counts for the summary chips. */
const assetKindRows = computed(() => {
    const byKind = assetReport.value?.counts?.by_kind || {};
    return Object.keys(byKind)
        .map(kind => ({ kind, count: byKind[kind] }))
        .sort((a, b) => b.count - a.count);
});

function formatBytes(size) {
    const value = Number(size) || 0;
    if (value < 1024) return `${value} B`;
    if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} kB`;
    return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * Open the app full-page, refusing when the audit found problems.
 *
 * Opening a known-broken page just produces a blank screen; the report already
 * says why, so we keep the dialog open instead of sending the user into a
 * dead end.
 */
function openFullPageVerified() {
    if (assetReport.value && !assetReport.value.ok) {
        uiStore.addNotification(
            'Fix the reported assets first — the page would fail to load them.',
            'warning'
        );
        return;
    }
    assetsOpen.value = false;
    openAppInNewTab();
}

// ── Publishing ──────────────────────────────────────────────────────────────
const publishOpen = ref(false);
const publishPublic = ref(false);

async function openPublishDialog() {
    if (!activeAppId.value) return;
    publishPublic.value = !!publishState.value.public;
    publishOpen.value = true;
    await appStore.fetchPublishState(activeAppId.value);
    publishPublic.value = !!publishState.value.public;
}

/**
 * Publishing writes a registry row that the user menu reads from its own
 * cached list, so that list must be re-fetched for the app to appear (or
 * disappear) in "Running Apps" without a page reload.
 */
async function syncRunningApps() {
    try {
        await dataStore.fetchApps();
    } catch (e) {
        // The menu simply keeps its previous contents; not worth an alert.
    }
}

async function confirmPublish() {
    if (!activeAppId.value) return;
    try {
        await appStore.publishApp(activeAppId.value, { public: publishPublic.value });
        publishOpen.value = false;
        await syncRunningApps();
    } catch (e) {
        // Notification already surfaced by the store.
    }
}

async function confirmUnpublish() {
    if (!activeAppId.value) return;
    try {
        await appStore.unpublishApp(activeAppId.value);
        publishOpen.value = false;
        await syncRunningApps();
    } catch (e) {
        // Notification already surfaced by the store.
    }
}

// ── Contribute to Zoo (GitHub) ────────────────────────────────────────────
const githubOpen = ref(false);
const githubResult = ref(null);

async function openGithubDialog() {
    githubResult.value = null;
    githubOpen.value = true;
    if (activeAppId.value) await appsStore.fetchGitHubStatus(activeAppId.value);
}

/**
 * Fork the current zoo app into a private project owned by the caller, then
 * switch the workspace to it so edits never touch the shared zoo copy.
 */
async function forkCurrentApp() {
    if (!activeAppId.value || isGithubBusy.value) return;
    try {
        const result = await appsStore.forkZooApp(activeAppId.value);
        githubResult.value = { direct_push: false, fork: result?.fork };
        if (result?.project_id) {
            await appsStore.openAppInStudio(result.project_id);
            githubOpen.value = false;
        }
    } catch (e) {
        // Store already surfaced the failure.
    }
}

async function submitCurrentChanges() {
    if (!activeAppId.value || isGithubBusy.value) return;
    try {
        githubResult.value = await appsStore.submitGitHubChanges(activeAppId.value, {
            commit_message: `Update ${activeApp.value?.title || 'app'} from Apps Studio`,
        });
    } catch (e) {
        // Store already surfaced the failure.
    }
}

/** Hand off from the check report to the publish dialog. */
function openPublishFromChecks() {
    checksOpen.value = false;
    openPublishDialog();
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

const selectedEntryMissing = computed(() => {
    if (!selectedPath.value) return false;
    const entry = fileList.value.find(f => f.path === selectedPath.value);
    return !!entry && entry.binary && entry.available === false;
});

const isImageSelected = computed(() => {
    const ext = (selectedPath.value || '').split('.').pop()?.toLowerCase();
    return ['png', 'jpg', 'jpeg', 'gif', 'webp', 'avif', 'svg', 'bmp'].includes(ext);
});

function assetUrl(path) {
    if (!activeApp.value || !path) return '';
    return authenticatedUrl(appStore.serveUrl(activeApp.value, path));
}

/** Cache-busted URL for the in-editor image preview (± the app version). */
const assetPreviewError = ref(false);
const assetPreviewMeta = ref('');
const assetPreviewUrl = computed(() => {
    const path = selectedPath.value;
    if (!path) return '';
    const url = assetUrl(path);
    if (!url) return '';
    return `${url}${url.includes('?') ? '&' : '?'}v=${previewKey.value}`;
});

function onAssetPreviewLoad(event) {
    const img = event?.target;
    assetPreviewMeta.value = img && img.naturalWidth
        ? `${img.naturalWidth}×${img.naturalHeight}`
        : '';
}

/** Reset the preview error/meta whenever another file is selected. */
watch(selectedPath, () => {
    assetPreviewError.value = false;
    assetPreviewMeta.value = '';
});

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

// ── File visibility + rename ────────────────────────────────────────────────
/** Mirror of the main-chat artefact visibility tiers (see ArtefactCard.vue). */
const VISIBILITY_LEVELS = [
    { id: 'FULL', label: 'Full', hint: 'Inject the whole file into the context.' },
    { id: 'METADATA', label: 'Metadata only', hint: 'Inject only a descriptor (name/size), not the body.' },
    { id: 'TREE_UNLOCKABLE', label: 'Tree only', hint: 'Invisible to context, but shown in the file tree.' },
    { id: 'TREE_LOCKED', label: 'Locked', hint: 'Excluded from the context and locked in the tree.' },
    { id: 'HIDDEN', label: 'Hidden', hint: 'Hidden from the workspace tree entirely.' },
];

const VISIBILITY_SHORT = {
    FULL: 'FULL',
    METADATA: 'META',
    TREE_UNLOCKABLE: 'TREE',
    TREE_LOCKED: 'LOCK',
    HIDDEN: 'HIDE',
};

function visibilityLabel(id) {
    return VISIBILITY_LEVELS.find(level => level.id === id)?.label || 'Full';
}

function visibilityShort(id) {
    return VISIBILITY_SHORT[id] || 'FULL';
}

function visibilityBadgeClass(id) {
    if (id === 'HIDDEN') return 'bg-gray-200 dark:bg-gray-700 text-gray-500 dark:text-gray-300';
    if (id === 'TREE_LOCKED') return 'bg-red-100 dark:bg-red-900/40 text-red-600 dark:text-red-300';
    if (id === 'TREE_UNLOCKABLE') return 'bg-amber-100 dark:bg-amber-900/40 text-amber-700 dark:text-amber-300';
    return 'bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300';
}

/** Path of the file whose action menu is open (null = closed). */
const fileMenuPath = ref(null);

/** Folders the user collapsed in the file explorer (folder path strings). */
const collapsedFolders = ref(new Set());

/**
 * Flattened explorer rows for the FILES panel: each folder becomes a header row
 * (its children can be collapsed) and each file a leaf row named by its own
 * basename, so `textures/chick_teal.png` reads like a real file explorer.
 */
const fileRows = computed(() => {
    const folders = new Map();
    const rootFiles = [];
    for (const entry of fileList.value || []) {
        const path = entry.path || '';
        const slash = path.lastIndexOf('/');
        if (slash < 0) {
            rootFiles.push({ type: 'file', name: path, entry });
            continue;
        }
        const dir = path.slice(0, slash);
        if (!folders.has(dir)) folders.set(dir, []);
        folders.get(dir).push({ type: 'file', name: path.slice(slash + 1), entry });
    }
    const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
    const rows = [];
    for (const dir of [...folders.keys()].sort(collator.compare)) {
        const collapsed = collapsedFolders.value.has(dir);
        rows.push({ type: 'folder', name: dir, dir, collapsed });
        if (!collapsed) {
            rows.push(...folders.get(dir).sort((a, b) => collator.compare(a.name, b.name)));
        }
    }
    rows.push(...rootFiles.sort((a, b) => collator.compare(a.name, b.name)));
    return rows;
});

function toggleFolder(dir) {
    const next = new Set(collapsedFolders.value);
    if (next.has(dir)) next.delete(dir); else next.add(dir);
    collapsedFolders.value = next;
}

function toggleFileMenu(path, event) {
    event?.stopPropagation?.();
    fileMenuPath.value = fileMenuPath.value === path ? null : path;
}

function closeFileMenu(event) {
    if (!fileMenuPath.value) return;
    if (event?.target?.closest?.('.file-menu')) return;
    fileMenuPath.value = null;
}

async function promptRenameFile(entry) {
    fileMenuPath.value = null;
    const { confirmed, value } = await uiStore.showConfirmation({
        title: `Rename "${entry.path}"`,
        message: 'New file name (keep the extension, e.g. "js/app.js"):',
        confirmText: 'Rename',
        inputType: 'text',
        inputValue: entry.path,
    });
    if (!confirmed) return;
    const next = String(value || '').trim();
    if (!next || next === entry.path) return;
    try {
        await appsStore.renameFile(entry.path, next);
        if (selectedPath.value === entry.path) selectedPath.value = next;
        previewKey.value += 1;
    } catch (e) {
        // Store already surfaced the failure.
    }
}

async function setFileVisibility(path, visibility) {
    fileMenuPath.value = null;
    try {
        await appsStore.setFileVisibility(path, visibility);
        previewKey.value += 1;
    } catch (e) {
        // Store already surfaced the failure.
    }
}

function selectFile(path) {
    selectedPath.value = path;
    // Selecting a file should surface it immediately: if the user is on the
    // Companion / Preview pane, switch to the Editor pane so the code or the
    // image preview for the chosen file is actually visible.
    if (path && paneTab.value !== 'editor') {
        paneTouched.value = true;
        paneTab.value = 'editor';
    }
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

/**
 * Refresh the app after the assistant wrote to it: re-read the file bundle so
 * the artefact list and the opened editor content (view/code) show the new
 * bytes, then bump the preview key so the iframe boots fresh. The bundle fetch
 * is silent, so the workspace stays mounted — only the list, the open document
 * and the preview change.
 */
async function refreshPreview({ refetch = true } = {}) {
    if (refetch && activeAppId.value) {
        try {
            // Silent bundle re-read: the artefacts list and the opened editor
            // content swap in place without unmounting the workspace.
            await appStore.refreshFiles(activeAppId.value);
            ensureSelectedPathValid();
        } catch (e) {
            // A refresh failure must not block the preview reload.
        }
    }
    previewKey.value += 1;
}

/**
 * Open the companion in the Companion tab (one full-width pane). The preview
 * keeps running in its own tab, so building never hides the app.
 */
function openCompanion() {
    companionDocked.value = true;
    companionOpen.value = true;
    // Keep the side-by-side build mode if it is already active.
    if (paneTab.value !== 'build') paneTab.value = 'companion';
}

/** Open the companion straight on one file's version history. */
function openCompanionVersions(path) {
    companionFile.value = path;
    companionTab.value = 'versions';
    openCompanion();
}

// Closing the companion (X) while its tab is active returns to the Editor, and
// floating the panel (undock) frees the tab so the pane falls back to Editor.
watch(companionOpen, (open) => {
    if (open) return;
    paneTouched.value = true;
    if (paneTab.value === 'companion') paneTab.value = 'editor';
    // Closing the companion in side-by-side mode leaves the app preview.
    if (paneTab.value === 'build') paneTab.value = 'preview';
});

watch(companionDocked, (docked) => {
    if (docked) return;
    paneTouched.value = true;
    // Floating the panel frees the tab slot: drop back to a single pane.
    if (paneTab.value === 'companion' || paneTab.value === 'build') paneTab.value = 'editor';
});

// Switching apps can drop the companion tabs (no active app) -> fall back, and
// when an app is opened for the first time land on the side-by-side build view.
watch(activeAppId, (id) => {
    if (!id) {
        if (paneTab.value === 'companion' || paneTab.value === 'build') paneTab.value = 'editor';
        return;
    }
    if (!paneTouched.value) {
        companionDocked.value = true;
        companionOpen.value = true;
        paneTab.value = 'build';
    }
});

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
    fileMenuPath.value = null;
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

// ── Add file / artefact (multi-source menu) ────────────────────────────────
// Mirrors the workspace hub of a normal discussion: create a file by hand,
// write a document in the editor, import from the Internet, or upload files.
// The first three reuse the same global modals (they take a discussionId, and
// an app project IS a discussion), while uploads are routed by nature: text
// files become app files (createFile), media become registered assets.
const addMenuOpen = ref(false);

const TEXT_UPLOAD_EXTENSIONS = new Set([
    'html', 'htm', 'css', 'js', 'mjs', 'cjs', 'jsx', 'ts', 'tsx', 'json',
    'md', 'txt', 'xml', 'yaml', 'yml', 'csv', 'svg', 'sql', 'py', 'sh',
    'webmanifest',
]);

function isTextUpload(file) {
    const name = (file?.name || '').toLowerCase();
    const ext = name.includes('.') ? name.split('.').pop() : '';
    if (TEXT_UPLOAD_EXTENSIONS.has(ext)) return true;
    if (name.endsWith('app.backend.json')) return true;
    const type = (file?.type || '').toLowerCase();
    if (type.startsWith('text/')) return true;
    return ['application/json', 'application/javascript', 'application/xml', 'image/svg+xml']
        .includes(type);
}

function closeAddMenu(event) {
    if (!addMenuOpen.value) return;
    if (event?.target?.closest?.('.add-menu')) return;
    addMenuOpen.value = false;
}

function triggerAssetUpload() {
    addMenuOpen.value = false;
    assetInput.value?.click();
}

function promptNewFileFromMenu() {
    addMenuOpen.value = false;
    promptNewFile();
}

function openCreateDocumentModal() {
    addMenuOpen.value = false;
    if (!activeAppId.value) return;
    uiStore.openModal('createArtefact', { discussionId: activeAppId.value });
}

function openImportFromInternetModal() {
    addMenuOpen.value = false;
    if (!activeAppId.value) return;
    uiStore.openModal('importFromInternet', {
        discussionId: activeAppId.value,
        mode: 'url',
    });
}

async function handleUploadedFiles(event) {
    const picked = Array.from(event?.target?.files || []);
    if (event?.target) event.target.value = '';
    addMenuOpen.value = false;
    if (!picked.length || !activeAppId.value) return;
    for (const file of picked) {
        try {
            if (isTextUpload(file)) {
                const content = await file.text();
                await appsStore.createFile(file.name, content);
            } else {
                await appsStore.uploadAsset(file, file.name);
            }
        } catch (e) {
            // Store already surfaced the failure for this file; keep going.
        }
    }
    refreshPreview();
}

/**
 * The create-document and import-from-internet modals write through the
 * discussion artefact endpoints, so the apps store snapshot is stale as soon
 * as they close. Watch the open -> closed transition of both modals and
 * reload the app files (plus the preview) afterwards.
 */
async function reloadAfterExternalAdd() {
    if (!activeAppId.value) return;
    try {
        await appsStore.refreshFiles(activeAppId.value);
    } catch (e) {
        // A refresh failure must not block the preview bump.
    }
    ensureSelectedPathValid();
    refreshPreview();
}

const createArtefactModalOpen = computed(() => uiStore.isModalOpen('createArtefact'));
const importModalOpen = computed(() => uiStore.isModalOpen('importFromInternet'));
let createArtefactWasOpen = false;
let importWasOpen = false;

watch(createArtefactModalOpen, (open) => {
    if (open) {
        createArtefactWasOpen = true;
        return;
    }
    if (!createArtefactWasOpen) return;
    createArtefactWasOpen = false;
    reloadAfterExternalAdd();
});

watch(importModalOpen, (open) => {
    if (open) {
        importWasOpen = true;
        return;
    }
    if (!importWasOpen) return;
    importWasOpen = false;
    reloadAfterExternalAdd();
});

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
    testReport.value = null;
    assetReport.value = null;
    assetsOpen.value = false;
await appsStore.fetchPublishState(id);
await appsStore.fetchGitHubStatus(id);
});

// Creating an app is the only moment a template may be applied, so the bare
// name prompt became a wizard that also offers an OPTIONAL template. Once the
// app exists, restyling goes through the companion as a prompt instead.
const isNewAppWizardOpen = ref(false);

const isHelpOpen = ref(false);
const helpAnchor = ref('');
const onboardingOpen = ref(false);
const ONBOARDING_KEY = 'lollms.apps.onboarding.v1';

function onCreateAppEvent() {
    isNewAppWizardOpen.value = true;
}

function openHelp(anchor = '') {
    helpAnchor.value = anchor;
    isHelpOpen.value = true;
}

function openOnboarding() {
    onboardingOpen.value = true;
}

/**
 * First-run guidance: show the onboarding modal once per browser when the user
 * has no apps yet. Dismissing (or creating an app) sets the stored flag.
 */
function maybeShowOnboarding() {
    try {
        if (localStorage.getItem(ONBOARDING_KEY)) return;
    } catch (e) {
        return; // storage disabled: never nag
    }
    if (!appsStore.apps.length) onboardingOpen.value = true;
}

function closeOnboarding() {
    onboardingOpen.value = false;
}

/**
 * The companion asked to (re)load the running preview (its start_app_and_check
 * tool): re-read the file list from the server, then bump the iframe key so the
 * app boots fresh and reports its console back to the platform.
 */
async function onPreviewReloadRequest() {
    if (activeAppId.value) {
        try {
            await appsStore.refreshFiles(activeAppId.value);
            ensureSelectedPathValid();
        } catch (e) {
            // A refresh failure must not block the reload: still bump the key.
        }
    }
    refreshPreview();
}

function onAppCreated(created) {
    if (created?.id) appsStore.activeAppId = created.id;
}

/**
 * Rasterize an element tree into a PNG data URL without any external library.
 *
 * Serializes the node to an SVG <foreignObject>, inlines every <canvas> as an
 * <img data:...> (foreignObject does not render canvases, which matters for
 * game apps), rasterizes the SVG into a canvas and returns a PNG data URL.
 * Same-origin preview documents make this readable; cross-origin images would
 * taint the canvas, which is why the caller always degrades to an error POST.
 */
async function rasterizeElementToPngDataUrl(root) {
    const DOMParserCtor = window.DOMParser;
    const XMLSerializerCtor = window.XMLSerializer;
    const width = Math.max(1, Math.round(root.scrollWidth || root.clientWidth || 800));
    const height = Math.max(1, Math.round(root.scrollHeight || root.clientHeight || 600));

    const clone = root.cloneNode(true);
    const sourceCanvases = Array.from(root.querySelectorAll('canvas'));
    const cloneCanvases = Array.from(clone.querySelectorAll('canvas'));
    cloneCanvases.forEach((canvasClone, index) => {
        const source = sourceCanvases[index];
        let dataUrl = '';
        try {
            dataUrl = source && source.toDataURL ? source.toDataURL('image/png') : '';
        } catch (e) {
            dataUrl = '';
        }
        const img = document.createElement('img');
        img.setAttribute('src', dataUrl);
        img.setAttribute('width', String(source?.width || canvasClone.width || 0));
        img.setAttribute('height', String(source?.height || canvasClone.height || 0));
        if (canvasClone.parentNode) canvasClone.parentNode.replaceChild(img, canvasClone);
    });

    // Strip scripts, event handlers and external references the serializer
    // and SVG renderer must not execute or fetch.
    clone.querySelectorAll('script, link, noscript').forEach(node => node.remove());
    clone.querySelectorAll('*').forEach(node => {
        Array.from(node.attributes || []).forEach(attr => {
            if (/^on/i.test(attr.name)) node.removeAttribute(attr.name);
        });
    });

    const serializer = new XMLSerializerCtor();
    const markup = serializer.serializeToString(clone);
    const css = [];
    try {
        Array.from(root.ownerDocument.styleSheets || []).forEach(sheet => {
            try {
                Array.from(sheet.cssRules || []).forEach(rule => css.push(rule.cssText));
            } catch (e) {
                // Cross-origin stylesheet: skipped (rare for same-origin previews).
            }
        });
    } catch (e) {
        // No accessible stylesheets: still render unstyled markup.
    }
    const docType = '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">';
    const svg = `${docType}<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">` +
        `<foreignObject x="0" y="0" width="100%" height="100%">` +
        `<div xmlns="http://www.w3.org/1999/xhtml" style="width:${width}px;height:${height}px;overflow:hidden">` +
        `<style>${css.join('\n')}</style>${markup}</div>` +
        `</foreignObject></svg>`;

    const parsed = new DOMParserCtor().parseFromString(svg, 'image/svg+xml');
    const svgBlob = new Blob([new XMLSerializerCtor().serializeToString(parsed.documentElement)], {
        type: 'image/svg+xml;charset=utf-8',
    });
    const url = URL.createObjectURL(svgBlob);
    try {
        const image = await withDeadline(new Promise((resolve, reject) => {
            const img = new Image();
            img.onload = () => resolve(img);
            img.onerror = () => reject(new Error('The preview could not be rasterized.'));
            img.src = url;
        }), 3000);
        if (!image) {
            throw new Error('The preview could not be rasterized (timed out).');
        }
        const canvas = document.createElement('canvas');
        // Cap the capture so a huge page cannot exhaust the canvas or the wire.
        const scale = Math.min(1, 1600 / Math.max(width, height), 1400 / width);
        canvas.width = Math.max(1, Math.round(width * (scale > 0 ? scale : 1)));
        canvas.height = Math.max(1, Math.round(height * (scale > 0 ? scale : 1)));
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
        return {
            dataUrl: canvas.toDataURL('image/png'),
            width: canvas.width,
            height: canvas.height,
        };
    } finally {
        URL.revokeObjectURL(url);
    }
}

/**
 * Resolve once the preview iframe holds a parsed document element (after any
 * in-flight reload), waiting at most ~2 s. Returns the root element or null.
 */
// Race a promise against a timeout so a blocked/busy preview iframe (which
// shares the main thread with the host page) can NEVER leave an await hanging
// forever. Without this, requestAnimationFrame / Image.onload would never
// settle when the app is stuck in a busy loop, and the backend tool would wait
// out its whole timeout instead of getting a clear "preview is unresponsive"
// answer back.
function withDeadline(promise, ms) {
    return Promise.race([
        promise,
        new Promise((resolve) => setTimeout(() => resolve(null), ms)),
    ]);
}

async function waitForPreviewDocument(host) {
    // Keep the whole wait well inside the backend's interaction budget
    // (INTERACT_WAIT_SECONDS = 12s) so the answer always arrives in time.
    const deadline = Date.now() + 1200;
    const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    // Give the browser a chance to swap in a freshly-reloaded document.
    await withDeadline(sleep(80), 300);
    while (Date.now() < deadline) {
        const doc = host?.contentDocument;
        const root = doc?.documentElement;
        // Any parsed document will do: a cross-origin or cookie-poisoned
        // preview never reaches readyState === 'complete', and refusing it
        // only burns the budget the real answer needs.
        if (root) {
            if (doc.readyState === 'complete' || doc.readyState === 'interactive') {
                // One more frame so layout/paint of the parsed document is done,
                // but bounded: a busy loop could otherwise stall this rAF forever.
                await withDeadline(
                    new Promise((resolve) => requestAnimationFrame(() => resolve())),
                    300
                );
            }
            return root;
        }
        await withDeadline(sleep(80), 300);
    }
    const doc = host?.contentDocument;
    return doc?.documentElement || null;
}

/** Escape a value for safe interpolation into a CSS selector attribute. */
function cssAttrValue(value) {
    return String(value == null ? '' : value).replace(/["\\]/g, '\\$&');
}

/** Describe one element for the companion (tag, id, text, selector). */
function describePreviewElement(el) {
    if (!el || !el.tagName) return null;
    const tag = el.tagName.toLowerCase();
    const id = el.id ? `#${el.id}` : '';
    let cls = '';
    if (el.classList && el.classList.length) {
        cls = '.' + Array.from(el.classList).slice(0, 3).join('.');
    }
    let selector = id || (tag + cls);
    if (!id && el.getAttribute && el.getAttribute('data-testid')) {
        selector = `[data-testid="${cssAttrValue(el.getAttribute('data-testid'))}"]`;
    }
    if (!id && el.getAttribute && el.getAttribute('aria-label')) {
        selector = `[aria-label="${cssAttrValue(el.getAttribute('aria-label'))}"]`;
    }
    const text = (el.innerText || el.textContent || '').trim().slice(0, 80);
    return {
        tag,
        id: el.id || '',
        name: (el.getAttribute && el.getAttribute('name')) || '',
        type: (el.getAttribute && el.getAttribute('type')) || '',
        selector,
        text,
        value: typeof el.value === 'string' ? el.value.slice(0, 80) : '',
        disabled: !!el.disabled,
    };
}

/** Dispatch the pointer/mouse sequence a real click produces. */
function dispatchPreviewClick(doc, el) {
    const rect = el.getBoundingClientRect ? el.getBoundingClientRect() : { left: 0, top: 0, width: 0, height: 0 };
    const opts = {
        bubbles: true,
        cancelable: true,
        view: doc.defaultView,
        clientX: rect.left + rect.width / 2,
        clientY: rect.top + rect.height / 2,
    };
    const view = doc.defaultView || window;
    const PointerEvt = view.PointerEvent || view.MouseEvent;
    el.dispatchEvent(new PointerEvt('pointerdown', opts));
    el.dispatchEvent(new view.MouseEvent('mousedown', opts));
    el.dispatchEvent(new PointerEvt('pointerup', opts));
    el.dispatchEvent(new view.MouseEvent('mouseup', opts));
    if (typeof el.click === 'function') {
        el.click();
    } else {
        el.dispatchEvent(new view.MouseEvent('click', opts));
    }
}

/** Run one companion command against the live preview document. */
async function executePreviewInteraction(doc, request) {
    const windowRef = doc.defaultView || window;
    const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    const action = String(request.action || 'snapshot');
    const selector = String(request.selector || '').trim();
    const timeoutMs = Math.max(200, Math.min(Number(request.timeout_ms) || 3000, 10000));

    const find = () => (selector ? doc.querySelector(selector) : null);

    if (action === 'snapshot') {
        const nodes = Array.from(doc.querySelectorAll(
            'button, a, input, select, textarea, [role="button"], [role="link"], [role="menuitem"], [contenteditable="true"]'
        ))
            .filter((el) => el.offsetParent !== null || el.getClientRects().length)
            .slice(0, 120)
            .map(describePreviewElement)
            .filter(Boolean);
        return {
            ok: true,
            result: {
                url: doc.location ? String(doc.location.href) : '',
                title: doc.title || '',
                count: nodes.length,
                elements: nodes,
            },
        };
    }

    if (action === 'wait_for') {
        const deadline = Date.now() + timeoutMs;
        while (Date.now() < deadline) {
            const el = find();
            if (el) return { ok: true, result: { found: true, element: describePreviewElement(el) } };
            await sleep(60);
        }
        return { ok: false, error: `Timed out waiting for '${selector}'.` };
    }

    if (action === 'eval') {
        const script = String(request.script || '');
        if (!script.trim()) return { ok: false, error: 'A script is required for the eval action.' };
        try {
            // The preview is a same-origin sandboxed document, so the companion
            // may evaluate an expression there — never in the host page.
            const value = windowRef.eval(script);
            return { ok: true, result: { value: typeof value === 'string' ? value : JSON.stringify(value ?? null) } };
        } catch (e) {
            return { ok: false, error: `Script error: ${e && e.message ? e.message : e}` };
        }
    }

    const el = find();
    if (!el) {
        return { ok: false, error: `No element matches selector '${selector || '(empty)'}'.` };
    }

    if (action === 'click') {
        if (el.disabled) return { ok: false, error: 'The element is disabled.' };
        dispatchPreviewClick(doc, el);
        return { ok: true, result: { clicked: describePreviewElement(el) } };
    }

    if (action === 'hover') {
        const view = doc.defaultView || window;
        const opts = { bubbles: true, cancelable: true, view };
        el.dispatchEvent(new view.MouseEvent('mouseover', opts));
        el.dispatchEvent(new view.MouseEvent('mouseenter', opts));
        return { ok: true, result: { hovered: describePreviewElement(el) } };
    }

    if (action === 'scroll') {
        if (typeof el.scrollIntoView === 'function') el.scrollIntoView({ block: 'center' });
        return { ok: true, result: { scrolled: describePreviewElement(el) } };
    }

    if (action === 'type') {
        const view = doc.defaultView || window;
        const text = String(request.text ?? '');
        el.focus?.();
        if (el.isContentEditable) {
            el.textContent = text;
        } else {
            // Use the native setter so framework-controlled inputs notice.
            const proto = Object.getPrototypeOf(el);
            const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
            if (setter) setter.call(el, text); else el.value = text;
        }
        el.dispatchEvent(new view.Event('input', { bubbles: true }));
        el.dispatchEvent(new view.Event('change', { bubbles: true }));
        return { ok: true, result: { typed: describePreviewElement(el) } };
    }

    if (action === 'select') {
        const view = doc.defaultView || window;
        el.value = String(request.value ?? '');
        el.dispatchEvent(new view.Event('input', { bubbles: true }));
        el.dispatchEvent(new view.Event('change', { bubbles: true }));
        return { ok: true, result: { selected: describePreviewElement(el) } };
    }

    if (action === 'key') {
        const view = doc.defaultView || window;
        const key = String(request.key || 'Enter');
        const opts = { key, code: key, bubbles: true, cancelable: true, view };
        el.dispatchEvent(new view.KeyboardEvent('keydown', opts));
        el.dispatchEvent(new view.KeyboardEvent('keypress', opts));
        el.dispatchEvent(new view.KeyboardEvent('keyup', opts));
        return { ok: true, result: { key } };
    }

    return { ok: false, error: `Unsupported action '${action}'.` };
}

/**
 * Handle the companion's interaction request: run the command against the
 * live preview iframe and POST the outcome back to unblock the tool call.
 */
async function onPreviewInteractRequest(event) {
    const request = event?.detail || {};
    const requestId = request.request_id || '';
    const owner = request.owner || activeApp.value?.owner || '';
    const slug = request.slug || activeApp.value?.slug || '';
    if (!owner || !slug) return;

    let payload = { ok: false, result: {}, error: '' };
    try {
        const host = previewFrame.value;
        const root = await waitForPreviewDocument(host);
        if (!root) {
            payload.error = 'The app preview is not available.';
        } else {
            // Budget the action itself so wait + action + POST stay under the
            // backend wait; the handler always answers with a verdict.
            const outcome = await withDeadline(
                executePreviewInteraction(root.ownerDocument, request),
                4500
            );
            if (!outcome) {
                payload = {
                    ok: false,
                    result: {},
                    error: 'The app preview did not respond in time — the app may be stuck in a busy loop.',
                };
            } else {
                payload = {
                    ok: !!outcome.ok,
                    result: outcome.result || {},
                    error: outcome.error || '',
                };
            }
        }
    } catch (e) {
        payload.error = (e && e.message) ? e.message : 'The interaction could not be executed.';
    }

    try {
        const query = requestId ? `?request_id=${encodeURIComponent(requestId)}` : '';
        await fetch(`/api/apps-studio/console/${encodeURIComponent(owner)}/${encodeURIComponent(slug)}/interact${query}`, {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
    } catch (e) {
        // The backend tool waits out its timeout and reports the failure.
    }
}

/**
 * Handle the companion's screenshot request: rasterize the live preview and
 * POST the PNG to the server, which unblocks the waiting tool call.
 */
async function onPreviewScreenshotRequest(event) {
    const request = event?.detail || {};
    const requestId = request.request_id || '';
    const owner = request.owner || activeApp.value?.owner || '';
    const slug = request.slug || activeApp.value?.slug || '';
    if (!owner || !slug) return;

    let payload = { png_base64: '', width: 0, height: 0, error: '' };
    try {
        const host = previewFrame.value;
        // The companion usually asks for a reload and a screenshot back to back.
        // Rasterizing the instant the request arrives catches the iframe mid-reload
        // (blank/about:blank document) and the capture is reported as FAILED.
        // Wait briefly until the document is parsed and painted, then rasterize.
        const root = await waitForPreviewDocument(host);
        if (!root) {
            payload.error = 'The app preview is not available.';
        } else {
            const shot = await withDeadline(rasterizeElementToPngDataUrl(root), 4500);
            payload = shot ? {
                png_base64: shot.dataUrl,
                width: shot.width,
                height: shot.height,
                error: '',
            } : {
                png_base64: '',
                width: 0,
                height: 0,
                error: 'The preview could not be captured in time — the app may be stuck in a busy loop.',
            };
        }
    } catch (e) {
        payload.error = (e && e.message) ? e.message : 'The preview could not be rasterized.';
    }

    try {
        const query = requestId ? `?request_id=${encodeURIComponent(requestId)}` : '';
        await fetch(`/api/apps-studio/console/${encodeURIComponent(owner)}/${encodeURIComponent(slug)}/screenshot${query}`, {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
    } catch (e) {
        // Nothing else to do: the backend tool waits out its timeout and reports.
    }
}

onMounted(async () => {
    document.addEventListener('click', closeFileMenu);
    document.addEventListener('click', closeAddMenu);
    window.addEventListener('lollms:new-app', onCreateAppEvent);
    window.addEventListener('lollms:apps-preview-reload', onPreviewReloadRequest);
    window.addEventListener('lollms:apps-preview-screenshot', onPreviewScreenshotRequest);
    window.addEventListener('lollms:apps-preview-interact', onPreviewInteractRequest);
    document.addEventListener('click', clampExportMenu);
    if (!appsStore.apps.length) await appsStore.fetchApps();

    // Deep link (e.g. an "Ask the companion to fix it" notification):
    // /apps-studio?app=<project_id> opens that project straight away.
    const deepLinkApp = route?.query?.app;
    if (deepLinkApp && String(deepLinkApp) !== String(activeAppId.value || '')) {
        try {
            await appsStore.openAppInStudio(String(deepLinkApp));
        } catch (e) {
            // A stale link must not block the workspace from mounting.
        }
    }

    maybeShowOnboarding();
    if (activeAppId.value) {
        await appsStore.loadApp(activeAppId.value);
        if (!selectedPath.value) {
            const preferred = fileList.value.find(f => f.path === (activeApp.value?.entry || 'index.html'));
            selectedPath.value = preferred?.path || fileList.value[0]?.path || '';
        }
        await appsStore.fetchPublishState(activeAppId.value);
    }
});

onUnmounted(() => {
    document.removeEventListener('click', closeFileMenu);
    document.removeEventListener('click', closeAddMenu);
    window.removeEventListener('lollms:new-app', onCreateAppEvent);
    window.removeEventListener('lollms:apps-preview-reload', onPreviewReloadRequest);
    window.removeEventListener('lollms:apps-preview-screenshot', onPreviewScreenshotRequest);
    window.removeEventListener('lollms:apps-preview-interact', onPreviewInteractRequest);
    document.removeEventListener('click', clampExportMenu);
});
</script>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
.add-menu-item {
    @apply w-full flex items-start gap-2 px-2 py-1.5 rounded-lg text-left transition-colors;
}
.add-menu-item:hover { @apply bg-gray-100 dark:bg-gray-800; }
</style>

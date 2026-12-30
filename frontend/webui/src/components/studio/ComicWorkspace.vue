
<template>
    <div class="h-full flex flex-col min-h-0 overflow-hidden">
        <!-- No project selected -->
        <div v-if="!activeProjectId" class="h-full flex flex-col items-center justify-center text-gray-400 space-y-3 px-6">
            <span class="text-6xl opacity-20">📚</span>
            <p class="text-sm font-black uppercase tracking-widest text-gray-500">No comic project selected</p>
            <p class="text-xs max-w-md text-center">Pick a project from the list on the left, or create a new one with the <strong>+</strong> button to start writing your comic book.</p>
        </div>

        <div v-else-if="isLoadingProject" class="h-full flex items-center justify-center text-indigo-500 gap-2">
            <IconAnimateSpin class="w-6 h-6 animate-spin" />
            <span class="text-xs font-bold uppercase tracking-wider">Loading project…</span>
        </div>

        <div v-else class="h-full flex flex-col lg:flex-row min-h-0 overflow-hidden">
        <!-- ── LEFT: STORY & CAST ── -->
        <aside class="w-full lg:w-[440px] shrink-0 border-r border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 flex flex-col overflow-hidden">
            <div class="grow overflow-y-auto custom-scrollbar p-4 space-y-5">

                <!-- Book meta -->
                <div class="space-y-2">
                    <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Comic Book</label>
                    <input v-model="book.title" type="text" class="input-field !text-sm font-bold w-full" placeholder="Comic title" @input="comic.scheduleSave()" />
                    <p v-if="book.logline" class="text-[11px] italic text-gray-500 dark:text-gray-400 leading-snug">{{ book.logline }}</p>
                </div>

                <!-- Style + page size -->
                <div class="grid grid-cols-2 gap-2">
                    <div class="space-y-1">
                        <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Style</label>
                        <select v-model="book.style" class="input-field !text-xs w-full" @change="comic.scheduleSave()">
                            <option v-for="s in styles" :key="s.id" :value="s.id">{{ s.label }}</option>
                        </select>
                    </div>
                    <div class="space-y-1">
                        <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Page Size</label>
                        <select v-model="book.pageSize" class="input-field !text-xs w-full" @change="comic.scheduleSave()">
                            <option value="1024x1024">Square 1:1</option>
                            <option value="896x1152">Portrait 3:4</option>
                            <option value="832x1216">Comic 2:3</option>
                            <option value="1152x896">Landscape 4:3</option>
                        </select>
                    </div>
                </div>

                <!-- Comic page styling (project-wide). Drives how the composer lays
                     out real comic pages: panels, gutters, balloons and lettering. -->
                <div class="rounded-xl border border-gray-200 dark:border-gray-700 overflow-hidden">
                    <button @click="comicStyleOpen = !comicStyleOpen"
                        class="w-full flex items-center justify-between px-3 py-2 bg-gray-50 dark:bg-gray-800/60 hover:bg-gray-100 dark:hover:bg-gray-800">
                        <span class="text-[10px] font-black text-gray-500 dark:text-gray-300 uppercase tracking-widest flex items-center gap-1.5">
                            <IconSparkles class="w-3 h-3 text-indigo-500" /> Comic Page Style
                        </span>
                        <IconChevronDown class="w-3.5 h-3.5 text-gray-400 transition-transform" :class="comicStyleOpen ? 'rotate-180' : ''" />
                    </button>
                    <div v-show="comicStyleOpen" class="p-3 space-y-2.5">
                        <p class="text-[9px] text-gray-400 leading-snug">
                            These stay fixed for the whole project so every page is a structured comic page (not a flat illustration).
                        </p>
                        <div class="grid grid-cols-2 gap-2">
                            <div class="space-y-1">
                                <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Panel Layout</label>
                                <select v-model="book.comicStyle.layout" class="input-field !text-[11px] w-full" @change="comic.scheduleSave()">
                                    <option v-for="l in panelLayouts" :key="l.id" :value="l.id">{{ l.label }}</option>
                                </select>
                            </div>
                            <div class="space-y-1">
                                <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Panels (0=auto)</label>
                                <input v-model.number="book.comicStyle.panels" type="number" min="0" max="12" class="input-field !text-[11px] w-full text-center" @input="comic.scheduleSave()" />
                            </div>
                            <div class="space-y-1">
                                <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Speech Balloons</label>
                                <select v-model="book.comicStyle.balloons" class="input-field !text-[11px] w-full" @change="comic.scheduleSave()">
                                    <option value="classic">Classic</option>
                                    <option value="manga">Manga</option>
                                    <option value="european">European BD</option>
                                    <option value="noir">Noir</option>
                                </select>
                            </div>
                            <div class="space-y-1">
                                <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Color</label>
                                <select v-model="book.comicStyle.colorMode" class="input-field !text-[11px] w-full" @change="comic.scheduleSave()">
                                    <option value="full color">Full Color</option>
                                    <option value="muted duotone">Muted Duotone</option>
                                    <option value="black and white with spot color">B&W + Spot</option>
                                    <option value="high-contrast black and white ink">B&W Ink</option>
                                    <option value="sepia">Sepia</option>
                                </select>
                            </div>
                        </div>
                        <div class="space-y-1">
                            <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Gutters</label>
                            <input v-model="book.comicStyle.gutters" type="text" class="input-field !text-[11px] w-full" placeholder="clean white gutters between panels (default)" @input="comic.scheduleSave()" />
                        </div>
                        <div class="space-y-1">
                            <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Lettering</label>
                            <input v-model="book.comicStyle.lettering" type="text" class="input-field !text-[11px] w-full" placeholder="hand-lettered comic font, upper-case (default)" @input="comic.scheduleSave()" />
                        </div>
                        <div class="space-y-1">
                            <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Line / Ink</label>
                            <input v-model="book.comicStyle.lineWeight" type="text" class="input-field !text-[11px] w-full" placeholder="confident inked line art (default)" @input="comic.scheduleSave()" />
                        </div>
                        <div class="space-y-1">
                            <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Extra fine-tuning</label>
                            <textarea v-model="book.comicStyle.extra" rows="2" class="input-field !text-[11px] w-full resize-none" placeholder="e.g. thick borders, halftone dots, motion lines, manga speed lines…" @input="comic.scheduleSave()"></textarea>
                        </div>
                    </div>
                </div>

                <!-- Story idea (seed for the AI script) -->
                <div class="space-y-2">
                    <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Story Idea</label>
                    <textarea v-model="premise" rows="2" class="input-field !text-xs w-full resize-none" placeholder="A washed-up detective finds a talking cat that solves crimes..."></textarea>
                    <div class="flex items-center gap-2">
                        <input v-model="tone" type="text" class="input-field !text-xs grow" placeholder="Tone (optional): noir, whimsical…" @input="book.tone = tone" />
                        <div class="flex items-center gap-1 shrink-0">
                            <label class="text-[9px] font-bold text-gray-400 uppercase">Pages</label>
                            <input v-model.number="pageCount" type="number" min="1" max="40" class="input-field !text-xs w-14 text-center" />
                        </div>
                    </div>
                </div>

                <!-- Script (canonical authoring artefact) -->
                <div class="space-y-2">
                    <div class="flex items-center justify-between">
                        <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Script</label>
                        <span class="text-[9px] font-bold text-gray-400 uppercase">{{ scriptWordCount }} words</span>
                    </div>
                    <textarea v-model="comic.script" rows="10" class="input-field !text-[11px] w-full resize-y font-mono leading-snug"
                        placeholder="Write your comic script here, or generate one with AI…"
                        @blur="comic.persistScript()"></textarea>
                    <div class="flex items-center gap-1.5">
                        <button @click="onWriteScript" :disabled="isWritingScript || !premise.trim()"
                            class="btn btn-primary grow py-2.5 text-[10px] font-black uppercase tracking-widest flex items-center justify-center gap-2 !bg-indigo-600 hover:!bg-indigo-700 disabled:opacity-50"
                            title="Expand the story idea into a full script">
                            <IconAnimateSpin v-if="isWritingScript" class="w-4 h-4 animate-spin" />
                            <IconSparkles v-else class="w-4 h-4" />
                            <span>{{ isWritingScript ? 'Writing…' : 'Write / Refine with AI' }}</span>
                        </button>
                        <button @click="onSplitScript" :disabled="isSplittingScript || !comic.script.trim()"
                            class="btn btn-secondary py-2.5 px-3 text-[10px] font-black uppercase tracking-widest flex items-center justify-center gap-1.5 disabled:opacity-50"
                            title="Split the script into comic pages (replaces current pages)">
                            <IconAnimateSpin v-if="isSplittingScript" class="w-4 h-4 animate-spin" />
                            <IconChevronDown v-else class="w-4 h-4" />
                            <span>Split</span>
                        </button>
                    </div>
                    <p class="text-[9px] text-gray-400 leading-snug">The script is saved as a project artefact — you can also edit or discuss it in the project's chat.</p>
                </div>

                <!-- Cast -->
                <div class="space-y-2">
                    <div class="flex items-center justify-between">
                        <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Cast ({{ characters.length }})</label>
                        <div class="flex items-center gap-2">
                            <button @click="onAutoSelectAll" class="text-[9px] font-bold text-emerald-600 uppercase hover:underline flex items-center gap-1" title="Let the AI pick which cast appears on each page">
                                <IconSparkles class="w-3 h-3" /> Auto-select
                            </button>
                            <button @click="openAddCharacter('bind')" class="text-[9px] font-bold text-purple-500 uppercase hover:underline flex items-center gap-1">
                                <IconSparkles class="w-3 h-3" /> Bind
                            </button>
                            <button @click="openAddCharacter('generate')" class="text-[9px] font-bold text-indigo-500 uppercase hover:underline">+ New</button>
                        </div>
                    </div>

                    <p v-if="characters.length === 0" class="text-[10px] text-gray-400 italic">No characters yet. Generate a story or add them manually, then attach reference images from your gallery.</p>

                    <div v-for="c in characters" :key="c.id" class="rounded-xl border border-gray-200 dark:border-gray-700 p-2.5 space-y-2"
                        :class="c.enabled ? 'bg-gray-50 dark:bg-gray-800/50' : 'opacity-60'">
                        <div class="flex items-center gap-1.5">
                            <input type="checkbox" :checked="c.enabled" @change="toggleCharacterEnabled(c.id)" class="shrink-0" title="Include this character" />
                            <input v-model="c.name" type="text" class="input-field !text-xs font-bold grow !py-1" placeholder="Name" @input="comic.persistCharacters()" />
                            <button @click="removeCharacter(c.id)" class="p-1 text-red-400 hover:text-red-600 shrink-0" title="Remove"><IconTrash class="w-3.5 h-3.5" /></button>
                        </div>
                        <div class="flex items-center justify-between gap-1.5">
                            <textarea v-model="c.description" rows="2" class="input-field !text-[10px] w-full resize-none !py-1" placeholder="Appearance / personality…" @input="comic.persistCharacters()"></textarea>
                            <button @click="enhanceCastDescription(c)" :disabled="enhancingCharId === c.id"
                                class="shrink-0 p-1 text-purple-500 hover:text-purple-700 disabled:opacity-40" title="Write/enhance description with AI">
                                <IconAnimateSpin v-if="enhancingCharId === c.id" class="w-3.5 h-3.5 animate-spin" />
                                <IconSparkles v-else class="w-3.5 h-3.5" />
                            </button>
                        </div>
                        <div class="flex items-center gap-1.5 flex-wrap">
                            <span v-if="c.sourceCharacterId" class="text-[8px] font-black uppercase px-1.5 py-0.5 rounded bg-purple-100 dark:bg-purple-900/40 text-purple-600 dark:text-purple-300">Folder</span>
                            <span v-else class="text-[8px] font-black uppercase px-1.5 py-0.5 rounded bg-amber-100 dark:bg-amber-900/40 text-amber-600 dark:text-amber-300">No folder</span>
                            <span class="text-[9px] font-bold text-gray-400 uppercase">Refs: {{ c.refImageIds.length }}</span>
                            <button @click="openRefPicker(c)" class="text-[9px] font-bold text-indigo-500 uppercase hover:underline">Pick images</button>
                            <button v-if="!c.sourceCharacterId" @click="promoteCastCharacter(c)" :disabled="promotingCharacterId === c.id"
                                class="text-[9px] font-bold text-purple-500 uppercase hover:underline flex items-center gap-1 disabled:opacity-40"
                                title="Create a Character Studio folder and generate its assets">
                                <IconAnimateSpin v-if="promotingCharacterId === c.id" class="w-3 h-3 animate-spin" />
                                <IconSparkles v-else class="w-3 h-3" />
                                Create assets
                            </button>
                        </div>
                        <div v-if="c.refImageIds.length" class="flex flex-wrap gap-1">
                            <div v-for="rid in c.refImageIds.slice(0, 6)" :key="rid" class="relative w-10 h-10 rounded-md overflow-hidden border border-gray-200 dark:border-gray-700 cursor-zoom-in">
                                <AuthenticatedImage :src="`/api/image-studio/images/${rid}/thumbnail?size=120`" class="w-full h-full object-cover" @click="openImage(rid, c.refImageIds)" />
                                <button @click.stop="toggleRefImage(c.id, rid)" class="absolute top-0 right-0 bg-black/60 hover:bg-red-600 text-white text-[8px] w-4 h-4 leading-none flex items-center justify-center">×</button>
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            <!-- Actions -->
            <div class="p-3 border-t border-gray-200 dark:border-gray-800 bg-gray-50/50 dark:bg-gray-900/50 shrink-0 space-y-2">
                <button @click="onGenerateAll" :disabled="isGeneratingAny || pages.length === 0"
                    class="btn btn-primary w-full py-3 text-xs font-black uppercase tracking-widest flex items-center justify-center gap-2 !bg-indigo-600 hover:!bg-indigo-700 disabled:opacity-50">
                    <IconAnimateSpin v-if="isGeneratingAny" class="w-4 h-4 animate-spin" />
                    <IconSparkles v-else class="w-4 h-4" />
                    <span>{{ isGeneratingAny ? 'Building book…' : `Build All Pages (${pages.length})` }}</span>
                </button>
                <button @click="addPage()" class="btn btn-secondary w-full py-2 text-[10px] font-bold uppercase tracking-wider">+ Add Empty Page</button>
            </div>
        </aside>

        <!-- ── RIGHT: PAGE BOARD ── -->
        <section class="grow flex flex-col min-h-0 bg-gray-50 dark:bg-gray-950 overflow-hidden">
            <div class="shrink-0 px-4 py-2.5 border-b border-gray-200 dark:border-gray-800 bg-white/70 dark:bg-gray-900/70 backdrop-blur-md flex items-center justify-between gap-3">
                <div class="min-w-0">
                    <h2 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200 truncate">{{ book.title || 'Untitled Comic' }}</h2>
                    <p class="text-[10px] text-gray-500 dark:text-gray-400 truncate">{{ pages.length }} page{{ pages.length === 1 ? '' : 's' }} · {{ generatedCount }} built</p>
                </div>
                <div v-if="generatedCount" class="flex items-center gap-1.5">
                    <button @click="openBuildBook" class="btn btn-primary btn-xs h-7 flex items-center gap-1 !bg-indigo-600 hover:!bg-indigo-700" title="Build the whole comic into a book (PDF, CBZ, ZIP, HTML)">
                        <IconSparkles class="w-3 h-3" />
                        <span class="text-[10px] font-bold">Build Book</span>
                    </button>
                    <button @click="downloadBook" class="btn btn-secondary btn-xs h-7 flex items-center gap-1" title="Download all pages as a quick ZIP">
                        <IconArrowDownTray class="w-3 h-3" />
                        <span class="text-[10px] font-bold">Export</span>
                    </button>
                </div>
                <button @click="companionOpen = !companionOpen" class="btn btn-secondary btn-xs h-7 flex items-center gap-1" title="Open the Comic Companion">
                    <span class="text-[10px] font-bold">Companion</span>
                </button>
            </div>

            <div class="grow overflow-y-auto custom-scrollbar p-4">
                <!-- Empty -->
                <div v-if="pages.length === 0" class="h-full flex flex-col items-center justify-center text-gray-400 space-y-2">
                    <span class="text-6xl opacity-20">📚</span>
                    <p class="text-sm font-black uppercase tracking-widest text-gray-500">Write or generate a story</p>
                    <p class="text-xs max-w-md text-center">Give your idea, let the AI split it into comic pages, attach character reference images, then build each page.</p>
                </div>

                <!-- Page grid -->
                <div v-else class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                    <div v-for="(page, idx) in pages" :key="page.id"
                        class="flex flex-col rounded-2xl overflow-hidden border-2 border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 shadow-md">
                        <!-- Image frame -->
                        <div class="relative aspect-[3/4] bg-white dark:bg-gray-800 flex items-center justify-center overflow-hidden">
                            <AuthenticatedImage v-if="page.imageId" :src="`/api/image-studio/images/${page.imageId}/thumbnail?size=720`" class="w-full h-full object-contain cursor-zoom-in" @click="openImage(page.imageId)" />
                            <div v-else-if="page.status === 'generating'" class="flex flex-col items-center gap-2 text-indigo-500">
                                <IconAnimateSpin class="w-8 h-8 animate-spin" />
                                <span class="text-[10px] font-bold uppercase tracking-wider">Drawing…</span>
                            </div>
                            <div v-else-if="page.status === 'error'" class="text-red-400 text-center px-3">
                                <span class="text-3xl">⚠️</span>
                                <p class="text-[10px] font-bold uppercase mt-1">Failed</p>
                            </div>
                            <span v-else class="text-gray-300 dark:text-gray-600 text-4xl">🖼️</span>
                            <span class="absolute top-1.5 left-1.5 bg-black/60 backdrop-blur text-white text-[9px] font-mono font-black px-1.5 py-0.5 rounded">#{{ idx + 1 }}</span>
                            <span v-if="page.isCover" class="absolute top-1.5 right-1.5 bg-amber-500 text-white text-[8px] font-black uppercase tracking-wider px-1.5 py-0.5 rounded flex items-center gap-0.5">★ Cover</span>
                        </div>

                        <!-- Page editor -->
                        <div class="p-2.5 space-y-1.5 grow flex flex-col">
                            <div class="flex items-center gap-1">
                                <input v-model="page.title" type="text" class="input-field !text-[11px] font-bold grow !py-1" placeholder="Page title" @input="comic.scheduleSave()" />
                                <button @click="comic.togglePageCover(page)" class="p-1 rounded"
                                    :class="page.isCover ? 'text-amber-500 bg-amber-100 dark:bg-amber-900/40' : 'text-gray-400 hover:text-amber-500'"
                                    :title="page.isCover ? 'This page is a cover (click to unmark)' : 'Mark this page as a cover'">★</button>
                                <button @click="movePage(page.id, -1)" class="p-1 text-gray-400 hover:text-gray-700 disabled:opacity-30" :disabled="idx === 0" title="Move up"><IconChevronUp class="w-3 h-3" /></button>
                                <button @click="movePage(page.id, 1)" class="p-1 text-gray-400 hover:text-gray-700 disabled:opacity-30" :disabled="idx === pages.length - 1" title="Move down"><IconChevronDown class="w-3 h-3" /></button>
                                <button @click="removePage(page.id)" class="p-1 text-red-400 hover:text-red-600" title="Delete page"><IconTrash class="w-3 h-3" /></button>
                            </div>
                            <textarea v-model="page.caption" rows="1" class="input-field !text-[10px] w-full resize-none !py-1" placeholder="Caption / narration" @input="comic.scheduleSave()"></textarea>
                            <div class="relative">
                                <textarea v-model="page.visualPrompt" rows="2" class="input-field !text-[10px] w-full resize-none !py-1 pr-7" placeholder="Visual description of this page" @input="comic.scheduleSave()"></textarea>
                                <button @click="requestDescriptionEdit({ kind: 'page', page })"
                                    class="absolute top-1 right-1 p-1 rounded text-purple-500 hover:text-purple-700 hover:bg-purple-50 dark:hover:bg-purple-900/30 disabled:opacity-40"
                                    :disabled="isEnhancingDesc && descPromptTarget?.kind === 'page'"
                                    :title="page.visualPrompt?.trim() ? 'Edit / enhance this description with AI' : 'Write this description with AI'">
                                    <IconAnimateSpin v-if="isEnhancingDesc && descPromptTarget?.kind === 'page'" class="w-3 h-3 animate-spin" />
                                    <IconSparkles v-else class="w-3 h-3" />
                                </button>
                            </div>

                            <!-- Character chips for this page -->
                            <div v-if="characters.length" class="flex flex-wrap items-center gap-1 pt-0.5">
                                <button v-for="c in characters" :key="c.id" @click="togglePageCharacter(page, c.id)"
                                    class="px-1.5 py-0.5 rounded text-[8px] font-bold uppercase tracking-tight border transition-all"
                                    :class="page.characterIds.includes(c.id)
                                        ? 'bg-indigo-500 text-white border-indigo-500'
                                        : 'bg-transparent text-gray-500 border-gray-300 dark:border-gray-600'">
                                    {{ c.name || 'Character' }}
                                </button>
                                <button @click="onAutoSelectPage(page)" :disabled="autoCastingPageId === page.id"
                                    class="ml-auto px-1.5 py-0.5 rounded text-[8px] font-bold uppercase tracking-tight border border-emerald-300 dark:border-emerald-700 text-emerald-600 hover:bg-emerald-50 dark:hover:bg-emerald-900/30 flex items-center gap-1 disabled:opacity-50"
                                    title="Let the AI pick which cast appears on this page">
                                    <IconAnimateSpin v-if="autoCastingPageId === page.id" class="w-2.5 h-2.5 animate-spin" />
                                    <IconSparkles v-else class="w-2.5 h-2.5" />
                                    Auto
                                </button>
                            </div>

                            <!-- Reference used for each character on this page.
                                 Click a thumbnail to cycle through the character's
                                 available references (auto-picked best by default). -->
                            <div v-if="pageCharacters(page).length" class="space-y-1 pt-0.5">
                                <p class="text-[8px] font-black uppercase tracking-widest text-gray-400">References used</p>
                                <div class="flex flex-wrap gap-1">
                                    <div v-for="c in pageCharacters(page)" :key="'ref-'+c.id"
                                        class="relative w-9 h-9 rounded-md overflow-hidden border-2 border-indigo-300 dark:border-indigo-700 group/ref">
                                        <AuthenticatedImage v-if="comic.resolvePageCharacterRef(page, c)"
                                            :src="`/api/image-studio/images/${comic.resolvePageCharacterRef(page, c)}/thumbnail?size=120`"
                                            class="w-full h-full object-cover cursor-zoom-in"
                                            :title="`${c.name || 'Character'} — click to zoom`"
                                            @click="openImage(comic.resolvePageCharacterRef(page, c))" />
                                        <span v-else class="w-full h-full flex items-center justify-center text-[8px] text-gray-400 bg-gray-100 dark:bg-gray-800">none</span>
                                        <button v-if="comic.resolvePageCharacterRef(page, c)"
                                            @click.stop="cyclePageCharacterRef(page, c)"
                                            class="absolute top-0 right-0 w-3.5 h-3.5 flex items-center justify-center bg-black/60 hover:bg-indigo-600 text-white text-[8px] leading-none"
                                            :title="`${c.name || 'Character'} — cycle reference`">⟳</button>
                                        <span class="absolute bottom-0 inset-x-0 bg-black/60 text-white text-[6px] font-black uppercase tracking-tight leading-none py-0.5 text-center truncate pointer-events-none">
                                            {{ (c.name || 'C').slice(0, 6) }}
                                        </span>
                                    </div>
                                </div>
                            </div>

                            <button @click="generatePage(page)" :disabled="page.status === 'generating' || isGeneratingAny"
                                class="mt-auto btn btn-primary w-full py-1.5 text-[10px] font-black uppercase tracking-wider flex items-center justify-center gap-1.5 !bg-indigo-600 hover:!bg-indigo-700 disabled:opacity-50">
                                <IconAnimateSpin v-if="page.status === 'generating'" class="w-3 h-3 animate-spin" />
                                <IconSparkles v-else class="w-3 h-3" />
                                <span>{{ page.imageId ? 'Redraw' : 'Generate' }}</span>
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        </section>

        <!-- Reference image picker modal -->
        <div v-if="refPickerCharacter" class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4" @click.self="closeRefPicker">
            <div class="bg-white dark:bg-gray-900 rounded-2xl shadow-2xl w-full max-w-3xl max-h-[85vh] flex flex-col overflow-hidden border border-gray-200 dark:border-gray-700">
                <div class="px-4 py-3 border-b border-gray-200 dark:border-gray-800 flex items-center justify-between shrink-0">
                    <h3 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200">Reference Images — {{ refPickerCharacter.name || 'Character' }}</h3>
                    <button @click="closeRefPicker" class="text-gray-400 hover:text-gray-700 text-lg leading-none">×</button>
                </div>
                <div class="grow overflow-y-auto custom-scrollbar p-3">
                    <div v-if="imageStore.isLoading" class="text-center text-xs text-gray-400 py-10">Loading gallery…</div>
                    <div v-else-if="imageStore.images.length === 0" class="text-center text-xs text-gray-400 py-10">Your gallery is empty. Generate characters in the Character Forge first.</div>
                    <div v-else class="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-5 gap-2">
                        <button v-for="img in imageStore.images" :key="img.id" @click="refPickerCharacter && toggleRefImage(refPickerCharacter.id, img.id)"
                            class="relative aspect-square rounded-lg overflow-hidden border-2 transition-all"
                            :class="refPickerCharacter && refPickerCharacter.refImageIds.includes(img.id) ? 'border-indigo-500 ring-2 ring-indigo-300' : 'border-transparent hover:border-gray-300'">
                            <AuthenticatedImage :src="`/api/image-studio/images/${img.id}/thumbnail?size=220`" class="w-full h-full object-cover" />
                            <span v-if="refPickerCharacter && refPickerCharacter.refImageIds.includes(img.id)" class="absolute top-1 right-1 bg-indigo-500 text-white rounded-full w-4 h-4 flex items-center justify-center text-[9px] font-black">✓</span>
                        </button>
                    </div>
                </div>
                <div class="px-4 py-3 border-t border-gray-200 dark:border-gray-800 flex justify-end shrink-0">
                    <button @click="closeRefPicker" class="btn btn-primary px-5 py-2 text-xs font-black uppercase tracking-wider">Done</button>
                </div>
            </div>
        </div>

        <!-- Add Character modal -->
        <div v-if="addCharOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4" @click.self="closeAddCharacter">
            <div class="w-full max-w-lg p-5 space-y-3 max-h-[90vh] overflow-y-auto custom-scrollbar bg-white dark:bg-gray-900 rounded-2xl shadow-2xl border border-gray-200 dark:border-gray-700">
                <div class="flex items-center justify-between">
                    <h3 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200">New Character</h3>
                    <button @click="closeAddCharacter" class="text-gray-400 hover:text-gray-700 text-lg leading-none">✕</button>
                </div>

                <!-- Mode tabs -->
                <div class="flex items-center gap-1 bg-gray-100 dark:bg-gray-800 p-1 rounded-xl">
                    <button @click="addCharMode = 'generate'"
                        class="flex-1 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-wider transition-all"
                        :class="addCharMode === 'generate' ? 'bg-white dark:bg-gray-700 shadow-sm text-purple-600 dark:text-purple-300' : 'text-gray-500'">
                        ✨ Generate
                    </button>
                    <button @click="addCharMode = 'bind'; if (!characterStore.projects.length) characterStore.fetchProjects();"
                        class="flex-1 py-1.5 rounded-lg text-[10px] font-black uppercase tracking-wider transition-all"
                        :class="addCharMode === 'bind' ? 'bg-white dark:bg-gray-700 shadow-sm text-purple-600 dark:text-purple-300' : 'text-gray-500'">
                        🔗 Bind existing
                    </button>
                </div>

                <!-- Generate new character -->
                <div v-if="addCharMode === 'generate'" class="space-y-3">
                    <div class="space-y-2">
                        <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Name</label>
                        <input v-model="newChar.name" type="text" class="input-field !text-xs w-full" placeholder="Character name (optional — leave blank to let the AI name it conceptually)" />
                        <div class="flex items-center justify-between">
                            <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Description (required)</label>
                            <button @click="enhanceDescription" :disabled="isEnhancingDesc"
                                class="text-[9px] font-bold text-purple-500 uppercase hover:underline flex items-center gap-1 disabled:opacity-50"
                                :title="newChar.description.trim() ? 'Enhance the description with AI' : 'Generate a description with AI'">
                                <IconAnimateSpin v-if="isEnhancingDesc" class="w-3 h-3 animate-spin" />
                                <IconSparkles v-else class="w-3 h-3" />
                                {{ newChar.description.trim() ? 'Enhance with AI' : 'Write with AI' }}
                            </button>
                        </div>
                        <textarea v-model="newChar.description" rows="4" class="input-field !text-xs w-full resize-none" placeholder="Appearance / personality — write it yourself or let the AI write/enhance it. Required before generating assets."></textarea>
                    </div>
                    <div class="grid grid-cols-2 gap-2">
                        <div class="space-y-1">
                            <label class="text-[9px] font-black text-gray-400 uppercase tracking-widest block">Style</label>
                            <select v-model="newChar.style" class="input-field !text-xs w-full">
                                <option v-for="s in charStyles" :key="s.id" :value="s.id">{{ s.label }}</option>
                            </select>
                        </div>
                        <div class="space-y-1 flex flex-col justify-end">
                            <label class="flex items-center gap-1.5 text-[10px] text-gray-600 dark:text-gray-300 cursor-pointer select-none">
                                <input v-model="newChar.autoGenerate" type="checkbox" class="accent-purple-600" />
                                Generate assets now
                            </label>
                        </div>
                    </div>
                    <p class="text-[9px] text-gray-400 leading-snug">
                        When enabled, the AI draws a <strong>close-up</strong>, then a <strong>full-body</strong> from it, then a <strong>3D reference</strong> from that — all saved into a new Character Studio folder and imported into this cast.
                    </p>
                    <div class="flex items-center justify-end gap-2 pt-1">
                        <button @click="closeAddCharacter" class="btn btn-secondary px-4 py-2 text-[10px] font-bold uppercase">Cancel</button>
                        <button @click="submitGenerateCharacter" :disabled="!canSubmitGenerate || isCreatingCharacter"
                            class="btn btn-primary px-5 py-2 text-[10px] font-black uppercase tracking-wider !bg-purple-600 hover:!bg-purple-700 disabled:opacity-50 flex items-center gap-1.5">
                            <IconAnimateSpin v-if="isCreatingCharacter" class="w-3 h-3 animate-spin" />
                            <span>{{ isCreatingCharacter ? createStatus : 'Create Character' }}</span>
                        </button>
                    </div>
                </div>

                <!-- Bind existing character folder -->
                <div v-else class="space-y-3">
                    <div v-if="characterStore.isLoadingProjects" class="text-center text-xs text-gray-400 py-8">Loading characters…</div>
                    <div v-else-if="characterStore.projects.length === 0" class="text-center text-xs text-gray-400 py-8">
                        No character folders yet. Create one with the <strong>Generate</strong> tab, or build one in the Character Studio.
                    </div>
                    <div v-else class="grid grid-cols-2 gap-2 max-h-72 overflow-y-auto custom-scrollbar">
                        <button v-for="cp in characterStore.projects" :key="cp.id" @click="toggleImportSelection(cp.id)"
                            class="p-2.5 rounded-xl border-2 text-left transition-all"
                            :class="importSelection.has(cp.id) ? 'border-purple-500 bg-purple-50 dark:bg-purple-900/30 ring-2 ring-purple-300' : 'border-gray-200 dark:border-gray-700 hover:border-purple-300'">
                            <div class="flex items-center gap-1.5">
                                <span class="text-sm">🎭</span>
                                <span class="text-xs font-bold text-gray-800 dark:text-gray-100 truncate">{{ cp.title }}</span>
                            </div>
                            <p class="text-[9px] text-gray-400 mt-0.5">{{ cp.asset_count || 0 }} asset{{ (cp.asset_count || 0) === 1 ? '' : 's' }}</p>
                        </button>
                    </div>
                    <div class="flex items-center justify-end gap-2 pt-1">
                        <button @click="closeAddCharacter" class="btn btn-secondary px-4 py-2 text-[10px] font-bold uppercase">Cancel</button>
                        <button @click="submitBindCharacters" :disabled="importSelection.size === 0"
                            class="btn btn-primary px-5 py-2 text-[10px] font-black uppercase tracking-wider !bg-purple-600 hover:!bg-purple-700 disabled:opacity-50">
                            Bind {{ importSelection.size || '' }}
                        </button>
                    </div>
                </div>
            </div>
        </div>


        <!-- Reference picker lives inside the project container too -->
        </div>

        <!-- Description enhance/edit instruction modal -->
        <div v-if="descPromptOpen" class="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 backdrop-blur-sm p-4" @click.self="closeDescPrompt">
            <div class="w-full max-w-md p-5 space-y-3 bg-white dark:bg-gray-900 rounded-2xl shadow-2xl border border-gray-200 dark:border-gray-700">
                <div class="flex items-center justify-between">
                    <h3 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200 flex items-center gap-1.5">
                        <IconSparkles class="w-3.5 h-3.5 text-purple-500" /> Edit description with AI
                    </h3>
                    <button @click="closeDescPrompt" class="text-gray-400 hover:text-gray-700 text-lg leading-none">×</button>
                </div>
                <p class="text-[10px] text-gray-500 dark:text-gray-400">
                    The description already has text. Tell the AI how to rewrite it — or keep the default to simply enhance it.
                </p>
                <textarea v-model="descPromptInstruction" rows="3" class="input-field !text-xs w-full resize-none"
                    :placeholder="DESC_PROMPT_DEFAULT"
                    @keydown.ctrl.enter="confirmDescPrompt(true)" @keydown.meta.enter="confirmDescPrompt(true)"></textarea>
                <div class="flex items-center justify-end gap-2 pt-1">
                    <button @click="closeDescPrompt" class="btn btn-secondary px-4 py-2 text-[10px] font-bold uppercase">Cancel</button>
                    <button @click="confirmDescPrompt(true)" :disabled="descPromptBusy"
                        class="btn btn-primary px-4 py-2 text-[10px] font-black uppercase tracking-wider !bg-purple-600 hover:!bg-purple-700 disabled:opacity-50 flex items-center gap-1.5">
                        <IconAnimateSpin v-if="descPromptBusy" class="w-3 h-3 animate-spin" />
                        Rewrite
                    </button>
                </div>
            </div>
        </div>

        <!-- Unified Studio Companion -->
        <StudioCompanionOverlay
            :open="companionOpen"
            profile="comic"
            :discussion-id="activeProjectId"
            :project-title="book?.title || ''"
            @update:open="companionOpen = $event"
        />

        <!-- Build Book modal -->
        <div v-if="buildBookOpen" class="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 backdrop-blur-sm p-4" @click.self="buildBookOpen = false">
            <div class="w-full max-w-md p-5 space-y-4 bg-white dark:bg-gray-900 rounded-2xl shadow-2xl border border-gray-200 dark:border-gray-700">
                <div class="flex items-center justify-between">
                    <h3 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200 flex items-center gap-1.5">
                        <IconSparkles class="w-3.5 h-3.5 text-indigo-500" /> Build Book
                    </h3>
                    <button @click="buildBookOpen = false" class="text-gray-400 hover:text-gray-700 text-lg leading-none">×</button>
                </div>
                <p class="text-[10px] text-gray-500 dark:text-gray-400">
                    Assemble all {{ generatedCount }} generated page{{ generatedCount === 1 ? '' : 's' }}<span v-if="coverCount"> + {{ coverCount }} cover{{ coverCount === 1 ? '' : 's' }}</span> into a downloadable book.
                </p>
                <label class="flex items-center gap-2 text-[11px] text-gray-600 dark:text-gray-300">
                    <input type="checkbox" v-model="buildIncludeCovers" class="shrink-0" />
                    Include cover pages
                </label>
                <div class="grid grid-cols-2 gap-2">
                    <button v-for="f in bookFormats" :key="f.id" @click="doBuildBook(f.id)" :disabled="buildingBook"
                        class="flex flex-col items-start gap-1 p-3 rounded-xl border-2 border-gray-200 dark:border-gray-700 hover:border-indigo-400 dark:hover:border-indigo-600 hover:bg-indigo-50/50 dark:hover:bg-indigo-950/30 transition-all text-left disabled:opacity-50">
                        <span class="text-[11px] font-black uppercase tracking-wider text-gray-700 dark:text-gray-200">{{ f.label }}</span>
                        <span class="text-[9px] text-gray-400 leading-snug">{{ f.desc }}</span>
                    </button>
                </div>
                <div v-if="buildingBook" class="flex items-center gap-2 text-[11px] text-indigo-500 font-bold">
                    <IconAnimateSpin class="w-3.5 h-3.5 animate-spin" /> Building your book…
                </div>
            </div>
        </div>
    </div>
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useComicStore } from '../../stores/comic';
import { useCharacterStore } from '../../stores/character';
import { useImageStore } from '../../stores/images';
import { useUiStore } from '../../stores/ui';
import apiClient from '../../services/api';
import AuthenticatedImage from '../ui/AuthenticatedImage.vue';
import StudioCompanionOverlay from './StudioCompanionOverlay.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconArrowDownTray from '../../assets/icons/IconArrowDownTray.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconChevronUp from '../../assets/icons/IconChevronUp.vue';
import IconChevronDown from '../../assets/icons/IconChevronDown.vue';

const comic = useComicStore();
const characterStore = useCharacterStore();
const imageStore = useImageStore();
const uiStore = useUiStore();

const { book, characters, pages, script, isGeneratingStory, isWritingScript, isSplittingScript, activeProjectId, isLoadingProject } = storeToRefs(comic);

const styles = [
    { id: 'comic',     label: 'Western Comic' },
    { id: 'manga',     label: 'Manga' },
    { id: 'noir',      label: 'Noir' },
    { id: 'watercolor',label: 'Watercolor' },
    { id: 'pixelart',  label: 'Pixel Art' },
    { id: 'retro',     label: 'Retro Pulp' },
];

// Panel-layout presets (mirror the backend _PANEL_LAYOUTS keys).
const panelLayouts = [
    { id: 'auto',         label: 'Auto (recommended)' },
    { id: 'grid_2x2',     label: 'Grid 2×2' },
    { id: 'grid_2x3',     label: 'Grid 2×3' },
    { id: 'grid_3x2',     label: 'Grid 3×2' },
    { id: 'strip_3',      label: 'Strip (3)' },
    { id: 'splash',       label: 'Splash (1)' },
    { id: 'splash_inset', label: 'Splash + insets' },
    { id: 'staggered',    label: 'Staggered' },
];

const comicStyleOpen = ref(false);

// Build-book modal state.
const buildBookOpen = ref(false);
const companionOpen = ref(false);
const buildingBook = ref(false);
const buildIncludeCovers = ref(true);
const bookFormats = [
    { id: 'pdf',  label: 'PDF',  desc: 'Single document, print & share.' },
    { id: 'cbz',  label: 'CBZ',  desc: 'Comic archive for e-readers.' },
    { id: 'zip',  label: 'ZIP',  desc: 'Ordered page images.' },
    { id: 'html', label: 'HTML', desc: 'Self-contained web flipbook.' },
];
const coverCount = computed(() => pages.value.filter(p => p.isCover && p.imageId).length);

function openBuildBook() {
    if (!generatedCount.value) return;
    buildBookOpen.value = true;
}
async function doBuildBook(format) {
    if (buildingBook.value) return;
    buildingBook.value = true;
    try {
        await comic.buildBook(format, buildIncludeCovers.value);
        buildBookOpen.value = false;
    } finally {
        buildingBook.value = false;
    }
}

const premise = ref('');
const tone = ref(book.value.tone || '');
const pageCount = ref(6);

const generatedCount = computed(() => pages.value.filter(p => p.imageId).length);
const isGeneratingAny = computed(
    () => isGeneratingStory.value || pages.value.some(p => p.status === 'generating')
);

// Open the global zoom/pan image viewer for a given image id.
// `ids` is the sibling list so the user can navigate between related images.
function openImage(imageId, ids = null) {
    if (!imageId) return;
    const list = Array.isArray(ids) && ids.length ? ids : [imageId];
    const imageList = list.map(id => ({
        id,
        src: `/api/image-studio/images/${id}/file`,
        thumbnail: `/api/image-studio/images/${id}/thumbnail?size=256`,
    }));
    const startIndex = Math.max(0, list.indexOf(imageId));
    uiStore.openImageViewer({ imageList, startIndex });
}

const scriptWordCount = computed(() => {
    const t = (script.value || '').trim();
    return t ? t.split(/\s+/).length : 0;
});

function onWriteScript() {
    book.value.tone = tone.value;
    comic.writeScriptWithAI(premise.value, tone.value, pageCount.value, 'en');
}

function onSplitScript() {
    comic.splitScriptIntoPages(pageCount.value, 'en');
}

// ── Add Character modal ──
const addCharOpen = ref(false);
const addCharMode = ref('generate'); // 'generate' | 'bind'
const newChar = ref({ name: '', description: '', style: '', autoGenerate: true });
const isEnhancingDesc = ref(false);
const isCreatingCharacter = ref(false);
const createStatus = ref('Working…');

// Description enhance/edit prompt modal.
// Opened when the user asks the AI to write/enhance a description that already
// has text. `target` tells the modal which description to rewrite:
//   { kind: 'new' }            -> the New Character modal's description
//   { kind: 'cast', char }     -> a story cast member's description
//   { kind: 'page', page }     -> a page's visual (image) description
const descPromptOpen = ref(false);
const descPromptTarget = ref(null);
const descPromptInstruction = ref('');
const descPromptBusy = ref(false);

const DESC_PROMPT_DEFAULT = 'Enhance and enrich this, keeping every existing fact.';

function _readTargetText(target) {
    if (!target) return '';
    if (target.kind === 'new') return (newChar.value.description || '').trim();
    if (target.kind === 'cast') return (target.char?.description || '').trim();
    if (target.kind === 'page') return (target.page?.visualPrompt || '').trim();
    return '';
}

function _writeTargetText(target, text) {
    if (!target || !text) return;
    if (target.kind === 'new') {
        newChar.value.description = text;
    } else if (target.kind === 'cast') {
        target.char.description = text;
        comic.persistCharacters();
    } else if (target.kind === 'page') {
        target.page.visualPrompt = text;
        comic.scheduleSave();
    }
}

function _targetMeta(target) {
    if (!target) return { name: '', style: '' };
    if (target.kind === 'new') return { name: newChar.value.name || '', style: newChar.value.style || book.value.style };
    if (target.kind === 'cast') return { name: target.char?.name || '', style: book.value.style };
    if (target.kind === 'page') return { name: target.page?.title || '', style: book.value.style };
    return { name: '', style: book.value.style };
}

// Entry point used by all enhance/edit buttons. If there is already text, ask
// the user for an instruction (defaulting to "enhance"); otherwise generate
// immediately from scratch.
function requestDescriptionEdit(target) {
    if (!target) return;
    if (!_readTargetText(target)) {
        return runDescriptionEdit(target, '');
    }
    descPromptTarget.value = target;
    descPromptInstruction.value = DESC_PROMPT_DEFAULT;
    descPromptOpen.value = true;
}

function closeDescPrompt() {
    descPromptOpen.value = false;
    descPromptTarget.value = null;
    descPromptInstruction.value = '';
}

async function confirmDescPrompt(useInstruction = true) {
    const target = descPromptTarget.value;
    const instruction = useInstruction ? descPromptInstruction.value.trim() : '';
    closeDescPrompt();
    if (!target) return;
    await runDescriptionEdit(target, instruction);
}

async function runDescriptionEdit(target, instruction) {
    descPromptBusy.value = true;
    const isCast = target.kind === 'cast' && target.char;
    if (isCast) enhancingCharId.value = target.char.id;
    else isEnhancingDesc.value = true;
    try {
        const meta = _targetMeta(target);
        const text = await comic.generateCharacterDescription({
            name: meta.name,
            description: _readTargetText(target),
            style: meta.style,
            instruction,
        });
        if (text) _writeTargetText(target, text);
    } finally {
        descPromptBusy.value = false;
        isEnhancingDesc.value = false;
        enhancingCharId.value = null;
    }
}

const charStyles = [
    { id: 'painterly', label: 'Painterly' },
    { id: 'comic',     label: 'Comic' },
    { id: 'anime',     label: 'Anime' },
    { id: 'realistic', label: 'Realistic' },
    { id: 'pixelart',  label: 'Pixel Art' },
    { id: '3d',        label: '3D / CGI' },
];

const canSubmitGenerate = computed(
    () => !!(newChar.value.name.trim() || newChar.value.description.trim()) && !!newChar.value.description.trim()
);

const validCharStyles = charStyles.map(s => s.id);

function openAddCharacter(mode = 'generate') {
    newChar.value = {
        name: '',
        description: '',
        style: validCharStyles.includes(book.value.style) ? book.value.style : 'comic',
        autoGenerate: true,
    };
    addCharMode.value = mode === 'bind' ? 'bind' : 'generate';
    importSelection.value = new Set();
    addCharOpen.value = true;
    if (!characterStore.projects.length) characterStore.fetchProjects();
}
function closeAddCharacter() {
    if (isCreatingCharacter.value) return;
    addCharOpen.value = false;
}

function enhanceDescription() {
    requestDescriptionEdit({ kind: 'new' });
}

// Generate one image for a character folder slot, conditioned on an optional
// reference image id. Returns the new image id (or null). We use the records
// returned by generateImage() directly because discussion-scoped images are
// filtered out of the global gallery, so polling imageStore.images would miss
// them.
async function _genSlotImage({ characterFolderId, prompt, styleWord, refImageId }) {
    const records = await imageStore.generateImage({
        prompt: `${styleWord}, ${prompt}`,
        negative_prompt: 'blurry, deformed anatomy, inconsistent character, extra limbs, bad proportions, low quality',
        model: null,
        size: '1024x1024',
        n: 1,
        discussion_id: characterFolderId,
        ...(refImageId ? { reference_image_ids: [refImageId], reference_strength: 0.7 } : {}),
    });
    return (records && records[0]?.id) || null;
}

const _STYLE_WORDS = {
    painterly: 'digital painting, expressive brushwork, rich painterly shading',
    comic: 'comic book illustration, bold black ink linework, flat vibrant colors, halftone shading',
    anime: 'anime illustration, crisp cel-shading, expressive eyes, clean lineart',
    realistic: 'photorealistic, ultra-detailed, natural lighting, lifelike textures',
    pixelart: 'pixel art, retro 16-bit aesthetic, limited color palette',
    '3d': 'polished 3D render, CGI quality, PBR materials, raytraced lighting',
};

// Create a Character Studio folder for a character and (optionally) generate its
// asset chain: close-up -> full-body (conditioned on close-up) -> 3D reference
// (conditioned on full-body). Returns the folder id. Asset generation is
// best-effort; a failure still returns a valid (asset-less) folder.
async function _buildCharacterFolder({ name, description, style = 'comic', generateAssets = true, onStatus }) {
    const styleWord = _STYLE_WORDS[style] || 'digital painting, illustration masterpiece';
    const folder = await characterStore.createProject(name);
    if (!folder?.id) throw new Error('Could not create the character folder.');
    const folderId = folder.id;

    await apiClient.put(`/api/character-studio/projects/${folderId}/state`, {
        title: name,
        settings: { name, description, style },
    });

    if (generateAssets) {
        const base = `${styleWord}, ${name}, ${description}`;
        try {
            onStatus?.('Drawing close-up…');
            const closeupId = await _genSlotImage({
                characterFolderId: folderId, styleWord,
                prompt: `${base}, close-up head-and-shoulders portrait, centered composition, soft studio lighting, simple background, highly detailed face`,
            });
            if (closeupId) await characterStore.assignSlotBatchTo(folderId, 'closeup', [closeupId]);

            onStatus?.('Drawing full body…');
            const fullbodyId = await _genSlotImage({
                characterFolderId: folderId, styleWord, refImageId: closeupId,
                prompt: `${base}, full-body standing reference, A-pose, entire body head to feet, clean solid background, consistent with the reference`,
            });
            if (fullbodyId) await characterStore.assignSlotBatchTo(folderId, 'fullbody', [fullbodyId]);

            onStatus?.('Drawing 3D reference…');
            const asset3dId = await _genSlotImage({
                characterFolderId: folderId, styleWord, refImageId: fullbodyId || closeupId,
                prompt: `${base}, full 3D character model reference sheet, front + side + back views, technical illustration, uniform lighting`,
            });
            if (asset3dId) await characterStore.assignSlotBatchTo(folderId, 'asset3d', [asset3dId]);
        } catch (genErr) {
            console.warn('Asset generation failed; folder created without assets:', genErr);
            uiStore.addNotification('Character folder created, but asset generation failed.', 'warning', 4000);
        }
    }
    return folderId;
}

async function submitGenerateCharacter() {
    const description = (newChar.value.description || '').trim();
    if (!description) return;
    const name = (newChar.value.name || '').trim() || 'New Character';
    isCreatingCharacter.value = true;
    try {
        createStatus.value = 'Creating folder…';
        const folderId = await _buildCharacterFolder({
            name, description, style: newChar.value.style,
            generateAssets: newChar.value.autoGenerate,
            onStatus: (s) => { createStatus.value = s; },
        });
        createStatus.value = 'Importing…';
        await comic.importCharacters([folderId]);
        uiStore.addNotification(`Character "${name}" created${newChar.value.autoGenerate ? ' with assets' : ''}.`, 'success');
        isCreatingCharacter.value = false;
        addCharOpen.value = false;
    } catch (e) {
        console.warn('Character creation failed:', e);
        uiStore.addNotification(e?.message || 'Character creation failed.', 'error');
        isCreatingCharacter.value = false;
    }
}

// Promote a bare cast character (e.g. one auto-created from the script with no
// folder yet) into a real Character Studio folder with generated assets, then
// re-import so the cast entry gains its references.
const promotingCharacterId = ref(null);
async function promoteCastCharacter(c) {
    const description = (c.description || '').trim();
    if (!description) {
        uiStore.addNotification('Add a description to this character first (use the description field).', 'warning');
        return;
    }
    promotingCharacterId.value = c.id;
    try {
        const folderId = await _buildCharacterFolder({
            name: c.name || 'Character',
            description,
            style: charStyles.some(s => s.id === book.value.style) ? book.value.style : 'comic',
            generateAssets: true,
        });
        await comic.importCharacters([folderId]);
        uiStore.addNotification(`"${c.name}" now has a Character Studio folder.`, 'success');
    } catch (e) {
        console.warn('Promote failed:', e);
        uiStore.addNotification(e?.message || 'Could not create the character folder.', 'error');
    } finally {
        promotingCharacterId.value = null;
    }
}

// Offer LLM description help for a cast character that lacks one.
const enhancingCharId = ref(null);
function enhanceCastDescription(c) {
    requestDescriptionEdit({ kind: 'cast', char: c });
}

async function submitBindCharacters() {
    const ids = [...importSelection.value];
    if (!ids.length) return;
    await comic.importCharacters(ids);
    closeAddCharacter();
}

function addPage() {
    comic.addPage();
}

function movePage(id, dir) { comic.movePage(id, dir); }
function removePage(id) { comic.removePage(id); }
function toggleCharacterEnabled(id) { comic.toggleCharacterEnabled(id); }
function toggleRefImage(cid, rid) { comic.toggleRefImage(cid, rid); }

function togglePageCharacter(page, cid) {
    const idx = page.characterIds.indexOf(cid);
    if (idx === -1) page.characterIds.push(cid);
    else page.characterIds.splice(idx, 1);
    comic.scheduleSave();
}

// Characters that actually appear on a page (enabled only), resolved to objects.
function pageCharacters(page) {
    return page.characterIds
        .map(cid => characters.value.find(c => c.id === cid))
        .filter(c => c && c.enabled);
}

// Cycle the reference image used for a character on this page through all of
// its available slot/assets refs, wrapping back to auto (null) at the end.
function cyclePageCharacterRef(page, character) {
    const refs = comic.availableRefsForCharacter(character);
    if (refs.length <= 1) return;
    const current = comic.resolvePageCharacterRef(page, character);
    const idx = refs.findIndex(r => r.imageId === current);
    const next = refs[(idx + 1) % refs.length];
    comic.setPageCharacterRef(page, character, next?.imageId || null);
}

async function generatePage(page) {
    await comic.generatePage(page);
}

async function onGenerateAll() {
    // Ensure every page has the right cast before drawing, so the composer
    // attaches the correct character references per page.
    await comic.autoSelectCast();
    await comic.generateAllPages();
}

async function onAutoSelectAll() {
    await comic.autoSelectCast();
}

const autoCastingPageId = ref(null);
async function onAutoSelectPage(page) {
    if (!page || autoCastingPageId.value) return;
    autoCastingPageId.value = page.id;
    try {
        await comic.autoSelectCast(page);
    } finally {
        autoCastingPageId.value = null;
    }
}

// ── Reference picker ──
const refPickerCharacter = ref(null);
function openRefPicker(character) {
    refPickerCharacter.value = character;
    if (!imageStore.images.length) imageStore.fetchImages();
}
function closeRefPicker() { refPickerCharacter.value = null; }

// ── Character binding selection (used by the Add-Character "Bind" tab) ──
const importSelection = ref(new Set());

function toggleImportSelection(id) {
    const s = new Set(importSelection.value);
    if (s.has(id)) s.delete(id); else s.add(id);
    importSelection.value = s;
}

// ── Export ──
async function downloadBook() {
    const ids = pages.value.filter(p => p.imageId).map(p => p.imageId);
    if (!ids.length) return;
    await imageStore.downloadBatch(ids);
}

// ── Project synchronization ──
// The sidebar project list owns `activeProjectId`; whenever it changes we load
// the project bundle (book meta, pages, characters) from the server.
watch(activeProjectId, (id) => {
    if (id) comic.loadProject(id);
});

onMounted(() => {
    if (!imageStore.images.length) imageStore.fetchImages();
    if (activeProjectId.value) comic.loadProject(activeProjectId.value);
});
</script>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>

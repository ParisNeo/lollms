
<template>
    <!-- Header portals mirror the Image Studio pattern -->
    <Teleport to="#global-header-title-target" v-if="hasHeaderTarget">
        <div class="flex items-center gap-2 pointer-events-auto bg-bg-card/80 px-3 py-1.5 rounded-xl border border-border-main backdrop-blur-md transition-all shadow-inner">
            <div class="flex flex-col min-w-0">
                <span class="text-[9px] font-black uppercase tracking-widest text-primary leading-none">Video Studio</span>
                <h2 class="font-bold text-text-main text-xs truncate max-w-[220px]">
                    {{ activeProject?.title || 'No project selected' }}
                </h2>
            </div>
        </div>
    </Teleport>

    <Teleport to="#global-header-actions-target" v-if="hasHeaderTarget">
        <div class="flex items-center gap-2 pointer-events-auto">
            <button @click="refresh" class="btn-icon p-1.5 text-text-dim hover:text-primary" title="Refresh">
                <IconRefresh class="w-4 h-4" :class="{ 'animate-spin': isLoading }" />
            </button>
            <button @click="newProject" class="btn btn-secondary px-3 py-2 text-xs font-bold flex items-center gap-1">
                <IconPlus class="w-4 h-4" />
                <span class="hidden sm:inline">New Project</span>
            </button>
        </div>
    </Teleport>

    <div class="nle h-full flex flex-col overflow-hidden bg-bg-app">
        <!-- No TTV notice -->
        <div v-if="!capabilities.ttv_available" class="p-6">
            <div class="max-w-xl mx-auto text-center p-8 rounded-2xl bg-bg-card border border-border-main shadow-sm">
                <IconVideoCamera class="w-12 h-12 mx-auto mb-4 text-text-dim" />
                <h2 class="text-lg font-bold text-text-main mb-2">Text-to-Video is not configured</h2>
                <p class="text-sm text-text-dim">
                    Ask your administrator to activate a Text-to-Video (TTV) binding (e.g. <code class="text-xs bg-bg-hover px-1 py-0.5 rounded">vllm_omni</code>) before creating video projects.
                </p>
            </div>
        </div>

        <div v-else class="grow min-h-0 flex overflow-hidden relative">
            <!-- â•â• Mobile drawer backdrop â•â• -->
            <div v-if="showMobileSidebar" @click="showMobileSidebar = false" class="absolute inset-0 bg-black/50 z-20 lg:hidden backdrop-blur-sm"></div>

            <!-- â•â• LEFT: PROJECT BIN + INSPECTOR â•â• -->
            <aside
                class="nle-panel absolute inset-y-0 left-0 z-30 w-[340px] shrink-0 transform transition-transform duration-300 ease-in-out lg:relative lg:translate-x-0 flex flex-col shadow-2xl"
                :class="showMobileSidebar ? 'translate-x-0' : '-translate-x-full'"
            >
                <!-- Panel tab bar -->
                <div class="nle-tabbar shrink-0">
                    <button @click="showMobileSidebar = false" class="lg:hidden mr-1 p-1 hover:bg-bg-hover rounded">
                        <IconXMark class="w-4 h-4 text-text-dim" />
                    </button>
                    <button
                        v-for="tab in LEFT_TABS"
                        :key="tab.id"
                        @click="selectLeftTab(tab.id)"
                        class="nle-tab nle-tab--btn"
                        :class="leftTab === tab.id ? 'nle-tab--active' : ''"
                    >
                        {{ tab.label }}
                        <span v-if="tab.count" class="nle-tab-count">{{ tab.count }}</span>
                    </button>
                </div>

                <div v-if="!activeProject" class="grow flex items-center justify-center p-6 text-center text-xs text-text-dim">
                    Select a project from the sidebar to edit its settings.
                </div>

                <!-- â”€â”€ EFFECTS CONTROLS TAB â”€â”€ -->
                <div v-else-if="leftTab === 'effects'" class="grow min-h-0 overflow-y-auto nle-scroll p-3 space-y-4">
                    <!-- â”€â”€ PROJECT â”€â”€ -->
                    <section>
                        <p class="nle-section-title">Project</p>
                        <div class="space-y-2">
                            <div>
                                <label class="nle-label">Title</label>
                                <input v-model="edit.title" @change="saveProject" class="input-field w-full text-sm" />
                            </div>
                            <div>
                                <label class="nle-label">Source Type</label>
                                <div class="grid grid-cols-3 gap-1">
                                    <button
                                        v-for="mode in sourceModes"
                                        :key="mode.value"
                                        @click="changeSourceType(mode.value)"
                                        class="nle-seg"
                                        :class="edit.source_type === mode.value ? 'nle-seg--active' : ''"
                                    >
                                        {{ mode.label }}
                                    </button>
                                </div>
                            </div>
                        </div>
                    </section>

                    <!-- â”€â”€ PROMPT â”€â”€ -->
                    <section>
                        <div class="flex items-center justify-between mb-1">
                            <p class="nle-section-title !mb-0">Prompt</p>
                            <button
                                @click="edit.prompt = ''; saveProject()"
                                class="text-[9px] font-bold text-text-dim hover:text-red-500 px-1.5 py-0.5 rounded transition-colors uppercase"
                            >
                                Clear
                            </button>
                        </div>
                        <textarea
                            v-model="edit.prompt"
                            @change="saveProject"
                            rows="5"
                            class="input-field w-full text-sm resize-none"
                            placeholder="Describe the video action, camera movement, mood..."
                        ></textarea>
                        <label class="nle-label mt-2">Negative Prompt</label>
                        <textarea
                            v-model="edit.negative_prompt"
                            @change="saveProject"
                            rows="2"
                            class="input-field w-full text-xs resize-none"
                            placeholder="blurry, distorted, low quality..."
                        ></textarea>
                    </section>

                    <!-- â”€â”€ SEQUENCE â”€â”€ -->
                    <section>
                        <p class="nle-section-title">Sequence</p>
                        <div class="space-y-2">
                            <div>
                                <label class="nle-label">Format</label>
                                <select v-model="selectedResolution" class="input-field w-full text-xs font-mono">
                                    <option v-for="preset in RESOLUTION_PRESETS" :key="preset.value" :value="preset.value">
                                        {{ preset.label }}
                                    </option>
                                    <option value="custom">Custom sizeâ‹¯</option>
                                </select>
                            </div>
                            <div v-if="selectedResolution === 'custom'" class="grid grid-cols-2 gap-2">
                                <div>
                                    <label class="nle-label">Width</label>
                                    <input v-model.number="edit.width" @change="saveProject" type="number" min="64" max="1920" class="input-field w-full text-xs font-mono" />
                                </div>
                                <div>
                                    <label class="nle-label">Height</label>
                                    <input v-model.number="edit.height" @change="saveProject" type="number" min="64" max="1080" class="input-field w-full text-xs font-mono" />
                                </div>
                            </div>

                            <div class="grid grid-cols-4 gap-2">
                                <div>
                                    <label class="nle-label">Frames</label>
                                    <input v-model.number="edit.num_frames" @change="saveProject" type="number" min="8" max="240" class="input-field w-full text-xs font-mono" />
                                </div>
                                <div>
                                    <label class="nle-label">FPS</label>
                                    <input v-model.number="edit.fps" @change="saveProject" type="number" min="1" max="60" class="input-field w-full text-xs font-mono" />
                                </div>
                                <div>
                                    <label class="nle-label">Steps</label>
                                    <input v-model.number="edit.num_inference_steps" @change="saveProject" type="number" class="input-field w-full text-xs font-mono" placeholder="auto" />
                                </div>
                                <div>
                                    <label class="nle-label">Seed</label>
                                    <input v-model.number="edit.seed" @change="saveProject" type="number" class="input-field w-full text-xs font-mono" placeholder="rnd" />
                                </div>
                            </div>

                            <div>
                                <label class="nle-label">Guidance Scale</label>
                                <input v-model.number="edit.guidance_scale" @change="saveProject" type="number" step="0.1" class="input-field w-full text-xs" placeholder="model default" />
                            </div>
                        </div>
                    </section>

                    <!-- â”€â”€ ANCHOR FRAMES â”€â”€ -->
                    <section v-if="edit.source_type !== 't2v'">
                        <p class="nle-section-title">Anchor Frames</p>
                        <div class="space-y-3">
                            <div>
                                <label class="nle-label">First Frame</label>
                                <div class="flex items-center gap-2">
                                    <label class="btn btn-secondary btn-sm cursor-pointer">
                                        <IconArrowUpTray class="w-3 h-3" />
                                        <span>Upload</span>
                                        <input type="file" accept="image/*" @change="onUploadFirst" class="hidden" />
                                    </label>
                                    <button
                                        v-if="capabilities.tti_available"
                                        @click="openTtiModal('first')"
                                        class="btn btn-secondary btn-sm"
                                    >
                                        <IconSparkles class="w-3 h-3" />
                                        <span>Generate</span>
                                    </button>
                                </div>
                                <div v-if="firstImageBlobUrl" class="mt-2 rounded-md overflow-hidden border border-border-main bg-bg-app">
                                    <img :src="firstImageBlobUrl" alt="First frame" class="w-full max-h-40 object-contain" />
                                </div>
                            </div>

                            <div v-if="edit.source_type === 'flf'">
                                <label class="nle-label">Last Frame</label>
                                <div class="flex items-center gap-2">
                                    <label class="btn btn-secondary btn-sm cursor-pointer">
                                        <IconArrowUpTray class="w-3 h-3" />
                                        <span>Upload</span>
                                        <input type="file" accept="image/*" @change="onUploadLast" class="hidden" />
                                    </label>
                                    <button
                                        v-if="capabilities.tti_available"
                                        @click="openTtiModal('last')"
                                        class="btn btn-secondary btn-sm"
                                    >
                                        <IconSparkles class="w-3 h-3" />
                                        <span>Generate</span>
                                    </button>
                                </div>
                                <div v-if="lastImageBlobUrl" class="mt-2 rounded-md overflow-hidden border border-border-main bg-bg-app">
                                    <img :src="lastImageBlobUrl" alt="Last frame" class="w-full max-h-40 object-contain" />
                                </div>
                            </div>
                        </div>
                    </section>

                </div>

                <!-- â”€â”€ IMAGES BIN TAB â”€â”€ -->
                <div v-else-if="leftTab === 'images'" class="grow min-h-0 flex flex-col">
                    <div class="flex items-center justify-between gap-2 px-3 py-2 border-b border-border-main shrink-0">
                        <p class="nle-section-title !mb-0">Project Images ({{ imageLibrary.length }})</p>
                        <label class="btn btn-secondary btn-sm cursor-pointer">
                            <IconPlus class="w-3 h-3" />
                            <span>Add</span>
                            <input type="file" accept="image/*" multiple @change="onAddLibraryImages" class="hidden" />
                        </label>
                    </div>

                    <div class="grow min-h-0 overflow-y-auto nle-scroll p-3">
                        <p v-if="imageLibrary.length === 0" class="text-[10px] text-text-dim italic py-6 text-center">
                            No images yet. Add reference frames or photos here.
                        </p>
                        <div v-else class="grid grid-cols-3 gap-1.5">
                            <div
                                v-for="im in imageLibrary"
                                :key="im.id"
                                class="group relative aspect-square rounded-md overflow-hidden border border-border-main bg-bg-app"
                            >
                                <img
                                    v-if="imageBlobs[im.id]"
                                    :src="imageBlobs[im.id]"
                                    class="w-full h-full object-cover"
                                    loading="lazy"
                                    alt=""
                                    @error="onThumbError(imageBlobs, im.id)"
                                />
                                <div v-else class="w-full h-full flex items-center justify-center">
                                    <IconVideoCamera class="w-4 h-4 text-text-dim" />
                                </div>

                                <button
                                    v-if="thumbFailed[im.id]"
                                    @click.stop="retryImageThumb(im.id)"
                                    class="absolute inset-0 flex items-center justify-center bg-black/60 text-[8px] font-black uppercase text-white"
                                    title="Retry loading thumbnail"
                                >
                                    Retry
                                </button>

                                <div class="absolute inset-0 bg-black/70 opacity-0 group-hover:opacity-100 transition-opacity flex flex-col items-center justify-center gap-1 p-1">
                                    <button @click.stop="useImageAsAnchor(im.id, 'first')" class="text-[8px] font-black uppercase text-blue-200 hover:text-white">Use as First</button>
                                    <button v-if="edit.source_type === 'flf'" @click.stop="useImageAsAnchor(im.id, 'last')" class="text-[8px] font-black uppercase text-purple-200 hover:text-white">Use as Last</button>
                                    <button @click.stop="deleteLibraryImage(im.id)" class="text-[8px] font-black uppercase text-red-300 hover:text-white">Remove</button>
                                </div>
                                <span v-if="im.role === 'anchor_first'" class="absolute top-1 left-1 px-1 rounded bg-primary text-text-on-primary text-[8px] font-black">F</span>
                                <span v-if="im.role === 'anchor_last'" class="absolute top-1 right-1 px-1 rounded bg-accent text-text-on-primary text-[8px] font-black">L</span>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- â”€â”€ TAKES GALLERY TAB â”€â”€ -->
                <div v-else-if="leftTab === 'takes'" class="grow min-h-0 flex flex-col">
                    <div class="flex items-center justify-between gap-2 px-3 py-2 border-b border-border-main shrink-0">
                        <p class="nle-section-title !mb-0">Takes ({{ videoLibrary.length }})</p>
                        <span class="text-[9px] text-text-dim italic">Click to preview Â· + to add</span>
                    </div>

                    <div class="grow min-h-0 overflow-y-auto nle-scroll p-3">
                        <p v-if="videoLibrary.length === 0" class="text-[10px] text-text-dim italic py-6 text-center">
                            No rendered videos yet. Render takes to fill this gallery.
                        </p>
                        <div v-else class="grid grid-cols-2 gap-1.5">
                            <div
                                v-for="(v, idx) in videoLibrary"
                                :key="v.id"
                                class="group relative aspect-video rounded-md overflow-hidden border-2 transition-all cursor-pointer"
                                :class="previewVideoId === v.id
                                    ? 'border-primary ring-2 ring-primary/30'
                                    : 'border-border-main hover:border-primary/50'"
                                @click="previewTake(v.id)"
                            >
                                <img
                                    v-if="videoThumbBlobs[v.id]"
                                    :src="videoThumbBlobs[v.id]"
                                    class="w-full h-full object-cover"
                                    loading="lazy"
                                    :alt="`Take ${videoLibrary.length - idx}`"
                                    @error="onThumbError(videoThumbBlobs, v.id)"
                                />
                                <div v-else class="w-full h-full flex items-center justify-center bg-bg-elevated">
                                    <IconVideoCamera class="w-6 h-6 text-text-dim opacity-50" />
                                </div>

                                <button
                                    v-if="thumbFailed[v.id]"
                                    @click.stop="retryVideoThumb(v.id)"
                                    class="absolute inset-0 flex items-center justify-center bg-black/60 text-[8px] font-black uppercase text-white"
                                    title="Retry loading thumbnail"
                                >
                                    Retry
                                </button>

                                <div class="absolute top-1 left-1 flex items-center gap-1">
                                    <span class="px-1.5 py-0.5 rounded bg-black/70 text-white text-[8px] font-mono font-black backdrop-blur">
                                        #{{ videoLibrary.length - idx }}
                                    </span>
                                    <span class="px-1.5 py-0.5 rounded bg-primary/90 text-text-on-primary text-[8px] font-black uppercase backdrop-blur">
                                        {{ (v.source_type || 'render').slice(0, 4) }}
                                    </span>
                                </div>

                                <button
                                    @click.stop="selectedVideoIds.includes(v.id) ? removeFromTimeline(v.id) : addToTimeline(v.id)"
                                    class="absolute top-1 right-1 w-5 h-5 rounded-full flex items-center justify-center text-white text-[11px] font-black shadow-lg transition-all"
                                    :class="selectedVideoIds.includes(v.id)
                                        ? 'bg-primary hover:bg-primary-hover'
                                        : 'bg-black/70 hover:bg-primary'"
                                    :title="selectedVideoIds.includes(v.id) ? 'Remove from timeline' : 'Add to timeline'"
                                >
                                    {{ selectedVideoIds.includes(v.id) ? 'âˆ’' : '+' }}
                                </button>

                                <button
                                    @click.stop="deleteLibraryVideo(v.id)"
                                    class="absolute bottom-1 right-1 p-1 rounded bg-red-600/80 hover:bg-red-600 text-white opacity-0 group-hover:opacity-100 transition-opacity"
                                    title="Delete this take"
                                >
                                    <IconTrash class="w-3 h-3" />
                                </button>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- Dock footer: Render button -->
                <div class="p-3 border-t border-border-main bg-bg-card shrink-0">
                    <button
                        @click="renderCurrent"
                        class="btn btn-primary w-full !py-2.5 text-xs font-black uppercase tracking-widest flex items-center justify-center gap-2 shadow-md"
                        :disabled="isRendering || !activeProject"
                    >
                        <IconAnimateSpin v-if="isRendering" class="w-4 h-4 animate-spin" />
                        <IconPlayCircle v-else class="w-4 h-4" />
                        <span>{{ isRendering ? 'Renderingâ‹¯' : 'Render Video' }}</span>
                    </button>
                </div>
            </aside>

            <!-- â•â• RIGHT: PROGRAM MONITOR + TIMELINE â•â• -->
            <main class="grow min-w-0 flex flex-col overflow-hidden">
                <!-- Empty selection -->
                <div v-if="!activeProject" class="flex-1 flex items-center justify-center p-8 text-center">
                    <div>
                        <IconVideoCamera class="w-12 h-12 mx-auto mb-3 text-text-dim" />
                        <p class="text-sm text-text-dim">Select a project from the sidebar, or create a new one.</p>
                    </div>
                </div>

                <div v-else class="flex-1 flex flex-col min-h-0">
                    <!-- â”€â”€ PROGRAM MONITOR â”€â”€ -->
                    <section class="nle-monitor shrink-0">
                        <div class="nle-tabbar">
                            <span class="nle-tab nle-tab--active">Program</span>
                            <span class="nle-tab">Source</span>
                            <span class="ml-auto !normal-case !text-[10px] font-mono text-text-dim pr-2">
                                {{ activeProject.width }}Ã—{{ activeProject.height }} Â· {{ activeProject.fps }} fps
                            </span>
                        </div>

                        <div class="nle-stage">
                            <!-- Render active -->
                            <div v-if="activeRenderTask && activeRenderTask.status !== 'completed' && activeRenderTask.status !== 'failed'" class="text-center text-text-dim">
                                <IconAnimateSpin class="w-10 h-10 mx-auto mb-3 animate-spin text-primary" />
                                <p class="text-[11px] font-bold uppercase tracking-widest text-text-main">{{ activeRenderTask.progress }}% â€” {{ activeRenderTask.status }}</p>
                                <p class="text-[10px] text-text-dim mt-1 max-w-sm mx-auto">{{ activeRenderTask.description }}</p>
                            </div>

                            <!-- Rendered video -->
                            <video v-else-if="videoBlobUrl && !videoError"
                                :key="videoKey"
                                ref="videoEl"
                                :src="videoBlobUrl"
                                controls
                                class="max-h-full max-w-full shadow-2xl"
                                @error="videoError = true"
                            ></video>

                            <!-- Empty state -->
                            <div v-else-if="!activeRenderTask" class="text-center text-text-dim">
                                <IconVideoCamera class="w-14 h-14 mx-auto mb-3 opacity-30" />
                                <p class="text-sm font-bold text-text-main">No rendered video</p>
                                <p class="text-xs">Fill in your prompt in Effects Controls, then click <strong>Render Video</strong>.</p>
                            </div>
                        </div>

                        <!-- Transport / status bar -->
                        <div class="nle-transport">
                            <div class="flex items-center gap-1">
                                <button class="nle-icon-btn" title="Go to start"><IconStepStart class="w-3.5 h-3.5" /></button>
                                <button class="nle-icon-btn" title="Play / Pause" @click="videoEl && (videoEl.paused ? videoEl.play() : videoEl.pause())">
                                    <IconPlayCircle class="w-4 h-4" />
                                </button>
                                <button class="nle-icon-btn" title="Go to end"><IconStepEnd class="w-3.5 h-3.5" /></button>
                                <span class="mx-2 h-4 w-px bg-border-main"></span>
                                <button class="nle-icon-btn" title="Mute / Unmute" @click="videoEl && (videoEl.muted = !videoEl.muted)">
                                    <IconVolumeUp class="w-4 h-4" />
                                </button>
                            </div>

                            <div class="flex items-center gap-3 text-[10px] font-mono text-text-dim ml-auto">
                                <span v-if="activeRenderTask" class="font-bold uppercase tracking-widest text-primary">
                                    {{ activeRenderTask.status }} Â· {{ activeRenderTask.progress }}%
                                </span>
                                <span v-else-if="activeProject?.updated_at" class="truncate">
                                    Updated {{ new Date(activeProject.updated_at).toLocaleString() }}
                                </span>
                                <button v-if="activeProject?.video_filename" @click="downloadCurrent" class="btn btn-secondary btn-sm !py-1 !px-2 !text-[10px]">
                                    <IconDownload class="w-3 h-3" />
                                    <span>Download</span>
                                </button>
                            </div>
                        </div>
                    </section>

                    <!-- â”€â”€ TIMELINE â”€â”€ -->
                    <section class="nle-timeline grow min-h-0 flex flex-col">
                        <div class="nle-tabbar shrink-0">
                            <span class="nle-tab nle-tab--active">Timeline</span>
                            <span class="nle-tab">Effects</span>
                            <span class="nle-tab">Audio</span>
                            <span class="ml-auto !normal-case !text-[10px] font-mono text-text-dim pr-2">
                                {{ selectedVideoIds.length }} clip{{ selectedVideoIds.length === 1 ? '' : 's' }}
                            </span>
                        </div>

                        <!-- Timeline toolbar -->
                        <div class="nle-tl-toolbar shrink-0">
                            <div class="nle-toolbar-group">
                                <span class="nle-tool-icon" title="Selection"><IconCursorArrow class="w-3.5 h-3.5" /></span>
                                <span class="nle-tool-icon" title="Razor"><IconScissors class="w-3.5 h-3.5" /></span>
                                <span class="nle-tool-icon" title="Slip"><IconHand class="w-3.5 h-3.5" /></span>
                                <span class="nle-tool-icon" title="Pen"><IconPencil class="w-3.5 h-3.5" /></span>
                            </div>

                            <div class="nle-toolbar-group ml-2">
                                <label class="text-[9px] font-black uppercase text-text-dim tracking-widest">Transition</label>
                                <select v-model="composeTransition" class="input-field !py-1 !text-[10px] w-28">
                                    <option value="none">Hard cut</option>
                                    <option value="crossfade">Crossfade</option>
                                </select>
                            </div>

                            <button
                                @click="composeTimeline"
                                :disabled="selectedVideoIds.length < 2 || isComposing"
                                class="btn btn-primary btn-sm ml-auto !text-[10px] font-black uppercase tracking-widest"
                            >
                                <IconAnimateSpin v-if="isComposing" class="w-3 h-3 animate-spin" />
                                <span>{{ isComposing ? 'Composingâ‹¯' : `Compose Film (${selectedVideoIds.length})` }}</span>
                            </button>
                        </div>

                        <!-- Track area -->
                        <div class="grow min-h-0 overflow-auto nle-scroll relative">
                            <!-- Empty timeline -->
                            <div v-if="selectedVideoIds.length === 0" class="h-full flex flex-col items-center justify-center text-center p-6">
                                <IconVideoCamera class="w-8 h-8 mb-2 text-text-dim opacity-40" />
                                <p class="text-[11px] text-text-dim">
                                    Add takes from the <strong>Takes</strong> gallery (tap <strong>+</strong>) to build a sequence.
                                </p>
                            </div>

                            <template v-else>
                                <!-- Time ruler -->
                                <div class="nle-ruler sticky top-0 z-10">
                                    <div class="w-28 shrink-0"></div>
                                    <div class="grow flex items-end">
                                        <div v-for="(vid, i) in selectedVideoIds" :key="`r-${vid}`" class="nle-ruler-tick grow shrink-0 min-w-[140px]">
                                            {{ formatTimecode(i * 4) }}
                                        </div>
                                    </div>
                                </div>

                                <!-- Video track (V1) -->
                                <div class="nle-track">
                                    <div class="nle-track-head">
                                        <span class="nle-track-badge nle-track-badge--video">V1</span>
                                        <div class="flex flex-col gap-0.5">
                                            <button class="nle-track-toggle" title="Toggle track output"><IconEye class="w-3 h-3" /></button>
                                            <button class="nle-track-toggle" title="Lock track"><IconLockOpen class="w-3 h-3" /></button>
                                        </div>
                                    </div>

                                    <div class="nle-track-lane grow flex items-stretch">
                                        <div
                                            v-for="(vid, i) in selectedVideoIds"
                                            :key="vid"
                                            class="nle-clip group"
                                        >
                                            <div class="nle-clip-thumb">
                                                <img v-if="videoThumbBlobs[vid]" :src="videoThumbBlobs[vid]" class="w-full h-full object-cover" alt="" />
                                                <div v-else class="w-full h-full flex items-center justify-center bg-bg-elevated">
                                                    <IconVideoCamera class="w-4 h-4 text-text-dim" />
                                                </div>
                                                <span class="nle-clip-index">{{ i + 1 }}</span>
                                                <span class="nle-clip-label">Take {{ i + 1 }}</span>
                                            </div>
                                            <div class="nle-clip-actions">
                                                <button @click="moveTimelineItem(i, -1)" :disabled="i === 0" class="nle-clip-btn" title="Move left">â—€</button>
                                                <button @click="removeFromTimeline(vid)" class="nle-clip-btn nle-clip-btn--danger" title="Remove">âœ•</button>
                                                <button @click="moveTimelineItem(i, 1)" :disabled="i === selectedVideoIds.length - 1" class="nle-clip-btn" title="Move right">â–¶</button>
                                            </div>
                                        </div>
                                    </div>
                                </div>

                                <!-- Audio track (A1) placeholder -->
                                <div class="nle-track nle-track--audio">
                                    <div class="nle-track-head">
                                        <span class="nle-track-badge nle-track-badge--audio">A1</span>
                                        <div class="flex flex-col gap-0.5">
                                            <button class="nle-track-toggle" title="Toggle track output"><IconEye class="w-3 h-3" /></button>
                                            <button class="nle-track-toggle" title="Lock track"><IconLockOpen class="w-3 h-3" /></button>
                                        </div>
                                    </div>
                                    <div class="nle-track-lane grow flex items-stretch">
                                        <div class="nle-audio-lane">
                                            <IconMusicalNote class="w-3.5 h-3.5 text-text-dim mr-1.5" />
                                            <span class="text-[9px] text-text-dim italic">Audio from clips is preserved on compose</span>
                                        </div>
                                    </div>
                                </div>
                            </template>
                        </div>

                        <!-- Composition ready bar -->
                        <div v-if="activeProject?.composition" class="nle-tl-footer shrink-0">
                            <span class="text-[10px] text-emerald-600 dark:text-emerald-400 font-black uppercase flex items-center gap-1">
                                <IconCheckCircle class="w-3.5 h-3.5" /> Film ready
                            </span>
                            <div class="flex items-center gap-1 ml-auto">
                                <button @click="playComposition" class="btn btn-secondary btn-sm !py-1 !px-2 !text-[10px]">
                                    <IconPlayCircle class="w-3 h-3" /> Play
                                </button>
                                <button @click="downloadComposition" class="btn btn-secondary btn-sm !py-1 !px-2 !text-[10px]">Download</button>
                                <button @click="deleteComposition" class="btn btn-secondary btn-sm !py-1 !px-2 !text-[10px] !text-red-500">Clear</button>
                            </div>
                        </div>
                    </section>
                </div>
            </main>
        </div>
    </div>

    <!-- TTI modal -->
    <div v-if="ttiModal.open" class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4" @click.self="closeTtiModal">
        <div class="bg-bg-card border border-border-main rounded-xl shadow-2xl w-full max-w-md max-h-[90vh] flex flex-col">
            <div class="p-4 border-b border-border-main flex items-center justify-between shrink-0">
                <h3 class="text-sm font-black uppercase tracking-widest text-text-main">
                    Generate {{ ttiModal.slot === 'first' ? 'First' : 'Last' }} Frame
                </h3>
                <button @click="closeTtiModal" class="p-1 text-text-dim hover:text-red-500"><IconXMark class="w-4 h-4" /></button>
            </div>
            <div class="p-4 space-y-3 overflow-y-auto custom-scrollbar">
                <div v-if="ttiModal.previewB64" class="rounded-md overflow-hidden border border-border-main bg-bg-app">
                    <img :src="`data:image/png;base64,${ttiModal.previewB64}`" alt="Generated frame" class="w-full max-h-64 object-contain" />
                </div>

                <div>
                    <label class="nle-label">Prompt</label>
                    <textarea v-model="ttiModal.prompt" rows="3" class="input-field w-full text-xs"></textarea>
                </div>
                <div class="grid grid-cols-2 gap-2">
                    <div>
                        <label class="nle-label">Width</label>
                        <input v-model.number="ttiModal.width" type="number" class="input-field w-full text-xs" />
                    </div>
                    <div>
                        <label class="nle-label">Height</label>
                        <input v-model.number="ttiModal.height" type="number" class="input-field w-full text-xs" />
                    </div>
                </div>
            </div>
            <div class="p-4 border-t border-border-main flex justify-end gap-2 shrink-0">
                <button @click="closeTtiModal" class="btn btn-secondary text-xs">
                    {{ ttiModal.previewB64 ? 'Done' : 'Cancel' }}
                </button>
                <button @click="generateTtiImage" :disabled="ttiModal.busy" class="btn btn-primary text-xs">
                    <IconAnimateSpin v-if="ttiModal.busy" class="w-3.5 h-3.5 animate-spin" />
                    <span>{{ ttiModal.busy ? 'Generatingâ‹¯' : (ttiModal.previewB64 ? 'Regenerate' : 'Generate') }}</span>
                </button>
            </div>
        </div>
    </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onUnmounted, watch } from 'vue';
import { useVideoStore } from '../stores/video';
import { useTasksStore } from '../stores/tasks';
import { useUiStore } from '../stores/ui';
import { storeToRefs } from 'pinia';
import apiClient from '../services/api';

import IconVideoCamera from '../assets/icons/IconVideoCamera.vue';
import IconPlus from '../assets/icons/IconPlus.vue';
import IconRefresh from '../assets/icons/IconRefresh.vue';
import IconAnimateSpin from '../assets/icons/IconAnimateSpin.vue';
import IconPlayCircle from '../assets/icons/IconPlayCircle.vue';
import IconDownload from '../assets/icons/IconDownload.vue';
import IconXMark from '../assets/icons/IconXMark.vue';
import IconArrowUpTray from '../assets/icons/IconArrowUpTray.vue';
import IconSparkles from '../assets/icons/IconSparkles.vue';
import IconTrash from '../assets/icons/IconTrash.vue';
import IconStepStart from '../assets/icons/IconStepStart.vue';
import IconStepEnd from '../assets/icons/IconStepEnd.vue';
import IconVolumeUp from '../assets/icons/IconVolumeUp.vue';
import IconScissors from '../assets/icons/IconScissors.vue';
import IconHand from '../assets/icons/IconHand.vue';
import IconPencil from '../assets/icons/IconPencil.vue';
import IconCursorArrow from '../assets/icons/IconCursorArrow.vue';
import IconEye from '../assets/icons/IconEye.vue';
import IconLockOpen from '../assets/icons/IconLockOpen.vue';
import IconMusicalNote from '../assets/icons/IconMusicalNote.vue';
import IconCheckCircle from '../assets/icons/IconCheckCircle.vue';

const store = useVideoStore();
const tasksStore = useTasksStore();
const uiStore = useUiStore();

const { projects, isLoading, capabilities, activeProjectId, activeProject } = storeToRefs(store);
const { tasks } = storeToRefs(tasksStore);

const hasHeaderTarget = ref(false);
const showMobileSidebar = ref(false);
const videoKey = ref(Date.now());
const videoError = ref(false);
const videoBlobUrl = ref(null);
const videoEl = ref(null);
const activeRenderTaskId = ref(null);
const firstImageBlobUrl = ref(null);
const lastImageBlobUrl = ref(null);

// Local editable mirror of the active project. Synced from activeProject,
// persisted via saveProject().
const edit = reactive({
    title: '',
    prompt: '',
    negative_prompt: '',
    source_type: 't2v',
    width: 512,
    height: 512,
    num_frames: 48,
    fps: 12,
    num_inference_steps: null,
    guidance_scale: null,
    seed: null,
});

watch(activeProject, (p) => {
    if (!p) return;
    edit.title = p.title || '';
    edit.prompt = p.prompt || '';
    edit.negative_prompt = p.negative_prompt || '';
    edit.source_type = p.source_type || 't2v';
    edit.width = p.width ?? 512;
    edit.height = p.height ?? 512;
    edit.num_frames = p.num_frames ?? 48;
    edit.fps = p.fps ?? 12;
    edit.num_inference_steps = p.num_inference_steps ?? null;
    edit.guidance_scale = p.guidance_scale ?? null;
    edit.seed = p.seed ?? null;
}, { immediate: true });

const sourceModes = [
    { value: 't2v', label: 'T2V' },
    { value: 'i2v', label: 'Image+Text' },
    { value: 'flf', label: 'First+Last' },
];

// Standard video formats
const RESOLUTION_PRESETS = [
    { value: '512x512',   label: '512 Ã— 512 Â· 1:1 Square' },
    { value: '768x512',   label: '768 Ã— 512 Â· 3:2 Landscape' },
    { value: '512x768',   label: '512 Ã— 768 Â· 2:3 Portrait' },
    { value: '960x544',   label: '960 Ã— 544 Â· 16:9 Cinematic' },
    { value: '1024x576',  label: '1024 Ã— 576 Â· 16:9 HD' },
    { value: '1344x768',  label: '1344 Ã— 768 Â· 7:4 Widescreen' },
    { value: '1280x720',  label: '1280 Ã— 720 Â· 16:9 HD' },
    { value: '1920x1080', label: '1920 Ã— 1080 Â· 16:9 Full HD' },
    { value: '576x1024',  label: '576 Ã— 1024 Â· 9:16 Portrait' },
    { value: '720x1280',  label: '720 Ã— 1280 Â· 9:16 HD Portrait' },
    { value: '1080x1920', label: '1080 Ã— 1920 Â· 9:16 Full HD Portrait' },
];

const selectedResolution = computed({
    get: () => {
        const key = `${edit.width}x${edit.height}`;
        return RESOLUTION_PRESETS.some(p => p.value === key) ? key : 'custom';
    },
    set: (val) => {
        if (val === 'custom') return;
        const [w, h] = val.split('x').map(Number);
        edit.width = w;
        edit.height = h;
        saveProject();
    },
});

// Format seconds â†’ HH:MM:SS:FF timecode for the timeline ruler.
function formatTimecode(seconds, fps = 24) {
    const s = Math.floor(seconds);
    const ff = Math.floor((seconds - s) * fps);
    const pad = (n) => String(n).padStart(2, '0');
    const hh = Math.floor(s / 3600);
    const mm = Math.floor((s % 3600) / 60);
    const ss = s % 60;
    return `${pad(hh)}:${pad(mm)}:${pad(ss)}:${pad(ff)}`;
}

async function saveProject() {
    if (!activeProject.value) return;
    const { title, prompt, negative_prompt, source_type, width, height, num_frames,
            num_inference_steps, guidance_scale, seed } = edit;
    await store.updateProject(activeProject.value.id, {
        title,
        prompt,
        negative_prompt,
        source_type,
        width,
        height,
        num_frames,
        fps: edit.fps,
        num_inference_steps: edit.num_inference_steps,
        guidance_scale: edit.guidance_scale,
        seed: edit.seed,
    });
}

async function changeSourceType(mode) {
    edit.source_type = mode;
    await saveProject();
}

async function onUploadFirst(event) {
    const file = event.target.files?.[0];
    if (!file || !activeProject.value) return;
    try {
        await store.uploadFirstImage(activeProject.value.id, file);
        activeProject.value.first_image = true;
        await store.fetchProjects();
    } catch (e) {
        uiStore.addNotification(e?.response?.data?.detail || 'Failed to upload first frame.', 'error');
    } finally {
        event.target.value = '';
    }
}

async function onUploadLast(event) {
    const file = event.target.files?.[0];
    if (!file || !activeProject.value) return;
    try {
        await store.uploadLastImage(activeProject.value.id, file);
        activeProject.value.last_image = true;
        await store.fetchProjects();
    } catch (e) {
        uiStore.addNotification(e?.response?.data?.detail || 'Failed to upload last frame.', 'error');
    } finally {
        event.target.value = '';
    }
}

const ttiModal = reactive({
    open: false,
    slot: 'first',
    busy: false,
    prompt: '',
    width: 512,
    height: 512,
    projectId: null,
    previewB64: null,
});

// â”€â”€ Media library + composer â”€â”€
const imageLibrary = computed(() => activeProject.value?.images || []);
const videoLibrary = computed(() => activeProject.value?.videos || []);
const selectedVideoIds = ref([]);
const composeTransition = ref('none');
const composeTaskId = ref(null);
const compositionBlobUrl = ref(null);
const previewVideoId = ref(null);

const imageBlobs = reactive({});
const videoThumbBlobs = reactive({});
const thumbFailed = reactive({});
const thumbInFlight = new Set();

// Left panel tabs: effects controls, images bin, takes gallery.
const leftTab = ref('effects');
const LEFT_TABS = computed(() => [
    { id: 'effects', label: 'Effects Controls' },
    { id: 'images', label: 'Images', count: imageLibrary.value.length },
    { id: 'takes', label: 'Takes', count: videoLibrary.value.length },
]);

function _revokeMap(map) {
    for (const key of Object.keys(map)) {
        try { URL.revokeObjectURL(map[key]); } catch (_) {}
        delete map[key];
    }
}

async function _fetchBlobIntoMap(url, map, key) {
    if (map[key] || thumbInFlight.has(key)) return;
    thumbInFlight.add(key);
    try {
        const res = await apiClient.get(url, { responseType: 'blob' });
        map[key] = URL.createObjectURL(res.data);
        delete thumbFailed[key];
    } catch (e) {
        thumbFailed[key] = true;
        console.warn('Failed to load media blob:', url, e);
    } finally {
        thumbInFlight.delete(key);
    }
}

// Mark a thumb as broken if the <img> rejects the blob URL; clears the URL so
// the placeholder (and retry button) renders instead of a broken image icon.
function onThumbError(map, key) {
    const url = map[key];
    if (url) {
        try { URL.revokeObjectURL(url); } catch (_) {}
        delete map[key];
    }
    thumbFailed[key] = true;
}

function retryImageThumb(imageId) {
    delete thumbFailed[imageId];
    loadImageThumbBLOB(imageId);
}

function retryVideoThumb(videoId) {
    delete thumbFailed[videoId];
    loadVideoThumbBLOB(videoId);
}

// Load only the thumbnails the active tab actually shows.
async function loadVisibleThumbs(tab = leftTab.value) {
    if (!activeProject.value) return;
    if (tab === 'images') {
        await Promise.all(imageLibrary.value.map(im => loadImageThumbBLOB(im.id)));
    } else if (tab === 'takes') {
        await Promise.all(videoLibrary.value.map(v => loadVideoThumbBLOB(v.id)));
    }
}

async function selectLeftTab(tab) {
    leftTab.value = tab;
    await loadVisibleThumbs(tab);
}

async function loadImageThumbBLOB(imageId) {
    if (!activeProject.value) return;
    await _fetchBlobIntoMap(
        `/api/video-studio/projects/${activeProject.value.id}/images/${imageId}`,
        imageBlobs,
        imageId
    );
}

async function loadVideoThumbBLOB(videoId) {
    if (!activeProject.value) return;
    await _fetchBlobIntoMap(
        `/api/video-studio/projects/${activeProject.value.id}/videos/${videoId}/thumbnail`,
        videoThumbBlobs,
        videoId
    );
}

async function previewTake(videoId) {
    previewVideoId.value = videoId;
    if (!activeProject.value) return;
    _revokeIfSet(videoBlobUrl);
    videoError.value = false;
    try {
        const res = await apiClient.get(
            `/api/video-studio/projects/${activeProject.value.id}/videos/${videoId}`,
            { responseType: 'blob' }
        );
        videoBlobUrl.value = URL.createObjectURL(res.data);
        videoKey.value = Date.now();
    } catch (e) {
        console.warn('Failed to preview take:', e);
        videoError.value = true;
    }
}

function moveTimelineItem(index, direction) {
    const target = index + direction;
    if (target < 0 || target >= selectedVideoIds.value.length) return;
    const item = selectedVideoIds.value.splice(index, 1)[0];
    selectedVideoIds.value.splice(target, 0, item);
}

const composeTask = computed(() => {
    if (!composeTaskId.value) return null;
    return tasks.value.find(t => t.id === composeTaskId.value) || null;
});
const isComposing = computed(() =>
    !!composeTask.value
    && composeTask.value.status !== 'completed'
    && composeTask.value.status !== 'failed'
);

async function loadMediaLibrary() {
    if (!activeProject.value) return;
    try {
        const res = await apiClient.get(`/api/video-studio/projects/${activeProject.value.id}/videos`);
        const vids = res.data?.videos || [];
        if (activeProject.value) {
            activeProject.value.videos = vids;
            activeProject.value.composition = res.data?.composition || null;
        }
    } catch (e) { /* non-fatal */ }
    try {
        const res = await apiClient.get(`/api/video-studio/projects/${activeProject.value.id}/images`);
        if (activeProject.value) activeProject.value.images = res.data?.images || [];
    } catch (e) { /* non-fatal */ }
    const validIds = new Set((activeProject.value?.videos || []).map(v => v.id));
    selectedVideoIds.value = selectedVideoIds.value.filter(id => validIds.has(id));

    const validImageIds = new Set((activeProject.value?.images || []).map(i => i.id));
    for (const key of Object.keys(imageBlobs)) {
        if (!validImageIds.has(key)) {
            try { URL.revokeObjectURL(imageBlobs[key]); } catch (_) {}
            delete imageBlobs[key];
        }
    }
    const validVideoIds = new Set((activeProject.value?.videos || []).map(v => v.id));
    for (const key of Object.keys(videoThumbBlobs)) {
        if (!validVideoIds.has(key)) {
            try { URL.revokeObjectURL(videoThumbBlobs[key]); } catch (_) {}
            delete videoThumbBlobs[key];
        }
    }
    for (const key of Object.keys(thumbFailed)) {
        if (!validImageIds.has(key) && !validVideoIds.has(key)) delete thumbFailed[key];
    }

    await loadVisibleThumbs();
}

async function onAddLibraryImages(event) {
    const files = Array.from(event.target.files || []);
    if (!files.length || !activeProject.value) return;
    for (const file of files) {
        try {
            const form = new FormData();
            form.append('file', file);
            await apiClient.post(
                `/api/video-studio/projects/${activeProject.value.id}/images`,
                form,
                { headers: { 'Content-Type': 'multipart/form-data' } }
            );
        } catch (e) {
            console.warn('Library image upload failed:', e);
        }
    }
    event.target.value = '';
    await loadMediaLibrary();
}

async function useImageAsAnchor(imageId, role) {
    if (!activeProject.value) return;
    const im = imageLibrary.value.find(i => i.id === imageId);
    if (!im) return;
    try {
        const blob = await apiClient.get(
            `/api/video-studio/projects/${activeProject.value.id}/images/${imageId}`,
            { responseType: 'blob' }
        );
        const b64 = await new Promise((resolve, reject) => {
            const r = new FileReader();
            r.onload = () => resolve(typeof r.result === 'string' ? r.result.split(',').pop() : '');
            r.onerror = () => reject(r.error);
            r.readAsDataURL(blob.data);
        });
        await apiClient.post(
            `/api/video-studio/projects/${activeProject.value.id}/${role}-image`,
            { b64_image: b64 }
        );
        activeProject.value[`${role}_image`] = true;
        await store.fetchProjects();
        await loadMediaLibrary();
    } catch (e) {
        uiStore.addNotification(e?.response?.data?.detail || `Failed to set ${role} frame.`, 'error');
    }
}

async function deleteLibraryImage(imageId) {
    if (!activeProject.value) return;
    try {
        await apiClient.delete(`/api/video-studio/projects/${activeProject.value.id}/images/${imageId}`);
        await store.fetchProjects();
        await loadMediaLibrary();
    } catch (e) {
        uiStore.addNotification('Failed to remove image.', 'error');
    }
}

async function deleteLibraryVideo(videoId) {
    if (!activeProject.value) return;
    const { confirmed } = await uiStore.showConfirmation({
        title: 'Delete this take?',
        message: 'The video file will be removed from the project.',
        confirmText: 'Delete', danger: true,
    });
    if (!confirmed) return;
    try {
        await apiClient.delete(`/api/video-studio/projects/${activeProject.value.id}/videos/${videoId}`);
        await store.fetchProjects();
        await loadMediaLibrary();
    } catch (e) {
        uiStore.addNotification('Failed to delete video.', 'error');
    }
}

function addToTimeline(id) {
    if (!selectedVideoIds.value.includes(id)) selectedVideoIds.value.push(id);
}
function removeFromTimeline(id) {
    selectedVideoIds.value = selectedVideoIds.value.filter(v => v !== id);
}

async function composeTimeline() {
    if (!activeProject.value || selectedVideoIds.value.length < 2) return;
    try {
        const res = await apiClient.post(
            `/api/video-studio/projects/${activeProject.value.id}/compose`,
            { video_ids: [...selectedVideoIds.value], transition: composeTransition.value }
        );
        composeTaskId.value = res.data?.id || null;
    } catch (e) {
        uiStore.addNotification(e?.response?.data?.detail || 'Failed to start composition.', 'error');
    }
}

async function loadCompositionBlob() {
    if (compositionBlobUrl.value) {
        try { URL.revokeObjectURL(compositionBlobUrl.value); } catch (_) {}
        compositionBlobUrl.value = null;
    }
    if (!activeProject.value?.composition) return;
    try {
        const res = await apiClient.get(
            `/api/video-studio/projects/${activeProject.value.id}/composed`,
            { responseType: 'blob' }
        );
        compositionBlobUrl.value = URL.createObjectURL(res.data);
    } catch (e) { /* noop */ }
}

function playComposition() {
    if (!compositionBlobUrl.value) return;
    if (videoBlobUrl.value) {
        try { URL.revokeObjectURL(videoBlobUrl.value); } catch (_) {}
    }
    videoBlobUrl.value = compositionBlobUrl.value;
    videoKey.value = Date.now();
    videoError.value = false;
}

async function downloadComposition() {
    if (!activeProject.value?.composition) return;
    try {
        const res = await apiClient.get(
            `/api/video-studio/projects/${activeProject.value.id}/composed`,
            { responseType: 'blob' }
        );
        const url = URL.createObjectURL(res.data);
        const a = document.createElement('a');
        a.href = url; a.download = `${activeProject.value.title}_film.mp4`;
        document.body.appendChild(a); a.click();
        document.body.removeChild(a); URL.revokeObjectURL(url);
    } catch (e) {
        uiStore.addNotification('Failed to download composition.', 'error');
    }
}

async function deleteComposition() {
    if (!activeProject.value) return;
    try {
        await apiClient.delete(`/api/video-studio/projects/${activeProject.value.id}/composed`);
        await store.fetchProjects();
        await loadMediaLibrary();
    } catch (e) {
        uiStore.addNotification('Failed to clear composition.', 'error');
    }
}

const activeRenderTask = computed(() => {
    if (!activeRenderTaskId.value) return null;
    return tasks.value.find(t => t.id === activeRenderTaskId.value) || null;
});

const isRendering = computed(() =>
    !!activeRenderTask.value
    && activeRenderTask.value.status !== 'completed'
    && activeRenderTask.value.status !== 'failed'
);

function _revokeIfSet(refHolder) {
    if (refHolder.value) {
        try { URL.revokeObjectURL(refHolder.value); } catch (_) {}
        refHolder.value = null;
    }
}

async function loadFrameBlobs() {
    _revokeIfSet(firstImageBlobUrl);
    _revokeIfSet(lastImageBlobUrl);

    const project = activeProject.value;
    if (!project) return;

    const jobs = [];
    if (project.first_image) {
        jobs.push(
            apiClient
                .get(`/api/video-studio/projects/${project.id}/first-image`, { responseType: 'blob' })
                .then(res => { firstImageBlobUrl.value = URL.createObjectURL(res.data); })
                .catch(e => console.warn('Failed to load first-frame image blob:', e))
        );
    }
    if (project.last_image) {
        jobs.push(
            apiClient
                .get(`/api/video-studio/projects/${project.id}/last-image`, { responseType: 'blob' })
                .then(res => { lastImageBlobUrl.value = URL.createObjectURL(res.data); })
                .catch(e => console.warn('Failed to load last-frame image blob:', e))
        );
    }
    if (jobs.length) await Promise.all(jobs);
}

async function loadVideoBlob() {
    if (videoBlobUrl.value) {
        try { URL.revokeObjectURL(videoBlobUrl.value); } catch (_) {}
        videoBlobUrl.value = null;
    }
    videoError.value = false;

    if (!activeProject.value?.video_filename) return;
    try {
        const res = await apiClient.get(
            `/api/video-studio/projects/${activeProject.value.id}/video`,
            { responseType: 'blob' }
        );
        videoBlobUrl.value = URL.createObjectURL(res.data);
        videoKey.value = Date.now();
    } catch (e) {
        console.warn('Failed to load rendered video blob:', e);
        videoError.value = true;
    }
}

watch(
    () => [activeProject.value?.id, activeProject.value?.first_image, activeProject.value?.last_image],
    () => { loadFrameBlobs(); },
    { immediate: true }
);

watch(
    () => [activeProject.value?.id, activeProject.value?.video_filename],
    () => { loadVideoBlob(); },
    { immediate: true }
);

watch(tasks, async () => {
    if (activeRenderTask.value) {
        if (activeRenderTask.value.status === 'completed') {
            await store.fetchProjects();
            videoError.value = false;
            await loadVideoBlob();
            await loadMediaLibrary();
        }
    }
    if (composeTask.value && composeTask.value.status === 'completed') {
        composeTaskId.value = null;
        await store.fetchProjects();
        await loadMediaLibrary();
        await loadCompositionBlob();
        uiStore.addNotification('Film composed successfully.', 'success', 2500);
    } else if (composeTask.value && composeTask.value.status === 'failed') {
        composeTaskId.value = null;
        uiStore.addNotification('Composition failed. Check the task log.', 'error');
    }
}, { deep: true });

// Reload media library and composition blob when the project changes.
watch(() => activeProject.value?.id, async (id) => {
    selectedVideoIds.value = [];
    previewVideoId.value = null;
    if (!id) {
        _revokeIfSet(compositionBlobUrl);
        _revokeMap(imageBlobs);
        _revokeMap(videoThumbBlobs);
        return;
    }
    _revokeMap(imageBlobs);
    _revokeMap(videoThumbBlobs);
    for (const key of Object.keys(thumbFailed)) delete thumbFailed[key];
    await loadMediaLibrary();
    await loadCompositionBlob();
});

async function newProject() {
    if (isRendering.value) {
        uiStore.addNotification(
            'A render is in progress. Wait for it to finish before creating a new project.',
            'warning'
        );
        return;
    }
    try {
        await store.createProject({
            title: 'Untitled Video',
            prompt: '',
            source_type: 't2v',
            width: 512,
            height: 512,
            num_frames: 48,
            fps: 12,
        });
    } catch (e) {
        console.error('Failed to create video project:', e);
        uiStore.addNotification(
            e?.response?.data?.detail || 'Failed to create video project.',
            'error'
        );
    }
}

async function renderCurrent() {
    if (!activeProject.value) return;
    await saveProject();
    try {
        const task = await store.renderProject(activeProject.value.id);
        activeRenderTaskId.value = task.id;
        videoError.value = false;
    } catch (e) {
        uiStore.addNotification('Failed to start render.', 'error');
    }
}

function downloadCurrent() {
    store.downloadVideo(activeProject.value);
}

watch(() => projects.value.length, (length) => {
    if (length > 0 && !activeProjectId.value) {
        activeProjectId.value = projects.value[0].id;
    }
});

async function refresh() {
    await Promise.all([store.fetchProjects(), store.fetchCapabilities()]);
}

function openTtiModal(slot) {
    if (!activeProject.value) return;
    ttiModal.slot = slot;
    ttiModal.projectId = activeProject.value.id;
    ttiModal.prompt = activeProject.value.prompt || '';
    ttiModal.width = activeProject.value.width || 512;
    ttiModal.height = activeProject.value.height || 512;
    ttiModal.previewB64 = null;
    ttiModal.open = true;
}

async function onNewProjectEvent() {
    await newProject();
}

async function generateTtiImage() {
    if (!ttiModal.prompt.trim()) return;
    const projectId = ttiModal.projectId || activeProject.value?.id;
    if (!projectId) {
        uiStore.addNotification('Select a project before generating a frame.', 'error');
        return;
    }

    ttiModal.busy = true;
    try {
        const res = await apiClient.post(
            `/api/video-studio/projects/${projectId}/generate-frame`,
            {
                prompt: ttiModal.prompt,
                role: ttiModal.slot,
                width: ttiModal.width,
                height: ttiModal.height,
            }
        );
        const data = res.data || {};
        ttiModal.previewB64 = data.b64_image || null;

        if (data.project && activeProject.value && data.project.id === activeProject.value.id) {
            activeProject.value.first_image = !!data.project.first_image;
            activeProject.value.last_image = !!data.project.last_image;
            activeProject.value.updated_at = data.project.updated_at;
        }
        await store.fetchProjects();
    } catch (e) {
        const detail = e?.response?.data?.detail || 'Failed to generate reference image.';
        uiStore.addNotification(detail, 'error');
    } finally {
        ttiModal.busy = false;
    }
}

function closeTtiModal() {
    ttiModal.open = false;
    ttiModal.previewB64 = null;
}

onMounted(async () => {
    hasHeaderTarget.value = !!document.getElementById('global-header-title-target')
        && !!document.getElementById('global-header-actions-target');
    window.addEventListener('lollms:new-video-project', onNewProjectEvent);
    await Promise.all([store.fetchProjects(), store.fetchCapabilities()]);
    if (!activeProjectId.value && projects.value.length) {
        activeProjectId.value = projects.value[0].id;
    }
    await loadMediaLibrary();
    await loadCompositionBlob();
});

onUnmounted(() => {
    window.removeEventListener('lollms:new-video-project', onNewProjectEvent);
    videoEl.value = null;
    if (videoBlobUrl.value) {
        try { URL.revokeObjectURL(videoBlobUrl.value); } catch (_) {}
        videoBlobUrl.value = null;
    }
    _revokeIfSet(firstImageBlobUrl);
    _revokeIfSet(lastImageBlobUrl);
    _revokeIfSet(compositionBlobUrl);
    _revokeMap(imageBlobs);
    _revokeMap(videoThumbBlobs);
});
</script>

<style scoped>
@reference "tailwindcss";

/* â•â• NLE (Premiere-style) chrome â€” built on the app's semantic theme tokens
   so it adapts to light/dark mode and every vibe (glass, midnight, â€¦). â•â• */
.nle {
    color: var(--text-main);
}
.nle-panel {
    background: var(--bg-sidebar);
    border-right: var(--effect-border-width, 1px) solid var(--border-main);
}

.nle-tabbar {
    display: flex;
    align-items: center;
    gap: 2px;
    height: 28px;
    padding: 0 6px;
    background: var(--bg-card);
    border-bottom: var(--effect-border-width, 1px) solid var(--border-main);
    flex-shrink: 0;
}
.nle-tab {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--text-dim);
    padding: 4px 10px;
    border-radius: 4px 4px 0 0;
    cursor: default;
    user-select: none;
}
.nle-tab--active {
    color: var(--text-main);
    background: var(--bg-elevated);
    box-shadow: inset 0 2px 0 var(--primary);
}
.nle-tab--btn {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    border: none;
    background: transparent;
    cursor: pointer;
    transition: color 0.15s, background 0.15s;
}
.nle-tab--btn:hover {
    color: var(--text-main);
    background: var(--bg-hover);
}
.nle-tab--btn.nle-tab--active:hover {
    background: var(--bg-elevated);
}
.nle-tab-count {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 14px;
    height: 14px;
    padding: 0 3px;
    border-radius: 7px;
    font-size: 8px;
    font-weight: 900;
    font-family: var(--effect-font-mono, ui-monospace, monospace);
    color: var(--text-dim);
    background: var(--bg-app);
}
.nle-tab--active .nle-tab-count {
    color: var(--text-on-primary);
    background: var(--primary);
}

.nle-section-title {
    font-size: 10px;
    font-weight: 900;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--text-dim);
    margin-bottom: 6px;
}
.nle-label {
    display: block;
    font-size: 9px;
    font-weight: 800;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-dim);
    margin-bottom: 3px;
}

.nle-seg {
    padding: 5px 4px;
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    border-radius: var(--effect-radius-sm, 0.375rem);
    border: var(--effect-border-width, 1px) solid var(--border-main);
    color: var(--text-dim);
    background: var(--bg-app);
    transition: all 0.15s;
}
.nle-seg:hover { border-color: var(--primary); color: var(--text-main); }
.nle-seg--active {
    background: var(--primary);
    border-color: var(--primary);
    color: var(--text-on-primary);
}

/* â”€â”€ Monitor (Program/Preview canvas keeps an intentional dark stage, like
   Premiere's viewer, regardless of the app theme) â”€â”€ */
.nle-monitor {
    display: flex;
    flex-direction: column;
    background: var(--bg-card);
    border-bottom: var(--effect-border-width, 1px) solid var(--border-main);
    max-height: 48vh;
}
.nle-stage {
    flex: 1;
    min-height: 180px;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 12px;
    background: var(--brand-bg-stage, #0a0a0a);
    color: var(--text-dim);
    overflow: hidden;
}
.nle-transport {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 4px 10px;
    background: var(--bg-elevated);
    border-top: var(--effect-border-width, 1px) solid var(--border-muted);
    flex-shrink: 0;
}
.nle-icon-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 22px;
    border-radius: 4px;
    color: var(--text-dim);
    background: transparent;
    transition: all 0.15s;
    cursor: pointer;
}
.nle-icon-btn:hover { background: var(--bg-hover); color: var(--text-main); }

/* â”€â”€ Timeline â”€â”€ */
.nle-timeline {
    display: flex;
    flex-direction: column;
    background: var(--bg-app);
}
.nle-tl-toolbar {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 4px 8px;
    background: var(--bg-card);
    border-bottom: var(--effect-border-width, 1px) solid var(--border-main);
    flex-shrink: 0;
}
.nle-toolbar-group {
    display: flex;
    align-items: center;
    gap: 2px;
}
.nle-tool-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 22px;
    border-radius: 4px;
    color: var(--text-dim);
    cursor: default;
}
.nle-tool-icon:hover { background: var(--bg-hover); color: var(--text-main); }

.nle-ruler {
    display: flex;
    height: 22px;
    background: var(--bg-card);
    border-bottom: var(--effect-border-width, 1px) solid var(--border-main);
}
.nle-ruler-tick {
    position: relative;
    font-size: 9px;
    font-family: var(--effect-font-mono, ui-monospace, monospace);
    color: var(--text-dim);
    padding-left: 6px;
    line-height: 22px;
    border-left: 1px solid var(--border-muted);
    white-space: nowrap;
}

.nle-track {
    display: flex;
    height: 76px;
    border-bottom: var(--effect-border-width, 1px) solid var(--border-muted);
}
.nle-track--audio { height: 44px; }
.nle-track-head {
    width: 112px;
    flex-shrink: 0;
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 0 8px;
    background: var(--bg-elevated);
    border-right: var(--effect-border-width, 1px) solid var(--border-main);
}
.nle-track-badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 26px;
    height: 22px;
    padding: 0 5px;
    font-size: 10px;
    font-weight: 900;
    border-radius: 4px;
    color: var(--text-on-primary);
}
.nle-track-badge--video { background: var(--primary); }
.nle-track-badge--audio { background: var(--accent); }
.nle-track-toggle {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 14px;
    color: var(--text-dim);
    cursor: pointer;
}
.nle-track-toggle:hover { color: var(--text-main); }

.nle-track-lane {
    flex: 1;
    display: flex;
    align-items: stretch;
    gap: 0;
    background-image: repeating-linear-gradient(
        90deg,
        var(--bg-app),
        var(--bg-app) 40px,
        var(--bg-hover) 40px,
        var(--bg-hover) 80px
    );
    overflow-x: auto;
    padding: 4px;
}

.nle-clip {
    position: relative;
    width: 150px;
    flex-shrink: 0;
    border-radius: 4px;
    overflow: hidden;
    border: 1px solid var(--primary);
    background: var(--bg-elevated);
    display: flex;
    flex-direction: column;
    justify-content: flex-end;
}
.nle-clip-thumb {
    position: absolute;
    inset: 0;
    background: var(--bg-app);
}
.nle-clip-index {
    position: absolute;
    top: 3px;
    left: 3px;
    padding: 1px 5px;
    border-radius: 3px;
    background: var(--primary);
    color: var(--text-on-primary);
    font-size: 8px;
    font-weight: 900;
}
.nle-clip-label {
    position: absolute;
    bottom: 3px;
    left: 4px;
    font-size: 9px;
    font-weight: 700;
    color: #fff;
    text-shadow: 0 1px 3px rgba(0,0,0,0.9);
}
.nle-clip-actions {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 4px;
    background: rgba(0, 0, 0, 0.6);
    opacity: 0;
    transition: opacity 0.15s;
}
.nle-clip:hover .nle-clip-actions { opacity: 1; }
.nle-clip-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    border-radius: 4px;
    background: rgba(255, 255, 255, 0.15);
    color: #fff;
    font-size: 9px;
    font-weight: 900;
    cursor: pointer;
}
.nle-clip-btn:hover:not(:disabled) { background: var(--primary); color: var(--text-on-primary); }
.nle-clip-btn:disabled { opacity: 0.3; cursor: not-allowed; }
.nle-clip-btn--danger:hover { background: #e33 !important; color: #fff !important; }

.nle-audio-lane {
    display: flex;
    align-items: center;
    padding: 0 10px;
    width: 100%;
}

.nle-tl-footer {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 10px;
    background: var(--bg-card);
    border-top: var(--effect-border-width, 1px) solid var(--border-main);
    flex-shrink: 0;
}

/* â”€â”€ Scrollbars â”€â”€ */
.nle-scroll::-webkit-scrollbar { width: 6px; height: 6px; }
.nle-scroll::-webkit-scrollbar-track { background: transparent; }
.nle-scroll::-webkit-scrollbar-thumb { background: var(--border-strong); border-radius: 3px; }
.nle-scroll::-webkit-scrollbar-thumb:hover { background: var(--text-dim); }
</style>


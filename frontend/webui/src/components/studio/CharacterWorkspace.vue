
<template>
    <div class="h-full flex flex-col lg:flex-row min-h-0 overflow-hidden">
        <!-- No character folder selected -->
        <div v-if="!activeProjectId" class="h-full w-full flex flex-col items-center justify-center text-gray-400 space-y-3 px-6">
            <span class="text-6xl opacity-20">🎭</span>
            <p class="text-sm font-black uppercase tracking-widest text-gray-500">No character selected</p>
            <p class="text-xs max-w-md text-center">Pick a character from the list on the left, or create a new one with the <strong>+</strong> button. Each character is a folder that keeps its full-body, turnaround, close-up, pose, 3D and tile assets.</p>
        </div>

        <div v-else-if="isLoadingCharacter" class="h-full w-full flex items-center justify-center text-purple-500 gap-2">
            <IconAnimateSpin class="w-6 h-6 animate-spin" />
            <span class="text-xs font-bold uppercase tracking-wider">Loading character…</span>
        </div>

        <div v-else class="h-full w-full flex flex-col lg:flex-row min-h-0 overflow-hidden">
        <!-- ── LEFT: CHARACTER SHEET ── -->
        <aside class="w-full lg:w-[420px] shrink-0 border-r border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 flex flex-col overflow-hidden">
            <div class="grow overflow-y-auto custom-scrollbar p-4 space-y-4">

                <!-- Character identity -->
                <div class="space-y-2">
                    <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Character Sheet</label>
                    <input v-model="character.name" type="text" class="input-field !text-sm font-bold w-full" placeholder="Character name (e.g. 'Sir Aldric')" @input="characterStore.scheduleSave()" />
                    <textarea v-model="character.description" rows="3" class="input-field !text-xs w-full resize-none" placeholder="Appearance, personality, clothing, key features..." @input="characterStore.scheduleSave()"></textarea>
                </div>

                <!-- Style presets -->
                <div class="space-y-2">
                    <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Visual Style</label>
                    <div class="grid grid-cols-2 gap-1.5">
                        <button
                            v-for="style in visualStyles"
                            :key="style.id"
                            @click="selectStyle(style.id)"
                            class="p-2 rounded-lg border text-left transition-all"
                            :class="character.style === style.id
                                ? 'border-purple-500 bg-purple-50 dark:bg-purple-900/30 text-purple-700 dark:text-purple-300 ring-1 ring-purple-500'
                                : 'border-gray-200 dark:border-gray-700 text-gray-600 dark:text-gray-400 hover:border-purple-300'"
                        >
                            <div class="text-base mb-0.5 leading-none">{{ style.emoji }}</div>
                            <div class="text-[10px] font-black uppercase tracking-tight">{{ style.label }}</div>
                        </button>
                    </div>
                </div>

                <!-- Active slot (what to generate into) -->
                <div class="space-y-2">
                    <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Generate Asset Into</label>
                    <div class="grid grid-cols-3 gap-1.5">
                        <button
                            v-for="m in generateModes"
                            :key="m.id"
                            @click="activeMode = m.id"
                            class="p-2 rounded-lg border text-center transition-all"
                            :class="activeMode === m.id
                                ? 'border-blue-500 bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 ring-1 ring-blue-500'
                                : 'border-gray-200 dark:border-gray-700 text-gray-600 dark:text-gray-400 hover:border-blue-300'"
                        >
                            <div class="text-base mb-0.5 leading-none">{{ m.emoji }}</div>
                            <div class="text-[8px] font-black uppercase tracking-tight">{{ m.label }}</div>
                        </button>
                    </div>
                    <p class="text-[9px] text-gray-400">Assets generate into the <strong>{{ activeSlotLabel }}</strong> slot.</p>
                </div>

                <!-- Pose/expression-style variant picker (poses mode only) -->
                <div v-if="activeMode === 'pose'" class="space-y-2">
                    <div class="flex items-center justify-between">
                        <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">
                            Poses ({{ selectedVariants.size }}/{{ poses.length }})
                        </label>
                        <button @click="toggleAllVariants" class="text-[9px] font-bold text-blue-500 uppercase hover:underline">
                            {{ selectedVariants.size === poses.length ? 'None' : 'All' }}
                        </button>
                    </div>
                    <div class="grid grid-cols-3 gap-1">
                        <button
                            v-for="v in poses"
                            :key="v.id"
                            @click="toggleVariant(v.id)"
                            class="p-1.5 rounded-lg border text-center transition-all"
                            :class="selectedVariants.has(v.id)
                                ? 'border-blue-500 bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300'
                                : 'border-gray-200 dark:border-gray-700 text-gray-500 hover:border-gray-300'"
                        >
                            <div class="text-sm leading-none">{{ v.emoji }}</div>
                            <div class="text-[8px] font-bold uppercase tracking-tight mt-0.5">{{ v.label }}</div>
                        </button>
                    </div>
                </div>

                <!-- Tile / 3D settings -->
                <div v-if="activeMode === 'tile' || activeMode === 'asset3d'" class="space-y-2 p-2.5 rounded-xl bg-gray-50 dark:bg-gray-800/60 border border-gray-200 dark:border-gray-700">
                    <label class="text-[10px] font-black text-gray-500 uppercase tracking-widest block">
                        {{ activeMode === 'tile' ? 'Tile Size' : 'Asset Type' }}
                    </label>
                    <select v-if="activeMode === 'tile'" v-model="tileSize" class="input-field !text-xs w-full">
                        <option value="32x32">32×32 (Retro RPG)</option>
                        <option value="64x64">64×64 (Modern Pixel)</option>
                        <option value="128x128">128×128 (Detailed)</option>
                        <option value="256x256">256×256 (HD Tile)</option>
                        <option value="512x512">512×512 (Icon / Portrait)</option>
                    </select>
                    <select v-else v-model="asset3dType" class="input-field !text-xs w-full">
                        <option value="glb">GLB character model</option>
                        <option value="pose">Pose rig prompt</option>
                        <option value="material">Material/texture set</option>
                        <option value="turntable">Turntable angle sheet</option>
                        <option value="reference">Multi-angle reference sheet</option>
                    </select>
                </div>

                <!-- Extra style notes -->
                <div class="space-y-1.5">
                    <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Extra Notes</label>
                    <textarea v-model="extraNotes" rows="2" class="input-field !text-xs w-full resize-none" placeholder="e.g. 'add a subtle scar over left eye', 'wear a red cape'"></textarea>
                </div>

                <!-- Batch count (images per click) -->
                <div class="space-y-1.5">
                    <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Images per generation</label>
                    <div class="flex items-center gap-1">
                        <button
                            v-for="n in [1, 2, 3, 4, 6, 8]"
                            :key="n"
                            @click="batchCount = n"
                            class="flex-1 py-1.5 rounded-lg border text-[10px] font-black transition-all"
                            :class="batchCount === n
                                ? 'border-purple-500 bg-purple-50 dark:bg-purple-900/30 text-purple-700 dark:text-purple-300 ring-1 ring-purple-500'
                                : 'border-gray-200 dark:border-gray-700 text-gray-500 hover:border-purple-300'"
                        >{{ n }}</button>
                    </div>
                    <p class="text-[9px] text-gray-400">
                        <template v-if="activeMode === 'pose'">Each selected pose × {{ batchCount }} image{{ batchCount === 1 ? '' : 's' }} = {{ selectedVariants.size * batchCount }} total.</template>
                        <template v-else>Generates {{ batchCount }} image{{ batchCount === 1 ? '' : 's' }} into the {{ activeSlotLabel }} slot.</template>
                    </p>
                </div>

                <!-- Reference image (optional user-supplied anchor) -->
                <div class="space-y-1.5">
                    <label class="text-[10px] font-black text-gray-400 uppercase tracking-widest block">Reference Image <span class="font-normal normal-case text-gray-400">(optional)</span></label>
                    <input ref="referenceFileInput" type="file" accept="image/*" class="hidden" @change="onReferenceFileSelected" />
                    <div v-if="customReferenceImageId" class="flex items-center gap-2 p-2 rounded-lg border border-purple-300 dark:border-purple-700 bg-purple-50/50 dark:bg-purple-900/20">
                        <AuthenticatedImage :src="`/api/image-studio/images/${customReferenceImageId}/thumbnail?size=120`" class="w-12 h-12 rounded object-cover border border-gray-200 dark:border-gray-700 cursor-zoom-in" title="Click to zoom" @click="openImage(customReferenceImageId)" />
                        <div class="grow min-w-0">
                            <p class="text-[10px] font-bold text-gray-700 dark:text-gray-200">Custom reference set</p>
                            <p class="text-[9px] text-gray-400 truncate">Used to anchor this generation's design.</p>
                        </div>
                        <button @click="clearCustomReference" class="text-[9px] font-bold text-red-500 uppercase hover:underline shrink-0">Remove</button>
                    </div>
                    <div class="flex gap-1.5">
                        <button @click="triggerReferenceUpload" :disabled="isUploadingReference" class="btn btn-secondary btn-xs flex-1 h-7 flex items-center justify-center gap-1 text-[10px] font-bold">
                            <IconAnimateSpin v-if="isUploadingReference" class="w-3 h-3 animate-spin" />
                            <IconPlus v-else class="w-3 h-3" />
                            <span>{{ isUploadingReference ? 'Uploading…' : 'Upload reference' }}</span>
                        </button>
                        <button @click="openPicker('reference')" class="btn btn-secondary btn-xs h-7 text-[10px] font-bold" title="Pick an existing gallery image as reference">Gallery</button>
                    </div>
                </div>

                <!-- Character consistency -->
                <div class="space-y-2 pt-1">
                    <label class="flex items-start gap-2 cursor-pointer select-none">
                        <input v-model="keepConsistent" type="checkbox" class="mt-0.5 accent-purple-600" />
                        <span class="flex flex-col">
                            <span class="text-[11px] font-bold text-gray-700 dark:text-gray-200">Keep character consistent</span>
                            <span class="text-[9px] text-gray-400 leading-snug">Condition on already-generated art so every slot depicts the same design.</span>
                        </span>
                    </label>
                    <div v-if="keepConsistent" class="flex items-center gap-2 pl-6">
                        <span class="text-[9px] font-bold uppercase tracking-wider text-gray-400 shrink-0">Strength</span>
                        <input v-model.number="referenceStrength" type="range" min="0.2" max="0.95" step="0.05" class="flex-1 accent-purple-600" />
                        <span class="text-[9px] text-gray-500 tabular-nums w-8 text-right">{{ referenceStrengthPct }}%</span>
                    </div>
                    <p v-if="keepConsistent && pickReferenceIds(activeSlot).length === 0" class="pl-6 text-[9px] text-amber-600 dark:text-amber-400">
                        No existing art yet — this first asset becomes the reference design.
                    </p>
                </div>
            </div>

            <!-- Generate button -->
            <div class="p-3 border-t border-gray-200 dark:border-gray-800 bg-gray-50/50 dark:bg-gray-900/50 shrink-0">
                <button @click="generate" :disabled="isGenerating || !canGenerate" class="btn btn-primary w-full py-3 text-xs font-black uppercase tracking-widest flex items-center justify-center gap-2 !bg-purple-600 hover:!bg-purple-700 shadow-xl shadow-purple-500/20 disabled:opacity-50">
                    <IconAnimateSpin v-if="isGenerating" class="w-4 h-4 animate-spin" />
                    <IconSparkles v-else class="w-4 h-4" />
                    <span>{{ isGenerating ? 'Generating…' : generateButtonLabel }}</span>
                </button>
            </div>
        </aside>

        <!-- ── RIGHT: ASSET LIBRARY (grouped by slot) ── -->
        <section class="grow flex flex-col min-h-0 bg-gray-50 dark:bg-gray-950 overflow-hidden">
            <div class="shrink-0 px-4 py-2.5 border-b border-gray-200 dark:border-gray-800 bg-white/70 dark:bg-gray-900/70 backdrop-blur-md flex items-center justify-between gap-3">
                <div class="min-w-0">
                    <h2 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200 truncate">
                        {{ character.name || 'Untitled Character' }}
                    </h2>
                    <p class="text-[10px] text-gray-500 dark:text-gray-400 truncate">{{ totalAssets }} asset{{ totalAssets === 1 ? '' : 's' }} across {{ occupiedSlotCount }} slot{{ occupiedSlotCount === 1 ? '' : 's' }}</p>
                </div>
                <button @click="openPicker(null)" class="btn btn-secondary btn-xs h-7 flex items-center gap-1" title="Add existing gallery images to a slot">
                    <IconPlus class="w-3 h-3" />
                    <span class="text-[10px] font-bold">Add from Gallery</span>
                </button>
            </div>

            <div class="grow overflow-y-auto custom-scrollbar p-4 space-y-3">
                <div v-for="slot in slots" :key="slot.id"
                    class="rounded-2xl border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900/60 overflow-hidden">
                    <!-- Folder header (click to collapse/expand) -->
                    <div class="flex items-center justify-between gap-2 px-3 py-2 bg-gray-50/80 dark:bg-gray-800/40 cursor-pointer select-none"
                        @click="toggleFolder(slot.id)">
                        <div class="flex items-center gap-2 min-w-0">
                            <button class="text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 shrink-0" @click.stop="toggleFolder(slot.id)" :title="isFolderCollapsed(slot.id) ? 'Expand' : 'Collapse'">
                                <IconChevronDown class="w-3.5 h-3.5 transition-transform" :class="isFolderCollapsed(slot.id) ? '-rotate-90' : ''" />
                            </button>
                            <span class="text-sm shrink-0">{{ slot.emoji }}</span>
                            <h3 class="text-[11px] font-black uppercase tracking-widest text-gray-700 dark:text-gray-200 truncate">{{ slot.label }}</h3>
                            <span class="text-[9px] font-bold text-gray-400 shrink-0">{{ character.assets[slot.id].length }}</span>
                            <IconAnimateSpin v-if="pendingCountForSlot(slot.id) > 0" class="w-3 h-3 animate-spin text-purple-500 shrink-0" />
                        </div>
                        <button @click.stop="openPicker(slot.id)" class="text-[9px] font-bold text-purple-500 uppercase hover:underline shrink-0">+ Add images</button>
                    </div>

                    <!-- Folder body (assets) -->
                    <div v-show="!isFolderCollapsed(slot.id)" class="p-3">
                        <div v-if="character.assets[slot.id].length === 0 && pendingCountForSlot(slot.id) === 0" class="text-[10px] text-gray-400 italic py-2">
                            No {{ slot.label.toLowerCase() }} assets yet — generate one above or add from your gallery.
                        </div>
                        <div v-else class="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3">
                            <div v-for="(imgId, idx) in character.assets[slot.id]" :key="imgId"
                                class="group relative rounded-2xl overflow-hidden border-2 border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 shadow-md hover:shadow-xl transition-all">
                                <AuthenticatedImage :src="`/api/image-studio/images/${imgId}/thumbnail?size=520`" class="w-full aspect-square object-cover cursor-zoom-in" title="Click to zoom" @click="openImage(imgId, character.assets[slot.id])" />
                                <span class="absolute top-1.5 left-1.5 bg-black/60 backdrop-blur text-white text-[9px] font-mono font-black px-1.5 py-0.5 rounded pointer-events-none">#{{ idx + 1 }}</span>
                                <div class="absolute inset-0 bg-gradient-to-t from-black/90 to-transparent opacity-0 group-hover:opacity-100 transition-opacity flex flex-col justify-end p-2 gap-1 pointer-events-none">
                                    <div class="flex items-center gap-1 pointer-events-auto">
                                        <button @click.stop="openEditor(imgId)" class="p-1.5 bg-white/15 hover:bg-purple-500 rounded text-white backdrop-blur" title="Edit"><IconPencil class="w-3 h-3" /></button>
                                        <button @click.stop="removeFromSlot(slot.id, imgId)" class="p-1.5 bg-white/15 hover:bg-red-500 rounded text-white backdrop-blur" title="Remove from slot"><IconTrash class="w-3 h-3" /></button>
                                        <button @click.stop="download(imgId)" class="p-1.5 bg-white/15 hover:bg-emerald-500 rounded text-white backdrop-blur" title="Download"><IconArrowDownTray class="w-3 h-3" /></button>
                                    </div>
                                </div>
                            </div>
                            <!-- Placeholder spinner tiles for the in-flight generation -->
                            <div v-for="n in pendingCountForSlot(slot.id)" :key="`pending-${slot.id}-${n}`"
                                class="relative rounded-2xl overflow-hidden border-2 border-dashed border-purple-300 dark:border-purple-700 bg-gradient-to-br from-purple-50 to-purple-100/40 dark:from-purple-950/40 dark:to-gray-900 flex flex-col items-center justify-center gap-2 aspect-square animate-pulse">
                                <IconAnimateSpin class="w-7 h-7 animate-spin text-purple-500" />
                                <span class="text-[9px] font-black uppercase tracking-widest text-purple-500/80">Generating…</span>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </section>
        </div>

        <!-- Gallery picker modal -->
        <div v-if="pickerOpen" class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4" @click.self="closePicker">
            <div class="bg-white dark:bg-gray-900 rounded-2xl shadow-2xl w-full max-w-3xl max-h-[85vh] flex flex-col overflow-hidden border border-gray-200 dark:border-gray-700">
                <div class="px-4 py-3 border-b border-gray-200 dark:border-gray-800 flex items-center justify-between shrink-0">
                    <h3 class="text-xs font-black uppercase tracking-widest text-gray-700 dark:text-gray-200">
                        <template v-if="pickerMode === 'reference'">Select Reference Image</template>
                        <template v-else>Add Images — {{ pickerSlotLabel }}</template>
                    </h3>
                    <button @click="closePicker" class="text-gray-400 hover:text-gray-700 text-lg leading-none">×</button>
                </div>
                <div v-if="pickerMode !== 'reference'" class="px-4 pt-3 shrink-0">
                    <select v-model="pickerTargetSlot" class="input-field !text-xs w-full">
                        <option v-for="slot in slots" :key="slot.id" :value="slot.id">Into slot: {{ slot.label }}</option>
                    </select>
                </div>
                <p v-else class="px-4 pt-3 text-[10px] text-gray-500 dark:text-gray-400">
                    Pick one image to anchor this generation's design, or upload a new one above.
                </p>
                <div class="grow overflow-y-auto custom-scrollbar p-3">
                    <div v-if="imageStore.isLoading" class="text-center text-xs text-gray-400 py-10">Loading gallery…</div>
                    <div v-else-if="imageStore.images.length === 0" class="text-center text-xs text-gray-400 py-10">Your gallery is empty. Generate character assets first.</div>
                    <div v-else class="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-5 gap-2">
                        <button v-for="img in imageStore.images" :key="img.id" @click="togglePickerImage(img.id)"
                            class="relative aspect-square rounded-lg overflow-hidden border-2 transition-all"
                            :class="isInTargetSlot(img.id) ? 'border-purple-500 ring-2 ring-purple-300' : 'border-transparent hover:border-gray-300'">
                            <AuthenticatedImage :src="`/api/image-studio/images/${img.id}/thumbnail?size=220`" class="w-full h-full object-cover" />
                            <span v-if="isInTargetSlot(img.id)" class="absolute top-1 right-1 bg-purple-500 text-white rounded-full w-4 h-4 flex items-center justify-center text-[9px] font-black">✓</span>
                        </button>
                    </div>
                </div>
                <div class="px-4 py-3 border-t border-gray-200 dark:border-gray-800 flex justify-end shrink-0">
                    <button @click="closePicker" class="btn btn-primary px-5 py-2 text-xs font-black uppercase tracking-wider">Done</button>
                </div>
            </div>
        </div>

        <ImageFormatExportModal
            :visible="isDownloadOpen" :default-filename="downloadFilename" :saving="isDownloading"
            title="Download Asset" @confirm="confirmDownload" @close="isDownloadOpen = false"
        />
    </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useCharacterStore, ASSET_SLOTS as SLOTS, SLOT_IDS } from '../../stores/character';
import { useImageStore } from '../../stores/images';
import { useUiStore } from '../../stores/ui';
import { useAuthStore } from '../../stores/auth';
import AuthenticatedImage from '../ui/AuthenticatedImage.vue';
import ImageFormatExportModal from '../modals/ImageFormatExportModal.vue';
import { exportImageBlobAsFormat } from '../../services/imageExport';
import apiClient from '../../services/api';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconChevronDown from '../../assets/icons/IconChevronDown.vue';
import IconArrowDownTray from '../../assets/icons/IconArrowDownTray.vue';

const emit = defineEmits(['request-edit']);
const characterStore = useCharacterStore();
const imageStore = useImageStore();
const uiStore = useUiStore();
const authStore = useAuthStore();

const { character, activeProjectId, isLoadingCharacter } = storeToRefs(characterStore);
const slots = SLOTS;

// Open the global zoom/pan image viewer for a given image id.
// `ids` is the sibling list so the user can navigate between related assets.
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

const extraNotes = ref('');

const visualStyles = [
    { id: 'painterly', emoji: '🎨', label: 'Painterly' },
    { id: 'anime',     emoji: '🌸', label: 'Anime' },
    { id: 'realistic', emoji: '📷', label: 'Realistic' },
    { id: 'pixelart',  emoji: '🟦', label: 'Pixel Art' },
    { id: 'comic',     emoji: '💥', label: 'Comic' },
    { id: '3d',        emoji: '🧊', label: '3D / CGI' },
];

// Each generation mode writes into a single slot.
const generateModes = [
    { id: 'closeup',    emoji: '👤', label: 'Close-up',    slot: 'closeup' },
    { id: 'fullbody',   emoji: '🧍', label: 'Full Body',   slot: 'fullbody' },
    { id: 'turnaround', emoji: '🔄', label: 'Turnaround',  slot: 'turnaround' },
    { id: 'pose',       emoji: '🏃', label: 'Poses',       slot: 'pose' },
    { id: 'tile',       emoji: '🎮', label: 'Tile',        slot: 'tile' },
    { id: 'asset3d',    emoji: '🧊', label: '3D / Asset',  slot: 'asset3d' },
];

const activeMode = ref('closeup');
const activeSlot = computed(() => generateModes.find(m => m.id === activeMode.value)?.slot || 'closeup');
const activeSlotLabel = computed(() => {
    const slot = slots.find(s => s.id === activeSlot.value);
    return slot ? slot.label : 'Close-up';
});

const selectedVariants = ref(new Set(['idle']));

const poses = [
    { id: 'idle',     emoji: '🧍', label: 'Idle',     prompt: 'relaxed idle stance, weight on one leg, arms at sides, chest facing camera' },
    { id: 'walk',     emoji: '🚶', label: 'Walk',     prompt: 'mid-walk cycle, one leg forward, opposite arm swing, natural momentum' },
    { id: 'run',      emoji: '🏃', label: 'Run',      prompt: 'full sprint cycle, aggressive forward lean, arms pumping, determined face' },
    { id: 'attack',   emoji: '⚔️', label: 'Attack',   prompt: 'powerful attack stance, weapon raised, dynamic weight transfer, fierce expression' },
    { id: 'block',    emoji: '🛡️', label: 'Block',    prompt: 'defensive guard stance, forearms crossed, braced against impact' },
    { id: 'cast',     emoji: '✨', label: 'Cast',     prompt: 'spellcasting pose, arms extended forward, fingers splayed, glowing magic aura' },
    { id: 'victory',  emoji: '🏆', label: 'Victory',  prompt: 'triumphant victory pose, weapon raised high, head lifted, confident stance' },
    { id: 'defeat',   emoji: '💀', label: 'Defeat',   prompt: 'defeated kneeling pose, head bowed, arms limp, exhausted body language' },
    { id: 'jump',     emoji: '⬆️', label: 'Jump',     prompt: 'mid-air jumping pose, legs tucked, arms extended, dynamic motion energy' },
];

const tileSize = ref('64x64');
const asset3dType = ref('glb');

// Character consistency: condition each new generation on the character's
// already-generated art so the design does not drift between slots (a close-up
// should depict the SAME character as the full body, poses the same design,
// etc.). When off, generation is pure text-to-image.
const keepConsistent = ref(true);
const referenceStrength = ref(0.65);
const referenceStrengthPct = computed(() => Math.round(referenceStrength.value * 100));

// Number of images to generate per click (batch count). Pose mode ignores this
// and generates one image per selected pose variant instead.
const batchCount = ref(2);
const isUploadingReference = ref(false);

// Optional user-supplied reference image (id in the gallery) used to anchor
// style/design. Takes precedence over the auto-picked slot art when set.
const customReferenceImageId = ref(null);
const referenceFileInput = ref(null);

function clearCustomReference() {
    customReferenceImageId.value = null;
}

function triggerReferenceUpload() {
    referenceFileInput.value?.click();
}

async function onReferenceFileSelected(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    isUploadingReference.value = true;
    try {
        const beforeIds = new Set((imageStore.images || []).map(i => i.id));
        await imageStore.uploadImages([file]);
        const uploaded = (imageStore.images || []).find(i => !beforeIds.has(i.id));
        if (uploaded) {
            customReferenceImageId.value = uploaded.id;
        } else {
            uiStore.addNotification('Reference upload did not return an image.', 'warning');
        }
    } catch (e) {
        uiStore.addNotification('Could not upload reference image.', 'error');
    } finally {
        isUploadingReference.value = false;
        if (event.target) event.target.value = '';
    }
}



/**
 * Pick the image ids to use as visual references for a target slot.
 *
 * Priority (best design fidelity first):
 *   1. full-body  – the canonical reference for the whole character
 *   2. close-up   – face/detail anchor
 *   3. turnaround – multi-view reference
 *   4. any other slot that already has art
 * The target slot's own images are only used when nothing else exists so a
 * regeneration of the same slot still anchors on the established design.
 */
function pickReferenceIds(targetSlot) {
    const assets = character.value.assets || {};
    const priority = ['fullbody', 'closeup', 'turnaround', 'pose', 'asset3d', 'tile'];
    const ordered = priority.filter(s => s !== targetSlot).concat([targetSlot, 'fullbody', 'closeup']);
    const ids = [];
    for (const slot of ordered) {
        const list = assets[slot] || [];
        if (list.length) {
            // One strong reference is enough and avoids confusing the model;
            // include at most two for extra identity signal.
            ids.push(...list.slice(0, 2));
            break;
        }
    }
    return ids;
}

const totalAssets = computed(() => SLOT_IDS.reduce((n, slot) => n + (character.value.assets[slot]?.length || 0), 0));
const occupiedSlotCount = computed(() => SLOT_IDS.filter(slot => (character.value.assets[slot]?.length || 0) > 0).length);

function selectStyle(id) {
    character.value.style = id;
    characterStore.scheduleSave();
}

function toggleVariant(id) {
    const s = selectedVariants.value;
    if (s.has(id)) s.delete(id); else s.add(id);
    selectedVariants.value = new Set(s);
}
function toggleAllVariants() {
    if (selectedVariants.value.size === poses.length) {
        selectedVariants.value = new Set();
    } else {
        selectedVariants.value = new Set(poses.map(v => v.id));
    }
}

// ── Prompt builder ──
function stylePrefix() {
    const map = {
        painterly: 'digital painting, expressive brushwork, rich painterly shading, illustration masterpiece',
        anime:     'anime illustration, crisp cel-shading, expressive eyes, vibrant clean lineart',
        realistic: 'photorealistic, ultra-detailed, natural lighting, lifelike textures, photographic quality',
        pixelart:  'pixel art, retro 16-bit aesthetic, limited color palette, clean pixel-perfect shapes',
        comic:     'comic book illustration, bold black ink linework, flat vibrant colors, halftone shading',
        '3d':      'polished 3D render, CGI quality, PBR materials, raytraced lighting, Octane quality',
    };
    return map[character.value.style] || map.painterly;
}

function characterPrefix() {
    const name = character.value.name ? `${character.value.name}, ` : '';
    const desc = character.value.description || 'a character';
    const notes = extraNotes.value.trim() ? `, ${extraNotes.value.trim()}` : '';
    return `${name}${desc}${notes}`;
}

function buildPrompt(mode) {
    const base = `${stylePrefix()}, ${characterPrefix()}`;
    if (mode === 'closeup') {
        return `${base}, close-up head-and-shoulders portrait, centered composition, soft studio lighting, simple background, highly detailed face`;
    }
    if (mode === 'fullbody') {
        return `${base}, full-body standing reference, straight A-pose, arms slightly out, feet shoulder-width apart, neutral expression, clean solid background, entire body visible head to feet`;
    }
    if (mode === 'turnaround') {
        return `${base}, character turnaround sheet, front view, side view and back view arranged side by side, consistent proportions, clean solid background, technical model sheet`;
    }
    if (mode === 'tile') {
        const size = tileSize.value.split('x')[0];
        return `${base}, isometric game sprite, top-down view, ${size}×${size} tile format, vibrant readable silhouette, simple background, centered composition, clean pixel detail`;
    }
    if (mode === 'asset3d') {
        const kind = {
            glb:          'full 3D character model reference sheet, front + side + back views',
            pose:         'reference pose sheet with T-pose, A-pose and rig-ready gestures',
            material:     'PBR material reference sheet, closeups of skin, fabric, metal, fur textures',
            turntable:    'turntable angle sheet, 8 evenly rotated views around the character',
            reference:    'multi-angle reference model sheet, front, side, back, 3/4 perspective views'
        }[asset3dType.value];
        return `${base}, ${kind}, clean solid background, technical illustration style, uniform lighting, professional 3D asset reference document`;
    }
    return base;
}

// ── Generation ──
const isGenerating = ref(false);

// While a generation is in flight, the target slot shows this many placeholder
// "spinner" tiles so the user gets immediate visual feedback exactly where the
// new images will land. Cleared as soon as the batch resolves.
const pendingGeneration = ref(null); // { slot: string, count: number } | null

function pendingCountForSlot(slotId) {
    const pending = pendingGeneration.value;
    if (!pending || pending.slot !== slotId) return 0;
    return pending.count;
}

// Asset library "subfolders": one collapsible folder per slot category so the
// images are visually organised by kind (Full Body, Close-up, …) instead of a
// single flat wall. All folders start expanded.
const collapsedFolders = ref(new Set());
function toggleFolder(slotId) {
    const s = new Set(collapsedFolders.value);
    if (s.has(slotId)) s.delete(slotId); else s.add(slotId);
    collapsedFolders.value = s;
}
function isFolderCollapsed(slotId) {
    return collapsedFolders.value.has(slotId);
}

const canGenerate = computed(() => !!(character.value.name.trim() || character.value.description.trim()));
const wantsPoseBatch = computed(() => activeMode.value === 'pose');

const generateButtonLabel = computed(() => {
    if (activeMode.value === 'pose') {
        const total = selectedVariants.value.size * batchCount.value;
        return `Generate ${total} Pose${total === 1 ? '' : 's'}`;
    }
    return `Generate ${batchCount.value} ${activeSlotLabel.value} image${batchCount.value === 1 ? '' : 's'}`;
});

async function generate() {
    if (!authStore.user?.tti_binding_model_name) {
        uiStore.addNotification('Configure a TTI model first.', 'warning');
        return;
    }
    if (wantsPoseBatch.value && selectedVariants.value.size === 0) {
        uiStore.addNotification('Select at least one pose.', 'warning');
        return;
    }
    isGenerating.value = true;
    const perBatch = Math.max(1, Math.min(8, Number(batchCount.value) || 1));
    const targetSlot = activeSlot.value;
    const targetSlotLabel = activeSlotLabel.value;
    const expectedCount = wantsPoseBatch.value
        ? Math.max(1, selectedVariants.value.size) * perBatch
        : perBatch;
    pendingGeneration.value = { slot: targetSlot, count: expectedCount };

    // Anchor every generation on the character's existing art so the design
    // stays identical across slots. A user-supplied reference image takes
    // precedence and is always included first; auto-picked slot art is added
    // when consistency mode is on. Only sent when there is at least one ref.
    const referenceIds = [];
    if (customReferenceImageId.value) referenceIds.push(customReferenceImageId.value);
    if (keepConsistent.value) {
        for (const id of pickReferenceIds(targetSlot)) {
            if (!referenceIds.includes(id)) referenceIds.push(id);
        }
    }
    const referenceFields = referenceIds.length
        ? { reference_image_ids: referenceIds.slice(0, 4), reference_strength: referenceStrength.value }
        : {};

    // Each generateImage() call resolves with the ACTUAL image records produced
    // by that task — no polling, no races. We accumulate their ids and assign
    // them to the slot once all requests for this click have finished.
    const newIds = [];
    const collect = (images) => {
        for (const img of images || []) {
            if (img?.id && !newIds.includes(img.id)) newIds.push(img.id);
        }
    };

    try {
        if (wantsPoseBatch.value) {
            const chosen = poses.filter(v => selectedVariants.value.has(v.id));
            for (const variant of chosen) {
                const prompt = `${stylePrefix()}, ${characterPrefix()}, ${variant.prompt}, full body view, centered composition, clean background`;
                collect(await imageStore.generateImage({
                    prompt,
                    negative_prompt: 'blurry, deformed anatomy, inconsistent character, extra limbs, bad proportions, low quality',
                    model: authStore.user.tti_binding_model_name,
                    size: '1024x1024',
                    n: perBatch,
                    discussion_id: activeProjectId.value || undefined,
                    ...referenceFields,
                }));
            }
        } else {
            const sizeValue = activeMode.value === 'tile' ? tileSize.value : '1024x1024';
            collect(await imageStore.generateImage({
                prompt: buildPrompt(activeMode.value),
                negative_prompt: 'blurry, deformed anatomy, inconsistent character, extra limbs, ugly, low resolution',
                model: authStore.user.tti_binding_model_name,
                size: sizeValue,
                n: perBatch,
                discussion_id: activeProjectId.value || undefined,
                ...referenceFields,
            }));
        }

        if (newIds.length) {
            await characterStore.assignSlotBatch(targetSlot, newIds);
            uiStore.addNotification(`Added ${newIds.length} asset(s) to ${targetSlotLabel}.`, 'success', 2500);
        } else {
            uiStore.addNotification('No images were produced. Check the task manager for details.', 'warning');
        }
    } catch (e) {
        console.warn('Character generation failed:', e);
        uiStore.addNotification('Character generation failed.', 'error');
    } finally {
        isGenerating.value = false;
        pendingGeneration.value = null;
    }
}

// ── Slot picker ──
const pickerOpen = ref(false);
const pickerSlot = ref(null);         // slot the "+ Add images" button targeted (or null)
const pickerTargetSlot = ref('closeup');
// Picker can either add images into a slot ("slot") or select one image as the
// custom generation reference ("reference").
const pickerMode = ref('slot');

const pickerSlotLabel = computed(() => {
    if (pickerMode.value === 'reference') return 'Reference Image';
    const slot = slots.find(s => s.id === pickerTargetSlot.value);
    return slot ? slot.label : '';
});

function openPicker(slotId) {
    pickerOpen.value = true;
    if (slotId === 'reference') {
        pickerMode.value = 'reference';
        pickerSlot.value = null;
    } else {
        pickerMode.value = 'slot';
        pickerSlot.value = slotId || activeSlot.value;
        pickerTargetSlot.value = slotId || activeSlot.value;
    }
    if (!imageStore.images.length) imageStore.fetchImages();
}
function closePicker() {
    pickerOpen.value = false;
    pickerSlot.value = null;
    pickerMode.value = 'slot';
}

function isInTargetSlot(imageId) {
    if (pickerMode.value === 'reference') return customReferenceImageId.value === imageId;
    return (character.value.assets[pickerTargetSlot.value] || []).includes(imageId);
}
function togglePickerImage(imageId) {
    if (pickerMode.value === 'reference') {
        // Single-select: picking an image sets it as the reference (click again clears).
        customReferenceImageId.value = customReferenceImageId.value === imageId ? null : imageId;
        return;
    }
    characterStore.toggleSlotAsset(pickerTargetSlot.value, imageId);
}
function removeFromSlot(slot, imageId) {
    characterStore.toggleSlotAsset(slot, imageId);
}

// ── Asset actions ──
function openEditor(imgId) {
    if (imgId) emit('request-edit', imgId);
}

const isDownloadOpen = ref(false);
const isDownloading = ref(false);
const downloadTarget = ref(null);
const downloadFilename = computed(() => {
    const img = downloadTarget.value;
    if (!img) return 'character';
    const n = character.value.name ? character.value.name.replace(/\s+/g, '_') : 'character';
    return `${n}_${img.slice(0, 6)}`;
});

function download(imgId) { downloadTarget.value = imgId; isDownloadOpen.value = true; }

async function confirmDownload({ format, quality, filename }) {
    if (!downloadTarget.value) return;
    isDownloading.value = true;
    try {
        const res = await apiClient.get(`/api/image-studio/images/${downloadTarget.value}/file`, { responseType: 'blob' });
        const { filename: saved } = await exportImageBlobAsFormat(res.data, { format, quality, filename });
        uiStore.addNotification(`Downloaded ${saved}`, 'success', 2000);
        isDownloadOpen.value = false;
    } catch (e) {
        uiStore.addNotification('Download failed.', 'error');
    } finally {
        isDownloading.value = false;
    }
}

// ── Project synchronization ──
watch(activeProjectId, (id) => {
    if (id) characterStore.loadProject(id);
});

async function onNewCharacterEvent() {
    // Fired by the sidebar's collapsed "+" button while inside Character Studio.
    const { confirmed, value } = await uiStore.showConfirmation({
        title: 'New Character',
        message: 'Name your character folder:',
        confirmText: 'Create',
        inputType: 'text',
        inputPlaceholder: 'Character Name',
    });
    if (!confirmed) return;
    try {
        const project = await characterStore.createProject((value || '').trim() || 'New Character');
        if (project?.id) characterStore.activeProjectId = project.id;
    } catch (e) {
        console.warn('Could not create the character folder:', e);
    }
}

onMounted(() => {
    if (!imageStore.images.length) imageStore.fetchImages();
    if (activeProjectId.value) characterStore.loadProject(activeProjectId.value);
    window.addEventListener('lollms:new-character', onNewCharacterEvent);
});

onUnmounted(() => {
    window.removeEventListener('lollms:new-character', onNewCharacterEvent);
});
</script>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>

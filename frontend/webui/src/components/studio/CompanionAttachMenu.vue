<!-- frontend/webui/src/components/studio/CompanionAttachMenu.vue -->
<script setup>
/**
 * Reusable attachment menu for the Apps Studio companion composer.
 *
 * Mirrors the workspace/ingest popover of ChatInput.vue (upload file, upload
 * image, import from the internet, write a new file, plus RAG datastores, skills,
 * notes and MCP tools) and reuses the exact same store calls, so the companion
 * and the main composer persist attachments through one code path.
 *
 * The panel opens UPWARD because it is rendered inside a composer pinned to the
 * bottom of the screen.
 */
import { ref, computed, watch, onMounted, onUnmounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useRouter } from 'vue-router';

import { useDiscussionsStore } from '../../stores/discussions';
import { useDataStore } from '../../stores/data';
import { useUiStore } from '../../stores/ui';
import { useNotesStore } from '../../stores/notes';
import { useSkillsStore } from '../../stores/skills';

import IconPlus from '../../assets/icons/IconPlus.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconPhoto from '../../assets/icons/IconPhoto.vue';
import IconWeb from '../../assets/icons/ui/IconWeb.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconDatabase from '../../assets/icons/IconDatabase.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconMcp from '../../assets/icons/IconMcp.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconCircle from '../../assets/icons/IconCircle.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';

const props = defineProps({
    discussionId: { type: String, required: true },
    disabled: { type: Boolean, default: false },
});

const emit = defineEmits(['attached', 'attach-images']);

const discussionsStore = useDiscussionsStore();
const dataStore = useDataStore();
const uiStore = useUiStore();
const notesStore = useNotesStore();
const skillsStore = useSkillsStore();
const router = useRouter();

const dStoreRefs = storeToRefs(discussionsStore);
const { availableRagStores, userMcps, systemMcps } = storeToRefs(dataStore);
const { notes } = storeToRefs(notesStore);
const { skills } = storeToRefs(skillsStore);

const activeDiscussion = computed(() => dStoreRefs.activeDiscussion?.value || null);
const activeDiscussionArtefacts = computed(() => dStoreRefs.activeDiscussionArtefacts?.value || []);

// -- Menu state --------------------------------------------------------------
const isOpen = ref(false);
const menuRef = ref(null);
const rootRef = ref(null);
// 'attach' | 'context' | 'skills' | 'notes' | 'tools'
const activeTab = ref('attach');

// The contract is the `discussionId` prop: the companion always passes the app
// discussion it owns, and `activeDiscussion` is the store's GLOBAL selection
// (which may still be another chat, or briefly null while the app discussion
// loads). Gating on the store ref made the "+" permanently disabled there.
const isDisabled = computed(() => props.disabled || !props.discussionId);

// True when at least one non-ingest selection is active, so the toggle can show
// a dot even while the panel is closed.
const hasActiveContext = computed(() => {
    const rag = (activeDiscussion.value?.rag_datastore_ids || []).length;
    const tools = (activeDiscussion.value?.active_tools || []).length;
    if (rag > 0 || tools > 0) return true;
    return (activeDiscussionArtefacts.value || []).some(
        a => a.is_loaded && (a.artefact_type === 'note' || a.artefact_type === 'skill')
    );
});

function toggleMenu() {
    if (isDisabled.value) return;
    isOpen.value = !isOpen.value;
    if (isOpen.value) refreshLists();
}

function closeMenu() {
    isOpen.value = false;
}

function selectTab(tab) {
    activeTab.value = tab;
    refreshLists();
}

/** Refresh the lists the active tab reads, so it is never stale. */
function refreshLists() {
    notesStore.fetchNotes();
    skillsStore.fetchSkills();
    dataStore.fetchMcps();
    if ((availableRagStores.value || []).length === 0) {
        dataStore.fetchDataStores();
    }
}

// -- Uploads (same path as ChatInput.handleFilesInput) -----------------------
const fileInput = ref(null);
const imageInput = ref(null);
// ChatInput's default ingestion mode for the generic document file-input.
const UPLOAD_PDF_MODE = 'text_images';
const isUploading = ref(false);

function triggerFileUpload() {
    fileInput.value?.click();
}

function triggerImageUpload() {
    imageInput.value?.click();
}

/**
 * Allow a parent composer (e.g. the apps companion) to route pasted/blurted
 * files through the same upload pipeline as the file picker.
 */
function attachFiles(files) {
    return handleFilesInput(files);
}

defineExpose({ attachFiles });

async function handleFilesInput(files) {
    if (!files || files.length === 0) return;

    // Images are VISION attachments, not workspace artefacts: they must ride
    // the composer's `image_files` payload on the next turn (the same contract
    // ChatInput uses). Staging them into a discussion artefact would file them
    // in the workspace and the model would never SEE them. Hand them up to the
    // parent overlay, which owns the pending-image queue.
    const images = files.filter(file => String(file?.type || '').startsWith('image/'));
    const others = files.filter(file => !String(file?.type || '').startsWith('image/'));

    if (images.length > 0) {
        emit('attach-images', images);
        closeMenu();
    }
    if (others.length === 0) return;

    if (!activeDiscussion.value) {
        await discussionsStore.createNewDiscussion();
    }
    if (!activeDiscussion.value) return;

    isUploading.value = true;
    try {
        await Promise.all(
            others.map(file =>
                discussionsStore.addArtefact({
                    discussionId: activeDiscussion.value.id,
                    file,
                    extractImages: true,
                    auto_load: true,
                    pdfMode: UPLOAD_PDF_MODE,
                })
            )
        );
        await discussionsStore.fetchArtefacts(activeDiscussion.value.id);
        await discussionsStore.fetchContextStatus(activeDiscussion.value.id);
        emit('attached');
        closeMenu();
    } catch (e) {
        uiStore.addNotification('Could not attach the selected file(s).', 'error');
    } finally {
        isUploading.value = false;
    }
}

async function handleFileUpload(event) {
    const files = Array.from(event.target.files || []);
    event.target.value = '';
    await handleFilesInput(files);
}

async function handleImageUpload(event) {
    const files = Array.from(event.target.files || []);
    event.target.value = '';
    await handleFilesInput(files);
}

// -- Internet / manual artefact (same modals as ChatInput) -------------------
function handleImportFromInternet() {
    if (!props.discussionId) {
        uiStore.addNotification('Please start a discussion first.', 'warning');
        return;
    }
    uiStore.openModal('importFromInternet', { discussionId: props.discussionId, mode: 'url' });
    closeMenu();
}

function handleCreateManualArtefact() {
    if (!props.discussionId) {
        uiStore.addNotification('Please start a discussion first.', 'warning');
        return;
    }
    uiStore.openModal('createArtefact', { discussionId: props.discussionId });
    closeMenu();
}

// -- RAG datastores (mirrors ChatInput.ragStoreSelection / toggleRagStore) ---
const ragStoreSelection = computed({
    get: () => activeDiscussion.value?.rag_datastore_ids || [],
    set: (newIds) => {
        if (activeDiscussion.value) {
            discussionsStore.updateDiscussionRagStores({
                discussionId: activeDiscussion.value.id,
                ragDatastoreIds: newIds,
            });
        }
    },
});

function toggleRagStore(storeId) {
    const current = new Set(ragStoreSelection.value || []);
    if (current.has(storeId)) current.delete(storeId);
    else current.add(storeId);
    ragStoreSelection.value = Array.from(current);
    emit('attached');
}

function isRagSelected(storeId) {
    return (ragStoreSelection.value || []).includes(storeId);
}

function openDatastoresStudio() {
    router.push('/datastores');
    closeMenu();
}

async function handleOpenCreateDatastoreModal() {
    if (!activeDiscussion.value) {
        uiStore.addNotification('Please start a discussion first.', 'warning');
        return;
    }
    uiStore.openModal('createDataStoreFromArtefacts', {
        discussionId: activeDiscussion.value.id,
        initialMode: 'create',
        titles: [],
    });
    closeMenu();
}

// -- Skills (mirrors ChatInput.handleToggleSkillInDiscussion) ----------------
function isSkillActiveInContext(skill) {
    if (!skill) return false;
    const inArtefacts = (activeDiscussionArtefacts.value || []).some(
        a =>
            (a.title === skill.name || a.title === `${skill.name}.md`) &&
            a.artefact_type === 'skill' &&
            a.is_loaded
    );
    const inAttached = (discussionsStore.attachedSkills || []).some(
        s => s.id === skill.id || s.name === skill.name
    );
    return inArtefacts || inAttached;
}

async function handleToggleSkillInDiscussion(skill) {
    if (!activeDiscussion.value) {
        await discussionsStore.createNewDiscussion();
    }
    if (!activeDiscussion.value) return;

    const existingArt = (activeDiscussionArtefacts.value || []).find(
        a => (a.title === skill.name || a.title === `${skill.name}.md`) && a.artefact_type === 'skill'
    );
    if (existingArt) {
        if (existingArt.is_loaded) {
            await discussionsStore.unloadArtefactFromContext({
                discussionId: activeDiscussion.value.id,
                artefactTitle: existingArt.title,
                version: existingArt.version,
            });
            uiStore.addNotification(`Skill '${skill.name}' unloaded from context.`, 'info');
        } else {
            await discussionsStore.loadArtefactToContext({
                discussionId: activeDiscussion.value.id,
                artefactTitle: existingArt.title,
                version: existingArt.version,
            });
            uiStore.addNotification(`Skill '${skill.name}' loaded into context.`, 'success');
        }
    } else {
        await discussionsStore.addSkillAsArtefact(skill);
    }
    emit('attached');
}

// -- Notes (mirrors ChatInput.handleToggleNoteInDiscussion) ------------------
function isNoteActiveInContext(note) {
    if (!note || !activeDiscussionArtefacts.value) return false;
    return activeDiscussionArtefacts.value.some(
        a => a.title === note.title && a.artefact_type === 'note' && a.is_loaded
    );
}

async function handleToggleNoteInDiscussion(note) {
    if (!activeDiscussion.value) {
        await discussionsStore.createNewDiscussion();
    }
    if (!activeDiscussion.value) return;

    const existing = (activeDiscussionArtefacts.value || []).find(
        a => a.title === note.title && a.artefact_type === 'note'
    );
    if (existing) {
        if (existing.is_loaded) {
            await discussionsStore.unloadArtefactFromContext({
                discussionId: activeDiscussion.value.id,
                artefactTitle: existing.title,
                version: existing.version,
            });
            uiStore.addNotification(`Note '${note.title}' excluded from prompt context.`, 'info');
        } else {
            await discussionsStore.loadArtefactToContext({
                discussionId: activeDiscussion.value.id,
                artefactTitle: existing.title,
                version: existing.version,
            });
            uiStore.addNotification(`Note '${note.title}' loaded into prompt context.`, 'success');
        }
    } else {
        await discussionsStore.addNoteAsArtefact(note);
    }
    emit('attached');
}

// -- MCP tools (mirrors ChatInput.selectedMcps / toggleMcpSelection) ---------
const allAvailableMcps = computed(() => [
    ...(userMcps.value || []),
    ...(systemMcps.value || []),
]);

const selectedMcps = computed({
    get: () => activeDiscussion.value?.active_tools || [],
    set: (newSelection) => {
        if (activeDiscussion.value) {
            discussionsStore.updateDiscussionMcps({
                discussionId: activeDiscussion.value.id,
                mcp_tool_ids: newSelection,
            });
        }
    },
});

async function toggleMcpSelection(mcpName) {
    if (!activeDiscussion.value) {
        await discussionsStore.createNewDiscussion();
    }
    if (!activeDiscussion.value) return;

    const current = new Set(selectedMcps.value || []);
    if (current.has(mcpName)) current.delete(mcpName);
    else current.add(mcpName);
    selectedMcps.value = Array.from(current);
    emit('attached');
}

function isMcpSelected(mcp) {
    return (
        (selectedMcps.value || []).includes(mcp.name) ||
        (selectedMcps.value || []).includes(mcp.id)
    );
}

// -- Search filters ----------------------------------------------------------
const noteSearchTerm = ref('');
const skillSearchTerm = ref('');
const mcpSearchTerm = ref('');

const filteredNotes = computed(() => {
    const list = notesStore.notes || [];
    if (!noteSearchTerm.value.trim()) return list;
    const q = noteSearchTerm.value.toLowerCase().trim();
    return list.filter(
        n =>
            (n.title || '').toLowerCase().includes(q) ||
            (n.content || '').toLowerCase().includes(q)
    );
});

const filteredSkills = computed(() => {
    const list = skillsStore.skills || [];
    if (!skillSearchTerm.value.trim()) return list;
    const q = skillSearchTerm.value.toLowerCase().trim();
    return list.filter(
        s =>
            (s.name || '').toLowerCase().includes(q) ||
            (s.description || '').toLowerCase().includes(q) ||
            (s.category || '').toLowerCase().includes(q)
    );
});

const filteredPersonalMcps = computed(() => {
    const list = userMcps.value || [];
    if (!mcpSearchTerm.value.trim()) return list;
    const q = mcpSearchTerm.value.toLowerCase().trim();
    return list.filter(
        m =>
            (m.name || '').toLowerCase().includes(q) ||
            (m.description || '').toLowerCase().includes(q) ||
            (m.url || '').toLowerCase().includes(q)
    );
});

const filteredSystemMcps = computed(() => {
    const list = systemMcps.value || [];
    if (!mcpSearchTerm.value.trim()) return list;
    const q = mcpSearchTerm.value.toLowerCase().trim();
    return list.filter(
        m =>
            (m.name || '').toLowerCase().includes(q) ||
            (m.description || '').toLowerCase().includes(q) ||
            (m.url || '').toLowerCase().includes(q)
    );
});

// -- Outside click / Escape --------------------------------------------------
function handleOutsideClick(event) {
    if (!isOpen.value) return;
    if (rootRef.value && !rootRef.value.contains(event.target)) {
        closeMenu();
    }
}

function handleKeydown(event) {
    if (event.key === 'Escape' && isOpen.value) {
        closeMenu();
    }
}

/** Keep a click inside the panel from bubbling to the composer. */
function stop(event) {
    event.stopPropagation();
}

watch(
    () => props.discussionId,
    () => {
        // A different discussion means different selections: drop cached state.
        closeMenu();
        noteSearchTerm.value = '';
        skillSearchTerm.value = '';
        mcpSearchTerm.value = '';
    }
);

watch(
    () => props.disabled,
    (disabled) => {
        if (disabled) closeMenu();
    }
);

onMounted(() => {
    document.addEventListener('mousedown', handleOutsideClick);
    document.addEventListener('keydown', handleKeydown);
});

onUnmounted(() => {
    document.removeEventListener('mousedown', handleOutsideClick);
    document.removeEventListener('keydown', handleKeydown);
});
</script>

<template>
    <div ref="rootRef" class="relative shrink-0">
        <!-- "+" trigger: same box as the send / effort buttons. -->
        <button
            type="button"
            @click="toggleMenu"
            :disabled="isDisabled"
            :aria-expanded="isOpen ? 'true' : 'false'"
            aria-haspopup="true"
            aria-label="Attach files, notes, skills, tools or datastores to this discussion"
            class="attach-trigger h-9 w-9 flex items-center justify-center rounded-lg border transition-colors relative"
            :class="isOpen ? 'attach-trigger--active' : ''"
            title="Attach to this discussion"
        >
            <IconPlus class="w-4 h-4" />
            <span
                v-if="hasActiveContext"
                class="attach-dot"
                aria-hidden="true"
            ></span>
        </button>

        <!-- Panel: opens UPWARD because the composer sits at the screen bottom. -->
        <div
            v-if="isOpen"
            ref="menuRef"
            @mousedown="stop"
            @click.stop
            @keydown.stop
            class="attach-panel absolute bottom-full right-0 mb-2 w-[min(92vw,380px)] max-h-[70vh] flex flex-col rounded-2xl border border-border-main bg-bg-card shadow-2xl overflow-hidden z-50"
            role="dialog"
            aria-label="Attachment menu"
        >
            <!-- Tabs -->
            <div class="shrink-0 flex items-center gap-1 px-2 pt-2 pb-1 overflow-x-auto custom-scrollbar border-b border-border-main">
                <button
                    type="button"
                    @click="selectTab('attach')"
                    class="attach-tab"
                    :class="activeTab === 'attach' ? 'attach-tab--active' : ''"
                > Attach</button>
                <button
                    type="button"
                    @click="selectTab('context')"
                    class="attach-tab"
                    :class="activeTab === 'context' ? 'attach-tab--active' : ''"
                ><IconDatabase class="w-3 h-3" /> RAG</button>
                <button
                    type="button"
                    @click="selectTab('skills')"
                    class="attach-tab"
                    :class="activeTab === 'skills' ? 'attach-tab--active' : ''"
                ><IconSparkles class="w-3 h-3" /> Skills</button>
                <button
                    type="button"
                    @click="selectTab('notes')"
                    class="attach-tab"
                    :class="activeTab === 'notes' ? 'attach-tab--active' : ''"
                ><IconPencil class="w-3 h-3" /> Notes</button>
                <button
                    type="button"
                    @click="selectTab('tools')"
                    class="attach-tab"
                    :class="activeTab === 'tools' ? 'attach-tab--active' : ''"
                ><IconMcp class="w-3 h-3" /> Tools</button>
            </div>

            <div class="grow min-h-0 overflow-y-auto custom-scrollbar p-2.5 space-y-2">
                <!-- Tab: Attach (ingestion) -->
                <template v-if="activeTab === 'attach'">
                    <div class="attach-section-title">Ingest</div>
                    <div class="grid grid-cols-2 gap-1.5">
                        <button type="button" @click="triggerFileUpload" class="attach-tile">
                            <IconFolder class="w-4 h-4 text-emerald-500 shrink-0" />
                            <div class="min-w-0">
                                <p class="attach-tile__name">Upload file</p>
                                <p class="attach-tile__hint">Any file type</p>
                            </div>
                        </button>
                        <button type="button" @click="triggerImageUpload" class="attach-tile">
                            <IconPhoto class="w-4 h-4 text-purple-500 shrink-0" />
                            <div class="min-w-0">
                                <p class="attach-tile__name">Upload image</p>
                                <p class="attach-tile__hint">For vision</p>
                            </div>
                        </button>
                        <button type="button" @click="handleImportFromInternet" class="attach-tile">
                            <IconWeb class="w-4 h-4 text-cyan-500 shrink-0" />
                            <div class="min-w-0">
                                <p class="attach-tile__name">From the internet</p>
                                <p class="attach-tile__hint">Web, Wiki, YouTube</p>
                            </div>
                        </button>
                        <button type="button" @click="handleCreateManualArtefact" class="attach-tile">
                            <IconPencil class="w-4 h-4 text-orange-500 shrink-0" />
                            <div class="min-w-0">
                                <p class="attach-tile__name">Write a new file</p>
                                <p class="attach-tile__hint">Blank artefact</p>
                            </div>
                        </button>
                    </div>
                    <p v-if="isUploading" class="attach-muted flex items-center gap-1.5">
                        <span class="attach-spinner"></span>
                        Uploading...
                    </p>
                </template>

                <!-- Tab: RAG datastores -->
                <template v-else-if="activeTab === 'context'">
                    <div class="attach-section-title">RAG datastores</div>
                    <button
                        type="button"
                        @click="handleOpenCreateDatastoreModal"
                        class="attach-row attach-row--dashed text-green-600 dark:text-green-400"
                    >
                        <span class="font-bold text-[10px]">+ Create new DataStore</span>
                    </button>
                    <button
                        v-for="store in availableRagStores"
                        :key="store.id"
                        type="button"
                        @click="toggleRagStore(store.id)"
                        class="attach-row"
                        :class="isRagSelected(store.id) ? 'attach-row--on' : ''"
                    >
                        <span class="truncate text-[11px] font-semibold">{{ store.name }}</span>
                        <IconCheckCircle v-if="isRagSelected(store.id)" class="w-3.5 h-3.5 text-green-500 shrink-0" />
                        <IconCircle v-else class="w-3.5 h-3.5 opacity-30 shrink-0" />
                    </button>
                    <p v-if="!availableRagStores || availableRagStores.length === 0" class="attach-muted">
                        No datastores yet.
                        <button type="button" @click="openDatastoresStudio" class="underline hover:text-green-500">Open Data Studio</button>
                    </p>
                </template>

                <!-- Tab: Skills -->
                <template v-else-if="activeTab === 'skills'">
                    <div class="attach-search">
                        <input v-model="skillSearchTerm" type="text" placeholder="Filter skills..." class="input-field !py-1 !text-[10px] w-full" />
                    </div>
                    <button
                        v-for="skill in filteredSkills"
                        :key="skill.id"
                        type="button"
                        @click="handleToggleSkillInDiscussion(skill)"
                        class="attach-row"
                        :class="isSkillActiveInContext(skill) ? 'attach-row--on-teal' : ''"
                    >
                        <IconSparkles class="w-3.5 h-3.5 text-teal-500 shrink-0" />
                        <div class="min-w-0 grow">
                            <p class="truncate text-[11px] font-semibold">{{ skill.name }}</p>
                        </div>
                        <span v-if="isSkillActiveInContext(skill)" class="attach-badge attach-badge--teal">On</span>
                        <span v-else class="attach-badge">Add</span>
                    </button>
                    <p v-if="filteredSkills.length === 0" class="attach-muted">
                        {{ skillSearchTerm ? 'No matching skills.' : 'No skills yet.' }}
                    </p>
                </template>

                <!-- Tab: Notes -->
                <template v-else-if="activeTab === 'notes'">
                    <div class="attach-search">
                        <input v-model="noteSearchTerm" type="text" placeholder="Filter notes..." class="input-field !py-1 !text-[10px] w-full" />
                    </div>
                    <button
                        v-for="note in filteredNotes"
                        :key="note.id"
                        type="button"
                        @click="handleToggleNoteInDiscussion(note)"
                        class="attach-row"
                        :class="isNoteActiveInContext(note) ? 'attach-row--on-amber' : ''"
                    >
                        <IconPencil class="w-3.5 h-3.5 text-amber-500 shrink-0" />
                        <div class="min-w-0 grow">
                            <p class="truncate text-[11px] font-semibold">{{ note.title || 'Untitled note' }}</p>
                            <p class="truncate text-[9px] attach-muted-text">{{ (note.content || '').substring(0, 50) }}</p>
                        </div>
                        <span v-if="isNoteActiveInContext(note)" class="attach-badge attach-badge--amber">On</span>
                        <span v-else class="attach-badge">Add</span>
                    </button>
                    <p v-if="filteredNotes.length === 0" class="attach-muted">
                        {{ noteSearchTerm ? 'No matching notes.' : 'No notes yet.' }}
                    </p>
                </template>

                <!-- Tab: MCP tools -->
                <template v-else-if="activeTab === 'tools'">
                    <div class="attach-search">
                        <input v-model="mcpSearchTerm" type="text" placeholder="Filter MCPs..." class="input-field !py-1 !text-[10px] w-full" />
                    </div>

                    <div v-if="filteredPersonalMcps.length > 0" class="space-y-1">
                        <div class="attach-section-title !mb-0">My MCPs</div>
                        <button
                            v-for="mcp in filteredPersonalMcps"
                            :key="mcp.id"
                            type="button"
                            @click="toggleMcpSelection(mcp.name)"
                            class="attach-row"
                            :class="isMcpSelected(mcp) ? 'attach-row--on-purple' : ''"
                        >
                            <IconMcp class="w-3.5 h-3.5 text-purple-500 shrink-0" />
                            <div class="min-w-0 grow">
                                <p class="truncate text-[11px] font-semibold">{{ mcp.name }}</p>
                                <p class="truncate text-[9px] attach-muted-text">{{ mcp.description || mcp.url }}</p>
                            </div>
                            <IconCheckCircle v-if="isMcpSelected(mcp)" class="w-3.5 h-3.5 text-purple-500 shrink-0" />
                            <IconCircle v-else class="w-3.5 h-3.5 opacity-30 shrink-0" />
                        </button>
                    </div>

                    <div v-if="filteredSystemMcps.length > 0" class="space-y-1">
                        <div class="attach-section-title !mb-0">System MCPs</div>
                        <button
                            v-for="mcp in filteredSystemMcps"
                            :key="mcp.id"
                            type="button"
                            @click="toggleMcpSelection(mcp.name)"
                            class="attach-row"
                            :class="isMcpSelected(mcp) ? 'attach-row--on-purple' : ''"
                        >
                            <IconMcp class="w-3.5 h-3.5 text-purple-500 shrink-0" />
                            <div class="min-w-0 grow">
                                <p class="truncate text-[11px] font-semibold">{{ mcp.name }}</p>
                                <p class="truncate text-[9px] attach-muted-text">{{ mcp.description || mcp.url }}</p>
                            </div>
                            <IconCheckCircle v-if="isMcpSelected(mcp)" class="w-3.5 h-3.5 text-purple-500 shrink-0" />
                            <IconCircle v-else class="w-3.5 h-3.5 opacity-30 shrink-0" />
                        </button>
                    </div>

                    <p v-if="allAvailableMcps.length === 0" class="attach-muted">
                        No MCP servers available.
                    </p>
                </template>
            </div>

            <!-- Footer: close -->
            <div class="shrink-0 px-2 py-1.5 border-t border-border-main flex items-center justify-end">
                <button
                    type="button"
                    @click="closeMenu"
                    class="text-[9px] font-black uppercase tracking-wider text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 flex items-center gap-1"
                >
                    <IconXMark class="w-3 h-3" /> Close
                </button>
            </div>
        </div>

        <!-- Hidden inputs (display:none), value reset after each pick. -->
        <input type="file" ref="fileInput" @change="handleFileUpload" multiple class="hidden" style="display:none" />
        <input type="file" ref="imageInput" @change="handleImageUpload" multiple accept="image/*" class="hidden" style="display:none" />
    </div>
</template>

<style scoped>
.custom-scrollbar::-webkit-scrollbar { width: 4px; height: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { background-color: rgb(203 213 225); border-radius: 9999px; }

/* Trigger: matches the composer's send / effort buttons. */
.attach-trigger {
    border-color: var(--border-main, rgb(148 163 184 / 0.4));
    color: var(--brand-text-dim, rgb(100 116 139));
    background-color: transparent;
}
.attach-trigger:hover:not(:disabled) {
    background-color: rgb(148 163 184 / 0.14);
    color: var(--brand-text-main, rgb(15 23 42));
}
.attach-trigger--active {
    background-color: rgb(148 163 184 / 0.18);
    border-color: var(--brand-primary, #3b82f6);
    color: var(--brand-primary, #3b82f6);
}
.attach-trigger:disabled {
    opacity: 0.4;
    cursor: not-allowed;
}
.attach-dot {
    position: absolute;
    top: -2px;
    right: -2px;
    width: 8px;
    height: 8px;
    border-radius: 9999px;
    background: #3b82f6;
    box-shadow: 0 0 0 2px var(--bg-card, #fff);
}

/* Tabs */
.attach-tab {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 4px 8px;
    border-radius: 8px;
    font-size: 9.5px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--brand-text-dim, rgb(100 116 139));
    cursor: pointer;
    white-space: nowrap;
    transition: background-color 0.15s ease, color 0.15s ease;
}
.attach-tab:hover { background-color: rgb(148 163 184 / 0.14); }
.attach-tab--active {
    background-color: var(--brand-bg-card, #fff);
    color: var(--brand-primary, #3b82f6);
    box-shadow: 0 1px 2px rgb(0 0 0 / 0.08);
}

/* Section headers */
.attach-section-title {
    font-size: 9px;
    font-weight: 900;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--brand-text-dim, rgb(100 116 139));
    margin-bottom: 4px;
}

/* Ingestion tiles */
.attach-tile {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px;
    border-radius: 12px;
    border: 1px solid var(--border-main, rgb(148 163 184 / 0.35));
    background-color: transparent;
    text-align: left;
    cursor: pointer;
    transition: background-color 0.15s ease, border-color 0.15s ease;
}
.attach-tile:hover {
    background-color: rgb(148 163 184 / 0.12);
    border-color: var(--brand-primary, #3b82f6);
}
.attach-tile__name {
    font-size: 10.5px;
    font-weight: 700;
    color: var(--brand-text-main, rgb(15 23 42));
    line-height: 1.2;
}
.attach-tile__hint {
    font-size: 8.5px;
    color: var(--brand-text-dim, rgb(100 116 139));
    line-height: 1.2;
}

/* Selection rows (RAG / skills / notes / tools) */
.attach-row {
    width: 100%;
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 6px 8px;
    border-radius: 10px;
    border: 1px solid var(--border-main, rgb(148 163 184 / 0.35));
    background-color: transparent;
    text-align: left;
    cursor: pointer;
    transition: background-color 0.15s ease, border-color 0.15s ease;
}
.attach-row:hover {
    background-color: rgb(148 163 184 / 0.12);
    border-color: var(--brand-primary, #3b82f6);
}
.attach-row--dashed {
    border-style: dashed;
    justify-content: center;
}
.attach-row--on { border-color: #22c55e; background-color: rgb(34 197 94 / 0.1); }
.attach-row--on-teal { border-color: #14b8a6; background-color: rgb(20 184 166 / 0.1); }
.attach-row--on-amber { border-color: #f59e0b; background-color: rgb(245 158 11 / 0.1); }
.attach-row--on-purple { border-color: #a855f7; background-color: rgb(168 85 247 / 0.1); }

.attach-badge {
    font-size: 8px;
    font-weight: 900;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    padding: 1px 5px;
    border-radius: 6px;
    background-color: rgb(148 163 184 / 0.2);
    color: var(--brand-text-dim, rgb(100 116 139));
    flex-shrink: 0;
}
.attach-badge--teal { background-color: #14b8a6; color: #fff; }
.attach-badge--amber { background-color: #f59e0b; color: #fff; }

.attach-search { margin-bottom: 4px; }

/* Muted / empty states */
.attach-muted {
    font-size: 9.5px;
    font-style: italic;
    color: var(--brand-text-dim, rgb(100 116 139));
    line-height: 1.4;
    padding: 2px 2px;
}
.attach-muted-text { color: var(--brand-text-dim, rgb(100 116 139)); }

/* Tiny inline spinner for the upload state */
.attach-spinner {
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 9999px;
    border: 2px solid rgb(148 163 184 / 0.4);
    border-top-color: #3b82f6;
    animation: attach-spin 0.7s linear infinite;
}
@keyframes attach-spin { to { transform: rotate(360deg); } }

@media (prefers-reduced-motion: reduce) {
    .attach-spinner { animation: none; }
}
</style>
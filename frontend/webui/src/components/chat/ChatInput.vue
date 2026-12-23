<script setup>
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue';
import { useRouter } from 'vue-router'; 
import { keymap } from '@codemirror/view';
import CodeMirrorEditor from '../ui/CodeMirrorComponent/index.vue';
import { useDiscussionsStore } from '../../stores/discussions';
import { useDataStore } from '../../stores/data';
import { useUiStore } from '../../stores/ui';
import { buildContextParts } from '../../services/contextStatusParts';
import { useAuthStore } from '../../stores/auth';
import { useTasksStore } from '../../stores/tasks';
import { usePromptsStore } from '../../stores/prompts';
import { useNotesStore } from '../../stores/notes';
import { useSkillsStore } from '../../stores/skills';
import placeholderParser from '../../services/placeholderParser';
import { useChatVoiceInput } from '../../composables/useChatVoiceInput';
import { storeToRefs } from 'pinia';
import apiClient from '../../services/api';
import useEventBus from '../../services/eventBus';

import DropdownMenu from '../ui/DropdownMenu/DropdownMenu.vue';
import DropdownSubmenu from '../ui/DropdownMenu/DropdownSubmenu.vue';
import AuthenticatedImage from '../ui/AuthenticatedImage.vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';

// Icons
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconSend from '../../assets/icons/IconSend.vue';
import IconPhoto from '../../assets/icons/IconPhoto.vue';
import IconFileText from '../../assets/icons/IconFileText.vue';
import IconClock from '../../assets/icons/IconClock.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconMicrophone from '../../assets/icons/IconMicrophone.vue';
import IconStopCircle from '../../assets/icons/IconStopCircle.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconMcp from '../../assets/icons/IconMcp.vue';
import IconCpuChip from '../../assets/icons/IconCpuChip.vue';
import IconDatabase from '../../assets/icons/IconDatabase.vue';
import IconTicket from '../../assets/icons/IconTicket.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconLollms from '../../assets/icons/IconLollms.vue';
import IconUser from '../../assets/icons/IconUser.vue';
import IconToken from '../../assets/icons/IconToken.vue';
import IconSquares2x2 from '../../assets/icons/IconSquares2x2.vue';
import IconCircle from '../../assets/icons/IconCircle.vue';
import IconEye from '../../assets/icons/IconEye.vue';
import IconEyeOff from '../../assets/icons/IconEyeOff.vue';
import IconShieldCheck from '../../assets/icons/IconShieldCheck.vue';
import ArtefactChipMenu from '../ui/ArtefactChipMenu.vue';
import IconInfo from '../../assets/icons/IconInfo.vue';
import IconWeb from '../../assets/icons/ui/IconWeb.vue';
import IconServer from '../../assets/icons/IconServer.vue';
import IconPresentationChartBar from '../../assets/icons/IconPresentationChartBar.vue';
import IconTable from '../../assets/icons/IconTable.vue';
import IconSpeakerWave from '../../assets/icons/IconSpeakerWave.vue';
import IconCode from '../../assets/icons/IconCode.vue';
import IconThinking from '../../assets/icons/IconThinking.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconGlobeAlt from '../../assets/icons/IconGlobeAlt.vue'; 
import IconObservation from '../../assets/icons/IconObservation.vue';
import IconUserGroup from '../../assets/icons/IconUserGroup.vue'; 
import IconSettings from '../../assets/icons/IconSettings.vue';
import IconFilePlus from '../../assets/icons/IconPlusCircle.vue';
import IconMap from '../../assets/icons/IconMap.vue';
import IconGoogleDrive from '../../assets/icons/IconGoogleDrive.vue';
import IconCalendar from '../../assets/icons/IconCalendar.vue';
import IconGoogle from '../../assets/icons/IconGoogle.vue';
import IconBookOpen from '../../assets/icons/IconBookOpen.vue';
import IconPlayCircle from '../../assets/icons/IconPlayCircle.vue';
import IconGitBranch from '../../assets/icons/ui/IconGitBranch.vue';
import IconCog from '../../assets/icons/IconCog.vue';
import IconAdjustmentsHorizontal from '../../assets/icons/IconAdjustmentsHorizontal.vue';
import IconLock from '../../assets/icons/IconLock.vue';

const discussionsStore = useDiscussionsStore();
const dataStore = useDataStore();
const uiStore = useUiStore();
const authStore = useAuthStore();
const tasksStore = useTasksStore();
const promptsStore = usePromptsStore();
const notesStore = useNotesStore();
const skillsStore = useSkillsStore();
const { on, off } = useEventBus();
const router = useRouter();





const dStoreRefs = storeToRefs(discussionsStore);
const activeDiscussionArtefacts = computed(() => dStoreRefs.activeDiscussionArtefacts?.value || []);
const loadedContextItems = computed(() => discussionsStore.loadedContextItems || []);
const attachedSkills = computed(() => dStoreRefs.attachedSkills?.value || []);
const activeDiscussion = computed(() => dStoreRefs.activeDiscussion?.value || null);
const generationInProgress = computed(() => dStoreRefs.generationInProgress?.value || false);
const generationState = computed(() => dStoreRefs.generationState?.value || { status: 'idle', details: '' });
const activeDiscussionContextStatus = computed(() => dStoreRefs.activeDiscussionContextStatus?.value || null);
const dataZonesTokensFromContext = computed(() => dStoreRefs.dataZonesTokensFromContext?.value || 0);
const currentModelVisionSupport = computed(() => dStoreRefs.currentModelVisionSupport?.value ?? true);
const activeAiTasks = computed(() => dStoreRefs.activeAiTasks?.value || {});

const { availableRagStores, userMcps, systemMcps } = storeToRefs(dataStore);
const { lollmsPrompts, userPromptsByCategory, systemPromptsByZooCategory } = storeToRefs(promptsStore);
const { notes } = storeToRefs(notesStore);
const { skills } = storeToRefs(skillsStore);

const messageText = ref('');
const isUploading = ref(false);
const uploadingMessage = ref('Processing files...');
const fileInput = ref(null);
const imageInput = ref(null);
const isRecording = ref(false);
const currentUploadPdfMode = ref('text_images');
const userPromptSearchTerm = ref('');
const inputTokenCount = ref(0);
let tokenizeInputDebounceTimer = null;
const isDraggingOver = ref(false);
const isAdvancedEditor = ref(false);
const textareaRef = ref(null);

const isWebSearchActive = ref(false); 
const stagedImages = ref([]); 
const user = computed(() => authStore.user);

// --- Generation Parameter Controls (Temperature, Rounds, Reasoning Effort) ---
const isTuningOpen = ref(false);
const tuningMenuRef = ref(null);

const isCustomTemp = ref(localStorage.getItem('lollms_input_custom_temp') === 'true');
const customTemp = ref(parseFloat(localStorage.getItem('lollms_input_temp_val') || '0.7'));

const isCustomRounds = ref(localStorage.getItem('lollms_input_custom_rounds') === 'true');
const customRounds = ref(parseInt(localStorage.getItem('lollms_input_rounds_val') || '20', 10));

const isReasoningEffortActive = ref(
    localStorage.getItem('lollms_input_reasoning_active') !== null
        ? localStorage.getItem('lollms_input_reasoning_active') === 'true'
        : Boolean(user.value?.reasoning_activation)
);
const reasoningEffort = ref(
    localStorage.getItem('lollms_input_reasoning_effort') || 
    (user.value?.reasoning_effort ? user.value.reasoning_effort.toLowerCase() : 'low')
);

watch(isCustomTemp, (val) => {
    localStorage.setItem('lollms_input_custom_temp', val ? 'true' : 'false');
});
watch(customTemp, (val) => {
    localStorage.setItem('lollms_input_temp_val', String(val));
});
watch(isCustomRounds, (val) => {
    localStorage.setItem('lollms_input_custom_rounds', val ? 'true' : 'false');
});
watch(customRounds, (val) => {
    localStorage.setItem('lollms_input_rounds_val', String(val));
});
watch(isReasoningEffortActive, (val) => {
    localStorage.setItem('lollms_input_reasoning_active', val ? 'true' : 'false');
});
watch(reasoningEffort, (val) => {
    localStorage.setItem('lollms_input_reasoning_effort', val);
});

watch(user, (u) => {
    if (u && localStorage.getItem('lollms_input_reasoning_active') === null) {
        isReasoningEffortActive.value = Boolean(u.reasoning_activation);
        if (u.reasoning_effort) reasoningEffort.value = u.reasoning_effort.toLowerCase();
    }
});

const isTuningActive = computed(() => {
    return isCustomTemp.value || isCustomRounds.value || isReasoningEffortActive.value;
});

function resetTuningDefaults() {
    isCustomTemp.value = false;
    customTemp.value = 0.7;
    isCustomRounds.value = false;
    customRounds.value = 20;
    isReasoningEffortActive.value = false;
    reasoningEffort.value = 'low';
}

function setReasoningEffort(effort) {
    reasoningEffort.value = effort;
    isReasoningEffortActive.value = true;
}

// --- Reworked Workspace & Knowledge Hub Menu State ---
const isWorkspaceMenuOpen = ref(false);
const workspaceMenuRef = ref(null);
const activeWorkspaceTab = ref('attach'); // 'attach', 'notes', 'skills', 'prompts', 'context', 'mcps'
const noteSearchTerm = ref('');
const skillSearchTerm = ref('');
const mcpSearchTerm = ref('');

function openWorkspaceMenu(tab = 'attach') {
    if (tab === 'tools') tab = 'mcps';
    activeWorkspaceTab.value = tab;
    isWorkspaceMenuOpen.value = true;
    isTuningOpen.value = false;
    // Guaranteed fresh fetch of notes, skills, and mcps
    notesStore.fetchNotes();
    skillsStore.fetchSkills();
    dataStore.fetchMcps();
}

const filteredNotes = computed(() => {
    const list = notesStore.notes || [];
    if (!noteSearchTerm.value.trim()) return list;
    const q = noteSearchTerm.value.toLowerCase().trim();
    return list.filter(n => (n.title || '').toLowerCase().includes(q) || (n.content || '').toLowerCase().includes(q));
});

const filteredSkills = computed(() => {
    const list = skillsStore.skills || [];
    if (!skillSearchTerm.value.trim()) return list;
    const q = skillSearchTerm.value.toLowerCase().trim();
    return list.filter(s => (s.name || '').toLowerCase().includes(q) || (s.description || '').toLowerCase().includes(q) || (s.category || '').toLowerCase().includes(q));
});

const allAvailableMcps = computed(() => {
    return [...(userMcps.value || []), ...(systemMcps.value || [])];
});

const filteredPersonalMcps = computed(() => {
    const list = userMcps.value || [];
    if (!mcpSearchTerm.value.trim()) return list;
    const q = mcpSearchTerm.value.toLowerCase().trim();
    return list.filter(m => (m.name || '').toLowerCase().includes(q) || (m.description || '').toLowerCase().includes(q) || (m.url || '').toLowerCase().includes(q));
});

const filteredSystemMcps = computed(() => {
    const list = systemMcps.value || [];
    if (!mcpSearchTerm.value.trim()) return list;
    const q = mcpSearchTerm.value.toLowerCase().trim();
    return list.filter(m => (m.name || '').toLowerCase().includes(q) || (m.description || '').toLowerCase().includes(q) || (m.url || '').toLowerCase().includes(q));
});

const selectedMcps = computed({
    get: () => {
        return activeDiscussion.value?.active_tools || [];
    },
    set: (newSelection) => {
        if (activeDiscussion.value) {
            discussionsStore.updateDiscussionMcps({
                discussionId: activeDiscussion.value.id,
                mcp_tool_ids: newSelection
            });
        }
    }
});

async function toggleMcpSelection(mcpName) {
    if (!activeDiscussion.value) {
        await discussionsStore.createNewDiscussion();
    }
    const current = new Set(selectedMcps.value || []);
    if (current.has(mcpName)) {
        current.delete(mcpName);
    } else {
        current.add(mcpName);
    }
    selectedMcps.value = Array.from(current);
}

function isMcpSelected(mcp) {
    return (selectedMcps.value || []).includes(mcp.name) || (selectedMcps.value || []).includes(mcp.id);
}

function isNoteActiveInContext(note) {
    if (!note || !activeDiscussionArtefacts.value) return false;
    return activeDiscussionArtefacts.value.some(a => 
        a.title === note.title && a.artefact_type === 'note' && a.is_loaded
    );
}

function isSkillActiveInContext(skill) {
    if (!skill) return false;
    const inArtefacts = (activeDiscussionArtefacts.value || []).some(a => 
        (a.title === skill.name || a.title === `${skill.name}.md`) && a.artefact_type === 'skill' && a.is_loaded
    );
    const inAttached = (discussionsStore.attachedSkills || []).some(s => s.id === skill.id || s.name === skill.name);
    return inArtefacts || inAttached;
}

async function handleToggleNoteInDiscussion(note) {
    if (!activeDiscussion.value) {
        await discussionsStore.createNewDiscussion();
    }
    const existing = (activeDiscussionArtefacts.value || []).find(a => 
        a.title === note.title && a.artefact_type === 'note'
    );
    if (existing) {
        if (existing.is_loaded) {
            await discussionsStore.unloadArtefactFromContext({
                discussionId: activeDiscussion.value.id,
                artefactTitle: existing.title,
                version: existing.version
            });
            uiStore.addNotification(`Note '${note.title}' excluded from prompt context.`, 'info');
        } else {
            await discussionsStore.loadArtefactToContext({
                discussionId: activeDiscussion.value.id,
                artefactTitle: existing.title,
                version: existing.version
            });
            uiStore.addNotification(`Note '${note.title}' loaded into prompt context.`, 'success');
        }
    } else {
        await discussionsStore.addNoteAsArtefact(note);
    }
}

async function handleToggleSkillInDiscussion(skill) {
    if (!activeDiscussion.value) {
        await discussionsStore.createNewDiscussion();
    }
    const existingArt = (activeDiscussionArtefacts.value || []).find(a => 
        (a.title === skill.name || a.title === `${skill.name}.md`) && a.artefact_type === 'skill'
    );
    if (existingArt) {
        if (existingArt.is_loaded) {
            await discussionsStore.unloadArtefactFromContext({
                discussionId: activeDiscussion.value.id,
                artefactTitle: existingArt.title,
                version: existingArt.version
            });
            uiStore.addNotification(`Skill '${skill.name}' unloaded from context.`, 'info');
        } else {
            await discussionsStore.loadArtefactToContext({
                discussionId: activeDiscussion.value.id,
                artefactTitle: existingArt.title,
                version: existingArt.version
            });
            uiStore.addNotification(`Skill '${skill.name}' loaded into context.`, 'success');
        }
    } else {
        await discussionsStore.addSkillAsArtefact(skill);
    }
}

// --- AMUSING AI VIBE & RPG LOADOUT COCKPIT ---
const isLoadoutModalOpen = ref(false);

const activeBuffs = computed(() => {
    const buffs = [];

    // 1. Reasoning Effort
    if (isReasoningEffortActive.value) {
        const effort = reasoningEffort.value || 'low';
        const descriptions = {
            low: "Snack Break Thinker: Doing a quick sanity check before answering.",
            medium: "Pondering the Orb: Substantial deep analytical chain of thought.",
            high: "Galaxy Brain Mode: Maximum cognitive tokens expended.",
            max: "Cosmic Translucence: Consulting parallel universe nodes."
        };
        buffs.push({
            id: 'reasoning',
            icon: '🧠',
            name: `Reasoning (${effort.toUpperCase()})`,
            type: 'cognitive',
            badge: 'Mental Boost',
            description: descriptions[effort] || "Reasoning effort active.",
            actionText: 'Deactivate',
            action: () => { isReasoningEffortActive.value = false; }
        });
    }

    // 2. Temperature
    if (isCustomTemp.value) {
        const temp = customTemp.value;
        let flavor = "Balanced Coffee (0.7)";
        if (temp < 0.35) flavor = "Ice Cold Logic 🧊 (Zero hallucinations, 100% strict)";
        else if (temp > 1.0) flavor = "Disco Inferno 🌋 (Maximum spicy creativity)";
        buffs.push({
            id: 'temperature',
            icon: '🌡️',
            name: `Spiciness: ${temp.toFixed(2)}`,
            type: 'vibe',
            badge: 'Heat Override',
            description: flavor,
            actionText: 'Reset',
            action: () => { isCustomTemp.value = false; }
        });
    }

    // 3. Rounds
    if (isCustomRounds.value) {
        buffs.push({
            id: 'rounds',
            icon: '⏱️',
            name: `Stamina: ${customRounds.value} Rounds`,
            type: 'limit',
            badge: 'Loop Limit',
            description: customRounds.value > 25 ? "Marathon runner: Will loop until perfected." : "Sprint runner: Bounded reasoning steps.",
            actionText: 'Reset',
            action: () => { isCustomRounds.value = false; }
        });
    }

    // 4. Web Search
    if (isWebSearchActive.value) {
        buffs.push({
            id: 'web',
            icon: '🛰️',
            name: `Orbital Recon (${currentProviderName.value})`,
            type: 'recon',
            badge: 'Live Satellite',
            description: `Live web scouting and claim verification armed via ${currentProviderList.value}.`,
            actionText: 'Disable',
            action: () => toggleWebSearch()
        });
    }

    // 5. Long-Term Memory
    if (user.value?.memory_enabled) {
        buffs.push({
            id: 'memory',
            icon: '🐘',
            name: 'Elephant Memory',
            type: 'memory',
            badge: 'Deep Recall',
            description: 'Cognitive memory active: pulls past facts and automatically forms new associations.',
            actionText: 'Settings',
            action: () => toggleUserPref('memory_enabled')
        });
    }

    // 6. RAG DataStores
    if (ragStoreSelection.value && ragStoreSelection.value.length > 0) {
        buffs.push({
            id: 'rag',
            icon: '🧽',
            name: `Knowledge Sponge (${ragStoreSelection.value.length} DB${ragStoreSelection.value.length > 1 ? 's' : ''})`,
            type: 'rag',
            badge: 'Vectorized Memory',
            description: `Grounding answers in: ${activeRagStoresInfo.value.map(s => s.name).join(', ')}.`,
            actionText: 'Manage',
            action: () => openWorkspaceMenu('context')
        });
    }

    // 7. MCP Servers
    if (selectedMcps.value && selectedMcps.value.length > 0) {
        buffs.push({
            id: 'mcps',
            icon: '🔌',
            name: `MCPs (${selectedMcps.value.length} active)`,
            type: 'tools',
            badge: 'Cybernetic Tools',
            description: `Active MCP servers: ${selectedMcps.value.join(', ')}.`,
            actionText: 'Manage',
            action: () => openWorkspaceMenu('mcps')
        });
    }

    // 8. Loaded Notes
    const loadedNotesList = (activeDiscussionArtefacts.value || []).filter(a => a.artefact_type === 'note' && a.is_loaded);
    if (loadedNotesList.length > 0) {
        buffs.push({
            id: 'notes',
            icon: '📝',
            name: `Cheat Sheet (${loadedNotesList.length} note${loadedNotesList.length > 1 ? 's' : ''})`,
            type: 'notes',
            badge: 'Direct Reference',
            description: `Loaded: ${loadedNotesList.map(n => n.title).join(', ')}.`,
            actionText: 'View',
            action: () => openWorkspaceMenu('notes')
        });
    }

    // 9. Loaded Skills
    const loadedSkillsList = (activeDiscussionArtefacts.value || []).filter(a => a.artefact_type === 'skill' && a.is_loaded);
    const attachedSkillsList = discussionsStore.attachedSkills || [];
    const totalSkillsCount = loadedSkillsList.length + attachedSkillsList.length;
    if (totalSkillsCount > 0) {
        const skillTitles = [...loadedSkillsList.map(s => s.title), ...attachedSkillsList.map(s => s.name)];
        buffs.push({
            id: 'skills',
            icon: '✨',
            name: `Superpower Capsule (${totalSkillsCount} skill${totalSkillsCount > 1 ? 's' : ''})`,
            type: 'skills',
            badge: '+10 Architecture',
            description: `Trained behaviors: ${skillTitles.join(', ')}.`,
            actionText: 'View',
            action: () => openWorkspaceMenu('skills')
        });
    }

    // 10. Workspace Documents
    const loadedDocsList = (activeDiscussionArtefacts.value || []).filter(a => ['document', 'file', 'code'].includes(a.artefact_type) && a.is_loaded);
    if (loadedDocsList.length > 0) {
        buffs.push({
            id: 'docs',
            icon: '📜',
            name: `Scroll Stash (${loadedDocsList.length} doc${loadedDocsList.length > 1 ? 's' : ''})`,
            type: 'docs',
            badge: 'Active Context',
            description: `Reading: ${loadedDocsList.map(d => d.title).join(', ')}.`,
            actionText: 'View',
            action: () => openWorkspaceMenu('attach')
        });
    }

    // 11. Herd Mode
    if (user.value?.herd_mode_enabled) {
        buffs.push({
            id: 'herd',
            icon: '🐺',
            name: `Wolfpack Consensus (${user.value.herd_rounds || 2} rounds)`,
            type: 'herd',
            badge: 'Multi-Agent',
            description: 'Multiple autonomous AI agents debate and critique before answering.',
            actionText: 'Disable',
            action: () => toggleUserPref('herd_mode_enabled')
        });
    }

    return buffs;
});

const activeBuffsCount = computed(() => activeBuffs.value.length);

const aiCharacterClass = computed(() => {
    const isBigBrain = isReasoningEffortActive.value && ['high', 'max'].includes(reasoningEffort.value);
    const isSpicy = isCustomTemp.value && customTemp.value >= 1.0;
    const isCold = isCustomTemp.value && customTemp.value <= 0.35;
    const isWeb = isWebSearchActive.value;
    const isHerd = user.value?.herd_mode_enabled;
    const hasManyDocs = (activeDiscussionArtefacts.value || []).filter(a => a.is_loaded).length >= 3;
    const hasSkills = (activeDiscussionArtefacts.value || []).some(a => a.artefact_type === 'skill' && a.is_loaded) || (discussionsStore.attachedSkills || []).length > 0;

    if (isHerd) return "Wolfpack Overlord";
    if (isBigBrain && isWeb && (ragStoreSelection.value || []).length > 0) return "Archmage of the Digital Spire";
    if (isBigBrain && hasSkills) return "Senior Polymath Wizard";
    if (isSpicy) return "Caffeinated Chaos Goblin";
    if (isCold && isBigBrain) return "Vulcan Ice Calculator";
    if (hasManyDocs) return "Grand Scroll Archivist";
    if (isWeb) return "Cybernetic Recon Scout";
    if (isBigBrain) return "Zen Master Philosopher";
    if (hasSkills) return "Augmented Cyber-Specialist";
    return "Eager Digital Familiar";
});

const aiVibeEmoji = computed(() => {
    const cls = aiCharacterClass.value;
    if (cls.includes("Archmage")) return "🧙‍♂️";
    if (cls.includes("Wolfpack")) return "🐺";
    if (cls.includes("Chaos Goblin")) return "👺";
    if (cls.includes("Vulcan")) return "🧊";
    if (cls.includes("Archivist")) return "📜";
    if (cls.includes("Scout")) return "🛰️";
    if (cls.includes("Philosopher")) return "🧘";
    if (cls.includes("Wizard")) return "🔮";
    if (cls.includes("Cyber")) return "🤖";
    return "✨";
});

const aiVibeQuote = computed(() => {
    const cls = aiCharacterClass.value;
    if (cls.includes("Archmage")) return "I see through the fabric of the web and synthesize truth from the void.";
    if (cls.includes("Wolfpack")) return "My agents have debated your request and forged a battle-tested response.";
    if (cls.includes("Chaos Goblin")) return "Hold onto your keyboard, we're taking the scenic, unhinged route!";
    if (cls.includes("Vulcan")) return "Emotion is irrelevant. Logical probability of optimal solution: 99.8%.";
    if (cls.includes("Archivist")) return "I have unrolled your ancient scrolls and committed every line to memory.";
    if (cls.includes("Scout")) return "Radar spinning. Pinging satellite constellations for real-time intel.";
    if (cls.includes("Philosopher")) return "I think, therefore I ponder, therefore I generate.";
    return "Ready to assist! Tell me what we are conquering today.";
});

function closeMenusIfOutside(e) {
    if (isTuningOpen.value && tuningMenuRef.value && !tuningMenuRef.value.contains(e.target)) {
        isTuningOpen.value = false;
    }
    if (isWorkspaceMenuOpen.value && workspaceMenuRef.value && !workspaceMenuRef.value.contains(e.target)) {
        isWorkspaceMenuOpen.value = false;
    }
}

const detectedPlaceholders = computed(() => {
    if (!messageText.value || typeof messageText.value !== 'string') return [];
    return placeholderParser.parse(messageText.value);
});

function openFillPlaceholders(autoSend = false) {
    if (detectedPlaceholders.value.length === 0) return;
    uiStore.openModal('fillPlaceholders', {
        promptTemplate: messageText.value,
        onConfirm: (filledText) => {
            messageText.value = filledText;
            adjustTextareaHeight();
            if (autoSend) {
                nextTick(() => {
                    handleSendMessage();
                });
            }
        }
    });
}

async function handleCreateDiscussionWithAttachedArtefacts() {
    if (!activeDiscussion.value) return;
    const titles = groupedAttachedFiles.value.map(g => g.title);
    if (!titles.length) return;
    await discussionsStore.createDiscussionWithArtefacts({
        sourceDiscussionId: activeDiscussion.value.id,
        artefactTitles: titles
    });
}
const isSavedLibraryItem = computed(() => discussionsStore.currentDiscussionId === 'saved');
const hoveredRagStoreId = ref(null);


const providerNames = {
    google: 'Google',
    duckduckgo: 'DDG',
    wikipedia: 'Wiki',
    reddit: 'Reddit',
    stackoverflow: 'SO',
    x: 'X',
    github: 'GitHub'
};

const currentProviderName = computed(() => {
    const providers = user.value?.web_search_providers || [];
    if (providers.length === 0) return 'None';
    if (providers.length === 1) return providerNames[providers[0]] || 'Web';
    return `Multi (${providers.length})`;
});

const currentProviderList = computed(() => {
    return (user.value?.web_search_providers || [])
        .map(p => providerNames[p] || p)
        .join(', ');
});

watch(user, (newUser) => {
    if (newUser) {
        isWebSearchActive.value = !!newUser.web_search_enabled;
    }
}, { immediate: true });

const attachedFiles = computed(() => activeDiscussionArtefacts.value || []);

// Per-artefact version the user explicitly picked (title -> version). Persisted
// across recomputes so a refresh of the artefact list never resets the choice.
const selectedVersionsByTitle = ref({});

// Visibility tiers of the artefact context state machine (mirrors the backend
// ArtefactVisibility enum used by lollms_client).
const ARTEFACT_VISIBILITY_LEVELS = [
    { value: 'FULL',            label: 'Full',     hint: 'Full content is injected into the context.',               icon: IconEye,         activeClass: 'border-blue-500 bg-blue-50 text-blue-700 dark:border-blue-900/30' },
    { value: 'METADATA',        label: 'Metadata', hint: 'Only descriptors (columns, size, schema) are injected.',     icon: IconShieldCheck, activeClass: 'border-teal-500 bg-teal-50 text-teal-700 dark:border-teal-900/30' },
    { value: 'TREE_UNLOCKABLE', label: 'In tree',  hint: 'Not injected but visible in the workspace tree.',            icon: IconCircle,      activeClass: 'border-amber-500 bg-amber-50 text-amber-700 dark:border-amber-900/30' },
    { value: 'TREE_LOCKED',     label: 'Locked',   hint: 'Excluded from active context and locked.',                   icon: IconLock,        activeClass: 'border-violet-500 bg-violet-50 text-violet-700 dark:border-violet-900/30' },
    { value: 'HIDDEN',          label: 'Hidden',   hint: 'Hidden from the workspace tree entirely.',                   icon: IconEyeOff,      activeClass: 'border-gray-400 bg-gray-100 text-gray-600 dark:border-gray-700' },
];
const visibilityMeta = (value) =>
    ARTEFACT_VISIBILITY_LEVELS.find(l => l.value === String(value || '').toUpperCase()) || ARTEFACT_VISIBILITY_LEVELS[2];

// Last known explicit tier per artefact title. A payload that omits the
// `visibility` field (e.g. a partial sync) must never silently flip the chip
// back to FULL — we remember what the user chose.
const visibilityMemoryByTitle = ref({});

// Visibility of an artefact record: prefer the explicit tier, then the last
// remembered tier, and only then fall back to the loaded flag.
const artefactVisibility = (file) => {
    const explicit = String(file?.visibility || '').toUpperCase();
    if (ARTEFACT_VISIBILITY_LEVELS.some(l => l.value === explicit)) {
        if (file?.title) visibilityMemoryByTitle.value[file.title] = explicit;
        return explicit;
    }
    const remembered = visibilityMemoryByTitle.value[file?.title];
    if (remembered && ARTEFACT_VISIBILITY_LEVELS.some(l => l.value === remembered)) return remembered;
    return file?.is_loaded ? 'FULL' : 'TREE_UNLOCKABLE';
};

// Group artefacts by title, showing latest version by default with version selector
const groupedAttachedFiles = computed(() => {
    const groups = {};
    
    // Group all files by title
    (activeDiscussionArtefacts.value || []).forEach(file => {
        if (!groups[file.title]) {
            groups[file.title] = {
                title: file.title,
                artefact_type: file.artefact_type,
                versions: [],
                latest: null,
                selectedVersion: file.version,
                selectedFile: null,
                visibility: artefactVisibility(file)
            };
        }
        groups[file.title].versions.push(file);
    });
    
    // Sort versions (highest first) and restore the pinned selection when valid
    Object.values(groups).forEach(group => {
        group.versions.sort((a, b) => b.version - a.version);
        group.latest = group.versions[0];
        const pinned = selectedVersionsByTitle.value[group.title];
        const pinnedFile = pinned != null ? group.versions.find(v => v.version === pinned) : null;
        group.selectedFile = pinnedFile || group.latest;
        group.selectedVersion = group.selectedFile.version;
        group.visibility = artefactVisibility(group.selectedFile);
    });
    
    return Object.values(groups);
});

function onVersionSelect(title, version) {
    const parsed = parseInt(version, 10);
    if (Number.isFinite(parsed)) {
        selectedVersionsByTitle.value = { ...selectedVersionsByTitle.value, [title]: parsed };
    }
}

// Options for the themed version popover of a grouped artefact chip.
const versionMenuItems = (group) =>
    group.versions.map(v => ({
        value: v.version,
        label: v.version === group.latest.version ? `v${v.version} · latest` : `v${v.version}`,
        hint: v.version === group.latest.version ? 'Latest version (active)' : `View version ${v.version}`,
    }));

async function setArtefactVisibility(group, visibility) {
    if (!activeDiscussion.value || !group?.selectedFile) return;
    await discussionsStore.updateArtefactVisibility({
        discussionId: activeDiscussion.value.id,
        artefactTitle: group.title,
        visibility,
        version: group.selectedFile.version,
    });
}

const isSttActive = computed(() => {
    // A configured STT binding is enough to offer voice input; requiring the
    // model list to have loaded (availableSttModels) hid the mic button on
    // profiles/pages where that list is not fetched yet.
    const modelName = user.value?.stt_binding_model_name;
    if (!modelName) return false;
    // Binding model names are usually "binding/model"; accept either form.
    if (!modelName.includes('/')) return true;
    return dataStore.availableSttModels.length === 0 || dataStore.availableSttModels.length > 0;
});
const isTtsActive = computed(() => {
    return !!user.value?.tts_binding_model_name && 
           user.value.tts_binding_model_name.includes('/') && 
           dataStore.availableTtsModels.length > 0;
});
const isTtiConfigured = computed(() => {
    return !!user.value?.tti_binding_model_name && 
           user.value.tti_binding_model_name.includes('/') && 
           dataStore.availableTtiModels.length > 0;
});
const isGoogleSearchConfigured = computed(() => !!user.value?.google_api_key && !!user.value?.google_cse_id);

const canEnableHerd = computed(() => {
    if (!user.value) return false;
    const u = user.value;
    if (u.herd_dynamic_mode) {
        return Array.isArray(u.herd_model_pool) && u.herd_model_pool.length > 0;
    }
    const hasPre = Array.isArray(u.herd_precode_participants) && u.herd_precode_participants.length > 0;
    const hasPost = Array.isArray(u.herd_postcode_participants) && u.herd_postcode_participants.length > 0;
    const hasLegacy = Array.isArray(u.herd_participants) && u.herd_participants.length > 0;
    return hasPre || hasPost || hasLegacy;
});

const showContextBar = computed(() => user.value?.show_token_counter && activeDiscussionContextStatus.value);
const maxTokens = computed(() => {
    const activeModel = dataStore.availableLLMModelsGrouped?.flatMap(g => g.items)?.find(m => m.id === user.value?.lollms_model_name);
    const modelCtx = activeModel?.forced_context_size || activeModel?.ctx_size || activeModel?.alias?.forced_context_size || activeModel?.alias?.ctx_size || user.value?.llm_ctx_size;
    if (modelCtx && Number(modelCtx) > 1) {
        return Number(modelCtx);
    }

    const rawMax = activeDiscussionContextStatus.value?.max_tokens;
    if (rawMax && Number(rawMax) > 1) {
        return Number(rawMax);
    }

    return 4096;
});

const totalCurrentTokens = computed(() => {
    // Backend 'current_tokens' represents the last known stable state.
    // We add the 'inputTokenCount' (real-time typing) for a live projection.
    return (activeDiscussionContextStatus.value?.current_tokens || 0) + inputTokenCount.value;
});

const getPercentage = (tokens) => maxTokens.value > 0 ? (tokens / maxTokens.value) * 100 : 0;

const contextParts = computed(() => {
    // Colour/segment mapping is shared with ContextViewModal via
    // buildContextParts so the bar and the diagnostic modal can never drift.
    return buildContextParts(activeDiscussionContextStatus.value, {
        draftTokens: inputTokenCount.value,
    }).map(part => ({
        label: part.label,
        value: part.val,
        colorClass: part.color,
    }));
});

const totalPercentage = computed(() => getPercentage(totalCurrentTokens.value));
const progressBorderColorClass = computed(() => {
    if (totalPercentage.value >= 100) return 'border-red-600 dark:border-red-500';
    if (totalPercentage.value >= 90) return 'border-red-400 dark:border-red-400';
    if (totalPercentage.value >= 75) return 'border-yellow-500 dark:border-yellow-400';
    return 'border-border-main';
});

const ragStoreSelection = computed({
    get: () => activeDiscussion.value?.rag_datastore_ids || [],
    set: (newIds) => { if (activeDiscussion.value) discussionsStore.updateDiscussionRagStores({ discussionId: activeDiscussion.value.id, ragDatastoreIds: newIds }); }
});

const activeRagStoresInfo = computed(() => {
    const ids = ragStoreSelection.value || [];
    if (!ids.length) return [];
    const allStores = [...(dataStore.ownedDataStores || []), ...(dataStore.sharedDataStores || [])];
    return ids.map(id => {
        const found = allStores.find(s => s.id === id);
        return {
            id,
            name: found ? found.name : `DataStore (${id.substring(0, 8)})`,
            mode: user.value?.rag_retrieval_mode || 'hybrid'
        };
    });
});

const mcpToolSelection = computed({
    get: () => activeDiscussion.value?.active_tools || [],
    set: (newIds) => { if (activeDiscussion.value) discussionsStore.updateDiscussionMcps({ discussionId: activeDiscussion.value.id, mcp_tool_ids: newIds }); }
});

// Static LLM capabilities live in user preference toggles now; kept (empty) only to
// preserve the `selected_tools` payload contract in handleSendMessage.
const selectedStaticToolsList = ref([]);

const currentActiveTask = computed(() => {
    if (!activeDiscussion.value) return null;
    const tracked = activeAiTasks.value[activeDiscussion.value.id];
    if (!tracked || !tracked.taskId) return null;
    return tasksStore.tasks.find(t => t.id === tracked.taskId) || null;
});

// Helper to normalize fractional progress values (e.g., 0.05 representing 5%) into valid [0-100] metrics
function normalizeProgressFraction(val) {
    if (val === undefined || val === null) return 0;
    const num = Number(val);
    if (isNaN(num)) return 0;
    if (num > 0 && num <= 1) return num * 100;
    return Math.max(0, Math.min(100, num));
}

function toggleRagStore(storeId) {
    const current = new Set(ragStoreSelection.value);
    if (current.has(storeId)) current.delete(storeId);
    else current.add(storeId);
    ragStoreSelection.value = Array.from(current);
}



async function toggleWebSearch() {
    // Check against providers list (plural) as defined in model
    const providers = user.value?.web_search_providers || [];
    if (providers.includes('google') && !isGoogleSearchConfigured.value) {
        uiStore.addNotification("Google Web Search is not configured. Please add your API Key in Settings > User Context.", "error");
        return;
    }

    const newState = !isWebSearchActive.value;
    isWebSearchActive.value = newState; // Optimistic UI update
    
    try {
        await authStore.updateUserPreferences({ web_search_enabled: newState });
    } catch (e) {
        console.error("Failed to save web search preference", e);
        uiStore.addNotification("Failed to save settings.", "error");
        // Revert on failure
        isWebSearchActive.value = !newState;
    }
}

async function toggleUserPref(key) {
    if (!authStore.user) return;

    // Admin policy enforcement (client-side guard; the server also rejects these).
    if (authStore.isFieldLocked(key)) {
        const forcedVal = authStore.fieldPolicy(key)?.forced_value;
        uiStore.addNotification(
            authStore.isFieldForced(key)
                ? `This setting is managed by an administrator (pinned to: ${forcedVal}).`
                : 'This setting is locked by an administrator.',
            'warning'
        );
        return;
    }

    const currentValue = !!authStore.user[key];
    const newValue = !currentValue;

    if (key === 'herd_mode_enabled' && !currentValue && !canEnableHerd.value) {
        uiStore.addNotification("Please configure Herd participants in Settings > User Context first.", "warning");
        return;
    }

    try {
        // Store action handles the optimistic update and API call internally.
        await authStore.updateUserPreferences({ [key]: newValue }, true);
    } catch (e) {
        console.error(`Failed to toggle preference [${key}]:`, e);
        uiStore.addNotification(`Failed to save ${key.replace(/_/g, ' ')} setting.`, "error");
        // Revert the optimistic flip so the switch reflects the persisted state.
        if (authStore.user) {
            authStore.user = { ...authStore.user, [key]: currentValue };
        }
    }
}

// ─── Capabilities Toggles (Misc / Feature Hub inside Generation Controls) ───
const isCapabilitiesOpen = ref(false);

// Comprehensive lollms_client discussion.chat() flag registry.
// Each `key` maps 1:1 to a `users.*` column and is toggled via toggleUserPref().
// Entries are grouped by section header (see `capabilityGroups` below) for readability.
const capabilityFlags = [
    // ── Conversation & Artefacts ──
    { key: 'artefacts_enabled',          label: 'Workspace Artefacts',  emoji: '📦', group: 'conversation', description: 'Create versioned files, documents & code inside the discussion workspace.' },
    { key: 'auto_activate_artefacts',    label: 'Auto-Activate Files',  emoji: '📂', group: 'conversation', description: 'Newly created files become immediately visible to the AI between rounds.' },
    { key: 'note_generation_enabled',    label: 'AI Notes',             emoji: '📝', group: 'conversation', description: 'The AI can emit structured <note> blocks saved to your library.' },
    { key: 'inline_widgets_enabled',     label: 'Inline Widgets',       emoji: '🧩', group: 'conversation', description: 'Render live sandbox HTML mini-apps inline in the message stream.' },
    { key: 'form_building_enabled',      label: 'Interactive Forms',    emoji: '📋', group: 'conversation', description: 'Let the AI deploy interactive forms with fields, selects, sliders.' },
    { key: 'enable_books',               label: 'Book Building',        emoji: '📚', group: 'conversation', description: 'The AI can write book chapters as document artefacts (keyword-gated).' },

    // ── Skills ──
    { key: 'skills_building_enabled',    label: 'Skill Building',       emoji: '✨', group: 'skills', description: 'The AI captures useful patterns as reusable skills.' },
    { key: 'skills_library_enabled',     label: 'Skill Auto-Search',    emoji: '🔎', group: 'skills', description: 'Inject the most relevant saved skill automatically per turn.' },
    { key: 'enable_skill_editing',       label: 'Skill Editing',        emoji: '🔧', group: 'skills', description: 'AI can read/patch/test SKILL.md files in-place (requires LCP binding).' },
    { key: 'enable_skillmaker',          label: 'Skill Maker (RSI)',    emoji: '🌟', group: 'skills', description: 'Enables the heavy child-agent + auto-commit cycle for skill creation.' },

    // ── Memory ──
    { key: 'memory_enabled',             label: 'Long-Term Memory',     emoji: '🐘', group: 'memory', description: 'Deep recall and new memory recording on every turn.' },
    { key: 'auto_memory_enabled',        label: 'Auto-Dream Cycle',     emoji: '💤', group: 'memory', description: 'Auto-consolidate, reinforce & decay memories in background.' },
    { key: 'enable_episodic_memory',     label: 'Episodic Memory',      emoji: '📖', group: 'memory', description: 'Persist meaningful conversation turns as episodic memories.' },
    { key: 'enable_deep_memory_pulling', label: 'Deep Memory Pull',     emoji: '🔮', group: 'memory', description: 'Pre-retrieve relevant deep memories into working memory per turn.' },

    // ── Knowledge & RAG ──
    { key: 'prehydrate_rag',             label: 'Pre-Hydrate RAG',      emoji: '🧽', group: 'knowledge', description: 'Query RAG before generation and inject context (50k char cap).' },
    { key: 'enable_data_tools',          label: 'Data Tools',           emoji: '📊', group: 'knowledge', description: 'Auto-mount SQL/pandas tools when data files exist in workspace.' },

    // ── Images ──
    { key: 'image_generation_enabled',   label: 'Image Generation',     emoji: '🎨', group: 'images', description: '<generate_image> tag renders via the active TTI binding.' },
    { key: 'image_editing_enabled',      label: 'Image Editing',        emoji: '🖌️', group: 'images', description: 'Modify previously generated images via <edit_image>.' },

    // ── Office ──
    { key: 'powerpoint_enabled',         label: 'PowerPoint',           emoji: '📊', group: 'office', description: 'Generate .pptx presentation slides when needed.' },
    { key: 'word_enabled',               label: 'Word',                 emoji: '📄', group: 'office', description: 'Generate .docx Word documents when needed.' },
    { key: 'excel_enabled',              label: 'Excel',                emoji: '📈', group: 'office', description: 'Generate .xlsx Excel spreadsheets when needed.' },
    { key: 'enable_pdf',                 label: 'PDF Tools',            emoji: '📕', group: 'office', description: 'Read/inspect/annotate PDFs (auto-mounts if a PDF is present).' },
    { key: 'enable_powerbi',             label: 'Power BI',             emoji: '📉', group: 'office', description: 'Build/edit/read Power BI semantic models (.bim/.tmdl/.pbip) with DAX measures (auto-mounts if such a file is present).' },
    { key: 'enable_outlook',             label: 'Outlook',              emoji: '📧', group: 'office', description: 'Compose/read Outlook items — .eml emails, .ics invites, .vcf contacts (auto-mounts if such a file is present).' },

    // ── Media ──
    { key: 'enable_generate_video',      label: 'Video Generation',     emoji: '🎬', group: 'media', description: '<generate_video> via TTV binding.' },
    { key: 'enable_edit_video',          label: 'Video Editing',        emoji: '📽️', group: 'media', description: '<edit_video> via TTV binding.' },
    { key: 'enable_generate_music',      label: 'Music Generation',     emoji: '🎵', group: 'media', description: '<generate_music> via TTM binding.' },
    { key: 'enable_edit_music',          label: 'Music Editing',        emoji: '🎶', group: 'media', description: '<edit_music> via TTM binding.' },
    { key: 'enable_synthesize_speech',   label: 'Text-to-Speech',       emoji: '🗣️', group: 'media', description: '<synthesize_speech> via TTS binding.' },

    // ── Vision ──
    { key: 'suppress_images',            label: 'Suppress Vision',      emoji: '🚫', group: 'vision', description: 'Withhold ALL image pixels from model context this turn (negative polarity).' },
    { key: 'enable_vlm_query',           label: 'VLM Query Fallback',   emoji: '👁️', group: 'vision', description: 'Mount tool_vlm_query as vision fallback when active model is blind.' },
    { key: 'enable_computer_use',        label: 'Computer Use',         emoji: '🖱️', group: 'vision', description: 'Desktop automation (screenshots, clicks, typing). Requires vision model.' },

    // ── Code & Tools ──
    { key: 'enable_code_execution',      label: 'Code Execution',       emoji: '⚡', group: 'tools', description: 'Python execution toolset (workspace CWD). Security-sensitive.' },
    { key: 'auto_approve_python',        label: 'Auto-Approve Python',  emoji: '🔓', group: 'tools', description: 'Run Python without confirmation prompts. ONLY in trusted sandboxes.' },
    { key: 'allow_dynamic_tools',        label: 'Dynamic Tools',        emoji: '🛠️', group: 'tools', description: 'Register model-authored .py artefacts as executable LCP tools. Security-sensitive.' },
    { key: 'enable_toolset_editing',     label: 'Toolset Editing',      emoji: '🧰', group: 'tools', description: 'AI can stage/patch/test LCP toolsets in-place (requires LCP binding).' },
    { key: 'enable_toolsmith',           label: 'Toolsmith (RSI)',      emoji: '⚒️', group: 'tools', description: 'Enables the heavy child-agent + auto-commit cycle for tool creation.' },
    { key: 'compact_workspace_tree',     label: 'Compact Workspace Tree', emoji: '🌲', group: 'tools', description: 'Just-in-time workspace discovery via tool_show_workspace_tree (for big repos).' },

    // ── Orchestration & Advanced ──
    { key: 'orchestrator_mode',          label: 'Orchestrator Mode',    emoji: '🎭', group: 'advanced', description: 'Route turn through AgenticRunner sub-agents with sealed reports.' },
    { key: 'dynamic_effort',             label: 'Dynamic Effort',       emoji: '🎚️', group: 'advanced', description: 'Model adjusts its own reasoning effort between rounds via <effort>.' },
    { key: 'list_available_models',      label: 'Model Discovery',      emoji: '🗂️', group: 'advanced', description: 'Allow the AI to list loaded models/bindings and propose switches.' },

    // ── Streaming & Diagnostics ──
    { key: 'forward_artefact_chunks',    label: 'Stream Artefact Chunks', emoji: '📡', group: 'diagnostics', description: 'Forward live artefact body chunks to the UI while streaming.' },
    { key: 'enable_in_message_status',   label: 'In-Message Status',    emoji: '💬', group: 'diagnostics', description: 'Emit progress lines inside <processing> blocks while working.' },
    { key: 'clean_reasoning_at_save',    label: 'Clean Reasoning',      emoji: '🧹', group: 'diagnostics', description: 'Strip reasoning markup from saved assistant message content.' },
    { key: 'verbose',                    label: 'Verbose Telemetry',    emoji: '📈', group: 'diagnostics', description: 'Per-round timing, TTFT, and token-fill telemetry in console.' },
    { key: 'debug',                      label: 'Debug Toolset',        emoji: '🐛', group: 'diagnostics', description: 'Mount debug_toolset and dump the active tool registry.' },
    { key: 'debug_export',               label: 'Debug Export',         emoji: '💾', group: 'diagnostics', description: 'Write per-round prompt dumps to workspace/_debug_dumps/.' },

    // ── Lifestyle ──
    { key: 'herd_mode_enabled',          label: 'Herd Mode',            emoji: '🐺', group: 'lifestyle', description: 'Multiple AI agents debate & critique before answering (multi-agent).' },
    { key: 'scheduler_enabled',          label: 'Task Scheduler',       emoji: '⏰', group: 'lifestyle', description: 'Schedule recurring prompts using cron syntax.' },
    { key: 'street_view_enabled',        label: 'Street View',          emoji: '🗺️', group: 'lifestyle', description: 'Fetch Google Street View images for a location.' },
];

// Section headers used by the Capabilities hub and the AI Character Sheet.
const capabilityGroupMeta = [
    { id: 'conversation', label: '💬 Conversation & Artefacts' },
    { id: 'skills',       label: '✨ Skills' },
    { id: 'memory',       label: '🐘 Memory' },
    { id: 'knowledge',    label: '🧽 Knowledge & RAG' },
    { id: 'images',       label: '🎨 Images' },
    { id: 'office',       label: '📊 Office Documents' },
    { id: 'media',        label: '🎬 Media Generation' },
    { id: 'vision',       label: '👁️ Vision & Automation' },
    { id: 'tools',        label: '⚡ Code & Tools' },
    { id: 'advanced',     label: '🎭 Orchestration' },
    { id: 'diagnostics',  label: '📡 Streaming & Diagnostics' },
    { id: 'lifestyle',    label: '🌟 Lifestyle' },
];

// Grouped view of capability flags consumed by the two UIs (Generation Controls popover + Character Sheet).
const capabilityGroups = computed(() =>
    capabilityGroupMeta
        .map(g => ({ ...g, items: capabilityFlags.filter(c => c.group === g.id) }))
        .filter(g => g.items.length > 0)
);

function isCapabilityOn(cap) {
    return Boolean(user.value?.[cap.key]);
}

// True when an admin has locked or pinned this capability — the user cannot change it.
function isCapabilityLocked(cap) {
    return authStore.isFieldLocked(cap.key);
}

function capabilityLockTitle(cap) {
    const policy = authStore.fieldPolicy(cap.key);
    if (!policy) return '';
    if (policy.forced) return `Managed by administrator (pinned to: ${policy.forced_value})`;
    if (policy.locked) return 'Locked by administrator';
    return '';
}

function toggleCapability(cap) {
    if (isCapabilityLocked(cap)) {
        uiStore.addNotification('This capability is managed by an administrator and cannot be changed.', 'warning');
        return;
    }
    toggleUserPref(cap.key);
}

function navigateToContextSettings() {
    router.push('/settings?section=context');
}

// Prepared list for the AI Character Sheet modal with computed state
const activeCapabilities = computed(() => capabilityFlags.filter(c => isCapabilityOn(c)));
const capabilitiesForModal = computed(() => capabilityFlags.map(c => ({
    ...c,
    active: isCapabilityOn(c)
})));
const groupedCapabilitiesForModal = computed(() =>
    capabilityGroups.value
        .map(grp => ({
            ...grp,
            items: grp.items.map(c => ({ ...c, active: isCapabilityOn(c) }))
        }))
        .filter(grp => grp.items.length > 0)
);

function handleOpenCreateDatastoreModal() {
    uiStore.openModal('createDataStoreFromArtefacts', {
        discussionId: activeDiscussion.value?.id,
        initialMode: 'create',
        titles: []
    });
}

function handleDragEnterRagChip(storeId) {
    hoveredRagStoreId.value = storeId;
}

function handleDragLeaveRagChip(storeId) {
    if (hoveredRagStoreId.value === storeId) {
        hoveredRagStoreId.value = null;
    }
}

function handleDropOnRagChip(event, targetStoreId, targetStoreName) {
    event.preventDefault();
    event.stopPropagation();
    hoveredRagStoreId.value = null;
    const artefactTitle = event.dataTransfer.getData('text/lollms-artefact-title');
    if (artefactTitle && activeDiscussion.value) {
        uiStore.openModal('createDataStoreFromArtefacts', {
            discussionId: activeDiscussion.value.id,
            titles: [artefactTitle],
            initialMode: 'existing',
            targetDatastoreId: targetStoreId,
            defaultName: targetStoreName
        });
    }
}

function showFeatureInfo(feature) {
    if (feature.id === 'rag') {
        if (ragStoreSelection.value.length > 0) {
            router.push({ path: '/datastores', query: { storeId: ragStoreSelection.value[0] } });
            return;
        } else {
            router.push('/datastores');
            return;
        }
    }
    // We now use a dedicated modal for a richer editorial experience
    uiStore.openModal('featureInfo', feature);
}

function showHiddenFeaturesModal() {
    let content = "";
    hiddenFeatures.value.forEach(feat => {
        content += `### ${feat.modalTitle || feat.label}\n`;
        if (feat.modalDescription) content += `${feat.modalDescription}\n`;
        if (feat.systemPrompt) {
            content += `\n**System Prompt**\n\`\`\`text\n${feat.systemPrompt}\n\`\`\``;
        }
        content += `\n\n---\n\n`;
    });
    
    // Remove trailing separator
    content = content.replace(/\n\n---\n\n$/, '');

    uiStore.openModal('interactiveOutput', {
        title: `Additional Active Features (+${hiddenFeatures.value.length})`,
        content: content
    });
}

const activeFeatures = computed(() => {
    const features = [];
    if (user.value?.herd_mode_enabled) {
        features.push({
            id: 'herd',
            icon: IconUserGroup,
            label: `Herd Mode (${user.value.herd_rounds} rounds)`,
            colorClass: 'text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-900/20 border-amber-200 dark:border-amber-800',
            title: `Herd Mode Active.`,
            modalTitle: 'Herd Mode Orchestration',
            modalDescription: 'A collaborative multi-agent workflow. Your request is processed by a "Pre-code" crew (Brainstorming), synthesized by a Leader, critiqued by a "Post-code" crew, and refined into a final answer.',
            systemPrompt: '(Dynamic Context) The system orchestrates multiple agent interactions. It injects specific system prompts for each agent (e.g., "You are a creative thinker...") and manages the debate history context.'
        });
    }
    if (ragStoreSelection.value.length > 0) {
        const storeNames = activeRagStoresInfo.value.map(s => s.name);
        const labelText = storeNames.length === 1 
            ? `RAG: ${storeNames[0]}` 
            : `RAG: ${storeNames.length} DBs (${storeNames.join(', ')})`;
        features.push({ 
            id: 'rag', 
            icon: IconDatabase, 
            label: labelText, 
            colorClass: 'text-green-600 dark:text-green-400 bg-green-50 dark:bg-green-900/20 border-green-200 dark:border-green-800', 
            title: `Active Knowledge Bases: ${storeNames.join(', ')}`,
            modalTitle: 'RAG (Retrieval-Augmented Generation)',
            modalDescription: `Active Knowledge Bases: ${storeNames.join(', ')}. Strategy: ${user.value?.rag_retrieval_mode || 'hybrid'}. Retrieves relevant document chunks to ground the AI in factual data.`,
            systemPrompt: '## Context from Data Stores\n[Chunk 1] content...\n[Chunk 2] content...'
        });
    }
    if (mcpToolSelection.value.length > 0) {
        features.push({ 
            id: 'tools', 
            icon: IconMcp, 
            label: 'Tools', 
            colorClass: 'text-purple-600 dark:text-purple-400 bg-purple-50 dark:bg-purple-900/20 border-purple-200 dark:border-purple-800', 
            title: `${mcpToolSelection.value.length} Tool(s) Active`,
            modalTitle: 'MCP Tools',
            modalDescription: `Active Tools: ${mcpToolSelection.value.length}. Allows the AI to execute external functions (e.g., file system access, API calls) via the Model Context Protocol.`,
            systemPrompt: '(Tool Definitions injected as JSON Schema). The model outputs tool calls which are executed by the system.'
        });
    }
    if (isWebSearchActive.value) {
        features.push({
            id: 'web_search',
            icon: IconGlobeAlt,
            label: currentProviderName.value,
            colorClass: 'text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800',
            title: `Web Search Active (${currentProviderName.value}).`,
            modalTitle: 'Web Search',
            modalDescription: `Provider: ${currentProviderName.value}. The AI can search the internet for real-time information if it determines the query requires it.`,
            systemPrompt: 'User: "..." Do you need to search? -> [Search Action] -> ## Web Search Context:\n### Title\nContent...'
        });
    }
    if (isReasoningEffortActive.value) {
        features.push({ 
            id: 'thinking', 
            icon: IconThinking, 
            label: `Reasoning (${reasoningEffort.value || 'low'})`, 
            colorClass: 'text-indigo-600 dark:text-indigo-400 bg-indigo-50 dark:bg-indigo-900/20 border-indigo-200 dark:border-indigo-800', 
            title: `Reasoning Effort: ${reasoningEffort.value || 'low'}.`,
            modalTitle: 'Thinking / Reasoning Effort',
            modalDescription: `Enables Chain-of-Thought reasoning. Effort: ${reasoningEffort.value || 'low'}.`,
            systemPrompt: `Reasoning effort set to '${reasoningEffort.value || 'low'}'.`
        });
    }
    if (isCustomTemp.value) {
        features.push({ 
            id: 'temperature', 
            icon: IconAdjustmentsHorizontal, 
            label: `Temp: ${customTemp.value}`, 
            colorClass: 'text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-900/20 border-amber-200 dark:border-amber-800', 
            title: `Custom Temperature: ${customTemp.value}`,
            modalTitle: 'Custom Temperature',
            modalDescription: `Sampling temperature overridden to ${customTemp.value}.`,
            systemPrompt: `Sampling temperature set to ${customTemp.value}.`
        });
    }
    if (isCustomRounds.value) {
        features.push({ 
            id: 'rounds', 
            icon: IconClock, 
            label: `Rounds: ${customRounds.value}`, 
            colorClass: 'text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800', 
            title: `Max Reasoning Rounds: ${customRounds.value}`,
            modalTitle: 'Max Reasoning Rounds',
            modalDescription: `Agentic reasoning loop budget limited to ${customRounds.value} rounds.`,
            systemPrompt: `max_nb_rounds set to ${customRounds.value}.`
        });
    }
    if (user.value?.image_annotation_enabled) {
        features.push({ 
            id: 'annotation', 
            icon: IconObservation, 
            label: 'Annotate', 
            colorClass: 'text-pink-600 dark:text-pink-400 bg-pink-50 dark:bg-pink-900/20 border-pink-200 dark:border-pink-800', 
            title: 'Image Annotation Enabled.',
            modalTitle: 'Image Annotation',
            modalDescription: 'Enables the AI to detect objects in images and provide coordinates.',
            systemPrompt: '## Image Annotation: Use <annotate>[JSON]</annotate> for bounding boxes/points.'
        });
    }
    if (user.value?.memory_enabled) {
        features.push({ 
            id: 'memory', 
            icon: IconThinking, 
            label: user.value.auto_memory_enabled ? 'Memory (Auto)' : 'Memory', 
            colorClass: 'text-teal-600 dark:text-teal-400 bg-teal-50 dark:bg-teal-900/20 border-teal-200 dark:border-teal-800', 
            title: 'Long-Term Memory Active.',
            modalTitle: 'Long-Term Memory',
            modalDescription: 'Injects stored memories into context and allows the AI to save new facts.',
            systemPrompt: '## Long-Term Memory Bank\n[Memory #1] ...\n## Memory Management\nManage memories using these tags:\n- Add: <new_memory>...'
        });
    }
    if (user.value?.skills_library_enabled) {
        features.push({ 
            id: 'skills_lib', 
            icon: IconDatabase, 
            label: 'Skill Auto-Search', 
            colorClass: 'text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-900/20 border-emerald-200 dark:border-emerald-800', 
            title: 'Skill Auto-Search Active.',
            modalTitle: 'Skill Auto-Search',
            modalDescription: 'Automatically searches your Skills library and injects relevant skills into the context.',
            systemPrompt: '## Relevant Skills Retrieved:\n--- Skill: Name ---\n...'
        });
    }
    if (user.value?.skills_building_enabled) {
        features.push({ 
            id: 'skills_build', 
            icon: IconPencil, 
            label: 'Skill Builder', 
            colorClass: 'text-sky-600 dark:text-sky-400 bg-sky-50 dark:bg-sky-900/20 border-sky-200 dark:border-sky-800', 
            title: 'Skill Builder Enabled.',
            modalTitle: 'Skill Builder',
            modalDescription: 'Allows the AI to save new skills to your library based on conversations.',
            systemPrompt: '## Skill Building: Use <skill title="..." description="..." category="...">content</skill> to remember reusable code patterns or rules.'
        });
    }
    if (currentModelVisionSupport.value) {
        features.push({ 
            id: 'vision', 
            icon: IconEye, 
            label: 'Vision', 
            colorClass: 'text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800', 
            title: 'Vision Supported.',
            modalTitle: 'Computer Vision',
            modalDescription: 'The currently selected model supports image input analysis.',
            systemPrompt: '(Images are encoded and passed directly to the model\'s visual encoder).'
        });
    }
    if (user.value?.image_generation_enabled) {
        features.push({ 
            id: 'img_gen', 
            icon: IconPhoto, 
            label: 'ImgGen', 
            colorClass: 'text-fuchsia-600 dark:text-fuchsia-400 bg-fuchsia-50 dark:bg-fuchsia-900/20 border-fuchsia-200 dark:border-fuchsia-800', 
            title: 'Image Generation Enabled.',
            modalTitle: 'Image Generation',
            modalDescription: 'Allows the AI to generate images from text descriptions.',
            systemPrompt: `## Image Gen: Use <generate_image width="W" height="H" n="N">prompt</generate_image>.${user.value.image_generation_system_prompt ? '\n(Plus user system prompt)' : ''}`
        });
    }
    if (user.value?.image_editing_enabled) {
        features.push({ 
            id: 'img_edit', 
            icon: IconPencil, 
            label: 'ImgEdit', 
            colorClass: 'text-violet-600 dark:text-violet-400 bg-violet-50 dark:bg-violet-900/20 border-violet-200 dark:border-violet-800', 
            title: 'Image Editing Enabled.',
            modalTitle: 'Image Editing',
            modalDescription: 'Allows the AI to modify existing images.',
            systemPrompt: '## Image Edit: Use <edit_image source_index="-1" strength="0.8">prompt</edit_image>.'
        });
    }
    if (user.value?.powerpoint_enabled) {
        features.push({ 
            id: 'powerpoint', 
            icon: IconPresentationChartBar, 
            label: 'PowerPoint', 
            colorClass: 'text-orange-600 dark:text-orange-400 bg-orange-50 dark:bg-orange-900/20 border-orange-200 dark:border-orange-800', 
            title: 'PowerPoint Enabled.',
            modalTitle: 'PowerPoint',
            modalDescription: 'The AI generates .pptx presentation slides automatically through the chat pipeline when needed.',
            systemPrompt: '## PowerPoint: Presentation slides (.pptx) are generated automatically when needed.'
        });
    }
    if (user.value?.word_enabled) {
        features.push({ 
            id: 'word', 
            icon: IconFileText, 
            label: 'Word', 
            colorClass: 'text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800', 
            title: 'Word Enabled.',
            modalTitle: 'Word',
            modalDescription: 'The AI generates .docx Word documents automatically through the chat pipeline when needed.',
            systemPrompt: '## Word: Word documents (.docx) are generated automatically when needed.'
        });
    }
    if (user.value?.excel_enabled) {
        features.push({ 
            id: 'excel', 
            icon: IconDatabase, 
            label: 'Excel', 
            colorClass: 'text-green-600 dark:text-green-400 bg-green-50 dark:bg-green-900/20 border-green-200 dark:border-green-800', 
            title: 'Excel Enabled.',
            modalTitle: 'Excel',
            modalDescription: 'The AI generates .xlsx Excel spreadsheets automatically through the chat pipeline when needed.',
            systemPrompt: '## Excel: Excel spreadsheets (.xlsx) are generated automatically when needed.'
        });
    }
    if (user.value?.note_generation_enabled) {
        features.push({ 
            id: 'notes', 
            icon: IconFileText, 
            label: 'Note Building', 
            colorClass: 'text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-900/20 border-amber-200 dark:border-amber-800', 
            title: 'Note Building Enabled.',
            modalTitle: 'Note Building',
            modalDescription: 'Allows the AI to create structured research notes saved directly to your library.',
            systemPrompt: '## Notes: Use <note title="Title">...</note> for structured data.'
        });
    }
    if (user.value?.artefacts_enabled) {
        features.push({ 
            id: 'artefacts', 
            icon: IconFileText, 
            label: 'Artefacts', 
            colorClass: 'text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800', 
            title: 'Artefacts Generation Enabled.',
            modalTitle: 'Artefacts',
            modalDescription: 'Enables high-fidelity modular file, code, and document creation inside your workspace.',
            systemPrompt: 'Allows generation of structured workspace artefacts.'
        });
    }
    if (user.value && user.value.inline_widgets_enabled === true) {
        features.push({ 
            id: 'widgets', 
            icon: IconCpuChip, 
            label: 'Widgets', 
            colorClass: 'text-indigo-600 dark:text-indigo-400 bg-indigo-50 dark:bg-indigo-900/20 border-indigo-200 dark:border-indigo-800', 
            title: 'Widget Building Enabled.',
            modalTitle: 'Interactive Widgets',
            modalDescription: 'Allows the AI to create live, interactive HTML components for visualizations and tools.',
            systemPrompt: '## Widgets: Use <lollms_inline title="...">...</lollms_inline> for HTML apps.'
        });
    }
    if (isTtsActive.value || isSttActive.value) {
        features.push({ 
            id: 'audio', 
            icon: IconMicrophone, 
            label: 'Audio', 
            colorClass: 'text-cyan-600 dark:text-cyan-400 bg-cyan-50 dark:bg-cyan-900/20 border-cyan-200 dark:border-cyan-800', 
            title: 'Audio Features Enabled.',
            modalTitle: 'Audio Features',
            modalDescription: 'Speech-to-Text (STT) and/or Text-to-Speech (TTS) are configured and active.',
            systemPrompt: '(Handled by audio processing modules, no text prompt injection)'
        });
    }
    if (user.value?.street_view_enabled && user.value?.google_api_key) {
        features.push({
            id: 'street_view',
            icon: IconMap,
            label: 'Street View',
            colorClass: 'text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-900/20 border-amber-200 dark:border-amber-800',
            title: 'Street View Enabled.',
            modalTitle: 'Google Street View',
            modalDescription: 'Allows the AI to retrieve street view images for a given location using Google Maps Static API.',
            systemPrompt: '## Street View: Use <street_view>location</street_view>.'
        });
    }
    if (user.value?.scheduler_enabled) {
        features.push({
            id: 'scheduler',
            icon: IconClock,
            label: 'Scheduler',
            colorClass: 'text-indigo-600 dark:text-indigo-400 bg-indigo-50 dark:bg-indigo-900/20 border-indigo-200 dark:border-indigo-800',
            title: 'Task Scheduler Enabled.',
            modalTitle: 'Proactive Scheduler',
            modalDescription: 'Allows the AI to schedule recurrent tasks using CRON syntax.',
            systemPrompt: '## Scheduler: Use <schedule_task name="..." cron="...">Prompt</schedule_task>.'
        });
    }
    if (user.value?.google_drive_enabled) {
        features.push({
            id: 'gdrive',
            icon: IconGoogleDrive,
            label: 'Drive',
            colorClass: 'text-green-600 dark:text-green-400 bg-green-50 dark:bg-green-900/20 border-green-200 dark:border-green-800',
            title: 'Google Drive Access.',
            modalTitle: 'Google Drive',
            modalDescription: 'Allows reading and listing files from your Google Drive.',
            systemPrompt: '## Drive: <google_drive_list>id</google_drive_list>'
        });
    }
    if (user.value?.google_calendar_enabled) {
        features.push({
            id: 'gcal',
            icon: IconCalendar,
            label: 'Calendar',
            colorClass: 'text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800',
            title: 'Google Calendar Access.',
            modalTitle: 'Google Calendar',
            modalDescription: 'Allows managing events on your Google Calendar.',
            systemPrompt: '## Calendar: <calendar_add>...</calendar_add>'
        });
    }
    return features;
});

const showHeaderRow = computed(() => showContextBar.value || activeFeatures.value.length > 0);
const maxVisibleBadges = 5;
const visibleFeatures = computed(() => activeFeatures.value.slice(0, maxVisibleBadges));
const hiddenFeatures = computed(() => activeFeatures.value.slice(maxVisibleBadges));

function openStagedImageViewer(startIndex) { uiStore.openImageViewer({ imageList: stagedImages.value.map((img) => ({ src: img.previewUrl, prompt: `Uploaded image: ${img.file.name}` })), startIndex }); }
function viewAttachedSkill(skill) { uiStore.openModal('skillEditor', { skill }); }

function viewLoadedContextItem(item) {
    if (item.type === 'skill') {
        uiStore.openModal('skillEditor', { skill: item });
    } else {
        uiStore.openModal('noteEditor', { note: item });
    }
}

function viewAttachedFile(file) {
    if (!activeDiscussion.value || !file?.title) return;

    // Ensure data zone is visible and focus on the workspace document
    uiStore.openWorkspaceArtefact(file.title);
}
function getGroupExtension(group) {
    const title = group?.title || '';
    const parts = title.split('.');
    return parts.length > 1 ? parts.pop().toLowerCase() : '';
}

const IMAGE_EXTENSIONS = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'svg'];
const MIME_MAP = {
    png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif',
    webp: 'image/webp', bmp: 'image/bmp', svg: 'image/svg+xml'
};
const isImageArtefact = (name) => {
    if (!name) return false;
    const ext = String(name).toLowerCase().split('.').pop();
    return IMAGE_EXTENSIONS.includes(ext);
};
const getExtLabel = (name) => {
    const ext = String(name || '').toLowerCase().split('.').pop();
    return ext ? ext.toUpperCase().slice(0, 4) : '';
};

// ── Filetype icons for known extensions (xlsx, pdf, docx, pptx, audio, code) ──
const FILE_TYPE_ICONS = {
    xlsx: IconTable, xlsm: IconTable, xls: IconTable, csv: IconTable,
    pdf: IconFileText, docx: IconFileText, doc: IconFileText, rtf: IconFileText, odt: IconFileText,
    pptx: IconPresentationChartBar, ppt: IconPresentationChartBar,
    mp3: IconSpeakerWave, wav: IconSpeakerWave, m4a: IconSpeakerWave, ogg: IconSpeakerWave, flac: IconSpeakerWave,
    py: IconCode, js: IconCode, ts: IconCode, html: IconCode, css: IconCode, json: IconCode,
    sql: IconCode, sh: IconCode, xml: IconCode, yaml: IconCode, yml: IconCode,
    md: IconFileText, txt: IconFileText,
};
const FILE_TYPE_COLORS = {
    xlsx: 'text-emerald-500', xlsm: 'text-emerald-500', xls: 'text-emerald-500', csv: 'text-emerald-500',
    pdf: 'text-red-500', docx: 'text-blue-500', doc: 'text-blue-500', rtf: 'text-blue-500', odt: 'text-blue-500',
    pptx: 'text-orange-500', ppt: 'text-orange-500',
    mp3: 'text-purple-500', wav: 'text-purple-500', m4a: 'text-purple-500', ogg: 'text-purple-500', flac: 'text-purple-500',
};
function getFileTypeIcon(name) {
    const ext = String(name || '').toLowerCase().split('.').pop();
    return FILE_TYPE_ICONS[ext] || null;
}
function getFileTypeIconColor(name) {
    const ext = String(name || '').toLowerCase().split('.').pop();
    return FILE_TYPE_COLORS[ext] || '';
}
const isGroupImage = (group) => {
    if (!group) return false;
    if (group.artefact_type === 'image') return true;
    return isImageArtefact(group.title);
};

// ── Image thumbnails for artefact chips ──
// Bytes live server-side in workspace_data/<title>; we resolve them through the
// authenticated fetchArtefactContent action (strategy 'raw') and cache one blob
// object URL per artefact title+version. All URLs are revoked on unmount.
const artefactThumbnails = ref({});
const thumbnailFetches = new Map();

function getThumbnailCacheKey(group) {
    const file = group.selectedFile || group.latest;
    return `${group.title}::v${file?.version ?? 'latest'}`;
}

function getArtefactThumbnail(group) {
    const cacheKey = getThumbnailCacheKey(group);
    if (artefactThumbnails.value[cacheKey]) return artefactThumbnails.value[cacheKey];
    if (thumbnailFetches.has(cacheKey)) return '';

    const file = group.selectedFile || group.latest;
    if (!file || !discussionsStore.currentDiscussionId) return '';

    // Use the proven authenticated /download blob route (same as ArtefactSplitView
    // and ArtefactCard) — returns raw file bytes, no JSON/base64 ambiguity.
    const fetchPromise = apiClient.get(
        `/api/discussions/${encodeURIComponent(discussionsStore.currentDiscussionId)}/artefacts/${encodeURIComponent(group.title)}/download${file.version ? `?version=${file.version}` : ''}`,
        { responseType: 'blob' }
    )
        .then((response) => {
            const ext = getGroupExtension(group);
            const mime = MIME_MAP[ext] || 'image/png';
            const blob = new Blob([response.data], { type: mime });
            const url = URL.createObjectURL(blob);
            artefactThumbnails.value[cacheKey] = url;
            return url;
        })
        .catch(() => '')
        .finally(() => thumbnailFetches.delete(cacheKey));

    thumbnailFetches.set(cacheKey, fetchPromise);
    return '';
}

watch(groupedAttachedFiles, (groups) => {
    (groups || []).forEach((group) => {
        if (isGroupImage(group)) getArtefactThumbnail(group);
    });
}, { immediate: true, deep: false });

function releaseArtefactThumbnails() {
    Object.values(artefactThumbnails.value).forEach((url) => {
        if (url) URL.revokeObjectURL(url);
    });
    artefactThumbnails.value = {};
}

function isGroupExecutable(group) {
    const ext = getGroupExtension(group);
    return ['html', 'mermaid', 'svg', 'py', 'js', 'json', 'python', 'javascript'].includes(ext);
}

function getGroupExecuteTitle(group) {
    const ext = getGroupExtension(group);
    if (['html', 'mermaid', 'svg'].includes(ext)) return 'Show Render / Preview';
    return 'Execute Code';
}

async function handleExecuteGroup(group) {
    const targetFile = group.selectedFile || group.latest;
    if (!targetFile) return;

    uiStore.addNotification("Fetching content for execution...", "info");
    try {
        const data = await discussionsStore.fetchArtefactContent({
            discussionId: discussionsStore.currentDiscussionId,
            artefactTitle: targetFile.title,
            version: targetFile.version,
            strategy: 'raw'
        });

        let content = '';
        if (typeof data === 'string') {
            content = data;
        } else if (data && typeof data === 'object') {
            content = data.content ?? '';
        }

        const ext = getGroupExtension(group);
        const title = targetFile.title;
        const cleanContent = content.trim();

        if (ext === 'html') {
            const blob = new Blob([cleanContent], { type: 'text/html' });
            const url = URL.createObjectURL(blob);
            window.open(url, '_blank');
            setTimeout(() => URL.revokeObjectURL(url), 60000);
            uiStore.addNotification("HTML opened in a new tab.", "success");
        } else if (ext === 'svg') {
            const htmlContent = `<div style="width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; padding: 1rem;">${cleanContent}</div>`;
            uiStore.openModal('interactiveOutput', { htmlContent, title: `SVG Preview: ${title}`, contentType: 'svg' });
        } else if (ext === 'mermaid') {
            uiStore.openModal('interactiveOutput', {
                title: `Mermaid Diagram: ${title}`,
                contentType: 'mermaid',
                sourceCode: cleanContent
            });
        } else if (ext === 'js' || ext === 'javascript') {
            const createDynamicFn = window.Function;
            try {
                let capturedOutput = '';
                const originalLog = console.log;
                console.log = (...args) => { capturedOutput += args.map(String).join(' ') + '\n'; };

                const result = (new createDynamicFn(cleanContent))();
                if (result !== undefined && result !== null) {
                    capturedOutput += String(result);
                }
                console.log = originalLog;

                const outputText = capturedOutput.trim() || 'Execution finished with no output.';
                uiStore.openModal('interactiveOutput', { content: `### Execution Output\n\`\`\`\n${outputText}\n\`\`\``, title: `JS Output: ${title}` });
            } catch (e) {
                uiStore.openModal('interactiveOutput', { content: `### Execution Error\n\`\`\`\n${e.toString()}\n\`\`\``, title: `JS Error: ${title}` });
            }
        } else if (ext === 'py' || ext === 'python') {
            const pyodideStore = (await import('../../stores/pyodide')).usePyodideStore();
            uiStore.addNotification("Loading Python environment...", "info");
            if (!pyodideStore.isReady) {
                await pyodideStore.initialize();
            }

            const canvasId = `code-canvas-${Date.now()}`;
            const result = await pyodideStore.runCode(cleanContent, {
                canvasSelector: `#${canvasId}`
            });

            const outputText = result.error || result.output || (result.image || result.usesCanvas ? '' : 'Execution finished with no output.');

            if (result.usesCanvas) {
                uiStore.openModal('interactiveOutput', { canvasId: canvasId, title: `Python Canvas: ${title}` });
            } else if (result.image) {
                const htmlContent = `<div style="text-align: center;"><img src="data:image/png;base64,${result.image}" class="max-w-full h-auto mx-auto" /></div>`;
                uiStore.openModal('interactiveOutput', { htmlContent, title: `Python Output: ${title}` });
            } else {
                uiStore.openModal('interactiveOutput', { content: `### Python Output\n\`\`\`\n${outputText}\n\`\`\``, title: `Python Output: ${title}` });
            }
        } else {
            uiStore.openModal('interactiveOutput', { content: cleanContent, title: `Viewer: ${title}` });
        }
    } catch (e) {
        console.error("Execution failed:", e);
        uiStore.addNotification("Execution failed: " + e.message, "error");
    }
}

async function removeArtefact(file) { 
    if (!activeDiscussion.value) return; 
    const confirmed = await uiStore.showConfirmation({ 
        title: 'Delete Document', 
        message: `Are you sure you want to permanently delete "${file.title}" and all its versions from this discussion?`, 
        confirmText: 'Delete',
        danger: true
    }); 

    if (confirmed.confirmed) {
        // We don't 'await' here so the modal closes and the chip disappears instantly 
        // while the background request in the store handles the rest.
        discussionsStore.deleteArtefact({ 
            discussionId: activeDiscussion.value.id, 
            artefactTitle: file.title 
        }); 
    }
}
function removeStagedImage(index) { const removed = stagedImages.value.splice(index, 1)[0]; if (removed && removed.previewUrl) URL.revokeObjectURL(removed.previewUrl); }
function triggerFileUpload(mode = 'text_and_embedded_images') { currentUploadPdfMode.value = mode; fileInput.value?.click(); }
function triggerImageUpload() { imageInput.value?.click(); }
async function handleFilesInput(files, { viaFileInput = false } = {}) {
    if (files.length === 0) return;
    // Entrypoint-aware routing: when the document file-input carries an explicit
    // 'as_is' ingestion mode, ALL files (including images) must flow into the
    // workspace artefact pipeline as byte-preserved, editable artefacts — not
    // as vision attachments. Generic paths (Images tile, paste, drop, event bus)
    // keep vision-staging as the default for image MIME types.
    const asIsIngest = viaFileInput && currentUploadPdfMode.value === 'as_is';
    const images = asIsIngest ? [] : files.filter(f => f.type.startsWith('image/'));
    const others = asIsIngest ? files : files.filter(f => !f.type.startsWith('image/'));
    if (images.length > 0) images.forEach(file => { stagedImages.value.push({ file, previewUrl: URL.createObjectURL(file) }); });
    if (others.length > 0) {
        if (!activeDiscussion.value) await discussionsStore.createNewDiscussion();
        if (activeDiscussion.value) { 
            isUploading.value = true; 
            uploadingMessage.value = 'Adding files to workspace...';

            const hintTimer = setTimeout(() => {
                uploadingMessage.value = 'Preparing ingestion environment (might be installing required libraries)...';
            }, 5000);

            try { 
                await Promise.all(others.map(file => discussionsStore.addArtefact({ discussionId: activeDiscussion.value.id, file, extractImages: true, auto_load: true, pdfMode: currentUploadPdfMode.value }))); 
                await discussionsStore.fetchArtefacts(activeDiscussion.value.id);
                await discussionsStore.fetchContextStatus(activeDiscussion.value.id);
            } finally { 
                clearTimeout(hintTimer);
                isUploading.value = false; 
            } 
        }
    }
}
async function handleFileUpload(event) { const files = Array.from(event.target.files || []); await handleFilesInput(files, { viaFileInput: true }); event.target.value = ''; }
async function handleImageUpload(event) { const files = Array.from(event.target.files || []); await handleFilesInput(files, { viaFileInput: false }); event.target.value = ''; }
async function handleDrop(event) { event.stopPropagation(); isDraggingOver.value = false; const files = Array.from(event.dataTransfer.files); if (files.length > 0) { await handleFilesInput(files); } }
async function handlePaste(event) {
    event.stopPropagation();
    const items = (event.clipboardData || window.clipboardData).items;
    const imageFiles = [];
    for (let i = 0; i < items.length; i++) { if (items[i].type.indexOf("image") !== -1) { const blob = items[i].getAsFile(); if (blob) { const extension = (blob.type.split('/')[1] || 'png').toLowerCase().replace('jpeg', 'jpg'); imageFiles.push(new File([blob], `pasted_image_${Date.now()}.${extension}`, { type: blob.type })); } } }
    if (imageFiles.length > 0) { event.preventDefault(); await handleFilesInput(imageFiles); }
}
async function handleImportFromInternet() { if (!activeDiscussion.value) { uiStore.addNotification('Please start a discussion first.', 'warning'); return; } uiStore.openModal('importFromInternet', { discussionId: activeDiscussion.value.id, mode: 'url' }); }
async function handleCreateManualArtefact() { if (!activeDiscussion.value) { uiStore.addNotification('Please start a discussion first.', 'warning'); return; } uiStore.openModal('createArtefact', { discussionId: activeDiscussion.value.id }); }
function handlePromptSelection(content) {
    const placeholders = placeholderParser.parse(content);
    if (placeholders.length > 0) {
        uiStore.openModal('fillPlaceholders', {
            promptTemplate: content,
            onConfirm: (filled) => {
                messageText.value = (messageText.value ? messageText.value + '\n' : '') + filled;
                adjustTextareaHeight();
            }
        });
    } else {
        messageText.value = (messageText.value ? messageText.value + '\n' : '') + content;
        adjustTextareaHeight();
    }
}

const filteredUserPromptsByCategory = computed(() => {
    if (!userPromptSearchTerm.value) return userPromptsByCategory.value;
    const term = userPromptSearchTerm.value.toLowerCase();
    const result = {};
    for (const [cat, prompts] of Object.entries(userPromptsByCategory.value)) { const filtered = prompts.filter(p => p.name.toLowerCase().includes(term)); if (filtered.length > 0) result[cat] = filtered; }
    return result;
});

// --- In-chat voice input (STT) -------------------------------------------
// Configurable insertion mode ("edit" = append to the current prompt,
// "full" = replace it) and end-of-speech handling (manual stop vs. silence
// auto-stop). Persisted in localStorage under lollms_input_stt_*.
const sttMode = ref(localStorage.getItem('lollms_input_stt_mode') || 'edit');
const sttAutoStop = ref(localStorage.getItem('lollms_input_stt_auto_stop') !== 'false');
// Trailing-silence window before auto-stop fires. Longer than 1s so a natural
// pause *within* a sentence ("ok, thank you") doesn't end the utterance early;
// onset-gating in useChatVoiceInput ensures silence only counts after speech.
const sttSilenceMs = 2000;

watch(sttMode, (v) => localStorage.setItem('lollms_input_stt_mode', v));
watch(sttAutoStop, (v) => localStorage.setItem('lollms_input_stt_auto_stop', v ? 'true' : 'false'));

const voiceInput = useChatVoiceInput();
const { elapsedMs: recElapsedMs, levelHistory: recLevelHistory, isTranscribing } = voiceInput;
// The composable owns the recording flag; mirror it into the pre-existing
// ``isRecording`` ref so the template and other consumers stay in sync.
watch(voiceInput.isRecording, (v) => { isRecording.value = v; });

const recordingTimeLabel = computed(() => {
    const total = Math.floor(recElapsedMs.value / 1000);
    const m = String(Math.floor(total / 60)).padStart(2, '0');
    const s = String(total % 60).padStart(2, '0');
    return `${m}:${s}`;
});

function _insertTranscript(text) {
    if (!text) return;
    if (sttMode.value === 'full') {
        messageText.value = text.trim();
    } else {
        const sep = messageText.value && !/\s$/.test(messageText.value) ? ' ' : '';
        messageText.value = (messageText.value || '') + sep + text.trim();
    }
    nextTick(adjustTextareaHeight);
}

async function _finishAndTranscribe() {
    const blob = await voiceInput.stop();
    if (!blob) return;
    voiceInput.isTranscribing.value = true;
    try {
        const text = await discussionsStore.transcribeAudio(blob);
        if (!text) return;
        _insertTranscript(text);
        // Voice input is a "speak to send" flow: send the transcribed prompt
        // immediately once it has landed in the composer (unless the model is
        // already generating, in which case the text stays drafted for later).
        if (!generationInProgress.value) {
            await handleSendMessage();
        }
    } finally {
        voiceInput.isTranscribing.value = false;
    }
}

// Silence auto-stop: the composable calls this once sustained silence is met.
voiceInput.setAutoStopHandler(() => { _finishAndTranscribe(); });

async function toggleRecording() {
    if (voiceInput.isRecording.value) {
        await _finishAndTranscribe();
        return;
    }
    try {
        await voiceInput.start({
            silenceMs: sttAutoStop.value ? sttSilenceMs : 0,
            minMs: 1000,
        });
    } catch (err) {
        uiStore.addNotification(err?.message || 'Microphone access denied.', 'error');
    }
}

function cancelRecording() {
    voiceInput.cancel();
}

async function handleSendMessage() {
    if (generationInProgress.value) return;
    const text = messageText.value.trim();
    if (!text && attachedFiles.value.length === 0 && stagedImages.value.length === 0) return;

    if (detectedPlaceholders.value.length > 0) {
        openFillPlaceholders(true);
        return;
    }

    // Reset height after sending
    if (textareaRef.value) textareaRef.value.style.height = '42px';
    const imagesToUpload = stagedImages.value.map(item => item.file);
    const localPreviews = stagedImages.value.map(item => item.previewUrl);
    messageText.value = '';
    inputTokenCount.value = 0;
    stagedImages.value = []; 
    try { 
        await discussionsStore.sendMessage({ 
            prompt: text, 
            image_server_paths: [], 
            localImageUrls: localPreviews, 
            image_files: imagesToUpload, 
            webSearchEnabled: isWebSearchActive.value,
            temperature: isCustomTemp.value ? Number(customTemp.value) : null,
            max_nb_rounds: isCustomRounds.value ? parseInt(customRounds.value, 10) : null,
            reasoning_effort: isReasoningEffortActive.value ? (reasoningEffort.value || 'low') : 'none',
            thinking: isReasoningEffortActive.value ? 'true' : 'false',
            selected_tools: [...selectedMcps.value], // Inject active MCP server names into generation payload
            rag_sources: [...ragStoreSelection.value] // Inject RAG selections to protect UI state
        }); 
    } catch(err) { 
        console.error("SendMessage failed:", err); 
        uiStore.addNotification('Failed to send message.', 'error'); 
        messageText.value = text; 
        imagesToUpload.forEach((file, i) => { stagedImages.value.push({ file, previewUrl: localPreviews[i] }); }); 
    }
}

function handleKeyDown(event) { 
    if (event.key === 'Enter') {
        if (!event.shiftKey) {
            // Regular Enter = Validate/Send
            event.preventDefault();
            handleSendMessage();
        }
        // Shift+Enter falls through to native behavior (New Line)
    }
}

const adjustTextareaHeight = () => {
    const el = textareaRef.value;
    if (el) {
        // Reset height to calculate true scrollHeight
        el.style.height = 'auto';

        // Cap growth at a reasonable height (e.g., 300px)
        const newHeight = Math.min(el.scrollHeight, 300);
        el.style.height = newHeight + 'px';
    }
};
async function fetchInputTokenCount(text) { if (!text.trim()) { inputTokenCount.value = 0; return; } try { const response = await apiClient.post('/api/discussions/tokenize', { text }); inputTokenCount.value = response.data.tokens; } catch (error) {} }
function handleStopGeneration() { discussionsStore.stopGeneration(); }



watch(messageText, (newText) => { 
    clearTimeout(tokenizeInputDebounceTimer); 
    if (!newText.trim()) { 
        inputTokenCount.value = 0; 
    } else if (showContextBar.value) { 
        // Increased debounce from 500ms to 1200ms to reduce backend load while typing
        tokenizeInputDebounceTimer = setTimeout(() => fetchInputTokenCount(newText), 1200); 
    } 
});

onMounted(() => { 
    promptsStore.fetchPrompts(); 
    notesStore.fetchNotes();
    skillsStore.fetchSkills();
    dataStore.fetchMcps();
    if (dataStore.availableRagStores.length === 0) dataStore.fetchDataStores(); 
    on('files-dropped-in-chat', handleFilesInput); 
    on('files-pasted-in-chat', handleFilesInput); 
    document.addEventListener('mousedown', closeMenusIfOutside);
});
onUnmounted(() => { 
    off('files-dropped-in-chat', handleFilesInput); 
    off('files-pasted-in-chat', handleFilesInput); 
    stagedImages.value.forEach(img => URL.revokeObjectURL(img.previewUrl)); 
    releaseArtefactThumbnails();
    document.removeEventListener('mousedown', closeMenusIfOutside);
});
</script>

<template>
    <div class="shrink-0 themed-chat-input backdrop-blur border-t shadow-lg relative border-border-main" style="background-color: var(--bg-app); color: var(--text-main);">

        <!-- Vision Warning -->
        <div v-if="!currentModelVisionSupport && stagedImages.length > 0" class="px-4 py-1.5 bg-yellow-50 dark:bg-yellow-900/20 border-b border-yellow-200 dark:border-yellow-800 text-[10px] text-yellow-700 dark:text-yellow-300 flex items-center gap-2">
            <!-- Vision warning intentionally uses hardcoded yellow for universal attention -->
            <IconInfo class="w-3.5 h-3.5 shrink-0" />
            <p>Model lacks vision support. Your uploaded images will be ignored.</p>
        </div>

        <!-- Context Bar / Feature Badges Row -->
        <!-- Fixed: Removed overflow-x-auto to prevent clipping the tooltip, added relative z-40 -->
        <div v-if="showHeaderRow" class="px-3 py-1 themed-panel border-b relative z-40">
             <div class="max-w-4xl mx-auto flex items-center gap-3">
                <template v-if="showContextBar">
                    <div @click="uiStore.openModal('contextViewer')" 
                         class="grow flex items-center gap-3 cursor-pointer group/context select-none active:scale-[0.99] transition-transform relative">
                        
                        <!-- ── [NEW] Rich Tooltip Overlay ── -->
                        <!-- Fixed: Increased z-index to 50 and ensured background is solid enough to read -->
                        <div class="absolute bottom-full left-0 mb-4 w-80 opacity-0 translate-y-2 pointer-events-none group-hover/context:opacity-100 group-hover/context:translate-y-0 group-hover/context:pointer-events-auto transition-all duration-300 z-50">
                            <div class="themed-panel rounded-2xl shadow-[0_20px_50px_rgba(0,0,0,0.3)] overflow-hidden p-4 space-y-3">
                                <div class="flex justify-between items-center border-b border-b-border-muted pb-2 mb-2">
                                    <span class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">Context Usage</span>
                                    <span class="text-xs font-mono font-bold" :class="totalPercentage >= 90 ? 'text-red-500' : (totalPercentage >= 75 ? 'text-amber-500' : 'text-blue-500')">{{ Math.round(totalPercentage) }}%</span>
                                </div>
                                <div class="space-y-2.5">
                                    <div v-for="part in contextParts" :key="part.label" class="flex items-center justify-between group/item">
                                        <div class="flex items-center gap-2">
                                            <div class="w-2.5 h-2.5 rounded-full shadow-sm" :class="part.colorClass"></div>
                                            <span class="text-[11px] font-bold" style="color: var(--brand-text-main);">{{ part.label }}</span>
                                        </div>
                                        <div class="flex items-center gap-2">
                                            <span class="text-[10px] font-mono" style="color: var(--brand-text-dim);">{{ part.value.toLocaleString() }}</span>
                                            <span class="text-[9px] w-8 text-right" style="color: var(--brand-text-dim);">{{ Number(getPercentage(part.value)).toFixed(1) }}%</span>
                                        </div>
                                    </div>
                                </div>
                                <div class="pt-2 border-t flex justify-between items-center text-[9px] font-black uppercase tracking-tighter"
                                     style="color: var(--brand-text-dim); border-color: var(--brand-border-muted);">
                                    <span>Total Used</span>
                                    <span class="font-mono" style="color: var(--brand-text-main);">{{ totalCurrentTokens.toLocaleString() }} / {{ maxTokens.toLocaleString() }}</span>
                                </div>
                            </div>
                            <!-- Tooltip Arrow -->
                            <div class="absolute left-6 top-full -mt-1 w-3 h-3 themed-panel transform rotate-45" style="border-right: 1px solid var(--border-main); border-bottom: 1px solid var(--border-main);"></div>
                        </div>

                        <div class="flex items-center gap-1 shrink-0 group-hover/context:text-blue-500 transition-colors" style="color: var(--brand-text-dim);">
                            <IconToken class="w-3.5 h-3.5" />
                            <span class="text-[10px] font-black uppercase tracking-tight hidden sm:inline">Context</span>
                        </div>

                        <!-- Progress Bar with improved contrast and segment dividers -->
                        <div :class="['grow h-2.5 rounded-full overflow-hidden flex border transition-all shadow-inner relative w-full', totalPercentage >= 100 ? 'bg-red-600/20 group-hover/context:ring-red-500/50 border-red-500' : 'bg-gray-200 dark:bg-gray-800 group-hover/context:ring-blue-400/50', progressBorderColorClass]">
                           <div v-for="part in contextParts" :key="part.label" 
                                :class="[part.colorClass, 'h-full transition-all duration-300 border-r border-black/10 last:border-0 shrink-0']" 
                                :style="{ width: `${Math.max(part.value > 0 ? 2 : 0, Math.min(100, getPercentage(part.value)))}%` }" 
                           ></div>
                        </div>

                        <div class="font-mono text-[10px] whitespace-nowrap shrink-0 group-hover/context:text-blue-600 dark:group-hover/context:text-blue-400 transition-colors" style="color: var(--brand-text-dim);">
                            <span class="font-bold">{{ totalCurrentTokens }}</span><span class="opacity-30 mx-1">/</span><span>{{ maxTokens }}</span>
                        </div>
                    </div>
                </template>
                <div v-else class="grow"></div> 

                <div class="h-3 w-px bg-bg-hover mx-1 shrink-0"></div>

                <!-- ── [AMUSING] AI VIBE & RPG LOADOUT COCKPIT TRIGGER ── -->
                <button 
                    @click="isLoadoutModalOpen = true"
                    class="flex items-center gap-2 px-2.5 py-1 rounded-xl bg-purple-50 hover:bg-purple-100 dark:bg-purple-950/40 dark:hover:bg-purple-900/50 border border-purple-200 dark:border-purple-800 text-purple-700 dark:text-purple-300 text-[10px] font-black uppercase tracking-wider shadow-2xs hover:scale-105 transition-all cursor-pointer select-none shrink-0"
                    title="Click for AI Vibe Check & Character Loadout"
                >
                    <span class="text-xs">{{ aiVibeEmoji }}</span>
                    <span class="truncate max-w-[120px] sm:max-w-[170px]">{{ aiCharacterClass }}</span>
                    <span class="px-1 py-0.2 rounded bg-purple-200/80 dark:bg-purple-800 text-[9px] font-mono">{{ activeBuffsCount }} buffs</span>
                </button>
            </div>
        </div>

        <div class="p-3 sm:p-4 max-w-4xl mx-auto space-y-3">
            <!-- Placeholder Detection Pill -->
            <div v-if="detectedPlaceholders.length > 0" class="flex items-center justify-between px-3.5 py-2 bg-amber-50/95 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800/70 rounded-xl text-xs text-amber-900 dark:text-amber-200 shadow-xs animate-in fade-in slide-in-from-bottom-1">
                <div class="flex items-center gap-2 min-w-0">
                    <IconSparkles class="w-4 h-4 text-amber-500 shrink-0 animate-pulse" />
                    <span class="font-bold truncate">
                        {{ detectedPlaceholders.length }} placeholder{{ detectedPlaceholders.length > 1 ? 's' : '' }} detected:
                        <span class="font-mono text-[11px] opacity-80">
                            {{ detectedPlaceholders.map(p => p.name).join(', ') }}
                        </span>
                    </span>
                </div>
                <button 
                    @click="openFillPlaceholders(false)" 
                    type="button" 
                    class="px-2.5 py-1 bg-amber-500 hover:bg-amber-600 text-white font-bold text-[10px] uppercase tracking-wider rounded-lg shadow-sm transition-all active:scale-95 shrink-0 ml-2 cursor-pointer flex items-center gap-1"
                >
                    <span>Fill Values</span>
                    <IconChevronRight class="w-3 h-3" />
                </button>
            </div>

            <!-- SPECIAL SELECTION ZONE -->
            <div v-if="stagedImages.length > 0 || attachedFiles.length > 0 || attachedSkills.length > 0 || loadedContextItems.length > 0 || activeRagStoresInfo.length > 0" class="flex flex-wrap gap-2 max-h-40 overflow-y-auto custom-scrollbar p-3 mb-2 themed-zone rounded-xl border-2 border-dashed transition-all">

                <!-- Active RAG Database Indicators (Drop Target) -->
                <div v-for="ragStore in activeRagStoresInfo" :key="`rag-chip-${ragStore.id}`"
                     @dragover.prevent
                     @dragenter="handleDragEnterRagChip(ragStore.id)"
                     @dragleave="handleDragLeaveRagChip(ragStore.id)"
                     @drop="handleDropOnRagChip($event, ragStore.id, ragStore.name)"
                     @click="router.push({ path: '/datastores', query: { storeId: ragStore.id } })"
                     class="flex items-center gap-2 px-3 py-1.5 rounded-full text-[11px] font-bold border-2 border-green-500/80 bg-green-50 text-green-800 dark:bg-green-950/40 dark:border-green-800 dark:text-green-300 shadow-sm hover:shadow-md hover:border-green-600 hover:scale-[1.02] cursor-pointer transition-all group/rag"
                     :class="{
                        'ring-4 ring-green-400 scale-105 bg-green-100 dark:bg-green-900/80 border-green-600 animate-pulse': hoveredRagStoreId === ragStore.id
                     }"
                     :title="`Drop artefact here to vectorize into '${ragStore.name}', or click to inspect in Data Studio`">
                    <IconDatabase class="w-4 h-4 text-green-600 dark:text-green-400 shrink-0 group-hover/rag:scale-110 transition-transform" />
                    <span class="truncate max-w-[180px] underline-offset-2 group-hover/rag:underline">
                        {{ ragStore.name }}
                    </span>
                    <span class="text-[9px] font-mono opacity-60 uppercase">({{ ragStore.mode }})</span>
                    <button @click.stop="toggleRagStore(ragStore.id)" class="cursor-pointer text-green-600 hover:text-red-500 dark:text-green-400 dark:hover:text-red-400 transition-colors ml-1 p-0.5 rounded-full hover:bg-green-100 dark:hover:bg-green-900/60" title="Detach database from chat">
                        <IconXMark class="w-3.5 h-3.5" />
                    </button>
                </div>

                <div v-for="(img, index) in stagedImages" :key="`staged-img-${index}`" 
                     @click="openStagedImageViewer(index)"
                     class="relative w-16 h-16 group rounded-lg overflow-hidden border-2 transition-all shadow-sm cursor-pointer border-blue-500 hover:scale-105"
                     :class="{'grayscale opacity-60': !currentModelVisionSupport}">
                    <img :src="img.previewUrl" class="w-full h-full object-cover" />
                    <div class="absolute inset-0 bg-black/40 opacity-0 group-hover:opacity-100 transition-opacity flex flex-col items-center justify-center gap-1">
                        <button @click.stop="removeStagedImage(index)" class="text-white hover:text-red-400 p-0.5" title="Remove"><IconXMark class="w-5 h-5" /></button>
                    </div>
                </div>

                <!-- Unified Artefact Chips (Grouped by Title with Version Selector, Draggable to RAG) -->
                <div v-for="group in groupedAttachedFiles" :key="group.title"
                     draggable="true"
                     @dragstart="$event.dataTransfer.setData('text/lollms-artefact-title', group.title)"
                     class="artefact-chip flex items-center gap-2 px-3 py-1.5 rounded-full text-[11px] font-bold border-2 transition-all duration-200 shadow-sm group/file cursor-grab active:cursor-grabbing hover:scale-[1.02]"
                     :class="visibilityMeta(group.visibility).activeClass"
                     :title="`${visibilityMeta(group.visibility).hint} Drag to a green RAG database chip to vectorize, or click the title to open the workspace.`">
                    
                    <!-- Thumbnail for image artefacts, generic icon otherwise -->
                    <img v-if="isGroupImage(group) && artefactThumbnails[getThumbnailCacheKey(group)]"
                         :src="artefactThumbnails[getThumbnailCacheKey(group)]"
                         :alt="group.title"
                         class="w-5 h-5 rounded object-cover shrink-0 border border-border-muted" />
                    <span v-else-if="isGroupImage(group)"
                          class="text-[8px] font-black uppercase tracking-widest text-gray-400 select-none shrink-0">
                        {{ getExtLabel(group.title) }}
                    </span>
                    <component v-else-if="getFileTypeIcon(group.title)" :is="getFileTypeIcon(group.title)"
                               class="w-4 h-4 shrink-0" :class="getFileTypeIconColor(group.title)" />
                    <IconPencil v-else-if="group.artefact_type === 'note'" class="w-4 h-4 text-amber-600" />
                    <IconSparkles v-else-if="group.artefact_type === 'skill'" class="w-4 h-4 text-emerald-600" />
                    <IconFileText v-else class="w-4 h-4 text-blue-600" />

                    <!-- Title -->
                    <span @click.stop="viewAttachedFile(group.latest)" class="truncate max-w-[150px] cursor-pointer hover:underline decoration-2" :title="`Open Workspace: ${group.title}`">
                        {{ group.title }}
                    </span>

                    <!-- Version Selector (if multiple versions): themed popover, pins the pick -->
                    <ArtefactChipMenu
                        v-if="group.versions.length > 1"
                        :items="versionMenuItems(group)"
                        :model-value="group.selectedVersion"
                        :title="group.selectedVersion === group.latest.version ? 'Latest version (active)' : `Viewing v${group.selectedVersion} (latest is v${group.latest.version})`"
                        aria-label="Artefact version"
                        @select="onVersionSelect(group.title, $event)"
                    >
                        <span class="text-[9px] font-mono font-bold opacity-80">v{{ group.selectedVersion }}</span>
                        <span v-if="group.selectedVersion !== group.latest.version" class="ml-1 px-1 rounded text-[8px] font-black uppercase tracking-wider bg-amber-200 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200" title="You are viewing an older version; the latest is available">pinned</span>
                    </ArtefactChipMenu>
                    <span v-else class="text-[9px] font-mono opacity-60">v{{ group.latest.version }}</span>

                    <div class="h-3 w-px bg-gray-300 dark:bg-gray-600 mx-1"></div>

                    <!-- Execute Button (Visual Cue in attached chips list) -->
                    <button v-if="isGroupExecutable(group)" @click.stop="handleExecuteGroup(group)" class="cursor-pointer hover:scale-110 transition-transform text-blue-500 hover:text-green-500 mr-1" :title="getGroupExecuteTitle(group)">
                        <IconPlayCircle class="w-4 h-4" />
                    </button>

                    <!-- Visibility selector: FULL / METADATA / TREE_UNLOCKABLE / LOCKED / HIDDEN -->
                    <ArtefactChipMenu
                        v-if="!isSavedLibraryItem"
                        :items="ARTEFACT_VISIBILITY_LEVELS"
                        :model-value="group.visibility"
                        :title="visibilityMeta(group.visibility).hint"
                        aria-label="Artefact context visibility"
                        @select="setArtefactVisibility(group, $event)"
                    >
                        <component :is="visibilityMeta(group.visibility).icon" class="w-3.5 h-3.5 shrink-0 opacity-80" />
                        <span class="text-[9px] font-bold">{{ visibilityMeta(group.visibility).label }}</span>
                    </ArtefactChipMenu>

                    <!-- Remove Button -->
                    <button @click.stop="removeArtefact(group.latest)" class="cursor-pointer text-gray-400 hover:text-red-500 transition-colors ml-1" title="Permanently delete">
                        <IconXMark class="w-3.5 h-3.5" />
                    </button>
                </div>

                <!-- Fork / New Chat with Attached Artefacts Action Button -->
                <button 
                    v-if="groupedAttachedFiles.length > 0 && !isSavedLibraryItem"
                    @click.stop="handleCreateDiscussionWithAttachedArtefacts"
                    class="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-bold border-2 border-purple-400 dark:border-purple-800/80 bg-purple-50 text-purple-800 dark:bg-purple-950/40 dark:text-purple-300 shadow-xs hover:shadow-md hover:scale-105 transition-all cursor-pointer group/fork"
                    title="Start a fresh conversation pre-loaded with all these active documents"
                >
                    <IconGitBranch class="w-3.5 h-3.5 text-purple-600 dark:text-purple-400 group-hover/fork:rotate-45 transition-transform" />
                    <span>New Chat with {{ groupedAttachedFiles.length }} File{{ groupedAttachedFiles.length > 1 ? 's' : '' }}</span>
                </button>

                <!-- Attached Skills (Staged) -->
                <div v-for="skill in attachedSkills" :key="skill.id" 
                     class="flex items-center gap-2 px-3 py-1.5 rounded-full text-xs border border-teal-200 bg-teal-50 text-teal-700 dark:bg-teal-900/30 dark:border-teal-800 dark:text-teal-300 transition-all duration-200 shadow-sm">
                    <button @click="viewAttachedSkill(skill)" class="flex items-center gap-2 hover:opacity-80">
                        <IconSparkles class="w-3.5 h-3.5" />
                        <span class="truncate max-w-[150px] font-bold">{{ skill.name }}</span>
                    </button>
                    <button @click="discussionsStore.detachSkill(skill.id)" class="text-teal-400 hover:text-red-500 transition-colors ml-1" title="Remove Skill"><IconXMark class="w-3.5 h-3.5" /></button>
                </div>

            </div>

            <!-- Active Generation / Background Task Status Pill -->
            <div v-if="generationInProgress || currentActiveTask || isUploading" 
                 class="flex items-center justify-between px-3.5 py-1.5 bg-blue-50/80 dark:bg-blue-950/40 border border-blue-200/80 dark:border-blue-800/60 rounded-xl text-xs text-blue-800 dark:text-blue-300 shadow-xs animate-in fade-in slide-in-from-bottom-1">
                <div class="flex items-center gap-2.5 min-w-0">
                    <IconAnimateSpin class="w-4 h-4 animate-spin text-blue-600 dark:text-blue-400 shrink-0" />
                    <span v-if="isUploading" class="truncate font-semibold">{{ uploadingMessage }}</span>
                    <span v-else-if="currentActiveTask" class="truncate font-semibold">{{ currentActiveTask.name }} ({{ currentActiveTask.progress }}%)...</span>
                    <span v-else class="truncate font-semibold">{{ generationState.details || 'AI is generating response...' }}</span>
                </div>
                <button v-if="generationInProgress" @click="handleStopGeneration" class="text-[10px] font-black uppercase tracking-wider text-red-500 hover:text-red-600 hover:underline shrink-0 ml-3 py-0.5 px-1.5 rounded bg-red-50 dark:bg-red-950/50 border border-red-200 dark:border-red-900">
                    Stop
                </button>
            </div>

            <!-- Input Controls -->
            <div class="flex items-end gap-2 p-2 rounded-2xl border focus-within:border-blue-500/50 focus-within:ring-4 focus-within:ring-blue-500/10 transition-all duration-200 shadow-sm relative themed-input-row">

                <div class="pb-1 pl-1 flex items-center gap-1.5 shrink-0">
                    <!-- ── REWORKED TABBED WORKSPACE & KNOWLEDGE HUB MENU ── -->
                    <div class="relative" ref="workspaceMenuRef">
                        <button 
                            type="button" 
                            @click="isWorkspaceMenuOpen = !isWorkspaceMenuOpen" 
                            class="btn-icon themed-btn-surface w-9 h-9 flex items-center justify-center rounded-xl transition-all shadow-sm border relative active:scale-95 cursor-pointer workspace-hub-trigger"
                            :class="{ 'workspace-hub-trigger-active': isWorkspaceMenuOpen }"
                            title="Workspace Hub & Knowledge Injection"
                        >
                            <IconPlus class="w-4 h-4" />
                            <span v-if="ragStoreSelection.length > 0 || selectedMcps.length > 0 || loadedContextItems.length > 0" class="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 bg-blue-500 rounded-full border-2" style="border-color: var(--bg-card);"></span>
                        </button>

                        <!-- Tabbed Popover Menu -->
                        <Transition
                            enter-active-class="transition ease-out duration-150"
                            enter-from-class="opacity-0 translate-y-2 scale-95"
                            enter-to-class="opacity-100 translate-y-0 scale-100"
                            leave-active-class="transition ease-in duration-100"
                            leave-from-class="opacity-100 translate-y-0 scale-100"
                            leave-to-class="opacity-0 translate-y-2 scale-95"
                        >
                            <div 
                                v-if="isWorkspaceMenuOpen" 
                                class="absolute bottom-full left-0 mb-3 w-88 sm:w-[420px] rounded-2xl shadow-2xl overflow-hidden z-50 flex flex-col min-h-[340px] max-h-[82vh] border"
                                style="background-color: var(--brand-bg-elevated); border-color: var(--brand-border-main);"
                            >
                                <!-- Tab Switcher Header -->
                                <div class="px-2 pt-2 pb-1 flex items-center gap-1 overflow-x-auto custom-scrollbar shrink-0 select-none border-b"
                                     style="background-color: var(--brand-bg-card); border-color: var(--brand-border-muted);">
                                    <button 
                                        type="button" 
                                        @click="openWorkspaceMenu('attach')"
                                        class="px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1 shrink-0 cursor-pointer"
                                        :class="activeWorkspaceTab === 'attach' ? 'themed-tab-active text-blue-600 shadow-xs' : 'themed-btn-surface'"
                                    >
                                        <span>📎 Ingest</span>
                                    </button>
                                    <button 
                                        type="button" 
                                        @click="openWorkspaceMenu('notes')"
                                        class="px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1 shrink-0 cursor-pointer"
                                        :class="activeWorkspaceTab === 'notes' ? 'themed-tab-active text-amber-600 shadow-xs' : 'themed-btn-surface'"
                                    >
                                        <span>📝 Notes</span>
                                        <span class="text-[9px] px-1 py-0.2 rounded-full bg-amber-100 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 font-mono">{{ notes.length }}</span>
                                    </button>
                                    <button 
                                        type="button" 
                                        @click="openWorkspaceMenu('skills')"
                                        class="px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1 shrink-0 cursor-pointer"
                                        :class="activeWorkspaceTab === 'skills' ? 'themed-tab-active text-teal-600 shadow-xs' : 'themed-btn-surface'"
                                    >
                                        <span>✨ Skills</span>
                                        <span class="text-[9px] px-1 py-0.2 rounded-full bg-teal-100 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 font-mono">{{ skills.length }}</span>
                                    </button>
                                    <button 
                                        type="button" 
                                        @click="openWorkspaceMenu('prompts')"
                                        class="px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1 shrink-0 cursor-pointer"
                                        :class="activeWorkspaceTab === 'prompts' ? 'themed-tab-active text-purple-600 shadow-xs' : 'themed-btn-surface'"
                                    >
                                        <span>🎟️ Prompts</span>
                                    </button>
                                    <button 
                                        type="button" 
                                        @click="openWorkspaceMenu('context')"
                                        class="px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1 shrink-0 cursor-pointer"
                                        :class="activeWorkspaceTab === 'context' ? 'themed-tab-active text-green-600 shadow-xs' : 'themed-btn-surface'"
                                    >
                                        <span>⚙️ Context</span>
                                    </button>
                                    <button 
                                        type="button" 
                                        @click="openWorkspaceMenu('mcps')"
                                        class="px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1 shrink-0 cursor-pointer"
                                        :class="activeWorkspaceTab === 'mcps' ? 'themed-tab-active text-purple-600 shadow-xs' : 'themed-btn-surface'"
                                    >
                                        <span class="text-base">🔌</span>
                                        <span>MCPs</span>
                                        <span class="text-[9px] px-1 py-0.2 rounded-full bg-purple-100 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 font-mono">{{ selectedMcps.length }}</span>
                                    </button>
                                    <button 
                                        type="button" 
                                        @click="openWorkspaceMenu('tools')"
                                        class="px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1 shrink-0 cursor-pointer"
                                        :class="activeWorkspaceTab === 'tools' ? 'themed-tab-active text-purple-600 shadow-xs' : 'themed-btn-surface'"
                                    >
                                        <IconMcp class="w-3.5 h-3.5" />
                                        <span>Tools</span>
                                        <span class="text-[9px] px-1 py-0.2 rounded-full bg-purple-100 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 font-mono">{{ mcpToolSelection.length }}</span>
                                    </button>
                                </div>

                                <!-- Tab 1: Attach & Ingest -->
                                <div v-if="activeWorkspaceTab === 'attach'" class="p-3 space-y-3 overflow-y-auto custom-scrollbar">
                                    <div class="text-[10px] font-black uppercase tracking-wider px-1" style="color: var(--text-dim);">Document & Media Ingestion</div>
                                    <div class="grid grid-cols-2 gap-2">
                                        <button @click="triggerFileUpload('as_is')" class="p-2.5 rounded-xl text-left transition-colors flex items-center gap-2.5 group cursor-pointer border workspace-hub-tile">
                                            <IconFolder class="w-4 h-4 text-emerald-500 shrink-0" />
                                            <div class="min-w-0"><p class="text-xs font-bold truncate" style="color: var(--brand-text-main);">Native File</p><p class="text-[9px]" style="color: var(--brand-text-dim);">Preserve as-is</p></div>
                                        </button>
                                        <button @click="triggerFileUpload('text_images')" class="p-2.5 rounded-xl text-left transition-colors flex items-center gap-2.5 group cursor-pointer border workspace-hub-tile">
                                            <IconFileText class="w-4 h-4 text-blue-500 shrink-0" />
                                            <div class="min-w-0"><p class="text-xs font-bold truncate" style="color: var(--brand-text-main);">Text + Pages</p><p class="text-[9px]" style="color: var(--brand-text-dim);">PDF / DOCX layout</p></div>
                                        </button>
                                        <button @click="triggerFileUpload('data')" class="p-2.5 rounded-xl text-left transition-colors flex items-center gap-2.5 group cursor-pointer border workspace-hub-tile">
                                            <IconDatabase class="w-4 h-4 text-green-500 shrink-0" />
                                            <div class="min-w-0"><p class="text-xs font-bold truncate" style="color: var(--brand-text-main);">Data Tables</p><p class="text-[9px]" style="color: var(--brand-text-dim);">CSV / DB tables</p></div>
                                        </button>
                                        <button @click="triggerImageUpload" class="p-2.5 rounded-xl text-left transition-colors flex items-center gap-2.5 group cursor-pointer border workspace-hub-tile">
                                            <IconPhoto class="w-4 h-4 text-purple-500 shrink-0" />
                                            <div class="min-w-0"><p class="text-xs font-bold truncate" style="color: var(--brand-text-main);">Images</p><p class="text-[9px]" style="color: var(--brand-text-dim);">Attach for vision</p></div>
                                        </button>
                                        <button @click="handleCreateManualArtefact" class="p-2.5 rounded-xl text-left transition-colors flex items-center gap-2.5 group cursor-pointer border workspace-hub-tile">
                                            <IconPencil class="w-4 h-4 text-orange-500 shrink-0" />
                                            <div class="min-w-0"><p class="text-xs font-bold truncate" style="color: var(--brand-text-main);">Create Blank</p><p class="text-[9px]" style="color: var(--brand-text-dim);">Write in workspace</p></div>
                                        </button>
                                        <button @click="handleImportFromInternet" class="p-2.5 rounded-xl text-left transition-colors flex items-center gap-2.5 group cursor-pointer border workspace-hub-tile">
                                            <IconWeb class="w-4 h-4 text-cyan-500 shrink-0" />
                                            <div class="min-w-0"><p class="text-xs font-bold truncate" style="color: var(--brand-text-main);">Import from Internet</p><p class="text-[9px]" style="color: var(--brand-text-dim);">Web, Wiki, Arxiv, YouTube, etc.</p></div>
                                        </button>
                                    </div>
                                </div>

                                <!-- Tab 2: Notes Hub -->
                                <div v-else-if="activeWorkspaceTab === 'notes'" class="p-3 space-y-3 flex flex-col grow min-h-0">
                                    <div class="flex items-center justify-between gap-2 shrink-0">
                                        <input 
                                            v-model="noteSearchTerm" 
                                            type="text" 
                                            placeholder="Filter notes..." 
                                            class="input-field !py-1 text-xs grow"
                                        />
                                        <router-link to="/notes-studio" @click="isWorkspaceMenuOpen = false" class="btn btn-secondary btn-xs shrink-0 flex items-center gap-1" title="Open Notes Studio">
                                            <IconPencil class="w-3 h-3" />
                                            <span>Studio</span>
                                        </router-link>
                                    </div>

                                    <div class="overflow-y-auto custom-scrollbar space-y-1 grow max-h-72">
                                        <div v-if="filteredNotes.length === 0" class="text-center py-8 text-xs italic" style="color: var(--text-dim);">
                                            {{ noteSearchTerm ? 'No matching notes found.' : 'No notes saved yet. Create your first note in Notes Studio!' }}
                                        </div>
                                        <div 
                                            v-for="note in filteredNotes" 
                                            :key="note.id"
                                            @click="handleToggleNoteInDiscussion(note)"
                                            class="p-2.5 rounded-xl border transition-all flex items-center justify-between gap-3 cursor-pointer group"
                                            :class="isNoteActiveInContext(note) ? 'bg-amber-50/80 dark:bg-amber-950/40 border-amber-300 dark:border-amber-800 shadow-xs' : 'workspace-hub-tile border'"
                                        >
                                            <div class="flex items-center gap-2.5 min-w-0">
                                                <div class="w-7 h-7 rounded-lg bg-amber-100 dark:bg-amber-900/40 text-amber-600 flex items-center justify-center shrink-0">
                                                    <IconPencil class="w-3.5 h-3.5" />
                                                </div>
                                                <div class="min-w-0">
                                                    <p class="text-xs font-bold truncate" style="color: var(--brand-text-main);">{{ note.title || 'Untitled Note' }}</p>
                                                    <p class="text-[9px] truncate" style="color: var(--brand-text-dim);">{{ (note.content || '').substring(0, 50) }}...</p>
                                                </div>
                                            </div>
                                            <div class="shrink-0 flex items-center gap-1">
                                                <span v-if="isNoteActiveInContext(note)" class="px-2 py-0.5 rounded-md text-[9px] font-black uppercase bg-amber-500 text-white shadow-2xs">Loaded</span>
                                                <span v-else class="px-2 py-0.5 rounded-md text-[9px] font-bold uppercase themed-btn-surface group-hover:text-amber-600">+ Add</span>
                                            </div>
                                        </div>
                                    </div>
                                </div>

                                <!-- Tab 3: Skills Hub -->
                                <div v-else-if="activeWorkspaceTab === 'skills'" class="p-3 space-y-3 flex flex-col grow min-h-0">
                                    <div class="flex items-center justify-between gap-2 shrink-0">
                                        <input 
                                            v-model="skillSearchTerm" 
                                            type="text" 
                                            placeholder="Filter skills..." 
                                            class="input-field !py-1 text-xs grow"
                                        />
                                        <router-link to="/skills-studio" @click="isWorkspaceMenuOpen = false" class="btn btn-secondary btn-xs shrink-0 flex items-center gap-1" title="Open Skills Studio">
                                            <IconSparkles class="w-3 h-3" />
                                            <span>Studio</span>
                                        </router-link>
                                    </div>

                                    <div class="overflow-y-auto custom-scrollbar space-y-1 grow max-h-72">
                                        <div v-if="filteredSkills.length === 0" class="text-center py-8 text-xs italic" style="color: var(--text-dim);">
                                            {{ skillSearchTerm ? 'No matching skills found.' : 'No skills in library. Create one in Skills Studio or install from Zoo!' }}
                                        </div>
                                        <div 
                                            v-for="skill in filteredSkills" 
                                            :key="skill.id"
                                            @click="handleToggleSkillInDiscussion(skill)"
                                            class="p-2.5 rounded-xl border transition-all flex items-center justify-between gap-3 cursor-pointer group"
                                            :class="isSkillActiveInContext(skill) ? 'bg-teal-50/80 dark:bg-teal-950/40 border-teal-300 dark:border-teal-800 shadow-xs' : 'workspace-hub-tile border'"
                                        >
                                            <div class="flex items-center gap-2.5 min-w-0">
                                                <div class="w-7 h-7 rounded-lg bg-teal-100 dark:bg-teal-900/40 text-teal-600 flex items-center justify-center shrink-0">
                                                    <IconSparkles class="w-3.5 h-3.5" />
                                                </div>
                                                <div class="min-w-0">
                                                    <div class="flex items-center gap-1.5">
                                                        <p class="text-xs font-bold truncate" style="color: var(--brand-text-main);">{{ skill.name }}</p>
                                                        <span class="px-1 py-0.2 rounded text-[8px] font-bold uppercase font-mono" :class="skill.is_system ? 'bg-indigo-100 text-indigo-700 dark:bg-indigo-900/40 dark:text-indigo-300' : 'bg-teal-100 text-teal-700 dark:bg-teal-900/40 dark:text-teal-300'">
                                                            {{ skill.is_system ? 'System' : 'Personal' }}
                                                        </span>
                                                    </div>
                                                    <p class="text-[9px] truncate" style="color: var(--text-dim);">{{ skill.description || skill.category || 'AI capability capsule' }}</p>
                                                </div>
                                            </div>
                                            <div class="shrink-0 flex items-center gap-1">
                                                <span v-if="isSkillActiveInContext(skill)" class="px-2 py-0.5 rounded-md text-[9px] font-black uppercase bg-teal-500 text-white shadow-2xs">Equipped</span>
                                                <span v-else class="px-2 py-0.5 rounded-md text-[9px] font-bold uppercase themed-btn-surface group-hover:text-teal-600">+ Equip</span>
                                            </div>
                                        </div>
                                    </div>
                                </div>

                                <!-- Tab 4: Prompts -->
                                <div v-else-if="activeWorkspaceTab === 'prompts'" class="p-3 space-y-3 overflow-y-auto custom-scrollbar max-h-72">
                                    <div class="text-[10px] font-black uppercase tracking-wider px-1" style="color: var(--text-dim);">Prompt Templates</div>
                                    <div class="space-y-1">
                                        <div v-for="p in lollmsPrompts" :key="p.id" @click="handlePromptSelection(p.content); isWorkspaceMenuOpen = false;" class="p-2 rounded-xl hover:bg-purple-50 dark:hover:bg-purple-950/30 cursor-pointer border border-transparent hover:border-purple-200 text-xs">
                                            <p class="font-bold" style="color: var(--text-main);">{{ p.name }}</p>
                                            <p class="text-[9px] truncate" style="color: var(--text-dim);">{{ p.description }}</p>
                                        </div>
                                    </div>
                                </div>

                                <!-- Tab 5: Context & RAG -->
                                <div v-else-if="activeWorkspaceTab === 'context'" class="p-3 space-y-3 overflow-y-auto custom-scrollbar max-h-72">
                                    <div class="text-[10px] font-black uppercase tracking-wider px-1" style="color: var(--text-dim);">Active RAG Knowledge Stores</div>
                                    <div class="space-y-1">
                                        <button @click.stop="handleOpenCreateDatastoreModal" class="w-full text-left p-2 rounded-xl text-green-600 font-bold text-xs themed-panel-hover border border-dashed border-green-300 cursor-pointer">
                                            + Create New DataStore
                                        </button>
                                        <button v-for="store in availableRagStores" :key="store.id" @click.stop="toggleRagStore(store.id)" class="w-full text-left p-2 rounded-xl flex items-center justify-between text-xs border cursor-pointer" :class="ragStoreSelection.includes(store.id) ? 'bg-green-50 dark:bg-green-950/30 border-green-300 font-bold text-green-700' : 'border-border-muted themed-panel-hover'">
                                            <span class="truncate pr-2">{{ store.name }}</span>
                                            <IconCheckCircle v-if="ragStoreSelection.includes(store.id)" class="w-4 h-4 text-green-500 shrink-0" />
                                        </button>
                                    </div>
                                </div>

                                <!-- Tab MCP: MCP Servers -->
                                <div v-else-if="activeWorkspaceTab === 'mcps'" class="p-3 space-y-3 flex flex-col grow min-h-0">
                                    <div class="flex items-center justify-between gap-2 shrink-0">
                                        <input 
                                            v-model="mcpSearchTerm" 
                                            type="text" 
                                            placeholder="Filter MCPs..." 
                                            class="input-field !py-1 text-xs grow"
                                        />
                                        <router-link to="/settings?section=mcps" @click="isWorkspaceMenuOpen = false" class="btn btn-secondary btn-xs shrink-0 flex items-center gap-1" title="Manage MCPs in Settings">
                                            <IconCog class="w-3 h-3" />
                                            <span>Settings</span>
                                        </router-link>
                                    </div>

                                    <div class="overflow-y-auto custom-scrollbar space-y-3 grow max-h-72">
                                        <div v-if="allAvailableMcps.length === 0" class="text-center py-8 px-4 rounded-xl border border-dashed border-border-muted space-y-2">
                                            <IconMcp class="w-8 h-8 mx-auto text-purple-400 opacity-60" />
                                            <p class="text-xs font-bold" style="color: var(--text-main);">No MCP Servers Available</p>
                                            <p class="text-[10px]" style="color: var(--text-dim);">Register personal MCPs or enable system MCPs in Settings > MCPs.</p>
                                            <router-link to="/settings?section=mcps" @click="isWorkspaceMenuOpen = false" class="btn btn-primary btn-xs inline-flex items-center gap-1 mt-1">
                                                <span>Open MCP Settings</span>
                                            </router-link>
                                        </div>

                                        <!-- Personal MCPs -->
                                        <div v-if="filteredPersonalMcps.length > 0" class="space-y-1">
                                            <div class="text-[10px] font-black uppercase tracking-wider px-1 text-purple-600 dark:text-purple-400 flex items-center justify-between">
                                                <span>My Personal MCPs</span>
                                                <span class="text-[9px] font-mono opacity-60">{{ filteredPersonalMcps.length }}</span>
                                            </div>
                                            <div 
                                                v-for="mcp in filteredPersonalMcps" 
                                                :key="mcp.id" 
                                                @click="toggleMcpSelection(mcp.name)"
                                                class="w-full text-left p-2.5 rounded-xl flex items-center justify-between text-xs border cursor-pointer transition-all group"
                                                :class="isMcpSelected(mcp) ? 'bg-purple-50 dark:bg-purple-950/30 border-purple-400 dark:border-purple-600 shadow-xs' : 'border-border-muted themed-panel-hover'"
                                            >
                                                <div class="flex items-center gap-2.5 min-w-0">
                                                    <img 
                                                        v-if="mcp.icon && (mcp.icon.startsWith('data:') || mcp.icon.startsWith('http') || mcp.icon.startsWith('/'))" 
                                                        :src="mcp.icon" 
                                                        class="w-6 h-6 rounded-md object-contain shrink-0 bg-white/20 p-0.5 border border-border-muted" 
                                                    />
                                                    <span v-else-if="mcp.icon && mcp.icon.length <= 4" class="text-base shrink-0">{{ mcp.icon }}</span>
                                                    <div v-else class="w-6 h-6 rounded-md flex items-center justify-center bg-purple-100 dark:bg-purple-950/50 text-purple-600 dark:text-purple-400 shrink-0">
                                                        <IconMcp class="w-3.5 h-3.5" />
                                                    </div>

                                                    <div class="min-w-0">
                                                        <div class="flex items-center gap-1.5">
                                                            <span class="truncate font-bold text-gray-900 dark:text-gray-100">{{ mcp.name }}</span>
                                                            <span class="w-1.5 h-1.5 rounded-full shrink-0" :class="mcp.active ? 'bg-emerald-500 shadow-xs' : 'bg-gray-400'" :title="mcp.active ? 'Active' : 'Inactive'"></span>
                                                        </div>
                                                        <p class="text-[10px] truncate text-gray-500 dark:text-gray-400">{{ mcp.description || mcp.url }}</p>
                                                    </div>
                                                </div>
                                                <div class="flex items-center gap-1.5 shrink-0 ml-2">
                                                    <span class="px-1.5 py-0.5 rounded text-[8px] font-bold bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300">Personal</span>
                                                    <IconCheckCircle v-if="isMcpSelected(mcp)" class="w-4 h-4 text-purple-600 dark:text-purple-400 shrink-0" />
                                                    <IconCircle v-else class="w-4 h-4 opacity-30 shrink-0" />
                                                </div>
                                            </div>
                                        </div>

                                        <!-- System MCPs -->
                                        <div v-if="filteredSystemMcps.length > 0" class="space-y-1">
                                            <div class="text-[10px] font-black uppercase tracking-wider px-1 text-purple-600 dark:text-purple-400 flex items-center justify-between">
                                                <span>Available System MCPs</span>
                                                <span class="text-[9px] font-mono opacity-60">{{ filteredSystemMcps.length }}</span>
                                            </div>
                                            <div 
                                                v-for="mcp in filteredSystemMcps" 
                                                :key="mcp.id" 
                                                @click="toggleMcpSelection(mcp.name)"
                                                class="w-full text-left p-2.5 rounded-xl flex items-center justify-between text-xs border cursor-pointer transition-all group"
                                                :class="isMcpSelected(mcp) ? 'bg-purple-50 dark:bg-purple-950/30 border-purple-400 dark:border-purple-600 shadow-xs' : 'border-border-muted themed-panel-hover'"
                                            >
                                                <div class="flex items-center gap-2.5 min-w-0">
                                                    <img 
                                                        v-if="mcp.icon && (mcp.icon.startsWith('data:') || mcp.icon.startsWith('http') || mcp.icon.startsWith('/'))" 
                                                        :src="mcp.icon" 
                                                        class="w-6 h-6 rounded-md object-contain shrink-0 bg-white/20 p-0.5 border border-border-muted" 
                                                    />
                                                    <span v-else-if="mcp.icon && mcp.icon.length <= 4" class="text-base shrink-0">{{ mcp.icon }}</span>
                                                    <div v-else class="w-6 h-6 rounded-md flex items-center justify-center bg-purple-100 dark:bg-purple-950/50 text-purple-600 dark:text-purple-400 shrink-0">
                                                        <IconMcp class="w-3.5 h-3.5" />
                                                    </div>

                                                    <div class="min-w-0">
                                                        <div class="flex items-center gap-1.5">
                                                            <span class="truncate font-bold text-gray-900 dark:text-gray-100">{{ mcp.name }}</span>
                                                            <span class="w-1.5 h-1.5 rounded-full shrink-0" :class="mcp.active ? 'bg-emerald-500 shadow-xs' : 'bg-gray-400'" :title="mcp.active ? 'Active' : 'Inactive'"></span>
                                                        </div>
                                                        <p class="text-[10px] truncate text-gray-500 dark:text-gray-400">{{ mcp.description || mcp.url }}</p>
                                                    </div>
                                                </div>
                                                <div class="flex items-center gap-1.5 shrink-0 ml-2">
                                                    <span class="px-1.5 py-0.5 rounded text-[8px] font-bold bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300">System</span>
                                                    <IconCheckCircle v-if="isMcpSelected(mcp)" class="w-4 h-4 text-purple-600 dark:text-purple-400 shrink-0" />
                                                    <IconCircle v-else class="w-4 h-4 opacity-30 shrink-0" />
                                                </div>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </Transition>
                    </div>

                    <!-- Generation Controls (Temperature, Rounds, Reasoning Effort) Popover -->
                    <div class="relative" ref="tuningMenuRef">
                        <button 
                            type="button" 
                            @click="isTuningOpen = !isTuningOpen"
                            class="btn-icon w-9 h-9 flex items-center justify-center rounded-xl transition-all shadow-sm border relative active:scale-95 cursor-pointer tuning-trigger-btn"
                            :class="{ 'tuning-trigger-btn-active': isTuningActive }"
                            title="Generation Parameters (Temperature, Rounds, Reasoning Effort)"
                        >
                            <IconAdjustmentsHorizontal class="w-4 h-4" />
                            <span v-if="isTuningActive" class="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 bg-purple-500 rounded-full border-2 animate-pulse" style="border-color: var(--bg-card);"></span>
                        </button>

                        <!-- Floating Tuning Popover Panel -->
                        <Transition
                            enter-active-class="transition ease-out duration-150"
                            enter-from-class="opacity-0 translate-y-2 scale-95"
                            enter-to-class="opacity-100 translate-y-0 scale-100"
                            leave-active-class="transition ease-in duration-100"
                            leave-from-class="opacity-100 translate-y-0 scale-100"
                            leave-to-class="opacity-0 translate-y-2 scale-95"
                        >
                            <div 
                                v-if="isTuningOpen"
                                class="absolute bottom-full left-0 mb-3 w-80 sm:w-88 rounded-2xl shadow-2xl p-4 space-y-4 z-50 border"
                                style="background-color: var(--brand-bg-elevated); border-color: var(--brand-border-main);"
                            >
                                <!-- Popover Header -->
                                <div class="flex items-center justify-between pb-2.5 border-b" style="border-color: var(--brand-border-muted);">
                                    <div class="flex items-center gap-2">
                                        <IconAdjustmentsHorizontal class="w-4 h-4 text-purple-500" />
                                        <span class="text-xs font-black uppercase tracking-wider" style="color: var(--brand-text-main);">Generation Controls</span>
                                    </div>
                                    <button 
                                        type="button" 
                                        @click="resetTuningDefaults" 
                                        class="text-[10px] font-bold hover:text-red-500 hover:underline transition-colors cursor-pointer" style="color: var(--text-dim);"
                                        title="Reset parameters to model and server defaults"
                                    >
                                        Reset Defaults
                                    </button>
                                </div>

                                <!-- 1. Reasoning Effort (Thinking) -->
                                <div class="space-y-2">
                                    <div class="flex items-center justify-between">
                                        <div class="flex items-center gap-1.5">
                                            <IconThinking class="w-4 h-4 text-indigo-500" />
                                            <span class="text-xs font-bold">Reasoning Effort</span>
                                        </div>
                                        <button 
                                            type="button" 
                                            @click="isReasoningEffortActive = !isReasoningEffortActive" 
                                            :class="[isReasoningEffortActive ? 'bg-indigo-600' : 'bg-bg-hover', 'relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors duration-200']"
                                            :title="isReasoningEffortActive ? 'Deactivate thinking' : 'Activate thinking (defaults to low)'"
                                        >
                                            <span :class="[isReasoningEffortActive ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200']"></span>
                                        </button>
                                    </div>

                                    <!-- Effort Selector (Pills) -->
                                    <div v-if="isReasoningEffortActive" class="grid grid-cols-4 gap-1 p-1 themed-zone rounded-xl text-xs animate-in fade-in">
                                        <button 
                                            v-for="effort in ['low', 'medium', 'high', 'max']" 
                                            :key="effort"
                                            type="button"
                                            @click="setReasoningEffort(effort)"
                                            class="py-1 px-1.5 rounded-lg font-bold text-[10px] uppercase transition-all capitalize cursor-pointer text-center"
                                            :class="reasoningEffort === effort ? 'themed-tab-active text-indigo-600 dark:text-indigo-400 shadow-xs' : 'themed-btn-surface'"
                                        >
                                            {{ effort }}
                                        </button>
                                    </div>
                                    <p class="text-[10px]" style="color: var(--brand-text-dim);">
                                        {{ isReasoningEffortActive ? `Model will reason with ${reasoningEffort.toUpperCase()} effort.` : 'Thinking deactivated (model responds directly).' }}
                                    </p>
                                </div>

                                <!-- 2. Temperature -->
                                <div class="space-y-2 border-t border-t-border-muted pt-3">
                                    <div class="flex items-center justify-between">
                                        <div class="flex items-center gap-2">
                                            <span class="text-xs font-bold">Temperature</span>
                                            <span class="text-[10px] font-mono" style="color: var(--brand-text-dim);">
                                                {{ isCustomTemp ? customTemp.toFixed(2) : '(Default)' }}
                                            </span>
                                        </div>
                                        <button 
                                            type="button" 
                                            @click="isCustomTemp = !isCustomTemp" 
                                            :class="[isCustomTemp ? 'bg-purple-600' : 'bg-bg-hover', 'relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors duration-200']"
                                            :title="isCustomTemp ? 'Deactivate custom temperature (use model default)' : 'Activate custom temperature'"
                                        >
                                            <span :class="[isCustomTemp ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200']"></span>
                                        </button>
                                    </div>

                                    <div v-if="isCustomTemp" class="space-y-2 animate-in fade-in">
                                        <div class="flex items-center gap-3">
                                            <input 
                                                type="range" 
                                                v-model.number="customTemp" 
                                                min="0.0" 
                                                max="2.0" 
                                                step="0.05" 
                                                class="w-full h-1.5 rounded-lg appearance-none cursor-pointer accent-purple-600" style="background-color: var(--bg-hover);"
                                            />
                                            <input 
                                                type="number" 
                                                v-model.number="customTemp" 
                                                min="0.0" 
                                                max="2.0" 
                                                step="0.05" 
                                                class="input-field !py-0.5 !px-1.5 text-xs w-16 text-center font-mono font-bold"
                                            />
                                        </div>
                                        <div class="flex items-center justify-between text-[10px]" style="color: var(--text-dim);">
                                            <button type="button" @click="customTemp = 0.2" class="hover:text-purple-500 cursor-pointer">Precise (0.2)</button>
                                            <button type="button" @click="customTemp = 0.7" class="hover:text-purple-500 cursor-pointer">Balanced (0.7)</button>
                                            <button type="button" @click="customTemp = 1.2" class="hover:text-purple-500 cursor-pointer">Creative (1.2)</button>
                                        </div>
                                    </div>
                                    <p v-else class="text-[10px]" style="color: var(--brand-text-dim);">
                                        Deactivated. Model will use its native default temperature.
                                    </p>
                                </div>

                                <!-- 3. Number of Rounds -->
                                <div class="space-y-2 border-t border-t-border-muted pt-3">
                                    <div class="flex items-center justify-between">
                                        <div class="flex items-center gap-2">
                                            <IconClock class="w-4 h-4 text-blue-500" />
                                            <span class="text-xs font-bold">Max Reasoning Rounds</span>
                                            <span class="text-[10px] font-mono" style="color: var(--brand-text-dim);">
                                                {{ isCustomRounds ? customRounds : '(Default)' }}
                                            </span>
                                        </div>
                                        <button 
                                            type="button" 
                                            @click="isCustomRounds = !isCustomRounds" 
                                            :class="[isCustomRounds ? 'bg-blue-600' : 'bg-bg-hover', 'relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors duration-200']"
                                            :title="isCustomRounds ? 'Deactivate custom rounds limit (use discussion default)' : 'Activate custom rounds limit'"
                                        >
                                            <span :class="[isCustomRounds ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200']"></span>
                                        </button>
                                    </div>

                                    <div v-if="isCustomRounds" class="space-y-2 animate-in fade-in">
                                        <div class="flex items-center gap-3">
                                            <input 
                                                type="range" 
                                                v-model.number="customRounds" 
                                                min="1" 
                                                max="50" 
                                                step="1" 
                                                class="w-full h-1.5 rounded-lg appearance-none cursor-pointer accent-blue-600" style="background-color: var(--bg-hover);"
                                            />
                                            <input 
                                                type="number" 
                                                v-model.number="customRounds" 
                                                min="1" 
                                                max="50" 
                                                step="1" 
                                                class="input-field !py-0.5 !px-1.5 text-xs w-16 text-center font-mono font-bold"
                                            />
                                        </div>
                                        <div class="flex items-center justify-between text-[10px] text-gray-400">
                                            <button type="button" @click="customRounds = 5" class="hover:text-blue-500 cursor-pointer">Quick (5)</button>
                                            <button type="button" @click="customRounds = 10" class="hover:text-blue-500 cursor-pointer">Standard (10)</button>
                                            <button type="button" @click="customRounds = 20" class="hover:text-blue-500 cursor-pointer">Default (20)</button>
                                            <button type="button" @click="customRounds = 35" class="hover:text-blue-500 cursor-pointer">Deep (35)</button>
                                        </div>
                                    </div>
                                    <p v-else class="text-[10px]" style="color: var(--brand-text-dim);">
                                        Deactivated. Discussion default (20 rounds) will apply.
                                    </p>
                                </div>

                                <!-- 4. Capabilities (Misc Feature Hub) -->
                                <div class="space-y-2 pt-3 border-t" style="border-color: var(--brand-border-muted);">
                                    <button
                                        type="button"
                                        @click="isCapabilitiesOpen = !isCapabilitiesOpen"
                                        class="w-full flex items-center justify-between themed-panel-hover -mx-2 px-2 py-1.5 rounded-lg transition-colors cursor-pointer"
                                    >
                                        <div class="flex items-center gap-2">
                                            <IconSparkles class="w-4 h-4 text-purple-500" />
                                            <span class="text-xs font-bold">Capabilities</span>
                                            <span class="px-1.5 py-0.2 rounded-full text-[9px] font-mono font-bold"
                                                  :class="capabilityFlags.filter(isCapabilityOn).length > 0 ? 'bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300' : 'themed-btn-surface'">
                                                {{ capabilityFlags.filter(isCapabilityOn).length }}/{{ capabilityFlags.length }} on
                                            </span>
                                        </div>
                                        <IconChevronRight class="w-3.5 h-3.5 transition-transform duration-200" :class="{'rotate-90': isCapabilitiesOpen}" style="color: var(--brand-text-dim);" />
                                    </button>

                                    <Transition
                                        enter-active-class="transition ease-out duration-150"
                                        enter-from-class="opacity-0 -translate-y-1"
                                        enter-to-class="opacity-100 translate-y-0"
                                        leave-active-class="transition ease-in duration-100"
                                        leave-from-class="opacity-100 translate-y-0"
                                        leave-to-class="opacity-0 -translate-y-1"
                                    >
                                        <div v-if="isCapabilitiesOpen" class="space-y-3 max-h-[340px] overflow-y-auto custom-scrollbar -mx-1 px-1">
                                            <template v-for="grp in capabilityGroups" :key="grp.id">
                                                <div class="space-y-1.5">
                                                    <div class="text-[9px] font-black uppercase tracking-widest px-1 pt-1" style="color: var(--brand-text-dim);">{{ grp.label }}</div>
                                                    <div
                                                        v-for="cap in grp.items"
                                                        :key="cap.key"
                                                        class="flex items-center justify-between gap-2 p-2 rounded-xl border transition-colors group/cap capability-row"
                                                        :title="cap.description"
                                                    >
                                                        <div class="flex items-center gap-2 min-w-0">
                                                            <span class="text-sm shrink-0">{{ cap.emoji }}</span>
                                                            <span class="text-[11px] font-semibold truncate" style="color: var(--brand-text-main);">{{ cap.label }}</span>
                                                        </div>
                                                        <button
                                                            type="button"
                                                            @click="toggleCapability(cap)"
                                                            :disabled="isCapabilityLocked(cap)"
                                                            :class="[
                                                                isCapabilityOn(cap) ? 'bg-purple-600' : 'bg-bg-hover',
                                                                isCapabilityLocked(cap) ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer',
                                                                'relative inline-flex h-4.5 w-8 shrink-0 rounded-full transition-colors duration-200 h-[18px]'
                                                            ]"
                                                            :title="isCapabilityLocked(cap)
                                                                ? (authStore.isFieldForced(cap.key) ? `Managed by admin (pinned: ${authStore.fieldPolicy(cap.key)?.forced_value})` : 'Locked by admin')
                                                                : (isCapabilityOn(cap) ? `Disable ${cap.label}` : `Enable ${cap.label}`)"
                                                        >
                                                            <span :class="[isCapabilityOn(cap) ? 'translate-x-3.5' : 'translate-x-0', 'pointer-events-none inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow ring-0 transition duration-200 my-[1px]']"></span>
                                                        </button>
                                                        <IconLock v-if="isCapabilityLocked(cap)" class="w-3 h-3 shrink-0 text-amber-500" />
                                                    </div>
                                                </div>
                                            </template>

                                            <!-- Internet Search Capability Row -->
                                            <div
                                                class="flex items-center justify-between gap-2 p-2 rounded-xl border transition-colors capability-row-blue"
                                                :title="'Live web search via Google/DDG/Wiki. Configure API keys under Settings > User Context.'"
                                            >
                                                <div class="flex items-center gap-2 min-w-0">
                                                    <span class="text-sm shrink-0">🌐</span>
                                                    <span class="text-[11px] font-semibold truncate" style="color: var(--brand-text-main);">Internet Search</span>
                                                    <span class="text-[9px] font-mono uppercase px-1 py-0.2 rounded" style="background-color: var(--bg-hover); color: var(--text-dim);">{{ currentProviderName }}</span>
                                                </div>
                                                <button
                                                    type="button"
                                                    @click="toggleWebSearch()"
                                                    :class="[
                                                        isWebSearchActive ? 'bg-blue-600' : 'bg-bg-hover',
                                                        'relative inline-flex h-4.5 w-8 shrink-0 rounded-full transition-colors duration-200 h-[18px] cursor-pointer'
                                                    ]"
                                                    :title="isWebSearchActive ? 'Disable web search' : 'Enable web search'"
                                                >
                                                    <span :class="[isWebSearchActive ? 'translate-x-3.5' : 'translate-x-0', 'pointer-events-none inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow ring-0 transition duration-200 my-[1px]']"></span>
                                                </button>
                                            </div>

                                            <div class="pt-1 border-t border-t-border-muted mt-2">
                                                <button 
                                                    type="button" 
                                                    @click="navigateToContextSettings(); isTuningOpen = false;"
                                                    class="w-full text-center text-[10px] font-bold hover:text-purple-500 hover:underline transition-colors cursor-pointer py-1" style="color: var(--text-dim);"
                                                    title="Open full User Context settings for advanced configuration (API keys, Herd pools, providers, etc.)"
                                                >
                                                    ⚙️ Advanced configuration → User Context Settings
                                                </button>
                                            </div>
                                        </div>
                                    </Transition>
                                </div>
                            </div>
                        </Transition>
                    </div>
                </div>

                <!-- Live animated recording bar (waveform + timer + controls) -->
                <Transition name="rec-slide">
                    <div v-if="isRecording" class="rec-bar flex items-center gap-3 px-3 py-2 mx-1 my-1 rounded-2xl border border-red-300/70 dark:border-red-800/70 bg-gradient-to-r from-red-50 via-rose-50 to-red-50 dark:from-red-900/30 dark:via-rose-900/20 dark:to-red-900/30 shadow-sm relative overflow-hidden">
                        <!-- pulsing halo -->
                        <span class="rec-halo absolute -left-6 top-1/2 -translate-y-1/2 w-16 h-16 rounded-full bg-red-400/30 blur-2xl"></span>
                        <!-- live dot -->
                        <span class="rec-dot relative w-2.5 h-2.5 rounded-full bg-red-500 shrink-0">
                            <span class="absolute inset-0 rounded-full bg-red-400 animate-ping opacity-75"></span>
                        </span>
                        <!-- animated waveform bars driven by live level history -->
                        <div class="rec-wave flex items-end gap-[2px] h-7 shrink-0">
                            <span
                                v-for="(lvl, i) in recLevelHistory"
                                :key="i"
                                class="rec-wave-bar w-[3px] rounded-full bg-gradient-to-t from-red-500 to-rose-400 dark:from-red-400 dark:to-rose-300 transition-all duration-75"
                                :style="{ height: Math.max(3, Math.round(lvl * 26)) + 'px' }"
                            ></span>
                        </div>
                        <!-- elapsed timer -->
                        <span class="rec-timer font-mono text-xs font-bold text-red-600 dark:text-red-300 tabular-nums shrink-0">
                            {{ isTranscribing ? 'Transcribing…' : recordingTimeLabel }}
                        </span>
                        <div class="grow"></div>
                        <!-- mode + auto-stop toggles -->
                        <div class="flex items-center gap-1.5 shrink-0">
                            <button
                                type="button"
                                @click="sttMode = sttMode === 'edit' ? 'full' : 'edit'"
                                class="text-[10px] font-bold uppercase tracking-wide px-2 py-1 rounded-full border transition-colors"
                                :class="sttMode === 'full'
                                    ? 'bg-indigo-600 text-white border-indigo-600'
                                    : 'bg-white/70 dark:bg-gray-800/70 text-indigo-600 dark:text-indigo-300 border-indigo-200 dark:border-indigo-700'"
                                :title="sttMode === 'full' ? 'Full prompt mode: transcript replaces the text' : 'Edit mode: transcript is appended to the text'"
                            >
                                {{ sttMode === 'full' ? 'Full' : 'Edit' }}
                            </button>
                            <button
                                type="button"
                                @click="sttAutoStop = !sttAutoStop"
                                class="text-[10px] font-bold uppercase tracking-wide px-2 py-1 rounded-full border transition-colors"
                                :class="sttAutoStop
                                    ? 'bg-emerald-600 text-white border-emerald-600'
                                    : 'bg-white/70 dark:bg-gray-800/70 text-emerald-600 dark:text-emerald-300 border-emerald-200 dark:border-emerald-700'"
                                :title="sttAutoStop ? 'Auto-stop on silence: ON' : 'Auto-stop on silence: OFF (manual stop)'"
                            >
                                Auto
                            </button>
                        </div>
                        <!-- cancel + stop -->
                        <button
                            type="button"
                            @click="cancelRecording"
                            class="w-7 h-7 flex items-center justify-center rounded-full bg-white/80 dark:bg-gray-800/80 text-gray-500 hover:text-gray-700 dark:hover:text-gray-200 border border-gray-200 dark:border-gray-700 transition-colors shrink-0"
                            title="Cancel recording"
                        >
                            <IconXMark class="w-4 h-4" />
                        </button>
                        <button
                            type="button"
                            @click="toggleRecording"
                            :disabled="isTranscribing"
                            class="w-8 h-8 flex items-center justify-center rounded-full bg-red-500 hover:bg-red-600 text-white shadow-sm transition-all active:scale-95 disabled:opacity-50 shrink-0"
                            title="Stop & transcribe"
                        >
                            <IconStopCircle v-if="!isTranscribing" class="w-5 h-5" />
                            <IconAnimateSpin v-else class="w-4 h-4" />
                        </button>
                    </div>
                </Transition>

                <div class="grow min-w-0 relative flex items-center">
                    <!-- Standard Auto-Growing Textarea (Always accessible for drafting) -->
                    <textarea 
                        ref="textareaRef"
                        v-model="messageText" 
                        @keydown="handleKeyDown" 
                        @input="adjustTextareaHeight"
                        @paste="handlePaste" 
                        rows="1" 
                        class="w-full bg-transparent border-0 focus:ring-0 resize-none py-2.5 px-3 max-h-80 overflow-y-auto text-sm leading-relaxed transition-all duration-100 min-h-[42px]" 
                        :placeholder="isRecording ? (isTranscribing ? 'Transcribing voice input…' : 'Recording… speak now, or click stop.') : (generationInProgress ? 'Draft next message... (Ready when generation finishes)' : 'Type a message... (Shift+Enter for new line)')" 
                    ></textarea>
                </div>

                <div class="flex items-center gap-1 pb-1 pr-1">
                    <button v-if="isSttActive" 
                            @click="toggleRecording" 
                            class="w-9 h-9 flex items-center justify-center rounded-xl transition-all shadow-sm border dark:border-gray-700 active:scale-95" 
                            :class="{
                                'text-red-500 bg-red-50 dark:bg-red-900/30 border-red-200 dark:border-red-800': isRecording, 
                                'themed-btn-surface': !isRecording
                            }"
                            :title="isRecording ? 'Stop & transcribe' : 'Voice input'">
                        <IconAnimateSpin v-if="isTranscribing" class="w-5 h-5" />
                        <IconMicrophone v-else class="w-5 h-5" :class="{ 'animate-pulse': isRecording }" />
                    </button>
                    
                    <button v-if="!generationInProgress" @click="handleSendMessage" class="w-9 h-9 flex items-center justify-center bg-blue-600 hover:bg-blue-700 text-white rounded-xl shadow-sm transition-all active:scale-95 cursor-pointer">
                         <IconSend class="w-5 h-5" />
                    </button>
                    <button v-else @click="handleStopGeneration" class="w-9 h-9 flex items-center justify-center bg-red-500 hover:bg-red-600 text-white rounded-xl shadow-sm transition-all active:scale-95" title="Stop Generation">
                        <IconStopCircle class="w-5 h-5" />
                    </button>
                </div>
            </div>

            <!-- Hidden file inputs safely positioned outside template trees -->
            <input type="file" ref="fileInput" @change="handleFileUpload" multiple class="hidden">
            <input type="file" ref="imageInput" @change="handleImageUpload" multiple accept="image/*" class="hidden">
            
            <div v-if="totalPercentage >= 100" class="flex flex-col items-center gap-1 animate-in fade-in slide-in-from-bottom-2 py-1">
                <p class="text-[10px] text-center text-red-600 dark:text-red-400 font-black uppercase tracking-widest bg-red-500/20 px-6 py-1.5 rounded-full border border-red-500 shadow-lg shadow-red-500/20 animate-pulse">
                    ⚠️ Context Limit Reached
                </p>
                <p class="text-[9px] text-gray-500 font-medium italic">Older messages or large documents will be truncated during generation.</p>
            </div>
        </div>
    </div>

    <!-- ── [AMUSING] AI CHARACTER SHEET & ACTIVE LOADOUT MODAL ── -->
    <Teleport to="body">
        <div 
            v-if="isLoadoutModalOpen" 
            @click.self="isLoadoutModalOpen = false" 
            class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200"
        >
            <div class="themed-panel w-full max-w-xl rounded-3xl shadow-2xl border border-purple-200/60 dark:border-purple-800/50 overflow-hidden flex flex-col max-h-[88vh] animate-in zoom-in-95 duration-200">

                <!-- Character Header -->
                <div class="p-6 bg-gradient-to-br from-purple-600 via-indigo-600 to-blue-600 text-white relative overflow-hidden shrink-0">
                    <div class="absolute -right-8 -bottom-8 text-8xl opacity-15 pointer-events-none select-none">
                        {{ aiVibeEmoji }}
                    </div>

                    <div class="flex items-center justify-between relative z-10 mb-3">
                        <div class="flex items-center gap-2">
                            <span class="text-xs font-black uppercase tracking-[0.2em] bg-white/20 px-2.5 py-0.5 rounded-full backdrop-blur-sm">
                                AI Character Sheet
                            </span>
                        </div>
                        <button @click="isLoadoutModalOpen = false" class="p-1.5 hover:bg-white/20 rounded-full transition-colors cursor-pointer text-white">
                            <IconXMark class="w-5 h-5" />
                        </button>
                    </div>

                    <div class="flex items-center gap-4 relative z-10">
                        <div class="w-16 h-16 rounded-2xl bg-white/20 backdrop-blur-md border border-white/30 flex items-center justify-center text-4xl shadow-inner shrink-0">
                            {{ aiVibeEmoji }}
                        </div>
                        <div class="min-w-0">
                            <h3 class="text-xl sm:text-2xl font-black tracking-tight leading-tight">{{ aiCharacterClass }}</h3>
                            <p class="text-xs text-purple-100 italic mt-0.5 line-clamp-2">"{{ aiVibeQuote }}"</p>
                        </div>
                    </div>
                </div>

                <!-- Attributes & Meters Grid -->
                <div class="p-6 overflow-y-auto custom-scrollbar space-y-6 grow">
                    <div class="space-y-2">
                        <span class="text-[10px] font-black uppercase tracking-widest" style="color: var(--brand-text-dim);">Cognitive Attributes</span>
                        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                            <!-- Reasoning Gauge -->
                            <div class="p-3 themed-zone rounded-2xl border border-border-muted space-y-1">
                                <span class="text-[9px] font-bold uppercase" style="color: var(--text-dim);">🧠 Brain Power</span>
                                <p class="text-xs font-black text-indigo-600 dark:text-indigo-400 uppercase font-mono">
                                    {{ isReasoningEffortActive ? reasoningEffort : 'Instant Instinct' }}
                                </p>
                                <p class="text-[9px] leading-tight" style="color: var(--text-dim);">
                                {{ isReasoningEffortActive ? 'Chain-of-thought enabled.' : 'Fast direct response.' }}
                                </p>
                            </div>

                            <!-- Heat Gauge -->
                            <div class="p-3 themed-zone rounded-2xl border border-border-muted space-y-1">
                                <span class="text-[9px] font-bold uppercase" style="color: var(--text-dim);">🌡️ Spiciness</span>
                                <p class="text-xs font-black text-amber-600 dark:text-amber-400 uppercase font-mono">
                                    {{ isCustomTemp ? customTemp.toFixed(2) : 'Default' }}
                                </p>
                                <p class="text-[9px] leading-tight" style="color: var(--text-dim);">
                                    {{ isCustomTemp ? (customTemp > 1 ? 'High creativity.' : 'Precise logic.') : 'Model calibrated.' }}
                                </p>
                            </div>

                            <!-- Stamina Gauge -->
                            <div class="p-3 themed-zone rounded-2xl border border-border-muted space-y-1">
                                <span class="text-[9px] font-bold uppercase" style="color: var(--text-dim);">⏱️ Stamina</span>
                                <p class="text-xs font-black text-blue-600 dark:text-blue-400 uppercase font-mono">
                                    {{ isCustomRounds ? `${customRounds} Rounds` : '20 Rounds' }}
                                </p>
                                <p class="text-[9px] leading-tight" style="color: var(--text-dim);">Agentic loop budget.</p>
                            </div>
                        </div>
                    </div>

                    <!-- AI Capabilities (Misc Feature Hub) -->
                    <div class="space-y-2">
                        <div class="flex items-center justify-between">
                            <span class="text-[10px] font-black uppercase tracking-widest" style="color: var(--brand-text-dim);">⚡ AI Capabilities ({{ activeCapabilities.length }}/{{ capabilityFlags.length }})</span>
                            <button 
                                type="button"
                                @click="isLoadoutModalOpen = false; navigateToContextSettings();"
                                class="text-[9px] font-black uppercase text-purple-500 hover:text-purple-700 hover:underline cursor-pointer"
                                title="Open full User Context settings"
                            >
                                Manage →
                            </button>
                        </div>
                        <div class="space-y-3">
                            <div v-for="grp in groupedCapabilitiesForModal" :key="`modal-grp-${grp.id}`" class="space-y-1">
                                <div class="text-[9px] font-black uppercase tracking-widest px-1" style="color: var(--brand-text-dim);">{{ grp.label }}</div>
                                <div class="grid grid-cols-2 gap-1.5">
                                    <div
                                        v-for="cap in grp.items"
                                        :key="`modal-cap-${cap.key}`"
                                        @click="toggleCapability(cap)"
                                        class="flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg border transition-all group/modalcap select-none"
                                        :class="[
                                            cap.active
                                                ? 'bg-purple-50 dark:bg-purple-950/30 border-purple-300 dark:border-purple-700 shadow-2xs'
                                                : 'themed-zone border-border-muted opacity-60 hover:opacity-100',
                                            isCapabilityLocked(cap) ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'
                                        ]"
                                        :title="isCapabilityLocked(cap)
                                            ? (authStore.isFieldForced(cap.key) ? `Managed by admin (pinned: ${authStore.fieldPolicy(cap.key)?.forced_value})` : 'Locked by admin')
                                            : cap.description"
                                    >
                                        <div class="flex items-center gap-2 min-w-0">
                                            <span class="text-sm shrink-0">{{ cap.emoji }}</span>
                                            <span class="text-[10px] font-bold truncate" :class="cap.active ? 'text-purple-900 dark:text-purple-200' : ''" :style="!cap.active ? 'color: var(--brand-text-dim);' : ''">{{ cap.label }}</span>
                                        </div>
                                        <IconLock v-if="isCapabilityLocked(cap)" class="w-3 h-3 shrink-0 text-amber-500" />
                                        <span
                                            v-else
                                            class="w-1.5 h-1.5 rounded-full shrink-0 transition-colors"
                                            :class="cap.active ? 'bg-purple-500 animate-pulse' : 'bg-bg-hover'"
                                        ></span>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <p class="text-[9px] italic px-1" style="color: var(--text-dim);">
                            Toggle structural capabilities — forms, widgets, artefacts, memory, image gen & more. Internet Search & Herd Mode have dedicated controls elsewhere.
                        </p>
                    </div>

                    <!-- Active Buffs & Equipped Inventory -->
                    <div class="space-y-2">
                        <div class="flex items-center justify-between">
                            <span class="text-[10px] font-black uppercase tracking-widest" style="color: var(--brand-text-dim);">Equipped Buffs & Knowledge ({{ activeBuffs.length }})</span>
                            <span class="text-[9px] font-mono" style="color: var(--brand-text-dim);">Live conversation context</span>
                        </div>

                        <div v-if="activeBuffs.length === 0" class="p-6 text-center text-xs italic rounded-2xl border border-dashed themed-zone" style="color: var(--brand-text-dim); border-color: var(--brand-border-muted);">
                            No active buffs or knowledge equipped. The AI is running in clean vanilla mode!
                        </div>

                        <div v-else class="space-y-2">
                            <div 
                                v-for="buff in activeBuffs" 
                                :key="buff.id"
                                class="p-3.5 rounded-2xl border border-border-muted themed-zone flex items-center justify-between gap-3 group"
                            >
                                <div class="flex items-start gap-3 min-w-0">
                                    <div class="w-8 h-8 rounded-xl themed-panel shadow-xs flex items-center justify-center text-lg shrink-0 border border-border-muted">
                                        {{ buff.icon }}
                                    </div>
                                    <div class="min-w-0">
                                        <div class="flex items-center gap-2">
                                            <h4 class="text-xs font-bold truncate" style="color: var(--brand-text-main);">{{ buff.name }}</h4>
                                            <span class="px-1.5 py-0.2 rounded text-[8px] font-black uppercase tracking-widest bg-purple-100 dark:bg-purple-900/40 text-purple-700 dark:text-purple-300">{{ buff.badge }}</span>
                                        </div>
                                        <p class="text-[10px] mt-0.5 line-clamp-2" style="color: var(--brand-text-dim);">{{ buff.description }}</p>
                                    </div>
                                </div>

                                <button 
                                    type="button"
                                    @click="buff.action();" 
                                    class="px-2.5 py-1 rounded-lg text-[10px] font-bold uppercase transition-all shrink-0 cursor-pointer themed-btn-surface hover:bg-red-100 dark:hover:bg-red-900/40 hover:text-red-600"
                                >
                                    {{ buff.actionText || 'Eject' }}
                                </button>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- Footer with quick actions -->
                <div class="p-4 border-t flex items-center justify-between gap-3 shrink-0"
                     style="border-color: var(--brand-border-muted); background-color: var(--brand-bg-card);">
                    <div class="flex items-center gap-2">
                        <button @click="isLoadoutModalOpen = false; openWorkspaceMenu('notes');" class="btn btn-secondary btn-xs flex items-center gap-1">
                            <span>📝 Equip Note</span>
                        </button>
                        <button @click="isLoadoutModalOpen = false; openWorkspaceMenu('skills');" class="btn btn-secondary btn-xs flex items-center gap-1">
                            <span>✨ Equip Skill</span>
                        </button>
                    </div>

                    <button @click="isLoadoutModalOpen = false" class="btn btn-primary btn-sm px-6">
                        Awesome!
                    </button>
                </div>

            </div>
        </div>
    </Teleport>    
</template>


<style scoped>
@reference "tailwindcss";

.themed-chat-input { background-color: var(--brand-bg-card); border-color: var(--brand-border-main); }
.themed-zone { background-color: var(--brand-bg-app); border-color: var(--brand-border-main); }
.themed-panel { background-color: var(--brand-bg-card); border-color: var(--brand-border-main); }
.themed-panel-hover:hover { background-color: var(--brand-bg-hover); }
.themed-input-row { background-color: var(--brand-bg-card); border-color: var(--brand-border-main); }
.themed-popover { background-color: var(--brand-bg-card); border-color: var(--brand-border-main); }
.themed-tab-header { background-color: var(--brand-bg-app); border-color: var(--brand-border-muted); }
.themed-tab-active { background-color: var(--brand-bg-card); }
.themed-btn-surface { background-color: var(--brand-bg-elevated); border-color: var(--brand-border-main); color: var(--brand-text-dim); }
.themed-btn-surface:hover { background-color: var(--brand-bg-hover); color: var(--brand-text-main); }
.tool-badge { @apply inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[9px] font-black border shadow-sm transition-all; }
.menu-divider { @apply my-1 border-t border-gray-100 dark:border-gray-700; }
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-600 rounded-full; }
.no-scrollbar::-webkit-scrollbar { display: none; }
textarea { scrollbar-width: thin; scrollbar-color: rgba(156, 163, 175, 0.5) transparent; }

/* Workspace Hub tiles and rows — theme-aware */
.workspace-hub-tile {
    background-color: var(--brand-bg-card);
    border-color: var(--brand-border-muted);
    color: var(--brand-text-main);
}
.workspace-hub-tile:hover {
    background-color: var(--brand-bg-hover);
    border-color: var(--brand-border-main);
}

/* Capability rows in Generation Controls */
.capability-row {
    background-color: var(--brand-bg-card);
    border-color: var(--brand-border-muted);
    color: var(--brand-text-main);
}
.capability-row:hover {
    background-color: var(--brand-bg-hover);
    border-color: var(--brand-primary);
}
.capability-row-blue {
    background-color: var(--brand-bg-card);
    border-color: var(--brand-border-muted);
    color: var(--brand-text-main);
}
.capability-row-blue:hover {
    background-color: var(--brand-bg-hover);
    border-color: var(--brand-primary);
}

/* + workspace trigger button */
.workspace-hub-trigger {
    background-color: var(--brand-bg-elevated);
    border-color: var(--brand-border-main);
    color: var(--brand-text-dim);
}
.workspace-hub-trigger:hover {
    background-color: var(--brand-bg-hover);
    color: var(--brand-text-main);
}
.workspace-hub-trigger-active {
    background-color: var(--brand-bg-hover) !important;
    border-color: var(--brand-primary) !important;
    color: var(--brand-primary) !important;
}

/* Tuning (gear) trigger button */
.tuning-trigger-btn {
    background-color: var(--brand-bg-elevated);
    border-color: var(--brand-border-main);
    color: var(--brand-text-dim);
}
.tuning-trigger-btn:hover {
    background-color: var(--brand-bg-hover);
    color: var(--brand-text-main);
}
.tuning-trigger-btn-active {
    background-color: var(--brand-bg-hover) !important;
    border-color: var(--brand-accent) !important;
    color: var(--brand-accent) !important;
}

/* --- Live recording bar (STT) ------------------------------------------- */
.rec-bar { animation: recBarIn 0.22s ease-out; }
@keyframes recBarIn {
    from { opacity: 0; transform: translateY(4px); }
    to   { opacity: 1; transform: translateY(0); }
}

/* Breathing glow behind the live dot */
.rec-halo { animation: recHalo 1.6s ease-in-out infinite; }
@keyframes recHalo {
    0%, 100% { opacity: 0.25; transform: translate(-50%, -50%) scale(0.85); }
    50%      { opacity: 0.6;  transform: translate(-50%, -50%) scale(1.1); }
}

/* Individual waveform bars shimmer subtly so the bar feels alive even in
   quiet moments; the real height is driven inline by the live level. */
.rec-wave-bar { transform-origin: bottom; animation: recBarPulse 1s ease-in-out infinite; }
.rec-wave-bar:nth-child(3n)   { animation-delay: 0.12s; }
.rec-wave-bar:nth-child(3n+1) { animation-delay: 0.24s; }
.rec-wave-bar:nth-child(3n+2) { animation-delay: 0.06s; }
@keyframes recBarPulse {
    0%, 100% { opacity: 0.75; transform: scaleY(0.92); }
    50%      { opacity: 1;    transform: scaleY(1.05); }
}

/* Timer gently pulses while recording */
.rec-timer { animation: recTimerBlink 1.4s ease-in-out infinite; }
@keyframes recTimerBlink {
    0%, 100% { opacity: 1; }
    50%      { opacity: 0.55; }
}

/* Slide/fade transition for the whole bar */
.rec-slide-enter-active, .rec-slide-leave-active { transition: all 0.2s ease; }
.rec-slide-enter-from, .rec-slide-leave-to { opacity: 0; transform: translateY(6px); }

@media (prefers-reduced-motion: reduce) {
    .rec-bar, .rec-halo, .rec-wave-bar, .rec-timer { animation: none !important; }
}
</style>
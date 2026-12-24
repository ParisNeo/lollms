<script setup>
import { computed, ref, provide, watch, onMounted, onUnmounted, nextTick, markRaw } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useFloating, offset, flip, shift, autoUpdate } from '@floating-ui/vue';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';
import { useAuthStore } from '../../stores/auth';
import { useDataStore } from '../../stores/data';
import { useSocialStore } from '../../stores/social';
import useEventBus from '../../services/eventBus';
import apiClient from '../../services/api';

import DropdownSubmenu from '../ui/DropdownMenu/DropdownSubmenu.vue';
import TasksManagerButton from './TasksManagerButton.vue';
import NotificationBell from '../ui/NotificationBell.vue';
import ThemeSelector from '../ui/ThemeSelector.vue';
import UserInfo from './UserInfo.vue';
import logoDefault from '../../assets/logo.png';

// Icons
import IconCpuChip from '../../assets/icons/IconCpuChip.vue';
import IconUserCircle from '../../assets/icons/IconUserCircle.vue';
import IconPhoto from '../../assets/icons/IconPhoto.vue';
import IconMicrophone from '../../assets/icons/IconMicrophone.vue';
import IconSpeakerWave from '../../assets/icons/IconSpeakerWave.vue';
import IconVideoCamera from '../../assets/icons/IconVideoCamera.vue';
import IconInfo from '../../assets/icons/IconInfo.vue';
import IconEye from '../../assets/icons/IconEye.vue';
import IconMenu from '../../assets/icons/IconMenu.vue';
import IconDataZone from '../../assets/icons/IconDataZone.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconServer from '../../assets/icons/IconServer.vue';
import IconMessage from '../../assets/icons/IconMessage.vue'; 
import IconRefresh from '../../assets/icons/IconRefresh.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconChevronDown from '../../assets/icons/IconChevronDown.vue';
import IconCopy from '../../assets/icons/IconCopy.vue';
import IconScissors from '../../assets/icons/IconScissors.vue';

const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();
const authStore = useAuthStore();
const dataStore = useDataStore();
const socialStore = useSocialStore();
const route = useRoute();
const router = useRouter();

const user = computed(() => authStore.user);
const wsConnected = computed(() => authStore.wsConnected);
const isDataZoneVisible = computed(() => uiStore.isDataZoneVisible);
const pageTitle = computed(() => uiStore.pageTitle);
const pageTitleIcon = computed(() => uiStore.pageTitleIcon);
const unreadDmCount = computed(() => socialStore.totalUnreadDms);

const logoSrc = computed(() => authStore.welcome_logo_url || logoDefault);

const showMainSidebarToggle = computed(() => {
    if (!authStore.isAuthenticated) return false;
    const noSidebarPaths = ['/settings', '/admin', '/friends', '/help', '/messages'];
    return !noSidebarPaths.some(path => route.path.startsWith(path));
});

/** True only while the user is inside the Chat Studio (route `/` + chat view). */
const isChatStudio = computed(() => route.path === '/' && uiStore.mainView === 'chat');

const showDataZoneButton = computed(() => {
    return isChatStudio.value && !!discussionsStore.currentDiscussionId;
});




const showCopyDiscussionButton = computed(() => {
    return isChatStudio.value &&
           !!discussionsStore.currentDiscussionId &&
           Array.isArray(discussionsStore.messages) &&
           discussionsStore.messages.length > 0;
});

const showForkCompressButton = computed(() => {
    return isChatStudio.value &&
           !!discussionsStore.currentDiscussionId &&
           Array.isArray(discussionsStore.messages) &&
           discussionsStore.messages.length > 1; // Need at least 2 messages to compress
});

// Compression State
const isCompressing = ref(false);
const compressionStartedHandler = ref(null);


async function handleForkCompress() {
    const confirmed = await uiStore.showConfirmation({
        title: 'Fork & Compress',
        message: 'Create a new discussion with an AI-generated summary of this conversation? All artefacts and context will be preserved.',
        confirmText: 'Compress',
        cancelText: 'Cancel'
    });
    
    if (confirmed) {
        try {
            // Set flag immediately
            isCompressing.value = true;
            
            const result = await discussionsStore.forkAndCompress(discussionsStore.currentDiscussionId);
            if (result) {
                isCompressing.value = false;
                await discussionsStore.selectDiscussion(result.id);
            }
        } catch (e) {
            isCompressing.value = false;
        }
    }
}
async function handleCopyDiscussion() {
    await discussionsStore.copyDiscussionAsMarkdown();
}

const isRefreshingModels = ref(false);

// Rebuilds every modality's available-model cache in parallel. While it runs,
// `refreshBlocked` dims the profile rows, disables the refresh button, and
// paints the amber glow ring on the panel so users know the menu is locked.
async function handleRefreshModels() {
    if (isRefreshingModels.value) return;
    isRefreshingModels.value = true;
    try {
        await Promise.all([
            dataStore.fetchAvailableLollmsModels(),
            dataStore.fetchAvailableTtiModels(),
            dataStore.fetchAvailableTtsModels(),
            dataStore.fetchAvailableSttModels(),
            dataStore.fetchAvailableTtvModels(),
            dataStore.fetchAvailableTtmModels(),
        ]);
        uiStore.addNotification('Profiles refreshed.', 'success', 2000);
    } catch (e) {
        uiStore.addNotification('Failed to refresh model profiles.', 'error');
    } finally {
        isRefreshingModels.value = false;
    }
}
const menuTriggerRef = ref(null);
const menuFloatingRef = ref(null);
const isSubmenuActive = ref(false);
const activeSubmenusCount = ref(0);
let closeTimer = null;

const { emit: eventBusEmit, on: eventBusOn, off: eventBusOff } = useEventBus();
const headerDropdownScopeId = Symbol('global-header-dropdown-scope');

const { floatingStyles } = useFloating(menuTriggerRef, menuFloatingRef, {
  placement: 'bottom-start',
  whileElementsMounted: autoUpdate,
  middleware: [offset(5), flip(), shift({ padding: 5 })],
});

function setSubmenuActive(status) {
    if (status) {
        activeSubmenusCount.value++;
        cancelClose();
    } else {
        activeSubmenusCount.value = Math.max(0, activeSubmenusCount.value - 1);
    }
    isSubmenuActive.value = activeSubmenusCount.value > 0;
}

function cancelClose() {
    clearTimeout(closeTimer);
}

function closeSiblingSubmenus(exceptId) {
    eventBusEmit('close-sibling-submenus', { scopeId: headerDropdownScopeId, exceptId });
}

provide('dropdown-context', {
  scopeId: headerDropdownScopeId,
  setSubmenuActive,
  cancelClose,
  closeSiblingSubmenus
});

const vOnClickOutside = {
  mounted: (el, binding) => {
    el.clickOutsideEvent = event => {
      const triggerEl = menuTriggerRef.value;
      const targetIsSubmenuPanel = event.target.closest('.is-submenu-panel');
      if (!(el === event.target || el.contains(event.target) || triggerEl?.contains(event.target) || targetIsSubmenuPanel)) {
        binding.value();
      }
    };
    document.addEventListener('mousedown', el.clickOutsideEvent);
  },
  unmounted: el => {
    document.removeEventListener('mousedown', el.clickOutsideEvent);
  },
};

// Model selection state
const modelSearchTerm = ref('');
const personalitySearchTerm = ref('');
const ttiModelSearchTerm = ref('');
const ttsModelSearchTerm = ref('');
const sttModelSearchTerm = ref('');
const ttvModelSearchTerm = ref('');
const ttmModelSearchTerm = ref('');

const isMenuOpen = ref(false);

// Active Selections
// NOTE: activePersona is backed by UserPersonalityPreference via the
// /api/personalities/preference endpoints, NOT the legacy
// users.active_personality_id column. The legacy field is still written by
// other parts of the app but is no longer read/written here.
const activePersona = ref(null); // { scope, handbag_name, owner_id } | null
const activeModelName = computed({ get: () => user.value?.lollms_model_name, set: (name) => authStore.updateUserPreferences({ lollms_model_name: name }) });
const activeTtiModelName = computed({ get: () => user.value?.tti_binding_model_name, set: (name) => authStore.updateUserPreferences({ tti_binding_model_name: name }) });
const activeTtsModelName = computed({ get: () => user.value?.tts_binding_model_name, set: (name) => authStore.updateUserPreferences({ tts_binding_model_name: name }) });
const activeSttModelName = computed({ get: () => user.value?.stt_binding_model_name, set: (name) => authStore.updateUserPreferences({ stt_binding_model_name: name }) });
const activeTtvModelName = computed({ get: () => user.value?.ttv_binding_model_name, set: (name) => authStore.updateUserPreferences({ ttv_binding_model_name: name }) });
const activeTtmModelName = computed({ get: () => user.value?.ttm_binding_model_name, set: (name) => authStore.updateUserPreferences({ ttm_binding_model_name: name }) });

// Wraps preference updates so a failed backend save doesn't leave the UI
// showing a stale "selected" state that silently reverts on refresh.
async function persistBindingPreference(payload, label) {
    try {
        await authStore.updateUserPreferences(payload);
        return true;
    } catch (e) {
        const detail = e?.response?.data?.detail || e?.message || 'Unknown error';
        uiStore.addNotification(`Could not save ${label} selection: ${detail}`, 'error');
        return false;
    }
}

// Hydrate the active handbag persona from UserPersonalityPreference.
// 404 = no preference set — a legitimate default (chat falls back server-side);
// the header must NOT pretend that fallback is the user's choice.
async function loadActivePersona() {
    try {
        const resp = await apiClient.get('/api/personalities/preference');
        activePersona.value = resp.data;
        dataStore.setActivePersonalityPreference(resp.data);
    } catch (e) {
        if (e?.response?.status === 404) {
            activePersona.value = null;
            dataStore.setActivePersonalityPreference(null);
        } else {
            console.warn('[GlobalHeader] preference load failed:', e);
            activePersona.value = null;
        }
    }
}

// Persist the selected handbag persona. Shared-scope rows from the catalog
// currently lack an integer owner_id, so they are selectable only from the
// Personality Studio (which has the full context) and disabled here.
async function selectPersonalityHandbag(item) {
    if (!item || !item.handbag_name) return;
    if (item.scope === 'shared' && typeof item.owner_id !== 'number') {
        uiStore.addNotification(
            'Shared personas must be selected from the Personality Studio.', 'warning');
        return;
    }
    const body = {
        scope: item.scope,
        handbag_name: item.handbag_name,
        owner_id: item.scope === 'shared' ? item.owner_id : null,
    };
    try {
        const resp = await apiClient.put('/api/personalities/preference', body);
        activePersona.value = resp.data;
        dataStore.setActivePersonalityPreference({
            scope: item.scope,
            handbag_name: item.handbag_name,
            owner_id: item.scope === 'shared' ? item.owner_id : null,
        });
        uiStore.addNotification(`Active persona: ${item.name}`, 'success');
    } catch (e) {
        const detail = e?.response?.data?.detail || e.message || 'Unknown error';
        uiStore.addNotification(`Could not set persona: ${detail}`, 'error');
    } finally {
        isMenuOpen.value = false;
    }
}

// Available Data
const availablePersonalities = computed(() => {
    const groups = [
        { isGroup: true, label: 'Personal', items: dataStore.userPersonalities || [] },
        { isGroup: true, label: 'Public', items: dataStore.publicPersonalities || [] },
    ];
    const shared = dataStore.sharedPersonalities || [];
    if (shared.length > 0) groups.push({ isGroup: true, label: 'Shared', items: shared });
    return groups;
});
const formattedAvailableModels = computed(() => dataStore.availableLLMModelsGrouped);
const formattedAvailableTtiModels = computed(() => dataStore.availableTtiModelsGrouped);
const formattedAvailableTtsModels = computed(() => dataStore.availableTtsModelsGrouped);
const formattedAvailableSttModels = computed(() => dataStore.availableSttModelsGrouped);
const formattedAvailableTtvModels = computed(() => dataStore.availableTtvModelsGrouped || []);
const formattedAvailableTtmModels = computed(() => dataStore.availableTtmModelsGrouped || []);

// Selected Items
const selectedModel = computed(() => formattedAvailableModels.value.flatMap(g => g.items).find(m => m.id === activeModelName.value));
const selectedPersonality = computed(() => {
    if (!activePersona.value) return null;
    const all = availablePersonalities.value.flatMap(g => g.items);
    return all.find(p =>
        p.handbag_name === activePersona.value.handbag_name &&
        (p.scope || 'personal') === (activePersona.value.scope || 'personal')) || null;
});

const selectedPersonalityLabel = computed(() => {
    if (!activePersona.value) return 'No persona selected';
    if (selectedPersonality.value) return selectedPersonality.value.name;
    return `Unavailable: ${activePersona.value.handbag_name}`;
});

// Individual Selection Status Flags
const isLlmSelected = computed(() => Boolean(activeModelName.value && selectedModel.value));
const isTtiSelected = computed(() => Boolean(activeTtiModelName.value));
const isTtsSelected = computed(() => Boolean(activeTtsModelName.value));
const isSttSelected = computed(() => Boolean(activeSttModelName.value));
const isTtmSelected = computed(() => Boolean(activeTtmModelName.value));
const isTtvSelected = computed(() => Boolean(activeTtvModelName.value));
const isPersonalitySelected = computed(() => Boolean(activePersona.value));

// Category Availability Flags
const isTtiAvailable = computed(() => formattedAvailableTtiModels.value.length > 0);
const isTtsAvailable = computed(() => formattedAvailableTtsModels.value.length > 0);
const isSttAvailable = computed(() => formattedAvailableSttModels.value.length > 0);
const isTtmAvailable = computed(() => formattedAvailableTtmModels.value.length > 0);
const isTtvAvailable = computed(() => formattedAvailableTtvModels.value.length > 0);

// Root Dropdown Status
const modelSelectorStatus = computed(() => {
    if (!isLlmSelected.value) {
        return 'red';
    }

    const hasUnselectedOtherAvailable = 
        (isTtiAvailable.value && !isTtiSelected.value) ||
        (isTtsAvailable.value && !isTtsSelected.value) ||
        (isSttAvailable.value && !isSttSelected.value) ||
        (isTtmAvailable.value && !isTtmSelected.value) ||
        (isTtvAvailable.value && !isTtvSelected.value);

    if (hasUnselectedOtherAvailable) {
        return 'orange';
    }

    return 'green';
});

const modelSelectorTooltip = computed(() => {
    if (isRefreshingModels.value) {
        return 'Refreshing profiles… selections are temporarily locked.';
    }
    if (modelSelectorStatus.value === 'red') {
        return 'No LLM model selected. Please select a model profile to chat.';
    }
    if (modelSelectorStatus.value === 'orange') {
        return 'Other binding profiles are available in the system but not selected.';
    }
    return 'All universal model profiles active and configured.';
});

// While a profile refresh is in flight, all selection rows are locked: the
// consuming actions would race against the cache being rebuilt and could
// persist a stale/duplicate preference. The menu body receives a dimmed,
// non-interactive treatment plus a glow ring on the panel so the user
// understands WHY nothing can be selected right now.
const refreshBlocked = computed(() => isRefreshingModels.value);

// Filtering Logic
const filteredAvailableModels = computed(() => modelSearchTerm.value ? formattedAvailableModels.value.map(g => ({...g, items: g.items.filter(i => i.name.toLowerCase().includes(modelSearchTerm.value.toLowerCase()))})).filter(g => g.items.length > 0) : formattedAvailableModels.value);
const filteredAvailableTtiModels = computed(() => ttiModelSearchTerm.value ? formattedAvailableTtiModels.value.map(g => ({...g, items: g.items.filter(i => i.name.toLowerCase().includes(ttiModelSearchTerm.value.toLowerCase()))})).filter(g => g.items.length > 0) : formattedAvailableTtiModels.value);
const filteredAvailableTtsModels = computed(() => ttsModelSearchTerm.value ? formattedAvailableTtsModels.value.map(g => ({...g, items: g.items.filter(i => i.name.toLowerCase().includes(ttsModelSearchTerm.value.toLowerCase()))})).filter(g => g.items.length > 0) : formattedAvailableTtsModels.value);
const filteredAvailableSttModels = computed(() => sttModelSearchTerm.value ? formattedAvailableSttModels.value.map(g => ({...g, items: g.items.filter(i => i.name.toLowerCase().includes(sttModelSearchTerm.value.toLowerCase()))})).filter(g => g.items.length > 0) : formattedAvailableSttModels.value);
const filteredAvailableTtvModels = computed(() => ttvModelSearchTerm.value ? formattedAvailableTtvModels.value.map(g => ({...g, items: g.items.filter(i => i.name.toLowerCase().includes(ttvModelSearchTerm.value.toLowerCase()))})).filter(g => g.items.length > 0) : formattedAvailableTtvModels.value);
const filteredAvailableTtmModels = computed(() => ttmModelSearchTerm.value ? formattedAvailableTtmModels.value.map(g => ({...g, items: g.items.filter(i => i.name.toLowerCase().includes(ttmModelSearchTerm.value.toLowerCase()))})).filter(g => g.items.length > 0) : formattedAvailableTtmModels.value);
const filteredAvailablePersonalities = computed(() => personalitySearchTerm.value ? availablePersonalities.value.map(g => ({...g, items: g.items.filter(i => i.name.toLowerCase().includes(personalitySearchTerm.value.toLowerCase()))})).filter(g => g.items.length > 0) : availablePersonalities.value);


function selectModel(id) { 
    activeModelName.value = id; 
    isMenuOpen.value = false; 
}
function selectTtiModel(id) { 
    activeTtiModelName.value = id; 
    isMenuOpen.value = false; 
}
function selectTtsModel(id) { 
    activeTtsModelName.value = id; 
    isMenuOpen.value = false; 
}
function selectSttModel(id) { 
    activeSttModelName.value = id; 
    isMenuOpen.value = false; 
}
async function selectTtvModel(id) { 
    isMenuOpen.value = false;
    // The optimistic update inside updateUserPreferences flips the checkmark
    // synchronously; persistBindingPreference surfaces a targeted error toast
    // if the PATCH fails. Do NOT also set `activeTtvModelName.value = id` —
    // its computed setter fires a redundant second updateUserPreferences call
    // that (on the old merge code) re-patched with the just-clobbered null,
    // silently rewriting the row back to "not selected".
    await persistBindingPreference({ ttv_binding_model_name: id }, 'TTV');
}
function selectTtmModel(id) { 
    activeTtmModelName.value = id; 
    isMenuOpen.value = false; 
}

watch(isMenuOpen, (open) => {
    if (!open) {
        activeSubmenusCount.value = 0;
        isSubmenuActive.value = false;
        eventBusEmit('close-all-dropdowns');
    }
});
onMounted(() => {
    eventBusOn('close-all-dropdowns', () => {
        isMenuOpen.value = false;
        isSubmenuActive.value = false;
    });
    loadActivePersona();
    // Re-hydrate the user object so binding model selections reflect the
    // latest persisted values after a hard refresh.
    // NOTE: the store method is `refreshUser` (not `fetchUser`). Calling a
    // non-existent method guard-skipped silently and left the header showing
    // stale binding state until the next auth broadcast.
    if (typeof authStore.refreshUser === 'function') {
        Promise.resolve().then(() => authStore.refreshUser()).catch(() => {});
    }
});
onUnmounted(() => {
    eventBusOff('close-all-dropdowns');
    clearTimeout(closeTimer);
});
</script>

<template>
  <header class="shrink-0 bg-bg-card border-b border-border-main h-14 flex items-center justify-between pl-0 pr-3 sm:pr-4 z-[50] relative shadow-sm transition-colors duration-500">

    <!-- Left: Unified Primary Logo & Sidebar Controls & Model Selector -->
    <div class="flex items-center gap-1.5 sm:gap-2.5 min-w-0 h-full">
        <!-- Sidebar Toggle (Spans exact w-16 width of the collapsed sidebar) -->
        <button v-if="showMainSidebarToggle" @click="uiStore.toggleSidebar" 
                class="w-16 h-14 flex items-center justify-center shrink-0 border-r border-border-main text-gray-500 hover:text-gray-900 dark:hover:text-white hover:bg-gray-100 dark:hover:bg-gray-800/60 transition-colors"
                :title="uiStore.isSidebarOpen ? 'Collapse Sidebar' : 'Open Sidebar'">
            <IconMenu class="w-5 h-5" />
        </button>

        <!-- Sidebar Pin Button (when sidebar is open) -->
        <button 
            v-if="showMainSidebarToggle && uiStore.isSidebarOpen"
            @click="uiStore.toggleSidebarPin" 
            class="p-1.5 rounded-xl transition-colors hidden md:inline-flex ml-1" 
            :class="uiStore.isSidebarPinned ? 'text-blue-600 bg-blue-50 dark:bg-blue-900/30' : 'text-gray-400 hover:text-gray-600 hover:bg-gray-100 dark:hover:bg-gray-700'"
            :title="uiStore.isSidebarPinned ? 'Sidebar pinned: Auto-collapse disabled' : 'Pin sidebar: Keep open permanently'"
        >
            <svg xmlns="http://www.w3.org/2000/svg" class="w-4 h-4 transition-transform duration-200" :class="{'rotate-45 opacity-60': !uiStore.isSidebarPinned}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <line x1="12" y1="17" x2="12" y2="22"></line>
                <path d="M5 17h14v-1.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1v4.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24Z"></path>
            </svg>
        </button>

        <!-- Master Logo & App Identity -->
        <router-link to="/" class="flex items-center gap-2 shrink-0 group mr-1" :class="{'ml-3 sm:ml-4': !showMainSidebarToggle, 'ml-2': showMainSidebarToggle}">
             <img :src="logoSrc" alt="LoLLMs Logo" class="h-8 w-8 shrink-0 object-contain rounded-lg transition-transform group-hover:scale-105" @error="($event.target.src=logoDefault)">
             <div class="hidden sm:flex flex-col leading-none">
                 <span class="font-black text-base tracking-tighter text-primary">LoLLMs</span>
                 <span class="text-[8px] font-bold text-text-dim tracking-widest uppercase">Studio Hub</span>
             </div>
        </router-link>

        <!-- Clean, Single-Avatar Status-Aware Universal Model Selector
             (anchored immediately after the logo so the model list lives on the
             LEFT of the header, not drifting toward the center) -->
        <div class="relative" v-if="user">
            <button ref="menuTriggerRef" @click="isMenuOpen = !isMenuOpen" 
                class="flex items-center gap-2.5 px-2.5 py-1.5 rounded-xl transition-all group border shadow-xs active:scale-95"
                :class="{
                    'border-rose-400/80 bg-rose-50/60 dark:bg-rose-950/30 text-rose-700 dark:text-rose-300 ring-2 ring-rose-500/20 hover:bg-rose-100/60': modelSelectorStatus === 'red',
                    'border-amber-400/80 bg-amber-50/60 dark:bg-amber-950/30 text-amber-800 dark:text-amber-300 ring-2 ring-amber-500/20 hover:bg-amber-100/60': modelSelectorStatus === 'orange',
                    'border-gray-200 dark:border-gray-700 hover:border-gray-300 dark:hover:border-gray-600 bg-white/40 dark:bg-gray-800/40 text-gray-800 dark:text-gray-100': modelSelectorStatus === 'green'
                }"
                :title="modelSelectorTooltip"
            >
                <div class="w-7 h-7 rounded-full overflow-hidden bg-gray-100 dark:bg-gray-800 shrink-0 border border-gray-200 dark:border-gray-700 shadow-xs flex items-center justify-center">
                     <img v-if="selectedPersonality?.icon_base64" :src="selectedPersonality.icon_base64" class="w-full h-full object-cover" />
                     <IconCpuChip v-else class="w-4 h-4 text-gray-500 dark:text-gray-400" />
                </div>
                
                <div class="hidden lg:flex flex-col items-start text-xs leading-tight min-w-0">
                    <div class="flex items-center gap-1.5">
                        <span class="font-bold max-w-[130px] truncate text-gray-900 dark:text-gray-100" :title="selectedModel?.name || 'No Model Selected'">
                            {{ selectedModel?.name || 'No LLM Selected' }}
                        </span>
                        <span 
                            class="w-2 h-2 rounded-full shrink-0" 
                            :class="{
                                'bg-rose-500 animate-pulse': modelSelectorStatus === 'red',
                                'bg-amber-500': modelSelectorStatus === 'orange',
                                'bg-emerald-500': modelSelectorStatus === 'green'
                            }"
                        ></span>
                    </div>
                    <span class="text-gray-500 dark:text-gray-400 max-w-[130px] truncate text-[10px]" :title="selectedPersonality?.name">
                        {{ selectedPersonality?.name || 'Default' }}
                    </span>
                </div>
                
                <IconChevronDown class="w-3.5 h-3.5 text-gray-400 group-hover:text-gray-600 dark:group-hover:text-gray-300 ml-0.5" />
            </button>
            
            <Teleport to="body">
                <Transition
                    enter-active-class="transition ease-out duration-100"
                    enter-from-class="transform opacity-0 scale-95"
                    enter-to-class="transform opacity-100 scale-100"
                    leave-active-class="transition ease-in duration-75"
                    leave-from-class="transform opacity-100 scale-100"
                    leave-to-class="transform opacity-0 scale-95"
                >
                     <div 
                        v-if="isMenuOpen" 
                        ref="menuFloatingRef" 
                        :style="floatingStyles" 
                        v-on-click-outside="() => { isMenuOpen = false; isSubmenuActive = false; }"
                        class="z-[60] w-72 origin-top-left rounded-xl bg-white dark:bg-gray-800 shadow-2xl ring-1 ring-black ring-opacity-5 dark:ring-gray-700 focus:outline-none py-1 flex flex-col max-h-[85vh] border dark:border-gray-700 overflow-hidden transition-all duration-300"
                        :class="refreshBlocked ? 'ring-2 ring-amber-400/80 shadow-[0_0_28px_rgba(251,191,36,0.55)]' : ''"
                    >
                         <button @click="handleRefreshModels" class="menu-item flex items-center gap-3 border-b dark:border-gray-700 mb-1 py-3 px-4 hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-60 disabled:cursor-not-allowed" :disabled="isRefreshingModels">
                            <IconRefresh class="h-4 w-4 text-primary" :class="{'animate-spin': isRefreshingModels}" />
                            <span class="font-bold text-xs uppercase tracking-wider text-gray-600 dark:text-gray-300">
                                {{ isRefreshingModels ? 'Refreshing…' : 'Refresh Profiles' }}
                            </span>
                         </button>

                         <!-- Profile rows: locked + dimmed while a refresh runs so no
                              stale selection can be persisted against a cache that
                              is being rebuilt. -->
                         <div class="relative flex flex-col" :class="refreshBlocked ? 'opacity-50' : ''">
                            <div v-if="refreshBlocked" class="absolute inset-0 z-30 cursor-not-allowed" title="Refreshing profiles… please wait"></div>

                         <!-- LLM Model Profile Submenu -->
                         <DropdownSubmenu 
                            title="LLM Profile" 
                            icon="cpu-chip"
                            :status-color="isLlmSelected ? 'green' : 'red'"
                            :status-text="isLlmSelected ? 'Selected' : 'None'"
                         >
                            <div class="p-2 sticky top-0 bg-white dark:bg-gray-800 z-10 border-b dark:border-gray-700">
                                <input type="text" v-model="modelSearchTerm" @click.stop placeholder="Search profiles..." class="input-field-sm w-full">
                            </div>
                            <div class="p-1 grow overflow-y-auto max-h-96">
                                <button 
                                    @click="selectModel(null)" 
                                    class="menu-item-button" 
                                    :class="{'!bg-gray-100 dark:!bg-gray-700 font-bold': !activeModelName}"
                                >
                                    <span class="truncate">None (No Model)</span>
                                    <span v-if="!activeModelName" class="text-[9px] font-black uppercase text-gray-400">Active</span>
                                </button>
                                <div v-for="group in filteredAvailableModels" :key="group.label">
                                    <h4 class="px-2 py-1.5 text-[10px] font-black uppercase tracking-wider text-gray-400 dark:text-gray-500">{{ group.label }}</h4>
                                    <div v-for="item in group.items" :key="item.id" class="flex items-center group/model">
                                        <button 
                                            @click="selectModel(item.id)" 
                                            class="menu-item-button grow !justify-between" 
                                            :class="{'!bg-blue-50/70 dark:!bg-blue-900/30 !text-blue-600 dark:!text-blue-300 font-bold': activeModelName === item.id}"
                                        >
                                            <span class="truncate pr-2">{{ item.name }}</span>
                                            <div class="flex items-center gap-1.5 shrink-0">
                                                <IconEye v-if="item.vision_enabled || item.has_vision" class="w-3.5 h-3.5 text-blue-500" title="Vision Enabled" />
                                                <IconCheckCircle v-if="activeModelName === item.id" class="w-4 h-4 text-emerald-500" />
                                            </div>
                                        </button>
                                    </div>
                                </div>
                            </div>
                         </DropdownSubmenu>

                         <!-- TTI Model Profile Submenu -->
                         <DropdownSubmenu 
                            v-if="formattedAvailableTtiModels.length > 0" 
                            title="TTI Profile" 
                            icon="photo"
                            :status-color="isTtiSelected ? 'green' : 'red'"
                            :status-text="isTtiSelected ? 'Selected' : 'None'"
                         >
                            <div class="p-2 sticky top-0 bg-white dark:bg-gray-800 z-10 border-b dark:border-gray-700">
                                <input type="text" v-model="ttiModelSearchTerm" @click.stop placeholder="Search TTI profiles..." class="input-field-sm w-full">
                            </div>
                            <div class="p-1 grow overflow-y-auto max-h-96">
                                <button 
                                    @click="selectTtiModel(null)" 
                                    class="menu-item-button" 
                                    :class="{'!bg-gray-100 dark:!bg-gray-700 font-bold': !activeTtiModelName}"
                                >
                                    <span class="truncate">None (No TTI Profile)</span>
                                    <span v-if="!activeTtiModelName" class="text-[9px] font-black uppercase text-gray-400">Active</span>
                                </button>
                                <div v-for="group in filteredAvailableTtiModels" :key="group.label">
                                    <h4 class="px-2 py-1.5 text-[10px] font-black uppercase tracking-wider text-gray-400 dark:text-gray-500">{{ group.label }}</h4>
                                    <div v-for="item in group.items" :key="item.id" class="flex items-center group/model">
                                        <button 
                                            @click="selectTtiModel(item.id)" 
                                            class="menu-item-button grow !justify-between" 
                                            :class="{'!bg-blue-50/70 dark:!bg-blue-900/30 !text-blue-600 dark:!text-blue-300 font-bold': activeTtiModelName === item.id}"
                                        >
                                            <span class="truncate pr-2">{{ item.name }}</span>
                                            <IconCheckCircle v-if="activeTtiModelName === item.id" class="w-4 h-4 text-emerald-500 shrink-0" />
                                        </button>
                                    </div>
                                </div>
                            </div>
                         </DropdownSubmenu>

                         <!-- TTS Model Profile Submenu -->
                         <DropdownSubmenu 
                            v-if="formattedAvailableTtsModels.length > 0" 
                            title="TTS Profile" 
                            icon="speaker-wave"
                            :status-color="isTtsSelected ? 'green' : 'red'"
                            :status-text="isTtsSelected ? 'Selected' : 'None'"
                         >
                            <div class="p-2 sticky top-0 bg-white dark:bg-gray-800 z-10 border-b dark:border-gray-700">
                                <input type="text" v-model="ttsModelSearchTerm" @click.stop placeholder="Search TTS profiles..." class="input-field-sm w-full">
                            </div>
                            <div class="p-1 grow overflow-y-auto max-h-96">
                                <button 
                                    @click="selectTtsModel(null)" 
                                    class="menu-item-button" 
                                    :class="{'!bg-gray-100 dark:!bg-gray-700 font-bold': !activeTtsModelName}"
                                >
                                    <span class="truncate">None (No TTS Profile)</span>
                                    <span v-if="!activeTtsModelName" class="text-[9px] font-black uppercase text-gray-400">Active</span>
                                </button>
                                <div v-for="group in filteredAvailableTtsModels" :key="group.label">
                                    <h4 class="px-2 py-1.5 text-[10px] font-black uppercase tracking-wider text-gray-400 dark:text-gray-500">{{ group.label }}</h4>
                                    <div v-for="item in group.items" :key="item.id" class="flex items-center group/model">
                                        <button 
                                            @click="selectTtsModel(item.id)" 
                                            class="menu-item-button grow !justify-between" 
                                            :class="{'!bg-blue-50/70 dark:!bg-blue-900/30 !text-blue-600 dark:!text-blue-300 font-bold': activeTtsModelName === item.id}"
                                        >
                                            <span class="truncate pr-2">{{ item.name }}</span>
                                            <IconCheckCircle v-if="activeTtsModelName === item.id" class="w-4 h-4 text-emerald-500 shrink-0" />
                                        </button>
                                    </div>
                                </div>
                            </div>
                         </DropdownSubmenu>

                         <!-- STT Model Profile Submenu -->
                         <DropdownSubmenu 
                            v-if="formattedAvailableSttModels.length > 0" 
                            title="STT Profile" 
                            icon="microphone"
                            :status-color="isSttSelected ? 'green' : 'red'"
                            :status-text="isSttSelected ? 'Selected' : 'None'"
                         >
                            <div class="p-2 sticky top-0 bg-white dark:bg-gray-800 z-10 border-b dark:border-gray-700">
                                <input type="text" v-model="sttModelSearchTerm" @click.stop placeholder="Search STT profiles..." class="input-field-sm w-full">
                            </div>
                            <div class="p-1 grow overflow-y-auto max-h-96">
                                <button 
                                    @click="selectSttModel(null)" 
                                    class="menu-item-button" 
                                    :class="{'!bg-gray-100 dark:!bg-gray-700 font-bold': !activeSttModelName}"
                                >
                                    <span class="truncate">None (No STT Profile)</span>
                                    <span v-if="!activeSttModelName" class="text-[9px] font-black uppercase text-gray-400">Active</span>
                                </button>
                                <div v-for="group in filteredAvailableSttModels" :key="group.label">
                                    <h4 class="px-2 py-1.5 text-[10px] font-black uppercase tracking-wider text-gray-400 dark:text-gray-500">{{ group.label }}</h4>
                                    <div v-for="item in group.items" :key="item.id" class="flex items-center group/model">
                                        <button 
                                            @click="selectSttModel(item.id)" 
                                            class="menu-item-button grow !justify-between" 
                                            :class="{'!bg-blue-50/70 dark:!bg-blue-900/30 !text-blue-600 dark:!text-blue-300 font-bold': activeSttModelName === item.id}"
                                        >
                                            <span class="truncate pr-2">{{ item.name }}</span>
                                            <IconCheckCircle v-if="activeSttModelName === item.id" class="w-4 h-4 text-emerald-500 shrink-0" />
                                        </button>
                                    </div>
                                </div>
                            </div>
                         </DropdownSubmenu>

                         <!-- TTV Model Profile Submenu -->
                         <DropdownSubmenu 
                            v-if="formattedAvailableTtvModels.length > 0" 
                            title="TTV Profile" 
                            icon="video-camera"
                            :status-color="isTtvSelected ? 'green' : 'red'"
                            :status-text="isTtvSelected ? 'Selected' : 'None'"
                         >
                            <div class="p-2 sticky top-0 bg-white dark:bg-gray-800 z-10 border-b dark:border-gray-700">
                                <input type="text" v-model="ttvModelSearchTerm" @click.stop placeholder="Search TTV profiles..." class="input-field-sm w-full">
                            </div>
                            <div class="p-1 grow overflow-y-auto max-h-96">
                                <button 
                                    @click="selectTtvModel(null)" 
                                    class="menu-item-button" 
                                    :class="{'!bg-gray-100 dark:!bg-gray-700 font-bold': !activeTtvModelName}"
                                >
                                    <span class="truncate">None (No TTV Profile)</span>
                                    <span v-if="!activeTtvModelName" class="text-[9px] font-black uppercase text-gray-400">Active</span>
                                </button>
                                <div v-for="group in filteredAvailableTtvModels" :key="group.label">
                                    <h4 class="px-2 py-1.5 text-[10px] font-black uppercase tracking-wider text-gray-400 dark:text-gray-500">{{ group.label }}</h4>
                                    <div v-for="item in group.items" :key="item.id" class="flex items-center group/model">
                                        <button 
                                            @click="selectTtvModel(item.id)" 
                                            class="menu-item-button grow !justify-between" 
                                            :class="{'!bg-blue-50/70 dark:!bg-blue-900/30 !text-blue-600 dark:!text-blue-300 font-bold': activeTtvModelName === item.id}"
                                        >
                                            <span class="truncate pr-2">{{ item.name }}</span>
                                            <IconCheckCircle v-if="activeTtvModelName === item.id" class="w-4 h-4 text-emerald-500 shrink-0" />
                                        </button>
                                    </div>
                                </div>
                            </div>
                         </DropdownSubmenu>

                         <!-- TTM Model Profile Submenu -->
                         <DropdownSubmenu 
                            v-if="formattedAvailableTtmModels.length > 0" 
                            title="TTM Profile" 
                            :status-color="isTtmSelected ? 'green' : 'red'"
                            :status-text="isTtmSelected ? 'Selected' : 'None'"
                         >
                            <div class="p-2 sticky top-0 bg-white dark:bg-gray-800 z-10 border-b dark:border-gray-700">
                                <input type="text" v-model="ttmModelSearchTerm" @click.stop placeholder="Search TTM profiles..." class="input-field-sm w-full">
                            </div>
                            <div class="p-1 grow overflow-y-auto max-h-96">
                                <button 
                                    @click="selectTtmModel(null)" 
                                    class="menu-item-button" 
                                    :class="{'!bg-gray-100 dark:!bg-gray-700 font-bold': !activeTtmModelName}"
                                >
                                    <span class="truncate">None (No TTM Profile)</span>
                                    <span v-if="!activeTtmModelName" class="text-[9px] font-black uppercase text-gray-400">Active</span>
                                </button>
                                <div v-for="group in filteredAvailableTtmModels" :key="group.label">
                                    <h4 class="px-2 py-1.5 text-[10px] font-black uppercase tracking-wider text-gray-400 dark:text-gray-500">{{ group.label }}</h4>
                                    <div v-for="item in group.items" :key="item.id" class="flex items-center group/model">
                                        <button 
                                            @click="selectTtmModel(item.id)" 
                                            class="menu-item-button grow !justify-between" 
                                            :class="{'!bg-blue-50/70 dark:!bg-blue-900/30 !text-blue-600 dark:!text-blue-300 font-bold': activeTtmModelName === item.id}"
                                        >
                                            <span class="truncate pr-2">{{ item.name }}</span>
                                            <IconCheckCircle v-if="activeTtmModelName === item.id" class="w-4 h-4 text-emerald-500 shrink-0" />
                                        </button>
                                    </div>
                                </div>
                            </div>
                         </DropdownSubmenu>

                         <!-- Personality Submenu -->
                         <DropdownSubmenu 
                            title="Personality" 
                            icon="user-circle"
                            :status-color="isPersonalitySelected ? 'green' : 'red'"
                            :status-text="selectedPersonalityLabel"
                         >
                            <div class="flex flex-col sticky top-0 bg-white dark:bg-gray-800 z-10 border-b dark:border-gray-700">
                                <router-link to="/personality-studio" @click="isMenuOpen = false" class="flex items-center gap-3 py-2.5 px-4 hover:bg-orange-50 dark:hover:bg-orange-900/20 text-orange-600 transition-colors border-b dark:border-gray-700">
                                    <IconPencil class="w-4 h-4" />
                                    <span class="text-xs font-bold uppercase tracking-wider">Personality Studio</span>
                                </router-link>
                                <div class="p-2">
                                    <input type="text" v-model="personalitySearchTerm" @click.stop placeholder="Search..." class="input-field-sm w-full">
                                </div>
                            </div>
                            <div class="p-1 grow overflow-y-auto max-h-96">
                                <div v-for="group in filteredAvailablePersonalities" :key="group.label">
                                     <h4 class="px-2 py-1.5 text-[10px] font-black uppercase tracking-wider text-gray-400 dark:text-gray-500">{{ group.label }}</h4>
                                     <div v-for="item in group.items" :key="item.scope + '|' + item.handbag_name" class="relative group/p">
                                        <button 
                                            @click="selectPersonalityHandbag(item)" 
                                            :disabled="item.scope === 'shared'"
                                            class="menu-item-button w-full disabled:opacity-50 disabled:cursor-not-allowed" 
                                            :class="{'!bg-blue-50/70 dark:!bg-blue-900/30 !text-blue-600 dark:!text-blue-300 font-bold': activePersona?.handbag_name === item.handbag_name && activePersona?.scope === item.scope}"
                                        >
                                            <div class="flex items-center gap-2 truncate">
                                                <div class="w-5 h-5 rounded overflow-hidden shrink-0 border border-gray-200 dark:border-gray-600 bg-gray-100 dark:bg-gray-700 flex items-center justify-center">
                                                    <img v-if="item.icon_base64 || item.icon" :src="item.icon_base64 || item.icon" class="w-full h-full object-cover" :alt="item.name" />
                                                    <IconUserCircle v-else class="w-4 h-4 text-gray-400" />
                                                </div>
                                                <span class="truncate">{{ item.name }}</span>
                                            </div>
                                            <IconCheckCircle v-if="activePersona?.handbag_name === item.handbag_name && activePersona?.scope === item.scope" class="w-4 h-4 text-emerald-500 shrink-0" />
                                        </button>
                                    </div>
                                </div>
                            </div>
                         </DropdownSubmenu>
                            <!-- End locked profile-rows wrapper -->
                         </div>
                     </div>
                </Transition>
             </Teleport>
        </div>

        <div class="h-6 w-px bg-gray-200 dark:border-gray-700 hidden sm:block"></div>
    </div>

    <!-- Center: Dynamic Portal -->
    <div class="flex-1 flex justify-center min-w-0 px-2 lg:px-6 h-full relative">
        <div id="global-header-title-target" class="w-full flex justify-center items-center h-full pointer-events-auto z-20"></div>
        <div v-if="pageTitle" class="absolute pointer-events-none flex items-center gap-2 text-gray-600 dark:text-gray-300 font-semibold truncate">
            <component v-if="pageTitleIcon" :is="pageTitleIcon" class="w-5 h-5 opacity-70" />
            <span>{{ pageTitle }}</span>
        </div>
    </div>

    <!-- Right: Tools & Theme -->
    <div class="flex items-center gap-1 sm:gap-2 shrink-0">
        <div id="global-header-actions-target" class="flex items-center gap-1 mr-1 sm:mr-3"></div>

        <!-- Copy Full Discussion as Markdown -->
        <button 
            v-if="showCopyDiscussionButton" 
            @click="handleCopyDiscussion" 
            class="p-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 text-gray-500 hover:text-blue-600 dark:text-gray-400 dark:hover:text-blue-400 transition-colors flex items-center gap-1.5"
            title="Copy entire discussion as Markdown to clipboard"
        >
            <IconCopy class="w-4 h-4" />
            <span class="text-xs font-bold hidden xl:inline">Copy MD</span>
        </button>

        <!-- Fork & Compress Discussion -->
        <button 
            v-if="showForkCompressButton" 
            @click="handleForkCompress" 
            class="p-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 text-gray-500 hover:text-blue-600 dark:text-gray-400 dark:hover:text-blue-400 transition-colors flex items-center gap-1.5"
            title="Create compressed copy with summary only"
        >
            <IconScissors class="w-4 h-4" />
            <span class="text-xs font-bold hidden xl:inline">Compress</span>
        </button>

        <div class="h-6 w-px bg-gray-200 dark:border-gray-700 mx-1 hidden sm:block"></div>

        <TasksManagerButton />
        
        <NotificationBell v-if="user" />
        
        <ThemeSelector />
        
        <button v-if="showDataZoneButton" @click="uiStore.toggleDataZone()" 
            class="p-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors relative" 
            :class="{'text-primary bg-blue-50 dark:bg-blue-900/20': isDataZoneVisible, 'text-gray-500': !isDataZoneVisible}"
            title="Context Explorer"
        >
            <IconDataZone class="w-5 h-5" />
        </button>
        
        <button v-if="user && user.chat_active" @click="uiStore.toggleChatSidebar()" class="p-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 text-gray-500 relative transition-colors">
            <IconMessage class="w-5 h-5" />
            <span v-if="unreadDmCount > 0" class="absolute top-1.5 right-1.5 w-2.5 h-2.5 bg-red-500 rounded-full ring-2 ring-white dark:ring-gray-800"></span>
        </button>

        <UserInfo />
    </div>
  </header>
</template>

<style scoped>
@reference "tailwindcss";
@reference "../../assets/css/main.css";
.menu-item { @apply w-full text-left px-4 py-2.5 text-sm transition-colors hover:bg-gray-100 dark:hover:bg-gray-700 cursor-pointer flex items-center; }
.menu-item-button { @apply w-full text-left p-2 rounded-md hover:bg-gray-100 dark:hover:bg-gray-700 flex items-center justify-between gap-2 text-sm text-gray-700 dark:text-gray-200; }
.menu-item-button.selected { @apply bg-blue-50 dark:bg-blue-900/30 text-primary font-medium; }
</style>
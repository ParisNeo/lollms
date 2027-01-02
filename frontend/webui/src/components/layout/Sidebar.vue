<!-- frontend/webui/src/components/layout/Sidebar.vue -->
<script setup>
import { computed, ref, onMounted, onUnmounted, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';
import { useAuthStore } from '../../stores/auth';
import { useDataStore } from '../../stores/data';
import { useImageStore } from '../../stores/images';
import { useStudiosStore } from '../../stores/studios';
import DiscussionList from './DiscussionList.vue';
import StudioTabBar from './StudioTabBar.vue';
import VideoProjectList from './VideoProjectList.vue';
import PersonalityList from './PersonalityList.vue';
import VoicesStudioList from './VoicesStudioList.vue';
import ComicProjectList from './ComicProjectList.vue';
import CharacterProjectList from './CharacterProjectList.vue';
import AppsProjectList from './AppsProjectList.vue';
import SocialSidebarNav from './SocialSidebarNav.vue';

import logoDefault from '../../assets/logo.png';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconHome from '../../assets/icons/IconHome.vue';
import IconSettings from '../../assets/icons/IconSettings.vue';
import IconMenu from '../../assets/icons/IconMenu.vue';
import IconSquares2x2 from '../../assets/icons/IconSquares2x2.vue';
import IconBookOpen from '../../assets/icons/IconBookOpen.vue';
import IconFileText from '../../assets/icons/IconFileText.vue';
import IconServer from '../../assets/icons/IconServer.vue';
import IconDatabase from '../../assets/icons/IconDatabase.vue';
import IconShare from '../../assets/icons/IconShare.vue';

import IconPhoto from '../../assets/icons/IconPhoto.vue';
import IconUser from '../../assets/icons/IconUser.vue';
import IconUserCircle from '../../assets/icons/IconUserCircle.vue';
import IconChatBubbleLeftRight from '../../assets/icons/IconChatBubbleLeftRight.vue';
import IconMusicalNote from '../../assets/icons/IconMusicalNote.vue';
import IconVideoCamera from '../../assets/icons/IconVideoCamera.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconCode from '../../assets/icons/IconCode.vue';

const hasActiveVectorizers = computed(() => Array.isArray(dataStore.availableVectorizers) && dataStore.availableVectorizers.length > 0);

const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();
const authStore = useAuthStore();
const dataStore = useDataStore();
const imageStore = useImageStore();
const studiosStore = useStudiosStore();
const route = useRoute();
const router = useRouter();

// Studios deactivated globally by the administrator must vanish from the dock.
function studioEnabled(id) {
    return studiosStore.isEnabled(id);
}

const user = computed(() => authStore.user);
const isAdmin = computed(() => !!authStore.isAdmin);
const isSidebarOpen = computed(() => uiStore.isSidebarOpen);
const isSidebarPinned = computed(() => uiStore.isSidebarPinned);
const logoSrc = computed(() => authStore.welcome_logo_url || logoDefault);

const isTtsConfigured = computed(() => !!user.value?.tts_binding_model_name || (Array.isArray(dataStore.availableTtsModels) && dataStore.availableTtsModels.length > 0));
const isSttConfigured = computed(() => !!user.value?.stt_binding_model_name || (Array.isArray(dataStore.availableSttModels) && dataStore.availableSttModels.length > 0));
// Voices Studio hosts TTS synthesis, voice cloning, STT transcription AND
// audio-to-audio translation — so it must appear when EITHER a TTS or an STT
// engine is configured (the view renders the modes each engine supports).
const isVoicesStudioAvailable = computed(() => isTtsConfigured.value || isSttConfigured.value);
const isImageStudioAvailable = computed(() => !!user.value?.tti_binding_model_name || (Array.isArray(dataStore.availableTtiModels) && dataStore.availableTtiModels.length > 0));
const isMusicStudioAvailable = computed(() => !!user.value?.ttm_binding_model_name || (Array.isArray(dataStore.availableTtmModels) && dataStore.availableTtmModels.length > 0));

const activityTimeout = ref(null);
const sidebarRef = ref(null);

async function goToFeed() {
    uiStore.setMainView('feed');
    if (route.path !== '/') {
        await router.push('/');
    }
}

const resetActivityTimer = () => {
    clearTimeout(activityTimeout.value);
    if (isSidebarOpen.value && !isSidebarPinned.value) {
        activityTimeout.value = setTimeout(() => {
            uiStore.closeSidebar();
        }, 30000);
    }
};

watch([isSidebarOpen, isSidebarPinned], ([isOpen, isPinned]) => {
    if (isOpen && !isPinned) {
        resetActivityTimer();
    } else {
        clearTimeout(activityTimeout.value);
    }
});

/**
 * True when `path` designates the studio the user is currently in.
 * `/` is handled separately because it would prefix-match every route.
 */
function isSameStudioPath(path) {
    if (path === '/') return route.path === '/';
    return route.path === path || route.path.startsWith(`${path}/`);
}

/**
 * Clicking the icon of the studio you are ALREADY on must reveal that studio's
 * list. A `router-link` pointing at the current route aborts navigation, so
 * without this the click is a silent no-op and the rail stays collapsed.
 * Links to a *different* studio are left alone: the route watcher below opens
 * the sidebar once navigation actually happens.
 */
function handleDockClick(event) {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;

    const link = event.target.closest('a[href]');
    if (!link || link.target === '_blank') return;

    const href = link.getAttribute('href');
    if (!href) return;

    let resolvedPath;
    try {
        resolvedPath = router.resolve(href).path;
    } catch {
        return;
    }

    if (!isSameStudioPath(resolvedPath)) return;

    event.preventDefault();
    uiStore.openSidebar();
    resetActivityTimer();
}

const STUDIO_ROUTES = [
    '/notes-studio', '/skills-studio', '/artefacts-studio', 
    '/personality-studio', '/flow-studio', '/voices-studio', 
    '/music-studio', '/image-studio', '/comic-studio', '/character-studio', '/video-studio',
    '/apps-studio', '/notebooks', '/notebook-studio', '/datastores',
    // Social studio surfaces: opening them must reveal the social menu.
    '/friends', '/messages', '/explore', '/notifications', '/bookmarks'
];

watch(() => route.path, (newPath) => {
    const isStudio = STUDIO_ROUTES.some(prefix => newPath.startsWith(prefix));
    if (isStudio && !isSidebarOpen.value) {
        uiStore.openSidebar();
        resetActivityTimer();
    }
});

onMounted(() => {
    const sidebarElement = sidebarRef.value;
    if (sidebarElement) {
        sidebarElement.addEventListener('mousemove', resetActivityTimer);
        sidebarElement.addEventListener('mousedown', resetActivityTimer);
        sidebarElement.addEventListener('wheel', resetActivityTimer, { passive: true });
        sidebarElement.addEventListener('touchstart', resetActivityTimer, { passive: true });
        sidebarElement.addEventListener('touchmove', resetActivityTimer, { passive: true });
        sidebarElement.addEventListener('scroll', resetActivityTimer, { passive: true });
        sidebarElement.addEventListener('keydown', resetActivityTimer);
    }
    resetActivityTimer();
});

onUnmounted(() => {
    const sidebarElement = sidebarRef.value;
    if (sidebarElement) {
        sidebarElement.removeEventListener('mousemove', resetActivityTimer);
        sidebarElement.removeEventListener('mousedown', resetActivityTimer);
        sidebarElement.removeEventListener('wheel', resetActivityTimer);
        sidebarElement.removeEventListener('touchstart', resetActivityTimer);
        sidebarElement.removeEventListener('touchmove', resetActivityTimer);
        sidebarElement.removeEventListener('scroll', resetActivityTimer);
        sidebarElement.removeEventListener('keydown', resetActivityTimer);
    }
    clearTimeout(activityTimeout.value);
});

const currentContext = computed(() => {
    const path = route.path;
    if (path.startsWith('/voices-studio')) return 'voices';
    if (path.startsWith('/comic-studio')) return 'comic';
    if (path.startsWith('/character-studio')) return 'character';
    if (path.startsWith('/apps-studio')) return 'apps';
    if (path.startsWith('/notebooks') || path.startsWith('/notebook-studio')) return 'notebooks';
    if (path.startsWith('/datastores')) return 'data';
    if (path.startsWith('/flow-studio')) return 'flows';
    if (path.startsWith('/image-studio')) return 'images';
    if (path.startsWith('/music-studio')) return 'music';
    if (path.startsWith('/video-studio')) return 'video';
    if (path.startsWith('/personality-studio')) return 'personality';
    // Dedicated social routes always use the social menu.
    if (
        path.startsWith('/explore') ||
        path.startsWith('/notifications') ||
        path.startsWith('/bookmarks') ||
        path.startsWith('/hashtag') ||
        path.startsWith('/posts') ||
        path.startsWith('/u/') ||
        path.startsWith('/profile') ||
        path.startsWith('/friends') ||
        path.startsWith('/messages')
    ) return 'social';
    // '/' hosts BOTH the chat and the feed (toggled by uiStore.mainView):
    // pick the matching sidebar panel so chat keeps its discussion list.
    if (path === '/') return uiStore.mainView === 'feed' ? 'social' : 'chat';
    return 'chat';
});

const plusButtonTitle = computed(() => {
    switch (currentContext.value) {
        case 'notebooks': return 'New Notebook';
        case 'data': return 'New Data Store';
        case 'flows': return 'New Workflow';
        case 'images': return 'New Album';
        case 'music': return 'New Song';
        case 'video': return 'New Video Project';
        case 'personality': return 'New Personality';
        case 'character': return 'New Character';
        case 'apps': return 'New App';
        default: return 'New Discussion';
    }
});

/**
 * Opens the new-app wizard. The wizard lives in AppsWorkspace, which listens
 * for the `lollms:new-app` window event; navigating first gives a freshly
 * mounted workspace its listener before the event fires.
 */
async function openNewApp() {
    if (route.path !== '/apps-studio') {
        await router.push('/apps-studio');
        setTimeout(() => window.dispatchEvent(new CustomEvent('lollms:new-app')), 120);
    } else {
        window.dispatchEvent(new CustomEvent('lollms:new-app'));
    }
}

async function handlePlusClick() {
    switch (currentContext.value) {
        case 'notebooks':
            uiStore.openModal('notebookWizard');
            break;
        case 'data':
            if (route.path !== '/datastores') await router.push('/datastores');
            setTimeout(() => window.dispatchEvent(new CustomEvent('lollms:open-new-datastore')), 100);
            break;
        case 'flows':
            uiStore.openModal('flowWizard');
            break;
        case 'images':
            const { confirmed, value } = await uiStore.showConfirmation({
                title: 'New Album',
                message: 'Enter a name for your new album:',
                confirmText: 'Create',
                inputType: 'text',
                inputPlaceholder: 'Album Name'
            });
            if (confirmed && value) {
                await imageStore.createAlbum(value);
            }
            break;
        case 'video':
            if (route.path !== '/video-studio') {
                await router.push('/video-studio');
                // Give the studio's onMounted time to wire its listener before firing.
                setTimeout(() => window.dispatchEvent(new CustomEvent('lollms:new-video-project')), 120);
            } else {
                window.dispatchEvent(new CustomEvent('lollms:new-video-project'));
            }
            break;
        case 'personality':
            await router.push({ name: 'PersonalityStudio', query: { create: '1' } });
            break;
        case 'character':
            if (route.path !== '/character-studio') await router.push('/character-studio');
            setTimeout(() => window.dispatchEvent(new CustomEvent('lollms:new-character')), 120);
            break;
        case 'comic':
            if (route.path !== '/comic-studio') await router.push('/comic-studio');
            setTimeout(() => window.dispatchEvent(new CustomEvent('lollms:new-comic')), 120);
            break;
        case 'apps':
            openNewApp();
            break;
        case 'chat':
        default:
            discussionsStore.createNewDiscussion();
            break;
    }
}

</script>

<template>
  <aside ref="sidebarRef" class="shrink-0 flex flex-col h-full bg-bg-card border-r border-border-main transition-all duration-300 ease-in-out" 
         :class="isSidebarOpen ? 'w-80' : 'w-16'">
    
    <!-- Main Content Area -->
    <div class="flex-1 min-h-0">
      <!-- Expanded Content: studio-context panels replace the discussion list
           so each studio owns the "list" surface inside the global sidebar. -->
      <template v-if="isSidebarOpen">
        <div class="flex flex-col h-full">
          <!-- Shared studio-selection header: visible in EVERY context (chat,
               feed/social and all studios) so the user can always switch. -->
          <StudioTabBar class="shrink-0" />
          <div class="flex-1 min-h-0">
            <SocialSidebarNav v-if="currentContext === 'social'" class="h-full" />
            <VideoProjectList v-else-if="currentContext === 'video'" class="h-full" />
            <PersonalityList v-else-if="currentContext === 'personality'" class="h-full" />
            <VoicesStudioList v-else-if="currentContext === 'voices'" class="h-full" />
            <ComicProjectList v-else-if="currentContext === 'comic'" class="h-full" />
            <CharacterProjectList v-else-if="currentContext === 'character'" class="h-full" />
            <AppsProjectList
                v-else-if="currentContext === 'apps'"
                class="h-full"
                @open-new="openNewApp"
            />
            <DiscussionList v-else class="h-full" />
          </div>
        </div>
      </template>

      <!-- Collapsed Content -->
      <div v-else class="h-full flex flex-col items-center py-3 space-y-2.5">
        <!-- Quick Actions (Master toggle resides in Global Header) -->
        <button 
          @click="handlePlusClick" 
          class="w-10 h-10 flex items-center justify-center bg-blue-600 text-white rounded-xl shadow-xs hover:bg-blue-700 transition-all active:scale-95" 
          :title="plusButtonTitle"
        >
          <IconPlus class="w-5 h-5" />
        </button>

        <button 
          @click="goToFeed" 
          class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
          title="Feed"
        >
          <IconHome class="w-5 h-5 text-slate-500 dark:text-gray-400" />
        </button>

        <button 
          @click="uiStore.openSidebar();" 
          class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
          title="Artefacts"
        >
          <IconFileText class="w-5 h-5 text-blue-500" />
        </button>

        <!-- Sovereign Studio Dock (Collapsed). `capture` runs before
             router-link's own handler, so re-clicking the active studio opens
             the panel instead of being swallowed as a duplicate navigation. -->
        <div
          class="w-full flex flex-col items-center py-2 gap-1.5 border-t border-b border-gray-150 dark:border-gray-800 overflow-y-auto custom-scrollbar"
          @click.capture="handleDockClick"
        >
            <span class="text-[8px] font-black tracking-widest text-gray-400 select-none uppercase mb-1">Studios</span>

            <router-link
              to="/"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Chat Studio"
              active-class="bg-blue-100/50 text-blue-600 dark:bg-blue-900/20"
              @click="uiStore.setMainView('chat')"
            >
                <IconChatBubbleLeftRight class="w-5 h-5 text-blue-600" />
            </router-link>

            <router-link
              v-if="studioEnabled('notes')"
              to="/notes-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Notes Studio"
              active-class="bg-amber-100/50 text-amber-600 dark:bg-amber-900/20"
            >
                <IconPencil class="w-5 h-5 text-amber-500" />
            </router-link>

            <router-link
              v-if="studioEnabled('skills')"
              to="/skills-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Skills Studio"
              active-class="bg-teal-100/50 text-teal-600 dark:bg-teal-900/20"
            >
                <IconSparkles class="w-5 h-5 text-teal-500" />
            </router-link>

            <router-link
              v-if="studioEnabled('artefacts')"
              to="/artefacts-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Artefacts Studio"
              active-class="bg-blue-100/50 text-blue-600 dark:bg-blue-900/20"
            >
                <IconFileText class="w-5 h-5 text-blue-500" />
            </router-link>

            <router-link
              v-if="studioEnabled('notebooks')"
              to="/notebooks"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Notebook Studio"
              active-class="bg-purple-100/50 text-purple-600 dark:bg-purple-900/20"
            >
                <IconServer class="w-5 h-5 text-purple-500" />
            </router-link>

            <router-link
              v-if="hasActiveVectorizers && studioEnabled('data')"
              to="/datastores"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Data Studio"
              active-class="bg-green-100/50 text-green-600 dark:bg-green-900/20"
            >
                <IconDatabase class="w-5 h-5 text-green-500" />
            </router-link>

            <router-link
              v-if="studioEnabled('flows')"
              to="/flow-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Flow Studio"
              active-class="bg-cyan-100/50 text-cyan-600 dark:bg-cyan-900/20"
            >
                <IconShare class="w-5 h-5 text-cyan-500" />
            </router-link>

            <router-link
              v-if="isImageStudioAvailable && studioEnabled('images')"
              to="/image-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Image Studio"
              active-class="bg-pink-100/50 text-pink-600 dark:bg-pink-900/20"
            >
                <IconPhoto class="w-5 h-5 text-pink-500" />
            </router-link>

            <router-link
              v-if="isImageStudioAvailable && studioEnabled('characters')"
              to="/character-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Character Studio"
              active-class="bg-purple-100/50 text-purple-600 dark:bg-purple-900/20"
            >
                <IconUserCircle class="w-5 h-5 text-purple-500" />
            </router-link>

            <router-link
              v-if="isImageStudioAvailable && studioEnabled('comics')"
              to="/comic-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Comic Book Studio"
              active-class="bg-indigo-100/50 text-indigo-600 dark:bg-indigo-900/20"
            >
                <IconBookOpen class="w-5 h-5 text-indigo-500" />
            </router-link>

            <router-link
              v-if="isMusicStudioAvailable && studioEnabled('music')"
              to="/music-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Music Studio (MiniMax Music 3)"
              active-class="bg-amber-100/50 text-amber-600 dark:bg-amber-900/20"
            >
                <IconMusicalNote class="w-5 h-5 text-amber-500" />
            </router-link>

            <router-link
              v-if="studioEnabled('video')"
              to="/video-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Video Studio"
              active-class="bg-red-100/50 text-red-600 dark:bg-red-900/20"
            >
                <IconVideoCamera class="w-5 h-5 text-red-500" />
            </router-link>

            <router-link
              v-if="isVoicesStudioAvailable && studioEnabled('voices')"
              to="/voices-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Voices Studio"
              active-class="bg-blue-100/50 text-blue-600 dark:bg-blue-900/20"
            >
                <svg xmlns="http://www.w3.org/2000/svg" class="w-5 h-5 text-blue-500" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" />
                </svg>
            </router-link>

            <router-link
              v-if="studioEnabled('apps')"
              to="/apps-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Apps Studio"
              active-class="bg-emerald-100/50 text-emerald-600 dark:bg-emerald-900/20"
            >
                <IconCode class="w-5 h-5 text-emerald-500" />
            </router-link>

            <router-link
              v-if="studioEnabled('personalities')"
              to="/personality-studio"
              class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
              title="Personality Studio"
              active-class="bg-amber-100/50 text-amber-600 dark:bg-amber-900/20"
            >
                <IconUser class="w-5 h-5 text-amber-500" />
            </router-link>
        </div>

        <router-link
          v-if="studioEnabled('news')"
          to="/news"
          class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
          title="News"
          active-class="bg-gray-100 text-slate-800"
        >
            <IconFileText class="w-5 h-5 text-slate-500 dark:text-gray-400" />
        </router-link>

        <router-link 
          to="/help" 
          class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
          title="Help"
          active-class="bg-gray-100 text-slate-800"
        >
          <IconBookOpen class="w-5 h-5 text-slate-500 dark:text-gray-400" />
        </router-link>

        <router-link
          v-if="isAdmin"
          :to="{ name: 'Admin', query: { section: 'studios_controller' } }"
          class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors"
          title="Studios Controller"
          active-class="bg-blue-100/50 text-blue-600 dark:bg-blue-900/20"
        >
          <IconSquares2x2 class="w-5 h-5 text-blue-500" />
        </router-link>

        <router-link 
          to="/settings" 
          class="w-10 h-10 flex items-center justify-center rounded-lg hover:bg-slate-100 dark:hover:bg-gray-700 transition-colors" 
          title="Settings"
          active-class="bg-gray-100 text-slate-800"
        >
          <IconSettings class="w-5 h-5 text-slate-500 dark:text-gray-400" />
        </router-link>
      </div>
    </div>
  </aside>
</template>
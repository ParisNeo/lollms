
<template>
    <div class="p-2.5 border-b border-slate-200 dark:border-gray-700 shrink-0">
        <!-- Studio Tab Switcher (shared across every studio context) -->
        <div class="flex space-x-1 bg-slate-100 dark:bg-gray-800 p-1 rounded-lg overflow-x-auto custom-scrollbar pb-1">
            <button
                v-if="studioEnabled('chat')"
                @click="handleTabClick('chat')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'chat' ? 'bg-white dark:bg-gray-700 text-blue-600 dark:text-blue-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Chats"
            >
                <IconMessage class="w-3.5 h-3.5 mb-0.5" />
                <span>CHAT</span>
            </button>
            <button
                v-if="user && studioEnabled('feed')"
                @click="handleTabClick('feed')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'feed' ? 'bg-white dark:bg-gray-700 text-blue-600 dark:text-blue-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Feed"
            >
                <IconHome class="w-3.5 h-3.5 mb-0.5" />
                <span>FEED</span>
            </button>
            <button
                v-if="studioEnabled('news')"
                @click="handleTabClick('news')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'news' ? 'bg-white dark:bg-gray-700 text-blue-600 dark:text-blue-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Articles & News"
            >
                <IconFileText class="w-3.5 h-3.5 mb-0.5" />
                <span>NEWS</span>
            </button>
            <button
                v-if="studioEnabled('notes')"
                @click="handleTabClick('notes')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'notes' ? 'bg-white dark:bg-gray-700 text-blue-600 dark:text-blue-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Notes"
            >
                <IconPencil class="w-3.5 h-3.5 mb-0.5" />
                <span>NOTE</span>
            </button>
            <button
                v-if="studioEnabled('skills')"
                @click="handleTabClick('skills')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'skills' ? 'bg-white dark:bg-gray-700 text-teal-600 dark:text-teal-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Skills"
            >
                <IconSparkles class="w-3.5 h-3.5 mb-0.5" />
                <span>SKILL</span>
            </button>
            <button
                v-if="studioEnabled('artefacts')"
                @click="handleTabClick('artefacts')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'artefacts' ? 'bg-white dark:bg-gray-700 text-blue-600 dark:text-blue-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Artefacts"
            >
                <IconFileText class="w-3.5 h-3.5 mb-0.5" />
                <span>ART</span>
            </button>
            <button
                v-if="studioEnabled('personalities')"
                @click="handleTabClick('personalities')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'personalities' ? 'bg-white dark:bg-gray-900/50 text-amber-600 dark:text-amber-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Personality Studio"
            >
                <IconUser class="w-3.5 h-3.5 mb-0.5" />
                <span>PERS</span>
            </button>
            <button
                v-if="isImageStudioAvailable && studioEnabled('images')"
                @click="handleTabClick('images')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'images' ? 'bg-white dark:bg-gray-900/50 text-pink-600 dark:text-pink-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Image Studio"
            >
                <IconPhoto class="w-3.5 h-3.5 mb-0.5" />
                <span>IMG</span>
            </button>
            <button
                v-if="isMusicStudioAvailable && studioEnabled('music')"
                @click="handleTabClick('music')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'music' ? 'bg-white dark:bg-gray-900/50 text-amber-600 dark:text-amber-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Music Studio"
            >
                <IconMusicalNote class="w-3.5 h-3.5 mb-0.5" />
                <span>MUSIC</span>
            </button>
            <button
                v-if="isVideoStudioAvailable && studioEnabled('video')"
                @click="handleTabClick('video')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'video' ? 'bg-white dark:bg-gray-900/50 text-red-600 dark:text-red-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Video Studio"
            >
                <IconVideoCamera class="w-3.5 h-3.5 mb-0.5" />
                <span>VIDEO</span>
            </button>
            <button
                v-if="studioEnabled('notebooks')"
                @click="handleTabClick('notebooks')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'notebooks' ? 'bg-white dark:bg-gray-900/50 text-purple-600 dark:text-purple-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Notebooks"
            >
                <IconServer class="w-3.5 h-3.5 mb-0.5" />
                <span>BOOK</span>
            </button>
            <button
                v-if="hasActiveVectorizers && studioEnabled('data')"
                @click="handleTabClick('data')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'data' ? 'bg-white dark:bg-gray-900/50 text-green-600 dark:text-green-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Data Stores"
            >
                <IconDatabase class="w-3.5 h-3.5 mb-0.5" />
                <span>DATA</span>
            </button>
            <button
                v-if="studioEnabled('flows')"
                @click="handleTabClick('flows')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'flows' ? 'bg-white dark:bg-gray-900/50 text-cyan-600 dark:text-cyan-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Workflows"
            >
                <IconShare class="w-3.5 h-3.5 mb-0.5" />
                <span>FLOW</span>
            </button>
            <button
                v-if="isImageStudioAvailable && studioEnabled('characters')"
                @click="handleTabClick('characters')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'characters' ? 'bg-white dark:bg-gray-900/50 text-purple-600 dark:text-purple-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Character Studio"
            >
                <IconUserCircle class="w-3.5 h-3.5 mb-0.5" />
                <span>CHAR</span>
            </button>
            <button
                v-if="isImageStudioAvailable && studioEnabled('comics')"
                @click="handleTabClick('comics')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'comics' ? 'bg-white dark:bg-gray-900/50 text-indigo-600 dark:text-indigo-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Comic Book Studio"
            >
                <IconBookOpen class="w-3.5 h-3.5 mb-0.5" />
                <span>COMIC</span>
            </button>
            <button
                v-if="isVoicesStudioAvailable && studioEnabled('voices')"
                @click="handleTabClick('voices')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'voices' ? 'bg-white dark:bg-gray-900/50 text-blue-600 dark:text-blue-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Voices Studio"
            >
                <IconMicrophone class="w-3.5 h-3.5 mb-0.5" />
                <span>VOICE</span>
            </button>
            <button
                v-if="studioEnabled('apps')"
                @click="handleTabClick('apps')"
                class="flex-1 py-1.5 px-2 text-[9px] font-bold rounded-md transition-colors flex flex-col items-center justify-center min-w-[50px]"
                :class="activeTab === 'apps' ? 'bg-white dark:bg-gray-900/50 text-emerald-600 dark:text-emerald-400 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                title="Apps Studio"
            >
                <IconCode class="w-3.5 h-3.5 mb-0.5" />
                <span>APPS</span>
            </button>
        </div>
    </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { storeToRefs } from 'pinia';

import { useAuthStore } from '../../stores/auth';
import { useDataStore } from '../../stores/data';
import { useUiStore } from '../../stores/ui';
import { useImageStore } from '../../stores/images';
import { useStudiosStore } from '../../stores/studios';

import IconMessage from '../../assets/icons/IconMessage.vue';
import IconHome from '../../assets/icons/IconHome.vue';
import IconFileText from '../../assets/icons/IconFileText.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconUser from '../../assets/icons/IconUser.vue';
import IconPhoto from '../../assets/icons/IconPhoto.vue';
import IconMusicalNote from '../../assets/icons/IconMusicalNote.vue';
import IconVideoCamera from '../../assets/icons/IconVideoCamera.vue';
import IconServer from '../../assets/icons/IconServer.vue';
import IconDatabase from '../../assets/icons/IconDatabase.vue';
import IconShare from '../../assets/icons/IconShare.vue';
import IconUserCircle from '../../assets/icons/IconUserCircle.vue';
import IconBookOpen from '../../assets/icons/IconBookOpen.vue';
import IconMicrophone from '../../assets/icons/IconMicrophone.vue';
import IconCode from '../../assets/icons/IconCode.vue';

const route = useRoute();
const router = useRouter();

const authStore = useAuthStore();
const dataStore = useDataStore();
const uiStore = useUiStore();
const imageStore = useImageStore();
const studiosStore = useStudiosStore();

// A studio deactivated by the administrator must disappear from every surface.
function studioEnabled(id) {
    return studiosStore.isEnabled(id);
}

const { user } = storeToRefs(authStore);
const { availableVectorizers, availableTtiModels, availableTtsModels, availableTtmModels } = storeToRefs(dataStore);

const hasActiveVectorizers = computed(() => Array.isArray(availableVectorizers.value) && availableVectorizers.value.length > 0);
const isTtsConfigured = computed(() => !!user.value?.tts_binding_model_name || (Array.isArray(availableTtsModels.value) && availableTtsModels.value.length > 0));
const isVoicesStudioAvailable = computed(() => isTtsConfigured.value);
const isImageStudioAvailable = computed(() => !!user.value?.tti_binding_model_name || (Array.isArray(availableTtiModels.value) && availableTtiModels.value.length > 0));
const isMusicStudioAvailable = computed(() => !!user.value?.ttm_binding_model_name || (Array.isArray(availableTtmModels.value) && availableTtmModels.value.length > 0));
const isVideoStudioAvailable = computed(() => true);

const activeTab = ref('chat');

function handleTabClick(tab) {
    activeTab.value = tab;
    if (tab === 'feed') {
        uiStore.setMainView('feed');
        if (route.path !== '/') router.push('/');
    } else if (tab === 'news') {
        if (!route.path.startsWith('/news')) router.push('/news');
    } else if (tab === 'notes') {
        if (!route.path.startsWith('/notes')) router.push('/notes-studio');
    } else if (tab === 'skills') {
        if (!route.path.startsWith('/skills')) router.push('/skills-studio');
    } else if (tab === 'artefacts') {
        if (!route.path.startsWith('/artefacts')) router.push('/artefacts-studio');
    } else if (tab === 'chat') {
        if (route.path !== '/') router.push('/');
        uiStore.setMainView('chat');
    } else if (tab === 'personalities') {
        if (!route.path.startsWith('/personality-studio')) router.push('/personality-studio');
    } else if (tab === 'notebooks') {
        if (!route.path.startsWith('/notebooks') && !route.path.startsWith('/notebook-studio')) router.push('/notebooks');
    } else if (tab === 'data') {
        if (!route.path.startsWith('/datastores')) router.push('/datastores');
    } else if (tab === 'flows') {
        if (!route.path.startsWith('/flow-studio')) router.push('/flow-studio');
    } else if (tab === 'images') {
        if (!route.path.startsWith('/image-studio')) router.push('/image-studio');
        imageStore.fetchAlbums();
        imageStore.fetchImages();
    } else if (tab === 'music') {
        if (!route.path.startsWith('/music-studio')) router.push('/music-studio');
    } else if (tab === 'video') {
        if (!route.path.startsWith('/video-studio')) router.push('/video-studio');
    } else if (tab === 'characters') {
        if (!route.path.startsWith('/character-studio')) router.push('/character-studio');
    } else if (tab === 'comics') {
        if (!route.path.startsWith('/comic-studio')) router.push('/comic-studio');
    } else if (tab === 'voices') {
        if (!route.path.startsWith('/voices-studio')) router.push('/voices-studio');
    } else if (tab === 'apps') {
        if (!route.path.startsWith('/apps-studio')) router.push('/apps-studio');
    }
}

// Keep the highlighted tab in sync with the current route.
function syncTabFromRoute(path) {
    if (
        path.startsWith('/profile') ||
        path.startsWith('/explore') ||
        path.startsWith('/notifications') ||
        path.startsWith('/bookmarks') ||
        path.startsWith('/hashtag') ||
        path.startsWith('/posts') ||
        path.startsWith('/u/') ||
        path.startsWith('/friends') ||
        path.startsWith('/messages')
    ) {
        activeTab.value = 'feed';
    } else if (path.startsWith('/news')) {
        activeTab.value = 'news';
    } else if (path.startsWith('/notes')) {
        activeTab.value = 'notes';
    } else if (path.startsWith('/skills')) {
        activeTab.value = 'skills';
    } else if (path.startsWith('/artefacts')) {
        activeTab.value = 'artefacts';
    } else if (path.startsWith('/personality-studio')) {
        activeTab.value = 'personalities';
    } else if (path.startsWith('/flow-studio')) {
        activeTab.value = 'flows';
    } else if (path.startsWith('/notebooks') || path.startsWith('/notebook-studio')) {
        activeTab.value = 'notebooks';
    } else if (path.startsWith('/datastores')) {
        activeTab.value = 'data';
    } else if (path.startsWith('/image-studio')) {
        activeTab.value = 'images';
    } else if (path.startsWith('/music-studio')) {
        activeTab.value = 'music';
    } else if (path.startsWith('/video-studio')) {
        activeTab.value = 'video';
    } else if (path.startsWith('/character-studio')) {
        activeTab.value = 'characters';
    } else if (path.startsWith('/comic-studio')) {
        activeTab.value = 'comics';
    } else if (path.startsWith('/voices-studio')) {
        activeTab.value = 'voices';
    } else if (path.startsWith('/apps-studio')) {
        activeTab.value = 'apps';
    } else if (path === '/' || path.startsWith('/chat')) {
        activeTab.value = uiStore.mainView === 'feed' ? 'feed' : 'chat';
    }
}

watch(() => route.path, (path) => syncTabFromRoute(path), { immediate: true });

watch(() => uiStore.mainView, (view) => {
    if (route.path === '/') {
        activeTab.value = view === 'feed' ? 'feed' : 'chat';
    }
});
</script>

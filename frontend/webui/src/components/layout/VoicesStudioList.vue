
<!-- frontend/webui/src/components/layout/VoicesStudioList.vue -->
<script setup>
import { computed, onMounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useRouter } from 'vue-router';
import { useVoicesStore } from '../../stores/voices';
import { useAuthStore } from '../../stores/auth';
import { useUiStore } from '../../stores/ui';
import { useDataStore } from '../../stores/data';
import { useDiscussionsStore } from '../../stores/discussions';

import IconMicrophone from '../../assets/icons/IconMicrophone.vue';
import IconSpeakerWave from '../../assets/icons/IconSpeakerWave.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconDocumentText from '../../assets/icons/IconDocumentText.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

// The one and only content surface of the global sidebar while the user is
// inside the Voices Studio. It mirrors every other studio list (Video Studio's
// VideoProjectList, Notes' NoteList, etc.): a mode switcher at the top, then
// the item list for the active sub-app. All state is shared with
// VoicesStudioView through the voices store so the sidebar and the workbench
// never disagree about the selected mode or project.
const voicesStore = useVoicesStore();
const authStore = useAuthStore();
const uiStore = useUiStore();
const dataStore = useDataStore();
const discussionsStore = useDiscussionsStore();
const router = useRouter();

const { voices, isLoading, voiceProjects, isLoadingProjects, studioMode, activeVoiceProjectId } = storeToRefs(voicesStore);
const { user } = storeToRefs(authStore);

const isTtsActive = computed(() => !!user.value?.tts_binding_model_name);
const isSttActive = computed(() => !!user.value?.stt_binding_model_name);
const canTranslate = computed(() => isTtsActive.value && isSttActive.value);

// Only these modes are project-based; their project list renders here.
const PROJECT_KINDS = { meeting: 'meeting', visualizer: 'visualizer' };
const projectKind = computed(() => PROJECT_KINDS[studioMode.value] || null);
const modeProjects = computed(() => {
    const kind = projectKind.value;
    if (!kind) return [];
    return (voiceProjects.value || []).filter(p => p && p.kind === kind);
});
const projectLabel = computed(() => (projectKind.value === 'meeting' ? 'Meeting Projects' : 'Voice Projects'));
const showsVoiceProfiles = computed(() => isTtsActive.value
    && ['generator', 'library', 'translation'].includes(studioMode.value));

function setMode(mode) {
    studioMode.value = mode;
    if (!PROJECT_KINDS[mode]) {
        voicesStore.activeVoiceProjectId = null;
    }
}

async function createVoiceProject() {
    const kind = projectKind.value;
    if (!kind) return;
    const title = (window.prompt(
        `Name this ${kind === 'meeting' ? 'meeting' : 'voice'} project:`,
        kind === 'meeting' ? 'New Meeting' : 'New Visualizer'
    ) || '').trim();
    if (!title) return;
    try {
        const project = await voicesStore.createVoiceProject(title, kind);
        if (project?.id) {
            await selectVoiceProject(project.id);
            uiStore.addNotification(`Created project "${title}".`, 'success');
        }
    } catch (e) {
        console.warn('Could not create the voice project:', e);
    }
}

async function selectVoiceProject(projectId) {
    if (activeVoiceProjectId.value === projectId) return;
    voicesStore.activeVoiceProjectId = projectId;
    try {
        await discussionsStore.selectDiscussion(projectId);
    } catch (e) {
        console.warn('Could not load the project workspace:', e);
    }
}

async function deleteVoiceProject(project) {
    if (!project) return;
    const confirmed = await uiStore.showConfirmation({
        title: `Delete project "${project.title}"?`,
        message: 'This permanently deletes the project with its transcript, audio, and generated files.',
        confirmText: 'Delete',
        danger: true
    });
    if (!confirmed?.confirmed && confirmed !== true) return;
    try {
        await voicesStore.deleteVoiceProject(project.id);
    } catch (e) {
        console.warn('Failed to delete voice project:', e);
    }
    if (activeVoiceProjectId.value === project.id) {
        voicesStore.activeVoiceProjectId = null;
    }
}

function selectVoiceProfile(voiceId) {
    studioMode.value = 'library';
    router.push({ path: '/voices-studio', query: { voiceId } });
}

function requestNewVoiceProfile() {
    studioMode.value = 'library';
    // The studio view owns the creation form; it listens for this event.
    window.dispatchEvent(new CustomEvent('lollms:new-voice-profile'));
}

async function setActiveVoice(voiceId) {
    try {
        await voicesStore.setActiveVoice(voiceId);
    } catch (_) { /* notification already surfaced by the store */ }
}

onMounted(() => {
    if (voices.value.length === 0) voicesStore.fetchVoices();
    if (voiceProjects.value.length === 0) voicesStore.fetchVoiceProjects();
    dataStore.fetchAvailableTtsModels();
    dataStore.fetchAvailableSttModels();
});
</script>

<template>
  <div class="h-full flex flex-col min-h-0">
    <!-- Mode switcher -->
    <div class="p-2 border-b border-border-main shrink-0">
      <div class="p-1 bg-gray-100 dark:bg-gray-800 rounded-xl flex flex-col gap-1">
        <button
          v-if="isTtsActive"
          @click="setMode('generator')"
          class="py-2 px-3 text-xs font-bold rounded-lg transition-all flex items-center gap-2"
          :class="studioMode === 'generator' ? 'bg-white dark:bg-gray-700 text-blue-600 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
        >
          <IconSpeakerWave class="w-4 h-4 text-blue-500" />
          <span>TTS Speech Studio</span>
        </button>
        <button
          v-if="isTtsActive"
          @click="setMode('library')"
          class="py-2 px-3 text-xs font-bold rounded-lg transition-all flex items-center gap-2"
          :class="studioMode === 'library' ? 'bg-white dark:bg-gray-700 text-blue-600 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
        >
          <span>🎙️</span>
          <span>Voice Profiles ({{ voices.length }})</span>
        </button>
        <button
          v-if="isSttActive"
          @click="setMode('stt')"
          class="py-2 px-3 text-xs font-bold rounded-lg transition-all flex items-center gap-2"
          :class="studioMode === 'stt' ? 'bg-white dark:bg-gray-700 text-blue-600 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
        >
          <IconMicrophone class="w-4 h-4 text-teal-500" />
          <span>STT Transcribe</span>
        </button>
        <button
          v-if="isSttActive"
          @click="setMode('meeting')"
          class="py-2 px-3 text-xs font-bold rounded-lg transition-all flex items-center gap-2"
          :class="studioMode === 'meeting' ? 'bg-white dark:bg-gray-700 text-amber-600 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
        >
          <IconDocumentText class="w-4 h-4 text-amber-500" />
          <span>Meeting Memo</span>
        </button>
        <button
          v-if="isSttActive"
          @click="setMode('visualizer')"
          class="py-2 px-3 text-xs font-bold rounded-lg transition-all flex items-center gap-2"
          :class="studioMode === 'visualizer' ? 'bg-white dark:bg-gray-700 text-indigo-600 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
        >
          <IconSparkles class="w-4 h-4 text-indigo-500" />
          <span>Text Visualizer</span>
        </button>
        <button
          v-if="canTranslate"
          @click="setMode('translation')"
          class="py-2 px-3 text-xs font-bold rounded-lg transition-all flex items-center gap-2"
          :class="studioMode === 'translation' ? 'bg-white dark:bg-gray-700 text-purple-600 shadow-sm' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
        >
          <IconSparkles class="w-4 h-4 text-purple-500" />
          <span>Audio-to-Audio</span>
        </button>
      </div>
    </div>

    <!-- Project list (Meeting Memo / Text Visualizer) -->
    <div v-if="projectKind" class="grow flex flex-col min-h-0">
      <div class="p-3 border-b border-border-main flex items-center justify-between shrink-0">
        <div>
          <p class="text-[10px] font-black uppercase tracking-widest text-gray-400">{{ projectLabel }}</p>
          <p class="text-xs text-gray-500">
            {{ modeProjects.length }} {{ modeProjects.length === 1 ? 'project' : 'projects' }}
          </p>
        </div>
        <button
          @click="createVoiceProject"
          class="p-1.5 text-indigo-500 hover:bg-indigo-50 dark:hover:bg-indigo-900/30 rounded-md transition-colors"
          :title="`New ${projectKind === 'meeting' ? 'meeting' : 'voice'} project`"
        >
          <IconPlus class="w-4 h-4" />
        </button>
      </div>

      <div class="grow overflow-y-auto p-2 space-y-1 custom-scrollbar">
        <div v-if="isLoadingProjects" class="p-4 flex flex-col items-center justify-center gap-2 text-[11px] text-gray-400">
          <IconAnimateSpin class="w-5 h-5 animate-spin text-indigo-500" />
          <span class="italic">Loading projects…</span>
        </div>
        <div v-else-if="modeProjects.length === 0" class="p-4 text-center text-xs text-gray-400">
          <IconFolder class="w-8 h-8 mx-auto mb-2 opacity-30" />
          No {{ projectKind === 'meeting' ? 'meeting' : 'voice' }} projects yet.<br />
          Click <strong>+</strong> to start.
        </div>
        <div
          v-for="project in modeProjects"
          :key="project.id"
          @click="selectVoiceProject(project.id)"
          class="group w-full text-left p-2.5 rounded-xl transition-colors border cursor-pointer flex items-center justify-between gap-2"
          :class="activeVoiceProjectId === project.id
            ? 'bg-indigo-50 dark:bg-indigo-900/30 border-indigo-200 dark:border-indigo-800'
            : 'border-transparent hover:bg-gray-100 dark:hover:bg-gray-800'"
        >
          <div class="flex items-center gap-2 min-w-0">
            <IconFolder class="w-4 h-4 shrink-0 text-indigo-500" />
            <span class="truncate text-xs font-medium text-gray-800 dark:text-gray-200">{{ project.title }}</span>
          </div>
          <button
            @click.stop="deleteVoiceProject(project)"
            class="p-1 text-gray-400 hover:text-red-500 opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
            title="Delete"
          >
            <IconTrash class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>

    <!-- Voice profiles list (TTS modes) -->
    <div v-else-if="showsVoiceProfiles" class="grow flex flex-col min-h-0">
      <div class="p-3 border-b border-border-main flex items-center justify-between shrink-0">
        <div>
          <p class="text-[10px] font-black uppercase tracking-widest text-gray-400">Voice Profiles</p>
          <p class="text-xs text-gray-500">{{ voices.length }} {{ voices.length === 1 ? 'voice' : 'voices' }}</p>
        </div>
        <button
          @click="requestNewVoiceProfile"
          class="p-1.5 text-blue-500 hover:bg-blue-50 dark:hover:bg-blue-900/30 rounded-md transition-colors"
          title="New Voice Profile"
        >
          <IconPlus class="w-4 h-4" />
        </button>
      </div>

      <div class="grow overflow-y-auto p-2 space-y-1 custom-scrollbar">
        <div v-if="isLoading" class="p-4 text-center text-xs text-gray-400">Loading voices…</div>
        <div v-else-if="voices.length === 0" class="p-4 text-center text-xs text-gray-400">
          <span class="text-2xl block mb-2">🎙️</span>
          No custom voices saved.
        </div>
        <div
          v-for="voice in voices"
          :key="voice.id"
          @click="selectVoiceProfile(voice.id)"
          class="group w-full text-left p-2.5 rounded-xl transition-colors border cursor-pointer flex items-center justify-between gap-2"
          :class="studioMode === 'library'
            ? 'border-transparent hover:bg-gray-100 dark:hover:bg-gray-800'
            : 'border-transparent hover:bg-gray-100 dark:hover:bg-gray-800'"
        >
          <div class="flex items-center gap-2 min-w-0">
            <span class="shrink-0">🎙️</span>
            <span class="truncate text-xs font-medium text-gray-800 dark:text-gray-200">{{ voice.alias }}</span>
          </div>
          <button
            @click.stop="setActiveVoice(voice.id)"
            class="px-1.5 py-0.5 text-[9px] font-black uppercase rounded-md transition-colors shrink-0"
            :class="user && user.active_voice_id === voice.id
              ? 'bg-emerald-500 text-white shadow-xs'
              : 'text-gray-400 hover:text-emerald-600 bg-gray-100 dark:bg-gray-800'"
            title="Set as global active speech voice"
          >
            {{ user && user.active_voice_id === voice.id ? 'Active' : 'Set' }}
          </button>
        </div>
      </div>
    </div>

    <!-- STT-only informational helper (no list to show) -->
    <div v-else class="grow flex items-center justify-center p-4 text-center text-xs text-gray-400 italic">
      <span v-if="studioMode === 'stt'">Record or upload audio in the studio to transcribe it.</span>
    </div>
  </div>
</template>
</｜DSML｜ parameter>
</｜DSML｜ invoke>
</｜DSML｜ calls>


<!-- frontend/webui/src/components/layout/CharacterProjectList.vue -->
<script setup>
import { computed, onMounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useRouter } from 'vue-router';
import { useCharacterStore } from '../../stores/character';
import { useUiStore } from '../../stores/ui';

import IconPlus from '../../assets/icons/IconPlus.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

// Content surface of the global sidebar while the user is inside the Character
// Studio. Mirrors ComicProjectList so every studio presents its folders the same way.
const characterStore = useCharacterStore();
const uiStore = useUiStore();
const router = useRouter();

const { projects, isLoadingProjects, activeProjectId } = storeToRefs(characterStore);

const projectCount = computed(() => projects.value.length);

async function createProject() {
    const { confirmed, value } = await uiStore.showConfirmation({
        title: 'New Character',
        message: 'Name your character folder:',
        confirmText: 'Create',
        inputType: 'text',
        inputPlaceholder: 'Character Name',
    });
    if (!confirmed) return;
    const title = (value || '').trim() || 'New Character';
    try {
        const project = await characterStore.createProject(title);
        if (project?.id) {
            selectProject(project.id);
            uiStore.addNotification(`Created "${project.title || project.name}".`, 'success');
        }
    } catch (e) {
        console.warn('Could not create the character folder:', e);
    }
}

function selectProject(projectId) {
    characterStore.activeProjectId = projectId;
    if (router.currentRoute.value.path !== '/character-studio') {
        router.push('/character-studio');
    }
}

async function deleteProject(project) {
    if (!project) return;
    const confirmed = await uiStore.showConfirmation({
        title: `Delete "${project.title}"?`,
        message: 'This permanently deletes the character folder and its generated assets.',
        confirmText: 'Delete',
        danger: true,
    });
    if (!confirmed) return;
    try {
        await characterStore.deleteProject(project.id);
    } catch (e) {
        console.warn('Failed to delete character folder:', e);
    }
}

onMounted(() => {
    if (projects.value.length === 0) characterStore.fetchProjects();
});
</script>

<template>
  <div class="h-full flex flex-col min-h-0">
    <div class="p-3 border-b border-border-main flex items-center justify-between shrink-0">
      <div>
        <p class="text-[10px] font-black uppercase tracking-widest text-gray-400">Characters</p>
        <p class="text-xs text-gray-500">{{ projectCount }} {{ projectCount === 1 ? 'folder' : 'folders' }}</p>
      </div>
      <button
        @click="createProject"
        class="p-1.5 text-purple-500 hover:bg-purple-50 dark:hover:bg-purple-900/30 rounded-md transition-colors"
        title="New Character"
      >
        <IconPlus class="w-4 h-4" />
      </button>
    </div>

    <div class="grow overflow-y-auto p-2 space-y-1 custom-scrollbar">
      <div v-if="isLoadingProjects" class="p-4 flex flex-col items-center justify-center gap-2 text-[11px] text-gray-400">
        <IconAnimateSpin class="w-5 h-5 animate-spin text-purple-500" />
        <span class="italic">Loading folders…</span>
      </div>
      <div v-else-if="projectCount === 0" class="p-4 text-center text-xs text-gray-400">
        <IconFolder class="w-8 h-8 mx-auto mb-2 opacity-30" />
        No characters yet.<br />
        Click <strong>+</strong> to create your first character.
      </div>
      <div
        v-for="project in projects"
        :key="project.id"
        @click="selectProject(project.id)"
        class="group w-full text-left p-2.5 rounded-xl transition-colors border cursor-pointer flex items-center justify-between gap-2"
        :class="activeProjectId === project.id
          ? 'bg-purple-50 dark:bg-purple-900/30 border-purple-200 dark:border-purple-800'
          : 'border-transparent hover:bg-gray-100 dark:hover:bg-gray-800'"
      >
        <div class="flex items-center gap-2 min-w-0">
          <IconFolder class="w-4 h-4 shrink-0 text-purple-500" />
          <div class="min-w-0">
            <p class="truncate text-xs font-medium text-gray-800 dark:text-gray-200">{{ project.title }}</p>
            <p class="text-[9px] text-gray-400">{{ project.asset_count || 0 }} asset{{ (project.asset_count || 0) === 1 ? '' : 's' }}</p>
          </div>
        </div>
        <button
          @click.stop="deleteProject(project)"
          class="p-1 text-gray-400 hover:text-red-500 opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
          title="Delete"
        >
          <IconTrash class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  </div>
</template>

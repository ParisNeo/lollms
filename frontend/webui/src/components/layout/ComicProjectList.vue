
<!-- frontend/webui/src/components/layout/ComicProjectList.vue -->
<script setup>
import { computed, onMounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useRouter } from 'vue-router';
import { useComicStore } from '../../stores/comic';
import { useUiStore } from '../../stores/ui';
import { useDiscussionsStore } from '../../stores/discussions';

import IconPlus from '../../assets/icons/IconPlus.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

// Content surface of the global sidebar while the user is inside the Comic Book
// Studio. It lists the user's comic-book projects (tagged discussions) and owns
// project selection, mirroring VoicesStudioList / VideoProjectList so every
// studio presents its items the same way.
const comicStore = useComicStore();
const uiStore = useUiStore();
const discussionsStore = useDiscussionsStore();
const router = useRouter();

const { projects, isLoadingProjects, activeProjectId } = storeToRefs(comicStore);

const projectCount = computed(() => projects.value.length);

async function createProject() {
    const { confirmed, value } = await uiStore.showConfirmation({
        title: 'New Comic Book',
        message: 'Name your comic-book project:',
        confirmText: 'Create',
        inputType: 'text',
        inputPlaceholder: 'Comic Book Title',
    });
    const title = (value || '').trim() || 'Comic Book';
    if (!confirmed) return;
    try {
        const project = await comicStore.createProject(title);
        if (project?.id) {
            await selectProject(project.id);
            uiStore.addNotification(`Created "${project.title}".`, 'success');
        }
    } catch (e) {
        console.warn('Could not create the comic project:', e);
    }
}

async function selectProject(projectId) {
    comicStore.activeProjectId = projectId;
    if (router.currentRoute.value.path !== '/comic-studio') {
        await router.push('/comic-studio');
    }
    try {
        await discussionsStore.selectDiscussion(projectId);
    } catch (e) {
        console.warn('Could not open the comic project workspace:', e);
    }
}

async function deleteProject(project) {
    if (!project) return;
    const confirmed = await uiStore.showConfirmation({
        title: `Delete "${project.title}"?`,
        message: 'This permanently deletes the comic project with its pages and characters.',
        confirmText: 'Delete',
        danger: true,
    });
    if (!confirmed) return;
    try {
        await comicStore.deleteProject(project.id);
    } catch (e) {
        console.warn('Failed to delete comic project:', e);
    }
}

onMounted(() => {
    if (projects.value.length === 0) comicStore.fetchProjects();
});
</script>

<template>
  <div class="h-full flex flex-col min-h-0">
    <div class="p-3 border-b border-border-main flex items-center justify-between shrink-0">
      <div>
        <p class="text-[10px] font-black uppercase tracking-widest text-gray-400">Comic Projects</p>
        <p class="text-xs text-gray-500">{{ projectCount }} {{ projectCount === 1 ? 'project' : 'projects' }}</p>
      </div>
      <button
        @click="createProject"
        class="p-1.5 text-indigo-500 hover:bg-indigo-50 dark:hover:bg-indigo-900/30 rounded-md transition-colors"
        title="New Comic Book"
      >
        <IconPlus class="w-4 h-4" />
      </button>
    </div>

    <div class="grow overflow-y-auto p-2 space-y-1 custom-scrollbar">
      <div v-if="isLoadingProjects" class="p-4 flex flex-col items-center justify-center gap-2 text-[11px] text-gray-400">
        <IconAnimateSpin class="w-5 h-5 animate-spin text-indigo-500" />
        <span class="italic">Loading projects…</span>
      </div>
      <div v-else-if="projectCount === 0" class="p-4 text-center text-xs text-gray-400">
        <IconFolder class="w-8 h-8 mx-auto mb-2 opacity-30" />
        No comic projects yet.<br />
        Click <strong>+</strong> to start your first book.
      </div>
      <div
        v-for="project in projects"
        :key="project.id"
        @click="selectProject(project.id)"
        class="group w-full text-left p-2.5 rounded-xl transition-colors border cursor-pointer flex items-center justify-between gap-2"
        :class="activeProjectId === project.id
          ? 'bg-indigo-50 dark:bg-indigo-900/30 border-indigo-200 dark:border-indigo-800'
          : 'border-transparent hover:bg-gray-100 dark:hover:bg-gray-800'"
      >
        <div class="flex items-center gap-2 min-w-0">
          <IconFolder class="w-4 h-4 shrink-0 text-indigo-500" />
          <span class="truncate text-xs font-medium text-gray-800 dark:text-gray-200">{{ project.title }}</span>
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

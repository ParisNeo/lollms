
<template>
    <div class="h-full flex flex-col bg-gray-50 dark:bg-gray-950 overflow-hidden">
        <ComicWorkspace />
    </div>
</template>

<script setup>
import { onMounted } from 'vue';
import { useUiStore } from '../stores/ui';
import { useComicStore } from '../stores/comic';
import ComicWorkspace from '../components/studio/ComicWorkspace.vue';

const uiStore = useUiStore();
const comicStore = useComicStore();

onMounted(() => {
    uiStore.setPageTitle({ title: 'Comic Book Studio', icon: null });
    if (comicStore.projects.length === 0) comicStore.fetchProjects();
});
</script>

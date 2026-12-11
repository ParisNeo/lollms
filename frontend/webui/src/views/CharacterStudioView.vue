
<template>
    <div class="h-full flex flex-col bg-gray-50 dark:bg-gray-950 overflow-hidden">
        <CharacterWorkspace @request-edit="openInEditor" />
    </div>
</template>

<script setup>
import { onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { useUiStore } from '../stores/ui';
import { useCharacterStore } from '../stores/character';
import CharacterWorkspace from '../components/studio/CharacterWorkspace.vue';

const router = useRouter();
const uiStore = useUiStore();
const characterStore = useCharacterStore();

// "Edit" on an asset opens it in the full Image Studio layer editor (same
// entry point every other studio uses — the editor is a dedicated route).
function openInEditor(imageId) {
    if (!imageId) return;
    router.push({ name: 'ImageEditor', params: { id: imageId } });
}

onMounted(() => {
    uiStore.setPageTitle({ title: 'Character Studio', icon: null });
    if (characterStore.projects.length === 0) characterStore.fetchProjects();
});
</script>


<template>
    <div class="h-full flex flex-col bg-gray-50 dark:bg-gray-950 overflow-hidden">
        <AppsWorkspace />
    </div>
</template>

<script setup>
import { onMounted } from 'vue';
import { useUiStore } from '../stores/ui';
import { useAppsStore } from '../stores/apps';
import AppsWorkspace from '../components/studio/AppsWorkspace.vue';

const uiStore = useUiStore();
const appsStore = useAppsStore();

onMounted(() => {
    uiStore.setPageTitle({ title: 'Apps Studio', icon: null });
    if (appsStore.apps.length === 0) appsStore.fetchApps();
});
</script>

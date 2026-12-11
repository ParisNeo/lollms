
<!-- frontend/webui/src/components/layout/AppsProjectList.vue -->
<script setup>
/**
 * App project list shown in the global sidebar while the Apps Studio is open.
 *
 * Each row is a full project: open it, rename it, fork it (duplicate), or delete
 * it. Zoo apps are grouped separately and get no delete because they belong to
 * the installation rather than to the viewer — but they CAN be duplicated,
 * which is how a user turns a read-only app into an editable copy.
 */
import { computed, onMounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useRouter } from 'vue-router';
import { useAppsStore } from '../../stores/apps';
import { useUiStore } from '../../stores/ui';

import IconPlus from '../../assets/icons/IconPlus.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconCode from '../../assets/icons/IconCode.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconCopy from '../../assets/icons/IconCopy.vue';

const appsStore = useAppsStore();
const uiStore = useUiStore();
const router = useRouter();

const { apps, isLoadingApps, activeAppId } = storeToRefs(appsStore);

const myApps = computed(() => apps.value.filter(a => a.source !== 'zoo'));
const zooApps = computed(() => apps.value.filter(a => a.source === 'zoo'));

async function createApp() {
    const { confirmed, value } = await uiStore.showConfirmation({
        title: 'New App',
        message: 'Name your app:',
        confirmText: 'Create',
        inputType: 'text',
        inputPlaceholder: 'My App',
    });
    if (!confirmed) return;
    const title = (value || '').trim() || 'My App';
    try {
        const app = await appsStore.createApp(title);
        if (app?.id) {
            selectApp(app.id);
            uiStore.addNotification(`Created "${app.title || title}".`, 'success');
        }
    } catch (e) {
        // The store already surfaced the failure.
    }
}

function selectApp(appId) {
    appsStore.activeAppId = appId;
    if (router.currentRoute.value.path !== '/apps-studio') {
        router.push('/apps-studio');
    }
}

async function renameApp(app) {
    if (!app) return;
    const { confirmed, value } = await uiStore.showConfirmation({
        title: 'Rename app',
        message: 'New name:',
        confirmText: 'Rename',
        inputType: 'text',
        inputPlaceholder: app.title,
    });
    if (!confirmed) return;
    const title = (value || '').trim();
    if (!title || title === app.title) return;
    try {
        await appsStore.renameApp(app.id, title);
    } catch (e) {
        // The store already surfaced the failure.
    }
}

async function duplicateApp(app) {
    if (!app) return;
    try {
        const copy = await appsStore.duplicateApp(app.id);
        if (copy?.id) selectApp(copy.id);
    } catch (e) {
        // The store already surfaced the failure.
    }
}

async function deleteApp(app) {
    if (!app) return;
    const confirmed = await uiStore.showConfirmation({
        title: `Delete "${app.title}"?`,
        message: 'This permanently deletes the app project, its files and its chat history.',
        confirmText: 'Delete',
        danger: true,
    });
    if (!confirmed) return;
    try {
        await appsStore.deleteApp(app.id);
    } catch (e) {
        // The store already surfaced the failure.
    }
}

onMounted(() => {
    if (apps.value.length === 0) appsStore.fetchApps();
});
</script>

<template>
  <div class="h-full flex flex-col min-h-0">
    <div class="p-3 border-b border-border-main flex items-center justify-between shrink-0">
      <div>
        <p class="text-[10px] font-black uppercase tracking-widest text-gray-400">Apps</p>
        <p class="text-xs text-gray-500">{{ apps.length }} {{ apps.length === 1 ? 'app' : 'apps' }}</p>
      </div>
      <button
        @click="createApp"
        class="p-1.5 text-blue-500 hover:bg-blue-50 dark:hover:bg-blue-900/30 rounded-md transition-colors"
        title="New App"
      >
        <IconPlus class="w-4 h-4" />
      </button>
    </div>

    <div class="grow overflow-y-auto p-2 space-y-1 custom-scrollbar">
      <div v-if="isLoadingApps" class="p-4 flex flex-col items-center justify-center gap-2 text-[11px] text-gray-400">
        <IconAnimateSpin class="w-5 h-5 animate-spin text-blue-500" />
        <span class="italic">Loading apps…</span>
      </div>
      <div v-else-if="apps.length === 0" class="p-4 text-center text-xs text-gray-400">
        <IconCode class="w-8 h-8 mx-auto mb-2 opacity-30" />
        No apps yet.<br />
        Click <strong>+</strong> to build your first app.
      </div>

      <template v-else>
        <!-- My apps: full CRUD -->
        <div
          v-for="app in myApps"
          :key="app.id"
          @click="selectApp(app.id)"
          class="group w-full text-left p-2.5 rounded-xl transition-colors border cursor-pointer flex items-center justify-between gap-1.5"
          :class="activeAppId === app.id
            ? 'bg-blue-50 dark:bg-blue-900/30 border-blue-200 dark:border-blue-800'
            : 'border-transparent hover:bg-gray-100 dark:hover:bg-gray-800'"
        >
          <div class="flex items-center gap-2 min-w-0">
            <IconCode class="w-4 h-4 shrink-0 text-blue-500" />
            <div class="min-w-0">
              <p class="truncate text-xs font-medium text-gray-800 dark:text-gray-200">{{ app.title }}</p>
              <p class="text-[9px] text-gray-400 font-mono truncate">/{{ app.slug }}/</p>
            </div>
          </div>
          <div class="flex items-center gap-0.5 shrink-0 opacity-0 group-hover:opacity-100 transition-opacity">
            <button
              @click.stop="renameApp(app)"
              class="p-1 text-gray-400 hover:text-blue-500"
              title="Rename"
            >
              <IconPencil class="w-3.5 h-3.5" />
            </button>
            <button
              @click.stop="duplicateApp(app)"
              class="p-1 text-gray-400 hover:text-emerald-500"
              title="Duplicate"
            >
              <IconCopy class="w-3.5 h-3.5" />
            </button>
            <button
              @click.stop="deleteApp(app)"
              class="p-1 text-gray-400 hover:text-red-500"
              title="Delete"
            >
              <IconTrash class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        <!-- Admin-installed zoo apps: usable + forkable, never deletable -->
        <template v-if="zooApps.length">
          <p class="px-2 pt-2 pb-1 text-[9px] font-black uppercase tracking-widest text-gray-400">
            From the Apps Zoo
          </p>
          <div
            v-for="app in zooApps"
            :key="app.id"
            @click="selectApp(app.id)"
            class="group w-full text-left p-2.5 rounded-xl transition-colors border cursor-pointer flex items-center justify-between gap-1.5"
            :class="activeAppId === app.id
              ? 'bg-amber-50 dark:bg-amber-900/30 border-amber-200 dark:border-amber-800'
              : 'border-transparent hover:bg-gray-100 dark:hover:bg-gray-800'"
          >
            <div class="flex items-center gap-2 min-w-0">
              <IconCode class="w-4 h-4 shrink-0 text-amber-500" />
              <div class="min-w-0">
                <p class="truncate text-xs font-medium text-gray-800 dark:text-gray-200">{{ app.title }}</p>
                <p class="text-[9px] text-gray-400 truncate">
                  {{ app.version ? `v${app.version}` : 'zoo' }} · {{ app.owner }}
                </p>
              </div>
            </div>
            <button
              @click.stop="duplicateApp(app)"
              class="p-1 text-gray-400 hover:text-emerald-500 opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
              title="Duplicate into my apps (editable copy)"
            >
              <IconCopy class="w-3.5 h-3.5" />
            </button>
          </div>
        </template>
      </template>
    </div>
  </div>
</template>
</｜DSML｜ parameter>
</｜DSML｜ invoke>
</｜DSML｜ calls>

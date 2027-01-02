
<script setup>
import { computed, onMounted, ref } from 'vue';
import { useStudiosStore } from '../../stores/studios';
import { useUiStore } from '../../stores/ui';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

const studiosStore = useStudiosStore();
const uiStore = useUiStore();

const pending = ref(new Set());

const catalog = computed(() => studiosStore.catalog || []);
const enabledCount = computed(() => catalog.value.filter((s) => s.enabled).length);
const isLoading = computed(() => studiosStore.loading && !studiosStore.hasLoaded);

async function toggle(studio) {
    if (pending.value.has(studio.id)) return;
    const nextEnabled = !studio.enabled;
    pending.value = new Set(pending.value).add(studio.id);
    try {
        await studiosStore.setStudioEnabled(studio.id, nextEnabled);
        uiStore.addNotification(`${studio.name} ${nextEnabled ? 'activated' : 'deactivated'}.`, 'success');
    } catch (e) {
        console.error('[StudioControllers] toggle failed', e);
        uiStore.addNotification('Could not update the studio. Check your permissions and try again.', 'error');
    } finally {
        const next = new Set(pending.value);
        next.delete(studio.id);
        pending.value = next;
    }
}

onMounted(() => {
    studiosStore.fetchCatalog().catch((e) => {
        console.error('[StudioControllers] fetch failed', e);
        uiStore.addNotification('Could not load the studio catalog.', 'error');
    });
});
</script>

<template>
    <div class="p-2 sm:p-4">
        <header class="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div>
                <h2 class="text-lg font-black flex items-center gap-2 text-gray-900 dark:text-white">
                    <IconSparkles class="w-5 h-5 text-blue-500" />
                    Studios Controller
                </h2>
                <p class="text-xs text-gray-500 dark:text-gray-400">
                    Activate or deactivate each studio for every user. Deactivated studios disappear from the studio dock,
                    the studio tab bar and the account menu.
                </p>
            </div>
            <span class="text-[11px] font-bold px-2.5 py-1 rounded-full bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300">
                {{ enabledCount }} / {{ catalog.length }} enabled
            </span>
        </header>

        <div v-if="isLoading" class="flex items-center gap-2 text-sm text-gray-500 dark:text-gray-400 py-8">
            <IconAnimateSpin class="w-4 h-4" />
            Loading studios…
        </div>

        <div v-else class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            <article
                v-for="studio in catalog"
                :key="studio.id"
                class="rounded-xl border p-4 flex flex-col gap-2 transition-colors"
                :class="studio.enabled
                    ? 'border-emerald-200 dark:border-emerald-800 bg-emerald-50/40 dark:bg-emerald-950/20'
                    : 'border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800/40'"
            >
                <div class="flex items-start justify-between gap-2">
                    <div class="min-w-0">
                        <h3 class="text-sm font-bold text-gray-900 dark:text-white truncate">{{ studio.name }}</h3>
                        <p class="text-[11px] uppercase tracking-wider text-gray-400">{{ studio.category }}</p>
                    </div>
                    <button
                        type="button"
                        role="switch"
                        :aria-checked="studio.enabled"
                        :aria-label="`Toggle ${studio.name}`"
                        :disabled="pending.has(studio.id)"
                        class="relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
                        :class="studio.enabled ? 'bg-emerald-500' : 'bg-gray-300 dark:bg-gray-600'"
                        @click="toggle(studio)"
                    >
                        <span
                            class="inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform"
                            :class="studio.enabled ? 'translate-x-6' : 'translate-x-1'"
                        ></span>
                    </button>
                </div>
                <p class="text-xs text-gray-500 dark:text-gray-400 leading-relaxed">{{ studio.description }}</p>
                <span
                    class="self-start text-[10px] font-black uppercase tracking-wider"
                    :class="studio.enabled ? 'text-emerald-600 dark:text-emerald-400' : 'text-gray-400'"
                >
                    {{ studio.enabled ? 'Active' : 'Deactivated' }}
                </span>
            </article>
        </div>
    </div>
</template>


<!-- frontend/webui/src/components/help/HelpSidebar.vue -->
<!--
  Grouped documentation navigation with a local filter. It is used both as the
  persistent sidebar (desktop) and inside the mobile drawer, so it never owns
  layout decisions itself.
-->
<script setup>
import { computed } from 'vue';
import { helpIcon } from './helpIcons.js';
import IconChevronDown from '../../assets/icons/IconChevronDown.vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';
import IconBookOpen from '../../assets/icons/IconBookOpen.vue';

const props = defineProps({
    groups: { type: Array, default: () => [] },
    activeSlug: { type: String, default: '' },
    filter: { type: String, default: '' },
    collapsedGroups: { type: Object, default: () => ({}) },
});
const emit = defineEmits(['select', 'toggle-group', 'home']);

const filteredGroups = computed(() => {
    const needle = props.filter.trim().toLowerCase();
    if (!needle) return props.groups;

    return props.groups
        .map(group => {
            if (group.title.toLowerCase().includes(needle)) return group;
            const topics = group.topics.filter(topic =>
                topic.title.toLowerCase().includes(needle) ||
                (topic.summary || '').toLowerCase().includes(needle),
            );
            return { ...group, topics };
        })
        .filter(group => group.topics.length > 0);
});

const filtering = computed(() => props.filter.trim().length > 0);

function isCollapsed(group) {
    return !filtering.value && Boolean(props.collapsedGroups[group.id]);
}
</script>

<template>
    <div class="flex flex-col gap-1">
        <button
            type="button"
            @click="emit('home')"
            class="flex items-center gap-2.5 px-3 py-2 rounded-xl text-left transition-colors"
            :class="!activeSlug
                ? 'bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 font-bold'
                : 'text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800'"
        >
            <IconBookOpen class="w-4 h-4 shrink-0" />
            <span class="text-sm font-semibold">Documentation home</span>
        </button>

        <div v-for="group in filteredGroups" :key="group.id" class="mt-3">
            <button
                type="button"
                @click="emit('toggle-group', group.id)"
                class="w-full flex items-center justify-between gap-2 px-3 py-1.5 rounded-lg text-left group"
                :aria-expanded="!isCollapsed(group)"
            >
                <span class="text-[10px] font-black uppercase tracking-[0.2em] text-gray-400 dark:text-gray-500 group-hover:text-gray-600 dark:group-hover:text-gray-300">
                    {{ group.title }}
                </span>
                <component
                    :is="isCollapsed(group) ? IconChevronRight : IconChevronDown"
                    class="w-3 h-3 text-gray-400 shrink-0"
                />
            </button>

            <div v-show="!isCollapsed(group)" class="space-y-0.5 px-1 mt-1">
                <button
                    v-for="topic in group.topics"
                    :key="topic.slug"
                    type="button"
                    @click="emit('select', topic)"
                    class="w-full flex items-start gap-2.5 px-3 py-2 rounded-xl text-left transition-colors border border-transparent"
                    :class="activeSlug === topic.slug
                        ? 'bg-blue-600 text-white shadow-md shadow-blue-500/20'
                        : 'text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800'"
                >
                    <component
                        :is="helpIcon(topic.icon)"
                        class="w-4 h-4 mt-0.5 shrink-0"
                        :class="activeSlug === topic.slug ? 'text-white/90' : 'text-gray-400'"
                    />
                    <span class="min-w-0">
                        <span class="block text-sm font-semibold leading-snug">{{ topic.title }}</span>
                        <span
                            v-if="topic.summary"
                            class="block text-[11px] leading-snug mt-0.5 line-clamp-2"
                            :class="activeSlug === topic.slug ? 'text-white/75' : 'text-gray-400'"
                        >{{ topic.summary }}</span>
                    </span>
                </button>
            </div>
        </div>

        <p
            v-if="filteredGroups.length === 0"
            class="px-3 py-6 text-xs text-gray-400 text-center"
        >No topic matches “{{ filter }}”.</p>
    </div>
</template>

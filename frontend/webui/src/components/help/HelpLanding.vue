
<!-- frontend/webui/src/components/help/HelpLanding.vue -->
<!--
  Documentation home: a search-first hero followed by topic cards grouped by
  section, so a newcomer can pick a path without knowing the file tree.
-->
<script setup>
import { helpIcon, audienceMeta } from './helpIcons.js';
import IconMagnifyingGlass from '../../assets/icons/IconMagnifyingGlass.vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';
import IconClock from '../../assets/icons/IconClock.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';

const props = defineProps({
    groups: { type: Array, default: () => [] },
    query: { type: String, default: '' },
    isAdmin: { type: Boolean, default: false },
});
const emit = defineEmits(['select', 'update:query', 'submit-search']);

const quickLinks = [
    { slug: 'quick-start', label: 'First conversation', hint: 'Sign in, chat, pick a personality' },
    { slug: 'data-stores-rag', label: 'Feed the AI your documents', hint: 'Upload, index, mount' },
    { slug: 'apps-studio-guide', label: 'Build an app by chatting', hint: 'Companion, backend, powers, export' },
    { slug: 'apis-and-keys', label: 'Call the API', hint: 'Create a key, hit /v1' },
];
</script>

<template>
    <div class="max-w-6xl mx-auto px-5 py-10 md:px-10 md:py-14">
        <!-- Hero -->
        <header class="text-center max-w-3xl mx-auto">
            <div class="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-blue-50 dark:bg-blue-900/30 border border-blue-100 dark:border-blue-800 text-blue-700 dark:text-blue-300 text-[11px] font-black uppercase tracking-widest">
                <IconSparkles class="w-3.5 h-3.5" />
                LoLLMs Documentation
            </div>
            <h1 class="mt-5 text-3xl md:text-5xl font-black tracking-tight text-gray-900 dark:text-white">
                How can we help?
            </h1>
            <p class="mt-3 text-base md:text-lg text-gray-500 dark:text-gray-400">
                Guides for chatting, learning from your documents, building studios and running a server.
            </p>

            <form class="mt-7 relative max-w-xl mx-auto" @submit.prevent="emit('submit-search')">
                <div class="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none">
                    <IconMagnifyingGlass class="w-5 h-5 text-gray-400" />
                </div>
                <input
                    :value="query"
                    @input="emit('update:query', $event.target.value)"
                    type="search"
                    placeholder="Search the documentation…  (press /)"
                    aria-label="Search the documentation"
                    class="w-full rounded-2xl border border-border-main bg-bg-card py-3.5 pl-12 pr-24 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
                <button
                    type="submit"
                    class="absolute inset-y-1.5 right-1.5 px-4 rounded-xl bg-blue-600 text-white text-xs font-bold hover:bg-blue-700 transition-colors"
                >Search</button>
            </form>
        </header>

        <!-- Quick links -->
        <section class="mt-12">
            <h2 class="text-[11px] font-black uppercase tracking-[0.2em] text-gray-400 mb-3">Start here</h2>
            <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <button
                    v-for="link in quickLinks"
                    :key="link.slug"
                    type="button"
                    @click="emit('select', { slug: link.slug })"
                    class="text-left p-4 rounded-2xl border border-border-main bg-bg-card hover:border-blue-400 dark:hover:border-blue-600 hover:shadow-md transition-all group"
                >
                    <div class="flex items-center justify-between">
                        <span class="text-sm font-bold text-gray-900 dark:text-white">{{ link.label }}</span>
                        <IconChevronRight class="w-4 h-4 text-gray-300 group-hover:text-blue-500 transition-colors" />
                    </div>
                    <p class="mt-1 text-xs text-gray-500">{{ link.hint }}</p>
                </button>
            </div>
        </section>

        <!-- Grouped catalog -->
        <section v-for="group in groups" :key="group.id" class="mt-12">
            <div class="flex items-end justify-between gap-3 mb-4">
                <div>
                    <h2 class="text-xl font-black tracking-tight text-gray-900 dark:text-white">{{ group.title }}</h2>
                    <p class="text-sm text-gray-500 mt-0.5">{{ group.description }}</p>
                </div>
                <span class="text-[10px] font-black uppercase tracking-widest text-gray-400 shrink-0">
                    {{ group.topics.length }} {{ group.topics.length === 1 ? 'guide' : 'guides' }}
                </span>
            </div>

            <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <button
                    v-for="topic in group.topics"
                    :key="topic.slug"
                    type="button"
                    @click="emit('select', topic)"
                    class="text-left flex flex-col gap-2 p-4 rounded-2xl border border-border-main bg-bg-card hover:border-blue-400 dark:hover:border-blue-600 hover:shadow-md transition-all group"
                >
                    <div class="flex items-start justify-between gap-2">
                        <div class="w-9 h-9 rounded-xl bg-blue-50 dark:bg-blue-900/30 text-blue-600 dark:text-blue-300 flex items-center justify-center border border-blue-100 dark:border-blue-800 shrink-0">
                            <component :is="helpIcon(topic.icon)" class="w-4.5 h-4.5" />
                        </div>
                        <span
                            class="text-[9px] font-black uppercase tracking-wider px-1.5 py-0.5 rounded border shrink-0"
                            :class="audienceMeta(topic.audience).classes"
                        >{{ audienceMeta(topic.audience).label }}</span>
                    </div>
                    <h3 class="text-sm font-bold text-gray-900 dark:text-white group-hover:text-blue-600 dark:group-hover:text-blue-400 transition-colors">
                        {{ topic.title }}
                    </h3>
                    <p class="text-xs text-gray-500 leading-relaxed line-clamp-2 grow">{{ topic.summary }}</p>
                    <div class="flex items-center gap-1.5 text-[10px] text-gray-400 pt-1 border-t border-border-main">
                        <IconClock class="w-3 h-3" />
                        <span>{{ topic.minutes }} min read</span>
                    </div>
                </button>
            </div>
        </section>

        <footer class="mt-16 pt-8 border-t border-border-main flex flex-col sm:flex-row items-center justify-between gap-4 text-[11px] text-gray-400">
            <p>© ParisNeo — LoLLMs documentation</p>
            <div class="flex items-center gap-6">
                <a href="https://github.com/ParisNeo/lollms" target="_blank" rel="noopener noreferrer" class="hover:text-blue-500 transition-colors">GitHub</a>
                <a href="https://discord.gg/Mub9p6XF" target="_blank" rel="noopener noreferrer" class="hover:text-blue-500 transition-colors">Discord</a>
            </div>
        </footer>
    </div>
</template>

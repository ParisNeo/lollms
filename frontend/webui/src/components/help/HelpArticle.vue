
<!-- frontend/webui/src/components/help/HelpArticle.vue -->
<!--
  One documentation topic: breadcrumb, meta, rendered markdown, an "on this
  page" outline with scroll-spy, and previous/next navigation. The outline is
  hidden on narrow screens because the sidebar already carries navigation.
-->
<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import HelpMarkdown from './HelpMarkdown.vue';
import { audienceMeta } from './helpIcons.js';
import IconClock from '../../assets/icons/IconClock.vue';
import IconChevronLeft from '../../assets/icons/IconChevronLeft.vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';
import IconArrowLeft from '../../assets/icons/IconArrowLeft.vue';

const props = defineProps({
    document: { type: Object, required: true },
    initialAnchor: { type: String, default: '' },
});
const emit = defineEmits(['navigate', 'back']);

const scrollRoot = ref(null);
const activeAnchor = ref('');
let scrollFrame = null;
let observedHeadings = [];

const toc = computed(() => (props.document.toc || []).filter(item => item.level === 2));
const audience = computed(() => audienceMeta(props.document.audience));

function scrollToAnchor(anchor) {
    if (!anchor || !scrollRoot.value) return;
    const target = scrollRoot.value.querySelector(`#${CSS.escape(anchor)}`);
    if (target) {
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        activeAnchor.value = anchor;
    }
}

/**
 * Scroll-spy: the active entry is the last heading that has scrolled past a
 * small offset from the top of the article. A scroll listener is used instead
 * of IntersectionObserver so the highlighted entry always matches the section
 * actually being read (an observer reports the heading leaving the top band).
 */
function updateActiveAnchor() {
    if (!scrollRoot.value || observedHeadings.length === 0) return;
    const root = scrollRoot.value;
    const rootTop = root.getBoundingClientRect().top;
    const threshold = rootTop + 120;

    // At the very bottom the last headings never reach the top threshold, so
    // the final section would otherwise never be highlighted.
    const atBottom = root.scrollTop + root.clientHeight >= root.scrollHeight - 4;
    if (atBottom) {
        activeAnchor.value = observedHeadings[observedHeadings.length - 1].id;
        return;
    }

    let current = observedHeadings[0].id;
    for (const heading of observedHeadings) {
        if (heading.getBoundingClientRect().top <= threshold) {
            current = heading.id;
        } else {
            break;
        }
    }
    activeAnchor.value = current;
}

function setupObserver() {
    if (scrollFrame) {
        cancelAnimationFrame(scrollFrame);
        scrollFrame = null;
    }
    if (!scrollRoot.value || toc.value.length === 0) {
        observedHeadings = [];
        return;
    }

    observedHeadings = toc.value
        .map(item => scrollRoot.value.querySelector(`#${CSS.escape(String(item.anchor))}`))
        .filter(Boolean);

    if (scrollRoot.value) {
        scrollRoot.value.removeEventListener('scroll', handleScroll);
        scrollRoot.value.addEventListener('scroll', handleScroll, { passive: true });
    }
    updateActiveAnchor();
}

function handleScroll() {
    if (scrollFrame) return;
    scrollFrame = requestAnimationFrame(() => {
        scrollFrame = null;
        updateActiveAnchor();
    });
}

watch(
    () => props.document.slug,
    () => {
        activeAnchor.value = '';
        // Wait for the rendered markdown before observing its headings, then
        // honour a deep link (`?section=...`) without racing the render.
        setTimeout(() => {
            setupObserver();
            if (props.initialAnchor) scrollToAnchor(props.initialAnchor);
        }, 80);
    },
    { immediate: true },
);

onBeforeUnmount(() => {
    if (scrollFrame) cancelAnimationFrame(scrollFrame);
    scrollRoot.value?.removeEventListener('scroll', handleScroll);
});
</script>

<template>
    <div class="flex h-full min-h-0">
        <!-- Article -->
        <div ref="scrollRoot" class="grow overflow-y-auto custom-scrollbar">
            <div class="max-w-3xl mx-auto px-5 py-8 md:px-10 md:py-12">
                <button
                    type="button"
                    @click="emit('back')"
                    class="inline-flex items-center gap-1.5 text-xs font-semibold text-gray-500 hover:text-blue-600 transition-colors mb-5"
                >
                    <IconArrowLeft class="w-3.5 h-3.5" />
                    All documentation
                </button>

                <nav class="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-widest text-gray-400 mb-3" aria-label="Breadcrumb">
                    <span>{{ document.group_title }}</span>
                    <IconChevronRight class="w-3 h-3" />
                    <span class="text-blue-600 dark:text-blue-400">{{ document.title }}</span>
                </nav>

                <div class="flex flex-wrap items-center gap-2 mb-6">
                    <span
                        class="text-[10px] font-black uppercase tracking-wider px-2 py-0.5 rounded border"
                        :class="audience.classes"
                    >{{ audience.label }}</span>
                    <span class="inline-flex items-center gap-1 text-[11px] text-gray-400">
                        <IconClock class="w-3 h-3" />
                        {{ document.minutes }} min read
                    </span>
                </div>

                <HelpMarkdown
                    :markdown="document.markdown"
                    @navigate="payload => emit('navigate', payload)"
                />

                <!-- Prev / next -->
                <nav class="mt-14 pt-6 border-t border-border-main grid gap-3 sm:grid-cols-2" aria-label="Pagination">
                    <button
                        v-if="document.prev"
                        type="button"
                        @click="emit('navigate', { slug: document.prev.slug })"
                        class="text-left p-4 rounded-2xl border border-border-main bg-bg-card hover:border-blue-400 dark:hover:border-blue-600 transition-colors group"
                    >
                        <span class="flex items-center gap-1 text-[10px] font-black uppercase tracking-widest text-gray-400">
                            <IconChevronLeft class="w-3 h-3" /> Previous
                        </span>
                        <span class="block mt-1 text-sm font-bold text-gray-900 dark:text-white group-hover:text-blue-600 dark:group-hover:text-blue-400">
                            {{ document.prev.title }}
                        </span>
                    </button>
                    <span v-else></span>

                    <button
                        v-if="document.next"
                        type="button"
                        @click="emit('navigate', { slug: document.next.slug })"
                        class="text-right p-4 rounded-2xl border border-border-main bg-bg-card hover:border-blue-400 dark:hover:border-blue-600 transition-colors group sm:col-start-2"
                    >
                        <span class="flex items-center justify-end gap-1 text-[10px] font-black uppercase tracking-widest text-gray-400">
                            Next <IconChevronRight class="w-3 h-3" />
                        </span>
                        <span class="block mt-1 text-sm font-bold text-gray-900 dark:text-white group-hover:text-blue-600 dark:group-hover:text-blue-400">
                            {{ document.next.title }}
                        </span>
                    </button>
                </nav>
            </div>
        </div>

        <!-- On this page -->
        <aside
            v-if="toc.length"
            class="hidden xl:block w-56 shrink-0 border-l border-border-main overflow-y-auto custom-scrollbar px-4 py-10"
            aria-label="On this page"
        >
            <p class="text-[10px] font-black uppercase tracking-[0.2em] text-gray-400 mb-3">On this page</p>
            <ul class="space-y-1">
                <li v-for="item in toc" :key="item.anchor">
                    <button
                        type="button"
                        @click="scrollToAnchor(String(item.anchor))"
                        class="w-full text-left text-xs px-2 py-1.5 rounded-lg transition-colors leading-snug"
                        :class="activeAnchor === item.anchor
                            ? 'bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 font-bold'
                            : 'text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800'"
                    >{{ item.text }}</button>
                </li>
            </ul>
        </aside>
    </div>
</template>

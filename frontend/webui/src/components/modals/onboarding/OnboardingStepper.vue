
<script setup>
import { computed } from 'vue';
import IconCheckCircle from '../../../assets/icons/IconCheckCircle.vue';

const props = defineProps({
    steps: { type: Array, required: true },
    currentIndex: { type: Number, required: true },
});

const emit = defineEmits(['select']);

const rail = computed(() => props.steps.map((step, index) => ({
    ...step,
    index,
    state: index < props.currentIndex ? 'done' : index === props.currentIndex ? 'current' : 'upcoming',
})));

function select(entry) {
    if (entry.state === 'done') emit('select', entry.index);
}
</script>

<template>
    <nav class="flex flex-col gap-1" aria-label="Onboarding steps">
        <button
            v-for="entry in rail"
            :key="entry.key"
            type="button"
            :disabled="entry.state === 'upcoming'"
            @click="select(entry)"
            class="group flex items-center gap-3 w-full text-left rounded-xl px-3 py-2 transition-colors border border-transparent"
            :class="[
                entry.state === 'current' ? 'bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800' : '',
                entry.state === 'done' ? 'hover:bg-bg-hover cursor-pointer' : '',
                entry.state === 'upcoming' ? 'opacity-45 cursor-default' : '',
            ]"
        >
            <span
                class="flex items-center justify-center w-6 h-6 shrink-0 rounded-full text-[10px] font-black border"
                :class="[
                    entry.state === 'current' ? 'bg-blue-600 text-white border-blue-600' : '',
                    entry.state === 'done' ? 'bg-emerald-500/10 text-emerald-600 border-emerald-500/40' : '',
                    entry.state === 'upcoming' ? 'border-border-main text-text-dim' : '',
                ]"
            >
                <IconCheckCircle v-if="entry.state === 'done'" class="w-3.5 h-3.5" />
                <template v-else>{{ entry.index + 1 }}</template>
            </span>
            <span
                class="text-[12px] font-bold truncate"
                :class="entry.state === 'current' ? 'text-blue-700 dark:text-blue-300' : 'text-text-dim'"
            >
                {{ entry.short }}
            </span>
        </button>
    </nav>
</template>

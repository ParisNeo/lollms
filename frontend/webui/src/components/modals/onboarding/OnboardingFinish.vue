
<script setup>
import { computed } from 'vue';
import IconCheckCircle from '../../../assets/icons/IconCheckCircle.vue';
import { ADMIN_QUICK_JUMPS, TRACK_COPY, USER_HELP_LINKS, buildEngineSummary } from './onboardingSteps';

const props = defineProps({
    isAdmin: { type: Boolean, default: false },
    /** Number of configured bindings per category (admin track only). */
    engineCounts: { type: Object, default: () => ({}) },
});

const copy = computed(() => (props.isAdmin ? TRACK_COPY.admin : TRACK_COPY.user));
const engines = computed(() => buildEngineSummary(props.engineCounts));
const quickJumps = ADMIN_QUICK_JUMPS;
const helpLinks = USER_HELP_LINKS;
</script>

<template>
    <section class="space-y-5 text-center">
        <div class="inline-flex p-4 rounded-full bg-emerald-500/10 text-emerald-600">
            <IconCheckCircle class="w-10 h-10" />
        </div>

        <div class="space-y-1">
            <h3 class="text-xl font-black tracking-tight text-text-main">{{ copy.finishTitle }}</h3>
            <p class="text-[12.5px] text-text-dim max-w-lg mx-auto leading-relaxed">{{ copy.finishBody }}</p>
        </div>

        <!-- Admin: engines configured during the wizard -->
        <div v-if="isAdmin" class="max-w-md mx-auto grid grid-cols-2 gap-2">
            <div
                v-for="engine in engines"
                :key="engine.category"
                class="rounded-xl border px-3 py-2 text-left"
                :class="engine.count > 0
                    ? 'border-emerald-200 dark:border-emerald-900/40 bg-emerald-50 dark:bg-emerald-900/20'
                    : 'border-border-main bg-bg-card'"
            >
                <span class="block text-[10px] font-black uppercase tracking-widest text-text-dim">{{ engine.label }}</span>
                <span class="block text-[12px] font-bold" :class="engine.count > 0 ? 'text-emerald-700 dark:text-emerald-300' : 'text-text-dim'">
                    {{ engine.count > 0 ? `${engine.count} configured` : engine.state }}
                </span>
            </div>
        </div>

        <!-- Admin: admin-panel shortcuts -->
        <div v-if="isAdmin" class="grid grid-cols-2 gap-3 max-w-md mx-auto">
            <div
                v-for="jump in quickJumps"
                :key="jump"
                class="rounded-xl border border-border-main bg-bg-card px-3 py-3 text-[12px] font-bold text-text-main"
            >
                {{ jump }}
            </div>
        </div>

        <!-- User: where to get help -->
        <div v-else class="space-y-2 max-w-md mx-auto text-left">
            <div
                v-for="link in helpLinks"
                :key="link.label"
                class="rounded-xl border border-border-main bg-bg-card px-3 py-2.5"
            >
                <span class="block text-[12px] font-bold text-text-main">{{ link.label }}</span>
                <span class="block text-[11px] text-text-dim">{{ link.body }}</span>
            </div>
        </div>

        <p class="text-[11px] text-text-dim">{{ copy.finishHint }}</p>
    </section>
</template>

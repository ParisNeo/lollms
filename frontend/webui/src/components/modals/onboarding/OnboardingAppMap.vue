
<script setup>
import { computed, ref, watch } from 'vue';
import IconCursorArrow from '../../../assets/icons/IconCursorArrow.vue';
import IconChevronLeft from '../../../assets/icons/IconChevronLeft.vue';
import IconChevronRight from '../../../assets/icons/IconChevronRight.vue';
import { APP_MAP_POINTS, APP_MAP_REGIONS } from './onboardingSteps';

const props = defineProps({
    /** Which map points belong to this tour step. */
    points: { type: Array, required: true },
    /** Heading shown above the map. */
    title: { type: String, default: 'Where everything lives' },
    intro: { type: String, default: '' },
});

const activeId = ref(props.points[0]?.id || '');

watch(() => props.points, (next) => {
    activeId.value = next[0]?.id || '';
});

const activePoint = computed(() => props.points.find((p) => p.id === activeId.value) || props.points[0]);
const activeIndex = computed(() => props.points.findIndex((p) => p.id === activePoint.value?.id));
const activeRegion = computed(() => APP_MAP_REGIONS[activePoint.value?.id] || { x: 50, y: 50 });

function pinStyle(id) {
    const region = APP_MAP_REGIONS[id] || { x: 50, y: 50 };
    return { left: `${region.x}%`, top: `${region.y}%` };
}

function cursorStyle(id) {
    const region = APP_MAP_REGIONS[id] || { x: 50, y: 50 };
    return { left: `${region.x}%`, top: `${region.y}%` };
}

function select(id) {
    activeId.value = id;
}

function step(delta) {
    const next = activeIndex.value + delta;
    if (next < 0 || next >= props.points.length) return;
    activeId.value = props.points[next].id;
}
</script>

<template>
    <section class="space-y-4">
        <div class="text-center space-y-1">
            <h3 class="text-base font-black tracking-tight text-text-main">{{ title }}</h3>
            <p v-if="intro" class="text-[12px] text-text-dim max-w-2xl mx-auto leading-relaxed">{{ intro }}</p>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-[1.35fr_1fr] gap-4">
            <!-- Schematic app map with pointing pins -->
            <div class="relative rounded-2xl border border-border-main bg-bg-elevated overflow-hidden aspect-[16/10] min-h-[240px]">
                <!-- faux top bar -->
                <div class="absolute inset-x-0 top-0 h-[12%] border-b border-border-main bg-bg-card"></div>
                <div class="absolute top-[4%] left-[4%] w-[10%] h-[4%] rounded bg-blue-500/50"></div>
                <div class="absolute top-[4%] right-[4%] w-[6%] h-[4%] rounded bg-border-main"></div>
                <!-- faux sidebar -->
                <div class="absolute left-0 top-[12%] bottom-0 w-[24%] border-r border-border-main bg-bg-card p-2 space-y-1.5">
                    <div v-for="n in 6" :key="n" class="h-[5%] rounded bg-border-main/70" :class="n === 2 ? '!bg-blue-500/40' : ''"></div>
                </div>
                <!-- faux conversation -->
                <div class="absolute left-[26%] right-[16%] top-[16%] bottom-[18%] space-y-2 p-1">
                    <div class="w-[70%] h-[10%] rounded-lg bg-border-main/50"></div>
                    <div class="w-[55%] h-[10%] rounded-lg bg-blue-500/25 self-end ml-auto"></div>
                    <div class="w-[80%] h-[10%] rounded-lg bg-border-main/50"></div>
                    <div class="w-[45%] h-[10%] rounded-lg bg-blue-500/25 ml-auto"></div>
                </div>
                <!-- faux data zones -->
                <div class="absolute right-0 top-[12%] bottom-0 w-[14%] border-l border-border-main bg-bg-card p-1.5 space-y-1.5">
                    <div v-for="n in 4" :key="n" class="h-[8%] rounded bg-border-main/60"></div>
                </div>
                <!-- faux composer -->
                <div class="absolute left-[26%] right-[16%] bottom-[4%] h-[10%] rounded-xl border border-border-main bg-bg-card"></div>

                <!-- Pins -->
                <button
                    v-for="(point, index) in points"
                    :key="point.id"
                    type="button"
                    class="absolute -translate-x-1/2 -translate-y-1/2 flex items-center justify-center w-6 h-6 rounded-full text-[10px] font-black transition-all"
                    :class="point.id === activePoint?.id
                        ? 'bg-blue-600 text-white ring-4 ring-blue-500/25 scale-110 z-10'
                        : 'bg-bg-card text-text-dim border border-border-main hover:border-blue-500'"
                    :style="pinStyle(point.id)"
                    :title="point.title"
                    @click="select(point.id)"
                >
                    {{ index + 1 }}
                </button>

                <!-- Pointer cursor on the active region -->
                <div
                    v-if="activePoint"
                    class="absolute -translate-x-1/2 -translate-y-1/2 pointer-events-none transition-all duration-300 z-20"
                    :style="cursorStyle(activePoint.id)"
                >
                    <span class="relative flex items-center justify-center">
                        <span class="absolute w-8 h-8 rounded-full bg-blue-500/25 animate-ping"></span>
                        <IconCursorArrow class="relative w-5 h-5 text-blue-600 drop-shadow" />
                    </span>
                </div>
            </div>

            <!-- Callout panel -->
            <div class="flex flex-col rounded-2xl border border-border-main bg-bg-card p-4">
                <template v-if="activePoint">
                    <div class="flex items-center gap-2 mb-2">
                        <span class="text-[10px] font-black uppercase tracking-widest text-blue-600 dark:text-blue-400">
                            {{ activePoint.label }}
                        </span>
                        <span class="text-[10px] text-text-dim font-bold">
                            {{ activeIndex + 1 }} / {{ points.length }}
                        </span>
                    </div>
                    <h4 class="text-[13px] font-bold text-text-main mb-1.5">{{ activePoint.title }}</h4>
                    <p class="text-[12px] text-text-dim leading-relaxed grow">{{ activePoint.body }}</p>

                    <div class="flex items-center justify-between gap-2 pt-3 mt-3 border-t border-border-main">
                        <div class="flex items-center gap-1">
                            <button
                                type="button"
                                class="btn btn-secondary btn-xs h-7"
                                :disabled="activeIndex <= 0"
                                title="Previous point"
                                @click="step(-1)"
                            >
                                <IconChevronLeft class="w-3.5 h-3.5" />
                            </button>
                            <button
                                type="button"
                                class="btn btn-secondary btn-xs h-7"
                                :disabled="activeIndex >= points.length - 1"
                                title="Next point"
                                @click="step(1)"
                            >
                                <IconChevronRight class="w-3.5 h-3.5" />
                            </button>
                        </div>
                        <span class="text-[10px] text-text-dim">Click a pin to inspect that area</span>
                    </div>
                </template>
            </div>
        </div>
    </section>
</template>

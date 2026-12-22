
<script setup>
import { computed } from 'vue';
import IconGlobeAlt from '../../../assets/icons/IconGlobeAlt.vue';
import IconShieldCheck from '../../../assets/icons/IconShieldCheck.vue';
import IconCheckCircle from '../../../assets/icons/IconCheckCircle.vue';
import { ETHICAL_PILLARS, TERMS_CLAUSES, TRACK_COPY } from './onboardingSteps';

const props = defineProps({
    isAdmin: { type: Boolean, default: false },
});

const pillars = computed(() => ETHICAL_PILLARS);
const clauses = computed(() => TERMS_CLAUSES);
const copy = computed(() => (props.isAdmin ? TRACK_COPY.admin : TRACK_COPY.user));
</script>

<template>
    <section class="space-y-5">
        <!-- Vision hero -->
        <div class="relative overflow-hidden rounded-2xl border border-blue-500/20 bg-gradient-to-br from-blue-600 to-indigo-900 px-6 py-6 text-white shadow-sm">
            <div class="relative z-10 space-y-4">
                <div class="flex items-center justify-between gap-3 flex-wrap">
                    <div class="flex items-center gap-3">
                        <span class="p-2.5 rounded-xl bg-white/10 border border-white/10">
                            <IconGlobeAlt class="w-5 h-5 text-blue-200" />
                        </span>
                        <h3 class="text-lg font-black tracking-tight">The vision behind LoLLMs</h3>
                    </div>
                    <span class="text-[10px] font-black uppercase tracking-widest bg-white/15 border border-white/15 rounded-full px-3 py-1">
                        {{ copy.heroBadge }}
                    </span>
                </div>
                <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
                    <div class="space-y-3 text-blue-50">
                        <h4 class="text-[15px] font-black tracking-tight text-white">{{ copy.heroTitle }}</h4>
                        <p class="text-[13px] font-medium leading-relaxed">{{ copy.heroLead }}</p>
                        <p class="text-[12px] opacity-85 leading-relaxed">
                            LoLLMs (Lord of Large Language Models) is <strong>privacy-first</strong> and runs on your own hardware instead of a black box owned by a few giants.
                        </p>
                    </div>
                    <div class="rounded-xl bg-black/20 border border-white/10 p-4 space-y-2">
                        <h5 class="text-[10px] font-black uppercase tracking-widest text-blue-300">{{ copy.heroAsideTitle }}</h5>
                        <ul class="space-y-1.5">
                            <li v-for="item in copy.heroAsideSteps" :key="item" class="flex items-start gap-2 text-[12px] text-blue-50">
                                <span class="mt-1.5 w-1.5 h-1.5 rounded-full bg-blue-300 shrink-0"></span>
                                <span>{{ item }}</span>
                            </li>
                        </ul>
                    </div>
                </div>
            </div>
            <div class="absolute -right-16 -bottom-16 w-72 h-72 rounded-full bg-blue-500/20 blur-[90px] pointer-events-none"></div>
        </div>

        <!-- Legal + pillars -->
        <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div class="lg:col-span-2 space-y-2">
                <h4 class="text-[11px] font-black uppercase tracking-widest text-text-dim flex items-center gap-2">
                    <IconShieldCheck class="w-4 h-4 text-emerald-500" />
                    Legal agreement
                </h4>
                <div class="max-h-[220px] overflow-y-auto custom-scrollbar rounded-2xl border border-border-main bg-bg-elevated p-4 space-y-3">
                    <section v-for="clause in clauses" :key="clause.title">
                        <h5 class="text-[12px] font-bold text-blue-600 dark:text-blue-400">{{ clause.title }}</h5>
                        <p class="text-[12px] text-text-dim leading-relaxed">{{ clause.body }}</p>
                    </section>
                </div>
            </div>

            <div class="rounded-2xl border border-border-main bg-bg-card p-4">
                <h4 class="text-[11px] font-black uppercase tracking-widest text-text-dim mb-4">Ethical pillars</h4>
                <ul class="space-y-4">
                    <li v-for="pillar in pillars" :key="pillar.title" class="flex items-start gap-2.5">
                        <span class="mt-1.5 w-2 h-2 rounded-full shrink-0" :class="pillar.color"></span>
                        <div class="text-[12px] text-text-dim">
                            <strong class="text-text-main">{{ pillar.title }}:</strong> {{ pillar.body }}
                        </div>
                    </li>
                </ul>
            </div>
        </div>

        <!-- Commitment strip -->
        <div class="flex items-center gap-3 rounded-xl border border-amber-200 dark:border-amber-900/40 bg-amber-50 dark:bg-amber-900/20 px-4 py-3 text-[12px] font-bold text-amber-800 dark:text-amber-200">
            <IconCheckCircle class="w-4.5 h-4.5 shrink-0" />
            <span>
                By continuing you accept these terms and commit to using LoLLMs for the betterment of society.
                {{ copy.commitment }}
            </span>
        </div>
    </section>
</template>

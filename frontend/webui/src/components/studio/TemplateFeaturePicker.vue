
<!-- frontend/webui/src/components/studio/TemplateFeaturePicker.vue -->
<script setup>
/**
 * Multi-select build features for the new-app wizard.
 *
 * Features are the "many options" half of a template: a preset fixes the
 * foundation, these say what the app must actually *do*. Each selected feature
 * becomes a binding requirement in the generation brief, so the picker groups
 * them by intent instead of listing a flat wall of toggles.
 */
import { computed } from 'vue';

const props = defineProps({
    features: { type: Array, default: () => [] },
    modelValue: { type: Array, default: () => [] },
});
const emit = defineEmits(['update:modelValue']);

const CATEGORY_LABELS = {
    art: 'Art & 3D assets',
    data: 'Data & insight',
    workflow: 'Workflow',
    access: 'Access',
    polish: 'Polish',
};

const selected = computed(() => new Set(props.modelValue || []));

const groups = computed(() => {
    const buckets = new Map();
    for (const feature of props.features) {
        const label = CATEGORY_LABELS[feature.category] || 'Other';
        if (!buckets.has(label)) buckets.set(label, []);
        buckets.get(label).push(feature);
    }
    return [...buckets.entries()].map(([label, rows]) => ({ label, rows }));
});

function toggle(featureId) {
    const next = new Set(selected.value);
    if (next.has(featureId)) next.delete(featureId);
    else next.add(featureId);
    emit('update:modelValue', [...next]);
}

function clearAll() {
    emit('update:modelValue', []);
}
</script>

<template>
    <div class="space-y-3">
        <div class="flex items-center justify-between gap-2">
            <p class="text-[10px] text-gray-500 dark:text-gray-400">
                Select as many as you need — each one becomes a binding requirement.
            </p>
            <button
                v-if="modelValue.length"
                type="button"
                class="text-[9px] font-black uppercase tracking-wider text-blue-600 dark:text-blue-400 hover:underline shrink-0"
                @click="clearAll"
            >Clear all</button>
        </div>

        <div v-for="group in groups" :key="group.label" class="space-y-1">
            <p class="text-[9px] font-black uppercase tracking-widest text-gray-400">{{ group.label }}</p>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                <button
                    v-for="feature in group.rows"
                    :key="feature.id"
                    type="button"
                    class="feature-chip"
                    :class="selected.has(feature.id) ? 'is-selected' : ''"
                    :aria-pressed="selected.has(feature.id)"
                    :title="feature.description"
                    @click="toggle(feature.id)"
                >
                    <span class="feature-chip__box" aria-hidden="true">
                        <svg v-if="selected.has(feature.id)" viewBox="0 0 16 16" fill="none"
                             stroke="currentColor" stroke-width="2.6" stroke-linecap="round"
                             stroke-linejoin="round">
                            <path d="M3.5 8.5l3 3 6-6" />
                        </svg>
                    </span>
                    <span class="feature-chip__text">
                        <span class="feature-chip__name">{{ feature.name }}</span>
                        <span class="feature-chip__desc">{{ feature.description }}</span>
                    </span>
                </button>
            </div>
        </div>
    </div>
</template>

<style scoped>
@reference "tailwindcss";

.feature-chip {
    display: flex;
    align-items: flex-start;
    gap: 6px;
    width: 100%;
    padding: 6px 8px;
    border-radius: 9px;
    border: 1px solid var(--border-main, rgb(148 163 184 / 0.35));
    background: transparent;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    transition: background-color 0.15s ease, border-color 0.15s ease;
}
.feature-chip:hover { background: rgb(148 163 184 / 0.12); }
.feature-chip.is-selected {
    border-color: #10b981;
    background: rgb(16 185 129 / 0.12);
}

.feature-chip__box {
    width: 13px;
    height: 13px;
    margin-top: 1px;
    flex-shrink: 0;
    display: grid;
    place-items: center;
    border-radius: 4px;
    border: 1px solid rgb(148 163 184 / 0.6);
    color: #fff;
    transition: background-color 0.15s ease, border-color 0.15s ease;
}
.feature-chip.is-selected .feature-chip__box {
    background: #10b981;
    border-color: #10b981;
}
.feature-chip__box svg { width: 9px; height: 9px; }

.feature-chip__text {
    display: flex;
    flex-direction: column;
    gap: 1px;
    min-width: 0;
}
.feature-chip__name {
    font-size: 10px;
    font-weight: 700;
    line-height: 1.25;
}
.feature-chip__desc {
    font-size: 9px;
    line-height: 1.3;
    opacity: 0.62;
}
</style>

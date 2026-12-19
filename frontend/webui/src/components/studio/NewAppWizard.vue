
<!-- frontend/webui/src/components/studio/NewAppWizard.vue -->
<script setup>
/**
 * New-app wizard.
 *
 * Creating an app is the only moment a template can be applied: once the app
 * holds real code, its look is changed by asking the companion to restyle it,
 * never by overwriting files. This modal therefore walks the user through
 * name, foundation, capabilities and a final review before calling `createApp`.
 *
 * Two levels of choice, deliberately separated:
 *
 * **Foundation** - a preset from a visual gallery, or the three design axes
 *     picked by hand. A preset is a shortcut that expands into the same ids, so
 *     switching between "use a preset" and "tune it myself" never invalidates
 *     the choice.
 * **Capabilities** - build features selected many-at-a-time. A preset seeds a
 *     sensible set, and the user may add to or trim it freely.
 *
 * Every choice is optional. With nothing picked the app is created from the
 * blank single-file starter, exactly as before this wizard existed.
 */
import { ref, computed, watch, nextTick, onUnmounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useAppsStore } from '../../stores/apps';

import AppTemplateGallery from './AppTemplateGallery.vue';
import TemplateFeaturePicker from './TemplateFeaturePicker.vue';

import IconXMark from '../../assets/icons/IconXMark.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';

const props = defineProps({
    open: { type: Boolean, default: false },
});
const emit = defineEmits(['close', 'created']);

const appsStore = useAppsStore();

const { designCatalog, templatePresets, templateFeatures, templateKinds } = storeToRefs(appsStore);

const STEPS = [
    { id: 'name', label: 'Name' },
    { id: 'foundation', label: 'Foundation' },
    { id: 'features', label: 'Features' },
    { id: 'review', label: 'Review' },
];

const activeStep = ref(0);
const isCreating = ref(false);
const nameInput = ref(null);
const isCatalogLoading = ref(false);

/** '' means "blank starter"; 'preset:<id>' or 'custom' means a template. */
const mode = ref('');

const form = ref({
    title: '',
    description: '',
    preset: '',
    blueprint: '',
    theme: '',
    device: '',
    features: [],
});

const themeOptions = computed(() => designCatalog.value?.themes || []);
const deviceOptions = computed(() => designCatalog.value?.devices || []);
const featureOptions = computed(() => templateFeatures.value || []);
const isCatalogReady = computed(() => Boolean(designCatalog.value));

/** App kinds (app / web / game / motion) shown as filter chips. */
const kindOptions = computed(() => templateKinds.value || []);

/**
 * Active kind filter. Empty string shows every kind; a kind id narrows both
 * the preset gallery and the blueprint list to that category.
 */
const selectedKind = ref('');

/**
 * The app kind a blueprint belongs to. Blueprints carry `kind` = app|web, but
 * game-3d and animation are their own kinds, so map them explicitly (mirrors
 * `kind_for_blueprint` on the backend).
 */
const BLUEPRINT_KIND = { 'game-3d': 'game', animation: 'motion' };
function kindForBlueprint(bp) {
    return BLUEPRINT_KIND[bp.id] || (bp.kind === 'web' ? 'web' : 'app');
}

/** Blueprints belonging to the selected kind (all blueprints when unset). */
const blueprintOptions = computed(() => {
    const all = designCatalog.value?.blueprints || [];
    if (!selectedKind.value) return all;
    return all.filter((bp) => kindForBlueprint(bp) === selectedKind.value);
});

/** Presets belonging to the selected kind (all presets when unset). */
const presetOptions = computed(() => {
    const all = templatePresets.value || [];
    if (!selectedKind.value) return all;
    return all.filter((preset) => preset.kind === selectedKind.value);
});

/**
 * Selecting a kind resets a foundation/features that belongs to a different
 * kind so the user can never carry a web blueprint into a game app.
 */
function selectKind(kindId) {
    if (selectedKind.value === kindId) return;
    selectedKind.value = kindId;
    if (!kindId) return;
    const stillValid = blueprintOptions.value.some((bp) => bp.id === form.value.blueprint);
    if (form.value.blueprint && !stillValid) {
        clearFoundation();
    }
}

const isNameStep = computed(() => activeStep.value === 0);
const isReviewStep = computed(() => activeStep.value === STEPS.length - 1);
const canGoNext = computed(() => (isNameStep.value ? form.value.title.trim().length > 0 : true));

const selectedBlueprint = computed(
    () => blueprintOptions.value.find((bp) => bp.id === form.value.blueprint) || null
);
const selectedTheme = computed(
    () => themeOptions.value.find((theme) => theme.id === form.value.theme) || null
);
const selectedDevice = computed(
    () => deviceOptions.value.find((device) => device.id === form.value.device) || null
);
const selectedPreset = computed(
    () => presetOptions.value.find((preset) => preset.id === form.value.preset) || null
);

/** True when a foundation (preset or hand-picked axes) was chosen. */
const hasFoundation = computed(() =>
    Boolean(form.value.preset || form.value.blueprint || form.value.theme || form.value.device)
);
const hasFeatures = computed(() => form.value.features.length > 0);
const hasTemplateChoice = computed(() => hasFoundation.value || hasFeatures.value);

/** The template payload passed to `createApp`, or null for a blank starter. */
const templatePayload = computed(() => {
    if (!hasTemplateChoice.value) return null;
    return {
        preset: form.value.preset || '',
        blueprint: form.value.blueprint || '',
        theme: form.value.theme || '',
        device: form.value.device || '',
        features: [...form.value.features],
    };
});

/** Human summary lines for the review step. */
const reviewLines = computed(() => {
    const lines = [];
    if (selectedPreset.value) lines.push(`Preset: ${selectedPreset.value.name}`);
    if (selectedBlueprint.value) lines.push(`Structure: ${selectedBlueprint.value.name}`);
    if (selectedTheme.value) lines.push(`Theme: ${selectedTheme.value.name}`);
    if (selectedDevice.value) lines.push(`Devices: ${selectedDevice.value.name}`);
    if (hasFeatures.value) {
        lines.push(`Features: ${form.value.features.length} selected`);
    }
    return lines;
});

const selectedFeatureNames = computed(() =>
    form.value.features
        .map((id) => featureOptions.value.find((feature) => feature.id === id)?.name)
        .filter(Boolean)
);

function resetForm() {
    form.value = {
        title: '',
        description: '',
        preset: '',
        blueprint: '',
        theme: '',
        device: '',
        features: [],
    };
    mode.value = '';
    selectedKind.value = '';
    activeStep.value = 0;
    isCreating.value = false;
}

async function loadCatalogIfNeeded() {
    if (designCatalog.value) return;
    isCatalogLoading.value = true;
    try {
        await appsStore.fetchDesignCatalog();
    } catch (e) {
        // The store already surfaced the failure; the wizard stays usable with
        // empty lists so the user can still create a blank app.
    } finally {
        isCatalogLoading.value = false;
    }
}

/**
 * Apply a preset: it fills the three axes *and* seeds the feature list, so a
 * preset is a complete, runnable starting point rather than just a colour.
 */
function applyPreset(preset) {
    if (form.value.preset === preset.id) {
        clearFoundation();
        return;
    }
    form.value.preset = preset.id;
    form.value.blueprint = preset.blueprint;
    form.value.theme = preset.theme;
    form.value.device = preset.device;
    form.value.features = Array.isArray(preset.features) ? [...preset.features] : [];
    mode.value = `preset:${preset.id}`;
}

function chooseCustomFoundation() {
    // Keep whatever the preset already filled so "customise" is a refinement,
    // then drop the preset link: the axes are now the user's own.
    form.value.preset = '';
    mode.value = 'custom';
}

function clearFoundation() {
    form.value.preset = '';
    form.value.blueprint = '';
    form.value.theme = '';
    form.value.device = '';
    form.value.features = [];
    mode.value = '';
}

function selectBlueprint(id) {
    form.value.blueprint = form.value.blueprint === id ? '' : id;
    form.value.preset = '';
}
function selectTheme(id) {
    form.value.theme = form.value.theme === id ? '' : id;
    form.value.preset = '';
}
function selectDevice(id) {
    form.value.device = form.value.device === id ? '' : id;
    form.value.preset = '';
}

function goNext() {
    if (isReviewStep.value || !canGoNext.value) return;
    activeStep.value = Math.min(activeStep.value + 1, STEPS.length - 1);
}

function goBack() {
    if (activeStep.value === 0) return;
    activeStep.value = Math.max(activeStep.value - 1, 0);
}

function goToStep(index) {
    // Backwards navigation is always allowed; forwards only when the name exists.
    if (index < activeStep.value) activeStep.value = index;
    else if (canGoNext.value) activeStep.value = index;
}

function requestClose() {
    if (isCreating.value) return;
    emit('close');
}

function stopPropagation(event) {
    event.stopPropagation();
}

async function create(template = templatePayload.value) {
    if (isCreating.value) return;
    if (!form.value.title.trim()) {
        activeStep.value = 0;
        return;
    }

    isCreating.value = true;
    try {
        const title = form.value.title.trim();
        const description = form.value.description.trim();
        const created = await appsStore.createApp(title, description, template);
        emit('created', created);
        emit('close');
    } catch (e) {
        // The store already surfaced the failure; keep the modal open so the
        // user can retry or adjust the name.
    } finally {
        isCreating.value = false;
    }
}

/**
 * Fast path: skip the optional foundation/features/review steps and create a
 * blank starter app straight from the name step. `null` template tells the
 * backend to seed the classic single-file starter HTML.
 */
function createEmpty() {
    return create(null);
}

function onEscape(event) {
    if (event.key !== 'Escape') return;
    requestClose();
}

watch(
    () => props.open,
    async (open) => {
        if (!open) {
            window.removeEventListener('keydown', onEscape);
            return;
        }
        resetForm();
        window.addEventListener('keydown', onEscape);
        await loadCatalogIfNeeded();
        await nextTick();
        nameInput.value?.focus();
    },
    { immediate: true }
);

onUnmounted(() => {
    window.removeEventListener('keydown', onEscape);
});
</script>

<template>
    <div
        v-if="props.open"
        class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4"
        @click.self="requestClose"
    >
        <div
            class="w-full max-w-3xl max-h-[88vh] flex flex-col rounded-2xl border border-border-main bg-bg-card shadow-2xl overflow-hidden"
            @click="stopPropagation"
            role="dialog"
            aria-modal="true"
            aria-labelledby="new-app-wizard-title"
        >
            <!-- ── HEADER ── -->
            <div class="shrink-0 px-4 py-3 border-b border-border-main flex items-center justify-between gap-3">
                <div class="min-w-0">
                    <h2 id="new-app-wizard-title" class="text-sm font-bold text-gray-800 dark:text-gray-100">
                        New App
                    </h2>
                    <p class="text-[10px] text-gray-500 dark:text-gray-400">
                        Start from a ready-made template or build the foundation yourself.
                    </p>
                </div>
                <button
                    type="button"
                    class="p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-800 disabled:opacity-40"
                    :disabled="isCreating"
                    aria-label="Close the new app wizard"
                    @click="requestClose"
                >
                    <IconXMark class="w-4 h-4" />
                </button>
            </div>

            <!-- ── STEP INDICATOR (clickable once the name is set) ── -->
            <div class="shrink-0 px-4 py-2 border-b border-border-main bg-bg-card/50">
                <ol class="flex items-center gap-1.5">
                    <li v-for="(step, index) in STEPS" :key="step.id" class="flex items-center gap-1.5">
                        <button
                            type="button"
                            class="flex items-center gap-1.5 px-2 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider transition-colors"
                            :class="index === activeStep
                                ? 'bg-blue-600 text-white'
                                : (index < activeStep
                                    ? 'bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 hover:bg-blue-100 dark:hover:bg-blue-900/50'
                                    : 'text-gray-400 hover:text-gray-600 dark:hover:text-gray-300')"
                            :aria-current="index === activeStep ? 'step' : undefined"
                            :disabled="index > activeStep && !canGoNext"
                            @click="goToStep(index)"
                        >
                            <span
                                class="w-4 h-4 rounded-full flex items-center justify-center text-[9px] font-black"
                                :class="index === activeStep
                                    ? 'bg-white/25 text-white'
                                    : (index < activeStep
                                        ? 'bg-blue-600 text-white'
                                        : 'bg-gray-200 dark:bg-gray-700 text-gray-500')"
                            >{{ index + 1 }}</span>
                            <span class="hidden sm:inline">{{ step.label }}</span>
                        </button>
                        <IconChevronRight
                            v-if="index < STEPS.length - 1"
                            class="w-3 h-3 text-gray-300 dark:text-gray-600 shrink-0"
                        />
                    </li>
                </ol>
            </div>

            <!-- ── BODY ── -->
            <div class="grow overflow-y-auto custom-scrollbar p-4 space-y-4">
                <!-- STEP 1: NAME -->
                <template v-if="isNameStep">
                    <div>
                        <label class="block text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1">
                            App name <span class="text-red-500">*</span>
                        </label>
                        <input
                            ref="nameInput"
                            v-model="form.title"
                            type="text"
                            class="input-field !text-xs w-full"
                            placeholder="My App"
                            maxlength="80"
                            @keydown.enter.prevent="goNext"
                        />
                    </div>
                    <div>
                        <label class="block text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1">
                            Description <span class="text-gray-300 font-normal normal-case tracking-normal">(optional)</span>
                        </label>
                        <textarea
                            v-model="form.description"
                            rows="3"
                            class="input-field !text-xs w-full resize-none"
                            placeholder="What is this app for?"
                            maxlength="500"
                        ></textarea>
                    </div>
                </template>

                <!-- STEP 2: FOUNDATION -->
                <template v-else-if="activeStep === 1">
                    <div class="flex items-center justify-between gap-2">
                        <div>
                            <h3 class="design-section-title !mb-0.5">Foundation</h3>
                            <p class="text-[10px] text-gray-500 dark:text-gray-400">
                                Pick a template to start from, or tune the structure yourself.
                            </p>
                        </div>
                        <button
                            v-if="hasFoundation"
                            type="button"
                            class="text-[9px] font-black uppercase tracking-wider text-blue-600 dark:text-blue-400 hover:underline shrink-0"
                            @click="clearFoundation"
                        >Start blank</button>
                    </div>

                    <div v-if="isCatalogLoading && !isCatalogReady" class="flex items-center justify-center gap-2 py-8 text-xs text-gray-400">
                        <IconAnimateSpin class="w-4 h-4 animate-spin" />
                        Loading templates…
                    </div>

                    <template v-else>
                        <!-- Blank starter + custom, as two peer cards -->
                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                            <button
                                type="button"
                                class="design-option design-option--wide w-full"
                                :class="mode === '' ? 'is-selected' : ''"
                                @click="clearFoundation"
                            >
                                <span class="design-option__name">Blank starter</span>
                                <span class="design-option__desc">
                                    One self-contained index.html with everything inlined.
                                </span>
                            </button>
                            <button
                                type="button"
                                class="design-option design-option--wide w-full"
                                :class="mode === 'custom' ? 'is-selected' : ''"
                                @click="chooseCustomFoundation"
                            >
                                <span class="design-option__name">Build it myself</span>
                                <span class="design-option__desc">
                                    Choose the structure, theme and devices a la carte.
                                </span>
                            </button>
                        </div>

                        <!-- What kind of app is this? Narrows the templates + blueprints. -->
                        <div v-if="kindOptions.length" class="space-y-1.5">
                            <h4 class="design-section-title !mb-0">What are you building?</h4>
                            <div class="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
                                <button
                                    type="button"
                                    class="design-option flex-col items-start !gap-0.5"
                                    :class="selectedKind === '' ? 'is-selected' : ''"
                                    @click="selectKind('')"
                                >
                                    <span class="design-option__name">Any kind</span>
                                    <span class="design-option__desc">Show every template.</span>
                                </button>
                                <button
                                    v-for="kind in kindOptions"
                                    :key="kind.id"
                                    type="button"
                                    class="design-option flex-col items-start !gap-0.5"
                                    :class="selectedKind === kind.id ? 'is-selected' : ''"
                                    :title="kind.description"
                                    @click="selectKind(kind.id)"
                                >
                                    <span class="design-option__name">{{ kind.name }}</span>
                                    <span class="design-option__desc">{{ kind.description }}</span>
                                </button>
                            </div>
                        </div>

                        <!-- Preset gallery -->
                        <div v-if="presetOptions.length" class="space-y-1.5">
                            <h4 class="design-section-title !mb-0">
                                Templates
                                <span class="font-normal normal-case tracking-normal text-gray-400">
                                    ({{ presetOptions.length }})
                                </span>
                            </h4>
                            <AppTemplateGallery
                                :presets="presetOptions"
                                :themes="themeOptions"
                                :active-preset="form.preset"
                                @select="applyPreset"
                            />
                        </div>

                        <!-- Hand-picked axes -->
                        <template v-if="mode === 'custom'">
                            <div class="space-y-1.5">
                                <h4 class="design-section-title !mb-0">Structure</h4>
                                <div class="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                                    <button
                                        v-for="bp in blueprintOptions"
                                        :key="bp.id"
                                        type="button"
                                        class="design-option flex-col items-start !gap-1"
                                        :class="form.blueprint === bp.id ? 'is-selected' : ''"
                                        :title="bp.description"
                                        @click="selectBlueprint(bp.id)"
                                    >
                                        <span class="flex items-center gap-1.5 w-full">
                                            <span class="design-option__name">{{ bp.name }}</span>
                                            <span class="design-option__kind">{{ bp.kind === 'app' ? 'App' : 'Web' }}</span>
                                        </span>
                                        <span class="design-option__desc">{{ bp.description }}</span>
                                    </button>
                                </div>
                            </div>

                            <div class="space-y-1.5">
                                <h4 class="design-section-title !mb-0">Theme</h4>
                                <div class="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
                                    <button
                                        v-for="theme in themeOptions"
                                        :key="theme.id"
                                        type="button"
                                        class="design-option"
                                        :class="form.theme === theme.id ? 'is-selected' : ''"
                                        :title="theme.description"
                                        @click="selectTheme(theme.id)"
                                    >
                                        <span class="design-option__swatch" :style="{ background: theme.accent }"></span>
                                        <span class="design-option__name">{{ theme.name }}</span>
                                    </button>
                                </div>
                                <p v-if="selectedTheme" class="design-note">{{ selectedTheme.mood }}</p>
                            </div>

                            <div class="space-y-1">
                                <h4 class="design-section-title !mb-0">Devices</h4>
                                <button
                                    v-for="device in deviceOptions"
                                    :key="device.id"
                                    type="button"
                                    class="design-option design-option--wide"
                                    :class="form.device === device.id ? 'is-selected' : ''"
                                    @click="selectDevice(device.id)"
                                >
                                    <span class="design-option__name">{{ device.name }}</span>
                                    <span class="design-option__desc">{{ device.description }}</span>
                                </button>
                            </div>
                        </template>

                        <!-- Confirmation of the preset currently in effect -->
                        <p v-if="selectedPreset" class="design-note">
                            <strong>{{ selectedPreset.name }}</strong> — {{ selectedPreset.description }}
                        </p>
                    </template>
                </template>

                <!-- STEP 3: FEATURES -->
                <template v-else-if="activeStep === 2">
                    <div>
                        <h3 class="design-section-title !mb-0.5">Build features</h3>
                        <p class="text-[10px] text-gray-500 dark:text-gray-400 mb-1.5">
                            What the app must actually do. All of these are optional.
                        </p>

                        <div v-if="isCatalogLoading && !isCatalogReady" class="flex items-center justify-center gap-2 py-8 text-xs text-gray-400">
                            <IconAnimateSpin class="w-4 h-4 animate-spin" />
                            Loading features…
                        </div>
                        <TemplateFeaturePicker
                            v-else
                            v-model="form.features"
                            :features="featureOptions"
                        />
                    </div>
                </template>

                <!-- STEP 4: REVIEW -->
                <template v-else-if="isReviewStep">
                    <div class="space-y-2">
                        <div class="rounded-xl border border-border-main bg-bg-card/60 p-3 space-y-1.5">
                            <div class="flex items-start justify-between gap-2">
                                <span class="text-[10px] font-black uppercase tracking-widest text-gray-400">Name</span>
                                <span class="text-xs font-bold text-gray-800 dark:text-gray-100 text-right break-words">
                                    {{ form.title.trim() || 'Untitled App' }}
                                </span>
                            </div>
                            <div v-if="form.description.trim()" class="flex items-start justify-between gap-2">
                                <span class="text-[10px] font-black uppercase tracking-widest text-gray-400 shrink-0">Description</span>
                                <span class="text-[11px] text-gray-600 dark:text-gray-300 text-right break-words">
                                    {{ form.description.trim() }}
                                </span>
                            </div>
                        </div>

                        <div class="rounded-xl border border-border-main bg-bg-card/60 p-3">
                            <div class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1.5">
                                Foundation
                            </div>
                            <ul v-if="hasFoundation" class="space-y-1">
                                <li
                                    v-for="line in reviewLines"
                                    :key="line"
                                    class="flex items-center gap-1.5 text-[11px] text-gray-700 dark:text-gray-200"
                                >
                                    <span class="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0"></span>
                                    {{ line }}
                                </li>
                                <li class="text-[10px] text-gray-500 dark:text-gray-400 leading-snug pt-1">
                                    These files are written at creation, so the app opens and runs immediately.
                                </li>
                            </ul>
                            <p v-else class="text-[11px] text-gray-700 dark:text-gray-200 leading-snug">
                                No foundation picked — the app starts from the blank single-file starter.
                            </p>
                        </div>

                        <div v-if="hasFeatures" class="rounded-xl border border-border-main bg-bg-card/60 p-3">
                            <div class="text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1.5">
                                Build features ({{ form.features.length }})
                            </div>
                            <div class="flex flex-wrap gap-1">
                                <span
                                    v-for="name in selectedFeatureNames"
                                    :key="name"
                                    class="text-[9px] font-bold px-1.5 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-900/30 text-emerald-700 dark:text-emerald-300"
                                >{{ name }}</span>
                            </div>
                            <p class="text-[10px] text-gray-500 dark:text-gray-400 leading-snug mt-1.5">
                                The companion implements these end to end and re-reads the list on every turn.
                            </p>
                        </div>

                        <div
                            v-if="hasTemplateChoice"
                            class="flex items-start gap-2 px-2 py-1.5 rounded-lg bg-amber-50 dark:bg-amber-900/20 text-amber-700 dark:text-amber-400 border border-amber-200 dark:border-amber-900/40"
                        >
                            <span class="text-[10px] leading-snug">
                                A template can only be chosen now, at creation time. Later changes go through the companion.
                            </span>
                        </div>
                    </div>
                </template>
            </div>

            <!-- ── FOOTER ── -->
            <div class="shrink-0 px-4 py-3 border-t border-border-main bg-bg-card/60 flex items-center justify-between gap-2">
                <button
                    type="button"
                    class="btn btn-secondary btn-sm"
                    :disabled="activeStep === 0 || isCreating"
                    @click="goBack"
                >Back</button>

                <div class="flex items-center gap-2">
                    <button
                        type="button"
                        class="btn btn-secondary btn-sm"
                        :disabled="isCreating"
                        @click="requestClose"
                    >Cancel</button>

                    <button
                        v-if="isNameStep"
                        type="button"
                        class="btn btn-secondary btn-sm flex items-center gap-1"
                        :disabled="isCreating || !canGoNext"
                        title="Skip templates and create a blank starter app"
                        @click="createEmpty"
                    >
                        <IconAnimateSpin v-if="isCreating" class="w-3 h-3 animate-spin" />
                        Create empty
                    </button>

                    <button
                        v-if="!isReviewStep"
                        type="button"
                        class="btn btn-primary btn-sm"
                        :disabled="!canGoNext"
                        @click="goNext"
                    >Next</button>

                    <button
                        v-else
                        type="button"
                        class="btn btn-primary btn-sm flex items-center gap-1"
                        :disabled="isCreating || !form.title.trim()"
                        @click="create"
                    >
                        <IconAnimateSpin v-if="isCreating" class="w-3 h-3 animate-spin" />
                        {{ isCreating ? 'Creating…' : 'Create' }}
                    </button>
                </div>
            </div>
        </div>
    </div>
</template>

<style scoped>
@reference "tailwindcss";

.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }

/* ── Design option cards (mirrors the companion overlay's Design tab) ── */
.design-section-title {
    margin: 0 0 5px;
    font-size: 9px;
    font-weight: 900;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: rgb(148 163 184);
}

.design-option {
    display: flex;
    align-items: center;
    gap: 5px;
    padding: 6px 8px;
    border-radius: 9px;
    border: 1px solid var(--border-main, rgb(148 163 184 / 0.35));
    background: transparent;
    color: inherit;
    font: inherit;
    font-size: 10px;
    text-align: left;
    cursor: pointer;
    transition: background-color 0.15s ease, border-color 0.15s ease;
}
.design-option:hover { background: rgb(148 163 184 / 0.12); }
.design-option.is-selected {
    border-color: #10b981;
    background: rgb(16 185 129 / 0.12);
}
.design-option:disabled { opacity: 0.5; cursor: not-allowed; }

.design-option--wide { flex-direction: column; align-items: flex-start; gap: 1px; }

.design-option__name { font-weight: 700; }
.design-option__kind {
    margin-left: auto;
    font-size: 8px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    opacity: 0.55;
}
.design-option__desc { font-size: 9px; line-height: 1.35; opacity: 0.6; }
.design-option__swatch {
    width: 9px;
    height: 9px;
    border-radius: 9999px;
    flex-shrink: 0;
    box-shadow: 0 0 0 1px rgb(148 163 184 / 0.45);
}

.design-note {
    margin: 4px 0 0;
    font-size: 9px;
    line-height: 1.4;
    color: rgb(148 163 184);
    font-style: italic;
}
</style>

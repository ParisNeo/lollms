
<script setup>
// First-run onboarding orchestrator.
//
// Thin shell over specialised step components:
//   - OnboardingStepper      : left rail, progress and jumps back to done steps
//   - OnboardingWelcome      : vision + legal terms
//   - OnboardingBindingStep  : guided LLM / TTI / STT / TTS binding setup
//   - OnboardingAppMap       : "show with pointing" app tour
//   - OnboardingFinish       : ready screen
// It also renders the "What's New" changelog view when opened with isUpdate.
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { useUiStore } from '../../stores/ui';
import { useAuthStore } from '../../stores/auth';
import GenericModal from './GenericModal.vue';
import MessageContentRenderer from '../ui/MessageContentRenderer/MessageContentRenderer.vue';
import OnboardingStepper from './onboarding/OnboardingStepper.vue';
import OnboardingWelcome from './onboarding/OnboardingWelcome.vue';
import OnboardingBindingStep from './onboarding/OnboardingBindingStep.vue';
import OnboardingAppMap from './onboarding/OnboardingAppMap.vue';
import OnboardingFinish from './onboarding/OnboardingFinish.vue';
import IconArrowLeft from '../../assets/icons/IconArrowLeft.vue';
import IconArrowRight from '../../assets/icons/IconArrowRight.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import { configuredBindings } from './onboarding/onboardingBindingCategories';
import {
    ONBOARDING_MODAL_NAME,
    APP_MAP_POINTS,
    ADMIN_MAP_POINT,
    STUDIO_CARDS,
    TOUR_POINTS_BY_STEP,
    buildAdminSteps,
    buildUserSteps,
} from './onboarding/onboardingSteps';

const uiStore = useUiStore();
const authStore = useAuthStore();
const router = useRouter();

const isAdmin = computed(() => authStore.isAdmin);
const modalData = computed(() => uiStore.modalData(ONBOARDING_MODAL_NAME));
const isUpdate = computed(() => !!modalData.value?.isUpdate);
const changelog = computed(() => modalData.value?.changelog);

const steps = computed(() => (isAdmin.value ? buildAdminSteps() : buildUserSteps()));
const currentIndex = ref(0);
const currentStep = computed(() => steps.value[currentIndex.value] || steps.value[0]);
const totalSteps = computed(() => steps.value.length);
const isLastStep = computed(() => currentIndex.value === totalSteps.value - 1);

/** Subset of the app map shown per tour step. */
/** The admin tour also points at the admin panel, which users never see. */
const mapPoints = computed(() => (isAdmin.value ? [...APP_MAP_POINTS, ADMIN_MAP_POINT] : APP_MAP_POINTS));

const tourPoints = computed(() => {
    const defaultIds = isAdmin.value
        ? [...TOUR_POINTS_BY_STEP.orientation, ADMIN_MAP_POINT.id]
        : TOUR_POINTS_BY_STEP.orientation;
    const ids = TOUR_POINTS_BY_STEP[currentStep.value.key] || defaultIds;
    return mapPoints.value.filter((point) => ids.includes(point.id));
});

/** Configured engine counts, surfaced on the admin finish screen. */
const engineCounts = computed(() => ({
    llm: configuredBindings('llm').length,
    tti: configuredBindings('tti').length,
    stt: configuredBindings('stt').length,
    tts: configuredBindings('tts').length,
}));

/** Optional binding steps and the user tour can be skipped. */
const skipTargetKey = computed(() => {
    if (isAdmin.value) return ['tti', 'stt', 'tts'].includes(currentStep.value.key) ? 'personalities' : null;
    return ['concepts', 'chat', 'studios'].includes(currentStep.value.key) ? 'help' : null;
});

const skipLabel = computed(() => (isAdmin.value ? 'Skip engine' : 'Skip tour'));

const skipToStep = computed(() => skipTargetKey.value
    ? steps.value.findIndex((step) => step.key === skipTargetKey.value)
    : -1);

const tourTitle = computed(() => ({
    concepts: 'Three ideas, one workspace',
    chat: 'The chat screen, area by area',
    studios: 'Where the studios live',
    personalities: 'Personalities and where they live',
    orientation: 'The whole map at a glance',
    help: 'Help is one click away',
}[currentStep.value.key] || 'Where everything lives'));

const tourIntro = computed(() => ({
    concepts: 'A model is the raw intelligence, a personality shapes how it answers, and context grounds it in your data. Click a pin to see where each piece lives.',
    chat: 'Almost everything happens on one screen. Click a pin to learn what each area does.',
    studios: 'Studios are full workspaces reached from the sidebar. Click a pin to see the launcher.',
    personalities: 'Personalities are switched from the top bar. Mount several to change skill or tone mid-conversation.',
    orientation: 'Your whole workspace in one schematic. Click any pin to see what that region is for.',
    help: 'Guides and references live under Help in the user menu. Click the pin to see where it sits.',
}[currentStep.value.key] || ''));

const canGoBack = computed(() => currentIndex.value > 0);

/** The LLM step needs at least one configured binding before advancing. */
const llmStepBlocked = computed(() => currentStep.value.key === 'llm' && configuredBindings('llm').length === 0);

const stepTitle = computed(() => (
    isUpdate.value ? `What's new in v${changelog.value?.version || ''}` : currentStep.value.title
));

function nextStep() {
    if (llmStepBlocked.value) {
        uiStore.addNotification('Configure at least one LLM binding to continue.', 'warning');
        return;
    }
    if (isLastStep.value) {
        finalizeSetup();
        return;
    }
    currentIndex.value += 1;
}

function prevStep() {
    if (canGoBack.value) currentIndex.value -= 1;
}

function goToStep(index) {
    if (index < 0 || index >= totalSteps.value) return;
    currentIndex.value = index;
}

function skipStep() {
    if (skipToStep.value !== -1) goToStep(skipToStep.value);
}

async function finalizeSetup() {
    try {
        if (!isUpdate.value) {
            await authStore.updateUserPreferences({ first_login_done: true });
        }
    } catch (error) {
        console.error('[Onboarding] Could not record completion:', error);
    } finally {
        uiStore.closeModal(ONBOARDING_MODAL_NAME);
    }
    if (!isUpdate.value) {
        router.push({ name: isAdmin.value ? 'Admin' : 'Home' });
    }
}

watch(isAdmin, () => { currentIndex.value = 0; }, { immediate: true });
</script>

<template>
    <GenericModal
        :modal-name="ONBOARDING_MODAL_NAME"
        :title="stepTitle"
        :allow-overlay-close="false"
        :show-close-button="false"
        max-width-class="max-w-4xl"
    >
        <template #body>
            <!-- Changelog view (update notification) -->
            <div v-if="isUpdate && changelog" class="space-y-5">
                <div class="rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-900 px-6 py-6 text-white">
                    <h3 class="text-xl font-black tracking-tight">{{ changelog.title }}</h3>
                    <p class="mt-1 text-[12px] opacity-80">A new chapter for LoLLMs has arrived.</p>
                </div>
                <div class="rounded-2xl border border-border-main bg-bg-elevated p-5 max-h-[380px] overflow-y-auto custom-scrollbar">
                    <MessageContentRenderer :content="changelog.content" />
                </div>
                <div class="flex justify-end">
                    <button type="button" class="btn btn-primary btn-xs h-9 px-6" @click="finalizeSetup">Let's explore</button>
                </div>
            </div>

            <!-- Onboarding wizard -->
            <div v-else class="grid grid-cols-1 md:grid-cols-[190px_1fr] gap-5">
                <aside class="space-y-4">
                    <div>
                        <p class="text-[10px] font-black uppercase tracking-widest text-text-dim">Setup</p>
                        <h2 class="text-[15px] font-black tracking-tight text-text-main">{{ stepTitle }}</h2>
                    </div>
                    <OnboardingStepper
                        :steps="steps"
                        :current-index="currentIndex"
                        @select="goToStep"
                    />
                </aside>

                <main class="min-w-0 flex flex-col">
                    <div class="grow">
                        <OnboardingWelcome v-if="currentStep.key === 'welcome'" :is-admin="isAdmin" />

                        <OnboardingBindingStep
                            v-else-if="currentStep.category"
                            :category="currentStep.category"
                        />

                        <OnboardingAppMap
                            v-else-if="['concepts', 'chat', 'studios', 'personalities', 'orientation', 'help'].includes(currentStep.key)"
                            :points="tourPoints"
                            :title="tourTitle"
                            :intro="tourIntro"
                        />

                        <!-- Studio headline cards (user track) -->
                        <div v-if="currentStep.key === 'studios'" class="grid grid-cols-1 sm:grid-cols-2 gap-2 mt-4">
                            <div
                                v-for="studio in STUDIO_CARDS"
                                :key="studio.name"
                                class="rounded-xl border border-border-main bg-bg-card px-3 py-2.5"
                            >
                                <strong class="block text-[12px] mb-0.5" :class="studio.color">{{ studio.name }}</strong>
                                <span class="text-[11px] text-text-dim leading-snug">{{ studio.body }}</span>
                            </div>
                        </div>

                        <OnboardingFinish
                            v-if="currentStep.key === 'finish'"
                            :is-admin="isAdmin"
                            :engine-counts="engineCounts"
                        />
                    </div>

                    <!-- Navigation footer -->
                    <div class="mt-5 pt-4 border-t border-border-main flex items-center justify-between gap-3">
                        <button
                            v-if="canGoBack"
                            type="button"
                            class="btn btn-secondary btn-xs h-9 flex items-center gap-1.5 px-4"
                            @click="prevStep"
                        >
                            <IconArrowLeft class="w-3.5 h-3.5" />
                            Back
                        </button>
                        <span v-else class="text-[10px] font-black uppercase tracking-[0.2em] text-text-dim">Agreement phase</span>

                        <div class="hidden sm:flex items-center gap-1.5">
                            <span
                                v-for="(step, index) in steps"
                                :key="step.key"
                                class="h-1.5 rounded-full transition-all"
                                :class="index === currentIndex
                                    ? 'w-7 bg-blue-600'
                                    : index < currentIndex
                                        ? 'w-3.5 bg-blue-300 dark:bg-blue-700'
                                        : 'w-3.5 bg-border-main'"
                            ></span>
                        </div>

                        <button
                            v-if="skipTargetKey"
                            type="button"
                            class="btn btn-secondary btn-xs h-9 px-4 text-[11px] font-bold"
                            :title="isAdmin ? 'Skip this optional engine' : 'Skip the rest of the tour'"
                            @click="skipStep"
                        >
                            {{ skipLabel }}
                        </button>

                        <button
                            type="button"
                            class="btn btn-primary btn-xs h-9 flex items-center gap-1.5 px-6"
                            @click="nextStep"
                        >
                            <template v-if="isLastStep">
                                Finish setup
                                <IconCheckCircle class="w-3.5 h-3.5" />
                            </template>
                            <template v-else>
                                Next step
                                <IconArrowRight class="w-3.5 h-3.5" />
                            </template>
                        </button>
                    </div>
                </main>
            </div>
        </template>
    </GenericModal>
</template>

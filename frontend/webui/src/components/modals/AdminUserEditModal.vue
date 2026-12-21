
<script setup>
import { ref, onMounted, computed, watch } from 'vue';
import GenericModal from './GenericModal.vue';
import { useUiStore } from '../../stores/ui';
import apiClient from '../../services/api';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import { groupLandingPages } from '../../utils/landingPages';

const uiStore = useUiStore();

const modalProps = computed(() => uiStore.modalData('adminUserEdit'));
const user = computed(() => modalProps.value?.user);
const onUserUpdated = computed(() => modalProps.value?.onUserUpdated);

// ── Roles / status (always editable) ────────────────────────────────────────
const roleForm = ref({
    is_admin: false,
    is_moderator: false,
    is_active: false,
});

// ── Config snapshot (loaded from the per-user config endpoint) ──────────────
const configLoading = ref(true);
const configError = ref('');
const config = ref({}); // key → current value for every governable field

// Model pointers.
const MODEL_MODALITIES = [
    { key: 'lollms_model_name', label: 'LLM (Text)', endpoint: '/api/config/llm-models' },
    { key: 'tti_binding_model_name', label: 'TTI (Image)', endpoint: '/api/config/tti-models' },
    { key: 'tts_binding_model_name', label: 'TTS (Speech)', endpoint: '/api/config/tts-models' },
    { key: 'stt_binding_model_name', label: 'STT (Transcription)', endpoint: '/api/config/stt-models' },
    { key: 'ttv_binding_model_name', label: 'TTV (Video)', endpoint: '/api/config/ttv-models' },
];
const modelsByKey = ref({});

const landingGroups = groupLandingPages();

// Boolean capability flags we surface as an editable grid, grouped for clarity.
const CAPABILITY_GROUPS = [
    {
        label: 'Chat & Workspace',
        fields: [
            { key: 'chat_active', label: 'Chat Active' },
            { key: 'auto_title', label: 'Auto Title' },
            { key: 'artefacts_enabled', label: 'Workspace Artefacts' },
            { key: 'auto_activate_artefacts', label: 'Auto-Activate Files' },
            { key: 'note_generation_enabled', label: 'AI Notes' },
            { key: 'inline_widgets_enabled', label: 'Inline Widgets' },
            { key: 'form_building_enabled', label: 'Interactive Forms' },
            { key: 'enable_books', label: 'Book Building' },
            { key: 'show_token_counter', label: 'Show Token Counter' },
            { key: 'compact_workspace_tree', label: 'Compact Workspace Tree' },
            { key: 'enable_in_message_status', label: 'In-Message Status' },
        ],
    },
    {
        label: 'Reasoning & Generation',
        fields: [
            { key: 'reasoning_activation', label: 'Reasoning Activation' },
            { key: 'reasoning_summary', label: 'Reasoning Summary' },
            { key: 'put_thoughts_in_context', label: 'Thoughts in Context' },
            { key: 'fun_mode', label: 'Fun Mode' },
            { key: 'clean_reasoning_at_save', label: 'Clean Reasoning' },
            { key: 'verbose', label: 'Verbose Telemetry' },
            { key: 'debug', label: 'Debug Toolset' },
            { key: 'debug_export', label: 'Debug Export' },
            { key: 'herd_mode_enabled', label: 'Herd Mode' },
            { key: 'orchestrator_mode', label: 'Orchestrator Mode' },
            { key: 'dynamic_effort', label: 'Dynamic Effort' },
            { key: 'list_available_models', label: 'Model Discovery' },
            { key: 'forward_artefact_chunks', label: 'Stream Artefact Chunks' },
        ],
    },
    {
        label: 'Media',
        fields: [
            { key: 'image_generation_enabled', label: 'Image Generation' },
            { key: 'image_editing_enabled', label: 'Image Editing' },
            { key: 'image_annotation_enabled', label: 'Image Annotation' },
            { key: 'activate_generated_images', label: 'Activate Generated Images' },
            { key: 'suppress_images', label: 'Suppress Vision' },
            { key: 'enable_vlm_query', label: 'VLM Query Fallback' },
            { key: 'enable_generate_video', label: 'Video Generation' },
            { key: 'enable_edit_video', label: 'Video Editing' },
            { key: 'enable_generate_music', label: 'Music Generation' },
            { key: 'enable_edit_music', label: 'Music Editing' },
            { key: 'enable_synthesize_speech', label: 'Text-to-Speech' },
        ],
    },
    {
        label: 'Office & Documents',
        fields: [
            { key: 'office_tools_enabled', label: 'Office Tools' },
            { key: 'powerpoint_enabled', label: 'PowerPoint' },
            { key: 'word_enabled', label: 'Word' },
            { key: 'excel_enabled', label: 'Excel' },
            { key: 'enable_pdf', label: 'PDF Tools' },
            { key: 'enable_powerbi', label: 'Power BI' },
            { key: 'enable_outlook', label: 'Outlook' },
        ],
    },
    {
        label: 'Memory & RAG',
        fields: [
            { key: 'memory_enabled', label: 'Long-Term Memory' },
            { key: 'auto_memory_enabled', label: 'Auto-Dream Cycle' },
            { key: 'enable_episodic_memory', label: 'Episodic Memory' },
            { key: 'enable_deep_memory_pulling', label: 'Deep Memory Pull' },
            { key: 'prehydrate_rag', label: 'Pre-Hydrate RAG' },
            { key: 'enable_data_tools', label: 'Data Tools' },
        ],
    },
    {
        label: 'Skills & Tools',
        fields: [
            { key: 'skills_library_enabled', label: 'Skill Auto-Search' },
            { key: 'skills_building_enabled', label: 'Skill Building' },
            { key: 'enable_skill_editing', label: 'Skill Editing' },
            { key: 'enable_skillmaker', label: 'Skill Maker' },
            { key: 'enable_toolset_editing', label: 'Toolset Editing' },
            { key: 'enable_toolsmith', label: 'Toolsmith' },
            { key: 'allow_dynamic_tools', label: 'Dynamic Tools' },
            { key: 'enable_code_execution', label: 'Code Execution' },
            { key: 'auto_approve_python', label: 'Auto-Approve Python' },
            { key: 'enable_computer_use', label: 'Computer Use' },
            { key: 'personality_skills_editable', label: 'Personality Skills Editable' },
            { key: 'personality_tools_editable', label: 'Personality Tools Editable' },
        ],
    },
    {
        label: 'Web & Scheduler',
        fields: [
            { key: 'web_search_enabled', label: 'Web Search' },
            { key: 'web_search_deep_analysis', label: 'Deep Web Analysis' },
            { key: 'street_view_enabled', label: 'Street View' },
            { key: 'google_drive_enabled', label: 'Google Drive' },
            { key: 'google_calendar_enabled', label: 'Google Calendar' },
            { key: 'google_gmail_enabled', label: 'Gmail' },
            { key: 'scheduler_enabled', label: 'Task Scheduler' },
        ],
    },
];

// ── Password management state ───────────────────────────────────────────────
const isGeneratingLink = ref(false);

// ── Save state ──────────────────────────────────────────────────────────────
const isSaving = ref(false);
const activeSection = ref('config'); // 'config' | 'password'

const loading = computed(() => !user.value || configLoading.value);

function setConfig(key, value) {
    config.value[key] = value;
}

// Option list for a model picker. Keep the user's current value selectable even
// when that profile is temporarily unavailable/renamed; otherwise the native
// <select> silently renders blank while a model is in fact configured.
function modelOptions(key) {
    const models = modelsByKey.value[key] || [];
    const options = models.map((m) => ({ id: m.id, label: m.name || m.id }));
    const current = config.value?.[key];
    if (current && !options.some((o) => o.id === current)) {
        options.unshift({ id: current, label: `${current} (unavailable)` });
    }
    return options;
}

// ── Loaders ─────────────────────────────────────────────────────────────────
async function loadModels() {
    await Promise.all(MODEL_MODALITIES.map(async (m) => {
        try {
            const res = await apiClient.get(m.endpoint);
            modelsByKey.value[m.key] = Array.isArray(res.data) ? res.data : [];
        } catch {
            modelsByKey.value[m.key] = [];
        }
    }));
}

async function loadConfig() {
    if (!user.value?.id) return;
    configLoading.value = true;
    configError.value = '';
    try {
        const res = await apiClient.get(`/api/admin/users/${user.value.id}/config`);
        config.value = { ...(res.data?.config || {}) };
    } catch (e) {
        configError.value = e.response?.data?.detail || 'Failed to load user configuration.';
    } finally {
        configLoading.value = false;
    }
}

watch(
    user,
    (newUser) => {
        if (!newUser) return;
        roleForm.value = {
            is_admin: !!newUser.is_admin,
            is_moderator: !!newUser.is_moderator,
            is_active: !!newUser.is_active,
        };
        config.value = {};
        loadConfig();
    },
    { immediate: true }
);

watch(() => roleForm.value.is_admin, (isAdmin) => {
    if (isAdmin) roleForm.value.is_moderator = true;
});

onMounted(loadModels);

// ── Save ────────────────────────────────────────────────────────────────────
async function handleSubmit() {
    if (!user.value?.id) return;
    isSaving.value = true;
    try {
        // Build a payload containing the role/status fields plus every capability
        // key that is genuinely set (booleans, models, first_page, etc.). We send
        // only keys present in config so untouched settings aren't rewritten.
        const payload = {
            is_admin: roleForm.value.is_admin,
            is_moderator: roleForm.value.is_moderator,
            is_active: roleForm.value.is_active,
        };

        const numericKeys = new Set(['llm_ctx_size']);
        for (const [key, value] of Object.entries(config.value)) {
            if (value === undefined) continue;
            if (numericKeys.has(key)) {
                payload[key] = (value === '' || value === null) ? null : Number(value);
            } else if (value === '') {
                payload[key] = null;
            } else {
                payload[key] = value;
            }
        }

        await apiClient.put(`/api/admin/users/${user.value.id}`, payload);

        if (onUserUpdated.value && typeof onUserUpdated.value === 'function') {
            onUserUpdated.value();
        }
        uiStore.addNotification('User updated successfully.', 'success');
        uiStore.closeModal('adminUserEdit');
    } catch (error) {
        uiStore.addNotification(
            error.response?.data?.detail || 'Failed to update user.',
            'error'
        );
    } finally {
        isSaving.value = false;
    }
}

function openResetPasswordModal() {
    uiStore.openModal('resetPassword', {
        user: user.value,
        onPasswordReset: () => uiStore.closeModal('adminUserEdit'),
    });
}

async function generateResetLink() {
    if (!user.value?.id) return;
    isGeneratingLink.value = true;
    try {
        const response = await apiClient.post(`/api/admin/users/${user.value.id}/generate-reset-link`);
        uiStore.openModal('passwordResetLink', {
            username: user.value.username,
            link: response.data.reset_link,
        });
    } catch {
        uiStore.addNotification('Failed to generate reset link.', 'error');
    } finally {
        isGeneratingLink.value = false;
    }
}
</script>

<template>
    <GenericModal :modal-name="'adminUserEdit'" :title="user ? `Edit User: ${user.username}` : 'Edit User'">
        <template #body>
            <div v-if="loading" class="flex flex-col items-center justify-center py-20 gap-4">
                <IconAnimateSpin class="w-9 h-9 text-indigo-500" />
                <p class="text-sm font-bold" style="color: var(--text-dim);">Loading user configuration…</p>
            </div>

            <div v-else class="flex flex-col max-h-[70vh]">
                <!-- Section tabs -->
                <div class="px-6 pt-4 flex items-center gap-2 border-b shrink-0" style="border-color: var(--border-main);">
                    <button
                        v-for="tab in [
                            { id: 'config', label: 'Configuration' },
                            { id: 'password', label: 'Password' },
                        ]"
                        :key="tab.id"
                        type="button"
                        @click="activeSection = tab.id"
                        class="px-4 py-2 text-xs font-black uppercase tracking-wider rounded-t-lg transition-colors"
                        :class="activeSection === tab.id ? 'bg-indigo-600 text-white' : 'text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800'"
                    >
                        {{ tab.label }}
                    </button>
                </div>

                <!-- Configuration -->
                <div v-show="activeSection === 'config'" class="overflow-y-auto custom-scrollbar px-6 py-5 space-y-6">
                    <p v-if="configError" class="text-xs font-bold text-red-500">{{ configError }}</p>

                    <!-- Roles & status -->
                    <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
                        <div class="flex items-center justify-between p-3 rounded-lg" style="background-color: var(--bg-app);">
                            <span class="grow flex flex-col min-w-0">
                                <span class="text-sm font-medium" style="color: var(--text-main);">Administrator</span>
                                <span class="text-[11px]" style="color: var(--text-dim);">Full system access.</span>
                            </span>
                            <button @click="roleForm.is_admin = !roleForm.is_admin" type="button"
                                    class="relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200"
                                    :class="roleForm.is_admin ? 'bg-blue-600' : 'bg-gray-200 dark:bg-gray-600'">
                                <span :class="[roleForm.is_admin ? 'translate-x-5' : 'translate-x-0', 'pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition duration-200']"></span>
                            </button>
                        </div>
                        <div class="flex items-center justify-between p-3 rounded-lg" style="background-color: var(--bg-app);">
                            <span class="grow flex flex-col min-w-0">
                                <span class="text-sm font-medium" style="color: var(--text-main);">Moderator</span>
                                <span class="text-[11px]" style="color: var(--text-dim);">Can delete content.</span>
                            </span>
                            <button @click="roleForm.is_moderator = !roleForm.is_moderator" type="button"
                                    :disabled="roleForm.is_admin"
                                    class="relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200"
                                    :class="[roleForm.is_moderator ? 'bg-blue-600' : 'bg-gray-200 dark:bg-gray-600', roleForm.is_admin ? 'opacity-50 cursor-not-allowed' : '']">
                                <span :class="[roleForm.is_moderator ? 'translate-x-5' : 'translate-x-0', 'pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition duration-200']"></span>
                            </button>
                        </div>
                        <div class="flex items-center justify-between p-3 rounded-lg" style="background-color: var(--bg-app);">
                            <span class="grow flex flex-col min-w-0">
                                <span class="text-sm font-medium" style="color: var(--text-main);">Account Active</span>
                                <span class="text-[11px]" style="color: var(--text-dim);">Can log in.</span>
                            </span>
                            <button @click="roleForm.is_active = !roleForm.is_active" type="button"
                                    class="relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200"
                                    :class="roleForm.is_active ? 'bg-blue-600' : 'bg-gray-200 dark:bg-gray-600'">
                                <span :class="[roleForm.is_active ? 'translate-x-5' : 'translate-x-0', 'pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition duration-200']"></span>
                            </button>
                        </div>
                    </div>

                    <!-- Landing page -->
                    <div class="space-y-2">
                        <h3 class="text-sm font-black uppercase tracking-wider" style="color: var(--text-main);">Landing page</h3>
                        <div class="space-y-2">
                            <div v-for="group in landingGroups" :key="group.label" class="flex items-start gap-2">
                                <span class="w-16 shrink-0 pt-2 text-[9px] font-black uppercase tracking-widest" style="color: var(--text-dim);">{{ group.label }}</span>
                                <div class="flex flex-wrap gap-1.5">
                                    <button v-for="opt in group.options" :key="opt.value" type="button"
                                            @click="setConfig('first_page', opt.value)"
                                            class="px-2.5 py-1.5 rounded-lg border text-[11px] font-bold text-center transition-all"
                                            :class="config.first_page === opt.value ? 'ring-2 ring-indigo-400' : ''"
                                            :style="{
                                                borderColor: 'var(--border-main)',
                                                backgroundColor: config.first_page === opt.value ? 'var(--brand-primary)' : 'var(--bg-app)',
                                                color: config.first_page === opt.value ? 'var(--brand-text-on-primary)' : 'var(--text-main)',
                                            }">
                                        {{ opt.label }}
                                    </button>
                                </div>
                            </div>
                        </div>
                    </div>

                    <!-- Default models -->
                    <div class="space-y-2">
                        <h3 class="text-sm font-black uppercase tracking-wider" style="color: var(--text-main);">Default models</h3>
                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                            <div v-for="m in MODEL_MODALITIES" :key="m.key" class="flex flex-col gap-1">
                                <label class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">{{ m.label }}</label>
                                <select class="input-field text-xs"
                                        :value="config[m.key] || ''"
                                        @change="setConfig(m.key, $event.target.value || null)">
                                    <option value="">- Binding default -</option>
                                    <option v-for="opt in modelOptions(m.key)" :key="opt.id" :value="opt.id">
                                        {{ opt.label }}
                                    </option>
                                </select>
                            </div>
                        </div>
                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                            <div class="flex flex-col gap-1">
                                <label class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">Context Size Override</label>
                                <input type="number" class="input-field text-xs" placeholder="e.g. 4096"
                                       :value="config.llm_ctx_size ?? ''"
                                       @input="setConfig('llm_ctx_size', $event.target.value)" />
                            </div>
                            <div class="flex flex-col gap-1">
                                <label class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">Default Vectorizer</label>
                                <input type="text" class="input-field text-xs" placeholder="e.g. st:all-MiniLM-L6-v2"
                                       :value="config.safe_store_vectorizer ?? ''"
                                       @input="setConfig('safe_store_vectorizer', $event.target.value)" />
                            </div>
                        </div>
                    </div>

                    <!-- Capabilities -->
                    <div class="space-y-3">
                        <h3 class="text-sm font-black uppercase tracking-wider" style="color: var(--text-main);">Capabilities</h3>
                        <div v-for="grp in CAPABILITY_GROUPS" :key="grp.label" class="space-y-1.5">
                            <h4 class="text-[10px] font-black uppercase tracking-widest" style="color: var(--text-dim);">{{ grp.label }}</h4>
                            <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-1.5">
                                <!-- Only render a capability the user record actually exposes. -->
                                <template v-for="cap in grp.fields" :key="cap.key">
                                    <label v-if="cap.key in config"
                                           class="flex items-center justify-between gap-2 px-3 py-1.5 rounded-lg cursor-pointer text-xs"
                                           style="background-color: var(--bg-app);">
                                        <span class="truncate" style="color: var(--text-main);">{{ cap.label }}</span>
                                        <input type="checkbox" class="checkbox shrink-0"
                                               :checked="!!config[cap.key]"
                                               @change="setConfig(cap.key, $event.target.checked)" />
                                    </label>
                                </template>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- Password -->
                <div v-show="activeSection === 'password'" class="overflow-y-auto custom-scrollbar px-6 py-6 space-y-4">
                    <h3 class="text-base font-semibold" style="color: var(--text-main);">Password Management</h3>
                    <div class="flex flex-col sm:flex-row gap-4">
                        <button type="button" @click="openResetPasswordModal" class="btn btn-warning flex-1">
                            Reset Password…
                        </button>
                        <button type="button" @click="generateResetLink" class="btn btn-secondary flex-1" :disabled="isGeneratingLink">
                            {{ isGeneratingLink ? 'Generating…' : 'Generate Reset Link…' }}
                        </button>
                    </div>
                </div>
            </div>
        </template>
        <template #footer>
            <div class="flex justify-end space-x-3">
                <button type="button" class="btn btn-secondary" @click="uiStore.closeModal('adminUserEdit')">Cancel</button>
                <button type="button" class="btn btn-primary" :disabled="isSaving || loading" @click="handleSubmit">
                    {{ isSaving ? 'Saving…' : 'Save Changes' }}
                </button>
            </div>
        </template>
    </GenericModal>
</template>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>

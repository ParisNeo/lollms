<!-- frontend/webui/src/components/admin/bindings/BindingModelsManager.vue -->
<script setup>
import { ref, watch, computed, onMounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useUiStore } from '../../../stores/ui';
import { useAdminStore } from '../../../stores/admin';
import { useDataStore } from '../../../stores/data';
import { useTasksStore } from '../../../stores/tasks';
import IconSparkles from '../../../assets/icons/IconSparkles.vue';
import IconAnimateSpin from '../../../assets/icons/IconAnimateSpin.vue';
import IconArrowUpTray from '../../../assets/icons/IconArrowUpTray.vue';
import IconPhoto from '../../../assets/icons/IconPhoto.vue';
import IconCpuChip from '../../../assets/icons/IconCpuChip.vue';
import IconDatabase from '../../../assets/icons/IconDatabase.vue';
import IconEye from '../../../assets/icons/IconEye.vue';
import IconPlus from '../../../assets/icons/IconPlus.vue';
import IconTrash from '../../../assets/icons/IconTrash.vue';
import IconCheckCircle from '../../../assets/icons/IconCheckCircle.vue';
import IconCircle from '../../../assets/icons/IconCircle.vue';
import IconArrowPath from '../../../assets/icons/IconArrowPath.vue';
import apiClient from '../../../services/api';
import {
    buildDefaultProfilePayload,
    collectTakenProfileNames,
    resolveBindingAction,
} from './bindingConfigs';

const props = defineProps({
    binding: { type: Object, required: false, default: null },
    bindingType: { type: String, default: 'llm' } // 'llm', 'tti', 'tts', 'stt', 'ttv', 'ttm', 'rag'
});

const uiStore = useUiStore();
const adminStore = useAdminStore();
const dataStore = useDataStore();
const tasksStore = useTasksStore();
const { 
    bindings, ttiBindings, ttsBindings, sttBindings,
    ttvBindings, ttmBindings, ragBindings,
    globalSettings, availableBindingTypes, availableTtiBindingTypes, 
    availableTtsBindingTypes
} = storeToRefs(adminStore);

// Cross-Binding vs Single-Binding Mode
const isCrossBindingMode = computed(() => !props.binding);

const activeBindingList = computed(() => {
    switch (props.bindingType) {
        case 'tti': return (ttiBindings.value || []).filter(b => b.is_active);
        case 'tts': return (ttsBindings.value || []).filter(b => b.is_active);
        case 'stt': return (sttBindings.value || []).filter(b => b.is_active);
        case 'ttv': return (ttvBindings.value || []).filter(b => b.is_active);
        case 'ttm': return (ttmBindings.value || []).filter(b => b.is_active);
        case 'rag': return (ragBindings.value || []).filter(b => b.is_active);
        default: return (bindings.value || []).filter(b => b.is_active);
    }
});

const selectedBindingFilter = ref('ALL');
const targetBindingId = ref(null);

const currentActiveBinding = computed(() => {
    if (props.binding) return props.binding;
    if (targetBindingId.value) {
        return activeBindingList.value.find(b => b.id === targetBindingId.value) || activeBindingList.value[0] || null;
    }
    return activeBindingList.value[0] || null;
});
const { tasks } = storeToRefs(tasksStore);

const isLoading = ref(true);
const isRefreshing = ref(false);
const isSaving = ref(false);
const isSettingBindingDefault = ref(false);
const isSettingGlobalDefault = ref(false);
const isSettingBeginnerDefault = ref(false);
const isFetchingCtxSize = ref(false);
const iconGenerationTaskId = ref(null);
const isSubmittingIconRequest = ref(false);
const fileInput = ref(null);

const models = ref([]);
const selectedModel = ref(null);
const searchTerm = ref('');
const modelParameters = ref([]);
const allUniversalProfiles = ref({});

// Context-size field aliases across bindings' description.yaml. Every one of
// these is a synonym for the standard "Forced Context Window" control, so:
//   * they must never render a second, duplicate input in the dynamic schema,
//   * their stored value must be mirrored onto ctx_size/forced_context_size so
//     the model loader (and /v1/context_size) see the fused value,
//   * the drawer must read them back into ctx_size/forced_context_size when a
//     profile was written with only the alias key set.
const CTX_FIELD_ALIASES = [
    'ctx_size',
    'forced_context_size',
    'n_ctx',
    'context_size',
    'ctx_length',
    'n_ctx_train',
];

const isSmartRouter = computed(() => {
    const b = currentActiveBinding.value;
    return b?.name === 'smart_router' || b?.alias === 'smart_router';
});

const isTtiConfigured = computed(() => ttiBindings.value && ttiBindings.value.some(b => b.is_active));

const isAutoCreating = ref(false);
const modelsByBinding = ref({});

async function handleAutoCreateProfiles() {
    const activeB = currentActiveBinding.value;
    if (!activeB) return;
    isAutoCreating.value = true;
    try {
        const res = await adminStore.autoCreateProfilesForBinding(activeB.id, props.bindingType);
        uiStore.addNotification(res.message || `Created profiles for ${activeB.alias}`, 'success');
        await Promise.allSettled([
            fetchModels(),
            fetchUniversalProfiles()
        ]);
    } catch (e) {
        console.error(e);
        uiStore.addNotification(e.response?.data?.detail || 'Failed to auto-create profiles.', 'error');
    } finally {
        isAutoCreating.value = false;
    }
}

// ── Explicit bulk + per-row profile building ────────────────────────────────
// Small state bucket so each row can show its own spinner and the bulk button
// can show a single global one. All naming / vision / ctx defaults come from
// bindingConfigs so this legacy manager matches the zoo and profiles grid
// exactly.
const quickCreatingName = ref(null);
const isBulkCreating = ref(false);

function resolveSaveAliasFn() {
    return resolveBindingAction(adminStore, props.bindingType, 'saveAlias');
}

function buildProfileAliasForModel(activeB, modelName, taken) {
    return buildDefaultProfilePayload(activeB, props.bindingType, modelName, taken);
}

// Single click on a model row: create-and-save its profile immediately so the
// user doesn't have to open the editor. Keeps the row spinner while in flight.
async function quickCreateProfile(model) {
    const activeB = currentActiveBinding.value;
    if (!activeB) return;
    const modelName = model?.original_model_name || model?.name;
    if (!modelName) return;
    if (quickCreatingName.value) return; // serialize

    const saveFn = resolveSaveAliasFn();
    if (!saveFn) {
        uiStore.addNotification('Profile creation is not supported for this modality.', 'warning');
        return;
    }

    quickCreatingName.value = modelName;
    try {
        const taken = collectTakenProfileNames(activeB);
        const payload = buildProfileAliasForModel(activeB, modelName, taken);
        await saveFn(activeB.id, payload);
        uiStore.addNotification(`Profile '${payload.alias.title}' created.`, 'success');
        await Promise.allSettled([fetchModels(), fetchUniversalProfiles()]);
    } catch (e) {
        console.error('Quick profile creation failed:', e);
        uiStore.addNotification(e?.response?.data?.detail || 'Failed to create profile.', 'error');
    } finally {
        quickCreatingName.value = null;
    }
}

// Bulk-build profiles for every unaliased engine model currently visible.
// Uses the same defaults/naming as quickCreateProfile so behaviour is
// predictable across the two entry points.
async function bulkBuildProfiles() {
    const activeB = currentActiveBinding.value;
    if (!activeB) return;
    const targets = filteredModels.value.map(m => m?.original_model_name || m?.name).filter(Boolean);
    if (targets.length === 0) {
        uiStore.addNotification('No unaliased models to build profiles for.', 'info');
        return;
    }

    const saveFn = resolveSaveAliasFn();
    if (!saveFn) {
        uiStore.addNotification('Profile creation is not supported for this modality.', 'warning');
        return;
    }

    isBulkCreating.value = true;
    const taken = collectTakenProfileNames(activeB);
    let created = 0;
    let failed = 0;
    for (const modelName of targets) {
        try {
            const payload = buildProfileAliasForModel(activeB, modelName, taken);
            await saveFn(activeB.id, payload);
            created += 1;
        } catch (e) {
            console.warn(`Bulk profile creation failed for '${modelName}':`, e);
            failed += 1;
        }
    }
    isBulkCreating.value = false;
    await Promise.allSettled([fetchModels(), fetchUniversalProfiles()]);
    if (created > 0) {
        uiStore.addNotification(
            `Created ${created} profile(s)${failed ? ` · ${failed} failed` : ''}.`,
            failed ? 'warning' : 'success'
        );
    } else if (failed > 0) {
        uiStore.addNotification('Failed to build profiles. Check server logs.', 'error');
    }
}

function isProfileModelMissing(item) {
    if (!item) return false;
    const prof = item.alias || item;

    // 1. Explicit backend availability flag
    if (prof.is_available === false || prof.is_online === false) return true;

    // 2. Missing target model name
    const targetModel = prof.model_name || item.original_model_name;
    if (!targetModel) return true;

    // 3. Smart router pool check
    if (prof.binding_name === 'smart_router' || item.binding_alias === 'smart_router') {
        const selected = prof.selected_model_profiles || [];
        return selected.length === 0;
    }

    // 4. Verify binding connection is active
    const bAlias = item.binding_alias || prof.binding_alias;
    if (bAlias && activeBindingList.value.length > 0) {
        const bindingRecord = activeBindingList.value.find(b => b.alias === bAlias);
        if (!bindingRecord || !bindingRecord.is_active) return true;
    }

    // 5. Scoped check: Only compare against models of the profile's OWN binding
    if (bAlias && modelsByBinding.value[bAlias] && modelsByBinding.value[bAlias].length > 0) {
        return !modelsByBinding.value[bAlias].some(m => (m.original_model_name || m.name || m) === targetModel);
    }

    return false;
}

const availableVisionProfiles = computed(() => {
    const list = [];
    if (allUniversalProfiles.value && typeof allUniversalProfiles.value === 'object') {
        for (const [profId, prof] of Object.entries(allUniversalProfiles.value)) {
            if (prof.vision_enabled || prof.has_vision) {
                list.push({
                    id: profId,
                    name: prof.title ? `${prof.title} (${profId})` : profId,
                    bindingAlias: prof.binding_alias || profId.split('/')[0]
                });
            }
        }
    }
    if (dataStore.availableLLMModelsGrouped && Array.isArray(dataStore.availableLLMModelsGrouped)) {
        for (const group of dataStore.availableLLMModelsGrouped) {
            if (group.items && Array.isArray(group.items)) {
                for (const item of group.items) {
                    if (item.vision_enabled || item.has_vision) {
                        if (!list.some(p => p.id === item.id)) {
                            list.push({
                                id: item.id,
                                name: item.name ? `${item.name} (${item.id})` : item.id,
                                bindingAlias: group.label || item.id.split('/')[0]
                            });
                        }
                    }
                }
            }
        }
    }
    return list.sort((a, b) => a.name.localeCompare(b.name));
});

const availableVisionProfilesGrouped = computed(() => {
    const groups = {};
    for (const item of availableVisionProfiles.value) {
        const groupKey = item.bindingAlias || item.id.split('/')[0] || 'Other Models';
        if (!groups[groupKey]) {
            groups[groupKey] = [];
        }
        groups[groupKey].push(item);
    }
    return Object.entries(groups).map(([label, items]) => ({ label, items }));
});

const customTargetModel = ref(false);

const getInitialFormState = () => ({
    icon: '',
    title: '',
    name: '',
    model_name: '',
    description: '',
    has_vision: true,
    vision_enabled: true,
    ctx_size: null,
    forced_context_size: null,
    temperature: null,
    top_k: null,
    top_p: null,
    repeat_penalty: null,
    repeat_last_n: null,
    allow_parameters_override: true,
    reasoning_activation: false,
    reasoning_effort: null,
    reasoning_summary: false,
    routing_strategy: 'balanced',
    selected_model_profiles: [],
    routing_config: {
        description: '',
        complexity_tier: 2,
        cost_per_1k_tokens: 0.0,
        avg_latency_ms: 200,
        priority: 1
    },
    vlm_model_profile: ''
});

const form = ref(getInitialFormState());
const associatedModel = ref('');

const currentIconGenerationTask = computed(() => {
    if (!iconGenerationTaskId.value) return null;
    return tasks.value.find(t => t.id === iconGenerationTaskId.value);
});

const isGeneratingIcon = computed(() => {
    if (isSubmittingIconRequest.value) return true;
    return currentIconGenerationTask.value ? ['pending', 'running'].includes(currentIconGenerationTask.value.status) : false;
});

watch(currentIconGenerationTask, (newTask) => {
    if (!newTask) return;
    if (newTask.status === 'completed') {
        let result = newTask.result;
        if (result && typeof result === 'string') { 
            try { result = JSON.parse(result); } catch (e) { /* ignore */ } 
        }
        let b64 = (result && typeof result === 'object' && result.icon_base64) 
            ? result.icon_base64 
            : (typeof result === 'string' ? result : null);
        if (b64) {
            form.value.icon = b64.startsWith('data:image') ? b64 : `data:image/png;base64,${b64}`;
            uiStore.addNotification('Icon generated successfully!', 'success');
        } else {
            uiStore.addNotification('Icon generation completed.', 'warning');
        }
        iconGenerationTaskId.value = null;
    } else if (newTask.status === 'failed' || newTask.status === 'cancelled') {
        uiStore.addNotification(`Icon generation failed: ${newTask.error || 'Unknown error.'}`, 'error');
        iconGenerationTaskId.value = null;
    }
});

const configuredAliases = computed(() => {
    if (isCrossBindingMode.value) {
        const list = [];
        for (const [profId, prof] of Object.entries(allUniversalProfiles.value)) {
            if (selectedBindingFilter.value !== 'ALL' && prof.binding_alias !== selectedBindingFilter.value) {
                continue;
            }
            list.push({
                original_model_name: prof.original_model_name || prof.model_name || profId.split('/')[1] || profId,
                binding_id: prof.binding_id,
                binding_alias: prof.binding_alias,
                id: profId,
                alias: {
                    ...prof,
                    title: prof.title || prof.name || profId,
                    model_name: prof.model_name
                }
            });
        }
        return list.sort((a, b) => (a.alias.title || '').localeCompare(b.alias.title || ''));
    }

    let aliases = props.binding?.model_aliases || {};
    if (typeof aliases === 'string') {
        try { aliases = JSON.parse(aliases); } catch (e) { aliases = {}; }
    }
    if (!aliases || typeof aliases !== 'object') return [];
    return Object.entries(aliases).map(([model_name, alias_data]) => {
        const data = typeof alias_data === 'object' ? alias_data : { title: String(alias_data) };
        return {
            original_model_name: model_name,
            binding_id: props.binding.id,
            binding_alias: props.binding.alias,
            alias: data
        };
    }).sort((a, b) => (a.alias.title || '').localeCompare(b.alias.title || ''));
});

const filteredConfiguredAliases = computed(() => {
    if (!searchTerm.value) return configuredAliases.value;
    const lowerSearch = searchTerm.value.toLowerCase();
    return configuredAliases.value.filter(item => 
        item.original_model_name.toLowerCase().includes(lowerSearch) || 
        (item.alias?.title || '').toLowerCase().includes(lowerSearch)
    );
});

const filteredModels = computed(() => {
    if (isSmartRouter.value) return [];
    if (!Array.isArray(models.value)) return [];
    const aliasedKeys = new Set(configuredAliases.value.map(a => a.original_model_name));
    // Also treat a model as profiled when any profile entry targets it through
    // its engine ``model_name`` (a custom-named profile whose dict key differs).
    for (const a of configuredAliases.value) {
        if (a?.alias?.model_name) aliasedKeys.add(a.alias.model_name);
        if (a?.alias?.original_model_name) aliasedKeys.add(a.alias.original_model_name);
    }
    const unaliased = models.value.filter(
        (m) => m && !(typeof m === 'object' && m.alias) && !aliasedKeys.has(m.original_model_name)
    );

    if (!searchTerm.value) return unaliased;
    const lowerSearch = searchTerm.value.toLowerCase();
    return unaliased.filter(m => 
        m && (m.original_model_name || '').toLowerCase().includes(lowerSearch)
    );
});

const filteredModelParameters = computed(() => {
    return modelParameters.value.filter(
        param =>
            param.name !== 'model_name' &&
            param.name !== 'model' &&
            // Only per-model launch knobs (profile tier) belong in the per-model
            // configuration form. Selection-tier fields (group === 'model') must
            // never leak here.
            param.group !== 'model' &&
            // Context-size aliases are driven exclusively by the standard
            // "Forced Context Window" input — never render a duplicate.
            !CTX_FIELD_ALIASES.includes(param.name)
    );
});

function selectModelByName(modelName) {
    const foundInConfigured = configuredAliases.value.find(c => c.original_model_name === modelName || c.id === modelName);
    if (foundInConfigured) {
        selectModel(foundInConfigured);
        return;
    }
    const model = models.value.find(m => m.original_model_name === modelName);
    if (model) {
        selectModel(model);
    } else {
        const activeB = currentActiveBinding.value;
        let aliases = activeB?.model_aliases || {};
        if (typeof aliases === 'string') {
            try { aliases = JSON.parse(aliases); } catch (e) { aliases = {}; }
        }
        const synthesizedModel = {
            original_model_name: modelName,
            binding_id: activeB?.id,
            binding_alias: activeB?.alias,
            alias: aliases[modelName] || {}
        };
        selectModel(synthesizedModel);
    }
}

const globalDefaultModel = computed(() => {
    let settingKey = 'default_lollms_model_name';
    if (props.bindingType === 'tti') settingKey = 'default_tti_binding_model';
    else if (props.bindingType === 'tts') settingKey = 'default_tts_binding_model';
    else if (props.bindingType === 'stt') settingKey = 'default_stt_binding_model';
    else if (props.bindingType === 'ttv') settingKey = 'default_ttv_binding_model';
    else if (props.bindingType === 'ttm') settingKey = 'default_ttm_binding_model';
    else if (props.bindingType === 'rag') settingKey = 'default_safe_store_vectorizer';
    const setting = globalSettings.value.find(s => s.key === settingKey);
    return setting ? setting.value : null;
});

const isCurrentBindingDefault = computed(() => {
    const activeB = currentActiveBinding.value;
    return Boolean(selectedModel.value && activeB && selectedModel.value.original_model_name === activeB.default_model_name);
});

const isCurrentGlobalDefault = computed(() => {
    const activeB = currentActiveBinding.value;
    return Boolean(selectedModel.value && activeB && `${activeB.alias}/${selectedModel.value.original_model_name}` === globalDefaultModel.value);
});

const isCurrentBeginnerDefault = computed(() => {
    const activeB = currentActiveBinding.value;
    if (!selectedModel.value || !activeB || props.bindingType !== 'llm') return false;
    const fullModelName = `${activeB.alias}/${selectedModel.value.original_model_name}`;
    const setting = globalSettings.value.find(s => s.key === 'default_lollms_model_name_beginner');
    return setting ? setting.value === fullModelName : false;
});

function isBindingDefault(itemOrName) {
    const modelName = (typeof itemOrName === 'object' && itemOrName !== null) ? itemOrName.original_model_name : itemOrName;
    const bAlias = (typeof itemOrName === 'object' && itemOrName !== null) ? itemOrName.binding_alias : currentActiveBinding.value?.alias;
    const targetB = activeBindingList.value.find(b => b.alias === bAlias) || currentActiveBinding.value;
    return Boolean(targetB && modelName && targetB.default_model_name === modelName);
}

function isGlobalDefault(itemOrName) {
    const modelName = (typeof itemOrName === 'object' && itemOrName !== null) ? itemOrName.original_model_name : itemOrName;
    const bAlias = (typeof itemOrName === 'object' && itemOrName !== null) ? itemOrName.binding_alias : currentActiveBinding.value?.alias;
    return Boolean(bAlias && modelName && `${bAlias}/${modelName}` === globalDefaultModel.value);
}

async function fetchUniversalProfiles() {
    try {
        const res = await apiClient.get('/api/admin/universal-profiles', {
            params: { modality: props.bindingType }
        });
        allUniversalProfiles.value = res.data.profiles || {};
    } catch (e) {
        console.error("Failed to fetch universal profiles:", e);
    }
}

async function forceRefreshModels() {
    isRefreshing.value = true;
    try {
        await Promise.allSettled([
            fetchModels(),
            fetchUniversalProfiles(),
            dataStore.refreshAllModels()
        ]);
        uiStore.addNotification('Available models and universal profiles refreshed.', 'success');
    } catch (e) {
        console.error("Refresh models failed:", e);
        uiStore.addNotification('Failed to refresh models.', 'error');
    } finally {
        isRefreshing.value = false;
    }
}

async function fetchModels() {
    const targetBinding = currentActiveBinding.value;
    if (!targetBinding) { isLoading.value = false; models.value = []; return; }
    isLoading.value = true;
    try {
        let res = [];
        switch (props.bindingType) {
            case 'llm': res = await adminStore.fetchBindingModels(targetBinding.id); break;
            case 'tti': res = await adminStore.fetchTtiBindingModels(targetBinding.id); break;
            case 'tts': res = await adminStore.fetchTtsBindingModels(targetBinding.id); break;
            case 'stt': res = await adminStore.fetchSttBindingModels(targetBinding.id); break;
            case 'ttv': res = await adminStore.fetchTtvBindingModels(targetBinding.id); break;
            case 'ttm': res = await adminStore.fetchTtmBindingModels(targetBinding.id); break;
            case 'rag': res = await adminStore.fetchRagBindingModels(targetBinding.id); break;
            default: res = [];
        }
        const modelList = Array.isArray(res) ? res : [];
        models.value = modelList;
        if (targetBinding.alias) {
            modelsByBinding.value[targetBinding.alias] = modelList;
        }
    } catch (e) {
        models.value = [];
    } finally {
        isLoading.value = false;
    }
}

function selectModel(model) {
    selectedModel.value = model;
    associatedModel.value = model.original_model_name;
    customTargetModel.value = false;

    if (model.binding_id) {
        targetBindingId.value = model.binding_id;
    } else if (model.binding_alias) {
        const matchedBinding = activeBindingList.value.find(b => b.alias === model.binding_alias);
        if (matchedBinding) targetBindingId.value = matchedBinding.id;
    }

    const rawAlias = (model.alias && typeof model.alias === 'object') ? model.alias : {};

    // Fuse the standard context-size fields with any alias key a binding may
    // have written instead (n_ctx / context_size / n_ctx_train / …). Without
    // this, a profile saved via a dynamic schema field shows an empty context
    // window in the standard control even though the engine uses it.
    const rawCtxFromAliases = CTX_FIELD_ALIASES.reduce((acc, key) => {
        if (acc !== null) return acc;
        const v = rawAlias[key];
        if (v === undefined || v === null || v === '') return acc;
        const n = Number(v);
        return Number.isFinite(n) ? n : acc;
    }, null);
    const resolvedCtxSize = rawAlias.forced_context_size
        ?? rawAlias.ctx_size
        ?? rawCtxFromAliases
        ?? null;

    const newForm = { 
        ...getInitialFormState(), 
        ...rawAlias,
        title: rawAlias.title || rawAlias.name || (props.bindingType === 'llm' ? model.original_model_name : ''),
        model_name: rawAlias.model_name || model.original_model_name,
        has_vision: rawAlias.vision_enabled ?? rawAlias.has_vision ?? false,
        vision_enabled: rawAlias.vision_enabled ?? rawAlias.has_vision ?? false,
        ctx_size: resolvedCtxSize,
        forced_context_size: resolvedCtxSize,
        routing_strategy: rawAlias.routing_strategy || 'balanced',
        selected_model_profiles: Array.isArray(rawAlias.selected_model_profiles) ? [...rawAlias.selected_model_profiles] : [],
        routing_config: {
            description: rawAlias.routing_config?.description || '',
            complexity_tier: rawAlias.routing_config?.complexity_tier || 2,
            cost_per_1k_tokens: rawAlias.routing_config?.cost_per_1k_tokens || 0.0,
            avg_latency_ms: rawAlias.routing_config?.avg_latency_ms || 200,
            priority: rawAlias.routing_config?.priority || 1
        },
        vlm_model_profile: rawAlias.vlm_model_profile || ''
    };

    if (props.bindingType === 'llm' && !newForm.name) {
        newForm.name = newForm.title || model.original_model_name;
    }

    form.value = newForm;
    fetchModels();
}

function addNewProfile() {
    const defaultKey = `profile_${Date.now().toString(36)}`;
    const defaultTargetModel = (models.value && models.value.length > 0) ? models.value[0].original_model_name : '';
    const activeB = currentActiveBinding.value;
    const newProfile = {
        original_model_name: defaultKey,
        binding_id: activeB?.id,
        binding_alias: activeB?.alias,
        alias: {
            title: isSmartRouter.value ? 'New Smart Routing Group' : 'New Model Profile',
            model_name: defaultTargetModel,
            description: isSmartRouter.value ? 'Custom routed model profile' : '',
            routing_strategy: 'balanced',
            selected_model_profiles: []
        }
    };
    selectModel(newProfile);
}

function addNewRoutingGroup() {
    addNewProfile();
}

function toggleProfileInGroup(profId) {
    const list = [...form.value.selected_model_profiles];
    const idx = list.indexOf(profId);
    if (idx > -1) {
        list.splice(idx, 1);
    } else {
        list.push(profId);
    }
    form.value.selected_model_profiles = list;
}

async function fetchCtxSize() {
    const activeB = currentActiveBinding.value;
    if (!selectedModel.value || !activeB || props.bindingType !== 'llm') return;
    isFetchingCtxSize.value = true;
    try {
        const size = await adminStore.getModelCtxSize(activeB.id, selectedModel.value.original_model_name);
        if (size !== null) {
            form.value.ctx_size = size;
            form.value.forced_context_size = size;
        }
    } finally {
        isFetchingCtxSize.value = false;
    }
}

async function generateIcon() {
    if (!form.value.title && !selectedModel.value.original_model_name) {
        uiStore.addNotification('Please provide an Alias Title to generate an icon.', 'warning');
        return;
    }
    isSubmittingIconRequest.value = true;
    iconGenerationTaskId.value = null; 
    try {
        const modelIdentifier = form.value.title || selectedModel.value.original_model_name;
        const prompt = `a high-quality, abstract, minimalist, vector logo for an AI model named "${modelIdentifier}". Description: ${form.value.description || 'General purpose model.'}`;
        const task = await adminStore.generateIconForModel(prompt);
        if (task?.id) {
            iconGenerationTaskId.value = task.id;
            uiStore.addNotification('Icon generation started...', 'info');
        }
    } finally {
        isSubmittingIconRequest.value = false;
    }
}

async function saveAlias() {
    const activeB = currentActiveBinding.value;
    if (!selectedModel.value || !activeB) return;
    isSaving.value = true;
    try {
        const payload = { ...form.value };
        payload.vision_enabled = Boolean(payload.has_vision);

        // Resolve the effective context window from every possible source:
        //   1. the standard ctx_size input (primary),
        //   2. the forced_context_size input (kept in sync by the UI),
        //   3. any alias key a binding may write to (n_ctx / context_size / …).
        // Then write back ALL of them so the backend, the universal profile
        // resolver and the model loader (set_forced_ctx_size) all see the same
        // fused value instead of a mix of null/aliased keys.
        const pickCtx = (v) => {
            if (v === undefined || v === null || v === '') return null;
            const n = Number(v);
            return Number.isFinite(n) && n > 0 ? n : null;
        };
        let ctxVal = pickCtx(payload.ctx_size);
        if (ctxVal === null) ctxVal = pickCtx(payload.forced_context_size);
        if (ctxVal === null) {
            for (const key of CTX_FIELD_ALIASES) {
                ctxVal = pickCtx(payload[key]);
                if (ctxVal !== null) break;
            }
        }
        payload.ctx_size = ctxVal;
        payload.forced_context_size = ctxVal;
        // Mirror onto every alias key that is already present on the form so a
        // binding that reads its native parameter name (n_ctx, n_ctx_train, …)
        // gets the same authoritative value.
        for (const key of CTX_FIELD_ALIASES) {
            if (key === 'ctx_size' || key === 'forced_context_size') continue;
            if (Object.prototype.hasOwnProperty.call(payload, key)) {
                payload[key] = ctxVal;
            }
        }

        const targetModel = form.value.model_name || selectedModel.value.original_model_name;
        payload.model_name = targetModel;

        let aliasPayload = { 
            original_model_name: selectedModel.value.original_model_name, 
            new_model_name: selectedModel.value.original_model_name, 
            alias: payload 
        };

        if (props.bindingType === 'llm') {
            if (payload.title) payload.name = payload.title;
            ['temperature', 'top_k', 'top_p', 'repeat_penalty', 'repeat_last_n'].forEach(key => {
                const value = payload[key];
                payload[key] = (value === '' || value === null || isNaN(parseFloat(value))) ? null : Number(value);
            });
            await adminStore.saveModelAlias(activeB.id, aliasPayload);
        } else if (props.bindingType === 'tti') {
            await adminStore.saveTtiModelAlias(activeB.id, aliasPayload);
        } else if (props.bindingType === 'tts') {
            await adminStore.saveTtsModelAlias(activeB.id, aliasPayload);
        } else if (props.bindingType === 'stt') {
            await adminStore.saveSttModelAlias(activeB.id, aliasPayload);
        } else if (props.bindingType === 'ttv') {
            await adminStore.saveTtvModelAlias(activeB.id, aliasPayload);
        } else if (props.bindingType === 'ttm') {
            await adminStore.saveTtmModelAlias(activeB.id, aliasPayload);
        } else if (props.bindingType === 'rag') {
            await adminStore.saveRagModelAlias(activeB.id, aliasPayload);
        }
        await fetchModels();
        await fetchUniversalProfiles();
        uiStore.addNotification('Universal profile saved successfully.', 'success');
    } catch (e) {
        console.error("Save alias failed:", e);
        uiStore.addNotification(e.response?.data?.detail || 'Failed to save model profile.', 'error');
    } finally {
        isSaving.value = false;
    }
}

async function deleteSpecificAlias(modelKey, bindingId = null) {
    const targetBId = bindingId || currentActiveBinding.value?.id;
    if (!targetBId) return;

    if (await uiStore.showConfirmation({ 
        title: 'Delete Profile?', 
        message: `Remove the profile configuration for '${modelKey}'?`, 
        confirmText: 'Delete' 
    })) {
        isSaving.value = true;
        try {
            switch (props.bindingType) {
                case 'llm': await adminStore.deleteModelAlias(targetBId, modelKey); break;
                case 'tti': await adminStore.deleteTtiModelAlias(targetBId, modelKey); break;
                case 'tts': await adminStore.deleteTtsModelAlias(targetBId, modelKey); break;
                case 'stt': await adminStore.deleteSttModelAlias(targetBId, modelKey); break;
                case 'ttv': await adminStore.deleteTtvModelAlias(targetBId, modelKey); break;
                case 'ttm': await adminStore.deleteTtmModelAlias(targetBId, modelKey); break;
                case 'rag': await adminStore.deleteRagModelAlias(targetBId, modelKey); break;
            }
            await fetchModels();
            await fetchUniversalProfiles();
            if (selectedModel.value && selectedModel.value.original_model_name === modelKey) {
                const remaining = configuredAliases.value[0] || null;
                if (remaining) {
                    selectModel(remaining);
                } else {
                    selectedModel.value = null;
                    form.value = getInitialFormState();
                }
            }
            uiStore.addNotification('Profile deleted successfully.', 'success');
        } catch (e) {
            console.error("Delete failed:", e);
            uiStore.addNotification('Failed to delete profile.', 'error');
        } finally {
            isSaving.value = false;
        }
    }
}

async function deleteAlias() {
    if (!selectedModel.value) return;
    await deleteSpecificAlias(selectedModel.value.original_model_name, selectedModel.value.binding_id);
}

async function setAsBindingDefault() {
    const activeB = currentActiveBinding.value;
    if (!selectedModel.value || !activeB) return;
    isSettingBindingDefault.value = true;
    try {
        const payload = { default_model_name: selectedModel.value.original_model_name };
        switch (props.bindingType) {
            case 'llm': await adminStore.updateBinding(activeB.id, payload); break;
            case 'tti': await adminStore.updateTtiBinding(activeB.id, payload); break;
            case 'tts': await adminStore.updateTtsBinding(activeB.id, payload); break;
            case 'stt': await adminStore.updateSttBinding(activeB.id, payload); break;
            case 'rag': await adminStore.updateRagBinding(activeB.id, payload); break;
        }
        uiStore.addNotification(`Default profile updated for '${activeB.alias}'.`, 'success');
    } finally {
        isSettingBindingDefault.value = false;
    }
}

async function setAsGlobalDefault() {
    const activeB = currentActiveBinding.value;
    if (!selectedModel.value || !activeB) return;
    isSettingGlobalDefault.value = true;
    try {
        const fullModelName = `${activeB.alias}/${selectedModel.value.original_model_name}`;
        if (props.bindingType === 'rag') {
            await adminStore.updateGlobalSettings({ 'default_safe_store_vectorizer': fullModelName });
            uiStore.addNotification('Global default RAG vectorizer profile updated.', 'success');
        } else if (props.bindingType === 'tti') {
            await adminStore.updateGlobalSettings({ 'default_tti_binding_model': fullModelName });
            uiStore.addNotification('Global default TTI model profile updated.', 'success');
        } else if (props.bindingType === 'tts') {
            await adminStore.updateGlobalSettings({ 'default_tts_binding_model': fullModelName });
            uiStore.addNotification('Global default TTS model profile updated.', 'success');
        } else if (props.bindingType === 'stt') {
            await adminStore.updateGlobalSettings({ 'default_stt_binding_model': fullModelName });
            uiStore.addNotification('Global default STT model profile updated.', 'success');
        } else if (props.bindingType === 'ttv') {
            await adminStore.updateGlobalSettings({ 'default_ttv_binding_model': fullModelName });
            uiStore.addNotification('Global default TTV model profile updated.', 'success');
        } else if (props.bindingType === 'ttm') {
            await adminStore.updateGlobalSettings({ 'default_ttm_binding_model': fullModelName });
            uiStore.addNotification('Global default TTM model profile updated.', 'success');
        } else if (props.bindingType === 'llm') {
            await adminStore.updateGlobalSettings({ 'default_lollms_model_name': fullModelName });
            uiStore.addNotification('Global default model profile updated.', 'success');
        }
    } finally {
        isSettingGlobalDefault.value = false;
    }
}

async function setAsBeginnerDefault() {
    const activeB = currentActiveBinding.value;
    if (!selectedModel.value || !activeB || props.bindingType !== 'llm') return;
    isSettingBeginnerDefault.value = true;
    try {
        const fullModelName = `${activeB.alias}/${selectedModel.value.original_model_name}`;
        const response = await adminStore.setAsBeginnerDefault(fullModelName);
        await adminStore.fetchGlobalSettings(true);
        uiStore.addNotification(response.message || 'Default model profile for beginners updated.', 'success');
    } finally {
        isSettingBeginnerDefault.value = false;
    }
}

function triggerFileUpload() { fileInput.value.click(); }

function handleFileChange(event) {
    const file = event.target.files[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) { uiStore.addNotification('File is too large (max 5MB).', 'error'); return; }
    const reader = new FileReader();
    reader.onload = (e) => {
        const img = new Image();
        img.onload = () => {
            const canvas = document.createElement('canvas'), MAX_DIM = 128;
            let { width, height } = img;
            if (width > height) { if (width > MAX_DIM) { height *= MAX_DIM / width; width = MAX_DIM; } }
            else { if (height > MAX_DIM) { width *= MAX_DIM / height; height = MAX_DIM; } }
            canvas.width = width;
            canvas.height = height;
            canvas.getContext('2d').drawImage(img, 0, 0, width, height);
            form.value.icon = canvas.toDataURL('image/png');
        };
        img.src = e.target.result;
    };
    reader.readAsDataURL(file);
    event.target.value = '';
}

async function loadModalityData() {
    isLoading.value = true;
    try {
        switch (props.bindingType) {
            case 'tti': await adminStore.fetchTtiBindings(true); break;
            case 'tts': await adminStore.fetchTtsBindings(true); break;
            case 'stt': await adminStore.fetchSttBindings(true); break;
            case 'ttv': await adminStore.fetchTtvBindings(true); break;
            case 'ttm': await adminStore.fetchTtmBindings(true); break;
            case 'rag': await adminStore.fetchRagBindings(true); break;
            default: await adminStore.fetchBindings(true); break;
        }

        if (isCrossBindingMode.value) {
            if (activeBindingList.value.length > 0) {
                const validBinding = activeBindingList.value.find(b => b.id === targetBindingId.value);
                if (!validBinding) {
                    targetBindingId.value = activeBindingList.value[0].id;
                }
            } else {
                targetBindingId.value = null;
            }
        }

        await Promise.allSettled([
            fetchModels(),
            fetchUniversalProfiles()
        ]);

        if (configuredAliases.value.length > 0) {
            if (!selectedModel.value || !configuredAliases.value.some(a => a.original_model_name === selectedModel.value.original_model_name)) {
                selectModel(configuredAliases.value[0]);
            }
        } else if (models.value.length > 0) {
            selectModel(models.value[0]);
        } else {
            selectedModel.value = null;
            form.value = getInitialFormState();
        }
    } finally {
        isLoading.value = false;
    }
}

onMounted(async () => {
    await loadModalityData();
});

watch(() => props.bindingType, async () => {
    selectedModel.value = null;
    form.value = getInitialFormState();
    targetBindingId.value = null;
    selectedBindingFilter.value = 'ALL';
    await loadModalityData();
});

watch(activeBindingList, (list) => {
    if (list && list.length > 0) {
        const validBinding = list.find(b => b.id === targetBindingId.value);
        if (!validBinding) {
            targetBindingId.value = list[0].id;
            fetchModels();
        }
    }
}, { immediate: true });

watch(configuredAliases, (newAliases) => {
    if (!selectedModel.value && newAliases.length > 0) {
        selectModel(newAliases[0]);
    }
});

watch(() => props.binding, (newBinding) => {
    if (newBinding) {
        targetBindingId.value = newBinding.id;
        selectedModel.value = null;
        form.value = getInitialFormState();
        fetchModels();
        fetchUniversalProfiles();
    }
});
</script>

<template>
    <div class="flex flex-col h-[75vh]">
        <div v-if="isLoading" class="grow flex items-center justify-center">
            <div class="text-center">
                <IconAnimateSpin class="w-8 h-8 text-blue-500 mx-auto mb-2" />
                <p class="text-xs font-bold text-gray-500 uppercase tracking-widest">Loading model profiles...</p>
            </div>
        </div>
        <div v-else class="flex grow overflow-hidden">
            <!-- Sidebar: Configured Profiles / Routing Groups -->
            <div class="w-1/3 border-r dark:border-gray-700/80 pr-4 flex flex-col min-w-[260px]">
                <!-- Connection Filter in Cross-Binding Mode -->
                <div v-if="isCrossBindingMode" class="mb-3">
                    <label class="block text-[9px] font-black uppercase tracking-wider text-gray-400 mb-1">Filter by Connection</label>
                    <select v-model="selectedBindingFilter" class="input-field text-xs w-full">
                        <option value="ALL">🌐 All Connections ({{ allUniversalProfiles ? Object.keys(allUniversalProfiles).length : 0 }})</option>
                        <option v-for="b in activeBindingList" :key="b.id" :value="b.alias">
                            {{ b.alias }} ({{ b.name }})
                        </option>
                    </select>
                </div>

                <div class="flex items-center justify-between gap-2 mb-3">
                     <div class="relative grow">
                        <input type="text" v-model="searchTerm" placeholder="Search profiles..." class="input-field text-xs w-full pl-8" />
                        <div class="absolute inset-y-0 left-0 pl-2.5 flex items-center pointer-events-none text-gray-400">
                            <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" /></svg>
                        </div>
                     </div>
                     <button @click="forceRefreshModels" :disabled="isRefreshing || isLoading" class="btn btn-secondary btn-xs flex items-center gap-1 shrink-0 h-8 px-2" title="Force refresh available engine models">
                        <IconArrowPath class="w-3.5 h-3.5 text-gray-600 dark:text-gray-300" :class="{'animate-spin text-blue-500': isRefreshing || isLoading}" />
                        <span class="hidden sm:inline">Refresh</span>
                     </button>
                     <button @click="handleAutoCreateProfiles" :disabled="isAutoCreating || !currentActiveBinding" class="btn btn-secondary btn-xs flex items-center gap-1 shrink-0 h-8 px-2 text-purple-600 dark:text-purple-300" title="Automatically create profiles for all models detected on this connection">
                        <IconAnimateSpin v-if="isAutoCreating" class="w-3.5 h-3.5 animate-spin" />
                        <IconSparkles v-else class="w-3.5 h-3.5 text-purple-500" />
                        <span>Auto-Profiles</span>
                     </button>
                     <button
                        @click="bulkBuildProfiles"
                        :disabled="isBulkCreating || !currentActiveBinding || filteredModels.length === 0"
                        class="btn btn-secondary btn-xs flex items-center gap-1 shrink-0 h-8 px-2 text-blue-600 dark:text-blue-300"
                        :title="`Build a profile for each of the ${filteredModels.length} unaliased model(s)`"
                     >
                        <IconAnimateSpin v-if="isBulkCreating" class="w-3.5 h-3.5 animate-spin" />
                        <IconPlus v-else class="w-3.5 h-3.5" />
                        <span>Bulk Build ({{ filteredModels.length }})</span>
                     </button>
                     <button @click="addNewProfile" class="btn btn-primary btn-xs flex items-center gap-1 shrink-0 h-8" :title="isSmartRouter ? 'Add New Smart Router Group' : 'Add New Model Profile'">
                        <IconPlus class="w-3.5 h-3.5" />
                        <span>{{ isSmartRouter ? 'Add Group' : 'Add Profile' }}</span>
                     </button>
                </div>

                <div class="overflow-y-auto grow space-y-5 custom-scrollbar pr-1">

                    <!-- Configured Groups / Profiles Section -->
                    <div class="space-y-2">
                        <h4 class="text-[10px] font-black text-gray-400 dark:text-gray-500 uppercase tracking-widest px-2">
                            {{ isSmartRouter ? 'Routing Groups' : 'Configured Profiles' }} ({{ configuredAliases.length }})
                        </h4>
                        <ul class="list-none p-0 m-0 space-y-1.5">
                            <li v-for="item in filteredConfiguredAliases" :key="item.original_model_name" class="list-none p-0 m-0 flex items-center gap-1 group/item">
                                <button @click="selectModelByName(item.original_model_name)"
                                        class="grow min-w-0 text-left p-2.5 rounded-xl transition-all border shadow-xs flex items-center justify-between"
                                        :class="[
                                            isProfileModelMissing(item)
                                                ? (selectedModel && selectedModel.original_model_name === item.original_model_name
                                                    ? 'bg-rose-100/90 dark:bg-rose-950/60 text-rose-900 dark:text-rose-200 border-rose-300 dark:border-rose-700 ring-2 ring-rose-500/20'
                                                    : 'bg-rose-50/80 dark:bg-rose-950/30 text-rose-800 dark:text-rose-300 border-rose-200/90 dark:border-rose-900/50 hover:bg-rose-100/60 dark:hover:bg-rose-900/40')
                                                : (selectedModel && selectedModel.original_model_name === item.original_model_name
                                                    ? 'bg-blue-50 dark:bg-blue-900/30 text-blue-800 dark:text-blue-200 border-blue-200 dark:border-blue-800'
                                                    : 'hover:bg-gray-100 dark:hover:bg-gray-800 border-transparent hover:border-gray-200 dark:hover:border-gray-700')
                                        ]">
                                    <div class="grow min-w-0 flex items-center gap-2.5">
                                        <div class="w-7 h-7 rounded-lg flex items-center justify-center shrink-0 overflow-hidden border"
                                             :class="isProfileModelMissing(item)
                                                ? 'bg-rose-100 dark:bg-rose-900/50 border-rose-300 dark:border-rose-700 text-rose-600 dark:text-rose-400'
                                                : 'bg-blue-100/50 dark:bg-blue-900/40 border-blue-200 dark:border-blue-800 text-blue-500'">
                                            <img v-if="item.alias?.icon" :src="item.alias.icon" class="w-full h-full object-cover" />
                                            <IconDatabase v-else-if="bindingType === 'rag'" class="w-4 h-4" />
                                            <IconCpuChip v-else class="w-4 h-4" />
                                        </div>
                                        <div class="min-w-0">
                                            <div class="flex items-center gap-1.5">
                                                <span v-if="isCrossBindingMode && item.binding_alias" class="text-[8px] font-mono px-1 py-0.2 rounded bg-gray-100 dark:bg-gray-700 text-gray-500 font-bold uppercase shrink-0">
                                                    {{ item.binding_alias }}
                                                </span>
                                                <p class="font-bold text-xs truncate" :class="isProfileModelMissing(item) ? 'text-rose-950 dark:text-rose-100' : 'text-gray-900 dark:text-white'">{{ item.alias?.title || item.original_model_name }}</p>
                                            </div>
                                            <p class="text-[9px] truncate font-mono" :class="isProfileModelMissing(item) ? 'text-rose-600 dark:text-rose-400 font-bold' : 'text-gray-500 opacity-60'">
                                                {{ isSmartRouter ? `Strategy: ${item.alias?.routing_strategy || 'balanced'}` : (item.alias?.model_name ? `→ ${item.alias.model_name}` : item.original_model_name) }}
                                            </p>
                                        </div>
                                    </div>
                                    <div class="shrink-0 flex items-center gap-1.5 pl-2">
                                        <span v-if="isProfileModelMissing(item)" class="text-[8px] font-black uppercase px-1.5 py-0.5 rounded bg-rose-200 dark:bg-rose-900/80 text-rose-800 dark:text-rose-200 border border-rose-300 dark:border-rose-700" title="Model unavailable on server or binding is offline">Offline</span>
                                        <IconEye v-if="item.alias?.vision_enabled || item.alias?.has_vision" class="w-3.5 h-3.5 text-blue-500" title="Vision Enabled" />
                                        <span v-if="isBindingDefault(item)" class="w-2 h-2 rounded-full bg-blue-500" title="Binding Default"></span>
                                        <span v-if="isGlobalDefault(item)" class="w-2 h-2 rounded-full bg-emerald-500" title="Global Default"></span>
                                    </div>
                                </button>
                                <button @click.stop="deleteSpecificAlias(item.original_model_name, item.binding_id)"
                                        type="button"
                                        class="p-2 rounded-xl text-gray-400 hover:text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-colors shrink-0"
                                        title="Delete profile">
                                    <IconTrash class="w-3.5 h-3.5" />
                                </button>
                            </li>
                        </ul>
                    </div>

                    <!-- Installed Raw Models (Hidden for smart router) -->
                    <div v-if="!isSmartRouter" class="space-y-2">
                        <div class="flex items-center justify-between px-2">
                            <h4 class="text-[10px] font-black text-gray-400 dark:text-gray-500 uppercase tracking-widest">Engine Models ({{ models.length }})</h4>
                            <button @click="forceRefreshModels" type="button" class="text-[10px] text-blue-500 hover:underline flex items-center gap-1" :disabled="isRefreshing || isLoading" title="Reload raw engine models">
                                <IconArrowPath class="w-2.5 h-2.5" :class="{'animate-spin': isRefreshing || isLoading}" />
                                <span>Reload</span>
                            </button>
                        </div>
                        <ul v-if="filteredModels.length > 0" class="list-none p-0 m-0 space-y-1">
                            <li v-for="model in filteredModels" :key="model.original_model_name" class="list-none p-0 m-0 flex items-center gap-1 group/model">
                                <button @click="selectModel(model)"
                                        class="grow min-w-0 text-left p-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 flex items-center justify-between transition-colors"
                                        :class="{'bg-gray-200 dark:bg-gray-700 font-bold': selectedModel && selectedModel.original_model_name === model.original_model_name}">
                                    <div class="grow min-w-0">
                                        <p class="font-medium text-xs font-mono truncate text-gray-700 dark:text-gray-300">{{ model.original_model_name }}</p>
                                    </div>
                                </button>
                                <button
                                    @click.stop="quickCreateProfile(model)"
                                    :disabled="quickCreatingName === model.original_model_name || isBulkCreating"
                                    type="button"
                                    class="p-1.5 rounded-lg text-gray-400 hover:text-blue-600 hover:bg-blue-50 dark:hover:bg-blue-900/30 transition-colors shrink-0 disabled:opacity-40"
                                    :title="`Create a profile for '${model.original_model_name}' (named ${currentActiveBinding?.alias || 'binding'}_${model.original_model_name})`"
                                >
                                    <IconAnimateSpin v-if="quickCreatingName === model.original_model_name" class="w-3.5 h-3.5 animate-spin" />
                                    <IconPlus v-else class="w-3.5 h-3.5" />
                                </button>
                            </li>
                        </ul>
                    </div>

                </div>
            </div>

            <!-- Profile / Routing Group Editor -->
            <div class="w-2/3 pl-5 overflow-y-auto custom-scrollbar">
                <div v-if="!selectedModel" class="flex items-center justify-center h-full">
                    <div class="text-center text-gray-400">
                        <IconCpuChip class="w-12 h-12 mx-auto mb-2 opacity-30" />
                        <p class="text-xs uppercase font-bold tracking-wider">
                            {{ isSmartRouter ? 'Select or create a Smart Routing Group' : 'Select a model to configure its Universal Profile' }}
                        </p>
                    </div>
                </div>

                <div v-else class="space-y-6">
                    <div class="flex items-center justify-between pb-3 border-b dark:border-gray-700/80">
                         <div>
                            <span class="text-[9px] font-black uppercase text-blue-500 tracking-widest">
                                {{ isSmartRouter ? 'Smart Routing Group Profile' : 'Model Profile Editor' }}
                            </span>
                            <h3 class="font-bold text-base truncate text-gray-900 dark:text-white">
                                {{ form.title || selectedModel.original_model_name }}
                            </h3>
                         </div>
                    </div>

                    <!-- Warning banner if target model is missing -->
                    <div v-if="isProfileModelMissing(selectedModel)" class="p-3 bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 rounded-xl flex items-center gap-2.5 text-xs text-rose-800 dark:text-rose-200">
                        <span class="text-sm shrink-0">⚠️</span>
                        <div class="min-w-0">
                            <p class="font-bold">Underlying Engine Model Missing</p>
                            <p class="text-[11px] opacity-90">The model <span class="font-mono font-bold">{{ form.model_name || selectedModel.original_model_name }}</span> is not available in the active engine models. Please select an available model below.</p>
                        </div>
                    </div>

                    <form @submit.prevent="saveAlias" class="space-y-6 pb-6">

                        <!-- Cross-Binding Target Selector -->
                        <div v-if="isCrossBindingMode" class="p-4 bg-blue-50/40 dark:bg-blue-950/20 rounded-2xl border border-blue-200 dark:border-blue-800/60 flex items-center justify-between gap-4">
                            <div>
                                <label class="block text-xs font-black uppercase text-blue-900 dark:text-blue-200 tracking-wider">
                                    Assigned Physical Connection *
                                </label>
                                <p class="text-[10px] text-blue-700 dark:text-blue-300 mt-0.5">
                                    Which physical engine server executes this universal profile.
                                </p>
                            </div>
                            <select v-model="targetBindingId" @change="fetchModels" class="input-field text-xs font-bold w-64">
                                <option v-for="b in activeBindingList" :key="b.id" :value="b.id">
                                    {{ b.alias }} ({{ b.name }})
                                </option>
                            </select>
                        </div>

                        <!-- Identity -->
                        <div class="flex gap-4 p-4 bg-gray-50 dark:bg-gray-900/40 rounded-2xl border border-gray-100 dark:border-gray-800">
                            <div class="shrink-0">
                                <label class="block text-[10px] font-bold uppercase text-gray-500 mb-1">Avatar / Logo</label>
                                <div class="group relative w-20 h-20 rounded-xl border-2 border-dashed border-gray-300 dark:border-gray-700 flex items-center justify-center bg-white dark:bg-gray-800 overflow-hidden shadow-sm">
                                    <img v-if="form.icon" :src="form.icon" alt="Icon" class="w-full h-full object-cover">
                                    <IconPhoto v-else class="w-8 h-8 text-gray-400" />

                                    <div class="absolute inset-0 bg-black/60 flex items-center justify-center gap-2 opacity-0 group-hover:opacity-100 transition-opacity">
                                        <input type="file" ref="fileInput" @change="handleFileChange" class="hidden" accept="image/*">
                                        <button @click="triggerFileUpload" type="button" title="Upload Logo" class="text-white hover:text-blue-300"><IconArrowUpTray class="w-5 h-5" /></button>
                                        <button v-if="isTtiConfigured" @click="generateIcon" type="button" title="AI Generate" class="text-white hover:text-blue-300"><IconSparkles class="w-5 h-5" /></button>
                                    </div>
                                </div>
                            </div>
                            <div class="grow space-y-3">
                                <div>
                                    <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Group Title / Alias *</label>
                                    <input v-model="form.title" type="text" class="input-field text-xs" placeholder="e.g., Coding & Architecture Router" required>
                                </div>
                                <div>
                                    <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Description</label>
                                    <input v-model="form.description" type="text" class="input-field text-xs" placeholder="Capabilities and domain focus...">
                                </div>
                                <div v-if="!isSmartRouter">
                                    <div class="flex items-center justify-between mb-1">
                                        <label class="block text-xs font-bold uppercase text-gray-500">
                                            Target Engine Model *
                                        </label>
                                        <span class="text-[10px] text-blue-600 dark:text-blue-400 font-semibold">
                                            Underlying model executed for this alias
                                        </span>
                                    </div>
                                    <div class="flex items-center gap-2">
                                        <select v-if="models.length > 0 && !customTargetModel" v-model="form.model_name" class="input-field text-xs font-mono grow" required>
                                            <option v-if="form.model_name && !models.some(m => m.original_model_name === form.model_name)" :value="form.model_name">
                                                {{ form.model_name }} (Current)
                                            </option>
                                            <option v-for="m in models" :key="m.original_model_name" :value="m.original_model_name">
                                                {{ m.original_model_name }}
                                            </option>
                                        </select>
                                        <input v-else v-model="form.model_name" type="text" class="input-field text-xs font-mono grow" placeholder="e.g. openai/gpt-5-image" required>
                                        <button v-if="models.length > 0" type="button" @click="customTargetModel = !customTargetModel" class="btn btn-secondary text-xs px-2.5 py-1 shrink-0" :title="customTargetModel ? 'Select from installed engine models' : 'Type custom model name'">
                                            {{ customTargetModel ? 'Pick list' : 'Custom' }}
                                        </button>
                                    </div>
                                    <p class="text-[10px] text-gray-500 mt-1">
                                        Change this model to switch the AI engine powering this alias without altering the alias name for your users.
                                    </p>
                                </div>
                            </div>
                        </div>

                        <!-- SMART ROUTER GROUP COMPOSITION MATRIX -->
                        <div v-if="isSmartRouter" class="p-5 bg-purple-50/50 dark:bg-purple-950/20 rounded-2xl border border-purple-200 dark:border-purple-800/60 space-y-4">
                            <div class="flex items-center justify-between border-b border-purple-200 dark:border-purple-800/60 pb-3">
                                <div>
                                    <h4 class="font-black text-xs uppercase tracking-wider text-purple-900 dark:text-purple-200">
                                        Member Model Profiles for this Group
                                    </h4>
                                    <p class="text-[11px] text-purple-700 dark:text-purple-300 mt-0.5">
                                        Select which model profiles from other engines participate in this routing group.
                                    </p>
                                </div>
                                <div class="flex items-center gap-2">
                                    <label class="text-[10px] font-bold uppercase text-purple-800 dark:text-purple-300">Strategy:</label>
                                    <select v-model="form.routing_strategy" class="input-field text-xs !py-1 !px-2 bg-white dark:bg-gray-800">
                                        <option value="balanced">Balanced (Subject + Tier + Latency)</option>
                                        <option value="cost_optimized">Cost-Optimized</option>
                                        <option value="quality_optimized">Quality-Optimized</option>
                                    </select>
                                </div>
                            </div>

                            <div class="space-y-2 max-h-72 overflow-y-auto custom-scrollbar pr-1">
                                <div v-for="(prof, profId) in allUniversalProfiles" :key="profId"
                                     v-show="prof.binding_alias !== (currentActiveBinding?.alias || '')"
                                     @click="toggleProfileInGroup(profId)"
                                     class="p-3 bg-white dark:bg-gray-800 rounded-xl border cursor-pointer transition-all flex items-center justify-between gap-4"
                                     :class="(form.selected_model_profiles.length === 0 || form.selected_model_profiles.includes(profId)) ? 'border-purple-500 ring-2 ring-purple-500/20 shadow-xs' : 'border-gray-200 dark:border-gray-700 opacity-60'">
                                    
                                    <div class="flex items-center gap-3 min-w-0">
                                        <IconCheckCircle v-if="form.selected_model_profiles.length === 0 || form.selected_model_profiles.includes(profId)" class="w-4 h-4 text-purple-600 shrink-0" />
                                        <IconCircle v-else class="w-4 h-4 text-gray-400 shrink-0" />
                                        <div class="min-w-0">
                                            <div class="flex items-center gap-2">
                                                <span class="font-bold text-xs text-gray-900 dark:text-white truncate">{{ prof.title }}</span>
                                                <span class="text-[9px] font-mono px-1.5 py-0.2 rounded bg-purple-100 dark:bg-purple-900/40 text-purple-700 dark:text-purple-300">Tier {{ prof.routing_config?.complexity_tier || 2 }}</span>
                                                <IconEye v-if="prof.vision_enabled" class="w-3.5 h-3.5 text-blue-500" title="Vision Capable" />
                                            </div>
                                            <p class="text-[10px] text-gray-500 truncate font-mono">{{ prof.id }}</p>
                                        </div>
                                    </div>

                                    <div class="flex items-center gap-2 text-xs shrink-0">
                                        <span class="font-mono text-[10px] text-gray-400">{{ prof.routing_config?.avg_latency_ms || 200 }}ms</span>
                                    </div>
                                </div>
                            </div>
                        </div>

                        <!-- Regular LLM Parameters (Non-Smart Router) -->
                        <div v-else-if="bindingType === 'llm'" class="p-4 border rounded-2xl dark:border-gray-700 bg-gray-50/70 dark:bg-gray-900/40 space-y-4">
                            <h4 class="font-bold text-xs uppercase tracking-wider text-gray-700 dark:text-gray-300">Execution Parameters & Limits</h4>
                            <div class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4">
                                <div class="sm:col-span-2 md:col-span-3">
                                    <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Forced Context Window (tokens)</label>
                                    <div class="flex items-center gap-2">
                                        <input v-model.number="form.ctx_size" type="number" class="input-field text-xs" placeholder="e.g., 32768">
                                        <button type="button" @click="fetchCtxSize" class="btn btn-secondary text-xs h-9 px-3 shrink-0 flex items-center gap-1.5" :disabled="isFetchingCtxSize">
                                            <IconAnimateSpin v-if="isFetchingCtxSize" class="w-3.5 h-3.5 animate-spin" />
                                            <IconSparkles v-else class="w-3.5 h-3.5 text-blue-500" />
                                            <span>Probe</span>
                                        </button>
                                    </div>
                                </div>
                                <div>
                                    <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Temperature</label>
                                    <input v-model.number="form.temperature" type="number" step="0.05" min="0" max="2" class="input-field text-xs" placeholder="0.7">
                                </div>
                                <div>
                                    <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Top K</label>
                                    <input v-model.number="form.top_k" type="number" min="1" max="200" class="input-field text-xs" placeholder="50">
                                </div>
                                <div>
                                    <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Top P</label>
                                    <input v-model.number="form.top_p" type="number" step="0.01" min="0" max="1" class="input-field text-xs" placeholder="0.95">
                                </div>
                            </div>
                        </div>

                        <!-- Vision and VLM Companion Pairing -->
                        <div v-if="bindingType === 'llm' && !isSmartRouter" class="p-4 border rounded-2xl dark:border-gray-700 bg-blue-50/40 dark:bg-blue-950/20 space-y-3">
                            <div class="flex items-center justify-between border-b dark:border-gray-800 pb-2">
                                <div class="flex items-center gap-2">
                                    <IconEye class="w-4 h-4 text-blue-500" />
                                    <span class="text-xs font-bold text-blue-950 dark:text-blue-200">Multimodal Vision & VLM Companion</span>
                                </div>
                                <button type="button" @click="form.has_vision = !form.has_vision" :class="[form.has_vision ? 'bg-blue-600' : 'bg-gray-300 dark:bg-gray-600', 'relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors duration-200 ease-in-out']">
                                    <span :class="[form.has_vision ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out']"></span>
                                </button>
                            </div>

                            <div v-if="!form.has_vision" class="space-y-2 pt-1">
                                <div class="flex items-center justify-between">
                                    <label class="block text-[10px] font-bold uppercase text-gray-500">VLM Companion Profile</label>
                                    <span class="text-[9px] text-blue-600 dark:text-blue-400 font-semibold">Vision Delegation</span>
                                </div>
                                <select v-model="form.vlm_model_profile" class="input-field text-xs">
                                    <option value="">-- No Companion (Text Only / Disable Image Delegation) --</option>
                                    <optgroup v-for="group in availableVisionProfilesGrouped" :key="group.label" :label="group.label">
                                        <option v-for="item in group.items" :key="item.id" :value="item.id">
                                            👁️ {{ item.name }}
                                        </option>
                                    </optgroup>
                                </select>
                                <p class="text-[10px] text-gray-500 dark:text-gray-400 italic">
                                    When this model receives image attachments, visual perception and image analysis will be delegated to the selected Vision-Language Model.
                                </p>
                            </div>
                        </div>

                        <div class="flex justify-end gap-3 pt-2">
                            <button v-if="selectedModel.alias" type="button" @click="deleteAlias" class="btn btn-secondary text-rose-500" :disabled="isSaving">
                                {{ isSmartRouter ? 'Delete Group' : 'Delete Profile' }}
                            </button>
                            <button type="submit" class="btn btn-primary" :disabled="isSaving">
                                {{ isSaving ? 'Saving...' : (isSmartRouter ? 'Save Routing Group' : 'Save Profile') }}
                            </button>
                        </div>
                    </form>

                    <!-- Defaults -->
                    <div class="border-t dark:border-gray-700/80 pt-5 space-y-3">
                        <h4 class="font-bold text-xs uppercase tracking-widest text-gray-400 mb-2">Default Assignments</h4>
                        <div class="p-3 bg-gray-50 dark:bg-gray-900/40 rounded-xl border border-gray-100 dark:border-gray-800 space-y-3 text-xs">
                             <div class="flex items-center justify-between">
                                <span>Default for this Binding</span>
                                <button @click="setAsBindingDefault" class="font-bold text-blue-600 hover:underline" :disabled="isCurrentBindingDefault || isSettingBindingDefault">
                                    {{ isCurrentBindingDefault ? '✓ Assigned' : (isSettingBindingDefault ? 'Saving...' : 'Set as Binding Default') }}
                                </button>
                             </div>
                             <div class="flex items-center justify-between">
                                <span>Global System Default for All Users</span>
                                <button @click="setAsGlobalDefault" class="font-bold text-emerald-600 hover:underline" :disabled="isCurrentGlobalDefault || isSettingGlobalDefault">
                                    {{ isCurrentGlobalDefault ? '✓ Assigned' : (isSettingGlobalDefault ? 'Saving...' : 'Set as Global Default') }}
                                </button>
                             </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
</template>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>
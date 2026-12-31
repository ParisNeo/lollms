
<!-- frontend/webui/src/components/admin/bindings/BindingCard.vue -->
<script setup>
import { ref, computed, defineAsyncComponent, watch, onUnmounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useAdminStore } from '../../../stores/admin';
import { useUiStore } from '../../../stores/ui';
import { useTasksStore } from '../../../stores/tasks';
import { BINDING_TYPES, bindingActions } from './bindingConfigs';
import { parsedMarkdown as parseMarkdown } from '../../../services/markdownParser';

import IconCpuChip from '../../../assets/icons/IconCpuChip.vue';
import IconCog from '../../../assets/icons/IconCog.vue';
import IconDatabase from '../../../assets/icons/IconDatabase.vue';
import IconTerminal from '../../../assets/icons/ui/IconTerminal.vue';
import IconPlus from '../../../assets/icons/IconPlus.vue';
import IconEye from '../../../assets/icons/IconEye.vue';
import IconEyeOff from '../../../assets/icons/IconEyeOff.vue';
import IconAnimateSpin from '../../../assets/icons/IconAnimateSpin.vue';
import IconTrash from '../../../assets/icons/IconTrash.vue';
import IconArrowPath from '../../../assets/icons/IconArrowPath.vue';
import IconPlayCircle from '../../../assets/icons/IconPlayCircle.vue';
import IconCheckCircle from '../../../assets/icons/IconCheckCircle.vue';
import IconClose from '../../../assets/icons/IconClose.vue';
import IconSave from '../../../assets/icons/IconSave.vue';
import JsonRenderer from '../../ui/JsonRenderer.vue';

const props = defineProps({
    binding: { type: Object, required: true },
    bindingType: { type: String, required: true },
    availableTypes: { type: Array, default: () => [] },
});

const emit = defineEmits(['saved', 'deleted']);

const adminStore = useAdminStore();
const uiStore = useUiStore();
const tasksStore = useTasksStore();
const { tasks, pendingTaskInputs } = storeToRefs(tasksStore);

const cfg = computed(() => BINDING_TYPES[props.bindingType] || BINDING_TYPES.llm);
const actions = computed(() => bindingActions(props.bindingType));

const isDrawerOpen = ref(false);
const drawerTab = ref('settings'); // settings | models | commands
const isSaving = ref(false);
const isKeyVisible = ref({});
const commandParams = ref({});
const currentCommandTaskId = ref(null);
const lastExecutedCommandName = ref(null);
const activeCommandResult = ref(null);
const isTogglingActive = ref(false);

const form = ref(buildInitialForm());

function buildInitialForm() {
    return {
        alias: props.binding.alias || '',
        name: props.binding.name || '',
        config: JSON.parse(JSON.stringify(props.binding.config || {})),
        default_model_name: props.binding.default_model_name || '',
        is_active: props.binding.is_active !== false,
    };
}

const selectedTypeDescriptor = computed(() => {
    if (!form.value.name || !Array.isArray(props.availableTypes)) return null;
    const target = form.value.name.toLowerCase();
    return props.availableTypes.find(t => {
        const bn = (t.binding_name || t.name || '').toLowerCase();
        return bn === target;
    }) || null;
});

// All runnable commands for this binding: the binding-scope ``commands:`` and
// the profile-scope ``profile_commands:`` (documented peer block in
// description.yaml, invoked as binding.<name>(profile=..., **params)). The
// backend tags each entry with ``scope``.
const allCommands = computed(() => {
    const desc = selectedTypeDescriptor.value;
    if (!desc) return [];
    return [
        ...(Array.isArray(desc.commands) ? desc.commands : []).map(c => ({ ...c, scope: c.scope || 'binding' })),
        ...(Array.isArray(desc.profile_commands) ? desc.profile_commands : []).map(c => ({ ...c, scope: c.scope || 'profile' })),
    ];
});

// Profiles of THIS binding (alias + title) used to drive profile-scoped commands.
const bindingProfiles = computed(() => {
    const ma = props.binding.model_aliases || {};
    return Object.entries(ma).map(([alias, p]) => ({
        alias,
        title: (p && (p.title || p.model_name)) || alias,
    }));
});
const selectedProfileAlias = ref(null);

const hasCommands = computed(() => {
    if (!cfg.value.supportsCommands) return false;
    return allCommands.value.length > 0;
});

const hasZoo = computed(() => {
    // Zoo availability is not statically known without a probe; expose the tab
    // only when the modality supports it. The panel itself handles empty state.
    return !!cfg.value.supportsZoo;
});

const allFormParameters = computed(() => {
    const desc = selectedTypeDescriptor.value;
    if (!desc) return [];
    const seen = new Set();
    const out = [];
    const sources = [desc.global_input_parameters, desc.input_parameters, desc.parameters];
    for (const src of sources) {
        if (!Array.isArray(src)) continue;
        for (const p of src) {
            if (!p || !p.name || seen.has(p.name)) continue;
            if (p.name === 'model_name' || p.name === 'model') continue;
            seen.add(p.name);
            out.push(p);
        }
    }
    // Also surface ad-hoc config keys not declared in the descriptor
    const declared = new Set(out.map(p => p.name));
    for (const key of Object.keys(form.value.config || {})) {
        if (declared.has(key) || key === 'model_name' || key === 'model' || key === 'class') continue;
        const val = form.value.config[key];
        out.push({
            name: key,
            type: typeof val === 'boolean' ? 'bool' : (typeof val === 'number' ? 'float' : 'str'),
            description: '(Custom configuration parameter)',
            mandatory: false,
        });
    }
    return out;
});

const currentTask = computed(() => {
    if (!currentCommandTaskId.value) return null;
    return tasks.value.find(t => t.id === currentCommandTaskId.value) || null;
});

watch(currentTask, (t) => {
    if (t && t.status === 'completed') activeCommandResult.value = t.result;
}, { deep: true });

// The input request (if any) for the currently-running command task.
const commandPendingInput = computed(() => {
    const id = currentCommandTaskId.value;
    if (id) {
        const direct = pendingTaskInputs.value?.[id] || null;
        if (direct) return direct;
    }
    // Race tolerance: the ``task_input`` WebSocket event can arrive a beat
    // before/after the task-id is recorded, or the command's task id may not
    // have been captured. When exactly one request is pending we assume it is
    // the one for the command shown in this card (single command at a time).
    const pending = pendingTaskInputs.value || {};
    const keys = Object.keys(pending);
    if (keys.length === 1) {
        if (!id) currentCommandTaskId.value = keys[0];
        return pending[keys[0]];
    }
    return null;
});

const inputValues = ref({});
const isSubmittingInput = ref(false);
const activeInputRequestId = computed(() => commandPendingInput.value?.request_id || null);

// Seed defaults whenever a NEW input request arrives for the current task.
watch(activeInputRequestId, (rid) => {
    if (!rid) { inputValues.value = {}; return; }
    const fields = commandPendingInput.value?.spec?.fields || [];
    const seeded = {};
    for (const f of fields) {
        seeded[f.name] = f.default !== undefined ? f.default : '';
    }
    inputValues.value = seeded;
});

async function submitTaskInput() {
    const id = currentCommandTaskId.value;
    if (!id || isSubmittingInput.value) return;
    isSubmittingInput.value = true;
    try {
        // Coerce select/bool/number per declared field type.
        const fields = commandPendingInput.value?.spec?.fields || [];
        const out = {};
        for (const f of fields) {
            let v = inputValues.value[f.name];
            if (f.type === 'bool') v = !!v;
            else if (f.type === 'number') v = v === '' ? null : Number(v);
            out[f.name] = v;
        }
        await tasksStore.respondToTaskInput(id, out);
        uiStore.addNotification('Input submitted.', 'success');
    } catch (e) {
        // error already surfaced by the store
    } finally {
        isSubmittingInput.value = false;
    }
}

watch(() => props.binding, () => {
    form.value = buildInitialForm();
});

function parseOptions(options) {
    if (typeof options === 'string') return options.split(',').map(o => o.trim()).filter(Boolean);
    if (Array.isArray(options)) return options.map(o => typeof o === 'object' && o !== null ? (o.value || o.name || o.label) : String(o)).filter(Boolean);
    return [];
}

function openDrawer(tab = 'settings') {
    form.value = buildInitialForm();
    drawerTab.value = tab;
    isDrawerOpen.value = true;
    isKeyVisible.value = {};
    commandParams.value = {};
    currentCommandTaskId.value = null;
    lastExecutedCommandName.value = null;
    activeCommandResult.value = null;
    // Bind Escape to close the modal while it's open (no leak: removed in
    // closeDrawer and on unmount).
    window.addEventListener('keydown', _handleModalEscape);
    if (hasCommands.value) {
        const params = {};
        allCommands.value.forEach(cmd => {
            params[cmd.name] = {};
            (cmd.parameters || []).forEach(p => {
                params[cmd.name][p.name] = p.default !== undefined ? p.default : '';
            });
        });
        commandParams.value = params;
    }
}

function _handleModalEscape(e) {
    if (e.key === 'Escape') closeDrawer();
}

function closeDrawer() {
    isDrawerOpen.value = false;
    window.removeEventListener('keydown', _handleModalEscape);
}

onUnmounted(() => {
    // Defensive: if the component unmounts while the modal is open, release
    // the global Escape listener.
    window.removeEventListener('keydown', _handleModalEscape);
});

async function toggleActive() {
    isTogglingActive.value = true;
    try {
        const fn = adminStore[actions.value.update];
        if (typeof fn === 'function') {
            await fn.call(adminStore, props.binding.id, { is_active: !props.binding.is_active });
            emit('saved');
        }
    } finally {
        isTogglingActive.value = false;
    }
}

async function saveSettings() {
    if (!form.value.alias.trim() || !form.value.name) {
        uiStore.addNotification('Alias and Engine Type are required.', 'warning');
        return;
    }
    isSaving.value = true;
    try {
        const payload = {
            alias: form.value.alias,
            name: form.value.name,
            config: form.value.config || {},
            is_active: form.value.is_active,
            default_model_name: form.value.default_model_name || null,
        };
        const fn = adminStore[actions.value.update];
        if (typeof fn !== 'function') throw new Error(`Missing store action: ${actions.value.update}`);
        await fn.call(adminStore, props.binding.id, payload);
        emit('saved');
        closeDrawer();
    } catch (e) {
        console.error('BindingCard save failed:', e);
    } finally {
        isSaving.value = false;
    }
}

async function deleteBinding() {
    const confirmed = await uiStore.showConfirmation({
        title: `Delete binding '${props.binding.alias}'?`,
        message: 'This permanently removes the binding and all its model profiles.',
        confirmText: 'Delete',
    });
    if (!confirmed.confirmed && !confirmed) return;
    try {
        const fn = adminStore[actions.value.remove];
        if (typeof fn === 'function') {
            await fn.call(adminStore, props.binding.id);
            emit('deleted');
            closeDrawer();
        }
    } catch (e) {
        uiStore.addNotification('Failed to delete binding.', 'error');
    }
}

async function executeCommand(cmd) {
    currentCommandTaskId.value = null;
    activeCommandResult.value = null;
    lastExecutedCommandName.value = cmd.name;
    try {
        const fn = adminStore[actions.value.executeCommand];
        if (typeof fn !== 'function') throw new Error('Command executor not available');
        // Profile-scoped commands receive the selected profile alias; the backend
        // assembles the full profile dict and passes it as ``profile=``.
        const profileAlias = cmd.scope === 'profile' ? selectedProfileAlias.value : null;
        const taskInfo = await fn.call(adminStore, props.binding.id, cmd.name, commandParams.value[cmd.name] || {}, profileAlias);
        if (taskInfo?.id) {
            currentCommandTaskId.value = taskInfo.id;
            tasksStore.addTask(taskInfo);
            uiStore.addNotification(`Task started: ${cmd.title || cmd.name}`, 'success');
        }
    } catch (e) {
        uiStore.addNotification(`Command failed: ${e.message}`, 'error');
    }
}

// Fill a command's parameter form from a one-click zoo/spec template.
function applyTemplate(cmd, tpl) {
    if (!tpl || !tpl.parameters) return;
    if (!commandParams.value[cmd.name]) commandParams.value[cmd.name] = {};
    Object.keys(tpl.parameters).forEach((k) => {
        commandParams.value[cmd.name][k] = tpl.parameters[k];
    });
    uiStore.addNotification(`Applied template: ${tpl.name || 'template'}`, 'info');
}

function refreshAfterProfilesChange() {
    emit('saved');
}

// Card summary helpers ----------------------------------------
// Shape the binding into at-a-glance summary stats so the card communicates
// far more than "alias + engine" without opening the modal. Values are
// defensively parsed because model_aliases can arrive as a JSON string.
const modelAliasMap = computed(() => {
    let aliases = props.binding?.model_aliases;
    if (typeof aliases === 'string') {
        try { aliases = JSON.parse(aliases); } catch { aliases = {}; }
    }
    return aliases && typeof aliases === 'object' && !Array.isArray(aliases) ? aliases : {};
});

const profileCount = computed(() => Object.keys(modelAliasMap.value).length);

const visionProfileCount = computed(() => {
    let count = 0;
    for (const entry of Object.values(modelAliasMap.value)) {
        const cfg = entry && typeof entry === 'object' ? (entry.alias || entry) : {};
        if (cfg.vision_enabled || cfg.has_vision) count += 1;
    }
    return count;
});

const defaultModelName = computed(() => props.binding?.default_model_name || '');

const isActive = computed(() => props.binding?.is_active !== false);

const hasVisionSupport = computed(() => !!cfg.value?.supportsVision);

const hasAnyParamCount = computed(() => {
    const desc = selectedTypeDescriptor.value;
    if (!desc) return 0;
    const sources = [desc.global_input_parameters, desc.input_parameters, desc.parameters];
    let n = 0;
    for (const src of sources) {
        if (Array.isArray(src)) n += src.filter(p => p && p.name && p.name !== 'model_name' && p.name !== 'model').length;
    }
    return n;
});

// One-click shortcut from the card into a specific modal tab. Opens the modal
// pre-focused so the admin doesn't have to hunt for the tab.
function openAndSelectTab(tab) {
    openDrawer(tab);
}
</script>

<template>
    <div
        class="binding-card group relative flex flex-col rounded-2xl border bg-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lg dark:bg-gray-800/90"
        :class="isActive
            ? 'border-gray-200/80 dark:border-gray-700/80 hover:border-blue-400 dark:hover:border-blue-500/70'
            : 'border-gray-200/60 dark:border-gray-700/50 opacity-95'"
    >
        <!-- Status ribbon -->
        <div
            class="absolute left-0 top-0 h-full w-1 rounded-l-2xl transition-colors"
            :class="isActive ? 'bg-gradient-to-b from-emerald-400 to-emerald-600' : 'bg-gray-300 dark:bg-gray-600'"
            aria-hidden="true"
        ></div>

        <div class="p-5 pl-6 flex flex-col gap-4 grow">
            <!-- Header: icon + identity + toggle -->
            <div class="flex items-start justify-between gap-3">
                <button
                    @click="openDrawer('settings')"
                    class="flex items-center gap-3 grow min-w-0 text-left focus:outline-none"
                    :title="`Open '${binding.alias}' settings`"
                >
                    <div
                        class="w-11 h-11 rounded-xl flex items-center justify-center shrink-0 ring-1 transition-all"
                        :class="isActive
                            ? 'bg-gradient-to-br from-blue-50 to-indigo-50 text-blue-600 ring-blue-200/70 dark:from-blue-900/40 dark:to-indigo-900/30 dark:text-blue-300 dark:ring-blue-800/60'
                            : 'bg-gray-100 text-gray-400 ring-gray-200 dark:bg-gray-700/60 dark:ring-gray-700'"
                    >
                        <IconCpuChip class="w-5 h-5" />
                    </div>
                    <div class="min-w-0">
                        <div class="flex items-center gap-2 min-w-0">
                            <h4 class="font-black text-sm text-gray-900 dark:text-white truncate">
                                {{ binding.alias }}
                            </h4>
                            <span
                                class="shrink-0 inline-flex items-center gap-1 text-[9px] font-black uppercase tracking-wider px-1.5 py-0.5 rounded-full"
                                :class="isActive
                                    ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300'
                                    : 'bg-gray-100 text-gray-500 dark:bg-gray-700 dark:text-gray-400'"
                            >
                                <span
                                    class="w-1.5 h-1.5 rounded-full"
                                    :class="isActive ? 'bg-emerald-500 animate-pulse' : 'bg-gray-400'"
                                ></span>
                                {{ isActive ? 'Active' : 'Off' }}
                            </span>
                        </div>
                        <p class="text-[10px] text-gray-500 dark:text-gray-400 font-mono capitalize truncate mt-0.5">
                            {{ binding.name }}
                        </p>
                    </div>
                </button>

                <button
                    @click.stop="toggleActive"
                    :disabled="isTogglingActive"
                    type="button"
                    :class="[isActive ? 'bg-blue-600' : 'bg-gray-300 dark:bg-gray-600', 'relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus:ring-2 focus:ring-blue-400/50']"
                    :title="isActive ? 'Deactivate binding' : 'Activate binding'"
                    role="switch"
                    :aria-checked="isActive"
                >
                    <span :class="[isActive ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out']"></span>
                </button>
            </div>

            <!-- Stats grid -->
            <div class="grid grid-cols-3 gap-2">
                <div class="rounded-xl border border-gray-100 dark:border-gray-700/60 bg-gray-50/80 dark:bg-gray-900/40 px-2.5 py-2">
                    <div class="text-[9px] font-black uppercase tracking-wider text-gray-400">Profiles</div>
                    <div class="mt-0.5 text-lg font-black font-mono leading-none"
                         :class="profileCount > 0 ? 'text-blue-600 dark:text-blue-400' : 'text-gray-400 dark:text-gray-500'">
                        {{ profileCount }}
                    </div>
                </div>
                <div v-if="hasVisionSupport" class="rounded-xl border border-gray-100 dark:border-gray-700/60 bg-gray-50/80 dark:bg-gray-900/40 px-2.5 py-2">
                    <div class="text-[9px] font-black uppercase tracking-wider text-gray-400">Vision</div>
                    <div class="mt-0.5 text-lg font-black font-mono leading-none"
                         :class="visionProfileCount > 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-gray-400 dark:text-gray-500'">
                        {{ visionProfileCount }}
                    </div>
                </div>
                <div v-else class="rounded-xl border border-gray-100 dark:border-gray-700/60 bg-gray-50/80 dark:bg-gray-900/40 px-2.5 py-2">
                    <div class="text-[9px] font-black uppercase tracking-wider text-gray-400">Params</div>
                    <div class="mt-0.5 text-lg font-black font-mono leading-none text-gray-600 dark:text-gray-300">
                        {{ hasAnyParamCount }}
                    </div>
                </div>
                <div class="rounded-xl border border-gray-100 dark:border-gray-700/60 bg-gray-50/80 dark:bg-gray-900/40 px-2.5 py-2">
                    <div class="text-[9px] font-black uppercase tracking-wider text-gray-400">Tier</div>
                    <div class="mt-0.5 text-[11px] font-black uppercase truncate"
                         :class="cfg?.supportsVision ? 'text-indigo-600 dark:text-indigo-400' : 'text-purple-600 dark:text-purple-400'">
                        {{ cfg?.label || cfg?.key || 'Binding' }}
                    </div>
                </div>
            </div>

            <!-- Default model line -->
            <div
                class="flex items-center gap-2 text-[11px] px-1 min-w-0"
                :title="defaultModelName ? `Default model: ${defaultModelName}` : 'No default model set'"
            >
                <span class="shrink-0 font-black uppercase tracking-wider text-[9px] text-gray-400">Default</span>
                <span
                    v-if="defaultModelName"
                    class="truncate font-mono font-semibold text-gray-700 dark:text-gray-200"
                >{{ defaultModelName }}</span>
                <span v-else class="italic text-gray-400 dark:text-gray-500">not set</span>
            </div>
        </div>

        <!-- Quick-actions footer -->
        <div class="flex items-center gap-1 border-t border-gray-100 dark:border-gray-700/60 px-3 py-2">
            <button
                @click="openAndSelectTab('settings')"
                class="quick-action flex items-center gap-1 px-2 py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-wider text-gray-600 hover:bg-blue-50 hover:text-blue-600 dark:text-gray-300 dark:hover:bg-blue-900/30 dark:hover:text-blue-300 transition-colors"
                title="Configure connection settings"
            >
                <IconCog class="w-3.5 h-3.5" />
                <span>Settings</span>
            </button>
            <button
                @click="openAndSelectTab('models')"
                class="quick-action flex items-center gap-1 px-2 py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-wider text-gray-600 hover:bg-purple-50 hover:text-purple-600 dark:text-gray-300 dark:hover:bg-purple-900/30 dark:hover:text-purple-300 transition-colors"
                title="Manage model profiles"
            >
                <IconDatabase class="w-3.5 h-3.5" />
                <span>Profiles</span>
            </button>
            <button
                v-if="hasCommands"
                @click="openAndSelectTab('commands')"
                class="quick-action flex items-center gap-1 px-2 py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-wider text-gray-600 hover:bg-amber-50 hover:text-amber-600 dark:text-gray-300 dark:hover:bg-amber-900/30 dark:hover:text-amber-300 transition-colors"
                title="Run binding commands"
            >
                <IconTerminal class="w-3.5 h-3.5" />
                <span>Cmd</span>
            </button>
            <button
                v-if="hasZoo"
                @click="openAndSelectTab('zoo')"
                class="quick-action flex items-center gap-1 px-2 py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-wider text-gray-600 hover:bg-emerald-50 hover:text-emerald-600 dark:text-gray-300 dark:hover:bg-emerald-900/30 dark:hover:text-emerald-300 transition-colors"
                title="Browse and install models from the zoo"
            >
                <IconPlus class="w-3.5 h-3.5" />
                <span>Zoo</span>
            </button>

            <div class="grow"></div>
            <button
                @click="deleteBinding"
                class="flex items-center justify-center w-7 h-7 rounded-lg text-gray-400 hover:text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-900/30 transition-colors"
                title="Delete binding"
            >
                <IconTrash class="w-3.5 h-3.5" />
            </button>
        </div>

        <!-- ── Detail Modal (centered) ── -->
        <Teleport to="body">
            <div v-if="isDrawerOpen" class="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-4">
                <div class="absolute inset-0 bg-black/60 backdrop-blur-sm" @click="closeDrawer"></div>
                <div class="relative w-full max-w-5xl max-h-[92vh] bg-white dark:bg-gray-900 shadow-2xl flex flex-col rounded-2xl border border-gray-200 dark:border-gray-700 overflow-hidden">
                    <!-- Modal header -->
                    <div class="shrink-0 flex items-center justify-between px-6 py-4 border-b dark:border-gray-700">
                        <div class="min-w-0">
                            <span class="text-[9px] font-black uppercase text-blue-500 tracking-widest">{{ cfg.label }} Binding</span>
                            <h3 class="text-lg font-black text-gray-900 dark:text-white truncate">{{ form.alias || binding.alias }}</h3>
                        </div>
                        <button @click="closeDrawer" class="p-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-500">
                            <IconClose class="w-5 h-5" />
                        </button>
                    </div>

                    <!-- Tabs -->
                    <div class="shrink-0 flex items-center gap-1 px-6 pt-3 border-b dark:border-gray-700 text-xs font-bold flex-wrap">
                        <button
                            @click="drawerTab = 'settings'"
                            :class="drawerTab === 'settings' ? 'text-blue-600 border-b-2 border-blue-600' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                            class="px-3 py-2 flex items-center gap-1.5"
                        >
                            <IconCog class="w-3.5 h-3.5" />
                            <span>Settings</span>
                        </button>
                        <button
                            @click="drawerTab = 'models'"
                            :class="drawerTab === 'models' ? 'text-blue-600 border-b-2 border-blue-600' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                            class="px-3 py-2 flex items-center gap-1.5"
                        >
                            <IconDatabase class="w-3.5 h-3.5" />
                            <span>Profiles</span>
                        </button>
                        <button
                            v-if="hasCommands"
                            @click="drawerTab = 'commands'"
                            :class="drawerTab === 'commands' ? 'text-blue-600 border-b-2 border-blue-600' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                            class="px-3 py-2 flex items-center gap-1.5"
                        >
                            <IconTerminal class="w-3.5 h-3.5" />
                            <span>Commands</span>
                        </button>
                        <button
                            v-if="hasZoo"
                            @click="drawerTab = 'zoo'"
                            :class="drawerTab === 'zoo' ? 'text-blue-600 border-b-2 border-blue-600' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'"
                            class="px-3 py-2 flex items-center gap-1.5"
                        >
                            <IconPlus class="w-3.5 h-3.5" />
                            <span>Zoo</span>
                        </button>
                    </div>

                    <!-- Body -->
                    <div class="grow min-h-0 overflow-y-auto custom-scrollbar px-6 py-5">
                        <!-- Settings Tab -->
                        <div v-if="drawerTab === 'settings'" class="space-y-5">
                            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                <div>
                                    <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Binding Alias</label>
                                    <input v-model="form.alias" type="text" class="input-field text-xs" />
                                </div>
                                <div>
                                    <label class="block text-xs font-bold uppercase text-gray-500 mb-1">Engine Type</label>
                                    <select v-model="form.name" disabled class="input-field text-xs">
                                        <option :value="form.name">{{ form.name }}</option>
                                    </select>
                                </div>
                            </div>

                            <div v-if="allFormParameters.length" class="space-y-4 border-t dark:border-gray-700 pt-4">
                                <h4 class="text-xs font-bold uppercase text-gray-500">Engine Parameters</h4>
                                <div v-for="param in allFormParameters" :key="param.name" class="space-y-1">
                                    <label class="block text-xs font-bold uppercase text-gray-500">
                                        {{ param.name.replace(/_/g, ' ') }}
                                        <span v-if="param.mandatory" class="text-red-500">*</span>
                                    </label>
                                    <select
                                        v-if="param.options && param.options.length"
                                        v-model="form.config[param.name]"
                                        class="input-field text-xs"
                                    >
                                        <option v-for="opt in parseOptions(param.options)" :key="opt" :value="opt">{{ opt }}</option>
                                    </select>
                                    <div v-else-if="param.type === 'bool'" class="flex items-center justify-between p-2.5 bg-gray-50 dark:bg-gray-800 rounded-lg border dark:border-gray-700">
                                        <span class="text-xs text-gray-600 dark:text-gray-400">{{ param.description }}</span>
                                        <button
                                            @click="form.config[param.name] = !form.config[param.name]"
                                            type="button"
                                            :class="[form.config[param.name] ? 'bg-blue-600' : 'bg-gray-300 dark:bg-gray-600', 'relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors']"
                                        >
                                            <span :class="[form.config[param.name] ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out']"></span>
                                        </button>
                                    </div>
                                    <div v-else class="relative">
                                        <input
                                            :type="(param.name.includes('key') || param.name.includes('token')) && !isKeyVisible[param.name] ? 'password' : 'text'"
                                            v-model="form.config[param.name]"
                                            class="input-field text-xs"
                                            :placeholder="param.description || param.default || ''"
                                            autocomplete="off"
                                        />
                                        <button
                                            v-if="param.name.includes('key') || param.name.includes('token')"
                                            type="button"
                                            @click="isKeyVisible[param.name] = !isKeyVisible[param.name]"
                                            class="absolute inset-y-0 right-0 px-2 flex items-center text-gray-400 hover:text-gray-600"
                                        >
                                            <IconEyeOff v-if="isKeyVisible[param.name]" class="w-4 h-4" />
                                            <IconEye v-else class="w-4 h-4" />
                                        </button>
                                    </div>
                                </div>
                            </div>

                            <div class="flex items-center justify-between p-3 bg-gray-50 dark:bg-gray-900 rounded-xl border dark:border-gray-700">
                                <span class="text-xs font-bold text-gray-800 dark:text-gray-200">Active Connection</span>
                                <button
                                    @click="form.is_active = !form.is_active"
                                    type="button"
                                    :class="[form.is_active ? 'bg-blue-600' : 'bg-gray-300 dark:bg-gray-600', 'relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors']"
                                >
                                    <span :class="[form.is_active ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out']"></span>
                                </button>
                            </div>
                        </div>

                        <!-- Profiles Tab -->
                        <div v-else-if="drawerTab === 'models'">
                            <ModelProfilesGridHost
                                :binding="binding"
                                :binding-type="bindingType"
                                @changed="refreshAfterProfilesChange"
                            />
                        </div>

                        <!-- Commands Tab -->
                        <div v-else-if="drawerTab === 'commands' && hasCommands" class="space-y-4">
                            <!-- Profile selector for profile-scoped commands (profile_commands:) -->
                            <div v-if="allCommands.some(c => c.scope === 'profile') && bindingProfiles.length" class="flex items-center gap-2 p-3 bg-indigo-50 dark:bg-indigo-900/20 rounded-xl border border-indigo-200 dark:border-indigo-800">
                                <span class="text-[11px] font-bold uppercase text-indigo-600 dark:text-indigo-300">Profile</span>
                                <select v-model="selectedProfileAlias" class="text-xs px-2 py-1 rounded-lg border border-indigo-300 dark:border-indigo-700 bg-white dark:bg-gray-800">
                                    <option :value="null">Default profile</option>
                                    <option v-for="p in bindingProfiles" :key="p.alias" :value="p.alias">{{ p.title }}</option>
                                </select>
                            </div>
                            <div v-for="cmd in allCommands" :key="cmd.name + ':' + (cmd.scope || 'binding')" class="p-4 bg-gray-50 dark:bg-gray-800/60 rounded-2xl border dark:border-gray-700">
                                <div class="flex items-start justify-between gap-3 mb-2">
                                    <div class="min-w-0">
                                        <h5 class="font-bold text-sm text-gray-900 dark:text-white flex items-center gap-2">
                                            <IconTerminal class="w-4 h-4 text-blue-500" />
                                            <span>{{ cmd.title || cmd.name }}</span>
                                            <code class="text-[10px] px-1.5 py-0.5 rounded bg-gray-200 dark:bg-gray-700 text-gray-600 dark:text-gray-300">{{ cmd.name }}</code>
                                            <span v-if="cmd.scope === 'profile'" class="text-[9px] px-1.5 py-0.5 rounded-full bg-indigo-100 dark:bg-indigo-900/40 text-indigo-700 dark:text-indigo-300 font-bold uppercase">Profile</span>
                                        </h5>
                                        <p v-if="cmd.description" class="text-xs text-gray-500 mt-0.5">{{ cmd.description }}</p>
                                    </div>
                                    <button
                                        @click="executeCommand(cmd)"
                                        class="btn btn-primary btn-sm flex items-center gap-1.5 shrink-0"
                                        :disabled="cmd.invocable === false || (currentTask && (currentTask.status === 'running' || currentTask.status === 'pending'))"
                                        :title="cmd.invocable === false ? 'This command is declared but not implemented by the binding.' : 'Run this command'"
                                    >
                                        <IconPlayCircle class="w-4 h-4" />
                                        <span>Execute</span>
                                    </button>
                                </div>

                                <!-- One-click presets (templates) -->
                                <div v-if="cmd.templates && cmd.templates.length" class="flex flex-wrap items-center gap-1.5 mt-2">
                                    <span class="text-[10px] font-bold uppercase text-gray-400">Presets:</span>
                                    <button
                                        v-for="(tpl, ti) in cmd.templates"
                                        :key="ti"
                                        @click="applyTemplate(cmd, tpl)"
                                        type="button"
                                        class="text-[11px] px-2 py-1 rounded-full bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800 hover:bg-blue-100 dark:hover:bg-blue-900/50"
                                        :title="tpl.description || tpl.name"
                                    >
                                        {{ tpl.name }}<span v-if="tpl.size" class="opacity-60"> · {{ tpl.size }}</span>
                                    </button>
                                </div>

                                <div v-if="cmd.parameters && cmd.parameters.length" class="space-y-2.5 bg-white dark:bg-gray-900/40 p-3 rounded-xl border dark:border-gray-700 mt-2">
                                    <div v-for="p in cmd.parameters" :key="p.name">
                                        <label class="flex items-center gap-1 text-[10px] font-bold uppercase text-gray-500 mb-1">
                                            <span>{{ p.name }}</span>
                                            <span v-if="p.mandatory" class="text-rose-500" title="Required">*</span>
                                            <span class="ml-auto font-normal normal-case text-gray-400">{{ p.type }}</span>
                                        </label>

                                        <!-- Boolean toggle -->
                                        <button
                                            v-if="p.type === 'bool'"
                                            @click="commandParams[cmd.name][p.name] = !commandParams[cmd.name][p.name]"
                                            type="button"
                                            :class="[commandParams[cmd.name][p.name] ? 'bg-blue-600' : 'bg-gray-300 dark:bg-gray-600', 'relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors']"
                                        >
                                            <span :class="[commandParams[cmd.name][p.name] ? 'translate-x-4' : 'translate-x-0', 'pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out']"></span>
                                        </button>
                                        <!-- Enum select -->
                                        <select
                                            v-else-if="p.options && p.options.length"
                                            v-model="commandParams[cmd.name][p.name]"
                                            class="input-field text-xs"
                                        >
                                            <option v-for="opt in p.options" :key="opt" :value="opt">{{ opt }}</option>
                                        </select>
                                        <!-- Secret / password -->
                                        <input
                                            v-else-if="p.type === 'password' || p.is_secret"
                                            type="password"
                                            v-model="commandParams[cmd.name][p.name]"
                                            class="input-field text-xs"
                                            autocomplete="off"
                                            :placeholder="p.default != null ? String(p.default) : ''"
                                        />
                                        <!-- Free text -->
                                        <input
                                            v-else
                                            type="text"
                                            v-model="commandParams[cmd.name][p.name]"
                                            class="input-field text-xs"
                                            :placeholder="p.default != null ? String(p.default) : ''"
                                        />

                                        <p v-if="p.description" class="text-[10px] text-gray-400 mt-0.5">{{ p.description }}</p>
                                    </div>
                                </div>

                                <div v-if="currentTask && lastExecutedCommandName === cmd.name && (currentTask.status === 'running' || currentTask.status === 'pending')" class="mt-3">
                                    <div class="flex justify-between text-xs mb-1 font-semibold text-blue-600">
                                        <span>Running...</span>
                                        <span>{{ currentTask.progress }}%</span>
                                    </div>
                                    <div class="w-full bg-gray-200 dark:bg-gray-700 rounded-full h-1.5">
                                        <div class="bg-blue-600 h-1.5 rounded-full transition-all" :style="{ width: currentTask.progress + '%' }"></div>
                                    </div>
                                </div>

                                <div v-if="commandPendingInput && lastExecutedCommandName === cmd.name"
                                     class="mt-3 p-3 rounded-lg border border-amber-300/60 bg-amber-50/60 dark:bg-amber-950/20 dark:border-amber-700/50">
                                    <h6 class="text-xs font-bold text-amber-800 dark:text-amber-300 mb-1 flex items-center gap-1.5">
                                        <span>✋ Input required</span>
                                    </h6>
                                    <p v-if="commandPendingInput.spec?.message" class="text-[11px] text-amber-900/80 dark:text-amber-200/80 mb-2">
                                        {{ commandPendingInput.spec.message }}
                                    </p>
                                    <div class="space-y-2">
                                        <div v-for="f in (commandPendingInput.spec?.fields || [])" :key="f.name">
                                            <label class="block text-[10px] font-bold uppercase tracking-wide text-gray-500 mb-0.5">
                                                {{ f.label || f.name }}<span v-if="f.required" class="text-rose-500">*</span>
                                            </label>
                                            <select v-if="f.type === 'select'" v-model="inputValues[f.name]" class="input-field w-full text-sm">
                                                <option value="" disabled>— select —</option>
                                                <option v-for="opt in parseOptions(f.options)" :key="opt" :value="opt">{{ opt }}</option>
                                            </select>
                                            <textarea v-else-if="f.type === 'textarea'" v-model="inputValues[f.name]" rows="3" class="input-field w-full text-sm"></textarea>
                                            <input v-else-if="f.type === 'bool'" type="checkbox" v-model="inputValues[f.name]" class="h-4 w-4" />
                                            <input v-else-if="f.type === 'number'" type="number" v-model="inputValues[f.name]" class="input-field w-full text-sm" />
                                            <input v-else type="text" v-model="inputValues[f.name]" :placeholder="f.placeholder || ''" class="input-field w-full text-sm" />
                                            <p v-if="f.help" class="text-[10px] text-gray-400 mt-0.5">{{ f.help }}</p>
                                        </div>
                                    </div>
                                    <div class="flex justify-end mt-2">
                                        <button type="button" class="btn btn-primary btn-sm flex items-center gap-1.5"
                                                :disabled="isSubmittingInput" @click="submitTaskInput">
                                            <IconAnimateSpin v-if="isSubmittingInput" class="w-4 h-4 animate-spin" />
                                            <span>{{ isSubmittingInput ? 'Submitting…' : 'Submit' }}</span>
                                        </button>
                                    </div>
                                </div>

                                <div v-if="activeCommandResult && lastExecutedCommandName === cmd.name && currentTask?.status === 'completed'" class="mt-3 p-3 bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-800 rounded-xl">
                                    <h6 class="text-xs font-bold text-green-800 dark:text-green-300 mb-2 flex items-center gap-1.5">
                                        <IconCheckCircle class="w-3.5 h-3.5" />
                                        <span>Command Finished</span>
                                    </h6>
                                    <!-- Rich outputs envelope (outputs[]): audio/image/table/options/text/url/... -->
                                    <div v-if="Array.isArray(activeCommandResult?.outputs) && activeCommandResult.outputs.length" class="space-y-2 mb-2">
                                        <template v-for="(out, oi) in activeCommandResult.outputs" :key="oi">
                                            <div v-if="out.type === 'text' || out.type === 'markdown'" class="text-xs text-gray-800 dark:text-gray-200">
                                                <span v-if="out.title" class="font-bold block mb-0.5">{{ out.title }}</span>
                                                <div class="whitespace-pre-wrap">{{ out.text || out.markdown }}</div>
                                            </div>
                                            <audio v-else-if="out.type === 'audio'" class="w-full" controls :src="out.src || out.path"></audio>
                                            <div v-else-if="out.type === 'image'" class="text-xs">
                                                <img :src="out.src || out.path" :alt="out.label || 'output'" class="max-w-full rounded-lg" />
                                            </div>
                                            <div v-else-if="out.type === 'url' || out.type === 'link'" class="text-xs">
                                                <a :href="out.url || out.href" target="_blank" rel="noopener" class="text-blue-600 underline break-all">{{ out.label || out.text || out.url || out.href }}</a>
                                            </div>
                                            <div v-else-if="out.type === 'options'" class="text-xs">
                                                <span class="font-bold">{{ out.label || out.name }}:</span>
                                                <span class="ml-1">{{ (out.options || []).map(o => o.label || o.value || o).join(', ') }}</span>
                                            </div>
                                            <div v-else-if="out.type === 'file' || out.type === 'path'" class="text-xs">
                                                <span class="font-bold">{{ out.label || 'File' }}:</span> <code class="break-all">{{ out.path }}</code>
                                            </div>
                                            <div v-else class="text-xs"><JsonRenderer :json="out" /></div>
                                        </template>
                                    </div>
                                    <div v-if="typeof activeCommandResult === 'object'">
                                        <JsonRenderer :json="activeCommandResult" />
                                    </div>
                                    <div v-else class="whitespace-pre-wrap text-xs font-mono text-gray-800 dark:text-gray-200">{{ activeCommandResult }}</div>
                                </div>
                            </div>
                        </div>

                        <!-- Zoo Tab -->
                        <div v-else-if="drawerTab === 'zoo' && hasZoo">
                            <BindingZooHost :binding="binding" :binding-type="bindingType" />
                        </div>
                    </div>

                    <!-- Footer -->
                    <div class="shrink-0 flex items-center justify-between gap-3 px-6 py-3 border-t dark:border-gray-700 bg-gray-50 dark:bg-gray-900">
                        <button @click="deleteBinding" class="btn btn-secondary text-rose-500 flex items-center gap-1.5">
                            <IconTrash class="w-4 h-4" />
                            <span>Delete Binding</span>
                        </button>
                        <div class="flex items-center gap-2">
                            <button @click="closeDrawer" class="btn btn-secondary">
                                <IconClose class="w-4 h-4 mr-1.5" />
                                Close
                            </button>
                            <button
                                v-if="drawerTab === 'settings'"
                                @click="saveSettings"
                                :disabled="isSaving"
                                class="btn btn-primary flex items-center gap-1.5"
                            >
                                <IconAnimateSpin v-if="isSaving" class="w-4 h-4 animate-spin" />
                                <IconSave v-else class="w-4 h-4" />
                                <span>{{ isSaving ? 'Saving...' : 'Save Settings' }}</span>
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        </Teleport>
    </div>
</template>

<script>
import { defineAsyncComponent } from 'vue';
// Lazy wrappers break the circular import chain: BindingCard imports
// BindingSettingsPanel's ModelsGrid child indirectly, so we import it async
// inside the component's own script block.
export default {
    components: {
        ModelProfilesGridHost: defineAsyncComponent(() => import('./ModelProfilesGrid.vue')),
        BindingZooHost: defineAsyncComponent(() => import('./BindingZoo.vue')),
    },
};
</script>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; height: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>

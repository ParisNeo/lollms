
<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { useAdminStore } from '../../../stores/admin';
import { useUiStore } from '../../../stores/ui';
import MessageContentRenderer from '../../ui/MessageContentRenderer/MessageContentRenderer.vue';
import IconPlus from '../../../assets/icons/IconPlus.vue';
import IconCircle from '../../../assets/icons/IconCircle.vue';
import IconServer from '../../../assets/icons/IconServer.vue';
import IconPencil from '../../../assets/icons/IconPencil.vue';
import IconTrash from '../../../assets/icons/IconTrash.vue';
import IconArrowLeft from '../../../assets/icons/IconArrowLeft.vue';
import IconAnimateSpin from '../../../assets/icons/IconAnimateSpin.vue';
import IconEye from '../../../assets/icons/IconEye.vue';
import IconEyeOff from '../../../assets/icons/IconEyeOff.vue';
import IconCheckCircle from '../../../assets/icons/IconCheckCircle.vue';
import IconTerminal from '../../../assets/icons/ui/IconTerminal.vue';
import IconPlayCircle from '../../../assets/icons/IconPlayCircle.vue';
import {
    availableBindingTypes,
    configuredBindings,
    loadBindingCategory,
    addBinding,
    updateBinding,
    deleteBinding,
    bindingCategory,
} from './onboardingBindingCategories';

const props = defineProps({
    category: { type: String, required: true },
});

const adminStore = useAdminStore();
const uiStore = useUiStore();

const isAdding = ref(false);
const isSaving = ref(false);
const selectedTypeName = ref(null);
const form = ref({ alias: '', name: '', config: {} });
const visibleKeys = ref({});

const descriptor = computed(() => bindingCategory(props.category));
const types = computed(() => availableBindingTypes(props.category));
const bindings = computed(() => configuredBindings(props.category));
const activeType = computed(() => types.value.find((t) => (t.binding_name || t.name) === selectedTypeName.value) || null);
const isRequired = computed(() => !!descriptor.value?.required);
const isSatisfied = computed(() => bindings.value.length > 0);

const formParameters = computed(() => {
    const type = activeType.value;
    const configKeys = Object.keys(form.value.config || {});

    if (!type) {
        return configKeys.map((name) => ({
            name,
            type: typeof form.value.config[name] === 'boolean' ? 'bool' : 'str',
            description: '(persisted key)',
            mandatory: false,
        }));
    }

    const declared = type.input_parameters || type.global_input_parameters || type.parameters || [];
    const modelNames = new Set(
        (type.model_parameters || type.model_input_parameters || []).map((p) => p.name)
    );
    const declaredNames = new Set(declared.map((p) => p.name));
    const extras = configKeys
        .filter((k) => !declaredNames.has(k) && !modelNames.has(k) && k !== 'model_name')
        .map((name) => ({
            name,
            type: typeof form.value.config[name] === 'boolean' ? 'bool' : 'str',
            description: '(configuration key)',
            mandatory: false,
        }));

    return [...declared.filter((p) => !modelNames.has(p.name)), ...extras];
});

function parseOptions(options) {
    if (Array.isArray(options)) return options;
    if (typeof options === 'string') return options.split(',').map((o) => o.trim()).filter(Boolean);
    return [];
}

function isSecret(name) {
    return name.includes('key') || name.includes('token');
}

function resetForm() {
    isAdding.value = false;
    selectedTypeName.value = null;
    form.value = { alias: '', name: '', config: {} };
    visibleKeys.value = {};
}

function startAdd() {
    resetForm();
    isAdding.value = true;
}

function selectType(type) {
    const name = type.binding_name || type.name;
    selectedTypeName.value = name;
    const config = {};
    const declared = type.input_parameters || type.global_input_parameters || type.parameters || [];
    declared.forEach((param) => {
        if (param.default !== undefined) {
            config[param.name] = param.default;
        } else if (param.type === 'bool') {
            config[param.name] = false;
        } else if (param.type === 'int' || param.type === 'float') {
            config[param.name] = 0;
        } else {
            config[param.name] = '';
        }
    });
    form.value = { alias: `${name}_config`, name, config };
}

function edit(binding) {
    isAdding.value = true;
    selectedTypeName.value = binding.name;
    form.value = JSON.parse(JSON.stringify(binding));
}

async function save() {
    if (!form.value.alias || !form.value.name) {
        uiStore.addNotification('An alias and a binding type are required.', 'warning');
        return;
    }
    isSaving.value = true;
    try {
        if (form.value.id) {
            await updateBinding(props.category, form.value.id, form.value);
        } else {
            await addBinding(props.category, form.value);
        }
        resetForm();
    } catch (error) {
        console.error('[Onboarding] Saving binding failed:', error);
        uiStore.addNotification('Could not save this configuration.', 'error');
    } finally {
        isSaving.value = false;
    }
}

async function remove(binding) {
    try {
        await deleteBinding(props.category, binding.id);
    } catch (error) {
        console.error('[Onboarding] Deleting binding failed:', error);
        uiStore.addNotification('Could not delete this configuration.', 'error');
    }
}

function runCommand(command) {
    adminStore.executeBindingCommand(null, command.name, form.value.config);
}

watch(() => props.category, () => {
    resetForm();
    loadBindingCategory(props.category);
});

onMounted(() => loadBindingCategory(props.category));
</script>

<template>
    <section class="space-y-4">
        <!-- Header -->
        <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
                <h3 class="text-base font-black tracking-tight text-text-main">{{ descriptor?.title || category }}</h3>
                <p class="text-[12px] text-text-dim leading-relaxed">{{ descriptor?.blurb }}</p>
            </div>
            <button
                v-if="!isAdding"
                type="button"
                class="btn btn-primary btn-xs h-8 shrink-0 flex items-center gap-1"
                @click="startAdd"
            >
                <IconPlus class="w-3.5 h-3.5" />
                Add provider
            </button>
        </div>

        <!-- Add / edit flow -->
        <div v-if="isAdding" class="rounded-2xl border border-border-main bg-bg-elevated p-4 space-y-4">
            <!-- Type picker -->
            <template v-if="!selectedTypeName">
                <div class="flex items-center justify-between">
                    <h4 class="text-[11px] font-black uppercase tracking-widest text-text-dim">Choose a provider</h4>
                    <button type="button" class="text-[11px] font-bold text-text-dim hover:text-red-500" @click="resetForm">Cancel</button>
                </div>
                <div v-if="types.length" class="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-[280px] overflow-y-auto custom-scrollbar pr-1">
                    <button
                        v-for="type in types"
                        :key="type.binding_name || type.name"
                        type="button"
                        class="text-left rounded-xl border border-border-main bg-bg-card p-3 hover:border-blue-500 transition-colors"
                        @click="selectType(type)"
                    >
                        <div class="text-[12px] font-bold text-text-main">{{ type.title || type.name }}</div>
                        <p class="text-[11px] text-text-dim line-clamp-2">{{ type.description || 'No description provided.' }}</p>
                    </button>
                </div>
                <div v-else class="rounded-xl border border-dashed border-border-main p-6 text-center text-[12px] text-text-dim">
                    No provider is available. Install one from the Model Zoo in the admin panel.
                </div>
            </template>

            <!-- Configuration form -->
            <template v-else>
                <div class="flex items-center justify-between border-b border-border-main pb-2">
                    <div class="flex items-center gap-2 min-w-0">
                        <button type="button" class="p-1.5 rounded-lg hover:bg-bg-hover" @click="selectedTypeName = null">
                            <IconArrowLeft class="w-4 h-4 text-text-dim" />
                        </button>
                        <span class="text-[12px] font-bold text-blue-600 dark:text-blue-400 truncate">
                            {{ activeType?.title || selectedTypeName }}
                        </span>
                    </div>
                    <span class="text-[10px] font-black uppercase tracking-widest text-text-dim">Parameters</span>
                </div>

                <div class="space-y-3 max-h-[280px] overflow-y-auto custom-scrollbar pr-1">
                    <div>
                        <label class="label text-[11px]">Friendly alias</label>
                        <input v-model="form.alias" class="input-field text-[12px]" placeholder="e.g. My local Ollama">
                    </div>

                    <div v-if="activeType?.description" class="rounded-xl border border-border-main bg-bg-card p-3">
                        <MessageContentRenderer :content="activeType.description" class="text-[11.5px] text-text-dim" />
                    </div>

                    <div v-for="param in formParameters" :key="param.name" class="space-y-1">
                        <label class="block text-[10px] font-black uppercase tracking-widest text-text-dim">
                            {{ param.name.replace(/_/g, ' ') }}
                            <span v-if="param.mandatory" class="text-red-500">*</span>
                        </label>

                        <select
                            v-if="parseOptions(param.options).length"
                            v-model="form.config[param.name]"
                            class="input-field text-[12px]"
                        >
                            <option v-for="option in parseOptions(param.options)" :key="option" :value="option">{{ option }}</option>
                        </select>

                        <div
                            v-else-if="param.type === 'bool'"
                            class="flex items-center justify-between gap-3 rounded-xl border border-border-main bg-bg-card px-3 py-2"
                        >
                            <span class="text-[11px] text-text-dim">{{ param.description }}</span>
                            <button
                                type="button"
                                class="relative inline-flex h-5 w-9 shrink-0 rounded-full border-2 border-transparent transition-colors"
                                :class="form.config[param.name] ? 'bg-blue-600' : 'bg-gray-300 dark:bg-gray-600'"
                                @click="form.config[param.name] = !form.config[param.name]"
                            >
                                <span
                                    class="inline-block h-4 w-4 rounded-full bg-white shadow transform transition"
                                    :class="form.config[param.name] ? 'translate-x-4' : 'translate-x-0'"
                                ></span>
                            </button>
                        </div>

                        <div v-else class="relative">
                            <input
                                v-model="form.config[param.name]"
                                :type="isSecret(param.name) && !visibleKeys[param.name] ? 'password' : 'text'"
                                class="input-field text-[12px]"
                                :placeholder="param.description || 'Enter value...'"
                            >
                            <button
                                v-if="isSecret(param.name)"
                                type="button"
                                class="absolute inset-y-0 right-0 px-3 flex items-center text-text-dim hover:text-blue-500"
                                @click="visibleKeys[param.name] = !visibleKeys[param.name]"
                            >
                                <IconEyeOff v-if="visibleKeys[param.name]" class="w-4 h-4" />
                                <IconEye v-else class="w-4 h-4" />
                            </button>
                        </div>
                    </div>

                    <div v-if="activeType?.commands?.length" class="pt-2 border-t border-border-main space-y-2">
                        <h5 class="text-[10px] font-black uppercase tracking-widest text-text-dim">Quick actions</h5>
                        <button
                            v-for="command in activeType.commands"
                            :key="command.name"
                            type="button"
                            class="w-full flex items-center justify-between gap-2 rounded-lg border border-border-main bg-bg-card px-3 py-2 hover:bg-bg-hover transition-colors"
                            @click="runCommand(command)"
                        >
                            <span class="flex items-center gap-2 text-[11px] font-bold text-text-main">
                                <IconTerminal class="w-3.5 h-3.5 text-text-dim" />
                                {{ command.title || command.name }}
                            </span>
                            <IconPlayCircle class="w-4 h-4 text-blue-500" />
                        </button>
                    </div>
                </div>

                <div class="flex justify-end gap-2 pt-2">
                    <button type="button" class="btn btn-secondary btn-xs h-8" @click="selectedTypeName = null">Back</button>
                    <button type="button" class="btn btn-primary btn-xs h-8 px-5 flex items-center gap-1.5" :disabled="isSaving" @click="save">
                        <IconAnimateSpin v-if="isSaving" class="w-3.5 h-3.5 animate-spin" />
                        Save configuration
                    </button>
                </div>
            </template>
        </div>

        <!-- Configured list -->
        <div v-else class="space-y-2">
            <div v-if="!bindings.length" class="rounded-2xl border border-dashed border-border-main p-8 text-center">
                <IconCircle class="w-9 h-9 mx-auto mb-2 text-text-dim opacity-50" />
                <p class="text-[12px] font-bold text-text-dim">No provider configured yet</p>
                <p class="text-[11px] text-text-dim mt-0.5">
                    {{ isRequired ? 'One is required to continue. Use "Add provider" above.' : 'Optional - add one later in the admin panel.' }}
                </p>
            </div>

            <div
                v-for="binding in bindings"
                :key="binding.id"
                class="flex items-center justify-between gap-3 rounded-xl border border-border-main bg-bg-card px-3 py-2.5"
            >
                <button type="button" class="flex items-center gap-3 min-w-0 text-left grow" @click="edit(binding)">
                    <span class="p-2 rounded-lg bg-bg-elevated text-blue-500 shrink-0">
                        <IconServer class="w-4 h-4" />
                    </span>
                    <span class="min-w-0">
                        <span class="block text-[12px] font-bold text-text-main truncate">{{ binding.alias }}</span>
                        <span class="block text-[10px] font-black uppercase tracking-widest text-text-dim">{{ binding.name }}</span>
                    </span>
                </button>
                <div class="flex items-center gap-1 shrink-0">
                    <button type="button" class="p-1.5 rounded-lg text-text-dim hover:text-blue-500 hover:bg-bg-hover" title="Edit" @click="edit(binding)">
                        <IconPencil class="w-3.5 h-3.5" />
                    </button>
                    <button type="button" class="p-1.5 rounded-lg text-text-dim hover:text-red-500 hover:bg-bg-hover" title="Delete" @click="remove(binding)">
                        <IconTrash class="w-3.5 h-3.5" />
                    </button>
                </div>
            </div>

            <div
                v-if="isSatisfied && isRequired"
                class="flex items-center gap-2 rounded-xl border border-emerald-200 dark:border-emerald-900/40 bg-emerald-50 dark:bg-emerald-900/20 px-3 py-2 text-[11px] font-bold text-emerald-700 dark:text-emerald-300"
            >
                <IconCheckCircle class="w-4 h-4 shrink-0" />
                <span>Engine ready. More bindings can be added later in the admin panel.</span>
            </div>
        </div>
    </section>
</template>

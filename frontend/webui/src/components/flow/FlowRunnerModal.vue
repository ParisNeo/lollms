<template>
    <div class="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
        <div class="bg-white dark:bg-gray-900 rounded-xl shadow-2xl w-full max-w-7xl h-[90vh] flex flex-col border dark:border-gray-700 overflow-hidden animate-in fade-in zoom-in-95 duration-200">
            
            <!-- Header -->
            <div class="p-4 border-b dark:border-gray-700 flex justify-between items-center bg-gray-50 dark:bg-gray-800/80">
                <div class="flex items-center gap-4">
                    <button v-if="step === 'results'" @click="step = 'inputs'" class="p-2 hover:bg-gray-200 dark:hover:bg-gray-700 rounded-full transition-colors text-gray-500" title="Back to Inputs">
                        <IconArrowLeft class="w-5 h-5" />
                    </button>
                    <div>
                        <h3 class="text-xl font-bold text-gray-800 dark:text-gray-100 flex items-center gap-2">
                            <IconPlayCircle class="w-6 h-6 text-green-500" />
                            {{ flowName }}
                        </h3>
                        <div class="flex items-center gap-2 mt-0.5">
                            <span class="text-[10px] font-black uppercase px-1.5 py-0.5 rounded bg-blue-100 dark:bg-blue-900/40 text-blue-600">
                                {{ step === 'inputs' ? 'Step 1: Configuration' : 'Step 2: Execution' }}
                            </span>
                            <span class="text-[10px] text-gray-400 font-mono" v-if="taskId">Task: {{ taskId.split('-')[0] }}</span>
                        </div>
                    </div>
                </div>
                <button @click="$emit('close')" class="text-gray-400 hover:text-red-500 transition-colors p-1 hover:bg-gray-100 dark:hover:bg-gray-700 rounded-full">
                    <IconXMark class="w-6 h-6"/>
                </button>
            </div>

            <!-- Main Content Area -->
            <div class="grow flex flex-col min-h-0 bg-gray-50 dark:bg-gray-900">
                
                <!-- STEP 1: INPUTS -->
                <div v-if="step === 'inputs'" class="grow overflow-y-auto p-6 space-y-6">
                    <div class="max-w-5xl mx-auto">
                        <div class="flex items-center gap-3 mb-6">
                            <div class="w-10 h-10 rounded-full bg-blue-100 dark:bg-blue-900/30 flex items-center justify-center text-blue-600">
                                <IconSettings class="w-6 h-6" />
                            </div>
                            <div>
                                <h4 class="font-bold text-gray-800 dark:text-white">Workflow Inputs</h4>
                                <p class="text-xs text-gray-500">Configure the variables for this run.</p>
                            </div>
                        </div>

                        <div v-if="requiredInputs.length === 0" class="p-10 text-center border-2 border-dashed dark:border-gray-800 rounded-3xl">
                            <IconCheckCircle class="w-12 h-12 text-green-500 mx-auto mb-3 opacity-20" />
                            <p class="text-gray-500">This workflow is self-contained and requires no manual inputs.</p>
                        </div>
                        
                        <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-4">
                            <div v-for="inp in requiredInputs" :key="inp.key" class="bg-white dark:bg-gray-800 rounded-2xl border dark:border-gray-700 shadow-sm transition-all focus-within:ring-2 focus-within:ring-blue-500/20 overflow-hidden" :class="isTextLikeInput(inp) ? 'md:col-span-2' : ''">
                                <div class="flex items-center justify-between gap-3 px-5 py-3 border-b dark:border-gray-700/70">
                                    <label class="text-[10px] font-black uppercase text-gray-400 tracking-widest truncate">
                                        {{ inp.nodeLabel }} <span class="text-gray-300 dark:text-gray-600 mx-1">/</span> {{ inp.inputName }}
                                    </label>
                                    <div class="flex items-center gap-2 shrink-0">
                                        <button
                                            v-if="isTextLikeInput(inp)"
                                            @click="pickFileForInput(inp)"
                                            class="btn btn-secondary btn-xs gap-1"
                                            :disabled="uploadingInput === inp.key"
                                            title="Upload a .txt / .md / .pdf / .docx file and extract its text"
                                        >
                                            <IconArrowUpTray class="w-3.5 h-3.5" />
                                            {{ uploadingInput === inp.key ? 'Reading...' : 'Upload' }}
                                        </button>
                                        <span class="text-[9px] font-bold px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-700 text-gray-500 uppercase">{{ inp.type }}</span>
                                    </div>
                                </div>

                                <div class="p-5">
                                    <textarea v-if="isTextLikeInput(inp) && (inp.isLongText || inputLength(inp) > 50 || inp.inputName.toLowerCase().includes('prompt'))"
                                        v-model="inputValues[inp.nodeId][inp.inputName]"
                                        class="input-field w-full h-48 resize-y text-sm leading-relaxed"
                                        placeholder="Type your text, or upload a file..."></textarea>

                                    <input v-else-if="inp.type === 'int' || inp.type === 'float'"
                                        type="number" v-model.number="inputValues[inp.nodeId][inp.inputName]"
                                        class="input-field w-full font-mono" :step="inp.type === 'float' ? 'any' : '1'">

                                <div v-else-if="inp.type === 'boolean'" class="flex items-center gap-3 py-2">
                                    <button @click="inputValues[inp.nodeId][inp.inputName] = !inputValues[inp.nodeId][inp.inputName]" 
                                        class="relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200" 
                                        :class="inputValues[inp.nodeId][inp.inputName] ? 'bg-blue-600' : 'bg-gray-300 dark:bg-gray-700'">
                                        <span class="pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow ring-0 transition duration-200" :class="inputValues[inp.nodeId][inp.inputName] ? 'translate-x-5' : 'translate-x-0'"></span>
                                    </button>
                                    <span class="text-sm font-medium">{{ inputValues[inp.nodeId][inp.inputName] ? 'Enabled' : 'Disabled' }}</span>
                                </div>

                                <!-- MODEL SELECTOR -->
                                <select
                                    v-else-if="inp.type === 'model_selection'"
                                    v-model="inputValues[inp.nodeId][inp.inputName]"
                                    class="input-field w-full"
                                >
                                    <option value="">Default model (from your settings)</option>
                                    <optgroup
                                        v-for="group in dataStore.availableLLMModelsGrouped"
                                        :key="group.label"
                                        :label="group.label"
                                    >
                                        <option v-for="item in group.items" :key="item.id" :value="item.id">{{ item.name }}</option>
                                    </optgroup>
                                </select>

                                <!-- NODE PICKER (loop target, etc.) -->
                                <select
                                    v-else-if="inp.type === 'node_ref'"
                                    v-model="inputValues[inp.nodeId][inp.inputName]"
                                    class="input-field w-full"
                                >
                                    <option value="">Select a node...</option>
                                    <option v-for="cand in nodeRefCandidates(inp.nodeId)" :key="cand.id" :value="cand.id">{{ cand.label }}</option>
                                </select>

                                <!-- DATASTORE PICKER -->
                                <select
                                    v-else-if="inp.type === 'datastore'"
                                    v-model="inputValues[inp.nodeId][inp.inputName]"
                                    class="input-field w-full"
                                >
                                    <option value="">Select a datastore...</option>
                                    <option v-for="ds in datastoreOptions" :key="ds.id" :value="ds.name">{{ ds.name }}</option>
                                </select>

                                    <input v-else v-model="inputValues[inp.nodeId][inp.inputName]" class="input-field w-full" placeholder="Enter value...">
                                </div>
                            </div>
                        </div>
                        <p v-if="uploadError" class="text-xs text-red-500 text-center">{{ uploadError }}</p>
                    </div>
                </div>

                <!-- STEP 2: RESULTS -->
                <div v-if="step === 'results'" class="grow flex flex-col min-h-0">
                    
                    <!-- Progress Bar (Always visible during run) -->
                    <div v-if="isRunning" class="px-6 py-4 bg-white dark:bg-gray-800 border-b dark:border-gray-700">
                        <div class="flex justify-between items-center mb-2">
                            <span class="text-xs font-bold text-blue-600 animate-pulse">WORKFLOW IN PROGRESS...</span>
                            <span class="text-xs font-mono text-gray-500">{{ overallProgress }}%</span>
                        </div>
                        <div class="h-1.5 w-full bg-gray-100 dark:bg-gray-700 rounded-full overflow-hidden">
                            <div class="h-full bg-blue-500 transition-all duration-500" :style="{ width: overallProgress + '%' }"></div>
                        </div>
                    </div>

                    <div class="grow overflow-y-auto p-6">
                        <div class="max-w-4xl mx-auto space-y-6">

                            <!-- Live execution timeline (from task logs) -->
                            <div v-if="runLogs.length > 0" class="bg-white dark:bg-gray-800 rounded-2xl border dark:border-gray-700 overflow-hidden">
                                <div class="px-4 py-2 bg-gray-50 dark:bg-gray-800/50 border-b dark:border-gray-700 flex items-center justify-between">
                                    <span class="text-[10px] font-black uppercase tracking-widest text-gray-400">Execution timeline</span>
                                    <span class="text-[10px] font-mono text-gray-400">{{ runLogs.length }} steps</span>
                                </div>
                                <ul class="p-3 space-y-1 max-h-48 overflow-y-auto custom-scrollbar">
                                    <li
                                        v-for="(entry, idx) in runLogs"
                                        :key="idx"
                                        class="text-[11px] font-mono flex items-start gap-2"
                                        :class="entry.level === 'ERROR' ? 'text-red-500' : 'text-gray-500'"
                                    >
                                        <span class="opacity-50 shrink-0">{{ formatLogTime(entry.timestamp) }}</span>
                                        <span class="break-words">{{ entry.message }}</span>
                                    </li>
                                </ul>
                            </div>

                            <!-- Error Alert -->
                            <div v-if="executionError" class="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-2xl p-5 animate-in slide-in-from-top-2">
                                <div class="flex items-start gap-4">
                                    <IconError class="w-6 h-6 text-red-500 mt-1" />
                                    <div class="grow min-w-0">
                                        <h4 class="font-bold text-red-700 dark:text-red-400">Execution Error</h4>
                                        <pre class="mt-3 text-xs font-mono whitespace-pre-wrap overflow-x-auto bg-black/5 dark:bg-black/40 p-4 rounded-xl border dark:border-red-900/30 text-red-900 dark:text-red-300 max-h-80">{{ executionError }}</pre>
                                        <button @click="step = 'inputs'" class="mt-4 btn btn-secondary btn-sm">Adjust Inputs & Retry</button>
                                    </div>
                                </div>
                            </div>

                            <!-- Saved artefacts (persisted in the flow's discussion space) -->
                            <div v-if="executionArtefacts.length > 0" class="bg-white dark:bg-gray-800 rounded-2xl border dark:border-gray-700 overflow-hidden">
                                <div class="px-4 py-2.5 bg-gray-50 dark:bg-gray-800/50 border-b dark:border-gray-700 flex items-center justify-between">
                                    <span class="text-[10px] font-black uppercase tracking-widest text-gray-400 flex items-center gap-2">
                                        <IconCheckCircle class="w-4 h-4 text-emerald-500" />
                                        Saved artefacts ({{ executionArtefacts.length }})
                                    </span>
                                    <span v-if="flowDiscussionId" class="text-[10px] font-mono text-gray-400">Discussion: {{ flowDiscussionId }}</span>
                                </div>
                                <ul class="divide-y divide-gray-100 dark:divide-gray-700">
                                    <li v-for="art in executionArtefacts" :key="art.id" class="px-4 py-2.5 flex items-center gap-3">
                                        <span class="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-indigo-100 dark:bg-indigo-900/40 text-indigo-600 shrink-0">{{ art.kind }}</span>
                                        <div class="min-w-0 grow">
                                            <p class="text-xs font-semibold truncate text-gray-700 dark:text-gray-200" :title="art.name">{{ art.name }}</p>
                                            <p class="text-[10px] text-gray-400 font-mono truncate">{{ art.node_label || art.node_id }} · {{ art.size }} B</p>
                                        </div>
                                        <a
                                            :href="art.download_url"
                                            :download="art.filename"
                                            class="btn btn-secondary btn-sm gap-1.5 shrink-0"
                                            title="Download artefact"
                                        >
                                            <IconArrowDownTray class="w-4 h-4" /> Download
                                        </a>
                                    </li>
                                </ul>
                            </div>

                            <!-- Success/Results Grid -->
                            <div v-if="executionResult" class="grid grid-cols-1 gap-6">
                                <div v-for="node in displayNodes" :key="node.id" class="bg-white dark:bg-gray-800 rounded-3xl border dark:border-gray-700 overflow-hidden shadow-sm hover:shadow-md transition-shadow">
                                    <div class="px-6 py-4 bg-gray-50 dark:bg-gray-800/50 border-b dark:border-gray-700 flex justify-between items-center">
                                        <div class="flex items-center gap-3">
                                            <IconCheckCircle class="w-5 h-5 text-green-500" />
                                            <span class="font-bold text-sm tracking-tight">{{ node.label }}</span>
                                        </div>
                                        <span class="text-[10px] text-gray-400 font-mono bg-gray-100 dark:bg-gray-900 px-2 py-0.5 rounded-full">{{ node.id }}</span>
                                    </div>
                                    
                                    <div class="p-6">
                                        <div v-if="getNodeResult(node.id)" class="space-y-8">
                                            <div v-for="(val, outKey) in getNodeResult(node.id)" :key="outKey" class="group">
                                                <div class="flex items-center gap-2 mb-3">
                                                    <div class="h-px grow bg-gray-100 dark:bg-gray-700"></div>
                                                    <span class="text-[9px] font-black uppercase text-gray-400 tracking-[0.2em] whitespace-nowrap">{{ outKey }}</span>
                                                    <div class="h-px grow bg-gray-100 dark:bg-gray-700"></div>
                                                </div>
                                                
                                                <!-- LIST / GALLERY RENDERER (fan-out results, images/audio/video/text) -->
                                                <div v-if="Array.isArray(val)" class="space-y-3">
                                                    <div class="flex items-center justify-between">
                                                        <span class="text-[11px] text-gray-500 font-medium">{{ val.length }} item(s)</span>
                                                        <button
                                                            @click="downloadAllItems(val, node.label || outKey)"
                                                            class="btn btn-secondary btn-sm gap-1.5"
                                                            title="Download all items"
                                                        >
                                                            <IconArrowDownTray class="w-4 h-4" /> Download all
                                                        </button>
                                                    </div>

                                                    <!-- Image grid -->
                                                    <div v-if="val.length && val.every(isDataImage)" class="grid grid-cols-2 sm:grid-cols-3 gap-3">
                                                        <div v-for="(item, idx) in val" :key="idx" class="relative group/img rounded-xl overflow-hidden border dark:border-gray-700 bg-gray-100 dark:bg-gray-900">
                                                            <img :src="item" class="w-full h-auto block" />
                                                            <span class="absolute top-1.5 left-1.5 text-[10px] font-bold bg-black/60 text-white px-1.5 py-0.5 rounded">{{ idx + 1 }}</span>
                                                            <div class="absolute top-1.5 right-1.5 flex gap-1 opacity-0 group-hover/img:opacity-100 transition-opacity">
                                                                <button @click="openFullScreen(item)" class="p-1.5 bg-black/60 hover:bg-blue-600 text-white rounded-lg" title="Full screen"><IconMaximize class="w-4 h-4" /></button>
                                                                <button @click="downloadOutputImage(item, `${outKey}_${idx + 1}`)" class="p-1.5 bg-black/60 hover:bg-green-600 text-white rounded-lg" title="Download"><IconArrowDownTray class="w-4 h-4" /></button>
                                                            </div>
                                                        </div>
                                                    </div>

                                                    <!-- Audio list -->
                                                    <div v-else-if="val.length && val.every(isDataAudio)" class="space-y-2">
                                                        <div v-for="(item, idx) in val" :key="idx" class="flex items-center gap-2">
                                                            <span class="text-[10px] font-bold text-gray-400 w-5 shrink-0">#{{ idx + 1 }}</span>
                                                            <audio :src="item" controls class="grow"></audio>
                                                            <button @click="downloadOutputFile(item, `${outKey}_${idx + 1}`)" class="p-1.5 bg-gray-100 dark:bg-gray-700 hover:bg-green-600 hover:text-white rounded-lg" title="Download"><IconArrowDownTray class="w-4 h-4" /></button>
                                                        </div>
                                                    </div>

                                                    <!-- Video list -->
                                                    <div v-else-if="val.length && val.every(isDataVideo)" class="space-y-3">
                                                        <div v-for="(item, idx) in val" :key="idx" class="relative group/img">
                                                            <video :src="item" controls class="w-full rounded-xl border dark:border-gray-700"></video>
                                                            <button @click="downloadOutputFile(item, `${outKey}_${idx + 1}`)" class="absolute top-2 right-2 p-1.5 bg-black/60 hover:bg-green-600 text-white rounded-lg opacity-0 group-hover/img:opacity-100" title="Download"><IconArrowDownTray class="w-4 h-4" /></button>
                                                        </div>
                                                    </div>

                                                    <!-- Text / generic list -->
                                                    <div v-else class="space-y-1.5">
                                                        <div v-for="(item, idx) in val" :key="idx" class="flex items-start gap-2 bg-gray-100 dark:bg-black/40 p-3 rounded-xl border dark:border-gray-800">
                                                            <span class="text-[10px] font-bold text-gray-400 w-5 shrink-0 mt-0.5">#{{ idx + 1 }}</span>
                                                            <pre class="text-xs font-mono whitespace-pre-wrap break-words grow m-0">{{ formatRaw(item) }}</pre>
                                                            <button @click="downloadTextItem(item, `${outKey}_${idx + 1}`)" class="p-1 hover:text-green-600 text-gray-400" title="Download item"><IconArrowDownTray class="w-4 h-4" /></button>
                                                        </div>
                                                    </div>
                                                </div>

                                                <!-- IMAGE RENDERER (ENHANCED) -->
                                                <div v-else-if="getOutputType(node, outKey) === 'image' || isDataImage(val)" class="relative group/img max-w-2xl mx-auto">
                                                    <div class="rounded-2xl overflow-hidden shadow-2xl border-4 border-white dark:border-gray-700 bg-gray-100 dark:bg-gray-900 ring-1 ring-black/5">
                                                        <img :src="val" class="w-full h-auto block" />
                                                    </div>
                                                    <!-- Image Actions Overlay -->
                                                    <div class="absolute top-4 right-4 flex gap-2 opacity-0 group-hover/img:opacity-100 transition-opacity">
                                                        <button @click="openFullScreen(val)" class="p-2.5 bg-black/60 hover:bg-blue-600 text-white rounded-xl backdrop-blur-md shadow-lg transition-all active:scale-90" title="Full Screen">
                                                            <IconMaximize class="w-5 h-5" />
                                                        </button>
                                                        <button @click="downloadOutputImage(val, outKey)" class="p-2.5 bg-black/60 hover:bg-green-600 text-white rounded-xl backdrop-blur-md shadow-lg transition-all active:scale-90" title="Save Image">
                                                            <IconArrowDownTray class="w-5 h-5" />
                                                        </button>
                                                    </div>
                                                </div>

                                                <!-- AUDIO RENDERER -->
                                                <div v-else-if="getOutputType(node, outKey) === 'audio' || isDataAudio(val)" class="max-w-2xl mx-auto">
                                                    <audio :src="val" controls class="w-full"></audio>
                                                </div>

                                                <!-- VIDEO RENDERER -->
                                                <div v-else-if="getOutputType(node, outKey) === 'video' || isDataVideo(val)" class="max-w-2xl mx-auto">
                                                    <video :src="val" controls class="w-full rounded-2xl shadow-xl border-4 border-white dark:border-gray-700"></video>
                                                </div>

                                                <!-- MARKDOWN RENDERER -->
                                                <div v-else-if="getOutputType(node, outKey) === 'markdown'" class="prose dark:prose-invert max-w-none bg-white dark:bg-gray-900/50 p-6 rounded-2xl border dark:border-gray-700 shadow-inner">
                                                    <MessageContentRenderer :content="val" />
                                                </div>

                                                <!-- RAW FALLBACK -->
                                                <div v-else class="bg-gray-100 dark:bg-black/40 p-4 rounded-xl font-mono text-xs whitespace-pre-wrap border dark:border-gray-800 break-all overflow-x-auto">
                                                    {{ formatRaw(val) }}
                                                </div>
                                            </div>
                                        </div>
                                        <div v-else class="flex flex-col items-center py-10 text-gray-400 opacity-50">
                                            <IconInfo class="w-8 h-8 mb-2" />
                                            <p class="text-xs uppercase font-black tracking-widest">No Output Data</p>
                                        </div>
                                    </div>
                                </div>
                            </div>

                            <!-- Run Logic Placeholder -->
                            <div v-if="isRunning && !executionResult" class="flex flex-col items-center justify-center py-20 text-gray-400">
                                <IconAnimateSpin class="w-12 h-12 text-blue-500 animate-spin mb-4" />
                                <p class="text-sm font-medium animate-pulse">Processing nodes...</p>
                            </div>

                        </div>
                    </div>
                </div>

            </div>

            <!-- Footer Action Bar -->
            <div class="p-4 border-t dark:border-gray-700 bg-white dark:bg-gray-800 flex justify-between items-center shrink-0">
                <div class="flex items-center gap-2">
                    <!-- Progress / Status discrete -->
                     <button v-if="step === 'results' && !isRunning" @click="step = 'inputs'" class="btn btn-secondary flex items-center gap-2">
                        <IconRefresh class="w-4 h-4"/> Refine Inputs
                    </button>
                </div>
                <div class="flex gap-3">
                    <button v-if="step === 'inputs'" @click="runFlow" class="btn btn-primary px-10 py-3 shadow-xl flex items-center gap-2 rounded-2xl transform hover:scale-105 active:scale-95 transition-all" :disabled="isRunning">
                        <IconPlayCircle class="w-6 h-6"/> 
                        <span class="text-base font-black uppercase tracking-widest">Execute Workflow</span>
                    </button>
                    <button v-if="step === 'results' && !isRunning" @click="runFlow" class="btn btn-primary px-8 py-2.5 shadow-lg flex items-center gap-2" :disabled="isRunning">
                        <IconRefresh class="w-5 h-5"/> Run Again
                    </button>
                </div>
            </div>
        </div>
    </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue';
import { useFlowStore } from '../../stores/flow';
import { useTasksStore } from '../../stores/tasks';
import { useUiStore } from '../../stores/ui';
import { useDataStore } from '../../stores/data';
import apiClient from '../../services/api';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconPlayCircle from '../../assets/icons/IconPlayCircle.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconError from '../../assets/icons/IconError.vue';
import IconCopy from '../../assets/icons/IconCopy.vue';
import IconArrowLeft from '../../assets/icons/IconArrowLeft.vue';
import IconSettings from '../../assets/icons/IconSettings.vue';
import IconMaximize from '../../assets/icons/IconMaximize.vue';
import IconArrowDownTray from '../../assets/icons/IconArrowDownTray.vue';
import IconArrowUpTray from '../../assets/icons/IconArrowUpTray.vue';
import IconRefresh from '../../assets/icons/IconRefresh.vue';
import IconInfo from '../../assets/icons/IconInfo.vue';

import CodeMirrorEditor from '../ui/CodeMirrorComponent/index.vue';
import MessageContentRenderer from '../ui/MessageContentRenderer/MessageContentRenderer.vue';
import { json } from '@codemirror/lang-json';
import { oneDark } from '@codemirror/theme-one-dark';

const props = defineProps({
    flowData: { type: Object, required: true },
    flowId: { type: String, required: true },
    flowName: { type: String, default: 'Untitled Flow' }
});

const emit = defineEmits(['close']);
const flowStore = useFlowStore();
const tasksStore = useTasksStore();
const uiStore = useUiStore();
const dataStore = useDataStore();

const step = ref('inputs'); // 'inputs' | 'results'
const isRunning = ref(false);
const taskId = ref(null);
const executionResult = ref(null);
const executionError = ref(null);
const uploadingInput = ref(null);
const uploadError = ref('');
const inputValues = ref({});
const overallProgress = ref(0);
const runLogs = ref([]);

const jsonExtensions = [json(), oneDark];

/**
 * Node types whose ports must be driven by the runner rather than pre-set in
 * the builder (e.g. a `loop` re-runs a target node, a `rag_query` targets a
 * datastore). Ports on these nodes become form controls even when unset.
 */
const SELECTOR_TYPES = {
    model_selection: 'Select an LLM model',
    node_ref: 'Select a node in this graph',
    datastore: 'Select a datastore',
};

/** Candidate target nodes for a `node_ref` port (any node but its owner). */
function nodeRefCandidates(ownerNodeId) {
    return (props.flowData.nodes || [])
        .filter(n => n.id !== ownerNodeId)
        .map(n => ({ id: n.id, label: n.label || n.type }));
}

/** All datastores visible to the user (owned + shared), as { id, name }. */
const datastoreOptions = computed(() => {
    const owned = (dataStore.ownedDataStores || []).map(ds => ({ id: ds.id, name: ds.name }));
    const shared = (dataStore.sharedDataStores || []).map(ds => ({ id: ds.id, name: `${ds.name} (shared)` }));
    return [...owned, ...shared];
});
/** Nodes re-executed per item by a fan-out/loop node (their inputs are injected). */
const fanoutTargetIds = computed(() => {
    const ids = new Set();
    (props.flowData.nodes || []).forEach(node => {
        if (node.type !== 'fanout' && node.type !== 'loop') return;
        const target = node.data?.target_node_id;
        if (target) ids.add(target);
    });
    return ids;
});

/**
 * Inputs that are driven internally by the graph and must never be asked from
 * the user: values injected by a fan-out, the list-split separator, and the
 * fan-out's own control ports when a list is already wired in.
 */
function isInternalInput(node, inputName, edges) {
    if (fanoutTargetIds.value.has(node.id)) return true;
    if (node.type === 'split_list' && inputName === 'separator') return true;
    if ((node.type === 'fanout' || node.type === 'loop') && ['item_input', 'count', 'start_value', 'target_node_id'].includes(inputName)) {
        const hasItems = edges.some(e => e.target === node.id && e.targetHandle === 'items' && e.kind !== 'spawn');
        if (node.type === 'loop' || hasItems) return true;
    }
    return false;
}

const requiredInputs = computed(() => {
    const nodes = props.flowData.nodes || [];
    const edges = props.flowData.edges || [];
    const inputs = [];
    nodes.forEach(node => {
        const nodeInputs = node.inputs || [];
        if (!inputValues.value[node.id]) inputValues.value[node.id] = {};
        nodeInputs.forEach(inputName => {
            const isConnected = edges.some(e => e.target === node.id && e.targetHandle === inputName && e.kind !== 'spawn');
            if (isConnected) return;
            if (isInternalInput(node, inputName, edges)) return;

            const def = flowStore.nodeDefinitions.find(d => d.name === node.type);
            const inputDef = def?.inputs.find(i => i.name === inputName);
            const type = inputDef?.type || 'string';
            const isSelector = type in SELECTOR_TYPES;

            if (inputValues.value[node.id][inputName] === undefined) {
                const existingVal = node.data?.[inputName];
                const fallback = type === 'int' || type === 'float' ? 0 : type === 'boolean' ? false : '';
                inputValues.value[node.id][inputName] = existingVal !== undefined ? existingVal : fallback;
            }

            const existingVal = node.data?.[inputName];
            const isSetInBuilder = existingVal !== undefined && existingVal !== '';
            const nodeType = node.type?.toLowerCase() || '';
            const isTextInputNode = nodeType === 'input_text' || nodeType.includes('input_text') || nodeType.includes('text_input');

            // Hide inputs already configured in the builder, unless it's a text
            // input node or the port demands a selector (always user-choosable).
            if (isSetInBuilder && !isTextInputNode && !isSelector) return;

            inputs.push({
                key: `${node.id}-${inputName}`,
                nodeId: node.id,
                nodeLabel: node.label || node.id,
                inputName: inputName,
                type: type,
                isSelector: isSelector,
                isTextInput: isTextInputNode,
                isLongText: isTextInputNode || (type === 'string' && inputName.toLowerCase().includes('prompt')),
            });
        });
    });
    return inputs;
});

const displayNodes = computed(() => {
    const nodes = props.flowData.nodes || [];
    const edges = (props.flowData.edges || []).filter(e => e.kind !== 'spawn');
    return nodes.filter(node => {
        const nodeOutputs = node.outputs || [];
        if (nodeOutputs.length === 0) return true;
        return !nodeOutputs.some(outName => edges.some(e => e.source === node.id && e.sourceHandle === outName));
    });
});

/** True for inputs that hold free-form text (eligible for textarea + upload). */
function isTextLikeInput(inp) {
    return inp?.type === 'string' || inp?.type === 'markdown' || inp?.isTextInput;
}

/** Safe current length of an input's value (never throws on undefined). */
function inputLength(inp) {
    const value = inputValues.value?.[inp.nodeId]?.[inp.inputName];
    return typeof value === 'string' ? value.length : 0;
}

/**
 * Ask the user for a document (.txt/.md/.csv/.json/.pdf/.docx), send it to the
 * backend text extractor and put the result into the input field.
 */
function pickFileForInput(inp) {
    if (uploadingInput.value) return;
    uploadError.value = '';
    const picker = document.createElement('input');
    picker.type = 'file';
    picker.accept = '.txt,.md,.markdown,.csv,.json,.log,.rst,.pdf,.docx';
    picker.onchange = async () => {
        const file = picker.files?.[0];
        if (!file) return;
        uploadingInput.value = inp.key;
        try {
            const form = new FormData();
            form.append('file', file);
            const { data } = await apiClient.post('/api/flows/extract_text', form, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            inputValues.value[inp.nodeId][inp.inputName] = data?.text || '';
        } catch (error) {
            uploadError.value = error?.response?.data?.detail || 'Could not read that file.';
        } finally {
            uploadingInput.value = null;
        }
    };
    picker.click();
}

function isDataImage(val) {
    return typeof val === 'string' && val.startsWith('data:image/');
}

function isDataAudio(val) {
    return typeof val === 'string' && val.startsWith('data:audio/');
}

function isDataVideo(val) {
    return typeof val === 'string' && val.startsWith('data:video/');
}

function formatLogTime(iso) {
    if (!iso) return '';
    try {
        const d = new Date(iso);
        return d.toLocaleTimeString([], { hour12: false });
    } catch {
        return '';
    }
}

function getOutputType(node, key) {
    const def = flowStore.nodeDefinitions.find(d => d.name === node.type);
    const outputDef = def?.outputs.find(o => o.name.toLowerCase() === key.toLowerCase());
    return outputDef?.type || 'any';
}

function formatRaw(val) {
    if (typeof val === 'object') return JSON.stringify(val, null, 2);
    return val;
}

async function runFlow() {
    if (isRunning.value) return;
    isRunning.value = true;
    executionResult.value = null;
    executionArtefacts.value = [];
    flowDiscussionId.value = '';
    executionError.value = null;
    overallProgress.value = 0;
    runLogs.value = [];
    
    // Switch to results page immediately
    step.value = 'results';

    try {
        const taskInfo = await flowStore.executeFlow(props.flowId, inputValues.value);
        if (taskInfo?.id) {
            taskId.value = taskInfo.id;
            monitorTask(taskId.value);
        }
    } catch (e) {
        executionError.value = "Failed to start workflow: " + e.message;
        isRunning.value = false;
    }
}

function monitorTask(id) {
    const unwatch = watch(() => tasksStore.tasks.find(t => t.id === id), (task) => {
        if (!task) return;
        overallProgress.value = task.progress || 0;
        if (Array.isArray(task.logs)) {
            runLogs.value = task.logs;
        }
        if (task.status === 'completed') {
            const result = task.result;
            executionResult.value = result && result.results ? result : result;
            executionArtefacts.value = Array.isArray(result?.artefacts) ? result.artefacts : [];
            flowDiscussionId.value = result?.flow_id
                ? `flow_${result.flow_id}`
                : (result?.discussion_id || '');
            isRunning.value = false; unwatch();
        } else if (['failed', 'cancelled'].includes(task.status)) {
            executionError.value = task.error || "Workflow failed.";
            isRunning.value = false; unwatch();
        }
    }, { immediate: true, deep: true });
}

const executionArtefacts = ref([]);
const flowDiscussionId = ref('');

function getNodeResult(nodeId) {
    const res = executionResult.value;
    if (!res) return null;
    // Task result is { flow_id, run_id, results, artefacts }; tolerate legacy maps.
    const nodeMap = res.results && typeof res.results === 'object' ? res.results : res;
    return nodeMap[nodeId] || null;
}

function openFullScreen(src) {
    uiStore.openImageViewer({
        imageList: [{ src, prompt: 'Workflow Output' }],
        startIndex: 0
    });
}

function downloadOutputImage(src, name) {
    const link = document.createElement('a');
    link.href = src;
    link.download = `${name}_${Date.now()}.png`;
    document.body.appendChild(link);
    link.click();
    link.remove();
}

/** Infer a file extension from a data URL mime type. */
function extFromDataUrl(src) {
    const match = /^data:([^;,]+)/.exec(src || '');
    const mime = match ? match[1].toLowerCase() : '';
    if (mime.includes('image/png')) return 'png';
    if (mime.includes('image/jpeg') || mime.includes('image/jpg')) return 'jpg';
    if (mime.includes('image/webp')) return 'webp';
    if (mime.includes('image/gif')) return 'gif';
    if (mime.includes('audio/mpeg') || mime.includes('audio/mp3')) return 'mp3';
    if (mime.includes('audio/wav') || mime.includes('audio/x-wav')) return 'wav';
    if (mime.includes('audio/ogg')) return 'ogg';
    if (mime.includes('video/mp4')) return 'mp4';
    if (mime.includes('video/webm')) return 'webm';
    return 'bin';
}

function downloadOutputFile(src, name) {
    const ext = extFromDataUrl(src);
    const link = document.createElement('a');
    link.href = src;
    link.download = `${name || 'output'}.${ext}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
}

function downloadTextItem(item, name) {
    const text = typeof item === 'string' ? item : JSON.stringify(item, null, 2);
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${name || 'item'}.txt`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}
/**
 * Download every item in a list.
 * Data-URL items (image/audio/video) are bundled server-side into a zip via
 * ``/api/flows/outputs/zip`` (no frontend zip dependency), falling back to
 * sequential downloads on error. Text items are saved as a JSON bundle.
 */
async function downloadAllItems(items, baseName) {
    if (!Array.isArray(items) || items.length === 0) return;
    const safe = (baseName || 'results').replace(/[^a-z0-9-_]+/gi, '_').slice(0, 40);

    const dataUrlItems = items.filter((it) => typeof it === 'string' && it.startsWith('data:'));
    if (dataUrlItems.length === items.length) {
        const payload = {
            base_name: safe,
            items: items.map((src, idx) => ({ name: `${safe}_${String(idx + 1).padStart(2, '0')}`, data_url: src })),
        };
        try {
            const response = await apiClient.post('/api/flows/outputs/zip', payload, { responseType: 'blob' });
            const blob = new Blob([response.data], { type: 'application/zip' });
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = `${safe}.zip`;
            document.body.appendChild(link);
            link.click();
            link.remove();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
            return;
        } catch (error) {
            console.warn('Zip download failed, falling back to sequential downloads', error);
            items.forEach((src, idx) => downloadOutputFile(src, `${safe}_${idx + 1}`));
            return;
        }
    }

    // Text / generic: JSON bundle.
    const bundle = JSON.stringify(items, null, 2);
    const blob = new Blob([bundle], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${safe}_results.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

onMounted(() => {
    // Determine if we should start on results if a task is already running for this flow
    // (Optional enhancement, for now always start on inputs)
});
</script>

<style scoped>
@reference "tailwindcss";

.custom-scrollbar::-webkit-scrollbar { width: 6px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>

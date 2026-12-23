<script setup>
import { ref, watch, onMounted, computed } from 'vue';
import { useFlowStore } from '../../stores/flow';
import { useAuthStore } from '../../stores/auth';
import { useDataStore } from '../../stores/data';
import NodeCreatorModal from './NodeCreatorModal.vue'; 
import FlowRunnerModal from './FlowRunnerModal.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconInfo from '../../assets/icons/IconInfo.vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';

const props = defineProps({ flow: { type: Object, required: true } });
const flowStore = useFlowStore();
const authStore = useAuthStore();
const dataStore = useDataStore();

const nodes = ref([]);
const connections = ref([]);
const scale = ref(1);
const pan = ref({ x: 0, y: 0 });
const isDraggingCanvas = ref(false), isDraggingNode = ref(false), draggedNodeId = ref(null), lastMousePos = ref({ x: 0, y: 0 });
const isLinking = ref(false), linkStart = ref(null), mousePos = ref({ x: 0, y: 0 });

const showNodeEditor = ref(false);
const showRunnerModal = ref(false);
const nodeToEdit = ref(null);
const showTutorial = ref(false);

const isAdmin = computed(() => authStore.isAdmin);

// --- Palette Grouping ---
const collapsedGroups = ref({});
const paletteSearch = ref('');

const groupedNodeTypes = computed(() => {
    const query = paletteSearch.value.trim().toLowerCase();
    const groups = {};
    flowStore.nodeDefinitions.forEach(def => {
        if (query) {
            const haystack = `${def.label} ${def.name} ${def.description || ''}`.toLowerCase();
            if (!haystack.includes(query)) return;
        }
        const cat = def.category || "General";
        if (!groups[cat]) groups[cat] = [];
        groups[cat].push({
            ...def,
            type: def.name,
            color: def.color || "bg-gray-100 border-gray-500",
        });
    });
    // Sort categories
    return Object.keys(groups).sort().reduce((acc, key) => {
        acc[key] = groups[key].sort((a, b) => a.label.localeCompare(b.label));
        return acc;
    }, {});
});

const zoomPercent = computed(() => Math.round(scale.value * 100));

function zoomBy(delta) {
    scale.value = Math.min(Math.max(0.2, scale.value + delta), 3);
}

function resetView() {
    scale.value = 1;
    pan.value = { x: 0, y: 0 };
}

/** Candidate targets the `loop` node can re-run (any graph node but itself). */
function loopTargetCandidates(nodeId) {
    return nodes.value
        .filter(n => n.id !== nodeId)
        .map(n => ({ id: n.id, label: n.label || n.type }));
}

/** Datastores visible to the user (owned + shared) for `datastore` ports. */
const datastoreOptions = computed(() => {
    const owned = (dataStore.ownedDataStores || []).map(ds => ({ id: ds.id, name: ds.name }));
    const shared = (dataStore.sharedDataStores || []).map(ds => ({ id: ds.id, name: `${ds.name} (shared)` }));
    return [...owned, ...shared];
});

watch(() => props.flow, (newFlow) => {
    if (newFlow && newFlow.data) {
        nodes.value = JSON.parse(JSON.stringify(newFlow.data.nodes || []));
        connections.value = JSON.parse(JSON.stringify(newFlow.data.edges || []));
    } else { nodes.value = []; connections.value = []; }
}, { immediate: true });

watch([nodes, connections], () => { if (props.flow) props.flow.data = { nodes: nodes.value, edges: connections.value }; schedulePortRefresh(); }, { deep: true });

onMounted(() => {
    schedulePortRefresh();
    window.addEventListener('resize', schedulePortRefresh);
    if (typeof ResizeObserver !== 'undefined') {
        const ro = new ResizeObserver(() => schedulePortRefresh());
        watch(canvasContentRef, (el) => { if (el) ro.observe(el); }, { immediate: true });
    }
    flowStore.fetchNodeDefinitions();
    dataStore.fetchAvailableLollmsModels();
    if (!localStorage.getItem('flow_tutorial_seen')) {
        showTutorial.value = true;
        localStorage.setItem('flow_tutorial_seen', 'true');
    }
});

const nodeDefinitionsMap = computed(() => {
    const map = {};
    flowStore.nodeDefinitions.forEach(d => { map[d.name] = d; });
    return map;
});

function getTypeColor(typeName) {
    const map = {
        'string': 'bg-gray-400', 'int': 'bg-green-500', 'float': 'bg-green-400',
        'boolean': 'bg-orange-500', 'image': 'bg-pink-500', 'node_ref': 'bg-indigo-500',
        'list': 'bg-cyan-500', 'model_selection': 'bg-purple-400', 'any': 'bg-white border-2 border-gray-400'
    };
    return map[typeName] || map['any'];
}

function getNodeInputType(nodeType, inputName) {
    const def = nodeDefinitionsMap.value[nodeType];
    return def?.inputs.find(i => i.name === inputName)?.type || 'any';
}

function getNodeOutputType(nodeType, outputName) {
    const def = nodeDefinitionsMap.value[nodeType];
    return def?.outputs.find(o => o.name === outputName)?.type || 'any';
}

function isInputConnected(nodeId, handleName) {
    return connections.value.some(c => c.target === nodeId && c.targetHandle === handleName);
}

function openEditNode(nodeDef) {
    nodeToEdit.value = JSON.parse(JSON.stringify(nodeDef));
    showNodeEditor.value = true;
}

function addNode(typeDef) {
    const viewCenterX = (-pan.value.x + (window.innerWidth / 2 - 200)) / scale.value; 
    const viewCenterY = (-pan.value.y + (window.innerHeight / 2)) / scale.value;

    nodes.value.push({
        id: `node_${Date.now()}`,
        type: typeDef.type,
        label: typeDef.label,
        x: viewCenterX > 0 ? viewCenterX : 50,
        y: viewCenterY > 0 ? viewCenterY : 50,
        data: {},
        inputs: typeDef.inputs.map(i => i.name),
        outputs: typeDef.outputs.map(o => o.name),
        color: typeDef.color
    });
}

function deleteNode(id) {
    schedulePortRefresh();
    nodes.value = nodes.value.filter(n => n.id !== id);
    connections.value = connections.value.filter(c => c.source !== id && c.target !== id);
}

function onMouseDown(e) { if (e.button === 1 || (e.button === 0 && e.target.classList.contains('flow-canvas'))) { isDraggingCanvas.value = true; lastMousePos.value = { x: e.clientX, y: e.clientY }; } }
function onMouseMove(e) {
    const rect = e.currentTarget.getBoundingClientRect();
    mousePos.value = { x: (e.clientX - rect.left - pan.value.x) / scale.value, y: (e.clientY - rect.top - pan.value.y) / scale.value };
    if (isDraggingCanvas.value) { pan.value.x += e.clientX - lastMousePos.value.x; pan.value.y += e.clientY - lastMousePos.value.y; lastMousePos.value = { x: e.clientX, y: e.clientY }; }
    else if (isDraggingNode.value && draggedNodeId.value) {
        const node = nodes.value.find(n => n.id === draggedNodeId.value);
        if (node) { node.x += (e.clientX - lastMousePos.value.x) / scale.value; node.y += (e.clientY - lastMousePos.value.y) / scale.value; lastMousePos.value = { x: e.clientX, y: e.clientY }; }
    }
}
function onMouseUp() { isDraggingCanvas.value = false; isDraggingNode.value = false; draggedNodeId.value = null; if (isLinking.value) { isLinking.value = false; linkStart.value = null; } schedulePortRefresh(); }
function onWheel(e) { e.preventDefault(); const d = e.deltaY > 0 ? -0.1 : 0.1; scale.value = Math.min(Math.max(0.1, scale.value + d), 5); schedulePortRefresh(); }
function startDragNode(e, id) { if (e.button !== 0) return; e.stopPropagation(); isDraggingNode.value = true; draggedNodeId.value = id; lastMousePos.value = { x: e.clientX, y: e.clientY }; }
function startLink(e, id, h, t) { e.stopPropagation(); isLinking.value = true; linkStart.value = { nodeId: id, handleId: h, type: t }; }
function endLink(e, id, h, t) {
    e.stopPropagation();
    if (!isLinking.value || !linkStart.value) return;
    const s = linkStart.value;
    if (s.nodeId !== id && s.type !== t) {
        const src = s.type === 'output' ? s : { nodeId: id, handleId: h };
        const tgt = s.type === 'input' ? s : { nodeId: id, handleId: h };
        if (s.type === t) return;
        const exists = connections.value.find(c => c.source === src.nodeId && c.sourceHandle === src.handleId && c.target === tgt.nodeId && c.targetHandle === tgt.handleId);
        if (!exists) connections.value.push({ id: `e_${Date.now()}`, source: src.nodeId, sourceHandle: src.handleId, target: tgt.nodeId, targetHandle: tgt.handleId });
    }
    isLinking.value = false; linkStart.value = null;
    schedulePortRefresh();
}
function deleteConnection(i) { connections.value.splice(i, 1); schedulePortRefresh(); }

const canvasContentRef = ref(null);
/** Bumped whenever ports may have moved so connectors re-measure. */
const portsRevision = ref(0);
let portsRaf = null;

function schedulePortRefresh() {
    if (portsRaf !== null) return;
    portsRaf = requestAnimationFrame(() => {
        portsRaf = null;
        portsRevision.value += 1;
    });
}

/**
 * Position of a port dot in the transformed canvas-content space.
 * Measured from the real DOM node (so connectors stay pinned regardless of
 * node height: textarea rows, wrapped labels, hidden editors...), falling
 * back to an arithmetic estimate only when the dot is not rendered yet.
 */
function getPortPos(nodeId, handleId, type) {
    // Subscribe to layout refreshes so the SVG path recomputes.
    // eslint-disable-next-line no-unused-expressions
    portsRevision.value;

    const host = canvasContentRef.value;
    if (host) {
        const selector = `[data-port="${String(nodeId).replace(/"/g, '\\"')}|${type}|${String(handleId).replace(/"/g, '\\"')}"]`;
        const el = host.querySelector(selector);
        if (el) {
            const hostRect = host.getBoundingClientRect();
            const rect = el.getBoundingClientRect();
            const factor = scale.value || 1;
            return {
                x: (rect.left + rect.width / 2 - hostRect.left) / factor,
                y: (rect.top + rect.height / 2 - hostRect.top) / factor,
            };
        }
    }

    const node = nodes.value.find(n => n.id === nodeId);
    if (!node) return { x: 0, y: 0 };
    const indexInGroup = (type === 'input' ? node.inputs : node.outputs).indexOf(handleId);
    const overallIndex = type === 'input' ? indexInGroup : node.inputs.length + indexInGroup;
    const nodeWidth = 192, borderWidth = 2, headerHeight = 30, bodyPadding = 8, rowHeight = 24, rowGap = 8;
    const yOffset = borderWidth + headerHeight + bodyPadding + (overallIndex * (rowHeight + rowGap)) + (rowHeight / 2);
    return { x: type === 'input' ? node.x : node.x + nodeWidth, y: node.y + yOffset };
}

function getPathD(conn) {
    const s = getPortPos(conn.source, conn.sourceHandle, 'output');
    const e = getPortPos(conn.target, conn.targetHandle, 'input');
    const d = Math.abs(e.x - s.x) * 0.5;
    return `M ${s.x} ${s.y} C ${s.x + d} ${s.y}, ${e.x - d} ${e.y}, ${e.x} ${e.y}`;
}

const activeLinkPath = computed(() => {
    if (!isLinking.value || !linkStart.value) return '';
    const s = getPortPos(linkStart.value.nodeId, linkStart.value.handleId, linkStart.value.type);
    const e = mousePos.value;
    const d = Math.abs(e.x - s.x) * 0.5;
    return `M ${s.x} ${s.y} C ${s.x + (linkStart.value.type==='output'?d:-d)} ${s.y}, ${e.x - (linkStart.value.type==='output'?d:-d)} ${e.y}, ${e.x} ${e.y}`;
});

defineExpose({ openRunner: () => showRunnerModal.value = true });
</script>

<template>
    <div class="relative w-full h-full flex overflow-hidden">
        <!-- Palette (Grouped) -->
        <div class="w-64 bg-white dark:bg-gray-800 border-r dark:border-gray-700 flex flex-col z-10 shrink-0">
            <div class="p-3 border-b dark:border-gray-700 flex justify-between items-center bg-gray-50/50 dark:bg-gray-900/30">
                <span class="font-black text-[10px] uppercase text-gray-500 tracking-widest">Node Palette</span>
                <button @click="showTutorial = true" class="text-blue-500 hover:text-blue-600" title="About nodes"><IconInfo class="w-4 h-4"/></button>
            </div>
            <div class="px-2 pt-2 pb-1 shrink-0">
                <input
                    v-model="paletteSearch"
                    type="text"
                    placeholder="Filter nodes..."
                    class="input-field-sm w-full text-xs"
                />
            </div>

            <div class="grow overflow-y-auto custom-scrollbar">
                <div v-if="Object.keys(groupedNodeTypes).length === 0" class="p-4 text-center text-[11px] text-gray-400">
                    No nodes match "{{ paletteSearch }}".
                </div>
                <div v-for="(groupItems, category) in groupedNodeTypes" :key="category" class="border-b dark:border-gray-700 last:border-0">
                    <button @click="collapsedGroups[category] = !collapsedGroups[category]" 
                            class="w-full flex items-center justify-between p-3 hover:bg-gray-100 dark:hover:bg-gray-700/50 transition-colors group">
                        <span class="text-xs font-bold text-gray-600 dark:text-gray-400">{{ category }}</span>
                        <IconChevronRight class="w-3 h-3 text-gray-400 transition-transform" :class="{'rotate-90': !collapsedGroups[category]}" />
                    </button>
                    
                    <div v-show="!collapsedGroups[category]" class="p-2 space-y-1.5 animate-in fade-in slide-in-from-top-1">
                        <div v-for="nt in groupItems" :key="nt.id" 
                             class="group p-2 rounded border dark:border-gray-600 cursor-pointer hover:bg-gray-100 dark:hover:bg-gray-700 transition-all active:scale-95 border-l-4 shadow-sm"
                             :class="nt.color.split(' ').find(c => c.startsWith('border-'))"
                             @dblclick="addNode(nt)"
                             draggable="true"
                             @dragend="addNode(nt)"
                             :title="nt.description"
                        >
                            <div class="flex items-center justify-between">
                                <span class="text-[11px] font-bold truncate pr-2">{{ nt.label }}</span>
                                <div class="flex items-center gap-1">
                                    <button v-if="isAdmin" @click.stop="openEditNode(nt)" class="text-gray-400 hover:text-blue-500 p-0.5 opacity-0 group-hover:opacity-100"><IconPencil class="w-3 h-3" /></button>
                                    <IconPlus class="w-3 h-3 text-gray-400 opacity-0 group-hover:opacity-100" />
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
            
            <div class="p-2 text-[9px] text-gray-400 text-center border-t dark:border-gray-700 bg-gray-50 dark:bg-gray-800/50 uppercase tracking-tighter">Double-click to spawn</div>
        </div>

        <!-- Canvas -->
        <div class="grow relative bg-gray-100 dark:bg-gray-950 flow-canvas overflow-hidden cursor-grab active:cursor-grabbing pattern-grid" @mousedown="onMouseDown" @mousemove="onMouseMove" @mouseup="onMouseUp" @wheel="onWheel">
            <!-- Zoom controls -->
            <div class="absolute bottom-4 right-4 z-20 flex items-center gap-1 bg-white/90 dark:bg-gray-800/90 backdrop-blur rounded-lg border dark:border-gray-700 shadow px-1 py-0.5">
                <button class="px-2 py-1 text-xs hover:bg-gray-100 dark:hover:bg-gray-700 rounded" title="Zoom out" @click.stop="zoomBy(-0.1)">−</button>
                <button class="px-2 py-1 text-[11px] font-mono hover:bg-gray-100 dark:hover:bg-gray-700 rounded min-w-[48px]" title="Reset view" @click.stop="resetView">{{ zoomPercent }}%</button>
                <button class="px-2 py-1 text-xs hover:bg-gray-100 dark:hover:bg-gray-700 rounded" title="Zoom in" @click.stop="zoomBy(0.1)">+</button>
            </div>

            <div ref="canvasContentRef" class="transform-origin-0-0 w-full h-full" :style="{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${scale})` }">
                <svg class="absolute top-0 left-0 overflow-visible pointer-events-none w-full h-full" style="width:1px;height:1px"><g><path v-for="(c,i) in connections" :key="c.id" :d="getPathD(c)" class="stroke-gray-400 dark:stroke-gray-500 stroke-[3px] fill-none pointer-events-auto hover:stroke-blue-500" @click.stop="deleteConnection(i)" /><path v-if="isLinking" :d="activeLinkPath" class="stroke-blue-400 stroke-[3px] fill-none" stroke-dasharray="5,5" /></g></svg>
                
                <div v-for="n in nodes" :key="n.id" class="absolute w-48 rounded-lg shadow-lg border-2 bg-white dark:bg-gray-800 flex flex-col" :class="n.color" :style="{ transform: `translate(${n.x}px, ${n.y}px)` }" @mousedown.stop="startDragNode($event, n.id)">
                    <div class="px-2 py-1 border-b dark:border-gray-700/50 flex justify-between items-center bg-gray-50/50 dark:bg-gray-900/20 cursor-grab h-[30px]"><span class="text-xs font-bold truncate select-none">{{ n.label }}</span><button @click.stop="deleteNode(n.id)" class="text-gray-400 hover:text-red-500"><IconXMark class="w-3 h-3" /></button></div>
                    <div class="p-2 space-y-2 relative">
                        <div v-for="i in n.inputs" :key="i" class="flex items-center relative h-6">
                            <div class="w-3.5 h-3.5 rounded-full border-2 border-white dark:border-gray-800 absolute -left-[17px] top-1/2 -translate-y-1/2 cursor-crosshair hover:scale-125 shadow-sm" :data-port="n.id + '|input|' + i" :class="getTypeColor(getNodeInputType(n.type, i))" @mousedown.stop="startLink($event, n.id, i, 'input')" @mouseup.stop="endLink($event, n.id, i, 'input')"></div>
                            <span class="text-[10px] text-gray-500 ml-1 truncate flex-1 select-none">{{ i }}</span>
                            <template v-if="!isInputConnected(n.id, i)">
                                <select v-if="n.type === 'loop' && i === 'target_node_id'" v-model="n.data[i]" class="ml-auto w-24 h-5 text-[9px] border rounded bg-gray-50 dark:bg-gray-900" @mousedown.stop>
                                    <option value="">Pick a node...</option>
                                    <option v-for="cand in loopTargetCandidates(n.id)" :key="cand.id" :value="cand.id">{{ cand.label }}</option>
                                </select>
                                <select v-else-if="getNodeInputType(n.type, i) === 'model_selection'" v-model="n.data[i]" class="ml-auto w-24 h-5 text-[9px] border rounded bg-gray-50 dark:bg-gray-900" @mousedown.stop><optgroup v-for="group in dataStore.availableLLMModelsGrouped" :key="group.label" :label="group.label"><option v-for="item in group.items" :key="item.id" :value="item.id">{{ item.name }}</option></optgroup></select>
                                <select v-else-if="getNodeInputType(n.type, i) === 'datastore'" v-model="n.data[i]" class="ml-auto w-24 h-5 text-[9px] border rounded bg-gray-50 dark:bg-gray-900" @mousedown.stop>
                                    <option value="">Pick a store...</option>
                                    <option v-for="ds in datastoreOptions" :key="ds.id" :value="ds.name">{{ ds.name }}</option>
                                </select>
                                <input v-else-if="getNodeInputType(n.type, i) === 'boolean'" type="checkbox" v-model="n.data[i]" class="ml-auto w-4 h-4" @mousedown.stop />
                                <input v-else-if="getNodeInputType(n.type, i) === 'int' || getNodeInputType(n.type, i) === 'float'" type="number" v-model.number="n.data[i]" class="ml-auto w-16 h-5 text-[9px] border rounded px-1 bg-gray-50 dark:bg-gray-900" @mousedown.stop />
                                <textarea v-else-if="n.type === 'input_text'" v-model="n.data[i]" rows="3" class="ml-auto w-24 h-16 text-[9px] border rounded px-1 py-0.5 bg-gray-50 dark:bg-gray-900 resize-none" placeholder="Enter text..." @mousedown.stop></textarea>
                                <input v-else v-model="n.data[i]" class="ml-auto w-20 h-5 text-[9px] border rounded px-1 bg-gray-50 dark:bg-gray-900" @mousedown.stop />
                            </template>
                        </div>
                        <div v-for="o in n.outputs" :key="o" class="flex items-center justify-end relative h-6">
                            <span class="text-[10px] text-gray-500 mr-1 truncate select-none">{{ o }}</span>
                            <div class="w-3.5 h-3.5 rounded-full border-2 border-white dark:border-gray-800 absolute -right-[17px] top-1/2 -translate-y-1/2 cursor-crosshair hover:scale-125 shadow-sm" :data-port="n.id + '|output|' + o" :class="getTypeColor(getNodeOutputType(n.type, o))" @mousedown.stop="startLink($event, n.id, o, 'output')" @mouseup.stop="endLink($event, n.id, o, 'output')"></div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
        
        <Teleport to="body">
            <NodeCreatorModal v-if="showNodeEditor" :nodeToEdit="nodeToEdit" @close="showNodeEditor = false; nodeToEdit = null;" />
            <FlowRunnerModal v-if="showRunnerModal" :flowData="flow.data" :flowId="flow.id" :flowName="flow.name" @close="showRunnerModal = false" />
        </Teleport>
    </div>
</template>

<style scoped>
@reference "tailwindcss";

.transform-origin-0-0 { transform-origin: 0 0; }
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-600 rounded-full; }
.pattern-grid { background-image: radial-gradient(#444 0.5px, transparent 0.5px); background-size: 20px 20px; }
</style>

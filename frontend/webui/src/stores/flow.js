
import { defineStore } from 'pinia';
import { computed, ref } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';
import { useTasksStore } from './tasks';
import { useDataStore } from './data';

/**
 * Flow Studio store.
 *
 * `capabilities` is derived from the model lists the data store already
 * fetches (LLM / TTI / TTS / STT / TTV / TTM + vectorizers) so template
 * filtering and the help drawer reflect the bindings actually configured
 * for the current user — no extra backend probe required.
 */
export const useFlowStore = defineStore('flow', () => {
    const flows = ref([]);
    const currentFlow = ref(null);
    const nodeDefinitions = ref([]);
    const templates = ref([]);
    const isLoading = ref(false);
    const isLoadingTemplates = ref(false);

    const uiStore = useUiStore();
    const tasksStore = useTasksStore();
    const dataStore = useDataStore();

    const capabilities = computed(() => {
        const has = (list) => Array.isArray(list) && list.length > 0;
        const rag = has(dataStore.ownedDataStores) || has(dataStore.sharedDataStores);
        return {
            llm: has(dataStore.availableLollmsModels),
            tti: has(dataStore.availableTtiModels),
            tts: has(dataStore.availableTtsModels),
            stt: has(dataStore.availableSttModels),
            ttv: has(dataStore.availableTtvModels),
            ttm: has(dataStore.availableTtmModels),
            rag,
            vision: true, // capability tied to the active LLM; indicated per model
        };
    });

    function templateAvailability(template) {
        const missing = (template.required || []).filter((cap) => !capabilities.value[cap]);
        return { available: missing.length === 0, missing };
    }

    async function fetchFlows() {
        isLoading.value = true;
        try {
            const response = await apiClient.get('/api/flows');
            flows.value = response.data;
        } catch (error) {
            console.error('Failed to fetch flows', error);
        } finally {
            isLoading.value = false;
        }
    }

    async function fetchNodeDefinitions() {
        try {
            const response = await apiClient.get('/api/flows/nodes');
            nodeDefinitions.value = response.data;
        } catch (error) {
            console.error('Failed to fetch node definitions', error);
        }
    }

    async function fetchTemplates() {
        if (templates.value.length > 0) return;
        isLoadingTemplates.value = true;
        try {
            const response = await apiClient.get('/api/flows/templates');
            templates.value = response.data;
        } catch (error) {
            console.error('Failed to fetch flow templates', error);
        } finally {
            isLoadingTemplates.value = false;
        }
    }

    async function instantiateTemplate(templateId, name = null, description = null) {
        try {
            const payload = {};
            if (name) payload.name = name;
            if (description) payload.description = description;
            const response = await apiClient.post(`/api/flows/templates/${templateId}/instantiate`, payload);
            flows.value.unshift(response.data);
            currentFlow.value = response.data;
            uiStore.addNotification('Workflow created from template', 'success');
            return response.data;
        } catch (error) {
            uiStore.addNotification(error.response?.data?.detail || 'Failed to create flow from template', 'error');
            return null;
        }
    }

    async function createNodeDefinition(nodeData) {
        try {
            const response = await apiClient.post('/api/flows/nodes', nodeData);
            nodeDefinitions.value.push(response.data);
            uiStore.addNotification('Node type created', 'success');
            return true;
        } catch (error) {
            uiStore.addNotification(error.response?.data?.detail || 'Failed to create node', 'error');
            return false;
        }
    }

    async function updateNodeDefinition(nodeId, nodeData) {
        try {
            const response = await apiClient.put(`/api/flows/nodes/${nodeId}`, nodeData);
            const index = nodeDefinitions.value.findIndex((n) => n.id === nodeId);
            if (index !== -1) nodeDefinitions.value[index] = response.data;
            uiStore.addNotification('Node type updated', 'success');
            return true;
        } catch (error) {
            uiStore.addNotification(error.response?.data?.detail || 'Failed to update node', 'error');
            return false;
        }
    }

    async function createFlow(name, description) {
        try {
            const response = await apiClient.post('/api/flows', {
                name,
                description,
                data: { nodes: [], edges: [] },
            });
            flows.value.unshift(response.data);
            currentFlow.value = response.data;
            return response.data;
        } catch (error) {
            uiStore.addNotification('Failed to create flow', 'error');
            return null;
        }
    }

    async function saveFlow(flowId, data, meta = {}) {
        try {
            const existing = flows.value.find((f) => f.id === flowId) || currentFlow.value;
            const payload = {
                name: meta.name ?? (existing ? existing.name : 'Untitled'),
                description: meta.description ?? (existing ? existing.description : ''),
                data,
            };
            const response = await apiClient.put(`/api/flows/${flowId}`, payload);
            const index = flows.value.findIndex((f) => f.id === flowId);
            if (index !== -1) flows.value[index] = response.data;
            if (currentFlow.value?.id === flowId) currentFlow.value = response.data;
            uiStore.addNotification('Flow saved.', 'success');
            return response.data;
        } catch (error) {
            uiStore.addNotification('Failed to save flow', 'error');
            return null;
        }
    }

    async function executeFlow(flowId, inputs = null) {
        try {
            const payload = { flow_id: flowId };
            if (inputs) payload.inputs = inputs;
            const response = await apiClient.post('/api/flows/execute', payload);
            tasksStore.addTask(response.data);
            uiStore.addNotification('Flow execution started', 'info');
            return response.data;
        } catch (error) {
            uiStore.addNotification('Failed to execute flow', 'error');
            console.error(error);
            return null;
        }
    }

    async function deleteFlow(flowId) {
        try {
            await apiClient.delete(`/api/flows/${flowId}`);
            flows.value = flows.value.filter((f) => f.id !== flowId);
            if (currentFlow.value?.id === flowId) currentFlow.value = null;
            uiStore.addNotification('Flow deleted', 'success');
        } catch (error) {
            uiStore.addNotification('Failed to delete flow', 'error');
        }
    }

    function selectFlow(flow) {
        currentFlow.value = flow;
    }

    /** Fetch persisted artefacts captured by a flow's past runs. */
    async function fetchFlowArtefacts(flowId) {
        try {
            const response = await apiClient.get(`/api/flows/${flowId}/artefacts`);
            return response.data?.artefacts || [];
        } catch (error) {
            console.error('Failed to fetch flow artefacts', error);
            return [];
        }
    }

    /** Fetch every flow artefact owned by the current user. */
    async function fetchAllArtefacts() {
        try {
            const response = await apiClient.get('/api/flows/artefacts');
            return response.data?.artefacts || [];
        } catch (error) {
            console.error('Failed to fetch all flow artefacts', error);
            return [];
        }
    }

    /** Delete a stored flow artefact from the user's disk space. */
    async function deleteArtefact(artefactId) {
        try {
            await apiClient.delete(`/api/flows/artefacts/${artefactId}`);
            uiStore.addNotification('Artefact deleted', 'success');
            return true;
        } catch (error) {
            uiStore.addNotification(error.response?.data?.detail || 'Failed to delete artefact', 'error');
            return false;
        }
    }

    return {
        flows,
        currentFlow,
        nodeDefinitions,
        templates,
        isLoading,
        isLoadingTemplates,
        capabilities,
        templateAvailability,
        fetchFlows,
        fetchNodeDefinitions,
        fetchTemplates,
        instantiateTemplate,
        createNodeDefinition,
        updateNodeDefinition,
        createFlow,
        saveFlow,
        executeFlow,
        deleteFlow,
        selectFlow,
        fetchFlowArtefacts,
        fetchAllArtefacts,
        deleteArtefact,
    };
});

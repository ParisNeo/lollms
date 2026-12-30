// frontend/webui/src/stores/data.js
import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import apiClient from '../services/api';
import { useAuthStore } from './auth';
import { useUiStore } from './ui';
import { useTasksStore } from './tasks';
import useEventBus from '../services/eventBus';

export const useDataStore = defineStore('data', () => {
    const { on } = useEventBus();

    const availableLollmsModels = ref([]);
    const availableTtiModels = ref([]);
    const availableTtsModels = ref([]);
    const availableSttModels = ref([]);
    const availableTtvModels = ref([]);
    const availableTtmModels = ref([]);
    const userVoices = ref([]);
    const ownedDataStores = ref([]);
    const sharedDataStores = ref([]);
    const userPersonalities = ref([]);
    const publicPersonalities = ref([]);
    const sharedPersonalities = ref([]);
    // Shared, reactive "active personality" preference. Populated by the
    // selection handlers (GlobalHeader / DiscussionList) and by bootstrap
    // hydration; consumed by `activePersonalityResolved` so the central UI
    // reflects the selection immediately without depending on the legacy
    // numeric `users.active_personality_id` column.
    const activePersonalityPreference = ref(null);
    const userMcps = ref([]);
    const systemMcps = ref([]);
    const predefinedMcps = ref([]);
    const predefinedMcpsMeta = ref({ oauth_configured: false, secrets_backend_available: false, secrets_backend_error: null });
    const mcpTools = ref([]);
    const userApps = ref([]);
    const systemApps = ref([]);
    const isLoadingLollmsModels = ref(false);
    const isLoadingTtiModels = ref(false);
    const isLoadingTtsModels = ref(false);
    const isLoadingSttModels = ref(false);
    const isLoadingTtvModels = ref(false);
    const isLoadingTtmModels = ref(false);
    const isLoadingUserVoices = ref(false);
    const _languages = ref([]);
    const isLoadingLanguages = ref(false);
    const apiKeys = ref([]);
    const availableVectorizers = ref([]);
    const storeOntologies = ref({});

    try {
        const stored = localStorage.getItem('lollms_store_ontologies');
        if (stored) {
            storeOntologies.value = JSON.parse(stored);
        }
    } catch (e) {
        console.warn("Failed to parse store ontologies", e);
        storeOntologies.value = {};
    }

    const defaultLanguages = [
        { label: 'English', value: 'en' },
        { label: 'French', value: 'fr' },
        { label: 'German', value: 'de' },
        { label: 'Spanish', value: 'es' },
        { label: 'Italian', value: 'it' },
        { label: 'Portuguese', value: 'pt' },
        { label: 'Russian', value: 'ru' },
        { label: 'Chinese', value: 'zh' },
        { label: 'Japanese', value: 'ja' },
        { label: 'Korean', value: 'ko' },
        { label: 'Arabic', value: 'ar' },
    ];

    async function fetchLanguages() {
        if (_languages.value.length > 0 || isLoadingLanguages.value) return;
        isLoadingLanguages.value = true;
        try {
            const response = await apiClient.get('/api/languages');
            _languages.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            console.error("Failed to fetch languages, using fallback.", error);
            _languages.value = [];
        } finally {
            isLoadingLanguages.value = false;
        }
    }

    async function fetchApiKeys() {
        try {
            const response = await apiClient.get('/api/api-keys');
            apiKeys.value = response.data;
        } catch (error) {
            apiKeys.value = [];
        }
    }

    async function addApiKey(alias) {
        const response = await apiClient.post('/api/api-keys', { alias });
        await fetchApiKeys();
        return response.data;
    }

    async function deleteSingleApiKey(keyId) {
        const uiStore = useUiStore();
        await apiClient.delete(`/api/api-keys/${keyId}`);
        apiKeys.value = apiKeys.value.filter(key => key.id !== keyId);
        uiStore.addNotification('API Key deleted successfully.', 'success');
    }
    
    async function deleteMultipleApiKeys(keyIds) {
        const uiStore = useUiStore();
        const response = await apiClient.delete('/api/api-keys', { data: { key_ids: keyIds } });
        apiKeys.value = apiKeys.value.filter(key => !keyIds.includes(key.id));
        uiStore.addNotification(response.data.message || 'Selected keys deleted.', 'success');
    }

    async function fetchAvailableLollmsModels() {
        isLoadingLollmsModels.value = true;
        try {
            const response = await apiClient.get('/api/config/llm-models');
            availableLollmsModels.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            availableLollmsModels.value = [];
        } finally {
            isLoadingLollmsModels.value = false;
        }
    }
    
    async function fetchAvailableTtiModels() {
        isLoadingTtiModels.value = true;
        try {
            const response = await apiClient.get('/api/config/tti-models');
            availableTtiModels.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            availableTtiModels.value = [];
        } finally {
            isLoadingTtiModels.value = false;
        }
    }

    async function fetchAvailableTtsModels() {
        isLoadingTtsModels.value = true;
        try {
            const response = await apiClient.get('/api/config/tts-models');
            availableTtsModels.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            availableTtsModels.value = [];
        } finally {
            isLoadingTtsModels.value = false;
        }
    }

    async function fetchAvailableSttModels() {
        isLoadingSttModels.value = true;
        try {
            const response = await apiClient.get('/api/config/stt-models');
            availableSttModels.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            availableSttModels.value = [];
        } finally {
            isLoadingSttModels.value = false;
        }
    }

    async function fetchAvailableTtvModels() {
        isLoadingTtvModels.value = true;
        try {
            const response = await apiClient.get('/api/config/ttv-models');
            availableTtvModels.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            availableTtvModels.value = [];
        } finally {
            isLoadingTtvModels.value = false;
        }
    }

    async function fetchAvailableTtmModels() {
        isLoadingTtmModels.value = true;
        try {
            const response = await apiClient.get('/api/config/ttm-models');
            availableTtmModels.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            availableTtmModels.value = [];
        } finally {
            isLoadingTtmModels.value = false;
        }
    }

    async function fetchUserVoices() {
        isLoadingUserVoices.value = true;
        try {
            const response = await apiClient.get('/api/voices-studio');
            userVoices.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            userVoices.value = [];
        } finally {
            isLoadingUserVoices.value = false;
        }
    }

    async function fetchAdminAvailableLollmsModels() {
        isLoadingLollmsModels.value = true;
        try {
            const response = await apiClient.get('/api/admin/available-models');
            availableLollmsModels.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            availableLollmsModels.value = [];
        } finally {
            isLoadingLollmsModels.value = false;
        }
    }

    async function fetchDataStores() {
        try {
            const response = await apiClient.get('/api/datastores');
            const authStore = useAuthStore();
            if (Array.isArray(response.data) && authStore.user) {
                ownedDataStores.value = response.data.filter(ds => ds.owner_username === authStore.user.username);
                sharedDataStores.value = response.data.filter(ds => ds.owner_username !== authStore.user.username);
            } else {
                ownedDataStores.value = [];
                sharedDataStores.value = [];
            }
        } catch (error) {
            ownedDataStores.value = [];
            sharedDataStores.value = [];
        }
    }

    async function addDataStore(storeData) {
        const uiStore = useUiStore();
        const response = await apiClient.post('/api/datastores', storeData);
        ownedDataStores.value.push(response.data);
        uiStore.addNotification('Data store created successfully.', 'success');
        return response.data;
    }

    async function updateDataStore(storeData) {
        const uiStore = useUiStore();
        await apiClient.put(`/api/datastores/${storeData.id}`, storeData);
        await fetchDataStores();
        uiStore.addNotification('Data store updated successfully.', 'success');
    }

    async function deleteDataStore(storeId) {
        const uiStore = useUiStore();
        await apiClient.delete(`/api/datastores/${storeId}`);
        ownedDataStores.value = ownedDataStores.value.filter(s => s.id !== storeId);
        uiStore.addNotification('Data store deleted.', 'success');
    }

    async function leaveDataStore(storeId) {
        const uiStore = useUiStore();
        await apiClient.delete(`/api/datastores/${storeId}/leave`);
        sharedDataStores.value = sharedDataStores.value.filter(s => s.id !== storeId);
        uiStore.addNotification('You have left the shared Data Store.', 'success');
    }

    async function shareDataStore({ storeId, username, permissionLevel }) {
        const uiStore = useUiStore();
        await apiClient.post(`/api/datastores/${storeId}/share`, { target_username: username, permission_level: permissionLevel });
        uiStore.addNotification(`Store shared with ${username}.`, 'success');
    }

    async function revokeShare(storeId, userId) {
        const uiStore = useUiStore();
        await apiClient.delete(`/api/datastores/${storeId}/share/${userId}`);
        uiStore.addNotification('Sharing revoked successfully.', 'success');
        return true;
    }

    async function getSharedWithList(storeId) {
        const response = await apiClient.get(`/api/datastores/${storeId}/shared-with`);
        return response.data || [];
    }
    
    async function fetchAvailableVectorizers() {
        try {
            const response = await apiClient.get('/api/datastores/available-vectorizers');
            availableVectorizers.value = response.data;
        } catch (error) {
            availableVectorizers.value = [];
        }
    }

    async function fetchStoreFiles(storeId) {
        const response = await apiClient.get(`/api/store/${storeId}/files`);
        return response.data || [];
    }

    async function uploadFilesToStore({ storeId, formData }) {
        const uiStore = useUiStore();
        const tasksStore = useTasksStore();
        const response = await apiClient.post(`/api/store/${storeId}/upload-files`, formData, {
            headers: { 'Content-Type': 'multipart/form-data' },
        });
        const task = response.data;
        uiStore.addNotification(`Task '${task.name}' started.`, 'info', { duration: 7000 });
        tasksStore.addTask(task);
    }

    async function deleteFileFromStore({ storeId, filename }) {
        const uiStore = useUiStore();
        await apiClient.delete(`/api/store/${storeId}/files/${encodeURIComponent(filename)}`);
        uiStore.addNotification(`File '${filename}' deleted.`, 'success');
    }

    async function deleteFilesFromStore({ storeId, filenames }) {
        const uiStore = useUiStore();
        try {
            const response = await apiClient.post(`/api/store/${storeId}/files/batch-delete`, { filenames });
            if (response.data.failed_files && response.data.failed_files.length > 0) {
                uiStore.addNotification(`${response.data.deleted_count} file(s) deleted. Failed to delete ${response.data.failed_files.length}.`, 'warning');
            } else {
                uiStore.addNotification(`${response.data.deleted_count} file(s) deleted successfully.`, 'success');
            }
        } catch (error) {
            console.error("Batch delete failed:", error);
        }
    }

    async function fetchFileContent(storeId, filename) {
        try {
            const response = await apiClient.get(`/api/store/${storeId}/files/content`, { params: { filename } });
            return response.data.content;
        } catch (error) {
            useUiStore().addNotification('Failed to fetch file content.', 'error');
            throw error;
        }
    }

    async function fetchDataLakeData(storeId, method = 'umap', dimensions = 2) {
        const response = await apiClient.get(`/api/store/${storeId}/data-lake`, { params: { method, dimensions } });
        return response.data;
    }

    async function fetchDataStoreDetails(storeId) {
        try {
            const response = await apiClient.get(`/api/store/${storeId}/details`);
            return response.data;
        } catch (error) {
            console.error(`Failed to fetch details for datastore ${storeId}:`, error);
            useUiStore().addNotification('Could not load datastore details.', 'error');
            return null;
        }
    }

    async function fetchDataStoreInfo(storeId) {
        try {
            const response = await apiClient.get(`/api/store/${storeId}/info`);
            return response.data;
        } catch (error) {
            console.error(`Failed to fetch diagnostic info for datastore ${storeId}:`, error);
            return null;
        }
    }

    async function generateDataStoreGraph({ storeId, graphData = {} }) {
        const uiStore = useUiStore();
        const tasksStore = useTasksStore();
        const payload = graphData || {};
        const response = await apiClient.post(`/api/store/${storeId}/graph/generate`, payload);
        const task = response.data;
        uiStore.addNotification(`Task '${task.name}' started.`, 'info', { duration: 7000 });
        tasksStore.addTask(task);
    }

    async function updateDataStoreGraph({ storeId, graphData = {} }) {
        const uiStore = useUiStore();
        const tasksStore = useTasksStore();
        const payload = graphData || {};
        const response = await apiClient.post(`/api/store/${storeId}/graph/update`, payload);
        const task = response.data;
        uiStore.addNotification(`Task '${task.name}' started.`, 'info', { duration: 7000 });
        tasksStore.addTask(task);
    }

    async function extractStoreOntology(storeId) {
        const response = await apiClient.post(`/api/store/${storeId}/graph/extract-ontology`);
        return response.data;
    }

    async function fetchDataStoreGraph(storeId, mode = 'tbox_summary') {
        const response = await apiClient.get(`/api/store/${storeId}/graph`, { params: { mode } });
        return response.data;
    }

    async function expandClassInstances({ storeId, classUri, offset = 0, limit = 150 }) {
        const response = await apiClient.post(`/api/store/${storeId}/graph/expand`, {
            class_uri: classUri,
            offset,
            limit
        });
        return response.data;
    }

    async function findGraphPath({ storeId, sourceUri, targetUri }) {
        const response = await apiClient.post(`/api/store/${storeId}/graph/path`, {
            source_uri: sourceUri,
            target_uri: targetUri
        });
        return response.data;
    }

    async function queryDataStoreGraph({ storeId, query, max_k }) {
        const response = await apiClient.post(`/api/store/${storeId}/graph/query`, { query, max_k });
        return response.data;
    }

    async function querySparqlGraph({ storeId, query }) {
        const response = await apiClient.post(`/api/store/${storeId}/graph/sparql`, { query });
        return response.data;
    }

    async function generateSparql({ storeId, query, modelBinding = null, modelName = null }) {
        const response = await apiClient.post(`/api/store/${storeId}/graph/generate-sparql`, {
            query,
            model_binding: modelBinding,
            model_name: modelName
        });
        return response.data;
    }

    async function queryDataStoreGraphHybrid({ storeId, query, top_k = 5, dense_weight = 0.4, bm25_weight = 0.3, graph_weight = 0.3 }) {
        const response = await apiClient.post(`/api/store/${storeId}/graph/query-hybrid`, {
            query,
            top_k,
            dense_weight,
            bm25_weight,
            graph_weight
        });
        return response.data;
    }

    async function queryDataStore({ storeId, query, top_k, min_similarity_percent, mode = "hybrid", retrieval_target = "chunks", window_before = 1, window_after = 1, dense_weight = 0.5, bm25_weight = 0.5, rrf_k = 60, reconstruct_overlapping_chunks = false }) {
        try {
            const response = await apiClient.post(`/api/store/${storeId}/query`, { 
                query, 
                top_k, 
                min_similarity_percent,
                mode,
                retrieval_target,
                window_before,
                window_after,
                dense_weight,
                bm25_weight,
                rrf_k,
                reconstruct_overlapping_chunks
            });
            return response.data;
        } catch (error) {
            return [];
        }
    }

    async function fetchDocumentChunksPaginated(storeId, documentIdentifier, page = 1, pageSize = 10) {
        const encoded = encodeURIComponent(documentIdentifier);
        const response = await apiClient.get(`/api/store/${storeId}/documents/${encoded}/chunks-paginated`, {
            params: { page, page_size: pageSize }
        });
        return response.data;
    }

    async function queryDataStoreAndAnswer({ storeId, query, top_k = 10, min_similarity_percent = 50.0, mode = "hybrid", dense_weight = 0.5, bm25_weight = 0.5, rrf_k = 60, system_prompt = null, max_tokens = 2048, temperature = 0.2, reconstruct_overlapping_chunks = false }) {
        try {
            const response = await apiClient.post(`/api/store/${storeId}/query-answer`, {
                query,
                top_k,
                min_similarity_percent,
                mode,
                dense_weight,
                bm25_weight,
                rrf_k,
                system_prompt,
                max_tokens,
                temperature,
                reconstruct_overlapping_chunks
            });
            return response.data;
        } catch (error) {
            const uiStore = useUiStore();
            uiStore.addNotification(error.response?.data?.detail || 'Failed to synthesize answer from DataStore.', 'error');
            throw error;
        }
    }

    async function wipeDataStoreGraph(storeId) {
        const response = await apiClient.delete(`/api/store/${storeId}/graph`);
        useUiStore().addNotification(response.data.message, 'success');
    }

    async function addGraphNode({ storeId, nodeData }) {
        const response = await apiClient.post(`/api/store/${storeId}/graph/nodes`, nodeData);
        return response.data;
    }

    async function updateGraphNode({ storeId, nodeId, nodeData }) {
        const response = await apiClient.put(`/api/store/${storeId}/graph/nodes/${nodeId}`, nodeData);
        return response.data;
    }

    async function deleteGraphNode({ storeId, nodeId }) {
        await apiClient.delete(`/api/store/${storeId}/graph/nodes/${nodeId}`);
    }

    async function addGraphEdge({ storeId, edgeData }) {
        const response = await apiClient.post(`/api/store/${storeId}/graph/edges`, edgeData);
        return response.data;
    }

    async function deleteGraphEdge({ storeId, edgeId }) {
        await apiClient.delete(`/api/store/${storeId}/graph/edges/${edgeId}`);
    }

    async function fetchPersonalities() {
        // Personalities are filesystem-backed handbags now; the legacy DB
        // endpoints (``/api/personalities/my`` and ``/public``) are gone.
        // The sidebar personalities tab renders ``userPersonalities`` (scope
        // "personal") and ``publicPersonalities`` (scope "global"), while the
        // header dropdown also reads ``sharedPersonalities`` (scope "shared").
        //
        // ``icon`` from the catalog is a ``data:image/...;base64,...`` URI or
        // ``null`` (see ``_read_handbag_icon`` in ``backend/personalities.py``).
        // Mirror it onto ``icon_base64`` so existing template bindings such as
        // ``<img v-if="p.icon_base64" :src="p.icon_base64">`` render real
        // persona art instead of silently falling back to the placeholder
        // silhouette — that missing mapping was the "icons never show" bug.
        try {
            const res = await apiClient.get('/api/personalities/catalog');
            const catalog = res.data ?? {};
            const toPersonality = (hb, scope) => {
                const icon = hb.icon || hb.icon_base64 || null;
                return {
                    id: `${scope}:${hb.handbag_name}`,
                    handbag_name: hb.handbag_name,
                    scope,
                    owner: hb.owner ?? null,
                    owner_id: hb.owner_id ?? hb.owner ?? null,
                    name: hb.name,
                    author: hb.author || (scope === 'global' ? 'LoLLMs' : 'Unknown'),
                    category: hb.category || (scope === 'global' ? 'General' : 'Custom'),
                    description: hb.description || '',
                    is_public: scope === 'global',
                    icon,
                    icon_base64: icon,
                    has_soul: hb.has_soul,
                    has_tools: hb.has_tools,
                    has_rag: hb.has_rag,
                    // Extra RAG sources declared in ``handbag.yaml`` (SafeStore
                    // ``.db`` pointers, docs, or directories). Surfaced so the
                    // PersonalityStudio / editor can display and edit them; the
                    // runtime wiring is entirely inside ``LollmsPersonality.from_handbag()``
                    // and requires no additional LoLLMS-side bookkeeping.
                    has_extra_kbs: hb.has_extra_kbs || false,
                    extra_knowledge_bases: Array.isArray(hb.extra_knowledge_bases)
                        ? hb.extra_knowledge_bases
                        : [],
                    has_docs: hb.has_docs,
                    has_skills: hb.has_skills,
                };
            };
            userPersonalities.value = (Array.isArray(catalog.personal) ? catalog.personal : [])
                .map(h => toPersonality(h, 'personal'));
            publicPersonalities.value = (Array.isArray(catalog.global) ? catalog.global : [])
                .map(h => toPersonality(h, 'global'));
            sharedPersonalities.value = (Array.isArray(catalog.shared) ? catalog.shared : [])
                .map(h => toPersonality(h, 'shared'));
        } catch (error) {
            userPersonalities.value = [];
            publicPersonalities.value = [];
            sharedPersonalities.value = [];
        }
    }

    async function addPersonality(personalityData) {
        if (personalityData.id) {
            userPersonalities.value.unshift(personalityData);
            return;
        }
        
        const response = await apiClient.post('/api/personalities', personalityData);
        if (response.data.owner_username === 'System') {
            publicPersonalities.value.unshift(response.data);
        } else {
            userPersonalities.value.unshift(response.data);
        }
        useUiStore().addNotification('Personality created successfully.', 'success');
    }

    async function updatePersonality(personalityData) {
        if (!personalityData.id) return;
        await apiClient.put(`/api/personalities/${personalityData.id}`, personalityData);
        await fetchPersonalities();
        useUiStore().addNotification('Personality updated successfully.', 'success');
    }

    async function deletePersonality(personalityId) {
        await apiClient.delete(`/api/personalities/${personalityId}`);
        await fetchPersonalities();
        useUiStore().addNotification('Personality deleted.', 'success');
    }

    async function generatePersonalityFromPrompt(prompt) {
        const tasksStore = useTasksStore();
        const response = await apiClient.post('/api/personalities/generate_from_prompt', { prompt });
        tasksStore.addTask(response.data);
        return response.data;
    }

    async function enhancePersonalityPrompt(prompt_text, modification_prompt) {
        const tasksStore = useTasksStore();
        const response = await apiClient.post('/api/personalities/enhance_prompt', { prompt_text, modification_prompt });
        tasksStore.addTask(response.data);
        return { task_id: response.data.id, message: 'Task started.' };
    }

    async function generatePersonalityIcon(prompt) {
        const uiStore = useUiStore();
        const tasksStore = useTasksStore();
        if (!prompt || !prompt.trim()) {
            uiStore.addNotification('A prompt is needed to generate an icon.', 'warning');
            return null;
        }
        try {
            const response = await apiClient.post('/api/personalities/generate_icon', { prompt });
            uiStore.addNotification('Icon generation task started.', 'info');
            tasksStore.addTask(response.data);
            return response.data;
        } catch (error) {
            console.error(error);
            return null;
        }
    }

    async function exportPersonality(personalityId) {
        const uiStore = useUiStore();
        try {
            const response = await apiClient.get(`/api/personalities/${personalityId}/export`, { responseType: 'blob' });
            const url = window.URL.createObjectURL(new Blob([response.data]));
            const link = document.createElement('a');
            link.href = url;
            let filename = 'personality_export.zip';
            const contentDisposition = response.headers['content-disposition'];
            if (contentDisposition) {
                const match = contentDisposition.match(/filename="?([^"]+)"?/);
                if (match) filename = match[1];
            }
            link.setAttribute('download', filename);
            document.body.appendChild(link);
            link.click();
            link.remove();
            uiStore.addNotification('Personality exported.', 'success');
        } catch (error) {
            console.error("Export failed:", error);
            uiStore.addNotification('Failed to export personality.', 'error');
        }
    }

    async function importPersonality(file) {
        const uiStore = useUiStore();
        const formData = new FormData();
        formData.append('file', file);
        try {
            uiStore.addNotification('Importing personality...', 'info');
            const response = await apiClient.post('/api/personalities/import', formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            await fetchPersonalities();
            uiStore.addNotification(`Imported '${response.data.name}'.`, 'success');
        } catch (error) {
            console.error("Import failed:", error);
            const msg = error.response?.data?.detail || 'Import failed.';
            uiStore.addNotification(msg, 'error');
        }
    }

    async function triggerMcpReload() {
        const uiStore = useUiStore();
        const tasksStore = useTasksStore();
        const response = await apiClient.post('/api/mcps/reload');
        const task = response.data;
        uiStore.addNotification(`Task '${task.name}' started.`, 'info');
        tasksStore.fetchTasks();
        await fetchMcpTools();
    }

    async function fetchMcps() {
        try {
            const response = await apiClient.get('/api/mcps');
            const authStore = useAuthStore();
            if (Array.isArray(response.data) && authStore.user) {
                userMcps.value = response.data.filter(mcp => mcp.type === 'user');
                systemMcps.value = response.data.filter(mcp => mcp.type === 'system');
            }
        } catch (error) {
            userMcps.value = [];
            systemMcps.value = [];
        }
    }

    async function addMcp(payload) {
        const response = await apiClient.post('/api/mcps', payload);
        await fetchMcps();
        useUiStore().addNotification(`MCP '${response.data.name}' created.`, 'success');
    }

    async function updateMcp(id, payload) {
        const response = await apiClient.put(`/api/mcps/${id}`, payload);
        await fetchMcps();
        useUiStore().addNotification(`MCP '${response.data.name}' updated.`, 'success');
    }

    async function deleteMcp(id) {
        await apiClient.delete(`/api/mcps/${id}`);
        await fetchMcps();
        useUiStore().addNotification('MCP deleted.', 'success');
    }
    
    async function fetchPredefinedMcps() {
        try {
            const response = await apiClient.get('/api/predefined-mcps');
            predefinedMcps.value = response.data.items || [];
            predefinedMcpsMeta.value = {
                oauth_configured: !!response.data.oauth_configured,
                secrets_backend_available: !!response.data.secrets_backend_available,
                secrets_backend_error: response.data.secrets_backend_error || null,
            };
        } catch (error) {
            predefinedMcps.value = [];
        }
    }

    async function installPredefinedMcp(id) {
        const response = await apiClient.post(`/api/predefined-mcps/${id}/install`);
        await Promise.allSettled([fetchPredefinedMcps(), fetchMcps()]);
        useUiStore().addNotification(`'${response.data.name}' enabled.`, 'success');
        return response.data;
    }

    async function uninstallPredefinedMcp(id) {
        await apiClient.delete(`/api/predefined-mcps/${id}`);
        await Promise.allSettled([fetchPredefinedMcps(), fetchMcps()]);
        useUiStore().addNotification('Predefined MCP removed.', 'success');
    }

    async function beginPredefinedMcpOAuth(id) {
        const response = await apiClient.get(`/api/predefined-mcps/${id}/oauth/authorize`);
        return response.data.authorize_url;
    }

    async function disconnectPredefinedMcp(id) {
        await apiClient.post(`/api/predefined-mcps/${id}/disconnect`);
        await fetchPredefinedMcps();
        useUiStore().addNotification('Account disconnected.', 'success');
    }


    async function fetchApps() {
        try {
            const response = await apiClient.get('/api/apps');
            const authStore = useAuthStore();
            if (Array.isArray(response.data) && authStore.user) {
                userApps.value = response.data.filter(app => app.type === 'user');
                systemApps.value = response.data.filter(app => app.type === 'system');
            }
        } catch (error) {
            // Never let a failed fetch masquerade as "you have no apps" without
            // leaving a trace: the user menu hides the whole entry when this
            // list is empty, so a silent failure looks like publishing did
            // nothing at all.
            console.warn('[apps] Could not load /api/apps', error?.response?.status, error?.message);
            userApps.value = [];
            systemApps.value = [];
        }
    }

    async function addApp(payload) {
        const response = await apiClient.post('/api/apps', payload);
        await fetchApps();
        useUiStore().addNotification(`App '${response.data.name}' created.`, 'success');
    }

    async function updateApp(id, payload) {
        const response = await apiClient.put(`/api/apps/${id}`, payload);
        await fetchApps();
        useUiStore().addNotification(`App '${response.data.name}' updated.`, 'success');
    }

    async function deleteApp(id) {
        await apiClient.delete(`/api/apps/${id}`);
        await fetchApps();
        useUiStore().addNotification('App deleted.', 'success');
    }

    async function fetchMcpTools() {
        try {
            const response = await apiClient.get('/api/mcps/tools');
            mcpTools.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            mcpTools.value = [];
        }
    }
    
    async function refreshMcps() {
        const uiStore = useUiStore();
        uiStore.addNotification('Refreshing MCPs...', 'info');
        try {
            await Promise.all([ fetchMcps(), fetchMcpTools() ]);
            uiStore.addNotification('MCPs refreshed.', 'success');
        }  catch(e) {
            uiStore.addNotification('Failed to refresh MCPs.', 'error');
        }
    }

    async function refreshRags() {
        const uiStore = useUiStore();
        uiStore.addNotification('Refreshing RAG stores...', 'info');
        try {
            await fetchDataStores();
            uiStore.addNotification('RAG stores refreshed.', 'success');
        }  catch(e) {
            uiStore.addNotification('Failed to refresh RAG stores.', 'error');
        }
    }

    async function sendPersonality({ personalityId, targetUsername }) {
        const uiStore = useUiStore();
        try {
            const response = await apiClient.post(`/api/personalities/${personalityId}/send`, { target_username: targetUsername });
            uiStore.addNotification(response.data.message || `Personality sent to ${targetUsername}!`, 'success');
            uiStore.closeModal('sharePersonality');
        } catch (error) {
            // Handled globally
        }
    }

    async function extractTextFromFile(file) {
        const uiStore = useUiStore();
        const formData = new FormData();
        formData.append('file', file);
        try {
            const response = await apiClient.post('/api/files/extract-text', formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            return response.data.text_content;
        } catch (error) {
            uiStore.addNotification(error.response?.data?.detail || 'Failed to extract text from file.', 'error');
            throw error;
        }
    }

    function persistOntology(storeId, code) {
        storeOntologies.value[storeId] = code;
        localStorage.setItem('lollms_store_ontologies', JSON.stringify(storeOntologies.value));
    }

    async function fetchRagBindingModels(bindingId) {
        try {
            const response = await apiClient.get(`/api/datastores/bindings/${bindingId}/models`);
            return response.data || [];
        } catch (error) {
            return [];
        }
    }

    async function loadAllInitialData() {
        const { usePromptsStore } = await import('./prompts');
        const promptsStore = usePromptsStore();

        // Fire at most `concurrency` requests at a time.
        //
        // Previously this passed 16 promises straight to Promise.allSettled,
        // which sent 16 simultaneous requests. On a single-worker server
        // (Windows caps uvicorn to 1 worker) that serialises into a long
        // queue, and the next thing the user does (opening a discussion) is
        // stuck behind all of it — the "everything is slow" feeling.
        // Throttling keeps the same data without burying the worker.
        const concurrency = 3;
        const tasks = [
            () => fetchAvailableLollmsModels(),
            () => fetchAvailableTtiModels(),
            () => fetchAvailableTtsModels(),
            () => fetchAvailableSttModels(),
            () => fetchAvailableTtvModels(),
            () => fetchAvailableTtmModels(),
            () => fetchUserVoices(),
            () => fetchDataStores(),
            () => fetchPersonalities(),
            () => fetchMcps(),
            () => fetchMcpTools(),
            () => fetchApps(),
            () => fetchLanguages(),
            () => fetchApiKeys(),
            () => promptsStore.fetchPrompts(),
            () => fetchActivePersonalityPreference(),
        ];

        let nextIndex = 0;
        const worker = async () => {
            while (nextIndex < tasks.length) {
                const task = tasks[nextIndex++];
                try {
                    await task();
                } catch (error) {
                    // Individual fetchers already swallow/roll back their own
                    // state; this only guards against an unexpected throw.
                    console.warn('[data] initial data task failed:', error);
                }
            }
        };

        await Promise.all(
            Array.from({ length: Math.min(concurrency, tasks.length) }, () => worker())
        );
    }

    async function refreshAllModels() {
        await Promise.allSettled([
            fetchAvailableLollmsModels(),
            fetchAvailableTtiModels(),
            fetchAvailableTtsModels(),
            fetchAvailableSttModels(),
            fetchAvailableTtvModels(),
            fetchAvailableTtmModels(),
            fetchUserVoices(),
            fetchPersonalities()
        ]);
    }

    function handleServiceStatusUpdate(serviceData) {
        const listsToUpdate = [userApps, systemApps, userMcps, systemMcps];
        for (const listRef of listsToUpdate) {
            const list = listRef.value;
            if (!Array.isArray(list)) continue;
            const index = list.findIndex(item => item.id === serviceData.id);
            if (index !== -1) {
                Object.assign(list[index], serviceData);
                return;
            }
        }
    }

    function _buildGroupedModels(rawList) {
        if (!Array.isArray(rawList) || rawList.length === 0) {
            return [];
        }

        const grouped = rawList.reduce((acc, model) => {
            if (!model || typeof model.id !== 'string') return acc;
            const [bindingAlias] = model.id.split('/');
            if (!acc[bindingAlias]) {
                acc[bindingAlias] = { isGroup: true, label: bindingAlias, items: [] };
            }

            const aliasObj = model.alias || {};
            const isVision = Boolean(aliasObj.vision_enabled || aliasObj.has_vision);
            const forcedCtx = aliasObj.forced_context_size || aliasObj.ctx_size;

            acc[bindingAlias].items.push({ 
                id: model.id, 
                name: model.name || aliasObj.title || model.id,
                icon_base64: aliasObj.icon,
                description: aliasObj.description,
                vision_enabled: isVision,
                has_vision: isVision,
                forced_context_size: forcedCtx,
                ctx_size: forcedCtx,
                routing_config: aliasObj.routing_config || {},
                alias: {
                    ...aliasObj,
                    vision_enabled: isVision,
                    has_vision: isVision,
                    forced_context_size: forcedCtx,
                    ctx_size: forcedCtx
                }
            });
            return acc;
        }, {});

        Object.values(grouped).forEach(group => {
            group.items.sort((a, b) => a.name.localeCompare(b.name));
        });

        return Object.values(grouped).filter(g => g.items.length > 0).sort((a, b) => a.label.localeCompare(b.label));
    }

    function $reset() {
        availableLollmsModels.value = [];
        availableTtiModels.value = [];
        availableTtsModels.value = [];
        availableSttModels.value = [];
        availableTtvModels.value = [];
        availableTtmModels.value = [];
        userVoices.value = [];
        ownedDataStores.value = [];
        sharedDataStores.value = [];
        userPersonalities.value = [];
        publicPersonalities.value = [];
        sharedPersonalities.value = [];
        activePersonalityPreference.value = null;
        userMcps.value = [];
        systemMcps.value = [];
        mcpTools.value = [];
        userApps.value = [];
        systemApps.value = [];
        isLoadingLollmsModels.value = false;
        isLoadingTtiModels.value = false;
        isLoadingTtsModels.value = false;
        isLoadingSttModels.value = false;
        isLoadingTtvModels.value = false;
        isLoadingTtmModels.value = false;
        isLoadingUserVoices.value = false;
        _languages.value = [];
        isLoadingLanguages.value = false;
        apiKeys.value = [];
    }

    const languages = computed(() => {
        return _languages.value.length > 0 ? _languages.value : defaultLanguages;
    });

    const availableRagStores = computed(() => {
        const authStore = useAuthStore();
        if (!authStore.user) return [];
        const owned = ownedDataStores.value.map(ds => ({ id: ds.id, name: `${ds.name} (You)` }));
        const shared = sharedDataStores.value.map(ds => ({ id: ds.id, name: `${ds.name} (from ${ds.owner_username})` }));
        return [...owned, ...shared].sort((a, b) => a.name.localeCompare(b.name));
    });

    const availableMcpToolsForSelector = computed(() => {
        if (!Array.isArray(mcpTools.value) || mcpTools.value.length === 0) return [];
        const grouped = mcpTools.value.reduce((acc, tool) => {
            const parts = tool.name.split('::');
            if (parts.length !== 2) return acc;
            const mcpName = parts[0];
            const toolName = parts[1];
            if (!acc[mcpName]) {
                acc[mcpName] = [];
            }
            acc[mcpName].push({ id: tool.name, name: toolName });
            return acc;
        }, {});
        return Object.entries(grouped).map(([mcpName, tools]) => ({ isGroup: true, label: mcpName, items: tools.sort((a, b) => a.name.localeCompare(b.name))})).sort((a,b) => a.label.localeCompare(b.label));
    });

    const availableLLMModelsGrouped = computed(() => _buildGroupedModels(availableLollmsModels.value));
    const availableTtiModelsGrouped = computed(() => _buildGroupedModels(availableTtiModels.value));
    const availableTtsModelsGrouped = computed(() => _buildGroupedModels(availableTtsModels.value));
    const availableSttModelsGrouped = computed(() => _buildGroupedModels(availableSttModels.value));
    const availableTtvModelsGrouped = computed(() => _buildGroupedModels(availableTtvModels.value));
    const availableTtmModelsGrouped = computed(() => _buildGroupedModels(availableTtmModels.value));

    const allPersonalities = computed(() => [
        ...userPersonalities.value,
        ...publicPersonalities.value,
        ...sharedPersonalities.value,
    ]);

    function getPersonalityById(id) {
        return allPersonalities.value.find(p => p.id === id);
    }

    function getPersonalityByHandbag(scope, handbagName, ownerId = null) {
        if (!handbagName) return null;
        const wantedScope = scope || null;
        return allPersonalities.value.find(p => {
            const nameMatches = p.handbag_name === handbagName || (!p.handbag_name && p.name === handbagName);
            if (!nameMatches) return false;
            if (wantedScope && (p.scope || 'personal') !== wantedScope) return false;
            if (wantedScope === 'shared' && ownerId != null) {
                return (p.owner ?? p.owner_id ?? null) === ownerId;
            }
            return true;
        }) || null;
    }

    function setActivePersonalityPreference(pref) {
        activePersonalityPreference.value = pref || null;
    }

    const activePersonalityResolved = computed(() => {
        const pref = activePersonalityPreference.value;
        if (!pref || !pref.handbag_name) return null;
        return getPersonalityByHandbag(pref.scope, pref.handbag_name, pref.owner_id ?? null);
    });

    async function fetchActivePersonalityPreference() {
        try {
            const response = await apiClient.get('/api/personalities/preference');
            const pref = response?.data || null;
            setActivePersonalityPreference(pref);
            return pref;
        } catch (error) {
            // 404 = no preference set (legitimate default); other errors are
            // non-fatal for bootstrap. Either way the preference stays null and
            // the legacy fallback in `discussions.activePersonality` handles it.
            return null;
        }
    }

    async function handleTaskCompletion(task) {
        if (!task || !['completed', 'failed', 'cancelled'].includes(task.status)) return;
        const taskName = task.name || '';
        const isAppOrMcpTask = /app|mcp/i.test(taskName) && (
            taskName.includes('Installing') ||
            taskName.includes('Start') ||
            taskName.includes('Stop') ||
            taskName.includes('Updating') ||
            taskName.includes('Fixing') ||
            taskName.includes('Purging')
        );

        if (isAppOrMcpTask) {
            await Promise.allSettled([fetchApps(), fetchMcps()]);
        }
    }
    
    on('task:completed', handleTaskCompletion);
    on('user-voices-changed', () => {
        fetchUserVoices();
    });

    return {
        languages, isLoadingLanguages, fetchLanguages,
        availableLollmsModels, ownedDataStores, sharedDataStores,
        userPersonalities, publicPersonalities, sharedPersonalities, userMcps, systemMcps, mcpTools,
        userApps, systemApps,
        isLoadingLollmsModels,
        availableRagStores, availableMcpToolsForSelector, availableLLMModelsGrouped,
        allPersonalities, getPersonalityById, getPersonalityByHandbag,
        activePersonalityPreference, setActivePersonalityPreference,
        activePersonalityResolved, fetchActivePersonalityPreference,
        
        availableTtiModels, isLoadingTtiModels, availableTtiModelsGrouped,
        availableTtsModels, isLoadingTtsModels, availableTtsModelsGrouped,
        availableSttModels, isLoadingSttModels, availableSttModelsGrouped,
        availableTtvModels, isLoadingTtvModels, availableTtvModelsGrouped,
        availableTtmModels, isLoadingTtmModels, availableTtmModelsGrouped,
        userVoices, isLoadingUserVoices, fetchUserVoices,
        fetchAvailableTtiModels,
        fetchAvailableTtsModels,
        fetchAvailableSttModels,
        fetchAvailableTtvModels,
        fetchAvailableTtmModels,

        loadAllInitialData, refreshAllModels, fetchAvailableLollmsModels, fetchAdminAvailableLollmsModels, fetchDataStores,
        addDataStore, updateDataStore, deleteDataStore, leaveDataStore, shareDataStore,
        revokeShare, getSharedWithList,
        fetchAvailableVectorizers, availableVectorizers,
        fetchStoreFiles, uploadFilesToStore,
        deleteFileFromStore, deleteFilesFromStore,
        fetchFileContent,
        fetchDataLakeData,
        fetchDataStoreDetails,
        fetchDataStoreInfo,
        generateDataStoreGraph,
        updateDataStoreGraph,
        extractStoreOntology,
        fetchDataStoreGraph,
        expandClassInstances,
        findGraphPath,
        queryDataStoreGraph,
        querySparqlGraph,
        generateSparql,
        queryDataStoreGraphHybrid,
        queryDataStore,
        queryDataStoreAndAnswer,
        fetchDocumentChunksPaginated,
        wipeDataStoreGraph,
        addGraphNode,
        updateGraphNode,
        deleteGraphNode,
        addGraphEdge,
        deleteGraphEdge,
        fetchPersonalities, addPersonality,
        updatePersonality, deletePersonality, generatePersonalityFromPrompt, enhancePersonalityPrompt,
        generatePersonalityIcon, exportPersonality, importPersonality,
        fetchMcps, addMcp, updateMcp, deleteMcp,
        predefinedMcps, predefinedMcpsMeta, fetchPredefinedMcps, installPredefinedMcp,
        uninstallPredefinedMcp, beginPredefinedMcpOAuth, disconnectPredefinedMcp,
        fetchMcpTools, triggerMcpReload,
        refreshMcps, refreshRags,
        fetchApps, addApp, updateApp, deleteApp,
        sendPersonality,
        
        apiKeys,
        fetchApiKeys, 
        addApiKey,
        deleteMultipleApiKeys, deleteSingleApiKey,

        handleServiceStatusUpdate,
        extractTextFromFile,
        fetchRagBindingModels,
        $reset
    };
});
// [UPDATE] frontend/webui/src/stores/composables/useDiscussionDataZones.js
import { watch } from 'vue';
import apiClient from '../../services/api';
import useEventBus from '../../services/eventBus';

// Wraps an eventBus emit so a dead/disconnected port in one observer
// never throws out of the dispatch loop nor poisons other observers.
function safeEmit(emit, eventName, payload) {
    try {
        emit(eventName, payload);
    } catch (error) {
        console.warn(`[useDiscussionDataZones] Suppressed emit failure for "${eventName}":`, error);
    }
}

export function useDiscussionDataZones(state, stores, getActions) {
    const { discussions, currentDiscussionId, activeDiscussionContextStatus, liveDataZoneTokens, activeAiTasks, _clearActiveAiTask, sharedWithMe } = state;
    const { emit } = useEventBus();
    const emitZoneProcessed = (payload) => safeEmit(emit, 'discussion_zone:processed', payload);

    const uiStore = {
        addNotification(...args) { return stores.uiStore.addNotification(...args); },
        openModal(...args) { return stores.uiStore.openModal(...args); },
        closeModal(...args) { return stores.uiStore.closeModal(...args); }
    };

    function updateLiveTokenCount(zone, count) {
        if (liveDataZoneTokens.value.hasOwnProperty(zone)) {
            liveDataZoneTokens.value[zone] = count;
        }
    }

    // Deduplication map to prevent bombardment
    const inFlightContextRequests = new Map();

    async function fetchContextStatus(discussionId) {
        if (!discussionId) {
            activeDiscussionContextStatus.value = null;
            return;
        }

        // 1. Deduplication: If a request for this discussion is already running, return its promise
        if (inFlightContextRequests.has(discussionId)) {
            return inFlightContextRequests.get(discussionId);
        }

        const requestPromise = (async () => {
            try {
                const response = await apiClient.get(`/api/discussions/${discussionId}/context_status`);
                activeDiscussionContextStatus.value = response.data;

                const breakdown = response.data?.zones?.system_context?.breakdown || {};
                updateLiveTokenCount('discussion', breakdown.discussion_data_zone?.tokens || 0);
                updateLiveTokenCount('user', breakdown.user_data_zone?.tokens || 0);
                updateLiveTokenCount('personality', breakdown.personality_data_zone?.tokens || 0);
                updateLiveTokenCount('memory', breakdown.memory?.tokens || 0);

                return response.data;
            } catch (error) {
                console.error("Failed to fetch context status:", error);
                // Only reset on persistent errors
                if (error.response?.status !== 429) {
                    activeDiscussionContextStatus.value = null;
                }
            } finally {
                // 2. Cooldown: Keep the "in-flight" status for a moment after finishing
                // to prevent rapid back-to-back triggers from separate components.
                setTimeout(() => inFlightContextRequests.delete(discussionId), 2000);
            }
        })();

        inFlightContextRequests.set(discussionId, requestPromise);
        return requestPromise;
    }

    async function fetchDataZones(discussionId) {
        if (!discussionId) return;
        try {
            // Hydrate from full discussion metadata first when RAG ids are unknown
            if (!Array.isArray(discussions.value[discussionId]?.rag_datastore_ids) || 
                discussions.value[discussionId].rag_datastore_ids.length === 0) {
                // NOTE: we intentionally do NOT fetch `/api/discussions/{id}`
                // here to hydrate metadata: that endpoint returns the message
                // list, not the metadata object. Discussion metadata (including
                // rag_datastore_ids) arrives with the `/api/discussions` list
                // response and is kept by the store; the dedicated
                // `/data_zones` payload below is the authoritative source for
                // data-zone state.
            }
            
            const response = await apiClient.get(`/api/discussions/${discussionId}/data_zones`);
            const data = response.data;
            applyDataZonesPayload(discussionId, data);
        } catch (error) {
            console.error("Failed to fetch data zones:", error);
            uiStore.addNotification('Could not load discussion data zones.', 'error');
        }
    }

    async function syncDataZones(discussionId) {
        if (!discussionId) return;
        try {
            const response = await apiClient.post(`/api/discussions/${discussionId}/sync_data_zones`);
            applyDataZonesPayload(discussionId, response.data);
        } catch (error) {
            console.error('Failed to sync data zones:', error);
            uiStore.addNotification('Could not sync data zones with backend.', 'error');
        }
    }

    function applyDataZonesPayload(discussionId, data) {
        console.log('[LOLLMS_DEBUG][applyDataZones]', JSON.stringify({ discussionId, incomingRag: data?.rag_datastore_ids, prevRag: discussions.value[discussionId]?.rag_datastore_ids }));
        const preservedRagIds = discussions.value[discussionId]?.rag_datastore_ids;
        const preservedTools = discussions.value[discussionId]?.active_tools;

        if (discussions.value[discussionId]) {
            discussions.value[discussionId] = {
                ...discussions.value[discussionId],
                ...data
            };

            if (data.rag_datastore_ids == null && preservedRagIds !== undefined) {
                discussions.value[discussionId].rag_datastore_ids = preservedRagIds;
            }
            if (preservedTools && Array.isArray(preservedTools) && preservedTools.length > 0) {
                if (data.active_tools == null || (Array.isArray(data.active_tools) && data.active_tools.length === 0)) {
                    discussions.value[discussionId].active_tools = preservedTools;
                }
            } else if (data.active_tools != null) {
                discussions.value[discussionId].active_tools = data.active_tools;
            }

            if (!Array.isArray(discussions.value[discussionId].rag_datastore_ids)) {
                discussions.value[discussionId].rag_datastore_ids = [];
            }
            if (!Array.isArray(discussions.value[discussionId].active_tools)) {
                discussions.value[discussionId].active_tools = [];
            }
        } else {
                // If it's a shared discussion not in the 'discussions' map, check 'sharedWithMe'
                const sharedIdx = sharedWithMe.value.findIndex(d => d.id === discussionId);
                if (sharedIdx !== -1) {
                    const preservedRag = sharedWithMe.value[sharedIdx].rag_datastore_ids;
                    sharedWithMe.value[sharedIdx] = {
                        ...sharedWithMe.value[sharedIdx],
                        ...data
                    };
                    if (!data.rag_datastore_ids && preservedRag !== undefined) {
                        sharedWithMe.value[sharedIdx].rag_datastore_ids = preservedRag;
                    }
                }
            }

    }

    async function updateDataZone({ discussionId, content }) {
        if (!discussionId) return;
        try {
            await apiClient.put(`/api/discussions/${discussionId}/data_zone`, { content });
            if (discussions.value[discussionId]) {
                discussions.value[discussionId].discussion_data_zone = content;
            }
        } catch (error) {
            uiStore.addNotification('Failed to save discussion data zone.', 'error');
            throw error;
        }
    }

    async function appendToDataZone({ discussionId, content }) {
        const discussion = discussions.value[discussionId];
        if (!discussion) return;

        const currentContent = discussion.discussion_data_zone || '';
        const separator = currentContent.trim() ? '\n\n' : '';
        const newContent = currentContent + separator + content;

        await updateDataZone({ discussionId, content: newContent });
        
        // Refresh token counts immediately for UI feedback
        await fetchContextStatus(discussionId);
        
        uiStore.addNotification('Content appended to Data Zone.', 'success');
    }
    
    async function summarizeDiscussionDataZone(discussionId, prompt = null) {
        if (activeAiTasks.value[discussionId]) {
            uiStore.addNotification(`An AI task (${activeAiTasks.value[discussionId].type}) is already running for this discussion.`, 'warning');
            return;
        }

        const formData = new FormData();
        if (prompt) formData.append('prompt', prompt);

        activeAiTasks.value[discussionId] = { type: 'summarize', taskId: null };
        
        try {
            const response = await apiClient.post(`/api/discussions/${discussionId}/process_data_zone`, formData);
            const task = response.data;
            uiStore.closeModal('summaryPromptModal');
            if (activeAiTasks.value[discussionId]) activeAiTasks.value[discussionId].taskId = task.id;
            tasksStore.addTask(task);
            uiStore.addNotification(`Content processing started.`, 'info');
        } catch (error) {
             _clearActiveAiTask(discussionId);
        }
    }

    async function generateImageFromDataZone(discussionId, prompt, parentMessageId) {
        if (activeAiTasks.value[discussionId]) {
            uiStore.addNotification(`An AI task (${activeAiTasks.value[discussionId].type}) is already running.`, 'warning');
            return;
        }
        
        const finalPrompt = state.imageGenerationSystemPrompt.value
            ? `${state.imageGenerationSystemPrompt.value}, ${prompt}`
            : prompt;

        const formData = new FormData();
        formData.append('prompt', finalPrompt);
        if (parentMessageId) {
            formData.append('parent_message_id', parentMessageId);
        }

        activeAiTasks.value[discussionId] = { type: 'generate_image', taskId: null };

        try {
            const response = await apiClient.post(`/api/discussions/${discussionId}/generate_image`, formData);
            const task = response.data;
            if (activeAiTasks.value[discussionId]) activeAiTasks.value[discussionId].taskId = task.id;
            tasksStore.addTask(task);
            uiStore.addNotification(`Image generation started.`, 'info');
        } catch (error) {
            _clearActiveAiTask(discussionId);
        }
    }

    async function cleanDataZone(discussionId) {
        if (activeAiTasks.value[discussionId]) {
            uiStore.addNotification(`An AI task is already running.`, 'warning');
            return;
        }
        activeAiTasks.value[discussionId] = { type: 'clean', taskId: null };
        try {
            const response = await apiClient.post(`/api/discussions/${discussionId}/clean`);
            const task = response.data;
            if (activeAiTasks.value[discussionId]) activeAiTasks.value[discussionId].taskId = task.id;
            tasksStore.addTask(task);
            uiStore.addNotification('Cleaning data zone...', 'info');
        } catch (error) {
            _clearActiveAiTask(discussionId);
        }
    }

    async function memorizeLTM(discussionId) {
        if (activeAiTasks.value[discussionId]) {
            uiStore.addNotification(`An AI task (${activeAiTasks.value[discussionId].type}) is already running.`, 'warning');
            return;
        }
        
        activeAiTasks.value[discussionId] = { type: 'memorize', taskId: null };

        try {
            const response = await apiClient.post(`/api/discussions/${discussionId}/memorize`);
            const task = response.data;
            if (activeAiTasks.value[discussionId]) activeAiTasks.value[discussionId].taskId = task.id;
            tasksStore.addTask(task);
            uiStore.addNotification('Memorization task started.', 'info');
        } catch (error) {
            _clearActiveAiTask(discussionId);
        }
    }

    async function handleDataZoneUpdate({ discussion_id, zone, new_content, discussion_images, active_discussion_images }) {
        if (zone === 'discussion') {
            const discussion = discussions.value[discussion_id];
            if (discussion) {
                discussions.value[discussion_id] = {
                    ...discussion,
                    discussion_data_zone: new_content,
                    discussion_images: discussion_images !== undefined ? discussion_images : discussion.discussion_images,
                    active_discussion_images: active_discussion_images !== undefined ? active_discussion_images : discussion.active_discussion_images
                };

                uiStore.addNotification('Data zone has been updated by AI.', 'success');

                if (discussion_id === currentDiscussionId.value) {
                    emitZoneProcessed();
                    await getActions().fetchArtefacts(discussion_id);
                    await getActions().fetchContextStatus(discussion_id);
                }
            }
        } else if (zone === 'memory') {
            const { useMemoriesStore } = await import('../../stores/memories');
            await useMemoriesStore().fetchMemories();
            uiStore.addNotification('A new memory has been created.', 'info');
            if (discussion_id === currentDiscussionId.value) {
                emitZoneProcessed();
            }
        }
        
        if (discussion_id === currentDiscussionId.value) {
            fetchContextStatus(discussion_id);
        }
    }
    
    async function handleDiscussionImagesUpdated({ discussion_id, discussion_images, active_discussion_images }) {
        const discussion = discussions.value[discussion_id];
        if (discussion) {
            discussions.value[discussion_id] = {
                ...discussion,
                discussion_images: discussion_images,
                active_discussion_images: active_discussion_images
            };

            if (discussion_id === currentDiscussionId.value) {
                emitZoneProcessed();
            }
        }
    }

    function setDiscussionDataZoneContent(discussionId, content) {
        if (discussions.value[discussionId]) {
            discussions.value[discussionId].discussion_data_zone = content;
        }
    
        const taskInfo = activeAiTasks.value[discussionId];
        if (taskInfo?.type === 'summarize' || taskInfo?.type === 'generate_image') {
            _clearActiveAiTask(discussionId);
            tasksStore.cancelTask(taskInfo.taskId);
            uiStore.addNotification('Processing cancelled due to manual edit.', 'info');
        }
    }

    async function refreshDataZones(discussionId) {
        if (!discussionId) return;
        try {
            await Promise.all([
                fetchDataZones(discussionId),
                fetchContextStatus(discussionId),
                getActions().fetchArtefacts(discussionId)
            ]);
        } catch (error) {
            console.error("Failed to refresh data zones:", error);
        }
    }
    
    // A user-initiated clear (empty selection) is the only legitimate way the
    // RAG selection may become empty. Remember it briefly so the guard below
    // can tell an intentional clear from an accidental overwrite during a
    // post-generation refresh.
    const legitimateRagClears = new Map();
    const isLegitimateClear = (id) => {
        const expiry = legitimateRagClears.get(id);
        if (!expiry) return false;
        if (Date.now() > expiry) { legitimateRagClears.delete(id); return false; }
        return true;
    };

    // Guard against silent wipes (post-generation refreshes that replace the
    // discussion entry with a metadata snapshot missing the selection).
    const lastKnownRagSignature = new Map();
    const ragSignature = (entry) => (Array.isArray(entry?.rag_datastore_ids) ? entry.rag_datastore_ids.join(',') : '');
    watch(
        () => Object.fromEntries(
            Object.entries(state.discussions.value || {}).map(([id, entry]) => [id, ragSignature(entry)])
        ),
        (now) => {
            for (const [id, sig] of Object.entries(now)) {
                const prev = lastKnownRagSignature.get(id);
                if (prev && !sig && !isLegitimateClear(id)) {
                    const entry = state.discussions.value?.[id];
                    const restored = prev.split(',');
                    console.warn(`[LOLLMS_DEBUG][rag-wipe] discussion ${id} lost rag_datastore_ids (${prev} -> empty) without a user clear; restoring.`);
                    console.trace('[LOLLMS_DEBUG][rag-wipe] stack');
                    if (entry) entry.rag_datastore_ids = restored;
                    lastKnownRagSignature.set(id, prev);
                    continue;
                }
                lastKnownRagSignature.set(id, sig);
            }
            for (const id of Array.from(lastKnownRagSignature.keys())) {
                if (!(id in now)) lastKnownRagSignature.delete(id);
            }
        },
        { deep: false }
    );

    async function updateDiscussionRagStores({ discussionId, ragDatastoreIds }) {
        if (!state.discussions.value[discussionId]) return;
        if (!Array.isArray(ragDatastoreIds) || ragDatastoreIds.length === 0) {
            legitimateRagClears.set(discussionId, Date.now() + 5000);
        } else {
            legitimateRagClears.delete(discussionId);
        }

        const originalIds = state.discussions.value[discussionId].rag_datastore_ids;
        state.discussions.value[discussionId].rag_datastore_ids = ragDatastoreIds;

        try {
            const response = await apiClient.put(`/api/discussions/${discussionId}/rag_datastore`, { rag_datastore_ids: ragDatastoreIds });
            const updatedDiscussionInfo = response.data;
            console.log('[LOLLMS_DEBUG][updateRagStores]', JSON.stringify({ discussionId, sent: ragDatastoreIds, returned: updatedDiscussionInfo?.rag_datastore_ids }));
            if (state.discussions.value[discussionId]) {
                state.discussions.value[discussionId].rag_datastore_ids = updatedDiscussionInfo.rag_datastore_ids;
            }
            getActions().fetchContextStatus(discussionId);
        } catch (error) {
            console.error("Failed to update RAG stores:", error);
            if (state.discussions.value[discussionId]) {
                state.discussions.value[discussionId].rag_datastore_ids = originalIds;
            }
            stores.uiStore.addNotification('Failed to update RAG data stores.', 'error');
        }
    }

    async function uploadAndEmbedFilesToDataZone(discussionId, files, extractImages = true) {
        const formData = new FormData();
        files.forEach(file => formData.append('files', file));
        formData.append('extract_images', extractImages ? '1' : '0');

        try {
            const response = await apiClient.post(`/api/files/extract_and_embed/${discussionId}`, formData);
            const data = response.data;
            
            if (state.discussions.value[discussionId]) {
                state.discussions.value[discussionId].discussion_data_zone = data.text_content;
                state.discussions.value[discussionId].discussion_images = data.discussion_images || [];
                state.discussions.value[discussionId].active_discussion_images = data.active_discussion_images || [];
            }
            
            await getActions().fetchContextStatus(discussionId);
            stores.uiStore.addNotification(`${files.length} file(s) added to context.`, 'success');
        } catch (error) {
            console.error("File embedding failed", error);
        }
    }


    return {
        fetchContextStatus, fetchDataZones, updateDataZone, appendToDataZone,
        summarizeDiscussionDataZone, generateImageFromDataZone, memorizeLTM,
        cleanDataZone, syncDataZones,
        handleDataZoneUpdate, setDiscussionDataZoneContent, refreshDataZones,
        updateLiveTokenCount, handleDiscussionImagesUpdated,
        updateDiscussionRagStores,
        uploadAndEmbedFilesToDataZone
    };
}

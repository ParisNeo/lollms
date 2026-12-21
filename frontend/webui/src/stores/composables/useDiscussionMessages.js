// [UPDATE] frontend/webui/src/stores/composables/useDiscussionMessages.js
import apiClient from '../../services/api';
import { processSingleMessage, processMessages } from './discussionProcessor';

function fileToBase64(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.readAsDataURL(file);
        reader.onload = () => resolve(reader.result);
        reader.onerror = error => reject(error);
    });
}

export function useDiscussionMessages(state, stores, getActions) {
    const { messages, currentDiscussionId, discussions } = state;
    const { uiStore, authStore, tasksStore } = stores;

    /**
     * Handles updates for messages that might already exist in the UI (e.g. image regeneration)
     * or adds new ones if they don't.
     */
    function handleNewMessageFromTask({ discussion_id, message }) {
        if (currentDiscussionId.value === discussion_id) {
            const processedMsg = processSingleMessage(message);
            
            // Check if message exists to update the gallery/state instead of appending a duplicate
            const existingIndex = messages.value.findIndex(m => m.id === processedMsg.id);
            if (existingIndex !== -1) {
                // Update in place to trigger reactivity in MessageBubble
                messages.value.splice(existingIndex, 1, processedMsg);
            } else {
                messages.value.push(processedMsg);
            }
        }
        // Also update the discussion list for last activity timestamp
        if (discussions.value[discussion_id]) {
            discussions.value[discussion_id].last_activity_at = message.created_at;
        }
    }

    async function refreshActiveDiscussionMessages() {
        if (!currentDiscussionId.value) return;
        try {
            const response = await apiClient.get(`/api/discussions/${currentDiscussionId.value}`);
            
            // Preserve hydrated metadata before message objects are replaced
            const existingDiscussion = discussions.value[currentDiscussionId.value];
            if (existingDiscussion && response.data?.discussion_metadata) {
                const incomingMeta = response.data.discussion_metadata;
                const keptRag = existingDiscussion.rag_datastore_ids;
                // Never let a lagging metadata snapshot erase the live selection.
                if (
                    Array.isArray(keptRag) && keptRag.length > 0 &&
                    (incomingMeta.rag_datastore_ids == null ||
                     (Array.isArray(incomingMeta.rag_datastore_ids) && incomingMeta.rag_datastore_ids.length === 0))
                ) {
                    incomingMeta.rag_datastore_ids = keptRag;
                }
                Object.assign(existingDiscussion, incomingMeta);
                // Guarantee array shapes for UI consumers
                if (!Array.isArray(existingDiscussion.rag_datastore_ids)) {
                    existingDiscussion.rag_datastore_ids = [];
                }
                if (!Array.isArray(existingDiscussion.active_tools)) {
                    existingDiscussion.active_tools = [];
                }
            }

            const localMap = new Map(messages.value.filter(m => m.message_metadata?.rag_sources).map(m => [m.id, m]));
            
            const hydratedData = response.data;
            if (hydratedData && Array.isArray(hydratedData.messages)) {
                hydratedData.messages = hydratedData.messages.map(dbMsg => {
                    const localMsg = localMap.get(dbMsg.id);
                    if (localMsg && (!dbMsg.message_metadata?.rag_sources || dbMsg.message_metadata.rag_sources.length === 0)) {
                        dbMsg.message_metadata = dbMsg.message_metadata || {};
                        dbMsg.message_metadata.rag_sources = localMsg.message_metadata.rag_sources;
                    }
                    return dbMsg;
                });
            }

            messages.value = processMessages(hydratedData);
            state.emit('discussion:refreshed');
            await getActions().fetchContextStatus(currentDiscussionId.value);
        } catch (error) {
            uiStore.addNotification('Could not refresh discussion.', 'error');
        }
    }

    async function toggleImageActivation({ messageId, imageIndex, active }) {
        if (!currentDiscussionId.value) {
            console.error("toggleImageActivation failed: No active discussion ID.");
            uiStore.addNotification("System Error: No active discussion context found.", "error");
            return;
        }
        
        console.log(`[useDiscussionMessages] Toggling image: Msg=${messageId}, Idx=${imageIndex}, Active=${active}`);

        try {
            // Backend now handles deactivating others when one is selected (Single active variant)
            // Sending explicit state 'active' via body
            const response = await apiClient.put(
                `/api/discussions/${currentDiscussionId.value}/messages/${messageId}/images/${imageIndex}/toggle`,
                { active }
            );
            const updatedMessage = processSingleMessage(response.data);
            
            const index = messages.value.findIndex(m => m.id === messageId);
            if (index !== -1) {
                // FORCE REACTIVITY: splice creates a new array reference internally or notifies watchers
                messages.value.splice(index, 1, updatedMessage);
                console.log(`[useDiscussionMessages] Updated message ${messageId} locally with new active_images:`, updatedMessage.active_images);
            } else {
                console.warn(`[useDiscussionMessages] Message ${messageId} not found in local store list.`);
            }
            
            // Refresh context status because changing active images changes token count
            await getActions().fetchContextStatus(currentDiscussionId.value);
        } catch (error) {
            console.error("Toggle Image Activation failed:", error);
            uiStore.addNotification('Failed to toggle image status.', 'error');
        }
    }

    async function regenerateMessageImage(messageId, imageIndex, prompt = null) {
        if (!currentDiscussionId.value) return;
        try {
            const response = await apiClient.post(`/api/discussions/${currentDiscussionId.value}/messages/${messageId}/images/${imageIndex}/regenerate`, {
                prompt
            });
            const task = response.data;
            tasksStore.addTask(task);
            uiStore.addNotification(`Regenerating image...`, 'info');
        } catch (error) {
            uiStore.addNotification('Failed to start image regeneration.', 'error');
        }
    }

    async function addManualMessage({ sender_type }) {
        if (!currentDiscussionId.value) return;
        const lastMessage = messages.value.length > 0 ? messages.value[messages.value.length - 1] : null;
        let senderName = authStore.user.username;
        if (sender_type === 'assistant') senderName = state.activePersonality.value?.name || 'assistant';
        const newMessage = {
            id: `temp-manual-${Date.now()}`, sender: senderName, sender_type, content: '',
            created_at: new Date().toISOString(), parent_message_id: lastMessage ? lastMessage.id : null,
            startInEditMode: true
        };
        messages.value.push(newMessage);
    }

    async function saveManualMessage({ tempId, content }) {
        if (!currentDiscussionId.value) return;
        const tempMessage = messages.value.find(m => m.id === tempId);
        if (!tempMessage) return;
        try {
            const response = await apiClient.post(`/api/discussions/${currentDiscussionId.value}/messages`, {
                content, sender_type: tempMessage.sender_type, parent_message_id: tempMessage.parent_message_id
            });
            const finalMessage = processSingleMessage(response.data);
            const index = messages.value.findIndex(m => m.id === tempId);
            if (index !== -1) messages.value.splice(index, 1, finalMessage);
            uiStore.addNotification("Message added successfully.", "success");
        } catch (error) {
            const index = messages.value.findIndex(m => m.id === tempId);
            if (index !== -1) messages.value.splice(index, 1);
        }
    }

    async function saveMessageChanges({ messageId, newContent, keptImagesB64 = [], newImageFiles = [] }) {
        if (!currentDiscussionId.value) return;

        let targetMessageId = messageId;

        // If target ID is a temporary client-side ID from an interrupted/cancelled generation
        if (typeof targetMessageId === 'string' && targetMessageId.startsWith('temp-')) {
            // Re-fetch real backend messages to resolve actual persisted ID
            await refreshActiveDiscussionMessages();

            // Find the corresponding message in the refreshed list
            const foundMsg = messages.value.find(m => m.id === targetMessageId);
            if (!foundMsg && messages.value.length > 0) {
                // If temporary ID is gone because real messages were loaded, pick the last user message
                const lastUserMsg = [...messages.value].reverse().find(m => m.sender_type === 'user');
                if (lastUserMsg) {
                    targetMessageId = lastUserMsg.id;
                }
            }
        }

        const payload = {
            content: newContent,
            kept_images_b64: keptImagesB64,
            new_images_b64: []
        };

        // Convert any new image files to base64 if provided
        if (newImageFiles && newImageFiles.length > 0) {
            for (const file of newImageFiles) {
                const b64 = await new Promise((resolve, reject) => {
                    const reader = new FileReader();
                    reader.onload = () => resolve(reader.result);
                    reader.onerror = reject;
                    reader.readAsDataURL(file);
                });
                payload.new_images_b64.push(b64);
            }
        }

        try {
            const response = await apiClient.put(
                `/api/discussions/${currentDiscussionId.value}/messages/${targetMessageId}`,
                payload
            );

            const index = messages.value.findIndex(m => m.id === messageId || m.id === targetMessageId);
            if (index !== -1) {
                messages.value[index] = response.data;
            }
            uiStore.addNotification('Message updated.', 'success');
            return response.data;
        } catch (error) {
            console.error('Failed to save message changes:', error);
            uiStore.addNotification('Failed to save message changes.', 'error');
            throw error;
        }
    }

    async function deleteMessage({ messageId }) {
        if (!currentDiscussionId.value) return;

        // --- Handle Local/Temporary Messages (Failed generations) ---
        if (typeof messageId === 'string' && messageId.startsWith('temp-')) {
            const index = messages.value.findIndex(m => m.id === messageId);
            if (index !== -1) {
                messages.value.splice(index, 1);
                uiStore.addNotification('Temporary message removed.', 'success');
            }
            return;
        }

        const discussionId = currentDiscussionId.value;
        try {
            await apiClient.delete(`/api/discussions/${discussionId}/messages/${messageId}`);
            // Re-select to rebuild the branch history correctly from backend
            await getActions().selectDiscussion(discussionId, null, true); 
            uiStore.addNotification('Message and branch deleted.', 'success');
        } catch (error) {
            uiStore.addNotification('Failed to delete message.', 'error');
        }
    }

    async function gradeMessage({ messageId, change }) {
        if (!currentDiscussionId.value) return;
        try {
            const response = await apiClient.put(`/api/discussions/${currentDiscussionId.value}/messages/${messageId}/grade`, { change });
            const message = messages.value.find(m => m.id === messageId);
            if(message) message.user_grade = response.data.user_grade;
        } catch (e) {
             console.error("Grade update failed:", e);
        }
    }

    async function uploadDiscussionImage(file) {
        if (!currentDiscussionId.value) return;
        try {
            const formData = new FormData();
            formData.append('file', file);
            // `apiClient` defaults to `Content-Type: application/json`; that
            // default survives a per-request `undefined`, which serializes the
            // FormData as JSON and makes FastAPI answer 422. Deleting the header
            // lets axios detect the FormData body and write the multipart
            // Content-Type *with its boundary*.
            const response = await apiClient.post(
                `/api/discussions/${currentDiscussionId.value}/images`,
                formData,
                {
                    headers: { 'Content-Type': undefined },
                    transformRequest: [(data, headers) => {
                        delete headers['Content-Type'];
                        return data;
                    }],
                }
            );
            if (state.discussions.value[currentDiscussionId.value]) {
                Object.assign(state.discussions.value[currentDiscussionId.value], response.data);
            }
            await getActions().fetchContextStatus(currentDiscussionId.value);
            const message = file.type === 'application/pdf' ? 'PDF pages added as images.' : 'Image added.';
            uiStore.addNotification(message, 'success');
        } catch(error) {
            const detail = error?.response?.data?.detail;
            const reason = typeof detail === 'string' ? detail : '';
            uiStore.addNotification(
                reason ? `Failed to add file: ${reason}` : 'Failed to add file.',
                'error'
            );
        }
    }

    async function deleteAllDiscussionImages() {
        if (!currentDiscussionId.value) return;
        try {
            const response = await apiClient.delete(`/api/discussions/${currentDiscussionId.value}/images`);
            if (state.discussions.value[currentDiscussionId.value]) {
                Object.assign(state.discussions.value[currentDiscussionId.value], response.data);
            }
            await getActions().fetchContextStatus(currentDiscussionId.value);
            uiStore.addNotification('All images deleted.', 'success');
        } catch (error) { uiStore.addNotification('Failed to delete images.', 'error'); }
    }

    async function deleteDiscussionImage(imageIndex) {
        if (!currentDiscussionId.value) return;
        try {
            const response = await apiClient.delete(`/api/discussions/${currentDiscussionId.value}/images/${imageIndex}`);
            if (state.discussions.value[currentDiscussionId.value]) {
                Object.assign(state.discussions.value[currentDiscussionId.value], response.data);
            }
            await getActions().fetchContextStatus(currentDiscussionId.value);
        } catch(error) {
             console.error("Delete gallery image failed:", error);
        }
    }

    return {
        refreshActiveDiscussionMessages,
        toggleImageActivation, addManualMessage, saveManualMessage,
        saveMessageChanges, deleteMessage, gradeMessage,
        uploadDiscussionImage, deleteAllDiscussionImages, deleteDiscussionImage,
        handleNewMessageFromTask, regenerateMessageImage
    };
}

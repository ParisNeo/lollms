// [UPDATE] frontend/webui/src/stores/composables/useDiscussionCore.js
import apiClient from '../../services/api';
import { processMessages } from './discussionProcessor';

export function useDiscussionCore(state, stores, getActions) {
    const { discussions, currentDiscussionId, currentGroupId, messages, isLoadingDiscussions, isLoadingMessages, activeDiscussionParticipants } = state;
    const { uiStore } = stores;

    async function fetchParticipants(discussionId) {
        if (!discussionId) {
            activeDiscussionParticipants.value = {};
            return;
        }
        try {
            const response = await apiClient.get(`/api/discussions/${discussionId}/participants`);
            const participantsMap = {};
            for (const user of response.data) {
                participantsMap[user.username] = user;
            }
            activeDiscussionParticipants.value = participantsMap;
        } catch (error) {
            console.error("Failed to fetch discussion participants:", error);
            activeDiscussionParticipants.value = {};
        }
    }

    async function loadDiscussions() {
        isLoadingDiscussions.value = true;
        try {
            const response = await apiClient.get('/api/discussions');
            const newDiscussions = {};
            for (const disc of response.data) {
                // Never let a list row with missing metadata erase a selection we
                // already hold in the store (the list serializer reads only the DB
                // metadata snapshot, while the live discussion object can carry
                // fresher values). Preserve when the incoming field is null/undefined.
                const prev = discussions.value?.[disc.id];
                console.log('[LOLLMS_DEBUG][loadDiscussions]', JSON.stringify({ id: disc.id, incomingRag: disc.rag_datastore_ids ?? null, prevRag: prev?.rag_datastore_ids ?? null }));
                const merged = { ...disc };
                if (merged.rag_datastore_ids == null && Array.isArray(prev?.rag_datastore_ids)) {
                    merged.rag_datastore_ids = prev.rag_datastore_ids;
                }
                if (merged.active_tools == null && Array.isArray(prev?.active_tools)) {
                    merged.active_tools = prev.active_tools;
                }
                newDiscussions[disc.id] = merged;
            }

            // Graft server-truth metadata for the last active discussion so the
            // UI never boots into an empty RAG/tools state after reload.
            // The list endpoint already carries discussion metadata
            // (rag_datastore_ids, active_tools, ...) for every discussion, so no
            // extra detail fetch is needed here. `/api/discussions/{id}` returns
            // the message list, NOT metadata — merging it would pollute the
            // store entry with numeric message indices.

            // Studio projects (Apps Studio, voice, comic, character, personality
            // builder) are hidden from `/api/discussions` by design, yet their
            // companions keep them in this map. Preserve those entries so a list
            // refresh (e.g. after a chat turn) does not drop the app's
            // discussion — and with it its RAG datastore selection.
            for (const prev of Object.values(discussions.value || {})) {
                if (prev && prev._studioProject === true && !newDiscussions[prev.id]) {
                    newDiscussions[prev.id] = prev;
                }
            }

            discussions.value = newDiscussions;
        } catch (error) {
            console.error("Failed to load discussions:", error);
            discussions.value = {};
        } finally {
            isLoadingDiscussions.value = false;
        }
    }

    async function selectDiscussion(discussionId, branchId = null, forceReload = false) {
        /**
         * Loads a discussion and sets the active view to a specific branch/leaf.
         */
        const isSameDiscussion = currentDiscussionId.value === discussionId;

        // If we are already on this discussion, only proceed if we are jumping 
        // to a specific branch or explicitly forced.
        if (isSameDiscussion && !branchId && !forceReload) {
            return;
        }

        // --- CONTEXT SWITCH CLEANUP ---
        // If there is an active generation running, stop it first to free up the engine
        if (state.generationInProgress.value) {
            await getActions().stopGeneration();
        }

        // Reset the active workspace file when switching discussions
        uiStore.activeSplitArtefactTitle = null;

        // If the user was in the Workspace editor, bring them back to the Files list
        // so they can choose a relevant document for the new discussion.
        if (uiStore.dataZoneTab === 'workspace') {
            uiStore.dataZoneTab = 'files';
        }

        currentDiscussionId.value = discussionId;

        if (discussionId) {
            localStorage.setItem('lollms_last_discussion_id', discussionId);

            if (discussions.value[discussionId]) {
                currentGroupId.value = discussions.value[discussionId].group_id;
            } else if (discussionId !== 'saved') {
                // Ensure the discussion exists in the local map
                discussions.value[discussionId] = {
                    id: discussionId,
                    title: 'Discussion',
                    created_at: new Date().toISOString(),
                    last_activity_at: new Date().toISOString()
                };
            }

        } else {
            localStorage.removeItem('lollms_last_discussion_id');
        }

        if (discussionId) {
            isLoadingMessages.value = true;
            messages.value = [];

            // Studio discussions (app / voice / comic / character / builder) are
            // hidden from the `/api/discussions` list, so the entry created above
            // is a bare skeleton with no persisted RAG selection. Remember that
            // the metadata still needs hydration, then read it from the focused
            // endpoint once the discussion is selected.
            const needsMetadataHydration = !Array.isArray(
                discussions.value[discussionId]?.rag_datastore_ids
            );

            if (discussionId === 'saved') {
                activeDiscussionParticipants.value = {};
                isLoadingMessages.value = false;
                await getActions().fetchAllUserArtefacts();
                state.emit('discussion:refreshed');
                return;
            }

            await fetchParticipants(discussionId);

            try {
                // Parallel fetch for faster loading and generation status detection
                const [msgResponse, genStatusRes] = await Promise.all([
                    apiClient.get(`/api/discussions/${discussionId}`, { params: { branch_id: branchId } }),
                    apiClient.get(`/api/discussions/${discussionId}/generation_status`).catch(() => ({ data: { is_generating: false } })),
                    getActions().fetchDataZones(discussionId),
                    getActions().fetchContextStatus(discussionId),
                    getActions().fetchArtefacts(discussionId)
                ]);

                // `/api/discussions/{id}` returns the MESSAGE LIST (an array), not
                // the discussion metadata object. Metadata (rag_datastore_ids,
                // active_tools, ...) lives on the entry already provided by the
                // `/api/discussions` list endpoint; studio discussions are absent
                // from that list, so hydrate them from the focused endpoint or
                // their RAG selection would be forgotten on every open.
                if (discussions.value[discussionId]) {
                    if (needsMetadataHydration) {
                        try {
                            const metaRes = await apiClient.get(
                                `/api/discussions/${discussionId}/rag_datastore`
                            );
                            const entry = discussions.value[discussionId];
                            entry.rag_datastore_ids = Array.isArray(metaRes.data?.rag_datastore_ids)
                                ? metaRes.data.rag_datastore_ids
                                : [];
                            entry.active_tools = Array.isArray(metaRes.data?.active_tools)
                                ? metaRes.data.active_tools
                                : [];
                            // Flag it so `loadDiscussions()` keeps this hidden
                            // studio entry instead of dropping it from the map.
                            entry._studioProject = true;
                        } catch (hydrateError) {
                            console.warn(
                                '[discussions] could not hydrate studio discussion metadata:',
                                hydrateError
                            );
                        }
                    }
                    if (!Array.isArray(discussions.value[discussionId].rag_datastore_ids)) {
                        discussions.value[discussionId].rag_datastore_ids = [];
                    }
                    if (!Array.isArray(discussions.value[discussionId].active_tools)) {
                        discussions.value[discussionId].active_tools = [];
                    }
                }

                // Sync generation state with server
                if (genStatusRes?.data?.is_generating) {
                    state.generationInProgress.value = true;
                    state.generationState.value = { status: 'running', details: 'AI is generating response in background...' };
                } else if (!state.generationInProgress.value) {
                    state.generationInProgress.value = false;
                }

                messages.value = processMessages(msgResponse.data);
            } catch (error) {
                uiStore.addNotification('Could not load the selected discussion.', 'error');
                messages.value = [];
                currentDiscussionId.value = null;
            } finally {
                isLoadingMessages.value = false;
                state.emit('discussion:refreshed');
            }
        } else {
            messages.value = [];
            activeDiscussionParticipants.value = {};
        }
    }

    async function createNewDiscussion(groupId = null) {
        try {
            const response = await apiClient.post('/api/discussions', { group_id: groupId });
            const newDiscussion = response.data;
            discussions.value[newDiscussion.id] = newDiscussion;
            await selectDiscussion(newDiscussion.id);
            if (uiStore.mainView !== 'chat') {
                uiStore.setMainView('chat');
            }
        } catch (error) {
            console.error("Failed to create new discussion:", error);
            uiStore.addNotification('Could not create a new discussion.', 'error');
            throw error;
        }
    }

    async function deleteDiscussion(discussionId) {
        const confirmed = await uiStore.showConfirmation({
            title: 'Delete Discussion',
            message: 'Are you sure you want to permanently delete this discussion and all its messages?',
            confirmText: 'Delete'
        });
        if (!confirmed.confirmed) return;

        try {
            await apiClient.delete(`/api/discussions/${discussionId}`);
            delete discussions.value[discussionId];
            if (currentDiscussionId.value === discussionId) {
                currentDiscussionId.value = null;
                messages.value = [];
            }
            uiStore.addNotification('Discussion deleted successfully.', 'success');
        } catch (error) {
            console.error("Failed to delete discussion:", error);
        }
    }

    async function cloneDiscussion(discussionId) {
        uiStore.addNotification('Cloning discussion...', 'info');
        try {
            const response = await apiClient.post(`/api/discussions/${discussionId}/clone`);
            const cloned = response.data;
            discussions.value[cloned.id] = cloned;
            await selectDiscussion(cloned.id);
            uiStore.addNotification('Discussion cloned successfully.', 'success');
        } catch(e) {}
    }

    async function createDiscussionFromMessage({ discussionId, messageId }) {
        uiStore.addNotification('Creating new discussion from message...', 'info');
        try {
            const response = await apiClient.post('/api/discussions/from_message', {
                source_discussion_id: discussionId,
                source_message_id: messageId,
            });
            const newDiscussion = response.data;
            discussions.value[newDiscussion.id] = newDiscussion;
            await getActions().selectDiscussion(newDiscussion.id, null, true);
            uiStore.addNotification('New discussion created successfully.', 'success');
        } catch (error) {
            console.error("Failed to create discussion from message:", error);
        }
    }

    async function generateAutoTitle(discussionId) {
        state.titleGenerationInProgressId.value = discussionId;
        try {
            const response = await apiClient.post(`/api/discussions/${discussionId}/auto-title`);
            const updatedDiscussion = response.data;
            if (discussions.value[discussionId]) {
                discussions.value[discussionId].title = updatedDiscussion.title;
            }
        } catch (error) {
            console.error("Failed to generate title:", error);
            uiStore.addNotification('Could not generate a title.', 'error');
        } finally {
            state.titleGenerationInProgressId.value = null;
        }
    }

    async function toggleStarDiscussion(discussionId) {
        const discussion = discussions.value[discussionId];
        if (!discussion) return;
        const isCurrentlyStarred = discussion.is_starred;
        discussion.is_starred = !isCurrentlyStarred;
        try {
            if (isCurrentlyStarred) {
                await apiClient.delete(`/api/discussions/${discussionId}/star`);
            } else {
                await apiClient.post(`/api/discussions/${discussionId}/star`);
            }
        } catch (error) {
            discussion.is_starred = isCurrentlyStarred;
            console.error("Failed to toggle star:", error);
        }
    }

    async function renameDiscussion({ discussionId, newTitle }) {
        if (!discussions.value[discussionId]) return;
        const originalTitle = discussions.value[discussionId].title;
        discussions.value[discussionId].title = newTitle;
        try {
            const res = await apiClient.put(`/api/discussions/${discussionId}/title`, { title: newTitle });
            if (res.data?.title) {
                discussions.value[discussionId].title = res.data.title;
            }
            uiStore.addNotification('Discussion renamed.', 'success');
        } catch (error) {
            discussions.value[discussionId].title = originalTitle;
        }
    }

    async function updateDiscussionMcps({ discussionId, mcp_tool_ids }) {
        const discussion = discussions.value[discussionId];
        if (!discussion) return;
        const originalTools = discussion.active_tools;
        discussion.active_tools = mcp_tool_ids;
        try {
            await apiClient.put(`/api/discussions/${discussionId}/tools`, { tools: mcp_tool_ids });
        } catch (error) {
            discussion.active_tools = originalTools;
            uiStore.addNotification('Failed to update discussion tools.', 'error');
        }
    }

    return {
        loadDiscussions,
        selectDiscussion,
        createNewDiscussion,
        deleteDiscussion,
        cloneDiscussion,
        createDiscussionFromMessage,
        generateAutoTitle,
        toggleStarDiscussion,
        renameDiscussion,
        fetchParticipants,
        updateDiscussionMcps 
    };
}
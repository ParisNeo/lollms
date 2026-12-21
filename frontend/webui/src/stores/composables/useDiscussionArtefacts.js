
// frontend/webui/src/stores/composables/useDiscussionArtefacts.js
import apiClient from '../../services/api';

export function useDiscussionArtefacts(composableState, stores, getActions) {
    const {
        activeDiscussionArtefacts,
        allUserArtefacts,
        isLoadingArtefacts,
        currentDiscussionId,
        promptLoadedArtefacts,
        emit,
        activeDiscussion,
        activeAiTasks,
        _clearActiveAiTask,
        liveDataZoneTokens
    } = composableState;


    const { uiStore, tasksStore } = stores;

    // ── Import progress helpers ──────────────────────────────────────────────
    // Imports (read bytes, parse PDF/DOCX, speech-to-text, unpack bundles) can
    // run long. Callers pass an `onProgress` callback and we normalise whatever
    // the backend/axios gives us into a single `{stage, fraction, info}` shape
    // so the UI can render one consistent live bar regardless of transport.
    function _normalizeProgressEvent(raw, fallbackStage = 'working') {
        if (Array.isArray(raw)) {
            const [fraction, info] = raw;
            return { stage: fallbackStage, fraction: Number(fraction) || 0, info: String(info || '') };
        }
        if (raw && typeof raw === 'object') {
            const value = Number(raw.fraction);
            return {
                stage: raw.stage || fallbackStage,
                fraction: Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0,
                info: raw.info || '',
            };
        }
        if (typeof raw === 'number') {
            return { stage: fallbackStage, fraction: Math.max(0, Math.min(1, raw)), info: '' };
        }
        return { stage: fallbackStage, fraction: 0, info: '' };
    }

    function _makeProgressRelay(onProgress, fallbackStage = 'working') {
        if (typeof onProgress !== 'function') return null;
        return (raw) => {
            try {
                onProgress(_normalizeProgressEvent(raw, fallbackStage));
            } catch (e) {
                // Progress reporting must never abort an import.
                console.warn('[progress] callback threw:', e);
            }
        };
    }

    function _handleArtefactAndDataZoneUpdate(response) {
        // Sync the versioned artefacts list
        activeDiscussionArtefacts.value = response.data.artefacts;
        
        if (activeDiscussion.value) {
            // CRITICAL: We stop syncing 'discussion_data_zone' text here. 
            activeDiscussion.value.discussion_images = response.data.discussion_images || [];
            activeDiscussion.value.active_discussion_images = response.data.active_discussion_images || [];
            activeDiscussion.value.has_artefacts = response.data.artefacts && response.data.artefacts.length > 0;
        }
        
        // Update tokens for status bar (library still counts artefacts tokens internally)
        if (currentDiscussionId.value) {
            getActions().fetchContextStatus(currentDiscussionId.value);
        }
    }

    async function fetchArtefacts(discussionId) {
        if (!discussionId) return;
        isLoadingArtefacts.value = true;
        try {
            const response = await apiClient.get(`/api/discussions/${discussionId}/artefacts`);
            activeDiscussionArtefacts.value = response.data;
            if (activeDiscussion.value && activeDiscussion.value.id === discussionId) {
                activeDiscussion.value.has_artefacts = response.data && response.data.length > 0;
            }
        } catch (error) {
            console.error("Failed to fetch artefacts:", error);
            activeDiscussionArtefacts.value = [];
        } finally {
            isLoadingArtefacts.value = false;
        }
    }

    async function fetchAllUserArtefacts() {
        isLoadingArtefacts.value = true;
        try {
            const response = await apiClient.get('/api/discussions/artefacts/all');
            allUserArtefacts.value = response.data;
        } catch (error) {
            console.error("Failed to fetch global artefacts:", error);
            allUserArtefacts.value = [];
        } finally {
            isLoadingArtefacts.value = false;
        }
    }

    async function sendArtefactToDataStore({ discussionId, artefactTitle, datastoreId }) {
        try {
            const response = await apiClient.post(
                `/api/discussions/${discussionId}/artefacts/${encodeURIComponent(artefactTitle)}/send-to-datastore`,
                { datastore_id: datastoreId }
            );
            const task = response.data;
            tasksStore.addTask(task);
            uiStore.addNotification(`Vectorizing "${artefactTitle}" into DataStore.`, 'success');

            if (uiStore.activeSplitArtefactTitle === artefactTitle) {
                uiStore.activeSplitArtefactTitle = null;
            }

            await fetchArtefacts(discussionId);
            const actions = getActions();
            if (typeof actions.fetchContextStatus === 'function') {
                await actions.fetchContextStatus(discussionId);
            }
            return task;
        } catch (error) {
            console.error('Failed to send artefact to datastore:', error);
            uiStore.addNotification(error.response?.data?.detail || 'Failed to send artefact to DataStore.', 'error');
            throw error;
        }
    }

    async function batchSendArtefactsToDataStore({ discussionId, artefactTitles, datastoreId }) {
        try {
            const response = await apiClient.post(
                `/api/discussions/${discussionId}/artefacts/batch-send-to-datastore`,
                { artefact_titles: artefactTitles, datastore_id: datastoreId, remove_from_discussion: true }
            );
            const task = response.data;
            tasksStore.addTask(task);
            uiStore.addNotification(`Started vectorizing ${artefactTitles.length} file(s).`, 'success');

            if (artefactTitles.includes(uiStore.activeSplitArtefactTitle)) {
                uiStore.activeSplitArtefactTitle = null;
            }

            await fetchArtefacts(discussionId);
            const actions = getActions();
            if (typeof actions.fetchContextStatus === 'function') {
                await actions.fetchContextStatus(discussionId);
            }
            return task;
        } catch (error) {
            console.error('Failed to batch send artefacts:', error);
            uiStore.addNotification(error.response?.data?.detail || 'Batch vectorization failed.', 'error');
            throw error;
        }
    }

    async function createDataStoreFromArtefacts({ discussionId, name, description, vectorizerName, vectorizerConfig, chunkSize, chunkOverlap, chunkingStrategy = 'recursive', chunkingKwargs = {}, artefactTitles, linkToDiscussion = true }) {
        try {
            const response = await apiClient.post(
                `/api/discussions/${discussionId}/artefacts/create-datastore-and-vectorize`,
                {
                    name,
                    description,
                    vectorizer_name: vectorizerName,
                    vectorizer_config: vectorizerConfig,
                    chunk_size: chunkSize,
                    chunk_overlap: chunkOverlap,
                    chunking_strategy: chunkingStrategy,
                    chunking_kwargs: chunkingKwargs,
                    artefact_titles: artefactTitles,
                    remove_from_discussion: true,
                    link_to_discussion: linkToDiscussion
                }
            );

            uiStore.addNotification(`DataStore '${name}' created and linked to discussion.`, 'success');
            await fetchArtefacts(discussionId);
            const actions = getActions();
            if (typeof actions.fetchContextStatus === 'function') {
                await actions.fetchContextStatus(discussionId);
            }
            if (typeof actions.loadDiscussions === 'function') {
                await actions.loadDiscussions();
            }
            return response.data;
        } catch (error) {
            console.error('Failed to create datastore from artefacts:', error);
            uiStore.addNotification(error.response?.data?.detail || 'Failed to create DataStore.', 'error');
            throw error;
        }
    }

    async function addArtefact({ discussionId, file, extractImages = true, pdfMode = 'text_and_embedded_images', auto_load = true, onProgress = null }) {
        if (!discussionId) return;
        const formData = new FormData();
        formData.append('file', file);
        formData.append('extract_images', extractImages ? 'true' : 'false');
        formData.append('pdf_mode', pdfMode);
        formData.append('auto_load', auto_load ? 'true' : 'false');

        // Emit an initial event so the wizard's bar jumps to life before the
        // (potentially slow) upload completes.
        const emitProgress = _makeProgressRelay(onProgress, 'read');
        if (emitProgress) {
            emitProgress({ stage: 'read', fraction: 0.0, info: `Uploading ${file.name}…` });
        }

        try {
            // CRITICAL: Explicitly set artefact_type to 'file' for uploads
            const response = await apiClient.post(`/api/discussions/${discussionId}/artefacts`, formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
                params: { artefact_type: 'file' },
                // Real transfer progress (0..1) while the multipart body uploads.
                onUploadProgress: emitProgress
                    ? (e) => {
                        if (e.total) {
                            const frac = e.loaded / e.total;
                            // Map upload progress into the 0..0.2 part of "read".
                            emitProgress({ stage: 'read', fraction: Math.min(0.2, frac * 0.2), info: `Uploading ${file.name}…` });
                        }
                    }
                    : undefined,
            });
            
            const task = response.data;
            if (task && task.id) {
                activeAiTasks.value[discussionId] = { taskId: task.id, type: 'import_file' };
                tasksStore.addTask(task);
                if (emitProgress) {
                    emitProgress({ stage: 'parse', fraction: 0.25, info: 'Document queued for parsing…' });
                }
            }
            
            return task;
        } catch (error) {
            console.error("Failed to add artefact:", error);
            uiStore.addNotification(`Failed to upload ${file.name}`, 'error');
            if (emitProgress) emitProgress({ stage: 'error', fraction: 0.0, info: error?.message || 'Upload failed' });
            throw error;
        }
    }

    async function createManualArtefact({ discussionId, title, content, imagesB64 = [] }) {
        const payload = { title, content, images_b64: imagesB64 };
        await apiClient.post(`/api/discussions/${discussionId}/artefacts/manual`, payload);
        await fetchArtefacts(discussionId);
    }

    async function updateArtefact({ discussionId, artefactTitle, newContent, newImagesB64, keptImagesB64, version, updateInPlace, artefactType }) {
        const payload = { 
            new_content: newContent, 
            new_images_b64: newImagesB64, 
            kept_images_b64: keptImagesB64, 
            version, 
            update_in_place: updateInPlace,
            artefact_type: artefactType
        };
        await apiClient.put(`/api/discussions/${discussionId}/artefacts/${encodeURIComponent(artefactTitle)}`, payload);
        if (discussionId === 'saved') {
            await fetchAllUserArtefacts();
        } else {
            await fetchArtefacts(discussionId);
        }
    }

    async function renameArtefact({ discussionId, artefactTitle, newTitle, newType }) {
        // Double-encode to ensure title characters like dots don't trigger static file handlers
        const encodedTitle = encodeURIComponent(artefactTitle)
            .replace(/\./g, '%2E')
            .replace(/%/g, '%25');

        await apiClient.put(`/api/discussions/${discussionId}/artefacts/${encodedTitle}/rename`, {
            new_title: newTitle,
            new_type: newType
        });

        // Refresh local list
        await fetchArtefacts(discussionId);

        // If this file was open in the workspace, update the UI title ref
        if (uiStore.activeSplitArtefactTitle === artefactTitle) {
            uiStore.activeSplitArtefactTitle = newTitle;
        }

        uiStore.addNotification(`Renamed to '${newTitle}'`, 'success');
    }
    
    async function saveArtefactToLibrary({ discussionId, artefactTitle, version }) {
        try {
            // Double-encode to ensure title characters like dots don't trigger static file handlers
            const encodedTitle = encodeURIComponent(artefactTitle)
                .replace(/\./g, '%2E')
                .replace(/%/g, '%25');

            await apiClient.post(`/api/discussions/${discussionId}/artefacts/${encodedTitle}/save`, null, {
                params: { version }
            });
            uiStore.addNotification(`'${artefactTitle}' saved to your featured library!`, 'success');
            await fetchAllUserArtefacts();
        } catch (e) {
            console.error("Failed to save artefact to library:", e);
            uiStore.addNotification(`Failed to save '${artefactTitle}' to library.`, 'error');
        }
    }

    async function saveRawArtefactToLibrary({ title, content, artefactType }) {
        try {
            const response = await apiClient.post('/api/discussions/artefacts/save', {
                title,
                content,
                artefact_type: artefactType || 'document'
            });
            uiStore.addNotification(`'${title}' saved to your featured library!`, 'success');
            await fetchAllUserArtefacts();
            return response.data;
        } catch (e) {
            console.error("Failed to save raw artefact to library:", e);
            uiStore.addNotification(`Failed to save '${title}' to library.`, 'error');
            throw e;
        }
    }

    async function deleteArtefact({ discussionId, artefactTitle }) {
        // 1. Capture original state for potential rollback
        const originalArtefacts = [...activeDiscussionArtefacts.value];

        // 2. OPTIMISTIC UPDATE: Filter out all versions of this title immediately
        activeDiscussionArtefacts.value = activeDiscussionArtefacts.value.filter(
            a => a.title !== artefactTitle
        );

        // 3. UI Cleanup: If the file was being viewed, close it now
        if (uiStore.activeSplitArtefactTitle === artefactTitle) {
            uiStore.activeSplitArtefactTitle = null;
            // If we are in workspace tab and it's now empty, maybe switch back to context
            if (uiStore.dataZoneTab === 'workspace') {
                uiStore.dataZoneTab = 'files';
            }
        }

        if (promptLoadedArtefacts.value.has(artefactTitle)) {
            unloadArtefactFromPrompt(artefactTitle);
        }

        try {
            if (discussionId === 'saved') {
                const encodedTitle = encodeURIComponent(artefactTitle)
                    .replace(/\./g, '%2E')
                    .replace(/%/g, '%25');
                await apiClient.delete(`/api/discussions/artefacts/save/${encodedTitle}`);
                await fetchAllUserArtefacts();
                uiStore.addNotification(`'${artefactTitle}' removed from saved library.`, 'success', 2000);
                return;
            }

            // 4. Perform actual deletion in the background
            await apiClient.delete(`/api/discussions/${discussionId}/artefact`, {
                params: { artefact_title: artefactTitle }
            });

            // Optional: Refresh context status because total tokens decreased
            getActions().fetchContextStatus(discussionId);

            uiStore.addNotification(`'${artefactTitle}' removed from workspace.`, 'success', 2000);
        } catch (e) {
            // 5. ROLLBACK: If API fails, restore the items and notify user
            console.error("Delete artefact failed:", e);
            activeDiscussionArtefacts.value = originalArtefacts;
            uiStore.addNotification(`Failed to delete '${artefactTitle}'. Restoring...`, 'error');
        }
    }

    async function fetchArtefactContent({ discussionId, artefactTitle, version = null, strategy = 'raw' }) {
        // Backend route: GET /{discussion_id}/artefacts/{artefact_title:path}/content
        // CRITICAL: Double-encode to prevent static file handlers from intercepting .html, .js, etc.
        // First encode normally, then encode the % signs to prevent dot interpretation
        const encodedTitle = encodeURIComponent(artefactTitle)
            .replace(/\./g, '%2E')  // Encode dots explicitly to prevent static file matching
            .replace(/%/g, '%25');  // Double-encode for path safety
        
        const response = await apiClient.get(`/api/discussions/${discussionId}/artefacts/${encodedTitle}/content`, {
            params: { version, strategy }
        });
        return response.data;
    }

    async function exportContextAsArtefact({ discussionId, title }) {
        const idToUse = discussionId || currentDiscussionId.value;
        if (!idToUse) {
            uiStore.addNotification('Error: No discussion selected to export context from.', 'error');
            return;
        }
        await apiClient.post(`/api/discussions/${idToUse}/artefacts/export-context`, { title });
        await fetchArtefacts(idToUse);
        uiStore.addNotification(`Context saved as artefact '${title}'`, 'success');
    }

    async function importArtefactFromUrl(discussionId, url, depth = 0, processWithAi = false) {
        const response = await apiClient.post(`/api/discussions/${discussionId}/artefacts/import_url`, { 
            url, 
            depth, 
            process_with_ai: processWithAi 
        });
        const task = response.data;
        activeAiTasks.value[discussionId] = { taskId: task.id, type: 'import_url' };
        tasksStore.addTask(task);
        uiStore.addNotification(`Importing from URL started (Depth: ${depth}).`, 'info');
    }

    // ── Progress-aware synchronous import helper ─────────────────────────────
    // Wikipedia / GitHub / StackOverflow / YouTube imports run in one HTTP
    // round-trip and then resolve. We surface synthetic stage events at the
    // network boundaries (start -> read -> add -> done) plus real byte-transfer
    // progress when the server streams it, so the wizard's bar never looks
    // frozen during long scrapes/parses.
    async function _runSyncImport({ url, body, config = {}, onProgress = null, successMessage = '', errorPrefix = 'Import failed', labels = {} }) {
        const relay = _makeProgressRelay(onProgress, 'start');
        const stageAt = (fraction, stage, info) => {
            if (relay) relay({ stage, fraction, info });
        };

        stageAt(0.0, 'start', labels.start || 'Starting import…');
        try {
            const mergedConfig = { ...config };
            mergedConfig.responseType = mergedConfig.responseType || 'json';
            if (relay) {
                mergedConfig.onDownloadProgress = (e) => {
                    if (e.total) {
                        const frac = e.loaded / e.total;
                        // Reserve 0..0.4 for transfer; add/parse happen after.
                        if (frac < 1) {
                            stageAt(Math.min(0.4, frac * 0.4), 'read', labels.read || 'Fetching content…');
                        }
                    }
                };
            }

            const response = await apiClient.post(url, body, mergedConfig);

            // If the server already streamed progress events, replay them.
            const streamedEvents = response?.data?.progress_events;
            if (relay && Array.isArray(streamedEvents)) {
                for (const evt of streamedEvents) relay(evt);
            }

            stageAt(0.9, 'add', labels.add || 'Registering artefact…');
            if (response?.data?.artefacts !== undefined || response?.data?.artefact_id || response?.data?.skipped) {
                _handleArtefactAndDataZoneUpdate(response);
            }
            stageAt(1.0, 'done', labels.done || 'Import complete.');
            if (successMessage) uiStore.addNotification(successMessage, 'success');
            return response;
        } catch (error) {
            console.error(`${errorPrefix}:`, error);
            const detail = error?.response?.data?.detail || `${errorPrefix}.`;
            uiStore.addNotification(detail, 'error');
            stageAt(0.0, 'error', detail);
            throw error;
        }
    }

    async function importWikipediaArtefact(discussionId, query, onProgress = null) {
        if (!discussionId) return;
        return _runSyncImport({
            url: `/api/discussions/${discussionId}/artefacts/wikipedia`,
            body: { query },
            onProgress,
            successMessage: 'Wikipedia article imported and loaded.',
            errorPrefix: 'Failed to import Wikipedia article',
            labels: { read: 'Fetching Wikipedia article…', add: 'Adding to workspace…' },
        });
    }

    async function importGithubArtefact(discussionId, url, onProgress = null) {
        if (!discussionId) return;
        return _runSyncImport({
            url: `/api/discussions/${discussionId}/artefacts/github`,
            body: { url, auto_load: true },
            onProgress,
            successMessage: 'GitHub content imported and loaded.',
            errorPrefix: 'Failed to import GitHub content',
            labels: { read: 'Cloning GitHub content…', add: 'Adding to workspace…' },
        });
    }

    async function importStackOverflowArtefact(discussionId, url, onProgress = null) {
        if (!discussionId) return;
        return _runSyncImport({
            url: `/api/discussions/${discussionId}/artefacts/stackoverflow`,
            body: { url, auto_load: true },
            onProgress,
            successMessage: 'StackOverflow content imported and loaded.',
            errorPrefix: 'Failed to import StackOverflow content',
            labels: { read: 'Scraping StackOverflow answer…', add: 'Adding to workspace…' },
        });
    }

    async function importYoutubeTranscript(discussionId, videoUrl, language, onProgress = null) {
        if (!discussionId) return;
        const payload = { video_url: videoUrl };
        if (language) payload.language = language;
        return _runSyncImport({
            url: `/api/discussions/${discussionId}/artefacts/youtube`,
            body: payload,
            onProgress,
            successMessage: 'YouTube transcript imported and loaded.',
            errorPrefix: 'Failed to import YouTube transcript',
            labels: { read: 'Fetching transcript…', add: 'Storing transcript…' },
        });
    }
    
    async function loadAllArtefactsToDataZone(discussionId) {
        const response = await apiClient.post(`/api/discussions/${discussionId}/artefacts/load-all-to-context`);
        _handleArtefactAndDataZoneUpdate(response);
        uiStore.addNotification('All artefacts loaded to data zone.', 'success');
    }
    
    async function updateArtefactVisibility({ discussionId, artefactTitle, visibility, version = null }) {
        /**
         * Sets the strict multi-layered visibility level:
         * - FULL: Inject full contents (or metadata schema for databases)
         * - METADATA: Only inject column/size descriptors
         * - TREE_UNLOCKABLE: Invisible to context but shown in tree
         * - LOCKED: Excluded from active context and locked
         * - HIDDEN: Hidden from workspace tree entirely
         */
        const encodedTitle = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
        const response = await apiClient.put(
            `/api/discussions/${discussionId}/artefacts/${encodedTitle}/visibility`,
            null,
            { params: { visibility, version } }
        );

        // Refresh local files tracking
        await fetchArtefacts(discussionId);
        getActions().fetchContextStatus(discussionId);
        uiStore.addNotification(`Visibility updated to ${visibility}.`, 'success');
        return response.data;
    }

    async function loadArtefactToContext({ discussionId, artefactTitle, version }) {
        // Promotes the file to full context visibility
        return await updateArtefactVisibility({ discussionId, artefactTitle, visibility: 'FULL', version });
    }

    async function unloadArtefactFromContext({ discussionId, artefactTitle, version }) {
        // Demotes the file back to TREE_UNLOCKABLE
        return await updateArtefactVisibility({ discussionId, artefactTitle, visibility: 'TREE_UNLOCKABLE', version });
    }

    async function syncWorkspace({ discussionId }) {
        uiStore.addNotification('Scanning workspace directory...', 'info');
        try {
            const response = await apiClient.post(`/api/discussions/${discussionId}/artefacts/sync`);
            await fetchArtefacts(discussionId);
            uiStore.addNotification(
                `Sync complete. Added: ${response.data.new_artefacts}, Updated: ${response.data.updated_artefacts}`,
                'success'
            );
        } catch (e) {
            uiStore.addNotification('Failed to sync directory.', 'error');
        }
    }

    async function exportStandaloneArchive({ discussionId, artefactTitle }) {
        const encodedTitle = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
        uiStore.addNotification('Compiling historical archive...', 'info');
        try {
            const response = await apiClient.get(
                `/api/discussions/${discussionId}/artefacts/${encodedTitle}/export_archive`,
                { responseType: 'blob' }
            );
            const blob = new Blob([response.data], { type: 'application/octet-stream' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `${artefactTitle}.laa`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
            uiStore.addNotification('Standalone archive downloaded.', 'success');
        } catch (e) {
            uiStore.addNotification('Failed to export historical archive.', 'error');
        }
    }

    async function importStandaloneArchive({ discussionId, file, activate = true, onProgress = null }) {
        const formData = new FormData();
        formData.append('file', file);
        uiStore.addNotification('Ingesting archive history...', 'info');

        // Structured progress so a caller (import wizard) can render a live bar.
        const relay = _makeProgressRelay(onProgress, 'read');
        if (relay) relay({ stage: 'read', fraction: 0.0, info: `Uploading ${file.name}…` });

        try {
            await apiClient.post(
                `/api/discussions/${discussionId}/artefacts/import_archive`,
                formData,
                {
                    headers: { 'Content-Type': 'multipart/form-data' },
                    params: { activate },
                    onUploadProgress: relay
                        ? (e) => {
                            if (e.total) {
                                const frac = e.loaded / e.total;
                                relay({ stage: 'read', fraction: Math.min(0.4, frac * 0.4), info: `Uploading ${file.name}…` });
                            }
                        }
                        : undefined,
                }
            );
            if (relay) relay({ stage: 'add', fraction: 0.75, info: 'Restoring version history…' });
            await fetchArtefacts(discussionId);
            uiStore.addNotification('Archive imported successfully.', 'success');
            if (relay) relay({ stage: 'done', fraction: 1.0, info: 'Archive imported.' });
        } catch (e) {
            if (relay) relay({ stage: 'error', fraction: 0.0, info: e?.response?.data?.detail || 'Archive import failed' });
            uiStore.addNotification('Failed to import archive.', 'error');
        }
    }

    async function exportLinkedBundle({ discussionId, paths, includeVersions = false }) {
        uiStore.addNotification('Packaging workspace bundle...', 'info');
        try {
            const response = await apiClient.post(
                `/api/discussions/${discussionId}/artefacts/export_bundle`,
                { paths, include_versions: includeVersions },
                { responseType: 'blob' }
            );
            const blob = new Blob([response.data], { type: 'application/octet-stream' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'bundle.lab';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
            uiStore.addNotification('Linked bundle downloaded.', 'success');
        } catch (e) {
            uiStore.addNotification('Failed to export bundle.', 'error');
        }
    }

    async function importLinkedBundle({ discussionId, file, activate = true, onProgress = null }) {
        const formData = new FormData();
        formData.append('file', file);
        uiStore.addNotification('Ingesting linked bundle...', 'info');

        // Structured progress mirror: read -> add -> done, plus byte-level
        // upload progress mapped into the first 40% of the read stage.
        const relay = _makeProgressRelay(onProgress, 'read');
        if (relay) relay({ stage: 'read', fraction: 0.0, info: `Uploading ${file.name}…` });

        try {
            await apiClient.post(
                `/api/discussions/${discussionId}/artefacts/import_bundle`,
                formData,
                {
                    headers: { 'Content-Type': 'multipart/form-data' },
                    params: { activate },
                    onUploadProgress: relay
                        ? (e) => {
                            if (e.total) {
                                const frac = e.loaded / e.total;
                                relay({ stage: 'read', fraction: Math.min(0.4, frac * 0.4), info: `Uploading ${file.name}…` });
                            }
                        }
                        : undefined,
                }
            );
            if (relay) relay({ stage: 'add', fraction: 0.75, info: 'Registering bundled files…' });
            await fetchArtefacts(discussionId);
            uiStore.addNotification('Bundle ingested successfully.', 'success');
            if (relay) relay({ stage: 'done', fraction: 1.0, info: 'Bundle ingested.' });
        } catch (e) {
            if (relay) relay({ stage: 'error', fraction: 0.0, info: e?.response?.data?.detail || 'Bundle import failed' });
            uiStore.addNotification('Failed to import bundle.', 'error');
        }
    }

    async function loadArtefactToPrompt({ discussionId, artefactTitle, version }) {
        try {
            const artefact = await fetchArtefactContent({ discussionId, artefactTitle, version });
            if (artefact && artefact.content) {
                promptLoadedArtefacts.value.add(artefact.title);
                emit('artefact:load-to-prompt', artefact.content);
                uiStore.addNotification(`Artefact "${artefact.title}" content sent to prompt.`, 'success');
            } else {
                uiStore.addNotification(`Could not load content for artefact "${artefactTitle}".`, 'error');
            }
        } catch (error) {
            // Error handled globally
        }
    }

    async function unloadArtefactFromPrompt(artefactTitle) {
        if (promptLoadedArtefacts.value.has(artefactTitle)) {
            promptLoadedArtefacts.value.delete(artefactTitle);
            emit('artefact:unload-from-prompt');
            uiStore.addNotification(`Artefact "${artefactTitle}" unloaded from prompt.`, 'info');
        }
    }

    async function createDiscussionWithArtefacts({ sourceDiscussionId, artefactTitles, title = null }) {
        if (!sourceDiscussionId || !artefactTitles || artefactTitles.length === 0) return;
        uiStore.addNotification(`Creating new chat with ${artefactTitles.length} document(s)...`, 'info');
        try {
            const response = await apiClient.post(
                `/api/discussions/${sourceDiscussionId}/artefacts/create-discussion-with-artefacts`,
                { artefact_titles: artefactTitles, title }
            );

            const newDiscId = response.data.discussion_id;
            if (typeof getActions().loadDiscussions === 'function') {
                await getActions().loadDiscussions();
            }
            if (typeof getActions().selectDiscussion === 'function') {
                await getActions().selectDiscussion(newDiscId);
            }

            uiStore.addNotification('New conversation ready with active documents!', 'success');
            return response.data;
        } catch (error) {
            console.error("Failed to create discussion with artefacts:", error);
            uiStore.addNotification('Failed to create new conversation with selected documents.', 'error');
        }
    }

    async function createDiscussionWithArtefactVersion({ discussionId, artefactTitle, version }) {
        uiStore.addNotification('Creating new chat with this document...', 'info');
        try {
            const response = await apiClient.post(
                `/api/discussions/${discussionId}/artefacts/${encodeURIComponent(artefactTitle)}/create_discussion_with_version`,
                null,
                { params: { version } }
            );

            const newDiscussion = response.data;
            // Use the core select action to jump to the new chat
            await getActions().selectDiscussion(newDiscussion.id);

            // Open the new discussion and ensure the workspace follows
            uiStore.activeSplitArtefactTitle = artefactTitle;
            uiStore.dataZoneTab = 'workspace';

            uiStore.addNotification(`New discussion started with '${artefactTitle}'`, 'success');
            return newDiscussion;
        } catch (error) {
            console.error("Failed to create discussion with artefact:", error);
            uiStore.addNotification('Failed to create new discussion.', 'error');
        }
    }

    async function revertArtefact({ discussionId, artefactTitle, version }) {
        try {
            await apiClient.post(`/api/discussions/${discussionId}/artefacts/revert`, {
                title: artefactTitle,
                version: version
            });
            await fetchArtefacts(discussionId);
            uiStore.addNotification(`Reverted to version ${version}`, 'success');
        } catch (e) {
            uiStore.addNotification('Revert failed.', 'error');
        }
    }

    async function fetchArtefactHistory(discussionId, artefactTitle) {
        const encoded = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
        const response = await apiClient.get(`/api/discussions/${discussionId}/artefacts/${encoded}/history`);
        return response.data;
    }

    async function squashArtefactVersions({ discussionId, artefactTitle, params }) {
        const encoded = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
        const response = await apiClient.post(`/api/discussions/${discussionId}/artefacts/${encoded}/squash`, params);
        await fetchArtefacts(discussionId);
        uiStore.addNotification(`History squashed. Reclaimed space.`, 'success');
        return response.data;
    }

    async function deleteArtefactVersion({ discussionId, artefactTitle, version }) {
        const encoded = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
        await apiClient.delete(`/api/discussions/${discussionId}/artefacts/${encoded}/version/${version}`);
        await fetchArtefacts(discussionId);
        uiStore.addNotification(`Version ${version} deleted.`, 'success');
    }

    async function fetchArtefactLog(discussionId, artefactTitle) {
        const encoded = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
        const response = await apiClient.get(`/api/discussions/${discussionId}/artefacts/${encoded}/log`);
        return response.data;
    }

    async function revertArtefactToTag({ discussionId, artefactTitle, tag }) {
        const encoded = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
        const response = await apiClient.post(`/api/discussions/${discussionId}/artefacts/${encoded}/revert-to-tag`, { tag });
        await fetchArtefacts(discussionId);
        uiStore.addNotification(`Reverted to tag '${tag}'`, 'success');
        return response.data;
    }

    async function exportArtefactBundle({ discussionId, artefactTitle }) {
        const encoded = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
        const response = await apiClient.get(`/api/discussions/${discussionId}/artefacts/${encoded}/bundle`);
        const blob = new Blob([JSON.stringify(response.data, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${artefactTitle.replace(/\s/g, '_')}_bundle.json`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        uiStore.addNotification('Bundle exported successfully.', 'success');
    }

    async function importArtefactBundle({ discussionId, bundle, activate = true }) {
        const response = await apiClient.post(`/api/discussions/${discussionId}/artefacts/bundle`, { bundle, activate });
        await fetchArtefacts(discussionId);
        uiStore.addNotification('Bundle imported successfully.', 'success');
        return response.data;
    }

    // NEW: Functions to bridge global notes/skills to the versioned artefact system
    async function addNoteAsArtefact(note) {
        if (!currentDiscussionId.value) return;
        try {
            // Explicitly force 'note' type and 'active' status
            const response = await apiClient.post(
                `/api/discussions/${currentDiscussionId.value}/artefacts/manual`, 
                { 
                    title: note.title, 
                    content: note.content, 
                    images_b64: [],
                    type: 'note' 
                },
                { 
                    params: { 
                        artefact_type: 'note', 
                        auto_load: 'true' 
                    } 
                }
            );
            
            // Refresh local state
            await fetchArtefacts(currentDiscussionId.value);
            await getActions().fetchContextStatus(currentDiscussionId.value);
            
            // Switch Workspace focus to the newly added note
            uiStore.activeSplitArtefactTitle = note.title;
            uiStore.addNotification(`Note added to discussion.`, 'success');
        } catch (e) { 
            console.error("Failed to add note as artefact:", e); 
        }
    }

    async function addSkillAsArtefact(skill) {
        if (!currentDiscussionId.value) return;
        try {
            // CRITICAL FIX: Explicitly set type to 'skill' and auto_load to 'true'
            const response = await apiClient.post(
                `/api/discussions/${currentDiscussionId.value}/artefacts/manual`, 
                { title: skill.name, content: skill.content, images_b64: [] },
                { params: { artefact_type: 'skill', auto_load: 'true' } }
            );
            
            await fetchArtefacts(currentDiscussionId.value);
            await getActions().fetchContextStatus(currentDiscussionId.value);
            
            uiStore.activeSplitArtefactTitle = skill.name;
            uiStore.addNotification(`Skill '${skill.name}' active in workspace.`, 'success');
        } catch (e) { console.error(e); }
    }

    async function importSourceToArtefacts(source) {
        if (!currentDiscussionId.value) return;

        const title = source.title || "Imported Source";
        const pathOrUrl = source.source || "";

        try {
            if (pathOrUrl.startsWith('http')) {
                // External Web Source: Use the scraping background task
                await importArtefactFromUrl(currentDiscussionId.value, pathOrUrl, 0, false);
                uiStore.addNotification(`Initiated import for: ${title}`, 'info');
            } else {
                // Internal/Snippet Source: Create a manual artefact from the content
                const response = await apiClient.post(`/api/discussions/${currentDiscussionId.value}/artefacts/manual`, 
                    { 
                        title: title.endsWith('.md') ? title : `${title}.md`, 
                        content: source.content || "", 
                        images_b64: [] 
                    },
                    { params: { artefact_type: 'document', auto_load: true } }
                );
                _handleArtefactAndDataZoneUpdate(response);

                uiStore.activeSplitArtefactTitle = title;
                uiStore.addNotification(`Source '${title}' saved to workspace.`, 'success');
            }

            // Ensure the side panel is open to show the new artefact
            if (!uiStore.isDataZoneVisible) {
                uiStore.isDataZoneVisible = true;
            }
        } catch (e) {
            console.error("Failed to import source:", e);
            uiStore.addNotification("Failed to import source to artefacts.", "error");
        }
    }

    function _generateImageArtefactId() {
        return (crypto.randomUUID) ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    }

    function _toPngTitle(title) {
        const uuid = _generateImageArtefactId();
        let artefactTitle = (title || `image_${uuid}`).trim();
        // Strip any existing image extension, then force .png so the artefact is
        // recognized as an actual image file by the workspace/split view.
        artefactTitle = artefactTitle.replace(/\.(png|jpe?g|webp|gif|bmp|tiff?)$/i, '');
        return `${artefactTitle}.png`;
    }

    async function _blobToPngBase64(blob) {
        // Normalize non-PNG sources (jpeg/webp/...) to true PNG bytes so the
        // .png extension always matches the actual content.
        let pngBlob = blob;
        if (blob.type && blob.type !== 'image/png') {
            try {
                const bitmap = await createImageBitmap(blob);
                const canvas = document.createElement('canvas');
                canvas.width = bitmap.width;
                canvas.height = bitmap.height;
                canvas.getContext('2d').drawImage(bitmap, 0, 0);
                const reEncoded = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
                bitmap.close?.();
                if (reEncoded) pngBlob = reEncoded;
            } catch (e) {
                // Fall back to the original bytes; the .png title still applies.
                console.warn('PNG re-encoding failed, using original bytes:', e);
            }
        }

        return await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onloadend = () => resolve(String(reader.result).split(',')[1] || '');
            reader.onerror = () => reject(new Error('Failed to read image data'));
            reader.readAsDataURL(pngBlob);
        });
    }

    async function createArtefactFromImage({ discussionId, title, imageUrl }) {
        if (!discussionId || !imageUrl) {
            uiStore.addNotification('Cannot transform image: missing discussion or image source.', 'error');
            throw new Error('Missing discussionId or imageUrl');
        }

        try {
            // 1. Fetch the image bytes (blob: URLs from local previews, or authenticated API URLs)
            const response = await fetch(imageUrl);
            if (!response.ok) throw new Error(`Failed to fetch image (${response.status})`);
            const blob = await response.blob();

            // 2. Normalize to PNG and convert to base64 (manual artefact contract: images_b64)
            const imageB64 = await _blobToPngBase64(blob);

            // 3. Create the artefact with a .png title so it is treated as a real image
            const artefactTitle = _toPngTitle(title);
            await apiClient.post(
                `/api/discussions/${discussionId}/artefacts/manual`,
                { title: artefactTitle, content: '', images_b64: [imageB64] },
                { params: { artefact_type: 'image', auto_load: 'true' } }
            );

            // 4. Refresh artefact list so it appears in the workspace / split view
            await fetchArtefacts(discussionId);
            getActions().fetchContextStatus(discussionId);

            uiStore.activeSplitArtefactTitle = artefactTitle;
            uiStore.addNotification(`Image transformed into artefact '${artefactTitle}'.`, 'success');
            return { title: artefactTitle, filename: artefactTitle };
        } catch (error) {
            console.error('Failed to create artefact from image:', error);
            uiStore.addNotification(error.response?.data?.detail || 'Failed to transform image into artefact.', 'error');
            throw error;
        }
    }

    async function deleteArtefactImage({ discussionId, artefactTitle, imageIndex }) {
        try {
            await apiClient.delete(`/api/discussions/${discussionId}/artefacts/${encodeURIComponent(artefactTitle)}/images/${imageIndex}`);

            // Re-fetch the artefacts list
            await fetchArtefacts(discussionId);

            // Re-fetch the data zones (this updates the document view text)
            await getActions().fetchDataZones(discussionId);

            // Force re-fetch of the context status
            getActions().fetchContextStatus(discussionId);

            uiStore.addNotification('Image removed from workspace.', 'success');
        } catch (error) {
            console.error("Failed to delete artefact image:", error);
            uiStore.addNotification('Failed to remove image.', 'error');
        }
    }

    async function importArtefactFromSource({ targetDiscussionId, sourceDiscussionId, artefactTitle }) {
        try {
            const response = await apiClient.post(`/api/discussions/${targetDiscussionId}/artefacts/import-from-source`, null, {
                params: {
                    source_discussion_id: sourceDiscussionId,
                    artefact_title: artefactTitle
                }
            });
            _handleArtefactAndDataZoneUpdate(response);
            uiStore.addNotification(`Artefact '${artefactTitle}' imported to current discussion.`, 'success');
        } catch (error) {
            console.error("Import from source failed:", error);
            uiStore.addNotification("Failed to import artefact.", "error");
        }
    }

    async function shareArtefact(discussionId, artefactTitle, targetUsername, permissionLevel = 'interact') {
        try {
            await apiClient.post(`/api/discussions/${discussionId}/artefacts/${encodeURIComponent(artefactTitle)}/share`, {
                target_username: targetUsername,
                permission_level: permissionLevel
            });
            uiStore.addNotification(`Artefact shared with ${targetUsername} (${permissionLevel === 'interact' ? 'Can Edit' : 'View Only'})`, 'success');
            if (discussionId && discussionId !== 'saved') {
                await fetchArtefacts(discussionId);
            }
            await fetchAllUserArtefacts();
        } catch (error) {
            uiStore.addNotification(error.response?.data?.detail || 'Failed to share artefact', 'error');
        }
    }

    async function unshareArtefact(discussionId, artefactTitle, targetUserId) {
        try {
            const encoded = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
            await apiClient.delete(`/api/discussions/${discussionId}/artefacts/${encoded}/share/${targetUserId}`);
            uiStore.addNotification('Sharing revoked.', 'success');
            await fetchAllUserArtefacts();
        } catch (error) {
            uiStore.addNotification('Failed to revoke sharing.', 'error');
        }
    }

    async function shareArtefactWithGroup(discussionId, artefactTitle, groupId, permissionLevel = 'interact') {
        try {
            const encoded = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
            await apiClient.post(`/api/discussions/${discussionId}/artefacts/${encoded}/share-group`, {
                group_id: groupId,
                permission_level: permissionLevel
            });
            uiStore.addNotification('Shared with group successfully.', 'success');
            await fetchAllUserArtefacts();
        } catch (error) {
            uiStore.addNotification('Failed to share with group.', 'error');
        }
    }

    async function unshareArtefactFromGroup(discussionId, artefactTitle, groupId) {
        try {
            const encoded = encodeURIComponent(artefactTitle).replace(/\./g, '%2E').replace(/%/g, '%25');
            await apiClient.post(`/api/discussions/${discussionId}/artefacts/${encoded}/unshare-group`, {
                group_id: groupId
            });
            uiStore.addNotification('Access revoked for group.', 'success');
            await fetchAllUserArtefacts();
        } catch (error) {
            uiStore.addNotification('Failed to revoke group access.', 'error');
        }
    }

    return {
        createDiscussionWithArtefacts,
        saveRawArtefactToLibrary,
        saveArtefactToLibrary,
        shareArtefact,
        unshareArtefact,
        shareArtefactWithGroup,
        unshareArtefactFromGroup,
        importArtefactFromSource,
        createDiscussionWithArtefactVersion,
        revertArtefact,
        renameArtefact,
        fetchArtefacts,
        fetchAllUserArtefacts,
        addArtefact,
        sendArtefactToDataStore,
        batchSendArtefactsToDataStore,
        createDataStoreFromArtefacts,
        createManualArtefact,
        updateArtefact,
        deleteArtefact,
        fetchArtefactContent,
        exportContextAsArtefact,
        importArtefactFromUrl,
        loadAllArtefactsToDataZone,
        loadArtefactToContext,
        unloadArtefactFromContext,
        updateArtefactVisibility,
        loadArtefactToPrompt,
        unloadArtefactFromPrompt,
        addNoteAsArtefact,
        addSkillAsArtefact,
        importWikipediaArtefact,
        importGithubArtefact,
        importStackOverflowArtefact,
        importYoutubeTranscript,
        importSourceToArtefacts,
        createArtefactFromImage,
        deleteArtefactImage,
        // --- Added Version Management Exports ---
        fetchArtefactHistory,
        squashArtefactVersions,
        deleteArtefactVersion,
        fetchArtefactLog,
        revertArtefactToTag,
        exportArtefactBundle,
        importArtefactBundle,
        // --- Linked Bundle (.lab) export/import ---
        exportLinkedBundle,
        importLinkedBundle
    };
}

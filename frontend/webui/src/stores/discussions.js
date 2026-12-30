import { defineStore, storeToRefs } from 'pinia';
import { ref, computed, watch } from 'vue';
import apiClient from '../services/api'; 
import { useUiStore } from './ui';
import { useAuthStore } from './auth';
import { useDataStore } from './data';
import { useTasksStore } from './tasks';
import { useAppsStore } from './apps';
import useEventBus from '../services/eventBus';

// Import Composables
import { useDiscussionCore } from './composables/useDiscussionCore';
import { useDiscussionArtefacts } from './composables/useDiscussionArtefacts';
import { useDiscussionDataZones } from './composables/useDiscussionDataZones';
import { useDiscussionExports } from './composables/useDiscussionExports';
import { useDiscussionGeneration } from './composables/useDiscussionGeneration';
import { useDiscussionGroups } from './composables/useDiscussionGroups';
import { useDiscussionMessages } from './composables/useDiscussionMessages';
import { useDiscussionSharing } from './composables/useDiscussionSharing';

export const useDiscussionsStore = defineStore('discussions', () => {
    // --- STORES ---
    const uiStore = useUiStore();
    const authStore = useAuthStore();
    const dataStore = useDataStore();
    const tasksStore = useTasksStore();

    const { user } = storeToRefs(authStore);
    const { on, off, emit } = useEventBus();

    // --- STATE REFS ---
    const discussions = ref({});
    const discussionGroups = ref([]);
    const starredArtefacts = ref([]);

    try {
        const stored = localStorage.getItem('starredArtefacts');
        if (stored) {
            const parsed = JSON.parse(stored);
            if (Array.isArray(parsed)) {
                starredArtefacts.value = parsed;
            }
        }
    } catch (e) {
        console.error("Failed to parse starredArtefacts:", e);
    }

    const sharedWithMe = ref([]);
    const isLoadingDiscussions = ref(false);
    const currentDiscussionId = ref(null);
    const currentGroupId = ref(null);
    const messages = ref([]);
    const isLoadingMessages = ref(false);
    const generationInProgress = ref(false);
    const generationState = ref({ status: 'idle', details: '' });
    const titleGenerationInProgressId = ref(null);
    const activeDiscussionContextStatus = ref(null);
    const activeAiTasks = ref({});
    const activeDiscussionArtefacts = ref([]);
    const allUserArtefacts = ref([]);
    const isLoadingArtefacts = ref(false);
    const liveDataZoneTokens = ref({ discussion: 0, user: 0, personality: 0, memory: 0 });
    const promptInsertionText = ref('');
    const promptLoadedArtefacts = ref(new Set());
    const attachedSkills = ref([]);
    const activeUpdatingArtefacts = ref(new Set());
    const liveArtefactBuffers = ref({});
    const liveArtefactMeta = ref({});
    const activeDiscussionParticipants = ref({});
    const ttsState = ref({});
    const currentPlayingAudio = ref({ messageId: null, audio: null });
    const imageGenerationSystemPrompt = ref('');

    function _clearActiveAiTask(discussionId) {
        if (activeAiTasks.value[discussionId]) {
            const newActiveTasks = { ...activeAiTasks.value };
            delete newActiveTasks[discussionId];
            activeAiTasks.value = newActiveTasks;
        }
    }

    function toggleStarArtefact(title) {
        const current = [...starredArtefacts.value];
        const idx = current.indexOf(title);
        if (idx > -1) {
            current.splice(idx, 1);
        } else {
            current.push(title);
        }
        starredArtefacts.value = current;
        localStorage.setItem('starredArtefacts', JSON.stringify(starredArtefacts.value));
    }

    // --- ACTIONS INITIALIZATION (CRITICAL: Defined BEFORE computeds and watchers) ---
    const _actions = {};
    const getActions = () => _actions;

    // --- COMPUTEDS ---
    const activeDiscussion = computed(() => {
        if (!currentDiscussionId.value) return null;
        const existing = discussions.value[currentDiscussionId.value];
        if (existing) {
            return existing;
        }
        const shared = sharedWithMe.value.find(d => d.id === currentDiscussionId.value);
        if (shared) return shared;

        // Fallback stub: preserve hydrated metadata so UI never loses selections
        return {
            id: currentDiscussionId.value,
            title: 'Discussion',
            created_at: new Date().toISOString(),
            last_activity_at: new Date().toISOString(),
            rag_datastore_ids: existing?.rag_datastore_ids ?? [],
            active_tools: existing?.active_tools ?? []
        };
    });

    const activePersonality = computed(() => {
        // Prefer the shared handbag preference written by the selection
        // handlers (GlobalHeader / DiscussionList) and hydrated on bootstrap.
        const resolved = dataStore.activePersonalityResolved;
        if (resolved) return resolved;
        // Legacy fallback: numeric `active_personality_id` on the user row.
        const personalityId = authStore.user?.active_personality_id;
        if (!personalityId) return null;
        return dataStore.getPersonalityById(personalityId) || null;
    });

    const loadedContextItems = computed(() => {
        if (!Array.isArray(activeDiscussionArtefacts.value)) return [];
        return activeDiscussionArtefacts.value.filter(art => 
            art.is_loaded && (art.artefact_type === 'note' || art.artefact_type === 'skill')
        );
    });
    
    const sortedDiscussions = computed(() => Object.values(discussions.value).sort((a, b) => new Date(b.last_activity_at || b.created_at) - new Date(a.last_activity_at || a.created_at)));
    const activeMessages = computed(() => messages.value);
    const dataZonesTokensFromContext = computed(() => activeDiscussionContextStatus.value?.zones?.system_context?.breakdown?.discussion_data_zone?.tokens || 0);
    const activeDiscussionContainsCode = computed(() => activeMessages.value.some(msg => msg.content && msg.content.includes('```')));
    
    const uniqueAttachedArtefacts = computed(() => {
        const list = activeDiscussionArtefacts.value;
        if (!list || !Array.isArray(list)) return [];
        
        const groups = {};
        list.forEach(art => {
            if (!groups[art.title] || art.version > groups[art.title].version) {
                groups[art.title] = { ...art };
            }
        });
        
        return Object.values(groups).sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at));
    });

    const currentModelVisionSupport = computed(() => {
        const modelId = authStore.user?.lollms_model_name;
        if (!modelId) return true;
        const modelInfo = Array.isArray(dataStore.availableLollmsModels) ? dataStore.availableLollmsModels.find(m => m.id === modelId) : null;
        return modelInfo?.alias?.has_vision ?? true;
    });

    async function removeContextItem(itemTitle, itemType) {
        if (!activeDiscussion.value) return;
        if (typeof getActions().unloadArtefactFromContext === 'function') {
            await getActions().unloadArtefactFromContext({
                discussionId: activeDiscussion.value.id,
                artefactTitle: itemTitle
            });
        }
    }

    const discussionGroupsTree = computed(() => {
        const sortMode = authStore.user?.discussion_sorting_mode || 'date';
        const sortOrder = authStore.user?.discussion_sorting_order || 'desc';
        const isAsc = sortOrder === 'asc';

        const groups = JSON.parse(JSON.stringify(discussionGroups.value));
        const allDiscussions = Object.values(discussions.value);

        const starred = allDiscussions.filter(d => d.is_starred);
        const nonStarredDiscussions = allDiscussions.filter(d => !d.is_starred);

        const sortDiscussionsFn = (a, b) => {
            let res = 0;
            if (sortMode === 'alpha') res = a.title.localeCompare(b.title);
            else if (sortMode === 'activity') {
                const timeA = new Date(a.last_activity_at || a.created_at).getTime();
                const timeB = new Date(b.last_activity_at || b.created_at).getTime();
                res = timeA - timeB;
            } else {
                res = new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
            }
            return isAsc ? res : -res;
        };

        const getGroupSortValue = (group) => {
            if (sortMode === 'alpha') return group.name;

            let bestTime = new Date(group.created_at).getTime();

            const checkItem = (d) => {
                const t = new Date(sortMode === 'activity' ? (d.last_activity_at || d.created_at) : d.created_at).getTime();
                if (t > bestTime) bestTime = t;
            };

            group.discussions?.forEach(checkItem);
            group.children?.forEach(c => {
                const childTime = getGroupSortValue(c);
                if (typeof childTime === 'number' && childTime > bestTime) bestTime = childTime;
            });
            return bestTime;
        };

        const sortGroupsFn = (a, b) => {
            let res = 0;
            if (sortMode === 'alpha') res = a.name.localeCompare(b.name);
            else res = getGroupSortValue(a) - getGroupSortValue(b);
            return isAsc ? res : -res;
        };

        const groupsMap = new Map(groups.map(g => [g.id, { ...g, children: [], discussions: [] }]));

        nonStarredDiscussions.forEach(d => {
            if (d.group_id && groupsMap.has(d.group_id)) {
                groupsMap.get(d.group_id).discussions.push(d);
            }
        });

        const tree = [];
        for (const group of groupsMap.values()) {
            group.discussions.sort(sortDiscussionsFn);
            if (group.parent_id && groupsMap.has(group.parent_id)) {
                groupsMap.get(group.parent_id).children.push(group);
            } else {
                tree.push(group);
            }
        }

        for (const group of groupsMap.values()) {
            group.children.sort(sortGroupsFn);
        }

        const sortedTree = tree.sort(sortGroupsFn);
        const ungrouped = nonStarredDiscussions.filter(d => !d.group_id).sort(sortDiscussionsFn);
        const sortedStarred = starred.sort(sortDiscussionsFn);

        return {
            starred: sortedStarred,
            groups: sortedTree,
            ungrouped
        };
    });

    // --- COMPOSE ACTIONS ---
    const composableState = {
        discussions, discussionGroups, sharedWithMe, isLoadingDiscussions, currentDiscussionId, currentGroupId, messages,
        isLoadingMessages, 
        generationInProgress, titleGenerationInProgressId, activeDiscussionContextStatus, activeAiTasks,
        activeDiscussionArtefacts, allUserArtefacts, isLoadingArtefacts, liveDataZoneTokens, promptInsertionText,
        promptLoadedArtefacts, attachedSkills, activeUpdatingArtefacts, liveArtefactBuffers, liveArtefactMeta,
        _clearActiveAiTask, activeDiscussion, activePersonality, emit,
        activeDiscussionParticipants, generationState, imageGenerationSystemPrompt,
        currentModelVisionSupport
    };
    const composableStores = { 
        get uiStore() { return useUiStore(); }, 
        get authStore() { return useAuthStore(); }, 
        get dataStore() { return useDataStore(); }, 
        get tasksStore() { return useTasksStore(); } 
    };

    Object.assign(_actions, useDiscussionCore(composableState, composableStores, getActions));
    Object.assign(_actions, useDiscussionArtefacts(composableState, composableStores, getActions));
    Object.assign(_actions, useDiscussionDataZones(composableState, composableStores, getActions));
    Object.assign(_actions, useDiscussionExports(composableState, composableStores, getActions));
    Object.assign(_actions, useDiscussionGeneration(composableState, composableStores, getActions));
    Object.assign(_actions, useDiscussionGroups(composableState, composableStores, getActions));
    Object.assign(_actions, useDiscussionMessages(composableState, composableStores, getActions));
    Object.assign(_actions, useDiscussionSharing(composableState, composableStores, getActions));
    
    _actions.removeContextItem = removeContextItem;

    const originalCreateNewDiscussion = _actions.createNewDiscussion;
    if (originalCreateNewDiscussion) {
        _actions.createNewDiscussion = async function(...args) {
            uiStore.isDataZoneVisible = false;
            uiStore.activeSplitArtefactTitle = null;
            uiStore.dataZoneTab = 'context';
            return await originalCreateNewDiscussion.apply(this, args);
        };
    }

    // --- HELPER METHODS ---

    /**
     * Encode a path segment exactly once. Some callers already carry a
     * percent-encoded title (from an earlier round-trip whose X-Artefact-Title
     * header was itself encoded); re-encoding produced URLs like
     * ``VALUES%252Emd``. Decoding a bounded number of times before encoding
     * makes the operation idempotent without encouraging further encoding.
     */
    function encodePathSegment(rawValue) {
        let value = String(rawValue ?? '');
        // Peel up to two layers of percent-encoding defensively.
        for (let i = 0; i < 2; i += 1) {
            if (/%[0-9A-Fa-f]{2}/.test(value)) {
                try {
                    value = decodeURIComponent(value);
                } catch (_e) {
                    break;
                }
            } else {
                break;
            }
        }
        return encodeURIComponent(value);
    }

    /**
     * The whole discussion as Markdown.
     *
     * Rendering copies what the panel happens to show (collapsed tags, truncated
     * previews); the server-side exporter walks the actual active branch instead,
     * so what lands on the clipboard is what the conversation really contains.
     */
    async function fetchDiscussionMarkdown(discussionId) {
        const id = discussionId || currentDiscussionId.value;
        if (!id) return '';
        const { data } = await apiClient.get(`/api/discussions/${id}/export_markdown`);
        return data?.markdown || '';
    }

    /**
     * Delete every message in the discussion, keeping the discussion itself.
     *
     * Used by the Apps companion's "Clear" action: clearing the chat must never
     * touch the app's artefacts, which is why the backend route is owner-only
     * and only prunes messages.
     */
    async function clearDiscussion(discussionId = null) {
        const id = discussionId || currentDiscussionId.value;
        if (!id) return null;
        const { data } = await apiClient.post(`/api/discussions/${id}/messages/clear`);
        // The server pruned the messages, so drop them locally too. Reloading the
        // discussion here would re-enter selectDiscussion (which stops generation
        // and resets the workspace) just to end up with the same empty list.
        messages.value = [];
        generationState.value = { status: 'idle', details: '' };
        return data;
    }

    async function generateTTSRaw(text) {
        const response = await apiClient.post('/api/discussions/generate_tts', 
            { text },
            { responseType: 'blob' }
        );
        return new Blob([response.data], { type: 'audio/wav' });
    }

    async function generateTTSForMessage(messageId, language = null) {
        if (!currentDiscussionId.value) return;
        try {
            const formData = new FormData();
            if (language) formData.append('language', language);
            const response = await apiClient.post(
                `/api/discussions/${currentDiscussionId.value}/messages/${messageId}/generate_audio`,
                formData,
                { headers: { 'Content-Type': 'multipart/form-data' } }
            );
            const task = response.data;
            tasksStore.addTask(task);

            const msg = messages.value.find(m => m.id === messageId);
            if (msg) {
                msg.isGeneratingAudio = true;
                msg.audioTaskId = task.id;
                // A language override re-synthesizes: drop the previous URL so
                // the player shows the "Synthesizing..." state again and picks
                // up the new audio when the task completes.
                if (language && msg.metadata?.audio_url) {
                    delete msg.metadata.audio_url;
                }
            }
            uiStore.addNotification('Voice synthesis started in background...', 'info');
        } catch (error) {
            uiStore.addNotification('Failed to start speech generation.', 'error');
        }
    }

    async function transcribeAudio(audioBlob, language = null) {
        const formData = new FormData();
        // The recorder produces a webm (or ogg/m4a) blob: preserve the real
        // extension so the server-side normaliser can transcode it instead of
        // mis-labelling a webm stream as a WAV file.
        const mime = String(audioBlob?.type || '');
        const ext = mime.includes('webm') ? 'webm'
            : mime.includes('ogg') ? 'ogg'
            : mime.includes('mp4') ? 'm4a'
            : mime.includes('mpeg') ? 'mp3'
            : 'wav';
        formData.append('file', audioBlob, `recording.${ext}`);
        if (language) formData.append('language', language);
        try {
            const response = await apiClient.post('/api/discussions/stt', formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            return (response.data?.text || '').trim();
        } catch (error) {
            // Surface the real backend reason (e.g. STT binding missing) instead
            // of a generic message so the user knows what to fix.
            const detail = error?.response?.data?.detail
                || error?.message
                || 'Speech-to-text transcription failed.';
            uiStore.addNotification(`Speech-to-text transcription failed: ${detail}`, 'error');
            console.error('STT Error:', error);
            return null;
        }
    }
    
    async function transcribeAudioDiarized(audioBlob, voiceSamples = [], language = null) {
        const formData = new FormData();
        formData.append('file', audioBlob, 'meeting_recording.wav');
        for (const sample of voiceSamples) {
            formData.append('voice_samples', sample, sample.name || 'sample.wav');
        }
        if (language) formData.append('language', language);
        try {
            const response = await apiClient.post('/api/discussions/stt/diarize', formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            const data = response.data || {};
            return {
                text: data.text || '',
                segments: Array.isArray(data.segments) ? data.segments : [],
            };
        } catch (error) {
            uiStore.addNotification('Diarized transcription failed.', 'error');
            console.error('STT Diarization Error:', error);
            return { text: '', segments: [] };
        }
    }

    async function transcribeTimestamped(audioBlob, language = null) {
        const formData = new FormData();
        formData.append('file', audioBlob, 'visualizer_audio.wav');
        if (language) formData.append('language', language);
        try {
            const response = await apiClient.post('/api/discussions/stt/timestamps', formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            const data = response.data || {};
            return {
                text: data.text || '',
                segments: Array.isArray(data.segments) ? data.segments : [],
            };
        } catch (error) {
            uiStore.addNotification('Timestamped transcription failed.', 'error');
            console.error('STT Timestamped Error:', error);
            return { text: '', segments: [] };
        }
    }

    function playAudio(messageId, audioElement) {
        if (currentPlayingAudio.value.audio && currentPlayingAudio.value.audio !== audioElement) {
            currentPlayingAudio.value.audio.pause();
        }
        currentPlayingAudio.value = { messageId, audio: audioElement };
    }
    
    function onAudioPausedOrEnded(messageId) {
        if (currentPlayingAudio.value.messageId === messageId) {
            currentPlayingAudio.value = { messageId: null, audio: null };
        }
    }
    
    function stopCurrentAudio() {
        if (currentPlayingAudio.value.audio) {
            currentPlayingAudio.value.audio.pause();
            currentPlayingAudio.value = { messageId: null, audio: null };
        }
    }

    function handleDiscussionImagesUpdated(data) {
        if (activeDiscussion.value && activeDiscussion.value.id === data.discussion_id) {
            activeDiscussion.value.discussion_images = data.discussion_images;
            activeDiscussion.value.active_discussion_images = data.active_discussion_images;
            uiStore.addNotification('Image generation complete!', 'success');
        }
    }

    function handleDataZoneSynced(data) {
        if (!data || data.discussion_id !== currentDiscussionId.value) return;

        const discussion = discussions.value[data.discussion_id];
        if (discussion) {
            discussions.value[data.discussion_id] = {
                ...discussion,
                discussion_data_zone: data.discussion_data_zone ?? discussion.discussion_data_zone,
                discussion_images: Array.isArray(data.discussion_images) ? data.discussion_images : discussion.discussion_images,
                active_discussion_images: Array.isArray(data.active_discussion_images) ? data.active_discussion_images : discussion.active_discussion_images
            };
        }

        if (Array.isArray(data.artefacts)) {
            activeDiscussionArtefacts.value = data.artefacts;
        }

        if (typeof getActions().fetchContextStatus === 'function') {
            getActions().fetchContextStatus(data.discussion_id);
        }
        if (data.synced_artefacts && data.synced_artefacts.length > 0) {
            uiStore.addNotification(`Synced ${data.synced_artefacts.length} artefact(s) to workspace.`, 'success');
        }
    }

    async function toggleDiscussionImage(imageIndex) {
        if (!currentDiscussionId.value) return;
        try {
            const response = await apiClient.put(`/api/discussions/${currentDiscussionId.value}/images/${imageIndex}/toggle`);
            if (activeDiscussion.value) {
                activeDiscussion.value.discussion_images = response.data.discussion_images;
                activeDiscussion.value.active_discussion_images = response.data.active_discussion_images;
            }
            if (typeof getActions().fetchContextStatus === 'function') {
                await getActions().fetchContextStatus(currentDiscussionId.value);
            }
        } catch (error) {
            uiStore.addNotification('Failed to toggle image status.', 'error');
        }
    }

    async function triggerTagGeneration({ messageId, tagContent, tagType, rawTag }) {
        if (!currentDiscussionId.value) return;

        let width = 1024;
        let height = 1024;
        let num_images = 1;
        
        if (rawTag && typeof rawTag === 'string') {
            const wMatch = rawTag.match(/width="(\d+)"/);
            const hMatch = rawTag.match(/height="(\d+)"/);
            const nMatch = rawTag.match(/n="(\d+)"/);
            if (wMatch) width = parseInt(wMatch[1]);
            if (hMatch) height = parseInt(hMatch[1]);
            if (nMatch) num_images = parseInt(nMatch[1]);
        }

        const formData = new FormData();
        formData.append('tag_content', tagContent);
        formData.append('tag_type', tagType);
        formData.append('width', width);
        formData.append('height', height);
        formData.append('num_images', num_images);
        
        try {
            const response = await apiClient.post(`/api/discussions/${currentDiscussionId.value}/messages/${messageId}/trigger_tag`, formData);
            const task = response.data;
            tasksStore.addTask(task);
            uiStore.addNotification(`Started ${tagType} regeneration task.`, 'info');
        } catch (error) {
            uiStore.addNotification('Failed to trigger generation.', 'error');
            console.error(error);
        }
    }

    function attachSkill(skill) {
        if (!attachedSkills.value.find(s => s.id === skill.id)) {
            attachedSkills.value.push(skill);
        }
    }

    function detachSkill(skillId) {
        attachedSkills.value = attachedSkills.value.filter(s => s.id !== skillId);
    }

    // --- EVENT BUS LISTENERS ---
    on('artefact_done', (data) => {
        const discussionId = data.discussion_id;
        if (discussionId !== currentDiscussionId.value) return;

        const { id, title } = data.content || {};
        const key = id || title;
        if (key) {
            if (activeUpdatingArtefacts.value) {
                activeUpdatingArtefacts.value.delete(key);
            }
            const nextBuffers = { ...liveArtefactBuffers.value };
            delete nextBuffers[key];
            liveArtefactBuffers.value = nextBuffers;
            const nextMeta = { ...liveArtefactMeta.value };
            delete nextMeta[key];
            liveArtefactMeta.value = nextMeta;
        }
        if (typeof getActions().fetchArtefacts === 'function') {
            getActions().fetchArtefacts(currentDiscussionId.value);
        }
    });

    const KNOWLEDGE_DONE_EVENTS = ['artefact_done', 'note_done', 'skill_done', 'widget_done', 'artefact_update_done'];
    KNOWLEDGE_DONE_EVENTS.forEach(eventName => {
        on(eventName, (data) => {
            const discussionId = data?.discussion_id || currentDiscussionId.value;
            if (discussionId && discussionId === currentDiscussionId.value) {
                if (typeof getActions().fetchArtefacts === 'function') {
                    getActions().fetchArtefacts(discussionId);
                }
                if (typeof getActions().fetchContextStatus === 'function') {
                    getActions().fetchContextStatus(discussionId);
                }
            }
        });
    });

    // --- WATCHERS (Attached AFTER all functions/actions are defined) ---
    watch(() => {
        try {
            return tasksStore.tasks;
        } catch (e) {
            return [];
        }
    }, async (newTasks) => {
        if (!newTasks) return;
        const artefactAudioTask = newTasks.find(t => t.name && t.name.startsWith('Audio Export:') && t.status === 'completed' && t.result?.download_url);
        if (artefactAudioTask && !artefactAudioTask._processed_for_download) {
            artefactAudioTask._processed_for_download = true; 
            const downloadUrl = `${apiClient.defaults.baseURL}${artefactAudioTask.result.download_url}`;
            const link = document.createElement('a');
            link.href = downloadUrl;
            link.download = artefactAudioTask.result.filename;
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
            uiStore.addNotification(`Audio file ready: ${artefactAudioTask.result.filename}`, 'success');
        }

        const msgAudioTask = newTasks.find(t => t.name === 'Generating Audio for Message' && (t.status === 'completed' || t.status === 'failed' || t.status === 'cancelled'));
        if (msgAudioTask && !msgAudioTask._processed_for_ui) {
            msgAudioTask._processed_for_ui = true;

            const messageId = msgAudioTask.result?.message_id;
            if (messageId) {
                const msg = messages.value.find(m => m.id === messageId);
                if (msg) {
                    msg.isGeneratingAudio = false;
                    if (msgAudioTask.status === 'completed' && msgAudioTask.result?.audio_url) {
                        if (!msg.metadata) msg.metadata = {};
                        msg.metadata.audio_url = `${apiClient.defaults.baseURL}${msgAudioTask.result.audio_url}`;
                        uiStore.addNotification('Voice synthesis complete.', 'success');
                    }
                    const idx = messages.value.indexOf(msg);
                    messages.value.splice(idx, 1, { ...msg });
                }
            }
        }

        const pruneTask = newTasks.find(t => t.name && t.name.startsWith('Prune empty discussions') && t.status === 'completed');
        if (pruneTask && !pruneTask._processed_for_ui) {
            pruneTask._processed_for_ui = true;
            if (typeof getActions().loadDiscussions === 'function') {
                await getActions().loadDiscussions();
            }

            if (currentDiscussionId.value && !discussions.value[currentDiscussionId.value]) {
                if (typeof getActions().selectDiscussion === 'function') {
                    await getActions().selectDiscussion(null);
                }
                uiStore.setMainView('feed');
            }
            uiStore.addNotification('Empty discussions pruned successfully.', 'success');
        }

        const activeTrackedTaskIds = Object.values(activeAiTasks.value).map(t => t.taskId).filter(Boolean);
        if (activeTrackedTaskIds.length === 0) return;

        for (const discussionId in activeAiTasks.value) {
            const trackedTask = activeAiTasks.value[discussionId];
            if (trackedTask && trackedTask.taskId) {
                const correspondingTaskInStore = newTasks.find(t => t.id === trackedTask.taskId);
                if (correspondingTaskInStore) {
                    const isFinished = ['completed', 'failed', 'cancelled'].includes(correspondingTaskInStore.status);
                    if (isFinished) {
                        if (correspondingTaskInStore.status === 'completed') {
                            if (trackedTask.type === 'import_url' || trackedTask.type === 'import_file') {
                                if (typeof getActions().fetchArtefacts === 'function') {
                                    await getActions().fetchArtefacts(discussionId);
                                }
                                if (typeof getActions().fetchContextStatus === 'function') {
                                    await getActions().fetchContextStatus(discussionId);
                                }
                            }
                            if (trackedTask.type === 'memorize') {
                                try {
                                    const { useMemoriesStore } = await import('./memories');
                                    await useMemoriesStore().fetchMemories();
                                    uiStore.addNotification('Memory bank updated.', 'success');
                                } catch (memErr) {
                                    console.warn("Failed to auto-refresh memories list:", memErr);
                                }
                            }
                        }
                        _clearActiveAiTask(discussionId);
                    }
                }
            }
        }
    });

    watch(() => user.value?.lollms_model_name, (newModel, oldModel) => {
        if (newModel && newModel !== oldModel && currentDiscussionId.value) {
            if (typeof getActions().fetchContextStatus === 'function') {
                getActions().fetchContextStatus(currentDiscussionId.value);
            }
        }
    });

    function $reset() {
        discussions.value = {};
        discussionGroups.value = [];
        sharedWithMe.value = [];
        isLoadingDiscussions.value = false;
        currentDiscussionId.value = null;
        currentGroupId.value = null;
        messages.value = [];
        isLoadingMessages.value = false;
        generationInProgress.value = false;
        generationState.value = { status: 'idle', details: '' };
        titleGenerationInProgressId.value = null;
        activeDiscussionContextStatus.value = null;
        activeAiTasks.value = {};
        activeDiscussionArtefacts.value = [];
        allUserArtefacts.value = [];
        isLoadingArtefacts.value = false;
        liveDataZoneTokens.value = { discussion: 0, user: 0, personality: 0, memory: 0 };
        promptInsertionText.value = '';
        promptLoadedArtefacts.value = new Set();
        activeDiscussionParticipants.value = {};
        activeUpdatingArtefacts.value = new Set();
        liveArtefactBuffers.value = {};
        liveArtefactMeta.value = {};
        
        if (currentPlayingAudio.value?.audio) {
            try {
                currentPlayingAudio.value.audio.pause();
            } catch (e) { /* ignore */ }
        }
        currentPlayingAudio.value = { messageId: null, audio: null };
        ttsState.value = {};
        imageGenerationSystemPrompt.value = '';
    }

    return {
        // State
        discussions, currentDiscussionId, currentGroupId, messages, generationInProgress, discussionGroups,
        isLoadingDiscussions, isLoadingMessages, 
        titleGenerationInProgressId, activeDiscussionContextStatus,
        activeAiTasks, activeDiscussionArtefacts, allUserArtefacts, isLoadingArtefacts, liveDataZoneTokens,
        promptInsertionText, promptLoadedArtefacts, sharedWithMe, activeDiscussionParticipants,
        attachedSkills, ttsState, generationState, currentPlayingAudio, imageGenerationSystemPrompt,
        activeUpdatingArtefacts, liveArtefactBuffers, liveArtefactMeta,
        
        starredArtefacts,
        toggleStarArtefact,

        // Computeds
        activeDiscussion, activeMessages, activeDiscussionContainsCode, sortedDiscussions,
        dataZonesTokensFromContext, currentModelVisionSupport, activePersonality, discussionGroupsTree,
        loadedContextItems,

        // Actions
        ..._actions,

        // Store-level methods
        attachSkill,
        detachSkill,
        async forkAndCompress(discussionId) {
            if (!discussionId) return;
            
            // Emit event for UI feedback
            emit('fork-compress-started', { discussionId });
            
            try {
                const response = await apiClient.post(`/api/discussions/${discussionId}/fork_compress`);
                const newDiscussion = response.data;
                
                if (newDiscussion && newDiscussion.id) {
                    discussions.value[newDiscussion.id] = {
                        id: newDiscussion.id,
                        title: newDiscussion.title,
                        is_starred: false,
                        created_at: new Date().toISOString(),
                        last_activity_at: new Date().toISOString(),
                        discussion_data_zone: null,
                        active_discussion_images: []
                    };
                }
                
                if (typeof getActions().loadDiscussions === 'function') {
                    await getActions().loadDiscussions();
                }
                
                useUiStore().addNotification('Discussion forked and compressed!', 'success');
                return newDiscussion;
            } catch (error) {
                useUiStore().addNotification(error.response?.data?.detail || 'Failed to fork and compress discussion.', 'error');
                throw error;
            }
        },
        fetchDiscussionMarkdown,
        clearDiscussion,
        generateTTSRaw,
        generateTTSForMessage,
        transcribeAudio,
        transcribeAudioDiarized,
        transcribeTimestamped,
        playAudio,
        onAudioPausedOrEnded,
        stopCurrentAudio,
        handleDiscussionImagesUpdated,
        handleDataZoneSynced,
        toggleDiscussionImage,
        triggerTagGeneration,
        handleGenerationStatus(statusData) {
            if (!statusData) return;
            const { discussion_id, is_generating } = statusData;
            if (discussion_id === currentDiscussionId.value) {
                const wasGenerating = Boolean(generationInProgress.value);
                generationInProgress.value = Boolean(is_generating);
                if (is_generating) {
                    generationState.value = { status: 'running', details: 'AI is generating response...' };
                } else {
                    generationState.value = { status: 'idle', details: '' };
                    // Refresh ONCE at the true falling edge (generating -> idle), not
                    // on every status event that happens to report `false`: redundant
                    // events would replace the message list mid-view and make the
                    // conversation flicker (constant "refresh").
                    if (wasGenerating) {
                        // Apps Studio discussions ARE the app project: a plain
                        // `refreshActiveDiscussionMessages()` on a 20-message app
                        // discussion re-renders (and flickers) the whole transcript
                        // to fix two things that actually changed: the code bundle and
                        // the preview output. For app chats we therefore emit a light
                        // signal and let the companion overlay re-fetch ONLY the app
                        // files + reload the preview iframe.
                        const isAppDiscussion = (() => {
                            try {
                                if (useAppsStore().activeAppId === discussion_id) return true;
                            } catch (e) {
                                // Fall back to the metadata flag below.
                            }
                            const entry = discussions.value[discussion_id];
                            return entry?.discussion_metadata?.app_project_kind === 'app';
                        })();
                        // Announce the end of the turn, but never refetch the whole
                        // transcript: the streamed message is already current, and a
                        // bulk reload flickers the view on every turn and on errors.
                        if (isAppDiscussion) {
                            emit('app:generation-finished', { discussion_id });
                        }
                    }
                }
            }
        },
        $reset,
    };
});
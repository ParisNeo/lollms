// frontend/webui/src/stores/composables/useDiscussionGeneration.js
import apiClient from '../../services/api';
import { processSingleMessage } from './discussionProcessor';

// ── Durable client-side generation errors ──────────────────────────────────
// A generation can fail mid-stream (context overflow, engine crash, lost
// connection). The server's persisted message does NOT know about these
// client-observed failures, and `refreshActiveDiscussionMessages()` rebuilds
// `messages.value` from server truth — which would silently wipe a top-level
// field or a metadata blob we set on the temp message objects.
//
// This module-level registry keys the error by the FINAL message id and is
// re-applied to `metadata.generation_error` every time the message array is
// rebuilt. It stays alive for the page session, so the red error card renders
// immediately AND keeps rendering after any refresh/reload of the discussion.
const GENERATION_ERRORS = new Map();

export function getGenerationErrorForMessage(messageId) {
    if (!messageId) return null;
    return GENERATION_ERRORS.get(String(messageId)) || null;
}

export function remapGenerationError(messageId) {
    if (!messageId) return null;
    return GENERATION_ERRORS.get(String(messageId)) || null;
}

// Attach an error to a message id and mirror it onto `metadata` so any consumer
// reading `message.metadata.generation_error` sees the same value.
export function setGenerationError(messageId, error) {
    if (!messageId || !error) return;
    const key = String(messageId);
    if (GENERATION_ERRORS.has(key)) return; // first error wins (root cause)
    GENERATION_ERRORS.set(key, error);
}

// Re-attach the registry entry to whichever message object currently represents
// `messageId` after the messages array was rebuilt from server truth.
export function rehydrateGenerationError(messageObj) {
    if (!messageObj || !messageObj.id) return messageObj;
    const err = GENERATION_ERRORS.get(String(messageObj.id));
    if (!err) return messageObj;
    if (!messageObj.metadata || typeof messageObj.metadata !== 'object') {
        messageObj.metadata = {};
    }
    if (!messageObj.metadata.generation_error) {
        messageObj.metadata.generation_error = err;
    }
    return messageObj;
}

export function useDiscussionGeneration(state, stores, getActions) {
    const { 
        discussions, 
        currentDiscussionId, 
        messages, 
        generationInProgress, 
        activePersonality, 
        promptLoadedArtefacts, 
        generationState, 
        currentModelVisionSupport 
    } = state;
    const { uiStore, authStore, tasksStore } = stores;

    let activeGenerationAbortController = null;

    // Warm-up narration (lollms_client WARMUP_STAGES): canonical stage order
    // and human labels. The UI maps a running stage to a deterministic
    // fraction of the preparation pass so the progress bar is meaningful
    // even when the backend sends no explicit `progress` hint.
    const WARMUP_STAGE_ORDER = [
        'memory', 'rag', 'web_search', 'context', 'tools',
        'prompt', 'compression', 'model', 'first_token',
    ];
    const WARMUP_STAGE_LABELS = {
        memory: 'Loading memory context…',
        rag: 'Searching your documents…',
        web_search: 'Searching the web…',
        context: 'Gathering conversation context…',
        tools: 'Preparing tools…',
        prompt: 'Building the prompt…',
        compression: 'Compressing conversation history…',
        model: 'Waiting for the model to respond…',
        first_token: 'First token received',
    };

    // Built from char codes: keeps a literal reasoning tag out of source.
    const THINK_OPEN = String.fromCharCode(60) + 'think' + String.fromCharCode(62);
    const THINK_CLOSE = String.fromCharCode(60) + '/think' + String.fromCharCode(62);
    const THOUGHT_OPEN = String.fromCharCode(60) + 'thought' + String.fromCharCode(62);
    const THOUGHT_CLOSE = String.fromCharCode(60) + '/thought' + String.fromCharCode(62);


    async function sendMessage(payload) {
        if (generationInProgress.value) {
            uiStore.addNotification('A generation is already in progress.', 'warning');
            return;
        }

        if (!authStore.user) {
            uiStore.addNotification('Session error. Please log in.', 'error');
            return;
        }

        if (!currentDiscussionId.value) {
            try {
                await getActions().createNewDiscussion();
            } catch (err) {
                uiStore.addNotification('Failed to create a new discussion.', 'error');
                return;
            }
        }

        if (currentDiscussionId.value && !discussions.value[currentDiscussionId.value]) {
            discussions.value[currentDiscussionId.value] = {
                id: currentDiscussionId.value,
                title: 'Discussion',
                created_at: new Date().toISOString(),
                last_activity_at: new Date().toISOString()
            };
        }

        if (!currentDiscussionId.value || !state.activeDiscussion.value) {
            uiStore.addNotification('No active conversation.', 'error');
            return;
        }

        // --- Handle Image Uploads ---
        let uploadedPaths = [];
        if (payload.image_files && payload.image_files.length > 0) {
            try {
                const uploadFormData = new FormData();
                payload.image_files.forEach(file => uploadFormData.append('files', file));
                const uploadRes = await apiClient.post('/api/upload/chat_image', uploadFormData, {
                     headers: { 'Content-Type': 'multipart/form-data' }
                });
                uploadedPaths = uploadRes.data.map(f => f.server_path);
            } catch (err) {
                uiStore.addNotification('Image upload failed.', 'error');
            }
        }
        
        let imagesToSend = (payload.image_server_paths || []).concat(uploadedPaths);
        if (!currentModelVisionSupport.value && imagesToSend.length > 0) {
            uiStore.addNotification('Model lacks vision support. Images ignored.', 'warning');
            imagesToSend = [];
        }

        // --- Prepare request ---
        // NOTE: `generationInProgress` is flipped true only once the request is
        // about to be issued (see "Fetch Loop" below). Setting it before the
        // preparation ran risked stranding the UI on "Working..." whenever a
        // preparation step threw.
        if (state.activeUpdatingArtefacts?.value) state.activeUpdatingArtefacts.value.clear();
        if (state.liveArtefactBuffers?.value) state.liveArtefactBuffers.value = {};
        if (state.liveArtefactMeta?.value) state.liveArtefactMeta.value = {};
        
        promptLoadedArtefacts.value.clear();
        activeGenerationAbortController = new AbortController();
        
        const lastMessage = messages.value.length > 0 ? messages.value[messages.value.length - 1] : null;
        const parentId = payload.parent_message_id || (lastMessage ? lastMessage.id : null);
        
        const tempUserMessage = {
            id: `temp-user-${Date.now()}`, sender: authStore.user.username,
            sender_type: 'user', content: payload.prompt,
            localImageUrls: payload.localImageUrls || [],
            created_at: new Date().toISOString(),
            parent_message_id: parentId,
            message_metadata: {
                rag_sources: payload.rag_sources || [],
                selected_tools: payload.selected_tools || []
            }
        };
        const tempAiMessage = {
            id: `temp-ai-${Date.now()}`, sender: activePersonality.value?.name || 'assistant', sender_type: 'assistant',
            content: '', isStreaming: true, created_at: new Date().toISOString(),
            events: [], lastEvent: null,
            parent_message_id: payload.is_resend ? parentId : tempUserMessage.id
        };

        if (!payload.is_resend) messages.value.push(tempUserMessage);
        messages.value.push(tempAiMessage);

        let finalPrompt = payload.prompt || '';
        if (state.attachedSkills?.value?.length > 0) {
            const skillsContext = state.attachedSkills.value.map(s => `--- Skill: ${s.name} ---\n${s.content}`).join('\n\n');
            finalPrompt = `${skillsContext}\n\nUser: ${finalPrompt}`;
            state.attachedSkills.value = [];
        }

        if (!finalPrompt.trim() && imagesToSend.length > 0) finalPrompt = "Analyze this image";

        // Resolve thinking parameters from payload or read active UI toggle for resends/regenerations
        let effectiveThinking = payload.thinking;
        let effectiveReasoningEffort = payload.reasoning_effort;

        if (effectiveThinking === undefined || effectiveThinking === null) {
            const storedReasoningActive = localStorage.getItem('lollms_input_reasoning_active');
            if (storedReasoningActive === 'false') {
                effectiveThinking = 'false';
                effectiveReasoningEffort = 'none';
            } else if (storedReasoningActive === 'true') {
                effectiveThinking = 'true';
                effectiveReasoningEffort = localStorage.getItem('lollms_input_reasoning_effort') || 'low';
            } else {
                effectiveThinking = authStore.user?.reasoning_activation ? 'true' : 'false';
                effectiveReasoningEffort = authStore.user?.reasoning_activation ? (authStore.user?.reasoning_effort || 'low') : 'none';
            }
        }

        const formData = new FormData();
        formData.append('prompt', finalPrompt);
        formData.append('image_server_paths_json', JSON.stringify(imagesToSend));
        if (payload.is_resend) formData.append('is_resend', 'true');
        formData.append('web_search_enabled', payload.webSearchEnabled ? 'true' : 'false');
        
        if (payload.rag_sources && payload.rag_sources.length > 0) {
            formData.append('rag_sources_json', JSON.stringify(payload.rag_sources));
        }
        if (payload.selected_tools && payload.selected_tools.length > 0) {
            formData.append('active_tools_json', JSON.stringify(payload.selected_tools));
        }
        if (parentId) formData.append('parent_message_id', parentId);
        if (payload.temperature !== undefined && payload.temperature !== null) {
            formData.append('temperature', payload.temperature);
        }
        if (payload.max_nb_rounds !== undefined && payload.max_nb_rounds !== null) {
            formData.append('max_nb_rounds', payload.max_nb_rounds);
        }

        formData.append('reasoning_effort', effectiveReasoningEffort || 'none');
        formData.append('thinking', effectiveThinking || 'false');

        // The temp assistant bubble this stream writes into. Declared here so the
        // fetch `try/catch/finally` below shares one scope with it.
        const messageToUpdate = messages.value.find(m => m.id === tempAiMessage.id);

        // --- Batched stream flush -------------------------------
        // At ~200 tokens/sec the LLM emits far faster than the browser can
        // repaint. Writing `messageToUpdate.content` synchronously per chunk
        // forced a reactive re-render + markdown re-parse on EVERY token,
        // which is what made the transcript (main chat and, far more visibly,
        // the heavy Apps companion) crawl behind the stream.
        //
        // Instead we accumulate the raw text here and publish it onto the
        // reactive message object on an animation-frame cadence (~16ms, i.e.
        // one write per rendered frame, coalescing ~10-20 tokens into a single
        // reactive mutation). Nothing is lost: every structural/non-text event
        // (and the finalize/error/finally paths) calls `flushPending()` first
        // so ordering is preserved.
        let pendingContent = '';
        let pendingThoughts = '';
        let flushScheduled = false;
        let flushHandle = null;
        // Tracks whether a <processing> block is currently open in the message
        // body, so live artefact patch payloads can be written INSIDE it (and
        // therefore persisted + diff-rendered) instead of leaking after it.
        let openProcessingType = '';
        // One-shot flag: the SEARCH/REPLACE marker may be split across chunks,
        // so remember which artefact titles already started emitting a diff.
        const diffEmittingTitles = new Set();

        const flushPending = () => {
            if (flushHandle !== null) {
                clearTimeout(flushHandle);
                flushHandle = null;
            }
            flushScheduled = false;
            if (!messageToUpdate) { pendingContent = ''; pendingThoughts = ''; return; }
            if (pendingContent) {
                messageToUpdate.content = (messageToUpdate.content || '') + pendingContent;
                pendingContent = '';
            }
            if (pendingThoughts) {
                messageToUpdate.thoughts = (messageToUpdate.thoughts || '') + pendingThoughts;
                pendingThoughts = '';
            }
        };

        const scheduleFlush = () => {
            if (flushScheduled) return;
            flushScheduled = true;
            // requestAnimationFrame coalesces with the paint loop; the
            // setTimeout fallback covers background tabs where rAF is throttled.
            if (typeof requestAnimationFrame === 'function') {
                requestAnimationFrame(() => { if (flushScheduled) flushPending(); });
                flushHandle = setTimeout(() => { if (flushScheduled) flushPending(); }, 80);
            } else {
                flushHandle = setTimeout(flushPending, 50);
            }
        };

        // --- Stream Processing Logic ---
        const processStreamData = (data) => {
            // Any non-text event must observe everything streamed so far, so it
            // drains the buffer before mutating the message (keeps content
            // ordering exact for processing tags, forms, sources, finalize...).
            if (data.type !== 'chunk' && data.type !== 'thought' && data.type !== 'ttft') {
                flushPending();
            }
            if (data.type === 'new_message_id') {
                const aiIdx = messages.value.findIndex(m => m.id === tempAiMessage.id);
                if (aiIdx !== -1) {
                    const oldTempId = tempAiMessage.id;
                    messages.value[aiIdx].id = data.content;
                    tempAiMessage.id = data.content;
                    // Move any error we already captured under the temp id so it
                    // follows the message to its final server id.
                    if (GENERATION_ERRORS.has(oldTempId)) {
                        GENERATION_ERRORS.set(String(data.content), GENERATION_ERRORS.get(oldTempId));
                        GENERATION_ERRORS.delete(oldTempId);
                    }
                }
                return;
            }

            if (!messageToUpdate) return;

            switch (data.type) {
                case 'chunk': {
                    // Defensive: a binding may emit structured content (array of
                    // parts or an object) instead of a plain string. Coerce so
                    // every downstream `.split()/.trim()` stays on a string.
                    const rawChunk = data.content;
                    let chunkStr;
                    if (typeof rawChunk === 'string') {
                        chunkStr = rawChunk;
                    } else if (Array.isArray(rawChunk)) {
                        chunkStr = rawChunk
                            .map(part => (typeof part === 'string' ? part : (part && typeof part.text === 'string' ? part.text : '')))
                            .join('');
                    } else if (rawChunk && typeof rawChunk === 'object') {
                        chunkStr = typeof rawChunk.text === 'string' ? rawChunk.text : JSON.stringify(rawChunk);
                    } else {
                        chunkStr = rawChunk == null ? '' : String(rawChunk);
                    }

                    // Inline reasoning-tag handling. Tags are built from char
                    // codes so the streaming source never carries a literal
                    // reasoning tag (which some tooling strips on write).
                    if (chunkStr.includes(THINK_OPEN) || chunkStr.includes(THOUGHT_OPEN)) {
                        const tag = chunkStr.includes(THINK_OPEN) ? THINK_OPEN : THOUGHT_OPEN;
                        const parts = chunkStr.split(tag, 2);
                        const before = parts[0] || '';
                        const after = parts[1] || '';
                        if (before) pendingContent += before;
                        state._inStreamThink = true;
                        chunkStr = after;
                    }

                    if (state._inStreamThink) {
                        let closeTag = null;
                        if (chunkStr.includes(THINK_CLOSE)) closeTag = THINK_CLOSE;
                        else if (chunkStr.includes(THOUGHT_CLOSE)) closeTag = THOUGHT_CLOSE;
                        if (closeTag) {
                            const parts = chunkStr.split(closeTag, 2);
                            const thoughtPart = parts[0] || '';
                            const rest = parts[1] || '';
                            if (thoughtPart) pendingThoughts += thoughtPart;
                            state._inStreamThink = false;
                            if (rest) pendingContent += rest;
                        } else {
                            pendingThoughts += chunkStr;
                        }
                    } else {
                        pendingContent += chunkStr;
                    }
                    scheduleFlush();
                    break;
                }

                case 'ttft':
                    // The model finished its prefill pass and is now emitting
                    // tokens. Expose a human status — never the raw technical
                    // "ttft: NNNNms" which means nothing to the user and looked
                    // like an error code. Actual timing lives in message.metadata
                    // for anyone who wants the technical detail.
                    generationState.value = { status: 'streaming', details: 'Streaming the response…' };
                    // First token landed: clear the warm-up stage narration so the
                    // activity chip switches over to the answer stream.
                    messageToUpdate.activity = null;
                    break;

                case 'warmup': {
                    // Pre-first-token preparation narration (lollms_client
                    // MSG_TYPE_WARMUP, relayed as a dedicated `warmup` event).
                    // `content` is the human label ("Searching your documents…
                    // (3 source(s))"), and the structured stage rides on
                    // `data.stage` / `data.status` / `data.detail` /
                    // `data.progress` / `data.elapsed_s`.
                    const stage = data.stage || (data.meta && data.meta.stage) || '';
                    const status = data.status || (data.meta && data.meta.status) || 'start';
                    const detail = data.detail || (data.meta && data.meta.detail) || '';
                    const serverProgress = (data.progress ?? (data.meta && data.meta.progress)) ?? null;
                    const elapsedS = (data.elapsed_s ?? (data.meta && data.meta.elapsed_s)) ?? null;
                    const label = String(data.content || '').trim()
                        || WARMUP_STAGE_LABELS[String(stage).toLowerCase()]
                        || (stage ? `Preparing: ${stage}` : 'Preparing…');

                    // `ready` (first_token) means the model is answering now —
                    // drop the narration so the streaming chip takes over. A
                    // `model` stage closing with `done` (generation produced no
                    // token / errored) also ends the narration window so the
                    // progress UI can never stay stuck.
                    if (stage === 'first_token' || status === 'ready') {
                        messageToUpdate.activity = null;
                        generationState.value = { status: 'streaming', details: 'Streaming the response…' };
                        break;
                    }
                    if (String(stage).toLowerCase() === 'model' && status === 'done') {
                        messageToUpdate.activity = null;
                        generationState.value = { status: 'starting', details: 'Finalizing…' };
                        break;
                    }

                    // Derive a determinate 0..1 progress from the stage order
                    // when the backend supplies no explicit hint — so the bar
                    // advances with genuine prep steps instead of the elapsed-
                    // time fallback curve.
                    const stageIdx = WARMUP_STAGE_ORDER.indexOf(String(stage).toLowerCase());
                    const completedStages = stageIdx === -1
                        ? (messageToUpdate.activity && typeof messageToUpdate.activity.completedStages === 'number'
                            ? messageToUpdate.activity.completedStages
                            : 0)
                        : (status === 'done' ? stageIdx + 1 : stageIdx);
                    let derivedProgress = null;
                    if (stageIdx !== -1) {
                        derivedProgress = status === 'done'
                            ? Math.min(0.95, (stageIdx + 1) / WARMUP_STAGE_ORDER.length)
                            : Math.min(0.95, (stageIdx + 0.5) / WARMUP_STAGE_ORDER.length);
                    }
                    const progressVal = (serverProgress === null || serverProgress === undefined)
                        ? derivedProgress
                        : Number(serverProgress);

                    // While all client prep is done and we wait on the model,
                    // keep the label but mark the stage as waiting so the UI
                    // can say "waiting for the model".
                    const waitingOnModel = String(stage).toLowerCase() === 'model'
                        && (status === 'waiting' || status === 'start');

                    messageToUpdate.activity = {
                        phase: 'warmup',
                        stage,
                        status,
                        detail: label || detail || 'Preparing…',
                        progress: progressVal,
                        completedStages,
                        elapsedS: Number.isFinite(Number(elapsedS)) ? Number(elapsedS) : null,
                        waitingOnModel,
                    };
                    generationState.value = { status: 'starting', details: label || 'Preparing…' };
                    break;
                }

                case 'artefact_build_start': {
                    const meta = data.meta || {};
                    const title = meta.title || meta.artifact_name || '';
                    if (title && state.liveArtefactBuffers?.value) {
                        state.liveArtefactBuffers.value = { ...state.liveArtefactBuffers.value, [title]: '' };
                    }
                    if (title && state.liveArtefactMeta?.value) {
                        state.liveArtefactMeta.value = {
                            ...state.liveArtefactMeta.value,
                            [title]: {
                                language: meta.language || meta.lang || '',
                                isPatch: !!meta.is_patch,
                                isStreaming: true,
                            },
                        };
                    }
                    if (title && state.activeUpdatingArtefacts?.value) {
                        state.activeUpdatingArtefacts.value.add(title);
                    }
                    if (!messageToUpdate.events) messageToUpdate.events = [];
                    messageToUpdate.events.push({ type: 'artefact_build_start', ...meta });
                    break;
                }

                case 'artefact_chunk': {
                    // Live artefact body chunk: accumulate per-title as a plain
                    // string so the renderer can show the code colourised while
                    // it streams (notes/skills share this buffer shape).
                    const meta = data.meta || {};
                    const title = meta.title || meta.artifact_title || '';
                    const chunkText = data.content == null ? '' : String(data.content);
                    if (title && state.liveArtefactBuffers?.value) {
                        const prev = state.liveArtefactBuffers.value[title] || '';
                        state.liveArtefactBuffers.value = {
                            ...state.liveArtefactBuffers.value,
                            [title]: prev + chunkText,
                        };
                    }
                    // SEARCH/REPLACE patch ops: the body IS the diff. It must live
                    // inside the open <processing> block so ProcessingBlock's
                    // diff renderer can show -/+ rows and so the patch survives a
                    // reload (the liveArtefactBuffers are cleared after the turn).
                    if (chunkText && openProcessingType.startsWith('artefact')) {
                        const acc = title && state.liveArtefactBuffers?.value
                            ? (state.liveArtefactBuffers.value[title] || '')
                            : chunkText;
                        if (diffEmittingTitles.has(title) || acc.includes('<<<<<<<')) {
                            if (title) diffEmittingTitles.add(title);
                            if (!(messageToUpdate.content || '').endsWith('\n')) {
                                messageToUpdate.content += '\n';
                            }
                            messageToUpdate.content += chunkText;
                        }
                    }
                    if (title && state.liveArtefactMeta?.value) {
                        const curMeta = state.liveArtefactMeta.value[title] || {};
                        state.liveArtefactMeta.value = {
                            ...state.liveArtefactMeta.value,
                            [title]: {
                                ...curMeta,
                                language: meta.language || meta.lang || meta.artifact_lang || curMeta.language || '',
                                isPatch: !!meta.is_patch || !!curMeta.isPatch,
                                isStreaming: true,
                            },
                        };
                    }
                    break;
                }

                case 'artefact_build_end': {
                    const meta = data.meta || {};
                    const title = meta.title || meta.artifact_name || meta.artifact_title || '';
                    if (title && state.liveArtefactMeta?.value) {
                        const curMeta = state.liveArtefactMeta.value[title];
                        if (curMeta) {
                            state.liveArtefactMeta.value = {
                                ...state.liveArtefactMeta.value,
                                [title]: { ...curMeta, isStreaming: false },
                            };
                        }
                    }
                    // The build finished (success or failure): the artefact is no
                    // longer being written, so release the "AI is writing..." lock
                    // that disables the Save button in the workspace editor.
                    if (title && state.activeUpdatingArtefacts?.value) {
                        state.activeUpdatingArtefacts.value.delete(title);
                    }
                    break;
                }

                case 'artefact_done': {
                    // Legacy/LCP completion event for an artefact write. Clear the
                    // live-writing lock + streaming meta so the Save button in the
                    // workspace editor re-enables even if no build_end fired.
                    const meta = data.meta || (typeof data.content === 'object' ? data.content : {}) || {};
                    const title = meta.title || meta.artifact_name || meta.artifact_title || '';
                    if (title && state.activeUpdatingArtefacts?.value) {
                        state.activeUpdatingArtefacts.value.delete(title);
                    }
                    if (title && state.liveArtefactMeta?.value) {
                        const curMeta = state.liveArtefactMeta.value[title];
                        if (curMeta) {
                            state.liveArtefactMeta.value = {
                                ...state.liveArtefactMeta.value,
                                [title]: { ...curMeta, isStreaming: false },
                            };
                        }
                    }
                    break;
                }

                case 'processing_open':
                    if (messageToUpdate.content && !messageToUpdate.content.endsWith('\n')) {
                        messageToUpdate.content += '\n';
                    }
                    const openAttrs = data.attrs || {};
                    let openTag = `<processing type="${data.processing_type}" title="${data.title || 'Processing'}"`;
                    for (const [k, v] of Object.entries(openAttrs)) { openTag += ` ${k}="${v}"`; }
                    openTag += '>';
                    messageToUpdate.content += openTag;
                    openProcessingType = String(data.processing_type || '').toLowerCase();
                    break;

                case 'processing_status':
                    messageToUpdate.content += `\n* ${data.status}`;
                    break;

                case 'processing_close':
                    messageToUpdate.content += '</processing>\n';
                    openProcessingType = '';
                    break;

                case 'thought':
                    pendingThoughts += (data.content == null ? '' : String(data.content));
                    scheduleFlush();
                    break;

                case 'memory_update':
                    if (data.meta && data.meta.report) {
                        const created = data.meta.report.created || [];
                        const tagged = data.meta.report.tagged || [];
                        if (created.length > 0) {
                            uiStore.addNotification(`🧠 Learned: "${created[0].content.substring(0, 45)}..."`, 'success', 5000);
                        }
                        if (tagged.length > 0) {
                            uiStore.addNotification(`🔗 Recalled Fact: "${tagged[0].content.substring(0, 45)}..."`, 'info', 4000);
                        }
                    }
                    break;

                case 'memory_dream':
                    if (data.meta && data.meta.report) {
                        const rep = data.meta.report;
                        uiStore.addNotification(`💤 Dream: Reinforced ${rep.reinforced || 0} memories, Demoted ${rep.decayed || 0}`, 'info', 5000);
                    }
                    break;

                case 'skill_done':
                    import('../skills').then(s => s.useSkillsStore().fetchSkills());
                    break;

                case 'note_done':
                    import('../notes').then(n => n.useNotesStore().fetchNotes());
                    break;

                case 'form_ready':
                    if (data.content) {
                        if (!messageToUpdate.forms) messageToUpdate.forms = [];
                        const formItem = data.content.form || data.content;
                        const formId = formItem.id || formItem.form_id;
                        if (!messageToUpdate.forms.some(f => (f.id && f.id === formId) || (f.title && f.title === formItem.title))) {
                            messageToUpdate.forms.push(formItem);
                        }
                    }
                    break;

                case 'sources':
                    messageToUpdate.sources = Array.isArray(data.content) ? data.content : [data.content];
                    if (!messageToUpdate.metadata) messageToUpdate.metadata = {};
                    messageToUpdate.metadata.sources = messageToUpdate.sources;
                    break;

                case 'finalize':
                    if (data.new_title && currentDiscussionId.value) {
                        if (discussions.value[currentDiscussionId.value]) {
                            discussions.value[currentDiscussionId.value].title = data.new_title;
                        }
                    }
                    if (data.discussion?.active_tools && Array.isArray(data.discussion.active_tools) && data.discussion.active_tools.length > 0) {
                        if (discussions.value[currentDiscussionId.value]) {
                            discussions.value[currentDiscussionId.value].active_tools = data.discussion.active_tools;
                        }
                    }
                    // Server truth for the turn's artefacts (created/updated by the
                    // LLM inside this turn) travels in `finalize` — apply it NOW so
                    // the Data Zone / artefact split view materialize the artefact
                    // live instead of staying stale until a page reload. Fall back
                    // to a refetch when the payload omits the list.
                    if (Array.isArray(data.discussion?.artefacts)) {
                        if (state.activeDiscussionArtefacts?.value !== undefined) {
                            state.activeDiscussionArtefacts.value = data.discussion.artefacts;
                        }
                        if (state.activeDiscussion?.value) {
                            state.activeDiscussion.value.has_artefacts = data.discussion.artefacts.length > 0;
                        }
                    } else if (currentDiscussionId.value && typeof getActions().fetchArtefacts === 'function') {
                        getActions().fetchArtefacts(currentDiscussionId.value);
                    }
                    if (data.data && data.data.ai_message) {
                        const finalAi = data.data.ai_message;
                        messageToUpdate.id = finalAi.id;
                        if (finalAi.content) {
                            messageToUpdate.content = finalAi.content;
                        }
                        if (finalAi.thoughts) {
                            messageToUpdate.thoughts = String(finalAi.thoughts)
                                .replace(/^[\s\r\n]*<(?:think|thought)\b[^>]*>[\s\r\n]*/i, '')
                                .replace(/[\s\r\n]*<\/(?:think|thought)>[\s\r\n]*$/i, '')
                                .trim();
                        }
                        messageToUpdate.tokens = finalAi.tokens || finalAi.token_count || 0;
                        // `finalize` overwrites `metadata` with server truth.
                        // Client-observed generation errors live in the durable
                        // module registry (not in metadata), so re-apply them
                        // onto the freshly-assigned metadata object here.
                        messageToUpdate.metadata = finalAi.metadata || {};
                        rehydrateGenerationError(messageToUpdate);
                        if (finalAi.sources && finalAi.sources.length > 0) {
                            messageToUpdate.sources = finalAi.sources;
                            if (!messageToUpdate.metadata) messageToUpdate.metadata = {};
                            messageToUpdate.metadata.sources = finalAi.sources;
                        } else if (finalAi.metadata?.sources && finalAi.metadata.sources.length > 0) {
                            messageToUpdate.sources = finalAi.metadata.sources;
                            if (!messageToUpdate.metadata) messageToUpdate.metadata = {};
                            messageToUpdate.metadata.sources = finalAi.metadata.sources;
                        }
                        if (finalAi.events && finalAi.events.length > 0) {
                            messageToUpdate.events = finalAi.events;
                        }
                        if (finalAi.forms && finalAi.forms.length > 0) {
                            messageToUpdate.forms = finalAi.forms;
                        } else if (finalAi.metadata?.forms && finalAi.metadata.forms.length > 0) {
                            messageToUpdate.forms = finalAi.metadata.forms;
                        }
                    }
                    break;
                    
                case 'error':
                case 'exception':
                    if (!messageToUpdate.events) messageToUpdate.events = [];
                    messageToUpdate.events.push(data);
                    messageToUpdate.lastEvent = data;
                    // Register the failure in the DURABLE module-level registry,
                    // keyed by the current message id. The `finalize` event
                    // replaces `metadata` wholesale and the post-generation
                    // server refresh rebuilds `messages.value` from server
                    // truth — neither knows about this client-observed error.
                    // The registry is re-applied onto `metadata.generation_error`
                    // by `rehydrateGenerationError()` after every rebuild, so the
                    // red error card survives finalize AND reload.
                    setGenerationError(tempAiMessage.id || messageToUpdate.id, {
                        message: extractStreamErrorMessage(data) || 'Generation failed.',
                        details: formatStreamErrorDetails(data),
                        type: data.type,
                        timestamp: new Date().toISOString(),
                    });
                    // Mirror onto the live object so the card renders IMMEDIATELY
                    // (before any refresh/rehydrate pass).
                    rehydrateGenerationError(messageToUpdate);


                default:
                    if (['tool_call', 'tool_output', 'step_start', 'step_end', 'info', 'warning', 'form_ready', 'form_submitted'].includes(data.type)) {
                        if (!messageToUpdate.events) messageToUpdate.events = [];
                        messageToUpdate.events.push(data);
                        messageToUpdate.lastEvent = data;
                    }
            }
        };

        // Extract a human-readable one-line message from a stream error event.
        const extractStreamErrorMessage = (data) => {
            const content = data?.content ?? data?.message ?? data?.detail;
            if (typeof content === 'string' && content.trim()) {
                return content.trim().split('\n').find((l) => l.trim()) || content.trim();
            }
            if (content && typeof content === 'object') {
                const nested = content.error || content.message || content.detail;
                if (typeof nested === 'string' && nested.trim()) return nested.trim();
                if (nested && typeof nested === 'object') {
                    const m = nested.message || nested.detail;
                    if (typeof m === 'string' && m.trim()) return m.trim();
                }
                try { return JSON.stringify(content); } catch { return ''; }
            }
            return '';
        };

        // Full multi-line details (traceback / structured payload) for the
        // collapsible body of the error card.
        const formatStreamErrorDetails = (data) => {
            const parts = [];
            const content = data?.content ?? data?.message ?? data?.detail;
            if (content && typeof content === 'object') {
                try {
                    parts.push(JSON.stringify(content, null, 2));
                } catch {
                    parts.push(String(content));
                }
            } else if (typeof content === 'string') {
                parts.push(content);
            }
            if (data?.traceback && typeof data.traceback === 'string') {
                parts.push(data.traceback);
            }
            if (data?.error && typeof data.error === 'string' && !parts.includes(data.error)) {
                parts.push(data.error);
            }
            return parts.join('\n\n').trim();
        };

        // --- Fetch Loop ---
        try {
            generationInProgress.value = true;
            generationState.value = { status: 'starting', details: 'Preparing the request…' };
            const baseUrl = apiClient.defaults.baseURL || '';
            const fetchUrl = `${baseUrl.replace(/\/$/, '')}/api/discussions/${currentDiscussionId.value}/chat`;

            const response = await fetch(fetchUrl, {
                method: 'POST', body: formData,
                headers: { 'Authorization': `Bearer ${authStore.token}` },
                signal: activeGenerationAbortController.signal,
            });

            if (!response.ok) throw new Error(`HTTP error ${response.status}`);

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                buffer += decoder.decode(value, { stream: true });
                let newlineIndex;
                while ((newlineIndex = buffer.indexOf('\n')) !== -1) {
                    const line = buffer.slice(0, newlineIndex).trim();
                    buffer = buffer.slice(newlineIndex + 1);
                    if (line) {
                        try {
                            processStreamData(JSON.parse(line));
                        } catch (e) { console.error("Stream line parse error", e); }
                    }
                }
            }
        } catch (error) {
            if (error.name !== 'AbortError') {
                uiStore.addNotification('Connection error during generation.', 'error');
                // Route transport-level failures through the SAME durable
                // registry as server-reported errors so they render identically
                // and survive both `finalize` and the post-generation refresh.
                if (messageToUpdate) {
                    setGenerationError(tempAiMessage.id || messageToUpdate.id, {
                        message: error?.message ? `Connection error: ${error.message}` : 'Connection error during generation.',
                        details: String(error?.stack || error?.message || error || ''),
                        type: 'connection_error',
                        timestamp: new Date().toISOString(),
                    });
                    rehydrateGenerationError(messageToUpdate);
                }
            }
        } finally {
            flushPending();
            if (messageToUpdate) messageToUpdate.isStreaming = false;
            generationInProgress.value = false;
            generationState.value = { status: 'idle', details: '' };
            activeGenerationAbortController = null;
            // Safety net: the turn is over, so no artefact is still being
            // written. Release any lingering "AI is writing..." lock so the
            // workspace Save button can never stay disabled after a stream
            // that ended without an explicit artefact_build_end / artefact_done.
            if (state.activeUpdatingArtefacts?.value) state.activeUpdatingArtefacts.value.clear();

            // NOTE: no automatic discussion/message reload here — the streamed
            // message is authoritative and a full transcript refetch flickered
            // the Apps companion. Artefacts ARE refreshed though: the artefact
            // list is only ever mutated elsewhere (Data Zone panel, split view),
            // so a turn that created one would otherwise leave the UI stale
            // until a manual reload. The `finalize` event already carries server
            // truth; this is the safety net for streams that end without it.
            if (currentDiscussionId.value && typeof getActions().fetchArtefacts === 'function') {
                getActions().fetchArtefacts(currentDiscussionId.value);
            }
        }
    }

    async function stopGeneration() {
        if (activeGenerationAbortController) activeGenerationAbortController.abort();
        if (currentDiscussionId.value) {
            try { await apiClient.post(`/api/discussions/${currentDiscussionId.value}/stop_generation`); } catch(e) {}
        }
        generationInProgress.value = false;
        // Stopping the turn must release any artefact write-lock, otherwise
        // the workspace editor's Save button stays disabled.
        if (state.activeUpdatingArtefacts?.value) state.activeUpdatingArtefacts.value.clear();
        uiStore.addNotification('Generation stopped.', 'info');
    }

    async function initiateBranch(message) {
        if (!state.activeDiscussion.value || generationInProgress.value || !message) return;

        let anchorMessage = message;
        if (anchorMessage.sender_type !== 'user') {
            anchorMessage = messages.value.find(m => m.id === anchorMessage.parent_message_id);
        }

        if (!anchorMessage) {
            uiStore.addNotification('Cannot find parent message for branching.', 'error');
            return;
        }

        try {
            await apiClient.put(`/api/discussions/${currentDiscussionId.value}/active_branch`, { active_branch_id: anchorMessage.id });

            const idx = messages.value.findIndex(m => m.id === anchorMessage.id);
            if (idx > -1) {
                messages.value = messages.value.slice(0, idx + 1);
            }

            await sendMessage({ 
                prompt: anchorMessage.content, 
                is_resend: true, 
                parent_message_id: anchorMessage.id 
            });
        } catch(e) { 
            console.error("Branching failed:", e);
            uiStore.addNotification('Branching failed.', 'error'); 
        }
    }

    async function switchBranch(id) {
        try {
            await apiClient.put(`/api/discussions/${currentDiscussionId.value}/active_branch`, { active_branch_id: id });
            await getActions().selectDiscussion(currentDiscussionId.value, id); 
        } catch (e) { uiStore.addNotification('Switch failed.', 'error'); }
    }

    return { sendMessage, stopGeneration, initiateBranch, switchBranch };
}
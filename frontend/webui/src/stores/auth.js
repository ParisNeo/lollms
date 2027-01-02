import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';
import { landingRouteFor } from '../utils/landingPages';

export const useAuthStore = defineStore('auth', () => {
    // --- State ---
    const user = ref(null);
    const token = ref(localStorage.getItem('lollms-token') || null);
    const isAuthenticating = ref(true);
    const loadingMessage = ref('Initializing...');
    const loadingProgress = ref(0);
    const funFact = ref('');
    const welcomeText = ref('lollms');
    const welcomeSlogan = ref('One tool to rule them all');
    const welcome_logo_url = ref(null);
    const welcome_fun_fact_color = ref('#3B82F6');
    const welcome_fun_fact_category = ref(null);
    const isFetchingFunFact = ref(false);

    // System-wide permissions from config
    const latex_builder_enabled = ref(false);
    const export_to_txt_enabled = ref(true);
    const export_to_markdown_enabled = ref(true);
    const export_to_html_enabled = ref(true);
    const export_to_pdf_enabled = ref(false);
    const export_to_docx_enabled = ref(false);
    const export_to_xlsx_enabled = ref(false);
    const export_to_pptx_enabled = ref(false);
    const allow_user_chunking_config = ref(true);
    const default_chunk_size = ref(1024);
    const default_chunk_overlap = ref(256);
    const ssoClientConfig = ref({ enabled: false, display_name: 'Login with SSO', icon_url: '' });

    // Admin Settings Policy map for the current user: { field: { locked, forced, forced_value } }.
    // Populated from GET /api/settings-policy/me. Empty => nothing is restricted.
    const settingsPolicy = ref({});

    // Current user's resolved token quota + usage for the active period.
    // Shape mirrors GET /api/auth/me/token-quota. ``null`` until fetched.
    const myTokenQuota = ref(null);
    const isLoadingMyTokenQuota = ref(false);

    // Shape mirrors GET /api/auth/me/disk-quota. ``null`` until fetched.
    const myDiskQuota = ref(null);
    const isLoadingMyDiskQuota = ref(false);

    // --- WebSocket State ---
    const ws = ref(null);
    const wsConnected = ref(false);
    const hasConnectedOnce = ref(false);
    let heartbeatInterval = null;
    let reconnectTimeout = null;
    let reconnectAttempts = 0;

    // Exponential backoff with jitter: ~2s, 4s, 8s ... capped at 30s.
    // A fixed short delay turns one dropped socket into a reconnect storm when
    // the server or an intermediate proxy is momentarily unreachable.
    function scheduleReconnect() {
        if (reconnectTimeout) clearTimeout(reconnectTimeout);
        const base = Math.min(2000 * Math.pow(2, reconnectAttempts), 30000);
        const delay = Math.round(base * (0.75 + Math.random() * 0.5));
        reconnectAttempts += 1;
        console.log(`[WebSocket] Reconnecting in ${delay}ms (attempt ${reconnectAttempts}).`);
        reconnectTimeout = setTimeout(connectWebSocket, delay);
    }

    // --- Audio Objects ---
    const audioChime = new Audio('/audio/chime_aud.wav');
    const audioLost = new Audio('/audio/connection_lost.wav');
    const audioRecovered = new Audio('/audio/connection_recovered.wav');

    // Throttling for connection lost sound to prevent spam loops
    let lastConnectionLostTime = 0;

    // --- Getters ---
    const isAuthenticated = computed(() => !!user.value);
    const isAdmin = computed(() => user.value?.is_admin || false);

    // ── Admin Settings Policy helpers ──────────────────────────────────────
    /** Raw policy entry for a field, or null when the field is unrestricted. */
    function fieldPolicy(fieldName) {
        return settingsPolicy.value?.[fieldName] || null;
    }

    /** True when the current user cannot edit the field (locked OR forced). */
    function isFieldLocked(fieldName) {
        const p = fieldPolicy(fieldName);
        return !!p && (p.locked === true || p.forced === true || p.user_editable === false);
    }

    /** True when an admin pinned a concrete value for the field. */
    function isFieldForced(fieldName) {
        return !!fieldPolicy(fieldName)?.forced;
    }

    /**
     * Fetch the admin Settings Policy for the current user.
     * Backend returns { policies: { field: { locked, forced, forced_value } } }.
     * Failures are non-fatal: treat as "nothing restricted".
     */
    async function fetchSettingsPolicy() {
        if (!token.value) {
            settingsPolicy.value = {};
            return;
        }
        try {
            const response = await apiClient.get('/api/settings-policy/me');
            settingsPolicy.value = response.data?.policies || {};
        } catch (error) {
            console.warn('Could not fetch settings policy.', error);
            settingsPolicy.value = {};
        }
    }

    // --- Actions ---

    // Fetch the current user's token quota status (input/output usage + limits
    // + reset time). Non-fatal: on failure we leave the previous snapshot.
    async function fetchMyTokenQuota() {
        if (!token.value) { myTokenQuota.value = null; return null; }
        isLoadingMyTokenQuota.value = true;
        try {
            const response = await apiClient.get('/api/auth/me/token-quota');
            myTokenQuota.value = response.data;
            return response.data;
        } catch (error) {
            console.warn('Could not fetch token quota.', error);
            return null;
        } finally {
            isLoadingMyTokenQuota.value = false;
        }
    }

    async function fetchMyDiskQuota() {
        if (!token.value) { myDiskQuota.value = null; return null; }
        isLoadingMyDiskQuota.value = true;
        try {
            const response = await apiClient.get('/api/auth/me/disk-quota');
            myDiskQuota.value = response.data;
            return response.data;
        } catch (error) {
            console.warn('Could not fetch disk quota.', error);
            return null;
        } finally {
            isLoadingMyDiskQuota.value = false;
        }
    }

    async function fetchWelcomeInfo() {
        try {
            const welcomeInfoResponse = await apiClient.get('/api/welcome-info');
            funFact.value = welcomeInfoResponse.data.fun_fact;
            try {
                const { useStudiosStore } = await import('./studios');
                useStudiosStore().applyEnabledList(welcomeInfoResponse.data.enabled_studios);
            } catch (studioError) {
                console.warn('Could not apply studio visibility.', studioError);
            }
            welcomeText.value = welcomeInfoResponse.data.welcome_text;
            welcomeSlogan.value = welcomeInfoResponse.data.welcome_slogan;
            welcome_logo_url.value = welcomeInfoResponse.data.welcome_logo_url;
            welcome_fun_fact_color.value = welcomeInfoResponse.data.fun_fact_color;
            welcome_fun_fact_category.value = welcomeInfoResponse.data.fun_fact_category;
            latex_builder_enabled.value = !!welcomeInfoResponse.data.latex_builder_enabled;
            export_to_txt_enabled.value = !!welcomeInfoResponse.data.export_to_txt_enabled;
            export_to_markdown_enabled.value = !!welcomeInfoResponse.data.export_to_markdown_enabled;
            export_to_html_enabled.value = !!welcomeInfoResponse.data.export_to_html_enabled;
            export_to_pdf_enabled.value = !!welcomeInfoResponse.data.export_to_pdf_enabled;
            export_to_docx_enabled.value = !!welcomeInfoResponse.data.export_to_docx_enabled;
            export_to_xlsx_enabled.value = !!welcomeInfoResponse.data.export_to_xlsx_enabled;
            export_to_pptx_enabled.value = !!welcomeInfoResponse.data.export_to_pptx_enabled;
        } catch (e) {
            console.warn("Could not fetch welcome info. Using defaults.");
        }
    }

    async function fetchNewFunFact() {
        if (isFetchingFunFact.value) return;
        isFetchingFunFact.value = true;
        try {
            const welcomeInfoResponse = await apiClient.get('/api/fun-fact');
            funFact.value = welcomeInfoResponse.data.fun_fact;
            welcome_fun_fact_color.value = welcomeInfoResponse.data.color;
            welcome_fun_fact_category.value = welcomeInfoResponse.data.category;
        } finally {
            isFetchingFunFact.value = false;
        }
    }

    async function refreshUser() {
        if (!token.value) return;
        try {
            const response = await apiClient.get('/api/auth/me');
            user.value = response.data;
            if (user.value) {
                const uiStore = useUiStore();
                if (user.value.message_font_size) {
                    uiStore.message_font_size = user.value.message_font_size;
                }
                allow_user_chunking_config.value = user.value.allow_user_chunking_config;
                default_chunk_size.value = user.value.default_chunk_size;
                default_chunk_overlap.value = user.value.default_chunk_overlap;
            }
            return response.data;
        } catch (error) {
            console.error("Failed to refresh user details:", error);
            if (error.response?.status === 401) clearAuthData();
        }
    }

    // --- WebSocket Connection Management ---
    function isTokenExpired(tokenStr) {
        if (!tokenStr) return true;
        try {
            const base64Url = tokenStr.split('.')[1];
            const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
            const payload = JSON.parse(window.atob(base64));
            if (!payload.exp) return false;
            return (Date.now() / 1000) > (payload.exp - 60);
        } catch (e) {
            return true;
        }
    }

    function connectWebSocket() {
        const path = window.location.pathname || '';
        if (path.startsWith('/reset-password') || window.location.hash.includes('reset-password')) {
            return;
        }

        if (!token.value || isTokenExpired(token.value)) {
            if (token.value) {
                console.warn("[WebSocket] Token expired. Aborting connection loop.");
                clearAuthData();
            }
            return;
        }

        if (ws.value && (ws.value.readyState === WebSocket.OPEN || ws.value.readyState === WebSocket.CONNECTING)) {
            return;
        }
        // Cancel any pending retry: opening a second socket would make the
        // previous one "stale", and its close handler used to tear down shared
        // state belonging to the new, healthy socket.
        if (reconnectTimeout) {
            clearTimeout(reconnectTimeout);
            reconnectTimeout = null;
        }

        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const host = import.meta.env.DEV ? 'localhost:9642' : window.location.host;
        const wsUrl = `${protocol}//${host}/ws/dm/${token.value}`;

        console.log(`[WebSocket] Connecting to ${wsUrl}...`);
        // Always drive the lifecycle from this local reference, never from
        // ``ws.value``: the latter may already point at a newer socket.
        const socket = new WebSocket(wsUrl);
        ws.value = socket;

        socket.onopen = () => {
            if (socket !== ws.value) return;
            console.log('[WebSocket] Connected.');
            const uiStore = useUiStore();
            uiStore.setConnectionLost(false);
            if (hasConnectedOnce.value && !wsConnected.value) {
                audioRecovered.play().catch(() => {});
                uiStore.addNotification('Connection recovered', 'success');
            }

            wsConnected.value = true;
            hasConnectedOnce.value = true;
            reconnectAttempts = 0;
            clearTimeout(reconnectTimeout);

            if (heartbeatInterval) clearInterval(heartbeatInterval);
            heartbeatInterval = setInterval(() => {
                if (socket.readyState === WebSocket.OPEN) socket.send("ping");
            }, 30000);
        };

        socket.onmessage = (event) => {
            if (event.data === "pong") return;
            if (socket !== ws.value || socket.readyState !== WebSocket.OPEN) return;

            let data;
            try { data = JSON.parse(event.data); } catch (e) { return; }

            const uiStore = useUiStore();
            const getSocialStore = () => import('./social').then(m => m.useSocialStore());
            const getTasksStore = () => import('./tasks').then(m => m.useTasksStore());
            const getDataStore = () => import('./data').then(m => m.useDataStore());
            const getDiscussionsStore = () => import('./discussions').then(m => m.useDiscussionsStore());

            switch (data.type) {
                case 'init_progress':
                    loadingMessage.value = data.data.message;
                    if (loadingProgress.value < 95) loadingProgress.value += 5;
                    if (data.data.is_error) uiStore.addNotification(data.data.message, 'error');
                    break;
                case 'notification':
                    uiStore.addNotification(
                        data.data.message,
                        data.data.type || 'info',
                        data.data.duration ?? 3000,
                        Boolean(data.data.persistent),
                        data.data.sender ?? null,
                        data.data.icon ?? null,
                        data.data.stableId ?? null,
                        data.data.action ?? null
                    );
                    break;
                case 'new_post':
                    getSocialStore().then(s => s.handleNewPost(data.data));
                    break;
                case 'social_notification':
                    getSocialStore().then(s => {
                        s.unreadNotifications = (s.unreadNotifications || 0) + 1;
                        s.notifications = [data.data, ...(s.notifications || [])];
                    });
                    break;
                case 'post_deleted':
                    getSocialStore().then(s => {
                        if (data.data?.post_id) {
                            s.feedPosts = s.feedPosts.filter(p => String(p.id) !== String(data.data.post_id));
                        }
                    });
                    break;
                case 'new_dm':
                    getSocialStore().then(s => s.handleNewDm(data.data));
                    if (user.value && data.data.sender_id !== user.value.id) {
                        audioChime.play().catch(() => {});
                        if ("Notification" in window && Notification.permission === "granted") {
                            new Notification(`Message from ${data.data.sender_username}`, { body: data.data.content, icon: data.data.sender_icon || '/favicon.ico' });
                        }
                    }
                    break;
                case 'new_comment':
                    getSocialStore().then(s => s.handleNewComment(data.data));
                    break;
                case 'new_friend_request':
                    getSocialStore().then(s => s.handleIncomingFriendRequest(data.data));
                    break;
                case 'friend_online':
                    uiStore.addNotification(`${data.data.username} is now online.`, 'info', 4000, false, null, data.data.icon);
                    break;
                case 'new_shared_discussion':
                    audioChime.play().catch(() => {});
                    getDiscussionsStore().then(async (s) => {
                        await s.fetchSharedWithMe();
                        const isUpdate = data.data.update_type === 'permission_change';
                        const verb = isUpdate ? 'updated permissions for' : 'shared discussion';
                        uiStore.addNotification(
                            `🎁 ${data.data.sender_username || data.data.from_user} ${verb}: '${data.data.discussion_title}'`,
                            'success', 7000, false,
                            data.data.sender_username || data.data.from_user,
                            data.data.sender_icon
                        );
                    });
                    break;
                case 'artefact_shared':
                    audioChime.play().catch(() => {});
                    getDiscussionsStore().then(async (s) => {
                        await s.fetchAllUserArtefacts();
                        if (s.currentDiscussionId) await s.fetchArtefacts(s.currentDiscussionId);
                        uiStore.addNotification(
                            data.data.message || `🎁 ${data.data.sender_username} shared an artefact: ${data.data.artefact_title}`,
                            'success', 7000, false, data.data.sender_username, data.data.sender_icon
                        );
                    });
                    break;
                case 'note_shared':
                case 'note_saved':
                    audioChime.play().catch(() => {});
                    import('./notes').then(async (m) => {
                        await m.useNotesStore().fetchNotes();
                        uiStore.addNotification(
                            data.data.message || `🎁 Research note received: ${data.data.title}`,
                            'success', 7000, false, data.data.sender_username, data.data.sender_icon
                        );
                    });
                    break;
                case 'skill_shared':
                    audioChime.play().catch(() => {});
                    import('./skills').then(async (m) => {
                        await m.useSkillsStore().fetchSkills();
                        uiStore.addNotification(
                            data.data.message || `🎁 AI Skill received: ${data.data.title}`,
                            'success', 7000, false, data.data.sender_username, data.data.sender_icon
                        );
                    });
                    break;
                case 'datastore_shared':
                    audioChime.play().catch(() => {});
                    getDataStore().then(async (ds) => {
                        await ds.fetchDataStores();
                        uiStore.addNotification(
                            data.data.message || `🎁 Data Store shared: ${data.data.datastore_name}`,
                            'success', 7000, false, data.data.sender_username, data.data.sender_icon
                        );
                    });
                    break;
                case 'personality_shared':
                case 'personality_received':
                    audioChime.play().catch(() => {});
                    getDataStore().then(async (ds) => {
                        await ds.fetchPersonalities();
                        uiStore.addNotification(
                            data.data.message || `🎁 AI Persona received: ${data.data.name}`,
                            'success', 7000, false, data.data.sender_username, data.data.sender_icon
                        );
                    });
                    break;
                case 'discussion_updated':
                    getDiscussionsStore().then(async s => {
                        if (data.data?.discussion_id && data.data?.title && s.discussions[data.data.discussion_id]) {
                            s.discussions[data.data.discussion_id].title = data.data.title;
                        }
                        // While a turn is streaming, the live messages already reflect
                        // the newest state: replacing the array here would re-render the
                        // whole conversation on every update (visible flicker) and reset
                        // the scroll position. Skip the heavy refresh until idle.
                        if (s.currentDiscussionId === data.data.discussion_id && !s.generationInProgress) {
                            await s.fetchArtefacts(data.data.discussion_id);
                            await s.fetchContextStatus(data.data.discussion_id);
                            s.refreshActiveDiscussionMessages();
                        }
                        s.loadDiscussions();
                        s.fetchAllUserArtefacts();
                    });
                    break;
                case 'data_zone_processed':
                    getDiscussionsStore().then(s => s.handleDataZoneUpdate(data.data));
                    break;
                case 'skill_saved':
                    import('./skills').then(s => s.useSkillsStore().fetchSkills());
                    uiStore.addNotification(`Skill saved: ${data.data.title}`, 'success');
                    break;
                case 'generation_status':
                    getDiscussionsStore().then(s => s.handleGenerationStatus(data.data));
                    break;
                case 'discussion_images_updated':
                    getDiscussionsStore().then(s => s.handleDiscussionImagesUpdated(data.data));
                    break;
                case 'new_message_from_task':
                    getDiscussionsStore().then(s => s.handleNewMessageFromTask(data.data));
                    break;
                case 'binding_setup_status':
                    import('./admin').then(m => {
                        m.useAdminStore().ttmSetupStatusMessage = data.data.message || '';
                    });
                    break;
                case 'admin_broadcast':
                    uiStore.addNotification(data.data.message, 'broadcast', 0, true, data.data.sender);
                    break;
                case 'task_update':
                    getTasksStore().then(s => s.addTask(data.data));
                    break;
                case 'apps_preview_reload': {
                    // The Apps Studio companion asked to (re)load the app preview
                    // (via its start_app_and_check tool); the workspace listens for
                    // this window event and bumps its iframe key to reload.
                    window.dispatchEvent(new CustomEvent('lollms:apps-preview-reload', {
                        detail: data.data || {},
                    }));
                    break;
                }
                case 'apps_preview_screenshot_request': {
                    // The companion asked for a screenshot of the running preview
                    // (capture_app_screenshot tool); the workspace rasterizes the
                    // iframe and POSTs the PNG back to the server.
                    window.dispatchEvent(new CustomEvent('lollms:apps-preview-screenshot', {
                        detail: data.data || {},
                    }));
                    break;
                }
                case 'apps_preview_interact_request': {
                    // The companion asked to DRIVE the running preview (click,
                    // type, select, eval, snapshot); the workspace performs the
                    // action on the same-origin iframe and POSTs the result back.
                    window.dispatchEvent(new CustomEvent('lollms:apps-preview-interact', {
                        detail: data.data || {},
                    }));
                    break;
                }
                case 'visualizer_video_export_request': {
                    // The Voice Studio companion asked to record the visualizer
                    // into a video (export_visualizer_video tool); the visualizer
                    // workspace records the live stage and uploads the WebM.
                    window.dispatchEvent(new CustomEvent('lollms:visualizer-video-export', {
                        detail: data.data || {},
                    }));
                    break;
                }
                case 'task_input':
                    getTasksStore().then(s => s.handleTaskInput(data.data));
                    break;
                case 'task_end': {
                    getTasksStore().then(ts => {
                        ts.addTask(data.data);
                        const task = data.data;
                        if (task.status === 'completed' && task.result?.status === 'image_generated_in_message') {
                            getDiscussionsStore().then(ds => ds.handleNewMessageFromTask({ discussion_id: task.result.discussion_id, message: task.result.new_message }));
                            uiStore.addNotification(`Image generated.`, 'success');
                        } else if (task.name === 'Generate User Avatar' && task.result?.new_icon_url) {
                            refreshUser();
                            uiStore.addNotification('Avatar updated!', 'success');
                        }
                    });
                    break;
                }
                case 'settings_updated':
                    Promise.all([refreshUser(), fetchWelcomeInfo(), fetchSettingsPolicy()]);
                    break;
                case 'bindings_updated':
                    getDataStore().then(ds => {
                        Promise.all([
                            ds.fetchAvailableLollmsModels(),
                            ds.fetchAvailableTtiModels(),
                            ds.fetchAvailableTtsModels(),
                            ds.fetchAvailableSttModels(),
                            refreshUser()
                        ]);
                    });
                    break;
                case 'dm_deleted':
                    getSocialStore().then(social => {
                        if (social.activeConversations) {
                            const targetId = data.data.conversation_id || data.data.partner_id;
                            if (social.activeConversations[targetId]) {
                                social.activeConversations[targetId].messages = (social.activeConversations[targetId].messages || []).filter(m => m.id !== data.data.message_id);
                            }
                        }
                        if (typeof social.fetchConversations === 'function') social.fetchConversations();
                    });
                    break;
                case 'dm_reaction':
                    getSocialStore().then(social => social.handleDmReaction(data.data));
                    break;
                case 'dm_typing':
                    getSocialStore().then(social => social.handleDmTyping(data.data));
                    break;
                case 'dm_bulk_deleted':
                    getSocialStore().then(social => social.handleDmBulkDeleted(data.data));
                    break;
                case 'dm_cleaned':
                    getSocialStore().then(social => social.handleDmCleaned(data.data));
                    break;
                case 'admin_alert': {
                    // Operational alert pushed by backend/admin_alerts.emit_alert.
                    // Admins-only: the server also targets only admins, but we double-check
                    // so a malformed payload can never leak to a regular user.
                    if (!user.value?.is_admin) break;
                    const alert = data.data || {};
                    const sevMap = { critical: 'error', warning: 'warning', info: 'info' };
                    const sev = sevMap[alert.severity] || 'warning';
                    const label = alert.severity === 'critical' ? '🚨 Critical alert' : '⚠️ Admin alert';

                    // Persistent notification keyed on the alert id. This is the durable
                    // link between the Operational Alerts table and the UI notification
                    // panel: re-deliveries of the same alert (retries, replay on login,
                    // dedupe bursts) collapse into a single entry in the panel.
                    uiStore.addNotification(
                        `${label}: ${alert.title || 'Admin alert'}`,
                        sev,
                        0,                    // 0 = never auto-dismiss (persistent); see NotificationPanel
                        true,                 // persistent
                        alert.related_username || null,
                        null,
                        `admin-alert-${alert.id ?? alert.title ?? 'unknown'}`,
                        { label: 'Open alerts', route: '/admin?section=alerts' }
                    );
                    // Refresh the cached summary and notify any live listener.
                    import('./admin').then((m) => m.useAdminStore().fetchAlertSummary()).catch(() => {});
                    import('../services/eventBus').then((m) => {
                        try { m.default().emit('admin_alert', alert); } catch (e) { /* non-fatal */ }
                    }).catch(() => {});
                    break;
                }
            }
        };

        socket.onclose = (event) => {
            // A close event from a socket that has already been replaced must be
            // ignored entirely. Mutating wsConnected / ws here is what used to
            // turn a single drop into an infinite connect -> close -> connect
            // loop (each flap also re-ran App.vue's re-initialisation).
            if (socket !== ws.value) return;

            const wasConnected = wsConnected.value;
            wsConnected.value = false;
            ws.value = null;
            if (heartbeatInterval) { clearInterval(heartbeatInterval); heartbeatInterval = null; }

            if (wasConnected) {
                const now = Date.now();
                if (now - lastConnectionLostTime > 10000) {
                    audioLost.play().catch(() => {});
                    lastConnectionLostTime = now;
                }
                useUiStore().addNotification('Connection lost', 'error');
            }

            if (event.code === 1008 || event.code === 4003 || isTokenExpired(token.value)) {
                console.error("[WebSocket] Permanent Auth Failure (Code " + event.code + "). Clearing session.");
                useUiStore().addNotification('Your session has expired or the security key changed. Please log in again.', 'error', 10000);
                clearAuthData();
                return;
            }

            if (event.code !== 1000) {
                scheduleReconnect();
            }
        };
    }

    function disconnectWebSocket() {
        wsConnected.value = false;
        reconnectAttempts = 0;
        if (reconnectTimeout) { clearTimeout(reconnectTimeout); reconnectTimeout = null; }
        if (heartbeatInterval) { clearInterval(heartbeatInterval); heartbeatInterval = null; }
        if (ws.value) {
            const socket = ws.value;
            // Detach first so the intentional close cannot schedule a retry.
            ws.value = null;
            socket.onclose = null;
            socket.close(1000, "Logout");
        }
    }

    /**
     * Bounds how long the splash screen may wait on any single bootstrap stage.
     *
     * On a single-worker server (Windows caps uvicorn to 1 worker) the bootstrap
     * fires ~25 requests at once (16 in `loadAllInitialData` alone). A slow or
     * stuck response used to pin the splash until the browser's own timeout —
     * the user saw "Preparing interface… 95%" for minutes. Racing each stage
     * against this deadline guarantees the workspace is revealed, and the late
     * response still lands in its store when it arrives.
     */
    const BOOTSTRAP_STAGE_TIMEOUT_MS = 8000;

    function withStageTimeout(promise, label, timeoutMs = BOOTSTRAP_STAGE_TIMEOUT_MS) {
        let timer;
        const timeout = new Promise((resolve) => {
            timer = setTimeout(() => {
                console.warn(`[auth] Bootstrap stage "${label}" exceeded ${timeoutMs}ms — continuing without waiting.`);
                resolve();
            }, timeoutMs);
        });
        return Promise.race([
            Promise.resolve(promise).catch((e) => {
                console.warn(`[auth] Bootstrap stage "${label}" failed:`, e);
            }),
            timeout,
        ]).finally(() => clearTimeout(timer));
    }

    async function fetchUserAndInitialData() {
        try {
            loadingProgress.value = 10;
            loadingMessage.value = 'Verifying session...';
            await refreshUser();
            await fetchSettingsPolicy();

            if ("Notification" in window && Notification.permission === "default") Notification.requestPermission();

            loadingProgress.value = 20;
            loadingMessage.value = 'Establishing connection...';
            connectWebSocket();

            const { useDiscussionsStore } = await import('./discussions');
            const { useDataStore } = await import('./data');
            const { useSocialStore } = await import('./social');
            const { useMemoriesStore } = await import('./memories');

            const discussionsStore = useDiscussionsStore();
            const dataStore = useDataStore();
            const socialStore = useSocialStore();
            const memoriesStore = useMemoriesStore();

            loadingProgress.value = 30;
            loadingMessage.value = 'Syncing your conversations...';
            await withStageTimeout(Promise.allSettled([
                discussionsStore.loadDiscussions(),
                discussionsStore.fetchSharedWithMe(),
                discussionsStore.fetchDiscussionGroups()
            ]), 'discussions');

            loadingProgress.value = 50;
            loadingMessage.value = 'Loading AI Models & Personalities...';
            await withStageTimeout(dataStore.loadAllInitialData(), 'initial data');

            loadingProgress.value = 75;
            loadingMessage.value = 'Restoring long-term memory...';
            await withStageTimeout(memoriesStore.fetchMemories(), 'memories');

            loadingProgress.value = 85;
            loadingMessage.value = 'Connecting with friends...';
            await withStageTimeout(Promise.allSettled([
                socialStore.fetchFriends(),
                socialStore.fetchConversations(),
                socialStore.fetchUnreadNotificationCount(),
            ]), 'social');

            loadingProgress.value = 95;
            loadingMessage.value = 'Preparing interface...';

            // Everything that follows is *content* hydration, not app bootstrapping.
            // Awaiting it here held the splash at 95% for the whole duration of the
            // last-discussion fetch (a 5-way Promise.all of messages / generation
            // status / data zones / context status / artefacts, plus a studio RAG
            // metadata hydration) — seconds on a single-worker (Windows) server, and
            // indefinitely if any one of those requests stalled. The UI shell is
            // ready now, so reveal it and let the conversation fill in behind it.
            loadingProgress.value = 100;
            loadingMessage.value = 'Done!';

            if (user.value) {
                const uiStore = useUiStore();
                const currentPath = window.location.pathname;

                // Fire-and-forget: errors are surfaced by the individual stores
                // (selectDiscussion notifies on failure), so a rejected promise
                // must not become an unhandled rejection.
                void (async () => {
                    if (currentPath === '/' || currentPath === '') {
                        let targetView = user.value.first_page;
                        // Studio landing pages (notes, image, flow, ...) navigate
                        // straight to their route; the chat/feed family is handled
                        // by setMainView below.
                        const studioRoute = landingRouteFor(targetView);
                        if (studioRoute) {
                            const { default: router } = await import('../router');
                            await router.push(studioRoute);
                            return;
                        }
                        uiStore.setMainView(targetView === 'feed' ? 'feed' : 'chat');

                        if (targetView === 'last_discussion') {
                            const lastId = user.value.last_discussion_id;
                            if (lastId && discussionsStore.sortedDiscussions.some(d => d.id === lastId)) {
                                await discussionsStore.selectDiscussion(lastId, null, true);
                            } else if (discussionsStore.sortedDiscussions.length > 0) {
                                await discussionsStore.selectDiscussion(discussionsStore.sortedDiscussions[0].id, null, true);
                            } else {
                                await discussionsStore.createNewDiscussion();
                            }
                        } else if (targetView === 'new_discussion') {
                            await discussionsStore.createNewDiscussion();
                        }
                    } else {
                        const lastId = user.value.last_discussion_id;
                        if (lastId && discussionsStore.discussions[lastId]) {
                            discussionsStore.currentDiscussionId = lastId;
                        }
                    }
                })().catch((hydrationError) => {
                    console.warn('[auth] Deferred workspace hydration failed:', hydrationError);
                });
            }
            return true;
        } catch (error) {
            clearAuthData();
            return false;
        }
    }

    async function attemptInitialAuth() {
        const path = window.location.pathname || '';
        const isResetPassword = path.startsWith('/reset-password') || window.location.hash.includes('reset-password');
        const isAppSso = path.startsWith('/app/');

        if (isResetPassword) {
            user.value = null;
            token.value = null;
            localStorage.removeItem('lollms-token');
            isAuthenticating.value = false;
            return;
        }

        if (isAppSso) {
            if (token.value) await refreshUser().catch(() => clearAuthData());
            isAuthenticating.value = false;
            return;
        }

        isAuthenticating.value = true;
        loadingProgress.value = 0;
        loadingMessage.value = 'Waking up the hamsters...';

        // Welcome text/logo and the SSO button are cosmetic: their values are
        // only read by the splash/welcome screen and the SSO button. Awaiting
        // them held the boot at 0% for up to 4s whenever the single-worker
        // server was busy, so they are now fired and abandoned - the reactive
        // refs fill in whenever the responses land.
        Promise.allSettled([fetchWelcomeInfo(), fetchSsoClientConfig()]).catch(() => {});

        loadingProgress.value = 10;
        loadingMessage.value = 'Checking credentials...';

        try {
            if (token.value) {
                await fetchUserAndInitialData();
            }
        } catch (error) {
            useUiStore().addNotification('Failed to connect to server.', 'error');
            clearAuthData();
        } finally {
            isAuthenticating.value = false;
        }
    }

    async function login(username, password) {
        try {
            const params = new URLSearchParams();
            params.append('username', username);
            params.append('password', password);

            const response = await apiClient.post(
                '/api/auth/token',
                params,
                { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } }
            );

            if (response.data.email_verification_required) {
                return {
                    email_verification_required: true,
                    temp_token: response.data.temp_token,
                    email_hint: response.data.email_hint
                };
            }

            token.value = response.data.access_token;
            localStorage.setItem('lollms-token', token.value);

            useUiStore().closeModal();
            isAuthenticating.value = true;
            await fetchUserAndInitialData();
            isAuthenticating.value = false;

            return { email_verification_required: false };
        } catch (error) {
            isAuthenticating.value = false;
            const msg = error.response?.data?.detail || 'Login failed.';
            useUiStore().addNotification(msg, 'error');
            throw error;
        }
    }

    async function verifyEmailCode(tempToken, code) {
        try {
            const response = await apiClient.post('/api/auth/verify-email-code', {
                temp_token: tempToken,
                code: code.trim()
            });

            token.value = response.data.access_token;
            localStorage.setItem('lollms-token', token.value);

            useUiStore().closeModal();
            isAuthenticating.value = true;
            await fetchUserAndInitialData();
            isAuthenticating.value = false;
            useUiStore().addNotification('Authentication verified successfully!', 'success');
        } catch (error) {
            const msg = error.response?.data?.detail || 'Verification code failed.';
            useUiStore().addNotification(msg, 'error');
            throw error;
        }
    }

    async function resendVerificationCode(tempToken) {
        try {
            const response = await apiClient.post('/api/auth/resend-verification-code', {
                temp_token: tempToken
            });
            useUiStore().addNotification(response.data.message || 'Verification code resent.', 'info');
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to resend code.';
            useUiStore().addNotification(msg, 'error');
            throw error;
        }
    }

    function clearAuthData() {
        user.value = null;
        token.value = null;
        settingsPolicy.value = {};
        myTokenQuota.value = null;
        myDiskQuota.value = null;
        localStorage.removeItem('lollms-token');
        disconnectWebSocket();
    }

    async function logout() {
        if (!isAuthenticated.value) return;

        await apiClient.post('/api/auth/logout').catch(() => {});
        clearAuthData();

        const { useDiscussionsStore } = await import('./discussions');
        const { useDataStore } = await import('./data');
        const { useSocialStore } = await import('./social');
        const { useTasksStore } = await import('./tasks');
        const { useMemoriesStore } = await import('./memories');
        const { useSkillsStore } = await import('./skills');

        useDiscussionsStore().$reset();
        useDataStore().$reset();
        useSocialStore().$reset();
        useTasksStore().$reset();
        useMemoriesStore().$reset();
        useSkillsStore().$reset();

        useUiStore().closeModal();
        window.location.href = '/';
    }

    async function ssoLoginWithPassword(clientId, username, password) {
        await login(username, password);
        return await ssoAuthorizeApplication(clientId);
    }

    async function ssoAuthorizeApplication(clientId) {
        const formData = new FormData();
        formData.append('client_id', clientId);
        const response = await apiClient.post('/api/sso/authorize', formData);
        return { access_token: response.data.access_token, redirect_uri: response.data.sso_redirect_uri };
    }

    async function register(registrationData) {
        try {
            const adminStatusResponse = await apiClient.get('/api/auth/admin_status');
            const isAdminExists = adminStatusResponse.data.admin_exists;
            const endpoint = isAdminExists ? '/api/auth/register' : '/api/auth/create_first_admin';
            await apiClient.post(endpoint, registrationData);

            if (!isAdminExists) await login(registrationData.username, registrationData.password);
            else {
                useUiStore().addNotification('Registration successful!', 'success');
                useUiStore().closeModal('register');
                useUiStore().openModal('login');
            }
        } catch (error) { throw error; }
    }

    async function updateUserProfile(profileData) {
        const response = await apiClient.put('/api/auth/me', profileData);
        user.value = { ...user.value, ...response.data };
        useUiStore().addNotification('Profile updated.', 'success');
    }

    async function updateUserPreferences(preferences, notify = true) {
        // Admin Settings Policy guard: strip any locked/forced field so a stale
        // client can never overwrite an admin pin. Warn once if an attempt was blocked.
        const uiStoreGuard = useUiStore();
        const blocked = Object.keys(preferences).filter((k) => isFieldLocked(k));
        if (blocked.length > 0) {
            for (const key of blocked) delete preferences[key];
            uiStoreGuard.addNotification(
                `This setting is managed by an administrator and cannot be changed: ${blocked.join(', ')}`,
                'warning'
            );
            if (Object.keys(preferences).length === 0) return;
        }

        if (user.value) {
            let isActualChange = false;
            for (const [key, value] of Object.entries(preferences)) {
                const currentVal = user.value[key];
                if (value !== null && typeof value === 'object') {
                    try {
                        if (JSON.stringify(currentVal) !== JSON.stringify(value)) {
                            isActualChange = true;
                            break;
                        }
                    } catch (e) { isActualChange = true; break; }
                }
                else if (currentVal !== value) {
                    isActualChange = true;
                    break;
                }
            }
            if (!isActualChange) return;
        }

        const uiStore = useUiStore();

        // 1. Optimistic Update
        if (user.value) {
            user.value = { ...user.value, ...preferences };
        }

        try {
            const response = await apiClient.put('/api/auth/me', preferences);
            if (user.value) {
                const merged = { ...user.value, ...response.data };
                for (const [key, value] of Object.entries(preferences)) {
                    const serverVal = response.data?.[key];
                    if (serverVal === undefined || serverVal === null) {
                        merged[key] = value;
                    } else if (
                        serverVal !== value &&
                        typeof value !== 'object' &&
                        value !== null
                    ) {
                        console.warn('[auth] preference drift:', key, 'sent', value, 'server returned', serverVal);
                        merged[key] = value;
                    }
                }
                user.value = merged;
                if (preferences.message_font_size) uiStore.message_font_size = preferences.message_font_size;
            }
            if (notify) uiStore.addNotification('Settings saved.', 'success');
        } catch (err) {
            console.error("Failed to update preferences:", err);
            if (notify) uiStore.addNotification('Failed to save settings.', 'error');
            throw err;
        }
    }

    async function changePassword(passwordData) {
        await apiClient.post('/api/auth/change-password', passwordData);
        useUiStore().addNotification('Password changed.', 'success');
    }

    async function generateAvatar(prompt) {
        const response = await apiClient.post('/api/auth/me/generate-icon', { prompt });
        const { useTasksStore } = await import('./tasks');
        useTasksStore().addTask(response.data);
        return response.data;
    }

    async function fetchSsoClientConfig() {
        try {
            const response = await apiClient.get('/api/sso-client/config');
            ssoClientConfig.value = response.data;
        } catch (e) {
            ssoClientConfig.value = { enabled: false, display_name: 'Login with SSO', icon_url: '' };
        }
    }

    return {
        user, token, isAuthenticating, isAuthenticated, isAdmin,
        settingsPolicy, fieldPolicy, isFieldLocked, isFieldForced, fetchSettingsPolicy,
        myTokenQuota, isLoadingMyTokenQuota, fetchMyTokenQuota,
        myDiskQuota, isLoadingMyDiskQuota, fetchMyDiskQuota,
        loadingMessage, loadingProgress, funFact, welcomeText, welcomeSlogan, welcome_logo_url, welcome_fun_fact_color, welcome_fun_fact_category, wsConnected,
        ssoClientConfig, isFetchingFunFact,
        latex_builder_enabled, export_to_txt_enabled, export_to_markdown_enabled, export_to_html_enabled, export_to_pdf_enabled, export_to_docx_enabled, export_to_xlsx_enabled, export_to_pptx_enabled,
        allow_user_chunking_config, default_chunk_size, default_chunk_overlap,
        attemptInitialAuth, login, verifyEmailCode, resendVerificationCode, register, logout, fetchWelcomeInfo, fetchNewFunFact,
        updateUserProfile, updateUserPreferences, changePassword,
        ssoLoginWithPassword, ssoAuthorizeApplication,
        refreshUser, generateAvatar, fetchSsoClientConfig, connectWebSocket, disconnectWebSocket
    };
});
import { defineStore } from 'pinia';
import { ref, reactive, computed, watch } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';
import { useTasksStore } from './tasks'; 
import useEventBus from '../services/eventBus';

// Helper to persist filters
function getStoredFilters(key, defaults) {
    try {
        const stored = localStorage.getItem(key);
        if (stored) {
            const parsed = JSON.parse(stored);
            return { ...defaults, ...parsed };
        }
    } catch (e) {
        localStorage.removeItem(key); 
    }
    return defaults;
}

const castSettingValue = (value, type) => {
    if (type === 'boolean') {
        if (typeof value === 'string') return value.toLowerCase() === 'true';
        return !!value;
    }
    if (type === 'integer') {
        const intVal = parseInt(value, 10);
        return isNaN(intVal) ? null : intVal;
    }
    if (type === 'float') {
        const floatVal = parseFloat(value);
        return isNaN(floatVal) ? null : floatVal;
    }
    return value;
};

export const useAdminStore = defineStore('admin', () => {
    const uiStore = useUiStore();
    const tasksStore = useTasksStore();
    const { on } = useEventBus();

    // Dashboard & Users
    const dashboardStats = ref(null);
    const isLoadingDashboardStats = ref(false);
    const allUsers = ref([]);
    const isLoadingUsers = ref(false);

    // Admin operational alerts summary: { total, open, critical, warning, info, by_category }
    const alertSummary = ref({ total: 0, open: 0, critical: 0, warning: 0, info: 0, by_category: {} });
    const isLoadingAlertSummary = ref(false);
    
    // Services State
    const serviceStats = ref(null);
    const isLoadingServiceStats = ref(false);

    // Global Settings
    const globalSettings = ref([]);
    const isLoadingSettings = ref(false);
    const aiBotSettings = ref(null);
    const isLoadingAiBotSettings = ref(false);
    
    // Bindings
    const bindings = ref([]);
    const isLoadingBindings = ref(false);
    const availableBindingTypes = ref([]);
    
    const ttiBindings = ref([]);
    const isLoadingTtiBindings = ref(false);
    const availableTtiBindingTypes = ref([]);
    
    const ttsBindings = ref([]);
    const isLoadingTtsBindings = ref(false);
    const availableTtsBindingTypes = ref([]);
    
    const sttBindings = ref([]);
    const isLoadingSttBindings = ref(false);
    const availableSttBindingTypes = ref([]);
    
    // TTV and TTM State Definitions
    const ttvBindings = ref([]);
    const isLoadingTtvBindings = ref(false);
    const availableTtvBindingTypes = ref([]);
    
    const ttmBindings = ref([]);
    const isLoadingTtmBindings = ref(false);
    const availableTtmBindingTypes = ref([]);
    const isLoadingAvailableTtmBindingTypes = ref(false);

    // Secret-provider bindings (lollms_client secret_bindings family)
    const secretsBindings = ref([]);
    const isLoadingSecretsBindings = ref(false);
    const availableSecretsBindingTypes = ref([]);
    const isLoadingAvailableSecretsBindingTypes = ref(false);
    const secretsSetupStatusMessage = ref('');
    const ttmSetupStatusMessage = ref('');
    
    const ragBindings = ref([]);
    const isLoadingRagBindings = ref(false);
    const availableRagBindingTypes = ref([]);
    const availableRagVectorizers = ref([]);

    // Zoos
    const zooRepositories = ref([]);
    const isLoadingZooRepositories = ref(false);
    const mcpZooRepositories = ref([]);
    const isLoadingMcpZooRepositories = ref(false);
    const promptZooRepositories = ref([]);
    const isLoadingPromptZooRepositories = ref(false);
    const personalityZooRepositories = ref([]);
    const isLoadingPersonalityZooRepositories = ref(false);
    const zooApps = ref({ items: [], total: 0, pages: 1, categories: [] });
    const isLoadingZooApps = ref(false);
    const zooMcps = ref({ items: [], total: 0, pages: 1, categories: [] });
    const isLoadingZooMcps = ref(false);
    const zooPrompts = ref({ items: [], total: 0, pages: 1, categories: [] });
    const isLoadingZooPrompts = ref(false);
    const zooPersonalities = ref({ items: [], total: 0, pages: 1, categories: [] });
    const isLoadingZooPersonalities = ref(false);
    const zooSkills = ref({ items: [], total: 0, pages: 1, categories: [] });
    const isLoadingZooSkills = ref(false);
    const skillZooRepositories = ref([]);
    const isLoadingSkillZooRepositories = ref(false);
    const installedApps = ref([]);
    const isLoadingInstalledApps = ref(false);

    // System & Content
    const systemStatus = ref(null);
    const isLoadingSystemStatus = ref(false);
    const connectedUsers = ref([]);
    const isLoadingConnectedUsers = ref(false);
    const serverInfo = ref(null);
    const isLoadingServerInfo = ref(false);
    const globalGenerationStats = ref(null);
    const isLoadingGlobalGenerationStats = ref(false);
    const modelUsageStats = ref([]);
    const isLoadingModelUsageStats = ref(false);
    // Top users leaderboard (per source & metric). Params cached so a re-open
    // of the dashboard can refresh with the last-selected filters.
    const topUsers = ref([]);
    const isLoadingTopUsers = ref(false);
    const topUsersParams = ref({ source: null, metric: 'total_tokens', days: 0, limit: 10 });
    const funFacts = ref([]);
    const isLoadingFunFacts = ref(false);
    const funFactCategories = ref([]);
    const isLoadingFunFactCategories = ref(false);
    const newsArticles = ref([]);
    const isLoadingNewsArticles = ref(false);
    const isImporting = ref(false);
    const isEnhancingEmail = ref(false);
    const adminAvailableLollmsModels = ref([]);
    const isLoadingLollmsModels = ref(false);
    const systemLogs = ref([]);
    const isLoadingSystemLogs = ref(false);

    // Process (stdout/stderr) logs — the server's own console output, tee'd
    // into a bounded in-memory buffer by backend.log_buffer. Distinct from
    // systemLogs (background task logs). Filtered by a selectable time window.
    const processLogs = ref([]);
    const isLoadingProcessLogs = ref(false);
    const processLogsParams = ref({ hours: 24, limit: 500, level: null, source: null });
    const processLogsMeta = ref({ window_hours: 24, total_in_buffer: 0, count: 0 });
    
    // Requirements
    const systemRequirements = ref([]);
    const isLoadingRequirements = ref(false);

    const appFilters = reactive(getStoredFilters('lollms-app-filters', {
        searchQuery: '', selectedCategory: 'All', installationStatusFilter: 'All', selectedRepository: 'All', sortKey: 'last_update_date', sortOrder: 'desc', currentPage: 1, pageSize: 24
    }));
    const mcpFilters = reactive(getStoredFilters('lollms-mcp-filters', {
        searchQuery: '', selectedCategory: 'All', installationStatusFilter: 'All', selectedRepository: 'All', sortKey: 'last_update_date', sortOrder: 'desc', currentPage: 1, pageSize: 24
    }));
    const promptFilters = reactive(getStoredFilters('lollms-prompt-filters', {
        searchQuery: '', selectedCategory: 'All', installationStatusFilter: 'All', selectedRepository: 'All', sortKey: 'name', sortOrder: 'asc', currentPage: 1, pageSize: 24
    }));
    const personalityFilters = reactive(getStoredFilters('lollms-personality-filters', {
        searchQuery: '', selectedCategory: 'All', installationStatusFilter: 'All', selectedRepository: 'All', sortKey: 'name', sortOrder: 'asc', currentPage: 1, pageSize: 24
    }));
    const skillFilters = reactive(getStoredFilters('lollms-skill-filters', {
        searchQuery: '', selectedCategory: 'All', installationStatusFilter: 'All', selectedRepository: 'All', sortKey: 'name', sortOrder: 'asc', currentPage: 1, pageSize: 24
    }));

    // --- ACTIONS & FUNCTIONS (Declared BEFORE computeds/watchers) ---
    async function fetchDashboardStats() { 
        isLoadingDashboardStats.value = true; 
        try { const response = await apiClient.get('/api/admin/stats'); dashboardStats.value = response.data; } 
        catch { dashboardStats.value = null; } 
        finally { isLoadingDashboardStats.value = false; } 
    }

    // Update the cached alert summary (called by the WS handler and the panel).
    function setAlertSummary(summaryData) {
        if (summaryData && typeof summaryData === 'object') {
            alertSummary.value = summaryData;
        }
    }

    // Fetch the alert summary; failures keep the previous snapshot (non-fatal).
    async function fetchAlertSummary() {
        if (isLoadingAlertSummary.value) return;
        isLoadingAlertSummary.value = true;
        try {
            const { data } = await apiClient.get('/api/admin/alerts/summary');
            if (data) alertSummary.value = data;
        } catch (e) {
            // Silent: the banner simply won't update on failure.
        } finally {
            isLoadingAlertSummary.value = false;
        }
    }

    async function fetchConnectedUsers() { 
        isLoadingConnectedUsers.value = true; 
        try { const response = await apiClient.get('/api/admin/ws-connections'); connectedUsers.value = response.data; } 
        catch { connectedUsers.value = []; } 
        finally { isLoadingConnectedUsers.value = false; } 
    }

    // Fetches the 30-day global telemetry feed consumed by GlobalStatsChart.
    //
    // ``force`` is respected so:
    //   * First mount / first Overview open  -> cache-miss, will fetch.
    //   * Manual "Refresh" button on the tab -> passes ``force=true`` so the
    //     chart actually updates (the old unconditional early-return made
    //     the refresh a silent no-op).
    // A failed request clears the cache so the next refresh retries cleanly
    // instead of caching a null and short-circuiting forever.
    async function fetchGlobalGenerationStats(force = false) {
        if (!force && globalGenerationStats.value) return;
        isLoadingGlobalGenerationStats.value = true;
        try {
            const response = await apiClient.get('/api/admin/global-generation-stats');
            globalGenerationStats.value = response.data || null;
        } catch (error) {
            console.error('Failed to fetch global generation stats:', error);
            globalGenerationStats.value = null;
        } finally {
            isLoadingGlobalGenerationStats.value = false;
        }
    }

    async function fetchSystemStatus() { 
        isLoadingSystemStatus.value = true; 
        try { const response = await apiClient.get('/api/admin/system-status'); systemStatus.value = response.data; } 
        finally { isLoadingSystemStatus.value = false; } 
    }

    async function fetchSystemLogs(force = false) { 
        if (!force && systemLogs.value.length > 0) return;
        isLoadingSystemLogs.value = true; 
        try { const response = await apiClient.get('/api/admin/system/logs'); systemLogs.value = response.data; } 
        catch (error) { uiStore.addNotification('Failed to fetch system logs.', 'error'); } 
        finally { isLoadingSystemLogs.value = false; } 
    }

    // Fetch captured process stdout/stderr logs. ``overrides`` merges into the
    // cached params so callers can pivot one axis (e.g. time window) without
    // repeating the rest of the filter state. A failed request clears the list
    // so the panel renders its explicit empty state instead of stale data.
    async function fetchProcessLogs(overrides = {}) {
        const merged = { ...processLogsParams.value, ...overrides };
        processLogsParams.value = merged;
        isLoadingProcessLogs.value = true;
        try {
            const params = { hours: merged.hours, limit: merged.limit };
            if (merged.level) params.level = merged.level;
            if (merged.source) params.source = merged.source;
            const { data } = await apiClient.get('/api/admin/system/process-logs', { params });
            processLogs.value = Array.isArray(data?.entries) ? data.entries : [];
            processLogsMeta.value = {
                window_hours: data?.window_hours ?? merged.hours,
                total_in_buffer: data?.total_in_buffer ?? 0,
                count: data?.count ?? 0,
            };
        } catch (error) {
            console.error('Failed to fetch process logs:', error);
            processLogs.value = [];
        } finally {
            isLoadingProcessLogs.value = false;
        }
    }

    async function clearProcessLogs() {
        await apiClient.post('/api/admin/system/process-logs/clear');
        processLogs.value = [];
        processLogsMeta.value = { ...processLogsMeta.value, total_in_buffer: 0, count: 0 };
        uiStore.addNotification('Process log buffer cleared.', 'success');
    }

    // `force` lets the dashboard refresh the (cached) server/HTTPS snapshot —
    // without it the early return made the card's refresh button a no-op.
    async function fetchServerInfo(force = false) { 
        if (!force && serverInfo.value) return;
        isLoadingServerInfo.value = true; 
        try { const response = await apiClient.get('/api/admin/server-info'); serverInfo.value = response.data; } 
        finally { isLoadingServerInfo.value = false; } 
    }

    async function fetchModelUsageStats() { 
        isLoadingModelUsageStats.value = true; 
        try { const response = await apiClient.get('/api/admin/model-usage-stats'); modelUsageStats.value = response.data || []; } 
        catch (error) { console.error("Failed to fetch model usage stats:", error); modelUsageStats.value = []; } 
        finally { isLoadingModelUsageStats.value = false; } 
    }

    // Fetches the top users leaderboard. ``overrides`` merges into the cached
    // params so callers can pivot on one axis (e.g. flip source) without
    // repeating the rest of the filter state.
    async function fetchTopUsers(overrides = {}) {
        const merged = { ...topUsersParams.value, ...overrides };
        topUsersParams.value = merged;
        isLoadingTopUsers.value = true;
        try {
            const params = {
                metric: merged.metric,
                limit: merged.limit,
                days: merged.days,
            };
            if (merged.source) params.source = merged.source;
            const response = await apiClient.get('/api/admin/top-users', { params });
            topUsers.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            // Surface the failure instead of silently emptying the leaderboard.
            // A silent catch made the "Top Users" tab look permanently empty with
            // no clue why the request failed.
            const detail = error?.response?.data?.detail || error?.message || 'Unknown error';
            console.error("Failed to fetch top users:", detail, error);
            uiStore.addNotification(`Failed to load top users: ${detail}`, 'error');
            topUsers.value = [];
        } finally {
            isLoadingTopUsers.value = false;
        }
    }

    // Lazily fetch one user's usage-over-time series for the Top Users accordion.
    // Keyed by user_id so each expanded row caches its own series; repeated
    // expansions reuse the cached series unless ``force`` is set.
    const userUsageTimelines = reactive({});
    const userUsageTimelineLoading = reactive({});

    async function fetchUserUsageTimeline(userId, overrides = {}, force = false) {
        if (userId === null || userId === undefined) return [];
        if (!force && Array.isArray(userUsageTimelines[userId])) {
            return userUsageTimelines[userId];
        }
        userUsageTimelineLoading[userId] = true;
        try {
            // Reuse the same source/days selection as the leaderboard so the
            // expansion reflects exactly the filters the admin is viewing.
            const params = {
                metric: topUsersParams.value.metric,
                days: topUsersParams.value.days,
                granularity: (topUsersParams.value.days > 0 && topUsersParams.value.days <= 2) ? 'hour' : 'day',
            };
            if (topUsersParams.value.source) params.source = topUsersParams.value.source;
            const { data } = await apiClient.get(`/api/admin/top-users/${userId}/timeline`, { params });
            const series = Array.isArray(data) ? data : [];
            userUsageTimelines[userId] = series;
            return series;
        } catch (error) {
            const detail = error?.response?.data?.detail || error?.message || 'Unknown error';
            console.error('Failed to fetch user usage timeline:', detail, error);
            uiStore.addNotification(`Failed to load usage timeline: ${detail}`, 'error');
            userUsageTimelines[userId] = [];
            return [];
        } finally {
            userUsageTimelineLoading[userId] = false;
        }
    }

    // Drop all cached per-user timelines (e.g. when the leaderboard filters
    // change, the previously computed series are stale).
    function clearUserUsageTimelines() {
        clearUserUsageDetails();
        for (const key of Object.keys(userUsageTimelines)) delete userUsageTimelines[key];
    }

    async function fetchGlobalSettings(force = false) { 
        if (!force && globalSettings.value.length > 0) return;
        isLoadingSettings.value = true; 
        try { const response = await apiClient.get('/api/admin/settings'); globalSettings.value = response.data.map(s => ({ ...s, value: castSettingValue(s.value, s.type) })); } 
        finally { isLoadingSettings.value = false; } 
    }

    async function updateGlobalSettings(configs) { 
        await apiClient.put('/api/admin/settings', { configs }); 
        await fetchGlobalSettings(true); 
        uiStore.addNotification('Settings updated.', 'success'); 
    }

    async function fetchAiBotSettings(force = false) { 
        if (!force && aiBotSettings.value) return;
        isLoadingAiBotSettings.value = true; 
        try { const response = await apiClient.get('/api/admin/ai-bot-settings'); aiBotSettings.value = response.data; } 
        finally { isLoadingAiBotSettings.value = false; } 
    }

    async function updateAiBotSettings(settingsData) { 
        const response = await apiClient.put('/api/admin/ai-bot-settings', settingsData); 
        aiBotSettings.value = response.data; 
        uiStore.addNotification('AI Bot user settings updated.', 'success'); 
    }

    async function forceAllUsersConfig(payload) {
        try {
            const res = await apiClient.post('/api/admin/system/force-all-users-config', payload);
            uiStore.addNotification(res.data.message, 'success');
            return true;
        } catch (e) {
            console.error(e);
            return false;
        }
    }

    async function fetchServiceDashboard() {
        isLoadingServiceStats.value = true;
        try {
            const res = await apiClient.get('/api/admin/services/dashboard');
            serviceStats.value = res.data;
        } finally {
            isLoadingServiceStats.value = false;
        }
    }

    async function resetServiceUsage() {
        await apiClient.post('/api/admin/services/reset-usage');
        await fetchServiceDashboard();
        uiStore.addNotification('Usage statistics reset.', 'success');
    }

    async function createBackup(password) { const response = await apiClient.post('/api/admin/backup/create', { password }); tasksStore.addTask(response.data); return response.data; }
    async function analyzeSystemLogs() { try { const response = await apiClient.post('/api/admin/system/analyze-logs'); tasksStore.addTask(response.data); return response.data; } catch (error) { uiStore.addNotification('Failed to start log analysis.', 'error'); throw error; } }
    async function purgeUnusedUploads() { const response = await apiClient.post('/api/admin/purge-unused-uploads'); tasksStore.addTask(response.data); }

    async function triggerBatchModeration() {
        const response = await apiClient.post('/api/admin/trigger-moderation');
        tasksStore.addTask(response.data);
    }
    
    async function triggerFullRemoderation() {
        const response = await apiClient.post('/api/admin/trigger-full-remoderation');
        tasksStore.addTask(response.data);
    }
    
    async function sanitizeDatabase() {
        const response = await apiClient.post('/api/admin/security/sanitize-content');
        tasksStore.addTask(response.data);
    }

    async function broadcastMessage(message) { await apiClient.post('/api/admin/broadcast', { message }); }
    async function killProcess(pid) { await apiClient.post('/api/admin/system/kill-process', { pid }); uiStore.addNotification(`Process ${pid} killed.`, 'success'); fetchSystemStatus(); }

    // Bindings Actions
    async function fetchBindings(force = false) { if (!force && bindings.value.length > 0) return; isLoadingBindings.value = true; try { const r = await apiClient.get('/api/admin/bindings'); bindings.value = r.data; } finally { isLoadingBindings.value = false; } }
    async function fetchAvailableBindingTypes(force = false) { if (!force && availableBindingTypes.value.length > 0) return; const r = await apiClient.get('/api/admin/bindings/available_types'); availableBindingTypes.value = r.data; }
    async function addBinding(payload) { const r = await apiClient.post('/api/admin/bindings', payload); bindings.value.push(r.data); uiStore.addNotification(`Binding '${r.data.alias}' created.`, 'success'); }
    async function updateBinding(id, payload) { const r = await apiClient.put(`/api/admin/bindings/${id}`, payload); const i = bindings.value.findIndex(b => b.id === id); if (i !== -1) bindings.value[i] = r.data; uiStore.addNotification(`Binding '${r.data.alias}' updated.`, 'success'); }
    async function deleteBinding(id) { await apiClient.delete(`/api/admin/bindings/${id}`); bindings.value = bindings.value.filter(b => b.id !== id); uiStore.addNotification('Binding deleted.', 'success'); }
    
    // TTI
    async function fetchTtiBindings(force = false) { if (!force && ttiBindings.value.length > 0) return; isLoadingTtiBindings.value = true; try { const r = await apiClient.get('/api/admin/tti-bindings'); ttiBindings.value = r.data; } finally { isLoadingTtiBindings.value = false; } }
    async function fetchAvailableTtiBindingTypes(force = false) { if (!force && availableTtiBindingTypes.value.length > 0) return; const r = await apiClient.get('/api/admin/tti-bindings/available_types'); availableTtiBindingTypes.value = Array.isArray(r.data) ? r.data : []; }
    async function addTtiBinding(payload) { const r = await apiClient.post('/api/admin/tti-bindings', payload); ttiBindings.value.push(r.data); uiStore.addNotification(`TTI Binding '${r.data.alias}' created.`, 'success'); }
    async function updateTtiBinding(id, payload) { const r = await apiClient.put(`/api/admin/tti-bindings/${id}`, payload); const i = ttiBindings.value.findIndex(b => b.id === id); if (i !== -1) ttiBindings.value[i] = r.data; uiStore.addNotification(`TTI Binding '${r.data.alias}' updated.`, 'success'); }
    async function deleteTtiBinding(id) { await apiClient.delete(`/api/admin/tti-bindings/${id}`); ttiBindings.value = ttiBindings.value.filter(b => b.id !== id); uiStore.addNotification('TTI Binding deleted.', 'success'); }
    
    // TTS
    async function fetchTtsBindings(force = false) { if (!force && ttsBindings.value.length > 0) return; isLoadingTtsBindings.value = true; try { const r = await apiClient.get('/api/admin/tts-bindings'); ttsBindings.value = r.data; } finally { isLoadingTtsBindings.value = false; } }
    async function fetchAvailableTtsBindingTypes(force = false) { if (!force && availableTtsBindingTypes.value.length > 0) return; const r = await apiClient.get('/api/admin/tts-bindings/available_types'); availableTtsBindingTypes.value = Array.isArray(r.data) ? r.data : []; }
    async function addTtsBinding(payload) { const r = await apiClient.post('/api/admin/tts-bindings', payload); ttsBindings.value.push(r.data); uiStore.addNotification(`TTS Binding '${r.data.alias}' created.`, 'success'); }
    async function updateTtsBinding(id, payload) { const r = await apiClient.put(`/api/admin/tts-bindings/${id}`, payload); const i = ttsBindings.value.findIndex(b => b.id === id); if (i !== -1) ttsBindings.value[i] = r.data; uiStore.addNotification(`TTS Binding '${r.data.alias}' updated.`, 'success'); }
    async function deleteTtsBinding(id) { await apiClient.delete(`/api/admin/tts-bindings/${id}`); ttsBindings.value = ttsBindings.value.filter(b => b.id !== id); uiStore.addNotification('TTS Binding deleted.', 'success'); }
    
    // STT
    async function fetchSttBindings(force = false) { if (!force && sttBindings.value.length > 0) return; isLoadingSttBindings.value = true; try { const r = await apiClient.get('/api/admin/stt-bindings'); sttBindings.value = r.data; } finally { isLoadingSttBindings.value = false; } }
    async function fetchAvailableSttBindingTypes(force = false) { if (!force && availableSttBindingTypes.value.length > 0) return; const r = await apiClient.get('/api/admin/stt-bindings/available_types'); availableSttBindingTypes.value = Array.isArray(r.data) ? r.data : []; }
    async function addSttBinding(payload) { const r = await apiClient.post('/api/admin/stt-bindings', payload); sttBindings.value.push(r.data); uiStore.addNotification(`STT Binding '${r.data.alias}' created.`, 'success'); }
    async function updateSttBinding(id, payload) { const r = await apiClient.put(`/api/admin/stt-bindings/${id}`, payload); const i = sttBindings.value.findIndex(b => b.id === id); if (i !== -1) sttBindings.value[i] = r.data; uiStore.addNotification(`STT Binding '${r.data.alias}' updated.`, 'success'); }
    async function deleteSttBinding(id) { await apiClient.delete(`/api/admin/stt-bindings/${id}`); sttBindings.value = sttBindings.value.filter(b => b.id !== id); uiStore.addNotification('STT Binding deleted.', 'success'); }
    
    // TTV
    async function fetchTtvBindings(force = false) { if (!force && ttvBindings.value.length > 0) return; isLoadingTtvBindings.value = true; try { const r = await apiClient.get('/api/admin/ttv-bindings'); ttvBindings.value = r.data; } finally { isLoadingTtvBindings.value = false; } }
    async function fetchAvailableTtvBindingTypes(force = false) { 
        if (!force && availableTtvBindingTypes.value.length > 0) return; 
        try {
            const r = await apiClient.get('/api/admin/ttv-bindings/available_types'); 
            availableTtvBindingTypes.value = Array.isArray(r.data) ? r.data : []; 
        } catch (e) {
            console.error("Failed to fetch available TTV binding types:", e);
            availableTtvBindingTypes.value = [];
        }
    }
    async function addTtvBinding(payload) { const r = await apiClient.post('/api/admin/ttv-bindings', payload); ttvBindings.value.push(r.data); uiStore.addNotification(`TTV Binding '${r.data.alias}' created.`, 'success'); }
    async function updateTtvBinding(id, payload) { const r = await apiClient.put(`/api/admin/ttv-bindings/${id}`, payload); const i = ttvBindings.value.findIndex(b => b.id === id); if (i !== -1) ttvBindings.value[i] = r.data; uiStore.addNotification(`TTV Binding '${r.data.alias}' updated.`, 'success'); }
    async function deleteTtvBinding(id) { await apiClient.delete(`/api/admin/ttv-bindings/${id}`); ttvBindings.value = ttvBindings.value.filter(b => b.id !== id); uiStore.addNotification('TTV Binding deleted.', 'success'); }

    // TTM
    async function fetchTtmBindings(force = false) { if (!force && ttmBindings.value.length > 0) return; isLoadingTtmBindings.value = true; try { const r = await apiClient.get('/api/admin/ttm-bindings'); ttmBindings.value = r.data; } finally { isLoadingTtmBindings.value = false; } }
    async function fetchAvailableTtmBindingTypes(force = false) { 
        if (!force && availableTtmBindingTypes.value.length > 0) return; 
        isLoadingAvailableTtmBindingTypes.value = true;
        try {
            const r = await apiClient.get('/api/admin/ttm-bindings/available_types'); 
            availableTtmBindingTypes.value = Array.isArray(r.data) ? r.data : []; 
            ttmSetupStatusMessage.value = '';
        } catch (e) {
            console.error("Failed to fetch available TTM binding types:", e);
            availableTtmBindingTypes.value = [];
        } finally {
            isLoadingAvailableTtmBindingTypes.value = false;
        }
    }
    async function addTtmBinding(payload) { const r = await apiClient.post('/api/admin/ttm-bindings', payload); ttmBindings.value.push(r.data); uiStore.addNotification(`TTM Binding '${r.data.alias}' created.`, 'success'); }
    async function updateTtmBinding(id, payload) { const r = await apiClient.put(`/api/admin/ttm-bindings/${id}`, payload); const i = ttmBindings.value.findIndex(b => b.id === id); if (i !== -1) ttmBindings.value[i] = r.data; uiStore.addNotification(`TTM Binding '${r.data.alias}' updated.`, 'success'); }
    async function deleteTtmBinding(id) { await apiClient.delete(`/api/admin/ttm-bindings/${id}`); ttmBindings.value = ttmBindings.value.filter(b => b.id !== id); uiStore.addNotification('TTM Binding deleted.', 'success'); }

    // Secrets
    async function fetchSecretsBindings(force = false) { if (!force && secretsBindings.value.length > 0) return; isLoadingSecretsBindings.value = true; try { const r = await apiClient.get('/api/admin/secrets-bindings'); secretsBindings.value = r.data; } finally { isLoadingSecretsBindings.value = false; } }
    async function fetchAvailableSecretsBindingTypes(force = false) {
        if (!force && availableSecretsBindingTypes.value.length > 0) return;
        isLoadingAvailableSecretsBindingTypes.value = true;
        try {
            const r = await apiClient.get('/api/admin/secrets-bindings/available_types');
            availableSecretsBindingTypes.value = Array.isArray(r.data) ? r.data : [];
            secretsSetupStatusMessage.value = '';
        } catch (e) {
            console.error("Failed to fetch available secrets binding types:", e);
            availableSecretsBindingTypes.value = [];
        } finally {
            isLoadingAvailableSecretsBindingTypes.value = false;
        }
    }
    async function addSecretsBinding(payload) { const r = await apiClient.post('/api/admin/secrets-bindings', payload); secretsBindings.value.push(r.data); uiStore.addNotification(`Secrets Binding '${r.data.alias}' created.`, 'success'); }
    async function updateSecretsBinding(id, payload) { const r = await apiClient.put(`/api/admin/secrets-bindings/${id}`, payload); const i = secretsBindings.value.findIndex(b => b.id === id); if (i !== -1) secretsBindings.value[i] = r.data; uiStore.addNotification(`Secrets Binding '${r.data.alias}' updated.`, 'success'); }
    async function deleteSecretsBinding(id) { await apiClient.delete(`/api/admin/secrets-bindings/${id}`); secretsBindings.value = secretsBindings.value.filter(b => b.id !== id); uiStore.addNotification('Secrets Binding deleted.', 'success'); }
    async function fetchSecretsBindingModels(id) { const r = await apiClient.get(`/api/admin/secrets-bindings/${id}/models`); return r.data; }
    async function saveSecretsModelAlias(id, payload) { const r = await apiClient.put(`/api/admin/secrets-bindings/${id}/alias`, payload); const i = secretsBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(secretsBindings.value[i], r.data); }
    async function deleteSecretsModelAlias(id, originalModelName) { const r = await apiClient.delete(`/api/admin/secrets-bindings/${id}/alias`, { data: { original_model_name: originalModelName } }); const i = secretsBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(secretsBindings.value[i], r.data); }
    async function executeSecretsBindingCommand(id, cmd, params = {}, profileAlias = null, profile = null) { const body = { command_name: cmd, parameters: params, profile_alias: profileAlias }; if (profile) body.profile = profile; const r = await apiClient.post(`/api/admin/secrets-bindings/${id}/execute_command`, body); return r.data; }
    async function resolveSecretsBindingCommandParam(id, payload) { const r = await apiClient.post(`/api/admin/secrets-bindings/${id}/resolve_command_param`, payload); return r.data; }

    // RAG
    async function fetchRagBindings(force = false) { if (!force && ragBindings.value.length > 0) return; isLoadingRagBindings.value = true; try { const r = await apiClient.get('/api/admin/rag-bindings'); ragBindings.value = r.data; } catch(e) { console.error(e); } finally { isLoadingRagBindings.value = false; } }
    async function fetchAvailableRagBindingTypes(force = false) { if (!force && availableRagBindingTypes.value.length > 0) return; try { const r = await apiClient.get('/api/admin/rag-bindings/available_types'); availableRagBindingTypes.value = r.data; } catch(e) { console.error(e); } }
    async function addRagBinding(payload) { const r = await apiClient.post('/api/admin/rag-bindings', payload); ragBindings.value.push(r.data); uiStore.addNotification(`RAG Binding '${r.data.alias}' created.`, 'success'); }
    async function updateRagBinding(id, payload) { const r = await apiClient.put(`/api/admin/rag-bindings/${id}`, payload); const i = ragBindings.value.findIndex(b => b.id === id); if (i !== -1) ragBindings.value[i] = r.data; uiStore.addNotification(`RAG Binding '${r.data.alias}' updated.`, 'success'); }
    async function deleteRagBinding(id) { await apiClient.delete(`/api/admin/rag-bindings/${id}`); ragBindings.value = ragBindings.value.filter(b => b.id !== id); uiStore.addNotification('RAG Binding deleted.', 'success'); }
    
    // Aliases & Commands
    async function fetchBindingModels(id) { const r = await apiClient.get(`/api/admin/bindings/${id}/models`); return r.data; }
    async function fetchModelProfileSchema(bindingId, modality = 'llm') { const res = await apiClient.get(`/api/admin/bindings/${bindingId}/model-profile-schema`, { params: { modality } }); return res.data; }
    async function getModelCtxSize(id, name) { const r = await apiClient.post(`/api/admin/bindings/${id}/context-size`, { model_name: name }); return r.data.ctx_size; }
    async function saveModelAlias(id, payload) { const r = await apiClient.put(`/api/admin/bindings/${id}/alias`, payload); const i = bindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(bindings.value[i], r.data); }
    async function deleteModelAlias(id, name) { const r = await apiClient.delete(`/api/admin/bindings/${id}/alias`, { data: { original_model_name: name } }); const i = bindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(bindings.value[i], r.data); }
    async function executeBindingCommand(id, cmd, params = {}, profileAlias = null, profile = null) { const body = { command_name: cmd, parameters: params, profile_alias: profileAlias }; if (profile) body.profile = profile; const r = await apiClient.post(`/api/admin/bindings/${id}/execute_command`, body); return r.data; }
    async function resolveBindingCommandParam(id, cmd, parameter, profileAlias = null) { const r = await apiClient.post(`/api/admin/bindings/${id}/resolve_command_param`, { command_name: cmd, parameter, profile_alias: profileAlias }); return r.data; }
    async function fetchTtiBindingModels(id) { const r = await apiClient.get(`/api/admin/tti-bindings/${id}/models`); return r.data; }
    async function saveTtiModelAlias(id, payload) { const r = await apiClient.put(`/api/admin/tti-bindings/${id}/alias`, payload); const i = ttiBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ttiBindings.value[i], r.data); }
    async function deleteTtiModelAlias(id, name) { const r = await apiClient.delete(`/api/admin/tti-bindings/${id}/alias`, { data: { original_model_name: name } }); const i = ttiBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ttiBindings.value[i], r.data); }
    async function executeTtiBindingCommand(id, cmd, params = {}, profileAlias = null, profile = null) { const body = { command_name: cmd, parameters: params, profile_alias: profileAlias }; if (profile) body.profile = profile; const r = await apiClient.post(`/api/admin/tti-bindings/${id}/execute_command`, body); return r.data; }
    async function resolveTtiBindingCommandParam(id, cmd, parameter, profileAlias = null) { const r = await apiClient.post(`/api/admin/tti-bindings/${id}/resolve_command_param`, { command_name: cmd, parameter, profile_alias: profileAlias }); return r.data; }
    async function fetchTtsBindingModels(id) { const r = await apiClient.get(`/api/admin/tts-bindings/${id}/models`); return r.data; }
    async function saveTtsModelAlias(id, payload) { const r = await apiClient.put(`/api/admin/tts-bindings/${id}/alias`, payload); const i = ttsBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ttsBindings.value[i], r.data); }
    async function deleteTtsModelAlias(id, name) { const r = await apiClient.delete(`/api/admin/tts-bindings/${id}/alias`, { data: { original_model_name: name } }); const i = ttsBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ttsBindings.value[i], r.data); }
    async function executeTtsBindingCommand(id, cmd, params = {}, profileAlias = null, profile = null) { const body = { command_name: cmd, parameters: params, profile_alias: profileAlias }; if (profile) body.profile = profile; const r = await apiClient.post(`/api/admin/tts-bindings/${id}/execute_command`, body); return r.data; }
    async function resolveTtsBindingCommandParam(id, cmd, parameter, profileAlias = null) { const r = await apiClient.post(`/api/admin/tts-bindings/${id}/resolve_command_param`, { command_name: cmd, parameter, profile_alias: profileAlias }); return r.data; }
    async function fetchSttBindingModels(id) { const r = await apiClient.get(`/api/admin/stt-bindings/${id}/models`); return r.data; }
    async function saveSttModelAlias(id, payload) { const r = await apiClient.put(`/api/admin/stt-bindings/${id}/alias`, payload); const i = sttBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(sttBindings.value[i], r.data); }
    async function deleteSttModelAlias(id, name) { const r = await apiClient.delete(`/api/admin/stt-bindings/${id}/alias`, { data: { original_model_name: name } }); const i = sttBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(sttBindings.value[i], r.data); }
    async function executeSttBindingCommand(id, cmd, params = {}, profileAlias = null, profile = null) { const body = { command_name: cmd, parameters: params, profile_alias: profileAlias }; if (profile) body.profile = profile; const r = await apiClient.post(`/api/admin/stt-bindings/${id}/execute_command`, body); return r.data; }
    async function resolveSttBindingCommandParam(id, cmd, parameter, profileAlias = null) { const r = await apiClient.post(`/api/admin/stt-bindings/${id}/resolve_command_param`, { command_name: cmd, parameter, profile_alias: profileAlias }); return r.data; }
    
    async function fetchTtvBindingModels(id) { const r = await apiClient.get(`/api/admin/ttv-bindings/${id}/models`); return r.data; }
    async function saveTtvModelAlias(id, payload) { const r = await apiClient.put(`/api/admin/ttv-bindings/${id}/alias`, payload); const i = ttvBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ttvBindings.value[i], r.data); }
    async function deleteTtvModelAlias(id, name) { const r = await apiClient.delete(`/api/admin/ttv-bindings/${id}/alias`, { data: { original_model_name: name } }); const i = ttvBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ttvBindings.value[i], r.data); }
    async function executeTtvBindingCommand(id, cmd, params = {}, profileAlias = null, profile = null) { const body = { command_name: cmd, parameters: params, profile_alias: profileAlias }; if (profile) body.profile = profile; const r = await apiClient.post(`/api/admin/ttv-bindings/${id}/execute_command`, body); return r.data; }
    async function resolveTtvBindingCommandParam(id, cmd, parameter, profileAlias = null) { const r = await apiClient.post(`/api/admin/ttv-bindings/${id}/resolve_command_param`, { command_name: cmd, parameter, profile_alias: profileAlias }); return r.data; }

    async function fetchTtmBindingModels(id) { const r = await apiClient.get(`/api/admin/ttm-bindings/${id}/models`); return r.data; }
    async function saveTtmModelAlias(id, payload) { const r = await apiClient.put(`/api/admin/ttm-bindings/${id}/alias`, payload); const i = ttmBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ttmBindings.value[i], r.data); }
    async function deleteTtmModelAlias(id, name) { const r = await apiClient.delete(`/api/admin/ttm-bindings/${id}/alias`, { data: { original_model_name: name } }); const i = ttmBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ttmBindings.value[i], r.data); }
    async function executeTtmBindingCommand(id, cmd, params = {}, profileAlias = null, profile = null) { const body = { command_name: cmd, parameters: params, profile_alias: profileAlias }; if (profile) body.profile = profile; const r = await apiClient.post(`/api/admin/ttm-bindings/${id}/execute_command`, body); return r.data; }
    async function resolveTtmBindingCommandParam(id, cmd, parameter, profileAlias = null) { const r = await apiClient.post(`/api/admin/ttm-bindings/${id}/resolve_command_param`, { command_name: cmd, parameter, profile_alias: profileAlias }); return r.data; }

    async function fetchRagBindingModels(id) { const r = await apiClient.get(`/api/admin/rag-bindings/${id}/models`); return r.data; }
    async function saveRagModelAlias(id, payload) { const r = await apiClient.put(`/api/admin/rag-bindings/${id}/alias`, payload); const i = ragBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ragBindings.value[i], r.data); }
    async function deleteRagModelAlias(id, name) { const r = await apiClient.delete(`/api/admin/rag-bindings/${id}/alias`, { data: { original_model_name: name } }); const i = ragBindings.value.findIndex(b => b.id === id); if (i !== -1) Object.assign(ragBindings.value[i], r.data); }
    async function fetchRagModelsForType(type) { const r = await apiClient.get(`/api/admin/rag-bindings/models-for-type/${type}`); return r.data; }
    async function addOrUpdateRagAlias(payload) { await apiClient.post('/api/admin/rag/aliases', payload); await fetchGlobalSettings(true); uiStore.addNotification(`Alias '${payload.alias_name}' saved.`, 'success'); }
    async function deleteRagAlias(name) { await apiClient.delete('/api/admin/rag/aliases', { data: { alias_name: name } }); await fetchGlobalSettings(true); uiStore.addNotification(`Alias '${name}' deleted.`, 'success'); }
    async function fetchAvailableRagVectorizers(force=false) { if(!force && availableRagVectorizers.value.length > 0) return; try { const r = await apiClient.get('/api/admin/rag/available-vectorizers'); availableRagVectorizers.value = r.data; } catch(e) { console.error(e); } }

    // Zoos
    async function fetchZooRepositories(force = false) { if (!force && zooRepositories.value.length > 0) return; isLoadingZooRepositories.value = true; try { const res = await apiClient.get('/api/apps_zoo/repositories'); zooRepositories.value = res.data; } finally { isLoadingZooRepositories.value = false; } }
    async function addZooRepository(payload) { const res = await apiClient.post('/api/apps_zoo/repositories', payload); zooRepositories.value.push(res.data); }
    async function deleteZooRepository(repoId) { await apiClient.delete(`/api/apps_zoo/repositories/${repoId}`); zooRepositories.value = zooRepositories.value.filter(r => r.id !== repoId); }
    async function pullZooRepository(repoId) { const res = await apiClient.post(`/api/apps_zoo/repositories/${repoId}/pull`); tasksStore.addTask(res.data); }
    async function pullAllZooRepositories() { for (const repo of zooRepositories.value) await pullZooRepository(repo.id); }
    async function fetchMcpZooRepositories(force=false) { if(!force && mcpZooRepositories.value.length > 0) return; isLoadingMcpZooRepositories.value = true; try { const res = await apiClient.get('/api/mcps_zoo/repositories'); mcpZooRepositories.value = res.data; } finally { isLoadingMcpZooRepositories.value = false; } }
    async function addMcpZooRepository(payload) { const res = await apiClient.post('/api/mcps_zoo/repositories', payload); mcpZooRepositories.value.push(res.data); }
    async function deleteMcpZooRepository(repoId) { await apiClient.delete(`/api/mcps_zoo/repositories/${repoId}`); mcpZooRepositories.value = mcpZooRepositories.value.filter(r => r.id !== repoId); }
    async function pullMcpZooRepository(repoId) { const res = await apiClient.post(`/api/mcps_zoo/repositories/${repoId}/pull`); tasksStore.addTask(res.data); }
    async function pullAllMcpZooRepositories() { for (const repo of mcpZooRepositories.value) await pullMcpZooRepository(repo.id); }
    async function fetchPromptZooRepositories(force=false) { if(!force && promptZooRepositories.value.length > 0) return; isLoadingPromptZooRepositories.value = true; try { const res = await apiClient.get('/api/prompts_zoo/repositories'); promptZooRepositories.value = res.data; } finally { isLoadingPromptZooRepositories.value = false; } }
    async function addPromptZooRepository(repoData) { const res = await apiClient.post('/api/prompts_zoo/repositories', repoData); promptZooRepositories.value.push(res.data); }
    async function deletePromptZooRepository(repoId) { await apiClient.delete(`/api/prompts_zoo/repositories/${repoId}`); promptZooRepositories.value = promptZooRepositories.value.filter(r => r.id !== repoId); }
    async function pullPromptZooRepository(repoId) { const res = await apiClient.post(`/api/prompts_zoo/repositories/${repoId}/pull`); tasksStore.addTask(res.data); }
    async function pullAllPromptZooRepositories() { for (const repo of promptZooRepositories.value) await pullPromptZooRepository(repo.id); }
    async function fetchPersonalityZooRepositories(force=false) { if(!force && personalityZooRepositories.value.length > 0) return; isLoadingPersonalityZooRepositories.value = true; try { const res = await apiClient.get('/api/personalities_zoo/repositories'); personalityZooRepositories.value = res.data; } catch(e){ console.error(e) } finally { isLoadingPersonalityZooRepositories.value = false; } }
    async function addPersonalityZooRepository(payload) { const res = await apiClient.post('/api/personalities_zoo/repositories', payload); personalityZooRepositories.value.push(res.data); }
    async function deletePersonalityZooRepository(repoId) { await apiClient.delete(`/api/personalities_zoo/repositories/${repoId}`); personalityZooRepositories.value = personalityZooRepositories.value.filter(r => r.id !== repoId); }
    async function pullPersonalityZooRepository(repoId) { const res = await apiClient.post(`/api/personalities_zoo/repositories/${repoId}/pull`); tasksStore.addTask(res.data); }

    async function fetchZooApps(force=false) { 
        isLoadingZooApps.value = true; 
        try { 
            const params = {
                page: appFilters.currentPage, page_size: appFilters.pageSize, sort_by: appFilters.sortKey, sort_order: appFilters.sortOrder,
                category: appFilters.selectedCategory !== 'All' ? appFilters.selectedCategory : undefined,
                repository: appFilters.selectedRepository !== 'All' ? appFilters.selectedRepository : undefined,
                search_query: appFilters.searchQuery || undefined,
                installation_status: appFilters.installationStatusFilter !== 'All' ? appFilters.installationStatusFilter : undefined,
            };
            const [cat_res, items_res] = await Promise.all([ apiClient.get('/api/apps_zoo/categories'), apiClient.get('/api/apps_zoo/available', { params }) ]); 
            zooApps.value = { ...items_res.data, categories: cat_res.data }; 
        } finally { isLoadingZooApps.value = false; } 
    }
    async function installZooApp(payload) { const res = await apiClient.post('/api/apps_zoo/install', payload); tasksStore.addTask(res.data); }
    async function fetchAppReadme(repo, folder) { const res = await apiClient.get('/api/apps_zoo/readme', { params: { repository: repo, folder_name: folder } }); return res.data; }
    async function fetchZooMcps(force=false) { 
        isLoadingZooMcps.value = true; 
        try { 
            const params = {
                page: mcpFilters.currentPage, page_size: mcpFilters.pageSize, sort_by: mcpFilters.sortKey, sort_order: mcpFilters.sortOrder,
                category: mcpFilters.selectedCategory !== 'All' ? mcpFilters.selectedCategory : undefined,
                repository: mcpFilters.selectedRepository !== 'All' ? mcpFilters.selectedRepository : undefined,
                search_query: mcpFilters.searchQuery || undefined,
                installation_status: mcpFilters.installationStatusFilter !== 'All' ? mcpFilters.installationStatusFilter : undefined,
            };
            const [cat_res, items_res] = await Promise.all([ apiClient.get('/api/mcps_zoo/categories'), apiClient.get('/api/mcps_zoo/available', { params }) ]); 
            zooMcps.value = { ...items_res.data, categories: cat_res.data }; 
        } finally { isLoadingZooMcps.value = false; } 
    }
    async function installZooMcp(payload) { const res = await apiClient.post('/api/mcps_zoo/install', payload); tasksStore.addTask(res.data); }
    async function fetchMcpReadme(repo, folder) { const res = await apiClient.get('/api/mcps_zoo/readme', { params: { repository: repo, folder_name: folder } }); return res.data; }
    async function fetchZooPrompts(force=false) { 
        isLoadingZooPrompts.value = true; 
        try { 
            const params = {
                page: promptFilters.currentPage, page_size: promptFilters.pageSize, sort_by: promptFilters.sortKey, sort_order: promptFilters.sortOrder,
                category: promptFilters.selectedCategory !== 'All' ? promptFilters.selectedCategory : undefined,
                repository: promptFilters.selectedRepository !== 'All' ? promptFilters.selectedRepository : undefined,
                search_query: promptFilters.searchQuery || undefined,
                installation_status: promptFilters.installationStatusFilter !== 'All' ? promptFilters.installationStatusFilter : undefined,
            };
            const [cat_res, items_res] = await Promise.all([apiClient.get('/api/prompts_zoo/categories'), apiClient.get('/api/prompts_zoo/available', { params })]); 
            zooPrompts.value = { ...items_res.data, categories: cat_res.data }; 
        } finally { isLoadingZooPrompts.value = false; } 
    }
    async function installZooPrompt(payload) { const res = await apiClient.post('/api/prompts_zoo/install', payload); tasksStore.addTask(res.data); }
    async function fetchPromptReadme(repo, folder) { const res = await apiClient.get('/api/prompts_zoo/readme', { params: { repository: repo, folder_name: folder } }); return res.data; }
    async function fetchZooPersonalities(force=false) { 
        isLoadingZooPersonalities.value = true; 
        try { 
            const params = {
                page: personalityFilters.currentPage, page_size: personalityFilters.pageSize, sort_by: personalityFilters.sortKey, sort_order: personalityFilters.sortOrder,
                category: personalityFilters.selectedCategory !== 'All' ? personalityFilters.selectedCategory : undefined,
                repository: personalityFilters.selectedRepository !== 'All' ? personalityFilters.selectedRepository : undefined,
                search_query: personalityFilters.searchQuery || undefined,
                installation_status: personalityFilters.installationStatusFilter !== 'All' ? personalityFilters.installationStatusFilter : undefined,
            };

            if (personalityFilters.selectedCategory === 'Starred') {
                params.starred_names = JSON.parse(localStorage.getItem('starredPersonalities') || '[]');
            }

            const [cat_res, items_res] = await Promise.all([apiClient.get('/api/personalities_zoo/categories'), apiClient.get('/api/personalities_zoo/available', { params })]); 
            zooPersonalities.value = { ...items_res.data, categories: cat_res.data }; 
        } catch(e){ console.error(e) } finally { isLoadingZooPersonalities.value = false; } 
    }
    async function installZooPersonality(payload) { const res = await apiClient.post('/api/personalities_zoo/install', payload); tasksStore.addTask(res.data); }
    async function fetchPersonalityReadme(repo, folder) { const res = await apiClient.get('/api/personalities_zoo/readme', { params: { repository: repo, folder_name: folder } }); return res.data; }

    async function fetchZooSkills(force=false) {
        isLoadingZooSkills.value = true;
        try {
            const params = {
                page: skillFilters.currentPage, page_size: skillFilters.pageSize, sort_by: skillFilters.sortKey, sort_order: skillFilters.sortOrder,
                category: skillFilters.selectedCategory !== 'All' ? skillFilters.selectedCategory : undefined,
                repository: skillFilters.selectedRepository !== 'All' ? skillFilters.selectedRepository : undefined,
                search_query: skillFilters.searchQuery || undefined,
                installation_status: skillFilters.installationStatusFilter !== 'All' ? skillFilters.installationStatusFilter : undefined,
            };
            const [cat_res, items_res] = await Promise.all([
                apiClient.get('/api/skills_zoo/categories'),
                apiClient.get('/api/skills_zoo/available', { params })
            ]);
            zooSkills.value = { ...items_res.data, categories: cat_res.data };
        } finally {
            isLoadingZooSkills.value = false;
        }
    }
    async function installZooSkill(payload) {
        const res = await apiClient.post('/api/skills_zoo/install', payload);
        tasksStore.addTask(res.data);
        uiStore.addNotification(`Skill '${payload.folder_name}' installation started.`, 'info');
    }
    async function fetchSkillReadme(repo, folder) {
        const res = await apiClient.get('/api/skills_zoo/readme', { params: { repository: repo, folder_name: folder } });
        return res.data;
    }
    async function fetchSkillZooRepositories(force=false) {
        if (!force && skillZooRepositories.value.length > 0) return;
        isLoadingSkillZooRepositories.value = true;
        try {
            const res = await apiClient.get('/api/skills_zoo/repositories');
            skillZooRepositories.value = res.data;
        } finally {
            isLoadingSkillZooRepositories.value = false;
        }
    }
    async function addSkillZooRepository(payload) {
        const res = await apiClient.post('/api/skills_zoo/repositories', payload);
        skillZooRepositories.value.push(res.data);
    }
    async function deleteSkillZooRepository(repoId) {
        await apiClient.delete(`/api/skills_zoo/repositories/${repoId}`);
        skillZooRepositories.value = skillZooRepositories.value.filter(r => r.id !== repoId);
    }
    async function pullSkillZooRepository(repoId) {
        const res = await apiClient.post(`/api/skills_zoo/repositories/${repoId}/pull`);
        tasksStore.addTask(res.data);
    }
    async function pullAllSkillZooRepositories() {
        for (const repo of skillZooRepositories.value) await pullSkillZooRepository(repo.id);
    }
    
    // ── Unified hardware-aware Model Zoo (lollms_client LocalModelInstaller) ──
    async function fetchModelZooHardware() {
        const r = await apiClient.get('/api/admin/model-zoo/hardware');
        return r.data;
    }
    async function fetchModelZooEntries({ modality = 'llm', onlyFitting = false, capabilities = null } = {}) {
        const params = { modality, only_fitting: onlyFitting };
        if (capabilities) params.capabilities = Array.isArray(capabilities) ? capabilities.join(',') : capabilities;
        const r = await apiClient.get('/api/admin/model-zoo/entries', { params });
        return r.data;
    }
    async function fetchModelZooPlan(entryId, modality = null) {
        const params = { entry_id: entryId };
        if (modality) params.modality = modality;
        const r = await apiClient.get('/api/admin/model-zoo/plan', { params });
        return r.data;
    }
    async function installModelZooEntry(entryId, { modality = null, installRuntime = true, download = true } = {}) {
        const params = modality ? { modality } : {};
        const r = await apiClient.post('/api/admin/model-zoo/install', {
            entry_id: entryId,
            install_runtime: installRuntime,
            download,
        }, { params });
        tasksStore.addTask(r.data);
        return r.data;
    }

    async function fetchBindingZoo(id) { const r = await apiClient.get(`/api/admin/bindings/${id}/zoo`); return r.data; }
    async function installLlmFromZoo(id, index) { const r = await apiClient.post(`/api/admin/bindings/${id}/zoo/install`, { index }); tasksStore.addTask(r.data); return r.data; }
    async function fetchTtiBindingZoo(id) { const r = await apiClient.get(`/api/admin/tti-bindings/${id}/zoo`); return r.data; }
    async function installTtiFromZoo(id, index) { const r = await apiClient.post(`/api/admin/tti-bindings/${id}/zoo/install`, { index }); tasksStore.addTask(r.data); return r.data; }
    async function fetchTtsBindingZoo(id) { const r = await apiClient.get(`/api/admin/tts-bindings/${id}/zoo`); return r.data; }
    async function installTtsFromZoo(id, index) { const r = await apiClient.post(`/api/admin/tts-bindings/${id}/zoo/install`, { index }); tasksStore.addTask(r.data); return r.data; }
    async function fetchSttBindingZoo(id) { const r = await apiClient.get(`/api/admin/stt-bindings/${id}/zoo`); return r.data; }
    async function installSttFromZoo(id, index) { const r = await apiClient.post(`/api/admin/stt-bindings/${id}/zoo/install`, { index }); tasksStore.addTask(r.data); return r.data; }
    async function fetchTtvBindingZoo(id) { const r = await apiClient.get(`/api/admin/ttv-bindings/${id}/zoo`); return r.data; }
    async function installTtvFromZoo(id, index) { const r = await apiClient.post(`/api/admin/ttv-bindings/${id}/zoo/install`, { index }); tasksStore.addTask(r.data); return r.data; }
    async function fetchTtmBindingZoo(id) { const r = await apiClient.get(`/api/admin/ttm-bindings/${id}/zoo`); return r.data; }
    async function installTtmFromZoo(id, index) { const r = await apiClient.post(`/api/admin/ttm-bindings/${id}/zoo/install`, { index }); tasksStore.addTask(r.data); return r.data; }

    async function createSystemPrompt(promptData) { 
        const { usePromptsStore } = await import('./prompts.js'); 
        const response = await apiClient.post('/api/prompts_zoo/installed', promptData); 
        await usePromptsStore().fetchPrompts(); 
        return response.data; 
    }
    async function updateSystemPrompt(promptId, promptData) { 
        const { usePromptsStore } = await import('./prompts.js'); 
        await apiClient.put(`/api/prompts_zoo/installed/${promptId}`, promptData); 
        await usePromptsStore().fetchPrompts(); 
    }
    async function deleteSystemPrompt(promptId) { 
        const { usePromptsStore } = await import('./prompts.js'); 
        await apiClient.delete(`/api/prompts_zoo/installed/${promptId}`); 
        await usePromptsStore().fetchPrompts(); 
        await fetchZooPrompts({}, true); 
    }
    async function updateSystemPromptFromZoo(promptId) { const response = await apiClient.post(`/api/prompts_zoo/installed/${promptId}/update`); tasksStore.addTask(response.data); }
    async function generateSystemPrompt(prompt) { const res = await apiClient.post('/api/prompts_zoo/generate_from_prompt', { prompt }); tasksStore.addTask(res.data); return res.data; }

    async function autoCreateProfilesForBinding(bindingId, modality = 'llm') {
        const res = await apiClient.post(`/api/admin/bindings/${bindingId}/auto-create-profiles`, null, {
            params: { modality }
        });
        return res.data;
    }

    async function fetchInstalledApps(force=false) { if(!force && installedApps.value.length > 0) return; isLoadingInstalledApps.value = true; try { const res = await apiClient.get('/api/apps_zoo/installed'); installedApps.value = res.data; } finally { isLoadingInstalledApps.value = false; } }
    async function fetchNextAvailablePort(port = null) { const params = port ? { port } : {}; const res = await apiClient.get('/api/apps_zoo/get-next-available-port', { params }); return res.data.port; }
    // Apps are served by the platform (no port, no process): "start" only
    // re-materialises their files, so it is a no-op lifecycle refresh.
    async function startApp(appId) { const res = await apiClient.post(`/api/apps_zoo/installed/${appId}/start`); tasksStore.addTask(res.data); }
    async function stopApp(appId) { const res = await apiClient.post(`/api/apps_zoo/installed/${appId}/stop`); tasksStore.addTask(res.data); }
    async function restartApp(appId) { const res = await apiClient.post(`/api/apps_zoo/installed/${appId}/restart`); tasksStore.addTask(res.data); }
    async function updateApp(appId) { const res = await apiClient.post(`/api/apps_zoo/installed/${appId}/update`); tasksStore.addTask(res.data); }
    async function uninstallApp(appId) { await apiClient.delete(`/api/apps_zoo/installed/${appId}`); await fetchZooApps(true); await fetchZooMcps(true); uiStore.addNotification('Item uninstalled.', 'success'); }
    async function updateInstalledApp(appId, payload) { await apiClient.put(`/api/apps_zoo/installed/${appId}`, payload); await fetchZooApps(true); await fetchZooMcps(true); }
    async function fetchAppLog(appId) { const res = await apiClient.get(`/api/apps_zoo/installed/${appId}/logs`); return res.data.log_content; }
    async function fetchAppConfigSchema(appId) { const res = await apiClient.get(`/api/apps_zoo/installed/${appId}/config-schema`); return res.data; }
    async function fetchAppConfig(appId) { const res = await apiClient.get(`/api/apps_zoo/installed/${appId}/config`); return res.data; }
    async function updateAppConfig(appId, configData) { await apiClient.put(`/api/apps_zoo/installed/${appId}/config`, configData); }
    async function fetchAppEnv(appId) { const res = await apiClient.get(`/api/apps_zoo/installed/${appId}/env`); return res.data; }
    async function updateAppEnv(appId, content) { await apiClient.put(`/api/apps_zoo/installed/${appId}/env`, { content }); uiStore.addNotification('.env file saved.', 'success'); }
    async function deleteRegisteredApp(appId) { await apiClient.delete(`/api/apps/${appId}`); await fetchZooApps(true); uiStore.addNotification('App registration removed.', 'success'); }
    async function deleteRegisteredMcp(mcpId) { await apiClient.delete(`/api/mcps/${mcpId}`); await fetchZooMcps(true); uiStore.addNotification('MCP registration removed.', 'success'); }
    async function syncInstallations() { const response = await apiClient.post('/api/apps_zoo/sync-installs'); tasksStore.addTask(response.data); }
    async function purgeBrokenInstallation(item) { const response = await apiClient.post('/api/apps_zoo/purge-broken', { item_type: item.item_type || 'app', folder_name: item.folder_name }); tasksStore.addTask(response.data); }
    async function fixBrokenInstallation(item) { const response = await apiClient.post('/api/apps_zoo/fix-broken', { item_type: item.item_type || 'app', folder_name: item.folder_name }); tasksStore.addTask(response.data); }
    function handleAppStatusUpdate(data) { if (!installedApps.value) return; const app = installedApps.value.find(a => a.id === data.id); if (app) { if (data.status) app.status = data.status; if (data.is_installed !== undefined) app.is_installed = data.is_installed; } else { fetchInstalledApps(true); } }

    async function fetchFunFacts(force=false) { if(!force && funFacts.value.length > 0) return; isLoadingFunFacts.value = true; try { const res = await apiClient.get('/api/admin/fun-facts'); funFacts.value = res.data; } finally { isLoadingFunFacts.value = false; } }
    async function fetchFunFactCategories(force=false) { if(!force && funFactCategories.value.length > 0) return; isLoadingFunFactCategories.value = true; try { const res = await apiClient.get('/api/admin/fun-facts/categories'); funFactCategories.value = res.data; } finally { isLoadingFunFactCategories.value = false; } }
    async function createFunFact(payload) { await apiClient.post('/api/admin/fun-facts', payload); await fetchFunFacts(true); }
    async function updateFunFact(id, payload) { await apiClient.put(`/api/admin/fun-facts/${id}`, payload); await fetchFunFacts(true); }
    async function deleteFunFact(id) { await apiClient.delete(`/api/admin/fun-facts/${id}`); funFacts.value = funFacts.value.filter(f => f.id !== id); }
    async function createFunFactCategory(payload) { await apiClient.post('/api/admin/fun-facts/categories', payload); await fetchFunFactCategories(true); }
    async function updateFunFactCategory(id, payload) { await apiClient.put(`/api/admin/fun-facts/categories/${id}`, payload); await fetchFunFactCategories(true); }
    async function deleteFunFactCategory(id) { await apiClient.delete(`/api/admin/fun-facts/categories/${id}`); await Promise.all([fetchFunFactCategories(true), fetchFunFacts(true)]); }
    async function exportFunFacts() { const response = await apiClient.get('/api/admin/fun-facts/export', { responseType: 'blob' }); const url = URL.createObjectURL(new Blob([response.data])); const a = document.createElement('a'); a.href = url; a.download = 'fun_facts_export.json'; a.click(); URL.revokeObjectURL(url); }
    async function exportCategory(categoryId, categoryName) { const response = await apiClient.get(`/api/admin/fun-facts/categories/${categoryId}/export`, { responseType: 'blob' }); const url = URL.createObjectURL(new Blob([response.data])); const a = document.createElement('a'); a.href = url; a.download = `fun_facts_${categoryName}.json`; a.click(); URL.revokeObjectURL(url); }
    async function importFunFacts(data) { const payload = { fun_facts: data }; const response = await apiClient.post('/api/admin/fun-facts/import', payload); await Promise.all([fetchFunFacts(true), fetchFunFactCategories(true)]); uiStore.addNotification(`Imported ${response.data.facts_created} facts and ${response.data.categories_created} new categories.`, 'success'); }
    async function importCategoryFromFile(file) { const formData = new FormData(); formData.append('file', file); const response = await apiClient.post('/api/admin/fun-facts/categories/import', formData); await Promise.all([fetchFunFacts(true), fetchFunFactCategories(true)]); uiStore.addNotification(`Imported ${response.data.facts_created} facts for category.`, 'success'); }
    async function generateFunFacts(content, category) { let payload; if(typeof content === 'object') { payload = content; } else { payload = { content, category, source_type: 'topic' }; } const res = await apiClient.post('/api/admin/fun-facts/generate-from-prompt', payload); tasksStore.addTask(res.data); return res.data; }
    
    async function fetchNewsArticles(force=false) { if(!force && newsArticles.value.length > 0) return; isLoadingNewsArticles.value = true; try { const response = await apiClient.get('/api/admin/news-articles'); newsArticles.value = response.data; } finally { isLoadingNewsArticles.value = false; } }
    async function updateNewsArticle(id, payload) { await apiClient.put(`/api/admin/news-articles/${id}`, payload); await fetchNewsArticles(true); uiStore.addNotification('Article updated.', 'success'); }
    async function deleteBatchNewsArticles(ids) { await apiClient.post('/api/admin/news-articles/batch-delete', { article_ids: ids }); await fetchNewsArticles(true); uiStore.addNotification(`${ids.length} article(s) deleted.`, 'success'); }
    async function fetchAllUsers(filters = {}) { isLoadingUsers.value = true; try { const response = await apiClient.get('/api/admin/users', { params: filters }); allUsers.value = response.data; } finally { isLoadingUsers.value = false; } }
    async function activateUser(userId) { await apiClient.post(`/api/admin/users/${userId}/activate`); uiStore.addNotification('User activated.', 'success'); fetchAllUsers(); }
    async function disconnectUser(userId) { 
        await apiClient.post(`/api/admin/users/${userId}/disconnect`); 
        uiStore.addNotification('User session terminated.', 'success'); 
        fetchAllUsers(); 
    }
    // Bulk convenience wrappers over the /users/bulk-* endpoints. Each call
    // refreshes the list once at the end so the poll/list stays in sync.
    async function bulkActivateUsers(userIds) {
        const r = await apiClient.post('/api/admin/users/bulk-activate', { user_ids: userIds });
        if (r.data.skipped?.length) {
            uiStore.addNotification(`${r.data.count} activated · ${r.data.skipped.length} skipped (protected).`, 'warning');
        } else {
            uiStore.addNotification(`${r.data.count} user(s) activated.`, 'success');
        }
        await fetchAllUsers(); return r.data;
    }
    async function bulkDeactivateUsers(userIds) {
        const r = await apiClient.post('/api/admin/users/bulk-deactivate', { user_ids: userIds });
        if (r.data.skipped?.length) {
            uiStore.addNotification(`${r.data.count} deactivated · ${r.data.skipped.length} skipped (protected).`, 'warning');
        } else {
            uiStore.addNotification(`${r.data.count} user(s) deactivated.`, 'success');
        }
        await fetchAllUsers(); return r.data;
    }
    async function bulkDisconnectUsers(userIds) {
        const r = await apiClient.post('/api/admin/users/bulk-disconnect', { user_ids: userIds });
        uiStore.addNotification(`${r.data.count} user session(s) terminated.`, 'success');
        await fetchAllUsers(); return r.data;
    }
    async function bulkSetRole(userIds, role, grant) {
        const r = await apiClient.post('/api/admin/users/bulk-set-role', { user_ids: userIds, role, grant });
        await fetchAllUsers(); return r.data;
    }
    async function fetchUserStats(userId) { try { const response = await apiClient.get(`/api/admin/users/${userId}/stats`); return response.data; } catch (error) { return null; } }    

    // Streams a self-contained per-user statistics report. The backend mirrors
    // the on-screen modal aggregation (identity block, summary, input/output
    // split, WebUI/API pie, timeline + top-model charts) and is strictly scoped
    // to the given userId so one admin cannot export another tenant's report by
    // tampering with query params. ``format`` ∈ {html, pdf, docx, xlsx}.
    async function exportUserStats(userId, format = 'html') {
        const response = await apiClient.get(`/api/admin/users/${userId}/stats/export`, {
            params: { format },
            responseType: 'blob',
        });
        const blob = new Blob([response.data]);
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
        link.setAttribute('download', `user_${userId}_stats_${stamp}.${format}`);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
        return true;
    }

    // ── Per-user token quota (admin controls) ──────────────────────────────
    // GET returns the resolved effective quota + current-period usage so the
    // panel can render progress bars and the reset time. PUT accepts per-field
    // overrides; ``null`` inherits the global default, ``0`` means unlimited.
    async function fetchUserTokenQuota(userId) {
        const response = await apiClient.get(`/api/admin/users/${userId}/token-quota`);
        return response.data;
    }

    async function updateUserTokenQuota(userId, payload) {
        const response = await apiClient.put(`/api/admin/users/${userId}/token-quota`, payload);
        return response.data;
    }

    // ── Per-user disk quota (admin controls) ──────────────────────────────
    async function fetchUserDiskQuota(userId) {
        const response = await apiClient.get(`/api/admin/users/${userId}/disk-quota`);
        return response.data;
    }

    async function updateUserDiskQuota(userId, payload) {
        const response = await apiClient.put(`/api/admin/users/${userId}/disk-quota`, payload);
        return response.data;
    }

    async function batchUpdateUserDiskQuota(payload) {
        const response = await apiClient.put('/api/admin/users/disk-quota/batch', payload);
        return response.data;
    }

    // ── Per-user usage details (lazy expansion in Top Users) ───────────────
    const userUsageDetails = reactive({});
    const userUsageDetailsLoading = reactive({});

    async function fetchUserUsageDetails(userId, force = false) {
        if (userId === null || userId === undefined) return null;
        if (!force && userUsageDetails[userId]) return userUsageDetails[userId];
        userUsageDetailsLoading[userId] = true;
        try {
            const { data } = await apiClient.get(`/api/admin/top-users/${userId}/details`);
            userUsageDetails[userId] = data;
            return data;
        } catch (error) {
            const detail = error?.response?.data?.detail || error?.message || 'Unknown error';
            console.error('Failed to fetch user usage details:', detail, error);
            userUsageDetails[userId] = null;
            return null;
        } finally {
            userUsageDetailsLoading[userId] = false;
        }
    }

    function clearUserUsageDetails() {
        for (const key of Object.keys(userUsageDetails)) delete userUsageDetails[key];
    }
    // Global defaults surface through the standard settings endpoints already
    // exposed (updateGlobalSettings); this helper groups the quota keys so the
    // admin UI can save them in one PUT.
    async function updateGlobalTokenQuota(config) {
        await updateGlobalSettings({
            token_quota_enabled: config.enabled,
            token_quota_input_max: config.input_max,
            token_quota_output_max: config.output_max,
            token_quota_period: config.period,
        });
    }
    async function batchUpdateUsers(payload) { await apiClient.post('/api/admin/users/batch-update-settings', payload); await fetchAllUsers(); }

    // ── New-user defaults & bulk configuration ──────────────────────────────
    // The defaults document defines what every freshly-created user inherits;
    // the catalog (from user_setting_policies) drives the admin UI's grouped
    // field matrix. Bulk apply pushes a partial config onto selected users.
    const newUserDefaults = ref({});
    const userDefaultsCatalog = ref({});
    const isLoadingUserDefaults = ref(false);

    async function fetchNewUserDefaults(force = false) {
        if (!force && Object.keys(userDefaultsCatalog.value).length > 0) return;
        isLoadingUserDefaults.value = true;
        try {
            const res = await apiClient.get('/api/admin/user-defaults');
            newUserDefaults.value = res.data.defaults || {};
            userDefaultsCatalog.value = res.data.catalog || {};
        } finally {
            isLoadingUserDefaults.value = false;
        }
    }

    async function updateNewUserDefaults(defaults) {
        const res = await apiClient.put('/api/admin/user-defaults', { defaults });
        newUserDefaults.value = res.data.defaults || {};
        uiStore.addNotification(res.data.message || 'New-user defaults saved.', 'success');
        return res.data.defaults;
    }

    async function bulkApplyUserConfig(userIds, settings) {
        const res = await apiClient.post('/api/admin/users/bulk-apply-config', {
            user_ids: userIds,
            settings,
        });
        uiStore.addNotification(res.data.message || 'Configuration applied.', 'success');
        await fetchAllUsers();
        return res.data;
    }

    /**
     * Fetch a single user's configurable fields (model pointers, capability
     * flags, landing destination, …) so the bulk-config editor can seed itself
     * from an existing user before applying the config to a selection.
     */
    async function fetchUserConfig(userId) {
        const res = await apiClient.get(`/api/admin/users/${userId}/config`);
        return res.data;
    }
    // Bulk campaign entry point. ``sendToAll`` asks the backend to resolve the
    // recipient list server-side (every active user with an email), which is the
    // only way to reach ALL users without shipping the whole user table to the
    // browser (the user table is filtered/paginated, so a client-side id list
    // silently truncated the campaign to the visible slice).
    async function sendEmailToUsers(subject, body, user_ids, backgroundColor, sendAsText, sendToAll = false) {
        const r = await apiClient.post('/api/admin/email-users', {
            subject, body, user_ids,
            background_color: backgroundColor,
            send_as_text: sendAsText,
            send_to_all: !!sendToAll,
        });
        tasksStore.addTask(r.data);
        return true;
    }
    // Single-recipient convenience path — hits /users/{id}/email so callers do not
    // need to build a user_ids array. Preserves the same EmailProposal audit trail.
    async function sendEmailToUser(userId, subject, body, backgroundColor = null, sendAsText = false) {
        const r = await apiClient.post(`/api/admin/users/${userId}/email`, {
            subject, body,
            background_color: backgroundColor,
            send_as_text: sendAsText,
            user_ids: [],
            send_to_all: false,
        });
        tasksStore.addTask(r.data);
        return true;
    }
    async function enhanceEmail(subject, body, backgroundColor, prompt) { isEnhancingEmail.value = true; try { const response = await apiClient.post('/api/admin/enhance-email', { subject, body, background_color: backgroundColor, prompt }); return response.data; } finally { isEnhancingEmail.value = false; } }
    // Generate a complete email (subject + body) from a natural-language prompt.
    // Distinct from enhanceEmail: "enhance" rewrites an existing draft, "compose"
    // drafts from scratch. Returns { subject, body } so the caller can drop the
    // result straight into the compose form.
    async function composeEmail({ prompt, tone = 'professional', language = 'en', includeSubject = true }) {
        isEnhancingEmail.value = true;
        try {
            const response = await apiClient.post('/api/admin/compose-email', {
                prompt,
                tone,
                language,
                include_subject: includeSubject,
            });
            return response.data || { subject: '', body: '' };
        } finally {
            isEnhancingEmail.value = false;
        }
    }
    async function uploadWelcomeLogo(file) { const formData = new FormData(); formData.append('file', file); const response = await apiClient.post('/api/admin/upload-logo', formData); await fetchGlobalSettings(true); uiStore.addNotification(response.data.message, 'success'); }
    async function removeWelcomeLogo() { await apiClient.delete('/api/admin/remove-logo'); await fetchGlobalSettings(true); uiStore.addNotification('Custom logo removed.', 'success'); }
    async function uploadSslFile(file, fileType) { const formData = new FormData(); formData.append('file', file); formData.append('file_type', fileType); const response = await apiClient.post('/api/admin/upload-ssl-file', formData, { headers: { 'Content-Type': 'multipart/form-data' }, }); await fetchGlobalSettings(true); return response.data.path; }
    async function generateSelfSignedCert() { try { const response = await apiClient.post('/api/admin/generate-cert'); tasksStore.addTask(response.data); uiStore.addNotification('Certificate generation task started. Check tasks for progress.', 'info'); return response.data; } catch(e) { const msg = e.response?.data?.detail || 'Failed to start certificate task.'; uiStore.addNotification(msg, 'error'); throw e; } }
    async function downloadCertificate() { try { const response = await apiClient.get('/api/admin/download-cert', { responseType: 'blob' }); const url = window.URL.createObjectURL(new Blob([response.data])); const link = document.createElement('a'); link.href = url; link.setAttribute('download', 'lollms_cert.pem'); document.body.appendChild(link); link.click(); link.remove(); } catch(e) { uiStore.addNotification('Failed to download certificate.', 'error'); } }
    async function downloadTrustScript(type) { try { const response = await apiClient.get('/api/admin/download-trust-script', { params: { script_type: type }, responseType: 'blob' }); const url = window.URL.createObjectURL(new Blob([response.data])); const link = document.createElement('a'); link.href = url; const ext = type === 'windows' ? 'bat' : 'sh'; link.setAttribute('download', `install_lollms_cert.${ext}`); document.body.appendChild(link); link.click(); link.remove(); } catch(e) { console.error(e); uiStore.addNotification('Failed to download trust script.', 'error'); } }
    async function importOpenWebUIData(file) { isImporting.value = true; const formData = new FormData(); formData.append('file', file); try { await apiClient.post('/api/admin/import-openwebui', formData); } finally { isImporting.value = false; } }
    async function fetchAdminAvailableLollmsModels(force=false) { if (!force && adminAvailableLollmsModels.value.length > 0) return; isLoadingLollmsModels.value = true; try { const response = await apiClient.get('/api/admin/available-models'); adminAvailableLollmsModels.value = response.data; } finally { isLoadingLollmsModels.value = false; } }
    async function setAsBeginnerDefault(fullModelName) {
        const response = await apiClient.post('/api/admin/bindings/force-settings-beginners', { model_name: fullModelName });
        return response.data;
    }
    async function generateIconForModel(prompt) { const response = await apiClient.post('/api/admin/bindings/generate_icon', { prompt }); tasksStore.addTask(response.data); return response.data; }
    async function triggerRssScraping() { const response = await apiClient.post('/api/admin/rss-feeds/scrape'); tasksStore.addTask(response.data); return response.data; }
    async function refreshZooCache() { const response = await apiClient.post('/api/admin/refresh-zoo-cache'); tasksStore.addTask(response.data); return response.data; }
    async function fetchModerationQueue(filter = null) { const params = {}; if (filter) params.status_filter = filter; const response = await apiClient.get('/api/admin/moderation/queue', { params }); return response.data; }
    async function approveContent(type, id) { await apiClient.post(`/api/admin/moderation/${type}/${id}/approve`); }
    async function deleteContent(type, id) { await apiClient.delete(`/api/admin/moderation/${type}/${id}`); }
    
    // Requirements
    async function fetchRequirements() {
        isLoadingRequirements.value = true;
        try {
            const res = await apiClient.get('/api/admin/system/requirements');
            systemRequirements.value = res.data;
        } finally {
            isLoadingRequirements.value = false;
        }
    }
    
    async function installRequirement(name, version) {
        const res = await apiClient.post('/api/admin/system/requirements/install', { name, version });
        tasksStore.addTask(res.data);
    }
    async function fixAllRequirements() {
        const res = await apiClient.post('/api/admin/system/requirements/fix-all');
        tasksStore.addTask(res.data);
    }
    async function createUser(userData) {
        isLoadingUsers.value = true;
        try {
            const response = await apiClient.post('/api/admin/users', userData);
            allUsers.value.push(response.data);
            uiStore.addNotification('User created successfully.', 'success');
            return response.data;
        } finally {
            isLoadingUsers.value = false;
        }
    }

    async function deleteUser(userId) {
        try {
            await apiClient.delete(`/api/admin/users/${userId}`);
            allUsers.value = allUsers.value.filter(u => u.id !== userId);
            uiStore.addNotification('User deleted successfully.', 'success');
            return true;
        } catch (error) {
            console.error("Delete user failed:", error);
            return false;
        }
    }

    // --- PERSONALITY ZOO GETTERS (strictly additive) ---
    // Union of server-declared categories and categories actually present in
    // the loaded page. Guards against a stale server ``categories`` list and
    // lets the panel derive chips from what truly exists on the current page.
    const personalityCategories = computed(() => {
        const serverCats = Array.isArray(zooPersonalities.value.categories)
            ? zooPersonalities.value.categories
            : [];
        const itemCats = (zooPersonalities.value.items || [])
            .map(item => item?.category)
            .filter(cat => typeof cat === 'string' && cat.length > 0);
        return Array.from(new Set([...serverCats, ...itemCats]))
            .sort((a, b) => a.localeCompare(b));
    });

    // Aggregate counters over the currently loaded page. Surfaced as header
    // badges so admins see at a glance how many are installed and how many
    // have pending updates, without leaving the panel.
    const personalityZooStats = computed(() => {
        const items = zooPersonalities.value.items || [];
        return {
            total: zooPersonalities.value.total || 0,
            installed: items.filter(item => item?.is_installed).length,
            updates: items.filter(item => item?.is_installed && item?.update_available).length,
        };
    });

    // ── Consumption analytics (fine-grained token timeline + breakdowns) ──
    // ``params`` matches the backend query: { granularity, source, days, top_n }.
    // ``granularity`` ∈ {hour, day, week, month}; ``source`` ∈ {all, webui, api}.
    const consumptionAnalytics = ref(null);
    const isLoadingConsumptionAnalytics = ref(false);
    const consumptionParams = ref({ granularity: 'day', source: 'all', days: 30, top_n: 10 });

    async function fetchConsumptionAnalytics(overrides = {}) {
        const merged = { ...consumptionParams.value, ...overrides };
        consumptionParams.value = merged;
        isLoadingConsumptionAnalytics.value = true;
        try {
            const { data } = await apiClient.get('/api/admin/system/consumption-analytics', {
                params: {
                    granularity: merged.granularity,
                    source: merged.source,
                    days: merged.days,
                    top_n: merged.top_n,
                },
            });
            // Only accept a payload that carries the `totals` block; anything
            // else (e.g. a FastAPI error body) is treated as "no data" so the
            // panel renders its explicit empty state instead of blank zeros.
            consumptionAnalytics.value = data && data.totals ? data : null;
            return data;
        } catch (error) {
            console.error('Failed to fetch consumption analytics:', error);
            consumptionAnalytics.value = null;
            return null;
        } finally {
            isLoadingConsumptionAnalytics.value = false;
        }
    }

    // Streams an export document (html/docx/pdf/xlsx) using the exact same
    // aggregation the on-screen report uses. Triggers a browser download.
    async function exportConsumptionAnalytics(format = 'html', overrides = {}) {
        const merged = { ...consumptionParams.value, ...overrides };
        const response = await apiClient.get('/api/admin/system/consumption-analytics/export', {
            params: {
                format,
                granularity: merged.granularity,
                source: merged.source,
                days: merged.days,
                top_n: merged.top_n,
            },
            responseType: 'blob',
        });
        const blob = new Blob([response.data]);
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
        link.setAttribute('download', `token_consumption_${stamp}.${format}`);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
        return true;
    }

    // --- COMPUTEDS (Declared AFTER functions) ---
    const modelDisplayMode = computed({
      get() {
        if (!Array.isArray(globalSettings.value)) {
            return 'mixed';
        }
        const setting = globalSettings.value.find(s => s.key === 'model_display_mode');
        return setting ? setting.value : 'mixed';
      },
      set(newValue) {
        updateGlobalSettings({ 'model_display_mode': newValue });
      }
    });

    // --- EVENT LISTENERS & WATCHERS (Attached AFTER functions are defined) ---
    async function handleTaskCompletion(task) {
        if (!task || !['completed', 'failed', 'cancelled'].includes(task.status)) return;
        const taskName = (task.name || '').toLowerCase();
        
        if (taskName.includes('app') || taskName.includes('mcp')) {
            fetchZooApps(true); fetchZooMcps(true);
        }
        if (taskName.includes('prompt')) { fetchZooPrompts(true); }
        if (taskName.includes('personality')) { fetchZooPersonalities(true); }
        if (taskName.includes('skill')) { fetchZooSkills(true); }

        if (taskName.includes('purge unused temporary files') && task.status === 'completed') {
            const message = task.result?.message || 'Purge completed successfully.';
            uiStore.addNotification(message, 'success', 6000);
        }

        if (taskName.includes('generate self-signed certificate') && task.status === 'completed') {
            fetchGlobalSettings(true);
            uiStore.addNotification('Certificate generated successfully. Reloading settings...', 'success', 6000);
        }
        
        if (taskName.includes('content') && task.status === 'completed') {
            uiStore.addNotification('Moderation task completed.', 'success', 6000);
        }

        if (taskName.includes('generate fun facts') && task.status === 'completed') {
             uiStore.addNotification('Fun Facts Generated!', 'success');
             fetchFunFacts(true);
             fetchFunFactCategories(true);
        }
        
        if (taskName.includes('install requirement') && task.status === 'completed') {
            fetchRequirements();
            uiStore.addNotification('Requirement installed successfully.', 'success');
        }
        
        if (taskName.includes('sanitization') && task.status === 'completed') {
            uiStore.addNotification(task.result?.message || 'Sanitization completed.', 'success', 8000);
        }
    }

    on('task:completed', handleTaskCompletion);

    watch(appFilters, (newFilters) => { localStorage.setItem('lollms-app-filters', JSON.stringify(newFilters)); }, { deep: true });
    watch(mcpFilters, (newFilters) => { localStorage.setItem('lollms-mcp-filters', JSON.stringify(newFilters)); }, { deep: true });
    watch(promptFilters, (newFilters) => { localStorage.setItem('lollms-prompt-filters', JSON.stringify(newFilters)); }, { deep: true });
    watch(personalityFilters, (newFilters) => { localStorage.setItem('lollms-personality-filters', JSON.stringify(newFilters)); }, { deep: true });
    watch(skillFilters, (newFilters) => { localStorage.setItem('lollms-skill-filters', JSON.stringify(newFilters)); }, { deep: true });

    return {
        // State
        dashboardStats, isLoadingDashboardStats, allUsers, isLoadingUsers,
        alertSummary, isLoadingAlertSummary,
        serviceStats, isLoadingServiceStats, 
        globalSettings, isLoadingSettings, aiBotSettings, isLoadingAiBotSettings,
        bindings, isLoadingBindings, availableBindingTypes,
        ttiBindings, isLoadingTtiBindings, availableTtiBindingTypes,
        ttsBindings, isLoadingTtsBindings, availableTtsBindingTypes,
        sttBindings, isLoadingSttBindings, availableSttBindingTypes,
        ttvBindings, isLoadingTtvBindings, availableTtvBindingTypes,
        ttmBindings, isLoadingTtmBindings, availableTtmBindingTypes, isLoadingAvailableTtmBindingTypes, ttmSetupStatusMessage,
        secretsBindings, isLoadingSecretsBindings, availableSecretsBindingTypes, isLoadingAvailableSecretsBindingTypes, secretsSetupStatusMessage,
        ragBindings, isLoadingRagBindings, availableRagBindingTypes, availableRagVectorizers,
        zooRepositories, isLoadingZooRepositories, mcpZooRepositories, isLoadingMcpZooRepositories, promptZooRepositories, isLoadingPromptZooRepositories, personalityZooRepositories, isLoadingPersonalityZooRepositories,
        zooApps, isLoadingZooApps, zooMcps, isLoadingZooMcps, zooPrompts, isLoadingZooPrompts, zooPersonalities, isLoadingZooPersonalities,
        zooSkills, isLoadingZooSkills, skillFilters, skillZooRepositories, isLoadingSkillZooRepositories,
        installedApps, isLoadingInstalledApps,
        systemStatus, isLoadingSystemStatus, connectedUsers, isLoadingConnectedUsers, serverInfo, isLoadingServerInfo, globalGenerationStats, isLoadingGlobalGenerationStats, modelUsageStats, isLoadingModelUsageStats,
        topUsers, isLoadingTopUsers, topUsersParams,
        userUsageTimelines, userUsageTimelineLoading,
        consumptionAnalytics, isLoadingConsumptionAnalytics, consumptionParams,
        funFacts, isLoadingFunFacts, funFactCategories, isLoadingFunFactCategories, newsArticles, isLoadingNewsArticles,
        isImporting, isEnhancingEmail, adminAvailableLollmsModels, isLoadingLollmsModels,
        appFilters, mcpFilters, promptFilters, personalityFilters, systemLogs, isLoadingSystemLogs,
        processLogs, isLoadingProcessLogs, processLogsParams, processLogsMeta,
        systemRequirements, isLoadingRequirements,
        modelDisplayMode,
        personalityCategories, personalityZooStats,

        // Actions
        forceAllUsersConfig, 
        fetchDashboardStats, fetchAlertSummary, setAlertSummary, fetchConnectedUsers, broadcastMessage, createBackup, analyzeSystemLogs,
        fetchServiceDashboard, resetServiceUsage, 
        fetchSystemStatus, killProcess, fetchModelUsageStats, fetchTopUsers, fetchUserUsageTimeline, clearUserUsageTimelines, fetchServerInfo, purgeUnusedUploads,
        fetchConsumptionAnalytics, exportConsumptionAnalytics,
        fetchAllUsers, activateUser, disconnectUser, bulkActivateUsers, bulkDeactivateUsers, bulkDisconnectUsers, bulkSetRole,
        fetchUserStats, exportUserStats, fetchUserTokenQuota, updateUserTokenQuota, updateGlobalTokenQuota, batchUpdateUsers, fetchGlobalGenerationStats,
    fetchUserDiskQuota, updateUserDiskQuota, batchUpdateUserDiskQuota,
    userUsageDetails, userUsageDetailsLoading, fetchUserUsageDetails, clearUserUsageDetails,
        newUserDefaults, userDefaultsCatalog, isLoadingUserDefaults,
        fetchNewUserDefaults, updateNewUserDefaults, bulkApplyUserConfig, fetchUserConfig,
        fetchGlobalSettings, updateGlobalSettings, fetchAiBotSettings, updateAiBotSettings, triggerBatchModeration, triggerFullRemoderation,
        uploadWelcomeLogo, removeWelcomeLogo, uploadSslFile, importOpenWebUIData, fetchAdminAvailableLollmsModels, generateIconForModel,
        
        autoCreateProfilesForBinding,
        fetchBindings, fetchAvailableBindingTypes, addBinding, updateBinding, deleteBinding, fetchBindingModels, fetchModelProfileSchema, getModelCtxSize, saveModelAlias, deleteModelAlias, executeBindingCommand, resolveBindingCommandParam,
        fetchTtiBindings, fetchAvailableTtiBindingTypes, addTtiBinding, updateTtiBinding, deleteTtiBinding, fetchTtiBindingModels, saveTtiModelAlias, deleteTtiModelAlias, executeTtiBindingCommand, resolveTtiBindingCommandParam,
        fetchTtsBindings, fetchAvailableTtsBindingTypes, addTtsBinding, updateTtsBinding, deleteTtsBinding, fetchTtsBindingModels, saveTtsModelAlias, deleteTtsModelAlias, executeTtsBindingCommand, resolveTtsBindingCommandParam,
        fetchSttBindings, fetchAvailableSttBindingTypes, addSttBinding, updateSttBinding, deleteSttBinding, fetchSttBindingModels, saveSttModelAlias, deleteSttModelAlias, executeSttBindingCommand, resolveSttBindingCommandParam,
        fetchTtvBindings, fetchAvailableTtvBindingTypes, addTtvBinding, updateTtvBinding, deleteTtvBinding, fetchTtvBindingModels, saveTtvModelAlias, deleteTtvModelAlias, executeTtvBindingCommand, resolveTtvBindingCommandParam,
        fetchTtmBindings, fetchAvailableTtmBindingTypes, addTtmBinding, updateTtmBinding, deleteTtmBinding, fetchTtmBindingModels, saveTtmModelAlias, deleteTtmModelAlias, executeTtmBindingCommand, resolveTtmBindingCommandParam,
        fetchSecretsBindings, fetchAvailableSecretsBindingTypes, addSecretsBinding, updateSecretsBinding, deleteSecretsBinding,
        fetchSecretsBindingModels, saveSecretsModelAlias, deleteSecretsModelAlias, executeSecretsBindingCommand, resolveSecretsBindingCommandParam,
        fetchRagBindings, fetchAvailableRagBindingTypes, addRagBinding, updateRagBinding, deleteRagBinding, fetchRagBindingModels, saveRagModelAlias, deleteRagModelAlias, fetchRagModelsForType, addOrUpdateRagAlias, deleteRagAlias, fetchAvailableRagVectorizers,

        fetchZooRepositories, addZooRepository, deleteZooRepository, pullZooRepository, pullAllZooRepositories,
        fetchMcpZooRepositories, addMcpZooRepository, deleteMcpZooRepository, pullMcpZooRepository, pullAllMcpZooRepositories,
        fetchPromptZooRepositories, addPromptZooRepository, deletePromptZooRepository, pullPromptZooRepository, pullAllPromptZooRepositories,
        fetchPersonalityZooRepositories, addPersonalityZooRepository, deletePersonalityZooRepository, pullPersonalityZooRepository,
        fetchZooApps, installZooApp, fetchAppReadme,
        fetchZooMcps, installZooMcp, fetchMcpReadme,
        fetchZooPrompts, installZooPrompt, fetchPromptReadme,
        fetchZooPersonalities, installZooPersonality, fetchPersonalityReadme,
        fetchZooSkills, installZooSkill, fetchSkillReadme,
        fetchSkillZooRepositories, addSkillZooRepository, deleteSkillZooRepository, pullSkillZooRepository, pullAllSkillZooRepositories,
        
        createSystemPrompt, updateSystemPrompt, deleteSystemPrompt, updateSystemPromptFromZoo, generateSystemPrompt,
        fetchInstalledApps, fetchNextAvailablePort, startApp, stopApp, restartApp, updateApp, uninstallApp, updateInstalledApp, fetchAppLog, fetchAppConfigSchema, fetchAppConfig, updateAppConfig, fetchAppEnv, updateAppEnv,
        deleteRegisteredApp, deleteRegisteredMcp, syncInstallations, purgeBrokenInstallation, fixBrokenInstallation, handleAppStatusUpdate,

        fetchFunFacts, fetchFunFactCategories, createFunFact, updateFunFact, deleteFunFact, createFunFactCategory, updateFunFactCategory, deleteFunFactCategory, exportFunFacts, exportCategory, importFunFacts, importCategoryFromFile, generateFunFacts,
        fetchNewsArticles, updateNewsArticle, deleteBatchNewsArticles, fetchSystemLogs,
        fetchProcessLogs, clearProcessLogs,

        sendEmailToUsers, sendEmailToUser, enhanceEmail, composeEmail, triggerRssScraping, refreshZooCache, generateSelfSignedCert, downloadCertificate, downloadTrustScript,
        fetchModelZooHardware, fetchModelZooEntries, fetchModelZooPlan, installModelZooEntry,
        fetchBindingZoo, installLlmFromZoo, fetchTtiBindingZoo, installTtiFromZoo, fetchTtsBindingZoo, installTtsFromZoo, fetchSttBindingZoo, installSttFromZoo,
        fetchTtvBindingZoo, installTtvFromZoo, fetchTtmBindingZoo, installTtmFromZoo,

        fetchModerationQueue, approveContent, deleteContent,
        fetchRequirements, installRequirement, fixAllRequirements,
        sanitizeDatabase,
        createUser, deleteUser,
        setAsBeginnerDefault,
    };
});
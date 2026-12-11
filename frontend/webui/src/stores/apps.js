
import { defineStore } from 'pinia';
import { ref } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';

/**
 * Apps Studio state.
 *
 * Each app is a `LollmsDiscussion` tagged `app_project_kind` (see
 * `backend/routers/apps_studio.py`). The discussion hosts the chat about the
 * code and its **artefacts** are the app's files, so every edit keeps version
 * history for free.
 *
 * Apps are plain HTML/CSS/JS bundles served by the platform under their own
 * sub-path (`/api/apps-studio/serve/<owner>/<slug>/`) â€” no per-app port.
 *
 * Two flavours coexist:
 *  - `user` projects: created by anyone, editable only by their owner.
 *  - `zoo` projects: installed by an administrator from the Apps Zoo. Every
 *    user can open and use them, but `can_edit` is only granted to admins.
 */
export const useAppsStore = defineStore('apps', () => {
    const uiStore = useUiStore();

    // â”€â”€ Project list â”€â”€
    const apps = ref([]);
    const isLoadingApps = ref(false);
    const activeAppId = ref(null);

    // â”€â”€ Active app content â”€â”€
    const activeApp = ref(null);
    const files = ref({});           // path -> content (text files)
    const fileList = ref([]);        // [{ path, version, artefact_type, binary }]
    const canEdit = ref(false);
    const isLoadingApp = ref(false);
    const dirtyPaths = ref(new Set());
    const isSaving = ref(false);

    function _notify(message, type = 'info') {
        uiStore.addNotification(message, type);
    }

    /**
     * Encode a relative app path for use inside a `:path` URL segment.
     *
     * Each segment is encoded on its own so the `/` separators survive (the
     * route is declared `{file_path:path}`), while spaces and `#` stay safe.
     */
    function _encodePath(path) {
        return String(path || '')
            .split('/')
            .map(segment => encodeURIComponent(segment))
            .join('/');
    }

    /**
     * Absolute URL of a served app file. Returns the base app URL when no file
     * is given, so callers can build iframe/preview sources easily.
     */
    function serveUrl(app, path = '') {
        if (!app) return '';
        const base = app.url || `/api/apps-studio/serve/${app.owner}/${app.slug}/`;
        if (!path) return base;
        const cleanPath = path.replace(/^\/+/, '');
        return `${base.replace(/\/+$/, '')}/${cleanPath}`;
    }

    /** Best-effort entry document of the active app. */
    function entryUrl(app) {
        if (!app) return '';
        return serveUrl(app, app.entry || 'index.html');
    }

    function _applyBundle(data) {
        activeApp.value = data;
        canEdit.value = !!data.can_edit;
        files.value = data.contents && typeof data.contents === 'object' ? { ...data.contents } : {};
        fileList.value = Array.isArray(data.files) ? data.files : [];
        dirtyPaths.value = new Set();
    }

    // â”€â”€ Project list â”€â”€
    async function fetchApps() {
        isLoadingApps.value = true;
        try {
            const { data } = await apiClient.get('/api/apps-studio/apps');
            apps.value = Array.isArray(data) ? data : [];
            return apps.value;
        } catch (e) {
            console.error('Failed to fetch apps:', e);
            apps.value = [];
            return [];
        } finally {
            isLoadingApps.value = false;
        }
    }

    async function createApp(title, description = '') {
        const formData = new FormData();
        formData.append('title', (title || 'New App').trim() || 'New App');
        formData.append('description', description);
        try {
            const { data } = await apiClient.post('/api/apps-studio/apps', formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            apps.value.unshift({
                id: data.id,
                owner: data.owner,
                title: data.title,
                slug: data.slug,
                description: data.description,
                entry: data.entry,
                source: data.source,
                version: data.version,
                url: data.url,
                icon: null,
                db_app_id: null,
            });
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Failed to create the app.', 'error');
            throw e;
        }
    }

    /** Rename an app in place (the slug is derived by the server unless given). */
    async function renameApp(appId, title, slug = null) {
        if (!appId) return null;
        const payload = { title };
        if (slug !== null) payload.slug = slug;
        try {
            const { data } = await apiClient.put(`/api/apps-studio/apps/${appId}/settings`, payload);
            _applyBundle(data);
            _syncListMeta();
            _notify(`Renamed to "${data.title}".`, 'success');
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Failed to rename the app.', 'error');
            throw e;
        }
    }

    /**
     * Fork an app into a new project owned by the caller.
     *
     * Works on apps the user can only *use* (a friend's shared app or a zoo
     * app), because reading is a use right while the copy is always ours.
     */
    async function duplicateApp(appId, title = null) {
        if (!appId) return null;
        try {
            const { data } = await apiClient.post(
                `/api/apps-studio/apps/${appId}/duplicate`,
                title ? { title } : {}
            );
            apps.value.unshift({
                id: data.id,
                owner: data.owner,
                title: data.title,
                slug: data.slug,
                description: data.description,
                entry: data.entry,
                source: data.source,
                version: data.version,
                url: data.url,
                icon: null,
                db_app_id: null,
            });
            _notify(`Duplicated as "${data.title}".`, 'success');
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Failed to duplicate the app.', 'error');
            throw e;
        }
    }

    async function deleteApp(appId) {
        try {
            await apiClient.delete(`/api/apps-studio/apps/${appId}`);
            apps.value = apps.value.filter(a => a.id !== appId);
            if (activeAppId.value === appId) {
                activeAppId.value = null;
                activeApp.value = null;
                files.value = {};
                fileList.value = [];
            }
            _notify('App deleted.', 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Failed to delete the app.', 'error');
            throw e;
        }
    }

    // â”€â”€ Active app â”€â”€
    async function loadApp(appId) {
        if (!appId) return null;
        activeAppId.value = appId;
        isLoadingApp.value = true;
        try {
            const { data } = await apiClient.get(`/api/apps-studio/apps/${appId}`);
            _applyBundle(data);
            return data;
        } catch (e) {
            _notify('Could not load the app.', 'error');
            activeApp.value = null;
            return null;
        } finally {
            isLoadingApp.value = false;
        }
    }

    function updateFileContent(path, content) {
        if (!path) return;
        files.value = { ...files.value, [path]: content };
        dirtyPaths.value = new Set([...dirtyPaths.value, path]);
    }

    function isDirty(path) {
        return dirtyPaths.value.has(path);
    }

    async function saveFile(path) {
        if (!activeAppId.value || !path) return;
        if (!canEdit.value) {
            _notify('Only an administrator can modify an app installed from the zoo.', 'warning');
            return;
        }
        isSaving.value = true;
        try {
            const { data } = await apiClient.put(`/api/apps-studio/apps/${activeAppId.value}/files`, {
                path,
                content: files.value[path] ?? '',
            });
            _applyBundle(data);
            _syncListMeta();
            _notify(`Saved ${path}.`, 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || `Failed to save ${path}.`, 'error');
            throw e;
        } finally {
            isSaving.value = false;
        }
    }

    async function saveAllDirty() {
        const paths = [...dirtyPaths.value];
        if (!paths.length) return;
        for (const path of paths) {
            await saveFile(path);
        }
    }

    async function createFile(path, content = '') {
        if (!activeAppId.value || !path) return;
        isSaving.value = true;
        try {
            const { data } = await apiClient.put(`/api/apps-studio/apps/${activeAppId.value}/files`, {
                path,
                content,
            });
            _applyBundle(data);
            _syncListMeta();
            _notify(`Created ${path}.`, 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || `Failed to create ${path}.`, 'error');
            throw e;
        } finally {
            isSaving.value = false;
        }
    }

    async function deleteFile(path) {
        if (!activeAppId.value || !path) return;
        try {
            const { data } = await apiClient.delete(
                `/api/apps-studio/apps/${activeAppId.value}/files/${encodeURIComponent(path)}`
            );
            _applyBundle(data);
            _syncListMeta();
            _notify(`Deleted ${path}.`, 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || `Failed to delete ${path}.`, 'error');
            throw e;
        }
    }

    async function uploadAsset(file, path = '') {
        if (!activeAppId.value || !file) return;
        const formData = new FormData();
        formData.append('file', file);
        formData.append('path', path || file.name);
        try {
            const { data } = await apiClient.post(
                `/api/apps-studio/apps/${activeAppId.value}/assets`,
                formData,
                { headers: { 'Content-Type': 'multipart/form-data' } }
            );
            _applyBundle(data);
            _syncListMeta();
            _notify(`Uploaded ${path || file.name}.`, 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Upload failed.', 'error');
            throw e;
        }
    }

    async function updateSettings(settings) {
        if (!activeAppId.value) return;
        try {
            const { data } = await apiClient.put(
                `/api/apps-studio/apps/${activeAppId.value}/settings`,
                settings
            );
            _applyBundle(data);
            _syncListMeta();
            _notify('App settings saved.', 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Failed to save the settings.', 'error');
            throw e;
        }
    }

    async function syncFromZoo() {
        if (!activeAppId.value) return;
        try {
            const { data } = await apiClient.post(
                `/api/apps-studio/apps/${activeAppId.value}/sync-from-zoo`
            );
            _applyBundle(data);
            _syncListMeta();
            _notify(`Re-imported ${data.imported_files ?? 0} file(s) from the zoo.`, 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Failed to sync from the zoo.', 'error');
            throw e;
        }
    }

    function _syncListMeta() {
        if (!activeApp.value) return;
        const summary = apps.value.find(a => a.id === activeApp.value.id);
        if (!summary) return;
        summary.title = activeApp.value.title;
        summary.slug = activeApp.value.slug;
        summary.description = activeApp.value.description;
        summary.entry = activeApp.value.entry;
        summary.url = activeApp.value.url;
    }
    // â”€â”€ Sharing â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    async function fetchShares(appId) {
        const { data } = await apiClient.get(`/api/apps-studio/apps/${appId}/shares`);
        return data;
    }

    async function saveShares(appId, usernames) {
        try {
            const { data } = await apiClient.put(
                `/api/apps-studio/apps/${appId}/shares`,
                { usernames }
            );
            _notify(
                data.shared_with.length
                    ? `Shared with ${data.shared_with.length} friend(s).`
                    : 'Sharing disabled for this app.',
                'success'
            );
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not update sharing.', 'error');
            throw e;
        }
    }

    async function revokeShare(appId, username) {
        try {
            const { data } = await apiClient.delete(
                `/api/apps-studio/apps/${appId}/shares/${encodeURIComponent(username)}`
            );
            _notify(`Access revoked for ${username}.`, 'success');
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not revoke access.', 'error');
            throw e;
        }
    }

    // ── File versions ───────────────────────────────────────────────────────
    /**
     * Version history of one app file.
     *
     * App files are discussion artefacts, so every save already produced a new
     * version — the overlay only has to read that chain back.
     */
    async function fetchFileHistory(appId, path) {
        const { data } = await apiClient.get(
            `/api/apps-studio/apps/${appId}/files/${_encodePath(path)}/history`
        );
        return data;
    }

    /** Content of one file version (`version` omitted = the live version). */
    async function fetchFileVersion(appId, path, version = null) {
        const query = version === null || version === undefined ? '' : `?version=${version}`;
        const { data } = await apiClient.get(
            `/api/apps-studio/apps/${appId}/files/${_encodePath(path)}/content${query}`
        );
        return data;
    }

    /** Restore a previous version of one file (recorded as a new version). */
    async function revertFile(appId, path, version) {
        try {
            const { data } = await apiClient.post(
                `/api/apps-studio/apps/${appId}/files/${_encodePath(path)}/revert`,
                { version }
            );
            _applyBundle(data);
            _syncListMeta();
            _notify(`Restored ${path} to version ${version}.`, 'success');
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || `Could not restore ${path}.`, 'error');
            throw e;
        }
    }

    /**
     * Download the app as a self-contained FastAPI project.
     * The server streams a ZIP; save it through an object URL so the download
     * works even though the request carries an Authorization header.
     */
    async function exportApp(appId) {
        try {
            const response = await apiClient.get(
                `/api/apps-studio/apps/${appId}/export`,
                { responseType: 'blob' }
            );
            const disposition = response.headers['content-disposition'] || '';
            const match = disposition.match(/filename="?([^";]+)"?/);
            const filename = match ? match[1] : 'app-standalone.zip';

            const url = URL.createObjectURL(new Blob([response.data], { type: 'application/zip' }));
            const link = document.createElement('a');
            link.href = url;
            link.download = filename;
            document.body.appendChild(link);
            link.click();
            link.remove();
            setTimeout(() => URL.revokeObjectURL(url), 10000);
            _notify('Standalone bundle downloaded.', 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Export failed.', 'error');
            throw e;
        }
    }

    return {
        apps, isLoadingApps, activeAppId,
        activeApp, files, fileList, canEdit, isLoadingApp, dirtyPaths, isSaving,
        serveUrl, entryUrl,
        fetchApps, createApp, deleteApp, renameApp, duplicateApp,
        loadApp, updateFileContent, isDirty,
        saveFile, saveAllDirty, createFile, deleteFile, uploadAsset,
        updateSettings, syncFromZoo,
        fetchShares, saveShares, revokeShare, exportApp,
        fetchFileHistory, fetchFileVersion, revertFile,
    };
});

import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import apiClient from '../services/api';
import router from '../router';
import { useUiStore } from './ui';
import { useDataStore } from './data';
/**
 * Apps Studio state.
 *
 * Each app is a `LollmsDiscussion` tagged `app_project_kind` (see
 * `backend/routers/apps_studio.py`). The discussion hosts the chat about the
 * code and its **artefacts** are the app's files, so every edit keeps version
 * history for free.
 *
 * Apps are plain HTML/CSS/JS bundles served by the platform under their own
 * sub-path (`/api/apps-studio/serve/<owner>/<slug>/`), no per-app port.
 *
 * Two flavours coexist:
 *  - `user` projects: created by anyone, editable only by their owner.
 *  - `zoo` projects: installed by an administrator from the Apps Zoo. Every
 *    user can open and use them, but `can_edit` is only granted to admins.
 */
export const useAppsStore = defineStore('apps', () => {
    const uiStore = useUiStore();
    // ── Project list ──
    const apps = ref([]);
    const isLoadingApps = ref(false);
    const activeAppId = ref(null);

    /** Projects the caller can edit (their own user apps). */
    const ownedApps = computed(() => apps.value.filter(app => (app.source || 'user') !== 'zoo'));

    /** Admin-installed zoo apps (read-only for non-admins). */
    const zooApps = computed(() => apps.value.filter(app => app.source === 'zoo'));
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
    /**
 * Refresh the DBApp registry lists that the user menu reads.
 *
 * `fetchApps()` in THIS store reloads studio PROJECTS, which is a different
 * list: the user menu is fed by `dataStore.userApps` / `dataStore.systemApps`,
 * filled from `/api/apps`. Publishing writes a registry row, so without this
 * call the app exists in the database but stays invisible under "Running Apps"
 * until a full page reload.
 */
function _refreshRegistryApps() {
    try {
        useDataStore().fetchApps();
    } catch (e) {
        // The menu is a convenience surface: a failed refresh must never turn a
        // successful publish into an error.
    }
}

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

    async function createApp(title, description = '', template = null) {
        const formData = new FormData();
        formData.append('title', (title || 'New App').trim() || 'New App');
        formData.append('description', description);
        // Optional template chosen in the new-app wizard. Sent only when the
        // user actually picked something, so a plain creation keeps producing
        // the single-file starter.
        //
        // `template_features` is always sent (possibly empty) whenever a template
        // object is present: an empty list means "the user unticked everything",
        // which the backend must honour instead of re-inheriting the preset's
        // default features.
        if (template && typeof template === 'object') {
            formData.append('template_blueprint', template.blueprint || '');
            formData.append('template_theme', template.theme || '');
            formData.append('template_device', template.device || '');
            formData.append('template_preset', template.preset || '');
            const features = Array.isArray(template.features) ? template.features : [];
            formData.append('template_features', features.join(','));
        }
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
            // Re-fetch the authoritative list so ordering/filters/source
            // metadata stay correct after creation.
            await fetchApps();
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Failed to create the app.', 'error');
            throw e;
        }
    }
    /**
     * Rename an app in place (the slug is derived by the server unless given).
     *
     * The list's `⋮` menu lets a user rename ANY row, so this must not assume
     * the renamed app is the open one: applying the returned bundle
     * unconditionally would swap the editor over to an app the user never
     * asked to open. Only the active app takes the full bundle; every other
     * row is updated in place from the summary the server returns.
     */
    async function renameApp(appId, title, slug = null) {
        if (!appId) return null;
        const payload = { title };
        if (slug !== null) payload.slug = slug;
        try {
            const { data } = await apiClient.put(`/api/apps-studio/apps/${appId}/settings`, payload);
            const isActive = activeAppId.value === appId;
            if (isActive) {
                _applyBundle(data);
                _syncListMeta();
            } else {
                _mergeListSummary(appId, data);
            }
            await fetchApps();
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
            await fetchApps();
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
            await fetchApps();
            _notify('App deleted.', 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Failed to delete the app.', 'error');
            throw e;
        }
    }
    // â”€â”€ Active app â”€â”€

    /**
     * Fetch the app bundle.
     *
     * `silent` skips the `isLoadingApp` flag so the workspace stays mounted and
     * only the file list + contents swap in place. Background refreshes (after
     * an assistant turn, after saving) used to raise the flag, which made the
     * workspace render its full-screen spinner branch and remount the editor,
     * the tree and the preview iframe on every turn.
     */
    async function loadApp(appId, { silent = false } = {}) {
        if (!appId) return null;
        activeAppId.value = appId;
        if (!silent) isLoadingApp.value = true;
        try {
            const { data } = await apiClient.get(`/api/apps-studio/apps/${appId}`);
            _applyBundle(data, { preserveDirty: silent });
            return data;
        } catch (e) {
            // A non-admin opening a system (zoo) app gets 403 from the code
            // endpoint: that is not an error to shout about, it is the normal
            // "you may USE this app but not read its source" path.
            if (e?.response?.status === 403) {
                activeApp.value = null;
                files.value = {};
                fileList.value = [];
                canEdit.value = false;
                return 'forbidden';
            }
            _notify('Could not load the app.', 'error');
            activeApp.value = null;
            return null;
        } finally {
            if (!silent) isLoadingApp.value = false;
        }
    }

    /**
     * Re-read the app files. Silent by default: a refresh must never unmount
     * the workspace (the tree, editor and preview iframe stay live), it only
     * swaps the artefact list and the file contents.
     */
    async function refreshFiles(appId = null, { silent = true } = {}) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        return loadApp(target, { silent });
    }

    /**
     * Apply a fetched bundle to the store.
     *
     * With `preserveDirty` the user's unsaved edits win over the server copy
     * and the dirty set survives, so a background refresh after a turn can
     * never discard what the user is typing in the editor.
     */
    function _applyBundle(data, { preserveDirty = false } = {}) {
        activeApp.value = data;
        canEdit.value = !!data.can_edit;
        const incoming = data.contents && typeof data.contents === 'object' ? { ...data.contents } : {};
        if (preserveDirty && dirtyPaths.value.size) {
            const nextFiles = { ...incoming };
            const nextDirty = new Set();
            for (const path of dirtyPaths.value) {
                if (!(path in files.value)) continue;
                nextFiles[path] = files.value[path];
                nextDirty.add(path);
            }
            files.value = nextFiles;
            dirtyPaths.value = nextDirty;
        } else {
            files.value = incoming;
            dirtyPaths.value = new Set();
        }
        fileList.value = Array.isArray(data.files) ? data.files : [];
    }

    /**
     * True when the selected project is a system (zoo) app whose code the
     * caller may not inspect. The backend returns 403 for non-admin code
     * reads; the list uses this to route to the "Use app" preview instead.
     */
    function isSystemApp(app) {
        return Boolean(app && (app.is_system || app.source === 'zoo'));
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

    /**
     * Encode an artefact title for the `{artefact_title:path}` route segment.
     * Mirrors the main-chat store: dots are percent-escaped twice so a static
     * file handler never mistakes `icon.png` for a file path.
     */
    function _encodeArtefactTitle(title) {
        return encodeURIComponent(title).replace(/\./g, '%2E').replace(/%/g, '%25');
    }

    /** Rename an app file (an artefact of the app's discussion). */
    async function renameFile(path, newTitle) {
        const next = String(newTitle || '').trim();
        if (!activeAppId.value || !path || !next || next === path) return;
        try {
            const encoded = _encodeArtefactTitle(path);
            await apiClient.put(
                `/api/discussions/${activeAppId.value}/artefacts/${encoded}/rename`,
                { new_title: next, new_type: null }
            );
            await refreshFiles(activeAppId.value);
            _notify(`Renamed to '${next}'.`, 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || `Failed to rename ${path}.`, 'error');
            throw e;
        }
    }

    /** Set a file's multi-tier visibility (FULL / METADATA / TREE_UNLOCKABLE / TREE_LOCKED / HIDDEN). */
    async function setFileVisibility(path, visibility) {
        if (!activeAppId.value || !path || !visibility) return;
        const encoded = _encodeArtefactTitle(path);
        await apiClient.put(
            `/api/discussions/${activeAppId.value}/artefacts/${encoded}/visibility`,
            null,
            { params: { visibility } }
        );
        await refreshFiles(activeAppId.value);
        _notify(`Visibility set to ${visibility}.`, 'success');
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

    /**
     * Jump straight to a studio project from anywhere (e.g. an installed zoo
     * app card): navigate first so the workspace mounts, then load the bundle.
     */
    async function openAppInStudio(appId) {
        if (!appId) return null;
        if (router.currentRoute.value.name !== 'AppsStudio') {
            await router.push({ name: 'AppsStudio' });
        }
        return loadApp(appId);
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
        _mergeListSummary(activeApp.value.id, activeApp.value);
    }
    /**
     * Copy the mutable summary fields of an app payload onto its row.
     *
     * Renaming or renaming+re-slugging a NON-active app produces a fresh bundle
     * for that app; the list row still has to reflect the new title, slug and
     * URL (the URL contains the slug, so a stale row would serve the old path).
     */
    function _mergeListSummary(appId, source) {
        if (!appId || !source) return;
        const summary = apps.value.find(a => a.id === appId);
        if (!summary) return;
        summary.title = source.title;
        summary.slug = source.slug;
        summary.description = source.description;
        summary.entry = source.entry;
        summary.url = source.url;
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
    // ── Pre-flight checks ───────────────────────────────────────────────────
    // ── Runtime console ─────────────────────────────────────────────────────
    /**
     * Read the live preview's captured console output.
     *
     * Served app documents report errors back to the platform
     * (`backend/routers/apps_studio_console.py`), where the Studio assistant
     * reads them through its `read_app_console` tool. This exposes the same
     * buffer to the UI so a human can inspect it too.
     */
    async function fetchConsole(appId = null, { level = 'warn', limit = 100 } = {}) {
        const app = appId ? apps.value.find(a => a.id === appId) : activeApp.value;
        if (!app) return null;
        try {
            const { data } = await apiClient.get(
                `/api/apps-studio/console/${app.owner}/${app.slug}`,
                { params: { level, limit } }
            );
            return data;
        } catch (e) {
            return null;
        }
    }
    /** Erase the captured console buffer for this app. */
    async function clearConsole(appId = null) {
        const app = appId ? apps.value.find(a => a.id === appId) : activeApp.value;
        if (!app) return null;
        try {
            const { data } = await apiClient.delete(
                `/api/apps-studio/console/${app.owner}/${app.slug}`
            );
            _notify(`Cleared ${data.removed ?? 0} console entrie(s).`, 'info');
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not clear the console.', 'error');
            return null;
        }
    }
    // ── Full-page asset audit ───────────────────────────────────────────────
    const assetReport = ref(null);
    const isAuditingAssets = ref(false);
    /**
     * Verify every asset the app would request when opened full-page.
     *
     * `testApp()` checks bundle structure; this answers a different question:
     * will the CSS, JS, images, fonts and audio actually load with a usable
     * content type? It also walks stylesheets, resolving `url(...)` relative to
     * the stylesheet that declares it -- the usual cause of missing fonts.
     */
    // ── Design templates & companion configuration ─────────────────────────
    const designCatalog = ref(null);
    const designChoice = ref(null);
    const companionConfig = ref(null);
    const isLoadingDesign = ref(false);
    const isApplyingTemplate = ref(false);
    /** Curated preset combinations offered by the new-app wizard gallery. */
    const templatePresets = computed(() => designCatalog.value?.presets || []);
    /** Multi-select build features offered by the new-app wizard. */
    const templateFeatures = computed(() => designCatalog.value?.features || []);
    /** App kinds (app / web / game / motion) the wizard groups templates by. */
    const templateKinds = computed(() => designCatalog.value?.kinds || []);
    /** Themes, blueprints and device strategies (cached for the session). */
    async function fetchDesignCatalog(force = false) {
        if (designCatalog.value && !force) return designCatalog.value;
        try {
            const { data } = await apiClient.get('/api/apps-studio/design/catalog');
            designCatalog.value = data;
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not load the design catalog.', 'error');
            return null;
        }
    }
    /** The app's stored design choice plus its companion configuration. */
    async function fetchAppConfig(appId = null) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        isLoadingDesign.value = true;
        try {
            const { data } = await apiClient.get(`/api/apps-studio/apps/${target}/config`);
            designChoice.value = data?.design || null;
            companionConfig.value = data?.companion || null;
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not load the app configuration.', 'error');
            return null;
        } finally {
            isLoadingDesign.value = false;
        }
    }
    /** Record a design choice without writing any file. */
    async function saveDesignChoice(choice, appId = null) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        try {
            const { data } = await apiClient.put(
                `/api/apps-studio/apps/${target}/design`,
                choice || {}
            );
            designChoice.value = data?.design || designChoice.value;
            return data?.design;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not save the design choice.', 'error');
            throw e;
        }
    }
    /**
     * Materialise the chosen template into the project.
     *
     * This writes index.html + the CSS/JS files through the artefact pipeline,
     * so the previous content stays revertible from the Versions tab.
     */
    async function applyTemplate(choice, { overwrite = true } = {}, appId = null) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        isApplyingTemplate.value = true;
        try {
            const { data } = await apiClient.post(
                `/api/apps-studio/apps/${target}/apply-template`,
                { ...(choice || {}), overwrite }
            );
            designChoice.value = data?.design || designChoice.value;
            if (data?.bundle) _applyBundle(data.bundle);
            const created = (data?.created || []).length;
            const replaced = (data?.overwritten || []).length;
            _notify(
                `Template applied — ${created} file(s) created, ${replaced} rewritten.`,
                'success'
            );
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not apply the template.', 'error');
            throw e;
        } finally {
            isApplyingTemplate.value = false;
        }
    }
    /** Update the companion's capabilities, effort level or attached skills. */
    /**
     * Restyle the EXISTING app through the companion, not by overwriting files.
     *
     * Once the app holds real code, applying a template would destroy it. The
     * honest way to change its look is to ask the model to do it with the
     * design tokens it already has, so this persists the chosen style as the
     * project's design choice (so the per-turn brief agrees with the intent)
     * and returns the prompt the caller should send to the companion.
     */
    async function restyleApp(choice, appId = null) {
        const target = appId || activeAppId.value;
        const blueprint = (choice && choice.blueprint) || '';
        const theme = (choice && choice.theme) || '';
        const device = (choice && choice.device) || '';
        const features = Array.isArray(choice?.features)
            ? choice.features.filter(Boolean)
            : null;
        if (!target) return null;
        // Only the aspects the user actually changed are restated, so the model
        // does not rewrite structure when the intent was "just change colours".
        const parts = [];
        if (theme) parts.push(`switch the whole app to the "${theme}" theme (its palette, accent and surfaces)`);
        if (blueprint) parts.push(`reorganise the layout into the "${blueprint}" structure`);
        if (device) parts.push(`make the responsive strategy "${device}"`);
        if (features && features.length) {
            parts.push(`also implement these build features: ${features.join(', ')}`);
        }
        if (parts.length === 0) return null;
        const payload = { blueprint, theme, device };
        if (features !== null) payload.features = features;
        await saveDesignChoice(payload, target);
        return (
            `Restyle this app without changing what it does: ${parts.join('; ')}. `
            + 'Reuse the design tokens already defined at the top of the stylesheet '
            + '(background, surface, border, text, accent) instead of introducing new '
            + 'hex colours, keep every existing feature and element id working, and '
            + 'preserve the current file structure. Edit the files in place.'
        );
    }

    async function saveCompanionConfig(partial, appId = null) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        try {
            const { data } = await apiClient.put(
                `/api/apps-studio/apps/${target}/companion`,
                partial || {}
            );
            companionConfig.value = data?.companion || companionConfig.value;
            return data?.companion;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not save the companion settings.', 'error');
            throw e;
        }
    }

    async function testAssets(appId = null) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        isAuditingAssets.value = true;
        try {
            const { data } = await apiClient.post(
                `/api/apps-studio/apps/${target}/test-assets`
            );
            assetReport.value = data;
            const missing = data?.counts?.missing || 0;
            const wrongType = data?.counts?.wrong_type || 0;
            if (missing || wrongType) {
                _notify(
                    `${missing + wrongType} asset(s) would fail full-page — see the report.`,
                    'warning'
                );
            } else {
                _notify('All assets load and are served correctly.', 'success');
            }
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not audit the assets.', 'error');
            throw e;
        } finally {
            isAuditingAssets.value = false;
        }
    }
    // ── Pre-flight checks ───────────────────────────────────────────────────
    const testReport = ref(null);
    const isTesting = ref(false);
    /** Run the server's static validation pass over the app bundle. */
    async function testApp(appId = null) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        isTesting.value = true;
        try {
            const { data } = await apiClient.post(`/api/apps-studio/apps/${target}/test`);
            testReport.value = data;
            const failures = (data?.checks || []).filter(c => c.status === 'fail').length;
            if (failures) {
                _notify(`${failures} blocking issue(s) found — see the report.`, 'warning');
            } else {
                _notify('All checks passed.', 'success');
            }
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not run the checks.', 'error');
            throw e;
        } finally {
            isTesting.value = false;
        }
    }
    // ── Publishing ──────────────────────────────────────────────────────────
    const publishState = ref({ published: false, public: false, can_publish: false, db_app_id: null });
    const isPublishing = ref(false);

    // ── GitHub fork / submit ──
    const githubStatus = ref({
        has_github_source: false,
        upstream: null,
        fork: null,
        has_token: false,
        is_zoo_owner: false,
        can_submit: false,
        direct_push: false,
    });
    const isGithubBusy = ref(false);

    async function fetchGitHubStatus(appId = null) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        try {
            const { data } = await apiClient.get(`/api/apps-studio/apps/${target}/github/status`);
            githubStatus.value = data;
            return data;
        } catch (e) {
            githubStatus.value = {
                has_github_source: false,
                upstream: null,
                fork: null,
                has_token: false,
                is_zoo_owner: false,
                can_submit: false,
                direct_push: false,
            };
            return null;
        }
    }

    /**
     * Fork a zoo app into a private studio project owned by the caller.
     * Returns the created project payload (including any GitHub fork info).
     */
    async function forkZooApp(appId = null, { title = null } = {}) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        isGithubBusy.value = true;
        try {
            const { data } = await apiClient.post(
                `/api/apps-studio/apps/${target}/github/fork`,
                { title }
            );
            _notify('Forked into a new studio project.', 'success');
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not fork the app.', 'error');
            throw e;
        } finally {
            isGithubBusy.value = false;
        }
    }

    /**
     * Submit the active project's files to GitHub: a direct push for the zoo
     * owner, a pull request for any other administrator.
     */
    async function submitGitHubChanges(appId = null, payload = {}) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        isGithubBusy.value = true;
        try {
            const { data } = await apiClient.post(
                `/api/apps-studio/apps/${target}/github/submit`,
                payload
            );
            _notify(
                data.direct_push
                    ? 'Changes pushed to the zoo repository.'
                    : 'Pull request opened against the zoo repository.',
                'success'
            );
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not submit the changes.', 'error');
            throw e;
        } finally {
            isGithubBusy.value = false;
        }
    }

    async function fetchPublishState(appId = null) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        try {
            const { data } = await apiClient.get(`/api/apps-studio/apps/${target}/publish`);
            publishState.value = data;
            return data;
        } catch (e) {
            publishState.value = { published: false, public: false, can_publish: false, db_app_id: null };
            return null;
        }
    }
    /**
     * Publish (or re-publish) the app into the platform registry.
     *
     * `public` is an administrator-only escalation: a public app appears in every
     * user's Running Apps menu, a private one only in its owner's.
     */
    async function publishApp(appId = null, { public: isPublic = false } = {}) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        isPublishing.value = true;
        try {
            const { data } = await apiClient.post(
                `/api/apps-studio/apps/${target}/publish`,
                { public: !!isPublic }
            );
            publishState.value = { ...data, can_publish: true };
            // A published app becomes a DBApp registry row, which is what the
            // user menu renders. `fetchApps()` here only reloads studio
            // PROJECTS, so without this refresh the app would exist in the
            // database but never appear in "Running Apps" until a full reload.
            _refreshRegistryApps();
            _notify(
                data.public
                    ? 'Published for every user.'
                    : 'Published to your Running Apps menu.',
                'success'
            );
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Publishing failed.', 'error');
            throw e;
        } finally {
            isPublishing.value = false;
        }
    }

    async function unpublishApp(appId = null) {
        const target = appId || activeAppId.value;
        if (!target) return null;
        isPublishing.value = true;
        try {
            const { data } = await apiClient.delete(`/api/apps-studio/apps/${target}/publish`);
            publishState.value = { ...data, can_publish: true };
            _refreshRegistryApps();
            _notify('App unpublished.', 'info');
            return data;
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Could not unpublish the app.', 'error');
            throw e;
        } finally {
            isPublishing.value = false;
        }
    }
    /**
     * Download the app as a self-contained FastAPI project.
     * The server streams a ZIP; save it through an object URL so the download
     * works even though the request carries an Authorization header.
     */
    async function exportApp(appId, target = 'fastapi') {
        try {
            const response = await apiClient.get(
                `/api/apps-studio/apps/${appId}/export`,
                { responseType: 'blob', params: { target } }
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
            _notify(`Standalone ${target} bundle downloaded.`, 'success');
        } catch (e) {
            _notify(e?.response?.data?.detail || 'Export failed.', 'error');
            throw e;
        }
    }

    let exportTargetsCache = null;
    /** Supported export targets (cached), from GET /api/apps-studio/export-targets. */
    async function fetchExportTargets() {
        if (exportTargetsCache) return exportTargetsCache;
        try {
            const { data } = await apiClient.get('/api/apps-studio/export-targets');
            exportTargetsCache = data?.targets || [];
        } catch (e) {
            exportTargetsCache = [];
        }
        return exportTargetsCache;
    }
    return {
        apps, ownedApps, zooApps, isLoadingApps, activeAppId,
        activeApp, files, fileList, canEdit, isLoadingApp, dirtyPaths, isSaving,
        serveUrl, entryUrl, isSystemApp,
        fetchApps, createApp, deleteApp, renameApp, duplicateApp,
        loadApp, openAppInStudio, refreshFiles, updateFileContent, isDirty,
        saveFile, saveAllDirty, createFile, deleteFile, renameFile, setFileVisibility, uploadAsset,
        updateSettings, syncFromZoo,
        fetchShares, saveShares, revokeShare, exportApp, fetchExportTargets,
        fetchFileHistory, fetchFileVersion, revertFile,
        testApp, testReport, isTesting,
        testAssets, assetReport, isAuditingAssets,
        designCatalog, designChoice, companionConfig, isLoadingDesign, isApplyingTemplate,
        templatePresets, templateFeatures, templateKinds,
        fetchDesignCatalog, fetchAppConfig, saveDesignChoice, applyTemplate, restyleApp, saveCompanionConfig,
        fetchConsole, clearConsole,
        fetchPublishState, publishApp, unpublishApp, publishState, isPublishing,
        githubStatus, isGithubBusy,
        fetchGitHubStatus, forkZooApp, submitGitHubChanges,
    };
});

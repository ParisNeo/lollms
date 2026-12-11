
import { defineStore } from 'pinia';
import { ref } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';
import { useImageStore } from './images';

/**
 * Character Studio state — PROJECT (FOLDER) BASED.
 *
 * Each character is a LollmsDiscussion tagged `character_project_kind` (see
 * backend/routers/character_studio.py). The folder keeps the character sheet
 * (name / description / style) plus a library of generated images grouped by
 * slot: fullbody, turnaround, closeup, pose, asset3d, tile. Slot -> image-id
 * mappings persist in the discussion metadata (`character_project_settings`).
 *
 * Comic Studio imports these folders, and its composer picks the best slot
 * image for each character that appears on a page.
 */

// Canonical slots — must match backend ASSET_SLOTS order (fallback priority).
export const ASSET_SLOTS = [
    { id: 'fullbody',   emoji: '🧍', label: 'Full Body' },
    { id: 'turnaround', emoji: '🔄', label: 'Turnaround' },
    { id: 'closeup',    emoji: '👤', label: 'Close-up' },
    { id: 'pose',       emoji: '🏃', label: 'Pose' },
    { id: 'asset3d',    emoji: '🧊', label: '3D Asset' },
    { id: 'tile',       emoji: '🎮', label: 'Tile' },
];
export const SLOT_IDS = ASSET_SLOTS.map(s => s.id);

function emptyAssets() {
    return SLOT_IDS.reduce((acc, slot) => { acc[slot] = []; return acc; }, {});
}

export const useCharacterStore = defineStore('character', () => {
    const uiStore = useUiStore();
    const imageStore = useImageStore();

    // ── Project list ──
    const projects = ref([]);
    const isLoadingProjects = ref(false);
    const activeProjectId = ref(null);

    // ── Active character content ──
    const character = ref({ name: '', description: '', style: 'painterly', assets: emptyAssets() });
    const isLoadingCharacter = ref(false);

    let saveTimer = null;

    function _uid() {
        return Math.random().toString(36).slice(2, 10);
    }
    function _notify(msg, type = 'info', ttl) {
        uiStore.addNotification(msg, type, ttl);
    }

    function _normalizeAssets(raw) {
        const assets = emptyAssets();
        if (raw && typeof raw === 'object') {
            for (const slot of SLOT_IDS) {
                const ids = raw[slot];
                if (Array.isArray(ids)) assets[slot] = ids.filter(Boolean).map(String);
            }
        }
        return assets;
    }

    function _applyBundle(data) {
        character.value = {
            name: data.name || data.title || '',
            description: data.description || '',
            style: data.style || 'painterly',
            assets: _normalizeAssets(data.assets),
        };
    }

    // ── Project CRUD ──
    async function fetchProjects() {
        isLoadingProjects.value = true;
        try {
            const { data } = await apiClient.get('/api/character-studio/projects');
            projects.value = Array.isArray(data) ? data : [];
            return projects.value;
        } catch (e) {
            console.error('Failed to fetch character folders:', e);
            projects.value = [];
            return [];
        } finally {
            isLoadingProjects.value = false;
        }
    }

    async function createProject(title) {
        const formData = new FormData();
        formData.append('title', (title || 'New Character').trim() || 'New Character');
        try {
            const { data } = await apiClient.post('/api/character-studio/projects', formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            projects.value.unshift({ ...data, asset_count: 0 });
            return data;
        } catch (e) {
            const msg = e?.response?.data?.detail || 'Failed to create character folder.';
            _notify(msg, 'error');
            throw e;
        }
    }

    async function deleteProject(projectId) {
        try {
            await apiClient.delete(`/api/character-studio/projects/${projectId}`);
            projects.value = projects.value.filter(p => p.id !== projectId);
            if (activeProjectId.value === projectId) {
                activeProjectId.value = null;
                _reset();
            }
            _notify('Character folder deleted.', 'success');
        } catch (e) {
            const msg = e?.response?.data?.detail || 'Failed to delete character folder.';
            _notify(msg, 'error');
            throw e;
        }
    }

    function _reset() {
        character.value = { name: '', description: '', style: 'painterly', assets: emptyAssets() };
    }

    // ── Load a character folder ──
    async function loadProject(projectId) {
        if (!projectId) return;
        activeProjectId.value = projectId;
        isLoadingCharacter.value = true;
        try {
            const { data } = await apiClient.get(`/api/character-studio/projects/${projectId}`);
            _applyBundle(data);
        } catch (e) {
            console.warn('Could not load character folder:', e);
            _notify('Could not load the character folder.', 'error');
        } finally {
            isLoadingCharacter.value = false;
        }
    }

    // ── Persistence ──
    function scheduleSave() {
        if (!activeProjectId.value) return;
        if (saveTimer) clearTimeout(saveTimer);
        saveTimer = setTimeout(() => { saveTimer = null; persistState(); }, 800);
    }

    async function persistState() {
        if (!activeProjectId.value) return;
        try {
            await apiClient.put(`/api/character-studio/projects/${activeProjectId.value}/state`, {
                title: character.value.name,
                settings: {
                    name: character.value.name,
                    description: character.value.description,
                    style: character.value.style,
                    assets: character.value.assets,
                },
            });
            _syncProjectMeta();
        } catch (e) {
            console.warn('Could not persist character folder:', e);
        }
    }

    function _syncProjectMeta() {
        const p = projects.value.find(x => x.id === activeProjectId.value);
        if (p) {
            p.title = character.value.name || p.title;
            p.style = character.value.style;
            p.asset_count = SLOT_IDS.reduce((n, slot) => n + character.value.assets[slot].length, 0);
        }
    }

    // ── Slot asset management ──
    async function toggleSlotAsset(slot, imageId) {
        if (!activeProjectId.value || !SLOT_IDS.includes(slot)) return;
        const ids = character.value.assets[slot];
        const idx = ids.indexOf(imageId);
        if (idx === -1) ids.push(imageId);
        else ids.splice(idx, 1);
        // Reflect immediately; persist the whole state (idempotent).
        try {
            await apiClient.post(`/api/character-studio/projects/${activeProjectId.value}/assets/toggle`, {
                slot,
                image_id: imageId,
            });
            _syncProjectMeta();
        } catch (e) {
            console.warn('Could not update slot assets:', e);
        }
    }

    async function assignSlotBatch(slot, imageIds) {
        if (!activeProjectId.value || !SLOT_IDS.includes(slot)) return;
        character.value.assets[slot] = [...new Set([...(character.value.assets[slot] || []), ...imageIds])];
        await persistState();
    }

    // Assign image ids to a slot of an ARBITRARY character project (not just the
    // active one). Used by cross-studio flows (e.g. Comic Studio creating a new
    // character chain) that don't want to disturb the Character Studio selection.
    // Each id is toggled on via the dedicated endpoint (idempotent per-image).
    async function assignSlotBatchTo(projectId, slot, imageIds) {
        if (!projectId || !SLOT_IDS.includes(slot) || !imageIds?.length) return;
        try {
            for (const imageId of imageIds) {
                await apiClient.post(`/api/character-studio/projects/${projectId}/assets/toggle`, {
                    slot,
                    image_id: imageId,
                });
            }
            // Keep the in-memory copy in sync if this happens to be the open one.
            if (activeProjectId.value === projectId) {
                await loadProject(projectId);
            }
            _syncProjectMeta();
        } catch (e) {
            console.warn('Could not assign slot assets:', e);
        }
    }

    return {
        projects, isLoadingProjects, activeProjectId, character, isLoadingCharacter,
        fetchProjects, createProject, deleteProject, loadProject,
        persistState, scheduleSave,
        toggleSlotAsset, assignSlotBatch, assignSlotBatchTo,
    };
});

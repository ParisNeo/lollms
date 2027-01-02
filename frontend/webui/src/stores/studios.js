
// Global studio enable/disable state.
//
// The backend stores a `{studio_id: bool}` map in `global_configs` (see
// backend/studios_catalog.py). Non-admins never call the admin endpoint: the
// enabled list is shipped inside `/api/welcome-info`, hydrated by the auth
// store into `authStore.enabledStudios`. The admin Studios Controller updates
// the catalog and broadcasts `settings_updated`, which triggers a refetch.
//
// A studio missing from the enabled list is treated as ENABLED so a client
// that has not yet received the payload never hides the whole UI.

import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import apiClient from '../services/api';

export const STUDIO_CATALOG = [
    { id: 'chat', name: 'Discussion Studio', description: 'Chat and generation with the AI', category: 'Core', icon: 'chat' },
    { id: 'feed', name: 'Social Feed', description: 'Posts, friends and direct messages', category: 'Core', icon: 'home' },
    { id: 'news', name: 'News Studio', description: 'Curated articles and RSS feeds', category: 'Content', icon: 'news' },
    { id: 'notes', name: 'Notes Studio', description: 'Research notes and documentation', category: 'Content', icon: 'notes' },
    { id: 'skills', name: 'Skills Studio', description: 'AI capabilities and tool skills', category: 'Content', icon: 'skills' },
    { id: 'artefacts', name: 'Artefacts Studio', description: 'Live apps, SVG and code artefacts', category: 'Content', icon: 'artefacts' },
    { id: 'notebooks', name: 'Notebook Studio', description: 'Books, slides and research reports', category: 'Content', icon: 'notebooks' },
    { id: 'data', name: 'Data Studio', description: 'RAG datastores and knowledge bases', category: 'Content', icon: 'data' },
    { id: 'flows', name: 'Flow Studio', description: 'Visual workflows and agent logic', category: 'Builders', icon: 'flows' },
    { id: 'apps', name: 'Apps Studio', description: 'Build, preview and publish apps', category: 'Builders', icon: 'apps' },
    { id: 'personalities', name: 'Personality Studio', description: 'AI persona and character design', category: 'Builders', icon: 'personalities' },
    { id: 'images', name: 'Image Studio', description: 'Image generation and albums', category: 'Creative', icon: 'images' },
    { id: 'music', name: 'Music Studio', description: 'Music composition and generation', category: 'Creative', icon: 'music' },
    { id: 'video', name: 'Video Studio', description: 'Video and motion generation', category: 'Creative', icon: 'video' },
    { id: 'voices', name: 'Voices Studio', description: 'Text-to-speech, cloning and transcription', category: 'Creative', icon: 'voices' },
    { id: 'characters', name: 'Character Studio', description: 'Consistent character design', category: 'Creative', icon: 'characters' },
    { id: 'comics', name: 'Comic Book Studio', description: 'Storyboards and comic pages', category: 'Creative', icon: 'comics' },
];

export const STUDIO_IDS = STUDIO_CATALOG.map((s) => s.id);

export const useStudiosStore = defineStore('studios', () => {
    /** Ids explicitly disabled by the administrator. */
    const disabledIds = ref(new Set());
    /** Full catalog (admin view) annotated with its enabled flag. */
    const catalog = ref(STUDIO_CATALOG.map((s) => ({ ...s, enabled: true })));
    const loading = ref(false);
    const hasLoaded = ref(false);

    const enabledIds = computed(() => STUDIO_IDS.filter((id) => !disabledIds.value.has(id)));

    function isEnabled(id) {
        if (!id) return true;
        return !disabledIds.value.has(id);
    }

    /** Apply the enabled list shipped in the public `/api/welcome-info` payload. */
    function applyEnabledList(enabledList) {
        if (!Array.isArray(enabledList)) return;
        const enabledSet = new Set(enabledList);
        const nextDisabled = new Set();
        for (const id of STUDIO_IDS) {
            if (!enabledSet.has(id)) nextDisabled.add(id);
        }
        disabledIds.value = nextDisabled;
        catalog.value = STUDIO_CATALOG.map((s) => ({ ...s, enabled: enabledSet.has(s.id) }));
        hasLoaded.value = true;
    }

    async function fetchCatalog() {
        loading.value = true;
        try {
            const { data } = await apiClient.get('/api/admin/studios');
            applyEnabledList(data.enabled_ids || []);
            if (Array.isArray(data.studios)) {
                catalog.value = data.studios;
            }
            return data;
        } finally {
            loading.value = false;
        }
    }

    async function setStudioEnabled(id, enabled) {
        if (!STUDIO_IDS.includes(id)) return null;
        const { data } = await apiClient.put('/api/admin/studios', { enabled: { [id]: !!enabled } });
        applyEnabledList(data.enabled_ids || []);
        if (Array.isArray(data.studios)) {
            catalog.value = data.studios;
        }
        return data;
    }

    return {
        catalog,
        loading,
        hasLoaded,
        enabledIds,
        isEnabled,
        applyEnabledList,
        fetchCatalog,
        setStudioEnabled,
    };
});

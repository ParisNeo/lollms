
// frontend/webui/src/composables/useResourceSharing.js
//
// Unified sharing engine shared by every studio (discussions, notes, skills,
// personalities, datastores, artefacts, apps).
//
// Each backend resource exposes a different sharing contract, so this module
// normalises them behind ONE adapter interface and ONE common view-model:
//
//   adapter = {
//     label,                    // human name for the resource kind
//     permissionOptions: [{value,label}],
//     defaultPermission,
//     supportsGroups,           // can we grant to a whole group?
//     supportsLiveList,         // is "who has access" a real, revocable list?
//     load(ctx) -> Promise<{ items, sharedGroupIds }>,
//     share(ctx, { userId, username, permission }) -> Promise,
//     updatePermission(ctx, item, permission) -> Promise,
//     revoke(ctx, item) -> Promise,
//   }
//
// `ctx` is the resource descriptor the caller passed to the dialog
// ({ type, id, name, discussionId, extra }). Items are normalised to:
//   { key, userId, username, icon, permission, sharedAt, isGroup, raw }
import { computed, ref, watch } from 'vue';
import apiClient from '../services/api';
import { useSocialStore } from '../stores/social';
import { useDiscussionsStore } from '../stores/discussions';
import { useUiStore } from '../stores/ui';
import { useNotesStore } from '../stores/notes';
import { useSkillsStore } from '../stores/skills';
import { useAppsStore } from '../stores/apps';

// ---------------------------------------------------------------------------
// Adapters
// ---------------------------------------------------------------------------

// Discussions: real revocable link list; per-recipient permission (view|interact).
const discussionAdapter = {
    label: 'Discussion',
    permissionOptions: [
        { value: 'view', label: 'View Only' },
        { value: 'interact', label: 'Can Interact' },
    ],
    defaultPermission: 'view',
    supportsGroups: false,
    supportsLiveList: true,
    async load(ctx) {
        const res = await apiClient.get(`/api/discussions/${ctx.id}/shared-with`);
        const items = (res.data || []).map((s) => ({
            key: `u:${s.share_id}`,
            userId: s.shared_with_user_id,
            username: s.shared_with_username,
            icon: s.shared_with_user_icon,
            permission: s.permission_level,
            sharedAt: s.shared_at,
            isGroup: false,
            raw: s,
        }));
        return { items, sharedGroupIds: [] };
    },
    async share(ctx, { userId, permission }) {
        const discussionsStore = useDiscussionsStore();
        await discussionsStore.shareDiscussion({
            discussionId: ctx.id,
            targetUserId: userId,
            permissionLevel: permission,
        });
    },
    async updatePermission(ctx, item, permission) {
        const discussionsStore = useDiscussionsStore();
        await discussionsStore.shareDiscussion({
            discussionId: ctx.id,
            targetUserId: item.userId,
            permissionLevel: permission,
        });
    },
    async revoke(ctx, item) {
        const discussionsStore = useDiscussionsStore();
        await discussionsStore.revokeShare({ discussionId: ctx.id, shareId: item.raw.share_id });
    },
};

// Datastores: real revocable link list; three-tier permission.
const datastoreAdapter = {
    label: 'Data Store',
    permissionOptions: [
        { value: 'read_query', label: 'Read (Query)' },
        { value: 'read_write', label: 'Read / Write' },
        { value: 'revectorize', label: 'Read / Write + Revectorize' },
    ],
    defaultPermission: 'read_query',
    supportsGroups: false,
    supportsLiveList: true,
    async load(ctx) {
        const res = await apiClient.get(`/api/datastores/${ctx.id}/shared-with`);
        const items = (res.data || []).map((s) => ({
            key: `u:${s.user_id}`,
            userId: s.user_id,
            username: s.username,
            icon: s.icon,
            permission: s.permission_level,
            sharedAt: null,
            isGroup: false,
            raw: s,
        }));
        return { items, sharedGroupIds: [] };
    },
    async share(ctx, { username, permission }) {
        await apiClient.post(`/api/datastores/${ctx.id}/share`, {
            target_username: username,
            permission_level: permission,
        });
    },
    async updatePermission(ctx, item, permission) {
        await apiClient.post(`/api/datastores/${ctx.id}/share`, {
            target_username: item.username,
            permission_level: permission,
        });
    },
    async revoke(ctx, item) {
        await apiClient.delete(`/api/datastores/${ctx.id}/share/${item.userId}`);
    },
};

// Personalities: real revocable link list (read-only); supports groups.
const personalityAdapter = {
    label: 'Personality',
    permissionOptions: [{ value: 'read', label: 'Read Only' }],
    defaultPermission: 'read',
    supportsGroups: true,
    supportsLiveList: true,
    async load(ctx) {
        const res = await apiClient.get('/api/personalities/share/sent', {
            params: { handbag_name: ctx.name },
        });
        const items = [];
        const sharedGroupIds = [];
        for (const s of res.data || []) {
            if (s.group_id) {
                sharedGroupIds.push(s.group_id);
                items.push({
                    key: `g:${s.id}`,
                    userId: null,
                    groupId: s.group_id,
                    username: `Group #${s.group_id}`,
                    icon: null,
                    permission: s.permission,
                    sharedAt: null,
                    isGroup: true,
                    raw: s,
                });
            } else if (s.shared_with_user_id != null) {
                items.push({
                    key: `u:${s.id}`,
                    userId: s.shared_with_user_id,
                    username: s.shared_with_username || `User #${s.shared_with_user_id}`,
                    icon: s.shared_with_icon || null,
                    permission: s.permission,
                    sharedAt: null,
                    isGroup: false,
                    raw: s,
                });
            }
        }
        return { items, sharedGroupIds };
    },
    async share(ctx, { userId, groupId, permission }) {
        await apiClient.post('/api/personalities/share', {
            handbag_name: ctx.name,
            shared_with_user_id: groupId ? null : userId,
            group_id: groupId || null,
            permission: permission || 'read',
        });
    },
    async updatePermission() {
        // Personality sharing is read-only; no permission mutation endpoint.
    },
    async revoke(ctx, item) {
        await apiClient.delete(`/api/personalities/share/${item.raw.id}`);
    },
};

// Apps: whole-list replacement keyed by username; read-only grants.
const appAdapter = {
    label: 'App',
    permissionOptions: [{ value: 'use', label: 'Can Use (read-only)' }],
    defaultPermission: 'use',
    supportsGroups: false,
    supportsLiveList: true,
    async load(ctx) {
        const appsStore = useAppsStore();
        const data = (await appsStore.fetchShares(ctx.id)) || {};
        const items = (data.shared_with || []).map((username) => ({
            key: `u:${username}`,
            userId: null,
            username,
            icon: null,
            permission: 'use',
            sharedAt: null,
            isGroup: false,
            raw: { username },
        }));
        return { items, sharedGroupIds: [], shareUrl: data.share_url };
    },
    async share(ctx, { username }) {
        const appsStore = useAppsStore();
        const data = (await appsStore.fetchShares(ctx.id)) || {};
        const current = data.shared_with || [];
        const next = Array.from(new Set([...current, username]));
        await appsStore.saveShares(ctx.id, next);
    },
    async updatePermission() {
        // App grants are read-only; nothing to mutate.
    },
    async revoke(ctx, item) {
        const appsStore = useAppsStore();
        await appsStore.revokeShare(ctx.id, item.username);
    },
};

// Notes & skills are *copy-on-share*: the backend clones the resource into the
// recipient's account, so there is no live, revocable link. We surface that
// honestly (supportsLiveList: false) and simply re-send a fresh copy.
function makeCopyOnShareAdapter({ label, storeMethod, storeGetter }) {
    return {
        label,
        permissionOptions: [{ value: 'copy', label: 'Send a Copy' }],
        defaultPermission: 'copy',
        supportsGroups: false,
        supportsLiveList: false,
        async load() {
            return { items: [], sharedGroupIds: [], copyOnly: true };
        },
        async share(ctx, { username }) {
            const store = storeGetter();
            await store[storeMethod](ctx.id, username);
        },
        async updatePermission() {},
        async revoke() {},
    };
}

const noteAdapter = makeCopyOnShareAdapter({
    label: 'Note',
    storeMethod: 'shareNote',
    storeGetter: useNotesStore,
});

const skillAdapter = makeCopyOnShareAdapter({
    label: 'Skill',
    storeMethod: 'shareSkill',
    storeGetter: useSkillsStore,
});

// Artefacts live inside a discussion; ownership + permission handled by the
// discussions store. We treat them as their own resource kind for the dialog.
const artefactAdapter = {
    label: 'Artefact',
    permissionOptions: [
        { value: 'view', label: 'View Only' },
        { value: 'interact', label: 'Can Edit / Version' },
    ],
    defaultPermission: 'interact',
    supportsGroups: true,
    supportsLiveList: true,
    async load(ctx) {
        const res = await apiClient.get('/api/discussions/shared-with-users', {
            params: { resource_type: 'artefact', resource_name: ctx.name },
        });
        const items = (res.data || []).map((u) => ({
            key: `u:${u.id}`,
            userId: u.id,
            username: u.username,
            icon: u.icon,
            permission: u.permission || u.permission_level || 'view',
            sharedAt: null,
            isGroup: false,
            raw: u,
        }));
        return { items, sharedGroupIds: [] };
    },
    async share(ctx, { userId, username, permission }) {
        const discussionsStore = useDiscussionsStore();
        await discussionsStore.shareArtefact(ctx.discussionId, ctx.name, username, permission);
    },
    async updatePermission(ctx, item, permission) {
        const discussionsStore = useDiscussionsStore();
        await discussionsStore.shareArtefact(ctx.discussionId, ctx.name, item.username, permission);
    },
    async revoke(ctx, item) {
        const discussionsStore = useDiscussionsStore();
        await discussionsStore.unshareArtefact(ctx.discussionId, ctx.name, item.userId);
    },
};

const ADAPTERS = {
    discussion: discussionAdapter,
    datastore: datastoreAdapter,
    personality: personalityAdapter,
    app: appAdapter,
    note: noteAdapter,
    skill: skillAdapter,
    artefact: artefactAdapter,
};

export function getShareAdapter(type) {
    return ADAPTERS[type] || null;
}

export const SHARE_RESOURCE_TYPES = Object.keys(ADAPTERS);

// ---------------------------------------------------------------------------
// Composable
// ---------------------------------------------------------------------------

/**
 * Drives the unified share dialog for a single resource.
 *
 * @param {() => object} resourceGetter  Reactive getter returning the resource
 *   descriptor: { type, id, name, discussionId?, extra? }.
 */
export function useResourceSharing(resourceGetter) {
    const socialStore = useSocialStore();
    const uiStore = useUiStore();

    const resource = computed(() => resourceGetter() || {});
    const adapter = computed(() => getShareAdapter(resource.value.type));

    const currentItems = ref([]); // people/groups who currently have access
    const sharedGroupIds = ref([]);
    const shareUrl = ref(null);
    const copyOnly = ref(false);
    const isLoadingStatus = ref(false);
    const isBusy = ref(false);
    const loadError = ref(null);

    const friends = computed(() => socialStore.friends || []);
    const permissionOptions = computed(() => adapter.value?.permissionOptions || []);

    const statusStats = computed(() => {
        const users = currentItems.value.filter((i) => !i.isGroup);
        const groups = currentItems.value.filter((i) => i.isGroup);
        return { users: users.length, groups: groups.length, total: currentItems.value.length };
    });

    function sharedUserIds() {
        return new Set(
            currentItems.value.filter((i) => !i.isGroup && i.userId != null).map((i) => i.userId)
        );
    }

    // Friends who do NOT yet have access (the "add people" pool).
    const shareableFriends = computed(() => {
        const taken = sharedUserIds();
        return friends.value
            .filter((f) => !taken.has(f.id))
            .map((f) => ({
                id: f.id,
                username: f.username,
                icon: f.icon,
                status: f.status,
            }));
    });

    async function refreshStatus() {
        if (!adapter.value || !resource.value.type) {
            currentItems.value = [];
            return;
        }
        isLoadingStatus.value = true;
        loadError.value = null;
        try {
            const result = await adapter.value.load(resource.value);
            currentItems.value = result.items || [];
            sharedGroupIds.value = result.sharedGroupIds || [];
            shareUrl.value = result.shareUrl || null;
            copyOnly.value = !!result.copyOnly;
        } catch (error) {
            loadError.value = error;
            currentItems.value = [];
            // eslint-disable-next-line no-console
            console.error('[useResourceSharing] failed to load status', error);
        } finally {
            isLoadingStatus.value = false;
        }
    }

    async function ensureFriends() {
        if (friends.value.length === 0) {
            try {
                await socialStore.fetchFriends();
            } catch {
                /* notifications handled in store */
            }
        }
    }

    async function shareWithUser(userId, username, permission) {
        if (!adapter.value) return;
        isBusy.value = true;
        try {
            await adapter.value.share(resource.value, {
                userId,
                username,
                permission: permission || adapter.value.defaultPermission,
            });
            await refreshStatus();
        } finally {
            isBusy.value = false;
        }
    }

    async function shareWithGroup(groupId, permission) {
        if (!adapter.value?.supportsGroups) return;
        isBusy.value = true;
        try {
            await adapter.value.share(resource.value, {
                groupId,
                permission: permission || adapter.value.defaultPermission,
            });
            await refreshStatus();
        } finally {
            isBusy.value = false;
        }
    }

    async function updatePermission(item, permission) {
        if (!adapter.value) return;
        isBusy.value = true;
        try {
            await adapter.value.updatePermission(resource.value, item, permission);
            await refreshStatus();
        } finally {
            isBusy.value = false;
        }
    }

    async function revoke(item) {
        if (!adapter.value) return;
        const confirmed = await uiStore.showConfirmation({
            title: 'Revoke Access',
            message: `Remove ${item.isGroup ? 'group' : ''} access for "${item.username}"?`,
            confirmText: 'Revoke',
            danger: true,
        });
        if (!confirmed?.confirmed) return;
        isBusy.value = true;
        try {
            await adapter.value.revoke(resource.value, item);
            await refreshStatus();
        } finally {
            isBusy.value = false;
        }
    }

    async function copyLink() {
        const url = shareUrl.value || `${window.location.origin}`;
        try {
            await navigator.clipboard.writeText(url);
            uiStore.addNotification('Share link copied to clipboard', 'success');
        } catch {
            uiStore.addNotification('Failed to copy link', 'error');
        }
    }

    watch(
        () => [resource.value.type, resource.value.id, resource.value.name, resource.value.discussionId],
        () => {
            refreshStatus();
        },
        { immediate: true }
    );

    return {
        // state
        resource,
        adapter,
        currentItems,
        sharedGroupIds,
        shareUrl,
        copyOnly,
        isLoadingStatus,
        isBusy,
        loadError,
        // derived
        friends,
        shareableFriends,
        permissionOptions,
        statusStats,
        supportsGroups: computed(() => !!adapter.value?.supportsGroups),
        supportsLiveList: computed(() => !!adapter.value?.supportsLiveList),
        // actions
        ensureFriends,
        refreshStatus,
        shareWithUser,
        shareWithGroup,
        updatePermission,
        revoke,
        copyLink,
    };
}

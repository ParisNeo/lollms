
<!-- frontend/webui/src/components/layout/AppsProjectList.vue -->
<script setup>
/**
 * App project list shown in the global sidebar.
 *
 * Lists every app owned by the current user (plus zoo apps), lets them pick
 * one to open, exposes a per-row menu (rename / duplicate / delete) and a
 * manual refresh button. All mutations refresh the list automatically
 * because the store refetches after every write; the header button covers
 * the "another tab / external change" case.
 */
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { useAppsStore } from '@/stores/apps'
import { useUiStore } from '@/stores/ui'
import IconPlus from '../../assets/icons/IconPlus.vue'
import IconSquares2x2 from '../../assets/icons/IconSquares2x2.vue'
import IconEllipsisVertical from '../../assets/icons/IconEllipsisVertical.vue'
import IconPencil from '../../assets/icons/IconPencil.vue'
import IconCopy from '../../assets/icons/IconCopy.vue'
import IconTrash from '../../assets/icons/IconTrash.vue'
import IconRefresh from '../../assets/icons/IconRefresh.vue'

const props = defineProps({
    selectedId: { type: String, default: null },
})

const appsStore = useAppsStore()
const uiStore = useUiStore()

const emit = defineEmits(['select'])

const openMenuId = ref(null)
const menuRefs = ref({})

function selectApp(id) {
    if (!id) return
    emit('select', id)
}

function toggleMenu(app) {
    openMenuId.value = openMenuId.value === app.id ? null : app.id
}

function closeMenu() {
    openMenuId.value = null
}

function onDocClick(e) {
    if (!openMenuId.value) return
    const el = menuRefs.value[openMenuId.value]
    if (el && el.contains(e.target)) return
    closeMenu()
}

function onKeydown(e) {
    if (e.key === 'Escape') closeMenu()
}

onMounted(() => {
    document.addEventListener('click', onDocClick)
    document.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
    document.removeEventListener('click', onDocClick)
    document.removeEventListener('keydown', onKeydown)
})

async function refreshApps() {
    if (appsStore.isLoadingApps) return
    await appsStore.fetchApps()
}

async function renameApp(app) {
    closeMenu()
    if (!app) return
    const { confirmed, value } = await uiStore.showConfirmation({
        title: 'Rename app',
        message: 'New name:',
        confirmText: 'Rename',
        inputType: 'text',
        inputPlaceholder: app.title,
    })
    if (!confirmed) return
    const title = (value || '').trim()
    if (!title || title === app.title) return
    try {
        await appsStore.renameApp(app.id, title)
    } catch (e) {
        // The store already surfaced the failure.
    }
}

async function duplicateApp(app) {
    closeMenu()
    if (!app) return
    try {
        const copy = await appsStore.duplicateApp(app.id)
        if (copy?.id) selectApp(copy.id)
    } catch (e) {
        // The store already surfaced the failure.
    }
}

async function deleteApp(app) {
    closeMenu()
    if (!app) return
    const confirmed = await uiStore.showConfirmation({
        title: `Delete "${app.title}"?`,
        message: 'This permanently deletes the app project, its files and its chat history.',
        confirmText: 'Delete',
        danger: true,
    })
    if (!confirmed) return
    try {
        await appsStore.deleteApp(app.id)
    } catch (e) {
        // The store already surfaced the failure.
    }
}
</script>

<template>
    <div class="apps-project-list">
        <!-- Owned apps -->
        <div class="apps-section-header">
            <span class="apps-section-title">
                Apps
                <span class="apps-count">{{ appsStore.ownedApps.length }}</span>
            </span>
            <div class="apps-header-actions">
                <button
                    class="apps-refresh-btn"
                    :class="{ spinning: appsStore.isLoadingApps }"
                    :disabled="appsStore.isLoadingApps"
                    title="Refresh apps"
                    @click.stop="refreshApps"
                >
                    <IconRefresh />
                </button>
                <button
                    class="apps-plus-btn"
                    title="New app"
                    @click.stop="$emit('new-app')"
                >
                    <IconPlus />
                </button>
            </div>
        </div>

        <div v-if="appsStore.isLoadingApps && !appsStore.ownedApps.length" class="apps-empty">
            Loadingâ€¦
        </div>
        <div v-else-if="!appsStore.ownedApps.length" class="apps-empty">
            No apps yet. Click + to create one.
        </div>

        <div
            v-for="app in appsStore.ownedApps"
            :key="app.id"
            class="apps-item"
            :class="{ active: app.id === selectedId }"
            @click="selectApp(app.id)"
        >
            <span class="apps-item-icon"><IconSquares2x2 /></span>
            <span class="apps-item-body">
                <span class="apps-item-title">{{ app.title }}</span>
                <span class="apps-item-slug">v{{ app.version || '1.0' }} · {{ app.slug }}</span>
            </span>
            <div class="apps-item-menu-wrap" :ref="el => { if (el) menuRefs[app.id] = el }">
                <button
                    class="apps-item-menu-btn"
                    title="App options"
                    @click.stop="toggleMenu(app)"
                >
                    <IconEllipsisVertical />
                </button>
                <div v-if="openMenuId === app.id" class="apps-item-menu" @click.stop>
                    <button class="apps-menu-item" @click="renameApp(app)">
                        <IconPencil /> <span>Rename</span>
                    </button>
                    <button class="apps-menu-item" @click="duplicateApp(app)">
                        <IconCopy /> <span>Duplicate</span>
                    </button>
                    <button class="apps-menu-item danger" @click="deleteApp(app)">
                        <IconTrash /> <span>Delete</span>
                    </button>
                </div>
            </div>
        </div>

        <!-- Zoo apps: duplicate only -->
        <div v-if="appsStore.zooApps.length" class="apps-section-header apps-section-header--zoo">
            <span class="apps-section-title">From the Apps Zoo</span>
        </div>
        <div
            v-for="app in appsStore.zooApps"
            :key="app.id"
            class="apps-item apps-item--zoo"
        >
            <span class="apps-item-icon"><IconSquares2x2 /></span>
            <span class="apps-item-body">
                <span class="apps-item-title">{{ app.title }}</span>
                <span class="apps-item-slug">v{{ app.version || '1.0' }} · {{ app.slug }}</span>
            </span>
            <div class="apps-item-menu-wrap" :ref="el => { if (el) menuRefs[app.id] = el }">
                <button
                    class="apps-item-menu-btn"
                    title="App options"
                    @click.stop="toggleMenu(app)"
                >
                    <IconEllipsisVertical />
                </button>
                <div v-if="openMenuId === app.id" class="apps-item-menu" @click.stop>
                    <button class="apps-menu-item" @click="duplicateApp(app)">
                        <IconCopy /> <span>Duplicate into my apps</span>
                    </button>
                </div>
            </div>
        </div>
    </div>
</template>

<style scoped>
.apps-project-list {
    display: flex;
    flex-direction: column;
    padding: 4px 0;
}

.apps-section-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 8px 12px 4px;
}

.apps-section-header--zoo {
    justify-content: flex-start;
    margin-top: 8px;
    border-top: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.06));
    padding-top: 12px;
}

.apps-section-title {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--text-tertiary, #888);
    display: inline-flex;
    align-items: center;
    gap: 6px;
}

.apps-count {
    font-weight: 500;
    color: var(--text-tertiary, #888);
    opacity: 0.8;
}

.apps-header-actions {
    display: inline-flex;
    align-items: center;
    gap: 2px;
}

.apps-plus-btn,
.apps-refresh-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border: none;
    border-radius: 6px;
    background: transparent;
    color: var(--text-secondary, #aaa);
    cursor: pointer;
    transition: background 0.15s, color 0.15s;
}

.apps-plus-btn:hover,
.apps-refresh-btn:hover:not(:disabled) {
    background: var(--surface-hover, rgba(255, 255, 255, 0.08));
    color: var(--text-primary, #fff);
}

.apps-refresh-btn:disabled {
    cursor: default;
    opacity: 0.6;
}

.apps-refresh-btn.spinning svg {
    animation: apps-spin 0.9s linear infinite;
}

@keyframes apps-spin {
    to { transform: rotate(360deg); }
}

.apps-empty {
    padding: 8px 12px;
    font-size: 12px;
    color: var(--text-tertiary, #888);
}

.apps-item {
    position: relative;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 8px 6px 12px;
    margin: 1px 6px;
    border-radius: 8px;
    cursor: pointer;
    transition: background 0.15s;
}

.apps-item:hover {
    background: var(--surface-hover, rgba(255, 255, 255, 0.05));
}

.apps-item.active {
    background: var(--surface-active, rgba(99, 102, 241, 0.15));
}

.apps-item-icon {
    display: inline-flex;
    color: var(--accent-primary, #6366f1);
    flex-shrink: 0;
}

.apps-item-body {
    display: flex;
    flex-direction: column;
    min-width: 0;
    flex: 1;
}

.apps-item-title {
    font-size: 13px;
    font-weight: 500;
    color: var(--text-primary, #fff);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.apps-item-slug {
    font-size: 11px;
    color: var(--text-tertiary, #888);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.apps-item-menu-wrap {
    position: relative;
    flex-shrink: 0;
}

.apps-item-menu-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border: none;
    border-radius: 6px;
    background: transparent;
    color: var(--text-tertiary, #888);
    cursor: pointer;
    opacity: 0;
    transition: opacity 0.15s, background 0.15s;
}

.apps-item:hover .apps-item-menu-btn,
.apps-item-menu-btn:focus-visible {
    opacity: 1;
}

.apps-item-menu-btn:hover {
    background: var(--surface-hover, rgba(255, 255, 255, 0.1));
    color: var(--text-primary, #fff);
}

.apps-item-menu {
    position: absolute;
    top: calc(100% + 2px);
    right: 0;
    z-index: 50;
    min-width: 160px;
    padding: 4px;
    background: var(--surface-raised, #1e1e2e);
    border: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.1));
    border-radius: 8px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
}

.apps-menu-item {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 6px 8px;
    border: none;
    border-radius: 6px;
    background: transparent;
    color: var(--text-primary, #fff);
    font-size: 13px;
    text-align: left;
    cursor: pointer;
    transition: background 0.15s;
}

.apps-menu-item:hover {
    background: var(--surface-hover, rgba(255, 255, 255, 0.08));
}

.apps-menu-item.danger {
    color: var(--danger, #ef4444);
}

.apps-menu-item.danger:hover {
    background: rgba(239, 68, 68, 0.12);
}
</style>

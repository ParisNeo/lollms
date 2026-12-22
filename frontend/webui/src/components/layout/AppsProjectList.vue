
<!-- frontend/webui/src/components/layout/AppsProjectList.vue -->
<script setup>
/**
 * App project list shown in the global sidebar.
 *
 * Splits projects into two clearly-labelled sections:
 *  - "My Apps"     — the caller's own (personal) apps.
 *  - "System Apps" — admin-installed zoo apps (only listed for admins; other
 *                    users can still open a system app from the workspace).
 *
 * Every row is clickable and loads the app into the workspace. A per-row
 * overflow menu exposes Rename / Delete for editable apps. The search box
 * filters across BOTH sections at once.
 */
import { computed, ref, onMounted, onBeforeUnmount, nextTick } from 'vue';
import { useAppsStore } from '../../stores/apps';

const props = defineProps({
    class: { type: String, default: '' },
});
const emit = defineEmits(['open-new']);

const appsStore = useAppsStore();

const search = ref('');
const menuFor = ref(null);          // app id whose menu is open
const renaming = ref(null);         // { id, title } while renaming
const renameInput = ref(null);

function refresh() {
    appsStore.fetchApps();
}

function openNew() {
    emit('open-new');
}

/** Case-insensitive filter applied to both sections. */
function matches(app) {
    const q = search.value.trim().toLowerCase();
    if (!q) return true;
    return (
        String(app.title || '').toLowerCase().includes(q) ||
        String(app.slug || '').toLowerCase().includes(q) ||
        String(app.description || '').toLowerCase().includes(q)
    );
}

const personalApps = computed(() =>
    (appsStore.ownedApps || []).filter(matches)
);
const systemApps = computed(() =>
    (appsStore.zooApps || []).filter(matches)
);

const totalCount = computed(() =>
    (appsStore.ownedApps || []).length + (appsStore.zooApps || []).length
);

const isLoading = computed(() => !!appsStore.isLoadingApps);

function isActive(app) {
    return appsStore.activeAppId === app.id;
}

function openApp(app) {
    if (!app || !app.id) return;
    appsStore.loadApp(app.id);
}

function toggleMenu(app, event) {
    event.stopPropagation();
    menuFor.value = menuFor.value === app.id ? null : app.id;
}

function closeMenu() {
    menuFor.value = null;
}

function beginRename(app) {
    menuFor.value = null;
    renaming.value = { id: app.id, title: app.title || '' };
    nextTick(() => {
        if (renameInput.value) {
            renameInput.value.focus();
            renameInput.value.select();
        }
    });
}

async function commitRename() {
    const draft = renaming.value;
    renaming.value = null;
    if (!draft) return;
    const next = String(draft.title || '').trim();
    const app = appsStore.apps.find(a => a.id === draft.id);
    if (!app || !next || next === app.title) return;
    await appsStore.renameApp(draft.id, next);
}

function cancelRename() {
    renaming.value = null;
}

async function removeApp(app) {
    menuFor.value = null;
    if (!app || !app.id) return;
    await appsStore.deleteApp(app.id);
}

function canManage(app) {
    // System (zoo) apps are admin-managed; owned apps are always manageable.
    return !appsStore.isSystemApp(app);
}

function onDocClick(event) {
    if (!event.target.closest('.app-row__menu, .app-row__more')) {
        closeMenu();
    }
}

onMounted(() => {
    if (!appsStore.apps.length && !appsStore.isLoadingApps) {
        appsStore.fetchApps();
    }
    document.addEventListener('click', onDocClick);
});

onBeforeUnmount(() => {
    document.removeEventListener('click', onDocClick);
});
</script>

<template>
    <div class="apps-list h-full flex flex-col" :class="props.class">
        <header class="apps-list__header">
            <span class="apps-list__title">Apps</span>
            <div class="apps-list__actions">
                <button
                    class="icon-btn"
                    :class="{ 'icon-btn--spin': isLoading }"
                    :title="isLoading ? 'Loading…' : 'Refresh'"
                    :disabled="isLoading"
                    @click="refresh"
                >
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none"
                         stroke="currentColor" stroke-width="2" stroke-linecap="round"
                         stroke-linejoin="round" aria-hidden="true">
                        <path d="M21 12a9 9 0 1 1-2.64-6.36" />
                        <path d="M21 3v6h-6" />
                    </svg>
                </button>
                <button class="icon-btn" title="New app" @click="openNew">
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none"
                         stroke="currentColor" stroke-width="2" stroke-linecap="round"
                         stroke-linejoin="round" aria-hidden="true">
                        <path d="M12 5v14M5 12h14" />
                    </svg>
                </button>
            </div>
        </header>

        <div class="apps-list__search">
            <svg class="apps-list__search-icon" viewBox="0 0 24 24" width="15" height="15"
                 fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"
                 stroke-linejoin="round" aria-hidden="true">
                <circle cx="11" cy="11" r="7" />
                <path d="m20 20-3.5-3.5" />
            </svg>
            <input
                v-model="search"
                type="text"
                class="apps-list__search-input"
                :placeholder="`Search ${totalCount} apps...`"
                aria-label="Search apps"
            />
            <button v-if="search" class="apps-list__search-clear" title="Clear" @click="search = ''">
                <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor"
                     stroke-width="2" stroke-linecap="round" aria-hidden="true">
                    <path d="M18 6 6 18M6 6l12 12" />
                </svg>
            </button>
        </div>

        <div class="apps-list__scroll">
            <!-- My Apps -->
            <section class="apps-section">
                <h4 class="apps-section__title">
                    <span>My Apps</span>
                    <span class="apps-section__count">{{ personalApps.length }}</span>
                </h4>
                <p v-if="!personalApps.length" class="apps-section__empty">
                    {{ search ? 'No matching personal apps.' : 'You have not created an app yet.' }}
                </p>
                <ul class="apps-rows"><li v-for="app in personalApps" :key="app.id" class="apps-rows__li"
                        :class="{ 'apps-rows__li--menu-open': menuFor === app.id }">
                        <button
                            type="button"
                            class="app-row"
                            :class="{
                                'app-row--active': isActive(app),
                                'app-row--menu-open': menuFor === app.id,
                            }"
                            @click="openApp(app)"
                        >


                            <span class="app-row__icon" aria-hidden="true">
                                <svg viewBox="0 0 24 24" width="18" height="18" fill="none"
                                     stroke="currentColor" stroke-width="1.8" stroke-linecap="round"
                                     stroke-linejoin="round">
                                    <rect x="3" y="3" width="7" height="7" rx="1.5" />
                                    <rect x="14" y="3" width="7" height="7" rx="1.5" />
                                    <rect x="3" y="14" width="7" height="7" rx="1.5" />
                                    <rect x="14" y="14" width="7" height="7" rx="1.5" />
                                </svg>
                            </span>
                            <span class="app-row__body">
                                <input
                                    v-if="renaming && renaming.id === app.id"
                                    ref="renameInput"
                                    v-model="renaming.title"
                                    class="app-row__rename"
                                    @click.stop
                                    @keyup.enter="commitRename"
                                    @keyup.esc="cancelRename"
                                    @blur="commitRename"
                                />
                                <span v-else class="app-row__title">{{ app.title }}</span>
                                <span v-if="app.version" class="app-row__version">v{{ app.version }}</span>
                            </span>
                            <span v-if="isActive(app)" class="app-row__chevron" aria-hidden="true">
                                <svg viewBox="0 0 24 24" width="16" height="16" fill="none"
                                     stroke="currentColor" stroke-width="2" stroke-linecap="round"
                                     stroke-linejoin="round">
                                    <polyline points="9 6 15 12 9 18" />
                                </svg>
                            </span>
                        </button>
                        <button
                            v-if="canManage(app)"
                            class="app-row__more"
                            title="More"
                            @click="toggleMenu(app, $event)"
                        >
                            <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true">
                                <circle cx="5" cy="12" r="1.7" />
                                <circle cx="12" cy="12" r="1.7" />
                                <circle cx="19" cy="12" r="1.7" />
                            </svg>
                        </button>
                        <div v-if="menuFor === app.id && canManage(app)" class="app-row__menu" @click.stop>
                            <button class="app-row__menu-item" @click="beginRename(app)">Rename</button>
                            <button class="app-row__menu-item app-row__menu-item--danger" @click="removeApp(app)">
                                Delete
                            </button>
                        </div>
                    </li>
                </ul>
            </section>

            <!-- System Apps -->
            <section class="apps-section">
                <h4 class="apps-section__title">
                    <span>System Apps</span>
                    <span class="apps-section__count">{{ systemApps.length }}</span>
                </h4>
                <div v-if="isLoading && !systemApps.length" class="apps-section__loading" role="status" aria-live="polite">
                    <span class="spinner" aria-hidden="true"></span>
                    <span>Loading apps…</span>
                </div>
                <p v-else-if="!systemApps.length" class="apps-section__empty">
                    {{ search ? 'No matching system apps.' : 'No system apps installed.' }}
                </p>
                <ul class="apps-rows">
                    <li v-for="app in systemApps" :key="app.id" class="apps-rows__li">
                        <button
                            type="button"
                            class="app-row"
                            :class="{ 'app-row--active': isActive(app) }"
                            @click="openApp(app)"
                        >
                            <span class="app-row__icon app-row__icon--system" aria-hidden="true">
                                <svg viewBox="0 0 24 24" width="18" height="18" fill="none"
                                     stroke="currentColor" stroke-width="1.8" stroke-linecap="round"
                                     stroke-linejoin="round">
                                    <path d="M12 2 4 5v6c0 5 3.4 8.9 8 11 4.6-2.1 8-6 8-11V5l-8-3Z" />
                                    <path d="m9 12 2 2 4-4" />
                                </svg>
                            </span>
                            <span class="app-row__body">
                                <span class="app-row__title">{{ app.title }}</span>
                                <span v-if="app.version" class="app-row__version">v{{ app.version }}</span>
                            </span>
                            <span class="app-row__chevron">
                                <svg viewBox="0 0 24 24" width="16" height="16" fill="none"
                                     stroke="currentColor" stroke-width="2" stroke-linecap="round"
                                     stroke-linejoin="round" aria-hidden="true">
                                    <path d="m9 6 6 6-6 6" />
                                </svg>
                            </span>
                        </button>
                    </li>
                </ul>
            </section>
        </div>
    </div>
</template>

<style scoped>
.apps-list {
    padding: 6px 8px 12px;
    gap: 6px;
    min-width: 0;
}

.apps-list__header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 2px 4px 0;
}

/* Keep the action cluster clear of the trailing chevron */
.app-row__actions { flex-shrink: 0; margin-left: auto; }

.apps-list__title {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--text-secondary);
}

.apps-list__actions {
    display: inline-flex;
    gap: 2px;
}

.apps-list__actions .icon-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    border: none;
    border-radius: 7px;
    background: transparent;
    color: var(--text-secondary);
    cursor: pointer;
    transition: background 0.15s, color 0.15s;
}

.apps-list__actions .icon-btn:hover {
    background: var(--bg-hover);
    color: var(--text-primary);
}

/* Search */
.apps-list__search {
    position: relative;
    display: flex;
    align-items: center;
    margin: 0 4px;
}

.apps-list__search-icon {
    position: absolute;
    left: 9px;
    color: var(--text-secondary);
    pointer-events: none;
}

.apps-list__search-input {
    width: 100%;
    box-sizing: border-box;
    padding: 6px 26px 6px 30px;
    font-size: 12.5px;
    border: 1px solid var(--border-subtle);
    border-radius: 8px;
    background: var(--bg-input, var(--bg-secondary));
    color: var(--text-primary);
    outline: none;
    transition: border-color 0.15s;
}

.apps-list__search-input:focus {
    border-color: var(--accent, #6366f1);
}

.apps-list__search-clear {
    position: absolute;
    right: 6px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    border: none;
    border-radius: 50%;
    background: transparent;
    color: var(--text-secondary);
    cursor: pointer;
}

.apps-list__search-clear:hover {
    background: var(--bg-hover);
    color: var(--text-primary);
}

.apps-list__scroll {
    flex: 1;
    overflow-y: auto;
    padding: 0 2px;
}

.apps-section {
    margin-top: 10px;
}

.apps-section__title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin: 0 4px 6px;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--text-secondary);
}

.apps-section__count {
    font-size: 10.5px;
    font-weight: 600;
    padding: 1px 7px;
    border-radius: 999px;
    background: var(--bg-hover);
    color: var(--text-secondary);
}

.apps-section__empty {
    margin: 0 4px;
    font-size: 12px;
    color: var(--text-secondary);
    opacity: 0.8;
}

.apps-section__loading {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0 4px;
    padding: 6px 0;
    font-size: 12px;
    color: var(--text-secondary);
}

.spinner {
    width: 14px;
    height: 14px;
    flex: 0 0 auto;
    border-radius: 50%;
    border: 2px solid var(--border-subtle, rgba(127, 127, 127, 0.25));
    border-top-color: var(--accent, #6366f1);
    animation: apps-spin 0.7s linear infinite;
}

.icon-btn--spin svg {
    animation: apps-spin 0.7s linear infinite;
}

@keyframes apps-spin {
    to { transform: rotate(360deg); }
}

@media (prefers-reduced-motion: reduce) {
    .spinner,
    .icon-btn--spin svg {
        animation-duration: 1.6s;
    }
}

/* Rows */
.apps-rows {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
}

.apps-rows__li {
    position: relative;
}

.app-row {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    /* Right gutter keeps the row content (incl. the active chevron) clear of
       the absolutely-positioned "more" button that sits in that slot. */
    padding: 7px 30px 7px 8px;

    border: 1px solid transparent;
    border-radius: 9px;
    background: transparent;
    color: var(--text-primary);
    text-align: left;
    cursor: pointer;
    transition: background 0.15s, border-color 0.15s;
}

.app-row:hover {
    background: var(--bg-hover);
}

.app-row--active {
    background: var(--bg-active, var(--bg-hover));
    border-color: var(--accent, #6366f1);
}

.app-row__icon {
    flex: 0 0 auto;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: 8px;
    background: var(--bg-hover);
    color: var(--text-secondary);
}

.app-row__icon--system {
    color: var(--accent, #6366f1);
}

.app-row__body {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 1px;
}

.app-row__title {
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.app-row__version {
    font-size: 10.5px;
    opacity: 0.65;
    color: var(--text-secondary);
}

.app-row__rename {
    width: 100%;
    box-sizing: border-box;
    font-size: 13px;
    font-weight: 600;
    padding: 2px 5px;
    border: 1px solid var(--accent, #6366f1);
    border-radius: 6px;
    background: var(--bg-input, var(--bg-secondary));
    color: var(--text-primary);
    outline: none;
}
/* Chevron sits inside the row button (trailing sibling of the title block);
   the overflow trigger is an absolute button pinned to the row's right edge,
   and the menu drops BELOW that trigger so the two never overlap. */
.apps-rows__li {
    position: relative;
}

.app-row__more {
    position: absolute;
    top: 50%;
    right: 2px;
    transform: translateY(-50%);
    z-index: 2;
}

.apps-rows__li:hover .app-row__more,
.apps-rows__li--menu-open .app-row__more {
    opacity: 1;
    pointer-events: auto;
}

.app-row__chevron {
    display: inline-flex;
    flex: 0 0 auto;
    margin-left: auto;
    color: var(--text-secondary);
    opacity: 0;
    transition: opacity 0.15s;
    pointer-events: none;
}

.app-row__more {
    display: inline-flex;
    flex: 0 0 auto;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    margin-left: 2px;
    border: none;
    border-radius: 6px;
    background: transparent;
    color: var(--text-secondary);
    cursor: pointer;
    opacity: 0;
    transition: opacity 0.15s, background 0.12s;
}

.app-row:hover .app-row__more,
.app-row__more:focus-visible,
.app-row--active .app-row__more {
    opacity: 1;
}

.app-row__more:hover {
    background: var(--bg-hover, rgba(127, 127, 127, 0.14));
    color: var(--text-primary);
}

.app-row:hover .app-row__chevron,
.app-row--active .app-row__chevron {
    opacity: 0.7;
}

.app-row--active .app-row__chevron {
    opacity: 1;
}

/* Overflow trigger */
.app-row__more {
    flex: 0 0 auto;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    border: none;
    border-radius: 6px;
    background: transparent;
    color: var(--text-secondary);
    cursor: pointer;
    opacity: 0;
    transition: opacity 0.15s, background 0.15s;
}

.apps-rows__li:hover .app-row__more,
.app-row__more:focus {
    opacity: 1;
}

.app-row__more:hover {
    background: var(--bg-hover);
    color: var(--text-primary);
}

.app-row__menu {
    position: absolute;
    top: calc(100% + 4px);
    right: 0;
    z-index: 30;
    min-width: 130px;
    padding: 4px;
    border: 1px solid var(--border-subtle);
    border-radius: 9px;
    background: var(--bg-elevated, var(--bg-primary));
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.18);
    display: flex;
    flex-direction: column;
    gap: 1px;
}

.app-row__menu-item {
    display: block;
    width: 100%;
    padding: 6px 10px;
    border: none;
    border-radius: 6px;
    background: transparent;
    color: var(--text-primary);
    font-size: 12.5px;
    text-align: left;
    cursor: pointer;
    transition: background 0.12s;
}

.app-row__menu-item:hover {
    background: var(--bg-hover);
}

.app-row__menu-item--danger {
    color: #ef4444;
}

.app-row__menu-item--danger:hover {
    background: rgba(239, 68, 68, 0.12);
}
</style>

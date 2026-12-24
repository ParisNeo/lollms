
<script setup>
import { ref, computed, onMounted, defineAsyncComponent } from 'vue';
import { useSocialStore } from '../stores/social';
import { useUiStore } from '../stores/ui';
import PageViewLayout from '../components/layout/PageViewLayout.vue';
import IconUserGroup from '../assets/icons/IconUserGroup.vue';
import IconTicket from '../assets/icons/IconTicket.vue';
import IconPlus from '../assets/icons/IconPlus.vue';
import IconNoSymbol from '../assets/icons/IconNoSymbol.vue';
import IconFolder from '../assets/icons/IconFolder.vue';

const props = defineProps({
    /** When true the view is rendered inside the Feed Studio panel (no page chrome). */
    embedded: { type: Boolean, default: false }
});

// Async components
const AddFriend = defineAsyncComponent(() => import('../components/social/AddFriend.vue'));
const FriendRequestList = defineAsyncComponent(() => import('../components/social/FriendRequestList.vue'));
const FriendList = defineAsyncComponent(() => import('../components/social/FriendList.vue'));
const BlockedList = defineAsyncComponent(() => import('../components/social/BlockedList.vue'));
const GroupList = defineAsyncComponent(() => import('../components/social/GroupList.vue'));

const socialStore = useSocialStore();
const uiStore = useUiStore();

const activeTab = ref('all'); // 'all', 'groups', 'requests', 'add', 'blocked'
const requestCount = computed(() => socialStore.friendRequestCount);

const tabs = computed(() => [
    { id: 'all', label: 'All Friends', icon: IconUserGroup },
    { id: 'groups', label: 'Groups', icon: IconFolder },
    { id: 'requests', label: 'Requests', icon: IconTicket, count: requestCount.value },
    { id: 'add', label: 'Add Friend', icon: IconPlus },
    { id: 'blocked', label: 'Blocked', icon: IconNoSymbol },
]);

onMounted(() => {
    socialStore.fetchFriends();
    socialStore.fetchPendingRequests();
    socialStore.fetchBlockedUsers();
    socialStore.fetchSocialGroups();
});

/**
 * Opens a conversation in the in-studio Messages panel.
 * Accepts either a friend ({id, username, icon}) or a group chat target
 * ({id, name, is_group}) emitted from GroupList.
 */
function openMessagesWith(target) {
    if (!props.embedded || !target) return;
    const normalized = target.is_group
        ? { id: target.id, name: target.name, is_group: true }
        : { id: target.id, username: target.username || target.name, icon: target.icon || null };
    uiStore.openSocialPanel('messages', { target: normalized });
}
</script>

<template>
  <!-- ── Route mode (standalone /friends page) ── -->
  <PageViewLayout v-if="!props.embedded" title="Friends" :title-icon="IconUserGroup">
    <template #sidebar>
        <button
            v-for="tab in tabs"
            :key="tab.id"
            @click="activeTab = tab.id"
            :class="[
                activeTab === tab.id
                    ? 'bg-blue-100 dark:bg-blue-900/50 text-blue-700 dark:text-blue-300'
                    : 'text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700',
                'w-full flex items-center justify-between text-left px-3 py-2.5 rounded-lg text-sm font-medium transition-colors'
            ]"
        >
            <div class="flex items-center space-x-3">
                <component :is="tab.icon" class="w-5 h-5 shrink-0" />
                <span>{{ tab.label }}</span>
            </div>
            <span v-if="tab.count > 0" class="bg-red-500 text-white text-xs font-bold rounded-full h-5 w-5 flex items-center justify-center">
                {{ tab.count }}
            </span>
        </button>
    </template>
    <template #main>
        <div class="p-4 h-full overflow-y-auto">
            <div v-show="activeTab === 'all'">
                <Suspense>
                    <FriendList />
                    <template #fallback>
                        <div class="text-center text-gray-500">Loading friends...</div>
                    </template>
                </Suspense>
            </div>
            <div v-if="activeTab === 'groups'">
                <Suspense>
                    <GroupList />
                    <template #fallback>
                        <div class="text-center text-gray-500">Loading groups...</div>
                    </template>
                </Suspense>
            </div>
            <div v-if="activeTab === 'requests'">
                <Suspense>
                    <FriendRequestList />
                    <template #fallback>
                        <div class="text-center text-gray-500">Loading requests...</div>
                    </template>
                </Suspense>
            </div>
            <div v-if="activeTab === 'add'">
                <Suspense>
                    <AddFriend />
                    <template #fallback>
                        <div class="text-center text-gray-500">Loading...</div>
                    </template>
                </Suspense>
            </div>
            <div v-if="activeTab === 'blocked'">
                <Suspense>
                    <BlockedList />
                    <template #fallback>
                        <div class="text-center text-gray-500">Loading...</div>
                    </template>
                </Suspense>
            </div>
        </div>
    </template>
  </PageViewLayout>

  <!-- ── Embedded mode (Feed Studio panel) ── -->
  <div v-else class="h-full flex flex-col min-w-0 bg-[var(--brand-bg-app)] text-[var(--brand-text-main)]">
    <!-- Tab strip -->
    <nav class="shrink-0 flex gap-1 px-3 py-2 border-b border-[var(--brand-border-main)] overflow-x-auto">
        <button
            v-for="tab in tabs"
            :key="tab.id"
            @click="activeTab = tab.id"
            class="flex items-center gap-2 px-3 py-2 rounded-xl text-sm font-bold whitespace-nowrap transition-colors"
            :class="activeTab === tab.id
                ? 'bg-[var(--brand-primary)]/10 text-[var(--brand-primary)]'
                : 'text-[var(--brand-text-dim)] hover:bg-[var(--brand-bg-hover)]'"
        >
            <component :is="tab.icon" class="w-4 h-4 shrink-0" />
            <span>{{ tab.label }}</span>
            <span v-if="tab.count > 0" class="bg-red-500 text-white text-[10px] font-bold rounded-full h-4 min-w-4 px-1 flex items-center justify-center">
                {{ tab.count }}
            </span>
        </button>
    </nav>

    <div class="flex-1 min-h-0 overflow-y-auto p-4">
        <div v-show="activeTab === 'all'">
            <Suspense>
                <FriendList @message="openMessagesWith" />
                <template #fallback>
                    <div class="text-center text-[var(--brand-text-dim)] py-6">Loading friends...</div>
                </template>
            </Suspense>
        </div>
        <div v-if="activeTab === 'groups'">
            <Suspense>
                <GroupList @message="openMessagesWith" />
                <template #fallback>
                    <div class="text-center text-[var(--brand-text-dim)] py-6">Loading groups...</div>
                </template>
            </Suspense>
        </div>
        <div v-if="activeTab === 'requests'">
            <Suspense>
                <FriendRequestList />
                <template #fallback>
                    <div class="text-center text-[var(--brand-text-dim)] py-6">Loading requests...</div>
                </template>
            </Suspense>
        </div>
        <div v-if="activeTab === 'add'">
            <Suspense>
                <AddFriend />
                <template #fallback>
                    <div class="text-center text-[var(--brand-text-dim)] py-6">Loading...</div>
                </template>
            </Suspense>
        </div>
        <div v-if="activeTab === 'blocked'">
            <Suspense>
                <BlockedList />
                <template #fallback>
                    <div class="text-center text-[var(--brand-text-dim)] py-6">Loading...</div>
                </template>
            </Suspense>
        </div>
    </div>
  </div>
</template>

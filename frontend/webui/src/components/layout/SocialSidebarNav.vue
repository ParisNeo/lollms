
<script setup>
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '../../stores/auth';
import { useSocialStore } from '../../stores/social';
import { useUiStore } from '../../stores/ui';
import { storeToRefs } from 'pinia';
import UserAvatar from '../ui/Cards/UserAvatar.vue';

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const socialStore = useSocialStore();
const uiStore = useUiStore();
const { unreadNotifications, friendRequestCount, conversations } = storeToRefs(socialStore);

const user = computed(() => authStore.user);

/**
 * True when the sidebar sits inside the Feed Studio shell (route `/` with the
 * feed view active). In that case every entry switches an in-studio panel so
 * the studio shell, sidebar and workspace never unmount.
 */
const inFeedStudio = computed(() => route.path === '/' && uiStore.mainView === 'feed');

/** Unread DM messages across every conversation. */
const unreadMessages = computed(() =>
    (conversations.value || []).reduce((sum, c) => sum + (c.unread_count || 0), 0)
);

const items = computed(() => {
    const u = user.value;
    return [
        { panel: 'home', to: '/', label: 'Home', exact: true, icon: 'home' },
        { panel: 'explore', to: '/explore', label: 'Explore', icon: 'search' },
        { panel: 'notifications', to: '/notifications', label: 'Notifications', icon: 'bell', badge: unreadNotifications.value },
        { panel: 'bookmarks', to: '/bookmarks', label: 'Bookmarks', icon: 'bookmark' },
        { panel: 'messages', to: '/messages', label: 'Messages', icon: 'message', badge: unreadMessages.value },
        { panel: 'friends', to: '/friends', label: 'Friends', icon: 'users', badge: friendRequestCount.value },
        { panel: 'profile', to: u ? `/u/${u.username}` : '/', label: 'Profile', icon: 'user', data: u ? { username: u.username } : {} },
    ];
});

function isActive(item) {
    // Inside the studio, the active entry follows the open panel.
    if (inFeedStudio.value) {
        return uiStore.socialPanel === item.panel;
    }
    if (item.exact) return route.path === '/';
    return route.path === item.to || route.path.startsWith(item.to + '/');
}

function navigate(item) {
    if (inFeedStudio.value) {
        uiStore.openSocialPanel(item.panel, item.data || {});
        return;
    }
    if (route.path !== item.to) router.push(item.to);
}
</script>

<template>
  <div class="flex flex-col h-full">
    <div class="px-3 pt-3 pb-2 shrink-0">
      <router-link to="/" class="flex items-center gap-2 px-1 py-1 rounded-lg hover:bg-bg-hover">
        <span class="text-base font-black tracking-tight text-text-main">Social</span>
      </router-link>
    </div>

    <nav class="flex-1 min-h-0 overflow-y-auto px-2 space-y-0.5">
      <button
        v-for="item in items"
        :key="item.label"
        @click="navigate(item)"
        class="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-semibold transition-colors"
        :class="isActive(item)
          ? 'bg-primary/10 text-primary'
          : 'text-text-main hover:bg-bg-hover'"
      >
        <!-- home -->
        <svg v-if="item.icon === 'home'" class="w-5 h-5" viewBox="0 0 24 24" fill="currentColor"><path d="M12 3L2 12h3v8h6v-6h2v6h6v-8h3L12 3z"/></svg>
        <!-- search -->
        <svg v-else-if="item.icon === 'search'" class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>
        <!-- bell -->
        <svg v-else-if="item.icon === 'bell'" class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M18 8a6 6 0 10-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 01-3.4 0"/></svg>
        <!-- bookmark -->
        <svg v-else-if="item.icon === 'bookmark'" class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M19 21l-7-5-7 5V5a2 2 0 012-2h10a2 2 0 012 2z"/></svg>
        <!-- message -->
        <svg v-else-if="item.icon === 'message'" class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/></svg>
        <!-- users -->
        <svg v-else-if="item.icon === 'users'" class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 00-3-3.87"/><path d="M16 3.13a4 4 0 010 7.75"/></svg>
        <!-- user -->
        <svg v-else class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>

        <span class="flex-1 text-left">{{ item.label }}</span>
        <span v-if="item.badge > 0" class="bg-red-500 text-white text-[10px] font-bold rounded-full h-5 min-w-5 px-1 flex items-center justify-center">
          {{ item.badge > 99 ? '99+' : item.badge }}
        </span>
      </button>
    </nav>

    <div v-if="user" class="shrink-0 p-3 border-t border-border-main">
      <button
        @click="navigate({ panel: 'profile', to: `/u/${user.username}`, data: { username: user.username } })"
        class="w-full flex items-center gap-2 p-1.5 rounded-full hover:bg-bg-hover transition-colors"
      >
        <UserAvatar :icon="user.icon" :username="user.username" size-class="h-9 w-9" />
        <div class="min-w-0">
          <div class="text-sm font-bold truncate text-text-main">{{ user.username }}</div>
          <div class="text-xs text-text-dim truncate">@{{ user.username }}</div>
        </div>
      </button>
    </div>
  </div>
</template>

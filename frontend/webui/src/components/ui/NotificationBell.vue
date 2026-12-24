
<script setup>
import { ref, computed, onMounted } from 'vue';
import { useSocialStore } from '../../stores/social';
import { useUiStore } from '../../stores/ui';
import { useRouter } from 'vue-router';
import UserAvatar from './Cards/UserAvatar.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconCopy from '../../assets/icons/IconCopy.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';

const socialStore = useSocialStore();
const uiStore = useUiStore();
const router = useRouter();

const isOpen = ref(false);
const triggerRef = ref(null);
const activeTab = ref('social'); // 'social' | 'errors'

const unreadSocial = computed(() => socialStore.unreadNotifications || 0);
const unreadDms = computed(() => socialStore.totalUnreadDms || 0);
const errorCount = computed(() => uiStore.errorLog?.length || 0);
const unseenErrors = computed(() => Math.max(0, errorCount.value - (uiStore.errorLogSeen || 0)));
const totalBadge = computed(() => unreadSocial.value + unreadDms.value + unseenErrors.value);

const socialNotifications = computed(() => socialStore.notifications || []);
const errorLog = computed(() => uiStore.errorLog || []);

const recentConversations = computed(() =>
    socialStore.conversations.filter(c => c.unread_count > 0).slice(0, 5)
);

function toggleDropdown() {
    isOpen.value = !isOpen.value;
    if (isOpen.value) {
        // Refresh durable notifications whenever the panel opens.
        socialStore.fetchNotifications();
        socialStore.fetchUnreadNotificationCount();
        uiStore.markErrorLogSeen();
    }
}

function closeDropdown() {
    isOpen.value = false;
}

function openTab(tab) {
    activeTab.value = tab;
    if (tab === 'errors') uiStore.markErrorLogSeen();
}

/** Opens the in-studio panel for a social notification (post/comment). */
function openNotification(notif) {
    if (notif.post_id) {
        if (uiStore.mainView === 'feed' && router.currentRoute.value.path === '/') {
            uiStore.openSocialPanel('post', { postId: notif.post_id });
        } else {
            router.push(`/posts/${notif.post_id}`);
        }
    }
    closeDropdown();
}

async function markAllSocialRead() {
    await socialStore.markNotificationsRead();
}

async function goToMessages(convo) {
    if (uiStore.mainView === 'feed' && router.currentRoute.value.path === '/') {
        uiStore.openSocialPanel('messages', {
            target: { id: convo.partner_user_id, username: convo.partner_username, icon: convo.partner_icon },
        });
    } else {
        await router.push('/messages');
        socialStore.openConversation({
            id: convo.partner_user_id,
            username: convo.partner_username,
            icon: convo.partner_icon,
        });
    }
    closeDropdown();
}

async function copyEntry(text) {
    try {
        await navigator.clipboard.writeText(text);
        uiStore.addNotification('Copied to clipboard.', 'success', 1500);
    } catch {
        uiStore.addNotification('Could not copy to clipboard.', 'error');
    }
}

function formatTime(iso) {
    if (!iso) return '';
    try { return new Date(iso).toLocaleString(); } catch { return iso; }
}

function notificationText(n) {
    const actor = n.actor?.username ? `@${n.actor.username}` : 'Someone';
    if (n.kind === 'reply') return `${actor} commented on your post`;
    if (n.kind === 'mention') return `${actor} mentioned you`;
    if (n.kind === 'like') return `${actor} liked your post`;
    return `${actor} interacted with you`;
}

onMounted(() => {
    // Preload the last notifications so the bell is accurate before first opening.
    socialStore.fetchNotifications();
    socialStore.fetchUnreadNotificationCount();
});

const vOnClickOutside = {
  mounted: (el, binding) => {
    el.clickOutsideEvent = event => {
      const triggerEl = triggerRef.value;
      if (!(el === event.target || el.contains(event.target) || triggerEl?.contains(event.target))) {
        binding.value();
      }
    };
    document.addEventListener('mousedown', el.clickOutsideEvent);
  },
  unmounted: el => {
    document.removeEventListener('mousedown', el.clickOutsideEvent);
  },
};
</script>

<template>
    <div class="relative" ref="triggerRef">
        <button @click="toggleDropdown" class="btn-icon" title="Notifications">
            <svg xmlns="http://www.w3.org/2000/svg" class="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                <path stroke-linecap="round" stroke-linejoin="round" d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" />
            </svg>
            <span v-if="totalBadge > 0" class="absolute -top-1 -right-1 flex h-5 w-5 pointer-events-none">
                <span v-if="unreadSocial + unreadDms > 0" class="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                <span class="relative inline-flex rounded-full h-5 w-5 text-white text-[10px] font-black items-center justify-center shadow-sm"
                      :class="errorCount > 0 && unreadSocial + unreadDms === 0 ? 'bg-amber-600' : 'bg-red-600'">
                    {{ totalBadge > 9 ? '9+' : totalBadge }}
                </span>
            </span>
        </button>
        <transition
            enter-active-class="transition ease-out duration-100"
            enter-from-class="transform opacity-0 scale-95"
            enter-to-class="transform opacity-100 scale-100"
            leave-active-class="transition ease-in duration-75"
            leave-from-class="transform opacity-100 scale-100"
            leave-to-class="transform opacity-0 scale-95"
        >
            <div
                v-if="isOpen"
                v-on-click-outside="closeDropdown"
                class="absolute right-0 mt-2 w-96 origin-top-right rounded-xl bg-white dark:bg-gray-800 shadow-2xl ring-1 ring-black ring-opacity-5 dark:ring-gray-700 z-30 overflow-hidden"
            >
                <!-- Tabs -->
                <div class="flex items-center border-b dark:border-gray-700 text-xs font-bold">
                    <button @click="openTab('social')"
                        class="flex-1 py-2.5 flex items-center justify-center gap-1.5 transition-colors"
                        :class="activeTab === 'social' ? 'text-blue-600 border-b-2 border-blue-600' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'">
                        Notifications
                        <span v-if="unreadSocial > 0" class="px-1.5 rounded-full bg-red-500 text-white text-[9px]">{{ unreadSocial }}</span>
                    </button>
                    <button @click="openTab('errors')"
                        class="flex-1 py-2.5 flex items-center justify-center gap-1.5 transition-colors"
                        :class="activeTab === 'errors' ? 'text-amber-600 border-b-2 border-amber-600' : 'text-gray-500 hover:text-gray-700 dark:hover:text-gray-300'">
                        Errors
                        <span v-if="errorCount > 0" class="px-1.5 rounded-full bg-amber-500 text-white text-[9px]">{{ errorCount }}</span>
                    </button>
                </div>

                <!-- ── SOCIAL TAB ── -->
                <div v-if="activeTab === 'social'">
                    <div class="max-h-[26rem] overflow-y-auto">
                        <!-- Social notifications (comments/replies/mentions) -->
                        <div v-if="socialNotifications.length === 0 && recentConversations.length === 0" class="p-6 text-center text-sm text-gray-500">
                            No new notifications.
                        </div>
                        <ul v-if="socialNotifications.length" class="divide-y dark:divide-gray-700">
                            <li v-for="n in socialNotifications" :key="n.id">
                                <button @click="openNotification(n)" class="w-full text-left flex items-start gap-2.5 p-3 hover:bg-gray-50 dark:hover:bg-gray-700/50 transition-colors"
                                        :class="!n.is_read ? 'bg-blue-50/50 dark:bg-blue-900/10' : ''">
                                    <UserAvatar :icon="n.actor?.icon" :username="n.actor?.username || 'User'" size-class="h-8 w-8 shrink-0" />
                                    <div class="flex-1 min-w-0">
                                        <p class="text-xs font-bold text-gray-900 dark:text-gray-100">{{ notificationText(n) }}</p>
                                        <p v-if="n.preview" class="text-[11px] text-gray-500 dark:text-gray-400 truncate">{{ n.preview }}</p>
                                        <p class="text-[10px] text-gray-400 mt-0.5">{{ formatTime(n.created_at) }}</p>
                                    </div>
                                    <span v-if="!n.is_read" class="w-2 h-2 rounded-full bg-blue-500 mt-1.5 shrink-0"></span>
                                </button>
                            </li>
                        </ul>

                        <!-- Unread DM conversations -->
                        <div v-if="recentConversations.length" class="px-3 pt-2 pb-1 text-[10px] font-black uppercase tracking-widest text-gray-400">Messages</div>
                        <ul v-if="recentConversations.length" class="divide-y dark:divide-gray-700">
                            <li v-for="convo in recentConversations" :key="convo.partner_user_id" class="group/notif relative">
                                <a href="#" @click.prevent="goToMessages(convo)" class="flex items-center p-3 hover:bg-gray-50 dark:hover:bg-gray-700/50 transition-colors">
                                    <UserAvatar :icon="convo.partner_icon" :username="convo.partner_username" size-class="h-8 w-8" />
                                    <div class="ml-3 flex-1 min-w-0">
                                        <p class="text-sm font-bold text-gray-900 dark:text-gray-100">{{ convo.partner_username }}</p>
                                        <p class="text-xs text-gray-500 truncate">{{ convo.last_message }}</p>
                                    </div>
                                    <span class="ml-auto text-xs font-bold text-white bg-red-500 rounded-full h-5 w-5 flex items-center justify-center shadow-sm group-hover/notif:hidden">{{ convo.unread_count }}</span>
                                    <button
                                        @click.stop="socialStore.markConversationAsRead(convo.partner_user_id || convo.id)"
                                        class="hidden group-hover/notif:flex ml-auto p-1.5 rounded-full hover:bg-gray-200 dark:hover:bg-gray-600 text-gray-400 hover:text-gray-700"
                                        title="Mark as Read"
                                    >
                                        <IconXMark class="w-4 h-4" />
                                    </button>
                                </a>
                            </li>
                        </ul>
                    </div>
                    <div class="p-2 border-t dark:border-gray-700 flex items-center justify-between">
                        <router-link to="/messages" @click="closeDropdown" class="text-sm font-medium text-blue-600 dark:text-blue-400 hover:underline">
                            View All Messages
                        </router-link>
                        <button v-if="unreadSocial > 0" @click="markAllSocialRead" class="text-[10px] uppercase font-bold text-blue-600 hover:underline">
                            Mark all read
                        </button>
                    </div>
                </div>

                <!-- ── ERROR LOG TAB ── -->
                <div v-else>
                    <div class="max-h-[26rem] overflow-y-auto">
                        <div v-if="errorLog.length === 0" class="p-6 text-center text-sm text-gray-500">
                            No errors logged. System failures will appear here so you can read or copy them later.
                        </div>
                        <ul v-else class="divide-y dark:divide-gray-700">
                            <li v-for="e in errorLog" :key="e.id" class="p-3 hover:bg-gray-50 dark:hover:bg-gray-700/40 group/err">
                                <div class="flex items-start gap-2">
                                    <div class="flex-1 min-w-0">
                                        <p class="text-xs font-bold text-amber-700 dark:text-amber-400 break-words">{{ e.message }}</p>
                                        <p v-if="e.detail" class="text-[11px] text-gray-500 dark:text-gray-400 mt-1 whitespace-pre-wrap break-words font-mono max-h-32 overflow-y-auto">{{ e.detail }}</p>
                                        <p class="text-[10px] text-gray-400 mt-1">{{ formatTime(e.at) }}</p>
                                    </div>
                                    <div class="flex flex-col gap-1 shrink-0">
                                        <button @click="copyEntry(uiStore.errorLogAsText(e))" class="p-1 rounded hover:bg-gray-200 dark:hover:bg-gray-600 text-gray-500" title="Copy this error"><IconCopy class="w-3.5 h-3.5" /></button>
                                        <button @click="uiStore.clearErrorLog(e.id)" class="p-1 rounded hover:bg-red-100 dark:hover:bg-red-900/30 text-gray-400 hover:text-red-500" title="Remove"><IconTrash class="w-3.5 h-3.5" /></button>
                                    </div>
                                </div>
                            </li>
                        </ul>
                    </div>
                    <div v-if="errorLog.length" class="p-2 border-t dark:border-gray-700 flex items-center justify-between">
                        <button @click="copyEntry(uiStore.errorLogAsText())" class="text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline flex items-center gap-1">
                            <IconCopy class="w-3.5 h-3.5" /> Copy all
                        </button>
                        <button @click="uiStore.clearErrorLog()" class="text-[10px] uppercase font-bold text-red-600 hover:underline">
                            Clear log
                        </button>
                    </div>
                </div>
            </div>
        </transition>
    </div>
</template>

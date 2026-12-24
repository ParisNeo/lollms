
<script setup>
import { onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { useSocialStore } from '../stores/social';
import { useUiStore } from '../stores/ui';
import { storeToRefs } from 'pinia';
import SocialShell from '../components/social/SocialShell.vue';
import UserAvatar from '../components/ui/Cards/UserAvatar.vue';

const props = defineProps({
  /** Rendered inside the Feed Studio panel (no SocialShell chrome). */
  embedded: { type: Boolean, default: false },
});

const socialStore = useSocialStore();
const uiStore = useUiStore();
const { notifications, isLoadingNotifications } = storeToRefs(socialStore);
const router = useRouter();

const LABELS = {
  like: 'liked your post',
  reply: 'replied to you',
  mention: 'mentioned you',
  follow: 'followed you',
  repost: 'reposted your post',
  quote: 'quoted your post',
  comment_like: 'liked your comment',
};

const ICONS = {
  like: '❤️', reply: '💬', mention: '📢', follow: '👤', repost: '🔁', quote: '❝', comment_like: '❤️',
};

async function open(n) {
  await socialStore.markNotificationsRead();
  if (props.embedded) {
    if (n.post_id) uiStore.openSocialPanel('post', { postId: n.post_id });
    else if (n.actor?.username) uiStore.openSocialPanel('profile', { username: n.actor.username });
    return;
  }
  if (n.post_id) router.push(`/posts/${n.post_id}`);
  else if (n.actor?.username) router.push(`/u/${n.actor.username}`);
}

onMounted(async () => {
  await socialStore.fetchNotifications();
  await socialStore.markNotificationsRead();
});
</script>

<template>
  <component :is="embedded ? 'div' : SocialShell" v-bind="embedded ? {} : { title: 'Notifications' }">
    <div v-if="isLoadingNotifications" class="text-center py-12">
      <div class="inline-block animate-spin rounded-full h-8 w-8 border-4 border-[var(--brand-primary)] border-t-transparent"></div>
    </div>
    <div v-else-if="notifications.length === 0" class="text-center py-16 text-[var(--brand-text-dim)]">
      <div class="text-5xl mb-3">🔔</div>
      <h3 class="text-lg font-bold text-[var(--brand-text-main)]">No notifications yet</h3>
      <p class="text-sm mt-1">When someone interacts with you, you'll see it here.</p>
    </div>
    <div v-else>
      <button
        v-for="n in notifications"
        :key="n.id"
        @click="open(n)"
        class="w-full text-left flex gap-3 px-4 py-3 border-b border-[var(--brand-border-main)] hover:bg-[var(--brand-bg-hover)] transition-colors"
        :class="{ 'bg-[var(--brand-primary)]/5': !n.is_read }"
      >
        <span class="text-xl leading-none mt-0.5">{{ ICONS[n.kind] || '🔔' }}</span>
        <UserAvatar v-if="n.actor" :icon="n.actor.icon" :username="n.actor.username" size-class="h-9 w-9" />
        <div class="min-w-0 flex-1">
          <div class="text-sm text-[var(--brand-text-main)]">
            <span class="font-bold">{{ n.actor?.username || 'Someone' }}</span>
            <span class="text-[var(--brand-text-dim)]"> {{ LABELS[n.kind] || n.kind }}</span>
          </div>
          <p v-if="n.preview" class="text-xs text-[var(--brand-text-dim)] mt-0.5 line-clamp-2">{{ n.preview }}</p>
        </div>
        <span v-if="!n.is_read" class="w-2 h-2 rounded-full bg-[var(--brand-primary)] shrink-0 mt-2"></span>
      </button>
    </div>
  </component>
</template>

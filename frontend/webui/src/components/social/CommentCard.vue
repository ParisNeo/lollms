
<script setup>
import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { useAuthStore } from '../../stores/auth';
import { useSocialStore } from '../../stores/social';
import { useUiStore } from '../../stores/ui';
import UserAvatar from '../ui/Cards/UserAvatar.vue';
import MessageContentRenderer from '../ui/MessageContentRenderer/MessageContentRenderer.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';

const props = defineProps({
  comment: { type: Object, required: true },
  postId: { type: Number, required: true },
});

const authStore = useAuthStore();
const socialStore = useSocialStore();
const uiStore = useUiStore();
const route = useRoute();

/** Opens a profile without leaving the Feed Studio when it is active. */
function openProfile(username, event) {
  if (!username) return;
  if (route.path === '/' && uiStore.mainView === 'feed') {
    event?.preventDefault?.();
    uiStore.openSocialPanel('profile', { username });
  }
}

const isReplying = ref(false);
const replyContent = ref('');
const isSubmitting = ref(false);
const isDeleting = ref(false);

const user = computed(() => authStore.user);
const isAuthor = computed(() => user.value?.id === props.comment.author?.id);
/** Own comments are always deletable; admins/moderators can moderate any. */
const canDelete = computed(() => isAuthor.value || user.value?.is_admin || user.value?.is_moderator);
const isBot = computed(() => props.comment.is_ai_generated || props.comment.author?.username?.toLowerCase() === 'lollms');

function formatTimestamp(dateString) {
  const date = new Date(dateString);
  const diff = Math.round((new Date() - date) / 1000);
  if (diff < 60) return `${diff}s`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h`;
  if (diff < 2592000) return `${Math.floor(diff / 86400)}d`;
  return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

async function handleDelete() {
  if (isDeleting.value) return;
  const confirmed = await uiStore.showConfirmation({
    title: 'Delete Comment',
    message: 'Delete this comment? This cannot be undone.',
    confirmText: 'Delete',
  });
  if (!confirmed) return;
  isDeleting.value = true;
  try {
    await socialStore.deleteComment({ commentId: props.comment.id, postId: props.postId });
  } catch (e) {
    uiStore.addNotification('Could not delete the comment.', 'error');
  } finally {
    isDeleting.value = false;
  }
}

function toggleLike() {
  socialStore.toggleCommentLike({ commentId: props.comment.id, postId: props.postId });
}

async function submitReply() {
  if (!replyContent.value.trim() || isSubmitting.value) return;
  isSubmitting.value = true;
  try {
    await socialStore.createComment({
      postId: props.postId,
      content: replyContent.value.trim(),
      parentId: props.comment.id,
    });
    replyContent.value = '';
    isReplying.value = false;
  } catch (e) {
    uiStore.addNotification('Failed to post reply.', 'error');
  } finally {
    isSubmitting.value = false;
  }
}
</script>

<template>
  <div class="flex gap-2.5 py-2">
    <router-link :to="`/u/${comment.author.username}`" class="shrink-0" @click="openProfile(comment.author.username, $event)">
      <UserAvatar :icon="comment.author.icon" :username="comment.author.username" size-class="h-8 w-8" />
    </router-link>

    <div class="flex-1 min-w-0">
      <div class="flex items-center gap-2 text-xs">
        <router-link :to="`/u/${comment.author.username}`" class="font-bold text-[var(--brand-text-main)] hover:underline truncate" @click="openProfile(comment.author.username, $event)">{{ comment.author.username }}</router-link>
        <span v-if="isBot" class="px-1.5 rounded-full text-[9px] font-black uppercase bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300">&#129302; AI</span>
        <span class="text-[var(--brand-text-dim)] shrink-0">&#183; {{ formatTimestamp(comment.created_at) }}</span>
        <button
          v-if="canDelete"
          @click="handleDelete"
          :disabled="isDeleting"
          class="ml-auto flex items-center gap-1 text-[11px] font-semibold text-[var(--brand-text-dim)] hover:text-red-500 disabled:opacity-50"
          title="Delete this comment"
        >
          <IconTrash class="w-3.5 h-3.5" />
          <span>Delete</span>
        </button>
      </div>

      <MessageContentRenderer :content="comment.content" class="prose prose-sm dark:prose-invert max-w-none text-sm break-words mt-0.5" />

      <div class="flex items-center gap-4 mt-1.5 text-[11px] text-[var(--brand-text-dim)]">
        <button @click="toggleLike" class="flex items-center gap-1 hover:text-pink-500 transition-colors" :class="comment.has_liked ? 'text-pink-600 dark:text-pink-400' : ''">
          <svg class="h-3.5 w-3.5" viewBox="0 0 24 24" :fill="comment.has_liked ? 'currentColor' : 'none'" stroke="currentColor" stroke-width="1.8"><path d="M20.84 4.61a5.5 5.5 0 00-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 00-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 000-7.78z"/></svg>
          <span v-if="comment.like_count > 0">{{ comment.like_count }}</span>
        </button>
        <button @click="isReplying = !isReplying" class="hover:text-[var(--brand-primary)] transition-colors">Reply</button>
      </div>

      <div v-if="isReplying" class="mt-2 flex gap-2">
        <textarea v-model="replyContent" rows="1" class="flex-1 input-field text-xs resize-none" placeholder="Reply..." @keydown.enter.exact.prevent="submitReply"></textarea>
        <button @click="submitReply" class="btn btn-primary btn-sm" :disabled="isSubmitting || !replyContent.trim()">Send</button>
      </div>
    </div>
  </div>
</template>

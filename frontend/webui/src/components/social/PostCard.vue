
<script setup>
import { computed, ref, onMounted, onBeforeUnmount, inject } from 'vue';
import { useAuthStore } from '../../stores/auth';
import { useSocialStore } from '../../stores/social';
import { useDiscussionsStore } from '../../stores/discussions';
import { useUiStore } from '../../stores/ui';
import { useRouter } from 'vue-router';
import apiClient from '../../services/api';
import UserAvatar from '../ui/Cards/UserAvatar.vue';
import CommentSection from './CommentSection.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import MessageContentRenderer from '../ui/MessageContentRenderer/MessageContentRenderer.vue';

const props = defineProps({
  post: { type: Object, required: true },
  // When rendered inside a detail view we compact the layout (no card chrome).
  detail: { type: Boolean, default: false },
});

const router = useRouter();
const authStore = useAuthStore();
const socialStore = useSocialStore();
const discussionsStore = useDiscussionsStore();
const uiStore = useUiStore();

/** True when the card is rendered inside the Feed Studio (route `/` + feed view). */
const inFeedStudio = computed(() => router.currentRoute.value.path === '/' && uiStore.mainView === 'feed');

/** Opens a profile inside the studio panel instead of leaving the studio. */
function openProfile(username, event) {
  if (!inFeedStudio.value || !username) return false;
  event?.preventDefault?.();
  uiStore.openSocialPanel('profile', { username });
  return true;
}

/** Opens a hashtag inside the studio panel. */
function openHashtag(tag, event) {
  if (!inFeedStudio.value || !tag) return false;
  event?.preventDefault?.();
  uiStore.openSocialPanel('hashtag', { tag });
  return true;
}

/** Opens the post thread inside the studio panel. */
function openThread(postId, event) {
  if (!inFeedStudio.value) return false;
  event?.preventDefault?.();
  uiStore.openSocialPanel('post', { postId });
  return true;
}

const isOptionsMenuOpen = ref(false);
const isAiMenuOpen = ref(false);
const isExplaining = ref(false);
const activeAiAction = ref('');
const isCommentsVisible = ref(false);
const isEditing = ref(false);
const editContent = ref('');
const editVisibility = ref('public');
const isSubmittingEdit = ref(false);
const isReplying = ref(false);
const replyContent = ref('');
const isSubmittingReply = ref(false);

const rootEl = ref(null);
let impressionObserver = null;

const user = computed(() => authStore.user);
const isAdmin = computed(() => authStore.isAdmin);
const isAuthor = computed(() => user.value?.id === props.post.author?.id);
const canDelete = computed(() => isAuthor.value || user.value?.is_admin || user.value?.is_moderator);
const isBot = computed(() => props.post.is_ai_generated || props.post.author?.username?.toLowerCase() === 'lollms');

// Media categorizers
const postImages = computed(() => (props.post.media || []).filter(m => m.type === 'image'));
const postVideos = computed(() => (props.post.media || []).filter(m => m.type === 'video'));
const postAudios = computed(() => (props.post.media || []).filter(m => m.type === 'audio'));
const postLinks = computed(() => (props.post.media || []).filter(m => m.type === 'link'));

// Quoted post (a post that quotes another)
const quotedPost = computed(() => props.post.repost_of || null);

function openImageLightbox(index) {
  const list = postImages.value.map(img => ({
    src: img.url,
    prompt: img.filename || `Image from ${props.post.author?.username}'s post`
  }));
  uiStore.openImageViewer({ imageList: list, startIndex: index });
}

const commentCount = computed(() => {
  const comments = socialStore.getCommentsForPost(props.post.id);
  return comments ? comments.length : (props.post.comments?.length || 0);
});

function formatTimestamp(dateString) {
  if (!dateString) return '';
  return new Date(dateString).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

function formatCount(n) {
  if (n === null || n === undefined) return '';
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(n % 1_000_000 === 0 ? 0 : 1) + 'M';
  if (n >= 1_000) return (n / 1_000).toFixed(n % 1_000 === 0 ? 0 : 1) + 'K';
  return String(n);
}

function closeOptionsMenu() {
  isOptionsMenuOpen.value = false;
  isAiMenuOpen.value = false;
}

function handleClickOutside(event) {
  if (isOptionsMenuOpen.value && !event.target.closest('.options-menu-container')) {
    closeOptionsMenu();
  }
}

onMounted(() => {
  document.addEventListener('click', handleClickOutside);
  // Fire a one-time view impression when the card scrolls into view.
  if (rootEl.value && 'IntersectionObserver' in window) {
    impressionObserver = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          socialStore.registerPostView(props.post.id);
          impressionObserver?.disconnect();
        }
      }
    }, { threshold: 0.5 });
    impressionObserver.observe(rootEl.value);
  }
});

onBeforeUnmount(() => {
  document.removeEventListener('click', handleClickOutside);
  impressionObserver?.disconnect();
});

function toggleOptionsMenu() { isOptionsMenuOpen.value = !isOptionsMenuOpen.value; }

function handleEdit() {
  editContent.value = props.post.content;
  editVisibility.value = props.post.visibility || 'public';
  isEditing.value = true;
  closeOptionsMenu();
}

async function handleSaveEdit() {
  if (!editContent.value.trim() || isSubmittingEdit.value) return;
  isSubmittingEdit.value = true;
  try {
    await socialStore.updatePost({
      postId: props.post.id,
      content: editContent.value.trim(),
      visibility: editVisibility.value
    });
    isEditing.value = false;
  } catch (err) {
    console.error("Failed to update post:", err);
  } finally {
    isSubmittingEdit.value = false;
  }
}

function handleCancelEdit() { isEditing.value = false; editContent.value = ''; }

async function handleTogglePin() { closeOptionsMenu(); await socialStore.togglePinPost(props.post.id); }
async function handleRetag() { closeOptionsMenu(); await socialStore.retagPost(props.post.id); }

async function handleDelete() {
  closeOptionsMenu();
  const confirmed = await uiStore.showConfirmation({
    title: 'Delete Post',
    message: 'Are you sure you want to delete this post?',
    confirmText: 'Delete'
  });
  if (confirmed) await socialStore.deletePost(props.post.id);
}

function handleCopyMarkdown() {
  navigator.clipboard.writeText(props.post.content).then(() => {
    uiStore.addNotification('Markdown copied to clipboard!', 'copy');
  }).catch(() => uiStore.addNotification('Failed to copy markdown.', 'error'));
  closeOptionsMenu();
}

async function handleShare() {
  const shareData = {
    title: `Post by ${props.post.author?.username}`,
    text: `Check out this post by ${props.post.author?.username}`,
    url: window.location.origin + `/posts/${props.post.id}`
  };
  if (navigator.share && navigator.canShare(shareData)) {
    try { await navigator.share(shareData); } catch (err) { if (err.name !== 'AbortError') console.error('Share failed:', err); }
  } else {
    navigator.clipboard.writeText(shareData.url).then(() => {
      uiStore.addNotification('Post link copied to clipboard!', 'copy');
    }).catch(() => uiStore.addNotification('Failed to copy link.', 'error'));
  }
}

function handleLike() { socialStore.toggleLike(props.post.id); }
function handleRepost() { socialStore.toggleRepost(props.post.id); }
function handleBookmark() { socialStore.toggleBookmark(props.post.id); }
function toggleComments() { isCommentsVisible.value = !isCommentsVisible.value; }

async function submitReply() {
  if (!replyContent.value.trim() || isSubmittingReply.value) return;
  isSubmittingReply.value = true;
  try {
    // Replies are threaded COMMENTS on the post — never new top-level posts.
    await socialStore.createComment({
      postId: props.post.id,
      content: replyContent.value.trim(),
      parentId: null,
    });
    replyContent.value = '';
    isReplying.value = false;
    if (!isCommentsVisible.value) isCommentsVisible.value = true;
    socialStore.fetchComments(props.post.id);
  } catch (err) {
    console.error('Failed to post reply:', err);
    uiStore.addNotification('Could not post your comment.', 'error');
  } finally {
    isSubmittingReply.value = false;
  }
}

async function handleAiAction(action = 'explain') {
  if (isExplaining.value) return;
  isExplaining.value = true;
  activeAiAction.value = action;
  isAiMenuOpen.value = false;

  try {
    const res = await apiClient.post(`/api/social/posts/${props.post.id}/explain`, { action });
    const { discussion_id, prompt, title } = res.data;

    discussionsStore.discussions[discussion_id] = {
      id: discussion_id,
      title: title || 'Explanation',
      created_at: new Date().toISOString(),
      last_activity_at: new Date().toISOString()
    };

    uiStore.setMainView('chat');
    await discussionsStore.selectDiscussion(discussion_id);
    discussionsStore.sendMessage({ prompt: prompt, webSearchEnabled: true });

    const labels = { explain: 'Explanation', fact_check: 'Fact-Check', expand: 'Deep Research', summarize: 'Summary' };
    uiStore.addNotification(`Private ${labels[action] || 'AI'} session started.`, 'success');
  } catch (err) {
    console.error("Failed to create AI session:", err);
    uiStore.addNotification('Could not start AI session.', 'error');
  } finally {
    isExplaining.value = false;
    activeAiAction.value = '';
  }
}
</script>

<template>
  <article
    ref="rootEl"
    class="group flex gap-3 px-4 py-3 transition-colors relative"
    :class="detail ? '' : 'border-b border-[var(--brand-border-main)] hover:bg-[var(--brand-bg-hover)]/40'"
  >
    <!-- Avatar column -->
    <div class="shrink-0 flex flex-col items-center">
      <router-link :to="`/u/${post.author?.username}`" @click="openProfile(post.author?.username, $event)">
        <UserAvatar :icon="post.author?.icon" :username="post.author?.username" size-class="h-10 w-10" />
      </router-link>
    </div>

    <!-- Content column -->
    <div class="flex-1 min-w-0">
      <!-- Header row -->
      <div class="flex items-start justify-between gap-2">
        <div class="flex items-center flex-wrap gap-x-1.5 gap-y-0.5 min-w-0 text-sm">
          <router-link :to="`/u/${post.author?.username}`" @click="openProfile(post.author?.username, $event)" class="font-bold text-[var(--brand-text-main)] hover:underline truncate">
            {{ post.author?.username }}
          </router-link>
          <span v-if="isBot" class="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-full text-[9px] font-black uppercase tracking-wider bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300 border border-purple-200 dark:border-purple-800 select-none">
            🤖 AI
          </span>
          <span v-if="post.author?.is_admin" class="text-[var(--brand-primary)] text-xs" title="Admin">✦</span>
          <span class="text-[var(--brand-text-dim)] text-xs truncate">@{{ post.author?.username }}</span>
          <span class="text-[var(--brand-text-dim)] text-xs">·</span>
          <time class="text-[var(--brand-text-dim)] text-xs whitespace-nowrap">{{ formatTimestamp(post.created_at) }}</time>
          <span v-if="post.is_pinned" class="ml-1 inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[9px] font-black uppercase tracking-wider bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-400/40">📌 Pinned</span>
        </div>

        <!-- Options menu -->
        <div v-if="canDelete || isAdmin" class="relative options-menu-container shrink-0">
          <button @click.stop="toggleOptionsMenu" class="p-1 rounded-full text-[var(--brand-text-dim)] hover:bg-[var(--brand-bg-hover)] hover:text-[var(--brand-primary)] transition-colors">
            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor"><path d="M10 6a2 2 0 110-4 2 2 0 010 4zM10 12a2 2 0 110-4 2 2 0 010 4zM10 18a2 2 0 110-4 2 2 0 010 4z" /></svg>
          </button>
          <div v-if="isOptionsMenuOpen" class="absolute right-0 mt-1 w-56 bg-[var(--brand-bg-card)] rounded-xl shadow-2xl z-40 border border-[var(--brand-border-main)] py-1 overflow-hidden">
            <button v-if="isAuthor || isAdmin" @click="handleEdit" class="w-full text-left flex items-center px-4 py-2 text-xs font-medium text-[var(--brand-text-main)] hover:bg-[var(--brand-bg-hover)]">Edit Post</button>
            <button v-if="isAdmin" @click="handleTogglePin" class="w-full text-left flex items-center px-4 py-2 text-xs font-bold text-amber-600 dark:text-amber-400 hover:bg-[var(--brand-bg-hover)]">📌 {{ post.is_pinned ? 'Unpin' : 'Pin to Top' }}</button>
            <button v-if="isAuthor || isAdmin" @click="handleRetag" class="w-full text-left flex items-center px-4 py-2 text-xs font-medium text-purple-600 dark:text-purple-400 hover:bg-[var(--brand-bg-hover)]">🏷️ Re-tag with AI</button>
            <button @click="handleCopyMarkdown" class="w-full text-left flex items-center px-4 py-2 text-xs font-medium text-[var(--brand-text-main)] hover:bg-[var(--brand-bg-hover)]">Copy as Markdown</button>
            <button @click="handleShare" class="w-full text-left flex items-center px-4 py-2 text-xs font-medium text-[var(--brand-text-main)] hover:bg-[var(--brand-bg-hover)]">Share Post</button>
            <div v-if="canDelete" class="border-t border-[var(--brand-border-main)] my-1"></div>
            <button v-if="canDelete" @click="handleDelete" class="w-full text-left flex items-center px-4 py-2 text-xs font-bold text-red-600 hover:bg-red-50 dark:hover:bg-red-950/20">Delete Post</button>
          </div>
        </div>
      </div>

      <!-- Replying-to context -->
      <div v-if="post.reply_to_author" class="text-xs text-[var(--brand-text-dim)] mt-0.5">
        Replying to <router-link :to="`/u/${post.reply_to_author.username}`" @click="openProfile(post.reply_to_author.username, $event)" class="text-[var(--brand-primary)] hover:underline">@{{ post.reply_to_author.username }}</router-link>
      </div>

      <!-- Inline edit form -->
      <div v-if="isEditing" class="my-3 p-3 bg-[var(--brand-bg-subtle)] rounded-xl border border-[var(--brand-border-main)] space-y-3">
        <textarea v-model="editContent" rows="4" class="input-field w-full text-sm resize-none" placeholder="Edit your post..."></textarea>
        <div class="flex items-center justify-between">
          <select v-model="editVisibility" class="input-field !py-1 !text-xs">
            <option value="public">Public</option>
            <option value="followers">Followers Only</option>
            <option value="friends">Friends Only</option>
          </select>
          <div class="flex items-center gap-2">
            <button @click="handleCancelEdit" class="btn btn-secondary btn-sm" :disabled="isSubmittingEdit">Cancel</button>
            <button @click="handleSaveEdit" class="btn btn-primary btn-sm px-4" :disabled="isSubmittingEdit || !editContent.trim()">
              {{ isSubmittingEdit ? 'Saving...' : 'Save' }}
            </button>
          </div>
        </div>
      </div>

      <!-- Post body -->
      <template v-else>
        <div class="w-full min-w-0 mt-1">
          <MessageContentRenderer :content="post.content" class="max-w-none feed-message-content w-full min-w-0 box-border" />
        </div>

        <!-- Hashtags -->
        <div v-if="post.tags && post.tags.length > 0" class="mt-2 flex flex-wrap gap-1.5">
          <router-link
            v-for="tag in post.tags"
            :key="tag"
            :to="`/hashtag/${tag}`"
            @click="openHashtag(tag, $event)"
            class="px-2 py-0.5 rounded-md text-[11px] font-semibold bg-[var(--brand-bg-subtle)] text-[var(--brand-primary)] border border-[var(--brand-border-main)] hover:bg-[var(--brand-bg-hover)] transition-colors no-underline"
          >
            #{{ tag }}
          </router-link>
        </div>

        <!-- Media -->
        <div v-if="post.media && post.media.length > 0" class="mt-3 space-y-3">
          <div v-if="postImages.length > 0" class="grid gap-1.5 rounded-2xl overflow-hidden border border-[var(--brand-border-main)]"
               :class="postImages.length === 1 ? 'grid-cols-1 max-w-xl' : (postImages.length === 2 ? 'grid-cols-2' : 'grid-cols-2 sm:grid-cols-3')">
            <div
              v-for="(img, iIdx) in postImages"
              :key="iIdx"
              @click="openImageLightbox(iIdx)"
              class="relative aspect-video sm:aspect-square overflow-hidden bg-black/5 dark:bg-black/40 cursor-pointer group/img"
            >
              <img :src="img.url" class="w-full h-full object-cover transition-transform duration-500 group-hover/img:scale-105" loading="lazy" />
            </div>
          </div>

          <div v-for="(vid, vIdx) in postVideos" :key="'vid-'+vIdx" class="rounded-2xl overflow-hidden border border-[var(--brand-border-main)] bg-black shadow-md max-w-2xl">
            <video :src="vid.url" controls preload="metadata" class="w-full max-h-[450px] object-contain mx-auto"></video>
          </div>

          <div v-for="(aud, aIdx) in postAudios" :key="'aud-'+aIdx" class="p-3 bg-[var(--brand-bg-subtle)] rounded-xl border border-[var(--brand-border-main)] flex items-center gap-3">
            <span class="text-xl">🎵</span>
            <div class="flex-1 min-w-0">
              <span class="text-xs font-bold truncate block text-[var(--brand-text-main)]">{{ aud.filename || 'Audio' }}</span>
              <audio :src="aud.url" controls class="w-full h-8 mt-1"></audio>
            </div>
          </div>

          <div v-for="(lnk, lIdx) in postLinks" :key="'lnk-'+lIdx" class="rounded-2xl overflow-hidden border border-[var(--brand-border-main)] bg-[var(--brand-bg-subtle)] hover:border-[var(--brand-primary)] transition-all">
            <a :href="lnk.url" target="_blank" rel="noopener noreferrer" class="flex flex-col sm:flex-row gap-3 p-3 no-underline">
              <div v-if="lnk.image" class="w-full sm:w-32 h-24 rounded-xl overflow-hidden shrink-0 bg-black/10">
                <img :src="lnk.image" class="w-full h-full object-cover" />
              </div>
              <div class="min-w-0 flex-1 flex flex-col justify-center">
                <span class="text-[9px] font-black uppercase tracking-wider text-[var(--brand-primary)]">{{ lnk.domain || 'Link' }}</span>
                <h4 class="text-sm font-bold text-[var(--brand-text-main)] truncate mt-0.5">{{ lnk.title || lnk.url }}</h4>
                <p v-if="lnk.description" class="text-xs text-[var(--brand-text-dim)] line-clamp-2 mt-1">{{ lnk.description }}</p>
              </div>
            </a>
          </div>
        </div>

        <!-- Quoted post card (X-style quote) -->
        <router-link
          v-if="quotedPost"
          :to="`/posts/${quotedPost.id}`"
          @click="openThread(quotedPost.id, $event)"
          class="block mt-3 rounded-2xl border border-[var(--brand-border-main)] p-3 hover:bg-[var(--brand-bg-hover)]/50 transition-colors no-underline"
        >
          <div class="flex items-center gap-1.5 text-xs mb-1">
            <UserAvatar :icon="quotedPost.author?.icon" :username="quotedPost.author?.username" size-class="h-5 w-5" />
            <span class="font-bold text-[var(--brand-text-main)] truncate">{{ quotedPost.author?.username }}</span>
            <span class="text-[var(--brand-text-dim)] truncate">@{{ quotedPost.author?.username }}</span>
          </div>
          <p class="text-sm text-[var(--brand-text-main)] whitespace-pre-wrap break-words line-clamp-4">{{ quotedPost.content }}</p>
        </router-link>
      </template>

      <!-- Action bar (X-style evenly distributed) -->
      <div class="mt-3 flex items-center justify-between text-[var(--brand-text-dim)] select-none -mx-2">
        <!-- Reply -->
        <button @click="isReplying = !isReplying" class="flex items-center gap-1.5 px-2 py-1 rounded-full hover:bg-[var(--brand-primary)]/10 hover:text-[var(--brand-primary)] transition-colors group/act" title="Reply">
          <svg class="h-[18px] w-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 11.5a8.38 8.38 0 01-.9 3.8 8.5 8.5 0 01-7.6 4.7 8.38 8.38 0 01-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 01-.9-3.8 8.5 8.5 0 014.7-7.6 8.38 8.38 0 013.8-.9h.5a8.48 8.48 0 018 8v.5z"/></svg>
          <span v-if="post.reply_count > 0" class="text-xs font-semibold">{{ formatCount(post.reply_count) }}</span>
        </button>

        <!-- Repost -->
        <button @click="handleRepost" class="flex items-center gap-1.5 px-2 py-1 rounded-full hover:bg-green-500/10 transition-colors group/act" :class="post.has_reposted ? 'text-green-600 dark:text-green-400' : 'hover:text-green-500'" title="Repost">
          <svg class="h-[18px] w-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M17 1l4 4-4 4"/><path d="M3 11V9a4 4 0 014-4h14"/><path d="M7 23l-4-4 4-4"/><path d="M21 13v2a4 4 0 01-4 4H3"/></svg>
          <span v-if="post.repost_count > 0" class="text-xs font-semibold">{{ formatCount(post.repost_count) }}</span>
        </button>

        <!-- Quote -->
        <button @click="uiStore.startQuote(post)" class="flex items-center gap-1.5 px-2 py-1 rounded-full hover:bg-[var(--brand-primary)]/10 hover:text-[var(--brand-primary)] transition-colors group/act" title="Quote">
          <svg class="h-[18px] w-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M7 7h4v6H5V9a2 2 0 012-2zM15 7h4v6h-6V9a2 2 0 012-2z"/></svg>
        </button>

        <!-- Like -->
        <button @click="handleLike" class="flex items-center gap-1.5 px-2 py-1 rounded-full hover:bg-pink-500/10 transition-colors group/act" :class="post.has_liked ? 'text-pink-600 dark:text-pink-400' : 'hover:text-pink-500'" title="Like">
          <svg class="h-[18px] w-[18px]" viewBox="0 0 24 24" :fill="post.has_liked ? 'currentColor' : 'none'" stroke="currentColor" stroke-width="1.8"><path d="M20.84 4.61a5.5 5.5 0 00-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 00-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 000-7.78z"/></svg>
          <span v-if="post.like_count > 0" class="text-xs font-semibold">{{ formatCount(post.like_count) }}</span>
        </button>

        <!-- Bookmark -->
        <button @click="handleBookmark" class="flex items-center gap-1.5 px-2 py-1 rounded-full hover:bg-[var(--brand-primary)]/10 transition-colors group/act" :class="post.has_bookmarked ? 'text-[var(--brand-primary)]' : 'hover:text-[var(--brand-primary)]'" title="Bookmark">
          <svg class="h-[18px] w-[18px]" viewBox="0 0 24 24" :fill="post.has_bookmarked ? 'currentColor' : 'none'" stroke="currentColor" stroke-width="1.8"><path d="M19 21l-7-5-7 5V5a2 2 0 012-2h10a2 2 0 012 2z"/></svg>
        </button>

        <!-- Views -->
        <span class="flex items-center gap-1.5 px-2 py-1 text-xs" :title="`${post.view_count || 0} views`">
          <svg class="h-[18px] w-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 12h4l3 8 4-16 3 8h4"/></svg>
          <span class="font-semibold">{{ formatCount(post.view_count || 0) }}</span>
        </span>

        <!-- AI + share -->
        <div class="relative options-menu-container flex items-center">
          <button @click.stop="isAiMenuOpen = !isAiMenuOpen" :disabled="isExplaining" class="flex items-center gap-1 px-2 py-1 rounded-full text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/30 transition-all text-xs font-bold" title="Ask LoLLMs">
            <IconAnimateSpin v-if="isExplaining" class="w-4 h-4 animate-spin" />
            <IconSparkles v-else class="w-4 h-4" />
          </button>
          <div v-if="isAiMenuOpen" class="absolute right-0 bottom-full mb-2 w-60 bg-[var(--brand-bg-card)] rounded-2xl shadow-2xl z-50 border border-[var(--brand-border-main)] p-1.5">
            <div class="px-3 py-1.5 text-[9px] font-black uppercase tracking-widest text-[var(--brand-text-dim)] border-b border-[var(--brand-border-main)] mb-1">Private AI Analysis</div>
            <button @click="handleAiAction('explain')" class="w-full text-left flex items-start gap-2 p-2 rounded-xl hover:bg-blue-50 dark:hover:bg-blue-900/20 text-[var(--brand-text-main)] text-xs font-bold">💡 Explain</button>
            <button @click="handleAiAction('fact_check')" class="w-full text-left flex items-start gap-2 p-2 rounded-xl hover:bg-emerald-50 dark:hover:bg-emerald-900/20 text-[var(--brand-text-main)] text-xs font-bold">🔍 Fact-Check</button>
            <button @click="handleAiAction('expand')" class="w-full text-left flex items-start gap-2 p-2 rounded-xl hover:bg-purple-50 dark:hover:bg-purple-900/20 text-[var(--brand-text-main)] text-xs font-bold">🚀 Deep Research</button>
            <button @click="handleAiAction('summarize')" class="w-full text-left flex items-start gap-2 p-2 rounded-xl hover:bg-amber-50 dark:hover:bg-amber-900/20 text-[var(--brand-text-main)] text-xs font-bold">📝 Key Takeaways</button>
          </div>
        </div>

        <button @click="handleShare" class="flex items-center px-2 py-1 rounded-full hover:bg-[var(--brand-primary)]/10 hover:text-[var(--brand-primary)] transition-colors" title="Share">
          <svg class="h-[18px] w-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 12v8a2 2 0 002 2h12a2 2 0 002-2v-8"/><path d="M16 6l-4-4-4 4"/><path d="M12 2v13"/></svg>
        </button>
      </div>

      <!-- Inline reply composer -->
      <div v-if="isReplying" class="mt-2 flex gap-2">
        <textarea
          v-model="replyContent"
          rows="2"
          class="flex-1 input-field text-sm resize-none"
          placeholder="Post your reply"
        ></textarea>
        <button @click="submitReply" class="btn btn-primary btn-sm self-end" :disabled="isSubmittingReply || !replyContent.trim()">
          {{ isSubmittingReply ? '...' : 'Reply' }}
        </button>
      </div>

      <!-- Thread link for detail navigation -->
      <router-link
        v-if="!detail && (post.reply_count > 0 || post.quote_count > 0)"
        :to="`/posts/${post.id}`"
        @click="openThread(post.id, $event)"
        class="mt-1 inline-block text-xs text-[var(--brand-primary)] hover:underline"
      >
        View thread →
      </router-link>
    </div>

    <!-- Comments section -->
    <div v-if="isCommentsVisible" class="absolute left-0 right-0 top-full z-20 bg-[var(--brand-bg-card)] border border-[var(--brand-border-main)] rounded-b-xl shadow-lg">
      <div class="px-4 pb-3">
        <CommentSection :post-id="post.id" />
      </div>
    </div>
  </article>
</template>

<style scoped>
.feed-message-content { width: 100%; max-width: 100%; min-width: 0; box-sizing: border-box; }
.feed-message-content :deep(pre),
.feed-message-content :deep(.code-block-container) { width: 100%; max-width: 100%; min-width: 0; box-sizing: border-box; }
.feed-message-content :deep(*) { max-width: 100%; }
</style>

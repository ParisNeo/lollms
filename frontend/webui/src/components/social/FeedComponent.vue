
<script setup>
import { onMounted, computed, ref, watch, onBeforeUnmount, nextTick } from 'vue';
import { storeToRefs } from 'pinia';
import { useSocialStore } from '../../stores/social';
import { useAuthStore } from '../../stores/auth';
import { useUiStore } from '../../stores/ui';
import CreatePostForm from './CreatePostForm.vue';
import PostCard from './PostCard.vue';
import UserAvatar from '../ui/Cards/UserAvatar.vue';
import IconRefresh from '../../assets/icons/IconRefresh.vue';
import IconMagnifyingGlass from '../../assets/icons/IconMagnifyingGlass.vue';

const socialStore = useSocialStore();
const authStore = useAuthStore();

const showCreateForm = ref(false);
const searchInput = ref('');
const sentinel = ref(null);
let observer = null;

const {
  feedPosts, isLoadingFeed, isLoadingMore, hasMoreFeed, feedTab,
  newPostsQueue, trending, suggestions
} = storeToRefs(socialStore);

const uiStore = useUiStore();
const quoteTarget = computed(() => uiStore.socialQuoteTarget);

// Automatically open the composer when a post is quoted from anywhere.
watch(quoteTarget, (t) => { if (t) showCreateForm.value = true; });

const user = computed(() => authStore.user);
const canPost = computed(() => !!user.value);

const tabs = [
  { id: 'for_you', label: 'For you' },
  { id: 'following', label: 'Following' },
  { id: 'latest', label: 'Latest' },
];

onMounted(async () => {
  if (feedPosts.value.length === 0) socialStore.fetchFeed({ tab: feedTab.value });
  socialStore.fetchTrending();
  socialStore.fetchSuggestions();

  await nextTick();
  if (sentinel.value && 'IntersectionObserver' in window) {
    observer = new IntersectionObserver((entries) => {
      if (entries[0].isIntersecting && hasMoreFeed.value && !isLoadingMore.value) {
        socialStore.loadMoreFeed();
      }
    }, { rootMargin: '400px' });
    observer.observe(sentinel.value);
  }
});

onBeforeUnmount(() => observer?.disconnect());

function switchTab(tab) {
  socialStore.setFeedTab(tab);
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function refreshFeed() {
  socialStore.fetchFeed({ tab: feedTab.value, append: false });
  socialStore.fetchTrending();
}

function submitSearch() {
  const q = searchInput.value.trim();
  if (!q) return;
  // Stay inside the studio: Explore is an in-studio panel.
  uiStore.openSocialPanel('explore', { q });
}

/** Opens a hashtag / theme in the in-studio Explore panel. */
function openTrend(item) {
  if (item.kind === 'tag') uiStore.openSocialPanel('hashtag', { tag: item.value });
  else uiStore.openSocialPanel('explore', { theme: item.value });
}

/** Opens a suggested profile in the in-studio Profile panel. */
function openProfile(username) {
  uiStore.openSocialPanel('profile', { username });
}

function onCreated() {
  showCreateForm.value = false;
  uiStore.clearQuoteTarget();
}
</script>

<template>
  <div class="flex h-full min-w-0 bg-[var(--brand-bg-app)] text-[var(--brand-text-main)]">
    <!-- ================= CENTER TIMELINE ================= -->
    <main class="flex-1 min-w-0 border-r border-[var(--brand-border-main)] overflow-y-auto">
      <!-- Sticky header with tabs -->
      <header class="sticky top-0 z-20 bg-[var(--brand-bg-app)]/90 backdrop-blur border-b border-[var(--brand-border-main)]">
        <div class="flex items-center justify-between px-4 py-2.5">
          <h1 class="text-lg font-black tracking-tight">Home</h1>
          <button @click="refreshFeed" class="p-2 rounded-full hover:bg-[var(--brand-bg-hover)] transition-colors" :disabled="isLoadingFeed" title="Refresh">
            <IconRefresh class="w-4 h-4" :class="{ 'animate-spin': isLoadingFeed }" />
          </button>
        </div>
        <div class="flex">
          <button
            v-for="t in tabs"
            :key="t.id"
            @click="switchTab(t.id)"
            class="flex-1 py-3 text-sm font-bold transition-colors relative"
            :class="feedTab === t.id ? 'text-[var(--brand-text-main)]' : 'text-[var(--brand-text-dim)] hover:bg-[var(--brand-bg-hover)]'"
          >
            {{ t.label }}
            <span v-if="feedTab === t.id" class="absolute bottom-0 left-1/2 -translate-x-1/2 h-1 w-14 rounded-full bg-[var(--brand-primary)]"></span>
          </button>
        </div>
      </header>

      <!-- New-posts arrival pill -->
      <button
        v-if="newPostsQueue.length > 0"
        @click="socialStore.flushNewPosts()"
        class="w-full py-2.5 text-sm font-bold text-[var(--brand-primary)] bg-[var(--brand-primary)]/10 hover:bg-[var(--brand-primary)]/20 border-b border-[var(--brand-border-main)] transition-colors"
      >
        ↑ {{ newPostsQueue.length }} new post{{ newPostsQueue.length > 1 ? 's' : '' }}
      </button>

      <!-- Composer -->
      <div v-if="canPost" class="px-4 py-3 border-b border-[var(--brand-border-main)]">
        <div v-if="!showCreateForm" @click="showCreateForm = true" class="flex items-center gap-3 cursor-pointer">
          <UserAvatar :icon="user.icon" :username="user.username || 'User'" size-class="h-10 w-10" />
          <div class="text-[var(--brand-text-dim)] text-base flex-1">What is happening?!</div>
        </div>
        <CreatePostForm v-else :quote-post="quoteTarget" @posted="onCreated" @close="showCreateForm = false; uiStore.clearQuoteTarget()" />
      </div>

      <!-- Timeline body -->
      <div>
        <div v-if="isLoadingFeed && feedPosts.length === 0" class="text-center py-12">
          <div class="inline-block animate-spin rounded-full h-8 w-8 border-4 border-[var(--brand-primary)] border-t-transparent"></div>
          <p class="text-[var(--brand-text-dim)] mt-3 text-sm">Loading timeline…</p>
        </div>

        <div v-else-if="!isLoadingFeed && feedPosts.length === 0" class="text-center py-16 px-6">
          <div class="text-5xl mb-3">🌱</div>
          <h3 class="text-lg font-bold">Nothing here yet</h3>
          <p class="mt-1 text-sm text-[var(--brand-text-dim)]">
            {{ feedTab === 'following' ? 'Follow people to see their posts here.' : 'Be the first to post something.' }}
          </p>
        </div>

        <template v-else>
          <PostCard v-for="post in feedPosts" :key="post.id" :post="post" />

          <!-- Infinite scroll sentinel -->
          <div ref="sentinel" class="h-10"></div>

          <div v-if="isLoadingMore" class="text-center py-6">
            <div class="inline-block animate-spin rounded-full h-6 w-6 border-4 border-[var(--brand-primary)] border-t-transparent"></div>
          </div>
          <div v-else-if="!hasMoreFeed" class="text-center py-6 text-xs text-[var(--brand-text-dim)]">
            You're all caught up ✨
          </div>
        </template>
      </div>
    </main>

    <!-- ================= RIGHT EXPLORE RAIL ================= -->
    <aside class="hidden lg:block w-[320px] shrink-0 px-4 py-3 overflow-y-auto">
      <div class="sticky top-3 space-y-4">
        <!-- Search -->
        <form @submit.prevent="submitSearch" class="relative">
          <IconMagnifyingGlass class="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--brand-text-dim)]" />
          <input
            v-model="searchInput"
            type="text"
            placeholder="Search LoLLMs"
            class="w-full pl-10 pr-4 py-2.5 rounded-full bg-[var(--brand-input-bg)] border border-[var(--brand-input-border)] focus:ring-2 focus:ring-[var(--brand-primary)] focus:outline-none text-sm"
          />
        </form>

        <!-- Trending -->
        <div class="rounded-2xl bg-[var(--brand-bg-card)] border border-[var(--brand-border-main)] overflow-hidden">
          <div class="px-4 py-3 border-b border-[var(--brand-border-main)]">
            <h2 class="font-black text-base">Trending</h2>
          </div>
          <div v-if="trending.length === 0" class="px-4 py-6 text-sm text-[var(--brand-text-dim)]">No trends yet.</div>
          <button
            v-for="(item, idx) in trending.slice(0, 8)"
            :key="`${item.kind}-${item.value}`"
            @click="openTrend(item)"
            class="w-full text-left block px-4 py-3 hover:bg-[var(--brand-bg-hover)] transition-colors"
          >
            <div class="text-[11px] text-[var(--brand-text-dim)]">
              {{ item.kind === 'tag' ? `Trending #${idx + 1}` : 'Theme' }}
            </div>
            <div class="font-bold text-sm text-[var(--brand-text-main)]">{{ item.kind === 'tag' ? '#' + item.value : item.value }}</div>
            <div class="text-[11px] text-[var(--brand-text-dim)]">{{ item.post_count }} post{{ item.post_count !== 1 ? 's' : '' }}</div>
          </button>
        </div>

        <!-- Who to follow -->
        <div v-if="suggestions.length > 0" class="rounded-2xl bg-[var(--brand-bg-card)] border border-[var(--brand-border-main)] overflow-hidden">
          <div class="px-4 py-3 border-b border-[var(--brand-border-main)]">
            <h2 class="font-black text-base">Who to follow</h2>
          </div>
          <div v-for="s in suggestions" :key="s.user.id" class="flex items-center gap-2 px-4 py-3 hover:bg-[var(--brand-bg-hover)] transition-colors">
            <button @click="openProfile(s.user.username)" class="shrink-0" :title="`View ${s.user.username}`">
              <UserAvatar :icon="s.user.icon" :username="s.user.username" size-class="h-9 w-9" />
            </button>
            <div class="min-w-0 flex-1">
              <button @click="openProfile(s.user.username)" class="font-bold text-sm truncate block hover:underline text-left text-[var(--brand-text-main)]">{{ s.user.username }}</button>
              <div class="text-xs text-[var(--brand-text-dim)] truncate">{{ s.followers_count }} follower{{ s.followers_count !== 1 ? 's' : '' }}</div>
            </div>
            <button @click="socialStore.followUser(s.user.id)" class="btn btn-primary btn-sm px-3">Follow</button>
          </div>
        </div>
      </div>
    </aside>
  </div>
</template>

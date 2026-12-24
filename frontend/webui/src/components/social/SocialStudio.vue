
<script setup>
import { computed, defineAsyncComponent } from 'vue';
import { useUiStore } from '../../stores/ui';
import FeedComponent from './FeedComponent.vue';
import IconArrowLeft from '../../assets/icons/IconArrowLeft.vue';

/**
 * Feed Studio center-column host.
 *
 * The studio keeps the router on `/` and swaps the center panel according to
 * `uiStore.socialPanel`, so opening Friends, Messages, Explore, a profile or a
 * thread never tears down the studio shell or hides the social sidebar.
 */
const uiStore = useUiStore();

const panel = computed(() => uiStore.socialPanel || 'home');
const data = computed(() => uiStore.socialPanelData || {});

const DmStudio = defineAsyncComponent(() => import('../dm/DmStudio.vue'));

// Social panels that live in their own route views but can be rendered in place.
const FriendsPanel = defineAsyncComponent(() => import('../../views/FriendsView.vue'));
const ExplorePanel = defineAsyncComponent(() => import('../../views/ExploreView.vue'));
const NotificationsPanel = defineAsyncComponent(() => import('../../views/NotificationsView.vue'));
const BookmarksPanel = defineAsyncComponent(() => import('../../views/BookmarksView.vue'));
const SocialProfilePanel = defineAsyncComponent(() => import('../../views/SocialProfileView.vue'));
const HashtagPanel = defineAsyncComponent(() => import('../../views/HashtagView.vue'));
const PostDetailPanel = defineAsyncComponent(() => import('../../views/PostDetailView.vue'));

const showBack = computed(() => panel.value !== 'home');
const panelTitle = computed(() => {
  switch (panel.value) {
    case 'friends': return 'Friends';
    case 'messages': return 'Messages';
    case 'explore': return 'Explore';
    case 'notifications': return 'Notifications';
    case 'bookmarks': return 'Bookmarks';
    case 'profile': return data.value.username ? `@${data.value.username}` : 'Profile';
    case 'hashtag': return data.value.tag ? `#${data.value.tag}` : 'Hashtag';
    case 'post': return 'Post';
    default: return 'Home';
  }
});

function goBack() {
  uiStore.closeSocialPanel();
}
</script>

<template>
  <div class="h-full min-w-0 flex flex-col">
    <!-- In-studio panel header (hidden on the home timeline, which owns its own) -->
    <header
      v-if="showBack"
      class="shrink-0 sticky top-0 z-20 flex items-center gap-3 px-4 py-3 border-b border-[var(--brand-border-main)] bg-[var(--brand-bg-app)]/90 backdrop-blur"
    >
      <button
        @click="goBack"
        class="p-1.5 rounded-full hover:bg-[var(--brand-bg-hover)] transition-colors"
        title="Back"
      >
        <IconArrowLeft class="w-5 h-5" />
      </button>
      <h1 class="text-lg font-black tracking-tight truncate">{{ panelTitle }}</h1>
    </header>

    <div class="flex-1 min-h-0 overflow-hidden">
      <FeedComponent v-if="panel === 'home'" />

      <DmStudio
        v-else-if="panel === 'messages'"
        :initial-target="data.target || null"
      />

      <div v-else class="h-full overflow-y-auto">
        <FriendsPanel v-if="panel === 'friends'" :embedded="true" />
        <ExplorePanel v-else-if="panel === 'explore'" :embedded="true" :query="data.q || ''" :theme="data.theme || null" :tag="data.tag || null" />
        <NotificationsPanel v-else-if="panel === 'notifications'" :embedded="true" />
        <BookmarksPanel v-else-if="panel === 'bookmarks'" :embedded="true" />
        <SocialProfilePanel v-else-if="panel === 'profile'" :embedded="true" :username="data.username" />
        <HashtagPanel v-else-if="panel === 'hashtag'" :embedded="true" :tag="data.tag" />
        <PostDetailPanel v-else-if="panel === 'post'" :embedded="true" :post-id="data.postId" />
      </div>
    </div>
  </div>
</template>

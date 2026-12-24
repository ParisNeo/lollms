
<script setup>
import { ref, watch, onMounted } from 'vue';
import { useRoute } from 'vue-router';
import { useSocialStore } from '../stores/social';
import { useAuthStore } from '../stores/auth';
import { useUiStore } from '../stores/ui';
import SocialShell from '../components/social/SocialShell.vue';
import PostCard from '../components/social/PostCard.vue';
import UserAvatar from '../components/ui/Cards/UserAvatar.vue';
import IconMessage from '../assets/icons/IconMessage.vue';

const props = defineProps({
  /** Rendered inside the Feed Studio panel (no SocialShell chrome). */
  embedded: { type: Boolean, default: false },
  /** Username to load when embedded (falls back to route.params.username). */
  username: { type: String, default: '' },
});

const route = useRoute();
const socialStore = useSocialStore();
const authStore = useAuthStore();
const uiStore = useUiStore();

const profile = ref(null);
const posts = ref([]);
const isLoading = ref(true);

const resolvedUsername = () => (props.embedded ? props.username : route.params.username);

async function load() {
  const username = resolvedUsername();
  if (!username) { isLoading.value = false; return; }
  isLoading.value = true;
  profile.value = await socialStore.fetchSocialProfile(username);
  await socialStore.fetchUserPosts(username);
  posts.value = socialStore.userPosts?.[username] || [];
  isLoading.value = false;
}

async function toggleFollow() {
  if (!profile.value) return;
  if (profile.value.is_following) {
    await socialStore.unfollowUser(profile.value.user.id);
    profile.value.is_following = false;
    profile.value.followers_count = Math.max(0, profile.value.followers_count - 1);
  } else {
    await socialStore.followUser(profile.value.user.id);
    profile.value.is_following = true;
    profile.value.followers_count += 1;
  }
}

/** Message the profile owner in the in-studio Messages panel. */
function openMessage() {
  if (!profile.value) return;
  uiStore.openSocialPanel('messages', {
    target: {
      id: profile.value.user.id,
      username: profile.value.user.username,
      icon: profile.value.user.icon,
    }
  });
}

onMounted(load);
watch(() => route.params.username, () => { if (!props.embedded) load(); });
watch(() => props.username, () => { if (props.embedded) load(); });
</script>

<template>
  <component :is="embedded ? 'div' : SocialShell" v-bind="embedded ? {} : { title: profile ? profile.user.username : 'Profile' }">
    <div v-if="isLoading" class="text-center py-12">
      <div class="inline-block animate-spin rounded-full h-8 w-8 border-4 border-[var(--brand-primary)] border-t-transparent"></div>
    </div>
    <template v-else-if="profile">
      <!-- Banner -->
      <div class="h-32 bg-gradient-to-r from-[var(--brand-primary)] via-[var(--brand-secondary)] to-[var(--brand-accent)]"></div>
      <div class="px-4 pb-4 -mt-12">
        <div class="flex items-end justify-between">
          <div class="rounded-full border-4 border-[var(--brand-bg-app)] bg-[var(--brand-bg-app)]">
            <UserAvatar :icon="profile.user.icon" :username="profile.user.username" size-class="h-24 w-24" />
          </div>
          <div v-if="authStore.user?.id !== profile.user.id" class="flex items-center gap-2">
            <button @click="openMessage" class="btn btn-secondary btn-sm flex items-center gap-1.5" title="Send a direct message">
              <IconMessage class="w-4 h-4" />
              <span>Message</span>
            </button>
            <button
              @click="toggleFollow"
              class="btn btn-sm"
              :class="profile.is_following ? 'btn-secondary' : 'btn-primary'"
            >
              {{ profile.is_following ? 'Following' : 'Follow' }}
            </button>
          </div>
        </div>

        <div class="mt-3">
          <h2 class="text-xl font-black">{{ profile.user.username }}</h2>
          <p class="text-sm text-[var(--brand-text-dim)]">@{{ profile.user.username }}</p>
          <p v-if="profile.bio" class="text-sm mt-2 whitespace-pre-wrap">{{ profile.bio }}</p>

          <div class="flex gap-4 mt-3 text-sm">
            <span><strong class="text-[var(--brand-text-main)]">{{ profile.following_count }}</strong> <span class="text-[var(--brand-text-dim)]">Following</span></span>
            <span><strong class="text-[var(--brand-text-main)]">{{ profile.followers_count }}</strong> <span class="text-[var(--brand-text-dim)]">Followers</span></span>
            <span><strong class="text-[var(--brand-text-main)]">{{ profile.post_count }}</strong> <span class="text-[var(--brand-text-dim)]">Posts</span></span>
          </div>
        </div>
      </div>

      <div class="border-t border-[var(--brand-border-main)]">
        <div v-if="posts.length === 0" class="text-center py-12 text-sm text-[var(--brand-text-dim)]">No posts yet.</div>
        <PostCard v-for="p in posts" :key="p.id" :post="p" />
      </div>
    </template>
  </component>
</template>

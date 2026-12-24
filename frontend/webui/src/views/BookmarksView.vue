
<script setup>
import { onMounted } from 'vue';
import { useSocialStore } from '../stores/social';
import { storeToRefs } from 'pinia';
import SocialShell from '../components/social/SocialShell.vue';
import PostCard from '../components/social/PostCard.vue';

const props = defineProps({
  /** Rendered inside the Feed Studio panel (no SocialShell chrome). */
  embedded: { type: Boolean, default: false },
});

const socialStore = useSocialStore();
const { bookmarks, isLoadingBookmarks } = storeToRefs(socialStore);

onMounted(() => socialStore.fetchBookmarks());
</script>

<template>
  <component :is="embedded ? 'div' : SocialShell" v-bind="embedded ? {} : { title: 'Bookmarks' }">
    <div v-if="isLoadingBookmarks" class="text-center py-12">
      <div class="inline-block animate-spin rounded-full h-8 w-8 border-4 border-[var(--brand-primary)] border-t-transparent"></div>
    </div>
    <div v-else-if="bookmarks.length === 0" class="text-center py-16 text-[var(--brand-text-dim)]">
      <div class="text-5xl mb-3">🔖</div>
      <h3 class="text-lg font-bold text-[var(--brand-text-main)]">Save posts for later</h3>
      <p class="text-sm mt-1">Bookmark any post to keep it handy here.</p>
    </div>
    <div v-else>
      <PostCard v-for="p in bookmarks" :key="p.id" :post="p" />
    </div>
  </component>
</template>

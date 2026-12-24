
<script setup>
import { ref, watch, onMounted } from 'vue';
import { useRoute } from 'vue-router';
import { useSocialStore } from '../stores/social';
import SocialShell from '../components/social/SocialShell.vue';
import PostCard from '../components/social/PostCard.vue';

const props = defineProps({
  /** Rendered inside the Feed Studio panel (no SocialShell chrome). */
  embedded: { type: Boolean, default: false },
  /** Hashtag to load when embedded (falls back to route.params.tag). */
  tag: { type: String, default: '' },
});

const route = useRoute();
const socialStore = useSocialStore();
const posts = ref([]);
const isLoading = ref(true);

const resolvedTag = () => (props.embedded ? props.tag : route.params.tag);

async function load() {
  const tag = resolvedTag();
  if (!tag) { posts.value = []; isLoading.value = false; return; }
  isLoading.value = true;
  posts.value = await socialStore.searchPosts({ tag });
  isLoading.value = false;
}

onMounted(load);
watch(() => route.params.tag, load);
watch(() => props.tag, load);
</script>

<template>
  <component :is="embedded ? 'div' : SocialShell" v-bind="embedded ? {} : { title: `#${resolvedTag()}` }">
    <div v-if="isLoading" class="text-center py-12">
      <div class="inline-block animate-spin rounded-full h-8 w-8 border-4 border-[var(--brand-primary)] border-t-transparent"></div>
    </div>
    <div v-else-if="posts.length === 0" class="text-center py-16 text-[var(--brand-text-dim)]">
      <div class="text-5xl mb-3">#️⃣</div>
      <h3 class="text-lg font-bold text-[var(--brand-text-main)]">No posts with #{{ resolvedTag() }}</h3>
    </div>
    <div v-else>
      <PostCard v-for="p in posts" :key="p.id" :post="p" />
    </div>
  </component>
</template>


<script setup>
import { ref, watch, onMounted } from 'vue';
import { useRoute } from 'vue-router';
import { useSocialStore } from '../stores/social';
import SocialShell from '../components/social/SocialShell.vue';
import PostCard from '../components/social/PostCard.vue';

const route = useRoute();
const socialStore = useSocialStore();
const posts = ref([]);
const isLoading = ref(true);

async function load() {
  isLoading.value = true;
  const tag = route.params.tag;
  posts.value = await socialStore.searchPosts({ tag });
  isLoading.value = false;
}

onMounted(load);
watch(() => route.params.tag, load);
</script>

<template>
  <SocialShell :title="`#${route.params.tag}`">
    <div v-if="isLoading" class="text-center py-12">
      <div class="inline-block animate-spin rounded-full h-8 w-8 border-4 border-[var(--brand-primary)] border-t-transparent"></div>
    </div>
    <div v-else-if="posts.length === 0" class="text-center py-16 text-[var(--brand-text-dim)]">
      <div class="text-5xl mb-3">#️⃣</div>
      <h3 class="text-lg font-bold text-[var(--brand-text-main)]">No posts with #{{ route.params.tag }}</h3>
    </div>
    <div v-else>
      <PostCard v-for="p in posts" :key="p.id" :post="p" />
    </div>
  </SocialShell>
</template>


<script setup>
import { ref, watch, onMounted } from 'vue';
import { useRoute } from 'vue-router';
import apiClient from '../services/api';
import { useSocialStore } from '../stores/social';
import SocialShell from '../components/social/SocialShell.vue';
import PostCard from '../components/social/PostCard.vue';
import CommentSection from '../components/social/CommentSection.vue';

const props = defineProps({
  /** Rendered inside the Feed Studio panel (no SocialShell chrome). */
  embedded: { type: Boolean, default: false },
  /** Post id to load when embedded (falls back to route.params.id). */
  postId: { type: [Number, String], default: null },
});

const route = useRoute();
const socialStore = useSocialStore();

const post = ref(null);
const thread = ref([]);
const isLoading = ref(true);
const error = ref('');

const resolvedId = () => (props.embedded ? props.postId : route.params.id);

async function loadPost() {
  const id = resolvedId();
  if (!id) { isLoading.value = false; return; }
  isLoading.value = true;
  error.value = '';
  try {
    const [postRes, threadRes] = await Promise.all([
      apiClient.get(`/api/social/posts/${id}`),
      apiClient.get(`/api/social/posts/${id}/thread`).catch(() => ({ data: [] })),
    ]);
    post.value = postRes.data;
    thread.value = Array.isArray(threadRes.data) ? threadRes.data : [];
    socialStore.registerPostView(Number(id));
  } catch (e) {
    error.value = 'This post could not be loaded.';
  } finally {
    isLoading.value = false;
  }
}

onMounted(loadPost);
watch(() => route.params.id, () => { if (!props.embedded) loadPost(); });
watch(() => props.postId, () => { if (props.embedded) loadPost(); });
</script>

<template>
  <component :is="embedded ? 'div' : SocialShell" v-bind="embedded ? {} : { title: post ? `Post by ${post.author?.username}` : 'Post' }">
    <div v-if="isLoading" class="text-center py-12">
      <div class="inline-block animate-spin rounded-full h-8 w-8 border-4 border-[var(--brand-primary)] border-t-transparent"></div>
    </div>
    <div v-else-if="error" class="text-center py-12 text-[var(--brand-text-dim)]">{{ error }}</div>
    <template v-else-if="post">
      <!-- Ancestor thread -->
      <template v-for="p in thread.filter(t => t.id !== post.id)" :key="p.id">
        <PostCard :post="p" />
      </template>

      <!-- Focused post -->
      <PostCard :post="post" detail />

      <!-- Comments / replies -->
      <div class="border-t border-[var(--brand-border-main)]">
        <CommentSection :post-id="post.id" />
      </div>
    </template>
  </component>
</template>

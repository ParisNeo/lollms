
<script setup>
import { ref, watch, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useSocialStore } from '../stores/social';
import { storeToRefs } from 'pinia';
import SocialShell from '../components/social/SocialShell.vue';
import PostCard from '../components/social/PostCard.vue';
import IconMagnifyingGlass from '../assets/icons/IconMagnifyingGlass.vue';

const route = useRoute();
const router = useRouter();
const socialStore = useSocialStore();
const { searchResults, isSearching, trending } = storeToRefs(socialStore);

const q = ref(route.query.q || '');
const activeTheme = ref(route.query.theme || null);

async function runSearch() {
  await socialStore.searchPosts({
    q: q.value,
    theme: activeTheme.value,
    tag: route.query.tag || null,
  });
}

function submit() {
  router.replace({ query: { ...route.query, q: q.value || undefined } });
  runSearch();
}

onMounted(() => {
  runSearch();
  socialStore.fetchTrending();
});

watch(() => route.query.q, (v) => { q.value = v || ''; runSearch(); });
watch(() => route.query.theme, (v) => { activeTheme.value = v || null; runSearch(); });
</script>

<template>
  <SocialShell title="Explore">
    <div class="p-4 border-b border-[var(--brand-border-main)]">
      <form @submit.prevent="submit" class="relative">
        <IconMagnifyingGlass class="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--brand-text-dim)]" />
        <input
          v-model="q"
          type="text"
          placeholder="Search LoLLMs"
          class="w-full pl-10 pr-4 py-2.5 rounded-full bg-[var(--brand-input-bg)] border border-[var(--brand-input-border)] focus:ring-2 focus:ring-[var(--brand-primary)] focus:outline-none text-sm"
        />
      </form>
      <div v-if="activeTheme" class="mt-3 flex items-center gap-2">
        <span class="text-xs text-[var(--brand-text-dim)]">Theme:</span>
        <span class="px-2 py-0.5 rounded-full bg-[var(--brand-primary)] text-[var(--brand-text-on-primary)] text-xs font-bold">{{ activeTheme }}</span>
        <button @click="router.replace({ query: {} }); activeTheme = null; runSearch()" class="text-xs text-[var(--brand-text-dim)] hover:underline">clear</button>
      </div>
    </div>

    <!-- Trending chips -->
    <div v-if="trending.length" class="px-4 py-3 border-b border-[var(--brand-border-main)] flex flex-wrap gap-1.5">
      <router-link
        v-for="t in trending.slice(0, 12)"
        :key="`${t.kind}-${t.value}`"
        :to="t.kind === 'tag' ? `/hashtag/${t.value}` : `/explore?theme=${encodeURIComponent(t.value)}`"
        class="px-2.5 py-1 rounded-full text-xs font-bold bg-[var(--brand-bg-subtle)] border border-[var(--brand-border-main)] hover:bg-[var(--brand-bg-hover)] no-underline text-[var(--brand-text-main)]"
      >
        {{ t.kind === 'tag' ? '#' + t.value : t.value }}
      </router-link>
    </div>

    <div v-if="isSearching && searchResults.length === 0" class="text-center py-12">
      <div class="inline-block animate-spin rounded-full h-8 w-8 border-4 border-[var(--brand-primary)] border-t-transparent"></div>
    </div>
    <div v-else-if="searchResults.length === 0" class="text-center py-12 text-sm text-[var(--brand-text-dim)]">
      No results. Try a different search.
    </div>
    <template v-else>
      <PostCard v-for="p in searchResults" :key="p.id" :post="p" />
    </template>
  </SocialShell>
</template>

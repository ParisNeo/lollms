
<script setup>
import { computed, watch } from 'vue';
import { useUiStore } from '../stores/ui';
import { useAuthStore } from '../stores/auth';
import { useDiscussionsStore } from '../stores/discussions';
import ChatView from '../components/chat/ChatView.vue';
import SocialStudio from '../components/social/SocialStudio.vue';
import WelcomeView from './WelcomeView.vue';

const uiStore = useUiStore();
const authStore = useAuthStore();
const discussionsStore = useDiscussionsStore();

const mainView = computed(() => uiStore.mainView);
const isAuthenticated = computed(() => authStore.isAuthenticated);
const isAuthenticating = computed(() => authStore.isAuthenticating);

watch(() => discussionsStore.currentDiscussionId, (newId) => {
    if (newId && uiStore.mainView !== 'chat') {
        uiStore.setMainView('chat');
    }
});
</script>

<template>
  <div class="h-full w-full min-w-0">
    <template v-if="isAuthenticated">
      <!-- Feed Studio hosts every social panel (feed, messages, friends, explore…) in place -->
      <SocialStudio v-if="mainView === 'feed'" />
      <ChatView v-else-if="mainView === 'chat'" />
      <!-- Fallback for authenticated user -->
      <SocialStudio v-else />
    </template>
    <template v-else-if="!isAuthenticating">
      <WelcomeView />
    </template>
    <!-- App.vue handles the global loading screen when isAuthenticating is true -->
    <div v-else></div>
  </div>
</template>

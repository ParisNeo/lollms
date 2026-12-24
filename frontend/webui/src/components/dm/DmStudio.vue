
<script setup>
import { computed, onMounted, watch } from 'vue';
import { useSocialStore } from '../../stores/social';
import { useUiStore } from '../../stores/ui';
import { useAuthStore } from '../../stores/auth';
import ConversationList from './ConversationList.vue';
import DmWindow from './DmWindow.vue';
import IconMessage from '../../assets/icons/IconMessage.vue';
import UserAvatar from '../ui/Cards/UserAvatar.vue';

/**
 * In-studio Direct Messages workspace.
 *
 * Mounted inside the Feed Studio center column so the user never leaves
 * the studio when chatting. Two-pane layout on desktop (conversation list +
 * message window), single-pane with back navigation on narrow screens.
 */
const props = defineProps({
  /** Optional conversation target to open right away: {id, username, icon}. */
  initialTarget: { type: Object, default: null },
});

const socialStore = useSocialStore();
const uiStore = useUiStore();
const authStore = useAuthStore();

const activeConversationId = computed(() => socialStore.activeConversationId);
const activeConversation = computed(() =>
  activeConversationId.value ? socialStore.activeConversations[activeConversationId.value] : null
);

const friends = computed(() => socialStore.friends);
const currentUser = computed(() => authStore.user);

function selectConversation(id) {
  const convo = socialStore.conversations.find(c =>
    c.is_group ? c.id === id : c.partner_user_id === id
  );
  if (convo) socialStore.openConversation(convo);
}

function backToList() {
  socialStore.activeConversationId = null;
}

function startChatWith(friend) {
  socialStore.openConversation({
    id: friend.id,
    username: friend.username,
    icon: friend.icon,
  });
}


/** Normalizes a panel target (DM partner or group chat) for openConversation. */
function openTarget(target) {
  if (!target) return;
  if (target.is_group || target.isGroup) {
    socialStore.openConversation({ id: target.id, name: target.name, is_group: true });
    return;
  }
  socialStore.openConversation({
    id: target.partner_user_id || target.id,
    username: target.username,
    icon: target.icon || null,
  });
}

onMounted(() => {
  socialStore.fetchConversations();
  socialStore.fetchFriends();
  openTarget(props.initialTarget);
});

watch(() => props.initialTarget, (t) => openTarget(t));
</script>

<template>
  <div class="flex h-full min-w-0 bg-[var(--brand-bg-app)] text-[var(--brand-text-main)]">
    <!-- LEFT: conversation list -->
    <aside
      class="w-full sm:w-80 lg:w-96 shrink-0 border-r border-[var(--brand-border-main)] h-full flex flex-col overflow-hidden"
      :class="activeConversation ? 'hidden sm:flex' : 'flex'"
    >
      <ConversationList
        :model-value="activeConversationId"
        @update:model-value="selectConversation"
      />
    </aside>

    <!-- RIGHT: active conversation -->
    <section
      class="flex-1 min-w-0 h-full flex flex-col relative"
      :class="activeConversation ? 'flex' : 'hidden sm:flex'"
    >
      <DmWindow
        v-if="activeConversation"
        :conversation="activeConversation"
        @back="backToList"
        class="h-full"
      />

      <!-- Empty / quick-start state -->
      <div v-else class="h-full flex flex-col items-center justify-center gap-4 px-6 text-center bg-[var(--brand-bg-app)]">
        <div class="p-5 rounded-full bg-[var(--brand-bg-card)] border border-[var(--brand-border-main)]">
          <IconMessage class="w-10 h-10 text-[var(--brand-text-dim)]" />
        </div>
        <div>
          <h3 class="text-lg font-black tracking-tight">Your Messages</h3>
          <p class="text-sm text-[var(--brand-text-dim)] mt-1">
            Pick a conversation on the left, or start a new one with a friend.
          </p>
        </div>

        <div v-if="friends.length" class="w-full max-w-md">
          <div class="text-[10px] font-black uppercase tracking-widest text-[var(--brand-text-dim)] mb-2">Quick start</div>
          <div class="flex flex-wrap justify-center gap-2">
            <button
              v-for="f in friends.slice(0, 8)"
              :key="f.id"
              @click="startChatWith(f)"
              class="flex items-center gap-2 pl-1.5 pr-3 py-1.5 rounded-full bg-[var(--brand-bg-card)] border border-[var(--brand-border-main)] hover:border-[var(--brand-primary)] transition-colors"
              :title="`Message ${f.username}`"
            >
              <UserAvatar :icon="f.icon" :username="f.username" size-class="w-7 h-7" />
              <span class="text-xs font-bold truncate max-w-[110px]">{{ f.username }}</span>
            </button>
          </div>
        </div>

        <p class="text-[11px] text-[var(--brand-text-dim)]">
          Use the <span class="font-bold">+</span> button above the conversation list to create a group chat.
        </p>
      </div>
    </section>
  </div>
</template>

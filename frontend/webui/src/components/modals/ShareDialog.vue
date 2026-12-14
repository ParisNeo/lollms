
<script setup>
import { ref, computed, onMounted, watch } from 'vue';
import GenericModal from './GenericModal.vue';
import UserAvatar from '../ui/Cards/UserAvatar.vue';
import IconMagnifyingGlass from '../../assets/icons/IconMagnifyingGlass.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconLink from '../../assets/icons/IconLink.vue';
import IconUserGroup from '../../assets/icons/IconUserGroup.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import { useUiStore } from '../../stores/ui';
import { useSocialStore } from '../../stores/social';
import { useResourceSharing } from '../../composables/useResourceSharing';
import { storeToRefs } from 'pinia';

const uiStore = useUiStore();
const socialStore = useSocialStore();
const { socialGroups } = storeToRefs(socialStore);

const resource = computed(() => uiStore.modalData('shareUnified') || {});

const sharing = useResourceSharing(() => resource.value);
const {
    adapter,
    currentItems,
    sharedGroupIds,
    shareUrl,
    copyOnly,
    isLoadingStatus,
    isBusy,
    shareableFriends,
    permissionOptions,
    statusStats,
    supportsGroups,
} = sharing;

const activeTab = ref('people'); // 'people' | 'groups'
const addSearch = ref('');
const addPermission = ref('');
const addGroupPermission = ref('');
const pendingIds = ref(new Set());
const bulkPermission = ref('');
const selectedShareKeys = ref(new Set());
const copied = ref(false);

const resourceLabel = computed(() => adapter.value?.label || 'Resource');
const resourceName = computed(() => resource.value.name || resource.value.title || 'Untitled');
const canManageGroups = computed(() => supportsGroups.value && socialGroups.value.length > 0);
const friends = computed(() => socialStore.friends || []);

const filteredFriends = computed(() => {
    const list = shareableFriends.value;
    const query = addSearch.value.trim().toLowerCase();
    if (!query) return list;
    return list.filter((f) => f.username.toLowerCase().includes(query));
});

const availableGroups = computed(() => {
    const taken = new Set(sharedGroupIds.value.map((g) => String(g)));
    return (socialGroups.value || [])
        .filter((g) => !taken.has(String(g.id)))
        .map((g) => ({
            id: g.id,
            name: g.displayName || g.display_name || g.name || `Group ${g.id}`,
            memberCount: (g.members || []).length,
        }));
});

const hasAvailableToAdd = computed(() => filteredFriends.value.length > 0);
const selectedCount = computed(() => selectedShareKeys.value.size);

function togglePending(friendId) {
    const next = new Set(pendingIds.value);
    if (next.has(friendId)) next.delete(friendId);
    else next.add(friendId);
    pendingIds.value = next;
}

function isPending(friendId) {
    return pendingIds.value.has(friendId);
}

function initializeDefaults() {
    addPermission.value = permissionOptions.value[0]?.value || '';
    addGroupPermission.value = permissionOptions.value[0]?.value || '';
    addSearch.value = '';
    pendingIds.value = new Set();
    selectedShareKeys.value = new Set();
    bulkPermission.value = '';
    activeTab.value = 'people';
}

watch(() => resource.value.type + ':' + (resource.value.id || resource.value.name), () => {
    initializeDefaults();
}, { immediate: true });

onMounted(async () => {
    await sharing.ensureFriends();
    if (canManageGroups.value && socialStore.socialGroups.length === 0) {
        socialStore.fetchSocialGroups?.();
    }
});

function permissionLabel(value) {
    return permissionOptions.value.find((p) => p.value === value)?.label || value;
}

function permissionBadgeClass(value) {
    return value === 'view' || value === 'read' || value === 'read_query' || value === 'use'
        ? 'bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-400'
        : 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400';
}

async function addSelectedFriends() {
    const ids = Array.from(pendingIds.value);
    if (ids.length === 0) return;
    for (const id of ids) {
        const friend = friends.value.find((f) => f.id === id);
        if (!friend) continue;
        await sharing.shareWithUser(id, friend.username, addPermission.value);
    }
    pendingIds.value = new Set();
    uiStore.addNotification(
        `Shared with ${ids.length} ${ids.length === 1 ? 'person' : 'people'}.`, 'success'
    );
}

async function addGroup(group) {
    await sharing.shareWithGroup(group.id, addGroupPermission.value);
    uiStore.addNotification(`Shared with "${group.name}".`, 'success');
}

async function changePermission(item, event) {
    await sharing.updatePermission(item, event.target.value);
}

function toggleShareSelection(key) {
    const next = new Set(selectedShareKeys.value);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    selectedShareKeys.value = next;
}

function toggleSelectAllShares() {
    if (selectedShareKeys.value.size === currentItems.value.length) {
        selectedShareKeys.value = new Set();
    } else {
        selectedShareKeys.value = new Set(currentItems.value.map((i) => i.key));
    }
}

async function applyBulkPermission() {
    if (!bulkPermission.value || selectedCount.value === 0) return;
    const targets = currentItems.value.filter((i) => selectedShareKeys.value.has(i.key));
    for (const item of targets) {
        await sharing.updatePermission(item, bulkPermission.value);
    }
    selectedShareKeys.value = new Set();
    bulkPermission.value = '';
}

async function revokeItem(item) {
    await sharing.revoke(item);
}

async function copyLink() {
    await sharing.copyLink();
    copied.value = true;
    setTimeout(() => { copied.value = false; }, 2000);
}

function close() {
    uiStore.closeModal('shareUnified');
}
</script>

<template>
  <GenericModal modalName="shareUnified" :title="`Share ${resourceLabel}`" maxWidthClass="max-w-2xl">
    <template #body>
      <div class="space-y-5">

        <!-- Resource header -->
        <div class="p-4 rounded-xl bg-gradient-to-br from-blue-50 to-indigo-50 dark:from-gray-800 dark:to-gray-800/60 border border-blue-100 dark:border-gray-700">
          <div class="flex items-start justify-between gap-4">
            <div class="min-w-0 flex-1">
              <p class="text-[10px] font-black uppercase tracking-widest text-blue-500/80">{{ resourceLabel }}</p>
              <h3 class="text-base font-bold text-gray-900 dark:text-white truncate" :title="resourceName">{{ resourceName }}</h3>
              <div v-if="!copyOnly" class="flex items-center gap-3 mt-1.5 text-xs text-gray-500 dark:text-gray-400">
                <span>{{ statusStats.users }} {{ statusStats.users === 1 ? 'person' : 'people' }}</span>
                <span v-if="statusStats.groups > 0">· {{ statusStats.groups }} {{ statusStats.groups === 1 ? 'group' : 'groups' }}</span>
              </div>
            </div>
            <button v-if="shareUrl && !copyOnly" @click="copyLink"
                    class="shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors"
                    :class="copied ? 'bg-green-100 text-green-700 border-green-200 dark:bg-green-900/30 dark:text-green-400 dark:border-green-800' : 'bg-white/70 dark:bg-gray-700 text-gray-700 dark:text-gray-200 border-gray-200 dark:border-gray-600 hover:bg-white dark:hover:bg-gray-600'">
              <IconLink class="w-3.5 h-3.5" />
              {{ copied ? 'Copied!' : 'Copy link' }}
            </button>
          </div>
        </div>

        <!-- Copy-on-share notice -->
        <div v-if="copyOnly" class="flex items-start gap-3 p-3 rounded-lg bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 text-amber-800 dark:text-amber-300">
          <IconUserGroup class="w-5 h-5 shrink-0 mt-0.5" />
          <p class="text-xs leading-relaxed">
            This {{ resourceLabel.toLowerCase() }} is shared as a <strong>one-time copy</strong>. The recipient gets their own independent version, so there is no live access list to manage or revoke.
          </p>
        </div>

        <template v-else>
          <!-- Tab switcher -->
          <div v-if="canManageGroups" class="flex p-1 rounded-lg bg-gray-100 dark:bg-gray-800/60">
            <button @click="activeTab = 'people'"
                    class="flex-1 py-1.5 text-[11px] font-bold uppercase tracking-wider rounded-md transition-all"
                    :class="activeTab === 'people' ? 'bg-white dark:bg-gray-700 text-blue-600 shadow-sm' : 'text-gray-400'">
              People
            </button>
            <button @click="activeTab = 'groups'"
                    class="flex-1 py-1.5 text-[11px] font-bold uppercase tracking-wider rounded-md transition-all"
                    :class="activeTab === 'groups' ? 'bg-white dark:bg-gray-700 text-blue-600 shadow-sm' : 'text-gray-400'">
              Groups
            </button>
          </div>

          <!-- PEOPLE TAB -->
          <div v-show="activeTab === 'people'" class="space-y-5">
            <!-- Current access -->
            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <h4 class="text-xs font-black uppercase tracking-widest text-gray-400">People with access</h4>
                <div v-if="currentItems.length > 0" class="flex items-center gap-2">
                  <button @click="toggleSelectAllShares" class="text-[10px] font-semibold text-gray-500 hover:text-gray-700 dark:hover:text-gray-300">
                    {{ selectedShareKeys.size === currentItems.length ? 'Deselect all' : 'Select all' }}
                  </button>
                  <div v-if="selectedCount > 0" class="flex items-center gap-1.5">
                    <select v-model="bulkPermission" class="input-field-sm !py-1 !text-[11px] !h-7">
                      <option value="">Set permission…</option>
                      <option v-for="p in permissionOptions" :key="p.value" :value="p.value">{{ p.label }}</option>
                    </select>
                    <button @click="applyBulkPermission" :disabled="!bulkPermission || isBusy" class="btn btn-primary btn-sm !py-1 !px-2 !text-[11px]">Apply</button>
                  </div>
                </div>
              </div>

              <div v-if="isLoadingStatus" class="flex justify-center py-6">
                <IconAnimateSpin class="w-5 h-5 text-blue-500 animate-spin" />
              </div>
              <p v-else-if="currentItems.length === 0" class="text-sm text-gray-500 italic py-3 text-center border border-dashed rounded-lg dark:border-gray-700">
                Not shared with anyone yet.
              </p>
              <div v-else class="space-y-1.5 max-h-56 overflow-y-auto pr-1 custom-scrollbar">
                <div v-for="item in currentItems" :key="item.key"
                     class="flex items-center gap-3 p-2 rounded-lg bg-gray-50 dark:bg-gray-800/60 border border-gray-100 dark:border-gray-700">
                  <input type="checkbox" :checked="selectedShareKeys.has(item.key)" @change="toggleShareSelection(item.key)"
                         class="rounded border-gray-300 text-blue-600 focus:ring-blue-500 dark:border-gray-600" />
                  <UserAvatar v-if="!item.isGroup" :icon="item.icon" :username="item.username" size-class="h-8 w-8" />
                  <div v-else class="h-8 w-8 rounded-full bg-purple-100 dark:bg-purple-900/30 text-purple-600 dark:text-purple-400 flex items-center justify-center shrink-0">
                    <IconUserGroup class="w-4 h-4" />
                  </div>
                  <div class="flex-1 min-w-0">
                    <div class="flex items-center gap-2">
                      <span class="text-sm font-semibold text-gray-800 dark:text-gray-100 truncate">{{ item.username }}</span>
                      <span class="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase" :class="permissionBadgeClass(item.permission)">
                        {{ permissionLabel(item.permission) }}
                      </span>
                    </div>
                  </div>
                  <select v-if="permissionOptions.length > 1 && !item.isGroup"
                          :value="item.permission" @change="changePermission(item, $event)"
                          class="input-field-sm !py-1 !text-[11px] !h-7 w-32" :disabled="isBusy">
                    <option v-for="p in permissionOptions" :key="p.value" :value="p.value">{{ p.label }}</option>
                  </select>
                  <button @click="revokeItem(item)" :disabled="isBusy" title="Revoke access"
                          class="p-1.5 rounded-md text-gray-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors">
                    <IconTrash class="w-4 h-4" />
                  </button>
                </div>
              </div>
            </div>

            <!-- Add people -->
            <div class="space-y-3 border-t dark:border-gray-700 pt-4">
              <div class="flex items-center justify-between">
                <h4 class="text-xs font-black uppercase tracking-widest text-gray-400">Add people</h4>
                <div v-if="permissionOptions.length > 1" class="flex items-center gap-1.5">
                  <span class="text-[10px] font-semibold text-gray-400 uppercase">As</span>
                  <select v-model="addPermission" class="input-field-sm !py-1 !text-[11px] !h-7">
                    <option v-for="p in permissionOptions" :key="p.value" :value="p.value">{{ p.label }}</option>
                  </select>
                </div>
              </div>

              <!-- Friend search -->
              <div class="relative">
                <IconMagnifyingGlass class="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input v-model="addSearch" type="text" placeholder="Search friends…"
                       class="input-field w-full !pl-9 !py-2 !text-sm" />
                <button v-if="addSearch" @click="addSearch = ''"
                        class="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-gray-400 hover:text-gray-600">
                  <IconXMark class="w-3.5 h-3.5" />
                </button>
              </div>

              <div v-if="!hasAvailableToAdd" class="text-center py-4 text-sm text-gray-500 italic">
                {{ shareableFriends.length === 0 ? 'All your friends already have access.' : 'No friends match your search.' }}
              </div>
              <div v-else class="max-h-44 overflow-y-auto space-y-1 pr-1 custom-scrollbar">
                <label v-for="friend in filteredFriends" :key="friend.id"
                       class="flex items-center gap-3 p-2 rounded-lg cursor-pointer transition-colors"
                       :class="isPending(friend.id) ? 'bg-blue-50 dark:bg-blue-900/30 ring-1 ring-blue-400' : 'hover:bg-gray-100 dark:hover:bg-gray-700/60'">
                  <input type="checkbox" :checked="isPending(friend.id)" @change="togglePending(friend.id)"
                         class="rounded border-gray-300 text-blue-600 focus:ring-blue-500 dark:border-gray-600" />
                  <UserAvatar :icon="friend.icon" :username="friend.username" size-class="h-7 w-7" />
                  <span class="text-sm font-medium text-gray-800 dark:text-gray-200 flex-1 truncate">{{ friend.username }}</span>
                  <span v-if="friend.status === 'connected'" class="w-2 h-2 rounded-full bg-green-500" title="Online"></span>
                </label>
              </div>

              <div class="flex justify-end">
                <button @click="addSelectedFriends" :disabled="pendingIds.size === 0 || isBusy"
                        class="btn btn-primary btn-sm inline-flex items-center gap-1.5">
                  <IconCheckCircle class="w-4 h-4" />
                  {{ isBusy ? 'Sharing…' : `Share with ${pendingIds.size || ''}` }}
                </button>
              </div>
            </div>
          </div>

          <!-- GROUPS TAB -->
          <div v-show="activeTab === 'groups'" class="space-y-3">
            <div class="flex items-center justify-between">
              <h4 class="text-xs font-black uppercase tracking-widest text-gray-400">Share with a group</h4>
              <div v-if="permissionOptions.length > 1" class="flex items-center gap-1.5">
                <span class="text-[10px] font-semibold text-gray-400 uppercase">As</span>
                <select v-model="addGroupPermission" class="input-field-sm !py-1 !text-[11px] !h-7">
                  <option v-for="p in permissionOptions" :key="p.value" :value="p.value">{{ p.label }}</option>
                </select>
              </div>
            </div>
            <div v-if="availableGroups.length === 0" class="text-center py-6 text-sm text-gray-500 italic border border-dashed rounded-lg dark:border-gray-700">
              No groups available to share with.
            </div>
            <div v-else class="space-y-2 max-h-72 overflow-y-auto pr-1 custom-scrollbar">
              <div v-for="group in availableGroups" :key="group.id"
                   class="flex items-center justify-between p-3 rounded-lg bg-gray-50 dark:bg-gray-800/60 border border-gray-100 dark:border-gray-700">
                <div class="flex items-center gap-3 min-w-0">
                  <div class="w-9 h-9 rounded-lg bg-purple-100 dark:bg-purple-900/30 text-purple-600 dark:text-purple-400 flex items-center justify-center font-bold shrink-0">
                    {{ group.name[0] }}
                  </div>
                  <div class="min-w-0">
                    <p class="text-sm font-bold text-gray-800 dark:text-gray-100 truncate">{{ group.name }}</p>
                    <p class="text-[10px] text-gray-400">{{ group.memberCount }} members</p>
                  </div>
                </div>
                <button @click="addGroup(group)" :disabled="isBusy"
                        class="btn btn-primary btn-sm shrink-0">Share</button>
              </div>
            </div>
          </div>
        </template>
      </div>
    </template>

    <template #footer>
      <div class="flex items-center justify-between w-full">
        <button @click="close" class="btn btn-secondary">Close</button>
        <span class="text-xs text-gray-400">{{ resourceLabel }} sharing</span>
      </div>
    </template>
  </GenericModal>
</template>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-600 rounded-full; }
</style>

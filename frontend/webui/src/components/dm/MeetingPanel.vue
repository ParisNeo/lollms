
<script setup>
import { ref, computed, watch, onMounted } from 'vue';
import { useSocialStore } from '../../stores/social';
import { useAuthStore } from '../../stores/auth';
import { useUiStore } from '../../stores/ui';
import MessageContentRenderer from '../ui/MessageContentRenderer/MessageContentRenderer.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconArrowDownTray from '../../assets/icons/IconArrowDownTray.vue';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import UserAvatar from '../ui/Cards/UserAvatar.vue';
import IconMagnifyingGlass from '../../assets/icons/IconMagnifyingGlass.vue';

/**
 * Meeting panel for a group conversation: schedule the meeting (title,
 * agenda, date/time, duration, invitees), track its lifecycle status and
 * auto-build the meeting minutes with LoLLMs.
 */
const props = defineProps({
  conversation: { type: Object, required: true },
});
const emit = defineEmits(['close']);

const socialStore = useSocialStore();
const authStore = useAuthStore();
const uiStore = useUiStore();

const conversationId = computed(() => props.conversation.id);
const meeting = computed(() => socialStore.meetingStates[conversationId.value] || null);
const minutesList = computed(() => socialStore.meetingMinutes[conversationId.value] || []);
const isBuilding = computed(() => socialStore.isBuildingMinutes);

const activeMinutes = ref(null);
const isLoadingMinutes = ref(false);

// Schedule form
const form = ref({
  title: '',
  agenda: '',
  scheduled_at: '',
  duration_minutes: 30,
});
const isSaving = ref(false);

// Invitees
const inviteSearch = ref('');
const inviteResults = ref([]);
const isSearchingInvitees = ref(false);
const selectedInvitees = ref([]); // {id, username, icon}

const STATUS_META = {
  idle: { label: 'No meeting', cls: 'bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-300' },
  scheduled: { label: 'Scheduled', cls: 'bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300' },
  in_progress: { label: 'In progress', cls: 'bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300' },
  completed: { label: 'Completed', cls: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300' },
  cancelled: { label: 'Cancelled', cls: 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300' },
};

const statusKey = computed(() => meeting.value?.status || 'idle');
const statusMeta = computed(() => STATUS_META[statusKey.value] || STATUS_META.idle);

const hasMeeting = computed(() => !!meeting.value?.is_meeting);

function hydrateForm() {
  const m = meeting.value;
  if (!m) return;
  form.value.title = m.title || props.conversation.name || '';
  form.value.agenda = m.agenda || '';
  form.value.duration_minutes = m.duration_minutes || 30;
  // datetime-local needs "YYYY-MM-DDTHH:mm" in local time.
  if (m.scheduled_at) {
    const d = new Date(m.scheduled_at);
    if (!Number.isNaN(d.getTime())) {
      const pad = (n) => String(n).padStart(2, '0');
      form.value.scheduled_at = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }
  }
}

async function loadAll() {
  await socialStore.fetchMeetingState(conversationId.value);
  hydrateForm();
  isLoadingMinutes.value = true;
  try {
    const list = await socialStore.fetchMeetingMinutes(conversationId.value);
    activeMinutes.value = list[0] || null;
  } finally {
    isLoadingMinutes.value = false;
  }
}

onMounted(loadAll);
watch(conversationId, loadAll);

function scheduledIso() {
  if (!form.value.scheduled_at) return null;
  const d = new Date(form.value.scheduled_at);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

async function saveMeeting() {
  if (!form.value.title.trim() || isSaving.value) return;
  isSaving.value = true;
  try {
    const payload = {
      title: form.value.title.trim(),
      agenda: form.value.agenda.trim() || null,
      scheduled_at: scheduledIso(),
      duration_minutes: Number(form.value.duration_minutes) || null,
      invitee_ids: selectedInvitees.value.map(u => u.id),
    };
    const res = await socialStore.organizeMeeting(conversationId.value, payload);
    if (res?.meeting) {
      socialStore.meetingStates = { ...socialStore.meetingStates, [conversationId.value]: res.meeting };
      selectedInvitees.value = [];
    }
  } finally {
    isSaving.value = false;
  }
}

async function setStatus(status) {
  await socialStore.updateMeeting(conversationId.value, { status });
}

async function autoBuildMinutes() {
  const minutes = await socialStore.buildMeetingMinutes(conversationId.value);
  if (minutes) activeMinutes.value = minutes;
}

async function copyMinutes() {
  const text = activeMinutes.value?.content || activeMinutes.value?.minutes_markdown || '';
  if (!text) return;
  await uiStore.copyToClipboard(text, 'Meeting minutes copied to clipboard.');
}

function downloadMinutes() {
  const text = activeMinutes.value?.content || activeMinutes.value?.minutes_markdown || '';
  if (!text) return;
  const blob = new Blob([text], { type: 'text/markdown' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `meeting-minutes-${conversationId.value}.md`;
  a.click();
  URL.revokeObjectURL(url);
}

let inviteTimer = null;
function searchInvitees() {
  clearTimeout(inviteTimer);
  const q = inviteSearch.value.trim();
  if (q.length < 2) { inviteResults.value = []; return; }
  inviteTimer = setTimeout(async () => {
    isSearchingInvitees.value = true;
    try {
      inviteResults.value = await socialStore.searchDmUsers(q);
    } finally {
      isSearchingInvitees.value = false;
    }
  }, 280);
}

function addInvitee(user) {
  if (!selectedInvitees.value.some(u => u.id === user.id)) {
    selectedInvitees.value.push(user);
  }
  inviteResults.value = inviteResults.value.filter(u => u.id !== user.id);
  inviteSearch.value = '';
}

function removeInvitee(user) {
  selectedInvitees.value = selectedInvitees.value.filter(u => u.id !== user.id);
}

function formatDate(value) {
  if (!value) return '';
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}
</script>

<template>
  <div class="absolute inset-0 z-40 flex items-stretch justify-end bg-black/40 backdrop-blur-[2px]" @click.self="emit('close')">
    <div class="w-full max-w-md h-full flex flex-col bg-white dark:bg-gray-950 border-l border-gray-200 dark:border-gray-800 shadow-2xl overflow-hidden">
      <!-- Header -->
      <div class="flex items-center justify-between gap-2 px-4 py-3 border-b border-gray-200 dark:border-gray-800 shrink-0">
        <div class="min-w-0">
          <h3 class="text-sm font-black tracking-tight truncate">Meeting</h3>
          <p class="text-[11px] text-gray-500 dark:text-gray-400 truncate">{{ conversation.name || 'Group conversation' }}</p>
        </div>
        <button @click="emit('close')" class="p-1.5 rounded-lg text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800"><IconXMark class="w-4 h-4" /></button>
      </div>

      <div class="flex-1 overflow-y-auto custom-scrollbar p-4 space-y-5">
        <!-- Current state -->
        <div class="flex items-center justify-between">
          <span class="px-2 py-0.5 rounded-full text-[10px] font-black uppercase tracking-wider" :class="statusMeta.cls">{{ statusMeta.label }}</span>
          <span v-if="meeting?.scheduled_at" class="text-[11px] font-mono text-gray-500">{{ formatDate(meeting.scheduled_at) }}</span>
        </div>

        <!-- Schedule form -->
        <section class="space-y-3">
          <div>
            <label class="block text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1">Title</label>
            <input v-model="form.title" type="text" class="input-field w-full text-sm" placeholder="Weekly sync" />
          </div>
          <div>
            <label class="block text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1">Agenda</label>
            <textarea v-model="form.agenda" rows="3" class="input-field w-full text-sm resize-none" placeholder="What will be discussed?"></textarea>
          </div>
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="block text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1">When</label>
              <input v-model="form.scheduled_at" type="datetime-local" class="input-field w-full text-xs" />
            </div>
            <div>
              <label class="block text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1">Minutes</label>
              <input v-model.number="form.duration_minutes" type="number" min="5" max="1440" step="5" class="input-field w-full text-xs" />
            </div>
          </div>

          <!-- Invitees -->
          <div>
            <label class="block text-[10px] font-black uppercase tracking-widest text-gray-400 mb-1">Invitees</label>
            <div class="flex items-center gap-2 px-2.5 py-1.5 rounded-xl border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800">
              <IconMagnifyingGlass class="w-3.5 h-3.5 text-gray-400 shrink-0" />
              <input v-model="inviteSearch" @input="searchInvitees" type="text" placeholder="Search users..." class="flex-1 bg-transparent outline-none text-xs" />
              <IconAnimateSpin v-if="isSearchingInvitees" class="w-3.5 h-3.5 animate-spin text-gray-400" />
            </div>
            <div v-if="inviteResults.length" class="mt-1.5 rounded-xl border border-gray-200 dark:border-gray-800 divide-y divide-gray-100 dark:divide-gray-800 overflow-hidden">
              <button v-for="u in inviteResults" :key="u.id" @click="addInvitee(u)" class="w-full flex items-center gap-2 px-2.5 py-1.5 text-left hover:bg-gray-100 dark:hover:bg-gray-800">
                <UserAvatar :icon="u.icon" :username="u.username" size-class="w-6 h-6" />
                <span class="text-xs truncate flex-1">{{ u.username }}</span>
                <IconPlus class="w-3.5 h-3.5 text-blue-500" />
              </button>
            </div>
            <div v-if="selectedInvitees.length" class="flex flex-wrap gap-1.5 mt-2">
              <span v-for="u in selectedInvitees" :key="u.id" class="flex items-center gap-1 pl-1 pr-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 text-[11px] font-bold">
                <UserAvatar :icon="u.icon" :username="u.username" size-class="w-4 h-4" />
                {{ u.username }}
                <button @click="removeInvitee(u)" class="ml-0.5 text-blue-400 hover:text-red-500"><IconXMark class="w-3 h-3" /></button>
              </span>
            </div>
          </div>

          <button @click="saveMeeting" :disabled="isSaving || !form.title.trim()" class="btn btn-primary w-full flex items-center justify-center gap-2 text-sm">
            <IconAnimateSpin v-if="isSaving" class="w-4 h-4 animate-spin" />
            <span>{{ hasMeeting ? 'Update meeting' : 'Schedule meeting' }}</span>
          </button>
        </section>

        <!-- Lifecycle controls -->
        <section v-if="hasMeeting" class="flex flex-wrap gap-2">
          <button v-if="statusKey !== 'in_progress' && statusKey !== 'completed'" @click="setStatus('in_progress')" class="btn btn-secondary btn-xs flex-1">Start</button>
          <button v-if="statusKey !== 'completed'" @click="setStatus('completed')" class="btn btn-secondary btn-xs flex-1">Complete</button>
          <button v-if="statusKey !== 'cancelled'" @click="setStatus('cancelled')" class="btn btn-danger-outline btn-xs flex-1">Cancel</button>
        </section>

        <!-- Auto-built minutes -->
        <section class="space-y-2 border-t border-gray-200 dark:border-gray-800 pt-4">
          <div class="flex items-center justify-between">
            <h4 class="text-[10px] font-black uppercase tracking-widest text-gray-400">Meeting Minutes</h4>
            <span v-if="meeting?.minutes_generated_at" class="text-[10px] text-gray-400 font-mono">{{ formatDate(meeting.minutes_generated_at) }}</span>
          </div>

          <button @click="autoBuildMinutes" :disabled="isBuilding" class="btn btn-primary w-full flex items-center justify-center gap-2 text-sm">
            <IconAnimateSpin v-if="isBuilding" class="w-4 h-4 animate-spin" />
            <span>{{ isBuilding ? 'LoLLMs is writing the minutes...' : 'Auto-build minutes with LoLLMs' }}</span>
          </button>

          <div v-if="isLoadingMinutes" class="text-center py-4 text-xs text-gray-400"><IconAnimateSpin class="w-4 h-4 animate-spin mx-auto" /></div>
          <div v-else-if="activeMinutes" class="space-y-2">
            <div class="flex items-center gap-2">
              <button @click="copyMinutes" class="btn btn-secondary btn-xs flex-1">Copy</button>
              <button @click="downloadMinutes" class="btn btn-secondary btn-xs flex items-center gap-1 flex-1"><IconArrowDownTray class="w-3 h-3" /> Download</button>
            </div>
            <div class="p-3 rounded-xl border border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-900/40 max-h-[50vh] overflow-y-auto custom-scrollbar">
              <MessageContentRenderer :content="activeMinutes.content || activeMinutes.minutes_markdown || ''" />
            </div>
            <div v-if="minutesList.length > 1" class="flex flex-wrap gap-1.5">
              <button v-for="(m, i) in minutesList" :key="m.id || i" @click="activeMinutes = m" class="px-2 py-0.5 rounded-full text-[10px] font-bold border" :class="activeMinutes === m ? 'bg-primary/10 text-primary border-primary/40' : 'border-gray-200 dark:border-gray-700 text-gray-500'">#{{ minutesList.length - i }}</button>
            </div>
          </div>
          <p v-else class="text-xs text-gray-400 italic text-center py-3">No minutes yet. Auto-build them from the conversation.</p>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
@reference "tailwindcss";
.custom-scrollbar::-webkit-scrollbar { width: 4px; height: 4px; }
.custom-scrollbar::-webkit-scrollbar-thumb { @apply bg-gray-300 dark:bg-gray-700 rounded-full; }
</style>

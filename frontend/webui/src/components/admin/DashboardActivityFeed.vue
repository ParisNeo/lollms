
<template>
  <section class="feed-card">
    <header class="feed-head">
      <h3 class="feed-title"><IconClock class="w-4 h-4" /> Recent activity</h3>
      <button class="mini-btn" type="button" @click="reload" :disabled="loading">
        <IconArrowPath class="w-3.5 h-3.5" :class="{ spin: loading }" />
      </button>
    </header>

    <div v-if="loading && !items.length" class="feed-state">Loading activity…</div>
    <div v-else-if="!items.length" class="feed-state">No recent activity to show.</div>
    <ul v-else class="feed-list">
      <li v-for="item in items" :key="item.key" class="feed-row">
        <span class="feed-dot" :class="'tone-' + item.tone"></span>
        <div class="feed-body">
          <span class="feed-text">{{ item.text }}</span>
          <span class="feed-meta">{{ item.meta }}</span>
        </div>
        <span class="feed-time">{{ formatRelative(item.timestamp) }}</span>
      </li>
    </ul>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import apiClient from '../../services/api';
import IconClock from '../../assets/icons/IconClock.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';

const props = defineProps({
  // Pending users supplied by the parent so we do not refetch them.
  pendingUsers: { type: Array, default: () => [] },
  openAlerts: { type: Array, default: () => [] },
});

const taskLogs = ref([]);
const loading = ref(false);

async function reload() {
  loading.value = true;
  try {
    const { data } = await apiClient.get('/api/admin/system/logs', { params: { limit: 20 } });
    taskLogs.value = Array.isArray(data) ? data : [];
  } catch (e) {
    taskLogs.value = [];
  } finally {
    loading.value = false;
  }
}

// Merge three sources into one chronological feed:
//  - newly registered accounts awaiting approval
//  - open operational alerts
//  - background task log entries
// Each entry keeps a stable key (source + identity) so Vue does not thrash.
const items = computed(() => {
  const out = [];

  for (const u of props.pendingUsers || []) {
    out.push({
      key: `user-${u.id}`,
      tone: 'amber',
      text: `New account pending approval: ${u.username || 'user'}`,
      meta: u.email || 'no email',
      timestamp: u.created_at,
    });
  }

  for (const a of props.openAlerts || []) {
    const sev = (a.severity || 'info').toLowerCase();
    out.push({
      key: `alert-${a.id}`,
      tone: sev === 'critical' ? 'rose' : sev === 'warning' ? 'amber' : 'blue',
      text: `[${sev.toUpperCase()}] ${a.title || 'Alert'}`,
      meta: a.message || '',
      timestamp: a.last_seen_at || a.created_at,
    });
  }

  for (const [i, log] of (taskLogs.value || []).entries()) {
    const level = (log.level || 'INFO').toUpperCase();
    out.push({
      key: `log-${log.task_id || 'task'}-${log.timestamp || i}-${i}`,
      tone: (level === 'ERROR' || level === 'CRITICAL') ? 'rose' : (level === 'WARNING' || level === 'WARN') ? 'amber' : 'slate',
      text: log.message || '',
      meta: log.task_name || 'task',
      timestamp: log.timestamp,
    });
  }

  return out
    .filter((it) => it.timestamp)
    .sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp))
    .slice(0, 25);
});

function formatRelative(ts) {
  if (!ts) return '';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return '';
  const mins = Math.floor((Date.now() - d.getTime()) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

onMounted(reload);
</script>

<style scoped>
.feed-card { border: 1px solid var(--border-color, #e2e8f0); border-radius: 14px; background: var(--bg-secondary, #fff); overflow: hidden; display: flex; flex-direction: column; }
.feed-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 16px 20px; border-bottom: 1px solid var(--border-color, #f1f5f9); }
.feed-title { display: inline-flex; align-items: center; gap: 10px; min-width: 0; margin: 0; font-size: .88rem; font-weight: 700; color: var(--text-primary, #1e293b); }
.feed-title > svg {
  flex-shrink: 0;
  box-sizing: content-box;
  width: 15px; height: 15px;
  padding: 6px;
  border-radius: 8px;
  background: var(--bg-hover, #f1f5f9);
  color: var(--accent-color, #6366f1);
}
.feed-state { padding: 28px 16px; text-align: center; font-size: .82rem; color: var(--text-secondary, #64748b); }
.feed-list { list-style: none; margin: 0; padding: 0; max-height: 360px; overflow-y: auto; }
.feed-row { display: flex; align-items: flex-start; gap: 10px; padding: 10px 16px; border-bottom: 1px solid var(--border-color, #f8fafc); }
.feed-row:last-child { border-bottom: none; }
.feed-dot { width: 8px; height: 8px; border-radius: 50%; margin-top: 5px; flex-shrink: 0; }
.feed-dot.tone-rose { background: #ef4444; }
.feed-dot.tone-amber { background: #f59e0b; }
.feed-dot.tone-blue { background: #3b82f6; }
.feed-dot.tone-slate { background: #94a3b8; }
.feed-body { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1; }
.feed-text { font-size: .8rem; font-weight: 600; color: var(--text-primary, #334155); overflow-wrap: anywhere; }
.feed-meta { font-size: .7rem; color: var(--text-secondary, #94a3b8); }
.feed-time { font-size: .7rem; color: var(--text-secondary, #94a3b8); flex-shrink: 0; white-space: nowrap; }
.mini-btn { display: inline-flex; align-items: center; padding: 5px 8px; border-radius: 7px; border: 1px solid var(--border-color, #e2e8f0); background: transparent; color: var(--text-secondary, #64748b); cursor: pointer; }
.mini-btn:hover { background: var(--bg-hover, #f1f5f9); }
.mini-btn:disabled { opacity: .6; cursor: default; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>

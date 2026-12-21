
<template>
  <section class="api-card">
    <header class="api-head">
      <h3 class="api-title"><IconServer class="w-4 h-4" /> API usage</h3>
      <button class="mini-btn" type="button" @click="refresh" :disabled="loading">
        <IconArrowPath class="w-3.5 h-3.5" :class="{ spin: loading }" />
      </button>
    </header>

    <!-- Aggregate: WebUI vs API token split over the 30-day window -->
    <div class="api-totals">
      <div class="api-total">
        <span class="api-total-value">{{ formatCompact(apiTokens) }}</span>
        <span class="api-total-label">API tokens</span>
      </div>
      <div class="api-total">
        <span class="api-total-value">{{ formatCompact(webuiTokens) }}</span>
        <span class="api-total-label">WebUI tokens</span>
      </div>
      <div class="api-total">
        <span class="api-total-value">{{ formatCompact(totalTokens) }}</span>
        <span class="api-total-label">Total tokens</span>
      </div>
      <div class="api-total">
        <span class="api-total-value">{{ apiRatio }}%</span>
        <span class="api-total-label">API share</span>
      </div>
    </div>

    <!-- Per-interface usage (in-memory counters from /api/admin/services/dashboard) -->
    <div v-if="loading && !interfaces.length" class="api-state">Loading API usage…</div>
    <ul v-else-if="interfaces.length" class="api-list">
      <li v-for="svc in interfaces" :key="svc.key" class="api-row">
        <span class="api-svc">{{ svc.label }}</span>
        <span class="api-hits">{{ formatCompact(svc.total_hits) }} hits</span>
        <span class="api-users">{{ svc.user_count }} user{{ svc.user_count === 1 ? '' : 's' }}</span>
      </li>
    </ul>
    <div v-else class="api-state">No API interface usage recorded yet.</div>

    <p class="api-footnote">
      Per-key token attribution is not available in the metering schema; usage is reported per interface and as a global WebUI/API split.
    </p>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { storeToRefs } from 'pinia';
import { useAdminStore } from '../../stores/admin';
import IconServer from '../../assets/icons/IconServer.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';

const adminStore = useAdminStore();
const { globalGenerationStats, serviceStats, isLoadingServiceStats: loading } = storeToRefs(adminStore);

const SERVICE_LABELS = {
  openai: 'OpenAI-compatible API',
  ollama: 'Ollama API',
  lollms: 'LoLLMs API',
};

const apiTokens = computed(() => Number(globalGenerationStats.value?.source_breakdown?.api_tokens) || 0);
const webuiTokens = computed(() => Number(globalGenerationStats.value?.source_breakdown?.webui_tokens) || 0);
const totalTokens = computed(() => Number(globalGenerationStats.value?.total_tokens) || 0);
const apiRatio = computed(() => {
  const r = Number(globalGenerationStats.value?.source_breakdown?.api_ratio);
  return Number.isFinite(r) ? r.toFixed(1) : '0.0';
});

// `serviceStats.usage` is a map { service_name: { total_hits, user_count } }.
const interfaces = computed(() => {
  const usage = serviceStats.value?.usage;
  if (!usage || typeof usage !== 'object') return [];
  return Object.entries(usage)
    .map(([key, stats]) => ({
      key,
      label: SERVICE_LABELS[key] || key.replace(/_/g, ' '),
      total_hits: Number(stats?.total_hits) || 0,
      user_count: Number(stats?.user_count) || 0,
    }))
    .sort((a, b) => b.total_hits - a.total_hits);
});

function formatCompact(n) {
  const v = Number(n) || 0;
  if (v >= 1e9) return (v / 1e9).toFixed(1) + 'B';
  if (v >= 1e6) return (v / 1e6).toFixed(1) + 'M';
  if (v >= 1e3) return (v / 1e3).toFixed(1) + 'K';
  return String(v);
}

function refresh() {
  adminStore.fetchServiceDashboard();
  adminStore.fetchGlobalGenerationStats(true);
}

onMounted(() => {
  adminStore.fetchServiceDashboard();
});
</script>

<style scoped>
.api-card { border: 1px solid var(--border-color, #e2e8f0); border-radius: 14px; background: var(--bg-secondary, #fff); overflow: hidden; display: flex; flex-direction: column; }
.api-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 16px 20px; border-bottom: 1px solid var(--border-color, #f1f5f9); }
.api-title { display: inline-flex; align-items: center; gap: 10px; min-width: 0; margin: 0; font-size: .88rem; font-weight: 700; color: var(--text-primary, #1e293b); }
.api-title > svg {
  flex-shrink: 0;
  box-sizing: content-box;
  width: 15px; height: 15px;
  padding: 6px;
  border-radius: 8px;
  background: var(--bg-hover, #f1f5f9);
  color: var(--accent-color, #6366f1);
}
.api-totals { display: grid; grid-template-columns: repeat(auto-fit, minmax(100px, 1fr)); gap: 1px; background: var(--border-color, #f1f5f9); }
.api-total { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; background: var(--bg-secondary, #fff); }
.api-total-value { font-size: 1.15rem; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--text-primary, #1e293b); }
.api-total-label { font-size: .68rem; color: var(--text-secondary, #64748b); }
.api-state { padding: 22px 16px; text-align: center; font-size: .8rem; color: var(--text-secondary, #64748b); }
.api-list { list-style: none; margin: 0; padding: 6px 0; }
.api-row { display: flex; align-items: center; gap: 10px; padding: 8px 16px; font-size: .78rem; border-bottom: 1px solid var(--border-color, #f8fafc); }
.api-row:last-child { border-bottom: none; }
.api-svc { flex: 1; min-width: 0; font-weight: 600; color: var(--text-primary, #334155); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.api-hits { font-variant-numeric: tabular-nums; font-weight: 700; color: #2563eb; }
.api-users { font-variant-numeric: tabular-nums; color: var(--text-secondary, #64748b); }
.api-footnote { margin: 0; padding: 8px 16px 12px; font-size: .68rem; line-height: 1.4; color: var(--text-secondary, #94a3b8); }
.mini-btn { display: inline-flex; align-items: center; padding: 5px 8px; border-radius: 7px; border: 1px solid var(--border-color, #e2e8f0); background: transparent; color: var(--text-secondary, #64748b); cursor: pointer; }
.mini-btn:hover { background: var(--bg-hover, #f1f5f9); }
.mini-btn:disabled { opacity: .6; cursor: default; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>

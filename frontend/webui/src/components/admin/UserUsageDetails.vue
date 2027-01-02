
<script setup>
import { computed } from 'vue';

const props = defineProps({
  details: { type: Object, default: null },
  loading: { type: Boolean, default: false },
});

function formatCompact(n) {
  const v = Number(n) || 0;
  if (v >= 1e9) return (v / 1e9).toFixed(1) + 'B';
  if (v >= 1e6) return (v / 1e6).toFixed(1) + 'M';
  if (v >= 1e3) return (v / 1e3).toFixed(1) + 'K';
  return String(v);
}

function formatDate(ts) {
  if (!ts) return '—';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString([], { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

const maxSourceTokens = computed(() => {
  const arr = props.details?.by_source || [];
  return arr.reduce((m, r) => Math.max(m, Number(r.total_tokens) || 0), 0) || 1;
});

const maxModelTokens = computed(() => {
  const arr = props.details?.by_model || [];
  return arr.reduce((m, r) => Math.max(m, Number(r.total_tokens) || 0), 0) || 1;
});
</script>

<template>
  <div class="usage-details">
    <div v-if="loading" class="details-state">Loading detailed breakdown…</div>
    <div v-else-if="!details" class="details-state">Detailed breakdown unavailable.</div>
    <template v-else>
      <!-- Envelope -->
      <div class="envelope-row">
        <span class="env-item"><span class="env-label">First activity</span> {{ formatDate(details.first_activity) }}</span>
        <span class="env-item"><span class="env-label">Last activity</span> {{ formatDate(details.last_activity) }}</span>
        <span class="env-item"><span class="env-label">Models used</span> {{ details.distinct_models }}</span>
        <span class="env-item"><span class="env-label">Sources</span> {{ details.distinct_sources }}</span>
      </div>

      <div class="details-grid">
        <!-- By source -->
        <div class="detail-card">
          <h4 class="detail-title">By source</h4>
          <div v-if="!details.by_source?.length" class="detail-empty">No source data.</div>
          <div v-for="s in details.by_source" :key="s.source" class="bar-row">
            <div class="bar-head">
              <span class="bar-name">{{ s.label }}</span>
              <span class="bar-value">{{ formatCompact(s.total_tokens) }}</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill sky" :style="{ width: (s.total_tokens / maxSourceTokens * 100) + '%' }"></div>
            </div>
            <div class="bar-sub">{{ formatCompact(s.prompt_tokens) }} in · {{ formatCompact(s.completion_tokens) }} out · {{ formatCompact(s.calls) }} calls</div>
          </div>
        </div>

        <!-- By model -->
        <div class="detail-card">
          <h4 class="detail-title">Top models</h4>
          <div v-if="!details.by_model?.length" class="detail-empty">No model data.</div>
          <div v-for="m in details.by_model" :key="m.model_name" class="bar-row">
            <div class="bar-head">
              <span class="bar-name" :title="m.model_name">{{ m.model_name }}</span>
              <span class="bar-value">{{ formatCompact(m.total_tokens) }}</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill violet" :style="{ width: (m.total_tokens / maxModelTokens * 100) + '%' }"></div>
            </div>
            <div class="bar-sub">{{ formatCompact(m.calls) }} calls</div>
          </div>
        </div>
      </div>

      <!-- Recent generations -->
      <div class="detail-card recent-card">
        <h4 class="detail-title">Recent generations</h4>
        <div v-if="!details.recent?.length" class="detail-empty">No recent generations.</div>
        <table v-else class="recent-table">
          <thead>
            <tr>
              <th>When</th>
              <th>Model</th>
              <th>Source</th>
              <th class="num">Tokens</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(r, i) in details.recent" :key="i">
              <td>{{ formatDate(r.created_at) }}</td>
              <td class="mono">{{ r.model_name }}</td>
              <td class="mono">{{ r.source }}</td>
              <td class="num">{{ formatCompact(r.total_tokens) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
</template>

<style scoped>
.usage-details { display: flex; flex-direction: column; gap: 14px; }
.details-state { padding: 12px 0; font-size: 0.8rem; color: var(--text-secondary, #64748b); }

.envelope-row {
  display: flex; flex-wrap: wrap; gap: 18px;
  font-size: 0.76rem; color: var(--text-primary, #334155);
}
.env-item { white-space: nowrap; }
.env-label {
  font-size: 0.64rem; text-transform: uppercase; letter-spacing: 0.03em;
  color: #94a3b8; margin-right: 4px;
}

.details-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 14px;
}
.detail-card {
  border: 1px solid var(--border-color, #e2e8f0);
  border-radius: 10px;
  padding: 12px 14px;
  background: var(--bg-secondary, #fff);
}
.detail-title {
  font-size: 0.72rem; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.03em; color: var(--text-secondary, #64748b);
  margin: 0 0 10px 0;
}
.detail-empty { font-size: 0.78rem; color: var(--text-secondary, #94a3b8); }

.bar-row { margin-bottom: 10px; }
.bar-row:last-child { margin-bottom: 0; }
.bar-head { display: flex; justify-content: space-between; gap: 8px; font-size: 0.78rem; }
.bar-name { font-weight: 600; color: var(--text-primary, #334155); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bar-value { font-variant-numeric: tabular-nums; color: var(--text-secondary, #475569); }
.bar-track {
  height: 6px; border-radius: 999px; overflow: hidden; margin: 4px 0 3px;
  background: var(--bg-hover, #f1f5f9);
}
.bar-fill { height: 100%; border-radius: 999px; }
.bar-fill.sky { background: #38bdf8; }
.bar-fill.violet { background: #8b5cf6; }
.bar-sub { font-size: 0.68rem; color: #94a3b8; font-variant-numeric: tabular-nums; }

.recent-card { overflow-x: auto; }
.recent-table { width: 100%; border-collapse: collapse; font-size: 0.76rem; }
.recent-table th {
  text-align: left; padding: 6px 8px; font-size: 0.64rem; text-transform: uppercase;
  letter-spacing: 0.03em; color: #94a3b8; border-bottom: 1px solid var(--border-color, #e2e8f0);
}
.recent-table th.num, .recent-table td.num { text-align: right; }
.recent-table td { padding: 6px 8px; border-bottom: 1px solid var(--border-color, #f1f5f9); color: var(--text-primary, #334155); }
.recent-table tr:last-child td { border-bottom: none; }
.recent-table td.mono { font-family: ui-monospace, 'SF Mono', Consolas, monospace; font-size: 0.72rem; }
</style>

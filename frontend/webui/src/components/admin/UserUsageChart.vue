
<script setup>
/**
 * UserUsageChart
 * --------------
 * Dependency-free SVG area chart of a single user's token usage over time.
 * Rendered inside the Top Users accordion so expanding a row reveals that
 * user's trend without pulling in a full charting library.
 *
 * Input points come from `GET /api/admin/top-users/{id}/timeline`:
 *   [{ bucket, prompt_tokens, completion_tokens, total_tokens, calls }, ...]
 *
 * The plotted series follows `metric`:
 *   - input_tokens   -> prompt_tokens
 *   - output_tokens  -> completion_tokens
 *   - calls          -> calls
 *   - total_tokens (default) -> total_tokens
 */
import { computed, ref } from 'vue';

const props = defineProps({
  points: { type: Array, required: true },
  metric: { type: String, default: 'total_tokens' },
});

const FIELD_BY_METRIC = {
  input_tokens: 'prompt_tokens',
  output_tokens: 'completion_tokens',
  calls: 'calls',
  total_tokens: 'total_tokens',
};

const field = computed(() => FIELD_BY_METRIC[props.metric] || 'total_tokens');

const series = computed(() =>
  (props.points || []).map((p) => ({
    bucket: p.bucket,
    value: Number(p[field.value]) || 0,
  }))
);

const maxValue = computed(() => {
  let m = 0;
  for (const p of series.value) if (p.value > m) m = p.value;
  return m || 1;
});

const totalValue = computed(() => series.value.reduce((acc, p) => acc + p.value, 0));

// SVG geometry (fixed viewBox; the SVG scales responsively via CSS width).
const W = 640;
const H = 120;
const PAD_X = 6;
const PAD_TOP = 8;
const PAD_BOTTOM = 18;

const innerW = W - PAD_X * 2;
const innerH = H - PAD_TOP - PAD_BOTTOM;

function xAt(i) {
  const n = series.value.length;
  if (n <= 1) return PAD_X + innerW / 2;
  return PAD_X + (i / (n - 1)) * innerW;
}
function yAt(value) {
  const ratio = value / maxValue.value;
  return PAD_TOP + (1 - ratio) * innerH;
}

const linePath = computed(() => {
  const pts = series.value;
  if (pts.length === 0) return '';
  return pts
    .map((p, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(2)} ${yAt(p.value).toFixed(2)}`)
    .join(' ');
});

const areaPath = computed(() => {
  const pts = series.value;
  if (pts.length === 0) return '';
  const bottom = H - PAD_BOTTOM;
  const line = pts.map((p, i) => `L ${xAt(i).toFixed(2)} ${yAt(p.value).toFixed(2)}`).join(' ');
  return `M ${xAt(0).toFixed(2)} ${bottom} ${line} L ${xAt(pts.length - 1).toFixed(2)} ${bottom} Z`;
});

const zeroY = computed(() => H - PAD_BOTTOM);

const hoverIndex = ref(-1);
const hoverPoint = computed(() => {
  const idx = hoverIndex.value;
  if (idx < 0 || idx >= series.value.length) return null;
  const p = series.value[idx];
  return { ...p, x: xAt(idx), y: yAt(p.value) };
});

function onMove(event) {
  const rect = event.currentTarget.getBoundingClientRect();
  const relX = event.clientX - rect.left;
  const ratio = rect.width > 0 ? relX / rect.width : 0;
  const n = series.value.length;
  if (n <= 1) {
    hoverIndex.value = 0;
    return;
  }
  const innerRatio = (ratio * W - PAD_X) / innerW;
  const idx = Math.round(innerRatio * (n - 1));
  hoverIndex.value = Math.min(n - 1, Math.max(0, idx));
}
function onLeave() {
  hoverIndex.value = -1;
}

function formatNumber(n) {
  return (Number(n) || 0).toLocaleString();
}
function formatCompact(n) {
  const v = Number(n) || 0;
  if (v >= 1e9) return (v / 1e9).toFixed(1) + 'B';
  if (v >= 1e6) return (v / 1e6).toFixed(1) + 'M';
  if (v >= 1e3) return (v / 1e3).toFixed(1) + 'K';
  return String(v);
}

// Hourly bucket "YYYY-MM-DD HH:00" -> "HH:00"; daily "YYYY-MM-DD" -> "MM-DD".
function bucketLabel(bucket) {
  if (!bucket) return '';
  if (String(bucket).includes(':')) return String(bucket).slice(11);
  return String(bucket).slice(5);
}

const firstLabel = computed(() => (series.value[0] ? bucketLabel(series.value[0].bucket) : ''));
const lastLabel = computed(() =>
  series.value.length ? bucketLabel(series.value[series.value.length - 1].bucket) : ''
);

const metricLabel = computed(() => {
  switch (props.metric) {
    case 'input_tokens': return 'Input tokens';
    case 'output_tokens': return 'Output tokens';
    case 'calls': return 'Calls';
    default: return 'Total tokens';
  }
});
</script>

<template>
  <div class="usage-chart">
    <div class="usage-chart-head">
      <span class="usage-chart-metric">{{ metricLabel }}</span>
      <span class="usage-chart-total">Σ {{ formatNumber(totalValue) }}</span>
    </div>

    <div class="usage-chart-canvas">
      <svg
        :viewBox="`0 0 ${W} ${H}`"
        preserveAspectRatio="none"
        class="usage-svg"
        @mousemove="onMove"
        @mouseleave="onLeave"
      >
        <defs>
          <linearGradient id="usageFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#6366f1" stop-opacity="0.28" />
            <stop offset="100%" stop-color="#6366f1" stop-opacity="0.02" />
          </linearGradient>
        </defs>

        <line :x1="PAD_X" :y1="zeroY" :x2="W - PAD_X" :y2="zeroY" class="usage-baseline" />

        <path :d="areaPath" fill="url(#usageFill)" />
        <path :d="linePath" class="usage-line" />

        <g v-if="hoverPoint">
          <line :x1="hoverPoint.x" :y1="PAD_TOP" :x2="hoverPoint.x" :y2="zeroY" class="usage-hoverline" />
          <circle :cx="hoverPoint.x" :cy="hoverPoint.y" r="3.5" class="usage-hoverdot" />
        </g>
      </svg>

      <div
        v-if="hoverPoint"
        class="usage-tooltip"
        :style="{ left: (hoverPoint.x / W) * 100 + '%' }"
      >
        <div class="usage-tt-bucket">{{ hoverPoint.bucket }}</div>
        <div class="usage-tt-value">{{ formatNumber(hoverPoint.value) }}</div>
      </div>
    </div>

    <div class="usage-chart-axis">
      <span>{{ firstLabel }}</span>
      <span class="usage-max">max {{ formatCompact(maxValue) }}</span>
      <span>{{ lastLabel }}</span>
    </div>
  </div>
</template>

<style scoped>
.usage-chart {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 4px 2px 2px;
}
.usage-chart-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  font-size: 0.74rem;
}
.usage-chart-metric {
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: var(--text-secondary, #64748b);
}
.usage-chart-total {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-weight: 700;
  color: #6366f1;
}
.usage-chart-canvas {
  position: relative;
  width: 100%;
}
.usage-svg {
  display: block;
  width: 100%;
  height: 120px;
  cursor: crosshair;
}
.usage-baseline {
  stroke: var(--border-color, #e2e8f0);
  stroke-width: 1;
  vector-effect: non-scaling-stroke;
}
.usage-line {
  fill: none;
  stroke: #6366f1;
  stroke-width: 2;
  stroke-linejoin: round;
  stroke-linecap: round;
  vector-effect: non-scaling-stroke;
}
.usage-hoverline {
  stroke: #94a3b8;
  stroke-width: 1;
  stroke-dasharray: 3 2;
  vector-effect: non-scaling-stroke;
}
.usage-hoverdot {
  fill: #6366f1;
  stroke: #fff;
  stroke-width: 1.5;
  vector-effect: non-scaling-stroke;
}
.usage-tooltip {
  position: absolute;
  top: -4px;
  transform: translate(-50%, -100%);
  background: rgba(17, 24, 39, 0.94);
  color: #f3f4f6;
  border-radius: 7px;
  padding: 4px 8px;
  font-size: 0.68rem;
  line-height: 1.3;
  white-space: nowrap;
  pointer-events: none;
  z-index: 2;
}
.usage-tt-bucket {
  opacity: 0.7;
  font-family: ui-monospace, monospace;
}
.usage-tt-value {
  font-weight: 800;
}
.usage-chart-axis {
  display: flex;
  justify-content: space-between;
  font-size: 0.66rem;
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  color: var(--text-secondary, #94a3b8);
}
.usage-max {
  opacity: 0.7;
}
</style>

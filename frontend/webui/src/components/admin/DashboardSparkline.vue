
<template>
  <svg
    class="sparkline"
    :viewBox="`0 0 ${W} ${H}`"
    preserveAspectRatio="none"
    role="img"
    :aria-label="ariaLabel"
  >
    <defs>
      <linearGradient :id="gradId" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" :stop-color="color" stop-opacity="0.35" />
        <stop offset="100%" :stop-color="color" stop-opacity="0" />
      </linearGradient>
    </defs>
    <template v-if="hasData">
      <polygon :points="areaPoints" :fill="`url(#${gradId})`" />
      <polyline :points="linePoints" fill="none" :stroke="color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke" />
      <circle :cx="lastPoint.x" :cy="lastPoint.y" r="3" :fill="color" />
    </template>
    <line v-else x1="0" :y1="H / 2" :x2="W" :y2="H / 2" stroke="var(--border-color, #e2e8f0)" stroke-dasharray="4 4" stroke-width="1" />
  </svg>
</template>

<script setup>
import { computed } from 'vue';

const props = defineProps({
  values: { type: Array, default: () => [] },
  color: { type: String, default: '#6366f1' },
  label: { type: String, default: '' },
});

const W = 100;
const H = 32;

const gradId = `spark-grad-${Math.random().toString(36).slice(2, 8)}`;
const ariaLabel = computed(() => props.label || 'Trend sparkline');

// Numbers only — anything non-finite is treated as 0 so the line never breaks.
const numeric = computed(() =>
  props.values.map((v) => (Number.isFinite(Number(v)) ? Number(v) : 0))
);
const hasData = computed(() => numeric.value.length > 0);

const bounds = computed(() => {
  const arr = numeric.value;
  if (!arr.length) return { min: 0, max: 1 };
  const min = Math.min(...arr);
  const max = Math.max(...arr);
  return { min, max: max === min ? (min === 0 ? 1 : min + 1) : max };
});

const coords = computed(() => {
  const arr = numeric.value;
  const n = arr.length;
  const { min, max } = bounds.value;
  const pad = 3;
  const span = max - min;
  return arr.map((v, i) => ({
    x: n === 1 ? W / 2 : (i / (n - 1)) * W,
    y: H - pad - ((v - min) / span) * (H - pad * 2),
  }));
});

const linePoints = computed(() => coords.value.map((p) => `${p.x},${p.y}`).join(' '));
const areaPoints = computed(() => {
  const pts = coords.value;
  if (!pts.length) return '';
  return `${pts[0].x},${H} ${linePoints.value} ${pts[pts.length - 1].x},${H}`;
});
const lastPoint = computed(() => {
  const pts = coords.value;
  return pts.length ? pts[pts.length - 1] : { x: W / 2, y: H / 2 };
});
</script>

<style scoped>
.sparkline {
  display: block;
  width: 100%;
  height: 42px;
  overflow: visible;
}
</style>

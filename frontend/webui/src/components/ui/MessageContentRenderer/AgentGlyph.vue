
<script setup>
/**
 * AgentGlyph
 * ----------
 * One animated inline SVG that gives each collapsible its own signature:
 *   • think      → purple orbiting "thought" ring (running only)
 *   • brain      → static purple brain, used once the thought block is CLOSED
 *   • tool-run   → blue rotating gear + orbiting spark
 *   • tool-ok    → green ring that draws in + check stroke animation
 *   • tool-fail  → red ring + cross draw
 * Pure SVG + CSS animations (no JS timers), honours prefers-reduced-motion.
 */
import { computed } from 'vue';

const props = defineProps({
  kind: {
    type: String,
    default: 'tool-run',
    validator: (v) => ['think', 'brain', 'tool-run', 'tool-ok', 'tool-fail'].includes(v),
  },
  size: { type: Number, default: 16 },
});

const COLORS = {
  'think': '#a855f7',
  'brain': '#a855f7',
  'tool-run': '#3b82f6',
  'tool-ok': '#10b981',
  'tool-fail': '#ef4444',
};

const color = computed(() => COLORS[props.kind] || COLORS['tool-run']);
const dims = computed(() => ({ width: `${props.size}px`, height: `${props.size}px` }));
</script>

<template>
  <!-- THINK (running): orbiting thought ring + breathing core -->
  <svg
    v-if="kind === 'think'"
    class="agent-glyph" :class="`glyph-${kind}`" :style="{ ...dims, color }"
    viewBox="0 0 24 24" fill="none" aria-hidden="true"
  >
    <circle class="g-orbit-track" cx="12" cy="12" r="8.5" stroke="currentColor" stroke-opacity="0.22" stroke-width="1.6" stroke-dasharray="2.4 2.6" />
    <circle class="g-orbit" cx="12" cy="12" r="8.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-dasharray="16 40" />
    <circle class="g-core" cx="12" cy="12" r="3.4" fill="currentColor" fill-opacity="0.18" stroke="currentColor" stroke-width="1.5" />
    <circle class="g-core-dot" cx="12" cy="12" r="1.2" fill="currentColor" />
  </svg>

  <!-- BRAIN (thought closed): static, no motion -->
  <svg
    v-else-if="kind === 'brain'"
    class="agent-glyph" :class="`glyph-${kind}`" :style="{ ...dims, color }"
    viewBox="0 0 24 24" fill="none" aria-hidden="true"
  >
    <path
      d="M12 4.4c-1.5-1.1-4.4-.9-5.2 1.6-2 .3-2.9 2.3-2.4 4.1-1.3 1.2-1.3 3.5.2 4.7-.2 2 1.4 3.6 3.4 3.6.9 1.5 3.1 1.9 4.4.9V4.4Z"
      fill="currentColor" fill-opacity="0.14" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"
    />
    <path
      d="M12 4.4c1.5-1.1 4.4-.9 5.2 1.6 2 .3 2.9 2.3 2.4 4.1 1.3 1.2 1.3 3.5-.2 4.7.2 2-1.4 3.6-3.4 3.6-.9 1.5-3.1 1.9-4.4.9V4.4Z"
      fill="currentColor" fill-opacity="0.14" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"
    />
    <path d="M12 4.6v14.6" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" opacity="0.85" />
    <path
      d="M8.6 8.4c.8.5 1.5.5 2.2 0M7.9 12.2c.9.6 1.8.6 2.7 0M8.8 15.8c.7.5 1.4.5 2 0M15.4 8.4c-.8.5-1.5.5-2.2 0M16.1 12.2c-.9.6-1.8.6-2.7 0M15.2 15.8c-.7.5-1.4.5-2 0"
      stroke="currentColor" stroke-width="1.15" stroke-linecap="round" opacity="0.55"
    />
  </svg>

  <!-- TOOL RUNNING: rotating gear + orbiting spark -->
  <svg
    v-else-if="kind === 'tool-run'"
    class="agent-glyph" :class="`glyph-${kind}`" :style="{ ...dims, color }"
    viewBox="0 0 24 24" fill="none" aria-hidden="true"
  >
    <g class="g-gear">
      <path d="M12 6.6a5.4 5.4 0 1 0 0 10.8 5.4 5.4 0 0 0 0-10.8Zm0 3.1a2.3 2.3 0 1 1 0 4.6 2.3 2.3 0 0 1 0-4.6Z" fill="currentColor" fill-opacity="0.9" />
      <path d="M11.1 3.2h1.8l.3 2.1 1.7.7 1.7-1.3 1.3 1.3-1.3 1.7.7 1.7 2.1.3v1.8l-2.1.3-.7 1.7 1.3 1.7-1.3 1.3-1.7-1.3-1.7.7-.3 2.1h-1.8l-.3-2.1-1.7-.7-1.7 1.3-1.3-1.3 1.3-1.7-.7-1.7-2.1-.3v-1.8l2.1-.3.7-1.7L5.4 8.7 6.7 7.4 8.4 8.7l1.7-.7.3-2.1Z" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round" opacity="0.55" />
    </g>
    <path class="g-spark" d="M19.4 4.2l.55 1.45L21.4 6.2l-1.45.55L19.4 8.2l-.55-1.45L17.4 6.2l1.45-.55.55-1.45Z" fill="currentColor" />
  </svg>

  <!-- TOOL SUCCESS: ring draws in + check -->
  <svg
    v-else-if="kind === 'tool-ok'"
    class="agent-glyph" :class="`glyph-${kind}`" :style="{ ...dims, color }"
    viewBox="0 0 24 24" fill="none" aria-hidden="true"
  >
    <circle class="g-ring" cx="12" cy="12" r="8.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
    <path class="g-check" d="M7.6 12.4l3.1 3.1 6.1-6.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
  </svg>

  <!-- TOOL FAILURE: ring + cross -->
  <svg
    v-else
    class="agent-glyph" :class="`glyph-${kind}`" :style="{ ...dims, color }"
    viewBox="0 0 24 24" fill="none" aria-hidden="true"
  >
    <circle class="g-ring" cx="12" cy="12" r="8.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
    <path class="g-x1" d="M8.6 8.6l6.8 6.8" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
    <path class="g-x2" d="M15.4 8.6l-6.8 6.8" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
  </svg>
</template>

<style scoped>
.agent-glyph { display: inline-block; flex-shrink: 0; overflow: visible; }

/* Think: rotating dashed orbit + breathing core (RUNNING ONLY) */
.glyph-think .g-orbit { transform-origin: 12px 12px; animation: ag-spin 3.2s linear infinite; }
.glyph-think .g-core { transform-origin: 12px 12px; animation: ag-breathe 1.9s ease-in-out infinite; }
.glyph-think .g-core-dot { transform-origin: 12px 12px; animation: ag-breathe 1.9s ease-in-out infinite reverse; }

/* Brain: deliberately static — the thought is finished */

/* Tool running: gear rotation + spark twinkle */
.glyph-tool-run .g-gear { transform-origin: 12px 12px; animation: ag-spin 2.4s linear infinite; }
.glyph-tool-run .g-spark { transform-origin: 19.4px 6.2px; animation: ag-twinkle 1.3s ease-in-out infinite; }

/* Success: ring + check draw-in, then hold */
.glyph-tool-ok .g-ring { stroke-dasharray: 54; stroke-dashoffset: 54; animation: ag-draw 0.5s ease-out forwards; }
.glyph-tool-ok .g-check { stroke-dasharray: 16; stroke-dashoffset: 16; animation: ag-draw 0.3s ease-out 0.25s forwards; }

/* Failure: ring + cross draw-in, then hold */
.glyph-tool-fail .g-ring { stroke-dasharray: 54; stroke-dashoffset: 54; animation: ag-draw 0.5s ease-out forwards; }
.glyph-tool-fail .g-x1 { stroke-dasharray: 10; stroke-dashoffset: 10; animation: ag-draw 0.2s ease-out 0.25s forwards; }
.glyph-tool-fail .g-x2 { stroke-dasharray: 10; stroke-dashoffset: 10; animation: ag-draw 0.2s ease-out 0.35s forwards; }

@keyframes ag-spin { to { transform: rotate(360deg); } }
@keyframes ag-breathe { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.45; transform: scale(0.82); } }
@keyframes ag-twinkle { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.2; transform: scale(0.6); } }
@keyframes ag-draw { to { stroke-dashoffset: 0; } }

@media (prefers-reduced-motion: reduce) {
  .agent-glyph * { animation: none !important; }
  .glyph-tool-ok .g-ring, .glyph-tool-ok .g-check,
  .glyph-tool-fail .g-ring, .glyph-tool-fail .g-x1, .glyph-tool-fail .g-x2 { stroke-dashoffset: 0; }
}
</style>

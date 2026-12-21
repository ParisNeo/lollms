
<script setup>
/**
 * ArtefactOpGlyph
 * ---------------
 * Animated SVG glyph that makes the *kind* of artefact write unmistakable at a
 * glance in the execution timeline / activity chip:
 *   • rewrite — a page is redrawn from scratch: an outline is traced, a scan
 *               beam sweeps the page and its text lines re-ink themselves.
 *   • patch   — a surgical edit: a dashed seam pulses and two lines stitch
 *               together, with a wrench tick flashing on the seam.
 *   • build   — generic artefact writing (no operation info): page + caret.
 *
 * Purely presentational; respects `animated=false` (static, e.g. when the
 * operation already finished) and inherits `currentColor`.
 */
const props = defineProps({
  kind: { type: String, default: 'build' }, // 'rewrite' | 'patch' | 'build'
  animated: { type: Boolean, default: true },
  size: { type: String, default: '1.5rem' },
});
</script>

<template>
  <span
    class="artefact-op-glyph"
    :class="[`glyph-${kind}`, { 'is-animated': animated }]"
    :style="{ width: size, height: size }"
    aria-hidden="true"
  >
    <svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.6"
         stroke-linecap="round" stroke-linejoin="round">
      <!-- Page frame (shared) -->
      <path class="page-outline" d="M7 4.5h11l5 5v18H7z" />
      <path class="page-fold" d="M18 4.5v5h5" />

      <!-- REWRITE: scan beam + freshly inked lines -->
      <g v-if="kind === 'rewrite'" class="rewrite-art">
        <rect class="scan-beam" x="6.5" y="0" width="17" height="3.2" rx="1.2" />
        <path class="ink-line l1" d="M10 14h9" />
        <path class="ink-line l2" d="M10 18h11" />
        <path class="ink-line l3" d="M10 22h7" />
      </g>

      <!-- PATCH: stitched seam + replacement lines -->
      <g v-else-if="kind === 'patch'" class="patch-art">
        <path class="patch-target" d="M10 16h11" />
        <path class="patch-new" d="M10 16h11" />
        <path class="stitch s1" d="M12.5 13.5v5" />
        <path class="stitch s2" d="M16 13.5v5" />
        <path class="stitch s3" d="M19.5 13.5v5" />
        <path class="patch-ctx" d="M10 11h8" />
        <path class="patch-ctx" d="M10 21.5h9" />
      </g>

      <!-- BUILD: caret typing lines -->
      <g v-else class="build-art">
        <path class="ink-line l1" d="M10 13h9" />
        <path class="ink-line l2" d="M10 17h11" />
        <path class="ink-line l3" d="M10 21h6" />
        <path class="caret" d="M17.5 20.5v4" />
      </g>
    </svg>
  </span>
</template>

<style scoped>
.artefact-op-glyph {
  display: inline-flex;
  flex-shrink: 0;
}
.artefact-op-glyph svg {
  width: 100%;
  height: 100%;
  overflow: visible;
}

/* ── REWRITE ─────────────────────────────────────────────────────────── */
.glyph-rewrite .scan-beam {
  fill: currentColor;
  opacity: 0;
  filter: drop-shadow(0 0 3px currentColor);
}
.glyph-rewrite .ink-line {
  opacity: 0.25;
  stroke-dasharray: 14;
  stroke-dashoffset: 14;
}
.is-animated.glyph-rewrite .scan-beam { animation: aop-scan 1.5s ease-in-out infinite; }
.is-animated.glyph-rewrite .ink-line    { animation: aop-ink 1.5s ease-in-out infinite; }
.is-animated.glyph-rewrite .l2 { animation-delay: 0.18s; }
.is-animated.glyph-rewrite .l3 { animation-delay: 0.36s; }

@keyframes aop-scan {
  0%   { transform: translateY(8px);  opacity: 0; }
  12%  { opacity: 0.85; }
  85%  { opacity: 0.85; }
  100% { transform: translateY(26px); opacity: 0; }
}
@keyframes aop-ink {
  0%, 10%   { opacity: 0.2; stroke-dashoffset: 14; }
  70%, 100% { opacity: 0.95; stroke-dashoffset: 0; }
}

/* ── PATCH ───────────────────────────────────────────────────────────── */
.glyph-patch .patch-target {
  stroke-dasharray: 3 2.5;
  opacity: 0.55;
}
.glyph-patch .patch-new {
  stroke-width: 2.4;
  stroke-dasharray: 12;
  stroke-dashoffset: 12;
}
.glyph-patch .stitch {
  opacity: 0.35;
  transform-origin: center;
}
.is-animated.glyph-patch .patch-new  { animation: aop-stitch 1.4s ease-in-out infinite; }
.is-animated.glyph-patch .patch-target { animation: aop-flash 1.4s ease-in-out infinite; }
.is-animated.glyph-patch .s1 { animation: aop-tick 1.4s ease-in-out infinite; }
.is-animated.glyph-patch .s2 { animation: aop-tick 1.4s ease-in-out 0.12s infinite; }
.is-animated.glyph-patch .s3 { animation: aop-tick 1.4s ease-in-out 0.24s infinite; }

@keyframes aop-stitch {
  0%        { stroke-dashoffset: 12; opacity: 0.2; }
  55%, 100% { stroke-dashoffset: 0;  opacity: 1; }
}
@keyframes aop-flash {
  0%, 100% { opacity: 0.25; }
  50%      { opacity: 0.85; }
}
@keyframes aop-tick {
  0%, 45%, 100% { opacity: 0.25; }
  55%, 75%      { opacity: 1; }
}

/* ── BUILD ───────────────────────────────────────────────────────────── */
.glyph-build .ink-line { opacity: 0.3; stroke-dasharray: 14; stroke-dashoffset: 14; }
.glyph-build .caret { opacity: 0.15; stroke-width: 2.2; }
.is-animated.glyph-build .ink-line { animation: aop-ink 1.6s ease-in-out infinite; }
.is-animated.glyph-build .l2 { animation-delay: 0.2s; }
.is-animated.glyph-build .l3 { animation-delay: 0.4s; }
.is-animated.glyph-build .caret { animation: aop-blink 1s steps(2, start) infinite; }

@keyframes aop-blink {
  0%, 49%  { opacity: 1; }
  50%, 100% { opacity: 0.1; }
}

@media (prefers-reduced-motion: reduce) {
  .artefact-op-glyph.is-animated * { animation: none !important; }
}
</style>

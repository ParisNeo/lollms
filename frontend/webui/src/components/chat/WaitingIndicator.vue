
<script setup>
/**
 * WaitingIndicator
 * -----------------
 * Displayed while an assistant message is streaming but no answer text has
 * painted yet — the pre-first-token ("TTFT") gap that otherwise feels broken.
 *
 * Design:
 *   • A thin progress bar. When the backend narrates real warm-up stages
 *     (lollms_client MSG_TYPE_WARMUP: memory → rag → web_search → context →
 *     tools → prompt → compression → model → first_token) the fill follows
 *     the stage order (determinate). Without narration it falls back to a
 *     sqrt curve over elapsed time (fast early feedback, slowing toward
 *     `maxPercent` so it never falsely looks complete).
 *   • Colour interpolates continuously GREEN → AMBER → RED over `redAfter`
 *     seconds so the user perceives the wait getting "heavier" over time
 *     (only while there is no real stage progress to show).
 *   • A rotating set of short reassuring messages (or the parent-supplied
 *     `detail`) so the wait feels alive.
 *   • Updates at ~10 Hz (100 ms) with CSS transitions to keep the fill silky.
 *
 * All timers are cleaned up on unmount; the component is purely presentational.
 */
import { ref, computed, onMounted, onUnmounted } from 'vue';

const props = defineProps({
  // Optional explicit status line (from the generation stream). Overrides the
  // rotating waiting messages while non-empty.
  detail: { type: String, default: '' },
  // Structured phase of the running agent: 'thought' | 'tool' | 'search' |
  // 'code' | 'step' | 'build' | 'rewrite' | 'patch' | 'warmup' | '' (unknown).
  // Drives the animated SVG glyph so writing vs patching an artefact reads
  // instantly, and a dedicated warm-up glyph narrates model preparation.
  phase: { type: String, default: '' },
  // Warm-up narration (lollms_client MSG_TYPE_WARMUP): the preparation stage
  // currently running (memory/rag/web_search/context/tools/prompt/
  // compression/model/first_token). Unknown stages are tolerated.
  stage: { type: String, default: '' },
  // Number of stages already completed in the current warm-up pass (0..N).
  completedStages: { type: Number, default: 0 },
  // Server-reported elapsed seconds for the turn (from the event's elapsed_s).
  serverElapsed: { type: Number, default: null },
  // Seconds until the bar reaches amber, then red. Lower = quicker escalation.
  amberAfter: { type: Number, default: 12 },
  redAfter: { type: Number, default: 30 },
  // Hard cap for the visual fill (%) — never a full bar (it isn't real progress).
  maxPercent: { type: Number, default: 92 },
  // Optional real progress hint (0..1) from a warm-up narration event. When
  // supplied it drives the bar directly instead of the elapsed-time curve, so
  // the stages (memory → rag → … → model) read as genuine progress.
  progress: { type: Number, default: null },
});

// Playful, reassuring prefill messages. While the model is doing its
// prompt-processing ("prefill") pass — before the first token arrives — we
// rotate through fun, concrete imagery so the wait feels alive and human
// instead of a dead spinner. Rotates every ~3.2 s (see currentMessage).
const WAITING_MESSAGES = [
  'Summoning the demon… 😈🔥',
  'Warming up the engine… 🏎️💨',
  'Linking the data gnomes… 🧙‍♂️',
  'Priming the mainframe… 🖥️⚡',
  'Stealing jokes from a hedgehog… 🦔',
  'Consulting the forbidden camera… 📷',
  'Waking the dragon… 🐉',
  'Bribing the tokens… 💰🪙',
  'Untangling the neural spaghetti… 🍝',
  'Rerouting power to the subwoofer… 🔊🛡️',
  'Asking the intern politely… 🙙',
  'Lubricating the gears… ⚙️🛢️',
  'Spinning up the hamster wheels… 🐹🌀',
  'Charging the flux capacitor… ⚡🚗',
  'Consulting the ancient scrolls… 📜',
  'Overclocking the toaster… 🍞🔌',
  'Whispering to the raccoons… 🦝',
  'Sharpening the attention blades… 🗡️',
  'Hailing the satellite… 🛰️📡',
  'Polishing the crystal ball… 🔮✨',
  'Negotiating with the swarm… 🐝',
  'Calibrating the vibes… 🎛️',
  'Feeding the clean-room gremlin… 👾',
  'Tuning the quantum antenna… 📡',
];

/**
 * Canonical warm-up stage order from lollms_client (WARMUP_STAGES).
 * The bar maps the running stage to a fraction of the total so the user sees
 * genuine forward motion instead of a fake elapsed-time ramp. Unknown stages
 * are ignored by the mapping (they simply keep the last known progress).
 */
const STAGE_ORDER = [
  'memory', 'rag', 'web_search', 'context', 'tools',
  'prompt', 'compression', 'model', 'first_token',
];

const startedAt = ref(0);
const nowMs = ref(0);
let tickTimer = null;

// Local elapsed time, used as a fallback when the server has not sent an
// elapsed_s yet (very first instant of the turn).
const localElapsed = computed(() => Math.max(0, (nowMs.value - startedAt.value) / 1000));
const elapsed = computed(() => {
  const srv = Number(props.serverElapsed);
  if (Number.isFinite(srv) && srv >= 0) return srv;
  return localElapsed.value;
});
const elapsedSec = computed(() => Math.floor(elapsed.value));

// Fraction (0..1) of the warm-up pass implied by the current stage. Returns
// null when no stage narration is available so the elapsed curve takes over.
const stageFraction = computed(() => {
  const idx = STAGE_ORDER.indexOf(String(props.stage || '').toLowerCase());
  if (idx === -1) return null;
  // The stage is RUNNING: start at its lower bound, credit half a step so the
  // bar visibly moves when the stage begins, then let `completedStages`
  // advance it as stages finish.
  const base = (idx + 0.5) / STAGE_ORDER.length;
  const done = Math.min(STAGE_ORDER.length, Math.max(0, props.completedStages || 0)) / STAGE_ORDER.length;
  return Math.min(0.95, Math.max(base, done));
});

const progress = computed(() => {
  // 1. Explicit server hint (authoritative when provided).
  if (props.progress !== null && props.progress !== undefined && !Number.isNaN(Number(props.progress))) {
    const clamped = Math.min(1, Math.max(0, Number(props.progress)));
    return Math.max(2, clamped * props.maxPercent);
  }
  // 2. Stage-derived progress from the warm-up narration.
  if (stageFraction.value !== null) {
    return Math.max(2, stageFraction.value * props.maxPercent);
  }
  // 3. Elapsed-time fallback (no narration available).
  const red = Math.max(props.redAfter, 1);
  const frac = Math.min(1, Math.sqrt(elapsed.value / red));
  return Math.max(2, frac * props.maxPercent);
});

// When real stage progress drives the bar, the fill is always green (it is
// genuine progress, not a stalling wait) — only the elapsed fallback escalates.
const hasRealProgress = computed(() => (
  (props.progress !== null && props.progress !== undefined && !Number.isNaN(Number(props.progress)))
  || stageFraction.value !== null
));

function lerp(a, b, k) { return a + (b - a) * k; }

// Continuous green (34,197,94) → amber (245,158,11) → red (239,68,68).
const fillColor = computed(() => {
  if (hasRealProgress.value) return 'rgb(34, 197, 94)';
  const red = Math.max(props.redAfter, 1);
  const t = Math.min(1, elapsed.value / red);
  let r, g, b;
  if (t < 0.5) {
    const k = t / 0.5;
    r = lerp(34, 245, k); g = lerp(197, 158, k); b = lerp(94, 11, k);
  } else {
    const k = (t - 0.5) / 0.5;
    r = lerp(245, 239, k); g = lerp(158, 68, k); b = lerp(11, 68, k);
  }
  return `rgb(${Math.round(r)}, ${Math.round(g)}, ${Math.round(b)})`;
});

const currentMessage = computed(() => {
  // When the parent supplies an explicit, meaningful activity (e.g. "Executing
  // tool: x", "Patching an artefact"), prefer it. Otherwise rotate the playful
  // prefill messages so the wait never looks frozen.
  const d = (props.detail || '').trim();
  if (d) return d;
  const idx = Math.floor(elapsedSec.value / 3.2) % WAITING_MESSAGES.length;
  return WAITING_MESSAGES[idx];
});

// Small pip row that reads the warm-up stage index at a glance.
const stagePipIndex = computed(() => {
  const idx = STAGE_ORDER.indexOf(String(props.stage || '').toLowerCase());
  return idx === -1 ? -1 : idx;
});

function startTimers() {
  stopTimers();
  startedAt.value = Date.now();
  nowMs.value = startedAt.value;
  tickTimer = setInterval(() => { nowMs.value = Date.now(); }, 100);
}

function stopTimers() {
  if (tickTimer) { clearInterval(tickTimer); tickTimer = null; }
}

onMounted(startTimers);
onUnmounted(stopTimers);
</script>

<template>
  <div class="waiting-indicator" :class="{ 'is-warmup': stage }" role="status" aria-live="polite">
    <div class="waiting-track">
      <div
        class="waiting-fill"
        :style="{ width: progress + '%', backgroundColor: fillColor }"
      ></div>
    </div>

    <div class="waiting-row">
      <!-- Phase glyph: an animated SVG that mirrors what the agent is doing
           (sparkling thought, spinning gear for tools, a scan-beam page for a
           full rewrite, a stitched seam for a patch, an engine glow for
           warm-up). Falls back to the plain spinner when no phase is known. -->
      <span v-if="phase" class="waiting-glyph" :class="`phase-${phase}`" aria-hidden="true">
        <svg v-if="phase === 'rewrite' || phase === 'build'" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
          <path d="M7 4.5h11l5 5v18H7z" />
          <path d="M18 4.5v5h5" />
          <rect class="glyph-beam" x="6.5" y="0" width="17" height="3.2" rx="1.2" />
          <path class="glyph-line" d="M10 14h9" />
          <path class="glyph-line" d="M10 18h11" />
          <path class="glyph-line" d="M10 22h7" />
        </svg>
        <svg v-else-if="phase === 'patch'" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
          <path d="M7 4.5h11l5 5v18H7z" />
          <path d="M18 4.5v5h5" />
          <path class="glyph-patch-old" d="M10 16h11" />
          <path class="glyph-patch-new" d="M10 16h11" />
          <path class="glyph-stitch" d="M12.5 13.5v5" />
          <path class="glyph-stitch" d="M16 13.5v5" />
          <path class="glyph-stitch" d="M19.5 13.5v5" />
        </svg>
        <svg v-else-if="phase === 'tool' || phase === 'code' || phase === 'step'" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
          <circle class="glyph-gear-ring" cx="16" cy="16" r="6" />
          <path class="glyph-gear-teeth" d="M16 5v4M16 23v4M5 16h4M23 16h4M8.2 8.2l2.8 2.8M21 21l2.8 2.8M23.8 8.2L21 11M11 21l-2.8 2.8" />
        </svg>
        <svg v-else-if="phase === 'search'" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="14" cy="14" r="7" />
          <path d="M19 19l6 6" />
          <circle class="glyph-scan" cx="14" cy="14" r="10" />
        </svg>
        <!-- Warm-up / model preparation: a pulsing core inside an orbit. -->
        <svg v-else-if="phase === 'warmup'" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
          <circle class="glyph-orbit" cx="16" cy="16" r="11" stroke-dasharray="4 5" />
          <circle class="glyph-orbit glyph-orbit-2" cx="16" cy="16" r="7.5" stroke-dasharray="3 4" />
          <circle class="glyph-core" cx="16" cy="16" r="3.2" fill="currentColor" stroke="none" />
        </svg>
        <svg v-else viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
          <path class="glyph-spark" d="M16 6l2.4 5.6L24 14l-5.6 2.4L16 22l-2.4-5.6L8 14l5.6-2.4z" />
        </svg>
      </span>
      <span
        v-else
        class="waiting-spinner"
        :style="{ borderTopColor: fillColor }"
        aria-hidden="true"
      ></span>
      <span class="waiting-message" :title="currentMessage">{{ currentMessage }}</span>
      <!-- Warm-up stage pips: one dot per preparation stage, lit as the
           backend narrates them (hidden for unknown stages). -->
      <span v-if="stagePipIndex !== -1" class="waiting-stages" aria-hidden="true">
        <span
          v-for="(s, i) in STAGE_ORDER"
          :key="s"
          class="waiting-stage-pip"
          :class="{
            'is-done': i < stagePipIndex || (i === stagePipIndex && completedStages > i),
            'is-active': i === stagePipIndex && completedStages <= i,
          }"
        ></span>
      </span>
      <span class="waiting-elapsed">{{ elapsedSec }}s</span>
    </div>
  </div>
</template>

<style scoped>
.waiting-indicator {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 4px 0 2px;
  max-width: 640px;
  width: 100%;
}

.waiting-track {
  width: 100%;
  height: 6px;
  border-radius: 9999px;
  background: var(--brand-bg-elevated, #eef2f7);
  overflow: hidden;
}

.waiting-fill {
  height: 100%;
  border-radius: 9999px;
  /* 100 ms tick + short transitions = continuous, non-jittery fill. */
  transition: width 0.12s linear, background-color 0.2s linear;
}

.waiting-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.78rem;
  color: var(--brand-text-dim, #64748b);
}

.waiting-spinner {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  border: 2px solid transparent;
  animation: waiting-spin 0.8s linear infinite;
  flex-shrink: 0;
}

.waiting-message {
  font-style: italic;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.waiting-stages {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex-shrink: 0;
}

.waiting-stage-pip {
  width: 5px;
  height: 5px;
  border-radius: 9999px;
  background: var(--brand-border-muted, #cbd5e1);
  transition: background-color 0.2s ease, transform 0.2s ease;
}

.waiting-stage-pip.is-done { background: #22c55e; }
.waiting-stage-pip.is-active {
  background: var(--brand-accent, #6366f1);
  animation: waiting-pip-pulse 1s ease-in-out infinite;
}

.waiting-indicator.is-warmup .waiting-message { font-style: normal; }

.waiting-elapsed {
  margin-left: auto;
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 0.7rem;
  opacity: 0.65;
  flex-shrink: 0;
}

@keyframes waiting-spin {
  to { transform: rotate(360deg); }
}
@keyframes waiting-pip-pulse {
  0%, 100% { transform: scale(1); opacity: 1; }
  50% { transform: scale(1.5); opacity: 0.55; }
}

/* ── Phase glyphs ─────────────────────────────────────────────────────── */
.waiting-glyph {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  display: inline-flex;
  color: var(--brand-accent, #6366f1);
}
.waiting-glyph svg { width: 100%; height: 100%; overflow: visible; }
.waiting-glyph.phase-rewrite, .waiting-glyph.phase-build { color: #7c3aed; }
.waiting-glyph.phase-patch { color: #d97706; }
.waiting-glyph.phase-warmup { color: #22c55e; }

.glyph-beam {
  fill: currentColor;
  opacity: 0;
  filter: drop-shadow(0 0 3px currentColor);
  animation: glyph-scan 1.5s ease-in-out infinite;
}
.glyph-line { opacity: 0.3; stroke-dasharray: 14; stroke-dashoffset: 14; animation: glyph-ink 1.5s ease-in-out infinite; }
.glyph-line:nth-of-type(4) { animation-delay: 0.15s; }
.glyph-line:nth-of-type(5) { animation-delay: 0.3s; }

.glyph-patch-old { stroke-dasharray: 3 2.5; opacity: 0.5; animation: glyph-flash 1.4s ease-in-out infinite; }
.glyph-patch-new { stroke-width: 2.4; stroke-dasharray: 12; stroke-dashoffset: 12; animation: glyph-ink 1.4s ease-in-out infinite; }
.glyph-stitch { opacity: 0.3; animation: glyph-tick 1.4s ease-in-out infinite; }
.glyph-stitch:nth-of-type(6) { animation-delay: 0.12s; }
.glyph-stitch:nth-of-type(7) { animation-delay: 0.24s; }

.glyph-gear-ring { stroke-dasharray: 8 4; animation: waiting-spin 2.4s linear infinite; transform-origin: 16px 16px; }
.glyph-gear-teeth { opacity: 0.7; animation: waiting-spin 2.4s linear infinite reverse; transform-origin: 16px 16px; }

.glyph-scan { opacity: 0.35; animation: glyph-ping 1.6s ease-out infinite; transform-origin: 14px 14px; }

.glyph-spark { stroke-dasharray: 24; stroke-dashoffset: 24; animation: glyph-ink 1.8s ease-in-out infinite; }

.glyph-orbit { animation: waiting-spin 6s linear infinite; transform-origin: 16px 16px; opacity: 0.75; }
.glyph-orbit-2 { animation-duration: 3.5s; animation-direction: reverse; opacity: 0.5; }
.glyph-core { animation: glyph-core-pulse 1.6s ease-in-out infinite; transform-origin: 16px 16px; }

@keyframes glyph-core-pulse {
  0%, 100% { opacity: 0.55; transform: scale(0.8); }
  50% { opacity: 1; transform: scale(1.15); }
}
@keyframes glyph-scan {
  0%   { transform: translateY(8px);  opacity: 0; }
  12%  { opacity: 0.9; }
  85%  { opacity: 0.9; }
  100% { transform: translateY(26px); opacity: 0; }
}
@keyframes glyph-ink {
  0%, 10%   { opacity: 0.25; stroke-dashoffset: 14; }
  70%, 100% { opacity: 1; stroke-dashoffset: 0; }
}
@keyframes glyph-flash {
  0%, 100% { opacity: 0.25; }
  50%      { opacity: 0.85; }
}
@keyframes glyph-tick {
  0%, 45%, 100% { opacity: 0.25; }
  55%, 75%      { opacity: 1; }
}
@keyframes glyph-ping {
  0%   { transform: scale(0.7); opacity: 0.6; }
  100% { transform: scale(1.45); opacity: 0; }
}

@media (prefers-reduced-motion: reduce) {
  .waiting-glyph * { animation: none !important; }
  .waiting-stage-pip.is-active { animation: none !important; }
}
</style>

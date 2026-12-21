
<script setup>
/**
 * ThinkingBlock
 * -------------
 * Collapsible "Thinking Process" card for streamed reasoning.
 * Signature: PURPLE (violet) tone + animated orbiting-thought SVG (AgentGlyph
 * kind="think"), distinguishable at a glance from tool cards (blue/green/red).
 */
import { computed } from 'vue';
import IconChevronRight from '../../../assets/icons/IconChevronRight.vue';
import AgentGlyph from './AgentGlyph.vue';

const props = defineProps({
  id: { type: String, default: 'think' },
  content: { type: String, default: '' },
  isClosed: { type: Boolean, default: false },
  isOpen: { type: Boolean, default: false },
  elapsedLabel: { type: String, default: '' },
  sneakPeek: { type: String, default: '' },
});

const emit = defineEmits(['toggle']);

const statusLabel = computed(() =>
  props.isClosed ? `Thought${props.elapsedLabel ? ` for ${props.elapsedLabel}` : ''}` : `Thinking${props.elapsedLabel ? ` (${props.elapsedLabel})` : '…'}`
);

function onToggle(event) {
  emit('toggle', event.target.open);
}
</script>

<template>
  <div class="tb-card" :class="{ 'is-open': isOpen, 'is-running': !isClosed, 'is-done': isClosed }">
    <details class="tb-details" :open="isOpen" @toggle="onToggle">
      <summary class="tb-head">
        <IconChevronRight class="tb-caret" :class="{ 'is-open': isOpen }" />

        <!-- While streaming: orbiting thought ring. Once closed: static brain. -->
        <AgentGlyph :kind="isClosed ? 'brain' : 'think'" :size="15" />

        <span class="tb-label">Thinking Process</span>

        <span
          v-if="!isOpen && sneakPeek"
          class="tb-peek"
          :title="sneakPeek"
        >— {{ sneakPeek }}</span>

        <span class="tb-time">{{ statusLabel }}</span>
      </summary>

      <div v-if="!isClosed" class="tb-sweep" aria-hidden="true"></div>

      <div class="tb-body">
        <div class="tb-content" v-html="content"></div>
      </div>
    </details>
  </div>
</template>

<style scoped>
.tb-card {
  --tone: #a855f7;
  margin: 12px 0;
  border-radius: 12px;
  border: 1px solid color-mix(in srgb, var(--tone) 28%, var(--border-muted, #cbd5e1));
  background: var(--bg-card, #f8fafc);
  overflow: hidden;
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.tb-card.is-running {
  border-color: color-mix(in srgb, var(--tone) 55%, var(--border-muted, #cbd5e1));
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--tone) 12%, transparent);
}

.tb-details { margin: 0; }
.tb-details > summary { list-style: none; }
.tb-details > summary::-webkit-details-marker { display: none; }

.tb-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  cursor: pointer;
  border-left: 3px solid var(--tone);
  background: color-mix(in srgb, var(--tone) 5%, transparent);
  transition: background-color 0.15s ease;
  min-width: 0;
}
.tb-head:hover { background: color-mix(in srgb, var(--tone) 11%, transparent); }

.tb-caret {
  width: 12px;
  height: 12px;
  flex-shrink: 0;
  color: var(--tone);
  opacity: 0.8;
  transition: transform 0.2s ease;
}
.tb-caret.is-open { transform: rotate(90deg); }

.tb-label {
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--tone);
  flex-shrink: 0;
  text-shadow: 0 0 14px color-mix(in srgb, var(--tone) 35%, transparent);
}

.tb-peek {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 11px;
  font-style: italic;
  color: var(--text-dim, #64748b);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.tb-time {
  margin-left: auto;
  font-size: 10px;
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  color: var(--tone);
  opacity: 0.75;
  white-space: nowrap;
  flex-shrink: 0;
}

.tb-sweep {
  position: relative;
  height: 2px;
  overflow: hidden;
  background: color-mix(in srgb, var(--tone) 14%, transparent);
}
.tb-sweep::after {
  content: '';
  position: absolute;
  inset: 0;
  width: 40%;
  background: linear-gradient(90deg, transparent, var(--tone), transparent);
  animation: tb-sweep 1.5s ease-in-out infinite;
}

.tb-body {
  border-top: 1px solid color-mix(in srgb, var(--tone) 18%, var(--border-muted, #cbd5e1));
  background: var(--bg-app, #ffffff);
  padding: 12px 14px;
}
.tb-content {
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--text-main, #334155);
  white-space: pre-wrap;
  word-break: break-word;
}

@keyframes tb-sweep { 0% { transform: translateX(-100%); } 100% { transform: translateX(350%); } }

@media (prefers-reduced-motion: reduce) {
  .tb-sweep::after { animation: none !important; }
}
</style>


<template>
  <button
    v-if="visible"
    type="button"
    class="companion-launcher"
    :title="tooltip"
    :aria-label="tooltip"
    @click="$emit('open')"
  >
    <span class="companion-launcher__pulse" aria-hidden="true"></span>
    <span class="companion-launcher__glyph" aria-hidden="true">{{ glyph }}</span>
  </button>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  visible: { type: Boolean, default: false },
  glyph: { type: String, default: '✨' },
  label: { type: String, default: 'Open companion' },
  accent: { type: String, default: '#6d5efc' }
})

defineEmits(['open'])

const tooltip = computed(() => props.label)
</script>

<style scoped>
.companion-launcher {
  position: absolute;
  right: 22px;
  bottom: 22px;
  z-index: 40;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 54px;
  height: 54px;
  border: none;
  border-radius: 50%;
  cursor: pointer;
  color: #fff;
  background: linear-gradient(135deg, v-bind(accent), #b18cff);
  box-shadow: 0 10px 24px rgba(109, 94, 252, 0.42), 0 2px 6px rgba(0, 0, 0, 0.28);
  transition: transform 0.16s ease, box-shadow 0.16s ease;
}

.companion-launcher:hover {
  transform: translateY(-2px) scale(1.04);
  box-shadow: 0 14px 30px rgba(109, 94, 252, 0.55), 0 3px 8px rgba(0, 0, 0, 0.3);
}

.companion-launcher:active {
  transform: translateY(0) scale(0.98);
}

.companion-launcher:focus-visible {
  outline: 2px solid #fff;
  outline-offset: 3px;
}

.companion-launcher__glyph {
  font-size: 24px;
  line-height: 1;
}

.companion-launcher__pulse {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  box-shadow: 0 0 0 0 rgba(109, 94, 252, 0.55);
  animation: companion-pulse 2.6s ease-out infinite;
  pointer-events: none;
}

@keyframes companion-pulse {
  0% { box-shadow: 0 0 0 0 rgba(109, 94, 252, 0.5); }
  70% { box-shadow: 0 0 0 14px rgba(109, 94, 252, 0); }
  100% { box-shadow: 0 0 0 0 rgba(109, 94, 252, 0); }
}

@media (prefers-reduced-motion: reduce) {
  .companion-launcher,
  .companion-launcher__pulse {
    animation: none;
    transition: none;
  }
}
</style>

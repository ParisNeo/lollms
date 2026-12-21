
<script setup>
/**
 * ArtefactChipMenu
 * ----------------
 * Small themed popover used inside the chat-input artefact chips (version
 * picker, visibility picker) and the workspace version picker. It replaces
 * the native <select> so the list always matches the active app theme
 * (light / dark / vibes) instead of the OS-skinned dropdown.
 *
 * The panel is teleported to <body> and positioned from the trigger's
 * bounding box: the chip containers are vertically scrollable, so an
 * absolutely-positioned panel would be clipped. It flips upward when there
 * is not enough room below, clamps horizontally to the viewport, and closes
 * on outside pointer-down / Escape / scroll / resize.
 *
 * Trigger content comes from the default slot; options from `items`
 * (`{ value, label, hint?, icon? }`).
 */
import { ref, watch, nextTick, onUnmounted } from 'vue';
import IconChevronRight from '../../assets/icons/IconChevronRight.vue';

const props = defineProps({
  items: { type: Array, default: () => [] },
  modelValue: { type: [String, Number], default: null },
  title: { type: String, default: '' },
  align: { type: String, default: 'left' }, // 'left' | 'right'
  ariaLabel: { type: String, default: 'Choose an option' },
});

const emit = defineEmits(['update:modelValue', 'select']);

const isOpen = ref(false);
const rootRef = ref(null);
const panelRef = ref(null);
const panelStyle = ref({});

function open() {
  isOpen.value = true;
}

function close() {
  isOpen.value = false;
}

function toggle() {
  isOpen.value ? close() : open();
}

function pick(item) {
  emit('update:modelValue', item.value);
  emit('select', item.value);
  close();
}

function positionPanel() {
  const rect = rootRef.value?.getBoundingClientRect();
  const panel = panelRef.value;
  if (!rect) return;

  const gap = 6;
  const panelW = panel?.offsetWidth || 180;
  const panelH = panel?.offsetHeight || 200;

  // Vertical: below by default, flip above when there is more room there.
  const roomBelow = window.innerHeight - rect.bottom;
  const openUp = roomBelow < panelH + gap && rect.top > panelH + gap;
  let top = openUp ? rect.top - panelH - gap : rect.bottom + gap;
  top = Math.max(4, Math.min(top, window.innerHeight - panelH - 4));

  // Horizontal: anchor to the trigger's edge, clamp into the viewport.
  let left = props.align === 'right' ? rect.right - panelW : rect.left;
  left = Math.max(4, Math.min(left, window.innerWidth - panelW - 4));

  panelStyle.value = { top: `${top}px`, left: `${left}px`, width: `${Math.max(panelW, 168)}px` };
}

function onDocPointerDown(event) {
  if (!isOpen.value) return;
  const inTrigger = rootRef.value?.contains(event.target);
  const inPanel = panelRef.value?.contains(event.target);
  if (!inTrigger && !inPanel) close();
}

function onKeydown(event) {
  if (event.key === 'Escape' && isOpen.value) {
    event.stopPropagation();
    close();
  }
}

function bindGlobal() {
  document.addEventListener('pointerdown', onDocPointerDown, true);
  document.addEventListener('keydown', onKeydown, true);
  window.addEventListener('resize', positionPanel);
  window.addEventListener('scroll', positionPanel, true);
}

function unbindGlobal() {
  document.removeEventListener('pointerdown', onDocPointerDown, true);
  document.removeEventListener('keydown', onKeydown, true);
  window.removeEventListener('resize', positionPanel);
  window.removeEventListener('scroll', positionPanel, true);
}

watch(isOpen, async (open) => {
  if (open) {
    bindGlobal();
    await nextTick();
    positionPanel();
  } else {
    unbindGlobal();
  }
});

onUnmounted(unbindGlobal);
</script>

<template>
  <div ref="rootRef" class="acm-root" @click.stop>
    <button
      type="button"
      class="acm-trigger"
      :title="title"
      :aria-label="ariaLabel"
      :aria-expanded="isOpen"
      aria-haspopup="listbox"
      @click="toggle"
    >
      <slot :open="isOpen" />
      <IconChevronRight class="acm-caret" :class="{ 'is-open': isOpen }" />
    </button>

    <Teleport to="body">
      <Transition
        enter-active-class="transition duration-100 ease-out"
        enter-from-class="opacity-0 scale-95"
        enter-to-class="opacity-100 scale-100"
        leave-active-class="transition duration-75 ease-in"
        leave-from-class="opacity-100 scale-100"
        leave-to-class="opacity-0 scale-95"
      >
        <div
          v-if="isOpen"
          ref="panelRef"
          class="acm-panel"
          :style="panelStyle"
          role="listbox"
          :aria-label="ariaLabel"
          @click.stop
        >
          <button
            v-for="item in items"
            :key="item.value"
            type="button"
            role="option"
            class="acm-item"
            :class="{ 'is-selected': item.value === modelValue }"
            :aria-selected="item.value === modelValue"
            :title="item.hint || ''"
            @click="pick(item)"
          >
            <component :is="item.icon" v-if="item.icon" class="acm-item-icon" />
            <span class="acm-item-label">{{ item.label }}</span>
            <span v-if="item.value === modelValue" class="acm-item-check">✓</span>
          </button>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.acm-root {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.acm-trigger {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  cursor: pointer;
  border-radius: 6px;
  transition: opacity 0.15s ease;
}
.acm-trigger:hover { opacity: 0.78; }
.acm-trigger:focus-visible {
  outline: 2px solid var(--brand-primary, #3b82f6);
  outline-offset: 1px;
}

.acm-caret {
  width: 11px;
  height: 11px;
  opacity: 0.6;
  transform: rotate(90deg);
  transition: transform 0.15s ease;
  flex-shrink: 0;
}
.acm-caret.is-open { transform: rotate(-90deg); }

.acm-panel {
  position: fixed;
  z-index: 9999;
  max-height: min(320px, 60vh);
  overflow-y: auto;
  padding: 5px;
  border-radius: 12px;
  background: var(--bg-elevated, var(--brand-bg-elevated, #ffffff));
  border: 1px solid var(--border-main, var(--brand-border-main, #e2e8f0));
  box-shadow: 0 12px 28px -8px rgba(15, 23, 42, 0.28), 0 2px 6px rgba(15, 23, 42, 0.08);
  display: flex;
  flex-direction: column;
  gap: 1px;
  transform-origin: top left;
}

.acm-item {
  display: flex;
  align-items: center;
  gap: 7px;
  width: 100%;
  padding: 6px 9px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text-main, var(--brand-text-main, #0f172a));
  font-size: 11px;
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 0.12s ease, color 0.12s ease;
}
.acm-item:hover { background: var(--bg-hover, var(--brand-bg-hover, #e2e8f0)); }
.acm-item:focus-visible {
  outline: 2px solid var(--brand-primary, #3b82f6);
  outline-offset: -2px;
}
.acm-item.is-selected {
  background: var(--brand-primary-light, rgba(59, 130, 246, 0.125));
  color: var(--brand-primary-hover, var(--brand-primary, #3b82f6));
  font-weight: 800;
}

.acm-item-icon {
  width: 13px;
  height: 13px;
  flex-shrink: 0;
  opacity: 0.85;
}

.acm-item-label { flex: 1 1 auto; }
.acm-item-check { font-size: 10px; font-weight: 900; flex-shrink: 0; }
</style>

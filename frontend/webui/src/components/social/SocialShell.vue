
<script setup>
defineProps({
  title: { type: String, default: '' },
  showBack: { type: Boolean, default: true },
});
</script>

<template>
  <div class="flex h-full min-w-0 bg-[var(--brand-bg-app)] text-[var(--brand-text-main)]">
    <!-- Center content -->
    <main class="flex-1 min-w-0 border-r border-[var(--brand-border-main)] overflow-y-auto">
      <header class="sticky top-0 z-20 bg-[var(--brand-bg-app)]/90 backdrop-blur border-b border-[var(--brand-border-main)] px-4 py-3 flex items-center gap-3">
        <button v-if="showBack" @click="$router.back()" class="p-1.5 rounded-full hover:bg-[var(--brand-bg-hover)]">
          <svg class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/></svg>
        </button>
        <h1 class="text-lg font-black tracking-tight truncate">{{ title }}</h1>
      </header>
      <slot />
    </main>

    <!-- Right rail -->
    <aside class="hidden lg:block w-[320px] shrink-0 px-4 py-3">
      <slot name="rail" />
    </aside>
  </div>
</template>

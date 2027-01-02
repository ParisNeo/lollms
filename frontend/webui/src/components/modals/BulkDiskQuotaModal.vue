
<script setup>
import { ref, computed } from 'vue';
import { useAdminStore } from '../../stores/admin';
import { useUiStore } from '../../stores/ui';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

const props = defineProps({
  userIds: { type: Array, default: () => [] },
  users: { type: Array, default: () => [] },
});

const emit = defineEmits(['close', 'applied']);
const adminStore = useAdminStore();
const uiStore = useUiStore();

const isSaving = ref(false);

// ``limit_mb``: blank = inherit global, 0 = unlimited, >0 = explicit MB limit.
const form = ref({
  exempt: null,
  enabled: null,
  limit_mb: '',
});

function normalizeLimitMb(v) {
  if (v === '' || v === null || v === undefined) return undefined;
  const n = Number(v);
  return Number.isFinite(n) && n >= 0 ? n : undefined;
}

async function apply() {
  if (!props.userIds.length) {
    uiStore.addNotification('No users selected.', 'warning');
    return;
  }
  isSaving.value = true;
  try {
    const payload = { user_ids: [...props.userIds] };
    if (form.value.exempt !== null) payload.exempt = form.value.exempt;
    if (form.value.enabled !== null) payload.enabled = form.value.enabled;
    const limitMb = normalizeLimitMb(form.value.limit_mb);
    if (limitMb !== undefined) payload.limit_bytes = Math.round(limitMb * 1024 * 1024);

    await adminStore.batchUpdateUserDiskQuota(payload);
    uiStore.addNotification(`Disk quota applied to ${props.userIds.length} user(s).`, 'success');
    emit('applied');
  } catch (e) {
    uiStore.addNotification(e?.response?.data?.detail || 'Failed to apply disk quota.', 'error');
  } finally {
    isSaving.value = false;
  }
}
</script>

<template>
  <div class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" @click.self="emit('close')">
    <div class="w-full max-w-lg rounded-xl shadow-2xl bg-white dark:bg-gray-800 p-6">
      <h3 class="text-lg font-bold text-gray-900 dark:text-white">Bulk disk quota</h3>
      <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
        Apply a storage quota override to {{ userIds.length }} selected user(s). Leave a field unchanged to keep it untouched.
      </p>

      <div class="mt-5 space-y-4 text-sm">
        <div class="flex items-center gap-2">
          <label class="w-32 font-semibold text-gray-700 dark:text-gray-300">Exempt</label>
          <select v-model="form.exempt" class="input-field py-1.5">
            <option :value="null">Unchanged</option>
            <option :value="true">Yes (exempt)</option>
            <option :value="false">No (enforced)</option>
          </select>
        </div>
        <div class="flex items-center gap-2">
          <label class="w-32 font-semibold text-gray-700 dark:text-gray-300">Enforcement</label>
          <select v-model="form.enabled" class="input-field py-1.5">
            <option :value="null">Unchanged</option>
            <option :value="true">Force ON</option>
            <option :value="false">Force OFF</option>
          </select>
        </div>
        <div class="flex items-center gap-2">
          <label class="w-32 font-semibold text-gray-700 dark:text-gray-300">Limit (MB)</label>
          <input
            type="number" min="0" v-model="form.limit_mb"
            placeholder="Unchanged · 0 = unlimited"
            class="input-field py-1.5 w-full"
          >
        </div>
      </div>

      <div class="mt-6 flex justify-end gap-2">
        <button type="button" class="btn btn-secondary" @click="emit('close')" :disabled="isSaving">Cancel</button>
        <button type="button" class="btn btn-primary" @click="apply" :disabled="isSaving">
          <IconAnimateSpin v-if="isSaving" class="w-4 h-4 animate-spin" />
          {{ isSaving ? 'Applying...' : 'Apply' }}
        </button>
      </div>
    </div>
  </div>
</template>

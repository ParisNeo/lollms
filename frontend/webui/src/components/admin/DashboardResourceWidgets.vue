
<template>
  <section class="res-card">
    <header class="res-head">
      <h3 class="res-title"><IconCpuChip class="w-4 h-4" /> System resources</h3>
      <button class="mini-btn" type="button" @click="refresh" :disabled="loading">
        <IconArrowPath class="w-3.5 h-3.5" :class="{ spin: loading }" />
      </button>
    </header>

    <div v-if="!status" class="res-state">No system telemetry available.</div>
    <div v-else class="res-body">
      <!-- RAM -->
      <div class="res-metric">
        <div class="res-metric-top">
          <span class="res-label">System RAM</span>
          <span class="res-value">{{ percent(status.cpu_ram_usage_percent) }}</span>
        </div>
        <div class="res-bar"><div class="res-fill blue" :style="{ width: barWidth(status.cpu_ram_usage_percent) }"></div></div>
        <div class="res-sub">{{ gb(status.cpu_ram_used_gb) }} / {{ gb(status.cpu_ram_total_gb) }}</div>
      </div>

      <!-- Disks -->
      <div v-for="disk in (status.disks || [])" :key="disk.mount_point" class="res-metric">
        <div class="res-metric-top">
          <span class="res-label">
            <IconHardDrive class="w-3.5 h-3.5" /> {{ disk.mount_point }}
            <span v-if="disk.is_app_disk" class="res-tag code">CODE</span>
            <span v-if="disk.is_data_disk" class="res-tag data">DATA</span>
          </span>
          <span class="res-value">{{ percent(disk.usage_percent) }}</span>
        </div>
        <div class="res-bar"><div class="res-fill" :class="severityClass(disk.usage_percent)" :style="{ width: barWidth(disk.usage_percent) }"></div></div>
        <div class="res-sub">{{ gb(disk.used_gb) }} / {{ gb(disk.total_gb) }}</div>
      </div>

      <!-- GPUs -->
      <div v-if="!hasGpus" class="res-note">No GPU detected — running on CPU.</div>
      <div v-for="gpu in (status.gpus || [])" :key="gpu.id" class="res-metric">
        <div class="res-metric-top">
          <span class="res-label" :title="gpu.name"><IconGpu class="w-3.5 h-3.5" /> {{ gpu.name }}</span>
          <span class="res-value">{{ percent(gpu.gpu_utilization) }}</span>
        </div>
        <div class="res-bar"><div class="res-fill orange" :style="{ width: barWidth(gpu.gpu_utilization) }"></div></div>
        <div class="res-sub">
          VRAM {{ gb(gpu.vram_used_gb) }} / {{ gb(gpu.vram_total_gb) }} ({{ percent(gpu.vram_usage_percent) }})
        </div>
        <div class="res-bar thin"><div class="res-fill indigo" :style="{ width: barWidth(gpu.vram_usage_percent) }"></div></div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, onMounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useAdminStore } from '../../stores/admin';
import IconCpuChip from '../../assets/icons/IconCpuChip.vue';
import IconGpu from '../../assets/icons/IconGpu.vue';
import IconHardDrive from '../../assets/icons/IconHardDrive.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';

const adminStore = useAdminStore();
const { systemStatus: status, isLoadingSystemStatus: loading } = storeToRefs(adminStore);

const hasGpus = computed(() => Array.isArray(status.value?.gpus) && status.value.gpus.length > 0);

function refresh() {
  adminStore.fetchSystemStatus();
}

function percent(pct) {
  const v = Number(pct);
  return Number.isFinite(v) ? `${v.toFixed(0)}%` : '0%';
}
function gb(v) {
  const n = Number(v);
  return Number.isFinite(n) ? `${n.toFixed(1)} GB` : '0 GB';
}
function barWidth(pct) {
  const v = Number(pct);
  return `${Number.isFinite(v) ? Math.min(100, Math.max(0, v)) : 0}%`;
}
function severityClass(pct) {
  const v = Number(pct);
  if (v >= 90) return 'rose';
  if (v >= 75) return 'amber';
  return 'blue';
}

onMounted(refresh);
</script>

<style scoped>
.res-card { border: 1px solid var(--border-color, #e2e8f0); border-radius: 14px; background: var(--bg-secondary, #fff); overflow: hidden; display: flex; flex-direction: column; }
.res-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 16px 20px; border-bottom: 1px solid var(--border-color, #f1f5f9); }
.res-title { display: inline-flex; align-items: center; gap: 10px; min-width: 0; margin: 0; font-size: .88rem; font-weight: 700; color: var(--text-primary, #1e293b); }
.res-title > svg {
  flex-shrink: 0;
  box-sizing: content-box;
  width: 15px; height: 15px;
  padding: 6px;
  border-radius: 8px;
  background: var(--bg-hover, #f1f5f9);
  color: var(--accent-color, #6366f1);
}
.res-state { padding: 28px 16px; text-align: center; font-size: .82rem; color: var(--text-secondary, #64748b); }
.res-body { display: flex; flex-direction: column; gap: 12px; padding: 14px 16px 16px; }
.res-metric { display: flex; flex-direction: column; gap: 5px; }
.res-metric-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.res-label { display: inline-flex; align-items: center; gap: 5px; font-size: .76rem; font-weight: 600; color: var(--text-secondary, #475569); min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.res-value { font-size: .76rem; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--text-primary, #1e293b); flex-shrink: 0; }
.res-bar { width: 100%; height: 8px; border-radius: 999px; background: var(--border-color, #e2e8f0); overflow: hidden; }
.res-bar.thin { height: 5px; }
.res-fill { height: 100%; border-radius: 999px; transition: width .4s ease; }
.res-fill.blue { background: #3b82f6; }
.res-fill.orange { background: #f59e0b; }
.res-fill.indigo { background: #6366f1; }
.res-fill.amber { background: #f59e0b; }
.res-fill.rose { background: #ef4444; }
.res-sub { font-size: .7rem; color: var(--text-secondary, #94a3b8); }
.res-note { font-size: .76rem; color: var(--text-secondary, #94a3b8); font-style: italic; }
.res-tag { font-size: .58rem; font-weight: 800; padding: 1px 5px; border-radius: 4px; letter-spacing: .03em; }
.res-tag.code { background: #dcfce7; color: #166534; }
.res-tag.data { background: #ede9fe; color: #6d28d9; }
.mini-btn { display: inline-flex; align-items: center; padding: 5px 8px; border-radius: 7px; border: 1px solid var(--border-color, #e2e8f0); background: transparent; color: var(--text-secondary, #64748b); cursor: pointer; }
.mini-btn:hover { background: var(--bg-hover, #f1f5f9); }
.mini-btn:disabled { opacity: .6; cursor: default; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>

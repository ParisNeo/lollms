
<template>
  <section class="srv-card">
    <header class="srv-head">
      <h3 class="srv-title"><IconGlobeAlt class="w-4 h-4" /> Server &amp; SSL</h3>
      <button class="mini-btn" type="button" @click="refresh" :disabled="loading">
        <IconArrowPath class="w-3.5 h-3.5" :class="{ spin: loading }" />
      </button>
    </header>

    <div v-if="!info" class="srv-state">Loading server information…</div>
    <dl v-else class="srv-grid">
      <div class="srv-item">
        <dt>Public URL</dt>
        <dd class="mono">{{ info.url || '—' }}</dd>
      </div>
      <div class="srv-item">
        <dt>Host / Port</dt>
        <dd class="mono">{{ info.host || '—' }}:{{ info.port ?? '—' }}</dd>
      </div>
      <div class="srv-item">
        <dt>HTTPS / SSL</dt>
        <dd>
          <span class="srv-pill" :class="info.https_enabled ? 'on' : 'off'">
            <IconLock v-if="info.https_enabled" class="w-3 h-3" />
            <IconLockOpen v-else class="w-3 h-3" />
            {{ info.https_enabled ? 'Enabled' : 'Disabled' }}
          </span>
        </dd>
      </div>
      <div class="srv-item">
        <dt>Local IPs</dt>
        <dd class="mono">{{ (info.local_ips?.length ? info.local_ips : ['—']).join(', ') }}</dd>
      </div>
      <div class="srv-item">
        <dt>App version</dt>
        <dd>{{ info.lollms_version || '—' }}</dd>
      </div>
      <div class="srv-item">
        <dt>Active app ports</dt>
        <dd>{{ info.active_ports?.length || 0 }}</dd>
      </div>
    </dl>

    <footer class="srv-foot">
      <button class="link-btn" type="button" @click="$emit('open-https')">Configure SSL &amp; HTTPS →</button>
    </footer>
  </section>
</template>

<script setup>
import { computed, onMounted } from 'vue';
import { storeToRefs } from 'pinia';
import { useAdminStore } from '../../stores/admin';
import IconGlobeAlt from '../../assets/icons/IconGlobeAlt.vue';
import IconLock from '../../assets/icons/IconLock.vue';
import IconLockOpen from '../../assets/icons/IconLockOpen.vue';
import IconArrowPath from '../../assets/icons/IconArrowPath.vue';

defineEmits(['open-https']);

const adminStore = useAdminStore();
const { serverInfo: info, isLoadingServerInfo: loading } = storeToRefs(adminStore);

function refresh() {
  adminStore.fetchServerInfo(true);
}

onMounted(() => {
  adminStore.fetchServerInfo();
});
</script>

<style scoped>
.srv-card { border: 1px solid var(--border-color, #e2e8f0); border-radius: 14px; background: var(--bg-secondary, #fff); overflow: hidden; display: flex; flex-direction: column; }
.srv-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 16px 20px; border-bottom: 1px solid var(--border-color, #f1f5f9); }
.srv-title { display: inline-flex; align-items: center; gap: 10px; min-width: 0; margin: 0; font-size: .88rem; font-weight: 700; color: var(--text-primary, #1e293b); }
.srv-title > svg {
  flex-shrink: 0;
  box-sizing: content-box;
  width: 15px; height: 15px;
  padding: 6px;
  border-radius: 8px;
  background: var(--bg-hover, #f1f5f9);
  color: var(--accent-color, #6366f1);
}
.srv-state { padding: 28px 16px; text-align: center; font-size: .82rem; color: var(--text-secondary, #64748b); }
.srv-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 14px 18px; margin: 0; padding: 16px; }
.srv-item { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.srv-item dt { font-size: .68rem; font-weight: 700; text-transform: uppercase; letter-spacing: .03em; color: var(--text-secondary, #94a3b8); }
.srv-item dd { margin: 0; font-size: .82rem; font-weight: 600; color: var(--text-primary, #334155); overflow-wrap: anywhere; }
.srv-item dd.mono { font-family: ui-monospace, 'SF Mono', Consolas, monospace; font-size: .78rem; }
.srv-pill { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 999px; font-size: .72rem; font-weight: 700; }
.srv-pill.on { background: #dcfce7; color: #166534; }
.srv-pill.off { background: #fee2e2; color: #b91c1c; }
.srv-foot { padding: 8px 16px 12px; border-top: 1px solid var(--border-color, #f1f5f9); text-align: right; }
.link-btn { background: none; border: none; padding: 0; color: var(--accent-color, #6366f1); font-size: .78rem; font-weight: 600; cursor: pointer; }
.link-btn:hover { text-decoration: underline; }
.mini-btn { display: inline-flex; align-items: center; padding: 5px 8px; border-radius: 7px; border: 1px solid var(--border-color, #e2e8f0); background: transparent; color: var(--text-secondary, #64748b); cursor: pointer; }
.mini-btn:hover { background: var(--bg-hover, #f1f5f9); }
.mini-btn:disabled { opacity: .6; cursor: default; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>

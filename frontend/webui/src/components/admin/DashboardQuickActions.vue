
<template>
  <section class="qa-card">
    <header class="qa-head">
      <h3 class="qa-title"><IconSparkles class="w-4 h-4" /> Quick actions</h3>
    </header>

    <div class="qa-grid">
      <button class="qa-btn" type="button" :disabled="busy === 'backup'" @click="backupOpen = true">
        <IconAnimateSpin v-if="busy === 'backup'" class="w-4 h-4 spin" />
        <IconArchiveBox v-else class="w-4 h-4" />
        <span>Backup</span>
      </button>

      <button class="qa-btn" type="button" :disabled="busy === 'logs'" @click="runAnalyzeLogs">
        <IconAnimateSpin v-if="busy === 'logs'" class="w-4 h-4 spin" />
        <IconFileText v-else class="w-4 h-4" />
        <span>Analyze logs</span>
      </button>

      <button class="qa-btn" type="button" :disabled="busy === 'moderation'" @click="runModeration">
        <IconAnimateSpin v-if="busy === 'moderation'" class="w-4 h-4 spin" />
        <IconEye v-else class="w-4 h-4" />
        <span>Run moderation</span>
      </button>

      <button class="qa-btn" type="button" :disabled="busy === 'sanitize'" @click="runSanitize">
        <IconAnimateSpin v-if="busy === 'sanitize'" class="w-4 h-4 spin" />
        <IconShieldCheck v-else class="w-4 h-4" />
        <span>Sanitize content</span>
      </button>

      <button class="qa-btn" type="button" :disabled="busy === 'purge'" @click="runPurge">
        <IconAnimateSpin v-if="busy === 'purge'" class="w-4 h-4 spin" />
        <IconTrash v-else class="w-4 h-4" />
        <span>Purge temp files</span>
      </button>

      <button class="qa-btn" type="button" @click="goToStudiosController">
        <IconSquares2x2 class="w-4 h-4" />
        <span>Studios controller</span>
      </button>

      <button class="qa-btn accent" type="button" @click="broadcastOpen = true">
        <IconSend class="w-4 h-4" />
        <span>Broadcast</span>
      </button>
    </div>

    <!-- Backup password modal -->
    <div v-if="backupOpen" class="qa-overlay" @click.self="backupOpen = false">
      <div class="qa-modal" role="dialog" aria-modal="true" aria-label="Create encrypted backup">
        <header class="qa-modal-head">
          <h4 class="qa-modal-title">Create backup</h4>
          <button class="qa-close" type="button" @click="backupOpen = false" aria-label="Close">×</button>
        </header>
        <div class="qa-field">
          <label class="qa-label" for="dash-backup-password">Archive password</label>
          <input
            id="dash-backup-password"
            v-model="backupPassword"
            class="qa-input"
            type="password"
            autocomplete="off"
            placeholder="Enter a strong password"
            @keyup.enter="runBackup"
          />
        </div>
        <footer class="qa-modal-foot">
          <button class="qa-btn" type="button" @click="backupOpen = false">Cancel</button>
          <button class="qa-btn accent" type="button" :disabled="!backupPassword || busy === 'backup'" @click="runBackup">
            <IconAnimateSpin v-if="busy === 'backup'" class="w-4 h-4 spin" />
            <IconArchiveBox v-else class="w-4 h-4" />
            <span>Create backup</span>
          </button>
        </footer>
      </div>
    </div>

    <!-- Broadcast modal -->
    <div v-if="broadcastOpen" class="qa-overlay" @click.self="broadcastOpen = false">
      <div class="qa-modal" role="dialog" aria-modal="true" aria-label="Broadcast message to all users">
        <header class="qa-modal-head">
          <h4 class="qa-modal-title">Broadcast message</h4>
          <button class="qa-close" type="button" @click="broadcastOpen = false" aria-label="Close">×</button>
        </header>
        <textarea
          v-model="broadcastText"
          class="qa-textarea"
          rows="4"
          placeholder="Message to send to every connected user…"
        ></textarea>
        <footer class="qa-modal-foot">
          <button class="qa-btn" type="button" @click="broadcastOpen = false">Cancel</button>
          <button class="qa-btn accent" type="button" :disabled="!broadcastText.trim() || busy === 'broadcast'" @click="runBroadcast">
            <IconAnimateSpin v-if="busy === 'broadcast'" class="w-4 h-4 spin" />
            <IconSend v-else class="w-4 h-4" />
            <span>Send</span>
          </button>
        </footer>
      </div>
    </div>
  </section>
</template>

<script setup>
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import { useAdminStore } from '../../stores/admin';
import { useUiStore } from '../../stores/ui';
import IconSquares2x2 from '../../assets/icons/IconSquares2x2.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconArchiveBox from '../../assets/icons/IconArchiveBox.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';
import IconFileText from '../../assets/icons/IconFileText.vue';
import IconEye from '../../assets/icons/IconEye.vue';
import IconShieldCheck from '../../assets/icons/IconShieldCheck.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconSend from '../../assets/icons/IconSend.vue';

const adminStore = useAdminStore();
const uiStore = useUiStore();
const router = useRouter();

function goToStudiosController() {
  router.push({ name: 'Admin', query: { section: 'studios_controller' } });
}

const busy = ref(null);
const backupOpen = ref(false);
const backupPassword = ref('');
const broadcastOpen = ref(false);
const broadcastText = ref('');

// Run one action at a time, always releasing the busy flag.
async function withBusy(action, fn) {
  if (busy.value) return;
  busy.value = action;
  try {
    await fn();
  } catch (e) {
    uiStore.addNotification('Action failed. Check the task log for details.', 'error');
  } finally {
    busy.value = null;
  }
}

async function runBackup() {
  const password = backupPassword.value;
  if (!password) {
    uiStore.addNotification('Please set a password for the backup archive.', 'warning');
    return;
  }
  await withBusy('backup', async () => {
    await adminStore.createBackup(password);
    backupPassword.value = '';
    backupOpen.value = false;
    uiStore.addNotification('Backup task started.', 'success');
  });
}

async function runAnalyzeLogs() {
  await withBusy('logs', () => adminStore.analyzeSystemLogs());
}

async function runModeration() {
  await withBusy('moderation', async () => {
    await adminStore.triggerBatchModeration();
    uiStore.addNotification('Moderation task started.', 'info');
  });
}

async function runSanitize() {
  await withBusy('sanitize', async () => {
    await adminStore.sanitizeDatabase();
    uiStore.addNotification('Content sanitization task started.', 'info');
  });
}

async function runPurge() {
  await withBusy('purge', async () => {
    await adminStore.purgeUnusedUploads();
    uiStore.addNotification('Temp-file purge started.', 'info');
  });
}

async function runBroadcast() {
  const message = broadcastText.value.trim();
  if (!message) return;
  await withBusy('broadcast', async () => {
    await adminStore.broadcastMessage(message);
    broadcastText.value = '';
    broadcastOpen.value = false;
    uiStore.addNotification('Broadcast sent.', 'success');
  });
}
</script>

<style scoped>
.qa-card { border: 1px solid var(--border-color, #e2e8f0); border-radius: 14px; background: var(--bg-secondary, #fff); overflow: hidden; }
.qa-head { padding: 16px 20px; border-bottom: 1px solid var(--border-color, #f1f5f9); }
.qa-title { display: inline-flex; align-items: center; gap: 10px; min-width: 0; margin: 0; font-size: .88rem; font-weight: 700; color: var(--text-primary, #1e293b); }
.qa-title > svg {
  flex-shrink: 0;
  box-sizing: content-box;
  width: 15px; height: 15px;
  padding: 6px;
  border-radius: 8px;
  background: var(--bg-hover, #f1f5f9);
  color: var(--accent-color, #6366f1);
}
.qa-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; padding: 14px 16px 16px; }
.qa-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  padding: 9px 12px; border-radius: 9px;
  border: 1px solid var(--border-color, #e2e8f0);
  background: var(--bg-primary, #f8fafc);
  color: var(--text-primary, #334155);
  font-size: .78rem; font-weight: 600; cursor: pointer;
  transition: background .15s ease, border-color .15s ease;
}
.qa-btn:hover { background: var(--bg-hover, #f1f5f9); }
.qa-btn:disabled { opacity: .55; cursor: default; }
.qa-btn.accent { background: var(--accent-color, #6366f1); border-color: transparent; color: #fff; }
.qa-btn.accent:hover { filter: brightness(1.05); }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

.qa-overlay { position: fixed; inset: 0; z-index: 60; display: flex; align-items: center; justify-content: center; padding: 16px; background: rgba(15, 23, 42, .45); }
.qa-modal { width: 100%; max-width: 460px; border-radius: 14px; background: var(--bg-secondary, #fff); border: 1px solid var(--border-color, #e2e8f0); box-shadow: 0 20px 50px rgba(15, 23, 42, .25); overflow: hidden; }
.qa-modal-head { display: flex; align-items: center; justify-content: space-between; padding: 12px 16px; border-bottom: 1px solid var(--border-color, #f1f5f9); }
.qa-modal-title { margin: 0; font-size: .9rem; font-weight: 700; color: var(--text-primary, #1e293b); }
.qa-close { background: none; border: none; font-size: 1.2rem; line-height: 1; color: var(--text-secondary, #64748b); cursor: pointer; }
.qa-textarea { width: 100%; padding: 12px 16px; border: none; outline: none; resize: vertical; font-family: inherit; font-size: .85rem; background: transparent; color: var(--text-primary, #1e293b); }
.qa-field { display: flex; flex-direction: column; gap: 6px; padding: 14px 16px; }
.qa-label { font-size: .72rem; font-weight: 700; color: var(--text-secondary, #64748b); }
.qa-input {
  width: 100%; padding: 9px 12px; border-radius: 9px;
  border: 1px solid var(--border-color, #e2e8f0);
  background: var(--bg-primary, #fff);
  color: var(--text-primary, #1e293b);
  font-size: .85rem; font-family: inherit;
}
.qa-input:focus { outline: 2px solid var(--accent-color, #6366f1); outline-offset: 1px; }
.qa-modal-foot { display: flex; justify-content: flex-end; gap: 8px; padding: 10px 16px 14px; border-top: 1px solid var(--border-color, #f1f5f9); }
</style>

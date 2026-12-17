
<script setup>
import { ref, onMounted, computed } from 'vue';
import apiClient from '../../services/api';
import { useUiStore } from '../../stores/ui';
import IconPlus from '../../assets/icons/IconPlus.vue';
import IconRefresh from '../../assets/icons/IconRefresh.vue';
import IconTrash from '../../assets/icons/IconTrash.vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconSend from '../../assets/icons/IconSend.vue';
import IconMail from '../../assets/icons/IconMail.vue';
import IconPencil from '../../assets/icons/IconPencil.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconXCircle from '../../assets/icons/IconXCircle.vue';
import IconEye from '../../assets/icons/IconEye.vue';
import IconClock from '../../assets/icons/IconClock.vue';
import IconCopy from '../../assets/icons/IconCopy.vue';
import IconUserGroup from '../../assets/icons/IconUserGroup.vue';

const uiStore = useUiStore();
const API_BASE = '/api/admin/email-marketing';

// --- Tabs -------------------------------------------------------------
const activeTab = ref('compose'); // compose | history | topics

// --- Shared data ------------------------------------------------------
const proposals = ref([]);
const history = ref([]);
const topics = ref([]);
const loading = ref(false);
const busy = ref(false);

// --- Form state -------------------------------------------------------
const editingId = ref(null);
const formTitle = ref('');
const formContent = ref('');
const formSourceTopic = ref('');

// Recipient targeting
const allRecipients = ref([]);
const recipientsLoading = ref(false);
const targetMode = ref('all'); // all | optin | pick
const pickedIds = ref([]);
const recipientSearch = ref('');

// AI generation
const aiTopic = ref('');
const aiTone = ref('professional');
const aiInstructions = ref('');
const generating = ref(false);

// Preview
const previewMode = ref('rendered'); // rendered | html

// --- History drill-down ----------------------------------------------
const viewingHistory = ref(null);
const viewingHistoryDetail = ref(null);

// --- Topics -----------------------------------------------------------
const newTopic = ref('');

// --- Derived ----------------------------------------------------------
const eligibleRecipients = computed(() => {
  return allRecipients.value.filter(r => r.has_email);
});

const targetCount = computed(() => {
  if (targetMode.value === 'optin') {
    return eligibleRecipients.value.filter(r => r.receive_notification_emails).length;
  }
  if (targetMode.value === 'pick') {
    return pickedIds.value.length;
  }
  return eligibleRecipients.value.length;
});

const filteredRecipients = computed(() => {
  const q = recipientSearch.value.trim().toLowerCase();
  if (!q) return allRecipients.value;
  return allRecipients.value.filter(
    r =>
      (r.username || '').toLowerCase().includes(q) ||
      (r.email || '').toLowerCase().includes(q)
  );
});

const canSend = computed(() => {
  return (
    formTitle.value.trim().length > 0 &&
    formContent.value.trim().length > 0 &&
    targetCount.value > 0 &&
    !busy.value
  );
});

// --- Helpers ----------------------------------------------------------
async function handleApiCall(fn, { errorMessage = 'Operation failed' } = {}) {
  try {
    return await fn();
  } catch (e) {
    const msg = e?.response?.data?.detail || e?.message || errorMessage;
    uiStore.addNotification(msg, 'error');
    throw e;
  }
}

function fmtDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '—';
  return d.toLocaleString();
}

function resetForm() {
  editingId.value = null;
  formTitle.value = '';
  formContent.value = '';
  formSourceTopic.value = '';
  targetMode.value = 'all';
  pickedIds.value = [];
  recipientSearch.value = '';
  previewMode.value = 'rendered';
}

// --- Loaders ----------------------------------------------------------
async function loadProposals() {
  const { data } = await apiClient.get(`${API_BASE}/proposals`);
  proposals.value = data || [];
}

async function loadHistory() {
  const { data } = await apiClient.get(`${API_BASE}/history`);
  history.value = data || [];
}

async function loadTopics() {
  const { data } = await apiClient.get(`${API_BASE}/topics`);
  topics.value = data || [];
}

async function loadRecipients() {
  recipientsLoading.value = true;
  try {
    const { data } = await apiClient.get(`${API_BASE}/recipients`);
    allRecipients.value = data || [];
  } finally {
    recipientsLoading.value = false;
  }
}

async function refreshAll() {
  loading.value = true;
  try {
    await Promise.all([loadProposals(), loadHistory(), loadTopics(), loadRecipients()]);
  } catch (e) {
    // errors surfaced by helper
  } finally {
    loading.value = false;
  }
}

// --- Draft (proposal) CRUD -------------------------------------------
async function saveProposal() {
  if (!formTitle.value.trim() || !formContent.value.trim()) {
    uiStore.addNotification('Title and content are required.', 'error');
    return;
  }
  busy.value = true;
  try {
    if (editingId.value) {
      await handleApiCall(
        () =>
          apiClient.put(`${API_BASE}/proposals/${editingId.value}`, {
            title: formTitle.value,
            content: formContent.value,
          }),
        { errorMessage: 'Failed to update draft.' }
      );
      uiStore.addNotification('Draft updated.', 'success');
    } else {
      await handleApiCall(
        () =>
          apiClient.post(`${API_BASE}/proposals`, {
            title: formTitle.value,
            content: formContent.value,
            source_topic: formSourceTopic.value || null,
          }),
        { errorMessage: 'Failed to create draft.' }
      );
      uiStore.addNotification('Draft saved.', 'success');
    }
    await loadProposals();
  } finally {
    busy.value = false;
  }
}

function loadProposalIntoForm(p) {
  editingId.value = p.id;
  formTitle.value = p.title || '';
  formContent.value = p.content || '';
  formSourceTopic.value = p.source_topic || '';
  activeTab.value = 'compose';
}

function newDraft() {
  resetForm();
  uiStore.addNotification('New draft started.', 'info');
}

async function deleteProposal(p) {
  if (!confirm(`Delete draft "${p.title}"?`)) return;
  await handleApiCall(() => apiClient.delete(`${API_BASE}/proposals/${p.id}`), {
    errorMessage: 'Failed to delete draft.',
  });
  await loadProposals();
}

// --- AI generation ----------------------------------------------------
async function generateWithAi() {
  if (!aiTopic.value.trim()) {
    uiStore.addNotification('Enter a topic for the AI to write about.', 'error');
    return;
  }
  generating.value = true;
  try {
    const { data } = await handleApiCall(
      () =>
        apiClient.post(`${API_BASE}/generate-proposal`, {
          topic: aiTopic.value,
          tone: aiTone.value,
          additional_instructions: aiInstructions.value,
        }),
      { errorMessage: 'AI generation failed.' }
    );
    formTitle.value = data.subject || formTitle.value;
    formContent.value = data.body || formContent.value;
    formSourceTopic.value = aiTopic.value;
    uiStore.addNotification('Content generated. Review in the preview.', 'success');
  } finally {
    generating.value = false;
  }
}

// --- Sending ----------------------------------------------------------
async function sendCampaign(proposalId) {
  const payload = {
    recipient_mode: targetMode.value,
    recipient_ids: targetMode.value === 'pick' ? pickedIds.value : null,
  };
  if (targetCount.value === 0) {
    uiStore.addNotification('No recipients selected.', 'error');
    return;
  }
  if (!confirm(`Send "${formTitle.value}" to ${targetCount.value} recipient(s)?`)) return;

  busy.value = true;
  try {
    const { data } = await handleApiCall(
      () => apiClient.post(`${API_BASE}/proposals/${proposalId}/send`, payload),
      { errorMessage: 'Failed to start campaign.' }
    );
    uiStore.addNotification('Campaign is being sent in the background.', 'success');
    viewingHistory.value = data;
    activeTab.value = 'history';
    await Promise.all([loadProposals(), loadHistory()]);
  } finally {
    busy.value = false;
  }
}

async function sendSavedDraft(p) {
  // Send an existing proposal using default 'all' recipients
  if (!confirm(`Send saved draft "${p.title}" to all eligible users?`)) return;
  busy.value = true;
  try {
    const { data } = await handleApiCall(
      () =>
        apiClient.post(`${API_BASE}/proposals/${p.id}/send`, {
          recipient_mode: 'all',
          recipient_ids: null,
        }),
      { errorMessage: 'Failed to start campaign.' }
    );
    uiStore.addNotification('Campaign started.', 'success');
    viewingHistory.value = data;
    activeTab.value = 'history';
    await Promise.all([loadProposals(), loadHistory()]);
  } finally {
    busy.value = false;
  }
}

async function resendHistory(h) {
  if (!confirm(`Resend "${h.title}" to recipients who have not received it yet?`)) return;
  busy.value = true;
  try {
    const { data } = await handleApiCall(
      () => apiClient.post(`${API_BASE}/proposals/${h.id}/resend`),
      { errorMessage: 'Failed to resend.' }
    );
    uiStore.addNotification('Resend started.', 'success');
    await loadHistory();
  } finally {
    busy.value = false;
  }
}

// --- History detail / reuse / delete ---------------------------------
async function openHistory(h) {
  viewingHistory.value = h;
  viewingHistoryDetail.value = null;
  try {
    const { data } = await apiClient.get(`${API_BASE}/history/${h.id}`);
    viewingHistoryDetail.value = data;
  } catch (e) {
    uiStore.addNotification('Could not load campaign details.', 'error');
  }
}

async function reuseAsTemplate(h) {
  await handleApiCall(() => apiClient.post(`${API_BASE}/history/${h.id}/reuse`), {
    errorMessage: 'Could not reuse template.',
  });
  const { data } = await apiClient.get(`${API_BASE}/history/${h.id}`);
  resetForm();
  formTitle.value = data.title || '';
  formContent.value = data.content || '';
  activeTab.value = 'compose';
  uiStore.addNotification('Template loaded into composer.', 'success');
}

async function deleteHistory(h) {
  if (!confirm(`Delete sent campaign "${h.title}" from history?`)) return;
  await handleApiCall(() => apiClient.delete(`${API_BASE}/history/${h.id}`), {
    errorMessage: 'Could not delete history entry.',
  });
  if (viewingHistory.value?.id === h.id) {
    viewingHistory.value = null;
    viewingHistoryDetail.value = null;
  }
  await loadHistory();
}

// --- Topics -----------------------------------------------------------
async function addTopic() {
  if (!newTopic.value.trim()) return;
  await handleApiCall(() => apiClient.post(`${API_BASE}/topics`, { topic: newTopic.value }), {
    errorMessage: 'Could not add topic.',
  });
  newTopic.value = '';
  await loadTopics();
}

async function removeTopic(t) {
  if (!confirm(`Remove topic "${t.topic}"?`)) return;
  await handleApiCall(() => apiClient.delete(`${API_BASE}/topics/${t.id}`), {
    errorMessage: 'Could not remove topic.',
  });
  await loadTopics();
}

function useTopicAsAiTopic(t) {
  aiTopic.value = t.topic;
  activeTab.value = 'compose';
}

// --- Lifecycle --------------------------------------------------------
onMounted(() => {
  refreshAll();
});
</script>

<template>
  <div class="email-marketing-container">
    <!-- Header -->
    <div class="em-header">
      <div class="em-header-left">
        <h2>📧 Email Marketing</h2>
        <p class="em-subtitle">Compose, send and reuse campaigns to your users.</p>
      </div>
      <div class="em-header-right">
        <button class="btn-secondary" :disabled="loading" @click="refreshAll">
          <IconRefresh :spin="loading" /> Refresh
        </button>
      </div>
    </div>

    <!-- Tabs -->
    <div class="em-tabs">
      <button :class="{ active: activeTab === 'compose' }" @click="activeTab = 'compose'">
        ✍️ Compose
      </button>
      <button :class="{ active: activeTab === 'history' }" @click="activeTab = 'history'">
        📜 Sent History ({{ history.length }})
      </button>
      <button :class="{ active: activeTab === 'topics' }" @click="activeTab = 'topics'">
        🏷️ Topics
      </button>
    </div>

    <!-- ============================================================ -->
    <!-- COMPOSE TAB                                                  -->
    <!-- ============================================================ -->
    <div v-if="activeTab === 'compose'" class="em-compose-grid">
      <!-- LEFT: Composer -->
      <div class="em-panel">
        <div class="em-panel-head">
          <h3>{{ editingId ? 'Edit Draft' : 'New Campaign' }}</h3>
          <button class="btn-secondary small" @click="newDraft">＋ New</button>
        </div>

        <!-- AI assist -->
        <div class="em-ai-block">
          <div class="em-ai-row">
            <input
              v-model="aiTopic"
              placeholder="AI topic (e.g. scheduled maintenance notice)"
              class="em-input grow"
            />
            <select v-model="aiTone" class="em-input" style="width: 140px">
              <option value="professional">Professional</option>
              <option value="friendly">Friendly</option>
              <option value="urgent">Urgent</option>
              <option value="casual">Casual</option>
            </select>
          </div>
          <input
            v-model="aiInstructions"
            placeholder="Extra instructions (optional)"
            class="em-input"
          />
          <button class="btn-primary" :disabled="generating" @click="generateWithAi">
            <IconSparkles /> {{ generating ? 'Generating…' : 'Enhance with AI' }}
          </button>
        </div>

        <input
          v-model="formTitle"
          placeholder="Subject"
          class="em-input"
          style="margin-top: 12px"
        />
        <textarea
          v-model="formContent"
          placeholder="Email body (HTML allowed — e.g. <p>Hello <strong>@username</strong>,</p>)"
          class="em-textarea"
          rows="12"
        ></textarea>

        <div class="em-actions">
          <button class="btn-secondary" :disabled="busy" @click="saveProposal">
            Save Draft
          </button>
          <button
            v-if="editingId"
            class="btn-primary"
            :disabled="!canSend"
            @click="sendCampaign(editingId)"
          >
            <IconSend /> Send Campaign ({{ targetCount }})
          </button>
        </div>
      </div>

      <!-- RIGHT: Preview + Targeting -->
      <div class="em-panel">
        <div class="em-panel-head">
          <h3>Preview</h3>
          <div class="em-toggle">
            <button
              :class="{ active: previewMode === 'rendered' }"
              @click="previewMode = 'rendered'"
            >
              <IconEye /> Rendered
            </button>
            <button
              :class="{ active: previewMode === 'html' }"
              @click="previewMode = 'html'"
            >
              HTML
            </button>
          </div>
        </div>
        <div v-if="previewMode === 'rendered'" class="em-preview">
          <iframe
            :srcdoc="`<div style='font-family: sans-serif; padding: 16px;'>${formContent || '<em>No content yet…</em>'}</div>`"
            title="Email preview"
          ></iframe>
        </div>
        <pre v-else class="em-code">{{ formContent || '// No content yet' }}</pre>

        <!-- Recipient targeting -->
        <div class="em-panel-subhead">
          <h4><IconUserGroup /> Recipients ({{ targetCount }})</h4>
        </div>
        <div class="em-recipient-controls">
          <label><input type="radio" value="all" v-model="targetMode" /> All eligible ({{ eligibleRecipients.length }})</label>
          <label>
            <input type="radio" value="optin" v-model="targetMode" />
            Opt-in only ({{ eligibleRecipients.filter(r => r.receive_notification_emails).length }})
          </label>
          <label><input type="radio" value="pick" v-model="targetMode" /> Pick individual users</label>
        </div>

        <div v-if="targetMode === 'pick'" class="em-picker">
          <input
            v-model="recipientSearch"
            class="em-input"
            placeholder="Search by username or email…"
          />
          <div class="em-picker-list">
            <label v-for="r in filteredRecipients" :key="r.id" class="em-picker-item">
              <input type="checkbox" :value="r.id" v-model="pickedIds" :disabled="!r.has_email" />
              <span>{{ r.username }}</span>
              <span class="em-muted">{{ r.email || 'no email' }}</span>
            </label>
          </div>
        </div>
      </div>
    </div>

    <!-- ============================================================ -->
    <!-- HISTORY TAB                                                  -->
    <!-- ============================================================ -->
    <div v-if="activeTab === 'history'" class="em-panel">
      <div class="em-panel-head">
        <h3>Sent History</h3>
        <button class="btn-secondary small" :disabled="loading" @click="loadHistory">
          <IconRefresh :spin="loading" />
        </button>
      </div>

      <div v-if="history.length === 0" class="em-empty">No campaigns sent yet.</div>
      <div v-else class="em-table-wrap">
        <table class="em-table">
          <thead>
            <tr>
              <th>Subject</th>
              <th>Sent</th>
              <th>Recipients</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="h in history" :key="h.id">
              <td class="em-title-cell">{{ h.title }}</td>
              <td>{{ fmtDate(h.sent_at) }}</td>
              <td>{{ h.recipients_count }}</td>
              <td>
                <span class="em-status" :class="h.status">{{ h.status }}</span>
              </td>
              <td class="em-actions-cell">
                <button class="btn-icon" title="View" @click="openHistory(h)">
                  <IconEye />
                </button>
                <button class="btn-icon" title="Reuse as template" @click="reuseAsTemplate(h)">
                  <IconCopy />
                </button>
                <button class="btn-icon" title="Resend to new users" @click="resendHistory(h)">
                  <IconSend />
                </button>
                <button class="btn-icon danger" title="Delete" @click="deleteHistory(h)">
                  <IconTrash />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- History detail -->
      <div v-if="viewingHistory" class="em-history-detail">
        <div class="em-panel-head">
          <h3>{{ viewingHistory.title }}</h3>
          <button class="btn-secondary small" @click="viewingHistory = null">Close</button>
        </div>
        <p class="em-muted">
          Sent: {{ fmtDate(viewingHistory.sent_at) }} · Recipients:
          {{ viewingHistory.recipients_count }}
        </p>
        <div class="em-preview">
          <iframe
            :srcdoc="`<div style='font-family: sans-serif; padding: 16px;'>${viewingHistory.content}</div>`"
            title="Sent email preview"
          ></iframe>
        </div>
        <div v-if="viewingHistoryDetail?.recipient_log?.length" class="em-recipient-log">
          <h4>Delivery log</h4>
          <ul>
            <li
              v-for="entry in viewingHistoryDetail.recipient_log"
              :key="entry.email || entry.username"
              :class="entry.ok ? 'ok' : 'err'"
            >
              <IconCheckCircle v-if="entry.ok" />
              <IconXCircle v-else />
              {{ entry.username }} — {{ entry.email }}
              <span v-if="!entry.ok" class="em-muted">({{ entry.error }})</span>
            </li>
          </ul>
        </div>
      </div>
    </div>

    <!-- ============================================================ -->
    <!-- TOPICS TAB                                                   -->
    <!-- ============================================================ -->
    <div v-if="activeTab === 'topics'" class="em-panel">
      <div class="em-panel-head">
        <h3>Topics</h3>
      </div>
      <div class="em-topic-add">
        <input v-model="newTopic" class="em-input grow" placeholder="New topic…" @keyup.enter="addTopic" />
        <button class="btn-primary" @click="addTopic"><IconPlus /> Add</button>
      </div>
      <div v-if="topics.length === 0" class="em-empty">No topics yet.</div>
      <ul class="em-topic-list">
        <li v-for="t in topics" :key="t.id">
          <span>{{ t.topic }}</span>
          <div class="em-actions-cell">
            <button class="btn-icon" title="Use as AI topic" @click="useTopicAsAiTopic(t)">
              <IconSparkles />
            </button>
            <button class="btn-icon danger" title="Remove" @click="removeTopic(t)">
              <IconTrash />
            </button>
          </div>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.email-marketing-container {
  padding: 20px;
  color: var(--text-primary, #f3f4f6);
  max-width: 1400px;
  margin: 0 auto;
}
.em-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 16px;
}
.em-header h2 {
  margin: 0;
  font-size: 1.5rem;
}
.em-subtitle {
  margin: 4px 0 0;
  font-size: 0.875rem;
  color: var(--text-secondary, #9ca3af);
}
.em-tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--border-color, #374151);
}
.em-tabs button {
  background: none;
  border: none;
  color: var(--text-secondary, #9ca3af);
  padding: 8px 14px;
  cursor: pointer;
  border-bottom: 2px solid transparent;
  font-size: 0.9rem;
}
.em-tabs button.active {
  color: var(--text-primary, #f3f4f6);
  border-bottom-color: #6366f1;
}
.em-compose-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
@media (max-width: 900px) {
  .em-compose-grid {
    grid-template-columns: 1fr;
  }
}
.em-panel {
  background: var(--bg-secondary, #1f2937);
  border: 1px solid var(--border-color, #374151);
  border-radius: 10px;
  padding: 16px;
}
.em-panel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}
.em-panel-head h3 {
  margin: 0;
  font-size: 1.05rem;
}
.em-ai-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: rgba(99, 102, 241, 0.08);
  border: 1px dashed rgba(99, 102, 241, 0.5);
  border-radius: 8px;
  padding: 10px;
}
.em-ai-row {
  display: flex;
  gap: 8px;
}
.em-input {
  background: var(--bg-tertiary, #111827);
  border: 1px solid var(--border-color, #374151);
  border-radius: 6px;
  padding: 8px 10px;
  color: var(--text-primary, #f3f4f6);
  font-size: 0.9rem;
}
.em-input.grow {
  flex: 1;
}
.em-textarea {
  width: 100%;
  margin-top: 8px;
  background: var(--bg-tertiary, #111827);
  border: 1px solid var(--border-color, #374151);
  border-radius: 6px;
  padding: 10px;
  color: var(--text-primary, #f3f4f6);
  font-family: 'Fira Code', monospace;
  font-size: 0.85rem;
  resize: vertical;
}
.em-actions {
  display: flex;
  gap: 8px;
  margin-top: 12px;
  justify-content: flex-end;
}
.btn-primary,
.btn-secondary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border-radius: 6px;
  padding: 8px 14px;
  font-size: 0.875rem;
  cursor: pointer;
  border: 1px solid transparent;
}
.btn-primary {
  background: #6366f1;
  color: white;
}
.btn-primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.btn-secondary {
  background: transparent;
  border-color: var(--border-color, #374151);
  color: var(--text-primary, #f3f4f6);
}
.btn-secondary.small {
  padding: 5px 10px;
  font-size: 0.8rem;
}
.em-toggle {
  display: flex;
  gap: 4px;
}
.em-toggle button {
  background: transparent;
  border: 1px solid var(--border-color, #374151);
  border-radius: 6px;
  padding: 4px 10px;
  color: var(--text-secondary, #9ca3af);
  cursor: pointer;
  font-size: 0.8rem;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.em-toggle button.active {
  background: #6366f1;
  color: white;
}
.em-preview {
  border: 1px solid var(--border-color, #374151);
  border-radius: 8px;
  overflow: hidden;
  height: 260px;
  background: white;
}
.em-preview iframe {
  width: 100%;
  height: 100%;
  border: none;
}
.em-code {
  background: #111827;
  border-radius: 8px;
  padding: 10px;
  height: 260px;
  overflow: auto;
  font-size: 0.8rem;
  white-space: pre-wrap;
}
.em-panel-subhead {
  margin-top: 16px;
}
.em-panel-subhead h4 {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0 0 8px;
  font-size: 0.95rem;
}
.em-recipient-controls {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.85rem;
}
.em-picker {
  margin-top: 8px;
}
.em-picker-list {
  max-height: 200px;
  overflow: auto;
  margin-top: 6px;
  border: 1px solid var(--border-color, #374151);
  border-radius: 6px;
}
.em-picker-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-bottom: 1px solid var(--border-color, #374151);
  font-size: 0.85rem;
}
.em-picker-item:last-child {
  border-bottom: none;
}
.em-muted {
  color: var(--text-secondary, #9ca3af);
  font-size: 0.8rem;
  margin-left: auto;
}
.em-empty {
  text-align: center;
  padding: 24px;
  color: var(--text-secondary, #9ca3af);
}
.em-table-wrap {
  overflow-x: auto;
}
.em-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.85rem;
}
.em-table th,
.em-table td {
  text-align: left;
  padding: 8px 10px;
  border-bottom: 1px solid var(--border-color, #374151);
}
.em-title-cell {
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.em-actions-cell {
  display: flex;
  gap: 4px;
  justify-content: flex-end;
}
.btn-icon {
  background: transparent;
  border: 1px solid var(--border-color, #374151);
  border-radius: 5px;
  padding: 4px 6px;
  color: var(--text-secondary, #9ca3af);
  cursor: pointer;
}
.btn-icon:hover:not(:disabled) {
  color: var(--text-primary, #e5e7eb);
  border-color: var(--primary-accent, #6366f1);
}
.btn-icon:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.btn-icon.danger:hover:not(:disabled) {
  color: #f87171;
  border-color: #f87171;
}
</style>

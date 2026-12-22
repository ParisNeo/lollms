
<!-- START FILE: frontend/webui/src/components/modals/AppInstallModal.vue -->
<script setup>
import { ref, computed, watch } from 'vue';
import { useUiStore } from '../../stores/ui';
import { useAdminStore } from '../../stores/admin';
import GenericModal from './GenericModal.vue';
import IconCheckCircle from '../../assets/icons/IconCheckCircle.vue';
import IconXMark from '../../assets/icons/IconXMark.vue';
import IconAnimateSpin from '../../assets/icons/IconAnimateSpin.vue';

const uiStore = useUiStore();
const adminStore = useAdminStore();

const props = computed(() => uiStore.modalData('appInstall'));
const app = computed(() => props.value?.app);
const installType = computed(() => props.value?.type);

// Applications are now hosted by the main LoLLMs server (single origin,
// served under /apps/<owner>/<slug>). They no longer spawn a per-app process,
// so port, autostart and standalone authentication are irrelevant for apps.
// Only MCP servers still run as an isolated process and keep those options.
const isMcp = computed(() => installType.value === 'mcps');

const port = ref(null);
const autostart = ref(false);
const authentication_type = ref('none');
const sso_redirect_uri = ref('');

const isLoading = ref(false);
const isVerifyingPort = ref(false);
const portStatus = ref('unchecked');

watch(app, async (newApp) => {
    if (!newApp) return;

    port.value = null;
    portStatus.value = 'unchecked';
    autostart.value = newApp.autostart ?? false;
    authentication_type.value = newApp.authentication_type || 'none';
    sso_redirect_uri.value = newApp.sso_redirect_uri || '';
    isLoading.value = false;

    if (!isMcp.value) {
        portStatus.value = 'not-required';
        return;
    }

    isVerifyingPort.value = true;
    try {
        const nextPort = await adminStore.fetchNextAvailablePort();
        port.value = nextPort;
        portStatus.value = 'available';
    } catch (error) {
        port.value = 9601;
    } finally {
        isVerifyingPort.value = false;
    }
}, { immediate: true });

watch(port, () => {
    if (isMcp.value) portStatus.value = 'unchecked';
});

async function verifyPort() {
    if (!port.value) {
        uiStore.addNotification('Please enter a port number.', 'warning');
        return;
    }
    isVerifyingPort.value = true;
    try {
        const availablePort = await adminStore.fetchNextAvailablePort(port.value);
        if (availablePort === port.value) {
            portStatus.value = 'available';
        } else {
            portStatus.value = 'unavailable';
        }
    } catch (error) {
        portStatus.value = 'unavailable';
    } finally {
        isVerifyingPort.value = false;
    }
}

async function handleInstall() {
    if (!app.value) {
        return;
    }

    if (isMcp.value && portStatus.value !== 'available') {
        uiStore.addNotification('Please verify an available port before installing.', 'warning');
        return;
    }

    isLoading.value = true;

    const payload = {
        repository: app.value.repository,
        folder_name: app.value.folder_name,
    };

    // Only MCP servers need process-level configuration.
    if (isMcp.value) {
        payload.port = port.value;
        payload.autostart = autostart.value;
        payload.authentication_type = authentication_type.value;
        payload.sso_redirect_uri = authentication_type.value === 'lollms_sso' ? sso_redirect_uri.value : null;
    }

    try {
        if (isMcp.value) {
            await adminStore.installZooMcp(payload);
        } else {
            await adminStore.installZooApp(payload);
        }

        if (isMcp.value && authentication_type.value === 'lollms_sso') {
            uiStore.addNotification('SSO enabled. A server reboot is recommended after configuring SSO endpoints.', 'warning', 12000);
        }

        uiStore.closeModal('appInstall');
    } catch (error) {
        // Error handled globally
    } finally {
        isLoading.value = false;
    }
}

function handleClose() {
    if (isLoading.value) return;
    uiStore.closeModal('appInstall');
}
</script>

<template>
    <GenericModal
        v-if="app"
        modalName="appInstall"
        title="Install"
        @close="handleClose"
    >
        <div class="app-install">
            <!-- Application: served by the main platform, no port needed -->
            <template v-if="!isMcp">
                <div class="install-app-card">
                    <div class="app-avatar" v-if="app.icon_url || app.icon">
                        <img :src="app.icon_url || app.icon" :alt="app.name" />
                    </div>
                    <div class="app-summary">
                        <h3 class="app-name">{{ app.name || app.folder_name }}</h3>
                        <p v-if="app.description" class="app-description">{{ app.description }}</p>
                        <p v-if="app.version" class="app-version">v{{ app.version }}</p>
                    </div>
                </div>

                <div class="install-note">
                    <IconCheckCircle class="note-icon" />
                    <div>
                        <p class="note-title">Ready to install</p>
                        <p class="note-body">
                            This app will be added to your Apps Studio and served directly by the
                            LoLLMs server. No extra port or background service is required — you can
                            open it right away from your apps library.
                        </p>
                    </div>
                </div>
            </template>

            <!-- MCP server: still a standalone process, needs port/auth -->
            <template v-else>
                <p class="install-intro">
                    Configure port allocation, autostart behavior, and security access for
                    <strong>{{ app.name || app.folder_name }}</strong>.
                </p>

                <div class="field-group">
                    <label class="field-label">Network Port Number</label>
                    <div class="port-row">
                        <input
                            v-model.number="port"
                            type="number"
                            class="text-input"
                            :disabled="isLoading"
                            placeholder="e.g. 9601"
                        />
                        <button
                            class="btn-secondary"
                            :disabled="isLoading || isVerifyingPort"
                            @click="verifyPort"
                        >
                            <IconAnimateSpin v-if="isVerifyingPort" class="spin" />
                            <span v-else>Check Port</span>
                        </button>
                    </div>
                    <p v-if="portStatus === 'available'" class="status status-ok">
                        <IconCheckCircle /> Port is available
                    </p>
                    <p v-else-if="portStatus === 'unavailable'" class="status status-bad">
                        <IconXMark /> Port is not available
                    </p>
                </div>

                <div class="toggle-row">
                    <div class="toggle-text">
                        <span class="toggle-title">Launch on System Startup</span>
                        <span class="toggle-sub">Automatically boot this service when the LoLLMs server starts.</span>
                    </div>
                    <label class="switch">
                        <input v-model="autostart" type="checkbox" :disabled="isLoading" />
                        <span class="slider"></span>
                    </label>
                </div>

                <div class="auth-section">
                    <h4 class="section-title">ACCESS &amp; AUTHENTICATION</h4>
                    <div class="field-group">
                        <label class="field-label">Auth Standard</label>
                        <select v-model="authentication_type" class="text-input" :disabled="isLoading">
                            <option value="none">None (Open Local Access)</option>
                            <option value="lollms_sso">LoLLMs SSO</option>
                        </select>
                    </div>
                    <div v-if="authentication_type === 'lollms_sso'" class="field-group">
                        <label class="field-label">SSO Redirect URI</label>
                        <input
                            v-model="sso_redirect_uri"
                            type="text"
                            class="text-input"
                            :disabled="isLoading"
                            placeholder="https://..."
                        />
                    </div>
                </div>
            </template>
        </div>

        <template #footer>
            <button class="btn-secondary" :disabled="isLoading" @click="handleClose">Cancel</button>
            <button class="btn-primary" :disabled="isLoading" @click="handleInstall">
                <IconAnimateSpin v-if="isLoading" class="spin" />
                <span v-else>Confirm &amp; Install</span>
            </button>
        </template>
    </GenericModal>
</template>

<style scoped>
.app-install {
    display: flex;
    flex-direction: column;
    gap: 1rem;
}

.install-intro {
    font-size: 0.9rem;
    color: var(--text-secondary, #555);
    margin: 0;
}

.install-app-card {
    display: flex;
    gap: 1rem;
    align-items: center;
    padding: 0.75rem;
    border: 1px solid var(--border-subtle, #e5e7eb);
    border-radius: 0.5rem;
}

.app-avatar {
    width: 56px;
    height: 56px;
    flex-shrink: 0;
    border-radius: 0.5rem;
    overflow: hidden;
    background: var(--surface-muted, #f3f4f6);
}

.app-avatar img {
    width: 100%;
    height: 100%;
    object-fit: cover;
}

.app-summary {
    min-width: 0;
}

.app-name {
    margin: 0;
    font-size: 1rem;
    font-weight: 600;
}

.app-description {
    margin: 0.25rem 0 0;
    font-size: 0.85rem;
    color: var(--text-secondary, #555);
}

.app-version {
    margin: 0.25rem 0 0;
    font-size: 0.75rem;
    color: var(--text-tertiary, #888);
}

.install-note {
    display: flex;
    gap: 0.75rem;
    padding: 0.75rem;
    border-radius: 0.5rem;
    background: var(--surface-muted, #f3f4f6);
}

.note-icon {
    width: 20px;
    height: 20px;
    flex-shrink: 0;
    color: var(--accent-success, #10b981);
}

.note-title {
    margin: 0;
    font-weight: 600;
    font-size: 0.9rem;
}

.note-body {
    margin: 0.25rem 0 0;
    font-size: 0.85rem;
    color: var(--text-secondary, #555);
    line-height: 1.4;
}

.field-group {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
}

.field-label {
    font-size: 0.8rem;
    font-weight: 600;
    color: var(--text-secondary, #555);
}

.port-row {
    display: flex;
    gap: 0.5rem;
}

.text-input {
    flex: 1;
    padding: 0.5rem 0.65rem;
    border: 1px solid var(--border-subtle, #d1d5db);
    border-radius: 0.4rem;
    font-size: 0.9rem;
    background: var(--surface, #fff);
    color: inherit;
}

.status {
    display: flex;
    align-items: center;
    gap: 0.3rem;
    margin: 0;
    font-size: 0.8rem;
}

.status-ok { color: var(--accent-success, #10b981); }
.status-bad { color: var(--accent-danger, #ef4444); }

.toggle-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 0.75rem;
    border: 1px solid var(--border-subtle, #e5e7eb);
    border-radius: 0.5rem;
}

.toggle-text {
    display: flex;
    flex-direction: column;
}

.toggle-title {
    font-size: 0.9rem;
    font-weight: 600;
}

.toggle-sub {
    font-size: 0.78rem;
    color: var(--text-secondary, #777);
}

.switch {
    position: relative;
    display: inline-block;
    width: 40px;
    height: 22px;
    flex-shrink: 0;
}

.switch input {
    opacity: 0;
    width: 0;
    height: 0;
}

.slider {
    position: absolute;
    inset: 0;
    background: #cbd5e1;
    border-radius: 22px;
    transition: 0.2s;
}

.slider::before {
    content: '';
    position: absolute;
    height: 16px;
    width: 16px;
    left: 3px;
    bottom: 3px;
    background: #fff;
    border-radius: 50%;
    transition: 0.2s;
}

.switch input:checked + .slider {
    background: var(--accent-primary, #6366f1);
}

.switch input:checked + .slider::before {
    transform: translateX(18px);
}

.auth-section {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    padding-top: 0.75rem;
    border-top: 1px solid var(--border-subtle, #e5e7eb);
}

.section-title {
    margin: 0;
    font-size: 0.75rem;
    letter-spacing: 0.05em;
    color: var(--text-tertiary, #888);
}

.btn-primary,
.btn-secondary {
    padding: 0.5rem 1rem;
    border-radius: 0.45rem;
    font-size: 0.9rem;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
}

.btn-primary {
    border: none;
    background: var(--accent-primary, #6366f1);
    color: #fff;
}

.btn-secondary {
    border: 1px solid var(--border-subtle, #d1d5db);
    background: var(--surface, #fff);
    color: inherit;
}

.btn-primary:disabled,
.btn-secondary:disabled {
    opacity: 0.6;
    cursor: not-allowed;
}

.spin {
    animation: spin 1s linear infinite;
}

@keyframes spin {
    to { transform: rotate(360deg); }
}
</style>

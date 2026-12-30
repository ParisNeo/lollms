
<!-- frontend/webui/src/components/settings/McpsSettings.vue -->
<script setup>
import { onMounted, computed } from 'vue';
import { useDataStore } from '../../stores/data';
import { useUiStore } from '../../stores/ui';
import { storeToRefs } from 'pinia';
import McpCard from '../ui/Cards/McpCard.vue';

const dataStore = useDataStore();
const uiStore = useUiStore();

const { userMcps, systemMcps, predefinedMcps, predefinedMcpsMeta } = storeToRefs(dataStore);

onMounted(() => {
    dataStore.fetchMcps();
    dataStore.fetchPredefinedMcps();
});

function handleAddMcp() {
    uiStore.openModal('serviceRegistration', {
        itemType: 'mcp',
        ownerType: 'user',
        onRegistered: dataStore.fetchMcps
    });
}

function handleEditMcp(mcp) {
    uiStore.openModal('serviceRegistration', {
        item: mcp,
        itemType: 'mcp',
        ownerType: 'user',
        onRegistered: dataStore.fetchMcps
    });
}

async function handleDeleteMcp(mcp) {
    const confirmed = await uiStore.showConfirmation({
        title: `Delete MCP '${mcp.name}'?`,
        message: 'This will permanently remove your registered MCP. This action cannot be undone.',
        confirmText: 'Delete'
    });
    if (confirmed) {
        await dataStore.deleteMcp(mcp.id);
    }
}

async function handleEnablePredefined(entry) {
    try {
        await dataStore.installPredefinedMcp(entry.id);
        if (entry.oauth && !entry.connected) {
            await handleConnectPredefined(entry);
        }
    } catch (e) {
        uiStore.addNotification('Could not enable this MCP.', 'error');
    }
}

async function handleConnectPredefined(entry) {
    try {
        const url = await dataStore.beginPredefinedMcpOAuth(entry.id);
        window.open(url, '_blank', 'noopener');
    } catch (e) {
        uiStore.addNotification('Google OAuth is not configured on this server.', 'error');
    }
}

async function handleDisconnectPredefined(entry) {
    try {
        await dataStore.disconnectPredefinedMcp(entry.id);
    } catch (e) {
        uiStore.addNotification('Could not disconnect the account.', 'error');
    }
}

async function handleRemovePredefined(entry) {
    if (!entry.installed) return;
    const confirmed = await uiStore.showConfirmation({
        title: `Remove '${entry.name}'?`,
        message: 'This removes the MCP from your list and revokes the stored tokens.',
        confirmText: 'Remove'
    });
    if (confirmed) {
        if (entry.connected) {
            await handleDisconnectPredefined(entry);
        }
        await dataStore.uninstallPredefinedMcp(entry.id);
    }
}
</script>

<template>
    <div class="space-y-10">
        <!-- Predefined MCPs Section -->
        <div>
            <div class="mb-4">
                <h3 class="text-xl font-semibold leading-6 text-gray-900 dark:text-white">
                    Predefined MCPs
                </h3>
                <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
                    Ready-made integrations. Google Workspace services sign in with your own Google account;
                    tokens are stored in the server's encrypted secret vault.
                </p>
            </div>

            <div v-if="!predefinedMcpsMeta.oauth_configured" class="mb-4 text-sm p-3 rounded-lg bg-amber-50 dark:bg-amber-900/20 text-amber-800 dark:text-amber-200 border border-amber-200 dark:border-amber-800">
                Google OAuth is not configured on this deployment — set
                <code>GOOGLE_CLIENT_ID</code>, <code>GOOGLE_CLIENT_SECRET</code> and
                <code>GOOGLE_REDIRECT_URI</code> to enable Google Workspace integrations.
            </div>
            <div v-if="!predefinedMcpsMeta.secrets_backend_available && predefinedMcpsMeta.secrets_backend_error" class="mb-4 text-sm p-3 rounded-lg bg-amber-50 dark:bg-amber-900/20 text-amber-800 dark:text-amber-200 border border-amber-200 dark:border-amber-800">
                {{ predefinedMcpsMeta.secrets_backend_error }}
            </div>

            <div v-if="predefinedMcps.length === 0" class="text-center p-6 bg-gray-50 dark:bg-gray-800/50 rounded-lg">
                <p class="text-gray-500">No predefined MCPs are available.</p>
            </div>
            <div v-else class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                <div
                    v-for="entry in predefinedMcps"
                    :key="entry.id"
                    class="rounded-lg border border-gray-200 dark:border-gray-700 p-4 bg-white dark:bg-gray-800 flex flex-col gap-3"
                >
                    <div class="flex items-start justify-between gap-2">
                        <div>
                            <h4 class="font-semibold text-gray-900 dark:text-white">{{ entry.name }}</h4>
                            <p class="text-xs text-gray-500 dark:text-gray-400">{{ entry.category }}</p>
                        </div>
                        <div class="flex flex-col items-end gap-1">
                            <span v-if="entry.recommended" class="text-[10px] uppercase tracking-wide px-2 py-0.5 rounded-full bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-200">Recommended</span>
                            <span v-if="entry.connected" class="text-[10px] uppercase tracking-wide px-2 py-0.5 rounded-full bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-200">Connected</span>
                        </div>
                    </div>
                    <p class="text-sm text-gray-600 dark:text-gray-300">{{ entry.description }}</p>
                    <p v-if="entry.account_email" class="text-xs text-gray-500 dark:text-gray-400">Signed in as {{ entry.account_email }}</p>

                    <div class="flex flex-wrap gap-2 mt-auto pt-2">
                        <template v-if="!entry.installed">
                            <button class="btn btn-primary text-sm" :disabled="entry.oauth && (!predefinedMcpsMeta.oauth_configured || !predefinedMcpsMeta.secrets_backend_available)" @click="handleEnablePredefined(entry)">
                                Enable
                            </button>
                        </template>
                        <template v-else>
                            <button v-if="entry.oauth && !entry.connected" class="btn btn-primary text-sm" :disabled="!predefinedMcpsMeta.oauth_configured || !predefinedMcpsMeta.secrets_backend_available" @click="handleConnectPredefined(entry)">
                                Connect
                            </button>
                            <button v-if="entry.oauth && entry.connected" class="btn text-sm" @click="handleDisconnectPredefined(entry)">
                                Disconnect
                            </button>
                            <button class="btn text-sm" @click="handleRemovePredefined(entry)">
                                Remove
                            </button>
                        </template>
                    </div>
                </div>
            </div>
        </div>

        <!-- Personal MCPs Section -->
        <div>
            <div class="flex justify-between items-center mb-4">
                <div>
                    <h3 class="text-xl font-semibold leading-6 text-gray-900 dark:text-white">
                        My Personal MCPs
                    </h3>
                    <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
                        MCPs you have personally registered. They are only visible and usable by you.
                    </p>
                </div>
                <button @click="handleAddMcp" class="btn btn-primary">Register New MCP</button>
            </div>

            <div v-if="userMcps.length === 0" class="text-center p-6 bg-gray-50 dark:bg-gray-800/50 rounded-lg">
                <p class="text-gray-500">You have no personal MCPs registered.</p>
            </div>
            <div v-else class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                <McpCard
                    v-for="mcp in userMcps"
                    :key="mcp.id"
                    :mcp="mcp"
                    is-editable
                    @edit="handleEditMcp"
                    @delete="handleDeleteMcp"
                />
            </div>
        </div>

        <!-- System MCPs Section -->
        <div>
            <div class="mb-4">
                <h3 class="text-xl font-semibold leading-6 text-gray-900 dark:text-white">
                    Available System MCPs
                </h3>
                <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
                    MCPs provided by the administrator for everyone to use.
                </p>
            </div>

            <div v-if="systemMcps.length === 0" class="text-center p-6 bg-gray-50 dark:bg-gray-800/50 rounded-lg">
                <p class="text-gray-500">No system-wide MCPs are currently available.</p>
            </div>
            <div v-else class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                <McpCard
                    v-for="mcp in systemMcps"
                    :key="mcp.id"
                    :mcp="mcp"
                    :is-editable="false"
                />
            </div>
        </div>
    </div>
</template>

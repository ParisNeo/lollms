<script setup>
import { computed, defineAsyncComponent, markRaw } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '../stores/auth';
import PageViewLayout from '../components/layout/PageViewLayout.vue';

// Import Icons
import IconDashboard from '../assets/icons/IconDashboard.vue';
import IconUserGroup from '../assets/icons/IconUserGroup.vue';
import IconCpuChip from '../assets/icons/IconCpuChip.vue';
import IconCog from '../assets/icons/IconCog.vue';
import IconArrowDownTray from '../assets/icons/IconArrowDownTray.vue';
import IconSquares2x2 from '../assets/icons/IconSquares2x2.vue';
import IconMcp from '../assets/icons/IconMcp.vue';
import IconTasks from '../assets/icons/IconTasks.vue';
import IconSparkles from '../assets/icons/IconSparkles.vue';
import IconUserCircle from '../assets/icons/IconUserCircle.vue';
import IconSend from '../assets/icons/IconSend.vue';
import IconServer from '../assets/icons/IconServer.vue';
import IconPhoto from '../assets/icons/IconPhoto.vue';
import IconLollms from '../assets/icons/IconLollms.vue';
import IconHome from '../assets/icons/IconHome.vue';
import IconMicrophone from '../assets/icons/IconMicrophone.vue';
import IconDatabase from '../assets/icons/IconDatabase.vue';
import IconFileText from '../assets/icons/IconFileText.vue';
import IconKey from '../assets/icons/IconKey.vue';
import IconEye from '../assets/icons/IconEye.vue';
import IconCode from '../assets/icons/IconCode.vue';
import IconVideoCamera from '../assets/icons/IconVideoCamera.vue';
import IconSpeakerWave from '../assets/icons/IconSpeakerWave.vue';
import IconShieldCheck from '../assets/icons/IconCheckCircle.vue';
import IconPower from '../assets/icons/IconStopCircle.vue';
import IconError from '../assets/icons/IconError.vue';

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore(); 

const wsConnected = computed(() => authStore.wsConnected); 

const AdminPanel = defineAsyncComponent(() => import('../components/admin/AdminPanel.vue'));

const sections = [
  { type: 'link', id: 'dashboard', name: 'Dashboard', icon: markRaw(IconDashboard) },

  { type: 'divider', label: 'System Monitoring' },
  { type: 'link', id: 'alerts', name: 'Alerts', icon: markRaw(IconError) },
  { type: 'link', id: 'system_load', name: 'System Load', icon: markRaw(IconCpuChip) },
  { type: 'link', id: 'gpu_load', name: 'GPU Load', icon: markRaw(IconCpuChip) },
  { type: 'link', id: 'logs_analysis', name: 'Logs & Analysis', icon: markRaw(IconFileText) },
  { type: 'link', id: 'requirements', name: 'Requirements', icon: markRaw(IconCode) },

  { type: 'divider', label: 'Maintenance' },
  { type: 'link', id: 'operations', name: 'Server Control', icon: markRaw(IconPower) },
  { type: 'link', id: 'security', name: 'Security Tools', icon: markRaw(IconShieldCheck) },

  { type: 'divider', label: 'User Management' },
  { type: 'link', id: 'users', name: 'All Users', icon: markRaw(IconUserGroup) },
  { type: 'link', id: 'moderation', name: 'Moderation Queue', icon: markRaw(IconEye) },
  { type: 'link', id: 'services_mgmt', name: 'API Usage Stats', icon: markRaw(IconServer) },
  { type: 'link', id: 'email_marketing', name: 'Email Campaigns', icon: markRaw(IconSend) },
  { type: 'link', id: 'tasks', name: 'Background Tasks', icon: markRaw(IconTasks) },

  { type: 'divider', label: 'Zoos' },
  { type: 'link', id: 'personalities', name: 'Personality Zoo', icon: markRaw(IconUserCircle) },
  { type: 'link', id: 'prompts', name: 'Prompts Zoo', icon: markRaw(IconSparkles) },
  { type: 'link', id: 'mcps', name: 'MCPs Zoo', icon: markRaw(IconMcp) },
  { type: 'link', id: 'apps', name: 'Apps Zoo', icon: markRaw(IconSquares2x2) },
  { type: 'link', id: 'skills_zoo', name: 'Skills Zoo', icon: markRaw(IconSparkles) },

  { type: 'divider', label: 'Bindings & Engines' },
  { type: 'link', id: 'llm_bindings', name: 'LLM (Text)', icon: markRaw(IconCpuChip) },
  { type: 'link', id: 'tti_bindings', name: 'TTI (Image Gen)', icon: markRaw(IconPhoto) },
  { type: 'link', id: 'ttv_bindings', name: 'TTV (Video Gen)', icon: markRaw(IconVideoCamera) }, 
  { type: 'link', id: 'ttm_bindings', name: 'TTM (Music Gen)', icon: markRaw(IconSpeakerWave) }, 
  { type: 'link', id: 'tts_bindings', name: 'TTS (Speech Gen)', icon: markRaw(IconSpeakerWave) },
  { type: 'link', id: 'stt_bindings', name: 'STT (Transcription)', icon: markRaw(IconMicrophone) },
  { type: 'link', id: 'rag_bindings', name: 'RAG (Knowledge)', icon: markRaw(IconDatabase) },
  { type: 'link', id: 'secrets_bindings', name: 'Secrets (Secret Providers)', icon: markRaw(IconKey) },
  { type: 'link', id: 'toolsets', name: 'Toolsets (Tools Config)', icon: markRaw(IconCog) },
  { type: 'link', id: 'builders', name: 'Document Builders', icon: markRaw(IconFileText) },
  { type: 'link', id: 'ai_bot', name: 'AI System Bot', icon: markRaw(IconLollms) },

  { type: 'divider', label: 'Platform' },
  { type: 'link', id: 'studios_controller', name: 'Studios Controller', icon: markRaw(IconSquares2x2) },

  { type: 'divider', label: 'Global Settings' },
  { type: 'link', id: 'https_settings', name: 'Server & HTTPS', icon: markRaw(IconKey) },
  { type: 'link', id: 'welcome_settings', name: 'Welcome & Splash', icon: markRaw(IconHome) },
  { type: 'link', id: 'email', name: 'Email & 2FA', icon: markRaw(IconSend) },
  { type: 'link', id: 'sso_client_settings', name: 'SSO (OIDC)', icon: markRaw(IconKey) },
  { type: 'link', id: 'scim_settings', name: 'SCIM Provisioning', icon: markRaw(IconUserGroup) },
  { type: 'link', id: 'import', name: 'Import Tools', icon: markRaw(IconArrowDownTray) },
];

const activeSectionId = computed({
    get: () => route.query.section || 'dashboard',
    set: (sectionId) => {
        router.push({ query: { ...route.query, section: sectionId } });
    }
});

function handleNavigateFromChild(payload) {
    if (payload?.tab) {
        activeSectionId.value = payload.tab;
    }
}
</script>

<template>
    <PageViewLayout title="Admin Control Center" :title-icon="IconCog">
        <template #sidebar>
            <div class="p-3 mb-2 border-b dark:border-gray-700/80">
                <div class="flex items-center gap-2 text-xs" :class="wsConnected ? 'text-emerald-500' : 'text-rose-500'">
                    <IconServer class="w-4 h-4" />
                    <span class="font-bold">WebSocket: {{ wsConnected ? 'Connected' : 'Disconnected' }}</span>
                </div>
            </div>
            <template v-for="(section, index) in sections" :key="index">
                <div v-if="section.type === 'divider'" class="px-3 pt-4 pb-2 text-[10px] font-black uppercase tracking-widest text-gray-400 dark:text-gray-500">
                    {{ section.label }}
                </div>
                <a v-else-if="section.type === 'link'"
                   href="#"
                   @click.prevent="activeSectionId = section.id"
                   class="flex items-center gap-3 px-3 py-2 text-xs font-bold rounded-xl transition-all"
                   :class="activeSectionId === section.id ? 'bg-blue-600 text-white shadow-sm' : 'text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800/60'"
                >
                    <component :is="section.icon" class="w-4 h-4 shrink-0" />
                    <span class="truncate">{{ section.name }}</span>
                </a>
            </template>
        </template>
        <template #main>
            <div class="p-4 sm:p-6 h-full overflow-hidden">
                <AdminPanel 
                    :active-tab="activeSectionId" 
                    @navigate="handleNavigateFromChild"
                />
            </div>
        </template>
    </PageViewLayout>
</template>
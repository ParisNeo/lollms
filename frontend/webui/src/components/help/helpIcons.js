
// frontend/webui/src/components/help/helpIcons.js
// Maps the `icon` front-matter keys used by the documentation to a component.
import { markRaw } from 'vue';
import IconSparkles from '../../assets/icons/IconSparkles.vue';
import IconChatBubbleLeftRight from '../../assets/icons/IconChatBubbleLeftRight.vue';
import IconCog from '../../assets/icons/IconCog.vue';
import IconDatabase from '../../assets/icons/IconDatabase.vue';
import IconPhoto from '../../assets/icons/IconPhoto.vue';
import IconDocumentText from '../../assets/icons/IconDocumentText.vue';
import IconFolder from '../../assets/icons/IconFolder.vue';
import IconScratchpad from '../../assets/icons/IconScratchpad.vue';
import IconUserGroup from '../../assets/icons/IconUserGroup.vue';
import IconSquares2x2 from '../../assets/icons/IconSquares2x2.vue';
import IconGitBranch from '../../assets/icons/IconGitBranch.vue';
import IconSpeakerWave from '../../assets/icons/IconSpeakerWave.vue';
import IconBookOpen from '../../assets/icons/IconBookOpen.vue';
import IconKey from '../../assets/icons/IconKey.vue';
import IconCpuChip from '../../assets/icons/IconCpuChip.vue';
import IconWrenchScrewdriver from '../../assets/icons/IconWrenchScrewdriver.vue';
import IconCode from '../../assets/icons/IconCode.vue';
import IconShieldCheck from '../../assets/icons/IconShieldCheck.vue';
import IconSettings from '../../assets/icons/IconSettings.vue';

const ICONS = {
    rocket: IconSparkles,
    sparkles: IconSparkles,
    chat: IconChatBubbleLeftRight,
    cog: IconCog,
    database: IconDatabase,
    photo: IconPhoto,
    image: IconPhoto,
    document: IconDocumentText,
    folder: IconFolder,
    notes: IconScratchpad,
    users: IconUserGroup,
    squares: IconSquares2x2,
    flow: IconGitBranch,
    speaker: IconSpeakerWave,
    book: IconBookOpen,
    key: IconKey,
    cpu: IconCpuChip,
    tools: IconWrenchScrewdriver,
    code: IconCode,
    shield: IconShieldCheck,
    settings: IconSettings,
};

export function helpIcon(name) {
    const component = ICONS[String(name || '').toLowerCase()] || IconDocumentText;
    return markRaw(component);
}

export const AUDIENCE_META = {
    beginner: { label: 'Beginner', classes: 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-900/20 dark:text-emerald-300 dark:border-emerald-800' },
    intermediate: { label: 'Intermediate', classes: 'bg-blue-50 text-blue-700 border-blue-200 dark:bg-blue-900/20 dark:text-blue-300 dark:border-blue-800' },
    expert: { label: 'Expert', classes: 'bg-violet-50 text-violet-700 border-violet-200 dark:bg-violet-900/20 dark:text-violet-300 dark:border-violet-800' },
    admin: { label: 'Admin', classes: 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-900/20 dark:text-amber-300 dark:border-amber-800' },
};

export function audienceMeta(audience) {
    return AUDIENCE_META[String(audience || '').toLowerCase()] || AUDIENCE_META.beginner;
}

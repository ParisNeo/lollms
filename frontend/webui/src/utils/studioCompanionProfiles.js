
// frontend/webui/src/utils/studioCompanionProfiles.js
/**
 * Per-studio companion profiles — the ONLY thing that differs between studios
 * now that the companion UI itself is shared (StudioCompanionOverlay.vue).
 *
 * A profile describes:
 *   - branding      : title, icon, accent colour class
 *   - mission       : the short brief the companion works towards (shown in the
 *                     header and appended server-side to the companion prompt)
 *   - capabilityIds : which capability groups (capabilityRegistry.js) matter
 *                     for this studio — the shared overlay renders only these
 *   - defaultCaps   : capability flags forced on for this studio's companion
 *   - extraTools    : human-labelled studio-specific tools the companion owns
 *   - attachKinds   : what the composer's attach menu offers
 *   - starters      : ready-made prompts shown in the empty state
 *   - extraTabLabel : label of the companion's third tab. Every companion has
 *                     the same three tabs: Chat, Settings and this one.
 *
 * Keeping profiles as data (not components) is what lets us unify the UI.
 */

export const STUDIO_COMPANION_PROFILES = {
    apps: {
        id: 'apps',
        title: 'Apps Companion',
        icon: '🧩',
        accent: 'indigo',
        projectLabel: 'App',
        mission:
            'You are the Apps Studio companion. You write, edit, run and test the app inside its sandboxed workspace: '
            + 'create and patch files, read the console output, inspect the running preview and any generated assets, '
            + 'fix runtime errors, and iterate until the app works end to end.',
        capabilityGroups: ['conversation', 'images', 'media', 'vision', 'tools', 'advanced'],
        defaultCaps: ['artefacts_enabled', 'auto_activate_artefacts', 'enable_code_execution', 'inline_widgets_enabled'],
        extraTools: [
            'read/write/patch app files in the project workspace',
            'run the app sandbox and read its console output (errors, logs, failed requests)',
            'open the preview and inspect the rendered page',
            'list and inspect binary assets (textures, images, glTF/GLB models)',
            'generate textures via the image binding',
        ],
        attachKinds: ['image', 'file'],
        extraTabLabel: 'Versions',
        starters: [
            'Build the main screen of this app.',
            'The app throws an error — read the console and fix it.',
            'Add dark theme support using the design tokens.',
        ],
    },

    music: {
        id: 'music',
        title: 'Music Companion',
        icon: '🎵',
        accent: 'fuchsia',
        projectLabel: 'Track',
        mission:
            'You are the Music Studio companion. You craft lyrics, refine style descriptions, plan arrangements '
            + 'and iterate on generated tracks with the music binding.',
        capabilityGroups: ['conversation', 'media', 'tools'],
        defaultCaps: ['enable_generate_music', 'enable_edit_music'],
        extraTools: [
            'generate instrumental music (TTM)',
            'generate songs with lyrics (TTM)',
            'edit / extend an existing track',
        ],
        attachKinds: ['audio', 'file'],
        extraTabLabel: 'Tools',
        starters: [
            'Write a 2-verse song about a night train.',
            'Turn this style into a generation prompt.',
            'Suggest a chord progression for a lo-fi beat.',
        ],
    },

    image: {
        id: 'image',
        title: 'Image Companion',
        icon: '🎨',
        accent: 'pink',
        projectLabel: 'Image',
        mission:
            'You are the Image Studio companion. You generate, edit and inspect images: analyse composition, colour '
            + 'and detail, composite several images into one, build masks/collages, and refine prompts until the '
            + 'result matches the brief.',
        capabilityGroups: ['conversation', 'images', 'vision', 'tools'],
        defaultCaps: ['image_generation_enabled', 'image_editing_enabled', 'enable_vlm_query'],
        extraTools: [
            'generate images (TTI) and edit existing ones',
            'inspect an image: dimensions, format, dominant colours, detailed description (VLM)',
            'composite multiple images into a single canvas',
            'apply masks, crops, resizes and colour adjustments',
        ],
        attachKinds: ['image', 'file'],
        extraTabLabel: 'Tools',
        starters: [
            'Describe this image in detail and suggest improvements.',
            'Composite these two images side by side.',
            'Refine the prompt for a cleaner, more cinematic result.',
        ],
    },

    voice: {
        id: 'voice',
        title: 'Voice Companion',
        icon: '🎙️',
        accent: 'emerald',
        projectLabel: 'Voice Project',
        mission:
            'You are the Voice Studio companion. You synthesise speech, transcribe audio with timestamps, and build '
            + 'an HTML visualisation that stays in sync with the audio using the timed transcription. You can run '
            + 'that visualisation and record it into a video in the requested format (landscape or short/vertical).',
        capabilityGroups: ['conversation', 'media', 'vision', 'tools'],
        defaultCaps: ['enable_synthesize_speech', 'enable_generate_music', 'enable_edit_music', 'enable_stt'],
        extraTools: [
            'synthesize speech from text (TTS)',
            'transcribe audio with word/segment timestamps (STT)',
            'build an HTML visualisation synced to the audio via the timed transcript',
            'run the visualisation and record it to a video (landscape 16:9 or short 9:16)',
        ],
        attachKinds: ['audio', 'file'],
        extraTabLabel: 'Material',
        starters: [
            'Transcribe this audio with timestamps.',
            'Build an audio-synced HTML lyric visualiser.',
            'Record the visualiser to a vertical short video.',
        ],
    },

    comic: {
        id: 'comic',
        title: 'Comic Companion',
        icon: '💥',
        accent: 'amber',
        projectLabel: 'Comic Book',
        mission:
            'You are the Comic Studio companion. You convert a storyboard into finished comic pages: lay out panels, '
            + 'write lettering and captions, and build consistent characters that stay on-model across every page '
            + 'so the whole book can be generated consistently.',
        capabilityGroups: ['conversation', 'images', 'vision', 'tools'],
        defaultCaps: ['image_generation_enabled', 'image_editing_enabled', 'enable_vlm_query'],
        extraTools: [
            'convert a storyboard into laid-out comic pages',
            'create and edit characters with a consistent design sheet',
            'generate panels keeping characters on-model',
            'build the whole book as PDF / CBZ / ZIP / HTML',
        ],
        attachKinds: ['image', 'file'],
        extraTabLabel: 'Tools',
        starters: [
            'Turn this storyboard into comic page 1.',
            'Create a character sheet for the hero.',
            'Generate every panel keeping the cast consistent.',
        ],
    },

    personality: {
        id: 'personality',
        title: 'Personality Companion',
        icon: '🎭',
        accent: 'violet',
        projectLabel: 'Personality',
        mission:
            'You are the Personality Studio companion. You help author the persona: soul, tone, skills and tools, '
            + 'keeping everything consistent with the personality handbag on disk.',
        capabilityGroups: ['conversation', 'skills', 'tools', 'advanced'],
        defaultCaps: ['artefacts_enabled'],
        extraTools: [
            'edit the personality soul and manifest',
            'create skills and toolsets for the persona',
        ],
        attachKinds: ['file'],
        extraTabLabel: 'Tools',
        starters: [
            'Rewrite the persona to sound warmer.',
            'Add a skill that summarises long documents.',
        ],
    },
};

/** The canonical three-tab layout every companion shares. */
export function companionTabsFor(profileOrId) {
    const profile = resolveCompanionProfile(profileOrId);
    const extra = profile.extraTabLabel || 'Tools';
    return [
        { id: 'chat', label: 'Chat' },
        { id: 'settings', label: 'Settings' },
        { id: 'extra', label: extra },
    ];
}

/** Resolve a profile by id or object; falls back to the apps profile. */
export function resolveCompanionProfile(profileOrId) {
    if (profileOrId && typeof profileOrId === 'object' && profileOrId.id) return profileOrId;
    return STUDIO_COMPANION_PROFILES[profileOrId] || STUDIO_COMPANION_PROFILES.apps;
}

/** Tailwind accent helper (bg / text / ring) keyed by profile accent. */
export function companionAccentClasses(accent) {
    const map = {
        indigo:  { bg: 'bg-indigo-600',  soft: 'bg-indigo-100 dark:bg-indigo-900/40',  text: 'text-indigo-600',  ring: 'focus:ring-indigo-500',  border: 'border-indigo-200 dark:border-indigo-900/50' },
        fuchsia: { bg: 'bg-fuchsia-600', soft: 'bg-fuchsia-100 dark:bg-fuchsia-900/40', text: 'text-fuchsia-600', ring: 'focus:ring-fuchsia-500', border: 'border-fuchsia-200 dark:border-fuchsia-900/50' },
        pink:    { bg: 'bg-pink-600',    soft: 'bg-pink-100 dark:bg-pink-900/40',       text: 'text-pink-600',    ring: 'focus:ring-pink-500',    border: 'border-pink-200 dark:border-pink-900/50' },
        emerald: { bg: 'bg-emerald-600', soft: 'bg-emerald-100 dark:bg-emerald-900/40', text: 'text-emerald-600', ring: 'focus:ring-emerald-500', border: 'border-emerald-200 dark:border-emerald-900/50' },
        amber:   { bg: 'bg-amber-600',   soft: 'bg-amber-100 dark:bg-amber-900/40',     text: 'text-amber-600',   ring: 'focus:ring-amber-500',   border: 'border-amber-200 dark:border-amber-900/50' },
        violet:  { bg: 'bg-violet-600',  soft: 'bg-violet-100 dark:bg-violet-900/40',   text: 'text-violet-600',  ring: 'focus:ring-violet-500',  border: 'border-violet-200 dark:border-violet-900/50' },
    };
    return map[accent] || map.indigo;
}


// Data registry for the first-run onboarding wizard.
// Pure data: no components, no stores, so the step definitions can be reused by
// the stepper, the tour map and validation without import cycles.

export const ONBOARDING_MODAL_NAME = 'whatsNext';

/** Admin track: guided binding setup, then orientation, then Ready. */
export function buildAdminSteps() {
    return [
        { key: 'welcome', title: 'Mission & Terms', short: 'Welcome' },
        { key: 'llm', title: 'Text Generation', short: 'LLM', category: 'llm' },
        { key: 'tti', title: 'Image Generation', short: 'TTI', category: 'tti' },
        { key: 'stt', title: 'Speech to Text', short: 'STT', category: 'stt' },
        { key: 'tts', title: 'Text to Speech', short: 'TTS', category: 'tts' },
        { key: 'personalities', title: 'Personalities', short: 'Personas' },
        { key: 'orientation', title: 'Find Your Way', short: 'App Tour' },
        { key: 'finish', title: 'Ready to Go', short: 'Ready' },
    ];
}

/** User track: welcome, then a guided app tour, then help pointer. */
export function buildUserSteps() {
    return [
        { key: 'welcome', title: 'Mission & Terms', short: 'Welcome' },
        { key: 'concepts', title: 'How LoLLMs Works', short: 'Concepts' },
        { key: 'chat', title: 'Chat Basics', short: 'Chat' },
        { key: 'studios', title: 'Studios', short: 'Studios' },
        { key: 'help', title: 'Need Help?', short: 'Help' },
    ];
}

/**
 * Role-specific copy. The admin track provisions engines for everyone;
 * the user track is a guided tour of an already-working workspace.
 */
export const TRACK_COPY = {
    admin: {
        heroBadge: 'Administrator setup',
        heroTitle: 'You are setting up this server',
        heroLead: 'As the administrator you choose which model engines power LoLLMs for every account. This wizard walks you through the four engines, then shows you around.',
        heroAsideTitle: 'What this wizard will do',
        heroAsideSteps: [
            'LLM - required, powers every conversation',
            'TTI / STT / TTS - optional, enable image and voice features',
            'Personalities, then a tour of the admin surfaces',
        ],
        commitment: 'You will now walk through the four engine bindings. Only the LLM binding is required.',
        finishTitle: 'Your AI infrastructure is ready',
        finishBody: 'You now administer models, personalities and studios for every account. Everything stays editable in the admin panel.',
        finishHint: 'Finish to open the admin panel.',
    },
    user: {
        heroBadge: 'Welcome aboard',
        heroTitle: 'Your workspace is ready',
        heroLead: 'An administrator has already connected the AI engines. Nothing to configure: this short tour shows you how to chat and where everything lives.',
        heroAsideTitle: 'What this tour covers',
        heroAsideSteps: [
            'How a model, a personality and context work together',
            'Where to type, attach files and switch models',
            'Which studios exist and where help lives',
        ],
        commitment: 'You will now take a short tour of the workspace. No setup is required.',
        finishTitle: 'You are all set',
        finishBody: 'Start a discussion, pick a personality and explore the studios whenever you are ready.',
        finishHint: 'Finish to return to your workspace.',
    },
};

/** Help entry points listed on the user finish screen. */
export const USER_HELP_LINKS = [
    { label: 'Help section', body: 'Full guides and references, reachable from the user menu.' },
    { label: 'Ask in chat', body: 'Any question in a discussion is answered with the mounted models.' },
    { label: 'Help button in studios', body: 'Each studio has a guide button that opens its own documentation.' },
];

/** Ethical pillars shown next to the legal agreement. */
export const ETHICAL_PILLARS = [
    { color: 'bg-emerald-500', title: 'Privacy first', body: 'Run models locally so your data stays yours.' },
    { color: 'bg-blue-500', title: 'Open science', body: 'A bridge between researchers and end users.' },
    { color: 'bg-violet-500', title: 'No silos', body: 'One hub for text, image and sound models.' },
];

/** Legal clauses shown in the welcome step. */
export const TERMS_CLAUSES = [
    {
        title: '1. Global compliance',
        body: 'Users must follow the laws of their jurisdiction. LoLLMs provides the tools; you provide the intent.',
    },
    {
        title: '2. AI transparency',
        body: 'In line with modern standards (including the EU AI Act), AI-generated content must be clearly disclosed when shared with others.',
    },
    {
        title: '3. Ethics in content',
        body: 'Generating disinformation, hate speech or content promoting illegal acts is prohibited. LoLLMs is built to empower, not to harm.',
    },
    {
        title: '4. Privacy & data',
        body: 'LoLLMs is designed for local execution. When you connect cloud services, your primary safety remains keeping sensitive data on your own hardware.',
    },
];

/**
 * App map "points" used by the pointing tour.
 * Every point names a region of the real UI (drawn schematically in the tour
 * map) plus a sentence explaining what that region does. No DOM coupling: the
 * tour never depends on selectors that could drift.
 */
export const APP_MAP_POINTS = [
    {
        id: 'topbar',
        label: 'Top bar',
        title: 'Model & personality switcher',
        body: 'The top bar picks which model and which personality answer you. Switch both mid-conversation to change skill or tone.',
    },
    {
        id: 'sidebar',
        label: 'Sidebar',
        title: 'Discussions and studios',
        body: 'The left sidebar holds your discussion history and the launchers for every studio: Notes, Skills, Artefacts, Notebooks, Data Stores and the creative studios.',
    },
    {
        id: 'composer',
        label: 'Composer',
        title: 'Chat input',
        body: 'Type here, or drag files and images straight in. Attachments become context for the current message; the send button hands the turn to the model.',
    },
    {
        id: 'zones',
        label: 'Data zones',
        title: 'Context, memory and artefacts',
        body: 'Zones hold what the model should know: personality, discussion context, memory and generated artefacts. Toggle a zone to inject or drop its content.',
    },
    {
        id: 'usermenu',
        label: 'User menu',
        title: 'Account, settings and help',
        body: 'The user menu (top right) opens your profile, general settings, API keys and the Help section with the full guides.',
    },
    {
        id: 'studios-menu',
        label: 'Studios',
        title: 'Creative and builder workspaces',
        body: 'Studios are full workspaces: Image, Music, Video, Comic, Character, Voices, Flow, Notebooks and Apps Studio each have their own tools and outputs.',
    },
];

/** Regions of the app map illustration: coordinates in percent of the canvas. */
export const APP_MAP_REGIONS = {
    topbar: { x: 50, y: 6 },
    sidebar: { x: 13, y: 45 },
    composer: { x: 55, y: 88 },
    zones: { x: 86, y: 42 },
    usermenu: { x: 93, y: 6 },
    'studios-menu': { x: 30, y: 60 },
};

/** Ids of the points worth showing for each tour step. */
export const TOUR_POINTS_BY_STEP = {
    concepts: ['topbar', 'sidebar', 'composer', 'zones'],
    chat: ['topbar', 'sidebar', 'composer', 'zones', 'usermenu'],
    studios: ['sidebar', 'studios-menu'],
    personalities: ['topbar'],
    orientation: APP_MAP_POINTS.map((point) => point.id),
    help: ['usermenu'],
};

/** Cards describing the headline studios for the user track. */
export const STUDIO_CARDS = [
    { name: 'Image Studio', color: 'text-violet-600', body: 'Generate, edit and iterate on images with fine-grained control.' },
    { name: 'Notebooks', color: 'text-blue-600', body: 'Draft long-form documents, slides or research with AI assistance.' },
    { name: 'Voices Studio', color: 'text-pink-600', body: 'Turn text into speech with high-quality voices and meeting memos.' },
    { name: 'Data Stores', color: 'text-emerald-600', body: 'Upload PDFs, sites or text to build RAG knowledge the AI cites.' },
    { name: 'Apps Studio', color: 'text-amber-600', body: 'Describe an app in chat and watch the companion build it live.' },
    { name: 'Flow Studio', color: 'text-cyan-600', body: 'Chain models, prompts and tools into reusable automated flows.' },
];

/** Quick jumps offered on the admin "Ready" screen. */
export const ADMIN_QUICK_JUMPS = [
    'Manage users',
    'Browse models',
    'Review logs',
    'Security settings',
];

/** Admin-only extra tour point: where engines and users are administered. */
export const ADMIN_MAP_POINT = {
    id: 'admin-panel',
    label: 'Admin panel',
    title: 'Engines, users and policy',
    body: 'The admin panel is where bindings, models, users, quotas and settings policy are managed after this wizard. Begin there when you finish.',
};

/**
 * Build the per-engine summary shown on the admin finish screen.
 * @param {Record<string, number>} counts number of configured bindings per category
 */
export function buildEngineSummary(counts) {
    const labels = { llm: 'LLM', tti: 'Image', stt: 'Speech to text', tts: 'Text to speech' };
    return Object.entries(labels).map(([category, label]) => ({
        category,
        label,
        count: counts[category] || 0,
        state: (counts[category] || 0) > 0 ? 'configured' : 'not configured',
    }));
}

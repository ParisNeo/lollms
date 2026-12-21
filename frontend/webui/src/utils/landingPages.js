
// Single source of truth for the user "landing page" (users.first_page).
//
// Shared by the admin bulk/edit/default-behaviour modals, the user General
// Settings page and the post-login landing resolver (stores/auth.js) so the
// option list and the destination routes can never drift apart.
//
// Each entry:
//   value  — persisted in users.first_page (must match backend enum choices)
//   label  — human label shown in pickers
//   path   — route pushed after login; empty string means the chat/feed home
//            ('/' handled by setMainView)
//   group  — picker grouping hint

export const LANDING_PAGES = [
    // Home (chat / social feed switch inside '/')
    { value: 'feed',            label: 'Social Feed',           path: '',                    group: 'Home' },
    { value: 'chat',            label: 'Chat (empty)',          path: '',                    group: 'Home' },
    { value: 'last_discussion', label: 'Last discussion',       path: '',                    group: 'Home' },
    { value: 'new_discussion',  label: 'New discussion',        path: '',                    group: 'Home' },

    // Content & knowledge studios
    { value: 'news',            label: 'News',                  path: '/news',               group: 'Content' },
    { value: 'notes',           label: 'Notes Studio',          path: '/notes-studio',       group: 'Content' },
    { value: 'skills',          label: 'Skills Studio',         path: '/skills-studio',      group: 'Content' },
    { value: 'artefacts',       label: 'Artefacts Studio',      path: '/artefacts-studio',   group: 'Content' },
    { value: 'notebooks',       label: 'Notebooks',             path: '/notebooks',          group: 'Content' },
    { value: 'datastores',      label: 'Data Stores',           path: '/datastores',         group: 'Content' },

    // Creative studios
    { value: 'image',           label: 'Image Studio',          path: '/image-studio',       group: 'Creative' },
    { value: 'music',           label: 'Music Studio',          path: '/music-studio',       group: 'Creative' },
    { value: 'video',           label: 'Video Studio',          path: '/video-studio',       group: 'Creative' },
    { value: 'character',       label: 'Character Studio',      path: '/character-studio',   group: 'Creative' },
    { value: 'comic',           label: 'Comic Studio',          path: '/comic-studio',       group: 'Creative' },
    { value: 'voices',          label: 'Voices Studio',         path: '/voices-studio',      group: 'Creative' },

    // Builders
    { value: 'personality',     label: 'Personality Studio',    path: '/personality-studio', group: 'Builders' },
    { value: 'flow',            label: 'Flow Studio',           path: '/flow-studio',        group: 'Builders' },
    { value: 'apps',            label: 'Apps Studio',           path: '/apps-studio',        group: 'Builders' },
];

/** Ordered values persisted in users.first_page (mirrors the backend enum). */
export const LANDING_PAGE_VALUES = LANDING_PAGES.map((p) => p.value);

/**
 * Group the landing pages by their ``group`` hint, preserving declaration
 * order: ``[{ label, options: [{ value, label, group }] }]``.
 */
export function groupLandingPages() {
    const byGroup = new Map();
    for (const option of LANDING_PAGES) {
        if (!byGroup.has(option.group)) byGroup.set(option.group, []);
        byGroup.get(option.group).push(option);
    }
    return Array.from(byGroup, ([label, options]) => ({ label, options }));
}

/** Look up the route path for a landing value (empty string when unknown/home). */
export function landingRouteFor(value) {
    const entry = LANDING_PAGES.find((p) => p.value === value);
    return entry ? entry.path : '';
}

/** Whether the value is a recognised landing page. */
export function isKnownLandingPage(value) {
    return LANDING_PAGES.some((p) => p.value === value);
}

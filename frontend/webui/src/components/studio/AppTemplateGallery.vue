
<!-- frontend/webui/src/components/studio/AppTemplateGallery.vue -->
<script setup>
/**
 * Visual template gallery for the new-app wizard.
 *
 * A preset is only meaningful once you can *see* it, so each card renders a
 * miniature built from the preset's real theme tokens (background, surface,
 * border, accent) and a skeletal version of its blueprint's regions. Nothing
 * here is decorative fiction: the colours come from the same catalog the
 * generator renders into `styles/theme.css`, so what the card promises is what
 * the app ships.
 *
 * The gallery is presentational. It owns no selection state and emits one
 * event, which keeps the wizard the single source of truth for the choice.
 */
import { computed } from 'vue';

const props = defineProps({
    presets: { type: Array, default: () => [] },
    themes: { type: Array, default: () => [] },
    activePreset: { type: String, default: '' },
});

const emit = defineEmits(['select']);

const FALLBACK_TOKENS = {
    bg: '#0b1120',
    surface: '#131d33',
    border: '#26334d',
    accent: '#6366f1',
};

const themeById = computed(() => {
    const map = {};
    for (const theme of props.themes) map[theme.id] = theme;
    return map;
});

/**
 * Miniature palette: the preset's *default mode* tokens, so a dark preset and a
 * light preset read differently at a glance instead of both looking grey.
 */
function paletteFor(preset) {
    const theme = themeById.value[preset.theme];
    if (!theme) return FALLBACK_TOKENS;
    const mode = theme.default_mode === 'dark' ? theme.dark : theme.light;
    return {
        bg: mode?.bg || FALLBACK_TOKENS.bg,
        surface: mode?.surface || FALLBACK_TOKENS.surface,
        border: mode?.border || FALLBACK_TOKENS.border,
        accent: theme.accent || FALLBACK_TOKENS.accent,
    };
}

function miniStyle(preset) {
    const palette = paletteFor(preset);
    return {
        background: palette.bg,
        borderColor: palette.border,
        '--mini-surface': palette.surface,
        '--mini-border': palette.border,
        '--mini-accent': palette.accent,
    };
}

function isActive(preset) {
    return props.activePreset === preset.id;
}

/** Human label for an app kind chip on the card. */
const KIND_LABELS = {
    app: 'App',
    web: 'Web',
    game: 'Game / 3D',
    motion: 'Animation',
};
function kindLabel(kind) {
    return KIND_LABELS[kind] || (kind === 'web' ? 'Web' : 'App');
}

/** Presets normally carry a normalised feature list; tolerate a bare one. */
function featureCount(preset) {
    return Array.isArray(preset?.features) ? preset.features.length : 0;
}
</script>

<template>
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <button
            v-for="preset in props.presets"
            :key="preset.id"
            type="button"
            class="preset-card"
            :class="isActive(preset) ? 'is-active' : ''"
            :title="preset.description"
            @click="emit('select', preset)"
        >
            <!-- Miniature: real tokens, skeletal regions -->
            <span class="preset-card__mini" :style="miniStyle(preset)">
                <span class="mini__bar">
                    <span class="mini__dot"></span>
                    <span class="mini__title"></span>
                </span>
                <span class="mini__body" :class="`mini__body--${preset.blueprint}`">
                    <span class="mini__aside"></span>
                    <span class="mini__block mini__block--lead"></span>
                    <span class="mini__block"></span>
                    <span class="mini__block"></span>
                    <span class="mini__nav"></span>
                </span>
            </span>

            <span class="preset-card__meta">
                <span class="preset-card__head">
                    <span class="preset-card__name">{{ preset.name }}</span>
                    <span class="preset-card__kind">{{ kindLabel(preset.kind) }}</span>
                </span>
                <span class="preset-card__tagline">{{ preset.tagline }}</span>
                <span class="preset-card__axes">
                    <span class="preset-card__chip">{{ preset.blueprint }}</span>
                    <span class="preset-card__chip">{{ preset.theme }}</span>
                    <span class="preset-card__chip">{{ preset.device }}</span>
                </span>
                <span v-if="featureCount(preset)" class="preset-card__features">
                    {{ featureCount(preset) }} build feature{{ featureCount(preset) === 1 ? '' : 's' }}
                </span>
            </span>

            <span v-if="isActive(preset)" class="preset-card__check" aria-hidden="true">
                <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.4"
                     stroke-linecap="round" stroke-linejoin="round">
                    <path d="M3.5 8.5l3 3 6-6" />
                </svg>
            </span>
        </button>
    </div>
</template>

<style scoped>
@reference "tailwindcss";

.preset-card {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 6px;
    border-radius: 11px;
    border: 1px solid var(--border-main, rgb(148 163 184 / 0.35));
    background: transparent;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    transition: border-color 0.15s ease, background-color 0.15s ease, transform 0.12s ease;
}
.preset-card:hover {
    background: rgb(148 163 184 / 0.1);
    transform: translateY(-1px);
}
.preset-card.is-active {
    border-color: #10b981;
    background: rgb(16 185 129 / 0.1);
}

/* ── Miniature ── */
.preset-card__mini {
    display: block;
    aspect-ratio: 16 / 10;
    overflow: hidden;
    border-radius: 7px;
    border: 1px solid;
}
.mini__bar {
    display: flex;
    align-items: center;
    gap: 3px;
    height: 16%;
    padding: 0 4px;
    background: var(--mini-surface);
    border-bottom: 1px solid var(--mini-border);
}
.mini__dot {
    width: 4px;
    height: 4px;
    border-radius: 9999px;
    background: var(--mini-accent);
    flex-shrink: 0;
}
.mini__title {
    height: 2px;
    width: 26%;
    border-radius: 9999px;
    background: var(--mini-border);
}

.mini__body {
    display: grid;
    gap: 3px;
    height: 84%;
    padding: 4px;
    grid-template-columns: 1fr 1fr;
    grid-template-rows: 1.2fr 1fr;
}
.mini__block,
.mini__aside,
.mini__nav {
    display: block;
    border-radius: 3px;
    background: var(--mini-surface);
    border: 1px solid var(--mini-border);
    min-height: 4px;
}
.mini__block--lead {
    grid-column: 1 / -1;
    border-color: var(--mini-accent);
    background: color-mix(in srgb, var(--mini-accent) 22%, var(--mini-surface));
}
.mini__aside,
.mini__nav { display: none; }

/* Dashboard: sidebar + card grid */
.mini__body--dashboard {
    grid-template-columns: 24% 1fr;
    grid-template-rows: 1fr 1fr;
}
.mini__body--dashboard .mini__aside {
    display: block;
    grid-row: 1 / -1;
}

/* Mobile app: stacked screen + bottom tab bar */
.mini__body--mobile-app {
    grid-template-columns: 1fr;
    grid-template-rows: 1fr 1fr 14%;
}
.mini__body--mobile-app .mini__nav {
    display: block;
    grid-column: 1 / -1;
    border-color: var(--mini-accent);
}

/* Landing: hero then three columns */
.mini__body--landing {
    grid-template-columns: 1fr 1fr 1fr;
    grid-template-rows: 1.3fr 1fr;
}
.mini__body--landing .mini__block--lead { grid-column: 1 / -1; }

/* Records list: toolbar + rows */
.mini__body--crud-list {
    grid-template-columns: 1fr;
    grid-template-rows: 18% 1fr 1fr 1fr;
}

/* Conversation: bubbles */
.mini__body--chat {
    grid-template-columns: 1fr;
    grid-template-rows: 1fr 1fr 1fr 18%;
}
.mini__body--chat .mini__block { width: 72%; }
.mini__body--chat .mini__block:nth-child(even) {
    justify-self: end;
    border-color: var(--mini-accent);
}
.mini__body--chat .mini__nav {
    display: block;
    grid-column: 1 / -1;
}

/* Form wizard: progress + one field group */
.mini__body--form-wizard {
    grid-template-columns: 1fr;
    grid-template-rows: 10% 1fr 1fr;
}
.mini__body--form-wizard .mini__block--lead { border-color: var(--mini-accent); }

/* Editor split: rail + canvas + inspector */
.mini__body--canvas-split {
    grid-template-columns: 12% 1fr 26%;
    grid-template-rows: 1fr 1fr;
}
.mini__body--canvas-split .mini__aside {
    display: block;
    grid-row: 1 / -1;
}
.mini__body--canvas-split .mini__block--lead {
    grid-column: 2 / 3;
    grid-row: 1 / -1;
}
.mini__body--canvas-split .mini__block:not(.mini__block--lead) {
    grid-column: 3 / 4;
}

/* 3D game: one full-bleed stage with a HUD strip and a centred start layer */
.mini__body--game-3d {
    grid-template-columns: 1fr;
    grid-template-rows: 1fr;
    padding: 0;
    position: relative;
}
.mini__body--game-3d .mini__block {
    grid-column: 1 / -1;
    grid-row: 1 / -1;
    background: radial-gradient(
        120% 90% at 50% 15%,
        color-mix(in srgb, var(--mini-accent) 42%, var(--mini-surface)),
        var(--mini-surface) 68%
    );
    border-color: var(--mini-accent);
}
/* The start overlay reads as a small centred card. */
.mini__body--game-3d .mini__block:not(.mini__block--lead) {
    display: none;
}
.mini__body--game-3d .mini__block--lead {
    grid-column: 1 / -1;
    grid-row: 1 / -1;
    margin: 26% 22% auto;
    height: 22%;
    border-radius: 2px;
    background: color-mix(in srgb, var(--mini-surface) 82%, transparent);
    border-color: var(--mini-accent);
}
/* HUD chip in the top-left corner. */
.mini__body--game-3d .mini__nav {
    display: block;
    position: absolute;
    top: 4px;
    left: 4px;
    width: 22%;
    height: 9%;
    border-color: var(--mini-accent);
}

/* ── Meta ── */
.preset-card__meta {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
}
.preset-card__head {
    display: flex;
    align-items: baseline;
    gap: 4px;
}
.preset-card__name {
    font-size: 11px;
    font-weight: 700;
    color: rgb(31 41 55);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}
:global(.dark) .preset-card__name { color: rgb(229 231 235); }
.preset-card__kind {
    margin-left: auto;
    font-size: 8px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: rgb(148 163 184);
    flex-shrink: 0;
}
.preset-card__tagline {
    font-size: 9px;
    line-height: 1.35;
    color: rgb(100 116 139);
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
}
:global(.dark) .preset-card__tagline { color: rgb(148 163 184); }
.preset-card__axes {
    display: flex;
    flex-wrap: wrap;
    gap: 2px;
    margin-top: 1px;
}
.preset-card__chip {
    padding: 0 4px;
    border-radius: 9999px;
    font-size: 8px;
    font-weight: 700;
    color: rgb(100 116 139);
    background: rgb(148 163 184 / 0.16);
}
:global(.dark) .preset-card__chip { color: rgb(203 213 225); }
.preset-card__features {
    font-size: 8px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #10b981;
}

.preset-card__check {
    position: absolute;
    top: 6px;
    right: 6px;
    width: 14px;
    height: 14px;
    display: grid;
    place-items: center;
    border-radius: 9999px;
    background: #10b981;
    color: #fff;
    box-shadow: 0 1px 4px rgb(0 0 0 / 0.35);
}
.preset-card__check svg { width: 10px; height: 10px; }
</style>

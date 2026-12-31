
<script setup>
/**
 * ProcessingBlock
 * ---------------
 * Renders a `<processing type="…" title="…">` block emitted by the agent while
 * it works (tool execution, artefact building, context updates …).
 *
 * Design goals:
 *   • The header is compact and always visible; clicking expands the timeline.
 *   • Type colour + icon identify the family of operation at a glance.
 *   • While running it shows an animated sweep; on close it settles to a
 *     green check (or red cross on failure).
 *   • The type label is de-duplicated from the title (the backend often sends
 *     `type="tool" title="Tool Execution: tool_x"` → previously rendered as
 *     "TOOL EXECUTION: Tool Execution: tool_x").
 */
import { computed, ref } from 'vue';
import AgentGlyph from './AgentGlyph.vue';
import CodeBlock from './CodeBlock.vue';
import { useUiStore } from '../../../stores/ui';
import IconAnimateSpin from '../../../assets/icons/IconAnimateSpin.vue';
import IconCheckCircle from '../../../assets/icons/IconCheckCircle.vue';
import IconXMark from '../../../assets/icons/IconXMark.vue';
import IconChevronRight from '../../../assets/icons/IconChevronRight.vue';
import IconCopy from '../../../assets/icons/IconCopy.vue';
import IconWrenchScrewdriver from '../../../assets/icons/IconWrenchScrewdriver.vue';
import IconCode from '../../../assets/icons/IconCode.vue';
import IconPencil from '../../../assets/icons/IconPencil.vue';
import IconDocumentText from '../../../assets/icons/IconDocumentText.vue';
import IconCog from '../../../assets/icons/IconCog.vue';

const props = defineProps({
    pType: { type: String, default: 'process' },
    title: { type: String, default: 'Processing' },
    statusContent: { type: String, default: '' },
    isClosed: { type: Boolean, default: false },
    status: { type: String, default: null }, // 'success' | 'failure' | 'finished'
    // Live artefact streaming payload (for type="artefact" blocks): the code
    // body accumulated from MSG_TYPE_ARTEFACT_CHUNK events so it can be shown
    // colourised while it is being written, plus its language and title.
    artefactCode: { type: String, default: '' },
    artefactLang: { type: String, default: '' },
    artefactStreaming: { type: Boolean, default: false },
});

const isExpanded = ref(false);
const copiedRaw = ref(false);

// Family of operation → label, icon and colour tone.
// NOTE: the "tool" family is STATE-driven (blue running / green success / red
// failure), handled below by `toolStateTone`; the CSS class is `tone-tool`
// while the family stays "tool".
const TYPE_META = {
    tool:            { label: 'Tool Execution', icon: IconWrenchScrewdriver, tone: 'tool' },
    tool_execution:  { label: 'Tool Execution', icon: IconWrenchScrewdriver, tone: 'tool' },
    code_execution:  { label: 'Code Execution', icon: IconCode,              tone: 'tool' },
    context_update:  { label: 'Context Update', icon: IconCog,               tone: 'context' },
    artefact_building: { label: 'Building Artefact', icon: IconDocumentText, tone: 'artefact' },
    artefact:        { label: 'Building Artefact', icon: IconDocumentText, tone: 'artefact' },
    widget_building: { label: 'Creating Widget', icon: IconCode,              tone: 'artefact' },
    note_building:   { label: 'Writing Note',    icon: IconPencil,            tone: 'note' },
    process:         { label: 'Processing',      icon: IconCog,               tone: 'process' },
};

const typeMeta = computed(() => {
    const key = String(props.pType || '').toLowerCase();
    if (TYPE_META[key]) return TYPE_META[key];
    return {
        label: key ? key.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase()) : 'Processing',
        icon: IconCog,
        tone: 'process',
    };
});

const isToolFamily = computed(() => typeMeta.value.tone === 'tool');

// Artefact-family blocks get the "open in sidebar" affordance and (while
// streaming) a live colourised view of the code being written.
const uiStore = useUiStore();
const isArtefactFamily = computed(() => typeMeta.value.tone === 'artefact');
const hasLiveCode = computed(() => String(props.artefactCode || '').length > 0);
// Use the real artefact title (the raw processing `title`, e.g. "index.html")
// rather than the humanised header label, to match the store's artefact keys.
const artefactTitle = computed(() => String(props.title || '').trim());
function openArtefactInSidebar() {
    const title = artefactTitle.value;
    if (!title) return;
    if (typeof uiStore.openWorkspaceArtefact === 'function') {
        uiStore.openWorkspaceArtefact(title);
    } else {
        uiStore.isDataZoneVisible = true;
        uiStore.activeSplitArtefactTitle = title;
        uiStore.dataZoneTab = 'workspace';
    }
}

// Tool status glyph + state class: blue running, green success, red failure.
const toolStatusKind = computed(() => {
    if (!isToolFamily.value) return null;
    if (!props.isClosed) return 'tool-run';
    return isFailure.value ? 'tool-fail' : 'tool-ok';
});
const toolStateClass = computed(() => {
    if (!isToolFamily.value) return null;
    if (!props.isClosed) return 'state-running';
    return isFailure.value ? 'state-failed' : 'state-success';
});

// The backend frequently prefixes the title with the same label, e.g.
//   type="tool" title="Tool Execution: tool_query_database_sql"
// Strip it so the header does not read "TOOL EXECUTION  Tool Execution: …".
const cleanTitle = computed(() => {
    const raw = String(props.title || '').trim();
    if (!raw) return '';
    const label = typeMeta.value.label.toLowerCase();
    const stripped = raw.replace(new RegExp(`^${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*[:\\-–—]\\s*`, 'i'), '');
    return stripped || raw;
});

const isFailure = computed(() => {
    if (props.status === 'failure') return true;
    const content = (props.statusContent || '').toLowerCase();
    return content.includes('<!-- status:failure -->') ||
           content.includes('execution failed') ||
           content.includes('crashed') ||
           content.includes('error:');
});

const isSuccess = computed(() => {
    if (isFailure.value) return false;
    if (props.status === 'success' || props.status === 'finished') return true;
    const content = (props.statusContent || '').toLowerCase();
    return content.includes('<!-- status:success -->') ||
           content.includes('<!-- status:finished -->') ||
           props.isClosed;
});

// ── SEARCH/REPLACE diff rendering ────────────────────────────────────────
// Agent "Writing code… (operation: replace)" logs arrive as ONE text blob per
// processing block; the body used to be dumped verbatim into a <pre>, so the
// user stared at bare `<<<<<<< SEARCH … ======= … >>>>>>> REPLACE` markers.
// The markers can even be split from their payload (the step splitter turns
// a leading `<<<<<<< SE…` into a step text). So the whole cleaned log is
// scanned as a line list before it is grouped into steps, and each line is
// tagged with a diff role. Only the content lines are rendered — markers are
// chrome. Unchanged lines stay neutral, removed = red, added = green.
const SEARCH_RE = /^\s*<{3,}\s*SEARCH\s*$/i;
const SPLIT_RE  = /^\s*={3,}\s*$/;
const REPLACE_RE = /^\s*>{3,}\s*REPLACE\s*$/i;
// Truncated markers (the log was cut mid-line): `<<<<<<< SE`, `>>>>>>> RE`.
const SEARCH_PARTIAL_RE = /^\s*<{3,}\s*S(E(A(R(C(H)?)?)?)?)?\s*$/i;
const REPLACE_PARTIAL_RE = /^\s*>{3,}\s*R(E(P(L(A(C(E)?)?)?)?)?)?\s*$/i;

/**
 * Assigns a diff role to every raw log line.
 * Roles: 'ctx' (outside any block → neutral), 'del' (inside SEARCH → red),
 * 'add' (after ======= → green), null (structural marker → hidden).
 */
function tagDiffLines(lines) {
    let mode = 'ctx'; // 'ctx' | 'del' | 'add'
    // A marker truncated mid-word (e.g. "<<<<<<< SE") leaves its tail ("ARCH")
    // on the NEXT line — that continuation is marker chrome too, not content.
    let swallowNext = false;
    return lines.map((line) => {
        const trimmed = line.trim();
        if (swallowNext) {
            swallowNext = false;
            // Only swallow a short all-caps token (the marker's remaining word).
            if (/^[A-Z]{1,6}$/.test(trimmed)) return { raw: line, role: null };
        }
        if (SEARCH_RE.test(trimmed)) {
            mode = 'del';
            return { raw: line, role: null };
        }
        if (SEARCH_PARTIAL_RE.test(trimmed)) {
            mode = 'del';
            swallowNext = true;
            return { raw: line, role: null };
        }
        if (mode === 'del' && SPLIT_RE.test(trimmed)) {
            mode = 'add';
            return { raw: line, role: null };
        }
        if (REPLACE_RE.test(trimmed)) {
            mode = 'ctx';
            return { raw: line, role: null };
        }
        if (REPLACE_PARTIAL_RE.test(trimmed)) {
            mode = 'ctx';
            swallowNext = true;
            return { raw: line, role: null };
        }
        return { raw: line, role: mode === 'ctx' ? 'ctx' : mode };
    });
}

// Process lines into structured "Steps"
const steps = computed(() => {
    if (!props.statusContent || !props.statusContent.trim()) return [];

    const cleanContent = props.statusContent.replace(/<!--\s*status:[a-zA-Z0-9_-]+\s*-->/gi, '').trim();
    if (!cleanContent) return [];

    const rawLines = cleanContent.split('\n').map(l => l.trimEnd()).filter(l => l.trim().length > 0);
    const tagged = tagDiffLines(rawLines);
    const processedSteps = [];
    let currentStep = null;

    tagged.forEach(({ raw: line, role }) => {
        // Structural markers are chrome: never rendered, never start a step.
        if (role === null) return;

        const trimmed = line.trim();
        const isBullet = trimmed.startsWith('*') || trimmed.startsWith('-') || trimmed.startsWith('•');

        if (isBullet) {
            currentStep = { text: trimmed.replace(/^[\*\-•]\s*/, ''), subLines: [] };
            processedSteps.push(currentStep);
        } else if (currentStep) {
            currentStep.subLines.push(line);
        } else {
            currentStep = { text: trimmed, subLines: [] };
            processedSteps.push(currentStep);
        }
    });

    // Attach a diff role list per step (the step text itself is always neutral:
    // it carries the bullet/diff header like "Drafting document.").
    processedSteps.forEach((step) => {
        step.roles = tagDiffLines(step.subLines).map((l) => l.role || 'ctx');
        step.hasDiff = step.roles.some((r) => r === 'del' || r === 'add');
    });

    // Live artefact diff fallback: while a patch streams, the body may reach the
    // component only as `artefactCode` (broadcast faster than the message text is
    // flushed). If the log carried no SEARCH/REPLACE payload but the live buffer
    // does, surface it as an extra diff step so the change is visible at once.
    const liveCode = String(props.artefactCode || '');
    const stepsAlreadyHaveDiff = processedSteps.some((s) => s.hasDiff);
    if (!stepsAlreadyHaveDiff && liveCode.includes('<<<<<<<')) {
        const liveLines = liveCode.split('\n').map(l => l.trimEnd()).filter(l => l.trim().length > 0);
        const liveRoles = tagDiffLines(liveLines);
        const kept = liveLines.filter((_, i) => liveRoles[i].role !== null);
        const keptRoles = liveRoles.filter((r) => r.role !== null).map((r) => r.role || 'ctx');
        if (kept.length > 0) {
            const lastStep = processedSteps[processedSteps.length - 1];
            if (lastStep && lastStep.subLines.length === 0) {
                lastStep.subLines = kept;
                lastStep.roles = keptRoles;
                lastStep.hasDiff = true;
            } else {
                processedSteps.push({
                    text: lastStep ? lastStep.text : 'Applying changes',
                    subLines: kept,
                    roles: keptRoles,
                    hasDiff: true,
                    isDiffOnly: true,
                });
            }
        }
    }

    return processedSteps;
});

/**
 * One output line as a diff row ('ctx' | 'del' | 'add'). Rendered inside the
 * step's expandable output list; the class drives the red/green background.
 */
function diffRowClass(role) {
    if (role === 'del') return 'pc-diff-row is-del';
    if (role === 'add') return 'pc-diff-row is-add';
    return 'pc-diff-row is-ctx';
}

function diffRowGutter(role) {
    if (role === 'del') return '-';
    if (role === 'add') return '+';
    return ' ';
}

function copyAllLogs() {
    if (!props.statusContent) return;
    navigator.clipboard.writeText(props.statusContent.replace(/<!--\s*status:[a-zA-Z0-9_-]+\s*-->/gi, '').trim());
    copiedRaw.value = true;
    setTimeout(() => { copiedRaw.value = false; }, 2000);
}
</script>

<template>
    <div
        class="processing-card my-2 font-sans not-prose"
        :class="[
            `tone-${typeMeta.tone}`,
            toolStateClass,
            { 'is-running': !isClosed, 'is-failed': isClosed && isFailure, 'is-done': isClosed && isSuccess }
        ]"
    >
        <!-- Header -->
        <button
            type="button"
            class="pc-head"
            :aria-expanded="isExpanded"
            @click="isExpanded = !isExpanded"
        >
            <!-- status badge -->
            <span class="pc-status">
                <!-- Tool family gets the animated state SVG (blue run / green ok / red fail) -->
                <AgentGlyph v-if="isToolFamily" :kind="toolStatusKind" :size="15" />
                <IconAnimateSpin v-else-if="!isClosed" class="pc-spin" />
                <IconCheckCircle v-else-if="isSuccess" class="pc-ok" />
                <IconXMark v-else-if="isFailure" class="pc-fail" />
            </span>

            <!-- type chip -->
            <span class="pc-type">
                <component :is="typeMeta.icon" class="pc-type-icon" />
                <span class="pc-type-label">{{ typeMeta.label }}</span>
            </span>

            <!-- title -->
            <span class="pc-title" :title="cleanTitle">{{ cleanTitle }}</span>

            <span v-if="isClosed && isFailure" class="pc-pill fail">Failed</span>
            <span v-else-if="isClosed" class="pc-pill ok">Done</span>
            <span v-else class="pc-pill live">Running</span>

            <button
                v-if="isArtefactFamily && artefactTitle"
                type="button"
                class="pc-open-sidebar"
                title="Open in the workspace sidebar"
                aria-label="Open artefact in sidebar"
                @click.stop="openArtefactInSidebar"
            >
                <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M14 4h6v6" />
                    <path d="M20 4L10 14" />
                    <path d="M18 13v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h5" />
                </svg>
                <span class="pc-open-sidebar-label">Open</span>
            </button>

            <IconChevronRight class="pc-caret" :class="{ 'is-open': isExpanded }" />
        </button>

        <!-- Running sweep (hidden once finished) -->
        <div v-if="!isClosed" class="pc-sweep" aria-hidden="true"></div>

        <!-- Timeline (expanded) -->
        <Transition name="pc-expand">
            <div v-if="isExpanded" class="pc-body">
                <!-- Live artefact code (colourised) while it streams -->
                <div v-if="isArtefactFamily && hasLiveCode" class="pc-live-code">
                    <CodeBlock :language="artefactLang || 'plaintext'" :code="artefactCode" />
                </div>
                <div v-if="steps.length === 0" class="pc-empty">
                    {{ isClosed ? 'Process finished (no detailed log output).' : 'Waiting for execution events…' }}
                </div>

                <ol v-else class="pc-timeline">
                    <li v-for="(step, idx) in steps" :key="idx" class="pc-step">
                        <span
                            class="pc-step-dot"
                            :class="{
                                'is-current': idx === steps.length - 1 && !isClosed,
                                'is-fail': isFailure && idx === steps.length - 1,
                                'is-done': !(idx === steps.length - 1 && !isClosed)
                            }"
                        ></span>
                        <div class="pc-step-body">
                            <div v-if="!step.isDiffOnly" class="pc-step-row">
                                <span class="pc-step-text" :class="{ 'is-current': idx === steps.length - 1 && !isClosed }">{{ step.text }}</span>
                                <span class="pc-step-index">{{ idx + 1 < 10 ? '0' + (idx + 1) : idx + 1 }}</span>
                            </div>
                            <details v-if="step.subLines.length > 0" class="pc-sublines" :open="step.subLines.length <= 6">
                                <summary>
                                    <IconChevronRight class="pc-summary-caret" />
                                    <span>
                                        {{ step.subLines.length }} output line{{ step.subLines.length === 1 ? '' : 's' }}
                                        <template v-if="step.hasDiff"> (diff)</template>
                                    </span>
                                </summary>
                                <!-- SEARCH/REPLACE blocks → structured diff (unchanged
                                     neutral, removed red, added green). Plain logs keep
                                     the original monospace <pre>. -->
                                <div v-if="step.hasDiff" class="pc-diff">
                                    <div
                                        v-for="(line, li) in step.subLines"
                                        :key="`d-${li}`"
                                        :class="diffRowClass(step.roles[li])"
                                    >
                                        <span class="pc-diff-gutter" aria-hidden="true">{{ diffRowGutter(step.roles[li]) }}</span>
                                        <span class="pc-diff-text">{{ line }}</span>
                                    </div>
                                </div>
                                <pre v-else class="pc-subpre">{{ step.subLines.join('\n') }}</pre>
                            </details>
                        </div>
                    </li>
                </ol>

                <div class="pc-foot">
                    <span v-if="!isClosed" class="pc-foot-live">
                        <span class="pc-foot-dot"></span> Running next step…
                    </span>
                    <span v-else-if="isFailure" class="pc-foot-fail">Process terminated with errors</span>
                    <span v-else class="pc-foot-ok">Process completed</span>

                    <button type="button" class="pc-copy" @click="copyAllLogs" title="Copy logs to clipboard">
                        <IconCopy class="w-3 h-3" />
                        <span>{{ copiedRaw ? 'Copied!' : 'Copy logs' }}</span>
                    </button>
                </div>
            </div>
        </Transition>
    </div>
</template>

<style scoped>
/* ── Card shell ─────────────────────────────────────────────────────────── */
.processing-card {
    position: relative;
    border-radius: 12px;
    border: 1px solid var(--border-muted, var(--brand-border-muted, #cbd5e1));
    background: var(--bg-card, var(--brand-bg-card, #f8fafc));
    color: var(--text-main, var(--brand-text-main, #0f172a));
    overflow: hidden;
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.processing-card.is-running {
    border-color: color-mix(in srgb, var(--brand-primary, #3b82f6) 45%, var(--border-muted, #cbd5e1));
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--brand-primary, #3b82f6) 12%, transparent);
}
.processing-card.is-failed {
    border-color: color-mix(in srgb, #ef4444 45%, var(--border-muted, #cbd5e1));
}

/* Type accents (left border + chip colour).
   The `tool` family is STATE-DRIVEN: blue while executing, green on success,
   red on failure — see .state-* rules below which override --tone. */
.processing-card.tone-tool     { --tone: #3b82f6; }
.processing-card.tone-artefact { --tone: #7c3aed; }
.processing-card.tone-note     { --tone: #d97706; }
.processing-card.tone-context  { --tone: #0ea5e9; }
.processing-card.tone-process  { --tone: #64748b; }

/* Tool state overrides: blue running → green success → red failure */
.processing-card.tone-tool.state-running { --tone: #3b82f6; }
.processing-card.tone-tool.state-success { --tone: #10b981; }
.processing-card.tone-tool.state-failed  { --tone: #ef4444; }

.processing-card.tone-tool.state-running { border-color: color-mix(in srgb, #3b82f6 45%, var(--border-muted, #cbd5e1)); }
.processing-card.tone-tool.state-success { border-color: color-mix(in srgb, #10b981 40%, var(--border-muted, #cbd5e1)); }
.processing-card.tone-tool.state-failed  { border-color: color-mix(in srgb, #ef4444 45%, var(--border-muted, #cbd5e1)); }

/* ── Header ─────────────────────────────────────────────────────────────── */
.pc-head {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 8px 10px 8px 12px;
    border: 0;
    border-left: 3px solid var(--tone, #64748b);
    background: transparent;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    transition: background-color 0.15s ease;
}
.pc-head:hover { background: var(--bg-hover, var(--brand-bg-hover, #e2e8f0)); }
.pc-head:focus-visible { outline: 2px solid var(--brand-primary, #3b82f6); outline-offset: -2px; }

.pc-status { display: inline-flex; align-items: center; flex-shrink: 0; }
.pc-spin { width: 14px; height: 14px; animation: pc-spin 0.8s linear infinite; color: var(--tone, #3b82f6); }
.pc-ok   { width: 14px; height: 14px; color: #10b981; }
.pc-fail { width: 14px; height: 14px; color: #ef4444; }

.pc-type {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 7px;
    border-radius: 6px;
    background: color-mix(in srgb, var(--tone, #64748b) 14%, transparent);
    color: var(--tone, #64748b);
    font-size: 9.5px;
    font-weight: 800;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    flex-shrink: 0;
}
.pc-type-icon { width: 12px; height: 12px; flex-shrink: 0; }

.pc-title {
    flex: 1 1 auto;
    min-width: 0;
    font-size: 12px;
    font-weight: 600;
    font-family: ui-monospace, 'SF Mono', Consolas, monospace;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--text-main, #0f172a);
}

.pc-pill {
    padding: 1px 7px;
    border-radius: 999px;
    font-size: 9px;
    font-weight: 900;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    flex-shrink: 0;
}
.pc-pill.live { background: color-mix(in srgb, var(--tone, #3b82f6) 16%, transparent); color: var(--tone, #3b82f6); }
.pc-pill.ok   { background: rgba(16, 185, 129, 0.16); color: #059669; }
.pc-pill.fail { background: rgba(239, 68, 68, 0.16); color: #dc2626; }

.pc-caret {
    width: 12px;
    height: 12px;
    flex-shrink: 0;
    opacity: 0.55;
    transition: transform 0.2s ease;
}
.pc-caret.is-open { transform: rotate(90deg); }

/* ── Open-in-sidebar button (artefact blocks) ───────────────────────────── */
.pc-open-sidebar {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 6px;
    border: 1px solid color-mix(in srgb, var(--tone, #7c3aed) 35%, var(--border-muted, #cbd5e1));
    background: color-mix(in srgb, var(--tone, #7c3aed) 10%, transparent);
    color: var(--tone, #7c3aed);
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.03em;
    cursor: pointer;
    flex-shrink: 0;
    transition: background-color 0.15s ease, color 0.15s ease;
}
.pc-open-sidebar:hover {
    background: var(--tone, #7c3aed);
    color: #fff;
}
.pc-open-sidebar:focus-visible {
    outline: 2px solid var(--brand-primary, #3b82f6);
    outline-offset: 2px;
}
.pc-live-code {
    margin-bottom: 10px;
}

/* ── Running sweep ──────────────────────────────────────────────────────── */
.pc-sweep {
    position: relative;
    height: 2px;
    overflow: hidden;
    background: color-mix(in srgb, var(--tone, #3b82f6) 12%, transparent);
}
.pc-sweep::after {
    content: '';
    position: absolute;
    inset: 0;
    width: 40%;
    background: linear-gradient(90deg, transparent, var(--tone, #3b82f6), transparent);
    animation: pc-sweep 1.4s ease-in-out infinite;
}

/* ── Body ───────────────────────────────────────────────────────────────── */
.pc-body {
    padding: 10px 12px 8px;
    border-top: 1px solid var(--border-muted, #cbd5e1);
    background: var(--bg-app, var(--brand-bg-app, #ffffff));
}

.pc-empty {
    font-size: 11px;
    font-style: italic;
    color: var(--text-dim, #94a3b8);
    padding: 2px 0;
}

.pc-timeline {
    list-style: none;
    margin: 0;
    padding: 0 0 0 4px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    position: relative;
}
.pc-timeline::before {
    content: '';
    position: absolute;
    left: 5px;
    top: 4px;
    bottom: 6px;
    width: 1px;
    background: var(--border-muted, #cbd5e1);
}
.pc-step { display: flex; gap: 9px; position: relative; }

.pc-step-dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    margin-top: 3px;
    flex-shrink: 0;
    border: 2px solid var(--bg-app, #ffffff);
    background: var(--border-muted, #cbd5e1);
    box-shadow: 0 0 0 1px var(--border-muted, #cbd5e1);
}
.pc-step-dot.is-done    { background: #10b981; box-shadow: 0 0 0 1px #10b981; }
.pc-step-dot.is-current { background: var(--tone, #3b82f6); box-shadow: 0 0 0 3px color-mix(in srgb, var(--tone, #3b82f6) 22%, transparent); animation: pc-pulse 1.3s ease-in-out infinite; }
.pc-step-dot.is-fail    { background: #ef4444; box-shadow: 0 0 0 1px #ef4444; }

.pc-step-body { flex: 1 1 auto; min-width: 0; }
.pc-step-row { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.pc-step-text {
    font-size: 11.5px;
    font-family: ui-monospace, 'SF Mono', Consolas, monospace;
    line-height: 1.5;
    color: var(--text-main, #334155);
    word-break: break-word;
}
.pc-step-text.is-current { color: var(--tone, #3b82f6); font-weight: 700; }
.pc-step-index { font-size: 9px; font-family: ui-monospace, monospace; color: var(--text-dim, #94a3b8); flex-shrink: 0; }

.pc-sublines { margin-top: 4px; }
.pc-sublines > summary {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    cursor: pointer;
    list-style: none;
    font-size: 9.5px;
    font-weight: 800;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    color: var(--text-dim, #94a3b8);
}
.pc-sublines > summary::-webkit-details-marker { display: none; }
.pc-summary-caret { width: 10px; height: 10px; transition: transform 0.15s ease; }
.pc-sublines[open] .pc-summary-caret { transform: rotate(90deg); }

.pc-subpre {
    margin: 6px 0 0;
    padding: 8px 10px;
    border-radius: 8px;
    border: 1px solid var(--border-muted, #cbd5e1);
    background: var(--bg-card, #f8fafc);
    color: var(--text-main, #334155);
    font-size: 11px;
    line-height: 1.5;
    font-family: ui-monospace, 'SF Mono', Consolas, monospace;
    white-space: pre-wrap;
    word-break: break-word;
    max-height: 220px;
    overflow: auto;
}

/* ── Diff rendering (SEARCH/REPLACE blocks) ─────────────────────────────── */
.pc-diff {
    margin-top: 6px;
    max-height: 220px;
    overflow: auto;
    border-radius: 8px;
    border: 1px solid var(--border-muted, #cbd5e1);
    background: var(--bg-card, #f8fafc);
    font-family: ui-monospace, 'SF Mono', Consolas, monospace;
    font-size: 11px;
    line-height: 1.55;
}
.pc-diff-row {
    display: flex;
    align-items: baseline;
    gap: 6px;
    padding: 0 8px;
    white-space: pre-wrap;
    word-break: break-word;
    color: var(--text-main, #334155);
}
.pc-diff-row.is-ctx { background: transparent; }
.pc-diff-row.is-del {
    background: rgba(239, 68, 68, 0.14);
    color: #b91c1c;
    box-shadow: inset 3px 0 0 #ef4444;
}
.pc-diff-row.is-add {
    background: rgba(16, 185, 129, 0.14);
    color: #047857;
    box-shadow: inset 3px 0 0 #10b981;
}
.pc-diff-gutter {
    flex: 0 0 auto;
    width: 10px;
    text-align: center;
    user-select: none;
    opacity: 0.75;
    font-weight: 700;
}
.pc-diff-text {
    flex: 1 1 auto;
    min-width: 0;
    white-space: pre-wrap;
    word-break: break-word;
}

/* ── Footer ─────────────────────────────────────────────────────────────── */
.pc-foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-top: 10px;
    padding-top: 7px;
    border-top: 1px dashed var(--border-muted, #cbd5e1);
    font-size: 10px;
    font-family: ui-monospace, monospace;
    color: var(--text-dim, #94a3b8);
}
.pc-foot-live { display: inline-flex; align-items: center; gap: 6px; color: var(--tone, #3b82f6); }
.pc-foot-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; animation: pc-pulse 1.2s ease-in-out infinite; }
.pc-foot-ok   { color: #059669; }
.pc-foot-fail { color: #dc2626; }

.pc-copy {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 6px;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: inherit;
    font: inherit;
    cursor: pointer;
    transition: background-color 0.15s ease, color 0.15s ease;
}
.pc-copy:hover { background: var(--bg-hover, #e2e8f0); color: var(--brand-primary, #3b82f6); }

/* ── Expand transition ──────────────────────────────────────────────────── */
.pc-expand-enter-active, .pc-expand-leave-active { transition: max-height 0.28s ease, opacity 0.2s ease; overflow: hidden; }
.pc-expand-enter-from, .pc-expand-leave-to { max-height: 0; opacity: 0; }
.pc-expand-enter-to, .pc-expand-leave-from { max-height: 900px; opacity: 1; }

@keyframes pc-spin  { to { transform: rotate(360deg); } }
@keyframes pc-sweep { 0% { transform: translateX(-100%); } 100% { transform: translateX(350%); } }
@keyframes pc-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.45; } }

@media (prefers-reduced-motion: reduce) {
    .pc-spin, .pc-sweep::after, .pc-step-dot.is-current, .pc-foot-dot { animation: none !important; }
}
</style>


// frontend/webui/src/services/contextStatusParts.js
/**
 * Shared mapping from a lollms_client ``get_context_status()`` report to the
 * coloured segments used by the chat context bar (ChatInput.vue) and the
 * Context Diagnostic modal (ContextViewModal.vue).
 *
 * The library reports an additive ``zones`` map (``system_context`` with a
 * nested ``breakdown``, ``message_history``, ``discussion_images``,
 * ``tool_protocol``, ``compression_savings``) plus a top-level ``breakdown``
 * category view. Reading only a handful of legacy breakdown keys silently
 * hid entire zones from the UI (total said 12,833 tok while the cards summed
 * to 6,113), so this module:
 *   1. reads the keys the library actually emits today, and
 *   2. sweeps ANY remaining unread breakdown entry into an "Other system"
 *      bucket, so the segments always reconcile with ``current_tokens``.
 */

/** Breakdown keys already attributed to a named segment. */
const USED_SYSTEM_KEYS = new Set([
    'system_prompt',
    'pruning_summary',
    'memory',
    'working_memory',
    'deep_memory',
    'user_data_zone',
    'discussion_data_zone',
    'personality_data_zone',
    'scratchpad',
    'artefact_files',
    'workspace_tree',
    'personality_system_prompt',
    'personality_skills',
    'personality_tools',
]);

const tok = (entry) => Number(entry?.tokens) || 0;

/**
 * @param {object|null|undefined} status The context_status payload.
 * @param {object} [opts]
 * @param {number} [opts.draftTokens] Live user-input draft tokens (bar only).
 * @returns {Array<{label:string, val:number, color:string, text:string, border:string, bg:string, icon:string}>}
 */
export function buildContextParts(status, opts = {}) {
    if (!status) return [];

    const zones = status.zones || {};
    const sys = zones.system_context?.breakdown || {};
    const history = zones.message_history?.breakdown || {};
    const parts = [];

    // 1. Directives (indigo) — discussion prompt + per-call personality prompt + pruning summary.
    const directiveTokens =
        tok(sys.system_prompt) +
        tok(sys.personality_system_prompt) +
        tok(sys.pruning_summary);
    if (directiveTokens > 0) {
        parts.push({
            label: 'Directives',
            val: directiveTokens,
            color: 'bg-indigo-600',
            text: 'text-indigo-600',
            border: 'border-indigo-200 dark:border-indigo-900/50',
            bg: 'bg-indigo-50/30 dark:bg-indigo-900/10',
            icon: 'IconCpuChip',
        });
    }

    // 2. Memory Bank (teal) — long-term memory + memory-manager zones.
    const memoryTokens = tok(sys.memory) + tok(sys.working_memory) + tok(sys.deep_memory);
    if (memoryTokens > 0) {
        parts.push({
            label: 'Memory Bank',
            val: memoryTokens,
            color: 'bg-teal-500',
            text: 'text-teal-600',
            border: 'border-teal-200 dark:border-teal-900/50',
            bg: 'bg-teal-50/30 dark:bg-teal-900/10',
            icon: 'IconThinking',
        });
    }

    // 3. Context Zones (amber) — user/discussion/personality data zones.
    const zoneTokens =
        tok(sys.user_data_zone) + tok(sys.discussion_data_zone) + tok(sys.personality_data_zone);
    if (zoneTokens > 0) {
        parts.push({
            label: 'Context Zones',
            val: zoneTokens,
            color: 'bg-amber-500',
            text: 'text-amber-600',
            border: 'border-amber-200 dark:border-amber-900/50',
            bg: 'bg-amber-50/30 dark:bg-amber-900/10',
            icon: 'IconDataZone',
        });
    }

    // 4. Workspace Files (blue) — loaded artefact bodies + personality skills/tools.
    const artefactTokens =
        tok(sys.artefact_files) + tok(sys.personality_skills) + tok(sys.personality_tools);
    if (artefactTokens > 0) {
        parts.push({
            label: 'Workspace Files',
            val: artefactTokens,
            color: 'bg-blue-600',
            text: 'text-blue-600',
            border: 'border-blue-200 dark:border-blue-900/50',
            bg: 'bg-blue-50/30 dark:bg-blue-900/10',
            icon: 'IconFileText',
        });
    }

    // 5. Agent Scratchpad (slate) — plan / thoughts working area.
    const scratchpadTokens = tok(sys.scratchpad);
    if (scratchpadTokens > 0) {
        parts.push({
            label: 'Agent Scratchpad',
            val: scratchpadTokens,
            color: 'bg-slate-500',
            text: 'text-slate-600',
            border: 'border-slate-200 dark:border-slate-900/50',
            bg: 'bg-slate-50/30 dark:bg-slate-900/10',
            icon: 'IconSparkles',
        });
    }

    // 6. Conversation History (emerald) — rendered message text.
    const historyTextTokens = Number(history.text_tokens) || 0;
    if (historyTextTokens > 0) {
        parts.push({
            label: 'Chat History',
            val: historyTextTokens,
            color: 'bg-emerald-600',
            text: 'text-emerald-600',
            border: 'border-emerald-200 dark:border-emerald-900/50',
            bg: 'bg-emerald-50/30 dark:bg-emerald-900/10',
            icon: 'IconMessage',
        });
    }

    // 7. Visual Data (rose) — message + discussion images.
    const totalImageTokens =
        (Number(history.image_tokens) || 0) + (Number(zones.discussion_images?.tokens) || 0);
    if (totalImageTokens > 0) {
        parts.push({
            label: 'Visual Data',
            val: totalImageTokens,
            color: 'bg-rose-500',
            text: 'text-rose-600',
            border: 'border-rose-200 dark:border-rose-900/50',
            bg: 'bg-rose-50/30 dark:bg-rose-900/10',
            icon: 'IconPhoto',
        });
    }

    // 8. Native tool protocol (fuchsia) — provider-side schema/framing estimate.
    const toolProtocolTokens = Number(zones.tool_protocol?.tokens) || 0;
    if (toolProtocolTokens > 0) {
        parts.push({
            label: 'Tool Protocol',
            val: toolProtocolTokens,
            color: 'bg-fuchsia-600',
            text: 'text-fuchsia-600',
            border: 'border-fuchsia-200 dark:border-fuchsia-900/50',
            bg: 'bg-fuchsia-50/30 dark:bg-fuchsia-900/10',
            icon: 'IconSparkles',
        });
    }

    // 9. Reconciliation sweep — anything the library emits under a new key is
    // surfaced rather than silently vanishing from the breakdown.
    const workspaceTreeTokens = tok(sys.workspace_tree);
    const unreadSystemTokens = Object.entries(sys).reduce((sum, [key, entry]) => {
        if (USED_SYSTEM_KEYS.has(key)) return sum;
        return sum + tok(entry);
    }, 0);
    const otherTokens = workspaceTreeTokens + unreadSystemTokens;
    if (otherTokens > 0) {
        parts.push({
            label: 'Other System',
            val: otherTokens,
            color: 'bg-gray-500',
            text: 'text-gray-600',
            border: 'border-gray-200 dark:border-gray-700/50',
            bg: 'bg-gray-50/30 dark:bg-gray-900/10',
            icon: 'IconInfo',
        });
    }

    // 10. Compression savings (reclaimed tokens) — shown as a negative-value
    // note in the bar so the segments explain why the total is lower.
    const savings = Number(status.breakdown?.compression_savings) || 0;
    if (savings > 0) {
        parts.push({
            label: 'Compression Savings',
            val: -savings,
            color: 'bg-green-400',
            text: 'text-green-600',
            border: 'border-green-200 dark:border-green-900/50',
            bg: 'bg-green-50/30 dark:bg-green-900/10',
            icon: 'IconSparkles',
        });
    }

    // 11. Live user input (violet) — only the bar passes draft tokens.
    const draftTokens = Number(opts.draftTokens) || 0;
    if (draftTokens > 0) {
        parts.push({
            label: 'Current Message Draft',
            val: draftTokens,
            color: 'bg-violet-600',
            text: 'text-violet-600',
            border: 'border-violet-200 dark:border-violet-900/50',
            bg: 'bg-violet-50/30 dark:bg-violet-900/10',
            icon: 'IconMessage',
        });
    }

    return parts;
}

/**
 * Sum of the segments a bar/modal should draw (excludes the negative
 * compression-savings entry, which reduces ``current_tokens`` itself).
 */
export function sumContextParts(parts) {
    return (parts || []).reduce((acc, part) => acc + (part.val > 0 ? part.val : 0), 0);
}

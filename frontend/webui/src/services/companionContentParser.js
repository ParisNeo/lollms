
// frontend/webui/src/services/companionContentParser.js
/**
 * Companion-side protocol parsing.
 *
 * The Apps Studio companion receives the SAME assistant payload as the main
 * chat: conversational prose interleaved with Lollms protocol tags
 * (<processing>, <tool>, <tool_call>, <artifact>, <note>, <skill>,
 * <lollms_inline>, <lollms_form>, <lollms_widget/lollms_building>, <mem_*>,
 * <generate_image>, <artefact_image>, <round/> and the <done/> control tag).
 *
 * Printing that content verbatim inside a 470px panel floods the transcript
 * with tool logs and raw markup. This module performs ONE ordered scan and
 * returns compact, render-ready parts so the overlay can collapse every
 * protocol block into a rounded card and turn <round> markers into dividers.
 *
 * The scan is intentionally tolerant: every block pattern accepts an
 * unterminated closing tag (matched to end-of-string) so streaming content is
 * parsed correctly while the model is still writing.
 */

const STATUS_COMMENT_RE = /<!--\s*status:([a-zA-Z0-9_-]+)\s*-->/i;
const ANY_COMMENT_RE = /<!--[\s\S]*?-->/g;
const ATTRIBUTE_RE = /([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/g;
const NOISE_LINE_RE = /^[-=_*~.#\s]+$/;

/** Parse an XML-ish attribute string into a plain object. */
export function parseTagAttributes(raw) {
    const attrs = {};
    if (typeof raw !== 'string' || !raw) return attrs;
    ATTRIBUTE_RE.lastIndex = 0;
    let match;
    while ((match = ATTRIBUTE_RE.exec(raw)) !== null) {
        attrs[match[1]] = match[2] ?? match[3] ?? match[4] ?? '';
    }
    return attrs;
}

function humanizeToken(token) {
    const clean = String(token || '').replace(/[_-]+/g, ' ').trim();
    if (!clean) return '';
    return clean.charAt(0).toUpperCase() + clean.slice(1);
}

function firstMeaningfulLine(text) {
    const line = String(text || '')
        .split('\n')
        .map(entry => entry.trim())
        .find(entry => entry && !NOISE_LINE_RE.test(entry));
    if (!line) return '';
    return line.length > 120 ? `${line.slice(0, 120)}…` : line;
}

function countLines(text) {
    const value = String(text || '');
    return value.trim() ? value.split('\n').length : 0;
}

function hasClosingTag(raw, tagName) {
    return String(raw || '').toLowerCase().includes(`</${String(tagName).toLowerCase()}>`);
}

/** Pull the tool name out of a <tool> / <tool_call> JSON payload. */
function extractToolName(body) {
    const text = String(body || '').trim();
    if (!text) return '';
    try {
        const parsed = JSON.parse(text);
        if (parsed && typeof parsed === 'object') {
            return String(parsed.name || parsed.tool || parsed.tool_name || '');
        }
    } catch {
        // Not JSON — fall back to a targeted regex below.
    }
    const match = text.match(/"(?:name|tool|tool_name)"\s*:\s*"([^"]+)"/i);
    return match ? match[1] : '';
}

function formatRoundLabel(rawId) {
    const id = String(rawId || '').trim();
    if (!id) return 'Round';
    if (/^\d+$/.test(id)) return `Round ${id}`;
    const named = id.match(/^round[\s_-]*(.*)$/i);
    if (named) return named[1] ? `Round ${named[1].replace(/_/g, ' ')}` : 'Round';
    return `Round: ${id.replace(/_/g, ' ')}`;
}

const MEDIA_TONES = {
    annotate: 'image',
    generate_image: 'image',
    edit_image: 'image',
    generate_slides: 'image',
    street_view: 'image',
    schedule_task: 'plan',
    youtube: 'widget',
    youtube_video: 'widget',
    synthesize_speech: 'audio',
    generate_speech: 'audio',
    generate_video: 'video',
    edit_video: 'video',
    generate_music: 'audio',
    edit_music: 'audio',
};

/**
 * One definition per protocol block. `pattern` MUST be case-insensitive; the
 * scanner adds the global flag itself so the same definition is reusable.
 */
const BLOCK_DEFINITIONS = [
    {
        // <processing type="tool" title="…"> … </processing> <!-- status:… -->
        pattern: /<processing\b([^>]*)>([\s\S]*?)(?:<\/processing>(?:\s*<!--\s*status:([a-zA-Z0-9_-]+)\s*-->)?|$)/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[1]);
            const inner = match[2] || '';
            const innerStatus = inner.match(STATUS_COMMENT_RE);
            const outgoingStatus = match[3] || '';
            const body = inner.replace(ANY_COMMENT_RE, '').trim();
            const moduleType = String(attrs.type || 'process');
            return {
                kind: 'processing',
                tone: 'processing',
                label: attrs.title || humanizeToken(moduleType) || 'Processing',
                meta: attrs.title && moduleType !== 'process' ? humanizeToken(moduleType) : '',
                status: (innerStatus ? innerStatus[1] : outgoingStatus).toLowerCase(),
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], 'processing'),
            };
        },
    },
    {
        //  thinking …  / 
        pattern: /<(think|thought)\b[^>]*>([\s\S]*?)(?:<\/(?:think|thought)>|$)/i,
        build: (match) => {
            const body = (match[2] || '').trim();
            return {
                kind: 'thinking',
                tone: 'thinking',
                label: 'Thinking',
                preview: firstMeaningfulLine(body),
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], 'think') || hasClosingTag(match[0], 'thought'),
            };
        },
    },
    {
        // <round id="2"/> or <round id="2">milestone</round>
        pattern: /<round\b([^>]*?)(?:\/>|>([\s\S]*?)<\/round>)/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[1]);
            const note = (match[2] || '').trim();
            return {
                kind: 'round',
                tone: 'round',
                label: formatRoundLabel(attrs.id),
                preview: note ? firstMeaningfulLine(note) : '',
            };
        },
    },
    {
        // <tool>{"name": …}</tool>
        pattern: /<tool\b([^>]*)>([\s\S]*?)(?:<\/tool>|$)/i,
        build: (match) => {
            const body = (match[2] || '').trim();
            return {
                kind: 'action',
                tone: 'tool',
                label: extractToolName(body) || 'Tool call',
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], 'tool'),
            };
        },
    },
    {
        // <tool_call>{"name": …}</tool_call>
        pattern: /<tool_call\b[^>]*>([\s\S]*?)(?:<\/tool_call>|$)/i,
        build: (match) => {
            const body = (match[1] || '').trim();
            return {
                kind: 'action',
                tone: 'tool',
                label: extractToolName(body) || 'Tool call',
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], 'tool_call'),
            };
        },
    },
    {
        // <artifact name="app.js" type="code"> … </artifact>
        pattern: /<artifacts?\b([^>]*)>([\s\S]*?)(?:<\/artifacts?>|$)/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[1]);
            const body = (match[2] || '').trim();
            const operation = String(attrs.action || attrs.operation || attrs.mode || '').toLowerCase();
            const meta = [attrs.type || attrs.art_type, operation].filter(Boolean).join(' · ');
            return {
                kind: 'action',
                tone: 'artifact',
                label: attrs.name || attrs.title || attrs.filename || 'Artifact',
                meta,
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], 'artifact') || hasClosingTag(match[0], 'artifacts'),
            };
        },
    },
    {
        // <note title="…"> … </note>
        pattern: /<note\b([^>]*)>([\s\S]*?)(?:<\/note>|$)/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[1]);
            const body = (match[2] || '').trim();
            return {
                kind: 'action',
                tone: 'note',
                label: attrs.title || 'Note',
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], 'note'),
            };
        },
    },
    {
        // <skill title="…" category="…"> … </skill>
        pattern: /<skill\b([^>]*)>([\s\S]*?)(?:<\/skill>|$)/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[1]);
            const body = (match[2] || '').trim();
            return {
                kind: 'action',
                tone: 'skill',
                label: attrs.title || attrs.name || 'Skill',
                meta: attrs.category || '',
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], 'skill'),
            };
        },
    },
    {
        // <lollms_form title="…"> … </lollms_form>
        pattern: /<lollms_form\b([^>]*)>([\s\S]*?)(?:<\/lollms_form>|$)/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[1]);
            const body = (match[2] || '').trim();
            return {
                kind: 'action',
                tone: 'form',
                label: attrs.title || 'Form',
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], 'lollms_form'),
            };
        },
    },
    {
        // <lollms_inline title="…"> … </lollms_inline>
        pattern: /<lollms_inline\b([^>]*)>([\s\S]*?)(?:<\/lollms_inline>|$)/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[1]);
            const body = (match[2] || '').trim();
            return {
                kind: 'action',
                tone: 'widget',
                label: attrs.title || 'Inline widget',
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], 'lollms_inline'),
            };
        },
    },
    {
        // <lollms_widget id="…"/>
        pattern: /<lollms_widget\b([^>]*?)\/?>/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[1]);
            return {
                kind: 'action',
                tone: 'widget',
                label: attrs.title || 'Widget',
                meta: attrs.id || '',
            };
        },
    },
    {
        // <lollms_building … /> / <lollms_working … /> / <lollms_form_anchor id="…"/>
        pattern: /<lollms_(building|working|form_anchor)\b([^>]*?)\/?>/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[2]);
            const isFormAnchor = String(match[1]).toLowerCase() === 'form_anchor';
            return {
                kind: 'action',
                tone: isFormAnchor ? 'form' : 'plan',
                label: isFormAnchor
                    ? 'Form anchor'
                    : (attrs.label || attrs.message || 'Building'),
                meta: attrs.title || attrs.id || '',
            };
        },
    },
    {
        // <artefact_image id="…"/>
        pattern: /<artefact_image\b([^>]*?)\/?>/i,
        build: (match) => {
            const attrs = parseTagAttributes(match[1]);
            return {
                kind: 'action',
                tone: 'image',
                label: 'Image',
                meta: attrs.id || '',
            };
        },
    },
    {
        // [!](image_uuid.png) — inline artefact image reference
        pattern: /\[!\]\(\s*([^)\s]+)\s*\)/i,
        build: (match) => ({
            kind: 'action',
            tone: 'image',
            label: 'Image',
            meta: match[1] || '',
        }),
    },
    {
        // <mem_load id="…"/> / <mem_search>…</mem_search> / <mem_remember>…</mem_remember>
        pattern: /<mem_(\w+)\b([^>]*?)(?:\/>|>([\s\S]*?)<\/mem_\1>)/i,
        build: (match) => {
            const action = String(match[1] || '').toLowerCase();
            const attrs = parseTagAttributes(match[2]);
            const body = (match[3] || '').trim();
            return {
                kind: 'action',
                tone: 'memory',
                label: `Memory: ${humanizeToken(action)}`,
                meta: attrs.id || '',
                body,
                lines: countLines(body),
                closed: Boolean(body),
            };
        },
    },
    {
        // Media / task / embed tags that carry an inline payload.
        // `generate_speech` is the alias models emit for the canonical
        // `synthesize_speech`; both collapse into one media card.
        pattern: /<(annotate|generate_image|edit_image|generate_slides|street_view|schedule_task|youtube|youtube_video|synthesize_speech|generate_speech|generate_video|edit_video|generate_music|edit_music)\b([^>]*)>([\s\S]*?)(?:<\/\1>|$)/i,
        build: (match) => {
            const tagName = String(match[1]).toLowerCase();
            const attrs = parseTagAttributes(match[2]);
            const body = (match[3] || '').trim();
            return {
                kind: 'action',
                tone: MEDIA_TONES[tagName] || 'tool',
                label: attrs.title || humanizeToken(tagName),
                meta: attrs.name || attrs.id || '',
                body,
                lines: countLines(body),
                closed: hasClosingTag(match[0], tagName),
            };
        },
    },
    {
        // Stray reasoning closer left over when the opening tag lived in another
        // message (paired blocks are consumed by the definition above).
        pattern: /<\/(?:think|thought)>/i,
        build: () => null,
    },
    {
        // End/done control tag → render a compact "end of response" tile in the
        // companion transcript instead of silently dropping it or leaking markup.
        pattern: /<\/?(?:done|end)\s*\/?>/i,
        build: (match) => {
            const raw = String(match[0] || '').trim();
            return {
                kind: 'end',
                tone: 'round',
                label: raw.startsWith('</') ? 'End of response' : 'End marker',
            };
        },
    },
    {
        pattern: /<effort\b[^>]*?\/?>/i,
        build: () => null,
    },
];

/** Ranges that must never be parsed as protocol blocks (code samples). */
function collectCodeRanges(source) {
    const ranges = [];
    let match;
    const fenced = /```[\s\S]*?```/g;
    while ((match = fenced.exec(source)) !== null) {
        ranges.push({ start: match.index, end: match.index + match[0].length });
    }
    const inline = /`[^`\n]+`/g;
    while ((match = inline.exec(source)) !== null) {
        ranges.push({ start: match.index, end: match.index + match[0].length });
    }
    return ranges;
}

function collectHits(source) {
    const hits = [];
    for (const definition of BLOCK_DEFINITIONS) {
        const flags = definition.pattern.flags.includes('g')
            ? definition.pattern.flags
            : `${definition.pattern.flags}g`;
        const regex = new RegExp(definition.pattern.source, flags);
        let match;
        while ((match = regex.exec(source)) !== null) {
            if (match[0].length === 0) {
                regex.lastIndex += 1;
                continue;
            }
            hits.push({
                start: match.index,
                end: match.index + match[0].length,
                match,
                definition,
            });
        }
    }
    // Earliest first; on a tie the longest block wins (outer blocks swallow nested ones).
    hits.sort((a, b) => (a.start - b.start) || (b.end - a.end));
    return hits;
}

function isInsideRanges(position, ranges) {
    return ranges.some(range => position >= range.start && position < range.end);
}

/**
 * Self-closing machine tags emitted around artefact writes. They carry no
 * human-readable value (the FILES panel already lists the files), so they are
 * stripped from prose instead of being rendered as raw XML.
 */
const ARTEFACT_TAG_RE = /<lollms_art[ei]facts?\b[^>]*>(?:<\/lollms_art[ei]facts?>)?/gi;

function pushTextPart(parts, raw) {
    const text = String(raw || '')
        .replace(ANY_COMMENT_RE, '')
        .replace(ARTEFACT_TAG_RE, '')
        .replace(/^\n+/, '')
        .replace(/\s+$/, '');
    if (!text.trim()) return;
    parts.push({ kind: 'text', tone: 'text', text });
}

/** A lone round marker is noise; only show dividers for multi-round turns. */
function applyRoundPolicy(parts) {
    const roundCount = parts.filter(part => part.kind === 'round').length;
    if (roundCount > 1) return parts;
    return parts.filter(part => part.kind !== 'round');
}

/**
 * Split raw assistant content into ordered, render-ready parts.
 * @param {string} content Raw message content.
 * @returns {Array<object>} Parts: `text` | `round` | `processing` | `thinking` | `action`.
 */
export function parseCompanionContent(content) {
    const source = typeof content === 'string' ? content : '';
    if (!source.trim()) return [];

    const codeRanges = collectCodeRanges(source);
    const hits = collectHits(source);

    const parts = [];
    let cursor = 0;

    for (const hit of hits) {
        if (hit.start < cursor) continue;
        if (isInsideRanges(hit.start, codeRanges)) continue;

        pushTextPart(parts, source.slice(cursor, hit.start));

        const part = hit.definition.build(hit.match);
        if (part) parts.push(part);

        cursor = hit.end;
    }

    pushTextPart(parts, source.slice(cursor));
    return applyRoundPolicy(parts);
}

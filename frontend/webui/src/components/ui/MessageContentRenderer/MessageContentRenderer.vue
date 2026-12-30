<script setup>
import { ref, computed, watch, onMounted, nextTick, onUnmounted } from 'vue';
import { parsedMarkdown as rawParsedMarkdown, getContentTokensWithMathProtection, isExternalSrc, TRANSPARENT_PIXEL } from '../../../services/markdownParser';
import CodeBlock from './CodeBlock.vue';
import ProcessingBlock from './ProcessingBlock.vue';
import ThinkingBlock from './ThinkingBlock.vue';
import MermaidViewer from '../../modals/InteractiveMermaid.vue';
import StepDetail from '../../chat/StepDetail.vue';
import InteractiveForm from '../../chat/InteractiveForm.vue';
import IconThinking from '../../../assets/icons/IconThinking.vue';
import IconFileText from '../../../assets/icons/IconFileText.vue';
import AuthenticatedImage from '../AuthenticatedImage.vue';
import IconArrowDownTray from '../../../assets/icons/IconArrowDownTray.vue';
import IconPhoto from '../../../assets/icons/IconPhoto.vue';
import IconPencil from '../../../assets/icons/IconPencil.vue';
import IconAnimateSpin from '../../../assets/icons/IconAnimateSpin.vue';
import IconPresentationChartBar from '../../../assets/icons/IconPresentationChartBar.vue';
import IconRefresh from '../../../assets/icons/IconRefresh.vue';
import IconCheckCircle from '../../../assets/icons/IconCheckCircle.vue';
import TaskProgressIndicator from '../TaskProgressIndicator.vue'; 
import IconMap from '../../../assets/icons/IconMap.vue';
import IconClock from '../../../assets/icons/IconClock.vue';
import InteractiveDataGrid from '../DataGrid/InteractiveDataGrid.vue';
import IconSave from '../../../assets/icons/IconSave.vue';
import IconWrenchScrewdriver from '../../../assets/icons/IconWrenchScrewdriver.vue';
import IconCog from '../../../assets/icons/IconCog.vue';
import IconChevronRight from '../../../assets/icons/IconChevronRight.vue';
import IconStepStart from '../../../assets/icons/IconStepStart.vue';
import IconStepEnd from '../../../assets/icons/IconStepEnd.vue';
import IconInfo from '../../../assets/icons/IconInfo.vue';
import IconError from '../../../assets/icons/IconError.vue';
import IconCpuChip from '../../../assets/icons/IconCpuChip.vue';
import IconGlobeAlt from '../../../assets/icons/IconGlobeAlt.vue';
import IconMaximize from '../../../assets/icons/IconMaximize.vue';
import IconCopy from '../../../assets/icons/IconCopy.vue';
import IconTrash from '../../../assets/icons/IconTrash.vue';
import IconSparkles from '../../../assets/icons/IconSparkles.vue';
import IconSpeakerWave from '../../../assets/icons/IconSpeakerWave.vue';
import IconVideoCamera from '../../../assets/icons/IconVideoCamera.vue';
import IconMusicalNote from '../../../assets/icons/IconMusicalNote.vue';
import IconScissors from '../../../assets/icons/IconScissors.vue';

import { useTasksStore } from '../../../stores/tasks';
import { useDiscussionsStore } from '../../../stores/discussions';
import { useUiStore } from '../../../stores/ui';
import { storeToRefs } from 'pinia';
import apiClient from '../../../services/api';

const props = defineProps({
  content: { type: String, default: '' },
  thoughts: { type: String, default: '' },
  sources: { type: Array, default: () => [] },
  forms: { type: Array, default: () => [] },
  events: { type: Array, default: () => [] },
  inlineWidgets: { type: Array, default: () => [] },
  isStreaming: { type: Boolean, default: false },
  isUser: { type: Boolean, default: false },
  hasImages: { type: Boolean, default: false },
  lastUserImage: { type: String, default: null },
  messageId: { type: String, default: null },
  discussionId: { type: String, default: null },
  metadata: { type: Object, default: () => ({}) }
});

const effectiveDiscussionId = computed(() => props.discussionId || discussionsStore.currentDiscussionId || '');

const emit = defineEmits(['regenerate', 'citation-click']);

const messageContentRef = ref(null);

const uiStore = useUiStore();
const discussionsStore = useDiscussionsStore();
const tasksStore = useTasksStore();

const tasks = computed(() => tasksStore.tasks);
const activeAiTasks = computed(() => discussionsStore.activeAiTasks);
const liveArtefactBuffers = computed(() => discussionsStore.liveArtefactBuffers);
const currentDiscussionId = computed(() => discussionsStore.currentDiscussionId);
const messages = computed(() => discussionsStore.messages);
const activeDiscussionArtefacts = computed(() => discussionsStore.activeDiscussionArtefacts);
// Live artefact streaming helpers: map a <processing type="artefact"> part
// (whose title is the artefact filename) onto the accumulated body/lang in the
// store, so ProcessingBlock can show colourised code while it streams.
const liveArtefactMeta = computed(() => discussionsStore.liveArtefactMeta || {});
function _artefactTitleOf(part) {
    return String(part?.title || '').trim();
}
function getLiveArtefactCode(part) {
    if (!part || String(part.pType || '').toLowerCase().indexOf('artefact') === -1) return '';
    const title = _artefactTitleOf(part);
    const buf = liveArtefactBuffers.value?.[title];
    return typeof buf === 'string' ? buf : '';
}
function getLiveArtefactLang(part) {
    if (!part) return '';
    const title = _artefactTitleOf(part);
    return liveArtefactMeta.value?.[title]?.language || '';
}
function getLiveArtefactStreaming(part) {
    if (!part) return false;
    const title = _artefactTitleOf(part);
    return Boolean(liveArtefactMeta.value?.[title]?.isStreaming);
}

const editingPromptIdx = ref(-1);
const editedPromptText = ref('');

const thinkingTimers = ref({});
const openDetailsMap = ref({});

function isDetailOpen(id, defaultOpen = false) {
    if (!id) return defaultOpen;
    if (openDetailsMap.value[id] !== undefined) {
        return openDetailsMap.value[id];
    }
    return defaultOpen;
}

function handleToggleDetail(id, event) {
    if (!id || !event?.target) return;
    openDetailsMap.value[id] = event.target.open;
}

const embeddedViews = computed(() => {
    return props.metadata?.embedded_views || [];
});

// Parse YAML frontmatter metadata if present at start of content
const parsedMetadata = computed(() => {
    if (!props.content) return {};
    const yamlMatch = props.content.match(/^---\n([\s\S]*?)\n---(?:\n|$)/);
    if (!yamlMatch) return {};
    try {
        // Simple YAML parsing for flat key-value pairs
        const yamlContent = yamlMatch[1];
        const result = {};
        const lines = yamlContent.split('\n');
        for (const line of lines) {
            const match = line.match(/^(\w+):\s*(.*)$/);
            if (match) {
                const key = match[1];
                let value = match[2].trim();
                // Handle quoted strings
                if ((value.startsWith('"') && value.endsWith('"')) || 
                    (value.startsWith("'") && value.endsWith("'"))) {
                    value = value.slice(1, -1);
                }
                // Handle boolean
                if (value === 'true') value = true;
                else if (value === 'false') value = false;
                else if (!isNaN(value) && value !== '') value = Number(value);
                result[key] = value;
            }
        }
        return result;
    } catch (e) {
        console.warn('Failed to parse YAML metadata:', e);
        return {};
    }
});

// Helper to format metadata keys for display
const formatMetadataKey = (key) => {
    return key.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
};

const formatThinkingTime = (seconds) => {
    if (seconds === undefined || seconds === null) return '0s';
    if (seconds < 60) return `${seconds}s`;
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}m ${secs}s`;
};

function cleanThoughtContent(text) {
    if (!text || typeof text !== 'string') return '';
    let cleaned = text
        .replace(/^[\s\r\n]*<(?:think|thought)\b[^>]*>[\s\r\n]*/i, '')
        .replace(/[\s\r\n]*<\/(?:think|thought)>[\s\r\n]*$/i, '')
        .replace(/<\/?(?:think|thought)\b[^>]*>/gi, '')
        .trim();
    if (cleaned.startsWith('<think') || cleaned.startsWith('<thought')) {
        cleaned = cleaned.replace(/^<(?:think|thought)[^>]*>?/i, '').trim();
    }
    return cleaned;
}

function getThoughtSneakPeek(content, isStreaming = false) {
    if (!content || typeof content !== 'string') return '';
    const cleaned = cleanThoughtContent(content);
    if (!cleaned) return '';
    const lines = cleaned.split('\n')
        .map(l => l.trim().replace(/^[-*#`>_ ]+/, ''))
        .filter(Boolean);
    if (lines.length === 0) return '';

    let text = '';
    if (isStreaming) {
        if (lines.length > 1 && lines[lines.length - 1].length < 25) {
            text = `${lines[lines.length - 2]} ${lines[lines.length - 1]}`;
        } else {
            text = lines[lines.length - 1];
        }
    } else {
        text = lines[0];
    }
    return text.length > 90 ? text.substring(0, 90) + '...' : text;
}

const resizeScript = `
(function() {
    try {
        if (window.frameElement && window.frameElement.getAttribute) {
            const partId = window.frameElement.getAttribute('data-part-id');
            if (partId) {
                const reportSize = () => {
                    const height = Math.max(
                        document.body.scrollHeight,
                        document.documentElement.scrollHeight,
                        document.body.offsetHeight,
                        document.documentElement.offsetHeight
                    );
                    window.parent.postMessage({
                        type: 'lollms-widget-resize',
                        height: height,
                        partId: partId
                    }, window.location.origin);
                };
                if (document.readyState === 'loading') {
                    document.addEventListener('DOMContentLoaded', reportSize);
                } else {
                    reportSize();
                }
                window.addEventListener('resize', reportSize);
                window.addEventListener('load', reportSize);
            }
        }
    } catch(e) {
        console.error('Resize script failed:', e);
    }
})();`;

function wrapInIsolatedShell(source, partId) {
    if (!source) return '';
    
    // 1. Collect theme vars from CURRENT document context
    const rootDoc = document.documentElement;
    const styles = getComputedStyle(rootDoc);
    
    // Define the map of variables we want to force onto the iframe
    // We grab the current effective values from the browser
    const themeVars = [
        '--brand-primary', '--brand-primary-hover', '--brand-accent', 
        '--brand-bg-app', '--brand-bg-card', '--brand-bg-elevated', 
        '--brand-bg-overlay', '--brand-input-bg', '--brand-input-border',
        '--brand-text-main', '--brand-text-dim', '--brand-text-on-primary',
        '--brand-border-main', '--brand-border-muted', '--brand-border-strong',
        '--effect-radius-sm', '--effect-radius-md', '--effect-radius-lg',
        '--effect-shadow-sm', '--effect-shadow-md', '--effect-shadow-lg',
        '--effect-font-body'
    ].map(prop => {
        let val = styles.getPropertyValue(prop).trim();
        // Handle opacity/density cases if needed (fallback to color)
        if (prop === '--effect-surface-opacity' && val.includes('%')) {
             val = `rgba(0,0,0,${parseFloat(val)/100})`;
        }
        return val ? `${prop}: ${val};` : '';
    }).join('\n        ');

    // Escape the closing script tag to prevent Vue template compilation errors
    const escapedResizeScript = resizeScript.replace(/<\/script>/g, '<\\/script>');

    // Build the shell HTML using template literals
    // NOTE: We break up closing HTML tags to prevent Vue compiler from interpreting them
    const closeStyle = '<\/style>';
    const closeScript = '<\/script' + '>';
    const closeHead = '<\/head' + '>';
    const closeBody = '<\/body' + '>';
    const closeHtml = '<\/html' + '>';
    
    const shellHtml = `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8"/>
    <meta name="viewport" content="width=device-width, initial-scale=1"/>
    <title>Widget Sandbox</title>
    <style>
        :root {
            color-scheme: normal; /* Prevent default dark iframe styling */
            ${themeVars}
        }
        
        /* Strict Reset + Thematic Baseline */
        html { font-size: 16px; height: 100%; }
        body { 
            font-family: var(--effect-font-body); 
            background-color: transparent;
            color: var(--brand-text-main);
            margin: 0;
            padding: 0;
            width: 100%;
            height: 100%;
            -webkit-font-smoothing: antialiased;
            
            /* Default centering for widgets */
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            text-align: center;
            box-sizing: border-box;
        }
        
        /* Basic Typography */
        h1, h2, h3, h4, h5, h6 { font-weight: 600; line-height: 1.2; }
        p { margin: 0.75em 0; }
        
        /* Form Elements */
        input, textarea, select {
            font-family: inherit;
            font-size: 0.9rem;
            padding: 0.5rem 0.75rem;
            border: 1px solid var(--brand-input-border);
            background-color: var(--brand-input-bg);
            color: var(--brand-text-main);
            border-radius: var(--effect-radius-md);
            outline: none;
            transition: border-color 0.2s;
            width: 100%;
            max-width: 300px;
        }
        input:focus, textarea:focus, select:focus {
            border-color: var(--brand-primary);
            box-shadow: var(--effect-shadow-sm);
        }

        /* Buttons */
        button {
            font-family: inherit;
            font-size: 0.9rem;
            font-weight: 600;
            padding: 0.5rem 1rem;
            background-color: var(--brand-primary);
            color: var(--brand-text-on-primary);
            border: none;
            border-radius: var(--effect-radius-md);
            cursor: pointer;
            transition: background-color 0.2s;
            margin: 0.25rem;
        }
        button:hover { background-color: var(--brand-primary-hover); }
        
        /* Widget Container */
        .widget-container {
            padding: 1.5rem;
            background-color: var(--brand-bg-card);
            border: 1px solid var(--brand-border-muted);
            border-radius: var(--effect-radius-lg);
            box-shadow: var(--effect-shadow-sm);
            max-width: 100%;
            width: fit-content;
            min-width: 300px;
            text-align: left; /* Widgets often handle their own text alignment */
        }
    ${closeStyle}
    ${closeScript}
${closeHead}
<body>
    ${source}
${closeBody}
${closeHtml}`;

    return shellHtml;
}

function isHtmlDocument(token) {
    if (!token) return false;
    const title = (token.title || '').toLowerCase();
    const content = (token.content || '').toLowerCase();
    return title.endsWith('.html') || 
           title.endsWith('.htm') || 
           title.endsWith('.svg') ||
           content.includes('<!doctype') || 
           content.includes('<html') ||
           content.includes('<body') ||
           content.includes('<canvas');
}

function getDocLanguage(title) {
    if (!title) return 'plaintext';
    const ext = title.split('.').pop().toLowerCase();
    const map = {
        'py': 'python',
        'js': 'javascript',
        'ts': 'typescript',
        'json': 'json',
        'css': 'css',
        'html': 'html',
        'cpp': 'cpp',
        'c': 'c',
        'cs': 'csharp',
        'java': 'java',
        'sh': 'bash',
        'xml': 'xml',
        'sql': 'sql',
        'md': 'markdown'
    };
    return map[ext] || 'plaintext';
}

function handleContentClick(event) {
    const citationBtn = event.target.closest('.citation-btn');
    if (citationBtn) {
        event.preventDefault();
        event.stopPropagation();
        const indexStr = citationBtn.getAttribute('data-index');
        const index = parseInt(indexStr, 10);
        if (!isNaN(index)) {
            emit('citation-click', index);
        }
    }
}

function handleWidgetMessage(event) {
    if (event.data?.type === 'lollms-widget-resize' && event.data.height && event.data.partId) {
        const frame = messageContentRef.value?.querySelector(`iframe[data-part-id="${event.data.partId}"]`);
        if (frame) {
            frame.style.height = (event.data.height + 10) + 'px';
        }
    }
}

function renderMath() {
  if (props.isStreaming) return; 

  if (messageContentRef.value && messageContentRef.value.isConnected && window.renderMathInElement) {
    const targets = messageContentRef.value.querySelectorAll('.markdown-text');
    targets.forEach(target => {
        try {
          window.renderMathInElement(target, {
            delimiters:[
              { left: '$$', right: '$$', display: true },
              { left: '\\[', right: '\\]', display: true },
              { left: '\\(', right: '\\)', display: false },
              { left: '$', right: '$', display: true }
            ],
            throwOnError: false
          });
        } catch (e) {
          console.warn("Math rendering failed or was interrupted:", e);
        }
    });
  }
}

watch(() => props.content, async () => {
  await nextTick();
  renderMath();
  hydrateWorkspaceImages();
}, { flush: 'post' });

onMounted(async () => {
  window.addEventListener('message', handleWidgetMessage);
  await nextTick();
  renderMath();
  hydrateWorkspaceImages();
});

onUnmounted(() => {
  window.removeEventListener('message', handleWidgetMessage);
  hydratedObjectUrls.forEach(u => URL.revokeObjectURL(u));
  hydratedObjectUrls.length = 0;
  Object.values(thinkingTimers.value).forEach(timer => {
      if (timer.intervalId) {
          clearInterval(timer.intervalId);
      }
  });
});

function formatRoundTitle(id) {
    if (!id || typeof id !== 'string') return 'Round';
    const clean = id.trim();
    if (!clean) return 'Round';
    if (/^\d+$/.test(clean)) {
        return `Round ${clean}`;
    }
    const roundMatch = clean.match(/^round[\s_-]*(.*)$/i);
    if (roundMatch) {
        const rest = roundMatch[1].trim();
        return rest ? `Round ${rest.replace(/_/g, ' ')}` : 'Round';
    }
    return `Round: ${clean.replace(/_/g, ' ')}`;
}

function extractYouTubeEmbedInfo(input) {
    if (!input || typeof input !== 'string') return null;
    const str = input.trim();

    // 1. Direct 11-char Video ID
    if (/^[a-zA-Z0-9_-]{11}$/.test(str)) {
        return { type: 'video', videoId: str, listId: null, startTime: 0 };
    }

    // 2. Direct Playlist ID
    if (/^(?:PL|UU|LL|FL|RD|OLAK)[a-zA-Z0-9_-]{10,60}$/.test(str)) {
        return { type: 'playlist', videoId: null, listId: str, startTime: 0 };
    }

    // 3. Playlist query parameter list=...
    const listMatch = str.match(/[?&]list=([a-zA-Z0-9_-]{12,64})/i);
    const listId = listMatch ? listMatch[1] : null;

    // 4. Video ID in URL
    const videoMatch = str.match(/(?:youtube\.com\/(?:[^\/]+\/.+\/|(?:v|e(?:mbed)?|shorts)\/|.*[?&]v=)|youtu\.be\/|youtube-nocookie\.com\/embed\/)([a-zA-Z0-9_-]{11})/i);
    const videoId = videoMatch ? videoMatch[1] : null;

    // 5. Start time in URL
    let startTime = 0;
    const timeMatch = str.match(/[?&](?:t|start)=(\d+)/i);
    if (timeMatch && timeMatch[1]) {
        startTime = parseInt(timeMatch[1], 10);
    }

    if (listId && !videoId) {
        return { type: 'playlist', videoId: null, listId, startTime };
    }

    if (videoId) {
        return { type: listId ? 'playlist_video' : 'video', videoId, listId, startTime };
    }

    return null;
}

const INLINE_XML_TAG_CLASS = 'inline-xml-tag px-1 py-0.5 rounded font-mono text-xs bg-blue-100/80 text-blue-700 dark:bg-blue-900/30 dark:text-blue-300 border border-blue-200 dark:border-blue-800/40';

// Matches inline protocol tags (annotate, widgets, artefact_image, round, …) plus
// the <end/> / <done/> control tags, so they get styled instead of leaked raw.
const INLINE_XML_TAG_REGEX = /<\/?(?:annotate|edit_image|street_view|schedule_task|lollms_widget|lollms_building|lollms_form_anchor|lollms_working|artefact_image|owl|round)\b[^>]*>|<\/?(?:end|done)\s*\/?>/gi;

const highlightInlineXmlTags = (text) => {
    if (!text) return '';
    const parts = text.split(/(`[^`\n]+`|```[\s\S]*?```)/g);
    return parts.map((part, index) => {
        if (index % 2 === 0) {
            return part.replace(INLINE_XML_TAG_REGEX, (match) => {
                const escaped = match.replace(/</g, '&lt;').replace(/>/g, '&gt;');
                return `<code class="${INLINE_XML_TAG_CLASS}">${escaped}</code>`;
            });
        }
        return part;
    }).join('');
};

const parsedMarkdown = (content) => {
  if (!content) return '';
  const mathBlocks = [];
  const placeholder = 'zZz_MATH_PLACEHOLDER_zZz';
  const sanitizedContent = content.replace(
    /(\$\$[\s\S]*?\$$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|(?<!\$)\$[^\s$](?:[\s\S]*?[^\s$])?\$(?!\$))/g,
    (match) => {
      mathBlocks.push(match);
      return placeholder;
    }
  );
  const highlightedContent = highlightInlineXmlTags(sanitizedContent);
  let html = rawParsedMarkdown(highlightedContent, { discussionId: effectiveDiscussionId.value });
  if (mathBlocks.length > 0) {
    html = html.replace(new RegExp(placeholder, 'g'), () => mathBlocks.shift());
  }
  return html;
};

const hydratedObjectUrls = [];

async function hydrateWorkspaceImages() {
  if (!messageContentRef.value) return;

  // DOM-level rewrite pass (authoritative, bypass-proof): any <img> that reached
  // the DOM with a workspace-relative src gets tagged for authenticated blob-fetch,
  // regardless of which render path produced it (token passthrough, widget HTML,
  // artefact content, streaming truncation, math-placeholder interleaving).
  if (effectiveDiscussionId.value) {
    const rawImgs = messageContentRef.value.querySelectorAll('img:not([data-asset-src]):not([data-hydrated])');
    for (const img of rawImgs) {
      const src = img.getAttribute('src');
      if (!src || isExternalSrc(src)) continue;
      const cleaned = src.replace(/^[.\/\\]+/, '').replace(/\\/g, '/').replace(/\/{2,}/g, '/');
      if (!cleaned || cleaned.split('/').includes('..')) continue;
      img.setAttribute(
        'data-asset-src',
        `/api/discussions/${encodeURIComponent(effectiveDiscussionId.value)}/artefacts/${encodeURIComponent(cleaned)}/download`
      );
      img.classList.add('workspace-asset-img');
      img.setAttribute('src', TRANSPARENT_PIXEL);
    }
  }

  const imgs = messageContentRef.value.querySelectorAll('img.workspace-asset-img:not([data-hydrated])');
  for (const img of imgs) {
    const assetSrc = img.getAttribute('data-asset-src');
    if (!assetSrc) continue;
    img.setAttribute('data-hydrated', 'true');
    try {
      const res = await apiClient.get(assetSrc, { responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      hydratedObjectUrls.push(url);
      img.src = url;
    } catch (e) {
      img.setAttribute('data-error', 'true');
      console.warn('[MessageContentRenderer] workspace image hydrate failed:', assetSrc, e);
    }
  }
}

const parseSpecialBlock = (rawBlock, match = null) => {
    if (!rawBlock) return { type: 'content', content: '' };

    // 1. Direct and robust check for <processing> tags
    if (rawBlock.includes('<processing')) {
        const procMatch = rawBlock.match(/<processing\b([^>]*)>([\s\S]*?)(?:<\/processing>(?:\s*<!--\s*status:([a-zA-Z0-9_-]+)\s*-->)?|$)/i);
        if (procMatch) {
            const attrsStr = procMatch[1] || '';
            const rawInner = procMatch[2] || '';
            let statusMeta = procMatch[3] || null;

            const innerStatusMatch = rawInner.match(/<!--\s*status:([a-zA-Z0-9_-]+)\s*-->/i);
            if (innerStatusMatch) {
                statusMeta = statusMeta || innerStatusMatch[1];
            }
            const cleanInner = rawInner.replace(/<!--\s*status:[a-zA-Z0-9_-]+\s*-->/gi, '').trim();

            const typeMatch = attrsStr.match(/type=["']([^"']*)["']/i);
            const titleMatch = attrsStr.match(/title=["']([^"']*)["']/i);
            const pType = typeMatch ? typeMatch[1] : 'process';
            const title = titleMatch ? titleMatch[1] : (pType ? pType.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase()) : 'Processing');
            const isClosed = rawBlock.includes('</processing>');

            // If this processing block represents a form, ALWAYS return form_ready (never a collapsible)
            if (pType === 'lollms_form' || pType === 'form' || pType === 'interactive_form') {
                const formIdMatch = attrsStr.match(/id=["']([^"']*)["']/i);
                const formId = formIdMatch ? formIdMatch[1] : null;

                // 1. Check if rawInner or rawBlock contains direct field definitions or embedded JSON
                if (rawInner.includes('<field') || rawBlock.includes('<field') || rawInner.includes('"fields"') || rawBlock.includes('"fields"')) {
                    const innerMatch = rawInner.match(/<lollms_form\b([^>]*)>([\s\S]*?)(?:<\/lollms_form>|$)/i);
                    const formAttrs = innerMatch ? innerMatch[1] : attrsStr;
                    const formBody = innerMatch ? innerMatch[2] : (rawInner.includes('<field') || rawInner.includes('"fields"') ? rawInner : rawBlock);
                    const parsedForm = _parse_form_xml(formAttrs, formBody);
                    parsedForm.raw = rawBlock;
                    parsedForm.content = rawInner || rawBlock;
                    return {
                        type: 'form_ready',
                        form: parsedForm,
                        id: parsedForm.id || formId || 'lollms_form',
                        raw: rawBlock
                    };
                }

                // 2. Lookup in props.forms, props.events, metadata
                const allEvents = [...(props.events || []), ...(props.metadata?.events || [])];
                let formData = null;

                if (props.forms && props.forms.length > 0) {
                    if (formId) {
                        formData = props.forms.find(f => f && (f.id === formId || f.form_id === formId));
                    }
                    if (!formData && title && !['lollms_form', 'processing', 'process'].includes(title.toLowerCase())) {
                        formData = props.forms.find(f => f && (f.title === title || f.id === title || f.form_id === title));
                    }
                    if (!formData) {
                        formData = props.forms.find(f => f && ((f.fields && f.fields.length > 0) || (f.form_fields && f.form_fields.length > 0))) || props.forms[0];
                    }
                }

                if (!formData && allEvents.length > 0) {
                    const formEvent = allEvents.find(e => 
                        (e.type === 'form_ready' || e.type === 46 || e.type === 'form') && e.content
                    );
                    if (formEvent) {
                        const candidate = formEvent.content.form || formEvent.content;
                        if (candidate && typeof candidate === 'object') {
                            formData = candidate;
                        }
                    }
                }

                if (!formData && props.metadata?.forms && props.metadata.forms.length > 0) {
                    formData = props.metadata.forms[0];
                }

                if (formData) {
                    const formCopy = JSON.parse(JSON.stringify(formData));
                    const submissionEvent = allEvents.find(e => 
                        (e.type === 'form_submitted' || e.type === 47) && e.content && 
                        (e.content.form_id === formCopy.id || e.content.id === formCopy.id || e.content.form_id === formCopy.form_id)
                    );
                    if (submissionEvent) {
                        formCopy.submitted = true;
                        formCopy.answers = submissionEvent.content.answers;
                    }
                    formCopy.raw = rawBlock;
                    return {
                        type: 'form_ready',
                        form: formCopy,
                        id: formCopy.id || formId || title || 'lollms_form',
                        raw: rawBlock
                    };
                }

                // 3. Fallback: Parse from attrsStr and rawBlock/content directly
                const fallbackParsed = _parse_form_xml(attrsStr, rawBlock);
                fallbackParsed.raw = rawBlock;
                fallbackParsed.content = rawInner || rawBlock;
                fallbackParsed.isLoading = !isClosed && !cleanInner;
                return {
                    type: 'form_ready',
                    form: fallbackParsed,
                    id: fallbackParsed.id || formId || 'lollms_form',
                    raw: rawBlock
                };
            }

            return { 
                type: 'processing', 
                pType, 
                title, 
                statusContent: cleanInner, 
                isClosed, 
                status: statusMeta,
                raw: rawBlock 
            };
        }
    }

    // 2. Direct match for raw <lollms_form> tags
    if (rawBlock.includes('<lollms_form')) {
        if (!rawBlock.includes('</lollms_form>') && !rawBlock.includes('<field')) {
            return { type: 'content', content: rawBlock };
        }
        const formMatch = rawBlock.match(/<lollms_form\b([^>]*)>([\s\S]*?)(?:<\/lollms_form>|$)/i);
        const formAttrs = formMatch ? (formMatch[1] || '') : '';
        const formBody = formMatch ? (formMatch[2] || '') : '';
        const parsedForm = _parse_form_xml(formAttrs, formBody);
        parsedForm.raw = rawBlock;

        const formId = parsedForm.id;
        const formTitle = parsedForm.title;

        // Check if props.forms or props.events has already parsed or submitted version
        const allEvents = [...(props.events || []), ...(props.metadata?.events || [])];
        let matchedForm = null;
        if (props.forms && props.forms.length > 0) {
            matchedForm = props.forms.find(f => f && (f.id === formId || f.form_id === formId || f.title === formTitle));
        }
        if (!matchedForm && allEvents.length > 0) {
            const formEvent = allEvents.find(e => 
                (e.type === 'form_ready' || e.type === 46 || e.type === 'form') && e.content
            );
            if (formEvent) {
                const candidate = formEvent.content.form || formEvent.content;
                if (candidate && typeof candidate === 'object' && (candidate.id === formId || candidate.title === formTitle)) {
                    matchedForm = candidate;
                }
            }
        }
        if (matchedForm) {
            if ((!matchedForm.fields || matchedForm.fields.length === 0) && parsedForm.fields && parsedForm.fields.length > 0) {
                matchedForm.fields = parsedForm.fields;
            }
            if (!parsedForm.fields || parsedForm.fields.length === 0) {
                parsedForm.fields = matchedForm.fields;
            }
            if (matchedForm.submitted) {
                parsedForm.submitted = true;
                parsedForm.answers = matchedForm.answers;
            }
        }

        const submissionEvent = allEvents.find(e => 
            (e.type === 'form_submitted' || e.type === 47) && e.content && 
            (e.content.form_id === formId || e.content.id === formId)
        );
        if (submissionEvent) {
            parsedForm.submitted = true;
            parsedForm.answers = submissionEvent.content.answers;
        }

        return {
            type: 'form_ready',
            form: parsedForm,
            id: parsedForm.id || 'lollms_form',
            raw: rawBlock
        };
    }

    // 3. Direct match for <lollms_form_anchor>
    if (rawBlock.includes('<lollms_form_anchor')) {
        const anchorMatch = rawBlock.match(/<lollms_form_anchor\s+id=["']([^"']+)["']/i);
        const id = anchorMatch ? anchorMatch[1] : null;
        let formData = props.forms?.find(f => f.id === id);
        const allEvents = [...(props.events || []), ...(props.metadata?.events || [])];
        if (!formData && allEvents.length > 0) {
            const formEvent = allEvents.find(e => 
                (e.type === 'form_ready' || e.type === 46 || e.type === 'form') && 
                e.content && 
                (e.content.form_id === id || e.content.id === id || (e.content.form && e.content.form.id === id))
            );
            if (formEvent) {
                formData = JSON.parse(JSON.stringify(formEvent.content.form || formEvent.content));
            }
        }
        if (formData) {
            const submissionEvent = allEvents.find(e => 
                (e.type === 'form_submitted' || e.type === 47) && e.content && 
                (e.content.form_id === id || e.content.id === id)
            );
            if (submissionEvent) {
                formData.submitted = true;
                formData.answers = submissionEvent.content.answers;
            }
        }
        return { type: 'form_ready', form: formData, id, raw: rawBlock };
    }

    // 4. Think blocks
    if (rawBlock.includes('<think>')) {
        const content = rawBlock.replace(/<think>|<\/think>/g, '').trim();
        const isClosed = rawBlock.trim().endsWith('</think>');
        return { type: 'think', content, isClosed };
    }

    // 5. Annotate blocks
    if (rawBlock.includes('<annotate>')) {
        let annotateContent = rawBlock.replace(/<annotate>|<\/annotate>/g, '').trim();
        const jsonMatch = annotateContent.match(/(\{[\s\S]*\}|\[[\s\S]*\])/);
        if (jsonMatch) annotateContent = jsonMatch[0];
        try {
            return { type: 'annotate', annotations: JSON.parse(annotateContent) };
        } catch (e) {
            return { type: 'content', content: `[Invalid annotation data]` };
        }
    }

    // 6. Image tools
    if (rawBlock.includes('<generate_image')) {
        const promptContent = rawBlock.replace(/<generate_image[^>]*>|<\/generate_image>/g, '').trim();
        return { type: 'image_tool', mode: 'generate', prompt: promptContent, raw: rawBlock };
    }

    if (rawBlock.includes('<edit_image')) {
        const promptContent = rawBlock.replace(/<edit_image[^>]*>|<\/edit_image>/g, '').trim();
        return { type: 'image_tool', mode: 'edit', prompt: promptContent, raw: rawBlock };
    }

    if (rawBlock.includes('<generate_slides')) {
        const innerContent = rawBlock.replace(/<generate_slides[^>]*>|<\/generate_slides>/g, '').trim();
        const slideRegex = /<Slide>(.*?)<\/Slide>/gis;
        const slides = [];
        let sMatch;
        while ((sMatch = slideRegex.exec(innerContent)) !== null) {
            slides.push(sMatch[1].trim());
        }
        return { type: 'image_tool', mode: 'slides', prompt: innerContent, slides, raw: rawBlock };
    }

    if (rawBlock.includes('<street_view>')) {
        const location = rawBlock.replace(/<street_view>|<\/street_view>/g, '').trim();
        return { type: 'image_tool', mode: 'street_view', prompt: location, raw: rawBlock };
    }

    // 6b. Media generation (speech / video / music). ``generate_speech`` is the
    // alias models emit for the canonical ``synthesize_speech``; both render as
    // a media block instead of leaking raw markup into the transcript.
    const MEDIA_TAG_RE = /^\s*<(synthesize_speech|generate_speech|generate_video|edit_video|generate_music|edit_music)\b([^>]*)>([\s\S]*?)(?:<\/(?:synthesize_speech|generate_speech|generate_video|edit_video|generate_music|edit_music)>|(?=\n[ \t]*<[A-Za-z][\w:-]*\b)|$)/i;
    const mediaMatch = rawBlock.includes('<processing') ? null : rawBlock.match(MEDIA_TAG_RE);
    if (mediaMatch) {
        const tag = mediaMatch[1].toLowerCase();
        const attrsStr = mediaMatch[2] || '';
        const body = (mediaMatch[3] || '').trim();
        const attrs = {};
        for (const m of attrsStr.matchAll(/([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/g)) {
            attrs[m[1].toLowerCase()] = m[2] ?? m[3] ?? m[4] ?? '';
        }
        const isEdit = tag === 'edit_video' || tag === 'edit_music';
        const kind = /speech/.test(tag) ? 'speech' : /video/.test(tag) ? 'video' : 'music';
        return {
            type: 'media_tool',
            kind,
            mode: isEdit ? 'edit' : 'generate',
            fileName: attrs.name || attrs.filename || attrs.file || '',
            voice: attrs.voice || attrs.language || '',
            prompt: body,
            raw: rawBlock,
        };
    }

    // 7. Scheduler, notes, skills
    if (rawBlock.includes('<schedule_task')) {
        const promptContent = rawBlock.replace(/<schedule_task[^>]*>|<\/schedule_task>/g, '').trim();
        let name = "Task";
        const nameMatch = rawBlock.match(/name="([^"]*)"/);
        if (nameMatch) name = nameMatch[1];
        return { type: 'scheduler', name, prompt: promptContent, raw: rawBlock };
    }

    if (rawBlock.includes('<note')) {
        const noteContent = rawBlock.replace(/<note[^>]*>|<\/note>/g, '').trim();
        let title = "AI Note";
        const titleMatch = rawBlock.match(/title="([^"]*)"/);
        if (titleMatch) title = titleMatch[1];
        return { type: 'note', title, content: noteContent, raw: rawBlock };
    }

    if (rawBlock.includes('<skill')) {
        const skillContent = rawBlock.replace(/<skill[^>]*>|<\/skill>/g, '').trim();
        let title = "AI Skill";
        let description = "";
        let category = "General";
        
        const titleMatch = rawBlock.match(/title="([^"]*)"/);
        const descMatch = rawBlock.match(/description="([^"]*)"/);
        const catMatch = rawBlock.match(/category="([^"]*)"/);
        
        if (titleMatch) title = titleMatch[1];
        if (descMatch) description = descMatch[1];
        if (catMatch) category = catMatch[1];
        
        return { type: 'skill', title, description, category, content: skillContent, raw: rawBlock };
    }

    // 8. Widgets & building indicators
    if (rawBlock.includes('<lollms_widget')) {
        const widgetIdMatch = rawBlock.match(/id=["']([^"']+)["']/);
        const widgetId = widgetIdMatch ? widgetIdMatch[1] : '';
        const widgetData = props.inlineWidgets?.find(w => w.id === widgetId);
        return { 
            type: 'interactive_widget', 
            widget: widgetData || { id: widgetId, title: 'Widget (Loading...)', is_loading: true }, 
            raw: rawBlock 
        };
    }

    if (rawBlock.includes('<lollms_inline')) {
        const matchInline = rawBlock.match(/<lollms_inline[^>]*>([\s\S]*?)(?:<\/lollms_inline>|$)/);
        const innerContent = (matchInline && matchInline[1]) ? matchInline[1].trim() : '';
        const titleMatch = rawBlock.match(/title=["']([^"']+)["']/i);
        const title = titleMatch ? titleMatch[1] : 'Interactive Widget';
        const isLoading = !rawBlock.includes('</lollms_inline>');
        const widgetData = { id: title, title: title, source: innerContent, is_loading: isLoading };
        return { type: 'interactive_widget', widget: widgetData, raw: rawBlock };
    }

    if (rawBlock.includes('<lollms_building') || rawBlock.includes('<lollms_working')) {
        const msgMatch = rawBlock.match(/message=["']([^"']+)["']/);
        const lblMatch = rawBlock.match(/label=["']([^"']+)["']/);
        const label = (msgMatch && msgMatch[1]) || (lblMatch && lblMatch[1]) || 'Processing';
        const title = rawBlock.match(/title=["']([^"']*)["']/)?.[1] || '';
        const sub_content = rawBlock.match(/sub_content=["']([^"']*)["']/)?.[1] || '';
        const id = rawBlock.match(/id=["']([^"']+)["']/)?.[1];

        const isDone = (props.forms?.some(f => f.id === id || f.form_id === id)) || 
                       (props.inlineWidgets?.some(w => w.id === id && !w.is_loading)) ||
                       (title && activeDiscussionArtefacts.value?.some(a => a.title === title));
                       
        return { type: 'building_indicator', label, title, sub_content, isDone, id, raw: rawBlock };
    }

    // 9. Artefact images, OWL, tools, memory
    if (rawBlock.includes('<artefact_image')) {
        const idMatch = rawBlock.match(/id=["']([^"']+)["']/);
        const fullId = idMatch ? idMatch[1] : '';
        const parts = fullId.split('::');
        return { type: 'artefact_image', title: parts[0], index: parseInt(parts[parts.length - 1]), raw: rawBlock };
    }

    // Inline artefact image call: [!](image_uuid.png)
    const inlineMatch = rawBlock.match(/^\[!\]\(\s*([^)\s]+)\s*\)$/);
    if (inlineMatch) {
        return { type: 'artefact_inline_image', src: inlineMatch[1], raw: rawBlock };
    }

    // End/done control tag → renders as a discrete "end of turn" tile instead of
    // leaking the raw markup into the transcript.
    if (/^<\/?(?:end|done)\s*\/?>$/i.test(rawBlock.trim())) {
        const isClosing = /^<\//.test(rawBlock.trim());
        const tagName = rawBlock.trim().replace(/^<\/?|\/?>$/g, '').toLowerCase();
        return {
            type: 'end_tag',
            tagName: tagName || 'end',
            isClosing,
            raw: rawBlock
        };
    }

    if (rawBlock.includes('<round')) {
        const idMatch = rawBlock.match(/id\s*=\s*["']([^"']*)["']/i);
        const roundId = idMatch ? idMatch[1] : '';
        const innerMatch = rawBlock.match(/<round\b[^>]*>([\s\S]*?)<\/round>/i);
        const innerText = innerMatch ? innerMatch[1].trim() : '';
        return { 
            type: 'round', 
            roundId: roundId || '1', 
            content: innerText, 
            raw: rawBlock 
        };
    }

    if (rawBlock.includes('<owl>')) {
        const content = rawBlock.replace(/<owl>|<\/owl>/g, '').trim();
        return { type: 'owl', content, raw: rawBlock };
    }

    if (rawBlock.includes('<tool_call')) {
        const innerContent = rawBlock.replace(/<tool_call[^>]*>/i, '').replace(/<\/tool_call>/i, '').trim();
        let parsedJson = null;
        try {
            parsedJson = JSON.parse(innerContent);
        } catch (e) {
            try {
                const cleaned = innerContent.replace(/<\/?[^>]+>/g, '').trim();
                parsedJson = JSON.parse(cleaned);
            } catch (e2) {}
        }
        return { type: 'tool_call', name: parsedJson?.name || 'Tool Call', parameters: parsedJson?.parameters || {}, raw: rawBlock };
    }

    if (rawBlock.includes('<mem_load')) {
        const idMatch = rawBlock.match(/id=["']([^"']+)["']/i);
        const id = idMatch ? idMatch[1] : '';
        return { type: 'mem_load', memoryId: id, raw: rawBlock };
    }

    // 10. YouTube embeds
    if (rawBlock.includes('<youtube') || rawBlock.includes('<youtube_video')) {
        const idMatch = rawBlock.match(/id=["']([^"']+)["']/i);
        const urlMatch = rawBlock.match(/url=["']([^"']+)["']/i);
        const listMatch = rawBlock.match(/list=["']([^"']+)["']/i);
        const titleMatch = rawBlock.match(/title=["']([^"']+)["']/i);
        const startMatch = rawBlock.match(/start=["']?(\d+)["']?/i);

        const innerMatch = rawBlock.match(/<youtube(?:_video)?[^>]*>([\s\S]*?)<\/youtube(?:_video)?>/i);
        const innerText = innerMatch ? innerMatch[1].trim() : '';

        const candidate = (idMatch && idMatch[1]) || (urlMatch && urlMatch[1]) || (listMatch && `list=${listMatch[1]}`) || innerText;
        const extracted = extractYouTubeEmbedInfo(candidate);

        if (extracted) {
            const startTime = (startMatch && parseInt(startMatch[1], 10)) || extracted.startTime || 0;
            const listId = (listMatch && listMatch[1]) || extracted.listId;
            return {
                type: 'youtube_video',
                embedType: extracted.type,
                videoId: extracted.videoId,
                listId: listId,
                startTime: startTime,
                title: (titleMatch && titleMatch[1]) || (extracted.type === 'playlist' ? 'YouTube Playlist' : 'YouTube Video'),
                raw: rawBlock
            };
        } else {
            return { type: 'content', content: rawBlock };
        }
    }

    const ytExtracted = extractYouTubeEmbedInfo(rawBlock);
    if (ytExtracted && (rawBlock.includes('youtube.com') || rawBlock.includes('youtu.be') || rawBlock.includes('youtube-nocookie.com'))) {
        return {
            type: 'youtube_video',
            embedType: ytExtracted.type,
            videoId: ytExtracted.videoId,
            listId: ytExtracted.listId,
            startTime: ytExtracted.startTime || 0,
            title: ytExtracted.type === 'playlist' ? 'YouTube Playlist' : 'YouTube Video',
            raw: rawBlock
        };
    }

    return { type: 'content', content: rawBlock };
};

function _parse_form_xml(attrs_str, body) {
    const attrs = {};
    if (typeof attrs_str === 'string') {
        const attrMatch = attrs_str.matchAll(/(\w+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/g);
        for (const match of attrMatch) {
            attrs[match[1]] = match[2] !== undefined ? match[2] : (match[3] !== undefined ? match[3] : match[4]);
        }
    }

    const fields = [];
    if (typeof body === 'string') {
        const trimmedBody = body.trim();

        // 1. Try parsing embedded JSON if present
        if (trimmedBody.includes('"fields"') || trimmedBody.startsWith('{') || trimmedBody.startsWith('[')) {
            try {
                const jsonMatch = trimmedBody.match(/(\{[\s\S]*\}|\[[\s\S]*\])/);
                if (jsonMatch) {
                    const parsedJson = JSON.parse(jsonMatch[1]);
                    const jsonFields = parsedJson.fields || parsedJson.form_fields || (Array.isArray(parsedJson) ? parsedJson : null);
                    if (Array.isArray(jsonFields) && jsonFields.length > 0) {
                        return {
                            id: attrs.id || parsedJson.id || 'form',
                            form_id: attrs.id || parsedJson.id || 'form',
                            title: attrs.title || parsedJson.title || 'Interactive Form',
                            description: attrs.description || parsedJson.description || '',
                            submit_label: attrs.submit_label || parsedJson.submit_label || 'Send Response',
                            fields: jsonFields
                        };
                    }
                }
            } catch (e) {
                // Continue to XML parsing
            }
        }

        // 2. Flexible Parse for XML <field> tags (handles self-closing, closed, open, or malformed missing prefix)
        const fieldRegex = /<field\b([^>]*?)(?:>(.*?)<\/field>|\s*\/?>|>)|(?:^|\n|\s)((?:\w+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)\s*){2,})/gis;
        const matches = [...body.matchAll(fieldRegex)];
        for (const m of matches) {
            const fieldAttrsStr = m[1] || m[3] || '';
            const innerContent = (m[2] || '').trim();
            const fAttrs = {};
            if (typeof fieldAttrsStr === 'string') {
                const fAttrMatch = fieldAttrsStr.matchAll(/(\w+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/g);
                for (const ma of fAttrMatch) {
                    fAttrs[ma[1]] = ma[2] !== undefined ? ma[2] : (ma[3] !== undefined ? ma[3] : ma[4]);
                }
            }
            if (innerContent) {
                const options = [...innerContent.matchAll(/<option\b([^>]*)>(.*?)<\/option>/gis)].map(om => {
                    const valMatch = (om[1] || '').match(/value=["']([^"']*)["']/i);
                    const val = valMatch ? valMatch[1] : om[2].trim();
                    return { label: om[2].trim() || val, value: val };
                });
                if (options.length > 0) {
                    fAttrs.options = options;
                } else if (!fAttrs.default && !innerContent.includes('<')) {
                    fAttrs.default = innerContent;
                }
            }
            if (!fAttrs.options && (fAttrs.choices || fAttrs.options_list || fAttrs.values)) {
                fAttrs.options = fAttrs.choices || fAttrs.options_list || fAttrs.values;
            }
            if (fAttrs.name || fAttrs.label || fAttrs.id) {
                if (!fAttrs.name && fAttrs.id) fAttrs.name = fAttrs.id;
                if (!fAttrs.name && fAttrs.label) fAttrs.name = fAttrs.label.toLowerCase().replace(/[^a-z0-9_]+/g, '_');
                fields.push(fAttrs);
            }
        }

        // 3. Fallback for text-based form declarations (e.g. "Favorite Language — select dropdown")
        if (fields.length === 0 && trimmedBody) {
            const LINE_SPEC_TYPE_PHRASE_RE = /^(text|textarea|number|select|multiselect|radio|checkbox|date|time|datetime|datetime-local|slider|range|rating|email|password|url|tel|color|file)(\s+(dropdown|input|field|buttons?|picker|control|box|area))?$/i;
            const lines = trimmedBody.split('\n').map(l => l.trim()).filter(Boolean);
            for (const line of lines) {
                if (line.startsWith('<') && line.endsWith('>')) continue;
                const sepMatch = line.match(/^[-*•]?\s*([A-Za-z0-9_\s]+?)\s*(?:—|–|\s-\s|:)\s*([A-Za-z0-9_\s\(\)]+)$/);
                if (sepMatch) {
                    const rawLabel = sepMatch[1].trim();
                    const rawType = sepMatch[2].trim();
                    if (!LINE_SPEC_TYPE_PHRASE_RE.test(rawType) || !rawLabel || rawLabel.length < 2) continue;
                    fields.push({
                        name: rawLabel.toLowerCase().replace(/[^a-z0-9_]+/g, '_'),
                        label: rawLabel,
                        type: rawType
                    });
                }
            }
        }
    }

    const formId = attrs.id || (attrs.title ? attrs.title.toLowerCase().replace(/[^a-z0-9_]+/g, '_') : 'form');

    return { 
        id: formId, 
        form_id: formId,
        title: attrs.title || 'Interactive Form', 
        description: attrs.description || '', 
        submit_label: attrs.submit_label || attrs.submit || 'Send Response',
        fields 
    };
}

const getEventIcon = (eventType) => {
    const iconMap = {
        'tool_call': IconWrenchScrewdriver,
        'step_start': IconStepStart,
        'step_end': IconStepEnd,
        'thinking': IconThinking,
        'info': IconInfo,
        'warning': IconCog,
    };
    return iconMap[eventType] || IconCog;
};

const messageParts = computed(() => {
    const thoughtsSource = props.thoughts || props.metadata?.thoughts || props.metadata?.reasoning_content || '';
    const rawExplicitThoughts = (Array.isArray(thoughtsSource) ? thoughtsSource.join('\n') : String(thoughtsSource)).trim();
    const hasForms = (props.forms && props.forms.length > 0) || (props.events && props.events.some(e => e.type === 'form_ready' || e.type === 46 || e.type === 'form'));
    if (!props.content && !rawExplicitThoughts && !hasForms) return [];

    let content = props.content || '';
    
    if (props.isStreaming) {
        const unsafeTags = ['svg', 'html', 'style', 'div', 'table'];
        let latestOpenIndex = -1;

        for (const tag of unsafeTags) {
            const lastOpen = content.lastIndexOf(`<${tag}`);
            const lastClose = content.lastIndexOf(`</${tag}>`);
            
            if (lastOpen > lastClose && lastOpen > latestOpenIndex) {
                const codeBlockCount = (content.substring(0, lastOpen).match(/```/g) || []).length;
                if (codeBlockCount % 2 === 0) { 
                    latestOpenIndex = lastOpen;
                }
            }
        }

        if (latestOpenIndex > -1) {
            content = content.substring(0, latestOpenIndex) + '\n\n> ⏳ *(Rendering markup...)*';
        }
    }

    const segments = [];
    let idx = 0;
    let inThink = false;

    while (idx < content.length) {
        if (!inThink) {
            const nextOpenThink = content.indexOf('<think>', idx);
            const nextOpenThought = content.indexOf('<thought>', idx);
            const nextOpen = (nextOpenThink !== -1 && nextOpenThought !== -1)
                ? Math.min(nextOpenThink, nextOpenThought)
                : (nextOpenThink !== -1 ? nextOpenThink : nextOpenThought);
            const openTagLen = (nextOpen === nextOpenThought && nextOpenThought !== -1) ? 9 : 7;

            const nextCloseThink = content.indexOf('</think>', idx);
            const nextCloseThought = content.indexOf('</thought>', idx);
            const nextClose = (nextCloseThink !== -1 && nextCloseThought !== -1)
                ? Math.min(nextCloseThink, nextCloseThought)
                : (nextCloseThink !== -1 ? nextCloseThink : nextCloseThought);
            const closeTagLen = (nextClose === nextCloseThought && nextCloseThought !== -1) ? 10 : 8;

            if (nextOpen > -1 && nextClose > -1) {
                if (nextOpen < nextClose) {
                    if (nextOpen > idx) {
                        segments.push({ type: 'normal', content: content.substring(idx, nextOpen) });
                    }
                    inThink = true;
                    idx = nextOpen + openTagLen;
                } else {
                    segments.push({ type: 'think', content: content.substring(idx, nextClose), isClosed: true });
                    idx = nextClose + closeTagLen;
                }
            } else if (nextOpen > -1) {
                if (nextOpen > idx) {
                    segments.push({ type: 'normal', content: content.substring(idx, nextOpen) });
                }
                segments.push({ type: 'think', content: content.substring(nextOpen + openTagLen), isClosed: false });
                idx = content.length;
            } else if (nextClose > -1) {
                segments.push({ type: 'think', content: content.substring(idx, nextClose), isClosed: true });
                idx = nextClose + closeTagLen;
                if (idx < content.length) {
                    segments.push({ type: 'normal', content: content.substring(idx) });
                }
                idx = content.length;
            } else {
                segments.push({ type: 'normal', content: content.substring(idx) });
                idx = content.length;
            }
        } else {
            const nextCloseThink = content.indexOf('</think>', idx);
            const nextCloseThought = content.indexOf('</thought>', idx);
            const nextClose = (nextCloseThink !== -1 && nextCloseThought !== -1)
                ? Math.min(nextCloseThink, nextCloseThought)
                : (nextCloseThink !== -1 ? nextCloseThink : nextCloseThought);
            const closeTagLen = (nextClose === nextCloseThought && nextCloseThought !== -1) ? 10 : 8;

            if (nextClose > -1) {
                segments.push({ type: 'think', content: content.substring(idx, nextClose), isClosed: true });
                inThink = false;
                idx = nextClose + closeTagLen;
            } else {
                segments.push({ type: 'think', content: content.substring(idx), isClosed: false });
                idx = content.length;
            }
        }
    }

    const parts = [];
    const renderedFormIds = new Set();

    // Prepend explicit thoughts (from streaming or metadata) if thoughts are not already embedded in content as <think> or <thought>
    const cleanedExplicitThoughts = cleanThoughtContent(rawExplicitThoughts);
    if (cleanedExplicitThoughts && !content.includes('<think>') && !content.includes('<thought>')) {
        parts.push({
            type: 'think',
            content: cleanedExplicitThoughts,
            isClosed: !props.isStreaming,
            id: `think-explicit-${props.messageId || 'live'}`
        });
    }

    segments.forEach(segment => {
        if (segment.type === 'think') {
            // [FIX] Extract any <round .../> markers the model embedded mid-thought so they never render inside a "Thinking Process" card.
            const ROUND_TAG_RE = /<round\b[^>]*\/?>(?:[\s\S]*?<\/round>)?/gi;
            const roundInsertions = [];
            let segmentWithoutRounds = segment.content.replace(ROUND_TAG_RE, (m) => {
                const idMatch = m.match(/id\s*=\s*["']([^"']*)["']/i);
                const innerMatch = m.match(/<round\b[^>]*>([\s\S]*?)<\/round>/i);
                roundInsertions.push({
                    roundId: idMatch ? idMatch[1] : '',
                    content: innerMatch ? innerMatch[1].trim() : '',
                    raw: m
                });
                return '\n';
            });
            const cleanedSegment = cleanThoughtContent(segmentWithoutRounds);
            const isLoneTagOnly = cleanedSegment.length > 0 && /^<\/?[A-Za-z][\w:-]*\b[^>]*\/?>$/.test(cleanedSegment);
            const hasRealThought = cleanedSegment.length > 0 && !isLoneTagOnly;
            if (hasRealThought || (!segment.isClosed && roundInsertions.length === 0)) {
                parts.push({
                    type: 'think',
                    content: cleanedSegment,
                    isClosed: segment.isClosed,
                    id: `think-${parts.length}`
                });
            }
            roundInsertions.forEach(r => {
                parts.push({
                    type: 'round',
                    roundId: r.roundId || '1',
                    content: r.content,
                    raw: r.raw,
                    id: `round-${parts.length}-${r.roundId || 'x'}`
                });
            });
        } else {
            const segContent = segment.content;
            const patterns = [
                { type: 'code', regex: /(```(?:(\w*)\r?\n)?([\s\S]*?)```)/g },
                { type: 'block_doc', regex: /--- (Document|Skill|Note):[ \t]*(.*?)[ \t]*---\s*([\s\S]*?)\s*--- End \1(?:: .*?)? ---/g },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<annotate>([\s\S]*?)(?:<\/annotate>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<generate_image[^>]*>([\s\S]*?)(?:<\/generate_image>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<edit_image[^>]*>([\s\S]*?)(?:<\/edit_image>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<generate_slides[^>]*>([\s\S]*?)(?:<\/generate_slides>|$))/gi },
                // Media generation tags (speech / video / music). ``generate_speech``
                // is the alias models keep reaching for instead of the canonical
                // ``synthesize_speech`` — both are rendered as a media block so the
                // raw markup never leaks into the transcript.
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<(?:synthesize_speech|generate_speech)[^>]*>([\s\S]*?)(?:<\/(?:synthesize_speech|generate_speech)>|(?=\n[ \t]*<[A-Za-z][\w:-]*\b)|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<(?:generate_video|edit_video)[^>]*>([\s\S]*?)(?:<\/(?:generate_video|edit_video)>|(?=\n[ \t]*<[A-Za-z][\w:-]*\b)|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<(?:generate_music|edit_music)[^>]*>([\s\S]*?)(?:<\/(?:generate_music|edit_music)>|(?=\n[ \t]*<[A-Za-z][\w:-]*\b)|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<street_view>([\s\S]*?)(?:<\/street_view>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<schedule_task[^>]*>([\s\S]*?)(?:<\/schedule_task>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<note[^>]*>([\s\S]*?)(?:<\/note>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<skill[^>]*>([\s\S]*?)(?:<\/skill>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<lollms_widget\s+id=["']([^"']+)["']\s*\/?>)/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<lollms_inline[^>]*>([\s\S]*?)(?:<\/lollms_inline>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<lollms_building[^>]*\/>)/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<lollms_form_anchor\s+id=["']([^"']+)["']\s*\/?>)/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<lollms_working[^>]*\/>)/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<artefact_image\s+id=["']([^"']+)["']\s*\/?>)/gi },
                { type: 'tool', regex: /\[!\]\(\s*([^)\s]+)\s*\)/g },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<processing\b[^>]*>[\s\S]*?(?:<\/processing>(?:\s*<!--\s*status:[a-zA-Z0-9_-]+\s*-->)?|(?=<round\b|<think>|<thought>|$)))/gi },
                { type: 'tool', regex: /(<lollms_form\b([^>]*)>([\s\S]*?)<\/lollms_form>)/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<owl>([\s\S]*?)(?:<\/owl>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<tool_call[^>]*>([\s\S]*?)(?:<\/tool_call>|$))/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<mem_load\s+id=["']([^"']+)["']\s*\/?>)/gi },
                { type: 'tool', regex: /(?:(?:\n|^)[ \t]*)?(<round\b[^>]*\/>|<round\b[^>]*>[\s\S]*?<\/round>|<round\b[^>]*>)/gi },
                { type: 'tool', regex: /(?:\n|^)[ \t]*(<(?:youtube|youtube_video)\b[^>]*>(?:[\s\S]*?<\/(?:youtube|youtube_video)>)?|<(?:youtube|youtube_video)\b[^>]*\/>)/gi },
                { type: 'tool', regex: /(?:^|\n)[ \t]*(?:\[[^\]]*\]\()?(https?:\/\/(?:www\.|m\.)?(?:youtube\.com|youtu\.be|youtube-nocookie\.com)\/(?:watch\?[^\s)><]+|playlist\?[^\s)><]+|embed\/[^\s)><]+|shorts\/[a-zA-Z0-9_-]{11}|v\/[a-zA-Z0-9_-]{11}|[a-zA-Z0-9_-]{11}[^\s)><]*))\)?[ \t]*(?=\n|$)/gi }
            ];

            const allElements = [];

            patterns.forEach(p => {
                let m;
                p.regex.lastIndex = 0;
                while ((m = p.regex.exec(segContent)) !== null) {
                    const rawMatch = m[0];
                    const prefixMatch = rawMatch.match(/^(?:\n|^)[ \t]*/);
                    const prefixLength = prefixMatch ? prefixMatch[0].length : 0;
                    const absoluteStart = m.index + prefixLength;
                    const absoluteEnd = m.index + rawMatch.length;
                    const rawTag = rawMatch.substring(prefixLength);

                    allElements.push({ 
                        start: absoluteStart, 
                        end: absoluteEnd, 
                        raw: rawTag, 
                        match: m, 
                        type: p.type 
                    });
                }
            });

            allElements.sort((a, b) => (a.start - b.start) || (b.end - a.end));
            
            // First pass: extract all code block ranges unconditionally
            // Code blocks are authoritative: nothing inside a fence may render as a tool/form
            const codeRanges = allElements
                .filter(el => el.type === 'code')
                .map(el => ({ start: el.start, end: el.end }));

            // Protect inline code `...` so tags in single backticks are never parsed as tools

            // Also protect inline code `...` so tags in single backticks are never parsed as tools
            const inlineCodeRegex = /`[^`\n]+`/g;
            let icMatch;
            while ((icMatch = inlineCodeRegex.exec(segContent)) !== null) {
                codeRanges.push({ start: icMatch.index, end: icMatch.index + icMatch[0].length });
            }

            const isInsideCode = (start, end) => {
                return codeRanges.some(r => (start >= r.start && start < r.end) || (start >= r.start && end <= r.end));
            };

            const activeElements = [];
            let lastEnd = 0;

            for (const el of allElements) {
                if (el.type === 'code') {
                    if (el.start >= lastEnd) {
                        activeElements.push(el);
                        lastEnd = Math.max(lastEnd, el.end);
                    }
                } else {
                    // Reject any tool/block_doc match that falls inside a code fence
                    if (isInsideCode(el.start, el.end)) continue;
                    if (el.start >= lastEnd || el.type === 'form_ready') {
                        activeElements.push(el);
                        lastEnd = Math.max(lastEnd, el.end);
                    }
                }
            }

            let cursor = 0;
            const lastOccurrenceMap = new Map();
            activeElements.forEach((el, index) => {
                let uniqueKey = null;
                if (el.type === 'tool') {
                     const parsed = parseSpecialBlock(el.raw);
                     if (parsed.id) uniqueKey = `${parsed.type}-${parsed.id}`;
                } else if (el.type === 'form_ready') {
                     let actualForm = el.form;
                     if (!actualForm && el.event && el.event.content) {
                         actualForm = el.event.content.form || el.event.content;
                     }
                     const rawKey = actualForm?.id || el.id;
                     if (rawKey) uniqueKey = `form_ready-${rawKey}`;
                }
                if (uniqueKey) {
                    lastOccurrenceMap.set(uniqueKey, index);
                }
            });

            activeElements.forEach((el, index) => {
                let text = segContent.substring(cursor, el.start);

                let parsedFormCandidate = null;
                if (el.type === 'tool' && (el.raw.includes('<lollms_form') || el.raw.includes('type="lollms_form"'))) {
                    parsedFormCandidate = parseSpecialBlock(el.raw);
                    const currentFields = parsedFormCandidate?.form?.fields || [];
                    const hasOnlyFallback = currentFields.length === 0 || (currentFields.length === 1 && currentFields[0].name === 'response');

                    if (parsedFormCandidate?.type === 'form_ready' && hasOnlyFallback) {
                        const sanitizedText = text
                            .replace(/<lollms_inline\b[\s\S]*?(?:<\/lollms_inline>|$)/gi, '\n')
                            .replace(/<lollms_form\b[\s\S]*?(?:<\/lollms_form>|$)/gi, '\n')
                            .replace(/<processing\b[\s\S]*?(?:<\/processing>|$)/gi, '\n')
                            .replace(/<lollms_widget\b[^>]*\/?>/gi, '\n')
                            .replace(/```[\s\S]*?```/g, '\n')
                            .replace(/`[^`\n]*`/g, ' ');
                        const LINE_SPEC_TYPE_PHRASE_RE = /^(text|textarea|number|select|multiselect|radio|checkbox|date|time|datetime|datetime-local|slider|range|rating|email|password|url|tel|color|file)(\s+(dropdown|input|field|buttons?|picker|control|box|area))?$/i;
                        const lines = sanitizedText.split('\n');
                        const extractedFields = [];
                        const keptLines = [];
                        for (const line of lines) {
                            const trimmed = line.trim();
                            const sepMatch = trimmed.match(/^(?:[-*•]|\d+\.)?\s*([A-Za-z0-9_][A-Za-z0-9_\s]*?)\s*(?:—|–|\s-\s|:|\|)\s*([A-Za-z0-9_\s\(\)\/]+?)$/i);
                            if (sepMatch) {
                                const rawLabel = sepMatch[1].trim().replace(/^[*_]+|[*_]+$/g, '');
                                const rawType = sepMatch[2].trim();
                                if (!LINE_SPEC_TYPE_PHRASE_RE.test(rawType) || !rawLabel || rawLabel.length < 2) {
                                    keptLines.push(line);
                                    continue;
                                }
                                extractedFields.push({
                                    name: rawLabel.toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, ''),
                                    label: rawLabel,
                                    type: rawType
                                });
                            } else {
                                keptLines.push(line);
                            }
                        }
                        if (extractedFields.length > 0) {
                            if (!parsedFormCandidate.form) parsedFormCandidate.form = {};
                            parsedFormCandidate.form.fields = extractedFields;
                            text = keptLines.join('\n');
                        }
                    }
                }

                if (text.trim().length > 0) {
                    parts.push({ type: 'content', content: text, id: `text-${parts.length}-${cursor}` });
                }

                let uniqueKey = null;
                if (el.type === 'tool') {
                     const p = parsedFormCandidate || parseSpecialBlock(el.raw);
                     if (p.id) uniqueKey = `${p.type}-${p.id}`;
                } else if (el.type === 'form_ready') {
                     let actualForm = el.form;
                     if (!actualForm && el.event && el.event.content) {
                         actualForm = el.event.content.form || el.event.content;
                     }
                     const rawKey = actualForm?.id || el.id;
                     if (rawKey) uniqueKey = `form_ready-${rawKey}`;
                }

                const isLastOne = !uniqueKey || lastOccurrenceMap.get(uniqueKey) === index;

                if (!isLastOne) {
                    parts.push({ type: 'content', content: `\n> *(Superseded process log ignored)*\n`, id: `ignored-${parts.length}-${el.start}` });
                    cursor = Math.max(cursor, el.end);
                    return;
                }

                if (el.type === 'code') {
                    // Fenced code blocks must NEVER be interpreted as structural tags.
                    // Render them as CodeBlock unconditionally, regardless of inner content.
                    const lang = (el.match && el.match[2] ? el.match[2] : 'plaintext').trim();
                    const inner = el.match && el.match[3] ? el.match[3] : '';
                    const fullRaw = el.match && el.match[1] ? el.match[1] : '';
                    if (lang.toLowerCase() === 'mermaid') {
                        parts.push({ type: 'mermaid', code: inner.trim(), id: `mermaid-${parts.length}-${el.start}` });
                    } else {
                        parts.push({ type: 'code', lang, code: inner, id: `code-${parts.length}-${el.start}` });
                    }
                } else if (el.type === 'tool') {
                    const parsed = parsedFormCandidate || parseSpecialBlock(el.raw);
                    if (parsed.type === 'form_ready' && parsed.form) {
                        if (parsed.form.id) renderedFormIds.add(parsed.form.id);
                        if (parsed.form.form_id) renderedFormIds.add(parsed.form.form_id);
                        if (parsed.form.title) renderedFormIds.add(parsed.form.title);
                    }
                    parts.push({ ...parsed, id: `${parsed.type}-${parts.length}-${el.start}` });
                } else if (el.type === 'block_doc') {
                    const subType = (el.match && el.match[1] ? el.match[1] : 'document').toLowerCase();
                    const finalType = subType === 'skill' ? 'skill_block' : (subType === 'note' ? 'note_block' : 'document');
                    parts.push({ 
                        type: finalType, 
                        title: (el.match && el.match[2] ? el.match[2] : 'Untitled').trim(), 
                        content: el.match && el.match[3] ? el.match[3].trim() : '', 
                        raw: el.raw,
                        id: `block-${subType}-${parts.length}-${el.start}`
                    });
                }
                cursor = Math.max(cursor, el.end);
            });

            if (cursor < segContent.length) {
                parts.push({ type: 'content', content: segContent.substring(cursor), id: `text-${parts.length}-${cursor}` });
            }
        }
    });

    embeddedViews.value.forEach((view, idx) => {
        parts.push({
            type: 'data_grid_view',
            title: view.title,
            version: view.version,
            id: `datagrid-${idx}-${parts.length}`
        });
    });

    // Unrendered Forms from props.forms or props.events that were not embedded as inline tags in text
    if (props.forms && props.forms.length > 0) {
        props.forms.forEach((f, fIdx) => {
            if (!f) return;
            const fid = f.id || f.form_id || f.title || `form_${fIdx}`;
            
            // Robust deduplication check against already rendered XML forms
            const isAlreadyRendered = Array.from(renderedFormIds).some(rid => 
                rid === fid || rid === f.id || rid === f.form_id || rid === f.title
            );

            if (!isAlreadyRendered) {
                const allEvents = [...(props.events || []), ...(props.metadata?.events || [])];
                const formCopy = JSON.parse(JSON.stringify(f));
                const submissionEvent = allEvents.find(e => 
                    (e.type === 'form_submitted' || e.type === 47) && e.content && 
                    (e.content.form_id === fid || e.content.id === fid || e.content.form_id === formCopy.id || e.content.id === formCopy.id)
                );
                if (submissionEvent) {
                    formCopy.submitted = true;
                    formCopy.answers = submissionEvent.content.answers;
                }
                parts.push({
                    type: 'form_ready',
                    form: formCopy,
                    id: fid,
                    raw: ''
                });
                renderedFormIds.add(fid);
                if (f.id) renderedFormIds.add(f.id);
                if (f.form_id) renderedFormIds.add(f.form_id);
                if (f.title) renderedFormIds.add(f.title);
            }
        });
    }

    // Round divider visibility policy: hide the very first round divider unless multiple rounds exist.
    // Also collapse multiple think-blocks and think-blocks whose content is only a lone self-closing tag (residual marker leakage).
    for (let i = parts.length - 1; i >= 0; i--) {
        const p = parts[i];
        if (p && p.type === 'think') {
            const c = String(p.content || '').trim();
            const loneTag = c.length > 0 && /^<\/?[A-Za-z][\w:-]*\b[^>]*\/?>$/.test(c);
            if (!c || loneTag) parts.splice(i, 1);
        }
    }
    const roundIndices = [];
    for (let i = 0; i < parts.length; i++) {
        if (parts[i] && parts[i].type === 'round') roundIndices.push(i);
    }
    if (roundIndices.length <= 1) {
        for (let k = roundIndices.length - 1; k >= 0; k--) {
            parts.splice(roundIndices[k], 1);
        }
    }

    if (props.events && props.events.length > 0) {
        props.events.forEach((e, eIdx) => {
            if ((e.type === 'form_ready' || e.type === 46 || e.type === 'form') && e.content) {
                const fObj = e.content.form || e.content;
                if (fObj && typeof fObj === 'object') {
                    const fid = fObj.id || fObj.form_id || fObj.title || `event_form_${eIdx}`;
                    
                    // Robust deduplication check
                    const isAlreadyRendered = Array.from(renderedFormIds).some(rid => 
                        rid === fid || rid === fObj.id || rid === fObj.form_id || rid === fObj.title
                    );

                    if (!isAlreadyRendered) {
                        const allEvents = [...(props.events || []), ...(props.metadata?.events || [])];
                        const formCopy = JSON.parse(JSON.stringify(fObj));
                        const submissionEvent = allEvents.find(ev => 
                            (ev.type === 'form_submitted' || ev.type === 47) && ev.content && 
                            (ev.content.form_id === fid || ev.content.id === fid || ev.content.form_id === formCopy.id || ev.content.id === formCopy.id)
                        );
                        if (submissionEvent) {
                            formCopy.submitted = true;
                            formCopy.answers = submissionEvent.content.answers;
                        }
                        parts.push({
                            type: 'form_ready',
                            form: formCopy,
                            id: fid,
                            raw: ''
                        });
                        renderedFormIds.add(fid);
                        if (fObj.id) renderedFormIds.add(fObj.id);
                        if (fObj.form_id) renderedFormIds.add(fObj.form_id);
                        if (fObj.title) renderedFormIds.add(fObj.title);
                    }
                }
            }
        });
    }

    return parts;
});

// Single watcher registered AFTER messageParts is initialized
watch(() => messageParts.value, async (newParts) => {
    if (!newParts || !Array.isArray(newParts)) return;
    newParts.forEach(part => {
        if (part.type === 'think') {
            const isClosed = part.isClosed;

            if (!thinkingTimers.value[part.id]) {
                const startTime = Date.now();
                thinkingTimers.value[part.id] = {
                    elapsed: 0,
                    done: false,
                    intervalId: null
                };

                if (!isClosed && props.isStreaming) {
                    thinkingTimers.value[part.id].intervalId = setInterval(() => {
                        if (thinkingTimers.value[part.id] && !thinkingTimers.value[part.id].done) {
                            thinkingTimers.value[part.id].elapsed = Math.floor((Date.now() - startTime) / 1000);
                        }
                    }, 1000);
                } else {
                    thinkingTimers.value[part.id].done = true;
                }
            } else {
                const timer = thinkingTimers.value[part.id];
                if ((isClosed || !props.isStreaming) && !timer.done) {
                    timer.done = true;
                    if (timer.intervalId) {
                        clearInterval(timer.intervalId);
                        timer.intervalId = null;
                    }
                }
            }
        }
    });
    await nextTick();
    hydrateWorkspaceImages();
}, { deep: true, immediate: true });

const getTokens = (text) => {
    if (!text) return [];
    const allTokens = [];
    const combinedRegex = /--- (Document|Skill|Note):[ \t]*(.*?)[ \t]*---\s*([\s\S]*?)\s*--- End \1(?:: .*?)? ---/g;
    
    let lastIndex = 0;
    let match;

    while ((match = combinedRegex.exec(text)) !== null) {
        if (match.index > lastIndex) {
            const markdownPart = text.substring(lastIndex, match.index);
            const tokens = getContentTokensWithMathProtection(markdownPart, { discussionId: effectiveDiscussionId.value });
            if (Array.isArray(tokens)) {
                allTokens.push(...tokens);
            }
        }
        
        const blockType = match[1].toLowerCase();
        const title = (match[2] || 'Untitled').trim();
        const content = match[3]?.trim() || '';
        
        let finalType = 'document';
        if (blockType === 'skill') finalType = 'skill_block';
        if (blockType === 'note') finalType = 'note_block';

        const contentHash = simpleHash(match[0]);

        allTokens.push({ 
            type: finalType, 
            title, 
            content, 
            raw: match[0],
            uid: `block-${blockType}-${contentHash}`
        });
        
        lastIndex = combinedRegex.lastIndex;
    }

    if (lastIndex < text.length) {
        const remaining = text.substring(lastIndex);
        const tokens = getContentTokensWithMathProtection(remaining, { discussionId: effectiveDiscussionId.value });
        if (Array.isArray(tokens)) {
            allTokens.push(...tokens);
        }
    }

    return allTokens;
};

const activeTask = computed(() => {
    if (!props.messageId) return null;
    const discussionId = currentDiscussionId.value;
    if (!discussionId) return null;
    const runningTasks = tasks.value.filter(t => t.status === 'running' || t.status === 'pending');
    const messageObj = messages.value.find(m => m.id === props.messageId);
    if (messageObj?.metadata?.active_task_id) {
        const linkedTask = runningTasks.find(t => t.id === messageObj.metadata.active_task_id);
        return linkedTask;
    }
    const tracked = activeAiTasks.value[discussionId];
    if (tracked?.taskId) {
        const task = runningTasks.find(t => t.id === tracked.taskId);
        return (task && !props.isUser) ? task : null;
    }
    return null;
});

function handleRegenerateClick(index, part) {
    if (editingPromptIdx.value === index) {
        emit('regenerate', { ...part, custom_prompt: editedPromptText.value });
        editingPromptIdx.value = -1;
    } else {
        editingPromptIdx.value = index;
        editedPromptText.value = part.prompt;
    }
}

function cancelEdit() {
    editingPromptIdx.value = -1;
}

const simpleHash = str => {
  let hash = 0;
  for (let i = 0; i < str.length; i++) {
    hash = (hash << 5) - hash + str.charCodeAt(i);
    hash |= 0;
  }
  return hash;
};

function drawAnnotations(ctx, annotations, naturalWidth, naturalHeight, displayWidth) {
    if (!Array.isArray(annotations) || !ctx) return;
    annotations.forEach(ann => {
        const { box, point, polygon, class: oldLabel, label: newLabel, display } = ann;
        const scaleFactor = displayWidth > 0 ? naturalWidth / displayWidth : 1;
        const color = display?.border_color || '#FF0000';
        const lineWidth = (display?.border_width || 2) * scaleFactor;
        ctx.strokeStyle = color;
        ctx.lineWidth = lineWidth;
        ctx.fillStyle = color;
        
        const text = newLabel || oldLabel || 'unknown';
        const fontSize = Math.max(12, 14 * scaleFactor);
        const padding = 4 * scaleFactor;
        ctx.font = `bold ${fontSize}px sans-serif`;
        ctx.textBaseline = 'bottom';
        
        const drawLabel = (x, y) => {
            const textMetrics = ctx.measureText(text);
            ctx.fillStyle = color;
            ctx.fillRect(x, y - fontSize - (padding * 2), textMetrics.width + (padding * 2), fontSize + (padding * 2));
            ctx.fillStyle = '#FFFFFF';
            ctx.fillText(text, x + padding, y - padding);
        };

        if (box?.length === 4) {
            const [x1, y1, x2, y2] = box;
            const absX = x1 * naturalWidth, absY = y1 * naturalHeight;
            const absW = (x2 - x1) * naturalWidth, absH = (y2 - y1) * naturalHeight;
            if (showBorder) ctx.strokeRect(absX, absY, absW, absH);
            ctx.fillStyle = `${color}${Math.round(fillOpacity * 255).toString(16).padStart(2, '0')}`;
            ctx.fillRect(absX, absY, absW, absH);
            drawLabel(absX, absY);
        } else if (polygon?.length > 1) {
            ctx.beginPath();
            polygon.forEach((p, i) => {
                if (i === 0) ctx.moveTo(p[0] * naturalWidth, p[1] * naturalHeight);
                else ctx.lineTo(p[0] * naturalWidth, p[1] * naturalHeight);
            });
            ctx.closePath();
            if (showBorder) ctx.stroke();
            ctx.fillStyle = `${color}${Math.round(fillOpacity * 255).toString(16).padStart(2, '0')}`;
            ctx.fill();
            drawLabel(polygon[0][0] * naturalWidth, polygon[0][1] * naturalHeight);
        } else if (point?.length === 2) {
            const [x, y] = point;
            const absX = x * naturalWidth, absY = y * naturalHeight;
            const radius = Math.max(3, 5 * scaleFactor);
            ctx.fillStyle = color;
            ctx.beginPath();
            ctx.arc(absX, absY, radius, 0, 2 * Math.PI);
            ctx.fill();
            drawLabel(absX + radius, absY);
        }
    });
}

async function downloadAnnotatedImage(annotations, event) {
    const container = event.target.closest('.annotated-image-container');
    const imgElement = container?.querySelector('img');
    if (!imgElement || !annotations) return;

    const canvas = document.createElement('canvas');
    const { naturalWidth, naturalHeight } = imgElement;
    canvas.width = naturalWidth;
    canvas.height = naturalHeight;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(imgElement, 0, 0, naturalWidth, naturalHeight);
    drawAnnotations(ctx, annotations, naturalWidth, naturalHeight, imgElement.clientWidth);

    const link = document.createElement('a');
    link.download = 'annotated_image.png';
    link.href = canvas.toDataURL('image/png');
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
}

function openInlineArtefactImage(src) {
    // The artefact title for image artefacts created via the manual route is the
    // filename itself (including the .png extension).
    uiStore.activeSplitArtefactTitle = src;
    if (!uiStore.isDataZoneVisible) {
        uiStore.isDataZoneVisible = true;
    }
    uiStore.dataZoneTab = 'workspace';
}

const transformingAnnotateImage = ref(false);

async function transformImageToArtefact(srcOrBlobUrl, suggestedTitle) {
    if (transformingAnnotateImage.value) return;
    transformingAnnotateImage.value = true;
    try {
        await discussionsStore.createArtefactFromImage({
            discussionId: effectiveDiscussionId.value,
            title: suggestedTitle || `image_${Date.now()}`,
            imageUrl: srcOrBlobUrl
        });
    } catch (e) {
        // Error notification already surfaced by the store action
    } finally {
        transformingAnnotateImage.value = false;
    }
}

async function deleteArtefactImage(title, index) {
    const confirmed = await uiStore.showConfirmation({
        title: 'Delete Image/Page',
        message: `Are you sure you want to permanently delete this page/image from "${title}"? This cannot be undone.`,
        confirmText: 'Delete',
        danger: true
    });
    if (confirmed.confirmed) {
        try {
            await discussionsStore.deleteArtefactImage({
                discussionId: discussionsStore.currentDiscussionId,
                artefactTitle: title,
                imageIndex: index
            });
        } catch (e) {
             console.error(e);
        }
    }
}

function saveNoteFromRenderer(title, content) {
    uiStore.openModal('noteEditor', { title: title || 'New AI Note', content });
}

function saveSkillFromRenderer(part) {
    uiStore.openModal('skillEditor', { 
        skill: {
            name: part.title,
            description: part.description,
            category: part.category,
            content: part.content,
            language: 'markdown'
        }
    });
}

function getWidgetContent(widgetOrPart) {
    try {
        if (!widgetOrPart) return '';
        
        const w = widgetOrPart.widget || widgetOrPart;

        if (w.source || w.content || w.html || w.code) {
             return w.source || w.content || w.html || w.code;
        }

        const requestedId = widgetOrPart.id || w.id;
        const requestedTitle = w.title;

        if (props.inlineWidgets && props.inlineWidgets.length > 0) {
            const match = props.inlineWidgets.find(iw => iw.id === requestedId || iw.title === requestedTitle) || props.inlineWidgets[0];
            if (match) return match.source || match.content || match.html || match.code || '';
        }

        if (props.events) {
            const event = props.events.find(e => e.type === 'widget_done' && e.content);
            if (event) return event.content.content || event.content.chunk || '';
        }
        
        return '';
    } catch (error) {
        return '';
    }
}

function openWidgetFullscreen(widget) {
    if (!widget) return;
    
    const title = widget.title || 'Interactive Widget';
    const source = getWidgetContent(widget);
    
    // Wrap the raw source in our themed, isolated shell before sending to the modal
    const wrappedSource = wrapInIsolatedShell(source, widget.id || 'fullscreen');
    
    uiStore.openModal('interactiveOutput', {
        title: title,
        fullScreen: true,
        results: {
            [title]: {
                "html_output": wrappedSource
            }
        }
    });
}

function openWidgetInNewTab(widget) {
    if (!widget) return;
    const source = getWidgetContent(widget);
    if (!source) return;

    // HTML artefacts backed by a discussion workspace run via the backend
    // runner so relative asset paths (images/knight.png) resolve server-side.
    const widgetTitle = widget.title || widget.id;
    if (effectiveDiscussionId.value && widgetTitle && /\.(html?|svg)$/i.test(widgetTitle)) {
        window.open(`/api/discussions/${effectiveDiscussionId.value}/artefacts/${encodeURIComponent(widgetTitle)}/serve_html`, '_blank');
        return;
    }

    const fullHtml = wrapInIsolatedShell(source, widget.id || 'widget');
    const blob = new Blob([fullHtml], { type: 'text/html' });
    const url = URL.createObjectURL(blob);
    window.open(url, '_blank');

    setTimeout(() => URL.revokeObjectURL(url), 60000);
}

function onImageLoad(event, annotations) {
    const img = event.target;
    if (!img || img.tagName !== 'IMG') return;
    const tryDrawing = () => {
        const container = img.closest('.annotated-image-container');
        if (!container) return;
        const canvas = container.querySelector('canvas');
        if (!canvas) return;
        const { naturalWidth, naturalHeight } = img;
        const { clientWidth: containerWidth, clientHeight: containerHeight } = container;
        if (naturalWidth === 0 || containerWidth === 0 || containerHeight === 0) return;
        canvas.width = naturalWidth;
        canvas.height = naturalHeight;
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        drawAnnotations(ctx, annotations, naturalWidth, naturalHeight, img.clientWidth);
        const imgAspectRatio = naturalWidth / naturalHeight;
        const containerAspectRatio = containerWidth / containerHeight;
        if (imgAspectRatio > containerAspectRatio) {
            const scaledHeight = containerWidth / imgAspectRatio;
            const verticalMargin = (containerHeight - scaledHeight) / 2;
            Object.assign(canvas.style, { top: `${verticalMargin}px`, left: '0px', width: `${containerWidth}px`, height: `${scaledHeight}px` });
        } else {
            const scaledWidth = containerHeight * imgAspectRatio;
            const horizontalMargin = (containerHeight - scaledWidth) / 2;
            Object.assign(canvas.style, { left: `${horizontalMargin}px`, top: '0px', width: `${scaledWidth}px`, height: `${containerHeight}px` });
        }
    };
    requestAnimationFrame(tryDrawing);
}

function onMermaidReady({ svg }, partIndex) {
    nextTick(() => {
        try {
            const viewBox = svg.getAttribute('viewBox');
            if (!viewBox) return;
            const [, , , vbHeight] = viewBox.split(' ').map(Number);
            if (!vbHeight || vbHeight <= 0) return;
            const minH = 300, maxH = 1200;
            const targetH = Math.min(maxH, Math.max(minH, vbHeight + 80));
            const wrappers = messageContentRef.value?.querySelectorAll('.mermaid-wrapper');
            if (wrappers && wrappers[partIndex]) {
                wrappers[partIndex].style.height = `${targetH}px`;
            }
        } catch (e) { /* ignore */ }
    });
}
</script>

<template>
  <div ref="messageContentRef" @click="handleContentClick" class="theme-aware-root">
    <div v-if="content || isUser || isStreaming || activeTask || (events && events.length > 0)" class="message-prose">
      
      <!-- Dynamic Style Enforcement for Markdown generated code -->
      <!-- Uses a scoped style block to inject CSS variables for headers, code, and text elements safely -->
      <component :is="'style'" nonce="lollms-theme-styles">
        .theme-aware-root { width: 100%; max-width: 100%; min-width: 0; box-sizing: border-box; }
        .message-prose { width: 100%; max-width: 100%; min-width: 0; box-sizing: border-box; display: block; color: var(--brand-text-main); }
        .message-prose p { color: var(--brand-text-main); margin-bottom: 0.75rem; }
        .message-prose h1, .message-prose h2, .message-prose h3, .message-prose h4 { color: var(--brand-accent); }
        .message-prose h1 { font-size: 1.5rem; margin-top: 1.25rem; margin-bottom: 0.75rem; }
        .message-prose h2 { font-size: 1.25rem; margin-top: 1rem; margin-bottom: 0.5rem; }
        .message-prose h3 { font-size: 1.1rem; margin-top: 0.875rem; margin-bottom: 0.5rem; }
        .message-prose strong { color: var(--brand-text-main); font-weight: 600; }
        .message-prose blockquote { border-left-color: var(--brand-border-main); color: var(--brand-text-dim); }
        .message-prose table { border-color: var(--brand-border-main); }
        .message-prose th, .message-prose td { border-color: var(--brand-border-main); padding: 0.5rem; }
        .message-prose code { background-color: var(--brand-input-bg); color: var(--brand-text-main); border-color: var(--brand-input-border); padding: 0.2em 0.4em; border-radius: 4px; font-family: monospace; }
        .message-prose pre { background-color: var(--brand-bg-card); color: var(--brand-text-main); border: 1px solid var(--brand-border-main); border-radius: var(--effect-radius-md); overflow-x: auto; padding: 1rem; margin-bottom: 1rem; }
        .message-prose ul { list-style-type: disc; padding-left: 1.5rem; margin-bottom: 0.75rem; }
        .message-prose ol { list-style-type: decimal; padding-left: 1.5rem; margin-bottom: 0.75rem; }
        .message-prose li { margin-bottom: 0.25rem; }
        .message-prose .citation-btn { color: var(--brand-primary); font-weight: 600; }
        .message-prose .citation-btn:hover { background-color: var(--brand-bg-hover); border-radius: 3px; }
      </component>

      <!-- Metadata Form (if YAML frontmatter present) -->
      <div v-if="parsedMetadata && Object.keys(parsedMetadata).length > 0" class="metadata-header mb-4 p-4 rounded-lg card" style="background-color: var(--brand-bg-elevated); border: 1px solid var(--brand-border-muted); border-left: 4px solid var(--brand-accent);">
        <div class="metadata-grid grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div v-for="(value, key) in parsedMetadata" :key="key" class="metadata-item">
            <label class="text-xs font-semibold uppercase tracking-wider" style="color: var(--brand-text-dim);">{{ formatMetadataKey(key) }}</label>
            <div class="text-sm font-semibold truncate mt-1" style="color: var(--brand-text-main);">{{ value }}</div>
          </div>
        </div>
      </div>

      <template v-if="messageParts.length > 0">
        <template v-for="(part, index) in messageParts" :key="part.id">
          
          <!-- Mermaid diagram -->
          <div v-if="part.type === 'mermaid'" class="my-4 rounded-xl overflow-hidden border shadow-sm mermaid-wrapper card">
            <MermaidViewer 
              :mermaid-code="part.code" 
              :message-id="messageId"
              @ready="onMermaidReady($event, index)" 
            />
          </div>

          <!-- Book Artefact Rendering -->
          <div v-else-if="part.type === 'artefact' && part.meta?.type === 'book'" class="book-artefact-container my-6">
              <div class="book-frame card p-8 sm:p-12 mx-auto max-w-3xl overflow-hidden relative" style="border-left-width: 4px;">
                  <div class="book-content prose prose-slate max-w-none" v-html="part.content"></div>
                  <div class="absolute bottom-4 right-8 text-[10px] font-serif italic" style="color: var(--brand-text-dim);">LoLLMs Digital Edition</div>
              </div>
              <div class="flex justify-center mt-4">
                  <button @click="$emit('export', { format: 'pdf', content: part.content, title: part.meta.title })" class="btn btn-secondary btn-xs gap-2">
                      <IconArrowDownTray class="w-3 h-3" /> Download as PDF
                  </button>
              </div>
          </div>

          <!-- Normal Content Stream -->
          <div v-else-if="part.type === 'content'" class="content-token-container">
            <template v-for="(token, tokenIndex) in (getTokens(part.content) || [])" :key="token.uid || `token-${tokenIndex}`">
              <CodeBlock v-if="token.type === 'code'" :language="token.lang" :code="token.text" :message-id="messageId" />
              
              <details v-else-if="token.type === 'document'" class="document-block my-4 group/block">
                  <summary class="document-summary flex items-center justify-between pr-2">
                      <div class="flex items-center gap-2 overflow-hidden">
                        <IconFileText class="w-4 h-4 text-primary shrink-0" style="color: var(--brand-primary);" />
                        <span class="font-mono truncate" style="color: var(--brand-text-main);">{{ token.title }}</span>
                      </div>
                      <button @click.stop="discussionsStore.removeContextItem(token.title, 'document')" class="opacity-0 group-hover/block:opacity-100 p-1 rounded hover:bg-red-100 dark:hover:bg-red-900/30 text-red-500 transition-opacity" title="Remove from context">
                        <IconTrash class="w-3.5 h-3.5" style="color: var(--brand-danger, #ff0055);" />
                      </button>
                  </summary>
                  <div class="document-content p-4 max-w-none" style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-main); border-radius: var(--effect-radius-md);">
                    <div v-if="isHtmlDocument(token)" class="w-full flex justify-center mt-4">
                        <div class="w-full max-w-[min(100%,800px)] rounded-xl overflow-hidden card" style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-strong);">
                            <iframe 
                                :srcdoc="wrapInIsolatedShell(token.content, token.uid || 'doc')"
                                class="w-full h-[500px] border-none"
                                sandbox="allow-scripts allow-forms allow-modals"
                            ></iframe>
                        </div>
                    </div>
                    <CodeBlock 
                        v-else-if="getDocLanguage(token.title) !== 'plaintext' && getDocLanguage(token.title) !== 'markdown'" 
                        :language="getDocLanguage(token.title)" 
                        :code="token.content" 
                    />
                    <div v-else class="prose prose-sm max-w-none" v-html="parsedMarkdown(token.content)"></div>
                  </div>
              </details>
              
              <div v-else-if="token.raw" class="markdown-text" v-html="parsedMarkdown(token.raw)"></div>
            </template>
          </div>

          <!-- Explicit code block -->
          <template v-else-if="part.type === 'code'">
            <CodeBlock :language="part.lang" :code="part.code" :message-id="messageId" />
          </template>

          <!-- YouTube Video / Playlist Embed -->
          <div v-else-if="part.type === 'youtube_video'" class="rounded-2xl overflow-hidden border shadow-xl max-w-2xl mx-auto group/yt" style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-main);">
              <div class="px-4 py-2.5 flex items-center justify-between text-xs select-none" style="background-color: var(--brand-bg-elevated); border-bottom: 1px solid var(--brand-border-muted); color: var(--brand-text-main);">
                  <div class="flex items-center gap-2 min-w-0">
                      <div class="p-1 rounded text-white flex items-center justify-center shrink-0" style="background-color: #dc2626;">
                          <svg xmlns="http://www.w3.org/2000/svg" class="w-3.5 h-3.5 fill-current" viewBox="0 0 24 24"><path d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/></svg>
                      </div>
                      <span class="font-bold truncate" style="color: var(--brand-text-main);">
                          {{ part.title && part.title !== part.videoId ? part.title : (part.embedType === 'playlist' ? 'YouTube Playlist' : 'YouTube Video') }}
                      </span>
                      <span v-if="part.listId" class="text-[9px] font-mono px-1.5 py-0.2 rounded" style="background-color: var(--brand-bg-subtle); color: var(--brand-primary); border: 1px solid var(--brand-border-main);">Playlist</span>
                  </div>
                  <div class="flex items-center gap-1.5 shrink-0">
                      <a 
                          :href="part.embedType === 'playlist' ? `https://www.youtube.com/playlist?list=${encodeURIComponent(part.listId)}` : `https://www.youtube.com/watch?v=${encodeURIComponent(part.videoId)}${part.listId ? '&list=' + encodeURIComponent(part.listId) : ''}${part.startTime ? '&t=' + part.startTime : ''}`" 
                          target="_blank" 
                          rel="noopener noreferrer" 
                          class="p-1.5 rounded-lg transition-colors flex items-center gap-1" 
                          style="color: var(--brand-text-main);"
                          onmouseover="this.style.backgroundColor='var(--brand-bg-hover)'"
                          onmouseout="this.style.backgroundColor=''"
                          title="Open on YouTube"
                      >
                          <IconGlobeAlt class="w-3.5 h-3.5" />
                          <span class="text-[10px] hidden sm:inline">Open</span>
                      </a>
                      <button 
                          @click="uiStore.copyToClipboard(part.embedType === 'playlist' ? `https://www.youtube.com/playlist?list=${part.listId}` : `https://www.youtube.com/watch?v=${part.videoId}`)"
                          class="p-1.5 rounded-lg transition-colors"
                          style="color: var(--brand-text-main);"
                          onmouseover="this.style.backgroundColor='var(--brand-bg-hover)'"
                          onmouseout="this.style.backgroundColor=''"
                          title="Copy Link"
                      >
                          <IconCopy class="w-3.5 h-3.5" style="color: var(--brand-text-main);"/>
                      </button>
                  </div>
              </div>
              <div class="relative w-full aspect-video bg-black">
                  <iframe 
                      :src="part.embedType === 'playlist' ? `https://www.youtube-nocookie.com/embed/videoseries?list=${encodeURIComponent(part.listId)}&rel=0&enablejsapi=0` : `https://www.youtube-nocookie.com/embed/${encodeURIComponent(part.videoId)}?rel=0&enablejsapi=0${part.listId ? '&list=' + encodeURIComponent(part.listId) : ''}${part.startTime ? '&start=' + part.startTime : ''}`"
                      class="w-full h-full border-0"
                      allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                      allowfullscreen
                      sandbox="allow-scripts allow-same-origin allow-presentation"
                      loading="lazy"
                      referrerpolicy="strict-origin-when-cross-origin"
                  ></iframe>
              </div>
          </div>

          <!-- Thinking block (themed card, collapsed by default, live sneak peek) -->
          <ThinkingBlock
            v-else-if="part.type === 'think'"
            :id="part.id"
            :content="parsedMarkdown(cleanThoughtContent(part.content))"
            :is-closed="part.isClosed"
            :is-open="isDetailOpen(part.id, false)"
            :elapsed-label="formatThinkingTime(thinkingTimers[part.id]?.elapsed)"
            :sneak-peek="getThoughtSneakPeek(part.content, !part.isClosed || isStreaming)"
            @toggle="handleToggleDetail(part.id, { target: { open: $event } })"
          />

          <!-- Image tool block -->
          <div v-else-if="part.type === 'image_tool'" class="my-4 card p-4" style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-main);">
             <div class="flex items-center justify-between mb-4">
                 <div class="flex items-center gap-2">
                     <div class="p-2 rounded-lg surface-2" style="background-color: var(--brand-bg-elevated); color: var(--brand-accent);">
                         <IconPencil v-if="part.mode === 'edit'" class="w-5 h-5" />
                         <IconPresentationChartBar v-else-if="part.mode === 'slides'" class="w-5 h-5" />
                         <IconMap v-else-if="part.mode === 'street_view'" class="w-5 h-5 text-amber-500" />
                         <IconPhoto v-else class="w-5 h-5" />
                     </div>
                     <div class="flex flex-col">
                        <span class="text-[10px] font-black uppercase tracking-widest block mb-1" style="color: var(--brand-text-dim);">
                            <template v-if="part.mode === 'edit'">Image Edit</template>
                            <template v-else-if="part.mode === 'slides'">Slide Deck</template>
                            <template v-else-if="part.mode === 'street_view'">Street View</template>
                            <template v-else>Image Generation</template>
                        </span>
                        <span class="text-sm font-bold" style="color: var(--brand-text-main);">AI Request Block</span>
                     </div>
                 </div>
                 <div class="flex items-center gap-1">
                    <button v-if="editingPromptIdx === index" @click="cancelEdit" class="btn-icon-sm" title="Cancel">
                        <IconRefresh class="w-4 h-4 transform rotate-45" style="color: var(--brand-danger, #ef4444);" />
                    </button>
                    <button @click="handleRegenerateClick(index, part)" class="btn btn-sm" :class="editingPromptIdx === index ? 'btn-primary' : 'btn-secondary'" title="Regenerate">
                        <IconCheckCircle v-if="editingPromptIdx === index" class="w-4 h-4 mr-1.5" />
                        <IconRefresh v-else class="w-4 h-4 mr-1.5" />
                        <span>{{ editingPromptIdx === index ? 'Submit' : 'Regenerate' }}</span>
                    </button>
                 </div>
             </div>
             <div v-if="activeTask" class="mb-4">
                <TaskProgressIndicator :task="activeTask" class="text-xs" />
             </div>
             <div v-if="editingPromptIdx === index" class="space-y-3 animate-in fade-in slide-in-from-top-2">
                <p class="text-[10px] font-bold uppercase tracking-wide" style="color: var(--brand-primary);">Customize Prompt:</p>
                <textarea 
                    v-model="editedPromptText" 
                    rows="4" 
                    class="input-field w-full text-sm font-medium h-32 resize-y" 
                    placeholder="Enter customized generation prompt..."
                    @keyup.esc="cancelEdit"
                    style="background-color: var(--brand-input-bg); color: var(--brand-text-main); border-color: var(--brand-input-border);"
                ></textarea>
                <p class="text-[10px] italic" style="color: var(--brand-text-dim);">This will generate a new variant using the updated prompt.</p>
             </div>
             <div v-else class="relative group/prompt p-2 rounded" style="background-color: var(--brand-bg-subtle); border: 1px dashed var(--brand-border-main);">
                 <div v-if="part.mode === 'street_view'" class="text-sm font-medium" style="color: var(--brand-text-main);">
                    Fetching view for: <span class="font-bold">{{ part.prompt }}</span>
                 </div>
                 <template v-else>
                    <div v-if="part.slides && part.slides.length > 0" class="mt-2 pl-4 border-l-2" style="border-color: var(--brand-accent);">
                        <div v-for="(slide, i) in part.slides" :key="i" class="text-xs mb-1" style="color: var(--brand-text-main);">
                            <span class="font-bold mr-1">{{ i + 1 }}.</span> {{ slide }}
                        </div>
                    </div>
                    <div v-else class="text-sm font-medium italic line-clamp-4 group-hover/prompt:line-clamp-none transition-all" style="color: var(--brand-text-main);">
                        "{{ part.prompt }}"
                    </div>
                 </template>
             </div>
          </div>

          <!-- Media generation block (speech / video / music) -->
          <div v-else-if="part.type === 'media_tool'" class="my-4 card p-4" style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-main);">
             <div class="flex items-center gap-3">
                 <div class="p-2 rounded-lg shrink-0" style="background-color: var(--brand-bg-elevated); color: var(--brand-accent);">
                     <IconScissors v-if="part.mode === 'edit'" class="w-5 h-5" />
                     <IconVideoCamera v-else-if="part.kind === 'video'" class="w-5 h-5" />
                     <IconMusicalNote v-else-if="part.kind === 'music'" class="w-5 h-5" />
                     <IconSpeakerWave v-else class="w-5 h-5" />
                 </div>
                 <div class="flex flex-col min-w-0">
                     <span class="text-[10px] font-black uppercase tracking-widest" style="color: var(--brand-text-dim);">
                         <template v-if="part.kind === 'speech'">{{ part.mode === 'edit' ? 'Speech Edit' : 'Speech Synthesis' }}</template>
                         <template v-else-if="part.kind === 'video'">{{ part.mode === 'edit' ? 'Video Edit' : 'Video Generation' }}</template>
                         <template v-else>{{ part.mode === 'edit' ? 'Music Edit' : 'Music Generation' }}</template>
                     </span>
                     <span class="text-sm font-bold truncate" style="color: var(--brand-text-main);">{{ part.fileName || 'Media Request' }}</span>
                 </div>
                 <span v-if="part.voice" class="ml-auto text-[10px] font-mono px-1.5 py-0.5 rounded shrink-0" style="background-color: var(--bg-hover); color: var(--brand-text-dim);">{{ part.voice }}</span>
             </div>
             <div v-if="part.prompt" class="mt-3 p-2 rounded text-sm font-medium italic" style="background-color: var(--brand-bg-subtle); border: 1px dashed var(--brand-border-main); color: var(--brand-text-main);">
                 {{ part.prompt }}
             </div>
          </div>

          <!-- Scheduler block -->
          <div v-else-if="part.type === 'scheduler'" class="my-4 p-4 rounded-xl border-2" style="background-color: var(--brand-bg-card); border-color: var(--brand-accent);">
             <div class="flex items-center gap-3">
                 <div class="p-2 rounded-lg" style="background-color: var(--brand-bg-elevated); color: var(--brand-accent);">
                     <IconClock class="w-6 h-6" />
                 </div>
                 <div class="flex flex-col">
                    <span class="text-[10px] font-black uppercase tracking-widest block mb-0.5" style="color: var(--brand-text-dim);">Scheduled Task</span>
                    <span class="text-sm font-bold" style="color: var(--brand-text-main);">{{ part.name }}</span>
                    <span class="text-xs italic mt-1" style="color: var(--brand-text-dim);">"{{ part.prompt }}"</span>
                 </div>
             </div>
          </div>

          <!-- Note block -->
          <details 
            v-else-if="part.type === 'note'" 
            class="note-block my-4 card overflow-hidden"
            :open="isDetailOpen(part.id, false)"
            @toggle="handleToggleDetail(part.id, $event)"
            style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-main);"
          >
            <div v-if="discussionsStore.liveArtefactBuffers[part.title] !== undefined" class="absolute top-0 right-0 p-1">
                <span class="flex h-2 w-2">
                    <span class="animate-ping absolute inline-flex h-full w-full rounded-full bg-amber-400 opacity-75"></span>
                    <span class="relative inline-flex rounded-full h-2 w-2" style="background-color: var(--brand-primary);"></span>
                </span>
            </div>
            <summary class="note-header flex items-center justify-between px-4 py-2.5 cursor-pointer select-none hover:bg-opacity-10 hover:bg-white" style="background-color: var(--brand-bg-elevated); border-bottom: 1px solid var(--brand-border-muted);">
              <div class="flex items-center gap-2.5">
                <IconChevronRight class="w-3 h-3 text-amber-500 transition-transform duration-200 summary-arrow" />
                <svg xmlns="http://www.w3.org/2000/svg" class="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2" style="color: var(--brand-warning, #eab308);">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/>
                </svg>
                <div class="flex flex-col leading-tight">
                  <span class="text-[9px] font-black uppercase tracking-widest" style="color: var(--brand-text-dim);">AI Note</span>
                  <span class="text-sm font-bold" style="color: var(--brand-text-main);">{{ part.title }}</span>
                </div>
              </div>
              <button
                @click.stop="saveNoteFromRenderer(part.title, part.content)"
                class="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold shadow-sm transition-colors"
                style="background-color: var(--brand-primary); color: var(--brand-text-on-primary);"
                title="Save this note"
              >
                <IconSave class="w-3.5 h-3.5" />
                Save Note
              </button>
            </summary>
            <div class="note-body px-5 py-4 border-t" style="border-color: var(--brand-border-muted); background-color: var(--brand-bg-card);">
              <div class="note-content max-w-none prose prose-sm" style="color: var(--brand-text-main);">
                <template v-for="(token, ti) in getTokens(liveArtefactBuffers[part.title] || part.content)" :key="`note-token-${ti}`">
                  <CodeBlock v-if="token.type === 'code'" :language="token.lang" :code="token.text" :message-id="messageId" />
                  <div v-else class="markdown-text" v-html="parsedMarkdown(token.raw)"></div>
                </template>
              </div>
            </div>
          </details>

          <!-- Skill block -->
          <details 
            v-else-if="part.type === 'skill'" 
            class="note-block my-4 card overflow-hidden"
            :open="isDetailOpen(part.id, false)"
            @toggle="handleToggleDetail(part.id, $event)"
            style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-main);"
          >
            <div v-if="discussionsStore.liveArtefactBuffers[part.title] !== undefined" class="absolute top-0 right-0 p-1">
                <span class="flex h-2 w-2">
                    <span class="animate-ping absolute inline-flex h-full w-full rounded-full bg-teal-400 opacity-75"></span>
                    <span class="relative inline-flex rounded-full h-2 w-2" style="background-color: var(--brand-primary);"></span>
                </span>
            </div>
            <summary class="note-header flex items-center justify-between px-4 py-2.5 cursor-pointer select-none hover:bg-opacity-10 hover:bg-white" style="background-color: var(--brand-bg-elevated); border-bottom: 1px solid var(--brand-border-muted);">
              <div class="flex items-center gap-2.5">
                <IconChevronRight class="w-3 h-3 text-teal-500 transition-transform duration-200 summary-arrow" />
                <IconSparkles class="w-4 h-4 shrink-0" style="color: var(--brand-accent);" />
                <div class="flex flex-col leading-tight">
                  <span class="text-[9px] font-black uppercase tracking-widest" style="color: var(--brand-text-dim);">AI Skill Proposal</span>
                  <span class="text-sm font-bold" style="color: var(--brand-text-main);">{{ part.title }}</span>
                </div>
              </div>
              <button
                @click.stop="saveSkillFromRenderer(part)"
                class="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold shadow-sm transition-colors"
                style="background-color: var(--brand-primary); color: var(--brand-text-on-primary);"
              >
                <IconSave class="w-3.5 h-3.5" />
                Validate Skill
              </button>
            </summary>
            <div class="note-body px-5 py-4 border-t" style="border-color: var(--brand-border-muted); background-color: var(--brand-bg-card);">
               <div v-if="part.description" class="text-xs italic mb-2" style="color: var(--brand-text-dim);">{{ part.description }}</div>
              <div class="note-content prose prose-sm max-w-none" style="color: var(--brand-text-main);">
                <template v-for="(token, ti) in getTokens(liveArtefactBuffers[part.title] || part.content)" :key="`skill-token-${ti}`">
                  <CodeBlock v-if="token.type === 'code'" :language="token.lang" :code="token.text" :message-id="messageId" />
                  <div v-else class="markdown-text" v-html="parsedMarkdown(token.raw)"></div>
                </template>
              </div>
            </div>
          </details>

          <!-- Annotation block -->
          <template v-else-if="part.type === 'annotate'">
            <div class="annotated-image-container relative my-4 group">
                <AuthenticatedImage v-if="lastUserImage" :src="lastUserImage" @load="onImageLoad($event, part.annotations)"/>
                <p v-else class="text-sm font-bold" style="color: var(--brand-danger, #ff5252);">Could not find a previous image to annotate.</p>
                <canvas class="absolute pointer-events-none"></canvas>
                <div class="absolute top-2 right-2 opacity-0 group-hover:opacity-100 transition-opacity flex gap-1.5">
                    <button @click="downloadAnnotatedImage(part.annotations, $event)" class="p-1.5 bg-black/50 text-white rounded-full hover:bg-black/80" title="Download Annotated Image">
                        <IconArrowDownTray class="w-4 h-4" />
                    </button>
                    <button 
                        v-if="lastUserImage" 
                        @click="transformImageToArtefact(lastUserImage, `annotated_${Date.now()}`)" 
                        :disabled="transformingAnnotateImage" 
                        class="p-1.5 bg-black/50 text-white rounded-full hover:bg-black/80 disabled:opacity-50 disabled:cursor-not-allowed" 
                        title="Transform into artefact"
                    >
                        <IconAnimateSpin v-if="transformingAnnotateImage" class="w-4 h-4 animate-spin" />
                        <IconPhoto v-else class="w-4 h-4" />
                    </button>
                </div>
            </div>
          </template>

          <!-- Unified Processing Component -->
          <ProcessingBlock 
               v-else-if="part.type === 'processing'"
               :p-type="part.pType"
               :title="part.title"
               :status-content="part.statusContent"
               :is-closed="part.isClosed"
               :status="part.status"
               :artefact-code="getLiveArtefactCode(part)"
               :artefact-lang="getLiveArtefactLang(part)"
               :artefact-streaming="getLiveArtefactStreaming(part)"
          />

          <!-- Active Tool Execution -->
          <div v-else-if="part.type === 'tool_call'" class="my-4 p-4 rounded-xl card flex items-start gap-3 animate-in fade-in" style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-main);">
              <div class="p-2 rounded-lg" style="background-color: var(--brand-bg-elevated); color: var(--brand-accent);">
                  <IconWrenchScrewdriver class="w-5 h-5" />
              </div>
              <div class="flex-1 min-w-0">
                  <span class="text-[9px] font-black uppercase tracking-widest block mb-1" style="color: var(--brand-text-dim);">Active Tool Execution</span>
                  <h5 class="text-sm font-bold" style="color: var(--brand-text-main);">{{ part.name }}</h5>
                  <div v-if="Object.keys(part.parameters).length > 0" class="mt-2">
                       <StepDetail :data="part.parameters" :level="1" />
                  </div>
              </div>
          </div>

          <!-- Deep Memory Retrieval -->
          <div v-else-if="part.type === 'mem_load'" class="my-4 p-4 rounded-xl card flex items-start gap-3 animate-in fade-in" style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-main);">
              <div class="p-2 rounded-lg" style="background-color: var(--brand-bg-elevated); color: var(--brand-accent);">
                  <IconThinking class="w-5 h-5 animate-pulse" />
              </div>
              <div class="flex-1 min-w-0">
                  <span class="text-[9px] font-black uppercase tracking-widest block mb-1" style="color: var(--brand-text-dim);">Deep Memory Retrieval</span>
                  <h5 class="text-xs font-mono font-bold" style="color: var(--brand-text-main);">Retrieving Fact ID: [{{ part.memoryId.substring(0, 8) }}...]</h5>
              </div>
          </div>

          <!-- Round Divider / Milestone Marker -->
          <div v-else-if="part.type === 'round'" class="round-separator my-6 not-prose select-none flex items-center gap-3">
              <div class="h-px grow" style="background-color: var(--brand-border-muted);"></div>
              <div class="flex items-center gap-2 px-3.5 py-2 rounded-full card border" style="background-color: var(--brand-bg-elevated); border-color: var(--brand-border-main);">
                  <span class="flex items-center justify-center w-4 h-4 rounded-full" style="background-color: var(--brand-bg-subtle); color: var(--brand-accent); font-size: 10px; font-weight: bold;">&#8226;</span>
                  <span class="text-xs font-black uppercase tracking-wider font-mono" style="color: var(--brand-text-main);">
                      {{ formatRoundTitle(part.roundId) }}
                  </span>
                  <span v-if="part.content" class="text-[11px] font-normal truncate max-w-[10rem]" style="color: var(--brand-text-dim);">
                      — {{ part.content }}
                  </span>
              </div>
              <div class="h-px grow" style="background-color: var(--brand-border-muted);"></div>
          </div>

          <!-- End-of-turn control tag tile (never leak raw <end/> / <done/> markup) -->
          <div v-else-if="part.type === 'end_tag'" class="end-tag-tile my-6 not-prose select-none flex items-center gap-3">
              <div class="h-px grow" style="background-color: var(--brand-border-muted);"></div>
              <div class="flex items-center gap-2 px-3.5 py-1.5 rounded-full card border" style="background-color: var(--brand-bg-elevated); border-color: var(--brand-border-main);">
                  <span class="flex items-center justify-center w-4 h-4 rounded-full" style="background-color: var(--brand-bg-subtle); color: var(--brand-success, #10b981); font-size: 10px; font-weight: bold;">&#10003;</span>
                  <span class="text-[11px] font-black uppercase tracking-wider font-mono" style="color: var(--brand-text-dim);">
                      {{ part.isClosing ? 'End of response' : 'End marker' }}
                  </span>
              </div>
              <div class="h-px grow" style="background-color: var(--brand-border-muted);"></div>
          </div>

          <!-- OWL Visualization -->
          <div v-else-if="part.type === 'owl'" class="my-6 rounded-lg overflow-hidden card" style="border: 2px solid var(--brand-accent); background-color: var(--brand-bg-card);">
              <div class="px-4 py-2 flex justify-between items-center text-[10px] font-black uppercase tracking-widest" style="background-color: var(--brand-accent); color: var(--brand-text-on-primary);">
                  <span>Semantic OWL / RDF</span>
                  <button @click="uiStore.copyToClipboard(part.content)" class="hover:text-indigo-200"><IconCopy class="w-4 h-4"/></button>
              </div>
              <div class="p-4 overflow-x-auto text-xs font-mono" style="color: var(--brand-text-main); background-color: var(--brand-bg-app);">
                  <pre>{{ part.content }}</pre>
              </div>
          </div>

          <!-- Interactive Form -->
          <template v-else-if="part.type === 'form_ready'">
               <div v-if="part.form" class="my-4">
                  <InteractiveForm 
                      :form="part.form" 
                      :discussion-id="effectiveDiscussionId"
                      :message-content="content"
                  />
               </div>
          </template>

          <!-- Dynamic Spreadsheet View -->
          <template v-else-if="part.type === 'data_grid_view'">
             <div class="my-6 card overflow-hidden h-96" style="border: 1px solid var(--brand-border-main);">
                <InteractiveDataGrid 
                    :discussionId="currentDiscussionId"
                    :title="part.title"
                    :version="part.version"
                    class="w-full h-full"
                />
             </div>
          </template>

          <!-- Inline Artefact Image Call: [!](image_uuid.png) -->
          <div v-else-if="part.type === 'artefact_inline_image'" class="my-4 artefact-inline-image-mount">
              <div class="rounded-2xl overflow-hidden shadow-lg group relative border" style="border-color: var(--brand-border-main); background-color: var(--brand-bg-card);">
                  <AuthenticatedImage
                      :src="`/api/discussions/${effectiveDiscussionId}/artefacts/${encodeURIComponent(part.src)}/download`"
                      class="w-full h-auto max-h-[600px] object-contain mx-auto cursor-pointer"
                      style="background-color: var(--brand-bg-app);"
                      @click="openInlineArtefactImage(part.src)"
                  />
                  <div class="absolute bottom-0 inset-x-0 p-3 bg-black/40 backdrop-blur-md opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-between">
                       <span class="text-[10px] font-black uppercase tracking-widest text-white truncate">{{ part.src }}</span>
                       <button @click.stop="openInlineArtefactImage(part.src)" class="p-1.5 bg-white/20 hover:bg-white/40 text-white rounded-full transition-all active:scale-90" title="Open in workspace">
                           <IconMaximize class="w-4 h-4" />
                       </button>
                  </div>
              </div>
          </div>

          <!-- Artefact Image Anchor -->
          <div v-else-if="part.type === 'artefact_image'" class="my-6 artefact-image-mount card border" style="border-color: var(--brand-border-main); background-color: var(--brand-bg-app);">
             <div class="rounded-2xl overflow-hidden shadow-lg group relative">
                  <AuthenticatedImage 
                      :src="`/api/discussions/${currentDiscussionId}/artefacts/${encodeURIComponent(part.title)}/images/${part.index}`" 
                      class="w-full h-auto max-h-[600px] object-contain mx-auto"
                      style="background-color: var(--brand-bg-main);"
                  />
                  <div class="absolute inset-0 bg-black/10 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center gap-3 z-10">
                      <button @click="deleteArtefactImage(part.title, part.index)" class="p-3 bg-red-600 hover:bg-red-700 text-white rounded-full shadow-lg transition-all active:scale-95 cursor-pointer" title="Delete this page/image">
                          <svg xmlns="http://www.w3.org/2000/svg" class="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" /></svg>
                      </button>
                  </div>
                  <div class="absolute bottom-0 inset-x-0 p-3 bg-black/40 backdrop-blur-md opacity-0 group-hover:opacity-100 transition-opacity">
                       <span class="text-[10px] font-black uppercase tracking-widest text-white">{{ part.title }} — Page {{ part.index + 1 }}</span>
                  </div>
             </div>
          </div>

          <!-- Building / Working Indicator -->
          <div v-else-if="part.type === 'building_indicator'" class="my-3 not-prose">
              <div class="flex items-center gap-3 px-4 py-3 rounded-xl border shadow-sm"
                   style="background-color: var(--brand-bg-elevated); border-color: var(--brand-border-muted);"
                   :class="part.isDone
                    ? 'border-emerald-500/50'
                    : ''"
                   :style="part.isDone ? { 'border-left': '4px solid var(--brand-primary)' } : ''"
              >
                  <span v-if="!part.isDone" class="inline-block w-4 h-4 rounded-full border-2 border-blue-400 border-t-transparent" style="animation: spin 1s linear infinite; background-color: var(--brand-primary);"></span>
                  <IconCheckCircle v-else class="w-4 h-4" style="color: #10b981; /* Emerald for success */" />
                  <div class="flex flex-col min-w-0">
                      <span class="text-[9px] font-black uppercase tracking-[0.15em]" style="color: var(--brand-text-dim);">
                          {{ part.isDone ? 'Completed' : 'Building' }}
                      </span>
                      <span class="text-sm font-bold truncate" style="color: var(--brand-text-main);">{{ part.label }}</span>
                      <span v-if="part.sub_content" class="text-xs italic truncate" style="color: var(--brand-text-dim);">{{ part.sub_content }}</span>
                      <span v-if="part.title" class="text-[10px] font-mono truncate" style="color: var(--brand-text-dim);">{{ part.title }}</span>
                  </div>
                  <span v-if="part.isDone" class="ml-auto text-[9px] font-black uppercase tracking-widest text-emerald-500 shrink-0">Done</span>
              </div>
          </div>

          <!-- Interactive Widget -->
          <div v-else-if="part.type === 'interactive_widget' && part.widget" 
               class="my-4 flex justify-center w-full group/widget-container" style="isolation: isolate; contain: paint;">
              <div class="w-full max-w-[min(100%,800px)] rounded-2xl card overflow-hidden shadow-lg transition-all duration-300 hover:shadow-xl" style="background-color: var(--brand-bg-card); border: 1px solid var(--brand-border-strong);">

                  <div class="px-4 py-2.5 border-b flex items-center justify-between" style="border-color: var(--brand-border-muted); background-color: var(--brand-bg-elevated);">
                      <div class="flex items-center gap-3 min-w-0">
                          <div class="p-1.5 rounded-lg" style="background-color: var(--brand-bg-card); color: var(--brand-accent);">
                              <IconAnimateSpin v-if="part.widget.is_loading" class="w-4 h-4 animate-spin" />
                              <IconCpuChip v-else class="w-4 h-4" />
                          </div>
                          <div class="flex flex-col min-w-0">
                              <span class="text-[9px] font-black uppercase tracking-widest" style="color: var(--brand-text-dim);">Sandbox Preview</span>
                              <h4 class="text-xs font-bold truncate" style="color: var(--brand-text-main);">{{ part.widget.title || 'Interactive Component' }}</h4>
                          </div>
                      </div>

                      <div v-if="!part.widget.is_loading" class="flex items-center gap-1">
                          <button 
                            @click="openWidgetFullscreen(part.widget)"
                            class="p-1.5 rounded-lg hover:bg-blue-500 hover:text-white transition-all cursor-pointer"
                            style="color: var(--brand-text-main);"
                            title="Full Screen View"
                          >
                              <IconMaximize class="w-3.5 h-3.5" />
                          </button>
                          <button 
                            @click="openWidgetInNewTab(part.widget)"
                            class="p-1.5 rounded-lg hover:bg-gray-200 dark:hover:bg-gray-700 transition-all cursor-pointer"
                            style="color: var(--brand-text-main);"
                            title="Open in New Tab"
                          >
                              <IconGlobeAlt class="w-3.5 h-3.5" />
                          </button>
                      </div>
                  </div>

                  <div class="relative w-full transition-all overflow-hidden flex justify-center items-center min-h-[100px]" style="background-color: var(--brand-bg-card);">
                       <iframe 
                        v-if="getWidgetContent(part.widget)"
                        :data-part-id="part.id"
                        :key="`${part.id}-${isStreaming ? 'live' : 'stable'}`"
                        :srcdoc="wrapInIsolatedShell(getWidgetContent(part.widget), part.id)" 
                        class="w-full max-w-full border-none pointer-events-auto transition-all duration-300" 
                        style="height: 400px; display: block;"
                        sandbox="allow-scripts allow-forms allow-modals" 
                        referrerpolicy="no-referrer"
                      ></iframe>
                      
                      <div v-else class="absolute inset-0 flex flex-col items-center justify-center" style="background-color: var(--brand-bg-app);">
                         <IconAnimateSpin class="w-8 h-8 animate-spin opacity-30" style="color: var(--brand-accent);" />
                         <p class="text-[10px] font-black uppercase tracking-widest" style="color: var(--brand-text-dim);">Awaiting source data...</p>
                      </div>
                  </div>

                  <div class="px-4 py-2 flex items-center justify-between border-t" style="border-color: var(--brand-border-muted); background-color: var(--brand-bg-elevated);">
                       <div class="flex items-center gap-2">
                          <div class="w-1.5 h-1.5 rounded-full" :class="part.widget.is_loading ? 'bg-gray-400' : 'bg-green-500 animate-pulse'" style="background-color: var(--brand-primary);"></div>
                          <span class="text-[9px] font-bold uppercase tracking-tighter" style="color: var(--brand-text-dim);">{{ part.widget.is_loading ? 'Preparing Environment' : 'Sandbox Ready' }}</span>
                       </div>
                       <button v-if="!part.widget.is_loading" @click="openWidgetFullscreen(part.widget)" class="text-[9px] font-black uppercase tracking-widest hover:underline" style="color: var(--brand-accent);">
                           Launch Visualizer &rarr;
                       </button>
                  </div>
              </div>
          </div>

        </template>

        <!-- Live Active Event Indicator -->
        <div v-if="isStreaming && $attrs.message?.lastEvent" class="mt-4 animate-in fade-in slide-in-from-bottom-1">
             <div class="flex items-center gap-3 p-3 rounded-xl border card" style="background-color: var(--brand-bg-card); border-color: var(--brand-accent);">
                  <div class="relative shrink-0">
                      <IconAnimateSpin class="w-5 h-5 animate-spin" style="color: var(--brand-accent);" />
                      <div class="absolute inset-0 flex items-center justify-center">
                          <component :is="getEventIcon($attrs.message.lastEvent.type)" class="w-2.5 h-2.5" style="color: var(--brand-primary);" />
                      </div>
                  </div>
                  <div class="flex flex-col min-w-0">
                      <span class="text-[9px] font-black uppercase tracking-widest leading-none mb-1" style="color: var(--brand-primary);">Active Step</span>
                      <span class="text-xs font-bold truncate" style="color: var(--brand-text-main);">
                          {{ $attrs.message.lastEvent.content?.name || $attrs.message.lastEvent.content || 'Thinking...' }}
                      </span>
                  </div>
             </div>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
/* Ensure smooth font transitions and consistent theme inheritance */
.message-prose {
    font-family: inherit;
    line-height: 1.6;
}

/* Code Block Skeleton Fix (used when markdownParser replaces fences) */
.markdown-text :deep(.code-block-skeleton) {
    transition: background-color 0.2s ease;
}
</style>
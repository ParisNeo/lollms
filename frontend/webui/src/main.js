
import { createApp } from 'vue';
import { createPinia, setActivePinia } from 'pinia';
import App from './App.vue';
import router from './router';
import { downloadBlob } from './services/api';
import './assets/css/main.css';

// KaTeX ships with the app (npm dependency) instead of a public CDN. The
// auto-render plugin is attached to `window.renderMathInElement` because
// MessageContentRenderer calls that global after each markdown render.
import 'katex/dist/katex.min.css';
import renderMathInElement from 'katex/contrib/auto-render';
window.renderMathInElement = renderMathInElement;

// Explicitly import all vibes to ensure they are bundled and not tree-shaken
import '@/assets/css/vibes/glass.css';
import '@/assets/css/vibes/skeuo.css';
import '@/assets/css/vibes/paper.css';
import '@/assets/css/vibes/flat.css';
import '@/assets/css/vibes/indigo.css';
import '@/assets/css/vibes/midnight.css';
import '@/assets/css/vibes/cyberpunk.css';
import '@/assets/css/vibes/forest.css';
import '@/assets/css/vibes/ocean.css';
import '@/assets/css/vibes/sunset.css';
import '@/assets/css/vibes/lavender.css';
import '@/assets/css/vibes/monochrome.css';

// Import and register Chart.js components
import {
  Chart as ChartJS,
  Title,
  Tooltip,
  Legend,
  BarElement,
  CategoryScale,
  LinearScale,
  LineElement,
  PointElement,
  ArcElement
} from 'chart.js';

ChartJS.register(
  Title,
  Tooltip,
  Legend,
  BarElement,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  ArcElement
);

const app = createApp(App);

const pinia = createPinia();
// Activate the Pinia instance globally before install/mount so store factories
// reached from module scope, router guards or async/lazy components always
// resolve a live active pinia.
setActivePinia(pinia);
app.use(pinia);
app.use(router);

/**
 * Global download delegator.
 *
 * Many places in the app render artefact download links as plain
 * <a href="/api/discussions/{id}/artefacts/{title}/download">. A raw anchor
 * navigation does NOT carry the JWT Authorization header, so the backend
 * answers 401 {"detail":"Not authenticated"} - the exact failure users see
 * when clicking a generated memo/download.
 *
 * This single delegated listener intercepts those clicks, prevents the raw
 * navigation, and routes the request through the authenticated downloadBlob
 * helper (which attaches the Bearer token and triggers a proper blob save).
 * Because it is delegated at the document level, it transparently covers every
 * artefact link - markdown-rendered, memo cards, chat bubbles, etc. - without
 * requiring each component to migrate to a click handler.
 */
document.addEventListener('click', (event) => {
  const anchor = event.target.closest('a[href]');
  if (!anchor) return;

  const href = anchor.getAttribute('href') || '';
  // Only intercept artefact download endpoints (relative or same-origin).
  if (!href.includes('/artefacts/') || !href.includes('/download')) return;

  // Let users force-download via modifiers (e.g. right-click / ctrl-click).
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;

  event.preventDefault();

  const url = new URL(href, window.location.origin);
  const path = url.pathname + url.search;
  const filename = anchor.getAttribute('download')
    || decodeURIComponent(path.split('/').slice(-2, -1)[0] || 'download');

  downloadBlob(path, filename).catch((err) => {
    console.error('[download] authenticated fetch failed:', err);
  });
});


app.mount('#app');

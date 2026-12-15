
// frontend/webui/src/stores/music.js
// Music Studio store — discussion-backed projects (kind: 'music') + editor bridge.
// Backend contract (backend/routers/music_studio.py):
//   GET  /api/music-studio/bindings            -> {bindings:[{name,...}], default}
//   GET  /api/music-studio/presets             -> {binding, presets:{name:cfg}}
//   GET  /api/music-studio/projects            -> {projects:[...]}
//   POST /api/music-studio/projects            -> project
//   GET  /api/music-studio/projects/{id}       -> project {id, settings, discussion_id, ...}
//   PUT  /api/music-studio/projects/{id}       -> project
//   DEL  /api/music-studio/projects/{id}
//   GET  /api/music-studio/projects/{id}/tracks/{filename}
//   DEL  /api/music-studio/projects/{id}/tracks/{filename}
//   POST /api/music-studio/projects/{id}/generate        -> {track, settings}
//   POST /api/music-studio/projects/{id}/generate-video  -> {track, settings}
//
// The workspace view (MusicStudioView.vue) edits a FLAT set of song fields
// (prompt, lyrics, duration, instrumental...). Those refs are mirrored to the
// active project's `settings` so the editor survives reloads while the project
// remains the single source of truth on the server.
import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';

const BASE = '/api/music-studio';

function _notify(message, type = 'info') {
  try {
    const ui = useUiStore();
    if (ui && typeof ui.notify === 'function') ui.notify(message, type);
    else if (ui && typeof ui.addToast === 'function') ui.addToast(message, type);
  } catch (_) { /* store not ready */ }
}

function _extractError(e) {
  return e?.response?.data?.detail || e?.message || 'Unexpected error';
}

// Song-editing fields the workspace binds to. Mirrored into project.settings.
const EDITOR_FIELDS = [
  'prompt', 'lyrics', 'duration', 'instrumental', 'negative_prompt',
  'model_name', 'binding_name', 'preset', 'title', 'genre', 'mode',
];

export const useMusicStore = defineStore('music', () => {
  // ----- projects (discussion-backed) -----
  const projects = ref([]);
  const activeProject = ref(null);
  const bindings = ref([]);
  const presets = ref([]);
  const defaultBinding = ref('');
  const defaultModel = ref('');
  const loading = ref(false);
  const generating = ref(false);
  const error = ref('');

  // ----- playback -----
  const currentTrack = ref(null);
  const isPlaying = ref(false);

  // ----- flat editor state (mirrors activeProject.settings) -----
  const prompt = ref('');
  const lyrics = ref('');
  const duration = ref(30);
  const instrumental = ref(false);
  const negativePrompt = ref('');
  const modelName = ref('');
  const bindingName = ref('');
  const preset = ref('stable_audio_open');
  const title = ref('');
  const genre = ref('');
  const mode = ref('song'); // 'song' | 'music' | 'lyrics-only'

  const tracks = computed(() => activeProject.value?.settings?.tracks || []);
  const hasProjects = computed(() => projects.value.length > 0);
  const activeProjectId = computed(() => activeProject.value?.id || null);
  const discussionId = computed(() =>
    activeProject.value?.discussion_id || activeProject.value?.id || null
  );
  const activeBindingName = computed(
    () => bindingName.value || activeProject.value?.settings?.binding_name || defaultBinding.value || ''
  );
  const canGenerateVideo = computed(() => {
    const b = bindings.value.find((x) => (x.name || x) === activeBindingName.value);
    if (!b || typeof b === 'string') return false;
    return !!(b.generate_video === true || b.capabilities?.video);
  });

  // Keep the flat editor refs in sync with the active project's settings.
  function _hydrateEditorFromProject(project) {
    const s = project?.settings || {};
    prompt.value = s.prompt ?? prompt.value ?? '';
    lyrics.value = s.lyrics ?? lyrics.value ?? '';
    duration.value = Number(s.duration ?? duration.value ?? 30);
    instrumental.value = !!s.instrumental;
    negativePrompt.value = s.negative_prompt ?? '';
    modelName.value = s.model_name ?? defaultModel.value ?? '';
    bindingName.value = s.binding_name ?? defaultBinding.value ?? '';
    preset.value = s.preset ?? preset.value ?? 'stable_audio_open';
    title.value = s.title ?? project?.title ?? '';
    genre.value = s.genre ?? '';
    mode.value = s.mode ?? 'song';
  }

  // Collect the flat editor refs into a settings patch.
  function _editorSettingsPatch() {
    return {
      prompt: prompt.value,
      lyrics: lyrics.value,
      duration: duration.value,
      instrumental: instrumental.value,
      negative_prompt: negativePrompt.value,
      model_name: modelName.value,
      binding_name: bindingName.value,
      preset: preset.value,
      title: title.value,
      genre: genre.value,
      mode: mode.value,
    };
  }

  // ----- bindings & presets -----
  async function fetchBindings() {
    try {
      const { data } = await apiClient.get(`${BASE}/bindings`);
      bindings.value = data?.bindings || [];
      defaultBinding.value = data?.default || data?.default_binding || '';
      defaultModel.value = data?.default_model || '';
      if (!bindingName.value) bindingName.value = defaultBinding.value;
      if (!modelName.value) modelName.value = defaultModel.value;
    } catch (e) {
      error.value = _extractError(e);
    }
  }

  async function fetchPresets() {
    try {
      const { data } = await apiClient.get(`${BASE}/presets`);
      const raw = data?.presets;
      // Backend may return a dict (name -> cfg) or a list.
      if (Array.isArray(raw)) {
        presets.value = raw;
      } else if (raw && typeof raw === 'object') {
        presets.value = Object.entries(raw).map(([name, cfg]) => ({
          name,
          ...(cfg && typeof cfg === 'object' ? cfg : { label: String(cfg) }),
        }));
      } else {
        presets.value = [];
      }
    } catch (e) {
      error.value = _extractError(e);
    }
  }

  // ----- projects CRUD -----
  async function fetchProjects() {
    loading.value = true;
    error.value = '';
    try {
      const { data } = await apiClient.get(`${BASE}/projects`);
      projects.value = data?.projects || [];
    } catch (e) {
      error.value = _extractError(e);
      _notify(error.value, 'error');
    } finally {
      loading.value = false;
    }
  }

  async function createProject(payload = {}) {
    error.value = '';
    try {
      const { data } = await apiClient.post(`${BASE}/projects`, {
        title: payload.title || title.value || 'New Song',
        description: payload.description || '',
        genre: payload.genre || genre.value || '',
        preset: payload.preset || preset.value || 'stable_audio_open',
      });
      projects.value = [data, ...projects.value];
      activeProject.value = data;
      _hydrateEditorFromProject(data);
      return data;
    } catch (e) {
      error.value = _extractError(e);
      _notify(error.value, 'error');
      return null;
    }
  }

  async function openProject(projectId) {
    error.value = '';
    try {
      const { data } = await apiClient.get(`${BASE}/projects/${projectId}`);
      activeProject.value = data;
      _hydrateEditorFromProject(data);
      return data;
    } catch (e) {
      error.value = _extractError(e);
      _notify(error.value, 'error');
      return null;
    }
  }

  async function updateProject(projectId, patch) {
    if (!projectId) return null;
    try {
      const { data } = await apiClient.put(`${BASE}/projects/${projectId}`, patch);
      activeProject.value = data;
      const idx = projects.value.findIndex((p) => p.id === projectId);
      if (idx >= 0) projects.value[idx] = { ...projects.value[idx], ...data };
      return data;
    } catch (e) {
      error.value = _extractError(e);
      _notify(error.value, 'error');
      return null;
    }
  }

  function patchActiveSettings(patch) {
    if (!activeProject.value) return;
    const next = { ...(activeProject.value.settings || {}), ...patch };
    activeProject.value = { ...activeProject.value, settings: next };
  }

  async function saveSettings(patch) {
    const id = activeProject.value?.id;
    if (!id) return null;
    patchActiveSettings(patch);
    return updateProject(id, patch);
  }

  // Persist the flat editor fields into the active project.
  async function saveEditorSettings() {
    return saveSettings(_editorSettingsPatch());
  }

  async function deleteProject(projectId) {
    try {
      await apiClient.delete(`${BASE}/projects/${projectId}`);
      projects.value = projects.value.filter((p) => p.id !== projectId);
      if (activeProject.value?.id === projectId) activeProject.value = null;
      return true;
    } catch (e) {
      error.value = _extractError(e);
      _notify(error.value, 'error');
      return false;
    }
  }

  // ----- generation -----
  async function generate(body) {
    const id = activeProject.value?.id;
    if (!id) {
      _notify('Open a project first', 'warning');
      return null;
    }
    generating.value = true;
    error.value = '';
    try {
      const { data } = await apiClient.post(`${BASE}/projects/${id}/generate`, body);
      if (data?.settings) {
        activeProject.value = {
          ...activeProject.value,
          settings: { ...activeProject.value.settings, ...data.settings },
        };
      }
      return data;
    } catch (e) {
      error.value = _extractError(e);
      _notify(error.value, 'error');
      return null;
    } finally {
      generating.value = false;
    }
  }

  // Build the generate body from the flat editor and dispatch it.
  async function generateSong() {
    const body = {
      mode: mode.value,
      prompt: prompt.value,
      lyrics: lyrics.value,
      duration: Number(duration.value) || 30,
      instrumental: !!instrumental.value,
      negative_prompt: negativePrompt.value,
      binding_name: bindingName.value,
      model_name: modelName.value,
      preset: preset.value,
    };
    return generate(body);
  }

  async function generateVideo(body = {}) {
    const id = activeProject.value?.id;
    if (!id) return null;
    generating.value = true;
    error.value = '';
    try {
      const { data } = await apiClient.post(`${BASE}/projects/${id}/generate-video`, body);
      if (data?.settings) {
        activeProject.value = {
          ...activeProject.value,
          settings: { ...activeProject.value.settings, ...data.settings },
        };
      }
      return data;
    } catch (e) {
      error.value = _extractError(e);
      _notify(error.value, 'error');
      return null;
    } finally {
      generating.value = false;
    }
  }

  async function fetchTracks() {
    const projectId = activeProject.value?.id;
    if (!projectId) return [];
    await openProject(projectId);
    return tracks.value;
  }

  async function deleteTrack(filenameOrId) {
    const id = activeProject.value?.id;
    const target = typeof filenameOrId === 'object'
      ? (filenameOrId?.filename || filenameOrId?.name)
      : filenameOrId;
    if (!id || !target) return false;
    try {
      await apiClient.delete(`${BASE}/projects/${id}/tracks/${encodeURIComponent(target)}`);
      const next = tracks.value.filter((t) => (t.filename || t.name) !== target);
      patchActiveSettings({ tracks: next });
      if (currentTrack.value && (currentTrack.value.filename || currentTrack.value.name) === target) {
        currentTrack.value = null;
        isPlaying.value = false;
      }
      return true;
    } catch (e) {
      error.value = _extractError(e);
      _notify(error.value, 'error');
      return false;
    }
  }

  function trackUrl(track) {
    const id = activeProject.value?.id;
    if (!id || !track) return '';
    const name = track.filename || track.name;
    if (!name) return '';
    return `/api/music-studio/projects/${id}/tracks/${encodeURIComponent(name)}`;
  }

  function selectTrack(track) {
    currentTrack.value = track;
  }

  // ----- AI helpers (lyrics/prompt expansion) -----
  // These call the platform's text-completion endpoint. They work on the flat
  // editor refs so the workspace can offer one-click lyric/prompt drafting.
  async function writeLyricsWithAi(customDesc = null) {
    const description = customDesc || prompt.value || genre.value || title.value;
    if (!description) {
      _notify('Describe the song first', 'warning');
      return '';
    }
    try {
      const { data } = await apiClient.post('/api/chat/generate-lyrics', {
        description,
        genre: genre.value,
        duration: duration.value,
      });
      const text = data?.lyrics || data?.text || data?.content || '';
      if (text) lyrics.value = text;
      return text;
    } catch (e) {
      // Fallback endpoint for generic completion.
      try {
        const { data } = await apiClient.post('/api/chat/completion', {
          prompt: `Write original song lyrics about: ${description}`,
        });
        const text = data?.text || data?.content || '';
        if (text) lyrics.value = text;
        return text;
      } catch (e2) {
        error.value = _extractError(e2);
        _notify(error.value, 'error');
        return '';
      }
    }
  }

  async function writePromptWithAi(customDesc = null) {
    const seed = customDesc || genre.value || title.value || prompt.value;
    if (!seed) {
      _notify('Add a genre or title first', 'warning');
      return '';
    }
    try {
      const { data } = await apiClient.post('/api/chat/completion', {
        prompt: `Write a concise, vivid text-to-music generation prompt (instruments, mood, tempo, production) for: ${seed}`,
      });
      const text = data?.text || data?.content || '';
      if (text) prompt.value = text;
      return text;
    } catch (e) {
      error.value = _extractError(e);
      _notify(error.value, 'error');
      return '';
    }
  }

  function init() {
    return Promise.all([fetchBindings(), fetchPresets(), fetchProjects()]);
  }

  return {
    // state
    projects, activeProject, bindings, presets, defaultBinding, defaultModel,
    loading, generating, error, currentTrack, isPlaying,
    // flat editor state
    prompt, lyrics, duration, instrumental, negativePrompt, modelName,
    bindingName, preset, title, genre, mode,
    // getters
    tracks, hasProjects, activeProjectId, discussionId,
    canGenerateVideo, activeBindingName,
    // actions
    init, fetchBindings, fetchPresets, fetchProjects, createProject, openProject,
    updateProject, saveSettings, saveEditorSettings, patchActiveSettings,
    deleteProject, generate, generateSong, generateVideo, fetchTracks,
    deleteTrack, trackUrl, selectTrack, writeLyricsWithAi, writePromptWithAi,
  };
});

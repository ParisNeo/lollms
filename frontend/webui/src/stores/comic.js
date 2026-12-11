
import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';
import { useImageStore } from './images';

/**
 * Comic Book Studio state — PROJECT BASED.
 *
 * Each comic book is a LollmsDiscussion tagged `comic_project_kind` (see
 * backend/routers/comic_studio.py). The project carries its own workspace:
 *   - book meta + story pages  -> discussion metadata (comic_project_settings)
 *   - characters (built bit by bit, each with reference-image ids)
 *     -> discusstion artefact `comic_characters.json`
 *
 * Page pixels are generated through the image-studio edit endpoint using the
 * recipe: blank white page + character reference images + composed prompt.
 */
export const useComicStore = defineStore('comic', () => {
    const uiStore = useUiStore();
    const imageStore = useImageStore();

    // ── Project list ──
    const projects = ref([]);
    const isLoadingProjects = ref(false);
    const activeProjectId = ref(null);

    // ── Active project content ──
    // Project-wide comic-craft defaults. These steer the composer so pages come
    // out as laid-out COMIC PAGES (panels + balloons + lettering) rather than
    // flat single illustrations. Persisted with the project settings.
    const DEFAULT_COMIC_STYLE = {
        layout: 'auto',          // panel-layout preset key
        panels: 0,               // 0 = let the layout preset decide
        gutters: '',             // empty = default clean gutters
        balloons: 'classic',     // speech-balloon style family
        lettering: '',           // empty = default hand-lettered comic font
        lineWeight: '',          // empty = default inked line art
        colorMode: 'full color',
        extra: '',               // free-text fine-tuning notes
    };

    const book = ref({
        title: '',
        logline: '',
        style: 'comic',
        tone: '',
        pageSize: '1024x1024',
        comicStyle: { ...DEFAULT_COMIC_STYLE },
    });
    // Full screenplay-style script — the canonical authoring artefact. Stored on
    // the server as a markdown artefact in the project's discussion workspace.
    const script = ref('');
    const isWritingScript = ref(false);
    const isSplittingScript = ref(false);
    const characters = ref([]);
    const pages = ref([]);
    const isGeneratingStory = ref(false);
    const isLoadingProject = ref(false);

    let saveTimer = null;

    const enabledCharacters = computed(() => characters.value.filter(c => c.enabled));

    function _uid() {
        return Math.random().toString(36).slice(2, 10);
    }
    function _notify(msg, type = 'info', ttl) {
        uiStore.addNotification(msg, type, ttl);
    }

    // ── Project CRUD ──
    async function fetchProjects() {
        isLoadingProjects.value = true;
        try {
            const { data } = await apiClient.get('/api/comic-studio/projects');
            projects.value = Array.isArray(data) ? data : [];
            return projects.value;
        } catch (e) {
            console.error('Failed to fetch comic projects:', e);
            projects.value = [];
            return [];
        } finally {
            isLoadingProjects.value = false;
        }
    }

    async function createProject(title) {
        const formData = new FormData();
        formData.append('title', (title || 'Comic Book').trim() || 'Comic Book');
        try {
            const { data } = await apiClient.post('/api/comic-studio/projects', formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            projects.value.unshift(data);
            return data;
        } catch (e) {
            const msg = e?.response?.data?.detail || 'Failed to create comic project.';
            _notify(msg, 'error');
            throw e;
        }
    }

    async function deleteProject(projectId) {
        try {
            await apiClient.delete(`/api/comic-studio/projects/${projectId}`);
            projects.value = projects.value.filter(p => p.id !== projectId);
            if (activeProjectId.value === projectId) {
                activeProjectId.value = null;
                _resetContent();
            }
            _notify('Comic project deleted.', 'success');
        } catch (e) {
            const msg = e?.response?.data?.detail || 'Failed to delete comic project.';
            _notify(msg, 'error');
            throw e;
        }
    }

    function _resetContent() {
        book.value = { title: '', logline: '', style: 'comic', tone: '', pageSize: '1024x1024', comicStyle: { ...DEFAULT_COMIC_STYLE } };
        script.value = '';
        characters.value = [];
        pages.value = [];
    }

    // ── Load a project bundle ──
    async function loadProject(projectId) {
        if (!projectId) return;
        activeProjectId.value = projectId;
        isLoadingProject.value = true;
        try {
            const { data } = await apiClient.get(`/api/comic-studio/projects/${projectId}`);
            const settings = data.settings || {};
            book.value = {
                title: data.title || settings.title || '',
                logline: settings.logline || '',
                style: settings.style || 'comic',
                tone: settings.tone || '',
                pageSize: settings.pageSize || '1024x1024',
                comicStyle: { ...DEFAULT_COMIC_STYLE, ...(settings.comicStyle || {}) },
            };
            characters.value = Array.isArray(data.characters) ? data.characters.map(_normalizeCharacter) : [];
            pages.value = Array.isArray(settings.pages) ? settings.pages.map(_normalizePage) : [];
            script.value = typeof data.script === 'string' ? data.script : '';
        } catch (e) {
            console.warn('Could not load comic project:', e);
            _notify('Could not load the comic project.', 'error');
        } finally {
            isLoadingProject.value = false;
        }
    }

    function _normalizeCharacter(c) {
        return {
            id: c.id || _uid(),
            name: c.name || '',
            description: c.description || '',
            refImageIds: Array.isArray(c.ref_image_ids) ? c.ref_image_ids : (c.refImageIds || []),
            enabled: c.enabled !== false,
            sourceCharacterId: c.source_character_id || c.sourceCharacterId || null,
            assets: (c.assets && typeof c.assets === 'object') ? c.assets : {},
        };
    }

    function _normalizePage(p) {
        return {
            id: p.id || _uid(),
            title: p.title || 'Page',
            caption: p.caption || '',
            dialogue: Array.isArray(p.dialogue) ? p.dialogue : [],
            visualPrompt: p.visualPrompt || p.visual_prompt || '',
            characterIds: Array.isArray(p.characterIds) ? p.characterIds : [],
            // Optional per-page reference override: { characterId: imageId }.
            // When set, the composer uses this exact image instead of auto-pick.
            characterRefs: (p.characterRefs && typeof p.characterRefs === 'object') ? p.characterRefs : {},
            // Cover pages are pulled to the front of the built book and are
            // not counted as story pages.
            isCover: p.isCover === true,
            imageId: p.imageId || null,
            status: 'idle',
        };
    }

    // ── Persistence ──
    function scheduleSave() {
        if (!activeProjectId.value) return;
        if (saveTimer) clearTimeout(saveTimer);
        saveTimer = setTimeout(() => { saveTimer = null; persistState(); }, 800);
    }

    async function persistState() {
        if (!activeProjectId.value) return;
        try {
            await apiClient.put(`/api/comic-studio/projects/${activeProjectId.value}/state`, {
                title: book.value.title,
                settings: {
                    logline: book.value.logline,
                    style: book.value.style,
                    tone: book.value.tone,
                    pageSize: book.value.pageSize,
                    comicStyle: book.value.comicStyle,
                    pages: pages.value.map(p => ({
                        id: p.id,
                        title: p.title,
                        caption: p.caption,
                        dialogue: p.dialogue,
                        visualPrompt: p.visualPrompt,
                        characterIds: p.characterIds,
                        characterRefs: p.characterRefs || {},
                        isCover: p.isCover === true,
                        imageId: p.imageId,
                    })),
                },
            });
        } catch (e) {
            console.warn('Could not persist comic project state:', e);
        }
    }

    async function persistCharacters() {
        if (!activeProjectId.value) return;
        try {
            await apiClient.put(`/api/comic-studio/projects/${activeProjectId.value}/characters`,
                characters.value.map(c => ({
                    name: c.name,
                    description: c.description,
                    ref_image_ids: c.refImageIds,
                    enabled: c.enabled,
                    source_character_id: c.sourceCharacterId || null,
                    assets: c.assets || {},
                }))
            );
        } catch (e) {
            console.warn('Could not persist characters:', e);
        }
    }

    // ── Characters (built bit by bit; each change persists to the artefact) ──
    function addCharacter(data = {}) {
        characters.value.push({
            id: _uid(),
            name: data.name || 'New Character',
            description: data.description || '',
            refImageIds: data.refImageIds || [],
            enabled: true,
        });
        persistCharacters();
    }

    function removeCharacter(id) {
        characters.value = characters.value.filter(c => c.id !== id);
        for (const page of pages.value) {
            page.characterIds = page.characterIds.filter(cid => cid !== id);
        }
        persistCharacters();
        scheduleSave();
    }

    function toggleCharacterEnabled(id) {
        const c = characters.value.find(x => x.id === id);
        if (c) { c.enabled = !c.enabled; persistCharacters(); }
    }

    function toggleRefImage(characterId, imageId) {
        const c = characters.value.find(x => x.id === characterId);
        if (!c) return;
        const idx = c.refImageIds.indexOf(imageId);
        if (idx === -1) c.refImageIds.push(imageId);
        else c.refImageIds.splice(idx, 1);
        persistCharacters();
    }

    // Import characters from Character Studio folders. The backend refreshes
    // existing imports (matched by source_character_id) with the latest slot
    // assets, so re-importing after editing a character keeps the comic in sync.
    async function importCharacters(characterIds) {
        if (!activeProjectId.value) {
            _notify('Select a comic project first.', 'warning');
            return [];
        }
        if (!characterIds || characterIds.length === 0) return [];
        try {
            const { data } = await apiClient.post(
                `/api/comic-studio/projects/${activeProjectId.value}/characters/import`,
                { characters: characterIds.map(id => ({ character_id: id })) }
            );
            characters.value = Array.isArray(data.characters) ? data.characters.map(_normalizeCharacter) : [];
            _notify(`Imported ${characterIds.length} character(s).`, 'success');
            return data.imported || [];
        } catch (e) {
            const detail = e?.response?.data?.detail || 'Failed to import characters.';
            _notify(detail, 'error');
            return [];
        }
    }

    // LLM-write / enhance a character's visual description. Story context (the
    // current script) grounds it so invented characters fit the narrative.
    async function generateCharacterDescription({ name = '', description = '', style = '', storyContext = '', instruction = '' } = {}) {
        try {
            const { data } = await apiClient.post('/api/comic-studio/character-description', {
                name,
                description,
                style: style || book.value.style,
                story_context: storyContext || (script.value || '').slice(0, 2000),
                instruction,
            });
            return (data?.description || '').trim();
        } catch (e) {
            const detail = e?.response?.data?.detail || 'Description generation failed.';
            _notify(detail, 'error');
            return '';
        }
    }

    // ── Pages ──
    function addPage(data = {}) {
        pages.value.push(_normalizePage({ ...data, id: _uid() }));
        scheduleSave();
    }

    function removePage(id) {
        pages.value = pages.value.filter(p => p.id !== id);
        scheduleSave();
    }

    function movePage(id, dir) {
        const idx = pages.value.findIndex(p => p.id === id);
        if (idx === -1) return;
        const target = idx + dir;
        if (target < 0 || target >= pages.value.length) return;
        const [item] = pages.value.splice(idx, 1);
        pages.value.splice(target, 0, item);
        scheduleSave();
    }

    function togglePageCharacter(page, cid) {
        const idx = page.characterIds.indexOf(cid);
        if (idx === -1) page.characterIds.push(cid);
        else page.characterIds.splice(idx, 1);
        scheduleSave();
    }

    // ── Story generation ──
    async function generateStory(premise, pageCount, language) {
        if (!premise || !premise.trim()) {
            _notify('Write a story idea first.', 'warning');
            return;
        }
        isGeneratingStory.value = true;
        try {
            const { data } = await apiClient.post('/api/comic-studio/generate-story', {
                premise: premise.trim(),
                page_count: pageCount,
                style: book.value.style,
                tone: book.value.tone,
                language: language || 'en',
                characters: enabledCharacters.value.map(c => ({ name: c.name, description: c.description })),
            });
            applyStory(data);
            _notify(`Story generated: ${data.pages.length} page(s).`, 'success');
        } catch (e) {
            const detail = e?.response?.data?.detail || 'Story generation failed.';
            _notify(detail, 'error');
        } finally {
            isGeneratingStory.value = false;
        }
    }

    function applyStory(story) {
        book.value.title = story.title || book.value.title;
        book.value.logline = story.logline || book.value.logline;

        for (const sc of (story.characters || [])) {
            const existing = characters.value.find(
                c => c.name.toLowerCase() === sc.name.toLowerCase()
            );
            if (existing) {
                if (!existing.description) existing.description = sc.description;
            } else {
                characters.value.push({
                    id: _uid(),
                    name: sc.name,
                    description: sc.description || '',
                    refImageIds: [],
                    enabled: true,
                });
            }
        }

        pages.value = (story.pages || []).map((p, i) => {
            const haystack = `${p.title} ${p.caption} ${p.visual_prompt}`.toLowerCase();
            const charIds = characters.value
                .filter(c => c.name && haystack.includes(c.name.toLowerCase()))
                .map(c => c.id);
            return _normalizePage({
                id: _uid(),
                title: p.title || `Page ${i + 1}`,
                caption: p.caption || '',
                dialogue: p.dialogue || [],
                visualPrompt: p.visual_prompt || '',
                characterIds: charIds,
            });
        });
        persistCharacters();
        scheduleSave();
    }

    // ��"?��"? Script (canonical authoring artefact) ��"?��"?
    // Persist the raw script text typed in the inline editor.
    async function persistScript() {
        if (!activeProjectId.value) return;
        try {
            await apiClient.put(`/api/comic-studio/projects/${activeProjectId.value}/script`, {
                content: script.value || '',
            });
        } catch (e) {
            console.warn('Could not persist script:', e);
        }
    }

    // Ask the LLM to expand the premise into a full screenplay-style script.
    async function writeScriptWithAI(premise, tone, pageCount, language) {
        if (!activeProjectId.value) {
            _notify('Create or select a comic project first.', 'warning');
            return;
        }
        if (!premise || !premise.trim()) {
            _notify('Write a story idea first.', 'warning');
            return;
        }
        isWritingScript.value = true;
        try {
            const { data } = await apiClient.post(
                `/api/comic-studio/projects/${activeProjectId.value}/write-script`,
                {
                    premise: premise.trim(),
                    tone: tone || book.value.tone || '',
                    style: book.value.style,
                    page_count: pageCount || 6,
                    language: language || 'en',
                    characters: enabledCharacters.value.map(c => ({ name: c.name, description: c.description })),
                }
            );
            script.value = data.script || '';
            _notify('Script written.', 'success');
        } catch (e) {
            const detail = e?.response?.data?.detail || 'Script generation failed.';
            _notify(detail, 'error');
        } finally {
            isWritingScript.value = false;
        }
    }

    // LLM-split the CURRENT script into pages, REPLACING existing pages.
    async function splitScriptIntoPages(pageCount, language) {
        if (!activeProjectId.value) {
            _notify('Create or select a comic project first.', 'warning');
            return;
        }
        if (!script.value || !script.value.trim()) {
            _notify('Write or generate the script first.', 'warning');
            return;
        }
        isSplittingScript.value = true;
        try {
            const { data } = await apiClient.post(
                `/api/comic-studio/projects/${activeProjectId.value}/split-script`,
                {
                    page_count: pageCount || 6,
                    style: book.value.style,
                    language: language || 'en',
                    known_characters: enabledCharacters.value.map(c => c.name).filter(Boolean),
                    layout: (book.value.comicStyle && book.value.comicStyle.layout) || 'auto',
                }
            );
            // Ensure any characters named in the split exist in the cast.
            for (const page of (data.pages || [])) {
                for (const name of (page.characters || [])) {
                    if (!name) continue;
                    const exists = characters.value.find(
                        c => c.name.toLowerCase() === name.toLowerCase()
                    );
                    if (!exists) {
                        characters.value.push({
                            id: _uid(),
                            name,
                            description: '',
                            refImageIds: [],
                            enabled: true,
                        });
                    }
                }
            }
            pages.value = (data.pages || []).map((p, i) => {
                const names = (p.characters || []).map(n => String(n).toLowerCase());
                const charIds = characters.value
                    .filter(c => c.name && names.includes(c.name.toLowerCase()))
                    .map(c => c.id);
                return _normalizePage({
                    id: _uid(),
                    title: p.title || `Page ${i + 1}`,
                    caption: p.caption || '',
                    dialogue: p.dialogue || [],
                    visualPrompt: p.visual_prompt || '',
                    characterIds: charIds,
                });
            });
            persistCharacters();
            scheduleSave();
            _notify(`Script split into ${pages.value.length} page(s).`, 'success');
        } catch (e) {
            const detail = e?.response?.data?.detail || 'Script split failed.';
            _notify(detail, 'error');
        } finally {
            isSplittingScript.value = false;
        }
    }

    // Let the LLM pick which cast members appear on each page. When `targetPage`
    // is provided only that page is (re)cast; otherwise every page is recast.
    // Returns true on success.
    async function autoSelectCast(targetPage = null) {
        if (!activeProjectId.value) {
            _notify('Create or select a comic project first.', 'warning');
            return false;
        }
        const cast = enabledCharacters.value.filter(c => c.name);
        if (!cast.length) {
            _notify('Add characters to the cast first.', 'warning');
            return false;
        }
        const targets = targetPage ? [targetPage] : pages.value.slice();
        if (!targets.length) return false;
        try {
            const { data } = await apiClient.post('/api/comic-studio/auto-select-cast', {
                characters: cast.map(c => c.name),
                style: book.value.style,
                pages: targets.map(p => ({
                    title: p.title || '',
                    caption: p.caption || '',
                    dialogue: Array.isArray(p.dialogue) ? p.dialogue : [],
                    visual_prompt: p.visualPrompt || '',
                })),
            });
            const results = Array.isArray(data?.pages) ? data.pages : [];
            const byName = new Map(cast.map(c => [c.name.toLowerCase(), c.id]));
            targets.forEach((p, i) => {
                const names = Array.isArray(results[i]?.characters) ? results[i].characters : [];
                const ids = names
                    .map(n => byName.get(String(n).toLowerCase()))
                    .filter(Boolean);
                p.characterIds = ids;
            });
            scheduleSave();
            _notify(targetPage ? 'Cast auto-selected for this page.' : 'Cast auto-selected for all pages.', 'success');
            return true;
        } catch (e) {
            const detail = e?.response?.data?.detail || 'Auto-select cast failed.';
            _notify(detail, 'error');
            return false;
        }
    }

    // ────────── Prompt composition + page generation ──────────
    // Slot priority used to pick "the best image" for a character on a page.
    // A full-body standing reference is the most useful for a comic scene; then
    // a turnaround sheet, then whatever else exists.
    const SLOT_PICK_ORDER = ['fullbody', 'turnaround', 'pose', 'closeup', 'asset3d', 'tile'];

    // Return the single best image id for a character (its highest-priority
    // non-empty slot), falling back to any manual ref image.
    function _bestImageIdFor(c) {
        if (!c) return null;
        const assets = c.assets || {};
        for (const slot of SLOT_PICK_ORDER) {
            const ids = assets[slot];
            if (Array.isArray(ids) && ids.length) return ids[0];
        }
        return (c.refImageIds && c.refImageIds.length) ? c.refImageIds[0] : null;
    }

    // Return the slot name that _bestImageIdFor selected (for prompt hints).
    function _bestSlotFor(c) {
        if (!c) return '';
        const assets = c.assets || {};
        for (const slot of SLOT_PICK_ORDER) {
            const ids = assets[slot];
            if (Array.isArray(ids) && ids.length) return slot;
        }
        return '';
    }

    // Every reference image a character offers, tagged with its slot, so the UI
    // can offer a manual override and the composer can describe each image.
    function availableRefsForCharacter(character) {
        if (!character) return [];
        const assets = character.assets || {};
        const out = [];
        for (const slot of SLOT_PICK_ORDER) {
            for (const id of (assets[slot] || [])) out.push({ imageId: id, slot });
        }
        // Manual refs not captured in a slot still count (slot "" = generic).
        const slotIds = new Set(out.map(o => o.imageId));
        for (const id of (character.refImageIds || [])) {
            if (!slotIds.has(id)) { out.push({ imageId: id, slot: '' }); slotIds.add(id); }
        }
        return out;
    }

    // The image id that will actually be used for a character on a page:
    // explicit per-page override first, else the auto-picked best slot image.
    function resolvePageCharacterRef(page, character) {
        if (!character) return null;
        const override = page.characterRefs?.[character.id];
        if (override) return override;
        return _bestImageIdFor(character);
    }

    function setPageCharacterRef(page, character, imageId) {
        if (!page.characterRefs) page.characterRefs = {};
        if (!imageId) delete page.characterRefs[character.id];
        else page.characterRefs[character.id] = imageId;
        scheduleSave();
    }

    async function composePagePrompt(page) {
        const charObjs = page.characterIds
            .map(cid => characters.value.find(c => c.id === cid))
            .filter(Boolean);
        const names = charObjs.map(c => c.name).filter(Boolean);
        const characterSlots = {};
        const referenceImageMap = [];
        // Mirror the exact order generatePage() attaches references: the blank
        // canvas is index 0, then one best reference per enabled character (in
        // page.characterIds order). Index 1..N therefore map to characters.
        let refIndex = 1;
        for (const c of charObjs) {
            if (!c.name) continue;
            // Resolve the slot of the image that will actually be used.
            const chosenImageId = resolvePageCharacterRef(page, c);
            if (!chosenImageId) continue;
            const refs = availableRefsForCharacter(c);
            const match = refs.find(r => r.imageId === chosenImageId);
            const slot = match?.slot || _bestSlotFor(c);
            if (slot) characterSlots[c.name] = slot;
            referenceImageMap.push({ image_index: refIndex, character: c.name, slot });
            refIndex += 1;
        }
        try {
            const { data } = await apiClient.post('/api/comic-studio/compose-page-prompt', {
                page_title: page.title,
                page_caption: page.caption,
                dialogue: page.dialogue,
                visual_prompt: page.visualPrompt,
                style: book.value.style,
                comic_style: book.value.comicStyle || {},
                characters_in_page: names,
                character_slots: characterSlots,
                reference_image_map: referenceImageMap,
            });
            return data.prompt;
        } catch (e) {
            return `${book.value.style} comic illustration, ${page.visualPrompt}`;
        }
    }

    function _parseSize(sizeStr) {
        const [w, h] = String(sizeStr || '1024x1024').split('x').map(n => parseInt(n, 10));
        return { width: w || 1024, height: h || 1024 };
    }

    async function _createBlankPage() {
        const { width, height } = _parseSize(book.value.pageSize);
        const blank = await imageStore.saveCanvasAsNewImage({
            prompt: 'Comic page blank canvas',
            width,
            height,
            bg_color: '#FFFFFF',
        });
        if (!blank?.id) throw new Error('Could not create a blank page canvas.');
        return blank.id;
    }

    // Collect ONE best reference image per enabled character on the page — the
    // composer picks the most suitable slot per character so the TTI model gets
    // a clean, coherent reference set instead of every variant at once.
    function _collectRefIds(page) {
        const ids = new Set();
        for (const cid of page.characterIds) {
            const c = characters.value.find(x => x.id === cid);
            if (!c || !c.enabled) continue;
            const best = resolvePageCharacterRef(page, c);
            if (best) ids.add(best);
        }
        return [...ids];
    }

    function _waitForNewImage(beforeIds, timeoutMs = 180000) {
        return new Promise(resolve => {
            let elapsed = 0;
            const interval = setInterval(() => {
                const fresh = (imageStore.images || []).find(i => !beforeIds.has(i.id));
                if (fresh) { clearInterval(interval); resolve(fresh.id); return; }
                elapsed += 300;
                if (elapsed > timeoutMs) { clearInterval(interval); resolve(null); }
            }, 300);
        });
    }

    async function generatePage(page) {
        if (page.status === 'generating') return;
        if (!activeProjectId.value) {
            _notify('Create or select a comic project first.', 'warning');
            return;
        }
        page.status = 'generating';
        try {
            const prompt = await composePagePrompt(page);
            const blankId = await _createBlankPage();
            const imageIds = [blankId, ..._collectRefIds(page)];
            const beforeIds = new Set((imageStore.images || []).map(i => i.id));

            // NOTE: do NOT negate panels/lettering/balloons — the whole point is
            // a laid-out comic page. Keep only genuine quality negatives.
            await imageStore.editImage({
                image_ids: imageIds,
                prompt,
                negative_prompt: 'watermark, signature, blurry, low quality, deformed, extra limbs, bad anatomy, jpeg artifacts',
                model: null,
            });

            const newId = await _waitForNewImage(beforeIds);
            if (newId) {
                page.imageId = newId;
                page.status = 'done';
                imageStore.deleteImage(blankId).catch(() => {});
                scheduleSave();
            } else {
                page.status = 'error';
                _notify('Page generation timed out.', 'error');
            }
        } catch (e) {
            page.status = 'error';
            const detail = e?.response?.data?.detail || e?.message || 'Page generation failed.';
            _notify(detail, 'error');
        }
    }

    async function generateAllPages() {
        for (const page of pages.value) {
            if (page.status === 'generating') continue;
            await generatePage(page);
        }
    }

    // Build the whole book server-side and trigger a browser download.
    // `format` is one of: zip, cbz, pdf, html.
    async function buildBook(format = 'pdf', includeCovers = true) {
        if (!activeProjectId.value) {
            _notify('Create or select a comic project first.', 'warning');
            return;
        }
        const hasImages = pages.value.some(p => p.imageId);
        if (!hasImages) {
            _notify('Generate at least one page before building the book.', 'warning');
            return;
        }
        try {
            // Persist latest edits first so the server builds the up-to-date book.
            await persistState();
            const { data } = await apiClient.post(
                `/api/comic-studio/projects/${activeProjectId.value}/build-book`,
                { format, include_covers: includeCovers },
                { responseType: 'blob' },
            );
            const ext = format === 'cbz' ? 'cbz' : format === 'html' ? 'html' : format;
            const safeTitle = (book.value.title || 'comic').replace(/[^\w\-]+/g, '_').slice(0, 60) || 'comic';
            const url = URL.createObjectURL(new Blob([data]));
            const a = document.createElement('a');
            a.href = url;
            a.download = `${safeTitle}.${ext}`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);
            _notify(`Book built (${format.toUpperCase()}).`, 'success');
        } catch (e) {
            const detail = e?.response?.data?.detail || 'Building the book failed.';
            _notify(detail, 'error');
        }
    }

    // Toggle a page's cover role. Cover pages are pulled to the front when the
    // book is built and are excluded from story-page numbering.
    function togglePageCover(page) {
        if (!page) return;
        page.isCover = !page.isCover;
        scheduleSave();
    }

    return {
        projects, isLoadingProjects, activeProjectId,
        DEFAULT_COMIC_STYLE,
        book, script, isWritingScript, isSplittingScript,
        characters, pages, isGeneratingStory, isLoadingProject,
        enabledCharacters,
        fetchProjects, createProject, deleteProject, loadProject,
        persistState, persistCharacters, persistScript, scheduleSave,
        addCharacter, removeCharacter, toggleCharacterEnabled, toggleRefImage,
        importCharacters, generateCharacterDescription,
        writeScriptWithAI, splitScriptIntoPages, autoSelectCast,
        availableRefsForCharacter, resolvePageCharacterRef, setPageCharacterRef,
        addPage, removePage, movePage, togglePageCharacter,
        generateStory, applyStory, composePagePrompt,
        generatePage, generateAllPages, buildBook, togglePageCover,
    };
});

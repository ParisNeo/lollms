
// Maps an onboarding binding category to the adminStore accessors that serve it.
// Centralises the per-category branching that used to be duplicated at every
// call site (fetch, list, create, update, delete).

import { useAdminStore } from '../../../stores/admin';

const CATEGORY_ACCESSORS = {
    llm: {
        label: 'LLM',
        title: 'Text generation (LLM)',
        blurb: 'Pick the model engine that powers chat, notebooks and every studio.',
        types: (store) => store.availableBindingTypes,
        bindings: (store) => store.bindings,
        fetchTypes: (store) => store.fetchAvailableBindingTypes(),
        fetchBindings: (store) => store.fetchBindings(),
        add: (store, payload) => store.addBinding(payload),
        update: (store, id, payload) => store.updateBinding(id, payload),
        remove: (store, id) => store.deleteBinding(id),
        required: true,
    },
    tti: {
        label: 'TTI',
        title: 'Image generation (TTI)',
        blurb: 'Enables Image Studio, comic panels and app textures.',
        types: (store) => store.availableTtiBindingTypes,
        bindings: (store) => store.ttiBindings,
        fetchTypes: (store) => store.fetchAvailableTtiBindingTypes(),
        fetchBindings: (store) => store.fetchTtiBindings(),
        add: (store, payload) => store.addTtiBinding(payload),
        update: (store, id, payload) => store.updateTtiBinding(id, payload),
        remove: (store, id) => store.deleteTtiBinding(id),
        required: false,
    },
    stt: {
        label: 'STT',
        title: 'Speech to text (STT)',
        blurb: 'Enables voice input, meeting memos and podcast transcripts.',
        types: (store) => store.availableSttBindingTypes,
        bindings: (store) => store.sttBindings,
        fetchTypes: (store) => store.fetchAvailableSttBindingTypes(),
        fetchBindings: (store) => store.fetchSttBindings(),
        add: (store, payload) => store.addSttBinding(payload),
        update: (store, id, payload) => store.updateSttBinding(id, payload),
        remove: (store, id) => store.deleteSttBinding(id),
        required: false,
    },
    tts: {
        label: 'TTS',
        title: 'Text to speech (TTS)',
        blurb: 'Enables Voices Studio, narration and talking characters.',
        types: (store) => store.availableTtsBindingTypes,
        bindings: (store) => store.ttsBindings,
        fetchTypes: (store) => store.fetchAvailableTtsBindingTypes(),
        fetchBindings: (store) => store.fetchTtsBindings(),
        add: (store, payload) => store.addTtsBinding(payload),
        update: (store, id, payload) => store.updateTtsBinding(id, payload),
        remove: (store, id) => store.deleteTtsBinding(id),
        required: false,
    },
};

export function isBindingCategory(category) {
    return Object.prototype.hasOwnProperty.call(CATEGORY_ACCESSORS, category);
}

export function bindingCategory(category) {
    return CATEGORY_ACCESSORS[category] || null;
}

/** Refresh the binding list + provider types for a category. */
export function loadBindingCategory(category) {
    const descriptor = bindingCategory(category);
    if (!descriptor) return;
    const store = useAdminStore();
    descriptor.fetchTypes(store);
    descriptor.fetchBindings(store);
}

/** Provider types offered by a category (empty when unknown). */
export function availableBindingTypes(category) {
    const descriptor = bindingCategory(category);
    return descriptor ? descriptor.types(useAdminStore()).value || [] : [];
}

/** Already configured bindings for a category (empty when unknown). */
export function configuredBindings(category) {
    const descriptor = bindingCategory(category);
    return descriptor ? descriptor.bindings(useAdminStore()).value || [] : [];
}

/** Create a binding for a category. */
export function addBinding(category, payload) {
    const descriptor = bindingCategory(category);
    return descriptor ? descriptor.add(useAdminStore(), payload) : Promise.resolve();
}

/** Update an existing binding for a category. */
export function updateBinding(category, id, payload) {
    const descriptor = bindingCategory(category);
    return descriptor ? descriptor.update(useAdminStore(), id, payload) : Promise.resolve();
}

/** Delete a binding for a category. */
export function deleteBinding(category, id) {
    const descriptor = bindingCategory(category);
    return descriptor ? descriptor.remove(useAdminStore(), id) : Promise.resolve();
}

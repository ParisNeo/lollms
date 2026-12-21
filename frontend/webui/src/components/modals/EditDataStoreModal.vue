
<script setup>
import { ref, computed, watch } from 'vue';
import { useUiStore } from '../../stores/ui';
import { useDataStore } from '../../stores/data';
import GenericModal from './GenericModal.vue';

const uiStore = useUiStore();
const dataStore = useDataStore();

const storeToEdit = computed(() => uiStore.modalData('editDataStore')?.store);

const CHUNKING_STRATEGIES = [
    { value: 'recursive', label: 'Recursive (paragraphs → sentences)' },
    { value: 'token', label: 'Token-based' },
    { value: 'structure', label: 'Structure-aware (Markdown headers)' },
    { value: 'paragraph', label: 'Paragraph' },
    { value: 'semantic', label: 'Semantic' },
    { value: 'character', label: 'Character' }
];

const form = ref({
    id: '',
    name: '',
    description: '',
    chunk_size: null,
    chunk_overlap: null,
    chunking_strategy: 'recursive'
});

// `character` measures chunk_size in characters; every other strategy uses
// tokens (safe_store's tokenizer-based _get_length).
const unitFor = (strategy) => (strategy === 'character' ? 'chars' : 'tokens');

const isLoading = ref(false);
const hasChanges = ref(false);
let pristineState = '{}';

watch(storeToEdit, (newStore) => {
    if (newStore) {
        form.value = {
            id: newStore.id,
            name: newStore.name,
            description: newStore.description || '',
            chunk_size: newStore.chunk_size ?? null,
            chunk_overlap: newStore.chunk_overlap ?? null,
            chunking_strategy: newStore.chunking_strategy || 'recursive'
        };
        pristineState = JSON.stringify(form.value);
        hasChanges.value = false;
    }
}, { immediate: true });

watch(form, (newValue) => {
    hasChanges.value = JSON.stringify(newValue) !== pristineState;
}, { deep: true });

function handleSubmit() {
    if (!form.value.name.trim()) {
        uiStore.addNotification('Data Store name cannot be empty.', 'warning');
        return;
    }
    const size = Number(form.value.chunk_size);
    const overlap = Number(form.value.chunk_overlap);
    if (!Number.isFinite(size) || size < 64) {
        uiStore.addNotification('Chunk size must be at least 64.', 'warning');
        return;
    }
    if (!Number.isFinite(overlap) || overlap < 0 || overlap >= size) {
        uiStore.addNotification('Chunk overlap must be >= 0 and smaller than the chunk size.', 'warning');
        return;
    }

    isLoading.value = true;
    (async () => {
        try {
            await dataStore.updateDataStore({
                ...form.value,
                chunk_size: size,
                chunk_overlap: overlap
            });
            handleClose();
        } catch (error) {
            // Error is handled in the store
        } finally {
            isLoading.value = false;
        }
    })();
}

function handleClose() {
    uiStore.closeModal('editDataStore');
}
</script>

<template>
  <GenericModal
    modalName="editDataStore"
    :title="`Edit Data Store`"
    :allow-overlay-close="!isLoading"
  >
    <template #body>
      <form @submit.prevent="handleSubmit" class="space-y-4">
        <div>
          <label for="ds-name" class="block text-sm font-medium text-gray-700 dark:text-gray-300">
            Name
          </label>
          <input
            id="ds-name"
            v-model="form.name"
            type="text"
            required
            class="input-field mt-1"
            placeholder="e.g., Project Documentation"
          />
        </div>
        <div>
          <label for="ds-description" class="block text-sm font-medium text-gray-700 dark:text-gray-300">
            Description
          </label>
          <textarea
            id="ds-description"
            v-model="form.description"
            rows="3"
            class="input-field mt-1"
            placeholder="A brief description of the data store's content."
          ></textarea>
        </div>
        <div>
          <label for="ds-strategy" class="block text-sm font-medium text-gray-700 dark:text-gray-300">
            Chunking Strategy
          </label>
          <select id="ds-strategy" v-model="form.chunking_strategy" class="input-field mt-1">
            <option v-for="strat in CHUNKING_STRATEGIES" :key="strat.value" :value="strat.value">
              {{ strat.label }}
            </option>
          </select>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label for="ds-chunk-size" class="block text-sm font-medium text-gray-700 dark:text-gray-300">
              Chunk Size ({{ unitFor(form.chunking_strategy) }})
            </label>
            <input
              id="ds-chunk-size"
              v-model.number="form.chunk_size"
              type="number"
              min="64"
              max="65536"
              class="input-field mt-1"
            />
          </div>
          <div>
            <label for="ds-chunk-overlap" class="block text-sm font-medium text-gray-700 dark:text-gray-300">
              Chunk Overlap ({{ unitFor(form.chunking_strategy) }})
            </label>
            <input
              id="ds-chunk-overlap"
              v-model.number="form.chunk_overlap"
              type="number"
              min="0"
              max="8192"
              class="input-field mt-1"
            />
          </div>
        </div>
        <p class="text-xs text-gray-500 italic">
          Changing chunking settings takes effect for documents indexed from now on. Re-index existing files to re-chunk them.
        </p>
      </form>
    </template>

    <template #footer>
      <button type="button" @click="handleClose" :disabled="isLoading" class="btn btn-secondary">
        Cancel
      </button>
      <button
        type="button"
        @click="handleSubmit"
        :disabled="isLoading || !hasChanges"
        class="btn btn-primary"
      >
        {{ isLoading ? 'Saving...' : 'Save Changes' }}
      </button>
    </template>
  </GenericModal>
</template>

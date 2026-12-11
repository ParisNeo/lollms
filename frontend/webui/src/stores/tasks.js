import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';
import { useAuthStore } from './auth';
import useEventBus from '../services/eventBus';

export const useTasksStore = defineStore('tasks', () => {
    const uiStore = useUiStore();
    const { on, off, emit } = useEventBus();

    // --- STATE ---
    // Use regular ref instead of shallowRef to ensure deep reactivity
    const tasks = ref([]);
    const isLoadingTasks = ref(false);
    const isClearingTasks = ref(false);
    let isFetching = false;
    // Guards against duplicate event-bus registration. App.vue calls
    // startPolling() on every WebSocket re-initialisation, and the bus keeps
    // handlers forever, so without this flag each reconnect leaked a full set
    // of listeners (and fired the fetch N times).
    let isListening = false;

    // Interactive command input requests, keyed by task id.
    // Each entry: { request_id, spec } where spec = { title, message, fields: [...] }
    const pendingTaskInputs = ref({});

    // --- COMPUTED ---
    const activeTasksCount = computed(() => {
        return tasks.value.filter(t => t.status === 'running' || t.status === 'pending').length;
    });

    const mostRecentActiveTask = computed(() => {
        const activeTasks = tasks.value
            .filter(t => t.status === 'running' || t.status === 'pending')
            .sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
        return activeTasks.length > 0 ? activeTasks[0] : null;
    });

    const imageGenerationTasks = computed(() => {
        return tasks.value.filter(t =>
            (t.status === 'running' || t.status === 'pending') &&
            (
                (t.name.startsWith('Generating') && t.name.includes('image(s)')) ||
                t.name.startsWith('Editing image:') ||
                t.name.startsWith('Generating Timelapse')
            )
        );
    });

    const imageGenerationTasksCount = computed(() => imageGenerationTasks.value.length);

    // --- ACTIONS ---
    async function fetchTasks(ownerFilter = 'all') {
        if (isFetching) return; 
        isFetching = true;
        try {
            const authStore = useAuthStore();
            const params = {};
            if (authStore.isAdmin) {
                params.owner_filter = ownerFilter;
            }
            const response = await apiClient.get('/api/tasks', { params });
            const newTasks = Array.isArray(response.data) ? response.data : [];
            
            console.log(`[TasksStore] Fetched ${newTasks.length} tasks`);
            
            // Replace entire array to trigger reactivity
            tasks.value = newTasks;
            
        } catch (error) {
            console.error("Failed to fetch tasks:", error);
        } finally {
            isLoadingTasks.value = false;
            isFetching = false;
        }
    }

    const completedTaskIds = new Set();

    function addTask(taskData) {
        if (!taskData || !taskData.id) return;

        const currentTasks = [...tasks.value];
        const existingIndex = currentTasks.findIndex(t => t.id === taskData.id);

        if (existingIndex !== -1) {
            const existingLogs = currentTasks[existingIndex].logs || [];
            const newLogs = taskData.logs || existingLogs;

            currentTasks[existingIndex] = { 
                ...currentTasks[existingIndex], 
                ...taskData, 
                logs: newLogs 
            };
        } else {
            currentTasks.unshift(taskData);
        }

        tasks.value = currentTasks;

        // Emit task:completed ONCE per task ID on completion
        if (['completed', 'failed', 'cancelled'].includes(taskData.status)) {
            if (!completedTaskIds.has(taskData.id)) {
                completedTaskIds.add(taskData.id);
                emit('task:completed', taskData);
            }
        }
    }
    
    // --- WebSocket Event Handlers ---
    function handleTaskUpdate(data) { 
        console.log(`[TasksStore] WebSocket task_update received: ${data.id} - ${data.status}`);
        addTask(data); 
    }
    
    function handleTaskEnd(data) {
        console.log(`[TasksStore] WebSocket task_end received: ${data.id} - ${data.status}`);
        addTask(data);
        if (data.status === 'failed') {
             uiStore.addNotification(`Task '${data.name}' failed: ${data.error || 'Unknown error'}`, 'error');
        }
    }

    function handleTasksCleared(data) {
        const authStore = useAuthStore();
        if (!authStore.user) return;
        if (data.username === null || data.username === authStore.user.username) {
            tasks.value = tasks.value.filter(task => !['completed', 'failed', 'cancelled'].includes(task.status));
        }
    }

    async function cancelTask(taskId) {
        try {
            const response = await apiClient.post(`/api/tasks/${taskId}/cancel`);
            console.log(`[TasksStore] Cancelled task ${taskId}:`, response.data);
            addTask(response.data);
            uiStore.addNotification('Task cancellation processed.', 'info');
            return response.data;
        } catch (error) {
            console.error(`[TasksStore] Failed to cancel task ${taskId}:`, error);
            throw error;
        }
    }

    async function cancelAllTasks() {
        try {
            const response = await apiClient.post('/api/tasks/cancel-all');
            uiStore.addNotification(response.data.message || 'All active tasks cancelled.', 'success');
            fetchTasks();
        } catch (error) {}
    }

    async function clearCompletedTasks() {
        if (isClearingTasks.value) return;
        isClearingTasks.value = true;
        try {
            await apiClient.post('/api/tasks/clear-completed');
            fetchTasks();
        } catch (error) {
        } finally {
            isClearingTasks.value = false;
        }
    }

    // --- Interactive command input -------------------------------------------
    function handleTaskInput(data) {
        if (!data || !data.id) return;
        pendingTaskInputs.value = {
            ...pendingTaskInputs.value,
            [data.id]: { request_id: data.request_id, spec: data.spec || {} },
        };
    }

    async function respondToTaskInput(taskId, values) {
        try {
            const response = await apiClient.post(`/api/tasks/${taskId}/input`, { values });
            // Clear the pending request optimistically; the task will resume.
            const next = { ...pendingTaskInputs.value };
            delete next[taskId];
            pendingTaskInputs.value = next;
            return response.data;
        } catch (error) {
            uiStore.addNotification(
                error?.response?.data?.detail || 'Failed to submit input.',
                'error'
            );
            throw error;
        }
    }

    function startListening() {
        if (isListening) return;
        isListening = true;

        const authStore = useAuthStore();
        const filter = authStore.isAdmin ? 'all' : 'me';
        
        // Initial fetch to get the current state
        fetchTasks(filter);
        
        // Setup push handlers from WebSocket
        on('task_update', handleTaskUpdate);
        on('task_end', handleTaskEnd);
        on('tasks_cleared', handleTasksCleared);
        on('task_input', handleTaskInput);
        
        console.log('[TasksStore] Started listening for task events');
    }

    function stopListening() {
        isListening = false;
        off('task_update', handleTaskUpdate);
        off('task_end', handleTaskEnd);
        off('tasks_cleared', handleTasksCleared);
        off('task_input', handleTaskInput);
        console.log('[TasksStore] Stopped listening for task events');
    }
    
    return {
        tasks, isLoadingTasks, isClearingTasks, activeTasksCount, mostRecentActiveTask,
        imageGenerationTasks, imageGenerationTasksCount,
        fetchTasks, addTask, cancelTask, cancelAllTasks, clearCompletedTasks,
        handleTasksCleared, startListening, stopListening,
        pendingTaskInputs, handleTaskInput, respondToTaskInput,
        startPolling: startListening, stopPolling: stopListening,
        $reset: () => { tasks.value = []; pendingTaskInputs.value = {}; stopListening(); }
    };
});

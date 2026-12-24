import { defineStore } from 'pinia';
import { markRaw } from 'vue';
import router from '../router';
import apiClient from '../services/api';

export const useUiStore = defineStore('ui', {

  state: () => ({
    mainView: 'chat',
    // Feed Studio in-place navigation: instead of routing away (which unmounts
    // the feed and hides the social sidebar), the studio swaps its center panel.
    // panel: 'home' | 'messages' | 'friends' | 'explore' | 'notifications'
    //        | 'bookmarks' | 'profile' | 'hashtag' | 'post'
    socialPanel: 'home',
    // Context payload for the panel (username, hashtag, postId, query, theme...)
    socialPanelData: {},
    // Panel history so "back" can return to the previous in-studio panel
    socialPanelHistory: [],
    modalStack: [],
    modalProps: {},
    notifications: [],
    // Durable error log: system failures that survive after a toast auto-dismisses,
    // so the user can re-read and copy them from the notification bell.
    errorLog: [],
    errorLogSeen: 0,
    currentVibe: localStorage.getItem('lollms-vibe') || 'default',
    currentTheme: localStorage.getItem('lollms-theme') || 'light',
    currentCustomTheme: JSON.parse(localStorage.getItem('lollms-custom-theme') || 'null'),
    currentLanguage: localStorage.getItem('lollms-language') || 'en',
    uiScale: parseFloat(localStorage.getItem('lollms-ui-scale')) || 1.0,
    message_font_size: 14,
    imageViewer: {
      isOpen: false,
      imageList: [],
      startIndex: 0,
    },
    currentEffect: localStorage.getItem('lollms-effect') || 'default',
    // Slideshow State
    slideshow: {
        isOpen: false,
        slides: [], // Items with { src, prompt, duration? }
        startIndex: 0,
        title: '',
        messageId: null
    },
    confirmationOptions: {
        title: 'Are you sure?',
        message: 'This action cannot be undone.',
        confirmText: 'Confirm',
        cancelText: 'Cancel',
        onConfirm: () => {},
        onCancel: () => {},
        inputType: null,
        inputOptions: [],
        inputValue: null,
    },
    availableLanguages: {},
    emailModalSubject: '',
    emailModalBody: '',
    emailModalBackgroundColor: '#f4f4f8',
    emailModalSendAsText: false,
    isSidebarOpen: true,
    isSidebarPinned: localStorage.getItem('lollms-sidebar-pinned') === 'true',
    // Global quote-composer target: when set, FeedComponent opens the composer pre-wired to quote this post.
    socialQuoteTarget: null,
    isChatSidebarOpen: false,
    keywords: [],
    isDataZoneVisible: false,
    isDataZoneExpanded: false,
    dataZoneTab: 'context', // 'context', 'files', 'workspace', 'memory', 'personality'
    activeSplitArtefactTitle: null, // Title of the artefact open in the workspace split view
    showNewMessagesButton: false,
    generatePersonalityModalProps: {
        prompt: '',
        customEnhancePrompt: ''
    },
    pageTitle: '',
    pageTitleIcon: null,

    // Maintenance & System State
    isMaintenanceMode: false,
    maintenanceMessage: '',
    isConnectionLost: false,
    appVersion: '',
  }),

  getters: {
    activeModal: (state) => state.modalStack.length > 0 ? state.modalStack[state.modalStack.length - 1] : null,
    modalData: (state) => (name) => state.modalProps[name] || null,
    isImageViewerOpen: (state) => state.imageViewer.isOpen,
    imageViewerData: (state) => state.imageViewer,
    isSlideshowOpen: (state) => state.slideshow.isOpen,
    slideshowData: (state) => state.slideshow,
    /**
     * Resolves the current source URL/Data for the image viewer.
     */
    imageViewerSrc: (state) => {
        const item = state.imageViewer.imageList[state.imageViewer.startIndex];
        return item ? (item.src || item) : null;
    }
  },

  actions: {
    toggleChatSidebar() {
        this.isChatSidebarOpen = !this.isChatSidebarOpen;
    },
    /** Opens the feed composer pre-wired to quote the given post. */
    startQuote(post) {
        this.socialQuoteTarget = post;
        if (router.currentRoute.value.name !== 'Home') {
            router.push({ name: 'Home' });
        }
    },
    clearQuoteTarget() {
        this.socialQuoteTarget = null;
    },
    async copyToClipboard(textToCopy, successMessage = 'Copied to clipboard!') {
        try {
            if (navigator.clipboard && window.isSecureContext) {
                await navigator.clipboard.writeText(textToCopy);
            } else {
                const textArea = document.createElement("textarea");
                textArea.value = textToCopy;
                textArea.style.position = "fixed";
                textArea.style.left = "-9999px";
                document.body.appendChild(textArea);
                textArea.focus();
                textArea.select();
                try {
                    document.execCommand('copy');
                } catch (err) {
                    throw new Error('Fallback copy command failed.');
                }
                document.body.removeChild(textArea);
            }
            if (successMessage) {
                this.addNotification(successMessage, 'success');
            }
            return true;
        } catch (error) {
            console.error('Copy to clipboard failed:', error);
            this.addNotification('Could not copy text.', 'error');
            return false;
        }
    },
    initEmailModalState() {
        this.emailModalSubject = '';
        this.emailModalBody = '';
        this.emailModalBackgroundColor = '#f4f4f8';
        this.emailModalSendAsText = false;
    },

    setMainView(viewName) {
        if (['feed', 'chat', 'messages'].includes(viewName)) {
            this.mainView = viewName;
            if (viewName === 'feed' && router.currentRoute.value?.path !== '/') {
                router.push('/');
            }
            if (viewName === 'chat') {
                this.socialPanel = 'home';
            }
            if (viewName === 'messages') {
                this.socialPanel = 'messages';
            }
        }
    },

    /**
     * Switches the Feed Studio center panel WITHOUT leaving the studio.
     * The router stays on '/' so the feed sidebar, studio tab bar and the
     * surrounding workspace are never torn down.
     *
     * @param {string} panel  'home' | 'messages' | 'friends' | 'explore'
     *                       | 'notifications' | 'bookmarks' | 'profile'
     *                       | 'hashtag' | 'post'
     * @param {object} [data] contextual payload (username, tag, postId, q, theme)
     */
    openSocialPanel(panel, data = {}) {
        const known = ['home', 'messages', 'friends', 'explore', 'notifications', 'bookmarks', 'profile', 'hashtag', 'post'];
        if (!known.includes(panel)) return;
        // Remember the outgoing panel so "back" can return to it.
        if (this.socialPanel !== panel || Object.keys(data).length === 0) {
            this.socialPanelHistory.push({ panel: this.socialPanel, data: this.socialPanelData });
            if (this.socialPanelHistory.length > 20) this.socialPanelHistory.shift();
        }
        this.socialPanel = panel;
        this.socialPanelData = data || {};
        this.mainView = 'feed';
    },

    /** Returns to the previous in-studio panel, or the home timeline. */
    closeSocialPanel() {
        const prev = this.socialPanelHistory.pop();
        if (prev && prev.panel !== this.socialPanel) {
            this.socialPanel = prev.panel;
            this.socialPanelData = prev.data || {};
        } else {
            this.socialPanel = 'home';
            this.socialPanelData = {};
        }
    },

    /** Resets the studio panels (used when switching away from the feed). */
    resetSocialPanel() {
        this.socialPanel = 'home';
        this.socialPanelData = {};
        this.socialPanelHistory = [];
    },

    openModal(name, props = {}) {
        // Unify sharing: legacy share modals (shareResource / shareDiscussion /
        // shareDataStore) are routed to the single advanced ShareDialog, with
        // their varied descriptors normalized to {type, id, name, discussionId}.
        const unified = this._normalizeShareModal(name, props);
        if (unified) {
            name = 'shareUnified';
            props = unified;
        }
        if (!this.modalStack.includes(name)) {
            this.modalStack.push(name);
        }
        this.modalProps[name] = props;
    },

    _normalizeShareModal(name, props) {
        const data = props || {};
        if (name === 'shareResource') {
            return {
                type: data.type || 'note',
                id: data.id,
                name: data.name || data.title,
                discussionId: data.discussionId || data.discussion_id || null,
            };
        }
        if (name === 'shareDataStore' && data.store) {
            return {
                type: 'datastore',
                id: data.store.id,
                name: data.store.name,
            };
        }
        if (name === 'shareDiscussion' && (data.discussionId || data.id)) {
            return {
                type: 'discussion',
                id: data.discussionId || data.id,
                name: data.title || data.name || 'Untitled Discussion',
            };
        }
        return null;
    },

    closeModal(name = null) {
        if (name === null) {
            this.modalStack = [];
            this.modalProps = {};
            return;
        }

        // Legacy share modals were folded into shareUnified — accept their
        // close names as aliases so old callers don't leave the dialog stuck.
        if (['shareResource', 'shareDiscussion', 'shareDataStore'].includes(name)) {
            name = 'shareUnified';
        }

        if (name && this.activeModal !== name) {
            return;
        }
        if (this.modalStack.length > 0) {
            const closedModalName = this.modalStack.pop();
            delete this.modalProps[closedModalName];
        }
    },
    
    // Version Check & Changelog Logic
    async checkVersionUpdates() {
        try {
            const res = await apiClient.get('/api/public/version');
            const currentVer = res.data.version;
            this.appVersion = currentVer;

            const lastSeenVer = localStorage.getItem('lollms_last_seen_version');
            
            if (lastSeenVer !== currentVer) {
                try {
                    const changelogRes = await apiClient.get('/api/public/changelog', { params: { version: currentVer } });
                    this.openModal('whatsNext', { 
                        isUpdate: true, 
                        changelog: changelogRes.data 
                    });
                } catch(e) {
                     this.openModal('whatsNext', { 
                        isUpdate: true, 
                        changelog: { title: `Updated to v${currentVer}`, content: "Check the GitHub repository for detailed release notes." } 
                    });
                }
                
                localStorage.setItem('lollms_last_seen_version', currentVer);
            }
        } catch (e) {
            console.error("Version check failed", e);
        }
    },

    /**
     * Push a notification into the panel.
     *
     * @param {string} message
     * @param {string} [type='info']       'info' | 'success' | 'error' | 'warning' | 'broadcast'
     * @param {number} [duration=3000]     auto-dismiss ms; ignored when `persistent` is true
     * @param {boolean} [persistent=false] skip auto-dismiss
     * @param {string|null} [sender=null]  shown as "from <sender>" for broadcasts
     * @param {string|null} [icon=null]    reserved
     * @param {string|number|null} [stableId=null]  dedupe key. Repeated calls with the same
     *        stableId REPLACE the existing entry in-place instead of pushing a duplicate.
     *        Defaults to a randomly-generated id (i.e. no dedupe).
     * @param {{label?: string, route?: string}|null} [action=null]  optional deep-link action
     *        rendered as a pill in the notification body (e.g. "Open alerts").
     */
    addNotification(
        message,
        type = 'info',
        duration = 3000,
        persistent = false,
        sender = null,
        icon = null,
        stableId = null,
        action = null,
    ) {
        const id = stableId !== null && stableId !== undefined
            ? String(stableId)
            : Date.now() + Math.random();

        // Dedupe by stableId: replace the existing entry (bump it back to the
        // top of the stack) rather than stacking N identical alerts. This is
        // what collapses live WS deliveries, replays-on-login and retry bursts
        // into one durable panel entry.
        const existingIndex = this.notifications.findIndex((n) => n.id === id);
        if (existingIndex !== -1) {
            const existing = this.notifications[existingIndex];
            // Preserve the most actionable view of the alert: keep the newest
            // message/severity, keep the presence of action, but never drop a
            // previously-set persistent flag.
            this.notifications.splice(existingIndex, 1);
            this.notifications.push({
                ...existing,
                message,
                type,
                duration,
                persistent: persistent || existing.persistent,
                sender: sender ?? existing.sender,
                icon: icon ?? existing.icon,
                action: action ?? existing.action,
            });
        } else {
            this.notifications.push({ id, message, type, duration, persistent, sender, icon, action });
        }

        if (!persistent && duration > 0) {
            setTimeout(() => {
                this.removeNotification(id);
            }, duration);
        }

        // Every error notification is also recorded in the durable error log,
        // so it remains readable/copyable after the toast fades away.
        if (type === 'error') {
            this.logError(message);
        }
    },

    /**
     * Append a durable entry to the error log (persisted to localStorage).
     * Deduped against the last entry to avoid repeats; ring-bounded to 100.
     *
     * @param {string} message  human-readable summary
     * @param {string} [detail] optional technical detail / stack
     */
    logError(message, detail = '') {
        const text = String(message || '').trim();
        if (!text) return;
        const last = this.errorLog[0];
        if (last && last.message === text && last.detail === detail) return;

        const entry = {
            id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
            message: text,
            detail: detail ? String(detail) : '',
            at: new Date().toISOString(),
        };
        this.errorLog.unshift(entry);
        if (this.errorLog.length > 100) this.errorLog.length = 100;
        this._persistErrorLog();
    },

    /** Serialise one error entry (or all of them) as copyable text. */
    errorLogAsText(entry = null) {
        const fmt = (e) => `[${new Date(e.at).toLocaleString()}] ${e.message}${e.detail ? `\n${e.detail}` : ''}`;
        if (entry) return fmt(entry);
        return this.errorLog.map(fmt).join('\n---\n');
    },

    /** Remove one error entry or clear the whole log. */
    clearErrorLog(id = null) {
        this.errorLog = id === null ? [] : this.errorLog.filter(e => e.id !== id);
        this._persistErrorLog();
    },

    markErrorLogSeen() {
        this.errorLogSeen = this.errorLog.length;
        this._persistErrorLog();
    },

    _persistErrorLog() {
        try {
            localStorage.setItem('lollms-error-log', JSON.stringify({
                entries: this.errorLog,
                seen: this.errorLogSeen,
            }));
        } catch (e) {
            // Storage may be unavailable (private mode) — the log still lives in memory.
        }
    },

    _restoreErrorLog() {
        try {
            const raw = JSON.parse(localStorage.getItem('lollms-error-log') || 'null');
            if (raw && Array.isArray(raw.entries)) {
                this.errorLog = raw.entries.slice(0, 100);
                this.errorLogSeen = Number(raw.seen) || 0;
            }
        } catch (e) { /* corrupted storage — start clean */ }
    },

    removeNotification(id) {
        this.notifications = this.notifications.filter(n => n.id !== id);
    },
    
    setTheme(theme) {
        this.currentTheme = theme;
        localStorage.setItem('lollms-theme', theme);
        document.documentElement.classList.toggle('dark', theme === 'dark');
    },

    setVibe(vibe) {
        const root = document.documentElement;
        if (!root) return;

        root.style.transition = 'none';

        // Cleanup: Remove all existing vibe classes
        const currentClasses = Array.from(root.classList).filter(c => c.startsWith('vibe-'));
        currentClasses.forEach(c => root.classList.remove(c));
        
        // Reset all CSS variables to ensure a clean slate
        const varsToClear = [
            '--brand-primary', '--brand-primary-hover', '--brand-accent',
            '--brand-bg-app', '--brand-bg-card', '--brand-bg-elevated',
            '--brand-bg-overlay', '--brand-bg-sidebar', '--brand-bg-hover',
            '--brand-text-main', '--brand-text-dim', '--brand-text-on-primary',
            '--brand-border-main', '--brand-border-muted', '--brand-border-strong',
            '--brand-input-bg', '--brand-input-border'
        ];
        
        varsToClear.forEach(varName => {
            root.style.removeProperty(varName);
        });

        // Reset effect attribute
        root.removeAttribute('data-effect');

        this.currentVibe = vibe;
        this.currentCustomTheme = null;
        localStorage.setItem('lollms-vibe', vibe);
        localStorage.removeItem('lollms-custom-theme');

        const sanitizedVibe = String(vibe).replace(/[^a-zA-Z0-9-]/g, '');
        const targetVibe = sanitizedVibe === 'default' ? 'indigo' : sanitizedVibe;

        if (targetVibe) {
            root.classList.add(`vibe-${targetVibe}`);
        }

        requestAnimationFrame(() => {
            root.style.transition = 'background-color 0.3s cubic-bezier(0.4, 0, 0.2, 1), color 0.3s cubic-bezier(0.4, 0, 0.2, 1)';
            window.dispatchEvent(new Event('resize'));
        });

        console.log(`[UI] Vibe ${targetVibe} applied.`);
    },

    setEffect(effect) {
        const root = document.documentElement;
        if (effect === 'default' || effect === 'none') {
            root.removeAttribute('data-effect');
            localStorage.removeItem('lollms-effect');
        } else {
            root.setAttribute('data-effect', effect);
            localStorage.setItem('lollms-effect', effect);
        }
        this.currentEffect = effect;
        console.log(`[UI] Effect applied: ${effect}`);
    },

    setCustomTheme(themeData) {
        const root = document.documentElement;
        this.currentCustomTheme = themeData;
        this.currentVibe = 'custom';
        localStorage.setItem('lollms-vibe', 'custom');
        localStorage.setItem('lollms-custom-theme', JSON.stringify(themeData));

        // Remove preset vibe classes to ensure a clean slate
        const vibeClasses = Array.from(root.classList).filter(c => c.startsWith('vibe-'));
        vibeClasses.forEach(c => root.classList.remove(c));

        // Apply CSS variables directly (Inline styles have highest specificity)
        Object.entries(themeData.colors).forEach(([key, value]) => {
            // Handle camelCase conversion automatically by regex replacement
            const cssVar = `--brand-${key.replace(/([A-Z])/g, '-$1').toLowerCase()}`;
            root.style.setProperty(cssVar, value);
        });

        // Apply Radius/Effect variables
        if (themeData.radius !== undefined) {
            root.style.setProperty('--effect-radius-md', `${themeData.radius}rem`);
            // Map large radius to lg/sm defaults
            root.style.setProperty('--effect-radius-lg', `${themeData.radius * 1.5}rem`);
            root.style.setProperty('--effect-radius-sm', `${themeData.radius * 0.5}rem`);
        }
        
        if (themeData.borderStrength !== undefined) {
            root.style.setProperty('--effect-border-width', `${themeData.borderStrength}px`);
        }
        
        if (themeData.cardOpacity !== undefined) {
            root.style.setProperty('--effect-surface-opacity', `${themeData.cardOpacity}%`);
        }

        // Trigger reflow
        requestAnimationFrame(() => {
            window.dispatchEvent(new Event('resize'));
        });

        console.log('[UI] Custom theme applied:', themeData.name);
    },

    resetCustomTheme() {
        this.currentCustomTheme = null;
        localStorage.removeItem('lollms-custom-theme');
        this.setVibe('default');
    },

    toggleTheme() {
        this.setTheme(this.currentTheme === 'light' ? 'dark' : 'light');
    },

    initializeTheme() {
        // Apply base theme first
        const theme = localStorage.getItem('lollms-theme') || 'light';
        this.setTheme(theme);

        // Apply Vibe & Effect second
        const savedVibe = localStorage.getItem('lollms-vibe') || 'default';
        const savedEffect = localStorage.getItem('lollms-effect') || 'default';
        
        if (savedVibe !== 'custom' && !localStorage.getItem('lollms-custom-theme')) {
             this.setVibe(savedVibe);
        }
        
        if (savedEffect !== 'default') {
             this.setEffect(savedEffect);
        }
    },

    setLanguage(langCode) {
        this.currentLanguage = langCode;
        localStorage.setItem('lollms-language', langCode);
    },

    openImageViewer(payload) {
        let list = [];
        let index = 0;

        if (typeof payload === 'string') {
            list = [{ src: payload, prompt: '' }];
            index = 0;
        } else if (payload && typeof payload === 'object') {
            if (Array.isArray(payload.imageList) && payload.imageList.length > 0) {
                list = payload.imageList;
                index = typeof payload.startIndex === 'number' ? payload.startIndex : 0;
            } else if (payload.src) {
                list = [{ src: payload.src, prompt: payload.prompt || '', thumbnail: payload.thumbnail || payload.src }];
                index = 0;
            }
        }

        if (index < 0 || (list.length > 0 && index >= list.length)) {
            index = 0;
        }

        // Reassign with a fresh object state to ensure all computed/watch dependencies trigger
        this.imageViewer = {
            isOpen: true,
            imageList: list,
            startIndex: index,
        };
    },

    closeImageViewer() {
        this.imageViewer = {
            isOpen: false,
            imageList: [],
            startIndex: 0,
        };
    },
    
    openSlideshow({ slides, startIndex = 0, title = 'Slideshow', messageId = null }) {
        this.slideshow.slides = slides || [];
        this.slideshow.startIndex = startIndex;
        this.slideshow.title = title;
        this.slideshow.messageId = messageId;
        this.slideshow.isOpen = true;
    },
    
    setSlideshowIndex(index) {
        this.slideshow.startIndex = index;
    },

    closeSlideshow() {
        this.slideshow.isOpen = false;
        setTimeout(() => {
            this.slideshow.slides = [];
            this.slideshow.messageId = null;
        }, 300);
    },

    showConfirmation(options) {
        return new Promise((resolve) => {
            this.confirmationOptions = {
                title: options.title || 'Are you sure?',
                message: options.message || 'This action cannot be undone.',
                confirmText: options.confirmText || 'Confirm',
                cancelText: options.cancelText || 'Cancel',
                onConfirm: (value) => {
                    resolve({ confirmed: true, value: value });
                    this.closeModal("confirmation");
                },
                onCancel: () => {
                    resolve({ confirmed: false, value: null });
                    this.closeModal("confirmation");
                },
                inputType: options.inputType || null,
                inputOptions: options.inputOptions || [],
                inputValue: options.inputValue !== undefined ? options.inputValue : null,
            };
            this.openModal("confirmation");
        });
    },

    confirmAction(value) {
        if (this.confirmationOptions.onConfirm) {
            this.confirmationOptions.onConfirm(value);
        }
    },

    cancelAction() {
        if (this.confirmationOptions.onCancel) {
            this.confirmationOptions.onCancel();
        }
    },

    async fetchLanguages() {
        try {
            const response = await apiClient.get('/api/languages/');
            this.availableLanguages = response.data;
        } catch (error) {
            this.availableLanguages = { en: 'English' };
        }
    },
    
    async fetchKeywords() {
        if (this.keywords.length > 0) return;
        try {
            const response = await apiClient.get('/api/help/keywords');
            this.keywords = response.data;
        } catch (error) {
            console.error("Failed to fetch keywords:", error);
        }
    },

    isModalOpen(name) {
        return this.activeModal === name;
    },

    openGeneratePersonalityModal() {
        this.openModal('generatePersonality');
    },

    setEmailModalState(subject, body, backgroundColor='#f4f4f8', sendAsText=false) {
        this.emailModalSubject = subject;
        this.emailModalBody = body;
        this.emailModalBackgroundColor = backgroundColor;
        this.emailModalSendAsText = sendAsText;
    },

    toggleSidebarPin() {
        this.isSidebarPinned = !this.isSidebarPinned;
        localStorage.setItem('lollms-sidebar-pinned', this.isSidebarPinned ? 'true' : 'false');
        if (this.isSidebarPinned) {
            this.openSidebar();
            this.addNotification('Sidebar pinned: auto-collapse disabled.', 'info', 2000);
        } else {
            this.addNotification('Sidebar unpinned: auto-collapses on inactivity.', 'info', 2000);
        }
    },

    toggleSidebar() {
        this.isSidebarOpen = !this.isSidebarOpen;
        localStorage.setItem('lollms-sidebar-open', this.isSidebarOpen);
    },

    openSidebar() {
        this.isSidebarOpen = true;
        localStorage.setItem('lollms-sidebar-open', 'true');
    },

    closeSidebar(force = false) {
        if (this.isSidebarPinned && !force) {
            return;
        }
        this.isSidebarOpen = false;
        localStorage.setItem('lollms-sidebar-open', 'false');
    },

    initializeSidebarState() {
        const storedState = localStorage.getItem('lollms-sidebar-open');
        if (storedState !== null) {
            try {
                this.isSidebarOpen = JSON.parse(storedState);
            } catch (e) {
                this.isSidebarOpen = window.innerWidth > 768;
            }
        } else {
            this.isSidebarOpen = window.innerWidth > 768;
        }
    },
    
    toggleDataZone() {
        this.isDataZoneVisible = !this.isDataZoneVisible;
        if (!this.isDataZoneVisible) {
            this.isDataZoneExpanded = false;
        }
    },

    toggleDataZoneExpansion() {
        this.isDataZoneExpanded = !this.isDataZoneExpanded;
    },

    openWorkspaceArtefact(artefactTitle) {
        if (!artefactTitle) return;
        this.isDataZoneVisible = true;
        this.activeSplitArtefactTitle = artefactTitle;
        this.dataZoneTab = 'workspace';
    },

    setPageTitle({ title, icon = null }) {
        this.pageTitle = title;
        this.pageTitleIcon = icon ? markRaw(icon) : null;
    },

    setMaintenanceMode(enabled, message = "") {
        this.isMaintenanceMode = enabled;
        this.maintenanceMessage = message;
        if (!enabled) {
            this.closeModal();
        }
    },

    setConnectionLost(status) {
        this.isConnectionLost = status;
    }
  }
});
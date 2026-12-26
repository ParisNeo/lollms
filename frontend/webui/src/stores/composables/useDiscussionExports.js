// frontend/webui/src/stores/composables/useDiscussionExports.js
import apiClient from '../../services/api';

export function useDiscussionExports(state, stores, getActions) {
    const { currentDiscussionId, messages, discussions } = state;

    const uiStore = {
        addNotification(...args) { return stores.uiStore.addNotification(...args); },
        showConfirmation(...args) { return stores.uiStore.showConfirmation(...args); },
        copyToClipboard(...args) { return stores.uiStore.copyToClipboard(...args); }
    };
    const authStore = {
        get user() { return stores.authStore.user; }
    };

    async function exportDiscussions(discussionIds) {
        uiStore.addNotification('Preparing export...', 'info');
        try {
            const response = await apiClient.post('/api/discussions/export', { discussion_ids: discussionIds.length > 0 ? discussionIds : null }, { responseType: 'blob' });
            const blob = new Blob([response.data], { type: 'application/json' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `lollms_export_${authStore.user?.username}_${new Date().toISOString().replace(/[:.]/g, '-')}.json`;
            document.body.appendChild(a); a.click(); document.body.removeChild(a);
            URL.revokeObjectURL(url);
            uiStore.addNotification('Export successful!', 'success');
        } catch (error) { console.error("Export failed:", error); }
    }

    async function exportCodeToZip(discussionId) {
        if (!discussionId) return;
        uiStore.addNotification('Preparing code export...', 'info');
        try {
            const response = await apiClient.get(`/api/discussions/${discussionId}/export-code`, { responseType: 'blob' });
            const blob = new Blob([response.data], { type: 'application/zip' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            const contentDisposition = response.headers['content-disposition'];
            let filename = `code_export_${discussionId.substring(0, 8)}.zip`;
            if (contentDisposition) {
                const filenameMatch = contentDisposition.match(/filename="(.+)"/);
                if (filenameMatch && filenameMatch[1]) filename = filenameMatch[1];
            }
            a.download = filename;
            document.body.appendChild(a); a.click(); document.body.removeChild(a);
            URL.revokeObjectURL(url);
        } catch (error) {
            // Error handling for blob responses
        }
    }

    async function exportMessageCodeToZip({ content, title }) {
        if (!content || !content.includes('```')) {
            uiStore.addNotification('No code blocks found in this message.', 'info');
            return;
        }
        uiStore.addNotification('Preparing code export...', 'info');
        try {
            const response = await apiClient.post('/api/discussions/export-message-code', { content, discussion_title: title }, { responseType: 'blob' });
            const blob = new Blob([response.data], { type: 'application/zip' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            const contentDisposition = response.headers['content-disposition'];
            let filename = `code_export_${title.replace(/\s/g, '_')}.zip`;
            if (contentDisposition) {
                const filenameMatch = contentDisposition.match(/filename="(.+)"/);
                if (filenameMatch && filenameMatch) filename = filenameMatch;
            }
            a.download = filename;
            document.body.appendChild(a); a.click(); document.body.removeChild(a);
            URL.revokeObjectURL(url);
        } catch (error) {
            // Error handling
        }
    }

    async function exportMessage({ discussionId, messageId, format }) {
        uiStore.addNotification(`Exporting message as ${format.toUpperCase()}...`, 'info');
        try {
            const response = await apiClient.post(`/api/discussions/${discussionId}/messages/${messageId}/export`, { format }, { responseType: 'blob' });
            const blob = new Blob([response.data], { type: response.headers['content-type'] });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            let finalFilename = `message_export.${format}`;
            const contentDisposition = response.headers['content-disposition'];
            if (contentDisposition) {
                const filenameMatch = contentDisposition.match(/filename="(.+)"/);
                if (filenameMatch && filenameMatch[1]) finalFilename = filenameMatch[1];
            }
            a.download = finalFilename;
            document.body.appendChild(a); a.click(); document.body.removeChild(a);
            URL.revokeObjectURL(url);
        } catch (error) {
            console.error("Message export failed:", error);
            uiStore.addNotification(error.response?.data?.detail || 'Failed to export message.', 'error');
        }
    }

    async function exportRawContent({ content, format, filename }) {
        uiStore.addNotification(`Exporting content as ${format.toUpperCase()}...`, 'info');

        // --- Process Mermaid Blocks for Static Export ---
        let processedContent = content;
        if (content && content.includes('```mermaid')) {
            try {
                const mermaid = (await import('mermaid')).default;
                const mermaidRegex = /```mermaid\n([\s\S]*?)```/g;
                let match;
                const replacements = [];

                while ((match = mermaidRegex.exec(content)) !== null) {
                    const rawCode = match[1].trim();
                    const id = `mermaid-export-${Math.random().toString(36).substr(2, 9)}`;
                    // Render to SVG
                    const { svg } = await mermaid.render(id, rawCode);
                    const b64 = btoa(unescape(encodeURIComponent(svg)));
                    replacements.push({
                        raw: match[0],
                        replacement: `![Mermaid Diagram](data:image/svg+xml;base64,${b64})`
                    });
                }

                for (const r of replacements) {
                    processedContent = processedContent.replace(r.raw, r.replacement);
                }
            } catch (err) {
                console.error("Mermaid export rendering failed:", err);
            }
        }

        try {
            const useContent = processedContent;
            const response = await apiClient.post(`/api/files/export-content`, { 
                content: useContent, 
                format,
                filename: filename || 'export'
            }, { responseType: 'blob' });
            const blob = new Blob([response.data], { type: response.headers['content-type'] });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            let finalFilename = `export.${format}`;
            const contentDisposition = response.headers['content-disposition'];
            if (contentDisposition) {
                const filenameMatch = contentDisposition.match(/filename="(.+)"/);
                if (filenameMatch && filenameMatch[1]) finalFilename = filenameMatch[1];
            }
            a.download = finalFilename;
            document.body.appendChild(a); a.click(); document.body.removeChild(a);
            URL.revokeObjectURL(url);
        } catch (error) {
            console.error("Content export failed:", error);
            uiStore.addNotification(error.response?.data?.detail || 'Failed to export content.', 'error');
        }
    }

    async function compileLatexCode({ code }) {
        if (!currentDiscussionId.value) {
            uiStore.addNotification('No active discussion selected.', 'error');
            throw new Error('No active discussion.');
        }
        try {
            const response = await apiClient.post(`/api/discussions/${currentDiscussionId.value}/compile-latex`, { code });
            if (response.data.pdf_b64) {
                uiStore.addNotification('LaTeX compiled successfully!', 'success');
            }
            return response.data;
        } catch (error) {
            const errorData = error.response?.data;
            const errorMessage = errorData?.error || 'LaTeX compilation failed.';
            const errorLogs = errorData?.logs || 'No logs available.';
            uiStore.addNotification(errorMessage, 'error');
            throw { message: errorMessage, logs: errorLogs };
        }
    }
    
    async function pruneDiscussions() {
        const confirmed = await uiStore.showConfirmation({
            title: 'Prune Empty Discussions',
            message: 'This will permanently delete all of your discussions that contain one message or fewer. This action cannot be undone.',
            confirmText: 'Prune Discussions',
        });

        if (confirmed) {
            try {
                const response = await apiClient.post('/api/discussions/prune');
                tasksStore.addTask(response.data);
                uiStore.addNotification('Discussion pruning has started.', 'info');
            } catch (error) {
                console.error("Failed to start discussion pruning task:", error);
            }
        }
    }
    async function copyDiscussionAsMarkdown(discussionId = null) {
        const idToUse = discussionId || currentDiscussionId.value;
        if (!idToUse) {
            uiStore.addNotification('No discussion selected.', 'warning');
            return;
        }

        try {
            // Use the dedicated Markdown exporter: `/export_context` returns the
            // whole rendered system prompt (artefacts, workspace tree, token
            // annotations - ~340 KB on a long chat), not the conversation the
            // user expects to paste.
            const response = await apiClient.get(`/api/discussions/${idToUse}/export_markdown`);
            let markdownContent = response.data;
            if (markdownContent && typeof markdownContent === 'object') {
                markdownContent = markdownContent.markdown ?? '';
            }
            if (typeof markdownContent !== 'string') {
                markdownContent = JSON.stringify(markdownContent, null, 2);
            }
            if (!markdownContent || !markdownContent.trim()) {
                throw new Error("Empty markdown returned from backend");
            }
            await uiStore.copyToClipboard(markdownContent, 'Full discussion copied as Markdown!');
        } catch (error) {
            console.warn("Falling back to active messages for Markdown copy:", error);
            const activeMsgs = messages.value || [];
            if (activeMsgs.length > 0) {
                const scrubImages = (text) => String(text || '')
                    .replace(/!\[([^\]]*)\]\(\s*data:image\/[^)\s]+\s*\)/g, (_, alt) => `![${alt || 'image'}](image)`)
                    .replace(/data:image\/[^\s)"']+/g, '[image]')
                    .replace(/<img\b[^>]*>/gi, '[image]');
                const mdParts = activeMsgs
                    .filter(m => m.content && m.sender_type !== 'system')
                    .map(m => `### ${m.sender_type === 'user' ? (m.sender || 'User') : (m.sender || 'Assistant')}\n\n${scrubImages(m.content)}`);
                const fullMd = mdParts.join('\n\n---\n\n');
                await uiStore.copyToClipboard(fullMd, 'Full discussion copied as Markdown!');
            } else {
                uiStore.addNotification('No discussion content to copy.', 'warning');
            }
        }
    }
    return {
        exportDiscussions,
        exportCodeToZip,
        exportMessageCodeToZip,
        exportMessage,
        exportRawContent,
        compileLatexCode,
        pruneDiscussions,
        copyDiscussionAsMarkdown
    };
}
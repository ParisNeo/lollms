import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import apiClient from '../services/api';
import { useUiStore } from './ui';
import { useAuthStore } from './auth';

export const useSocialStore = defineStore('social', () => {
    // --- STATE ---
    const friends = ref([]);
    const pendingFriendRequests = ref([]);
    const blockedUsers = ref([]);
    const isLoadingFriends = ref(false);
    const feedPosts = ref([]);
    const profiles = ref({});
    const userPosts = ref({});
    const isLoadingFeed = ref(false);
    const isLoadingProfile = ref(false);
    const isLoadingRequests = ref(false);
    const isLoadingBlocked = ref(false);
    const comments = ref({});
    const isLoadingComments = ref({});

    // Theme & Tag state
    const themes = ref([]);
    const tags = ref([]);
    const activeTheme = ref(null);
    const activeTag = ref(null);
    const searchQuery = ref('');
    const searchResults = ref([]);
    const isSearching = ref(false);

    // --- X-style timeline state ---
    const feedTab = ref('for_you');        // 'for_you' | 'following' | 'latest'
    const feedCursor = ref(null);           // ISO timestamp of the oldest loaded post
    const hasMoreFeed = ref(true);
    const isLoadingMore = ref(false);
    const newPostsQueue = ref([]);          // posts that arrived while scrolled away

    // --- X-style engagement / social state ---
    const bookmarks = ref([]);
    const isLoadingBookmarks = ref(false);
    const notifications = ref([]);
    const unreadNotifications = ref(0);
    const isLoadingNotifications = ref(false);
    const trending = ref([]);
    const isLoadingTrending = ref(false);
    const suggestions = ref([]);
    const socialProfiles = ref({});
    const isLoadingSocialProfile = ref(false);
    const viewedPostIds = new Set();

    // Social Groups State
    const socialGroups = ref([]);
    const isLoadingGroups = ref(false);
    const activeGroupDetails = ref(null);
    const isLoadingGroupDetails = ref(false);
    const groupFeedPosts = ref([]);
    const isLoadingGroupFeed = ref(false);

    // Chat State
    const conversations = ref([]); 
    const activeConversations = ref({}); 
    const activeConversationId = ref(null); 
    const typingUsers = ref({}); // { [convoId/partnerId]: { username, timer } }
    const isLoadingConversations = ref(false);
    const isLoadingMessages = ref(false);

    // --- GETTERS ---
    const getPostsByUsername = computed(() => (username) => userPosts.value[username] || []);
    const getActiveConversation = computed(() => (userId) => activeConversations.value[userId]);
    const getCommentsForPost = computed(() => (postId) => {
        if (comments.value[postId]) return comments.value[postId];
        const postInFeed = feedPosts.value.find(p => p.id === postId);
        if (postInFeed && postInFeed.comments) return postInFeed.comments;
        for (const username in userPosts.value) {
             const postInProfile = userPosts.value[username].find(p => p.id === postId);
             if (postInProfile && postInProfile.comments) return postInProfile.comments;
        }
        return null;
    });
    const friendRequestCount = computed(() => pendingFriendRequests.value.length);
    const totalUnreadDms = computed(() => {
        return conversations.value.reduce((total, c) => total + (c.unread_count || 0), 0);
    });

    // --- ACTIONS ---
    async function searchForMentions(query) {
        try {
            // Using the specialized social mentions endpoint for better context (friends, bot, etc.)
            const response = await apiClient.get('/api/social/mentions/search', { params: { q: query || '' } });
            return response.data || [];
        } catch (error) {
            console.error("Failed to search for mentions:", error);
            return [];
        }
    }

    // -- Friendship, Requests & Blocks --
    async function fetchFriends() {
        isLoadingFriends.value = true;
        try {
            const response = await apiClient.get('/api/friends');
            friends.value = response.data || [];
        } catch (error) {
            console.error("Failed to fetch friends:", error);
            friends.value = [];
        } finally {
            isLoadingFriends.value = false;
        }
    }

    // -- Social Groups Actions --
    async function fetchSocialGroups() {
        isLoadingGroups.value = true;
        try {
            const response = await apiClient.get('/api/groups');
            socialGroups.value = response.data || [];
        } catch (error) {
            console.error("Failed to fetch social groups:", error);
            socialGroups.value = [];
        } finally {
            isLoadingGroups.value = false;
        }
    }

    async function createSocialGroup(groupData) {
        const uiStore = useUiStore();
        try {
            const response = await apiClient.post('/api/groups', groupData);
            socialGroups.value.push(response.data);
            uiStore.addNotification(`Group "${response.data.displayName || response.data.display_name}" created successfully.`, 'success');
            return response.data;
        } catch (error) {
            console.error("Failed to create social group:", error);
            uiStore.addNotification("Failed to create group.", "error");
            throw error;
        }
    }

    async function fetchSocialGroupDetails(groupId) {
        isLoadingGroupDetails.value = true;
        try {
            const response = await apiClient.get(`/api/groups/${groupId}`);
            activeGroupDetails.value = response.data;
            return response.data;
        } catch (error) {
            console.error(`Failed to fetch details for group ${groupId}:`, error);
            activeGroupDetails.value = null;
            throw error;
        } finally {
            isLoadingGroupDetails.value = false;
        }
    }

    async function updateSocialGroup(groupId, groupData) {
        const uiStore = useUiStore();
        try {
            const response = await apiClient.put(`/api/groups/${groupId}`, groupData);
            activeGroupDetails.value = response.data;
            const idx = socialGroups.value.findIndex(g => g.id === groupId);
            if (idx !== -1) {
                socialGroups.value[idx] = response.data;
            }
            uiStore.addNotification("Group settings updated.", "success");
            return response.data;
        } catch (error) {
            console.error(`Failed to update group ${groupId}:`, error);
            uiStore.addNotification("Failed to update group.", "error");
            throw error;
        }
    }

    async function deleteSocialGroup(groupId) {
        const uiStore = useUiStore();
        try {
            await apiClient.delete(`/api/groups/${groupId}`);
            socialGroups.value = socialGroups.value.filter(g => g.id !== groupId);
            if (activeGroupDetails.value?.id === groupId) {
                activeGroupDetails.value = null;
            }
            uiStore.addNotification("Group deleted successfully.", "success");
        } catch (error) {
            console.error(`Failed to delete group ${groupId}:`, error);
            uiStore.addNotification("Failed to delete group.", "error");
            throw error;
        }
    }

    async function addMemberToSocialGroup(groupId, userId) {
        const uiStore = useUiStore();
        try {
            const response = await apiClient.post(`/api/groups/${groupId}/members`, { user_id: userId });
            activeGroupDetails.value = response.data;
            uiStore.addNotification("Member added to group.", "success");
            return response.data;
        } catch (error) {
            console.error(`Failed to add member to group ${groupId}:`, error);
            uiStore.addNotification("Failed to add member.", "error");
            throw error;
        }
    }

    async function removeMemberFromSocialGroup(groupId, userId) {
        const uiStore = useUiStore();
        try {
            const response = await apiClient.delete(`/api/groups/${groupId}/members/${userId}`);
            activeGroupDetails.value = response.data;
            uiStore.addNotification("Member removed from group.", "success");
            return response.data;
        } catch (error) {
            console.error(`Failed to remove member from group ${groupId}:`, error);
            uiStore.addNotification("Failed to remove member.", "error");
            throw error;
        }
    }

    async function fetchSocialGroupFeed(groupId) {
        isLoadingGroupFeed.value = true;
        try {
            const response = await apiClient.get(`/api/groups/${groupId}/feed`);
            groupFeedPosts.value = response.data || [];
        } catch (error) {
            console.error(`Failed to fetch feed for group ${groupId}:`, error);
            groupFeedPosts.value = [];
        } finally {
            isLoadingGroupFeed.value = false;
        }
    }

    async function fetchPendingRequests() {
        isLoadingRequests.value = true;
        try {
            const response = await apiClient.get('/api/friends/requests/pending');
            pendingFriendRequests.value = response.data;
        } catch (error) {
            console.error("Failed to fetch pending friend requests:", error);
        } finally {
            isLoadingRequests.value = false;
        }
    }
    
    async function fetchBlockedUsers() {
        isLoadingBlocked.value = true;
        try {
            const response = await apiClient.get('/api/friends/blocked');
            blockedUsers.value = response.data;
        } catch (error) {
            console.error("Failed to fetch blocked users:", error);
            blockedUsers.value = [];
        } finally {
            isLoadingBlocked.value = false;
        }
    }
    
    async function fetchUserProfile(username) {
        isLoadingProfile.value = true;
        try {
            const response = await apiClient.get(`/api/users/${username}`);
            profiles.value[username] = response.data;
        } catch (error) {
            console.error(`Failed to fetch profile for ${username}:`, error);
            profiles.value[username] = null;
        } finally {
            isLoadingProfile.value = false;
        }
    }

    async function sendFriendRequest(targetUsername) {
        try {
            await apiClient.post(`/api/friends/request`, { target_username: targetUsername });
            useUiStore().addNotification('Friend request sent!', 'success');
        } catch (error) {
            throw error;
        }
    }

    async function acceptFriendRequest(friendshipId) {
        try {
            await apiClient.put(`/api/friends/requests/${friendshipId}`, { action: "accept" });
            useUiStore().addNotification(`Friend request accepted!`, 'success');
            await Promise.all([fetchFriends(), fetchPendingRequests()]);
        } catch (error) {
            throw error;
        }
    }
    
    async function rejectFriendRequest(friendshipId) {
        try {
            await apiClient.put(`/api/friends/requests/${friendshipId}`, { action: "reject" });
            useUiStore().addNotification(`Friend request rejected.`, 'info');
            pendingFriendRequests.value = pendingFriendRequests.value.filter(req => req.friendship_id !== friendshipId);
        } catch (error) {
            throw error;
        }
    }
    
    async function removeFriend(friendUserId) {
        try {
            await apiClient.delete(`/api/friends/${friendUserId}`);
            useUiStore().addNotification('Friend removed.', 'info');
            await fetchFriends();
        } catch (error) {
           throw error;
        }
    }

    async function blockUser(userId) {
        try {
            await apiClient.put(`/api/friends/block/${userId}`);
            useUiStore().addNotification('User blocked successfully.', 'success');
            await Promise.all([fetchFriends(), fetchPendingRequests(), fetchBlockedUsers()]);
        } catch (error) {
            throw error;
        }
    }

    async function unblockUser(userId) {
        try {
            await apiClient.put(`/api/friends/unblock/${userId}`);
            useUiStore().addNotification('User unblocked.', 'success');
            await fetchBlockedUsers();
        } catch (error) {
            throw error;
        }
    }

    // -- Post & Comment Actions --
    /**
     * Fetches the main timeline.
     * @param {Object} opts
     * @param {string} [opts.tab]  'for_you' | 'following' | 'latest'
     * @param {boolean} [opts.append]  append to existing feed (infinite scroll)
     */
    async function fetchFeed({ tab = feedTab.value, append = false } = {}) {
        if (append) {
            if (isLoadingMore.value || !hasMoreFeed.value) return;
            isLoadingMore.value = true;
        } else {
            isLoadingFeed.value = true;
            feedTab.value = tab;
        }
        try {
            const params = { tab, limit: 50 };
            if (append && feedCursor.value) params.before = feedCursor.value;
            const response = await apiClient.get('/api/social/feed', { params });
            const page = Array.isArray(response.data) ? response.data : [];

            if (append) {
                const existingIds = new Set(feedPosts.value.map(p => String(p.id)));
                const fresh = page.filter(p => !existingIds.has(String(p.id)));
                feedPosts.value = [...feedPosts.value, ...fresh];
            } else {
                feedPosts.value = page;
                newPostsQueue.value = [];
            }

            // Advance cursor to the oldest post timestamp we now hold.
            if (page.length > 0) {
                const oldest = page[page.length - 1]?.created_at || null;
                if (oldest) feedCursor.value = oldest;
            }
            hasMoreFeed.value = page.length >= 50;
        } catch (error) {
            console.error("Failed to fetch main feed:", error);
        } finally {
            isLoadingFeed.value = false;
            isLoadingMore.value = false;
        }
    }

    /** Loads the next page of the active timeline. */
    async function loadMoreFeed() {
        return fetchFeed({ tab: feedTab.value, append: true });
    }

    /** Switches the active timeline tab and reloads. */
    async function setFeedTab(tab) {
        if (feedTab.value === tab && feedPosts.value.length > 0) return;
        feedCursor.value = null;
        hasMoreFeed.value = true;
        await fetchFeed({ tab, append: false });
    }

    /** Registers a one-time impression on a post (fire-and-forget). */
    async function registerPostView(postId) {
        if (!postId || viewedPostIds.has(postId)) return;
        viewedPostIds.add(postId);
        try {
            await apiClient.post(`/api/social/posts/${postId}/view`);
        } catch (error) {
            // Impressions are best-effort; never surface an error to the user.
        }
    }

    /** Toggles a native repost (boost) with optimistic UI. */
    async function toggleRepost(postId) {
        const post = _findPostEverywhere(postId);
        if (!post) return;
        const original = post.has_reposted;
        post.has_reposted = !original;
        post.repost_count = Math.max(0, (post.repost_count || 0) + (original ? -1 : 1));
        try {
            if (original) {
                await apiClient.delete(`/api/social/posts/${postId}/repost`);
            } else {
                await apiClient.post(`/api/social/posts/${postId}/repost`);
                useUiStore().addNotification('Reposted to your followers.', 'success');
            }
        } catch (error) {
            post.has_reposted = original;
            post.repost_count = Math.max(0, (post.repost_count || 0) + (original ? 1 : -1));
            useUiStore().addNotification("Couldn't update repost status.", 'error');
        }
    }

    /** Toggles a bookmark with optimistic UI. */
    async function toggleBookmark(postId) {
        const post = _findPostEverywhere(postId);
        if (!post) return;
        const original = post.has_bookmarked;
        post.has_bookmarked = !original;
        post.bookmark_count = Math.max(0, (post.bookmark_count || 0) + (original ? -1 : 1));
        try {
            if (original) {
                await apiClient.delete(`/api/social/posts/${postId}/bookmark`);
            } else {
                await apiClient.post(`/api/social/posts/${postId}/bookmark`);
                useUiStore().addNotification('Saved to your bookmarks.', 'success');
            }
        } catch (error) {
            post.has_bookmarked = original;
            post.bookmark_count = Math.max(0, (post.bookmark_count || 0) + (original ? 1 : -1));
            useUiStore().addNotification("Couldn't update bookmark.", 'error');
        }
    }

    /** Internal helper: locate a post in any loaded collection. */
    function _findPostEverywhere(postId) {
        return (
            feedPosts.value.find(p => p.id === postId) ||
            searchResults.value.find(p => p.id === postId) ||
            bookmarks.value.find(p => p.id === postId) ||
            Object.values(userPosts.value).flat().find(p => p.id === postId) ||
            null
        );
    }

    async function fetchBookmarks() {
        isLoadingBookmarks.value = true;
        try {
            const response = await apiClient.get('/api/social/bookmarks');
            bookmarks.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            console.error("Failed to fetch bookmarks:", error);
            bookmarks.value = [];
        } finally {
            isLoadingBookmarks.value = false;
        }
    }

    async function fetchNotifications() {
        isLoadingNotifications.value = true;
        try {
            const response = await apiClient.get('/api/social/notifications');
            notifications.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            console.error("Failed to fetch social notifications:", error);
        } finally {
            isLoadingNotifications.value = false;
        }
    }

    async function fetchUnreadNotificationCount() {
        try {
            const response = await apiClient.get('/api/social/notifications/unread-count');
            unreadNotifications.value = response.data?.count || 0;
        } catch (error) {
            // Non-critical badge fetch.
        }
    }

    async function markNotificationsRead() {
        try {
            await apiClient.post('/api/social/notifications/read');
            unreadNotifications.value = 0;
            notifications.value = notifications.value.map(n => ({ ...n, is_read: true }));
        } catch (error) {
            console.error("Failed to mark notifications read:", error);
        }
    }

    async function fetchTrending() {
        isLoadingTrending.value = true;
        try {
            const response = await apiClient.get('/api/social/trending');
            trending.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            console.error("Failed to fetch trending topics:", error);
        } finally {
            isLoadingTrending.value = false;
        }
    }

    async function fetchSuggestions() {
        try {
            const response = await apiClient.get('/api/social/suggestions');
            suggestions.value = Array.isArray(response.data) ? response.data : [];
        } catch (error) {
            console.error("Failed to fetch follow suggestions:", error);
        }
    }

    async function fetchSocialProfile(username) {
        isLoadingSocialProfile.value = true;
        try {
            const response = await apiClient.get(`/api/social/profile/${username}`);
            socialProfiles.value[username] = response.data;
            return response.data;
        } catch (error) {
            console.error(`Failed to fetch social profile for ${username}:`, error);
            socialProfiles.value[username] = null;
            return null;
        } finally {
            isLoadingSocialProfile.value = false;
        }
    }

    /** Toggles a like on a comment with optimistic UI. */
    async function toggleCommentLike({ commentId, postId }) {
        const list = getCommentsForPost.value(postId) || [];
        const comment = list.find(c => c.id === commentId);
        if (!comment) return;
        const original = comment.has_liked;
        comment.has_liked = !original;
        comment.like_count = Math.max(0, (comment.like_count || 0) + (original ? -1 : 1));
        try {
            if (original) {
                await apiClient.delete(`/api/social/comments/${commentId}/like`);
            } else {
                await apiClient.post(`/api/social/comments/${commentId}/like`);
            }
        } catch (error) {
            comment.has_liked = original;
            comment.like_count = Math.max(0, (comment.like_count || 0) + (original ? 1 : -1));
        }
    }

    /** Queues a post that arrived live while the user is scrolled away. */
    function queueLivePost(post) {
        if (!post || !post.id) return;
        const exists = feedPosts.value.some(p => String(p.id) === String(post.id));
        if (exists) return;
        newPostsQueue.value.unshift(post);
    }

    /** Flushes queued live posts into the top of the timeline. */
    function flushNewPosts() {
        if (!newPostsQueue.value.length) return;
        const existingIds = new Set(feedPosts.value.map(p => String(p.id)));
        const fresh = newPostsQueue.value.filter(p => !existingIds.has(String(p.id)));
        feedPosts.value = [...fresh, ...feedPosts.value];
        newPostsQueue.value = [];
    }

    async function fetchThemes() {
        try {
            const response = await apiClient.get('/api/social/themes');
            themes.value = response.data || [];
        } catch (error) {
            console.error("Failed to fetch themes:", error);
            themes.value = [];
        }
    }

    async function fetchTags() {
        try {
            const response = await apiClient.get('/api/social/tags');
            tags.value = response.data || [];
        } catch (error) {
            console.error("Failed to fetch tags:", error);
            tags.value = [];
        }
    }

    async function searchPosts({ q = '', tag = null, theme = null } = {}) {
        isSearching.value = true;
        try {
            const params = {};
            if (q) params.q = q;
            if (tag) params.tag = tag;
            if (theme) params.theme = theme;
            const response = await apiClient.get('/api/social/search', { params });
            searchResults.value = response.data || [];
            return searchResults.value;
        } catch (error) {
            console.error("Search failed:", error);
            searchResults.value = [];
            return [];
        } finally {
            isSearching.value = false;
        }
    }

    async function retagPost(postId) {
        try {
            const response = await apiClient.post(`/api/social/posts/${postId}/retag`);
            const updated = response.data;
            const feedIdx = feedPosts.value.findIndex(p => p.id === postId);
            if (feedIdx !== -1) feedPosts.value[feedIdx] = { ...feedPosts.value[feedIdx], ...updated };
            useUiStore().addNotification('Re-tagging started...', 'info');
            return updated;
        } catch (error) {
            useUiStore().addNotification('Failed to re-tag post.', 'error');
            throw error;
        }
    }
    
    async function fetchUserPosts(username) {
        isLoadingProfile.value = true;
        try {
            const response = await apiClient.get(`/api/social/users/${username}/posts`);
            userPosts.value[username] = response.data;
        } catch (error) {
            console.error(`Failed to fetch posts for ${username}:`, error);
        } finally {
            isLoadingProfile.value = false;
        }
    }
    
    async function uploadPostMedia(files) {
        if (!files || files.length === 0) return [];
        const formData = new FormData();
        files.forEach(file => formData.append('files', file));

        try {
            const response = await apiClient.post('/api/social/upload-media', formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            return response.data;
        } catch (error) {
            console.error("Media upload failed:", error);
            useUiStore().addNotification(error.response?.data?.detail || 'Media upload failed.', 'error');
            throw error;
        }
    }

    async function fetchLinkPreview(url) {
        try {
            const response = await apiClient.post('/api/social/link-preview', { url });
            return response.data;
        } catch (error) {
            console.warn("Link preview extraction failed:", error);
            return null;
        }
    }

    async function createPost(postData) {
        try {
            const response = await apiClient.post('/api/social/posts', postData);
            const exists = feedPosts.value.some(p => String(p.id) === String(response.data.id));
            if (!exists) {
                feedPosts.value.unshift(response.data);
            }
            useUiStore().addNotification('Post created successfully!', 'success');
            return response.data;
        } catch (error) {
            throw error;
        }
    }

    async function updatePost({ postId, content, visibility, is_pinned, media }) {
        try {
            const payload = {};
            if (content !== undefined) payload.content = content;
            if (visibility !== undefined) payload.visibility = visibility;
            if (is_pinned !== undefined) payload.is_pinned = is_pinned;
            if (media !== undefined) payload.media = media;
            const response = await apiClient.put(`/api/social/posts/${postId}`, payload);
            const updated = response.data;

            const feedIdx = feedPosts.value.findIndex(p => p.id === postId);
            if (feedIdx !== -1) {
                feedPosts.value[feedIdx] = { ...feedPosts.value[feedIdx], ...updated };
            }
            for (const username in userPosts.value) {
                const userPostIdx = userPosts.value[username].findIndex(p => p.id === postId);
                if (userPostIdx !== -1) {
                    userPosts.value[username][userPostIdx] = { ...userPosts.value[username][userPostIdx], ...updated };
                }
            }
            useUiStore().addNotification('Post updated successfully!', 'success');
            return updated;
        } catch (error) {
            console.error("Failed to update post:", error);
            useUiStore().addNotification('Failed to update post.', 'error');
            throw error;
        }
    }

    async function togglePinPost(postId) {
        try {
            const response = await apiClient.post(`/api/social/posts/${postId}/pin`);
            const updated = response.data;
            const feedIdx = feedPosts.value.findIndex(p => p.id === postId);
            if (feedIdx !== -1) {
                feedPosts.value[feedIdx] = { ...feedPosts.value[feedIdx], ...updated };
            }
            for (const username in userPosts.value) {
                const userPostIdx = userPosts.value[username].findIndex(p => p.id === postId);
                if (userPostIdx !== -1) {
                    userPosts.value[username][userPostIdx] = { ...userPosts.value[username][userPostIdx], ...updated };
                }
            }
            useUiStore().addNotification(updated.is_pinned ? 'Post featured & pinned to top.' : 'Post unpinned.', 'success');
            return updated;
        } catch (error) {
            console.error("Failed to toggle pin on post:", error);
            useUiStore().addNotification('Failed to update pin status.', 'error');
            throw error;
        }
    }

    async function deletePost(postId) {
        try {
            await apiClient.delete(`/api/social/posts/${postId}`);
            feedPosts.value = feedPosts.value.filter(p => p.id !== postId);
            for (const username in userPosts.value) {
                userPosts.value[username] = userPosts.value[username].filter(p => p.id !== postId);
            }
            useUiStore().addNotification('Post deleted.', 'success');
        } catch (error) {
            console.error("Failed to delete post:", error);
        }
    }
    
    async function fetchComments(postId) {
        if (isLoadingComments.value[postId]) return;
        isLoadingComments.value[postId] = true;
        try {
            const response = await apiClient.get(`/api/social/posts/${postId}/comments`);
            comments.value[postId] = response.data;
        } catch (error) {
            if (!comments.value[postId]) comments.value[postId] = [];
        } finally {
            isLoadingComments.value[postId] = false;
        }
    }
    
    async function createComment({ postId, content, parentId = null }) {
        try {
            const payload = { content };
            if (parentId) payload.parent_id = parentId;
            const response = await apiClient.post(`/api/social/posts/${postId}/comments`, payload);
            handleNewComment({ post_id: postId, comment: response.data });
            return response.data;
        } catch (error) {
            throw error;
        }
    }
    
    /** Ids of a comment plus every nested reply beneath it. */
    function _commentSubtreeIds(list, rootId) {
        const ids = new Set([rootId]);
        let changed = true;
        while (changed) {
            changed = false;
            for (const c of list) {
                if (c.parent_id != null && ids.has(c.parent_id) && !ids.has(c.id)) {
                    ids.add(c.id);
                    changed = true;
                }
            }
        }
        return ids;
    }

    async function deleteComment({ commentId, postId }) {
        try {
            await apiClient.delete(`/api/social/comments/${commentId}`);
            const prune = (list) => {
                if (!Array.isArray(list)) return list;
                // Backend deletes the comment (and its replies cascade), so prune the subtree.
                const ids = _commentSubtreeIds(list, commentId);
                return list.filter(c => !ids.has(c.id));
            };
            if (comments.value[postId]) {
                const before = comments.value[postId].length;
                comments.value[postId] = prune(comments.value[postId]);
                const removed = before - comments.value[postId].length;
                // Keep the post card's comment_count in sync.
                for (const p of feedPosts.value) {
                    if (p.id === postId && typeof p.comment_count === 'number') {
                        p.comment_count = Math.max(0, p.comment_count - removed);
                    }
                }
            }
            const postInFeed = feedPosts.value.find(p => p.id === postId);
            if (postInFeed?.comments) {
                postInFeed.comments = prune(postInFeed.comments);
            }
            useUiStore().addNotification('Comment deleted.', 'success');
        } catch (error) {
            useUiStore().addNotification(
                error?.response?.data?.detail || 'Could not delete the comment.', 'error'
            );
            throw error;
        }
    }

    // -- Follow Actions --
    async function followUser(targetUserId) {
        try {
            await apiClient.post(`/api/social/users/${targetUserId}/follow`);
            for (const key in profiles.value) {
                if (profiles.value[key]?.user?.id === targetUserId) {
                    profiles.value[key].relationship.is_following = true;
                }
            }
            useUiStore().addNotification('You are now following this user.', 'success');
        } catch (error) {
            console.error("Failed to follow user:", error);
        }
    }
    
    async function unfollowUser(targetUserId) {
        try {
            await apiClient.delete(`/api/social/users/${targetUserId}/follow`);
            for (const key in profiles.value) {
                if (profiles.value[key]?.user?.id === targetUserId) {
                    profiles.value[key].relationship.is_following = false;
                }
            }
            useUiStore().addNotification('You have unfollowed this user.', 'info');
        } catch (error) {
            console.error("Failed to unfollow user:", error);
        }
    }

    async function toggleLike(postId) {
        const post = feedPosts.value.find(p => p.id === postId) || Object.values(userPosts.value).flat().find(p => p.id === postId);
        if (!post) return;

        const originalHasLiked = post.has_liked;
        // Optimistic update
        post.has_liked = !originalHasLiked;
        post.like_count += originalHasLiked ? -1 : 1;

        try {
            if (originalHasLiked) {
                await apiClient.delete(`/api/social/posts/${postId}/like`);
            } else {
                await apiClient.post(`/api/social/posts/${postId}/like`);
            }
        } catch (error) {
            // Revert
            post.has_liked = originalHasLiked;
            post.like_count += originalHasLiked ? 1 : -1;
            console.error("Failed to toggle like:", error);
            useUiStore().addNotification("Couldn't update like status.", "error");
        }
    }

    // --- CHAT / DM ACTIONS ---

    async function fetchConversations() {
        isLoadingConversations.value = true;
        try {
            const res = await apiClient.get('/api/dm/conversations');
            conversations.value = res.data;
        } catch (e) { 
            console.error(e); 
        } finally {
            isLoadingConversations.value = false;
        }
    }

    async function createGroupConversation(name, participantIds) {
        try {
            const res = await apiClient.post('/api/dm/conversations/group', { name, participant_ids: participantIds });
            const newConvo = res.data;
            conversations.value.unshift(newConvo);
            openConversation(newConvo); 
            return newConvo;
        } catch(e) {
            console.error(e);
        }
    }

    async function addMemberToGroup(conversationId, userId) {
         try {
            await apiClient.post(`/api/dm/conversations/${conversationId}/members`, { user_id: userId });
         } catch(e) { console.error(e); }
    }

    /**
     * Finds the group chat conversation already linked to a social group,
     * if any (matched by name — the DM backend has no social-group FK).
     */
    function findGroupConversationByName(name) {
        if (!name) return null;
        const needle = String(name).trim().toLowerCase();
        return (conversations.value || []).find(c => c.is_group && String(c.name || '').trim().toLowerCase() === needle) || null;
    }

    /**
     * Opens the group chat that mirrors a social group, creating it (with all
     * current members) on first use. Returns the conversation id.
     *
     * @param {{display_name?: string, displayName?: string, members?: Array}} group
     * @param {number} currentUserId
     */
    async function openOrCreateGroupChat(group, currentUserId) {
        const name = group?.display_name || group?.displayName || 'Group Chat';
        const existing = findGroupConversationByName(name);
        if (existing) {
            openConversation(existing);
            return existing.id;
        }
        const participantIds = (group?.members || [])
            .map(m => m.id)
            .filter(id => id && id !== currentUserId);
        const convo = await createGroupConversation(name, participantIds);
        return convo?.id || null;
    }

    // --- Meeting intelligence -------------------------------------------
    const isGeneratingReport = ref(false);
    const isOrganizingMeeting = ref(false);
    const isBuildingMinutes = ref(false);
    /** Persisted meeting state per conversation id: { [convoId]: meetingState }. */
    const meetingStates = ref({});
    /** Persisted minutes per conversation id: { [convoId]: minutes[] }. */
    const meetingMinutes = ref({});

    /** Fetches the persisted meeting state for a conversation. */
    async function fetchMeetingState(conversationId) {
        if (!conversationId) return null;
        try {
            const res = await apiClient.get(`/api/dm/conversations/${conversationId}/meeting`);
            const meeting = res.data?.meeting || null;
            if (meeting) meetingStates.value = { ...meetingStates.value, [conversationId]: meeting };
            return meeting;
        } catch (e) {
            console.error('Fetch meeting state failed:', e);
            return null;
        }
    }

    /** Updates a meeting's schedule/agenda/status. */
    async function updateMeeting(conversationId, patch) {
        try {
            const res = await apiClient.patch(`/api/dm/conversations/${conversationId}/meeting`, patch);
            const meeting = res.data?.meeting || null;
            if (meeting) meetingStates.value = { ...meetingStates.value, [conversationId]: meeting };
            return meeting;
        } catch (e) {
            useUiStore().addNotification(e?.response?.data?.detail || 'Could not update the meeting.', 'error');
            return null;
        }
    }

    /** Auto-builds meeting minutes via LoLLMs and stores them on the conversation. */
    async function buildMeetingMinutes(conversationId) {
        if (!conversationId) return null;
        isBuildingMinutes.value = true;
        try {
            const res = await apiClient.post(`/api/dm/conversations/${conversationId}/meeting/minutes`);
            const minutes = res.data;
            if (minutes?.conversation?.meeting) {
                meetingStates.value = { ...meetingStates.value, [conversationId]: minutes.conversation.meeting };
            }
            if (Array.isArray(meetingMinutes.value[conversationId])) {
                meetingMinutes.value[conversationId] = [minutes, ...meetingMinutes.value[conversationId]];
            } else {
                meetingMinutes.value = { ...meetingMinutes.value, [conversationId]: [minutes] };
            }
            return minutes;
        } catch (e) {
            useUiStore().addNotification(
                e?.response?.data?.detail || 'Could not build the meeting minutes.', 'error'
            );
            return null;
        } finally {
            isBuildingMinutes.value = false;
        }
    }

    /** Lists persisted minutes for a conversation. */
    async function fetchMeetingMinutes(conversationId) {
        if (!conversationId) return [];
        try {
            const res = await apiClient.get(`/api/dm/conversations/${conversationId}/meeting/minutes`);
            const list = Array.isArray(res.data) ? res.data : [];
            meetingMinutes.value = { ...meetingMinutes.value, [conversationId]: list };
            return list;
        } catch (e) {
            console.error('Fetch meeting minutes failed:', e);
            return [];
        }
    }

    async function generateMeetingReport(conversationId, messageIds = null) {
        if (!conversationId) return null;
        isGeneratingReport.value = true;
        try {
            const payload = messageIds && messageIds.length ? { message_ids: messageIds } : {};
            const res = await apiClient.post(`/api/dm/conversations/${conversationId}/report`, payload);
            return res.data;
        } catch (e) {
            console.error("Meeting report failed:", e);
            useUiStore().addNotification(
                e?.response?.data?.detail || "Failed to generate the meeting report.", "error"
            );
            return null;
        } finally {
            isGeneratingReport.value = false;
        }
    }

    async function organizeMeeting(conversationId, meeting) {
        if (!conversationId) return null;
        isOrganizingMeeting.value = true;
        try {
            const res = await apiClient.post(`/api/dm/conversations/${conversationId}/meeting`, meeting);
            useUiStore().addNotification("Meeting organized and invitations sent.", "success");
            await fetchMessages(conversationId, true);
            return res.data;
        } catch (e) {
            console.error("Organize meeting failed:", e);
            useUiStore().addNotification(
                e?.response?.data?.detail || "Failed to organize the meeting.", "error"
            );
            return null;
        } finally {
            isOrganizingMeeting.value = false;
        }
    }


    async function searchDmUsers(query) {
        try {
            const res = await apiClient.get('/api/dm/users/search', { params: { q: query || '' } });
            return res.data || [];
        } catch (e) {
            console.error('User search failed:', e);
            return [];
        }
    }

    // Alias used by DmWindow's invite modal (kept in sync with searchDmUsers).
    const searchUsers = searchDmUsers;

    // Logic to open a conversation from list or friend
    function openConversation(item) {
        let convoId = null;
        let isGroup = false;
        let partner = null;
        let name = null;

        if (item.is_group) {
            convoId = item.id;
            isGroup = true;
            name = item.name;
        } else if (item.partner_user_id) {
            convoId = item.partner_user_id; 
            isGroup = false;
            partner = {
                id: item.partner_user_id,
                username: item.partner_username,
                icon: item.partner_icon
            };
        } else {
            convoId = item.id;
            isGroup = false;
            partner = {
                id: item.id,
                username: item.username,
                icon: item.icon
            };
        }
        
        if (!activeConversations.value[convoId]) {
            activeConversations.value[convoId] = {
                id: convoId,
                isGroup: isGroup,
                partner: partner, 
                name: name || partner?.username,
                messages: [],
                isLoading: false,
                page: 1,
                fullyLoaded: false,
                members: item.members || []
            };
            fetchMessages(convoId, isGroup);
        }
        
        activeConversationId.value = convoId;
        const uiStore = useUiStore();
        // When the DM is rendered inside the Feed Studio panel, we must NOT
        // also pop the floating ChatSidebar on top of it.
        if (uiStore.socialPanel !== 'messages') {
            uiStore.isChatSidebarOpen = true;
        }
        
        // Auto-mark as read when opening
        markConversationAsRead(convoId);
    }

    async function fetchMessages(targetId, isGroup) {
        const convo = activeConversations.value[targetId];
        if (!convo) return;
        
        convo.isLoading = true;
        try {
            const res = await apiClient.get(`/api/dm/conversation/${targetId}`, { 
                params: { is_group: isGroup, skip: (convo.page - 1) * 50 } 
            });
            const newMsgs = res.data;
            
            // Deduplicate based on ID
            const ids = new Set(convo.messages.map(m => m.id));
            const unique = newMsgs.filter(m => !ids.has(m.id));
            
            // Prepend old messages
            convo.messages.unshift(...unique);
            
            if (unique.length > 0) convo.page++;
            if (newMsgs.length < 50) convo.fullyLoaded = true;

        } finally {
            convo.isLoading = false;
        }
    }

    async function sendDirectMessage({ targetId, isGroup, content, files, replyToId = null }) {
        const formData = new FormData();
        formData.append('content', content);

        if (isGroup) {
            formData.append('conversationId', targetId);
        } else {
            formData.append('receiverUserId', targetId);
        }

        if (replyToId) {
            formData.append('replyToId', replyToId);
        }

        if (files && files.length > 0) {
            files.forEach(f => formData.append('files', f));
        }

        try {
            const res = await apiClient.post('/api/dm/send', formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            const msg = res.data;

            if (activeConversations.value[targetId]) {
                const exists = activeConversations.value[targetId].messages.some(m => m.id === msg.id);
                if (!exists) activeConversations.value[targetId].messages.push(msg);
            }

            const listIndex = conversations.value.findIndex(c => isGroup ? c.id === targetId : c.partner_user_id === targetId);
            if (listIndex !== -1) {
                const item = conversations.value.splice(listIndex, 1)[0];
                item.last_message = content;
                item.last_message_at = new Date().toISOString();
                conversations.value.unshift(item);
            }
            return msg;
        } catch(e) { 
            console.error("Send DM failed:", e); 
            useUiStore().addNotification("Failed to send message.", "error");
            throw e;
        }
    }

    async function toggleDmReaction({ messageId, emoji, targetId }) {
        try {
            const res = await apiClient.post(`/api/dm/messages/${messageId}/reactions`, { emoji });
            if (activeConversations.value[targetId]) {
                const m = activeConversations.value[targetId].messages.find(x => x.id === messageId);
                if (m) m.reactions = res.data.reactions;
            }
        } catch (e) {
            console.error("Toggle reaction failed:", e);
        }
    }

    async function sendTypingSignal({ targetId, isGroup = false }) {
        try {
            await apiClient.post('/api/dm/typing', { target_id: targetId, is_group: isGroup });
        } catch(e) {}
    }

    async function bulkDeleteDmMessages({ messageIds, targetId }) {
        if (!messageIds || messageIds.length === 0) return;
        try {
            await apiClient.post('/api/dm/messages/bulk-delete', { message_ids: messageIds });
            if (activeConversations.value[targetId]) {
                const set = new Set(messageIds);
                activeConversations.value[targetId].messages = activeConversations.value[targetId].messages.filter(m => !set.has(m.id));
            }
            useUiStore().addNotification(`Deleted ${messageIds.length} message(s).`, 'success');
        } catch(e) {
            useUiStore().addNotification('Bulk delete failed.', 'error');
        }
    }

    async function cleanConversationHistory({ targetId, isGroup, days = null, onlyMyMessages = false }) {
        try {
            const res = await apiClient.post(`/api/dm/conversation/${targetId}/clean`, {
                days,
                only_my_messages: onlyMyMessages
            }, { params: { is_group: isGroup } });

            if (activeConversations.value[targetId]) {
                activeConversations.value[targetId].page = 1;
                activeConversations.value[targetId].messages = [];
                await fetchMessages(targetId, isGroup);
            }
            useUiStore().addNotification(`Cleaned ${res.data.deleted_count} messages.`, 'success');
        } catch(e) {
            useUiStore().addNotification('Clean-up failed.', 'error');
        }
    }

    function handleDmReaction(data) {
        const { message_id, conversation_id, partner_id, reactions } = data;
        const targetKey = conversation_id || partner_id;
        if (activeConversations.value[targetKey]) {
            const msg = activeConversations.value[targetKey].messages.find(m => m.id === message_id);
            if (msg) msg.reactions = reactions;
        }
    }

    function handleDmTyping(data) {
        const { user_id, username, is_group, target_id } = data;
        const key = is_group ? target_id : user_id;

        if (typingUsers.value[key]?.timer) {
            clearTimeout(typingUsers.value[key].timer);
        }

        typingUsers.value[key] = {
            username,
            timer: setTimeout(() => {
                delete typingUsers.value[key];
            }, 3000)
        };
    }

    function handleDmBulkDeleted(data) {
        const { message_ids } = data;
        const set = new Set(message_ids);
        for (const cid in activeConversations.value) {
            activeConversations.value[cid].messages = activeConversations.value[cid].messages.filter(m => !set.has(m.id));
        }
    }

    function handleDmCleaned(data) {
        const { conversation_id, partner_id } = data;
        const key = conversation_id || partner_id;
        if (activeConversations.value[key]) {
            activeConversations.value[key].page = 1;
            activeConversations.value[key].messages = [];
            fetchMessages(key, !!conversation_id);
        }
    }

    async function deleteMessage(messageId) {
        try {
            await apiClient.delete(`/api/dm/messages/${messageId}`);
            // Local state update
            for (const cid in activeConversations.value) {
                const convo = activeConversations.value[cid];
                const index = convo.messages.findIndex(m => m.id === messageId);
                if (index !== -1) {
                    convo.messages.splice(index, 1);
                    // If we deleted the last message, we need to refresh the conversation list summary
                    fetchConversations();
                }
            }
            useUiStore().addNotification('Message deleted.', 'success');
        } catch(e) { 
            useUiStore().addNotification('Failed to delete message.', 'error'); 
        }
    }

    async function deleteConversation(id, isGroup) {
        try {
            await apiClient.delete(`/api/dm/conversations/${id}`, { params: { is_group: isGroup } });
            delete activeConversations.value[id];
            // Remove from list and force reactivity
            conversations.value = conversations.value.filter(c => isGroup ? c.id !== id : c.partner_user_id !== id);
            
            // If the deleted conversation was the one open, clear it
            if (activeConversationId.value === id) {
                activeConversationId.value = null;
            }
            
            useUiStore().addNotification(isGroup ? 'Left group' : 'History cleared', 'success');
        } catch(e) { 
            console.error("Delete conversation failed", e);
            useUiStore().addNotification('Failed to delete conversation', 'error'); 
        }
    }

    async function exportConversation(id, isGroup, title) {
        try {
            const res = await apiClient.get(`/api/dm/conversations/${id}/export`, { params: { is_group: isGroup }, responseType: 'blob' });
            const url = URL.createObjectURL(new Blob([res.data]));
            const a = document.createElement('a'); a.href = url; a.download = `${title}_export.json`; a.click();
        } catch(e) { useUiStore().addNotification('Export failed', 'error'); }
    }

    async function importConversation(id, isGroup, file) {
        const fd = new FormData(); fd.append('file', file);
        try {
            const res = await apiClient.post(`/api/dm/conversations/${id}/import`, fd, { params: { is_group: isGroup }, headers: {'Content-Type': 'multipart/form-data'} });
            useUiStore().addNotification(res.data.message, 'success');
            if (activeConversations.value[id]) {
                activeConversations.value[id].page = 1;
                activeConversations.value[id].messages = [];
                fetchMessages(id, isGroup);
            }
        } catch(e) { useUiStore().addNotification('Import failed', 'error'); }
    }
    
    async function markConversationAsRead(targetId) {
        const convo = conversations.value.find(c => c.id === targetId || c.partner_user_id === targetId);
        if (convo) convo.unread_count = 0;
        
        if (!convo?.is_group && convo?.partner_user_id) {
             try {
                await apiClient.post(`/api/dm/conversation/${convo.partner_user_id}/read`);
            } catch (e) { console.error(e); }
        }
    }
    
    // -- Event Handlers --

    function handleNewDm(message) {
        const authStore = useAuthStore();
        const uiStore = useUiStore();
        const currentUser = authStore.user;
        if (!currentUser) return;

        // If we get a new message for a conversation we just deleted locally, 
        // fetch the list again to restore it
        let convoKey = message.conversation_id || (message.sender_id === currentUser.id ? message.receiver_id : message.sender_id);
        let isGroup = !!message.conversation_id;

        // Push message to active conversation cache if exists (De-duplication critical here)
        if (activeConversations.value[convoKey]) {
            const exists = activeConversations.value[convoKey].messages.some(m => m.id === message.id);
            if (!exists) activeConversations.value[convoKey].messages.push(message);
        }

        // Update conversation list summary
        let listIndex = isGroup ? conversations.value.findIndex(c => c.id === convoKey && c.is_group) : conversations.value.findIndex(c => !c.is_group && c.partner_user_id === convoKey);
        
        if (listIndex > -1) {
            const convo = conversations.value.splice(listIndex, 1)[0];
            convo.last_message = message.content;
            convo.last_message_at = message.sent_at;
            if (message.sender_id !== currentUser.id) convo.unread_count = (convo.unread_count || 0) + 1;
            conversations.value.unshift(convo);
        } else {
            // New conversation discovered via websocket
            fetchConversations();
        }
        
        // Notification for new message if not in active view
        if (message.sender_id !== currentUser.id && activeConversationId.value !== convoKey) {
             uiStore.addNotification(`New message from ${message.sender_username}`, 'info');
        }
    }

    function handleNewComment(data) {
        const { post_id, comment } = data;
        const uiStore = useUiStore();
        const authStore = useAuthStore();

        if (comments.value[post_id]) {
            const existing = comments.value[post_id].find(c => c.id === comment.id);
            if (!existing) {
                comments.value[post_id].push(comment);
            }
        }
        const postInFeed = feedPosts.value.find(p => p.id === post_id);
        if (postInFeed) {
            if (!postInFeed.comments) postInFeed.comments = [];
            const existingComment = postInFeed.comments.find(c => c.id === comment.id);
            if(!existingComment) {
                postInFeed.comments.push(comment);
            }
        }
        for (const username in userPosts.value) {
            const postInProfile = userPosts.value[username].find(p => p.id === post_id);
             if (postInProfile) {
                if (!postInProfile.comments) postInProfile.comments = [];
                const existingComment = postInProfile.comments.find(c => c.id === comment.id);
                if(!existingComment) {
                    postInProfile.comments.push(comment);
                }
            }
        }
        if(comment.author.id !== authStore.user?.id) {
            uiStore.addNotification(`New comment from ${comment.author.username}`, 'info');
        }
    }

    function handleIncomingFriendRequest(requestData) {
        const existing = pendingFriendRequests.value.find(req => req.friendship_id === requestData.friendship_id);
        if (!existing) {
            pendingFriendRequests.value.unshift(requestData);
            useUiStore().addNotification(`New friend request from ${requestData.requesting_username}`, 'info');
        }
    }

    function $reset() {
        friends.value = [];
        pendingFriendRequests.value = [];
        blockedUsers.value = [];
        isLoadingFriends.value = false;
        feedPosts.value = [];
        profiles.value = {};
        userPosts.value = {};
        isLoadingFeed.value = false;
        isLoadingProfile.value = false;
        isLoadingRequests.value = false;
        isLoadingBlocked.value = false;
        comments.value = {};
        isLoadingComments.value = {};
        conversations.value = [];
        activeConversations.value = {};
        activeConversationId.value = null;
        isLoadingConversations.value = false;
        isLoadingMessages.value = false;

        socialGroups.value = [];
        isLoadingGroups.value = false;
        activeGroupDetails.value = null;
        isLoadingGroupDetails.value = false;
        groupFeedPosts.value = [];
        isLoadingGroupFeed.value = false;
        themes.value = [];
        tags.value = [];
        activeTheme.value = null;
        activeTag.value = null;
        searchQuery.value = '';
        searchResults.value = [];
        isSearching.value = false;
    }

    return {
        // STATE EXPORTS
        friends, 
        pendingFriendRequests, 
        blockedUsers, 
        feedPosts, // EXPORTED
        profiles, // EXPORTED
        userPosts, // EXPORTED
        comments, // EXPORTED
        conversations, 
        activeConversations, 
        activeConversationId,
        typingUsers,
        socialGroups,
        activeGroupDetails,
        groupFeedPosts,
        themes,
        tags,
        activeTheme,
        activeTag,
        searchQuery,
        searchResults,
        isSearching,

        // LOADING STATES
        isLoadingFriends, 
        isLoadingFeed, // EXPORTED
        isLoadingProfile, // EXPORTED
        isLoadingRequests, // EXPORTED
        isLoadingBlocked, // EXPORTED
        isLoadingComments, // EXPORTED
        isLoadingConversations, 
        isLoadingMessages, // EXPORTED
        isLoadingGroups,
        isLoadingGroupDetails,
        isLoadingGroupFeed,

        // COMPUTED / GETTERS
        totalUnreadDms, 
        friendRequestCount,
    searchUsers,
    findGroupConversationByName,
    openOrCreateGroupChat,
        getPostsByUsername, // EXPORTED
        getActiveConversation,
        getCommentsForPost,

        // ACTIONS
        fetchFriends, fetchConversations, openConversation, sendDirectMessage,
        toggleDmReaction, sendTypingSignal, bulkDeleteDmMessages, cleanConversationHistory,
        handleDmReaction, handleDmTyping, handleDmBulkDeleted, handleDmCleaned,
        deleteMessage, deleteConversation, exportConversation, importConversation, createGroupConversation, addMemberToGroup,
    organizeMeeting, generateMeetingReport, isGeneratingReport, isOrganizingMeeting,
    fetchMeetingState, updateMeeting, buildMeetingMinutes, fetchMeetingMinutes,
    meetingStates, meetingMinutes, isBuildingMinutes,
        fetchPendingRequests, fetchBlockedUsers, fetchUserProfile, sendFriendRequest, acceptFriendRequest, rejectFriendRequest, removeFriend, blockUser, unblockUser,
        handleNewDm, handleNewComment, handleIncomingFriendRequest, markConversationAsRead,
        fetchFeed, loadMoreFeed, setFeedTab, registerPostView,
        toggleRepost, toggleBookmark, fetchBookmarks,
        fetchNotifications, fetchUnreadNotificationCount, markNotificationsRead,
        fetchTrending, fetchSuggestions, fetchSocialProfile, toggleCommentLike,
        queueLivePost, flushNewPosts,
        fetchUserPosts, uploadPostMedia, fetchLinkPreview, createPost, updatePost, togglePinPost, deletePost, fetchComments, createComment, deleteComment,
        fetchThemes, fetchTags, searchPosts, retagPost,

        // X-style timeline + engagement state
        feedTab, feedCursor, hasMoreFeed, isLoadingMore, newPostsQueue,
        bookmarks, isLoadingBookmarks,
        notifications, unreadNotifications, isLoadingNotifications,
        trending, isLoadingTrending, suggestions, socialProfiles, isLoadingSocialProfile,
        async generatePostDraft(payload) {
            try {
                const response = await apiClient.post('/api/social/generate-post-draft', payload);
                return response.data;
            } catch (error) {
                console.error("Failed to generate post draft:", error);
                const status = error.response?.status;
                const detail = error.response?.data?.detail;
                if (status === 429) {
                    useUiStore().addNotification(detail || "Model rate limit reached. Please wait or select another model.", "warning", 8000);
                } else if (status === 405) {
                    useUiStore().addNotification("Please restart the LoLLMs backend server to activate the new post generation endpoint.", "warning", 8000);
                } else {
                    useUiStore().addNotification(detail || "AI post generation failed.", "error");
                }
                throw error;
            }
        },
        followUser, unfollowUser, toggleLike, searchForMentions,
        fetchSocialGroups, createSocialGroup, fetchSocialGroupDetails, updateSocialGroup, deleteSocialGroup, addMemberToSocialGroup, removeMemberFromSocialGroup, fetchSocialGroupFeed,
        handleNewPost(post) {
            if (!post || !post.id) return;
            const exists = feedPosts.value.some(p => String(p.id) === String(post.id));
            if (!exists) {
                feedPosts.value.unshift(post);
            }
        },
        handlePostUpdated(post) {
            if (!post || !post.id) return;
            const idx = feedPosts.value.findIndex(p => String(p.id) === String(post.id));
            if (idx !== -1) {
                feedPosts.value[idx] = { ...feedPosts.value[idx], ...post };
            }
        },
        $reset
    };
});

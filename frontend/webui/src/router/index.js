import { createRouter, createWebHistory } from 'vue-router';
import HomeView from '../views/HomeView.vue';
import { useAuthStore } from '../stores/auth';

const routes = [
  {
    path: '/',
    name: 'Home',
    component: HomeView
  },
  {
    path: '/about',
    name: 'About',
    component: () => import('../views/AboutView.vue')
  },
  {
    path: '/help',
    name: 'Help',
    component: () => import('../views/HelpView.vue')
  },
  {
    path: '/news',
    name: 'News',
    component: () => import('../views/NewsView.vue')
  },
  {
    path: '/settings',
    name: 'Settings',
    component: () => import('../views/SettingsView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/admin',
    name: 'Admin',
    component: () => import('../views/AdminView.vue'),
    meta: { requiresAuth: true, requiresAdmin: true }
  },
  {
    path: '/admin/service-accounts',
    name: 'ServiceAccounts',
    component: () => import('../views/ServiceAccountsView.vue'),
    meta: { requiresAuth: true, requiresAdmin: true }
  },
  {
    path: '/profile/:username',
    name: 'Profile',
    component: () => import('../views/ProfileView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/u/:username',
    name: 'SocialProfile',
    component: () => import('../views/SocialProfileView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/friends',
    name: 'Friends',
    component: () => import('../views/FriendsView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/explore',
    name: 'Explore',
    component: () => import('../views/ExploreView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/notifications',
    name: 'Notifications',
    component: () => import('../views/NotificationsView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/bookmarks',
    name: 'Bookmarks',
    component: () => import('../views/BookmarksView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/posts/:id',
    name: 'PostDetail',
    component: () => import('../views/PostDetailView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/hashtag/:tag',
    name: 'Hashtag',
    component: () => import('../views/HashtagView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/messages',
    name: 'Messages',
    component: () => import('../views/MessagesView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/notes-studio',
    alias: ['/notes'],
    name: 'NotesStudio',
    component: () => import('../views/NotesStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/skills-studio',
    alias: ['/skills'],
    name: 'SkillsStudio',
    component: () => import('../views/SkillsStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/artefacts-studio',
    alias: ['/artefacts'],
    name: 'ArtefactsStudio',
    component: () => import('../views/ArtefactsStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/personality-studio',
    name: 'PersonalityStudio',
    component: () => import('../views/PersonalityStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/datastores',
    name: 'DataStores',
    component: () => import('../views/DataStoresView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/notebooks',
    alias: ['/notebook-studio'],
    name: 'Notebooks',
    component: () => import('../views/NotebookStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/flow-studio',
    name: 'FlowStudio',
    component: () => import('../views/FlowStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/voices-studio',
    name: 'VoicesStudio',
    component: () => import('../views/VoicesStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/music-studio',
    name: 'MusicStudio',
    component: () => import('../views/MusicStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/image-studio',
    name: 'ImageStudio',
    component: () => import('../views/ImageStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/image-studio/environments',
    name: 'ImageStudioEnvironments',
    component: () => import('../views/StudioEnvironmentsView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/comic-studio',
    name: 'ComicStudio',
    component: () => import('../views/ComicStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/character-studio',
    name: 'CharacterStudio',
    component: () => import('../views/CharacterStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/video-studio',
    name: 'VideoStudio',
    component: () => import('../views/VideoStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/apps-studio',
    name: 'AppsStudio',
    component: () => import('../views/AppsStudioView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/image-studio/edit/:id?',
    name: 'ImageEditor',
    component: () => import('../views/ImageEditorView.vue'),
    props: true,
    meta: { requiresAuth: true }
  },
  {
    path: '/image-studio/timelapse',
    name: 'Timelapse',
    component: () => import('../views/TimelapseView.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/reset-password',
    name: 'ResetPassword',
    component: () => import('../views/ResetPasswordView.vue')
  },
  {
    path: '/app/:appId',
    name: 'AppSsoLogin',
    component: () => import('../views/SsoLoginView.vue')
  },
  {
    path: '/sso-login',
    name: 'SsoLogin',
    component: () => import('../views/SsoLoginView.vue')
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/'
  }
];

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes
});

router.beforeEach(async (to, from) => {
  const authStore = useAuthStore();

  // Allow public routes
  if (!to.meta.requiresAuth) {
    return true;
  }

  // Check if authenticated — keep the intended destination so the user still
  // lands where they asked after signing in (deep-link preservation).
  if (!authStore.isAuthenticated) {
    return { name: 'Home', query: { redirect: to.fullPath } };
  }

  // Check admin privileges — silently dropping the admin request is fine,
  // but the attempted path is preserved for admins who sign in later.
  if (to.meta.requiresAdmin && !authStore.isAdmin) {
    return { name: 'Home' };
  }

  return true;
});

export default router;
# LoLLMs Changelog

All notable changes to the LoLLMs Platform will be documented in this file.

- feat(capabilities): single-source capability registry across chat composer, Apps companion, admin user editor and settings policy; add `enable_pptx_builder`; retire `auto_approve_python`
- docs(help): new "AI capabilities" article + cross-links in chat, settings, admin and Apps Studio guides

#
- feat: overhaul UI assets and enhance backend configuration# [Unreleased]

- feat: overhaul help system and clean up UI assets

#
- feat: refactor backend imports and cleanup UI assets# [Unreleased]

- feat: overhaul UI assets and enhance backend configuration

#
- feat: add authentication dependencies to file endpoints and enhance image upload validation# [Unreleased]

- feat(core): add ImageAlbum model, admin requirement info, and extensive UI updates

#
- feat(friends): add authorization checks for responding to friend requests# [Unreleased]

- feat(files): add SSRF protection with URL validation for image downloads

#
- chore(deps): bump lollms-client from 1.9.0 to 1.9.1# [Unreleased]

- feat: overhaul UI assets and enhance backend configuration

#
- chore(deps): bump lollms-client from 1.9.1 to 1.9.2# [Unreleased]

- feat(flow-studio): add comprehensive Flow Studio UI and backend updates

#
- chore(deps): bump lollms-client to 1.9.4 and safe_store to 3.3.4# [Unreleased]

- feat(core): add video file support, extend DB schema, and overhaul UI assets

#
- feat: prune obsolete UI asset bundles and update index.html# [Unreleased]

- feat(notebook): add tab support and extend creation schema

## [2026-12-31 16:41]

- refactor: update backend services and admin bindings, rebuild frontend assets

## [2026-12-30 14:43]

- feat: add artefacts node category and enhance flow/voice studio features

## [2026-12-30 00:57]

- chore(discussion-manager): add Optional to typing imports

## [2026-12-30 00:51]

- refactor: migrate service and binding configs to unified model system

## [2026-12-26 04:53]

- build(frontend): rebuild bundle and update Vite config entry

## [2026-12-26 04:02]

- feat: add capability registry, model profile tools, voice workspace components, and UI quality docs

## [2026-12-24 01:48]

- feat(frontend): add CDN loading and extend pyodide store

## [2026-12-24 01:45]

- fix(social): update comment handling and store logic in social and apps stores

## [2026-12-24 01:36]

- build(frontend): rebuild dist assets

## [2026-12-24 01:32]

- fix(webui): remove unused router import in CommentCard

## [2026-12-24 01:27]

- `refactor: frontend dist assets - update styles and scripts for multiple UI components`

## [2026-12-24 01:24]

- feat(social): add DM meetings with engine, schema migration, and UI updates

## [2026-12-24 00:13]

- feat: allow configured public domain and local hostnames in host validation

## [2026-12-24 00:06]

- refactor(auth): streamline initial admin user setup

## [2026-12-23 23:52]

- fix: build output and ui optimizations

## [2026-12-23 23:56]

- chore(db): add uuid import to migration module

## [2026-12-23 23:48]

- feat(studio): add export/import improvements and voice input support

## [2026-12-23 08:18]

- build(frontend): rebuild dist assets and update webui dependencies

## [2026-12-23 05:04]

- feat: add flow engine improvements, workspace artifact sync, and studio UI updates

## [2026-12-22 01:01]

- Fix custom scrollbar implementations and related UI component optimizations

## [2026-12-22 00:56]

- `Fix version bump of lollms-client to 1.24.3`

## [2026-12-22 19:34]

- chore: update application with flow studio, social features, and help documentation

## [2026-12-22 00:48]

- feat(apps-studio): add companion overlay config and improve capability brief

## [2026-12-22 00:21]

- feat: add app workspace enhancements and voice studio updates

## [2026-12-21 11:19]

- feat(admin): add user default behavior configuration

## [2026-12-21 03:04]

- chore(deps): bump lollms-client from 1.24.1 to 1.24.2

## [2026-12-21 02:58]

- chore(deps): bump safe_store from 3.8.0 to 3.9.2

## [2026-12-21 02:43]

- Fixes scrollbar styling and imports the necessary CSS module.

## [2026-12-21 02:39]

- feat(discussion): add helper utilities and llm generation tweaks, update companion overlay

## [2026-12-21 02:17]

- feat: optimize assets import dependencies

## [2026-12-21 02:14]

- feat(studio): add publish, security, and export target routers with enhanced discussion context tracking

## [2026-12-19 06:35]

- fix: Import syntax cleanup & scrollbar styling enhancements

## [2026-12-19 06:12]

- feat(apps-studio): enhance app creation, templates, and companion workflows

## [2026-12-17 07:28]

- fix(webui): gate companion attach menu on discussionId prop only

## [2026-12-17 06:22]

- chore(studio): update companion overlay and discussion messages composable

## [2026-12-17 05:35]

- feat: add model profile support to bindings and apps studio, fix BOM in apps_studio router

## [2026-12-17 01:35]

- chore: update email marketing models, router, and component

## [2026-12-16 15:13]

- feat(session): gate local model loading to a single owner worker

## [2026-12-16 15:00]

- fix(backend): avoid eager sentence_transformers import to save VRAM

## [2026-12-16 14:13]

- debug(session): log LollmsClient build demands and GPU VRAM before/after construction

## [2026-12-15 15:41]

- feat: enhance music studio with discussion manager and openai v1 tools

## [2026-12-15 10:54]

- fix(backend): prevent active personality injection in Apps Studio discussions

## [2026-12-15 09:05]

- fix: apps project sync and listing

## [2026-12-15 08:42]

- feat(backend): implement automatic generation and refresh of ASSETS.md inventory

## [2026-12-15 08:35]

- chore(backend): clean up leading blank lines in discussion routers

## [2026-12-15 07:40]

- feat: add helper function to identify context files

## [2026-12-15 05:07]

- feat: (batch) fix import/optimization issues in dist/assets

## [2026-12-15 03:47]

- feat(apps): add app version metadata and enhance installation flow

## [2026-12-14 03:03]

- feat: add companion overlay functionality to personality studio

## [2026-12-14 02:50]

- feat: add user data replacements in LLM generation and update UI components

## [2026-12-13 23:01]

- fix(security): sanitize user-generated content in asset handling

## [2026-12-13 13:52]

- Fixes imported module dependencies for asset modules and adds modular exports.

## [2026-12-13 14:35]

- feat: add svg sanitization and improve file upload handling

## [2026-12-11 22:35]

- `Refactor: Import optimization for frontend assets with Vite dependency mapping`

## [2026-12-13 02:37]

- feat: enhance LLM generation and apps studio with new discussion features

## [2026-12-11 22:33]

- refactor: consolidate app management logic and update configuration

## [2026-12-11 12:00]

- fix(backend): resolve NoCacheStaticFiles override error in modern Starlette

## [2026-12-11 03:50]

- Fixing minor imports and enhancing bundle mapping for frontend assets

## [2026-12-11 11:35]

- feat: add static file serving and enhance auth/task stores

## [2026-12-11 03:45]

- fix(webui): remove duplicate comment and add template v-else in bulk config modal

## [2026-12-11 03:33]

- feat(user): add Power BI and Outlook capability flags

## [2026-12-11 03:22]

- feat: enhance admin user management, image editing, and studio interfaces

## [2026-12-09 02:12]

- `fix: bump lollms-client to v1.23.1 and update related dependencies for stability`

## [2026-12-09 02:02]

- Fixing custom scrollbar implementation in binding card UI component.

## [2026-12-09 10:29]

- feat: enhance token quota management and add logging to generation metrics

## [2026-12-09 01:39]

- Fixing `custom-scrollbar` styling and aligning imports in the frontend assets.

## [2026-12-09 00:07]

- Fixing minor build/export issues and refactoring imports for consistency:

## [2026-12-07 23:49]

- feat(voices): enhance meeting memo and text visualization components

## [2026-12-07 21:31]

- feat: enhance STT, bindings management, discussion artefacts, and voices studio

## [2026-12-03 14:03]

- feat: enhance token consumption analytics export and panel display

## [2026-12-03 00:53]

- feat: implement user management endpoints and enhance STT/session capabilities

## [2026-11-29 23:51]

- Fixing custom scrollbar implementation and optimizations for asset imports.

## [2026-11-29 20:27]

- fix: scrollbar styling and optimize assets loading

## [2026-11-29 23:27]

- fix(webui): update artefact import wizard and dashboard components

## [2026-11-29 17:46]

- fix(frontend): correct BindingCard.vue file path

## [2026-11-29 15:14]

- feat(admin): add system management endpoints and dashboard components

## [2026-11-29 05:12]

- frontend: Fix minor import errors and enable asset compilation for all distribution assets

## [2026-11-29 05:08]

- fix: update binding management and openai session configuration

## [2026-11-26 05:25]

- Fixing module dependencies for frontend assets

## [2026-11-26 05:22]

- feat(user): enhance user statistics with token counts and dashboard settings

## [2026-11-26 04:03]

- feat(admin): enhance user management and system reports with token consumption and stats

## [2026-11-26 03:15]

- feat(admin): add system management and token quota features

## [2026-11-23 14:46]

- Fix XML parser security for skill-related content and update asset routing

## [2026-11-23 03:10]

- fix: binding modules and UI components

## [2026-11-23 02:03]

- feat(admin): enhance bindings management and refine zoos with security tests

## [2026-11-21 18:46]

- feat: add system management endpoints and admin store actions

## [2026-11-20 15:22]

- feat(dashboard): add top users leaderboard with source and metric filters

## [2026-11-20 01:21]

- Fixing CSS import syntax and updating component imports in the frontend assets directory.

## [2026-11-20 09:54]

- fix: resolve admin dashboard issue in system management and store

## [2026-11-20 00:20]

- Fixing minor JSX errors in admin-related modals and components.

## [2026-11-20 01:11]

- feat(admin): add global generation stats and daily limits

## [2026-11-18 23:12]

- Fixing minor references and simplifying for commit:

## [2026-11-19 21:38]

- feat: add field labels for settings policies and personality refinement features

## [2026-11-18 23:03]

- refactor(frontend): update discussion layout, settings, and modals

## [2026-11-18 17:29]

- Fixes missing UI components and optimizes frontend assets.

## [2026-11-18 16:14]

- feat: add generation metrics and user stats functionality

## [2026-11-18 09:55]

- docs: add LoLLMS constitution values

## [2026-11-18 08:46]

- feat: add generation metrics and online status to user management

## [2026-11-18 00:10]

- chore(deps): update lollms-client to version 1.22.12

## [2026-11-17 22:34]

- `Fix client-side dependency version of ascii_colors to 0.13.10`

## [2026-11-18 00:07]

- feat: add per-field admin settings policy management

## [2026-11-16 16:17]

- fix(webui): restore correct alignment and sizing for image comparison viewer

## [2026-11-16 02:17]

- Fixing static files and refactoring frontend modules into assets:

## [2026-11-16 01:44]

- refactor: remove rag metadata mode settings

## [2026-11-15 20:31]

- feat(webui): refactor image editor toolbar and studio routing

## [2026-11-15 13:13]

- Refactor: Remove unused assets and clean up dependencies in dist/assets

## [2026-11-12 02:43]

- Fix: Remove orphaned and unused assets from frontend/dist/assets

## [2026-11-15 13:09]

- feat(image): add timelapse generation and refine image editing workflows

## [2026-11-11 23:52]

- `Remove redundant asset references and optimize build pipeline for frontend modules`

## [2026-11-12 02:39]

- fix(frontend): update video studio view

## [2026-11-11 23:47]

- feat: add project management features to video studio and enhance UI components

## [2026-11-11 22:12]

- feat(backend): enhance binding management and video studio functionality

## [2026-11-11 21:49]

- feat: add TTV binding support to lollms_v1 router

## [2026-11-11 20:28]

- feat: add video generation feature

## [2026-11-10 05:30]

- Fix: Update version of `ascii_colors` to latest major-minor patch.

## [2026-11-10 04:23]

- fix: harden personality installation with path traversal and filename safety checks

## [2026-11-10 02:55]

- feat(flow-engine): add graph-based workflow execution engine

## [2026-11-10 02:25]

- chore: remove requirements_parisneo.txt

## [2026-11-10 02:05]

- feat(security): add security enhancements and update configuration

## [2026-11-10 04:54]

- Fix: Update version of lollms-client to v1.22.2

## [2026-11-09 12:08]

- Fix: Cleanup removed assets by replacing deleted static files with dynamic modules.

## [2026-11-09 12:07]

- Fix handbag API and frontend data store interactions, update LLM client version to latest stable minor patch.

## [2026-11-09 06:36]

- Fixes frontend asset paths and optimizes session handling; updates datastore query logic for better context management:

## [2026-11-09 05:35]

- fix import and minor formatting issues in datastore.py and stores.py routers

## [2026-11-08 17:39]

- Fixing imports and API inconsistencies for better user management.

## [2026-11-08 09:42]

- feat: update session handling and cleanup frontend assets

## [2026-11-08 05:09]

- Fix missing TTV model configs: add `ttv_binding_model_name` and `ttv_models_config` columns

## [2026-11-05 03:39]

- Fix: Update version of lollms-client in requirements.txt to 1.21.8.

## [2026-11-05 03:24]

- Fixing infrastructure and frontend routing components:

## [2026-11-05 00:34]

- feat: enhance vision capability guard with model name heuristics

## [2026-11-05 00:29]

- feat: add Helpe to OpenAI V1 service

## [2026-11-04 23:12]

- fix(backend): surface tool_choice rejection errors as HTTP 400 instead of silently failing

## [2026-11-04 22:54]

- fix: add missing Response import to openai_v1

## [2026-11-04 22:36]

- feat(backend): add OpenAI V1 API support

## [2026-11-04 22:26]

- fix: prevent unbound local variable error in chat completions

## [2026-11-04 22:06]

- refactor: update tools section in openai_v1.py

## [2026-11-04 22:07]

- Refactored frontend assets migration: Remove 195+ legacy components from dist/assets (including AboutView-DWaJZ4TW.js, AccountSettings-AQok65Jw.js) and replace with Vite-compatible ES modules.

## [2026-11-04 15:03]

- feat(artefacts): implement office file handling and refine UI components

## [2026-11-03 02:16]

- `fix: update light-weight manifest scan functionality and improve zoo personality resolution logic`

## [2026-11-03 01:54]

- Fix: [`personalities_zoo.py`] - Refactor dynamic configuration validation and add comprehensive error handling

## [2026-11-03 01:11]

- fix security vulnerabilities in backend and improve frontend UX for managing personality data

## [2026-10-30 07:50]

- feat(discussion): support active tools in discussion configuration

## [2026-10-29 16:41]

- chore: update tiktoken version and fix safe_store path; remove obsolete run_windows.bat

## [2026-10-29 08:41]

- feat(social): add AI-generated post support and JSON extraction utilities

## [2026-10-28 01:07]

- feat: (LLM) Fix concurrency issues in generation backend and add URL parsing functionality for external API calls

## [2026-10-27 15:11]

- fix: move `client_aborted` initialization before the main generation try-block

## [2026-10-26 22:03]

- fix: cleanup leftover assets — merged old asset imports into main __vite__mapDeps for consistency

## [2026-10-26 21:45]

- feat: add image generation and artifact support

## [2026-10-26 21:41]

- `Fix LLM runtime parameter handling and introduce session socket module, enabling better concurrency and caching management for LLM services.`

## [2026-10-26 08:17]

- fix(admin): harden pip install with PEP 668 retry and richer error output

## [2026-10-26 03:00]

- feat: import-blocking: prevent startup loop blocking by background-prewarming sentence_transformers

## [2026-10-26 02:57]

- Cleanup: Remove obsolete frontend assets and consolidate Vite configuration.

## [2026-10-26 02:34]

- feat(build): group canvg + pdfjs-dist with shared runtime deps in one chunk

## [2026-10-26 01:55]

- `Fix display of user name and discussion options for UX improvements in the UI, align with expected workflows.`

## [2026-10-26 01:54]

- cleanup: Remove unused assets from frontend/dist/assets - about view components

## [2026-10-26 01:26]

- feat(image-generation): add streaming image generation with live progress

## [2026-10-26 01:33]

- `fix: update pipmaster version to 1.2.2 for the requirements.txt file`

## [2026-10-25 16:21]

- feat(artefacts): add "as_is" import mode for artefact handling

## [2026-10-25 16:24]

- # Fix LoLLMs project dependencies for Paris deployment environment

## [2026-10-24 00:26]

- refactor: Cleanup and optimize frontend assets and build pipeline

## [2026-10-24 17:03]

- chore(deps): bump pipmaster from 1.1.13 to 1.2.0

## [2026-10-22 13:00]

- feat(user): add personality and user context settings for individual users

## [2026-10-22 08:04]

- chore(deps): bump lollms-client from 1.20.20 to 1.20.23

## [2026-10-22 07:40]

- chore(frontend/webui): bump postcss-selector-parser from 6.0.10 to 7.1.7

## [2026-10-22 07:30]

- bump werkzeug from 3.1.6 to 3.1.9

## [2026-10-21 23:30]

- feat(artefacts): add artefact context and image studio enhancements with updated frontend components

## [2026-10-21 00:49]

- Refine backend and frontend configurations:

## [2026-10-19 10:05]

- Cleanup: remove dead code for AboutView, AccountSettings, AddFriend, AdminCreateUserModal,

## [2026-10-19 10:03]

- `fix: update vibe-themes—fix inconsistencies and minor adjustments for [flat|forest|glass|indigo|lavender|monochrome|ocean|paper|skeuo|sunset] CSS stylesheets`

## [2026-10-18 16:54]

- feat(data-zone): add artefact syncing between LLM generation and discussion views

## [2026-10-13 23:32]

- fix(discussion): optimize LLM generation core logic to enhance performance for large-scale text processing

## [2026-10-12 12:54]

- refactor: backend(generation): update LLM generation config for better modularization

## [2026-10-11 23:43]

- Update frontend assets and LLM generation module to reflect new skills list integration:

## [2026-10-11 22:07]

- feat(markdown-parser): refactor markdown parsing and theme-related UI components for better interactive chat interface

## [2026-10-08 22:34]

- fix(deps): remove unused assets for static modules in vite

## [2026-10-08 22:21]

- fix(discussion): restructure discussion router logic to implement RAG improvements

## [2026-10-06 23:00]

- feat(app-store): remove unused asset files for AboutView, AddFriend, and AdminCreateUserModal

## [2026-10-05 09:31]

- `cleanup: remove unused JS assets for admin user interface components -- includes removal of about view, account settings, add friend, admin create user modal, admin panel and related utility files from the frontend assets folder`

## [2026-10-04 22:37]

- Update frontend asset bundle by removing deprecated/legacy UI components (e.g., AboutView, AddFriend) and consolidate router configurations.

## [2026-10-01 23:32]

- refactor(llm,ui): improve LLM generation router import and update frontend message rendering and discussion processing logic

## [2026-09-28 02:00]

- chore(deps): upgrade lollms-client from 1.20.2 to 1.20.5

## [2026-09-28 01:51]

- feat(generation): enhance LLM router with reasoning effort and thinking activation

## [2026-09-26 12:07]

- `fix(bindings): update LLMS and RAG bindings management API to support new universal profiles feature`

## [2026-09-25 08:27]

- v1

## [2026-09-25 06:11]

- `fix(client): bump lollms-client version to 1.20.2`

## [2026-09-25 05:52]

- feat(lollms): bump client library version to 1.20.1

## [2026-09-25 01:33]

- fix(doc-parser): update safe-store version to v3.7.3

## [2026-09-25 01:32]

- Update LLM-related CLI and service module configurations to integrate STT (Speech-to-Text) and TTV (Text-to-Voice) bindings into the existing LLMs infrastructure, with support for model graph execution utilities.

## [2026-09-24 21:24]

- `fix(backend/generation): update LLM router implementation to include blocking call support`

## [2026-09-24 19:57]

- fix(generation): update reasoning effort logic to handle true/false responses for thinking activation

## [2026-09-24 18:41]

- feat(llm-generator): fix model_name override logic

## [2026-09-24 17:05]

- fix(session): resolve minor formatting inconsistencies in session query handling

## [2026-09-24 12:30]

- feat(backend): add discussion context router and message parser for model prompt interaction

## [2026-09-24 12:28]

- fix(api): update max context size to 32k in discussion and session contexts

## [2026-09-24 07:54]

- ---

## [2026-09-23 00:59]

- fix(db): add rate limit configuration for API responses

## [2026-09-22 22:41]

- fix(service): align API response formats for OLLAMA and OpenAI services

## [2026-09-21 11:48]

- fix(backend): migrate static assets to JS format

## [2026-09-20 21:25]

- `fix(backend): update LLM generation router and add missing parent message ID`

## [2026-09-18 17:14]

- backend/db/base.py: remove a stale cancelled entry (commented-out) from the `TaskStatus` enum.

## [2026-09-18 09:28]

- fix(model_upgrade): update OpenAI v1 API module to implement new model profile fetching feature

## [2026-09-18 08:50]

- fix(api): update service configurations for openai and ollama modules—fix API endpoints to support new prompts

## [2026-09-16 11:49]

- feat(assets): remove obsolete front-end user interfaces (e.g., about-view assets)

## [2026-09-15 23:04]

- fix(downloader): enable URL validation and SSRF protection for image downloads

## [2026-09-13 23:18]

- Fix: Removed frontend assets from scope and focus on backend/routers/discussion/utils.py

## [2026-09-11 00:07]

- fix(llm): update LLM generation context settings to 32K

## [2026-09-09 21:57]

- ---

## [2026-09-08 22:58]

- fix(config): refactor session client for better LLM binding resolution

## [2026-09-08 11:33]

- fix(database): update migration with new schema migrations and fix exception handling for validation

## [2026-09-08 06:07]

- `fix(dist): update and remove stale asset files for frontend distribution`

## [2026-09-07 20:56]

- fix(ssrf): update security imports to include Dict and Li...

## [2026-09-07 20:35]

- `refactor: build esm deps for assets -- remove unused UI components from dist'`

## [2026-09-06 23:17]

- fix(admin_routing): update available models API to add missing model validation logic

## [2026-09-06 21:41]

- # Commit message for frontend asset deletions and backend minor tweaks

## [2026-09-04 12:26]

- build(deps): bump lollms-client from 1.18.2 to 1.18.4

## [2026-09-04 12:11]

- feat(core): enhance discussion context management and artefact handling

## [2026-09-03 00:00]

- refactor(backend/frontend): improve discussion context and social features

## [2026-09-02 12:40]

- chore: update gitignore and remove unused auto_load parameter from artefact import

## [2026-09-02 05:22]

- feat(admin): enhance bot and bindings management and update frontend assets

## [2026-09-01 01:20]

- feat(backend): enhance data store management and LLM generation routing

## [2026-08-31 22:43]

- feat(admin): update user and bindings management with frontend assets and backend refinements

## [2026-08-27 02:44]

- feat(generation): disable episodic memory by default in llm router

## [2026-08-27 02:42]

- feat(backend): enhance data store queries and discussion artefacts management

## [2026-08-26 15:35]

- fix(backend): correct field name and cached user attribute access, return artefacts on commit

## [2026-08-23 22:29]

- feat(auth): implement user registration and password reset functionality

## [2026-08-23 19:05]

- fix(backend): improve XML validation, token encoding, and session activity tracking

## [2026-08-23 18:07]

- refactor(backend): update user authentication and admin management logic

## [2026-08-20 23:29]

- build(frontend): rebuild production assets and update layout components

## [2026-08-20 22:50]

- feat(voices): implement voice studio and STT enhancements

## [2026-08-20 01:34]

- feat(social): implement mentions functionality and update social components

## [2026-08-19 16:32]

- feat(social): implement direct messaging and social feed functionality

## [2026-08-19 15:03]

- build(frontend): rebuild assets and update image editor and auth stores

## [2026-08-19 01:16]

- build(frontend): rebuild production assets and update ImageEditorView

## [2026-08-19 00:14]

- build(frontend): generate production build assets

## [2026-08-18 23:56]

- build(deps): upgrade ascii_colors from 0.11.26 to 0.12.1

## [2026-08-18 23:38]

- build(frontend): generate production assets

## [2026-08-18 23:01]

- build(frontend): rebuild production assets and update auth logic

## [2026-08-18 21:28]

- feat(image-studio): implement image generation and studio enhancements

## [2026-07-16 14:56]

- refactor(admin, discussion): update user and bindings management and refresh frontend assets

## [2026-07-16 13:35]

- feat(bindings): improve TTI model alias management and update frontend assets

## [2026-07-16 10:56]

- feat(llm): update openai generation and refresh frontend assets

## [2026-07-15 00:29]

- build(frontend): rebuild and update production assets

## [2026-07-15 00:21]

- feat(discussion): enhance artefact management and refine backend routers

## [2026-07-13 08:22]

- build(frontend): rebuild production bundle artifacts

## [2026-07-12 09:41]

- refactor: update artefacts, memories, and openai_v1 routers

## [2026-07-01 09:24]

- fix(session): ensure user_ui_level is cast to integer

## [2026-06-29 00:53]

- fix(memory): update lollms_memory import path and ignore data_workspace

## [2026-06-24 23:21]

- chore(deps): bump lollms-client from 1.15.2 to 1.15.5

## [2026-06-22 06:23]

- chore(deps): bump lollms-client from 1.14.23 to 1.15.2

## [2026-06-22 06:23]

- chore(deps): bump lollms-client from 1.14.23 to 1.15.2

## [2026-06-15 22:22]

- build(deps): downgrade lollms-client to 1.14.23

## [2026-06-15 01:12]

- build(frontend): rebuild production assets

## [2026-06-15 01:12]

- refactor(discussion): improve artefact handling and update frontend assets

## [2026-06-11 05:52]

- build(frontend): rebuild distribution assets and update dependencies

## [2026-06-08 14:54]

- chore(build): regenerate frontend dist assets and update backend services

## [2026-06-08 02:14]

- build(frontend): regenerate distribution assets

## [2026-06-08 01:39]

- chore(deps): bump lollms-client from 1.14.13 to 1.14.15

## [2026-06-08 01:16]

- chore: update frontend production build and backend session handling

## [2026-06-05 09:10]

- feat(dependencies): update lollms-client version

## [2026-06-04 00:39]

- Refactor file path construction in artifacts router

## [2026-06-04 00:33]

- feat(system): Integrate LLM service routing and refactor frontend UI components

## [2026-06-03 15:24]

- feat(feature): Implement core artefact management, discussion, and personalized settings

## [2026-06-03 15:24]

- feat(feature): Implement core artefact management, discussion, and personalized settings

## [2026-06-02 07:11]

- build(frontend): regenerate distribution assets after flow updates

## [2026-06-01 23:37]

- fix(ui): prevent path traversal in SPA catch-all route

## [2026-06-01 23:21]

- chore(deps): bump lollms-client from 1.14.8 to 1.14.9

## [2026-05-31 23:24]

- test(backend): add LaTeX compilation security tests

## [2026-05-31 22:53]

- feat(artefacts): add category field to saved artefacts

## [2026-05-31 22:53]

- feat(artefacts): add category support to saved artefacts and rebuild frontend

## [2026-05-31 22:53]

- feat(artefacts): add category support to saved artefacts and update discussion UI

## [2026-05-31 13:52]

- fix(backend): add missing imports and update global settings bootstrap

## [2026-05-31 00:34]

- chore(deps): bump lollms-client from 1.14.6 to 1.14.7

## [2026-05-31 00:14]

- feat: update artefact handling and frontend components

## [2026-05-30 11:22]

- feat: improve discussion artefact handling and refresh UI build

## [2026-05-28 06:55]

- feat(artefacts): update global list and card components

## [2026-05-27 19:31]

- chore(deps): bump lollms-client from 1.14.2 to 1.14.4

## [2026-05-27 17:31]

- chore(deps): bump lollms-client from 1.14.1 to 1.14.2

## [2026-05-27 15:55]

- chore(frontend): rebuild distribution assets after artefact and discussion updates

## [2026-05-27 15:27]

- feat(artefacts): update artefact UI components and rebuild frontend dist

## [2026-05-27 13:53]

- feat(artefacts): major discussion artefact system overhaul

## [2026-05-26 00:11]

- feat(chat): integrate artefact and memory zones with discussion backend

## [2026-05-22 14:33]

- feat(chat): update message rendering and discussion backend

## [2026-05-22 02:12]

- chore(deps): bump lollms-client from 1.13.21 to 1.13.22

## [2026-05-22 01:50]

- feat(user,artefacts): add user capability flags and update artefact workflows

## [2026-05-21 01:46]

- build(frontend): regenerate dist assets after source changes

## [2026-05-21 01:20]

- feat(artefacts): add StackOverflow import support and optimize WebSocket payloads

## [2026-05-18 21:15]

- build(deps): bump lollms-client from 1.13.18 to 1.13.19

## [2026-05-18 20:59]

- chore(deps): bump pipmaster from 1.1.11 to 1.1.12

## [2026-05-18 20:58]

- chore(deps): bump pipmaster from 1.1.11 to 1.1.12

## [2026-05-18 20:48]

- chore(deps): bump lollms-client from 1.13.15 to 1.13.16

## [2026-05-18 12:56]

- feat: harden auth security, add session cache, and refresh UI build

## [2026-05-15 17:25]

- build(frontend): regenerate production assets after ChatInput.vue update

## [2026-05-15 14:58]

- ci: remove LoLLMS CI GitHub workflow

## [2026-05-15 14:50]

- ci: fix install scripts validation check in workflow

## [2026-05-15 14:46]

- ci: simplify branch syntax and rebuild frontend dist assets

## [2026-05-15 14:20]

- style(ci): format branch lists for readability in push trigger

## [2026-05-15 14:18]

- ci: suppress npm funding and audit messages in CI pipeline

## [2026-05-15 14:14]

- ci: add frontend security scan job to CI workflow

## [2026-05-15 13:43]

- refactor(chat): collapse execution timeline by default

## [2026-05-15 08:41]

- build(frontend): regenerate dist assets after chat UI and style updates

## [2026-05-14 13:34]

- chore(frontend): rebuild production bundle after UI fixes

## [2026-05-14 12:59]

- build(frontend): regenerate production bundle and update processing block

## [2026-05-14 10:31]

- build(frontend): regenerate dist assets after CodeMirror and message renderer updates

## [2026-05-14 09:06]

- chore(build): regenerate frontend production assets after UI updates

## [2026-05-11 20:55]

- feat(openai_v1): add thread pool executor for async operations

## [2026-05-11 01:37]

- chore(changelog): add missing lollms-client dependency bump entry for requirements.txt

## [2026-05-11 01:37]

- chore(deps): bump lollms-client from 1.13.11 to 1.13.13 in requirements.txt

## [2026-05-11 01:37]

- chore(deps): bump lollms-client from 1.13.11 to 1.13.13

## [2026-05-08 15:21]

- refactor(openai_v1): streamline chat completions streaming and tool formatting logic

## [2026-05-07 08:41]

- chore(deps): bump lollms-client from 1.13.9 to 1.13.10

## [2026-05-07 07:43]

- chore(deps): bump lollms-client from 1.13.8 to 1.13.9

## [2026-05-07 06:19]

- chore(deps): bump lollms-client from 1.13.7 to 1.13.8

## [2026-05-04 01:21]

- chore(deps): bump safe_store from 3.4.2 to 3.5.0

## [2026-05-03 22:07]

- refactor: remove orphaned chat panel and context manager modules

## [2026-05-01 20:45]

- feat(user): add skills building flag and personality generation support

## [2026-04-27 23:51]

- feat(changelog): document inline_widgets_enabled user preference addition

## [2026-04-27 23:50]

- feat(user): add inline_widgets_enabled user preference

## [2026-04-27 23:22]

- feat(ui): regenerate frontend build and update chat/settings components

## [2026-04-27 22:55]

- feat: update chat UI, message rendering, and backend export improvements

## [2026-04-27 00:48]

- refactor(discussion): simplify artefacts router and update critique phase handling

## [2026-04-27 00:24]

- chore(frontend): rebuild dist assets after personality components update

## [2026-04-27 00:09]

- refactor(ui): restructure header layout and navigation routing

## [2026-04-26 23:13]

- chore(deps): bump lollms-client from 1.13.4 to 1.13.5

## [2026-04-21 02:58]

- chore: remove debug prints and bump safe_store to 3.4.2

## [2026-04-14 07:20]

- chore(deps): bump safe_store from 3.3.8 to 3.4.0

## [2026-04-13 03:14]

- rebuild: regenerate frontend bundles and update artefact handling

## [2026-04-09 23:38]

- fix(artefacts): use add_artefact for new youtube transcripts instead of update_artefact

## [2026-04-07 09:49]

- feat: add StackOverflow import and fun fact asset upload support

## [2026-04-03 12:45]

- feat(artefacts): enhance discussion artefact handling and rebuild UI

## [2026-04-02 01:03]

- build(frontend): regenerate dist assets after component updates

## [2026-04-01 23:52]

- build(frontend): regenerate distribution assets

## [2026-04-01 15:00]

- build: regenerate frontend assets and update artefact/CodeMirror components

## [2026-04-01 14:16]

- chore(frontend): rebuild production assets

## [2026-04-01 12:09]

- chore(deps): bump picomatch and yaml to latest patch versions

## [2026-03-31 16:27]

- build(deps): bump lollms-client from 1.12.14 to 1.13.0

## [2026-03-31 01:02]

- feat(user-context): add user context settings and memory features

## [2026-03-26 22:04]

- fix(admin): update bindings management and refresh frontend build

## [2026-03-26 00:59]

- """Generate commit message from summarized changes."""

## [2026-03-22 22:17]

- chore(deps): bump lollms-client from 1.12.6 to 1.12.9

## [2026-03-22 22:15]

- Rebuild frontend assets after discussions store and chat input updates

## [2026-03-21 16:22]

- feat: enhance artefact management and chat interface with file upload improvements

## [2026-03-16 07:24]

- feat: enhance LLM streaming generation and chat discussion handling

## [2026-03-16 01:11]

- chore: rebuild frontend production assets

## [2026-03-16 00:55]

- feat: enhance artefact update logic with image retention and rebuild frontend

## [2026-03-15 23:55]

- chore: rebuild frontend assets and sync dependencies

## [2026-03-15 23:27]

- feat: add image annotation support and refine discussion message schema

## [2026-03-15 15:08]

- Refactor binding description retrieval to use `lollms_client` helper

## [2026-03-15 15:01]

- feat: update bindings management and rebuild frontend assets

## [2026-03-15 02:12]

- chore: rebuild frontend production assets

## [2026-03-15 01:48]

- **feat(frontend): rebuild assets after LLM bindings settings update**

## [2026-03-15 01:32]

- Fix degraded client fallback and ensure registry consistency on binding deletion

## [2026-03-15 00:42]

- feat: update user context settings, email notes modal, and session client initialization

## [2026-03-14 23:23]

- build(frontend): rebuild production assets with updated components

## [2026-03-14 23:06]

- feat: enhance discussion generation, notebook management, and UI rendering

## [2026-03-14 16:21]

- feat: add email notification preferences and enhance admin user management

## [2026-03-13 03:32]

- feat: enhance discussion artifacts, update user schema, and refresh UI

## [2026-03-13 03:30]

- feat: refactor user management, discussion system, and frontend components

## [2026-03-12 09:03]

- feat: enhance discussion artefact management and UI integration

## [2026-03-11 16:01]

- feat: enhance personality management and RAG tool integration

## [2026-03-09 07:28]

- chore: rebuild frontend assets and update artifact split view logic

## [2026-03-09 03:18]

- chore: update frontend build and refine discussion artefact handling

## [2026-03-09 00:16]

- feat: upgrade ascii_colors and expand LLM generation streaming logic

## [2026-03-05 08:53]

- chore: rebuild frontend assets and update discussion task logic

## [2026-03-05 08:32]

- chore: rebuild frontend production assets

## [2026-03-05 03:44]

- feat: enhance skill processing and discussion message handling

## [2026-03-04 20:27]

- feat: add skill tag processing and user context settings

## [2026-03-04 15:23]

- chore: rebuild frontend assets and update Mermaid diagram support

## [2026-03-04 12:49]

- feat: update LLM generation logic and rebuild frontend assets

## [2026-03-04 00:24]

- feat: add YouTube transcript import and update bot management

## [2026-03-03 07:22]

- chore: rebuild frontend assets and update artefacts router

## [2026-03-01 21:03]

- chore(deps): bump lollms-client to 1.11.11 and ascii_colors to 0.11.15

## [2026-02-27 13:01]

- feat(ws): add detailed diagnostics for oversized WebSocket payloads

## [2026-02-26 01:51]

- refactor(logging): unify output styling with ASCIIColors.panel()

## [2026-02-23 14:35]

- refactor(openai_v1): remove debug print statement

## [2026-02-23 14:35]

- refactor(openai_v1): simplify personality success logging

## [2026-02-23 14:29]

- build(frontend): rebuild dist assets and optimize backend task serialization

## [2026-02-23 03:03]

- chore: release build artifacts and add data store export functionality

## [2026-02-22 20:58]

- fix: replace deprecated 'regex' with 'pattern' in Query parameter

## [2026-02-19 22:25]

- feat(db): add host field to App model and reorder columns

## [2026-02-18 03:28]

- chore: comment out verbose startup logs and bump ascii_colors to 0.11.13

## [2026-02-17 07:04]

- chore(deps): enable and upgrade ScrapeMaster to 0.8.0

## [2026-02-16 03:30]

- feat: add language parameter to TTS endpoints

## [2026-02-13 10:13]

- refactor(discussion): remove generation submodule and relocate LLM/STT/TTI/TTS utilities

## [2026-02-13 06:40]

- chore(deps): bump ScrapeMaster from 0.6.0 to 0.8.0

## [2026-02-12 08:38]

- chore(deps): bump ascii_colors from 0.11.8 to 0.11.9

## [2026-02-11 01:38]

- fix(ui): rebuild frontend assets and update password reset modal

## [2026-02-06 01:58]

- feat(settings): add user context settings component and rebuild frontend

## [2026-02-04 01:53]

- feat(notebooks): add RLM flag support and enhance recursive processing

## [2026-02-01 23:57]

- feat(notebooks): implement async task-based notebook processing with UI updates

## [2026-01-29 01:58]

- build(frontend): rebuild distribution assets with updated hashes

## [2026-01-29 01:17]

- build(frontend): regenerate production build with notebook improvements

## [2026-01-28 22:05]

- feat(notebooks): add Markdown export format

## [2026-01-26 22:51]

- Added new feature toggles to the User model

## [2026-01-26 22:31]

- **feat: overhaul backend models, migrations, and LLM generation logic; update frontend assets**

## [2026-01-26 18:24]

- **refactor(ui): purge obsolete bundled UI assets and update entry HTML**

## [2026-01-26 17:57]

- Update Ollama dependency to latest patch version

## [2026-01-26 17:38]

- chore: bump safe_store dependency from 3.3.6 to 3.3.7

## [2026-01-26 01:17]

- chore: bump safe_store dependency to 3.3.6

## [2026-01-26 01:02]

- Update safe_store dependency to latest patch version

## [2026-01-26 00:29]

- **chore(deps): bump `lollms-client` from 1.11.1 to 1.11.2**

## [2026-01-26 00:10]

- **feat: Add image generation settings and extensive UI asset updates**

## [2026-01-23 08:12]

- **chore: purge obsolete UI asset bundles and tweak index.html**

## [2026-01-21 12:50]

- **feat: extend admin user model & clean up UI assets**

## [2026-01-20 08:13]

- chore(deps): bump lollms-client to 1.11.1

## [2026-01-19 03:15]

- feat(notebook): add tab support and extend schema

## [2026-01-19 01:10]

- feat(notebook): enhance model, API & add UI assets

## [2026-01-18 21:34]

- feat(admin): enhance bindings UI and slides making workflow

## [2026-01-18 19:57]

- chore(build): remove obsolete dist assets

## [2026-01-18 14:58]

- refactor(discussion): update generation and service routers

## [2026-01-17 17:53]

- feat(admin): add admin & social routes, update security and UI assets

## [2026-01-17 14:28]

- feat(social,dm): add input sanitization with bleach

## [2026-01-17 14:28]

- feat(social): add missing imports and update comments

## [2026-01-17 12:55]

- refactor(config): use ASCIIColors for security logs

## [2026-01-17 09:13]

- fix(config): auto‑rotate weak or missing SECRET_KEY

## [2026-01-17 09:02]

- feat(security): auto‑rotate and generate secure SECRET_KEY

## [2026-01-15 01:16]

- chore(build): rebuild frontend assets and update deps

## [2026-01-15 01:03]

- build(frontend): rebuild production assets

## [2026-01-15 00:58]

- build(frontend): rebuild UI assets after backend changes

## [2026-01-13 01:38]

- chore(deps): update lollms-client to 1.10.1

## [2026-01-13 01:35]

- feat(admin): rebuild frontend and update bindings API

## [2026-01-12 21:18]

- build(frontend): regenerate production build assets

## [2026-01-12 02:34]

- feat(notebook): enhance notebook system with tab support

## [2026-01-12 01:55]

- feat(notebooks): implement herd mode functionality

## [2.1.0] - "Restart" - 2025-12-28

This version marks a complete architectural evolution from the legacy `lollms_webui` (v1.16.0 "Twins"). LoLLMs is now a full-scale, multi-user AI orchestration platform.

### Added
- **Multi-User Foundation**: High-performance SQLite/SQLAlchemy backend replacing legacy YAML files. Supports secure authentication (JWT), user registration modes, and persistent session management.
- **LoLLMs Client Integration**: Core logic moved to the unified `lollms_client` library for faster, more reliable model interactions.
- **SafeStore (RAG) Studio**: Full implementation of Retrieval Augmented Generation. Create persistent Data Stores, index massive document libraries, and perform semantic search across your local knowledge.
- **AI Social Feed**: A community-driven feed allowing users to share posts and interact. Featuring `@lollms`—an autonomous bot capable of researching topics via Google, DuckDuckGo, ArXiv, and real-time Web Scraping.
- **Messaging & Groups**: Direct messaging system between users and the ability to organize chats into nested, hierarchical groups.
- **Specialized Studios**:
    - **Notebook Studio**: Document-based writing with integrated AI editing and long-form research.
    - **Image Studio**: Advanced control over TTI (Text-to-Image) with prompt history and generation workflows.
    - **Voice Studio**: Design and test high-quality AI voices using the new TTS (Text-to-Speech) pipeline.
- **MCP Bridge**: Native support for Model Context Protocol (MCP), allowing any model to use external tools like calculators, search engines, and local file systems.
- **Admin Command Center**: Real-time hardware monitoring (GPU/CPU/RAM), user provisioning (SCIM), Single Sign-On (SSO) configuration, and global service management.
- **Multi-Worker Synchronization**: New Communication Hub (ComHub) for seamless event broadcasting across high-concurrency server clusters.
- **Auto-Posting Service**: Configurable bot scheduler that uses knowledge bases to generate engaging community content autonomously.

### Changed
- **UI Redesign**: Complete shift to a modern, responsive Vue 3 + Tailwind CSS interface with beginner to expert UI levels.
- **API Standard**: Fully compatible OpenAI v1 and Ollama v1 endpoints serving local models to external applications.

### Fixed
- Resolved many concurrency issues inherent in the single-user architecture of previous versions.
- Improved model loading performance with intelligent process caching.

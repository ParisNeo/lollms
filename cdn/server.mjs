
/**
 * Simplified LoLLMs — self-hosted asset CDN.
 *
 * A zero-dependency Node static server that replaces the public CDNs the WebUI
 * used to depend on. Two roots are exposed:
 *
 *   /npm/<package>/<path>   ->  frontend/webui/node_modules/<package>/<path>
 *   /pyodide/<path>         ->  cdn/pyodide/<path>
 *
 * Why a real server instead of Vite imports for everything: the small
 * libraries (KaTeX, Cytoscape, …) are npm dependencies and are bundled straight
 * into the app by Vite — they never touch the network at runtime. Only the
 * multi-megabyte Python runtime (Pyodide wasm + stdlib) is too big to bundle,
 * so it is served from here and wired in via `window.__LOLLMS_CDN__`.
 *
 * Contract:
 *   - GET/HEAD only, path traversal is rejected, only allow-listed extensions
 *     are served, responses carry a long immutable cache header.
 *   - Port comes from CDN_PORT (default 9777), bound to 127.0.0.1 by default
 *     (set CDN_HOST to change).
 *
 * Usage:  node cdn/server.mjs        (or: npm run cdn, from the repo root)
 */

import http from 'node:http';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..');

const PORT = Number(process.env.CDN_PORT || 9777);
const HOST = process.env.CDN_HOST || '127.0.0.1';

const NPM_ROOT = path.join(REPO_ROOT, 'frontend', 'webui', 'node_modules');
// Pyodide is installed as an npm dependency (`npm i pyodide@0.25.1` in
// frontend/webui); a hand-vendored copy under cdn/pyodide/ still wins when a
// deployment needs a different build.
const PYODIDE_VENDORED = path.join(__dirname, 'pyodide');
const PYODIDE_ROOT = fs.existsSync(PYODIDE_VENDORED)
    ? PYODIDE_VENDORED
    : path.join(NPM_ROOT, 'pyodide');

/** Extensions we are willing to serve. Anything else is a 404. */
const ALLOWED_EXTENSIONS = new Map([
    ['.js', 'text/javascript; charset=utf-8'],
    ['.mjs', 'text/javascript; charset=utf-8'],
    ['.css', 'text/css; charset=utf-8'],
    ['.json', 'application/json; charset=utf-8'],
    ['.wasm', 'application/wasm'],
    ['.whl', 'application/octet-stream'],
    ['.zip', 'application/zip'],
    ['.tar', 'application/x-tar'],
    ['.bz2', 'application/x-bzip2'],
    ['.gz', 'application/gzip'],
    ['.map', 'application/json; charset=utf-8'],
    ['.woff', 'font/woff'],
    ['.woff2', 'font/woff2'],
    ['.ttf', 'font/ttf'],
    ['.svg', 'image/svg+xml'],
    ['.png', 'image/png'],
]);

/** Resolve a URL path segment list inside `root`, refusing traversal. */
function safeResolve(root, segments) {
    const decoded = [];
    for (const raw of segments) {
        let seg;
        try {
            seg = decodeURIComponent(raw);
        } catch {
            return null;
        }
        if (!seg || seg === '.' || seg === '..' || seg.includes('/') || seg.includes('\\') || seg.includes('\0')) {
            return null;
        }
        decoded.push(seg);
    }
    if (decoded.length === 0) return null;
    const resolved = path.resolve(root, ...decoded);
    const rootWithSep = root.endsWith(path.sep) ? root : root + path.sep;
    return resolved.startsWith(rootWithSep) ? resolved : null;
}

/** Map a request pathname to an absolute file path (or null). */
function resolveRequestPath(pathname) {
    const segments = pathname.split('/').filter(Boolean);
    if (segments.length < 2) return null;

    const [scope, ...rest] = segments;
    if (scope === 'pyodide') {
        return safeResolve(PYODIDE_ROOT, rest);
    }
    if (scope === 'npm') {
        // /npm/<package>/<path...>; supports scoped packages (@scope/name).
        if (rest[0]?.startsWith('@')) {
            if (rest.length < 3) return null;
            const [scopeName, pkgName, ...fileParts] = rest;
            return safeResolve(NPM_ROOT, [scopeName, pkgName, ...fileParts]);
        }
        return safeResolve(NPM_ROOT, rest);
    }
    return null;
}

function contentTypeFor(filePath) {
    return ALLOWED_EXTENSIONS.get(path.extname(filePath).toLowerCase()) || null;
}

async function statFile(filePath) {
    if (!filePath || !contentTypeFor(filePath)) return null;
    try {
        const stat = await fsp.stat(filePath);
        return stat.isFile() ? stat : null;
    } catch {
        return null;
    }
}

const server = http.createServer(async (req, res) => {
    if (req.method !== 'GET' && req.method !== 'HEAD') {
        res.writeHead(405, { 'Content-Type': 'text/plain; charset=utf-8', Allow: 'GET, HEAD' });
        res.end('Method Not Allowed');
        return;
    }

    let pathname;
    try {
        pathname = new URL(req.url, `http://${req.headers.host || 'localhost'}`).pathname;
    } catch {
        res.writeHead(400, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Bad Request');
        return;
    }

    if (pathname === '/health') {
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ status: 'ok', npm_root: fs.existsSync(NPM_ROOT), pyodide_root: fs.existsSync(PYODIDE_ROOT) }));
        return;
    }

    const filePath = resolveRequestPath(pathname);
    const stat = await statFile(filePath);
    if (!stat) {
        res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Not Found');
        return;
    }

    res.writeHead(200, {
        'Content-Type': contentTypeFor(filePath),
        'Content-Length': stat.size,
        'Cache-Control': 'public, max-age=31536000, immutable',
        'X-Content-Type-Options': 'nosniff',
        'Access-Control-Allow-Origin': '*',
    });
    if (req.method === 'HEAD') {
        res.end();
        return;
    }
    fs.createReadStream(filePath)
        .on('error', () => {
            res.destroy();
        })
        .pipe(res);
});

server.listen(PORT, HOST, () => {
    console.log(`[cdn] serving on http://${HOST}:${PORT}`);
    console.log(`[cdn] /npm/*     -> ${NPM_ROOT}`);
    console.log(`[cdn] /pyodide/* -> ${PYODIDE_ROOT}`);
});

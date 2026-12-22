
# backend/routers/apps_studio_github.py
"""
GitHub workflow for Apps Studio zoo apps.

A zoo app is a folder inside the official Apps Zoo repository. An administrator
who wants to improve it must be able to:

1. **Fork it into a project** so the edits never touch the shared zoo copy
   (``POST /apps/{project_id}/github/fork``). The new studio project is owned by
   the caller and seeded from the zoo folder, so it is immediately editable.
   When a ``GITHUB_TOKEN`` is configured the upstream repository is also forked
   on GitHub and the fork coordinates are recorded on the project.
2. **Submit the changes back upstream** (``POST /apps/{project_id}/github/submit``).
   The files of the project are committed to GitHub through the REST API. The
   zoo owner (``parisneo``) pushes straight to the upstream default branch; any
   other administrator pushes to a branch of their fork and opens a pull request
   against the upstream repository.

Nothing here runs local ``git``: the Contents API writes one commit per change
set, which keeps the feature portable (no git binary, no credentials on disk)
and lets a token-less deployment still create the local fork project.
"""
import base64
from typing import Any, Dict, Optional
from urllib.parse import quote, urlparse

import httpx
import os

from ascii_colors import trace_exception
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.config import APPS_ZOO_ROOT_PATH
from backend.db import get_db
from backend.db.models.service import AppZooRepository as DBAppZooRepository
from backend.models import UserAuthDetails
from backend.session import get_current_active_user

# The zoo owner may push straight to the upstream repository instead of opening
# a pull request. Compared case-insensitively against the caller's username.
ZOO_OWNER_USERNAME = "parisneo"

GITHUB_API = "https://api.github.com"
FORK_META_KEY = "github_fork"


class ForkPayload(BaseModel):
    """Optional overrides when forking a zoo app into a studio project."""
    title: Optional[str] = None


class SubmitPayload(BaseModel):
    """What the administrator is sending upstream."""
    commit_message: str = "Update app from Apps Studio"
    title: Optional[str] = None
    body: Optional[str] = None


# --------------------------------------------------------------------------- #
# GitHub REST helpers
# --------------------------------------------------------------------------- #
def _github_token() -> Optional[str]:
    token = (os.environ.get("GITHUB_TOKEN") or "").strip()
    return token or None


def _parse_github_url(url: str) -> Optional[Dict[str, str]]:
    """
    Extract ``owner`` / ``repo`` from a GitHub repository URL.

    Accepts both https (``https://github.com/o/r`` with optional ``.git``) and
    scp-like (``git@github.com:o/r.git``) remote forms.
    """
    if not url:
        return None
    value = url.strip()
    if value.startswith("git@github.com:"):
        path = value.split(":", 1)[1]
    else:
        parsed = urlparse(value)
        if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
            return None
        path = parsed.path
    parts = [p for p in path.strip("/").split("/") if p]
    if len(parts) < 2:
        return None
    repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
    return {"owner": parts[0], "repo": repo}


def _api_headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


async def _github_request(
    method: str,
    path: str,
    token: str,
    *,
    json_body: Optional[Dict[str, Any]] = None,
) -> httpx.Response:
    """Single place that talks to the GitHub REST API (bounded timeout)."""
    url = path if path.startswith("http") else f"{GITHUB_API}{path}"
    async with httpx.AsyncClient(timeout=20.0) as client:
        return await client.request(
            method, url, headers=_api_headers(token), json=json_body
        )


def _upstream_repo_url(db: Session, zoo_repository: Optional[str]) -> Optional[str]:
    """The GitHub URL registered for the zoo repository, if any."""
    if not zoo_repository:
        return None
    row = (
        db.query(DBAppZooRepository)
        .filter(DBAppZooRepository.name == zoo_repository)
        .first()
    )
    if row and row.url and "github.com" in row.url.lower():
        return row.url
    return None


def _collect_project_files(
    owner: str, discussion: Any, project_id: str
) -> Dict[str, str]:
    """Materialised text files of a project, relative-path keyed."""
    from backend.routers.apps_studio import _materialize_files

    root = _materialize_files(owner, discussion, project_id)
    files: Dict[str, str] = {}
    if root is None or not root.is_dir():
        return files
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            # Binary assets are not pushed through the text Contents API.
            continue
        files[path.relative_to(root).as_posix()] = text
    return files


async def _commit_files(
    token: str,
    owner: str,
    repo: str,
    branch: str,
    files: Dict[str, str],
    message: str,
) -> Optional[str]:
    """
    Commit ``files`` to ``owner/repo`` on ``branch`` via the Contents API.

    Each file is an individual commit (the Contents API has no tree-level
    multi-file commit without a lower-level Git Data dance), so failures are
    surfaced immediately. Returns the HEAD sha of the branch in the repository.
    """
    if not files:
        raise HTTPException(status_code=400, detail="The project has no source files to submit.")

    head: Optional[str] = None
    for rel_path, content in files.items():
        encoded_path = "/".join(quote(part) for part in rel_path.split("/"))
        path = f"/repos/{owner}/{repo}/contents/{encoded_path}"
        existing_sha: Optional[str] = None
        probe = await _github_request("GET", f"{path}?ref={branch}", token)
        if probe.status_code == 200:
            existing_sha = probe.json().get("sha")

        body: Dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if existing_sha:
            body["sha"] = existing_sha

        response = await _github_request("PUT", path, token, json_body=body)
        if response.status_code not in (200, 201):
            detail = _github_error(response)
            raise HTTPException(
                status_code=502,
                detail=f"GitHub rejected the commit for '{rel_path}': {detail}",
            )
        head = (response.json().get("commit") or {}).get("sha", head)
    return head


def _github_error(response: httpx.Response) -> str:
    try:
        payload = response.json()
        return str(payload.get("message") or payload)
    except Exception:
        return response.text[:300]


def _ensure_fork_branch(
    token: str, upstream_owner: str, upstream_repo: str, target_owner: str
) -> None:
    """Create the fork when missing, then return its owner handle."""
    response = _github_sync_post(
        token, f"/repos/{upstream_owner}/{upstream_repo}/forks", {}
    )
    # A fork may already exist: GitHub answers 202 when creating, 422 when the
    # caller already owns one. Both leave the fork available to the caller.
    if response.status_code not in (200, 201, 202, 422):
        raise HTTPException(
            status_code=502,
            detail=f"Could not fork the repository: {_github_error(response)}",
        )


def _github_sync_post(token: str, path: str, body: Dict[str, Any]) -> httpx.Response:
    """Synchronous POST helper (used from thread-sensitive bootstrapping)."""
    with httpx.Client(timeout=20.0) as client:
        return client.post(f"{GITHUB_API}{path}", headers=_api_headers(token), json=body)


async def _fork_repository(
    token: str, upstream_owner: str, upstream_repo: str
) -> Dict[str, Any]:
    """Fork the upstream repository to the token owner (idempotent)."""
    response = await _github_request(
        "POST", f"/repos/{upstream_owner}/{upstream_repo}/forks", token, json_body={}
    )
    if response.status_code not in (200, 201, 202, 422):
        raise HTTPException(
            status_code=502,
            detail=f"Could not fork the repository: {_github_error(response)}",
        )
    if response.status_code == 422:
        # Already forked: the caller is the fork owner.
        me = await _github_request("GET", "/user", token)
        if me.status_code != 200:
            raise HTTPException(status_code=502, detail="Could not resolve the GitHub user.")
        fork_owner = me.json().get("login")
    else:
        fork_owner = (response.json().get("owner") or {}).get("login")
    await _ensure_branch_exists(token, fork_owner, upstream_repo)
    return {"owner": fork_owner, "repo": upstream_repo}


async def _ensure_branch_exists(token: str, owner: str, repo: str) -> str:
    """Return the default branch of ``owner/repo`` (creating nothing)."""
    meta = await _github_request("GET", f"/repos/{owner}/{repo}", token)
    if meta.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Could not read the fork repository: {_github_error(meta)}",
        )
    return meta.json().get("default_branch") or "main"


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #
def build_app_github_router(router: APIRouter) -> None:
    """Register the GitHub fork / submit endpoints on the Apps Studio router."""

    @router.get("/apps/{project_id}/github/status")
    async def get_github_status(
        project_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        """Whether this project can be forked/submitted and by whom."""
        from backend.routers.apps_studio import (
            _load_project_for_any_user,
            _owner_of,
            _read_settings,
        )

        discussion = _load_project_for_any_user(project_id, current_user)
        settings = _read_settings(discussion)
        upstream_url = _upstream_repo_url(db, settings.get("zoo_repository"))
        parsed = _parse_github_url(upstream_url or "")
        is_zoo_owner = current_user.username.lower() == ZOO_OWNER_USERNAME
        is_admin = bool(getattr(current_user, "is_admin", False))
        fork_meta = (discussion.metadata or {}).get(FORK_META_KEY) or {}

        return {
            "has_github_source": parsed is not None,
            "upstream": parsed,
            "fork": fork_meta or None,
            "has_token": _github_token() is not None,
            "is_zoo_owner": is_zoo_owner,
            "can_submit": is_admin and parsed is not None,
            "direct_push": is_zoo_owner,
            "source": settings.get("source"),
        }

    @router.post("/apps/{project_id}/github/fork")
    async def fork_app_project(
        project_id: str,
        payload: ForkPayload,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        """
        Create an editable studio project from a zoo app.

        The project is seeded from the zoo folder so the administrator edits a
        private working copy. When ``GITHUB_TOKEN`` is set the upstream repo is
        forked too, and the fork coordinates are stored for the submit step.
        """
        from backend.routers.apps_studio import (
            _load_project_for_any_user,
            _read_settings,
            create_app_project,
            sync_project_from_directory,
        )

        if not bool(getattr(current_user, "is_admin", False)):
            raise HTTPException(
                status_code=403,
                detail="Only an administrator can fork a zoo app.",
            )

        discussion = _load_project_for_any_user(project_id, current_user)
        settings = _read_settings(discussion)
        zoo_repo = settings.get("zoo_repository")
        zoo_folder = settings.get("zoo_folder")
        if not zoo_repo or not zoo_folder:
            raise HTTPException(
                status_code=400,
                detail="This project is not linked to an Apps Zoo source.",
            )

        source_dir = APPS_ZOO_ROOT_PATH / zoo_repo / zoo_folder
        if not source_dir.is_dir():
            raise HTTPException(
                status_code=404,
                detail=f"Zoo source folder not found: {source_dir}",
            )

        title = (payload.title or settings.get("title") or zoo_folder).strip()
        created = create_app_project(
            username=current_user.username,
            title=title,
            description=settings.get("description", ""),
            source="zoo",
            zoo_repository=zoo_repo,
            zoo_folder=zoo_folder,
            version=settings.get("version"),
            icon=settings.get("icon"),
        )

        new_discussion = _load_project_for_any_user(created["id"], current_user)
        imported = sync_project_from_directory(
            current_user.username,
            created["id"],
            source_dir,
            current_user.username,
        )

        upstream_url = _upstream_repo_url(db, zoo_repo)
        parsed = _parse_github_url(upstream_url or "")
        fork_meta: Optional[Dict[str, Any]] = None
        token = _github_token()
        if token and parsed:
            try:
                fork_meta = await _fork_repository(
                    token, parsed["owner"], parsed["repo"]
                )
                fork_meta["upstream_owner"] = parsed["owner"]
                fork_meta["upstream_repo"] = parsed["repo"]
                new_discussion.set_metadata_item(FORK_META_KEY, fork_meta)
                new_discussion.commit()
            except HTTPException as exc:
                # A fork failure must not discard the local project the admin
                # can already edit: keep it and report the GitHub reason.
                trace_exception(exc)
                fork_meta = {"error": exc.detail}

        return {
            "project_id": created["id"],
            "title": created["title"],
            "slug": created["slug"],
            "owner": created["owner"],
            "imported_files": imported,
            "fork": fork_meta,
            "upstream": parsed,
        }

    @router.post("/apps/{project_id}/github/submit")
    async def submit_app_changes(
        project_id: str,
        payload: SubmitPayload,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        """
        Push the project's files upstream, either directly or as a pull request.

        The zoo owner pushes straight to the upstream default branch. Any other
        administrator commits to their fork's branch and opens a PR against the
        upstream repository.
        """
        from backend.routers.apps_studio import (
            _load_project_for_any_user,
            _owner_of,
            _read_settings,
        )

        if not bool(getattr(current_user, "is_admin", False)):
            raise HTTPException(
                status_code=403,
                detail="Only an administrator can submit changes to the zoo.",
            )

        token = _github_token()
        if not token:
            raise HTTPException(
                status_code=400,
                detail="GitHub submissions are disabled: GITHUB_TOKEN is not configured.",
            )

        discussion = _load_project_for_any_user(project_id, current_user)
        owner = _owner_of(discussion)
        settings = _read_settings(discussion)
        upstream_url = _upstream_repo_url(db, settings.get("zoo_repository"))
        parsed = _parse_github_url(upstream_url or "")
        if not parsed:
            raise HTTPException(
                status_code=400,
                detail="This project is not linked to a GitHub Apps Zoo repository.",
            )

        files = _collect_project_files(owner, discussion, project_id)
        upstream_owner, upstream_repo = parsed["owner"], parsed["repo"]
        direct_push = current_user.username.lower() == ZOO_OWNER_USERNAME

        if direct_push:
            branch = await _ensure_branch_exists(token, upstream_owner, upstream_repo)
            target_owner = upstream_owner
        else:
            fork_meta = await _fork_repository(token, upstream_owner, upstream_repo)
            target_owner = fork_meta["owner"]
            branch = f"apps-studio/{project_id[:8]}"
            await _ensure_branch(token, target_owner, upstream_repo, branch, upstream_owner)

        head_sha = await _commit_files(
            token,
            target_owner,
            upstream_repo,
            branch,
            files,
            payload.commit_message or "Update app from Apps Studio",
        )

        result: Dict[str, Any] = {
            "direct_push": direct_push,
            "branch": branch,
            "commit": head_sha,
            "files": len(files),
        }

        if not direct_push:
            pr = await _open_pull_request(
                token,
                upstream_owner,
                upstream_repo,
                f"{target_owner}:{branch}",
                payload.title or f"Update {settings.get('title') or 'app'} from Apps Studio",
                payload.body or "Automated submission from Apps Studio.",
            )
            result["pull_request"] = pr
        return result


async def _ensure_branch(
    token: str,
    owner: str,
    repo: str,
    branch: str,
    upstream_owner: str,
) -> None:
    """Branch the fork from upstream's default branch when it does not exist."""
    ref_path = f"/repos/{owner}/{repo}/git/ref/heads/{branch}"
    probe = await _github_request("GET", ref_path, token)
    if probe.status_code == 200:
        return

    base_branch = await _ensure_branch_exists(token, upstream_owner, repo)
    base_ref = await _github_request(
        "GET", f"/repos/{owner}/{repo}/git/ref/heads/{base_branch}", token
    )
    if base_ref.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Could not resolve the base branch: {_github_error(base_ref)}",
        )
    sha = base_ref.json().get("object", {}).get("sha")
    created = await _github_request(
        "POST",
        f"/repos/{owner}/{repo}/git/refs",
        token,
        json_body={"ref": f"refs/heads/{branch}", "sha": sha},
    )
    if created.status_code not in (201, 422):
        raise HTTPException(
            status_code=502,
            detail=f"Could not create the branch: {_github_error(created)}",
        )


async def _open_pull_request(
    token: str,
    upstream_owner: str,
    upstream_repo: str,
    head: str,
    title: str,
    body: str,
) -> Dict[str, Any]:
    response = await _github_request(
        "POST",
        f"/repos/{upstream_owner}/{upstream_repo}/pulls",
        token,
        json_body={"title": title, "head": head, "base": "main", "body": body},
    )
    if response.status_code == 422:
        # A PR for this branch already exists: refresh it instead of failing.
        existing = await _github_request(
            "GET",
            f"/repos/{upstream_owner}/{upstream_repo}/pulls?head={head.replace(':', '%3A')}&state=open",
            token,
        )
        if existing.status_code == 200 and existing.json():
            pr = existing.json()[0]
            return {"number": pr.get("number"), "url": pr.get("html_url")}
    if response.status_code not in (201, 200):
        raise HTTPException(
            status_code=502,
            detail=f"Could not open the pull request: {_github_error(response)}",
        )
    data = response.json()
    return {"number": data.get("number"), "url": data.get("html_url")}

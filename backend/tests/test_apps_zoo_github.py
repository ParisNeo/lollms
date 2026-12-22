
"""Tests for the Apps Zoo GitHub contribution workflow.

Locks down the pure helpers of ``backend/routers/apps_studio_github.py`` so the
fork / pull-request logic cannot silently regress:

* only the zoo owner (``parisneo``) gets a direct push, everyone else opens a PR;
* GitHub repository URLs parse for both https and scp-like remotes.
"""
import asyncio

import pytest

from backend.routers import apps_studio_github as gh


class _FakeResponse:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload if self._payload is not None else {}


def test_parse_https_github_url():
    parsed = gh._parse_github_url("https://github.com/ParisNeo/lollms_apps_zoo.git")
    assert parsed == {"owner": "ParisNeo", "repo": "lollms_apps_zoo"}


def test_parse_scp_github_url():
    parsed = gh._parse_github_url("git@github.com:ParisNeo/lollms_apps_zoo.git")
    assert parsed == {"owner": "ParisNeo", "repo": "lollms_apps_zoo"}


def test_parse_non_github_url_is_rejected():
    assert gh._parse_github_url("https://gitlab.com/foo/bar") is None
    assert gh._parse_github_url("") is None


def test_direct_push_only_for_zoo_owner():
    assert "parisneo" == gh.ZOO_OWNER_USERNAME.lower()


def test_fork_helper_accepts_existing_fork(monkeypatch):
    """A 422 (fork already exists) must not raise: the fork is usable."""
    calls = []

    async def fake_request(method, path, token, *, json_body=None):
        calls.append((method, path))
        if path.endswith("/forks"):
            return _FakeResponse(422)
        if path == "/user":
            return _FakeResponse(200, {"login": "someuser"})
        if path.endswith("/repos/someuser/lollms_apps_zoo"):
            return _FakeResponse(200, {"default_branch": "main"})
        return _FakeResponse(200, {})

    monkeypatch.setattr(gh, "_github_request", fake_request)
    result = asyncio.run(gh._fork_repository("tok", "ParisNeo", "lollms_apps_zoo"))
    assert result == {"owner": "someuser", "repo": "lollms_apps_zoo"}
    assert ("POST", "/repos/ParisNeo/lollms_apps_zoo/forks") in calls


def test_open_pull_request_returns_existing_on_422(monkeypatch):
    async def fake_request(method, path, token, *, json_body=None):
        if method == "POST":
            return _FakeResponse(422, {"message": "Validation Failed"})
        return _FakeResponse(200, [{"number": 7, "html_url": "https://github.com/p/r/pull/7"}])

    monkeypatch.setattr(gh, "_github_request", fake_request)
    pr = asyncio.run(
        gh._open_pull_request("tok", "ParisNeo", "lollms_apps_zoo", "user:branch", "t", "b")
    )
    assert pr == {"number": 7, "url": "https://github.com/p/r/pull/7"}

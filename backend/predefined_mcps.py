
"""Built-in catalog of predefined MCP servers users can enable in one click.

Each entry is a small declarative record. Google Workspace services use the
Google-hosted MCP endpoints and authenticate with a per-user OAuth token that
lives in the secret subsystem (reference-only — the MCP row stores a
``secret_ref`` pointer, never a credential).

Catalog fields
--------------
id / name / description / url / icon / category
oauth            : True when the entry needs a per-user Google OAuth token
scopes           : OAuth scopes requested for that service (space-separated)
required_apis    : GCP APIs an operator must enable for this service
docs_url         : operator documentation
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class PredefinedMCP:
    id: str
    name: str
    description: str
    url: str
    category: str = "Productivity"
    icon: Optional[str] = None
    oauth: bool = False
    scopes: str = ""
    required_apis: List[str] = field(default_factory=list)
    docs_url: Optional[str] = None
    recommended: bool = False


def _google(service_id: str, name: str, description: str, scope: str,
            apis: List[str], **extra) -> PredefinedMCP:
    """Build a Google-hosted Workspace MCP entry."""
    return PredefinedMCP(
        id=f"google_{service_id}",
        name=f"Google {name}",
        description=description,
        url=f"https://{service_id}mcp.googleapis.com/mcp/v1self",
        category="Google Workspace",
        oauth=True,
        scopes=scope,
        required_apis=apis,
        docs_url="https://developers.google.com/workspace/mcp",
        **extra,
    )


# The catalog — order matters for UI presentation.
PREDEFINED_MCPS: List[PredefinedMCP] = [
    _google(
        "gmail", "Gmail",
        "Read and draft Gmail messages.",
        "https://www.googleapis.com/auth/gmail.readonly "
        "https://www.googleapis.com/auth/userinfo.email",
        ["gmail.googleapis.com", "gmailmcp.googleapis.com"],
        recommended=True,
    ),
    _google(
        "drive", "Drive",
        "Browse, search and read Google Drive files.",
        "https://www.googleapis.com/auth/drive.readonly "
        "https://www.googleapis.com/auth/userinfo.email",
        ["drive.googleapis.com", "drivemcp.googleapis.com"],
    ),
    _google(
        "docs", "Docs",
        "Read Google Docs documents.",
        "https://www.googleapis.com/auth/documents.readonly "
        "https://www.googleapis.com/auth/userinfo.email",
        ["docs.googleapis.com", "docsmcp.googleapis.com"],
    ),
    _google(
        "sheets", "Sheets",
        "Read Google Sheets spreadsheets.",
        "https://www.googleapis.com/auth/spreadsheets.readonly "
        "https://www.googleapis.com/auth/userinfo.email",
        ["sheets.googleapis.com", "sheetsmcp.googleapis.com"],
    ),
    _google(
        "slides", "Slides",
        "Read Google Slides presentations.",
        "https://www.googleapis.com/auth/presentations.readonly "
        "https://www.googleapis.com/auth/userinfo.email",
        ["slides.googleapis.com", "slidesmcp.googleapis.com"],
    ),
    _google(
        "calendar", "Calendar",
        "Read Google Calendar events.",
        "https://www.googleapis.com/auth/calendar.readonly "
        "https://www.googleapis.com/auth/userinfo.email",
        ["calendar-json.googleapis.com", "calendarmcp.googleapis.com"],
        recommended=True,
    ),
    _google(
        "tasks", "Tasks",
        "Read Google Tasks lists.",
        "https://www.googleapis.com/auth/tasks.readonly "
        "https://www.googleapis.com/auth/userinfo.email",
        ["tasksmcp.googleapis.com"],
    ),
    _google(
        "chat", "Chat",
        "Read Google Chat spaces (writing needs a Chat app).",
        "https://www.googleapis.com/auth/chat.messages.readonly "
        "https://www.googleapis.com/auth/userinfo.email",
        ["chat.googleapis.com", "chatmcp.googleapis.com"],
    ),
]

PREDEFINED_BY_ID: Dict[str, PredefinedMCP] = {m.id: m for m in PREDEFINED_MCPS}


def get_predefined(mcp_id: str) -> Optional[PredefinedMCP]:
    return PREDEFINED_BY_ID.get(mcp_id)


def all_predefined() -> List[PredefinedMCP]:
    return list(PREDEFINED_MCPS)


def secret_key_for(entry: PredefinedMCP, suffix: str) -> str:
    """Canonical secret key for one component of an entry's OAuth tokens."""
    return f"mcp:{entry.id}:{suffix}"


TOKEN_SUFFIXES = ("access_token", "refresh_token", "expires_at", "scopes", "account_email")

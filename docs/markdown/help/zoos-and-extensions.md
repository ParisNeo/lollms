
---
title: The Zoos
summary: Install personalities, apps, skills, prompts, MCP servers and models from the community catalogs.
group: power-users
order: 3
audience: intermediate
icon: tools
aliases: zoo, mcp, extensions, install
---
# The Zoos

The **Zoo** system is LoLLMs' built-in package manager. Each catalog has its own browser, installable from the Zoos tabs (and, for administrators, from **Admin → Zoos**).

| Zoo | What you install |
|---|---|
| **Personalities** | A behavioural bundle (soul, skills, tools) — see **[Personalities](/help?topic=personalities)** |
| **Apps** | Self-contained web apps that run on top of LoLLMs — see **[Apps Studio](/help?topic=apps-studio-guide)** |
| **Skills** | Reusable instruction bundles |
| **Prompts** | Prompt templates ready to use |
| **MCPs** | Model Context Protocol servers |

## Installing

1. Open the catalog (sidebar, or **Admin → Zoos** for a system-wide install).
2. **Search** or browse categories.
3. Click **Install**. Admin installs land in the global handbag and are available to every user; user installs land in your personal handbag.
4. **Update** or **Uninstall** from the same card.

> Tools and MCP servers run with the server's permissions. Install only from sources you trust.

## MCP — Model Context Protocol

An **MCP server** exposes tools (file access, database queries, web lookups) to the model in a standard protocol.

- Install an MCP from the **MCP Zoo** or register your own (command, URL, arguments).
- Enable it **per user** in **Settings → MCPs** or **per discussion** in the data zone.
- Enable it **per flow** as a *Tool / MCP call* node in **[Flow Studio](/help?topic=flow-studio)**.

## Keys and quotas

Some catalog entries call an external service and need an API key. Enter keys in **Settings → API Keys** (personal) or **Admin → Global Settings** (instance-wide). Per-user quotas are set by the administrator.

## Related

- **[Personalities](/help?topic=personalities)** — the Personality Zoo
- **[Apps Studio](/help?topic=apps-studio-guide)** — the Apps Zoo
- **[Flow Studio](/help?topic=flow-studio)** — MCP tools as flow nodes

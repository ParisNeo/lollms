
---
title: Users, SSO & security
summary: Manage accounts, registration modes, SSO/SCIM, moderation and the server-wide security tools.
group: administration
order: 2
audience: admin
icon: shield
aliases: users, sso, scim, security, moderation
---
# Users, SSO & security

Everything an administrator controls about who can use the server and how they authenticate.

## Registration & accounts

**Admin → Users → Settings**:

- **Registration mode** — *Direct* (users can sign in immediately) or *Admin approval* (new accounts wait for approval; the dashboard shows a pending counter).
- **Default settings** — the model profile, context size, UI level and language a new account starts with.
- **Account types** — human users and **service accounts** (API-only principals that cannot sign in interactively).
- **Batch actions** — select several users to send emails, set presets, activate/deactivate or reset passwords.

## Single sign-on

### SSO (OAuth/OIDC)

**Admin → SSO** configures an identity provider:

- **Client ID / secret**, issuer and scopes for Google, Microsoft or a generic OIDC provider.
- **Auto-provisioning**: new SSO identities can create a local account on first login (optionally requiring approval).
- **Mapping**: which role in the provider becomes an administrator here.

### SCIM

**Admin → SCIM** exposes a SCIM 2.0 endpoint so a directory (Okta, Azure AD) can provision and deprovision users automatically. Generate a SCIM token in the same panel and give it to your directory service.

## Moderation

**Admin → Moderation** manages the community side:

- Review reported **posts and comments** from the feed.
- Accept, reject or remove content; the queue shows the report reason and author.
- **Blocklists** to mute a username or a domain server-wide.

## Security tools

| Tool | Purpose |
|---|---|
| **HTTPS / TLS** | Generate a self-signed certificate or upload your own PEM/key. |
| **Session settings** | Token lifetime, forced re-login on password change. |
| **Password policy** | Minimum length and complexity for local accounts. |
| **Rate limiting** | Per-viewer limits for apps and API calls. |
| **Audit log** | Recent security events: sign-ins, key creation/revocation, admin changes. |
| **Secret scanning** | Checks that no key leaked into settings or stubs. |

## Security practices

- Use **HTTPS** on any networked deployment; cookies and tokens are not protected over plain HTTP.
- Keep **admin accounts minimal** — an administrator can read everything.
- Give integrations **service accounts** with API keys, never an admin's password.
- Review the **audit log** after granting access to a new integration.

## Related

- **[Admin guide](/help?topic=admin-specific-help)** — the dashboard and server configuration
- **[API keys](/help?topic=api-keys)** — personal keys and quotas

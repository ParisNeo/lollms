# backend/routers/public.py
from fastapi import APIRouter, HTTPException
from pathlib import Path
import re
import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session
from backend.db import get_db
from backend.db.models.config import GlobalConfig
from backend.settings import settings
from backend.config import APP_VERSION, TAG_NAME, PROJECT_ROOT
public_router = APIRouter(prefix="/api/public", tags=["Public Info"])

@public_router.get("/version")
async def get_version():
    """Returns the current application version and tag."""
    return {
        "version": APP_VERSION,
        "tag": TAG_NAME
    }

@public_router.get("/changelog")
async def get_changelog(version: str = None):
    """
    Parses the CHANGELOG.md file and returns the content for a specific version.
    If no version is provided, it returns the current APP_VERSION's entries.
    """
    changelog_path = PROJECT_ROOT / "CHANGELOG.md"
    if not changelog_path.exists():
        raise HTTPException(status_code=404, detail="Changelog not found.")

    target_version = version or APP_VERSION
    
    try:
        content = changelog_path.read_text(encoding="utf-8")
        
        # Regex to find a version header and everything until the next header
        # Matches: ## [X.X.X] - "Tag" - Date
        pattern = rf"## \[{re.escape(target_version)}\].*?(?=\n## \[|\Z)"
        match = re.search(pattern, content, re.DOTALL)
        
        if match:
            entry = match.group(0).strip()
            # Split into Title and Body
            lines = entry.split('\n')
            title = lines[0].replace('## ', '')
            body = '\n'.join(lines[1:]).strip()
            
            return {
                "version": target_version,
                "title": title,
                "content": body
            }
        
        return {"version": target_version, "content": "No specific notes found for this version."}

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to parse changelog: {str(e)}")
    

@public_router.get("/cert/info")
def get_cert_info(db: Session = Depends(get_db)):
    """Public, unauthenticated summary of the server's TLS certificate.

    Lets client-side tooling (e.g. the API-keys settings panel) decide whether
    to surface a "download certificate" affordance so users can install the
    server's self-signed certificate into their trust store before calling the
    HTTPS API. Returns no private material — only metadata.
    """
    https_enabled = bool(settings.get("https_enabled", False))

    config = db.query(GlobalConfig).filter(GlobalConfig.key == "ssl_certfile").first()
    cert_path_str = None
    if config:
        raw_value = config.value
        # ``GlobalConfig.value`` may already be a decoded dict/list (e.g. once
        # the ORM/JSON column round-trips it) rather than a JSON string. Unwrap
        # ``{"value": ...}`` regardless of the storage form so we never hand a
        # non-path object to ``Path()`` (which raised ``TypeError: ... not 'dict'``).
        if isinstance(raw_value, dict):
            unwrapped = raw_value.get("value")
            cert_path_str = str(unwrapped) if unwrapped is not None else None
        elif isinstance(raw_value, (list, tuple)):
            cert_path_str = None
        else:
            val_str = raw_value
            try:
                data = json.loads(val_str)
                if isinstance(data, dict) and "value" in data:
                    val_str = data["value"]
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
            cert_path_str = str(val_str) if val_str not in (None, "") else None

    cert_path = Path(cert_path_str) if cert_path_str else None
    has_cert = bool(cert_path and cert_path.is_file())

    subject = issuer = None
    is_self_signed = False
    if has_cert:
        try:
            # cryptography is already a hard dependency of the cert generator.
            from cryptography import x509

            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
            subject = cert.subject.rfc4514_string()
            issuer = cert.issuer.rfc4514_string()
            is_self_signed = subject == issuer
        except Exception:
            # If we cannot parse it we simply do not claim it is self-signed.
            is_self_signed = False

    return {
        "https_enabled": https_enabled,
        "has_cert": has_cert,
        "is_self_signed": is_self_signed,
        "common_name": _extract_common_name(subject) if subject else None,
        "download_url": "/api/public/cert/download" if has_cert else None,
        "install_script_url": "/api/public/cert/install-script" if has_cert else None,
    }


def _extract_common_name(rfc4514_subject: str) -> str:
    """Pull the ``CN=`` component out of an RFC 4514 subject string."""
    for part in rfc4514_subject.split(","):
        part = part.strip()
        if part.startswith("CN="):
            return part[3:]
    return None


@public_router.get("/cert/download")
def download_cert(db: Session = Depends(get_db)):
    config = db.query(GlobalConfig).filter(GlobalConfig.key == "ssl_certfile").first()
    if not config:
        raise HTTPException(status_code=404, detail="Certificate path setting not found.")
    
    val_str = config.value
    # Parse potential JSON wrapper
    try:
        data = json.loads(val_str)
        if isinstance(data, dict) and 'value' in data:
            val_str = data['value']
    except:
        pass

    if not val_str:
        raise HTTPException(status_code=404, detail="Certificate path is empty.")
    
    path = Path(val_str)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Certificate file not found on server.")
        
    return FileResponse(path, media_type='application/x-pem-file', filename="lollms_cert.pem")

@public_router.get("/cert/install-script")
def download_trust_script(script_type: str, db: Session = Depends(get_db)):
    config = db.query(GlobalConfig).filter(GlobalConfig.key == "ssl_certfile").first()
    if not config:
        raise HTTPException(status_code=404, detail="Certificate not configured.")
    
    val_str = config.value
    try:
        data = json.loads(val_str)
        if isinstance(data, dict) and 'value' in data:
            val_str = data['value']
    except:
        pass

    if not val_str or not Path(val_str).exists():
        raise HTTPException(status_code=404, detail="Certificate file missing on server.")
        
    try:
        with open(val_str, 'r') as f:
            cert_content = f.read()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not read certificate: {e}")

    if script_type == 'windows':
        content = f"""@echo off
echo Installing LoLLMs Certificate to Current User Trusted Root Store...
echo Please accept the prompt if requested.
(
echo {cert_content}
) > lollms_cert_temp.crt
certutil -user -addstore "Root" lollms_cert_temp.crt
del lollms_cert_temp.crt
echo.
echo Certificate installed. You may need to restart your browser.
pause
"""
        filename = "install_lollms_cert.bat"
        media_type = "application/x-bat"
    
    elif script_type == 'linux':
        content = f"""#!/bin/bash
if [ "$EUID" -ne 0 ]
  then echo "Please run as root (e.g. sudo ./install_lollms_cert.sh)"
  exit
fi
echo "Installing Certificate..."
cat <<EOF > /usr/local/share/ca-certificates/lollms_local.crt
{cert_content}
EOF
update-ca-certificates
echo "Done. You may need to restart your browser."
"""
        filename = "install_lollms_cert.sh"
        media_type = "application/x-sh"
    else:
        raise HTTPException(status_code=400, detail="Invalid script type. Use 'windows' or 'linux'.")

    return Response(content=content, media_type=media_type, headers={"Content-Disposition": f"attachment; filename={filename}"})


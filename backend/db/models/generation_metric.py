
import uuid
import datetime
import logging
from typing import Optional, Dict, Any
from sqlalchemy import (
    Column, Integer, String, Float, DateTime, ForeignKey, Index
)
from sqlalchemy.sql import func
from sqlalchemy.orm import Session
from backend.db.base import Base

logger = logging.getLogger(__name__)

class GenerationMetric(Base):
    __tablename__ = "generation_metrics"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    username = Column(String, nullable=True, index=True)
    model_name = Column(String, nullable=False, index=True)
    binding_name = Column(String, nullable=True, index=True)
    prompt_tokens = Column(Integer, default=0, nullable=False)
    completion_tokens = Column(Integer, default=0, nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    energy_kwh = Column(Float, default=0.0, nullable=False)
    co2_g = Column(Float, default=0.0, nullable=False)
    source = Column(String, default="chat", nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    # NOTE: ``user_id`` and ``username`` already get a per-column index from
    # ``index=True`` (named ix_generation_metrics_user_id / _username). Declaring
    # those names again here made ``Base.metadata.create_all()`` fail with
    # "index ... already exists" on a fresh database. Only the composite index
    # is declared explicitly.
    __table_args__ = (
        Index('ix_generation_metrics_created_user', 'created_at', 'user_id'),
    )

# Energy & Carbon conversion constants (0.0002 kWh / 1k tokens, 400g CO2 / kWh)
KWH_PER_TOKEN = 0.0000002
CO2_G_PER_KWH = 400.0

def calculate_co2_equivalents(co2_grams: float) -> Dict[str, float]:
    """Calculates tangible real-world carbon equivalences from CO2 in grams."""
    return {
        "car_km": round(co2_grams / 120.0, 2),
        "smartphone_charges": round(co2_grams / 8.22, 1),
        "tree_days": round(co2_grams / 60.27, 1),
        "led_bulb_hours": round((co2_grams / 400.0) * 100.0, 1)
    }


def _maybe_alert_single_generation(
    *,
    user_id: Optional[int],
    username: Optional[str],
    model_name: str,
    total_tokens: int,
) -> None:
    """
    Emit an admin alert when ONE generation is abnormally large.

    Fail-safe: any error (config lookup, DB, missing settings) is swallowed so
    token telemetry can never break the generation path. The threshold is read
    from the ``alert_token_single_generation`` global setting (0 disables it).

    Uses its own short-lived session because callers frequently record metrics
    through a detached/closed session (``db=None``); sharing the caller's
    session here would risk committing or rolling back the caller's work.
    """
    if not total_tokens or total_tokens <= 0:
        return
    try:
        from backend.settings import settings as _settings
        try:
            threshold = int(_settings.get("alert_token_single_generation", 0) or 0)
        except (TypeError, ValueError):
            threshold = 0
        if threshold <= 0 or total_tokens < threshold:
            return

        from backend.db.session import SessionLocal
        from backend.admin_alerts import emit_alert

        alert_db = SessionLocal()
        try:
            emit_alert(
                alert_db,
                dedupe_key=f"token_single_{user_id or username or 'unknown'}",
                category="tokens",
                severity="warning",
                title=f"Unusually large generation by {username or 'unknown'}",
                message=(
                    f"A single generation by '{username or 'unknown'}' on model "
                    f"'{model_name}' consumed {total_tokens:,} tokens "
                    f"(threshold {threshold:,})."
                ),
                related_user_id=user_id,
                related_username=username,
                metadata={
                    "user_id": user_id,
                    "username": username,
                    "model_name": model_name,
                    "total_tokens": total_tokens,
                    "threshold": threshold,
                },
            )
        finally:
            alert_db.close()
    except Exception:  # pragma: no cover - telemetry must never surface
        pass


def record_generation_metric(
    db: Optional[Session] = None,
    user_id: Optional[int] = None,
    username: Optional[str] = None,
    model_name: str = "unknown",
    binding_name: Optional[str] = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    source: str = "chat"
) -> bool:
    """
    Safely record a generation metric without interrupting the caller's turn.

    Attribution contract
    --------------------
    The caller MUST pass the *consuming* user's ``user_id`` **and** ``username``
    (i.e. the authenticated actor who triggered the generation), not a
    discussion owner who merely relayed shared access. Both are persisted so the
    analytics layer can group stably by ``user_id`` while still displaying a
    human-readable name.

    Returns ``True`` when the row was committed, ``False`` otherwise. Failures
    are logged (never raised) so telemetry can never break a generation — but a
    silent drop would corrupt per-user accounting, so we log loudly instead.
    """
    prompt_tokens = max(0, int(prompt_tokens or 0))
    completion_tokens = max(0, int(completion_tokens or 0))
    total = prompt_tokens + completion_tokens
    energy = total * KWH_PER_TOKEN
    co2 = energy * CO2_G_PER_KWH

    clean_model = model_name or "unknown"
    # Preserve a real username; only fall back to a placeholder when genuinely
    # absent. Keeping the raw value lets analytics distinguish real users.
    clean_username = (username or "").strip() or None
    clean_source = (source or "chat").strip() or "chat"

    def _persist(session: Session) -> None:
        metric = GenerationMetric(
            user_id=user_id,
            username=clean_username,
            model_name=clean_model,
            binding_name=binding_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total,
            energy_kwh=energy,
            co2_g=co2,
            source=clean_source,
        )
        session.add(metric)
        session.commit()

    def _run_with_session(session: Session) -> None:
        try:
            _persist(session)
        except Exception:
            try:
                session.rollback()
            except Exception:
                pass
            raise

    # Prefer the caller's live session; it participates in the caller's
    # transaction context and is the most reliable writer.
    if db is not None and getattr(db, "is_active", False):
        try:
            _run_with_session(db)
            _maybe_alert_single_generation(
                user_id=user_id, username=clean_username,
                model_name=clean_model, total_tokens=total,
            )
            return True
        except Exception as err:
            logger.warning(
                "[generation_metric] failed to record via caller session "
                "(user_id=%s, source=%s): %s", user_id, clean_source, err,
            )
            # Fall through to a dedicated session as a resilient retry.

    try:
        from backend.db.session import SessionLocal
    except Exception as import_err:  # pragma: no cover
        logger.error("[generation_metric] SessionLocal unavailable: %s", import_err)
        return False

    for attempt in range(2):
        temp_session = None
        try:
            temp_session = SessionLocal()
            _run_with_session(temp_session)
            _maybe_alert_single_generation(
                user_id=user_id, username=clean_username,
                model_name=clean_model, total_tokens=total,
            )
            return True
        except Exception as err:
            # SQLite can transiently fail with "database is locked" under
            # concurrent writers; a brief retry resolves the common case so
            # usage is not silently lost.
            if attempt == 0 and "locked" in str(err).lower():
                continue
            logger.warning(
                "[generation_metric] failed to record metric "
                "(user_id=%s, source=%s, total=%s): %s",
                user_id, clean_source, total, err,
            )
            return False
        finally:
            if temp_session is not None:
                try:
                    temp_session.close()
                except Exception:
                    pass
    return False

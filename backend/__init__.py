import threading
from fastapi import FastAPI

app = FastAPI()

@app.on_event("startup")
async def prewarm_heavy_imports():
    """Lightweight, CUDA-free startup work only.

    IMPORTANT: this handler runs in *every* uvicorn worker. Anything that
    pulls in torch / a CUDA context (e.g. ``sentence_transformers``) pins
    ~500-550 MB of VRAM per worker on GPU 0. Heavy vectorizer / engine
    imports are therefore NOT warmed here — they are loaded lazily on the
    first explicit user request (see ``backend.routers.stores`` and the
    engine registry in ``backend.session``).
    """
    # Filesystem personalities bootstrap: guarantee handbag roots exist and
    # the data folder is writable (fail fast with a clear log otherwise).
    from backend.personalities import ensure_personality_roots
    ensure_personality_roots()
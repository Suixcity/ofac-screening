import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings
from app.firestore_client import load_entities
from app.matcher import OFACMatcher
from app.models import HealthResponse, ScreenRequest, ScreenResponse

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

matcher = OFACMatcher()
_refresh_task = None


async def _periodic_refresh() -> None:
    """Background loop that reloads entity data from Firestore."""
    while True:
        await asyncio.sleep(settings.REFRESH_INTERVAL_MINUTES * 60)
        try:
            logger.info("Background refresh starting…")
            entities = load_entities()
            matcher.load(entities)
        except Exception:
            logger.exception("Background refresh failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _refresh_task
    entities = load_entities()
    matcher.load(entities)
    _refresh_task = asyncio.create_task(_periodic_refresh())
    yield
    _refresh_task.cancel()


app = FastAPI(title="OFAC Screening API", lifespan=lifespan)

# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
api_key_header = APIKeyHeader(name="X-API-Key")


async def _verify_key(key: str = Security(api_key_header)):
    if key != settings.API_KEY:
        raise HTTPException(status_code=403, detail="Invalid API key")
    return key


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.post("/screen", response_model=ScreenResponse)
async def screen_name(req: ScreenRequest, _: str = Depends(_verify_key)):
    threshold = req.threshold if req.threshold is not None else settings.MATCH_THRESHOLD
    limit = req.limit or 5

    matches = matcher.search(req.name, threshold=threshold, limit=limit)
    best = matches[0] if matches else None

    return ScreenResponse(
        query=req.name,
        match_found=best is not None,
        match_score=best.score if best else 0.0,
        uid=best.entity_id if best else None,
        matched_name=best.matched_name if best else None,
        entity_type=best.entity_type if best else None,
        programs=best.programs if best else [],
        lists=best.lists if best else [],
        all_matches=matches,
    )


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(
        status="healthy",
        entities_loaded=matcher.entity_count,
        names_indexed=matcher.name_count,
    )


@app.post("/refresh")
async def refresh(_: str = Depends(_verify_key)):
    entities = load_entities()
    matcher.load(entities)
    return {"status": "refreshed", "entities_loaded": matcher.entity_count}

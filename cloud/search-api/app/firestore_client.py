import logging

from google.cloud import firestore

from app.config import settings

logger = logging.getLogger(__name__)


def load_entities() -> list[dict]:
    """Load all OFAC entities from the dedicated Firestore database."""
    db = firestore.Client(
        project=settings.GCP_PROJECT_ID or None,
        database=settings.FIRESTORE_DB,
    )
    docs = db.collection(settings.FIRESTORE_COLLECTION).stream()
    entities = [doc.to_dict() for doc in docs]
    logger.info("Loaded %d entities from Firestore (%s)", len(entities), settings.FIRESTORE_DB)
    return entities

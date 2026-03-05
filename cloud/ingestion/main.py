"""OFAC Sanctions List Ingestion Service.

Cloud Function (gen2) that syncs entity data from the OFAC Sanctions List
Service (SLS) API into a dedicated Firestore database.  Triggered daily by
Cloud Scheduler but skips the heavy work when no new OFAC publication exists.
"""

import io
import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import functions_framework
import requests
from google.cloud import firestore
from unidecode import unidecode

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SLS_BASE = "https://sanctionslistservice.ofac.treas.gov"
LISTS_TO_SYNC = ["SDN List", "Consolidated List"]
FIRESTORE_DB = "ofac-sanctions"
ENTITY_COLLECTION = "ofac_entities"
META_COLLECTION = "ofac_metadata"
BATCH_LIMIT = 500  # Firestore max per batch
LATIN_SCRIPT_REF = "20122"
NS = "{https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ENHANCED_XML}"


def _transliterate(name: str) -> str:
    """Convert a non-Latin name to its closest Latin/ASCII approximation."""
    return unidecode(name).strip()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_firestore() -> firestore.Client:
    return firestore.Client(database=FIRESTORE_DB)


def _latest_publication_id() -> int | None:
    """Return the most recent publicationID from the SLS changes API."""
    now = datetime.now(timezone.utc)
    url = f"{SLS_BASE}/changes/history/{now.year}"
    resp = requests.get(url, headers={"Accept": "application/json"}, timeout=30)
    resp.raise_for_status()
    publications = resp.json()
    if not publications:
        return None
    return max(p["publicationID"] for p in publications)


def _last_synced_publication(db: firestore.Client) -> int | None:
    """Read the last-synced publicationID from Firestore metadata."""
    doc = db.collection(META_COLLECTION).document("sync_status").get()
    if doc.exists:
        return doc.to_dict().get("last_publication_id")
    return None


# ---------------------------------------------------------------------------
# XML Parsing
# ---------------------------------------------------------------------------

def _get_full_name(trans_el: ET.Element) -> str:
    """Extract the best available full name from a <translation> element."""
    full = trans_el.findtext(f"{NS}formattedFullName", "").strip()
    if full:
        return full
    first = trans_el.findtext(f"{NS}formattedFirstName", "").strip()
    last = trans_el.findtext(f"{NS}formattedLastName", "").strip()
    if first and last:
        return f"{first} {last}"
    if last:
        return last
    if first:
        return first
    parts = [
        p.findtext(f"{NS}value", "").strip()
        for p in trans_el.findall(f".//{NS}namePart")
    ]
    return " ".join(p for p in parts if p)


def _parse_entity(entity_el: ET.Element) -> dict | None:
    """Convert an <entity> element into a flat dict for Firestore."""
    entity_id = entity_el.get("id")
    if not entity_id:
        return None

    etype_el = entity_el.find(f"{NS}generalInfo/{NS}entityType")
    entity_type = (
        etype_el.text.strip()
        if etype_el is not None and etype_el.text
        else "Unknown"
    )

    names: list[str] = []
    seen_names: set[str] = set()  # deduplicate (transliterated may duplicate Latin)
    primary_name = ""

    for name_el in entity_el.findall(f".//{NS}names/{NS}name"):
        is_primary_name = (
            name_el.findtext(f"{NS}isPrimary", "false").lower() == "true"
        )
        for trans_el in name_el.findall(f".//{NS}translations/{NS}translation"):
            script_el = trans_el.find(f"{NS}script")
            is_latin = (
                script_el is not None
                and script_el.get("refId") == LATIN_SCRIPT_REF
            )
            is_primary_trans = (
                trans_el.findtext(f"{NS}isPrimary", "false").lower() == "true"
            )
            full_name = _get_full_name(trans_el)
            if not full_name:
                continue

            # Always store the original name (any script)
            orig_key = full_name.lower()
            if orig_key not in seen_names:
                seen_names.add(orig_key)
                names.append(full_name)

            # For non-Latin scripts, also store the transliterated version
            if not is_latin:
                transliterated = _transliterate(full_name)
                trans_key = transliterated.lower()
                if transliterated and trans_key not in seen_names:
                    seen_names.add(trans_key)
                    names.append(transliterated)

            if is_primary_name and is_primary_trans and not primary_name:
                primary_name = full_name

    if not primary_name and names:
        primary_name = names[0]

    programs = [
        p.text.strip()
        for p in entity_el.findall(
            f".//{NS}sanctionsPrograms/{NS}sanctionsProgram"
        )
        if p.text
    ]
    lists = [
        sl.text.strip()
        for sl in entity_el.findall(f".//{NS}sanctionsLists/{NS}sanctionsList")
        if sl.text
    ]

    return {
        "entity_id": entity_id,
        "entity_type": entity_type,
        "primary_name": primary_name,
        "names": names,
        "programs": programs,
        "lists": lists,
    }


def fetch_entities(list_name: str) -> list[dict]:
    """Fetch and parse all entities for *list_name* via streaming iterparse."""
    logger.info("Fetching entities for list: %s", list_name)
    resp = requests.get(
        f"{SLS_BASE}/entities",
        params={"list": list_name},
        headers={"Accept": "application/xml"},
        timeout=600,
    )
    resp.raise_for_status()

    entities: list[dict] = []
    context = ET.iterparse(io.BytesIO(resp.content), events=("end",))
    for _event, elem in context:
        if elem.tag == f"{NS}entity":
            parsed = _parse_entity(elem)
            if parsed:
                entities.append(parsed)
            elem.clear()

    logger.info("Parsed %d entities from %s", len(entities), list_name)
    return entities


# ---------------------------------------------------------------------------
# Firestore Writes
# ---------------------------------------------------------------------------

def sync_to_firestore(db: firestore.Client, entities: list[dict]) -> int:
    """Batch-write entities to Firestore. Returns count written."""
    collection = db.collection(ENTITY_COLLECTION)
    now = datetime.now(timezone.utc)

    batch = db.batch()
    count = 0
    for entity in entities:
        doc_ref = collection.document(entity["entity_id"])
        entity["last_synced"] = now
        batch.set(doc_ref, entity)
        count += 1
        if count % BATCH_LIMIT == 0:
            batch.commit()
            batch = db.batch()
            logger.info("Committed batch — %d entities so far", count)

    if count % BATCH_LIMIT != 0:
        batch.commit()

    return count


# ---------------------------------------------------------------------------
# Cloud Function Entry Point
# ---------------------------------------------------------------------------

@functions_framework.http
def sync_ofac_data(request):
    """HTTP Cloud Function entry point (gen2)."""
    try:
        db = _get_firestore()

        # ---- check whether a sync is actually needed ----
        latest_pub = _latest_publication_id()
        last_synced_pub = _last_synced_publication(db)

        if latest_pub is not None and latest_pub == last_synced_pub:
            msg = (
                f"No new publication (latest={latest_pub}). Skipping sync."
            )
            logger.info(msg)
            return ({"status": "skipped", "message": msg}, 200)

        # ---- full sync ----
        total = 0
        for list_name in LISTS_TO_SYNC:
            entities = fetch_entities(list_name)
            total += sync_to_firestore(db, entities)

        db.collection(META_COLLECTION).document("sync_status").set(
            {
                "last_sync": datetime.now(timezone.utc),
                "last_publication_id": latest_pub,
                "total_entities": total,
                "status": "success",
            }
        )

        logger.info("Sync complete: %d entities", total)
        return ({"status": "success", "total_entities": total}, 200)

    except Exception as e:
        logger.exception("OFAC sync failed")
        return ({"status": "error", "message": str(e)}, 500)

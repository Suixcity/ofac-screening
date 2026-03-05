# OFAC Screening API

Self-hosted sanctions screening API that syncs the U.S. Treasury OFAC sanctions lists daily and exposes a fuzzy-match search endpoint — with a HubSpot workflow action for automated contact screening.

## Overview

The U.S. Office of Foreign Assets Control (OFAC) publishes the Specially Designated Nationals (SDN) list and Consolidated Sanctions list — together around 19,000 sanctioned individuals, entities, vessels, and aircraft. Businesses with compliance requirements need to screen customers against these lists, but doing it manually is slow and error-prone.

This project provides:
- A **FastAPI search service** (Cloud Run) with fuzzy name matching, transliteration support, and a configurable similarity threshold
- A **daily ingestion Cloud Function** that syncs new OFAC publications automatically
- A **HubSpot custom code workflow action** that screens contacts on enrollment and writes results back to CRM properties

## Requirements

| Requirement | Detail |
|---|---|
| GCP account | Billing enabled; project owner or editor role |
| `gcloud` CLI | Authenticated to your GCP project |
| Python | 3.11+ (for local testing only) |
| HubSpot | Any tier with workflow and custom properties access |

## Tech Stack

| Layer | Technology |
|---|---|
| Search API | Python 3.11, FastAPI, Uvicorn, Docker |
| Fuzzy matching | RapidFuzz (WRatio, token_sort_ratio, token_set_ratio) |
| Data store | Google Firestore |
| Ingestion | GCP Cloud Functions (Gen2) |
| Hosting | GCP Cloud Run (0–3 instances, auto-scaling) |
| Scheduling | GCP Cloud Scheduler (daily 06:00 UTC) |
| Secrets | GCP Secret Manager |
| HubSpot integration | Custom Code workflow action (Node.js) |

## HubSpot Properties

The workflow action writes to these contact (or company) properties:

| Display name | Internal name | Type | Values |
|---|---|---|---|
| OFAC Check Status | `ofac_check_status` | Text | Success, Fail, Skipped |
| OFAC Check Result | `ofac_check_result` | Text | Match, No Match, Review |
| OFAC Match Score | `ofac_match_score` | Number | 0.0 – 1.0 |
| OFAC Entity UID | `ofac_entity_uid` | Text | OFAC entity ID |
| OFAC Matched Name | `ofac_matched_name` | Text | Name from OFAC list |
| OFAC Entity Type | `ofac_entity_type` | Text | Individual, Entity, Vessel, Aircraft |
| OFAC Programs | `ofac_programs` | Text | e.g. CUBA, IRAN, DPRK |
| OFAC Lists | `ofac_lists` | Text | e.g. SDN List, Consolidated List |

## Match Logic

- Three fuzzy scorers run in parallel: `WRatio`, `token_sort_ratio`, `token_set_ratio`
- A length penalty discounts matches where the candidate is significantly longer or shorter than the query (prevents short strings like "Ali" from incidentally matching long names)
- Non-Latin scripts (Arabic, Cyrillic, Chinese, etc.) are transliterated to Latin before matching
- Default threshold: **0.90** — configurable globally or per-request
- Scores ≥ 0.95 → `Match`; below threshold → `No Match`; between → `Review`

## Deployment

See [DEPLOY.md](DEPLOY.md) for the full setup guide, including one-command GCP deployment, HubSpot configuration, threshold tuning, and cost estimates.

**Quick start:**
```bash
export GCP_PROJECT_ID="your-project-id"
./cloud/deploy.sh
```

The script deploys everything and prints the API URL and key.

## License

MIT — see [LICENSE](LICENSE)

# OFAC Screening API — Deployment Guide

## Prerequisites

1. **Google Cloud SDK** (`gcloud`) installed and authenticated
2. A GCP project with billing enabled
3. Python 3.11+ (for local testing)
4. The project owner or editor IAM role on the GCP project

## Quick Deploy

```bash
export GCP_PROJECT_ID="your-project-id"
export GCP_REGION="us-central1"          # optional, default us-central1
export OFAC_API_KEY="your-secret-key"    # optional, auto-generated if omitted

./cloud/deploy.sh
```

The script will:
1. Enable all required GCP APIs
2. Create a dedicated Firestore database named `ofac-sanctions`
3. Store the API key in Secret Manager as `ofac-screening-api-key`
4. Deploy the ingestion Cloud Function (`ofac-sync`)
5. Deploy the search API to Cloud Run (`ofac-search-api`)
6. Trigger the initial data sync (~19K entities from OFAC)
7. Create a Cloud Scheduler job (`ofac-daily-sync`) at 06:00 UTC

At the end it prints the **API URL** and **API Key**.

## Verify the Deployment

### Check ingestion ran successfully

```bash
# View Cloud Function logs
gcloud functions logs read ofac-sync --gen2 --region=us-central1 --limit=50

# Check Firestore in the console:
# https://console.cloud.google.com/firestore/databases/ofac-sanctions/data
```

### Test the search API

```bash
# Health check — should show entities_loaded > 0
curl https://YOUR_API_URL/health

# Screen a known entity
curl -X POST https://YOUR_API_URL/screen \
  -H 'X-API-Key: YOUR_API_KEY' \
  -H 'Content-Type: application/json' \
  -d '{"name": "BANCO NACIONAL DE CUBA"}'

# Or use the test script
pip install requests
python local/test_api.py --url https://YOUR_API_URL --key YOUR_API_KEY
```

## HubSpot Setup

### 1. Create custom properties in HubSpot

Go to **Settings → Properties** and create these on the Contact (or Company) object:

| Property | Internal name | Type |
|---|---|---|
| OFAC Status | `ofac_status` | Single-line text |
| OFAC Match Score | `ofac_match_score` | Number |
| OFAC Entity UID | `ofac_entity_uid` | Single-line text |

### 2. Add the Custom Code Action to a workflow

1. Create or edit a workflow (contact-based or company-based)
2. Add a **Custom Code** action
3. Paste the contents of `local/hubspot/ofac_screening_action.js`
4. Under **Secrets**, add:
   - `OFAC_API_URL` = your Cloud Run URL
   - `OFAC_API_KEY` = your API key
5. Under **Properties to include in code**, add: `firstname`, `lastname`, `company`
6. Map output fields to your custom properties:
   - `ofac_status` → OFAC Status
   - `ofac_match_score` → OFAC Match Score
   - `ofac_entity_uid` → OFAC Entity UID

### 3. Test the workflow

Enroll a test contact and check that the OFAC properties are populated.

## Adjusting the Match Threshold

The default threshold is **0.90** (90% similarity). To change it:

```bash
gcloud run services update ofac-search-api \
  --set-env-vars="MATCH_THRESHOLD=0.85" \
  --region=us-central1 \
  --project=YOUR_PROJECT_ID
```

Lower threshold = more matches (fewer false negatives, more false positives).

You can also override per-request by passing `"threshold": 0.90` in the POST body.

## GCP Resource Summary

| Resource | Name | Purpose |
|---|---|---|
| Firestore DB | `ofac-sanctions` | Entity storage |
| Secret | `ofac-screening-api-key` | API authentication |
| Cloud Function | `ofac-sync` | Daily ingestion from OFAC SLS |
| Cloud Run | `ofac-search-api` | FastAPI search endpoint |
| Cloud Scheduler | `ofac-daily-sync` | Triggers sync at 06:00 UTC |

## Cost Estimate

At low volume, all services fit within the **GCP free tier**:
- Cloud Functions: 2M free invocations/mo (we use ~30)
- Cloud Run: 2M free requests/mo
- Firestore: 1 GiB free, 20K writes/day (sync only runs when OFAC publishes changes, ~2-3x/month)
- Cloud Scheduler: 3 free jobs
- Secret Manager: 6 free active secret versions

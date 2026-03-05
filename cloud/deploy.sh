#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# OFAC Screening Services — GCP Deployment Script
#
# Required env vars:
#   GCP_PROJECT_ID   – your GCP project ID
#
# Optional env vars:
#   GCP_REGION       – default: us-central1
#   OFAC_API_KEY     – default: auto-generated 32-byte hex string
# ---------------------------------------------------------------------------
set -euo pipefail

PROJECT_ID="${GCP_PROJECT_ID:?Set GCP_PROJECT_ID}"
REGION="${GCP_REGION:-us-central1}"
API_KEY="${OFAC_API_KEY:-$(openssl rand -hex 32)}"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "============================================="
echo " OFAC Screening Services — Deployment"
echo " Project : $PROJECT_ID"
echo " Region  : $REGION"
echo "============================================="

# ----- 0. Enable APIs -----
echo ""
echo "--- Enabling required GCP APIs ---"
gcloud services enable \
  cloudfunctions.googleapis.com \
  run.googleapis.com \
  cloudscheduler.googleapis.com \
  firestore.googleapis.com \
  cloudbuild.googleapis.com \
  secretmanager.googleapis.com \
  --project="$PROJECT_ID"

# ----- 1. Create dedicated Firestore database -----
echo ""
echo "--- Creating Firestore database: ofac-sanctions ---"
gcloud firestore databases create \
  --database="ofac-sanctions" \
  --location="$REGION" \
  --type=firestore-native \
  --project="$PROJECT_ID" 2>/dev/null || echo "  (database already exists)"

# ----- 2. Store API key in Secret Manager -----
echo ""
echo "--- Storing API key in Secret Manager: ofac-screening-api-key ---"
printf "%s" "$API_KEY" | gcloud secrets create ofac-screening-api-key \
  --data-file=- \
  --replication-policy=automatic \
  --project="$PROJECT_ID" 2>/dev/null || \
printf "%s" "$API_KEY" | gcloud secrets versions add ofac-screening-api-key \
  --data-file=- \
  --project="$PROJECT_ID"

# ----- 3. Deploy ingestion Cloud Function -----
echo ""
echo "--- Deploying ingestion Cloud Function: ofac-sync ---"
gcloud functions deploy ofac-sync \
  --gen2 \
  --runtime=python311 \
  --region="$REGION" \
  --source="$SCRIPT_DIR/ingestion" \
  --entry-point=sync_ofac_data \
  --trigger-http \
  --memory=2048MB \
  --timeout=540s \
  --no-allow-unauthenticated \
  --project="$PROJECT_ID"

# ----- 4. Deploy search API to Cloud Run -----
echo ""
echo "--- Deploying search API: ofac-search-api ---"
gcloud run deploy ofac-search-api \
  --source="$SCRIPT_DIR/search-api" \
  --region="$REGION" \
  --memory=1Gi \
  --min-instances=0 \
  --max-instances=3 \
  --set-secrets="API_KEY=ofac-screening-api-key:latest" \
  --set-env-vars="MATCH_THRESHOLD=0.90,GCP_PROJECT_ID=$PROJECT_ID,FIRESTORE_DB=ofac-sanctions" \
  --allow-unauthenticated \
  --project="$PROJECT_ID"

# ----- 5. Trigger initial data sync -----
echo ""
echo "--- Triggering initial OFAC data sync ---"
gcloud functions call ofac-sync \
  --gen2 --region="$REGION" --project="$PROJECT_ID" || \
echo "  (manual trigger failed — run again or invoke the function URL directly)"

# ----- 5b. Refresh search API so it loads the newly-synced data -----
API_URL=$(gcloud run services describe ofac-search-api \
  --region="$REGION" --project="$PROJECT_ID" \
  --format='value(status.url)')

echo ""
echo "--- Refreshing search API index ---"
curl -s -X POST "$API_URL/refresh" \
  -H "X-API-Key: $API_KEY" || \
echo "  (refresh failed — the hourly background refresh will pick it up)"

# ----- 6. Set up Cloud Scheduler -----
echo ""
echo "--- Creating Cloud Scheduler job: ofac-daily-sync ---"
FUNCTION_URL=$(gcloud functions describe ofac-sync \
  --gen2 --region="$REGION" --project="$PROJECT_ID" \
  --format='value(serviceConfig.uri)')

SA_EMAIL="${PROJECT_ID}@appspot.gserviceaccount.com"

gcloud scheduler jobs create http ofac-daily-sync \
  --schedule="0 6 * * *" \
  --uri="$FUNCTION_URL" \
  --http-method=POST \
  --oidc-service-account-email="$SA_EMAIL" \
  --location="$REGION" \
  --project="$PROJECT_ID" 2>/dev/null || \
gcloud scheduler jobs update http ofac-daily-sync \
  --schedule="0 6 * * *" \
  --uri="$FUNCTION_URL" \
  --http-method=POST \
  --oidc-service-account-email="$SA_EMAIL" \
  --location="$REGION" \
  --project="$PROJECT_ID"

# ----- Done -----
API_URL=$(gcloud run services describe ofac-search-api \
  --region="$REGION" --project="$PROJECT_ID" \
  --format='value(status.url)')

echo ""
echo "============================================="
echo " Deployment Complete"
echo "============================================="
echo " Search API URL : $API_URL"
echo " API Key        : $API_KEY"
echo " Scheduler      : Daily at 06:00 UTC"
echo ""
echo " Test it:"
echo "   curl -X POST $API_URL/screen \\"
echo "     -H 'X-API-Key: $API_KEY' \\"
echo "     -H 'Content-Type: application/json' \\"
echo "     -d '{\"name\": \"BANCO NACIONAL DE CUBA\"}'"
echo "============================================="

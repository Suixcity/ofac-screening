import os


class Settings:
    API_KEY: str = os.environ.get("API_KEY", "changeme")
    MATCH_THRESHOLD: float = float(os.environ.get("MATCH_THRESHOLD", "0.90"))
    GCP_PROJECT_ID: str = os.environ.get("GCP_PROJECT_ID", "")
    FIRESTORE_DB: str = os.environ.get("FIRESTORE_DB", "ofac-sanctions")
    FIRESTORE_COLLECTION: str = os.environ.get("FIRESTORE_COLLECTION", "ofac_entities")
    REFRESH_INTERVAL_MINUTES: int = int(os.environ.get("REFRESH_INTERVAL_MINUTES", "60"))


settings = Settings()

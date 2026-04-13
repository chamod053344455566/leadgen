"""
Central configuration: API keys, rate limits, scoring weights, thresholds.
Load from environment variables / .env file.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# --- APIs ---
OPENKVK_API_KEY = os.getenv("OPENKVK_API_KEY", "")
SERPER_API_KEY  = os.getenv("SERPER_API_KEY", "")

# --- Target geography ---
TARGET_PROVINCES = ["Noord-Holland", "Zuid-Holland"]

# --- SBI codes: Section C — Manufacturing (10–33) ---
SBI_SECTION_C_RANGE = (10, 33)          # inclusive

# --- Scoring weights ---
WEIGHT_VACANCIES = 0.40
WEIGHT_NEWS      = 0.35
WEIGHT_REVENUE   = 0.25

# --- Thresholds ---
DEFAULT_MIN_SCORE   = 0                 # include all companies; raise once enrichment is active
CACHE_MAX_AGE_DAYS  = 7                 # re-fetch after this many days
RECENT_SIGNAL_DAYS  = 90               # bonus points window

# --- Rate limiting ---
BATCH_SIZE          = 50
REQUEST_DELAY_SEC   = 0.5              # between individual requests
RETRY_MAX_ATTEMPTS  = 3
RETRY_WAIT_INITIAL  = 2               # seconds (exponential backoff base)

# --- Paths ---
BASE_DIR       = os.path.dirname(os.path.dirname(__file__))
TMP_DIR        = os.path.join(BASE_DIR, ".tmp")
DELIVERABLES   = os.path.join(BASE_DIR, "deliverables")
CACHE_DB       = os.path.join(TMP_DIR, "cache.db")
RAW_CSV        = os.path.join(TMP_DIR, "raw_companies.csv")

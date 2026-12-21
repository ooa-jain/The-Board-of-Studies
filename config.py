"""Configuration for the JAIN Office of Academics Data Portal."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    return str(os.getenv(name, str(default))).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure-key")

    MONGO_URI = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017/")
    MONGO_DB = os.getenv("MONGO_DB", "jain_bos_portal")

    ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "ooa.admin")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ChangeThisOnFirstLogin!")
    ADMIN_NAME = os.getenv("ADMIN_NAME", "Office of Academic Affairs")

    ACADEMIC_YEAR = os.getenv("ACADEMIC_YEAR", "2027-28")

    # the Semester Readiness portal checks BoS department logins with this key
    # (app/sso.py); empty = that check is switched off
    SSO_SHARED_KEY = os.getenv("SSO_SHARED_KEY", "").strip()

    UPLOAD_ROOT = Path(os.getenv("UPLOAD_ROOT", BASE_DIR / "uploads"))
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_MB", "32")) * 1024 * 1024

    # Uploaded files in Google Drive (app/drive_store.py): "disk" keeps them on
    # the server only; "drive" also sends each to Drive through the Apps Script.
    FILE_STORE = os.getenv("FILE_STORE", "disk").strip().lower()
    DRIVE_SCRIPT_URL = os.getenv("DRIVE_SCRIPT_URL", "").strip()
    DRIVE_SCRIPT_SECRET = os.getenv("DRIVE_SCRIPT_SECRET", "").strip()

    # Short AI summaries of uploaded PDFs. Any service with an OpenAI-style
    # chat API works: Google Gemini (free tier), Groq, xAI Grok, OpenAI …
    # AI_* names win; the older XAI_* names still work. No key = feature off.
    AI_API_KEY = (os.getenv("AI_API_KEY") or os.getenv("XAI_API_KEY") or "").strip()
    AI_API_URL = (os.getenv("AI_API_URL") or os.getenv("XAI_API_URL")
                  or "https://api.x.ai/v1/chat/completions")
    AI_MODEL = os.getenv("AI_MODEL") or os.getenv("XAI_MODEL") or "grok-4"
    # for scanned PDFs, read as pictures; must be a model that takes images
    AI_VISION_MODEL = os.getenv("AI_VISION_MODEL") or os.getenv("XAI_VISION_MODEL") or AI_MODEL
    # shown under each summary: "by Gemini"
    AI_NAME = os.getenv("AI_NAME") or ("Grok" if "x.ai" in AI_API_URL else "AI")

    # Skill tags on Course Revision modules (the test department): Claude
    # Haiku, one short call a course. The key lives only in the server's
    # environment (.env); no key = the "Check skills (AI)" button is off.
    # The model is fixed in app/skills.py (Claude Haiku, low effort).
    # the key alone, even when another setting was typed on its line by mistake
    ANTHROPIC_API_KEY = (os.getenv("ANTHROPIC_API_KEY", "").strip().split() or [""])[0]

    # Email connector. The server and its password live only in .env; the
    # admin chooses who receives updates on the Connectors page.
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("SMTP_FROM", "") or os.getenv("SMTP_USER", "")
    SMTP_SSL = _bool("SMTP_SSL", False)       # True for port 465
    # a second mail server, tried when the first is not set or fails (e.g. Hostinger)
    SMTP_FALLBACK_HOST = os.getenv("SMTP_FALLBACK_HOST", "")
    SMTP_FALLBACK_PORT = int(os.getenv("SMTP_FALLBACK_PORT", "465"))
    SMTP_FALLBACK_USER = os.getenv("SMTP_FALLBACK_USER", "")
    SMTP_FALLBACK_PASSWORD = os.getenv("SMTP_FALLBACK_PASSWORD", "") or os.getenv("SMTP_PASSWORD", "")
    SMTP_FALLBACK_FROM = os.getenv("SMTP_FALLBACK_FROM", "") or os.getenv("SMTP_FALLBACK_USER", "")
    # the Office's addresses that get every query and bug ticket (comma separated)
    QUERY_MAIL_TO = [e.strip() for e in os.getenv("QUERY_MAIL_TO", "").replace(";", ",").split(",") if e.strip()]
    # links in emails and chat messages point here
    PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")
    # tests send connectors inline instead of on a thread
    CONNECTORS_SYNC = _bool("CONNECTORS_SYNC", False)

    PORT = int(os.getenv("PORT", "8102"))
    DEBUG = _bool("FLASK_DEBUG", False)

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", not DEBUG)
    # a sign-in lasts this many days on the same browser (renewed while in use)
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * int(os.getenv("SESSION_DAYS", "14"))
    # who is working on a shared department login, remembered on the browser
    PERSON_COOKIE_DAYS = int(os.getenv("PERSON_COOKIE_DAYS", "180"))

    # The campuses as the Office of Academics workbook spells them, and the
    # two cities they sit in.
    PLACES = ["Bangalore", "Kochi"]
    CAMPUSES = [
        "Jain Global Campus", "Jayanagar Campus", "JC Road Campus",
        "JP Nagar Campus", "Lalbagh Campus", "Lalbagh Campus (Jainology)",
        "Sheshadri Road Campus", "Whitefield Campus", "Yelahanka Campus",
        "The Sports School", "Kochi Campus", "JAIN Online",
    ]

    ALLOWED_UPLOAD_EXT = {
        ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".pptx", ".ppt",
        ".png", ".jpg", ".jpeg", ".webp", ".zip",
    }

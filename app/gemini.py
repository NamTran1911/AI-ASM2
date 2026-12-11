import os
from functools import lru_cache

GEMINI_MODEL_DEFAULT = "gemini-3.5-flash-lite"


def get_gemini_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def get_gemini_model() -> str:
    return os.getenv("LLM_MODEL", "").strip() or GEMINI_MODEL_DEFAULT


@lru_cache(maxsize=1)
def get_gemini_client():
    api_key = get_gemini_api_key()
    if not api_key:
        return None

    from google import genai

    return genai.Client(api_key=api_key)

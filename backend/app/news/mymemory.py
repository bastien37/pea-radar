"""Traduction des descriptions de société par MyMemory (gratuit, sans compte ni clé).

Quota : 5 000 caractères par jour sans e-mail, 50 000 avec TRANSLATOR_EMAIL (aucune inscription).
Les requêtes étant limitées en taille, le texte est envoyé par paquets de phrases.
"""

import html
import logging
import re

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

CHUNK_BYTES = 450  # MyMemory refuse les requêtes de plus de 500 octets
MAX_CHARS = 1500  # les premières phrases suffisent à dire ce que fait la société


def chunks(text: str) -> list[str]:
    """Paquets de phrases entières de moins de CHUNK_BYTES octets, sur les MAX_CHARS premiers caractères."""
    out, cur, total = [], "", 0
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        if total and total + len(sentence) > MAX_CHARS:
            break
        total += len(sentence) + 1
        while len(sentence.encode()) > CHUNK_BYTES:  # phrase trop longue : coupée entre deux mots
            cut = sentence.encode()[:CHUNK_BYTES].decode(errors="ignore").rsplit(" ", 1)[0]
            if cur:
                out.append(cur)
                cur = ""
            out.append(cut)
            sentence = sentence[len(cut):].strip()
        joined = f"{cur} {sentence}".strip()
        if len(joined.encode()) > CHUNK_BYTES:
            out.append(cur)
            joined = sentence
        cur = joined
    return [c for c in [*out, cur] if c]


def translate(text: str) -> str | None:
    """Traduction anglais → français ; None si désactivé, quota atteint ou erreur."""
    s = get_settings()
    if not s.translator_url:
        return None
    parts = []
    for chunk in chunks(text):
        params = {"q": chunk, "langpair": "en|fr"}
        if s.translator_email:
            params["de"] = s.translator_email
        try:
            r = httpx.get(s.translator_url, params=params, timeout=20)
            r.raise_for_status()
            body = r.json()
            out = html.unescape(body["responseData"]["translatedText"] or "").strip()
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            log.warning("Traduction MyMemory échouée : %s", type(exc).__name__)
            return None
        if str(body.get("responseStatus")) != "200" or out.upper().startswith("MYMEMORY WARNING") or not out:
            log.warning("Traduction MyMemory refusée : %s", out[:200] or body.get("responseStatus"))
            return None
        parts.append(out)
    return " ".join(parts) or None

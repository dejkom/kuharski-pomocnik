"""Async client and parser for okusno.je recipes."""

from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import quote_plus

import aiohttp

BASE_URL = "https://okusno.je"
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "sl-SI,sl;q=0.9,en;q=0.8",
}

_LD_JSON_RE = re.compile(
    r'<script[^>]*type=["\']?application/ld\+json["\']?[^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_SEARCH_LINK_RE = re.compile(
    r'<a[^>]*href=["\']?(?:https://okusno\.je)?(/recept/[a-zA-Z0-9_-]+)["\']?[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$",
    re.IGNORECASE,
)

_NUMERIC_TIMER_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:(?:-|–|do)\s*(\d+(?:[.,]\d+)?)\s*)?"
    r"(ur[aei]?|uro|min(?:ut[aeio]?)?|sek(?:und[aeio]?)?)\b",
    re.IGNORECASE,
)
_WORD_TIMER_RE = re.compile(
    r"\b(pol\s+ure|četrt\s+ure|eno\s+uro|ena\s+ura|eno\s+minuto)\b",
    re.IGNORECASE,
)


def strip_html(raw: str) -> str:
    """Remove HTML tags, unescape entities, and normalize whitespace."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = _TAG_RE.sub(" ", text)
    text = text.replace("\xa0", " ")
    return _WS_RE.sub(" ", text).strip()


def parse_iso_duration(value: str | None) -> int | None:
    """Parse an ISO-8601 duration string (e.g. PT1H25M) into total minutes."""
    if not value or not isinstance(value, str):
        return None
    match = _ISO_DURATION_RE.match(value.strip())
    if not match:
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    total = days * 1440 + hours * 60 + minutes + (1 if seconds >= 30 else 0)
    return total if total > 0 else None


def _format_display(seconds: int) -> str:
    """Format seconds into a concise Slovenian display string."""
    if seconds >= 3600 and seconds % 3600 == 0:
        return f"{seconds // 3600} h"
    if seconds >= 60:
        mins = round(seconds / 60)
        return f"{mins} min"
    return f"{seconds} s"


_LEADING_FILLER_RE = re.compile(
    r"^(?:ki\s+(?:jo|ga|jih|se)|ki|da\s+(?:se|bo)|da|nato|potem|in|ter|pa|saj|če|ko|kjer)\s+",
    re.IGNORECASE,
)


def _extract_context_label(text: str, start: int, end: int, fallback: str) -> str:
    """Extract a short, readable clause around a timer match."""
    left_delims = [text.rfind(ch, 0, start) for ch in (".", ";", "(", ",")]
    clause_start = max(left_delims) + 1 if max(left_delims) >= 0 else 0

    right_candidates = [text.find(ch, end) for ch in (".", ";", ")", ",")]
    right_valid = [pos for pos in right_candidates if pos != -1]
    clause_end = min(right_valid) if right_valid else len(text)

    clause = text[clause_start:clause_end].strip(" .,:;()-")
    if not clause:
        return fallback
    if len(clause) > 45:
        clause = text[max(0, start - 10) : min(len(text), end + 30)].strip(" .,:;()-")[:45].strip()
    while True:
        cleaned = _LEADING_FILLER_RE.sub("", clause).strip()
        if cleaned == clause:
            break
        clause = cleaned
    if not clause:
        return fallback
    return clause[0].upper() + clause[1:]


def extract_timers_from_step(text: str) -> list[dict[str, Any]]:
    """Detect Slovenian time durations in a recipe step and return timer suggestions."""
    if not text:
        return []

    raw_matches: list[tuple[int, int, int, str]] = []

    for m in _NUMERIC_TIMER_RE.finditer(text):
        val_str = (m.group(2) or m.group(1)).replace(",", ".")
        try:
            amount = float(val_str)
        except ValueError:
            continue
        unit = m.group(3).lower()
        if unit.startswith("ur"):
            seconds = int(round(amount * 3600))
        elif unit.startswith("min"):
            seconds = int(round(amount * 60))
        else:
            seconds = int(round(amount))

        if seconds > 0:
            raw_matches.append((m.start(), m.end(), seconds, m.group(0)))

    for m in _WORD_TIMER_RE.finditer(text):
        phrase = _WS_RE.sub(" ", m.group(1).lower()).strip()
        if phrase == "pol ure":
            seconds = 30 * 60
        elif phrase == "četrt ure":
            seconds = 15 * 60
        elif phrase in ("eno uro", "ena ura"):
            seconds = 60 * 60
        elif phrase == "eno minuto":
            seconds = 60
        else:
            continue
        raw_matches.append((m.start(), m.end(), seconds, m.group(0)))

    raw_matches.sort(key=lambda item: item[0])

    timers: list[dict[str, Any]] = []
    used_spans: list[tuple[int, int]] = []
    for start, end, seconds, matched_txt in raw_matches:
        if any(not (end <= u_start or start >= u_end) for u_start, u_end in used_spans):
            continue
        used_spans.append((start, end))
        display = _format_display(seconds)
        label = _extract_context_label(text, start, end, display)
        timers.append(
            {
                "seconds": seconds,
                "display": display,
                "label": label,
            }
        )

    return timers


def _extract_ld_json_blocks(raw_html: str) -> list[Any]:
    """Extract and parse all JSON-LD script blocks from HTML."""
    blocks: list[Any] = []
    for match in _LD_JSON_RE.finditer(raw_html):
        raw_json = match.group(1).strip()
        if not raw_json:
            continue
        try:
            blocks.append(json.loads(raw_json))
        except json.JSONDecodeError:
            continue
    return blocks


def _slug_to_title(slug: str) -> str:
    """Convert a recipe URL slug into a readable fallback title."""
    return slug.replace("-", " ").strip().capitalize()


def parse_search_html(raw_html: str, limit: int = 12) -> list[dict[str, Any]]:
    """Parse search results from okusno.je/iskanje?q=... HTML."""
    item_list_entries: list[dict[str, Any]] = []
    for block in _extract_ld_json_blocks(raw_html):
        if isinstance(block, dict) and block.get("@type") == "ItemList":
            for el in block.get("itemListElement") or []:
                if isinstance(el, dict) and isinstance(el.get("item"), dict):
                    item_list_entries.append(el["item"])

    results: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    for match in _SEARCH_LINK_RE.finditer(raw_html):
        path = match.group(1)
        if path in seen_paths:
            continue
        seen_paths.add(path)

        inner_html = match.group(2)
        slug = path.rsplit("/", 1)[-1]

        idx = len(results)
        ld_item = item_list_entries[idx] if idx < len(item_list_entries) else {}

        title = ld_item.get("headline") or ""
        if not title:
            alt_match = re.search(r'alt=["\']([^"\']+)["\']', inner_html, re.IGNORECASE)
            if alt_match:
                title = html.unescape(alt_match.group(1)).strip()
        if not title:
            title = _slug_to_title(slug)

        image = ld_item.get("image") or ""
        if not image:
            img_match = re.search(
                r'(?:srcset|src)=["\']?(https://[^"\'> ]+)', inner_html, re.IGNORECASE
            )
            if img_match:
                image = img_match.group(1)

        cat_match = re.search(
            r'<span[^>]*class=["\']?[^"\']*label[^"\']*["\']?[^>]*>(.*?)</span>',
            inner_html,
            re.IGNORECASE | re.DOTALL,
        )
        category = strip_html(cat_match.group(1)) if cat_match else ""

        results.append(
            {
                "id": slug,
                "url": f"{BASE_URL}{path}",
                "title": strip_html(title),
                "image": image,
                "category": category,
                "source": "okusno.je",
            }
        )
        if len(results) >= limit:
            break

    return results


def _find_recipe_ld(blocks: list[Any]) -> dict[str, Any] | None:
    """Find the schema.org/Recipe object inside JSON-LD blocks."""
    for block in blocks:
        if isinstance(block, dict):
            if block.get("@type") == "Recipe":
                return block
            graph = block.get("@graph")
            if isinstance(graph, list):
                for node in graph:
                    if isinstance(node, dict) and node.get("@type") == "Recipe":
                        return node
        elif isinstance(block, list):
            for node in block:
                if isinstance(node, dict) and node.get("@type") == "Recipe":
                    return node
    return None


def parse_recipe_html(raw_html: str, url: str) -> dict[str, Any]:
    """Parse a full recipe from okusno.je HTML."""
    blocks = _extract_ld_json_blocks(raw_html)
    recipe_ld = _find_recipe_ld(blocks)
    if not recipe_ld:
        raise ValueError(f"Recepta ni bilo mogoče razčleniti z naslova: {url}")

    slug = url.rstrip("/").rsplit("/", 1)[-1]

    raw_image = recipe_ld.get("image")
    if isinstance(raw_image, list) and raw_image:
        image = str(raw_image[0])
    elif isinstance(raw_image, dict):
        image = str(raw_image.get("url") or "")
    else:
        image = str(raw_image or "")

    ingredients: list[str] = []
    for ing in recipe_ld.get("recipeIngredient") or []:
        cleaned = strip_html(str(ing))
        if cleaned.startswith("0 "):
            cleaned = cleaned[2:].strip()
        if cleaned:
            ingredients.append(cleaned)

    steps: list[dict[str, Any]] = []
    raw_instructions = recipe_ld.get("recipeInstructions") or []
    for item in raw_instructions:
        if isinstance(item, dict):
            raw_text = str(item.get("text") or "")
        else:
            raw_text = str(item)
        clean_text = strip_html(raw_text)
        if not clean_text:
            continue
        steps.append(
            {
                "index": len(steps),
                "text": clean_text,
                "timers": extract_timers_from_step(clean_text),
            }
        )

    servings_raw = recipe_ld.get("recipeYield")
    if isinstance(servings_raw, list) and servings_raw:
        servings = str(servings_raw[0])
    else:
        servings = str(servings_raw or "")

    return {
        "id": slug,
        "url": url,
        "title": strip_html(str(recipe_ld.get("name") or _slug_to_title(slug))),
        "description": strip_html(str(recipe_ld.get("description") or "")),
        "image": image,
        "category": strip_html(str(recipe_ld.get("recipeCategory") or "")),
        "servings": servings,
        "prep_minutes": parse_iso_duration(recipe_ld.get("prepTime")),
        "cook_minutes": parse_iso_duration(recipe_ld.get("cookTime")),
        "total_minutes": parse_iso_duration(recipe_ld.get("totalTime")),
        "ingredients": ingredients,
        "steps": steps,
        "source": "okusno.je",
    }


async def async_search_recipes(
    session: aiohttp.ClientSession, query: str, limit: int = 12
) -> list[dict[str, Any]]:
    """Search okusno.je for recipes matching query."""
    url = f"{BASE_URL}/iskanje?q={quote_plus(query.strip())}"
    async with session.get(
        url, headers=DEFAULT_HEADERS, timeout=aiohttp.ClientTimeout(total=15)
    ) as resp:
        resp.raise_for_status()
        raw_html = await resp.text()
    return parse_search_html(raw_html, limit=limit)


async def async_fetch_recipe(
    session: aiohttp.ClientSession, url_or_id: str
) -> dict[str, Any]:
    """Fetch and parse a full recipe from okusno.je."""
    if url_or_id.startswith("http://") or url_or_id.startswith("https://"):
        url = url_or_id
    elif url_or_id.startswith("/recept/"):
        url = f"{BASE_URL}{url_or_id}"
    else:
        url = f"{BASE_URL}/recept/{url_or_id.lstrip('/')}"

    async with session.get(
        url, headers=DEFAULT_HEADERS, timeout=aiohttp.ClientTimeout(total=15)
    ) as resp:
        resp.raise_for_status()
        raw_html = await resp.text()
    return parse_recipe_html(raw_html, url)

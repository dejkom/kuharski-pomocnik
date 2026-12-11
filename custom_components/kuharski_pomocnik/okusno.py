"""Async client and parser for okusno.je recipes."""

from __future__ import annotations

import asyncio
import html
import json
import re
from typing import Any
from urllib.parse import quote_plus, urlparse

import aiohttp

BASE_URL = "https://okusno.je"
COCKTAILDB_BASE = "https://www.thecocktaildb.com/api/json/v1/1"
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


def _is_recipe_type(node: Any) -> bool:
    """Return True if a JSON-LD node represents a Recipe."""
    if not isinstance(node, dict):
        return False
    t = node.get("@type")
    if isinstance(t, str):
        return t == "Recipe"
    if isinstance(t, list):
        return "Recipe" in t
    return False


def _find_recipe_ld(blocks: list[Any]) -> dict[str, Any] | None:
    """Find the schema.org/Recipe object inside JSON-LD blocks."""
    for block in blocks:
        if isinstance(block, dict):
            if _is_recipe_type(block):
                return block
            graph = block.get("@graph")
            if isinstance(graph, list):
                for node in graph:
                    if _is_recipe_type(node):
                        return node
        elif isinstance(block, list):
            for node in block:
                if _is_recipe_type(node):
                    return node
    return None


def _extract_image_urls(raw_img: Any) -> list[str]:
    """Extract a list of image URLs from a string, dict, or list."""
    urls: list[str] = []
    if isinstance(raw_img, str):
        if raw_img.strip():
            urls.append(raw_img.strip())
    elif isinstance(raw_img, dict):
        u = raw_img.get("url") or raw_img.get("contentUrl")
        if isinstance(u, str) and u.strip():
            urls.append(u.strip())
    elif isinstance(raw_img, list):
        for item in raw_img:
            urls.extend(_extract_image_urls(item))
    return list(dict.fromkeys(urls))


def _flatten_instructions(raw_instructions: Any) -> list[tuple[str, list[str]]]:
    """Flatten HowToSection / HowToStep / string instructions into (text, images) pairs."""
    items: list[tuple[str, list[str]]] = []
    if not isinstance(raw_instructions, list):
        if isinstance(raw_instructions, str) and raw_instructions.strip():
            items.append((raw_instructions, []))
        return items

    for node in raw_instructions:
        if isinstance(node, dict):
            node_type = node.get("@type")
            is_section = node_type == "HowToSection" or (
                isinstance(node_type, list) and "HowToSection" in node_type
            )
            if is_section and isinstance(node.get("itemListElement"), list):
                items.extend(_flatten_instructions(node["itemListElement"]))
                continue
            raw_text = str(node.get("text") or node.get("name") or "")
            imgs = _extract_image_urls(node.get("image"))
            if raw_text.strip():
                items.append((raw_text, imgs))
        elif isinstance(node, str) and node.strip():
            items.append((node, []))
    return items


def _detect_language(recipe_ld: dict[str, Any], raw_html: str, url: str) -> str:
    """Detect 2-letter recipe language from JSON-LD, HTML lang, or domain."""
    in_lang = recipe_ld.get("inLanguage")
    if isinstance(in_lang, str) and in_lang.strip():
        return in_lang.strip()[:2].lower()
    html_lang = re.search(r'<html[^>]*\blang=["\']?([a-zA-Z-]+)', raw_html, re.IGNORECASE)
    if html_lang:
        return html_lang.group(1)[:2].lower()
    host = urlparse(url).netloc.lower()
    if host.endswith(".si") or host.endswith(".je"):
        return "sl"
    if host.endswith(".hr"):
        return "hr"
    return "en"


def parse_recipe_html(raw_html: str, url: str) -> dict[str, Any]:
    """Parse a full recipe from any schema.org/Recipe HTML page."""
    blocks = _extract_ld_json_blocks(raw_html)
    recipe_ld = _find_recipe_ld(blocks)
    if not recipe_ld:
        raise ValueError(
            "Ta stran ne vsebuje strukturiranega recepta (verjetno gre za članek). "
            "Izberi drug zadetek."
        )

    slug = url.rstrip("/").rsplit("/", 1)[-1] or "recipe"
    host = urlparse(url).netloc.removeprefix("www.") or "web"

    images = _extract_image_urls(recipe_ld.get("image"))
    image = images[0] if images else ""

    ingredients: list[str] = []
    for ing in recipe_ld.get("recipeIngredient") or []:
        cleaned = strip_html(str(ing))
        if cleaned.startswith("0 "):
            cleaned = cleaned[2:].strip()
        if cleaned:
            ingredients.append(cleaned)

    steps: list[dict[str, Any]] = []
    for raw_text, step_imgs in _flatten_instructions(recipe_ld.get("recipeInstructions")):
        clean_text = strip_html(raw_text)
        if not clean_text:
            continue
        steps.append(
            {
                "index": len(steps),
                "text": clean_text,
                "images": step_imgs,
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
        "language": _detect_language(recipe_ld, raw_html, url),
        "source": host,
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


_MNTL_CARD_RE = re.compile(
    r'<a\b([^>]*\bmntl-document-card\b[^>]*)>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_MNTL_TITLE_RE = re.compile(
    r'class=["\'][^"\']*card__title-text[^"\']*["\'][^>]*>(.*?)</span>',
    re.IGNORECASE | re.DOTALL,
)
_MNTL_IMG_RE = re.compile(
    r'(?:data-src|src)=["\'](https://[^"\']+)["\']',
    re.IGNORECASE,
)


def parse_mntl_search_html(
    raw_html: str, source_host: str, limit: int = 8
) -> list[dict[str, Any]]:
    """Parse search result cards from Serious Eats / Allrecipes (Dotdash Meredith)."""
    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for match in _MNTL_CARD_RE.finditer(raw_html):
        attrs, body = match.group(1), match.group(2)
        href_m = re.search(r'href=["\'](https://[^"\']+)["\']', attrs, re.IGNORECASE)
        if not href_m:
            continue
        url = href_m.group(1).strip()
        if any(s in url for s in ("/best-", "-review-", "/equipment")) or url in seen_urls:
            continue
        seen_urls.add(url)

        title_m = _MNTL_TITLE_RE.search(body)
        title = strip_html(title_m.group(1)) if title_m else ""
        if not title:
            continue

        img_m = _MNTL_IMG_RE.search(body)
        image = img_m.group(1).strip() if img_m else ""
        slug = url.rstrip("/").rsplit("/", 1)[-1] or "recipe"

        results.append(
            {
                "id": slug,
                "url": url,
                "title": title,
                "image": image,
                "category": source_host,
                "source": source_host,
            }
        )
        if len(results) >= limit:
            break

    return results


async def _async_search_mntl(
    session: aiohttp.ClientSession, base_url: str, source_host: str, query: str, limit: int = 8
) -> list[dict[str, Any]]:
    url = f"{base_url}/search?q={quote_plus(query.strip())}"
    headers = {
        **DEFAULT_HEADERS,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    async with session.get(
        url, headers=headers, timeout=aiohttp.ClientTimeout(total=12)
    ) as resp:
        resp.raise_for_status()
        raw_html = await resp.text()
    return parse_mntl_search_html(raw_html, source_host, limit=limit)


async def async_search_seriouseats(
    session: aiohttp.ClientSession, query: str, limit: int = 8
) -> list[dict[str, Any]]:
    """Search seriouseats.com for recipes."""
    return await _async_search_mntl(
        session, "https://www.seriouseats.com", "seriouseats.com", query, limit=limit
    )


async def async_search_allrecipes(
    session: aiohttp.ClientSession, query: str, limit: int = 8
) -> list[dict[str, Any]]:
    """Search allrecipes.com for recipes."""
    return await _async_search_mntl(
        session, "https://www.allrecipes.com", "allrecipes.com", query, limit=limit
    )


_ARTICLE_RE = re.compile(r"<article\b([^>]*)>(.*?)</article>", re.IGNORECASE | re.DOTALL)
_BRICKS_LI_RE = re.compile(
    r'<li\b[^>]*class=["\'][^"\']*bricks-layout-item[^"\']*["\'][^>]*>(.*?)</li>',
    re.IGNORECASE | re.DOTALL,
)
_HEADING_RE = re.compile(r"<h[1-4]\b[^>]*>(.*?)</h[1-4]>", re.IGNORECASE | re.DOTALL)
_LAZY_IMG_RE = re.compile(
    r'(?:data-lazy-src|data-src|src)=["\'](https://[^"\']+\.(?:jpg|jpeg|png|webp)[^"\']*)["\']',
    re.IGNORECASE,
)


def parse_domacica_search_html(
    raw_html: str, limit: int = 8
) -> list[dict[str, Any]]:
    """Parse search result cards from domacica.com.hr."""
    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for match in _ARTICLE_RE.finditer(raw_html):
        attrs, body = match.group(1), match.group(2)
        if any(
            cat in attrs.lower()
            for cat in (
                "category-putovanja",
                "category-lifestyle",
                "category-vijesti",
                "category-recenzije",
                "category-darivanje",
                "category-o-meni",
            )
        ):
            continue
        href_m = re.search(
            r'href=["\'](https://domacica\.com\.hr/[^"\']+)["\']', body, re.IGNORECASE
        )
        if not href_m:
            continue
        url = href_m.group(1).strip()
        if any(skip in url for skip in ("/feed/", "/category/", "/tag/")) or url in seen_urls:
            continue
        seen_urls.add(url)

        title_m = _HEADING_RE.search(body)
        title = strip_html(title_m.group(1)) if title_m else ""
        if not title:
            continue

        img_m = _LAZY_IMG_RE.search(body)
        image = img_m.group(1).strip() if img_m else ""
        slug = url.rstrip("/").rsplit("/", 1)[-1] or "recipe"

        results.append(
            {
                "id": slug,
                "url": url,
                "title": title,
                "image": image,
                "category": "domacica.com.hr",
                "source": "domacica.com.hr",
            }
        )
        if len(results) >= limit:
            break

    return results


def parse_pequerecetas_search_html(
    raw_html: str, limit: int = 8
) -> list[dict[str, Any]]:
    """Parse search result cards from pequerecetas.com."""
    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for match in _BRICKS_LI_RE.finditer(raw_html):
        body = match.group(1)
        href_m = re.search(
            r'href=["\'](https://www\.pequerecetas\.com/receta/[^"\']+)["\']',
            body,
            re.IGNORECASE,
        )
        if not href_m:
            continue
        url = href_m.group(1).strip()
        if any(s in url for s in ("/best-", "-review-", "/equipment")) or url in seen_urls:
            continue
        seen_urls.add(url)

        title_m = _HEADING_RE.search(body)
        title = strip_html(title_m.group(1)) if title_m else ""
        if not title:
            alt_m = re.search(r'alt=["\']([^"\']+)["\']', body, re.IGNORECASE)
            title = html.unescape(alt_m.group(1)).strip() if alt_m else ""
        if not title:
            continue

        img_m = _LAZY_IMG_RE.search(body)
        image = img_m.group(1).strip() if img_m else ""
        slug = url.rstrip("/").rsplit("/", 1)[-1] or "recipe"

        results.append(
            {
                "id": slug,
                "url": url,
                "title": title,
                "image": image,
                "category": "pequerecetas.com",
                "source": "pequerecetas.com",
            }
        )
        if len(results) >= limit:
            break

    return results


async def async_search_domacica(
    session: aiohttp.ClientSession, query: str, limit: int = 8
) -> list[dict[str, Any]]:
    """Search domacica.com.hr for recipes."""
    url = f"https://domacica.com.hr/?s={quote_plus(query.strip())}"
    async with session.get(
        url, headers=DEFAULT_HEADERS, timeout=aiohttp.ClientTimeout(total=12)
    ) as resp:
        resp.raise_for_status()
        raw_html = await resp.text()
    return parse_domacica_search_html(raw_html, limit=limit)


async def async_search_pequerecetas(
    session: aiohttp.ClientSession, query: str, limit: int = 8
) -> list[dict[str, Any]]:
    """Search pequerecetas.com for recipes."""
    url = f"https://www.pequerecetas.com/?s={quote_plus(query.strip())}"
    async with session.get(
        url, headers=DEFAULT_HEADERS, timeout=aiohttp.ClientTimeout(total=12)
    ) as resp:
        resp.raise_for_status()
        raw_html = await resp.text()
    return parse_pequerecetas_search_html(raw_html, limit=limit)


async def async_search_multi(
    session: aiohttp.ClientSession,
    query: str,
    sources: list[str] | None = None,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Search across all enabled recipe sources concurrently and interleave results."""
    valid = ("okusno", "domacica", "pequerecetas", "seriouseats", "allrecipes")
    enabled = [s for s in (sources or ["okusno"]) if s in valid]
    if not enabled:
        enabled = ["okusno"]

    per_source_limit = limit if len(enabled) == 1 else max(6, limit // len(enabled) + 2)
    tasks = []
    for src in enabled:
        if src == "okusno":
            tasks.append(async_search_recipes(session, query, limit=per_source_limit))
        elif src == "domacica":
            tasks.append(async_search_domacica(session, query, limit=per_source_limit))
        elif src == "pequerecetas":
            tasks.append(async_search_pequerecetas(session, query, limit=per_source_limit))
        elif src == "seriouseats":
            tasks.append(async_search_seriouseats(session, query, limit=per_source_limit))
        elif src == "allrecipes":
            tasks.append(async_search_allrecipes(session, query, limit=per_source_limit))

    batches = await asyncio.gather(*tasks, return_exceptions=True)
    lists: list[list[dict[str, Any]]] = [
        b for b in batches if isinstance(b, list) and b
    ]

    combined: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    idx = 0
    while len(combined) < limit and any(idx < len(lst) for lst in lists):
        for lst in lists:
            if idx < len(lst):
                item = lst[idx]
                if item["url"] not in seen_urls:
                    seen_urls.add(item["url"])
                    combined.append(item)
                    if len(combined) >= limit:
                        break
        idx += 1

    return combined


async def async_fetch_recipe(
    session: aiohttp.ClientSession, url_or_id: str
) -> dict[str, Any]:
    """Fetch and parse a full recipe from okusno.je or TheCocktailDB."""
    if url_or_id.startswith("cocktaildb://"):
        drink_id = url_or_id.split("://", 1)[1].strip("/")
        api_url = f"{COCKTAILDB_BASE}/lookup.php?i={quote_plus(drink_id)}"
        async with session.get(
            api_url, headers=DEFAULT_HEADERS, timeout=aiohttp.ClientTimeout(total=10)
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()
        drinks = data.get("drinks") or []
        if not drinks:
            raise ValueError(f"Koktajl '{drink_id}' ni bil najden.")
        return _parse_cocktaildb_drink(drinks[0])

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


_SL_TO_EN_COCKTAIL_ING: dict[str, str] = {
    "limeta": "Lime",
    "limona": "Lemon",
    "meta": "Mint",
    "tekila": "Tequila",
    "viski": "Whiskey",
    "burbon": "Bourbon",
    "tonik": "Tonic water",
    "pomarančni sok": "Orange juice",
    "ananasov sok": "Pineapple juice",
    "brusnični sok": "Cranberry juice",
    "kava": "Coffee",
    "sladkor": "Sugar",
    "vermut": "Sweet Vermouth",
    "smetana": "Heavy cream",
    "kokos": "Coconut milk",
    "ingver": "Ginger",
    "bezeg": "Elderflower cordial",
}


def _translate_cocktail_ingredient(name: str) -> str:
    """Translate common Slovenian cocktail ingredient names to English for TheCocktailDB."""
    key = name.strip().lower()
    return _SL_TO_EN_COCKTAIL_ING.get(key, name.strip())


def _parse_cocktaildb_drink(drink: dict[str, Any]) -> dict[str, Any]:
    """Convert a TheCocktailDB drink dict into our unified recipe schema."""
    drink_id = str(drink.get("idDrink") or "")
    ingredients: list[str] = []
    for i in range(1, 16):
        ing = (drink.get(f"strIngredient{i}") or "").strip()
        if not ing:
            continue
        meas = (drink.get(f"strMeasure{i}") or "").strip()
        ingredients.append(f"{meas} {ing}".strip() if meas else ing)

    raw_instr = str(drink.get("strInstructions") or "").strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw_instr) if s.strip()]
    if not sentences and raw_instr:
        sentences = [raw_instr]

    steps = [
        {
            "index": idx,
            "text": sent,
            "images": [],
            "timers": extract_timers_from_step(sent),
        }
        for idx, sent in enumerate(sentences)
    ]

    alc_raw = (drink.get("strAlcoholic") or "").strip().lower()
    if alc_raw == "alcoholic":
        alc_label = "Alkoholni"
    elif alc_raw == "non alcoholic":
        alc_label = "Brezalkoholni"
    elif alc_raw == "optional alcohol":
        alc_label = "Opcijsko alkoholni"
    else:
        alc_label = "Koktajli"

    glass = (drink.get("strGlass") or "").strip()
    desc_parts = [alc_label] if alc_label != "Koktajli" else []
    if glass:
        desc_parts.append(f"Kozarec: {glass}")

    return {
        "id": f"cocktaildb_{drink_id}",
        "url": f"cocktaildb://{drink_id}",
        "title": str(drink.get("strDrink") or "Koktajl"),
        "description": " · ".join(desc_parts),
        "image": str(drink.get("strDrinkThumb") or ""),
        "category": alc_label,
        "servings": "1",
        "prep_minutes": 5,
        "cook_minutes": None,
        "total_minutes": 5,
        "ingredients": ingredients,
        "steps": steps,
        "language": "en",
        "source": "thecocktaildb.com",
    }


def _cocktaildb_summary(drink: dict[str, Any], default_cat: str = "Koktajli") -> dict[str, Any]:
    """Convert a TheCocktailDB drink item into a search result card."""
    did = str(drink.get("idDrink") or "")
    alc_raw = (drink.get("strAlcoholic") or "").strip().lower()
    if alc_raw == "alcoholic":
        cat = "Alkoholni"
    elif alc_raw == "non alcoholic":
        cat = "Brezalkoholni"
    else:
        cat = default_cat
    return {
        "id": f"cocktaildb_{did}",
        "url": f"cocktaildb://{did}",
        "title": str(drink.get("strDrink") or "Koktajl"),
        "image": str(drink.get("strDrinkThumb") or ""),
        "category": cat,
        "source": "thecocktaildb.com",
    }


async def async_search_cocktails(
    session: aiohttp.ClientSession, query: str, limit: int = 12
) -> list[dict[str, Any]]:
    """Search cocktails exclusively on TheCocktailDB (by name, then by ingredient)."""
    q = query.strip()
    if not q:
        return []

    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    # 1. Search by cocktail name
    name_url = f"{COCKTAILDB_BASE}/search.php?s={quote_plus(q)}"
    async with session.get(
        name_url, headers=DEFAULT_HEADERS, timeout=aiohttp.ClientTimeout(total=10)
    ) as resp:
        resp.raise_for_status()
        data = await resp.json()
        for drink in data.get("drinks") or []:
            item = _cocktaildb_summary(drink)
            if item["id"] != "cocktaildb_" and item["url"] not in seen_urls:
                seen_urls.add(item["url"])
                results.append(item)

    # 2. Fallback: search by ingredient (e.g. "gin", "rum", "limeta")
    if not results:
        ing_q = _translate_cocktail_ingredient(q)
        ing_url = f"{COCKTAILDB_BASE}/filter.php?i={quote_plus(ing_q)}"
        async with session.get(
            ing_url, headers=DEFAULT_HEADERS, timeout=aiohttp.ClientTimeout(total=10)
        ) as resp:
            if resp.status == 200:
                data = await resp.json()
                for drink in data.get("drinks") or []:
                    item = _cocktaildb_summary(drink)
                    if item["id"] != "cocktaildb_" and item["url"] not in seen_urls:
                        seen_urls.add(item["url"])
                        results.append(item)

    return results[:limit]


async def async_search_by_ingredients(
    session: aiohttp.ClientSession,
    ingredients: list[str],
    mode: str = "food",
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Search recipes or cocktails matching available ingredients."""
    cleaned = [i.strip() for i in ingredients if i and i.strip()]
    if not cleaned:
        return []

    if mode == "cocktail":
        counts: dict[str, int] = {}
        by_url: dict[str, dict[str, Any]] = {}
        for ing in cleaned[:4]:
            en_ing = _translate_cocktail_ingredient(ing)
            ing_url = f"{COCKTAILDB_BASE}/filter.php?i={quote_plus(en_ing)}"
            async with session.get(
                ing_url, headers=DEFAULT_HEADERS, timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status != 200:
                    continue
                data = await resp.json()
                for drink in data.get("drinks") or []:
                    item = _cocktaildb_summary(drink)
                    url = item["url"]
                    if item["id"] == "cocktaildb_":
                        continue
                    counts[url] = counts.get(url, 0) + 1
                    by_url.setdefault(url, item)
        ranked = sorted(by_url.values(), key=lambda it: -counts.get(it["url"], 0))
        total_q = len(cleaned[:4])
        for item in ranked:
            item["match_count"] = counts.get(item["url"], 0)
            item["total_queried"] = total_q
        return ranked[:limit]

    results = await async_search_recipes(session, " ".join(cleaned), limit=limit)
    seen = {r["url"] for r in results}

    if len(results) < 3 and len(cleaned) >= 2:
        for sub_query in (" ".join(cleaned[:2]), cleaned[0]):
            extra = await async_search_recipes(session, sub_query, limit=limit)
            for item in extra:
                if item["url"] not in seen:
                    seen.add(item["url"])
                    results.append(item)
            if len(results) >= limit:
                break

    return results[:limit]

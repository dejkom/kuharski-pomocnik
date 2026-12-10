"""Async client and parser for okusno.je recipes."""

from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import quote_plus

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

"""Unit and live-integration tests for okusno.je parser and timer extraction."""

import asyncio
import importlib.util
from pathlib import Path
import sys
from urllib.parse import quote_plus
import urllib.request

try:
    import aiohttp
except ImportError:
    import types
    aiohttp = None  # type: ignore[assignment]
    sys.modules["aiohttp"] = types.SimpleNamespace(ClientSession=object, ClientTimeout=object)  # type: ignore[assignment]

OKUSNO_PATH = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "kuharski_pomocnik"
    / "okusno.py"
)
spec = importlib.util.spec_from_file_location("okusno", OKUSNO_PATH)
assert spec and spec.loader
okusno = importlib.util.module_from_spec(spec)
sys.modules["okusno"] = okusno
spec.loader.exec_module(okusno)


def test_parse_iso_duration() -> None:
    assert okusno.parse_iso_duration("PT10M") == 10
    assert okusno.parse_iso_duration("PT1H25M") == 85
    assert okusno.parse_iso_duration("PT45S") == 1
    assert okusno.parse_iso_duration(None) is None


def test_extract_timers() -> None:
    t1 = okusno.extract_timers_from_step("5 minut mešaj testo na nizki temperaturi.")
    assert len(t1) == 1
    assert t1[0]["seconds"] == 300
    assert t1[0]["display"] == "5 min"

    t2 = okusno.extract_timers_from_step("Kuhamo pol ure, nato pečemo še 10 do 15 minut.")
    assert [t["seconds"] for t in t2] == [1800, 900]

    t3 = okusno.extract_timers_from_step("Počiva četrt ure in nato še 30 sekund mešamo.")
    assert [t["seconds"] for t in t3] == [900, 30]

    t4 = okusno.extract_timers_from_step("Vzhaja naj eno uro na toplem.")
    assert len(t4) == 1
    assert t4[0]["seconds"] == 3600

    t5 = okusno.extract_timers_from_step("Dobiti moramo maso, ki jo pustimo počivati 15-20 minut.")
    assert len(t5) == 1
    assert t5[0]["label"] == "Pustimo počivati 15-20 minut"


def test_parse_cocktaildb_drink() -> None:
    sample = {
        "idDrink": "11000",
        "strDrink": "Mojito",
        "strAlcoholic": "Alcoholic",
        "strGlass": "Highball glass",
        "strDrinkThumb": "https://example.com/mojito.jpg",
        "strIngredient1": "Light rum",
        "strMeasure1": "2-3 oz",
        "strIngredient2": "Lime",
        "strMeasure2": "Juice of 1",
        "strInstructions": "Muddle mint leaves with sugar and lime juice. Top with soda water.",
    }
    parsed = okusno._parse_cocktaildb_drink(sample)
    assert parsed["id"] == "cocktaildb_11000"
    assert parsed["url"] == "cocktaildb://11000"
    assert parsed["title"] == "Mojito"
    assert parsed["category"] == "Alkoholni"
    assert "Highball glass" in parsed["description"]
    assert len(parsed["ingredients"]) == 2
    assert len(parsed["steps"]) == 2
    assert okusno._translate_cocktail_ingredient("limeta") == "Lime"


def test_universal_recipe_and_step_images() -> None:
    html = """
    <html lang="en-US">
    <head>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": ["Recipe"],
        "name": "Serious Eats Pancakes",
        "image": ["https://example.com/main.jpg"],
        "recipeIngredient": ["200 g flour", "2 eggs"],
        "recipeInstructions": [
          {
            "@type": "HowToSection",
            "name": "Batter",
            "itemListElement": [
              {
                "@type": "HowToStep",
                "text": "Whisk dry ingredients for 2 min.",
                "image": {"@type": "ImageObject", "url": "https://example.com/step1.jpg"}
              }
            ]
          }
        ]
      }
      </script>
    </head>
    <body></body>
    </html>
    """
    parsed = okusno.parse_recipe_html(html, "https://www.seriouseats.com/pancakes-recipe")
    assert parsed["title"] == "Serious Eats Pancakes"
    assert parsed["language"] == "en"
    assert parsed["source"] == "seriouseats.com"
    assert len(parsed["steps"]) == 1
    assert parsed["steps"][0]["images"] == ["https://example.com/step1.jpg"]
    assert parsed["steps"][0]["timers"][0]["seconds"] == 120


def test_parse_mntl_search_html() -> None:
    sample_html = """
    <a class="comp mntl-card-list-card--extendable mntl-document-card mntl-card card"
       href="https://www.seriouseats.com/chocolate-pancakes-recipe">
      <div class="card__top"><img data-src="https://www.seriouseats.com/img1.jpg" /></div>
      <div class="card__content"><span class="card__title-text">Chocolate Pancakes</span></div>
    </a>
    """
    res = okusno.parse_mntl_search_html(sample_html, "seriouseats.com")
    assert len(res) == 1
    assert res[0]["title"] == "Chocolate Pancakes"
    assert res[0]["source"] == "seriouseats.com"
    assert res[0]["image"] == "https://www.seriouseats.com/img1.jpg"


def test_parse_domacica_and_pequerecetas() -> None:
    dom_html = """
    <article><a href="https://domacica.com.hr/zapecene-palacinke-s-orasima/">
      <img data-lazy-src="https://domacica.com.hr/wp-content/uploads/2024/03/p.jpg" />
      <h2>Zapečene palačinke s orasima</h2>
    </a></article>
    """
    dom = okusno.parse_domacica_search_html(dom_html)
    assert len(dom) == 1
    assert dom[0]["title"] == "Zapečene palačinke s orasima"
    assert dom[0]["source"] == "domacica.com.hr"

    peq_html = """
    <li class="bricks-layout-item repeater-item">
      <a href="https://www.pequerecetas.com/receta/tortillas-de-trigo-caseras/">
        <img alt="Tortillas caseras" data-src="https://www.pequerecetas.com/wp-content/uploads/2025/10/t.jpg" />
      </a>
    </li>
    """
    peq = okusno.parse_pequerecetas_search_html(peq_html)
    assert len(peq) == 1
    assert peq[0]["title"] == "Tortillas caseras"
    assert peq[0]["source"] == "pequerecetas.com"


async def test_live_okusno() -> None:
    if aiohttp is not None:
        async with aiohttp.ClientSession() as session:
            results = await okusno.async_search_recipes(session, "palačinke", limit=5)
            assert len(results) > 0, "Expected at least 1 search result"
            first = results[0]
            recipe = await okusno.async_fetch_recipe(session, first["url"])
    else:
        def _fetch(url: str) -> str:
            req = urllib.request.Request(url, headers=okusno.DEFAULT_HEADERS)
            return urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "ignore")

        search_html = _fetch(f"{okusno.BASE_URL}/iskanje?q={quote_plus('palačinke')}")
        results = okusno.parse_search_html(search_html, limit=5)
        assert len(results) > 0, "Expected at least 1 search result"
        first = results[0]
        recipe_html = _fetch(first["url"])
        recipe = okusno.parse_recipe_html(recipe_html, first["url"])

    assert first["title"]
    assert first["url"].startswith("https://okusno.je/recept/")
    assert recipe["title"]
    assert len(recipe["ingredients"]) > 0
    assert all(not ing.startswith("0 ") for ing in recipe["ingredients"])
    assert len(recipe["steps"]) > 0
    assert all("<" not in s["text"] for s in recipe["steps"])
    print(
        f"Live OK: '{recipe['title']}' | {len(recipe['ingredients'])} sestavin | "
        f"{len(recipe['steps'])} korakov"
    )


def main() -> None:
    test_parse_iso_duration()
    test_extract_timers()
    test_parse_cocktaildb_drink()
    test_universal_recipe_and_step_images()
    test_parse_mntl_search_html()
    test_parse_domacica_and_pequerecetas()
    asyncio.run(test_live_okusno())
    print("All okusno.py tests passed!")


if __name__ == "__main__":
    main()

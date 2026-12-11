<h1 align="center" style="border-bottom: none">
  👨‍🍳 Kuharski pomočnik za Home Assistant
</h1>

<p align="center">
  <em>Recepti z okusno.je, koktajli s TheCocktailDB, zaloga doma, pametni časovniki in popolna sinhronizacija z Voice Assist.</em>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=dejkom&repository=kuharski-pomocnik&category=integration"><img src="https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge" alt="HACS Custom"></a>
  <a href="https://github.com/dejkom/kuharski-pomocnik"><img src="https://img.shields.io/github/stars/dejkom/kuharski-pomocnik?style=for-the-badge&label=Stars&color=yellow" alt="Stars"></a>
  <a href="https://github.com/dejkom/kuharski-pomocnik/releases"><img src="https://img.shields.io/github/v/release/dejkom/kuharski-pomocnik?style=for-the-badge&color=purple&label=Version" alt="Version"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2024.12%2B-41BDF5?style=for-the-badge&logo=home-assistant&logoColor=white" alt="Home Assistant">
</p>

Spremeni kuhinjsko tablico v pametnega kuharskega in barskega pomočnika za [Home Assistant](https://www.home-assistant.io) — v slogu *Apple HomeView / Paprika* in popolnoma povezanega z glasovnim asistentom **Assist**. Poišči recept na **[okusno.je](https://okusno.je)**, prebrskaj 600+ koktajlov na **[TheCocktailDB](https://www.thecocktaildb.com)** ali uvozi recept s kateregakoli portala, preračunaj porcije, preveri kaj imaš že doma ter kuhaj prostoročno po korakih.

**Kuharski pomočnik** združuje Home Assistant integracijo (brez zunanjih odvisnosti) in odzivno **Full-width** Lovelace kartico, ki se samodejno prilagaja tvoji temi (svetla / temna) ter deluje v živo z glasovnimi ukazi in ročnim upravljanjem na dotik.

---

## Kako deluje

- **Več virov iskanja (`okusno.je`, `domacica.com.hr`, `pequerecetas.com`, `seriouseats.com`, `allrecipes.com`) & koktajli (`TheCocktailDB`)** — v nastavitvah izberi vire iskanja za hrano (slovenski `okusno.je`, hrvaška `Domaćica`, španska `Pequerecetas` ter angleška `Serious Eats` in `Allrecipes`), v zavihku **🍹 Koktajli** pa več kot 600 koktajlov po imenu (*Negroni, Espresso Martini, Whiskey Sour*) ali sestavini (*gin, rum, limeta*).
- **Univerzalni uvoz URL-ja & slike po korakih** — v **Configure → Uvozi recept z URL-ja** lahko uvoziš recept s kateregakoli portala s podporo za `schema.org/Recipe` (npr. `seriouseats.com`, `kulinarika.net` …). Če recept vsebuje slike posameznih korakov, se prikažejo pod korakom s klikom za povečavo.
- **Zaloga doma (`📦 Zaloga`: `🍹 Moj bar` & `🧊 Moje sestavine`)** — vodi evidenco pijač in sestavin doma. Pri iskanju preklapljaj med **`Ves katalog`** in **`Iz moje zaloge`**; pri vsakem receptu se ob razpoložljivih sestavinah prikaže oznaka **`✓ Doma`**, gumb **`+ Dodaj manjkajoče na seznam`** pa na `todo` pošlje samo tisto, česar nimaš.
- **»Moja kuharica (`★`)« samo za izbrane** — brskanje po receptih ne polni kuharice; v `Moja kuharica` se shranijo samo recepti, ki jih označiš z **`★`** (ali dodaš na **Danes** pod *Zajtrk, Kosilo, Večerja, Koktajl*).
- **Preračun porcij v živo (`- / +`)** — prilagodi število oseb; vse količine sestavin se preračunajo sproti in se takšne prenesejo tudi na nakupovalni seznam.
- **Pametni slovenski časovniki & `voice-satellite-card-integration`** — samodejno zazna trajanja v korakih (npr. *5 minut*, *pol ure*, *15–20 minut*) in ponudi zagon časovnika ter ročni `+ Timer`. Če uporabljaš [Voice Satellite](https://github.com/jxlarrea/voice-satellite-card-integration), se časovniki zaženejo neposredno kot pravi Voice Satellite časovniki (`voice_satellite.start_timer`).
- **Dinamični Assist pipeline-i + samodejni AI prevod** — v nastavitvah izbereš svoje **Assist pipeline-e**; integracija sama prebere njihove jezike in TTS glasove. Gumb **`🔊 Preberi`** prebere korak neposredno prek `tts.speak` (brez overlayja) v ustreznem jeziku; če za jezik recepta nimaš govorca (ali vklopiš *Vedno prevedi*), ga `AI Task` enkrat samodejno prevede v tvoj glavni jezik (vključno z `oz → ml`).
- **Vgrajena orodja za Voice Assist (`LLM API`)** — registrira `Kuharski pomočnik (Okusno.je)` pod **AI tools** (OpenAI / Google Gemini), vedno pozna trenutno odprt recept na tablici in podpira tudi glasovno upravljanje zaloge (*»Zmanjkalo je mleka«*).
- **Screen Wake Lock** — medtem ko si v pogledu `Kuhanje`, brskalnik prepreči zaklepanje zaslona tablice.

---

## Namestitev

### Prek HACS (priporočeno)

<p align="left">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=dejkom&repository=kuharski-pomocnik&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open your Home Assistant instance and open a repository inside the Home Assistant Community Store."></a>
</p>

1. V Home Assistantu odpri **HACS → ⋮ (zgoraj desno) → Custom repositories**.
2. Dodaj repozitorij `https://github.com/dejkom/kuharski-pomocnik` in izberi kategorijo **`Integration`**.
3. Poišči **Kuharski pomočnik**, klikni **Download** in **znova zaženi Home Assistant**.

### Ročna namestitev

1. Kopiraj mapo `custom_components/kuharski_pomocnik` v svojo Home Assistant konfiguracijsko mapo:
   `<HA_CONFIG>/custom_components/kuharski_pomocnik`
2. **Znova zaženi Home Assistant**.

---

## Nastavitev

### 1. Dodajanje integracije

1. Pojdi v **Settings → Devices & services → + Add integration → Kuharski pomočnik**.
2. Opcijsko izberi:
   - **Glasovni satelit (`assist_satellite`)** — za Voice Satellite časovnike, branje korakov in glasovna obvestila.
   - **Nakupovalni seznam (`todo`)** — ciljni seznam za dodajanje manjkajočih sestavin.
   - **Assist pipeline-i** — prvi določa tvoj glavni jezik; vsi izbrani določajo podprte TTS jezike in glasove.
   - **AI Task (`ai_task`)** in stikalo **Vedno prevedi tuje recepte v glavni jezik**.

### 2. Dodajanje kartice na Dashboard

Kartica se v Home Assistant registrira samodejno.

1. Na nadzorni plošči klikni **Edit → + Add card → Kuharski pomočnik** *(po posodobitvi po potrebi osveži brskalnik s `Ctrl+F5`)*.
2. Za ročni YAML:
   ```yaml
   type: custom:kuharski-pomocnik-card
   entity: sensor.kuharski_pomocnik
   ```
   *(Namig za kuhinjsko tablico: za celozaslonski pogled nastavi **View type** na **Panel (1 card)**.)*

---

## Glasovno upravljanje (Voice Assist)

1. Pojdi v **Settings → Devices & services → OpenAI** (ali **Google Generative AI**) → **Configure** na svojem slovenskem pogovornem agentu.
2. Pod **AI tools** obkljukaj **`Kuharski pomočnik (Okusno.je)`** in shrani.

| Primer ukaza | Kaj naredi |
|---|---|
| *»Poišči recepte za palačinke«* | Poišče na `okusno.je`, preklopi tablico na **Recepti** in prikaže slike zadetkov. |
| *»Rabim idejo za kuhanje«* | Asistent vpraša za sestavine iz hladilnika, nato poišče in prikaže predloge s slikami. |
| *»Poišči koktajl negroni«* | Poišče recept za koktajl na `TheCocktailDB` in prikaže sliko ter podrobnosti. |
| *»Kateri koktajl lahko zmešam iz mojega bara?«* | Prebere tvoj **Moj bar** in poišče ujemajoče koktajle. |
| *»Zmanjkalo je mleka«* | Odstrani mleko iz zaloge in te vpraša, ali naj ga doda na nakupovalni seznam. |
| *»Začniva kuhati golaž«* | Naloži recept, odpre pogled **Kuhanje** na tablici in prebere 1. korak. |
| *»Naslednji korak«* / *»Prejšnji korak«* | Premakne recept na korak naprej/nazaj in ga prebere; če vsebuje čas, vpraša za zagon časovnika. |
| *»Ja, zaženi časovnik«* | Zažene predlagani časovnik trenutnega koraka na satelitu. |
| *»Dodaj sestavine na nakupovalni seznam«* | Doda neodkljukane sestavine v izbrani `todo` seznam. |

---

## Storitve (Actions) in dogodki (Events)

### Storitve

| Storitev | Opis |
|---|---|
| `kuharski_pomocnik.search_recipes` | Poišče recepte na `okusno.je` po ključni besedi. |
| `kuharski_pomocnik.search_cocktails` | Poišče koktajle na `TheCocktailDB` po imenu ali sestavini. |
| `kuharski_pomocnik.search_by_ingredients` | Poišče recepte ali koktajle glede na podane sestavine. |
| `kuharski_pomocnik.import_url` | Uvozi recept s poljubnega `schema.org/Recipe` URL-ja. |
| `kuharski_pomocnik.start_recipe` | Naloži recept (po `query` ali `url`) in ga nastavi kot aktivnega. |
| `kuharski_pomocnik.next_step` | Premakne aktivni recept na naslednji korak. |
| `kuharski_pomocnik.previous_step` | Premakne aktivni recept na prejšnji korak. |
| `kuharski_pomocnik.current_step` | Vrne besedilo trenutnega koraka in predlagane časovnike. |
| `kuharski_pomocnik.start_timer` | Zažene časovnik (če trajanje ni podano, uporabi predlog trenutnega koraka). |
| `kuharski_pomocnik.add_ingredients_to_todo` | Doda neodkljukane sestavine na `todo` seznam. |

### Dogodki

- `kuharski_pomocnik_search` — sproži se ob iskanju receptov (`query`, `count`).
- `kuharski_pomocnik_timer_finished` — sproži se ob izteku notranjega časovnika (`timer_id`, `label`, `duration_sec`, `recipe_title`).

---

<p align="center">
  <sub>Recepti se pridobivajo s portalov <a href="https://okusno.je">okusno.je</a> in <a href="https://www.thecocktaildb.com">TheCocktailDB</a> za osebno domačo uporabo.</sub>
</p>

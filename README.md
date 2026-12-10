<h1 align="center" style="border-bottom: none">
  👨‍🍳 Kuharski pomočnik za Home Assistant
</h1>

<p align="center">
  <em>Recepti z okusno.je, vodenje po korakih, pametni časovniki in popolna sinhronizacija z Voice Assist.</em>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=dejkom&repository=kuharski-pomocnik&category=integration"><img src="https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge" alt="HACS Custom"></a>
  <a href="https://github.com/dejkom/kuharski-pomocnik"><img src="https://img.shields.io/github/stars/dejkom/kuharski-pomocnik?style=for-the-badge&label=Stars&color=yellow" alt="Stars"></a>
  <a href="https://github.com/dejkom/kuharski-pomocnik/releases"><img src="https://img.shields.io/github/v/release/dejkom/kuharski-pomocnik?style=for-the-badge&color=purple&label=Version" alt="Version"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2024.12%2B-41BDF5?style=for-the-badge&logo=home-assistant&logoColor=white" alt="Home Assistant">
</p>

Spremeni kuhinjsko tablico v pametnega kuharskega pomočnika za [Home Assistant](https://www.home-assistant.io) — v slogu *Apple HomeView / Paprika* in popolnoma povezanega z glasovnim asistentom **Assist**. Poišči recept na **[okusno.je](https://okusno.je)**, preračunaj porcije, pošlji sestavine na nakupovalni seznam in kuhaj prostoročno po korakih, medtem ko ti asistent samodejno predlaga in zažene kuharske časovnike.

**Kuharski pomočnik** združuje Home Assistant integracijo (brez zunanjih odvisnosti) in odzivno Lovelace kartico, ki se samodejno prilagaja tvoji temi (svetla / temna) ter deluje v živo z glasovnimi ukazi in ročnim upravljanjem na dotik.

---

## Kako deluje

- **Iskanje in uvoz z `okusno.je`** — poišče recepte po ključni besedi ali jih uvozi neposredno prek URL-ja (slika, opis, čas priprave in kuhanja, porcije, sestavine, koraki).
- **Kartica v slogu Apple HomeView / Paprika** — odzivna **Full-width** kartica s tremi pogledi: **Danes** (izbrani obroki *Zajtrk*, *Kosilo*, *Večerja* in *Pripeti* priljubljeni), **Recepti** (mreža zadetkov s slikami ter lokalna *Moja kuharica*) in **Kuhanje**.
- **Preračun porcij v živo (`- / +`)** — z enim klikom prilagodi število oseb; vse količine sestavin se preračunajo sproti (vključno z razponi in decimalkami) ter se takšne prenesejo tudi na nakupovalni seznam.
- **Pametni slovenski časovniki** — v besedilu vsakega koraka samodejno zazna trajanja (npr. *5 minut*, *pol ure*, *15–20 minut*, *eno uro*) in ponudi gumb za takojšen zagon časovnika ter ročni `+ Timer`.
- **Integracija z `voice-satellite-card-integration`** — če uporabljaš [Voice Satellite](https://github.com/jxlarrea/voice-satellite-card-integration), se časovniki zaženejo neposredno kot pravi Voice Satellite časovniki (`voice_satellite.start_timer`) z odštevalnim pillom in originalnim zvokom; sicer integracija uporabi vgrajen časovnik z glasovnim obvestilom.
- **Vgrajena orodja za Voice Assist (`LLM API`)** — registrira `Kuharski pomočnik (Okusno.je)` pod **AI tools** (OpenAI / Google Gemini). Asistent v živo ve, kateri recept je trenutno odprt na tablici (tudi če ga ročno zamenjaš), bere korake in te ob korakih s časom sam vpraša, ali naj zažene časovnik.
- **Neposredno branje (`🔊 Preberi`) brez overlayja** — klik na `🔊 Preberi` prebere trenutni korak prek `tts.speak` neposredno na zvočnik satelita, brez odpiranja glasovnega overlay okna.
- **Izvoz na nakupovalni seznam (`todo`)** — neodkljukane sestavine z enim klikom ali glasovnim ukazom doda na izbrani Home Assistant `todo` seznam.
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
   - **Nakupovalni seznam (`todo`)** — ciljni seznam za dodajanje sestavin.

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
| *»Poišči koktajl mojito«* | Poišče recept za koktajl (`okusno.je` / `TheCocktailDB`) in prikaže slike. |
| *»Začniva kuhati golaž«* | Naloži recept, odpre pogled **Kuhanje** na tablici in prebere 1. korak. |
| *»Naslednji korak«* / *»Prejšnji korak«* | Premakne recept na korak naprej/nazaj in ga prebere; če vsebuje čas, vpraša za zagon časovnika. |
| *»Ja, zaženi časovnik«* | Zažene predlagani časovnik trenutnega koraka na satelitu. |
| *»Katere sestavine rabim?«* | Prebere sestavine trenutno izbranega recepta. |
| *»Dodaj sestavine na nakupovalni seznam«* | Doda neodkljukane sestavine v izbrani `todo` seznam. |

---

## Storitve (Actions) in dogodki (Events)

### Storitve

| Storitev | Opis |
|---|---|
| `kuharski_pomocnik.search_recipes` | Poišče recepte na `okusno.je` po ključni besedi. |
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
  <sub>Recepti se pridobivajo neposredno s portala <a href="https://okusno.je">okusno.je</a> za osebno domačo uporabo.</sub>
</p>

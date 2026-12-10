# Kuharski pomočnik (`okusno.je`) za Home Assistant

**Kuharski pomočnik** je Home Assistant integracija in prilagojena Lovelace kartica (v slogu *Apple HomeView / Paprika*), zasnovana za kuhinjske tablice in prostoročno glasovno kuhanje prek **Home Assistant Voice Assist**.

Recepte išče in uvaža neposredno s portala **[okusno.je](https://okusno.je)**, jih shrani v tvojo osebno kuharico, v korakih samodejno zazna kuharske časovnike ter v živo sinhronizira zaslon z glasovnim asistentom.

---

## Glavne funkcije

* **Iskanje in uvoz z `okusno.je`**: iskanje po ključni besedi ali uvoz prek URL-ja (slika, čas priprave in kuhanja, porcije, sestavine, koraki).
* **Odzivna kartica v slogu Apple HomeView / Paprika**:
  * Samodejno sledi tvoji Home Assistant temi (svetla / temna) in podpira **Full-width** postavitev.
  * **Danes**: pregled izbranih obrokov (*Zajtrk*, *Kosilo*, *Večerja*) in *Pripetih* priljubljenih receptov.
  * **Recepti**: mrežni prikaz rezultatov s slikami ter lokalna *Moja kuharica*.
  * **Kuhanje**: preračun porcij (`- / +` osebe), prečrtavanje sestavin, izvoz na nakupovalni seznam (`todo`), velik in berljiv prikaz koraka ter **Screen Wake Lock**, da zaslon med kuhanjem ne zaspi.
* **Pametni kuharski časovniki**:
  * Samodejno zaznavanje slovenskih časov v besedilu koraka (npr. *5 minut*, *pol ure*, *15–20 minut*, *eno uro*) in gumb za ročni časovnik (`+ Timer`).
  * Če uporabljaš [voice-satellite-card-integration](https://github.com/jxlarrea/voice-satellite-card-integration), se časovniki zaženejo neposredno kot pravi **Voice Satellite** časovniki (`voice_satellite.start_timer`); sicer integracija uporabi vgrajen časovnik z obvestilom.
* **Glasovno vodenje (Native LLM API)**:
  * Integracija registrira `Kuharski pomočnik (Okusno.je)` pod **AI tools** (OpenAI / Google Gemini), zato lahko z glasom iščeš recepte, greš na naslednji/prejšnji korak, sprašuješ po sestavinah in potrjuješ zagon časovnika.
  * Gumb **`🔊 Preberi`** na kartici prebere trenutni korak neposredno prek `tts.speak` na zvočnik satelita brez prikazovanja glasovnega overlayja.

---

## Namestitev

### Prek HACS (priporočeno)
1. V Home Assistantu odpri **HACS** → **⋮ (zgornji desni kot) → Custom repositories**.
2. Dodaj repozitorij:
   ```text
   https://github.com/dejkom/kuharski-pomocnik
   ```
   * **Category:** `Integration`
3. Poišči **Kuharski pomočnik**, klikni **Download** in **znova zaženi Home Assistant**.

### Ročna namestitev
1. Kopiraj mapo `custom_components/kuharski_pomocnik` v svojo Home Assistant konfiguracijsko mapo:
   `<HA_CONFIG>/custom_components/kuharski_pomocnik`
2. **Znova zaženi Home Assistant**.

---

## Nastavitev in uporaba

### 1. Dodajanje integracije
1. Pojdi v **Settings → Devices & services → + Add integration → Kuharski pomočnik**.
2. Opcijsko izberi:
   * **Glasovni satelit za obvestila (`assist_satellite`)** — za Voice Satellite časovnike, branje korakov in glasovna obvestila.
   * **Nakupovalni seznam (`todo`)** — kamor se dodajo neodkljukane sestavine.

### 2. Dodajanje kartice na Dashboard
Kartica se v Home Assistant registrira samodejno.
* Na nadzorni plošči klikni **Edit → + Add card → Kuharski pomočnik** (po posodobitvi po potrebi osveži brskalnik s `Ctrl+F5`).
* Za ročni YAML:
  ```yaml
  type: custom:kuharski-pomocnik-card
  entity: sensor.kuharski_pomocnik
  ```
* *Namig za tablico:* za celozaslonski kuhinjski pogled nastavi tip pogleda (*View type*) na **Panel (1 card)**.

### 3. Vklop glasovnega upravljanja (Voice Assist)
1. Pojdi v **Settings → Devices & services → OpenAI** (ali **Google Generative AI**) → **Configure** na svojem slovenskem pogovornem agentu.
2. Pod **AI tools** obkljukaj **`Kuharski pomočnik (Okusno.je)`** in shrani.

Primeri glasovnih ukazov:
* *»Poišči recepte za palačinke«* *(na tablici se prikažejo zadetki s slikami)*
* *»Začniva kuhati golaž«*
* *»Naslednji korak«* / *»Prejšnji korak«* / *»Ponovi korak«*
* *»Katere sestavine rabim?«* / *»Dodaj sestavine na nakupovalni seznam«*
* *»Ja, zaženi časovnik«* *(ko te asistent vpraša ob koraku s časom)*

---

## Storitve (Actions) in dogodki

* **Storitve:** `kuharski_pomocnik.search_recipes`, `kuharski_pomocnik.start_recipe`, `kuharski_pomocnik.next_step`, `kuharski_pomocnik.previous_step`, `kuharski_pomocnik.current_step`, `kuharski_pomocnik.start_timer`, `kuharski_pomocnik.add_ingredients_to_todo`.
* **Dogodki:** `kuharski_pomocnik_search` (ob glasovnem iskanju) in `kuharski_pomocnik_timer_finished` (ob izteku notranjega časovnika).

---

*Recepti se pridobivajo neposredno s portala `okusno.je` za osebno domačo uporabo.*

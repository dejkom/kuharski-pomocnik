# Kuharski pomočnik (`okusno.je`) za Home Assistant

Integracija za Home Assistant in kartica v slogu Apple HomeView / Paprika, ki išče recepte na **okusno.je**, vodi uporabnika po korakih, samodejno zazna kuharske časovnike in podpira glasovno upravljanje prek **Alexa SL** (`Assist`).

## Namestitev (prek Samba share)

1. Kopiraj mapo `custom_components/kuharski_pomocnik` na svoj Home Assistant prek Sambe v:
   `\\192.168.0.30\config\custom_components\kuharski_pomocnik`
2. **Znova zaženi Home Assistant** (*Settings → System → Restart*).
3. Pojdi v **Settings → Devices & services → + Add integration** in poišči **Kuharski pomočnik**.
   * Opcijsko izberi svoj glasovni satelit (`assist_satellite.fullymipad6`) za glasovna obvestila ob izteku časovnika ter svoj nakupovalni seznam (`todo`).
4. Na nadzorni plošči (Dashboard) dodaj kartico: **+ Add card → Kuharski pomočnik** (ali ročno v YAML):
   ```yaml
   type: custom:kuharski-pomocnik-card
   entity: sensor.kuharski_pomocnik
   ```

## Glasovno upravljanje (Voice Assist)

Integracija registrira storitve, ki jih lahko izpostaviš ali povežeš z glasovnimi ukazi:
* `kuharski_pomocnik.search_recipes`
* `kuharski_pomocnik.start_recipe`
* `kuharski_pomocnik.next_step` / `previous_step` / `current_step`
* `kuharski_pomocnik.start_timer`
* `kuharski_pomocnik.add_ingredients_to_todo`

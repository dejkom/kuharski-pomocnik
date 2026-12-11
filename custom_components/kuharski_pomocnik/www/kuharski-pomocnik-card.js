const MEAL_LABELS = {
  breakfast: { text: "ZAJTRK", cls: "meal-breakfast" },
  lunch: { text: "KOSILO", cls: "meal-lunch" },
  dinner: { text: "VEČERJA", cls: "meal-dinner" },
  cocktail: { text: "KOKTAJL", cls: "meal-cocktail" },
};

const QUICK_CHIPS = ["Palačinke", "Golaž", "Rižota", "Jabolčni zavitek", "Lazanja"];
const COCKTAIL_CHIPS = ["Negroni", "Espresso Martini", "Whiskey Sour", "Mojito", "Margarita", "Old Fashioned"];
const BAR_CHIPS = ["Gin", "Rum", "Vodka", "Tequila", "Whiskey", "Campari", "Aperol", "Sweet Vermouth", "Limeta", "Limona", "Meta", "Tonik"];
const PANTRY_CHIPS = ["Jajca", "Mleko", "Moka", "Maslo", "Čebula", "Česen", "Piščanec", "Riž", "Testenine", "Paradižnik", "Smetana", "Sir"];

function isIngredientInInventory(ingText, inventoryList) {
  const lower = String(ingText || "").toLowerCase();
  return (inventoryList || []).some((item) => {
    const k = String(item || "").trim().toLowerCase();
    return k.length >= 2 && lower.includes(k);
  });
}

function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function parseBaseServings(raw) {
  const m = String(raw || "").match(/(\d+(?:[.,]\d+)?)/);
  if (!m) return null;
  const val = parseFloat(m[1].replace(",", "."));
  return val > 0 ? val : null;
}

function formatScaledNum(n) {
  const rounded = Math.round(n * 100) / 100;
  return Number.isInteger(rounded) ? String(rounded) : String(rounded).replace(/\.?0+$/, "");
}

function scaleIngredient(raw, factor) {
  if (!factor || Math.abs(factor - 1) < 0.001) return raw;
  return String(raw).replace(
    /^(\d+(?:[.,]\d+)?)(?:\s*[-–]\s*(\d+(?:[.,]\d+)?))?(\s+)/,
    (_, n1, n2, ws) => {
      const s1 = formatScaledNum(parseFloat(n1.replace(",", ".")) * factor);
      if (n2) {
        const s2 = formatScaledNum(parseFloat(n2.replace(",", ".")) * factor);
        return `${s1}-${s2}${ws}`;
      }
      return `${s1}${ws}`;
    }
  );
}

function formatIngredient(raw) {
  const match = raw.match(/^([\d.,/]+\s*(?:g|kg|ml|dl|l|žlic[aei]?|žličk[aei]?|kos[a-zčšž]*|ščepec|ščepca)?)\s+(.+)$/i);
  if (match) {
    return `<strong>${escapeHtml(match[1])}</strong> ${escapeHtml(match[2])}`;
  }
  return escapeHtml(raw);
}

function formatCountdown(endsAtIso) {
  const diff = Math.max(0, Math.floor((new Date(endsAtIso).getTime() - Date.now()) / 1000));
  const h = Math.floor(diff / 3600);
  const m = Math.floor((diff % 3600) / 60);
  const s = diff % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

class KuharskiPomocnikCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._config = {};
    this._state = null;
    this._view = "today"; // today | recipes | cook
    this._recipeMode = "search"; // search | saved
    this._searchQuery = "";
    this._searchResults = [];
    this._searching = false;
    this._loadingRecipe = false;
    this._error = null;
    this._toast = null;
    this._showAllSteps = false;
    this._showCustomTimer = false;
    this._useInventorySearch = false;
    this._lightboxImg = null;
    this._servingsOverride = null;
    this._servingsRecipeId = null;
    this._lastUpdatedAt = null;
    this._lastHandledUpdatedAt = null;
    this._tickInterval = null;
    this._wakeLock = null;
  }

  static getStubConfig() {
    return { entity: "sensor.kuharski_pomocnik" };
  }

  setConfig(config) {
    this._config = { entity: "sensor.kuharski_pomocnik", ...config };
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    const sensor = hass.states[this._config.entity || "sensor.kuharski_pomocnik"];
    const updatedAt = sensor?.attributes?.updated_at || null;

    if (first || (updatedAt && updatedAt !== this._lastUpdatedAt)) {
      this._lastUpdatedAt = updatedAt;
      this._fetchState();
    }
  }

  connectedCallback() {
    this._tickInterval = setInterval(() => this._updateTimerTicks(), 1000);
    if (this._hass && !this._state) {
      this._fetchState();
    }
  }

  disconnectedCallback() {
    if (this._tickInterval) {
      clearInterval(this._tickInterval);
      this._tickInterval = null;
    }
    this._releaseWakeLock();
  }

  async _syncWakeLock() {
    const shouldLock = this._view === "cook" && Boolean(this._getActiveRecipe());
    if (shouldLock && !this._wakeLock && navigator.wakeLock?.request) {
      try {
        this._wakeLock = await navigator.wakeLock.request("screen");
        this._wakeLock.addEventListener("release", () => {
          this._wakeLock = null;
        });
      } catch (_err) {
        // Ignore wakeLock permission errors
      }
    } else if (!shouldLock && this._wakeLock) {
      await this._releaseWakeLock();
    }
  }

  async _releaseWakeLock() {
    if (this._wakeLock) {
      try {
        await this._wakeLock.release();
      } catch (_err) {
        // Ignore
      }
      this._wakeLock = null;
    }
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return {
      columns: "full",
      rows: "auto",
      min_columns: 6,
      min_rows: 4,
    };
  }

  getLayoutOptions() {
    return {
      grid_columns: "full",
      grid_min_columns: 6,
    };
  }

  async _ws(type, payload = {}) {
    if (!this._hass) return null;
    return this._hass.callWS({ type, ...payload });
  }

  async _fetchState() {
    try {
      const data = await this._ws("kuharski_pomocnik/get_state");
      if (data) {
        const isNewUpdate =
          this._lastHandledUpdatedAt &&
          data.updated_at &&
          data.updated_at !== this._lastHandledUpdatedAt;
        this._lastHandledUpdatedAt = data.updated_at || null;
        this._state = data;

        if (data.active_recipe_id && data.active_recipe_id !== this._servingsRecipeId) {
          this._servingsRecipeId = data.active_recipe_id;
          this._servingsOverride = null;
        }

        if (isNewUpdate) {
          if (data.last_action === "search" && (data.last_search_results || []).length) {
            this._searchQuery = data.last_search_query || "";
            this._searchResults = data.last_search_results || [];
            this._view = "recipes";
            this._recipeMode = "search";
          } else if (data.last_action === "load_recipe" && data.active_recipe_id) {
            this._view = "cook";
          }
        }
        this._render();
      }
    } catch (err) {
      this._error = err?.message || "Napaka pri nalaganju stanja.";
      this._render();
    }
  }

  async _doSearch(query, mode = null) {
    const q = (query || "").trim();
    if (!q) return;
    const targetMode = mode || (this._recipeMode === "cocktails" ? "cocktails" : "search");
    this._searchQuery = q;
    this._view = "recipes";
    this._recipeMode = targetMode;
    this._searching = true;
    this._error = null;
    this._render();
    try {
      const wsType =
        targetMode === "cocktails"
          ? "kuharski_pomocnik/search_cocktails"
          : "kuharski_pomocnik/search";
      const res = await this._ws(wsType, { query: q });
      this._searchResults = res?.results || [];
    } catch (err) {
      this._error = err?.message || "Iskanje ni uspelo.";
    } finally {
      this._searching = false;
      this._render();
    }
  }

  async _loadRecipe(url) {
    this._loadingRecipe = true;
    this._error = null;
    this._render();
    try {
      const res = await this._ws("kuharski_pomocnik/load_recipe", { url });
      if (res?.state) {
        this._state = res.state;
        if (res.recipe) {
          this._state.active_recipe = res.recipe;
        }
        this._view = "cook";
        this._showAllSteps = false;
      }
    } catch (err) {
      this._error = err?.message || "Nalaganje recepta ni uspelo.";
    } finally {
      this._loadingRecipe = false;
      this._render();
    }
  }

  async _setStep(step) {
    const state = await this._ws("kuharski_pomocnik/set_step", { step });
    if (state) {
      this._state = state;
      this._render();
    }
  }

  async _toggleIngredient(index) {
    const state = await this._ws("kuharski_pomocnik/toggle_ingredient", { index });
    if (state) {
      this._state = state;
      this._render();
    }
  }

  async _togglePin(recipeId) {
    const state = await this._ws("kuharski_pomocnik/toggle_pin", { recipe_id: recipeId });
    if (state) {
      this._state = state;
      this._render();
    }
  }

  async _setMeal(recipeId, mealSlot) {
    const state = await this._ws("kuharski_pomocnik/set_meal", {
      recipe_id: recipeId,
      meal_slot: mealSlot,
    });
    if (state) {
      this._state = state;
      this._render();
    }
  }

  async _deleteRecipe(recipeId) {
    const state = await this._ws("kuharski_pomocnik/delete_recipe", { recipe_id: recipeId });
    if (state) {
      this._state = state;
      if (!this._state.active_recipe_id && this._view === "cook") {
        this._view = "today";
      }
      this._render();
    }
  }

  async _startTimer(seconds, label, stepIndex = null) {
    try {
      const state = await this._ws("kuharski_pomocnik/start_timer", {
        seconds,
        label,
        step_index: stepIndex,
      });
      if (state) {
        this._state = state;
        const satMsg = state.notify_satellite ? " na satelitu" : "";
        this._showToast(`Časovnik zagnan${satMsg}: ${label}`);
        this._render();
      }
    } catch (err) {
      this._error = err?.message || "Zagon časovnika ni uspel.";
      this._render();
    }
  }

  async _cancelTimer(timerId) {
    const state = await this._ws("kuharski_pomocnik/cancel_timer", { timer_id: timerId });
    if (state) {
      this._state = state;
      this._render();
    }
  }

  async _speakStep() {
    try {
      await this._ws("kuharski_pomocnik/speak_step", {});
      this._showToast("Berem korak na satelitu...");
    } catch (err) {
      this._error = err?.message || "Branje koraka ni uspelo.";
      this._render();
    }
  }

  async _updateInventory(inventory, action, items) {
    const state = await this._ws("kuharski_pomocnik/update_inventory", {
      inventory,
      action,
      items,
    });
    if (state) {
      this._state = state;
      this._render();
    }
  }

  async _searchFromInventory(mode) {
    this._view = "recipes";
    this._recipeMode = mode === "cocktail" ? "cocktails" : "search";
    this._useInventorySearch = true;
    this._searching = true;
    this._error = null;
    this._render();
    try {
      const res = await this._ws("kuharski_pomocnik/search_from_inventory", { mode });
      this._searchResults = res?.results || [];
    } catch (err) {
      this._error = err?.message || "Iskanje po zalogi ni uspelo.";
    } finally {
      this._searching = false;
      this._render();
    }
  }

  async _addToTodo() {
    try {
      const recipe = this._getActiveRecipe();
      const base = parseBaseServings(recipe?.servings);
      const factor = base && this._servingsOverride ? this._servingsOverride / base : 1;
      const checked = new Set(this._state?.checked_ingredients || []);
      const inv = [...(this._state?.my_bar || []), ...(this._state?.my_pantry || [])];
      const items = (recipe?.ingredients || [])
        .filter((ing, idx) => !checked.has(idx) && !isIngredientInInventory(ing, inv))
        .map((ing) => scaleIngredient(ing, factor));

      const res = await this._ws("kuharski_pomocnik/add_to_todo", { items });
      this._showToast(`Dodano manjkajočih sestavin: ${res?.added ?? 0}.`);
    } catch (err) {
      this._error = err?.message || "Dodajanje na seznam ni uspelo.";
      this._render();
    }
  }

  _showToast(msg) {
    this._toast = msg;
    this._render();
    setTimeout(() => {
      if (this._toast === msg) {
        this._toast = null;
        this._render();
      }
    }, 3000);
  }

  _updateTimerTicks() {
    const els = this.shadowRoot?.querySelectorAll("[data-timer-ends]");
    if (!els || !els.length) return;
    els.forEach((el) => {
      const ends = el.getAttribute("data-timer-ends");
      if (ends) el.textContent = formatCountdown(ends);
    });
  }

  _getActiveRecipe() {
    if (this._state?.active_recipe) return this._state.active_recipe;
    if (!this._state?.active_recipe_id) return null;
    return (this._state.saved_recipes || []).find(
      (r) => r.id === this._state.active_recipe_id
    ) || null;
  }

  _render() {
    const state = this._state || {
      saved_recipes: [],
      active_recipe_id: null,
      current_step: 0,
      checked_ingredients: [],
      active_timers: [],
    };
    const activeRecipe = this._getActiveRecipe();
    const todayStr = new Date().toLocaleDateString("sl-SI", {
      weekday: "long",
      day: "numeric",
      month: "long",
    });

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          --kp-accent: #d9483b;
          --kp-accent-soft: rgba(217, 72, 59, 0.12);
          --kp-bg: var(--card-background-color, #ffffff);
          --kp-bg-sub: var(--secondary-background-color, #f4f4f6);
          --kp-text: var(--primary-text-color, #1c1c1e);
          --kp-text-sub: var(--secondary-text-color, #6e6e73);
          --kp-border: var(--divider-color, rgba(128, 128, 128, 0.2));
          --kp-radius: 18px;
          font-family: var(--paper-font-body1_-_font-family, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif);
          color: var(--kp-text);
        }
        ha-card {
          background: var(--kp-bg);
          border-radius: var(--ha-card-border-radius, 20px);
          overflow: hidden;
          padding: 16px;
          box-sizing: border-box;
          container-type: inline-size;
        }
        .topbar {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 10px;
          margin-bottom: 16px;
          flex-wrap: wrap;
        }
        .tabs {
          display: flex;
          background: var(--kp-bg-sub);
          padding: 4px;
          border-radius: 999px;
          gap: 4px;
        }
        .tab-btn {
          border: none;
          background: transparent;
          color: var(--kp-text-sub);
          padding: 8px 16px;
          border-radius: 999px;
          font-size: 14px;
          font-weight: 600;
          cursor: pointer;
          transition: all 0.15s ease;
        }
        .tab-btn.active {
          background: var(--kp-bg);
          color: var(--kp-accent);
          box-shadow: 0 2px 6px rgba(0,0,0,0.08);
        }
        .icon-btn {
          border: 1px solid var(--kp-border);
          background: var(--kp-bg-sub);
          color: var(--kp-accent);
          width: 38px;
          height: 38px;
          border-radius: 50%;
          display: inline-flex;
          align-items: center;
          justify-content: center;
          cursor: pointer;
          font-size: 16px;
        }
        .section-head {
          display: flex;
          align-items: baseline;
          gap: 10px;
          margin: 14px 0 10px;
        }
        .section-label {
          color: var(--kp-accent);
          font-size: 13px;
          font-weight: 800;
          letter-spacing: 0.06em;
          text-transform: uppercase;
        }
        .section-sub {
          color: var(--kp-text-sub);
          font-size: 13px;
          text-transform: capitalize;
        }
        .grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
          gap: 14px;
        }
        .tile {
          cursor: pointer;
          display: flex;
          flex-direction: column;
          gap: 6px;
        }
        .tile-img-wrap {
          position: relative;
          width: 100%;
          aspect-ratio: 4 / 3;
          border-radius: 14px;
          overflow: hidden;
          background: var(--kp-bg-sub);
        }
        .tile-img-wrap img {
          width: 100%;
          height: 100%;
          object-fit: cover;
          display: block;
        }
        .meal-pill {
          position: absolute;
          left: 8px;
          bottom: 8px;
          background: rgba(255, 255, 255, 0.94);
          padding: 3px 9px;
          border-radius: 999px;
          font-size: 10px;
          font-weight: 800;
          letter-spacing: 0.05em;
        }
        .meal-breakfast { color: #c77700; }
        .meal-lunch { color: #2e7d32; }
        .meal-dinner { color: #1565c0; }
        .meal-cocktail { color: #7b1fa2; }
        .tile-title {
          font-size: 14px;
          font-weight: 600;
          line-height: 1.25;
          display: -webkit-box;
          -webkit-line-clamp: 2;
          -webkit-box-orient: vertical;
          overflow: hidden;
        }
        .empty-box {
          background: var(--kp-bg-sub);
          border-radius: 16px;
          padding: 20px;
          text-align: center;
        }
        .chips {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          justify-content: center;
          margin-top: 12px;
        }
        .chip {
          border: 1px solid var(--kp-border);
          background: var(--kp-bg);
          color: var(--kp-text);
          padding: 7px 14px;
          border-radius: 999px;
          font-size: 13px;
          font-weight: 500;
          cursor: pointer;
        }
        .chip:hover {
          border-color: var(--kp-accent);
          color: var(--kp-accent);
        }
        .search-bar {
          display: flex;
          gap: 8px;
          margin-bottom: 12px;
        }
        .search-input {
          flex: 1;
          padding: 11px 14px;
          border-radius: 12px;
          border: 1px solid var(--kp-border);
          background: var(--kp-bg-sub);
          color: var(--kp-text);
          font-size: 15px;
          outline: none;
        }
        .search-input:focus {
          border-color: var(--kp-accent);
        }
        .btn-primary {
          border: none;
          background: var(--kp-accent);
          color: #fff;
          padding: 10px 16px;
          border-radius: 12px;
          font-size: 14px;
          font-weight: 600;
          cursor: pointer;
        }
        .btn-secondary {
          border: 1px solid var(--kp-border);
          background: var(--kp-bg-sub);
          color: var(--kp-text);
          padding: 9px 14px;
          border-radius: 12px;
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
        }
        .subtabs {
          display: flex;
          gap: 8px;
          margin-bottom: 12px;
        }
        .list {
          display: flex;
          flex-direction: column;
        }
        .list-row {
          display: flex;
          align-items: center;
          gap: 12px;
          padding: 10px 4px;
          border-bottom: 1px solid var(--kp-border);
          cursor: pointer;
        }
        .list-row:last-child { border-bottom: none; }
        .list-thumb {
          width: 64px;
          height: 64px;
          border-radius: 12px;
          object-fit: cover;
          background: var(--kp-bg-sub);
          flex-shrink: 0;
        }
        .list-info {
          flex: 1;
          min-width: 0;
        }
        .list-title {
          font-size: 15px;
          font-weight: 600;
          margin-bottom: 3px;
        }
        .list-meta {
          font-size: 12px;
          color: var(--kp-text-sub);
        }
        .cook-header {
          display: flex;
          gap: 14px;
          align-items: flex-start;
          margin-bottom: 14px;
        }
        .cook-img {
          width: 96px;
          height: 96px;
          border-radius: 16px;
          object-fit: cover;
          flex-shrink: 0;
          background: var(--kp-bg-sub);
        }
        .cook-title {
          font-size: 20px;
          font-weight: 700;
          line-height: 1.2;
          margin: 0 0 6px;
        }
        .cook-meta-row {
          display: flex;
          flex-wrap: wrap;
          gap: 12px;
          font-size: 13px;
          color: var(--kp-text-sub);
          margin: 8px 0;
        }
        .cook-actions {
          display: flex;
          flex-wrap: wrap;
          gap: 6px;
          margin-top: 6px;
        }
        .pill-toggle {
          border: 1px solid var(--kp-border);
          background: var(--kp-bg-sub);
          color: var(--kp-text-sub);
          padding: 5px 10px;
          border-radius: 999px;
          font-size: 12px;
          font-weight: 600;
          cursor: pointer;
        }
        .pill-toggle.active {
          background: var(--kp-accent-soft);
          border-color: var(--kp-accent);
          color: var(--kp-accent);
        }
        .cook-columns {
          display: grid;
          grid-template-columns: 1fr;
          gap: 16px;
        }
        @container (min-width: 620px) {
          .cook-columns {
            grid-template-columns: 5fr 7fr;
          }
          .grid {
            grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
          }
        }
        .panel {
          background: var(--kp-bg-sub);
          border-radius: 16px;
          padding: 14px;
        }
        .ing-item {
          padding: 8px 6px;
          border-bottom: 1px solid var(--kp-border);
          font-size: 14px;
          cursor: pointer;
          line-height: 1.35;
        }
        .ing-item:last-child { border-bottom: none; }
        .ing-item.checked {
          text-decoration: line-through;
          opacity: 0.45;
        }
        .progress-track {
          height: 6px;
          border-radius: 999px;
          background: var(--kp-border);
          overflow: hidden;
          margin: 8px 0 12px;
        }
        .progress-fill {
          height: 100%;
          background: var(--kp-accent);
          transition: width 0.2s ease;
        }
        .step-text {
          font-size: 18px;
          line-height: 1.5;
          font-weight: 500;
          margin: 10px 0 14px;
        }
        .step-timers {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          margin-bottom: 14px;
        }
        .timer-suggest-btn {
          border: 1px solid var(--kp-accent);
          background: var(--kp-accent-soft);
          color: var(--kp-accent);
          padding: 9px 14px;
          border-radius: 12px;
          font-size: 14px;
          font-weight: 700;
          cursor: pointer;
        }
        .step-nav {
          display: flex;
          gap: 10px;
        }
        .step-nav button {
          flex: 1;
          padding: 12px;
          font-size: 15px;
        }
        .all-steps {
          margin-top: 12px;
          display: flex;
          flex-direction: column;
          gap: 6px;
        }
        .step-mini {
          padding: 8px 10px;
          border-radius: 10px;
          background: var(--kp-bg);
          font-size: 13px;
          cursor: pointer;
          border: 1px solid transparent;
        }
        .step-mini.current {
          border-color: var(--kp-accent);
          font-weight: 600;
        }
        .timers-bar {
          margin-top: 14px;
          display: flex;
          flex-direction: column;
          gap: 8px;
        }
        .timer-active {
          display: flex;
          align-items: center;
          justify-content: space-between;
          background: var(--kp-accent);
          color: #fff;
          padding: 10px 14px;
          border-radius: 12px;
          font-weight: 600;
        }
        .timer-clock {
          font-variant-numeric: tabular-nums;
          font-size: 18px;
          font-weight: 800;
        }
        .banner-err {
          background: rgba(217, 72, 59, 0.14);
          color: var(--kp-accent);
          padding: 10px 12px;
          border-radius: 10px;
          font-size: 13px;
          margin-bottom: 10px;
        }
        .banner-toast {
          background: rgba(46, 125, 50, 0.15);
          color: #2e7d32;
          padding: 9px 12px;
          border-radius: 10px;
          font-size: 13px;
          font-weight: 600;
          margin-bottom: 10px;
        }
        .doma-pill {
          display: inline-block;
          margin-left: 6px;
          padding: 1px 7px;
          border-radius: 999px;
          font-size: 11px;
          font-weight: 700;
          background: rgba(46, 125, 50, 0.15);
          color: #2e7d32;
        }
        .step-images {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          margin-bottom: 14px;
        }
        .step-thumb {
          width: 110px;
          height: 82px;
          object-fit: cover;
          border-radius: 10px;
          cursor: zoom-in;
          border: 1px solid var(--kp-border);
        }
        .lightbox {
          position: fixed;
          inset: 0;
          background: rgba(0, 0, 0, 0.85);
          display: flex;
          align-items: center;
          justify-content: center;
          z-index: 9999;
          padding: 20px;
          cursor: zoom-out;
        }
        .lightbox img {
          max-width: 100%;
          max-height: 90vh;
          border-radius: 14px;
        }
        .inv-chip {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          background: var(--kp-bg);
          border: 1px solid var(--kp-border);
          padding: 5px 10px;
          border-radius: 999px;
          font-size: 13px;
          font-weight: 500;
        }
        .inv-chip button {
          border: none;
          background: transparent;
          color: var(--kp-accent);
          cursor: pointer;
          font-weight: 700;
          padding: 0 2px;
        }
      </style>
      <ha-card>
        <div class="topbar">
          <div class="tabs">
            <button class="tab-btn ${this._view === "today" ? "active" : ""}" data-nav="today">Danes</button>
            <button class="tab-btn ${this._view === "recipes" ? "active" : ""}" data-nav="recipes">Recepti</button>
            <button class="tab-btn ${this._view === "cook" ? "active" : ""}" data-nav="cook">Kuhanje</button>
          </div>
          <button class="icon-btn" title="Poišči recept" data-nav="recipes-search">🔍</button>
        </div>

        ${this._error ? `<div class="banner-err">${escapeHtml(this._error)}</div>` : ""}
        ${this._toast ? `<div class="banner-toast">${escapeHtml(this._toast)}</div>` : ""}
        ${this._loadingRecipe ? `<div class="empty-box">Nalagam in pripravljam recept ...</div>` : ""}

        ${this._view === "today" ? this._renderToday(state, todayStr) : ""}
        ${this._view === "recipes" ? this._renderRecipes(state) : ""}
        ${this._view === "cook" ? this._renderCook(state, activeRecipe) : ""}

        ${this._renderTimersBar(state.active_timers || [])}
        ${this._lightboxImg ? `<div class="lightbox" id="kp-lightbox"><img src="${escapeHtml(this._lightboxImg)}" alt="" /></div>` : ""}
      </ha-card>
    `;

    this._bindEvents();
    this._syncWakeLock();
  }

  _renderToday(state, todayStr) {
    const saved = state.saved_recipes || [];
    const meals = saved.filter((r) => r.meal_slot);
    const pinned = saved.filter((r) => r.pinned);

    if (!saved.length) {
      return `
        <div class="empty-box">
          <div style="font-size: 28px; margin-bottom: 6px;">👨‍🍳</div>
          <div style="font-weight: 700; font-size: 16px; margin-bottom: 4px;">Kuharski pomočnik je pripravljen</div>
          <div style="color: var(--kp-text-sub); font-size: 13px;">Poišči recept na spletu ali reci Alexi: »Poišči recept za palačinke«.</div>
          <div class="chips">
            ${QUICK_CHIPS.map((c) => `<button class="chip" data-quick="${escapeHtml(c)}">${escapeHtml(c)}</button>`).join("")}
          </div>
        </div>
      `;
    }

    return `
      <div class="section-head">
        <span class="section-label">Danes</span>
        <span class="section-sub">${escapeHtml(todayStr)}</span>
      </div>
      ${
        meals.length
          ? `<div class="grid">${meals.map((r) => this._renderTile(r, true)).join("")}</div>`
          : `<div class="empty-box" style="padding: 14px; font-size: 13px; color: var(--kp-text-sub);">
               Za danes še nimaš izbranih obrokov. Odpri recept in izberi Zajtrk, Kosilo ali Večerjo.
             </div>`
      }

      <div class="section-head" style="margin-top: 18px;">
        <span class="section-label">Pripeti</span>
        <span class="section-sub">${pinned.length}</span>
      </div>
      ${
        pinned.length
          ? `<div class="grid">${pinned.map((r) => this._renderTile(r, false)).join("")}</div>`
          : `<div class="empty-box" style="padding: 14px; font-size: 13px; color: var(--kp-text-sub);">
               Še nimaš pripetih receptov. Klikni ★ Pripenjanje na kateremkoli receptu.
             </div>`
      }
    `;
  }

  _renderTile(recipe, showMeal) {
    const mealInfo = showMeal && recipe.meal_slot ? MEAL_LABELS[recipe.meal_slot] : null;
    return `
      <div class="tile" data-open-url="${escapeHtml(recipe.url)}">
        <div class="tile-img-wrap">
          ${recipe.image ? `<img src="${escapeHtml(recipe.image)}" alt="${escapeHtml(recipe.title)}" loading="lazy" />` : ""}
          ${mealInfo ? `<span class="meal-pill ${mealInfo.cls}">${mealInfo.text}</span>` : ""}
        </div>
        <div class="tile-title">${escapeHtml(recipe.title)}</div>
      </div>
    `;
  }

  _renderRecipes(state) {
    const saved = state.saved_recipes || [];
    const isSearchTab = this._recipeMode === "search" || this._recipeMode === "cocktails";
    const items = isSearchTab ? this._searchResults : saved;
    const chips = this._recipeMode === "cocktails" ? COCKTAIL_CHIPS : QUICK_CHIPS;
    const placeholder =
      this._recipeMode === "cocktails"
        ? "Išči koktajl ali sestavino (npr. Negroni, Gin, Whiskey Sour)..."
        : "Išči recepte na spletu (npr. palačinke, golaž)...";

    const hasSearchFilter = Boolean(
      this._searchQuery || this._searchResults.length || this._useInventorySearch
    );

    return `
      ${
        this._recipeMode !== "inventory"
          ? `<form class="search-bar" id="kp-search-form">
               <input class="search-input" id="kp-search-input" type="text" placeholder="${placeholder}" value="${escapeHtml(this._searchQuery)}" />
               ${hasSearchFilter ? `<button class="btn-secondary" id="kp-clear-search" type="button" title="Počisti iskanje in filtre">✕</button>` : ""}
               <button class="btn-primary" type="submit">${this._searching ? "..." : "Išči"}</button>
             </form>`
          : ""
      }

      <div class="subtabs" style="flex-wrap: wrap;">
        <button class="pill-toggle ${this._recipeMode === "search" ? "active" : ""}" data-rmode="search">Iskanje na spletu</button>
        <button class="pill-toggle ${this._recipeMode === "cocktails" ? "active" : ""}" data-rmode="cocktails">🍹 Koktajli</button>
        <button class="pill-toggle ${this._recipeMode === "saved" ? "active" : ""}" data-rmode="saved">★ Moja kuharica (${saved.length})</button>
        <button class="pill-toggle ${this._recipeMode === "inventory" ? "active" : ""}" data-rmode="inventory">📦 Zaloga</button>
      </div>

      ${
        isSearchTab
          ? `<div class="subtabs">
               <button class="pill-toggle ${!this._useInventorySearch ? "active" : ""}" id="kp-scope-all">Ves katalog</button>
               <button class="pill-toggle ${this._useInventorySearch ? "active" : ""}" id="kp-scope-inv">Iz moje zaloge</button>
             </div>`
          : ""
      }

      ${this._recipeMode === "inventory" ? this._renderInventory(state) : ""}

      ${this._recipeMode !== "inventory" && this._searching ? `<div class="empty-box">Iščem recepte ...</div>` : ""}

      ${
        this._recipeMode !== "inventory" && !this._searching && !items.length
          ? `<div class="empty-box">
               <div style="color: var(--kp-text-sub); font-size: 13px;">
                 ${isSearchTab ? "Vpiši iskalni niz ali izberi predlog:" : "V kuharici še ni shranjenih receptov. Označi recept z ★ za shranjevanje."}
               </div>
               ${
                 isSearchTab
                   ? `<div class="chips">
                        ${chips.map((c) => `<button class="chip" data-quick="${escapeHtml(c)}">${escapeHtml(c)}</button>`).join("")}
                      </div>`
                   : ""
               }
             </div>`
          : this._recipeMode !== "inventory" && isSearchTab
          ? `<div class="grid">
               ${items
                 .map(
                   (r) => `
                   <div class="tile" data-open-url="${escapeHtml(r.url)}">
                     <div class="tile-img-wrap">
                       ${r.image ? `<img src="${escapeHtml(r.image)}" alt="${escapeHtml(r.title)}" loading="lazy" />` : ""}
                       ${
                         r.match_count
                           ? `<span class="meal-pill" style="color: #2e7d32;">✓ ${r.match_count}/${r.total_queried || r.match_count}</span>`
                           : r.category
                           ? `<span class="meal-pill" style="color: var(--kp-accent);">${escapeHtml(r.category)}</span>`
                           : ""
                       }
                     </div>
                     <div class="tile-title">${escapeHtml(r.title)}</div>
                     ${r.source ? `<div style="font-size: 11px; color: var(--kp-text-sub);">${escapeHtml(r.source)}</div>` : ""}
                   </div>
                 `
                 )
                 .join("")}
             </div>`
          : this._recipeMode === "saved"
          ? `<div class="list">
              ${items
                .map(
                  (r) => `
                  <div class="list-row" data-open-url="${escapeHtml(r.url)}">
                    ${r.image ? `<img class="list-thumb" src="${escapeHtml(r.image)}" alt="" loading="lazy" />` : `<div class="list-thumb"></div>`}
                    <div class="list-info">
                      <div class="list-title">${escapeHtml(r.title)}</div>
                      <div class="list-meta">${escapeHtml(r.category || "Recept")} · ${escapeHtml(r.source || "okusno.je")}</div>
                    </div>
                    <button class="icon-btn" data-pin-id="${escapeHtml(r.id)}" title="Pripni">${r.pinned ? "★" : "☆"}</button>
                  </div>
                `
                )
                .join("")}
             </div>`
          : ""
      }
    `;
  }

  _renderInventory(state) {
    const bar = state.my_bar || [];
    const pantry = state.my_pantry || [];
    return `
      <div class="cook-columns">
        <div class="panel">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
            <span class="section-label">🍹 Moj bar (${bar.length})</span>
            <button class="pill-toggle" id="kp-find-bar">Najdi koktajle →</button>
          </div>
          <form class="search-bar" id="kp-bar-form">
            <input class="search-input" id="kp-bar-input" type="text" placeholder="Dodaj pijačo (npr. Gin)..." />
            <button class="btn-primary" type="submit">+</button>
          </form>
          <div class="chips" style="justify-content: flex-start; margin-bottom: 10px;">
            ${bar.map((item) => `<span class="inv-chip">${escapeHtml(item)} <button data-inv-del="bar" data-inv-val="${escapeHtml(item)}">✕</button></span>`).join("")}
          </div>
          <div style="font-size: 12px; color: var(--kp-text-sub); margin-bottom: 4px;">Hitri predlogi:</div>
          <div class="chips" style="justify-content: flex-start; margin-top: 4px;">
            ${BAR_CHIPS.filter((c) => !bar.some((b) => b.toLowerCase() === c.toLowerCase())).map((c) => `<button class="chip" data-inv-add="bar" data-inv-val="${escapeHtml(c)}">+ ${escapeHtml(c)}</button>`).join("")}
          </div>
        </div>

        <div class="panel">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
            <span class="section-label">🧊 Moje sestavine (${pantry.length})</span>
            <button class="pill-toggle" id="kp-find-pantry">Najdi recepte →</button>
          </div>
          <form class="search-bar" id="kp-pantry-form">
            <input class="search-input" id="kp-pantry-input" type="text" placeholder="Dodaj sestavino (npr. Piščanec)..." />
            <button class="btn-primary" type="submit">+</button>
          </form>
          <div class="chips" style="justify-content: flex-start; margin-bottom: 10px;">
            ${pantry.map((item) => `<span class="inv-chip">${escapeHtml(item)} <button data-inv-del="pantry" data-inv-val="${escapeHtml(item)}">✕</button></span>`).join("")}
          </div>
          <div style="font-size: 12px; color: var(--kp-text-sub); margin-bottom: 4px;">Hitri predlogi:</div>
          <div class="chips" style="justify-content: flex-start; margin-top: 4px;">
            ${PANTRY_CHIPS.filter((c) => !pantry.some((p) => p.toLowerCase() === c.toLowerCase())).map((c) => `<button class="chip" data-inv-add="pantry" data-inv-val="${escapeHtml(c)}">+ ${escapeHtml(c)}</button>`).join("")}
          </div>
        </div>
      </div>
    `;
  }

  _renderCook(state, recipe) {
    if (!recipe) {
      return `
        <div class="empty-box">
          <div style="font-weight: 600; margin-bottom: 6px;">Trenutno ni izbranega recepta</div>
          <div style="font-size: 13px; color: var(--kp-text-sub); margin-bottom: 12px;">Izberi recept v zavihku Recepti ali poišči novega na spletu.</div>
          <button class="btn-primary" data-nav="recipes">Poišči recept</button>
        </div>
      `;
    }

    const steps = recipe.steps || [];
    const curIdx = Math.max(0, Math.min(state.current_step || 0, Math.max(0, steps.length - 1)));
    const curStep = steps[curIdx];
    const pct = steps.length ? Math.round(((curIdx + 1) / steps.length) * 100) : 0;
    const checked = new Set(state.checked_ingredients || []);
    const inv = [...(state.my_bar || []), ...(state.my_pantry || [])];
    const baseServings = parseBaseServings(recipe.servings);
    const activeServings = this._servingsOverride || baseServings;
    const scaleFactor = baseServings && activeServings ? activeServings / baseServings : 1;

    return `
      <div class="cook-header">
        ${recipe.image ? `<img class="cook-img" src="${escapeHtml(recipe.image)}" alt="" />` : ""}
        <div style="flex: 1; min-width: 0;">
          <h2 class="cook-title">${escapeHtml(recipe.title)}</h2>
          ${
            recipe.source === "thecocktaildb.com" && recipe.description
              ? `<div style="font-size: 13px; color: var(--kp-text-sub); margin-bottom: 4px;">🍹 ${escapeHtml(recipe.description)}</div>`
              : ""
          }
          <div class="cook-meta-row">
            ${recipe.prep_minutes ? `<span>🍴 ${recipe.prep_minutes} min</span>` : ""}
            ${recipe.cook_minutes ? `<span>🔥 ${recipe.cook_minutes} min</span>` : ""}
            ${
              baseServings
                ? `<span style="display: inline-flex; align-items: center; gap: 6px;">
                     👥
                     <button class="pill-toggle" id="kp-serv-dec" style="padding: 2px 8px;">-</button>
                     <strong>${activeServings}</strong>
                     <button class="pill-toggle" id="kp-serv-inc" style="padding: 2px 8px;">+</button>
                   </span>`
                : recipe.servings
                ? `<span>👥 ${escapeHtml(recipe.servings)}</span>`
                : ""
            }
          </div>
          <div class="cook-actions">
            <button class="pill-toggle ${recipe.pinned ? "active" : ""}" data-pin-id="${escapeHtml(recipe.id)}">${recipe.pinned ? "★ Pripeto" : "☆ Pripni"}</button>
            ${Object.entries(MEAL_LABELS)
              .map(
                ([slot, info]) =>
                  `<button class="pill-toggle ${recipe.meal_slot === slot ? "active" : ""}" data-meal-id="${escapeHtml(recipe.id)}" data-meal-slot="${slot}">${info.text}</button>`
              )
              .join("")}
            <button class="pill-toggle" data-del-id="${escapeHtml(recipe.id)}" title="Odstrani">🗑</button>
          </div>
        </div>
      </div>

      <div class="cook-columns">
        <div class="panel">
          <div class="section-label" style="margin-bottom: 8px;">Sestavine</div>
          <div>
            ${(recipe.ingredients || [])
              .map((ing, idx) => {
                const inHome = isIngredientInInventory(ing, inv);
                return `<div class="ing-item ${checked.has(idx) ? "checked" : ""}" data-ing-idx="${idx}">${formatIngredient(scaleIngredient(ing, scaleFactor))}${inHome ? `<span class="doma-pill">✓ Doma</span>` : ""}</div>`;
              })
              .join("")}
          </div>
          <button class="btn-secondary" id="kp-add-todo" style="width: 100%; margin-top: 10px;">+ Dodaj manjkajoče na seznam</button>
        </div>

        <div class="panel">
          <div style="display: flex; justify-content: space-between; align-items: center; gap: 6px; flex-wrap: wrap;">
            <span class="section-label">Postopek · Korak ${steps.length ? curIdx + 1 : 0} / ${steps.length}</span>
            <div style="display: flex; gap: 6px;">
              <button class="pill-toggle" id="kp-speak-step" title="Preberi korak na satelitu">🔊 Preberi</button>
              <button class="pill-toggle" id="kp-toggle-custom-timer">+ Timer</button>
              <button class="pill-toggle" id="kp-toggle-all-steps">${this._showAllSteps ? "Skrij vse" : "Vsi koraki"}</button>
            </div>
          </div>
          <div class="progress-track"><div class="progress-fill" style="width: ${pct}%;"></div></div>

          ${
            this._showCustomTimer
              ? `<form class="search-bar" id="kp-custom-timer-form" style="margin-bottom: 12px;">
                   <input class="search-input" id="kp-ct-min" type="number" min="1" max="240" value="5" style="max-width: 80px;" />
                   <input class="search-input" id="kp-ct-label" type="text" placeholder="Oznaka (npr. Pečenje)" />
                   <button class="btn-primary" type="submit">Zaženi</button>
                 </form>`
              : ""
          }

          ${
            curStep
              ? `<div class="step-text">${escapeHtml(curStep.text)}</div>
                 ${
                   (curStep.images || []).length
                     ? `<div class="step-images">
                          ${curStep.images
                            .map(
                              (img) =>
                                `<img class="step-thumb" src="${escapeHtml(img)}" data-zoom-img="${escapeHtml(img)}" alt="" loading="lazy" />`
                            )
                            .join("")}
                        </div>`
                     : ""
                 }
                 ${
                   (curStep.timers || []).length
                     ? `<div class="step-timers">
                          ${curStep.timers
                            .map(
                              (t) =>
                                `<button class="timer-suggest-btn" data-start-sec="${t.seconds}" data-start-label="${escapeHtml(t.label)}" data-step-idx="${curIdx}">⏱ Zaženi ${escapeHtml(t.display)} — ${escapeHtml(t.label)}</button>`
                            )
                            .join("")}
                        </div>`
                     : ""
                 }
                 <div class="step-nav">
                   <button class="btn-secondary" data-step-go="${curIdx - 1}" ${curIdx <= 0 ? "disabled" : ""}>← Nazaj</button>
                   <button class="btn-primary" data-step-go="${curIdx + 1}" ${curIdx >= steps.length - 1 ? "disabled" : ""}>Naprej →</button>
                 </div>`
              : `<div style="color: var(--kp-text-sub);">Ni korakov priprave.</div>`
          }

          ${
            this._showAllSteps
              ? `<div class="all-steps">
                   ${steps
                     .map(
                       (s, i) =>
                         `<div class="step-mini ${i === curIdx ? "current" : ""}" data-step-go="${i}"><strong>${i + 1}.</strong> ${escapeHtml(s.text)}</div>`
                     )
                     .join("")}
                 </div>`
              : ""
          }
        </div>
      </div>
    `;
  }

  _renderTimersBar(timers) {
    if (!timers.length) return "";
    return `
      <div class="timers-bar">
        ${timers
          .map(
            (t) => `
            <div class="timer-active">
              <span>⏱ ${escapeHtml(t.label)}</span>
              <div style="display: flex; align-items: center; gap: 10px;">
                <span class="timer-clock" data-timer-ends="${escapeHtml(t.ends_at)}">${formatCountdown(t.ends_at)}</span>
                <button class="icon-btn" style="width: 28px; height: 28px; background: rgba(255,255,255,0.2); color: #fff; border: none;" data-cancel-timer="${escapeHtml(t.id)}">✕</button>
              </div>
            </div>
          `
          )
          .join("")}
      </div>
    `;
  }

  _bindEvents() {
    const root = this.shadowRoot;
    if (!root) return;

    root.querySelectorAll("[data-nav]").forEach((el) => {
      el.addEventListener("click", () => {
        const target = el.getAttribute("data-nav");
        if (target === "recipes-search") {
          this._view = "recipes";
          this._recipeMode = "search";
          this._render();
          setTimeout(() => root.getElementById("kp-search-input")?.focus(), 50);
        } else {
          this._view = target;
          this._render();
        }
      });
    });

    root.querySelectorAll("[data-quick]").forEach((el) => {
      el.addEventListener("click", () => this._doSearch(el.getAttribute("data-quick")));
    });

    const form = root.getElementById("kp-search-form");
    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const input = root.getElementById("kp-search-input");
        this._doSearch(input?.value || "");
      });
    }

    root.getElementById("kp-clear-search")?.addEventListener("click", () => {
      this._searchQuery = "";
      this._searchResults = [];
      this._useInventorySearch = false;
      this._error = null;
      this._render();
    });

    root.querySelectorAll("[data-rmode]").forEach((el) => {
      el.addEventListener("click", () => {
        this._recipeMode = el.getAttribute("data-rmode");
        this._render();
      });
    });

    root.querySelectorAll("[data-open-url]").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (e.target.closest("[data-pin-id]")) return;
        this._loadRecipe(el.getAttribute("data-open-url"));
      });
    });

    root.querySelectorAll("[data-pin-id]").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        this._togglePin(el.getAttribute("data-pin-id"));
      });
    });

    root.querySelectorAll("[data-meal-id]").forEach((el) => {
      el.addEventListener("click", () => {
        const id = el.getAttribute("data-meal-id");
        const slot = el.getAttribute("data-meal-slot");
        const recipe = (this._state?.saved_recipes || []).find((r) => r.id === id);
        const nextSlot = recipe?.meal_slot === slot ? null : slot;
        this._setMeal(id, nextSlot);
      });
    });

    root.querySelectorAll("[data-del-id]").forEach((el) => {
      el.addEventListener("click", () => this._deleteRecipe(el.getAttribute("data-del-id")));
    });

    root.querySelectorAll("[data-ing-idx]").forEach((el) => {
      el.addEventListener("click", () =>
        this._toggleIngredient(Number(el.getAttribute("data-ing-idx")))
      );
    });

    root.getElementById("kp-add-todo")?.addEventListener("click", () => this._addToTodo());

    root.getElementById("kp-serv-dec")?.addEventListener("click", () => {
      const base = parseBaseServings(this._getActiveRecipe()?.servings) || 4;
      const cur = this._servingsOverride || base;
      this._servingsOverride = Math.max(1, cur - 1);
      this._render();
    });

    root.getElementById("kp-serv-inc")?.addEventListener("click", () => {
      const base = parseBaseServings(this._getActiveRecipe()?.servings) || 4;
      const cur = this._servingsOverride || base;
      this._servingsOverride = Math.min(24, cur + 1);
      this._render();
    });

    root.getElementById("kp-speak-step")?.addEventListener("click", () => this._speakStep());

    root.getElementById("kp-toggle-custom-timer")?.addEventListener("click", () => {
      this._showCustomTimer = !this._showCustomTimer;
      this._render();
    });

    root.getElementById("kp-custom-timer-form")?.addEventListener("submit", (e) => {
      e.preventDefault();
      const mins = Number(root.getElementById("kp-ct-min")?.value || 5);
      const lbl = (root.getElementById("kp-ct-label")?.value || "").trim() || `${mins} min`;
      this._showCustomTimer = false;
      this._startTimer(Math.max(1, Math.round(mins * 60)), lbl, this._state?.current_step ?? null);
    });

    root.getElementById("kp-toggle-all-steps")?.addEventListener("click", () => {
      this._showAllSteps = !this._showAllSteps;
      this._render();
    });

    root.querySelectorAll("[data-step-go]").forEach((el) => {
      el.addEventListener("click", () => {
        if (el.hasAttribute("disabled")) return;
        this._setStep(Number(el.getAttribute("data-step-go")));
      });
    });

    root.querySelectorAll("[data-start-sec]").forEach((el) => {
      el.addEventListener("click", () => {
        this._startTimer(
          Number(el.getAttribute("data-start-sec")),
          el.getAttribute("data-start-label") || "Časovnik",
          Number(el.getAttribute("data-step-idx"))
        );
      });
    });

    root.querySelectorAll("[data-cancel-timer]").forEach((el) => {
      el.addEventListener("click", () =>
        this._cancelTimer(el.getAttribute("data-cancel-timer"))
      );
    });

    root.getElementById("kp-scope-all")?.addEventListener("click", () => {
      this._useInventorySearch = false;
      this._render();
    });

    root.getElementById("kp-scope-inv")?.addEventListener("click", () => {
      const mode = this._recipeMode === "cocktails" ? "cocktail" : "food";
      this._searchFromInventory(mode);
    });

    root.getElementById("kp-find-bar")?.addEventListener("click", () =>
      this._searchFromInventory("cocktail")
    );
    root.getElementById("kp-find-pantry")?.addEventListener("click", () =>
      this._searchFromInventory("food")
    );

    root.getElementById("kp-bar-form")?.addEventListener("submit", (e) => {
      e.preventDefault();
      const val = (root.getElementById("kp-bar-input")?.value || "").trim();
      if (val) this._updateInventory("bar", "add", [val]);
    });

    root.getElementById("kp-pantry-form")?.addEventListener("submit", (e) => {
      e.preventDefault();
      const val = (root.getElementById("kp-pantry-input")?.value || "").trim();
      if (val) this._updateInventory("pantry", "add", [val]);
    });

    root.querySelectorAll("[data-inv-add]").forEach((el) => {
      el.addEventListener("click", () =>
        this._updateInventory(el.getAttribute("data-inv-add"), "add", [
          el.getAttribute("data-inv-val"),
        ])
      );
    });

    root.querySelectorAll("[data-inv-del]").forEach((el) => {
      el.addEventListener("click", () =>
        this._updateInventory(el.getAttribute("data-inv-del"), "remove", [
          el.getAttribute("data-inv-val"),
        ])
      );
    });

    root.querySelectorAll("[data-zoom-img]").forEach((el) => {
      el.addEventListener("click", () => {
        this._lightboxImg = el.getAttribute("data-zoom-img");
        this._render();
      });
    });

    root.getElementById("kp-lightbox")?.addEventListener("click", () => {
      this._lightboxImg = null;
      this._render();
    });
  }
}

if (!customElements.get("kuharski-pomocnik-card")) {
  customElements.define("kuharski-pomocnik-card", KuharskiPomocnikCard);
  console.info("Kuharski pomočnik card v1.5.2");
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "kuharski-pomocnik-card")) {
  window.customCards.push({
    type: "kuharski-pomocnik-card",
    name: "Kuharski pomočnik",
    description: "Recepti z okusno.je, vodenje po korakih in pametni časovniki.",
  });
}

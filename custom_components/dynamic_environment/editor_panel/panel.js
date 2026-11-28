// Dynamic Environment — graphical rule editor panel.
//
// Vanilla ES-module custom element, registered through panel_custom
// (webcomponent tag = panel url path). No build step, no dependencies.
// Talks to the integration's REST API (/api/dynamic_environment_editor),
// edits rules as structured JSON and lets the server do the YAML
// serialization — the user never has to write YAML unless they opt into
// the expert text mode. German-first UI (this is a UI, not code).

import { sonnenDialog } from "./kompass.js";

const STIL = `
:host { display:block; padding:16px; box-sizing:border-box; min-height:100%;
  color:var(--primary-text-color); background:var(--background-color);
  font-family:var(--font-family, Roboto, sans-serif); }
* { box-sizing:border-box; }
.de-wrapper { max-width:880px; margin:0 auto; }
.de-kopf { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:8px; }
.de-kopf h2 { margin:0 auto 0 0; font-size:1.4em; font-weight:500; }
.de-datei { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:10px; }
.de-datei select { min-width:220px; }
select,input[type=text],input[type=number],textarea {
  background:var(--card-background-color); color:var(--primary-text-color);
  border:1px solid var(--divider-color); border-radius:8px; padding:8px 10px;
  font:inherit; }
input[type=text] { flex:1 1 200px; min-width:120px; max-width:380px; }
textarea { width:100%; min-height:320px; font-family:monospace; }
button { background:var(--card-background-color); color:var(--primary-text-color);
  border:1px solid var(--divider-color); border-radius:999px; padding:7px 14px;
  font:inherit; cursor:pointer; }
button:hover { filter:brightness(1.08); }
button.de-primary { background:var(--primary-color); border-color:var(--primary-color);
  color:var(--text-primary-color,#fff); font-weight:500; }
button.de-gefahr { color:var(--error-color); border-color:var(--error-color); }
button.de-win { border:none; background:transparent; padding:4px 7px; font-size:15px; }
.de-hinweis { font-size:.85em; color:var(--secondary-text-color); margin:0 0 12px; }
.de-karte { background:var(--card-background-color); border:1px solid var(--divider-color);
  border-radius:14px; padding:12px 14px; margin-bottom:12px; }
.de-karte-verfaltet .de-regel-body { display:none; }
.de-regel-kopf { display:flex; align-items:center; gap:8px; }
.de-regel-kopf .de-titel { font-weight:500; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.de-chip-status { font-size:.75em; border-radius:6px; padding:2px 7px; margin-left:6px;
  background:var(--secondary-background-color); color:var(--secondary-text-color); }
.de-aktionen { margin-left:auto; display:flex; gap:2px; }
.de-regel-body { margin-top:10px; display:grid; gap:10px; }
.de-zeile { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
.de-zeile label { font-size:.85em; color:var(--secondary-text-color); }
.de-gruppe { border:1px dashed var(--divider-color); border-radius:10px; padding:8px 10px; display:grid; gap:6px; }
.de-gruppe-kopf { display:flex; align-items:center; gap:8px; font-size:.85em; color:var(--secondary-text-color); }
.de-gruppe-kopf button { margin-left:auto; }
.de-abschnitt { font-size:.8em; text-transform:uppercase; letter-spacing:.06em;
  color:var(--secondary-text-color); margin-top:4px; }
.de-status { padding:8px 12px; border-radius:10px; margin:10px 0; font-size:.9em;
  background:var(--secondary-background-color); }
.de-status.fehler { color:var(--error-color); }
.de-status.ok { color:var(--success-color,#4caf50); }
.de-leer { text-align:center; color:var(--secondary-text-color); padding:40px 0; }
input[type=checkbox] { accent-color:var(--primary-color); }
.de-neg { display:flex; gap:4px; align-items:center; font-size:.85em; }
.de-chips { display:flex; flex-wrap:wrap; gap:5px; }
.de-chips label { border:1px solid var(--divider-color); border-radius:999px;
  padding:3px 10px; font-size:.85em; cursor:pointer; display:flex; gap:5px; align-items:center; }
.de-chips label.aktiv { background:var(--primary-color); color:var(--text-primary-color,#fff);
  border-color:var(--primary-color); }
.de-chips input { display:none; }
.de-fuss { position:sticky; bottom:0; background:var(--background-color);
  padding:10px 0 14px; display:flex; gap:8px; align-items:center; }
.de-dirty { font-size:.85em; color:var(--secondary-text-color); }
.de-dialog-punkt { color:var(--primary-color); font-size:.85em; }

.de-overlay { position:fixed; inset:0; background:rgba(0,0,0,.45); z-index:1000;
  display:flex; align-items:center; justify-content:center; padding:16px; }
.de-dialog { background:var(--card-background-color); color:var(--primary-text-color);
  border-radius:16px; padding:18px 20px; max-width:760px; width:100%;
  max-height:92vh; overflow:auto; box-shadow:0 12px 40px rgba(0,0,0,.4); }
.de-dialog-kopf h3 { margin:0 0 4px; }
.de-dialog-kopf small { color:var(--secondary-text-color); }
.de-kompass-zeile { display:flex; gap:16px; flex-wrap:wrap; margin-top:10px; }
.de-kompass { width:320px; height:320px; flex:0 0 auto; touch-action:none; cursor:crosshair; }
.de-rechts { flex:1 1 260px; display:grid; gap:10px; align-content:start; }
.de-platte { fill:var(--secondary-background-color); stroke:var(--divider-color); }
.de-tick { stroke:var(--divider-color); stroke-width:1; }
.de-tick-gross { stroke:var(--primary-text-color); stroke-width:1.4; }
.de-kardinal { fill:var(--primary-text-color); font-size:13px; font-weight:600; }
.de-sonnenbahn { fill:none; stroke:#f9ab00; stroke-width:2.5; stroke-dasharray:4 3; }
.de-stunde { fill:#f9ab00; }
.de-keil { fill:rgba(249,171,0,.18); stroke:none; }
.de-nadel { stroke:var(--primary-color); stroke-width:3; }
.de-griff { fill:var(--primary-color); cursor:grab; }
.de-sonne { fill:#ff9800; stroke:#fff59d; stroke-width:2; }
.de-sonnen-label { fill:var(--primary-text-color); font-size:11px; }
.de-info { font-size:.9em; min-height:44px; }
.de-presets { display:flex; flex-wrap:wrap; gap:6px; }
.de-chip { font-size:.82em; padding:5px 10px; }
.de-radio { font-size:.85em; display:flex; gap:5px; align-items:center; }
.de-dialog-fuss { display:flex; justify-content:flex-end; gap:8px; margin-top:16px; }
.de-ok { background:var(--primary-color) !important; color:#fff !important;
  border-color:var(--primary-color) !important; }
`;
if (!document.getElementById("de-editor-stil")) {
  const stil = document.createElement("style");
  stil.id = "de-editor-stil";
  stil.textContent = STIL;
  document.head.appendChild(stil);
}

const VERGLEICHS_OPS = [
  "ueber", "ueber_gleich", "unter", "unter_gleich", "zwischen", "gleich", "ungleich",
];

// ---------------------------------------------------------------------------
// DSL raw <-> builder model (conditions)
// ---------------------------------------------------------------------------
function istZahl(w) {
  return typeof w === "number" || (typeof w === "string" && w.trim() !== "" && !Number.isNaN(Number(w)));
}

function bedingungAusSchluessel(key, wert) {
  let neg = false;
  if (wert && typeof wert === "object" && !Array.isArray(wert) && "!not" in wert) {
    neg = true;
    wert = wert["!not"];
  }
  if (Array.isArray(wert)) {
    if (wert.length === 2 && wert.every(istZahl)) {
      return { key, neg, art: "bereich", werte: wert.map(Number) };
    }
    return { key, neg, art: "liste", werte: wert };
  }
  if (wert && typeof wert === "object") {
    const op = Object.keys(wert)[0];
    const operand = wert[op];
    if (!VERGLEICHS_OPS.includes(op)) return { key, roh: { [key]: neg ? { "!not": wert } : wert } };
    const bound = typeof operand === "string" && Number.isNaN(Number(operand));
    return { key, neg, art: "vergleich", op, wert: operand, bound };
  }
  if (typeof wert === "boolean" || istZahl(wert) || typeof wert === "string") {
    return { key, neg, art: "ist", wert };
  }
  return { key, roh: { [key]: neg ? { "!not": wert } : wert } };
}

function schluesselAusBedingung(b) {
  let matcher;
  if (b.roh) return Object.entries(b.roh)[0];
  switch (b.art) {
    case "bereich":
      matcher = { zwischen: b.werte.map(Number) };
      break;
    case "liste":
      matcher = b.werte.length === 1 ? b.werte[0] : b.werte;
      break;
    case "vergleich":
      matcher = { [b.op]: b.bound ? String(b.wert) : Number(b.wert) };
      break;
    default:
      matcher = b.wert;
  }
  if (b.neg) matcher = { "!not": matcher };
  return [b.key, matcher];
}

function whenAusRegel(when) {
  const bedingungen = [];
  const oder = [];
  for (const [key, wert] of Object.entries(when || {})) {
    if (key === "oder" && Array.isArray(wert)) {
      for (const unter of wert) {
        const gruppe = whenAusRegel(unter);
        oder.push(gruppe);
      }
    } else if (key === "und" && Array.isArray(wert)) {
      for (const unter of wert) {
        const gruppe = whenAusRegel(unter);
        if (gruppe.oder.length) oder.push(gruppe);
        else bedingungen.push(...gruppe.bedingungen);
      }
    } else {
      bedingungen.push(bedingungAusSchluessel(key, wert));
    }
  }
  return { bedingungen, oder };
}

function whenNachRegel(modell) {
  const when = {};
  for (const b of modell.bedingungen) {
    const [key, matcher] = schluesselAusBedingung(b);
    when[key] = matcher;
  }
  if (modell.oder.length) {
    when.oder = modell.oder.map((gruppe) => whenNachRegel(gruppe));
  }
  return when;
}

function regelAusRaw(raw) {
  const { bedingungen, oder } = whenAusRegel(raw.when);
  const dann = { ...(raw.then || {}) };
  const grund = dann.grund ?? "";
  delete dann.grund;
  const extra = {};
  for (const key of Object.keys(raw)) {
    if (!["id", "domain", "scope", "when", "then", "aufhebung"].includes(key)) extra[key] = raw[key];
  }
  return {
    id: raw.id ?? "",
    domain: raw.domain ?? "licht",
    scope: raw.scope ?? "flaeche",
    bedingungen,
    oder,
    dann,
    grund,
    aufhebung: raw.aufhebung ?? null,
    extra,
  };
}

function rawAusRegel(regel) {
  const raw = { id: String(regel.id || "regel"), domain: regel.domain, scope: regel.scope };
  raw.when = whenNachRegel(regel);
  raw.then = { ...regel.dann };
  if (regel.grund) raw.then.grund = String(regel.grund);
  if (regel.aufhebung && (regel.aufhebung.gruppen ?? regel.aufhebung.wenn ?? []).length) {
    const gruppen = (regel.aufhebung.gruppen ?? (regel.aufhebung.wenn ?? []).map(whenAusRegel))
      .filter((g) => (g.bedingungen ?? []).length)
      .map(whenNachRegel);
    raw.aufhebung = { wenn: gruppen, zurueck: regel.aufhebung.zurueck ?? "offen" };
  }
  Object.assign(raw, regel.extra || {});
  return raw;
}

// ---------------------------------------------------------------------------
// The panel element
// ---------------------------------------------------------------------------
class DynamicEnvironmentEditor extends HTMLElement {
  constructor() {
    super();
    this._zustand = {
      schema: null,
      dateien: { nutzer: [], hausintern: [] },
      datei: null, // { name, regeln[], fehler[], neu, nurLesen }
      dirty: false,
      expert: false,
      expertText: "",
      status: null, // {art:'ok'|'fehler', text}
      einguKlappen: new Set(),
      geladen: false,
    };
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._gebaut) {
      this._gebaut = true;
      this._geruestBauen();
      this._starten();
    } else if (this._zustand.geladen) {
      this._leben(); // sun marker / live bits may re-render
    }
  }

  get hass() {
    return this._hass;
  }

  async _api(pfad, optionen = {}) {
    const antwort = await fetch(`/api/dynamic_environment_editor/${pfad}`, {
      ...optionen,
      headers: {
        Authorization: `Bearer ${this._hass.auth.data.access_token}`,
        "Content-Type": "application/json",
        ...(optionen.headers || {}),
      },
    });
    let daten = {};
    try {
      daten = await antwort.json();
    } catch {
      /* non-JSON error body */
    }
    if (antwort.status === 401) {
      daten = { message: "Nicht angemeldet / kein Admin." };
    }
    return { ok: antwort.ok, status: antwort.status, daten };
  }

  async _starten() {
    const schema = await this._api("schema");
    if (!schema.ok) {
      this._zeige({ art: "fehler", text: schema.daten?.message || "Schema konnte nicht geladen werden." });
      return;
    }
    this._zustand.schema = schema.daten;
    await this._dateienLaden();
    this._zustand.geladen = true;
    this._leben();
  }

  async _dateienLaden() {
    const resp = await this._api("rulesets");
    if (resp.ok) this._zustand.dateien = resp.daten;
  }

  // ----------------------------------------------------------------- UI ---
  _geruestBauen() {
    const shadow = this.attachShadow({ mode: "open" });
    const stil = document.createElement("style");
    stil.textContent = STIL;
    shadow.appendChild(stil);
    const geruest = document.createElement("div");
    geruest.innerHTML = `<div class="de-wrapper">
      <div class="de-kopf"><h2>⛅ Dynamic Environment · Regel-Editor</h2></div>
      <div class="de-datei"></div>
      <div class="de-status" style="display:none"></div>
      <div class="de-content"></div>
      <div class="de-fuss">
        <button class="de-primary" id="speichern">Speichern &amp; aktivieren</button>
        <button id="expert">YAML-Expertenmodus</button>
        <span class="de-dirty"></span>
      </div>
    </div>`;
    shadow.appendChild(geruest);
    this._$ = (id) => shadow.getElementById(id);
    this._$bereich = geruest.querySelector(".de-content");
    this._$datei = geruest.querySelector(".de-datei");
    this._$status = geruest.querySelector(".de-status");
    this._$dirty = geruest.querySelector(".de-dirty");
    this._$("speichern").addEventListener("click", () => this._speichern());
    this._$("expert").addEventListener("click", () => this._expertUmschalten());
  }

  _zeige(status) {
    this._zustand.status = status;
  }

  _markDirty() {
    this._zustand.dirty = true;
    this._leben();
  }

  _expertUmschalten() {
    this._zustand.expert = !this._zustand.expert;
    if (this._zustand.expert && this._zustand.datei) {
      this._zustand.expertText = this._zustand.datei.text ?? "";
    }
    this._leben();
  }

  _leben() {
    const z = this._zustand;
    // status bar
    if (z.status) {
      this._$status.style.display = "";
      this._$status.className = `de-status ${z.status.art}`;
      this._$status.textContent = z.status.text;
    } else {
      this._$status.style.display = "none";
    }
    this._$dirty.textContent = z.dirty ? "· ungespeicherte Änderungen" : "";
    const offen = Boolean(z.datei) && !z.datei.nurLesen;
    this._$("speichern").style.display = offen ? "" : "none";
    this._$("expert").style.display = z.datei ? "" : "none";
    this._dateiZeileBauen();
    this._contentBauen();
  }

  _dateiZeileBauen() {
    const z = this._zustand;
    const feld = this._$datei;
    feld.replaceChildren();
    const auswahl = document.createElement("select");
    const gruppe1 = document.createElement("optgroup");
    gruppe1.label = "Meine Regelwerke";
    for (const d of z.dateien.nutzer) {
      const opt = new Option(`${d.datei}${d.fehler.length ? " ⚠" : ""}`, d.datei);
      gruppe1.appendChild(opt);
    }
    const leer = new Option("— keine —", "");
    if (!z.dateien.nutzer.length) gruppe1.appendChild(leer);
    auswahl.appendChild(gruppe1);
    const gruppe2 = document.createElement("optgroup");
    gruppe2.label = "Hausintern (unveränderlich)";
    for (const d of z.dateien.hausintern) {
      gruppe2.appendChild(new Option(d.datei, `!${d.datei}`));
    }
    auswahl.appendChild(gruppe2);
    if (z.datei) {
      const wert = (z.datei.nurLesen ? "!" : "") + z.datei.name;
      if (![...auswahl.options].some((o) => o.value === wert)) {
        // unsaved or just-created file — show it in the picker anyway
        gruppe1.insertBefore(new Option(`${z.datei.name} (neu)`, wert), gruppe1.firstChild);
      }
      auswahl.value = wert;
    }
    auswahl.addEventListener("change", () => this._dateiWaehlen(auswahl.value));
    feld.appendChild(auswahl);

    feld.appendChild(
      button("＋ Neue Datei", { onclick: () => this._neueDatei() }),
      button("🗑 Löschen", { class: "de-gefahr", onclick: () => this._dateiLoeschen() }),
      button("📋 Hausintern kopieren …", { onclick: () => this._kopieren() }),
    );
  }

  _contentBauen() {
    const z = this._zustand;
    const inhalt = this._$bereich;
    inhalt.replaceChildren();
    if (!z.datei) {
      const d = document.createElement("div");
      d.className = "de-leer";
      d.innerHTML =
        "<p>Noch kein eigenes Regelwerk.</p><p>Lege eine Datei an — Regeln werden hier komfortabel gebaut, das YAML schreibt die Integration.</p>";
      inhalt.appendChild(d);
      return;
    }
    inhalt.appendChild(
      hinweis(z.schema.hinweis + (z.datei.nurLesen ? " · Hausinterne Dateien sind schreibgeschützt — nutze „kopieren“." : "")),
    );

    if (z.expert) {
      const feld = document.createElement("textarea");
      feld.value = z.expertText;
      feld.addEventListener("input", () => {
        z.expertText = feld.value;
        z.dirty = true;
        this._lebenStatusNur();
      });
      inhalt.appendChild(feld);
      return;
    }

    if (!z.datei.regeln.length) {
      const d = document.createElement("div");
      d.className = "de-leer";
      d.innerHTML = "<p>Diese Datei ist noch leer.</p>";
      inhalt.appendChild(d);
    }

    z.datei.regeln.forEach((regel, index) => {
      inhalt.appendChild(this._regelKarte(regel, index));
    });

    if (!z.datei.nurLesen) {
      inhalt.appendChild(button("＋ Neue Regel", { class: "de-primary", onclick: () => this._regelHinzufuegen() }));
    }
  }

    _lebenStatusNur() {
    const z = this._zustand;
    this._$dirty.textContent = z.dirty ? "· ungespeicherte Änderungen" : "";
  }

  _regelKarte(regel, index) {
    const z = this._zustand;
    const karte = document.createElement("div");
    karte.className = "de-karte" + (z.einguKlappen.has(index) ? " de-karte-verfaltet" : "");
    const kopf = document.createElement("div");
    kopf.className = "de-regel-kopf";
    const titel = document.createElement("span");
    titel.className = "de-titel";
    const dom = z.schema.domaenen.find((d) => d.id === regel.domain);
    titel.textContent = `${index + 1}. ${regel.id || "(ohne Namen)"} — ${dom ? dom.label : regel.domain}`;
    titel.style.cursor = "pointer";
    titel.addEventListener("click", () => {
      z.einguKlappen.has(index) ? z.einguKlappen.delete(index) : z.einguKlappen.add(index);
      this._leben();
    });
    kopf.appendChild(titel);
    kopf.appendChild(chip(regel.scope === "haus" ? "Haus" : "pro Raum"));
    kopf.appendChild(chip("Priorität: " + (z.datei.regeln.length - index) + (index === z.datei.regeln.length - 1 ? " (höchste)" : "")));

    const aktionen = document.createElement("div");
    aktionen.className = "de-aktionen";
    if (!z.datei.nurLesen) {
      aktionen.append(
        win("↑", index > 0 ? () => this._regellVerruecken(index, -1) : null, "nach oben"),
        win("↓", index < z.datei.regeln.length - 1 ? () => this._regellVerruecken(index, 1) : null, "nach unten"),
        win("⧉", () => this._regelKopieren(index), "duplizieren"),
        win("🗑", () => {
          z.datei.regeln.splice(index, 1);
          this._markDirty();
        }, "löschen"),
      );
    }
    kopf.appendChild(aktionen);
    karte.appendChild(kopf);
    if (z.einguKlappen.has(index)) return karte;

    const body = document.createElement("div");
    body.className = "de-regel-body";

    // id + domain + scope
    const zeile = document.createElement("div");
    zeile.className = "de-zeile";
    zeile.append(
      feld("Regelname", textEingabe(regel.id, (v) => {
        regel.id = v;
        this._markDirty();
      }, "z. B. abenddaemmerung", z.datei.nurLesen)),
      feld("Bereich", auswahl([{ id: "flaeche", label: "Pro Raum" }, { id: "haus", label: "Ganzes Haus" }], regel.scope, (v) => {
        regel.scope = v;
        this._markDirty();
      }, z.datei.nurLesen)),
      feld("Domain", auswahl(z.schema.domaenen, regel.domain, (v) => {
        regel.domain = v;
        this._markDirty();
      }, z.datei.nurLesen)),
    );
    body.appendChild(zeile);

    // conditions
    body.appendChild(abschnitt("Wenn — alle Bedingungen müssen passen"));
    regel.bedingungen.forEach((b, i) => body.appendChild(this._bedingungZeile(regel.bedingungen, i, regel)));
    const oderBox = document.createElement("div");
    oderBox.className = "de-zeile";
    if (!z.datei.nurLesen) {
      oderBox.append(
        button("+ Bedingung", { onclick: () => { regel.bedingungen.push({ key: "flaeche.belegt", neg: false, art: "ist", wert: true }); this._markDirty(); } }),
        button("+ Oder-Gruppe", { onclick: () => { regel.oder.push({ bedingungen: [{ key: "haus.anwesend", neg: false, art: "ist", wert: true }], oder: [] }); this._markDirty(); } }),
      );
    }
    body.appendChild(oderBox);

    // oder groups
    regel.oder.forEach((gruppe, gi) => {
      const box = document.createElement("div");
      box.className = "de-gruppe";
      const boxKopf = document.createElement("div");
      boxKopf.className = "de-gruppe-kopf";
      boxKopf.appendChild(document.createTextNode(`Zusätzlich: mindestens eine Bedingung aus „Oder“ (Gruppe ${gi + 1})`));
      if (!z.datei.nurLesen) {
        boxKopf.appendChild(button("–", { onclick: () => { regel.oder.splice(gi, 1); this._markDirty(); } }));
      }
      box.appendChild(boxKopf);
      gruppe.bedingungen.forEach((b, i) => box.appendChild(this._bedingungZeile(gruppe.bedingungen, i, gruppe)));
      if (!z.datei.nurLesen) {
        box.appendChild(button("+ Bedingung in Gruppe", { onclick: () => { gruppe.bedingungen.push({ key: "flaeche.lux", neg: false, art: "ist", wert: 50 }); this._markDirty(); } }));
      }
      body.appendChild(box);
    });

    // actions (then)
    body.appendChild(abschnitt("Dann — die Absicht"));
    const domSchema = z.schema.domaenen.find((d) => d.id === regel.domain);
    if (domSchema) {
      for (const feldSchema of domSchema.aktionen) {
        body.appendChild(this._aktionsZeile(regel, feldSchema));
      }
    }
    body.appendChild(
      feld("Begründung (frei, erscheint in Diagnose)", textEingabe(regel.grund, (v) => { regel.grund = v; this._markDirty(); }, "z. B. daemmerung", z.datei.nurLesen)),
    );

    // aufhebung
    const tokens = (z.schema.aufhebung[regel.domain] || [])[0];
    if (tokens || regel.aufhebung) {
      body.appendChild(abschnitt("Aufhebung — optionale Rückkehr"));
      if (!regel.aufhebung) {
        if (!z.datei.nurLesen) {
          body.appendChild(button("+ Aufhebung hinzufügen", { onclick: () => {
            regel.aufhebung = { wenn: [], zurueck: z.schema.aufhebung[regel.domain]?.[0] ?? "offen" };
            this._markDirty();
          } }));
        }
      } else {
        // build the builder-groups once from the raw `wenn`; edits live on
        // the group models themselves so re-renders must not rebuild them
        if (!regel.aufhebung.gruppen) {
          regel.aufhebung.gruppen = (regel.aufhebung.wenn ?? []).map((u) => whenAusRegel(u));
          if (!regel.aufhebung.gruppen.length) regel.aufhebung.gruppen = [{ bedingungen: [], oder: [] }];
        }
        for (const [gi, gruppe] of regel.aufhebung.gruppen.entries()) {
          const box = document.createElement("div");
          box.className = "de-gruppe";
          const boxKopf = document.createElement("div");
          boxKopf.className = "de-gruppe-kopf";
          boxKopf.appendChild(document.createTextNode(gi === 0 ? "Freigeben, wenn:" : "… oder wenn:"));
          if (!z.datei.nurLesen) boxKopf.appendChild(button("–", { onclick: () => { gruppe.bedingungen.length = 0; this._markDirty(); } }));
          box.appendChild(boxKopf);
          gruppe.bedingungen.forEach((b, i) => box.appendChild(this._bedingungZeile(gruppe.bedingungen, i, gruppe)));
          if (!z.datei.nurLesen) box.appendChild(button("+ Bedingung", { onclick: () => { gruppe.bedingungen.push({ key: "sonne.elevation", neg: false, art: "bereich", werte: [0, 5] }); this._markDirty(); } }));
          body.appendChild(box);
        }
        const rueck = document.createElement("div");
        rueck.className = "de-zeile";
        rueck.append(
          feld("Rückkehr", auswahl((z.schema.aufhebung[regel.domain] || ["offen", "zu"]).map((t) => ({ id: t, label: t })), regel.aufhebung.zurueck, (v) => {
            regel.aufhebung.zurueck = v;
            this._markDirty();
          }, z.datei.nurLesen)),
        );
        if (!z.datei.nurLesen) {
          rueck.appendChild(button("Aufhebung entfernen", { class: "de-gefahr", onclick: () => { regel.aufhebung = null; this._markDirty(); } }));
        }
        body.appendChild(rueck);
      }
    }

    karte.appendChild(body);
    return karte;
  }

  _bedingungZeile(sammlung, index, besitzer) {
    const z = this._zustand;
    const b = sammlung[index];
    const zeile = document.createElement("div");
    zeile.className = "de-zeile";
    if (b.roh) {
      const chip2 = document.createElement("span");
      chip2.className = "de-chip-status";
      chip2.textContent = "erweiterte Bedingung (YAML): " + JSON.stringify(b.roh);
      zeile.appendChild(chip2);
      if (!z.datei.nurLesen) zeile.appendChild(win("🗑", () => { sammlung.splice(index, 1); this._markDirty(); }));
      return zeile;
    }
    const fakta = z.schema.fakten;
    const faktSel = document.createElement("select");
    for (const bereich of ["flaeche", "haus"]) {
      const og = document.createElement("optgroup");
      og.label = bereich === "flaeche" ? "Raum" : "Haus / Sonne / Wetter";
      for (const f of fakta.filter((x) => x.scope === bereich)) og.appendChild(new Option(f.label, f.key));
      faktSel.appendChild(og);
    }
    faktSel.value = b.key;
    if (!faktSel.value) faktSel.value = "flaeche.belegt";
    faktSel.disabled = !!z.datei.nurLesen;
    faktSel.addEventListener("change", () => {
      const schema = schemaFuer(b.key = faktSel.value, z.schema);
      b.neg = false;
      delete b.wert; delete b.werte; delete b.op; delete b.bound;
      this._sinnvolleVoreinstellung(b, schema);
      this._markDirty();
    });
    zeile.appendChild(faktSel);

    const schema = schemaFuer(b.key, z.schema);
    if (!schema) return zeile;

    // operator selection depends on the fact type
    const ops = operatorenFuer(schema);
    if (ops.length > 1 || ops[0] !== "ist") {
      const opSel = document.createElement("select");
      for (const op of ops) opSel.appendChild(new Option(OPERATOR_LABEL[op] ?? op, op));
      opSel.value = b.art === "bereich" ? "zwischen" : b.art === "liste" ? "in" : b.art === "vergleich" ? b.op : "ist";
      opSel.disabled = !!z.datei.nurLesen;
      opSel.addEventListener("change", () => {
        const op = opSel.value;
        if (op === "zwischen") { b.art = "bereich"; b.werte = b.werte ?? [0, 10]; }
        else if (op === "in") { b.art = "liste"; b.werte = []; }
        else if (op === "ist") { b.art = "ist"; b.wert = schemaFuer(b.key, z.schema).typ === "bool" ? true : ""; }
        else { b.art = "vergleich"; b.op = op; b.wert = b.wert ?? (schemaFuer(b.key, z.schema).typ === "bool" ? true : 0); }
        this._markDirty();
      });
      zeile.appendChild(opSel);
    }

    zeile.appendChild(this._wertSteuerung(b, schema));

    if (schema.helper && !z.datei.nurLesen) {
      zeile.appendChild(
        button(schema.helper === "azimut" ? "Sonnenkompass" : "Sonnenhöhe-Presets", {
          class: "de-dialog-punkt",
          onclick: () => this._sonnenHelfer(b, schema),
        }),
      );
    }
    const neg = document.createElement("label");
    neg.className = "de-neg";
    const kbox = document.createElement("input");
    kbox.type = "checkbox";
    kbox.checked = !!b.neg;
    kbox.disabled = !!z.datei.nurLesen;
    kbox.addEventListener("change", () => { b.neg = kbox.checked; this._markDirty(); });
    neg.append(kbox, document.createTextNode(" nicht"));
    zeile.appendChild(neg);
    if (!z.datei.nurLesen) zeile.appendChild(win("🗑", () => { sammlung.splice(index, 1); this._markDirty(); }));
    return zeile;
  }

  _wertSteuerung(b, schema) {
    const um = document.createElement("span");
    um.className = "de-zeile";
    const nurLesen = !!this._zustand.datei.nurLesen;
    if (schema.typ === "bool") {
      const sel = document.createElement("select");
      sel.append(new Option("ja", "1"), new Option("nein", "0"));
      sel.value = (b.art === "ist" ? b.wert : true) ? "1" : "0";
      sel.disabled = nurLesen;
      sel.addEventListener("change", () => { b.art = "ist"; b.wert = sel.value === "1"; this._markDirty(); });
      um.appendChild(sel);
      return um;
    }
    if (schema.typ === "modus" || schema.typ === "klasse" || schema.typ === "liste") {
      const optionen = schema.typ === "modus" ? this._zustand.schema.modi : schema.optionen || [];
      if (b.art === "bereich" || b.art === "vergleich") {
        // fact switched to an enum type — reset the matcher
        b.art = "liste"; b.werte = [];
      }
      b.art = "liste";
      b.werte = b.werte ?? [];
      const chips = document.createElement("div");
      chips.className = "de-chips";
      for (const opt of optionen) {
        const label = document.createElement("label");
        label.className = b.werte.includes(opt) ? "aktiv" : "";
        const box = document.createElement("input");
        box.type = "checkbox";
        box.checked = b.werte.includes(opt);
        box.disabled = nurLesen;
        box.addEventListener("change", () => {
          if (box.checked) b.werte.push(opt); else b.werte = b.werte.filter((x) => x !== opt);
          this._markDirty();
        });
        label.append(box, document.createTextNode(opt));
        chips.appendChild(label);
      }
      um.appendChild(chips);
      return um;
    }
    if (schema.typ === "text") {
      const feld = textEingabe(b.wert ?? "", (v) => { b.art = "ist"; b.wert = v; this._markDirty(); }, "Wert", nurLesen);
      um.appendChild(feld);
      return um;
    }
    // numeric (zahl / grad)
    if (b.art === "bereich") {
      const lo = zahlEingabe(b.werte[0], (v) => { b.werte[0] = v; this._markDirty(); }, schema, nurLesen, "von");
      const hi = zahlEingabe(b.werte[1], (v) => { b.werte[1] = v; this._markDirty(); }, schema, nurLesen, "bis");
      um.append(lo, document.createTextNode("–"), hi);
      return um;
    }
    if (b.art === "liste") {
      b.art = "ist";
    }
    if (b.art === "ist") {
      if (schema.typ === "grad" || schema.typ === "zahl") {
        um.append(zahlEingabe(b.wert ?? 0, (v) => { b.wert = v; this._markDirty(); }, schema, nurLesen));
      } else {
        um.append(textEingabe(String(b.wert ?? ""), (v) => { b.wert = v; this._markDirty(); }, "Wert", nurLesen));
      }
      return um;
    }
    // vergleich
    const boundBox = document.createElement("label");
    boundBox.className = "de-neg";
    const kbox = document.createElement("input");
    kbox.type = "checkbox";
    kbox.checked = !!b.bound;
    kbox.disabled = nurLesen;
    kbox.addEventListener("change", () => { b.bound = kbox.checked; this._markDirty(); });
    boundBox.append(kbox, document.createTextNode("Schwelle"));
    if (b.bound) {
      um.append(boundBox, textEingabe(String(b.wert ?? ""), (v) => { b.wert = v; this._markDirty(); }, "lux_min", nurLesen));
    } else {
      um.append(boundBox, zahlEingabe(b.wert ?? 0, (v) => { b.wert = v; this._markDirty(); }, schema, nurLesen));
    }
    return um;
  }

  _aktionsZeile(regel, feldSchema) {
    const z = this._zustand;
    const nurLesen = !!z.datei.nurLesen;
    const zeile = document.createElement("div");
    zeile.className = "de-zeile";
    const aktiv = Object.prototype.hasOwnProperty.call(regel.dann, feldSchema.key);
    if (feldSchema.typ !== "bool") {
      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = aktiv;
      box.disabled = nurLesen;
      box.addEventListener("change", () => {
        if (box.checked) regel.dann[feldSchema.key] = feldSchema.optionen ? feldSchema.optionen[0] : Number(feldSchema.min ?? 0);
        else delete regel.dann[feldSchema.key];
        this._markDirty();
      });
      zeile.appendChild(box);
    }
    zeile.appendChild(labelText(feldSchema.label));
    if (!aktiv && feldSchema.typ !== "bool") return zeile;
    if (feldSchema.typ === "bool") {
      const sel = document.createElement("select");
      sel.append(new Option("an", "1"), new Option("aus", "0"));
      sel.value = regel.dann[feldSchema.key] ? "1" : "0";
      sel.disabled = nurLesen;
      sel.addEventListener("change", () => { regel.dann[feldSchema.key] = sel.value === "1"; this._markDirty(); });
      zeile.appendChild(sel);
    } else if (feldSchema.optionen) {
      const sel = document.createElement("select");
      for (const opt of feldSchema.optionen) sel.appendChild(new Option(opt, opt));
      sel.value = regel.dann[feldSchema.key];
      sel.disabled = nurLesen;
      sel.addEventListener("change", () => { regel.dann[feldSchema.key] = sel.value; this._markDirty(); });
      zeile.appendChild(sel);
    } else if (feldSchema.typ === "text") {
      zeile.appendChild(textEingabe(String(regel.dann[feldSchema.key] ?? ""), (v) => { regel.dann[feldSchema.key] = v; this._markDirty(); }, "…", nurLesen));
    } else {
      zeile.appendChild(zahlEingabe(Number(regel.dann[feldSchema.key] ?? 0), (v) => { regel.dann[feldSchema.key] = v; this._markDirty(); }, feldSchema, nurLesen));
    }
    return zeile;
  }

  _sinnvolleVoreinstellung(b, schema) {
    if (!schema) return;
    if (schema.typ === "bool") { b.art = "ist"; b.wert = true; }
    else if (["modus", "klasse", "liste"].includes(schema.typ)) { b.art = "liste"; b.werte = []; }
    else if (schema.helper === "azimut") { b.art = "bereich"; b.werte = [90, 180]; }
    else if (schema.typ === "grad" || schema.typ === "zahl") { b.art = "bereich"; b.werte = [0, 10]; }
    else { b.art = "ist"; b.wert = ""; }
  }

  _sonnenHelfer(b, schema) {
    const aktuell = b.art === "bereich" ? b.werte : undefined;
    sonnenDialog(this._hass, {
      art: schema.helper,
      aktuell,
      onUbernehmen: (ergebnis) => {
        if (typeof ergebnis === "object" && ergebnis.art === "oder") {
          const regel = this._aktuelleRegelFuer(b);
          if (regel && regel.oder.length) {
            this._zeige({ art: "fehler", text: "Diese Regel hat bereits Oder-Gruppen — ein über Nord hinweglaufender Sektor braucht eine Regel ohne Oder-Gruppen." });
            return;
          }
          if (regel) {
            const i = regel.bedingungen.indexOf(b);
            if (i >= 0) regel.bedingungen.splice(i, 1);
            for (const gruppe of ergebnis.gruppen) regel.oder.push({ bedingungen: gruppe.map((g) => ({ ...g, neg: false, art: "vergleich" })), oder: [] });
          }
        } else {
          b.art = "bereich";
          b.werte = Array.isArray(ergebnis) ? ergebnis : ergebnis.werte;
        }
        this._markDirty();
      },
    });
  }

  _aktuelleRegelFuer(b) {
    for (const regel of this._zustand.datei?.regeln || []) {
      if (regel.bedingungen.includes(b)) return regel;
    }
    return null;
  }

  // ------------------------------------------------------------- actions ---
  _regelHinzufuegen() {
    const z = this._zustand;
    z.datei.regeln.push({
      id: `neue-regel-${z.datei.regeln.length + 1}`,
      domain: "licht",
      scope: "flaeche",
      bedingungen: [{ key: "flaeche.belegt", neg: false, art: "ist", wert: true }],
      oder: [],
      dann: {},
      grund: "",
      aufhebung: null,
      extra: {},
    });
    this._markDirty();
  }

  _regellVerruecken(index, richtung) {
    const regeln = this._zustand.datei.regeln;
    const [regel] = regeln.splice(index, 1);
    regeln.splice(index + richtung, 0, regel);
    this._markDirty();
  }

  _regelKopieren(index) {
    const regeln = this._zustand.datei.regeln;
    const kopie = JSON.parse(JSON.stringify(regeln[index]));
    kopie.id = `${kopie.id}-kopie`;
    regeln.splice(index + 1, 0, kopie);
    this._markDirty();
  }

  async _neueDatei() {
    const name = window.prompt("Dateiname (endet auf .yaml):", "mein-regelwerk.yaml");
    if (!name) return;
    this._zustand.datei = { name, regeln: [], fehler: [], neu: true, nurLesen: false, text: "" };
    this._zustand.expert = false;
    this._zustand.dirty = true;
    this._zeige(null);
    this._leben();
  }

  async _dateiWaehlen(wert) {
    if (!wert) { this._zustand.datei = null; this._leben(); return; }
    const nurLesen = wert.startsWith("!");
    const name = nurLesen ? wert.slice(1) : wert;
    const resp = await this._api(`ruleset/${encodeURIComponent(name)}`);
    if (!resp.ok) {
      this._zeige({ art: "fehler", text: resp.daten?.message || "Datei konnte nicht geladen werden." });
      return;
    }
    this._zustand.datei = {
      name: resp.daten.datei,
      regeln: (resp.daten.regeln || []).map(regelAusRaw),
      fehler: resp.daten.fehler || [],
      text: resp.daten.text,
      neu: false,
      nurLesen: nurLesen || resp.daten.nur_lesen,
    };
    this._zustand.expert = false;
    this._zustand.dirty = false;
    this._zeige(null);
    this._leben();
  }

  async _dateiLoeschen() {
    const z = this._zustand;
    if (!z.datei || z.datei.nurLesen) return;
    if (!window.confirm(`${z.datei.name} wirklich löschen?`)) return;
    const resp = await this._api(`ruleset/${encodeURIComponent(z.datei.name)}`, { method: "DELETE" });
    if (!resp.ok) {
      this._zeige({ art: "fehler", text: resp.daten?.message || "Löschen fehlgeschlagen." });
      return;
    }
    z.datei = null;
    z.dirty = false;
    await this._dateienLaden();
    this._zeige({ art: "ok", text: "Datei gelöscht — Regeln neu geladen." });
    this._leben();
  }

  async _kopieren() {
    const z = this._zustand;
    const namen = z.dateien.hausintern.map((d) => d.datei);
    if (!namen.length) return;
    const quelle = window.prompt(`Welches hausinterne Regelwerk kopieren?\n${namen.join("\n")}`, namen[0]);
    if (!quelle) return;
    const resp = await this._api(`ruleset/${encodeURIComponent(quelle)}`);
    if (!resp.ok) return;
    const ziel = (window.prompt("Als neue Datei speichern unter:", "kopie-" + quelle) || "").trim();
    if (!ziel) return;
    z.datei = {
      name: ziel.endsWith(".yaml") ? ziel : `${ziel}.yaml`,
      regeln: (resp.daten.regeln || []).map(regelAusRaw),
      fehler: [],
      text: "",
      neu: true,
      nurLesen: false,
    };
    z.dirty = true;
    this._zeige(null);
    this._leben();
  }

  async _speichern() {
    const z = this._zustand;
    if (!z.datei || z.datei.nurLesen) return;
    let body;
    if (z.expert) body = { text: z.expertText };
    else body = { regeln: z.datei.regeln.map(rawAusRegel) };
    const resp = await this._api(`ruleset/${encodeURIComponent(z.datei.name)}`, {
      method: "POST",
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      const fehler = resp.daten?.fehler || [resp.daten?.message || "Unbekannter Fehler"];
      this._zeige({ art: "fehler", text: "Nicht gespeichert — " + fehler.join(" · ") });
      this._leben();
      return;
    }
    z.datei.neu = false;
    z.datei.text = resp.daten.text;
    z.dirty = false;
    if (z.expert) {
      // text mode saved — reparse into the builder model
      const neu = await this._api(`ruleset/${encodeURIComponent(z.datei.name)}`);
      if (neu.ok) {
        z.datei.regeln = (neu.daten.regeln || []).map(regelAusRaw);
        z.datei.text = neu.daten.text;
      }
    }
    await this._dateienLaden();
    this._zeige({ art: "ok", text: "Gespeichert und aktiv." });
    this._leben();
  }
}

// ---------------------------------------------------------------------------
// small DOM helpers
// ---------------------------------------------------------------------------
const OPERATOR_LABEL = {
  ist: "ist",
  ungleich: "ist nicht",
  ueber: "größer als",
  ueber_gleich: "größer/gleich",
  unter: "kleiner als",
  unter_gleich: "kleiner/gleich",
  zwischen: "zwischen",
};

function schemaFuer(key, schema) {
  return schema.fakten.find((f) => f.key === key);
}

function operatorenFuer(schema) {
  if (schema.typ === "bool" || ["modus", "klasse", "liste"].includes(schema.typ)) return ["ist"];
  if (schema.typ === "text") return ["ist", "ungleich"];
  return ["ist", "ungleich", "ueber", "ueber_gleich", "unter", "unter_gleich", "zwischen"];
}

function button(text, { onclick, class: kls } = {}) {
  const b = document.createElement("button");
  b.textContent = text;
  if (kls) b.className = kls;
  if (onclick) b.addEventListener("click", onclick);
  return b;
}

function win(text, onclick, titel = "") {
  const b = button(text, { onclick, class: "de-win" });
  if (!onclick) { b.disabled = true; b.style.opacity = 0.35; }
  if (titel) b.title = titel;
  return b;
}

function chip(text) {
  const s = document.createElement("span");
  s.className = "de-chip-status";
  s.textContent = text;
  return s;
}

function hinweis(text) {
  const p = document.createElement("p");
  p.className = "de-hinweis";
  p.textContent = text;
  return p;
}

function abschnitt(text) {
  const d = document.createElement("div");
  d.className = "de-abschnitt";
  d.textContent = text;
  return d;
}

function labelText(text) {
  const l = document.createElement("label");
  l.textContent = text;
  return l;
}

function feld(label, steuerung, steuerung2) {
  const wrap = document.createElement("div");
  wrap.className = "de-zeile";
  wrap.append(labelText(label), steuerung);
  if (steuerung2) wrap.appendChild(steuerung2);
  return wrap;
}

function textEingabe(wert, onChange, platz, deaktiviert) {
  const f = document.createElement("input");
  f.type = "text";
  f.value = wert ?? "";
  f.placeholder = platz || "";
  f.disabled = !!deaktiviert;
  f.addEventListener("change", () => onChange(f.value));
  return f;
}

function zahlEingabe(wert, onChange, schema, deaktiviert) {
  const f = document.createElement("input");
  f.type = "number";
  f.value = Number.isFinite(wert) ? wert : 0;
  if (schema.min !== undefined) f.min = schema.min;
  if (schema.max !== undefined) f.max = schema.max;
  if (schema.step) f.step = schema.step;
  f.disabled = !!deaktiviert;
  f.addEventListener("change", () => onChange(Number(f.value)));
  return f;
}

function auswahl(optionen, wert, onChange, deaktiviert) {
  const sel = document.createElement("select");
  for (const o of optionen) sel.appendChild(new Option(o.label ?? o.id, o.id));
  sel.value = wert;
  sel.disabled = !!deaktiviert;
  sel.addEventListener("change", () => onChange(sel.value));
  return sel;
}

customElements.define("dynamic-environment-editor", DynamicEnvironmentEditor);

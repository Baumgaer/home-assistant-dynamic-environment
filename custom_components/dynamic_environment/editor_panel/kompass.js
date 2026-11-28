// Sun compass dialog for the Dynamic Environment rule editor.
//
// Solves the "I have no compass, which way does my window face?" problem:
// the user drags a facade needle (or picks one of eight directions) and the
// dialog turns it into a sun-azimuth matcher for the rule — including the
// wrap-around case, which the DSL expresses as an `oder` pair.
//
// Pure DOM/SVG, no dependencies, no build step. German-first UI strings.

const RAD = Math.PI / 180;

const RICHTUNGEN = [
  ["Norden", 0],
  ["Nordost", 45],
  ["Osten", 90],
  ["Südost", 135],
  ["Süden", 180],
  ["Südwest", 225],
  ["Westen", 270],
  ["Nordwest", 315],
];

function richtungsName(az) {
  const names = [
    "Norden", "Nordost", "Osten", "Südost", "Süden", "Südwest",
    "Westen", "Nordwest", "Norden",
  ];
  return names[Math.round((((az % 360) + 360) % 360) / 45)];
}

// --- solar geometry (NOAA approximation, good to well under a degree) ----
function sonnenStand(latDeg, tag) {
  const start = new Date(tag.getFullYear(), tag.getMonth(), tag.getDate());
  const yearStart = new Date(tag.getFullYear(), 0, 0);
  const dayOfYear = Math.floor((start - yearStart) / 86400000);
  const decl =
    23.45 * Math.sin(RAD * ((360 * (284 + dayOfYear)) / 365));
  const lat = latDeg * RAD;
  const points = [];
  for (let min = 0; min <= 24 * 60; min += 10) {
    const hour = min / 60;
    const h = 15 * (hour - 12); // hour angle, solar time
    const hR = h * RAD;
    const sinEl =
      Math.sin(lat) * Math.sin(decl * RAD) +
      Math.cos(lat) * Math.cos(decl * RAD) * Math.cos(hR);
    const el = Math.asin(Math.max(-1, Math.min(1, sinEl))) / RAD;
    const az =
      (((180 +
        Math.atan2(
          Math.sin(hR),
          Math.cos(hR) * Math.sin(lat) - Math.tan(decl * RAD) * Math.cos(lat),
        ) /
          RAD) %
        360) +
        360) %
      360;
    points.push({ hour, el, az });
  }
  return points;
}

// direct light on a facade whose normal faces `azFacade`: sun within ±breite
// of the normal and above the horizon.
function beschienenPunkte(punkte, azFacade, breite) {
  return punkte.filter(
    (p) =>
      p.el > 2 &&
      Math.abs((((p.az - azFacade + 540) % 360) - 180)) < breite,
  );
}

function zeitLabel(hour) {
  const h = Math.floor(hour);
  const m = Math.round((hour - h) * 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

const HOEHE_PRESETS = [
  ["Tiefe Winter- / Abendsonne", 0, 20],
  ["Frühling / Herbst", 20, 45],
  ["Hochsommer mittags", 45, 75],
  ["Fast über Kopf", 60, 90],
];

const SVG_NS = "http://www.w3.org/2000/svg";

function el(name, attrs = {}, ...kids) {
  const node =
    name === "div" || name === "span" || name === "button" || name === "p" ||
    name === "label" || name === "small" || name === "h3" || name === "input" ||
    name === "select" || name === "option"
      ? document.createElement(name)
      : document.createElementNS(SVG_NS, name);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (k === "class") node.setAttribute("class", v);
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const kid of kids) if (kid) node.appendChild(kid);
  return node;
}

export function sonnenDialog(hass, { art, aktuell, onUbernehmen }) {
  // art: "azimut" | "sonnenhoehe"; aktuell: current value to prefill
  const overlay = el("div", { class: "de-overlay" });
  const card = el("div", { class: "de-dialog" });
  overlay.appendChild(card);

  const close = () => overlay.remove();
  overlay.addEventListener("pointerdown", (ev) => {
    if (ev.target === overlay) close();
  });

  if (art === "sonnenhoehe") {
    bauHohenDialog(card, aktuell, onUbernehmen, close);
  } else {
    bauAzimutDialog(hass, card, aktuell, onUbernehmen, close);
  }
  document.body.appendChild(overlay);
  return close;
}

function kopf(card, titel, untertitel) {
  card.appendChild(
    el(
      "div",
      { class: "de-dialog-kopf" },
      el("h3", { text: titel }),
      el("small", { text: untertitel }),
    ),
  );
}

function fuss(card, onOk, close) {
  const zeile = el("div", { class: "de-dialog-fuss" });
  const ok = el("button", { class: "de-ok", text: "Übernehmen", onclick: onOk });
  const abbruch = el("button", { class: "de-abbruch", text: "Abbrechen", onclick: close });
  zeile.append(abbruch, ok);
  card.appendChild(zeile);
  return ok;
}

function bauHohenDialog(card, aktuell, onUbernehmen, close) {
  kopf(card, "Sonnenstand · Höhe", "Vereinfachung für Blend- und Beschattungsregeln");
  const presets = el("div", { class: "de-presets" });
  let lo = (aktuell && aktuell[0]) ?? 10;
  let hi = (aktuell && aktuell[1]) ?? 45;
  const loInput = el("input", { type: "number", min: "-20", max: "90", step: "1" });
  const hiInput = el("input", { type: "number", min: "-20", max: "90", step: "1" });
  loInput.value = lo;
  hiInput.value = hi;
  for (const [label, a, b] of HOEHE_PRESETS) {
    presets.appendChild(
      el("button", {
        class: "de-chip",
        text: `${label} (${a}–${b}°)`,
        onclick: () => {
          loInput.value = a;
          hiInput.value = b;
        },
      }),
    );
  }
  const zeile = el("div", { class: "de-zeile" },
    el("label", { text: "von (°)" }), loInput, el("label", { text: "bis (°)" }), hiInput);
  card.appendChild(el("div", {}, presets, zeile,
    el("small", { text: "Tipp: 0–20° ist die tiefstehende Sonne, die blendet — gegen sie helfen Rolladen-Regeln am wirksamsten." })));
  fuss(card, () => {
    onUbernehmen([Number(loInput.value), Number(hiInput.value)]);
    close();
  }, close);
}

function bauAzimutDialog(hass, card, aktuell, onUbernehmen, close) {
  kopf(
    card,
    "Wonach zeigt Ihre Fassade?",
    "Zeiger ziehen oder Richtung wählen — kein Kompass nötig. Die Bahn zeigt die Sonne heute an Ihrem Standort.",
  );

  const lat = hass.config.latitude ?? 50;
  const now = new Date();
  const bahn = sonnenStand(lat, now);

  let azFacade = (aktuell && ((aktuell[0] + aktuell[1]) / 2)) ?? 180; // default Süd
  let breite = 45; // Hauptseite; 90 = beide Seiten der Wand

  const R = 130;
  const CX = 150;
  const CY = 150;
  const polar = (az, elv) => {
    const r = R * (1 - Math.max(0, Math.min(90, elv)) / 90);
    return [CX + r * Math.sin(az * RAD), CY - r * Math.cos(az * RAD)];
  };

  const svg = el("svg", { viewBox: "0 0 300 300", class: "de-kompass" });

  // dial plate + ticks + cardinal labels
  svg.appendChild(el("circle", { cx: CX, cy: CY, r: R + 12, class: "de-platte" }));
  for (let grad = 0; grad < 360; grad += 15) {
    const [x1, y1] = polar(grad, 0);
    const [x2, y2] = [
      CX + (R + 9) * Math.sin(grad * RAD),
      CY - (R + 9) * Math.cos(grad * RAD),
    ];
    svg.appendChild(el("line", { x1, y1, x2, y2, class: grad % 45 === 0 ? "de-tick-gross" : "de-tick" }));
  }
  for (const [name, grad] of [["N", 0], ["O", 90], ["S", 180], ["W", 270]]) {
    const [x, y] = polar(grad, -16);
    svg.appendChild(el("text", { x, y, class: "de-kardinal", "text-anchor": "middle", "dominant-baseline": "middle", text: name }));
  }

  // today's sun path (above horizon only)
  let pfad = "";
  let offen = false;
  for (const p of bahn) {
    const [x, y] = polar(p.az, Math.max(p.el, 0));
    if (p.el >= 0) {
      pfad += `${offen ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
      offen = true;
    } else offen = false;
  }
  svg.appendChild(el("path", { d: pfad, class: "de-sonnenbahn" }));

  // hour dots on the path
  for (const stunde of [6, 9, 12, 15, 18, 21]) {
    const p = bahn.find((b) => Math.abs(b.hour - stunde) < 0.09);
    if (p && p.el > 0) {
      const [x, y] = polar(p.az, p.el);
      svg.appendChild(el("circle", { cx: x, cy: y, r: 2.5, class: "de-stunde" }));
    }
  }

  // lit wedge of the facade
  const wedge = el("path", { class: "de-keil" });
  svg.appendChild(wedge);
  const needle = el("g", { class: "de-zeiger" });
  const needleLine = el("line", { x1: CX, y1: CY, x2: CX, y2: CY - R, class: "de-nadel" });
  const needleTip = el("circle", { cx: CX, cy: CY - R, r: 9, class: "de-griff" });
  needle.append(needleLine, needleTip);
  svg.appendChild(needle);

  // live sun position from sun.sun
  const live = el("circle", { r: 7, class: "de-sonne" });
  const liveLabel = el("text", { class: "de-sonnen-label", "text-anchor": "middle" });
  svg.append(live, liveLabel);

  function updateLive() {
    const s = hass.states && hass.states["sun.sun"];
    if (!s || !s.attributes) return;
    const elv = Number(s.attributes.elevation);
    const az = Number(s.attributes.azimuth);
    if (Number.isNaN(elv) || Number.isNaN(az)) return;
    if (elv > 0) {
      const [x, y] = polar(az, elv);
      live.setAttribute("cx", x);
      live.setAttribute("cy", y);
      live.style.opacity = 1;
      liveLabel.setAttribute("x", Math.max(60, Math.min(240, x)));
      liveLabel.setAttribute("y", Math.max(20, y - 12));
      liveLabel.textContent = `Jetzt ${Math.round(elv)}° über ${Math.round(az)}°`;
    } else {
      live.style.opacity = 0;
      liveLabel.setAttribute("x", CX);
      liveLabel.setAttribute("y", 16);
      liveLabel.textContent = "Die Sonne steht gerade unter dem Horizont";
    }
  }

  const info = el("div", { class: "de-info" });

  function update() {
    const [tx, ty] = [
      CX + R * Math.sin(azFacade * RAD),
      CY - R * Math.cos(azFacade * RAD),
    ];
    needleLine.setAttribute("x2", tx);
    needleLine.setAttribute("y2", ty);
    needleTip.setAttribute("cx", tx);
    needleTip.setAttribute("cy", ty);
    // wedge between azFacade ± breite at the rim
    const a1 = azFacade - breite;
    const a2 = azFacade + breite;
    const [x1, y1] = polar(a1, 0);
    const [x2, y2] = polar(a2, 0);
    const gross = 2 * breite > 180 ? 1 : 0;
    wedge.setAttribute(
      "d",
      `M${CX} ${CY} L${x1} ${y1} A${R} ${R} 0 ${gross} 1 ${x2} ${y2} Z`,
    );
    const treffer = beschienenPunkte(bahn, azFacade, breite);
    const names = richtungsName(azFacade);
    let text = `Fassade zeigt: ${Math.round(azFacade)}° (${names}) · erfasster Sektor ±${breite}°`;
    if (treffer.length) {
      const von = treffer[0].hour;
      const bis = treffer[treffer.length - 1].hour;
      const maxEl = Math.max(...treffer.map((p) => p.el));
      text += ` — heute direkt beschienen ca. ${zeitLabel(von)}–${zeitLabel(bis)} Uhr, max ${Math.round(maxEl)}°`;
    } else {
      text += " — heute ohne direkte Sonneneinstrahlung";
    }
    info.textContent = text;
    updateLive();
  }

  // pointer drag on the dial
  let zog = false;
  const setzeAusZeiger = (ev) => {
    const rect = svg.getBoundingClientRect();
    const x = ((ev.clientX - rect.left) / rect.width) * 300 - CX;
    const y = CY - ((ev.clientY - rect.top) / rect.height) * 300;
    azFacade = (Math.atan2(x, y) / RAD + 360) % 360;
    azFacade = Math.round(azFacade / 5) * 5 % 360;
    update();
  };
  svg.addEventListener("pointerdown", (ev) => {
    zog = true;
    svg.setPointerCapture(ev.pointerId);
    setzeAusZeiger(ev);
  });
  svg.addEventListener("pointermove", (ev) => zog && setzeAusZeiger(ev));
  svg.addEventListener("pointerup", () => (zog = false));

  const richtungsZeile = el("div", { class: "de-presets" });
  for (const [name, grad] of RICHTUNGEN) {
    richtungsZeile.appendChild(
      el("button", {
        class: "de-chip",
        text: name,
        onclick: () => {
          azFacade = grad;
          update();
        },
      }),
    );
  }
  const breiteZeile = el("div", { class: "de-zeile" });
  const funkRadio = (wert, standard) =>
    el("label", { class: "de-radio" },
      el("input", {
        type: "radio", name: "de-breite", checked: standard === true,
        onclick: () => { breite = wert; update(); },
      }),
      document.createTextNode(wert === 45 ? "nur Hauptseite (±45°)" : "beide Wandseiten (±90°)"),
    );
  breiteZeile.append(el("small", { text: "Erfassung:" }), funkRadio(45, true), funkRadio(90));

  card.append(
    el("div", { class: "de-kompass-zeile" }, svg, el("div", { class: "de-rechts" }, info, richtungsZeile, breiteZeile,
      el("small", { text: "Die Sonne wandert über der Kompassrose im Uhrzeigersinn: Osten ↑ links unten … Süden … Westen. Ein Sektor, der über Norden hinausragt, wird automatisch als Oder-Bedingung (über/unter) geschrieben." }))),
  );

  update();

  fuss(card, () => {
    let lo = azFacade - breite;
    let hi = azFacade + breite;
    if (lo >= 0 && hi <= 360) {
      onUbernehmen({ art: "zwischen", werte: [mod360(lo), mod360(hi)] });
    } else {
      // wrap over north: split into azimut >= lo' ODER azimut <= hi'
      const a = lo < 0 ? lo + 360 : lo;
      const b = hi > 360 ? hi - 360 : hi;
      onUbernehmen({
        art: "oder",
        gruppen: [
          [{ key: "sonne.azimut", op: "ueber_gleich", wert: mod360(a) }],
          [{ key: "sonne.azimut", op: "unter_gleich", wert: mod360(b) }],
        ],
      });
    }
    close();
  }, close);
}

function mod360(w) {
  return ((Math.round(w * 10) / 10) % 360 + 360) % 360;
}

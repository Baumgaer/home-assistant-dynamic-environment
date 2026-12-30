// Sun compass dialog for the Dynamic Environment rule editor.
//
// Solves the "I have no compass, which way does my window face?" problem:
// the user drags a facade needle (or picks one of eight directions) and the
// dialog turns it into a sun-azimuth matcher for the rule — including the
// wrap-around case, which the DSL expresses as an `or` pair.
//
// Pure DOM/SVG, no dependencies, no build step. English-first UI strings.

const RAD = Math.PI / 180;

const DIRECTIONS = [
    ["North", 0],
    ["Northeast", 45],
    ["East", 90],
    ["Southeast", 135],
    ["South", 180],
    ["Southwest", 225],
    ["West", 270],
    ["Northwest", 315],
];

function directionName(az) {
    const names = [
        "North", "Northeast", "East", "Southeast", "South", "Southwest",
        "West", "Northwest", "North",
    ];
    return names[Math.round((((az % 360) + 360) % 360) / 45)];
}

// --- solar geometry (NOAA approximation, good to well under a degree) ----
function sonnenStand(latDeg, date) {
    const start = new Date(date.getFullYear(), date.getMonth(), date.getDate());
    const yearStart = new Date(date.getFullYear(), 0, 0);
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

// direct light on a facade whose normal faces `facadeAz`: sun within ±halfWidth
// of the normal and above the horizon.
function litPoints(points, facadeAz, halfWidth) {
    return points.filter(
        (p) =>
            p.el > 2 &&
      Math.abs((((p.az - facadeAz + 540) % 360) - 180)) < halfWidth,
    );
}

function timeLabel(hour) {
    const h = Math.floor(hour);
    const m = Math.round((hour - h) * 60);
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

const ELEVATION_PRESETS = [
    ["winter", "Deep winter / evening sun", 0, 20],
    ["midyear", "Spring / autumn", 20, 45],
    ["noon", "Midsummer noon", 45, 75],
    ["overhead", "Nearly overhead", 60, 90],
];

const SVG_NS = "http://www.w3.org/2000/svg";

// el() builds real HTML for every tag except the SVG set below — a plain
// createElement("summary") inside <details> would otherwise become an SVG
// element that <details> ignores (Chrome then shows its default "Details")
const SVG_TAGS = new Set(["svg", "path", "circle", "line", "g", "text", "rect", "polyline", "ellipse"]);

export function el(name, attrs = {}, ...kids) {
    const node = SVG_TAGS.has(name)
        ? document.createElementNS(SVG_NS, name)
        : document.createElement(name);
    for (const [k, v] of Object.entries(attrs)) {
        if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
        else if (k === "class") node.setAttribute("class", v);
        else if (k === "text") node.textContent = v;
        // these live as DOM properties: setAttribute("checked", false) would
        // set the attribute at all — and an attribute is always "checked"
        else if (k === "checked" || k === "disabled" || k === "selected" || k === "value")
            node[k] = v;
        else node.setAttribute(k, v);
    }
    for (const kid of kids) if (kid) node.appendChild(kid);
    return node;
}

// Native HA icon: ha-icon renders Home Assistant's bundled MDI set (24 px,
// currentColor) inside the panel's shadow DOM. Names that are not "mdi:…"
// stay plain text, so call sites can pass either.
// Any "<collection>:<name>" goes to <ha-icon>: MDI, the FontAwesome
// webfonts and every icon set the frontend has registered — installed
// packs like "phu:" render exactly as they do in HA's own cards.
// Strings without a collection prefix stay plain text, which keeps
// every call site that passes labels working unchanged.
export function icon(name, cls) {
    if (typeof name === "string" && /^[a-z][a-z0-9-]*:\S+$/i.test(name)) {
        const i = document.createElement("ha-icon");
        i.setAttribute("icon", name);
        i.className = cls || "de-icon";
        return i;
    }
    return el("span", { class: cls, text: name ?? "" });
}

// The adoption button's glyph (D-2026-164, glyph per household request):
// the eyedropper — HA's own icon for "take the value that is right here".
export function grabIcon() {
    return icon("mdi:eyedropper", "de-icon");
}

// the live sun as the dialogs' adoptable witness: NaN when sun.sun speaks
// no numbers (the eyedroppers stay home then)
function sunReading(hass, attr) {
    const s = hass && hass.states && hass.states["sun.sun"];
    if (!s || !s.attributes) return NaN;
    return Number(s.attributes[attr]);
}

// Button whose leading glyph is a native icon — replaceChildren keeps icon
// and label in sync on buttons whose state flips (the phone-compass toggle).
export function buttonLabel(btn, iconName, text) {
    btn.replaceChildren(icon(iconName), document.createTextNode(text));
}

export function sunDialog(hass, { kind, current, onApply, t }) {
    // kind: "azimuth" | "sun_elevation"; current: current value to prefill;
    // t: optional translator (key, englishFallback) — the panel passes its
    // fetched editor.* catalogue so the dialogs follow the HA language.
    const tt = (key, fallback) => (t ? t(key, fallback) : fallback);
    const overlay = el("div", { class: "de-overlay" });
    const card = el("div", { class: "de-dialog" });
    overlay.appendChild(card);

    const close = () => overlay.remove();
    overlay.addEventListener("pointerdown", (ev) => {
        if (ev.target === overlay) close();
    });

    if (kind === "sun_elevation") {
        buildElevationDialog(hass, card, current, onApply, close, tt);
    } else {
        buildAzimuthDialog(hass, card, current, onApply, close, tt);
    }
    document.body.appendChild(overlay);
    return close;
}

// ---------------------------------------------------------------------------
// Inline mini compass (D-2026-51 feedback: "the compass and the sun
// position are gone from the windows"): a small always-visible dial in the
// opening row — today's sun arc, the glass wedge, and the sun right now.
// Clicking it opens the full dialog. Purely drawn from sun geometry plus
// the live sun.sun state; refreshes once a minute while on screen.
// ---------------------------------------------------------------------------
export function miniCompass(hass, { azimuth, sector, size = 84, t, onclick }) {
    const tt = (key, fallback) => (t ? t(key, fallback) : fallback);
    const R = 46;
    const CX = 50;
    const CY = 50;
    const polar = (az, elv) => {
        const r = R * (1 - Math.max(0, Math.min(90, elv)) / 90);
        return [CX + r * Math.sin(az * RAD), CY - r * Math.cos(az * RAD)];
    };

    const svg = el("svg", {
        viewBox: "0 0 100 100",
        width: String(size),
        height: String(size),
        class: "de-mini-compass",
        role: "button",
        tabindex: "0",
        title: tt("editor.compass.title", "Which direction does the façade face?"),
    });
    if (onclick) {
        svg.addEventListener("click", onclick);
        svg.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter" || ev.key === " ") onclick();
        });
    }

    svg.appendChild(el("circle", { cx: CX, cy: CY, r: R + 3, class: "de-plate" }));
    for (let deg = 0; deg < 360; deg += 45) {
        const [x1, y1] = polar(deg, 0);
        const [x2, y2] = [
            CX + (R + 2.5) * Math.sin(deg * RAD),
            CY - (R + 2.5) * Math.cos(deg * RAD),
        ];
        svg.appendChild(el("line", { x1, y1, x2, y2, class: deg % 90 === 0 ? "de-tick-major" : "de-tick" }));
    }
    for (const [name, deg] of [["N", 0], ["E", 90], ["S", 180], ["W", 270]]) {
        const [x, y] = polar(deg, 30);
        svg.appendChild(
            el("text", {
                x,
                y,
                class: "de-cardinal de-cardinal-mini",
                "text-anchor": "middle",
                "dominant-baseline": "middle",
                text: tt("editor.cardinal." + name, name),
            })
        );
    }

    // glass wedge
    const half = Math.min(90, sector / 2);
    const [wx1, wy1] = polar(azimuth - half, 0);
    const [wx2, wy2] = polar(azimuth + half, 0);
    svg.appendChild(
        el("path", {
            d: `M${CX} ${CY} L${wx1.toFixed(1)} ${wy1.toFixed(1)} A${R} ${R} 0 ${
                2 * half > 180 ? 1 : 0
            } 1 ${wx2.toFixed(1)} ${wy2.toFixed(1)} Z`,
            class: "de-wedge",
        })
    );

    // today's arc
    const arc = sonnenStand(hass.config?.latitude ?? 50, new Date());
    let d = "";
    let started = false;
    for (const p of arc) {
        if (p.el >= 0) {
            const [x, y] = polar(p.az, Math.max(p.el, 0));
            d += `${started ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
            started = true;
        } else started = false;
    }
    svg.appendChild(el("path", { d, class: "de-sun-path" }));

    const sun = el("circle", { r: 5, class: "de-sun", style: "opacity:0" });
    svg.appendChild(sun);
    let timer = null;
    const refresh = () => {
        if (timer && !svg.isConnected) {
            clearInterval(timer);
            return;
        }
        const s = hass.states && hass.states["sun.sun"];
        if (!s || !s.attributes) return;
        const elv = Number(s.attributes.elevation);
        const az = Number(s.attributes.azimuth);
        if (Number.isNaN(elv) || Number.isNaN(az) || elv <= 0) return;
        const [x, y] = polar(az, elv);
        sun.setAttribute("cx", x);
        sun.setAttribute("cy", y);
        sun.style.opacity = 1;
    };
    refresh();
    timer = setInterval(refresh, 60000);
    return svg;
}

// ---------------------------------------------------------------------------
// Phone compass (D-2026-23 feedback): read the real magnetometer so "which
// way does this wall face?" becomes "stand at the glass, point, adopt".
// Returns a ready-to-insert control, or null when the device/browser has no
// compass to offer (desktop, or plain http where DeviceOrientation is off).
// ---------------------------------------------------------------------------
export function phoneCompassControl({ onHeading, onUse, tt = (k, fb) => fb } = {}) {
    const DOE = typeof DeviceOrientationEvent !== "undefined" ? DeviceOrientationEvent : null;
    if (!DOE || !window.isSecureContext) return null;

    const samples = [];
    let smoothed = null;
    let running = false;
    let watchdog = null;
    let firstSignal = null;
    let sawEvent = false; // any orientation event at all (even a relative one)
    let sensor = null; // Generic Sensor API fallback

    const wrap = el("div", { class: "de-phone" });
    // rotating arrow glyph — the bearing is shown by rotation, so it must
    // not be radially symmetric (mdi:navigation is HA's own needle icon)
    const needle = icon("mdi:navigation", "de-phone-needle");
    const readout = el("span", {
        class: "de-phone-read",
        text: tt("editor.compass.phone_hint", "Hold the top edge of the phone against the glass, as if photographing the window."),
    });
    const useBtn = el("button", {
        class: "de-chip",
        text: tt("editor.compass.phone_use", "Use direction"),
        onclick: () => {
            if (smoothed != null && onUse) onUse(Math.round(smoothed));
        },
    });
    useBtn.disabled = true;
    const toggle = el("button", { class: "de-chip" });
    buttonLabel(toggle, "mdi:compass", tt("editor.compass.phone_start", "Start compass"));
    wrap.append(toggle, needle, readout, useBtn);

    function stop() {
        running = false;
        window.removeEventListener("deviceorientation", onOrient, true);
        window.removeEventListener("deviceorientationabsolute", onOrient, true);
        if (sensor) {
            try {
                sensor.stop();
            } catch {
                /* already stopped */
            }
            sensor = null;
        }
        if (watchdog) clearInterval(watchdog);
        if (firstSignal) clearTimeout(firstSignal);
        watchdog = null;
        firstSignal = null;
        buttonLabel(toggle, "mdi:compass", tt("editor.compass.phone_start", "Start compass"));
    }

    // The bearing north-referenzweise on three different APIs (D-2026-28):
    //  · iOS/Safari:  deviceorientation + webkitCompassHeading
    //  · Android/Chrome & friends: deviceorientationabsolute (plain
    //    deviceorientation is RELATIVE to an arbitrary start heading and
    //    must never be taken as a bearing — that was the "no signal" bug)
    //  · Generic Sensor API: DeviceOrientationSensor with absolute=true
    function headingFrom(ev) {
        if (typeof ev.webkitCompassHeading === "number" && !Number.isNaN(ev.webkitCompassHeading))
            return ev.webkitCompassHeading;
        if (typeof ev.alpha === "number" && !Number.isNaN(ev.alpha) && ev.absolute)
            return (360 - ev.alpha) % 360;
        return null;
    }

    function onOrient(ev) {
        if (!running) return;
        sawEvent = true;
        const heading = headingFrom(ev);
        if (heading == null) {
            // some devices deliver empty or relative events before the real
            // ones — a bearing we already have must never be overwritten by
            // such a straggler (the firstSignal timeout covers silent devices)
            if (smoothed == null) {
                readout.textContent = tt(
                    "editor.compass.phone_waiting",
                    "Waiting for orientation data — hold the phone flat…"
                );
            }
            return;
        }
        // circular mean over the recent samples: steady against jitter, and
        // wrap-safe around north
        samples.push(heading);
        if (samples.length > 8) samples.shift();
        let sin = 0;
        let cos = 0;
        for (const a of samples) {
            sin += Math.sin(a * RAD);
            cos += Math.cos(a * RAD);
        }
        smoothed = (((Math.atan2(sin, cos) / RAD) % 360) + 360) % 360;
        if (firstSignal) {
            clearTimeout(firstSignal);
            firstSignal = null;
        }
        const dir = directionName(smoothed);
        needle.style.transform = `rotate(${smoothed}deg)`;
        readout.textContent = tt("editor.compass.phone_facing", "Facing {az}° · {dir}")
            .replaceAll("{az}", String(Math.round(smoothed)))
            .replaceAll("{dir}", tt("editor.dir." + dir.toLowerCase(), dir));
        useBtn.disabled = false;
        if (onHeading) onHeading(smoothed);
    }

    async function start() {
        if (typeof DOE.requestPermission === "function") {
            // iOS 13+: permission must ride a user gesture — this click
            // (it also gates the Generic Sensor API on iOS)
            let res = "granted";
            try {
                res = await DOE.requestPermission();
            } catch {
                res = "denied";
            }
            if (res !== "granted") {
                readout.textContent = tt(
                    "editor.compass.phone_denied",
                    "Motion & orientation permission denied."
                );
                return;
            }
        }
        running = true;
        samples.length = 0;
        sawEvent = false;
        readout.textContent = tt("editor.compass.phone_hint", "Hold the top edge of the phone against the glass, as if photographing the window.");
        useBtn.disabled = true;
        window.addEventListener("deviceorientation", onOrient, true);
        window.addEventListener("deviceorientationabsolute", onOrient, true);
        if (typeof DeviceOrientationSensor !== "undefined") {
            try {
                sensor = new DeviceOrientationSensor({ frequency: 10 });
                sensor.addEventListener("reading", () => {
                    // headless and sensor-less builds deliver *empty* readings
                    // (absolute true, alpha null) — only a numeric alpha is a bearing
                    if (sensor?.absolute && typeof sensor.alpha === "number") onOrient(sensor);
                });
                await sensor.start();
            } catch {
                sensor = null; // no Generic Sensor API — events carry us
            }
        }
        toggle.textContent = tt("editor.compass.phone_stop", "Stop");
        // distinguish the two dead ends: a browser that stays silent vs. one
        // that reports orientation but has no north reference (no magnetometer
        // or the browser withholds it)
        firstSignal = setTimeout(() => {
            if (!running || smoothed != null) return;
            readout.textContent = sawEvent
                ? tt("editor.compass.phone_nocompass", "This browser reports movement but no north direction — either the device has no compass or the browser blocks it. Select the direction below instead.")
                : tt("editor.compass.phone_nosignal", "No compass signal — allow sensor access for this page and hold the phone flat.");
            stop();
        }, 6000);
        // the dialog can close any time — then the listener has to leave too
        watchdog = setInterval(() => {
            if (!document.contains(wrap)) stop();
        }, 700);
    }

    toggle.addEventListener("click", () => (running ? stop() : start()));
    return wrap;
}

function dialogHead(card, title, subtitle) {
    card.appendChild(
        el(
            "div",
            { class: "de-dialog-head" },
            el("h3", { text: title }),
            el("small", { text: subtitle }),
        ),
    );
}

function footer(card, onOk, close, tt = (k, fb) => fb) {
    const row = el("div", { class: "de-dialog-footer" });
    const ok = el("button", {
        class: "de-ok", text: tt("editor.dialog_apply", "Apply"), onclick: onOk });
    const cancel = el("button", {
        class: "de-cancel", text: tt("editor.dialog_cancel", "Cancel"), onclick: close });
    row.append(cancel, ok);
    card.appendChild(row);
    return ok;
}

const ELEV_TIP =
    "Tip: 0–20° is the low sun that blinds — blind rules help best against it.";

const SUN_TRAVEL_HINT =
    "The sun travels clockwise over the compass rose: east on the right, " +
  "south below, west on the left. A sector that crosses north is written " +
  "automatically as an OR condition (at_least/at_most).";

function buildElevationDialog(hass, card, current, onApply, close, tt = (k, fb) => fb) {
    dialogHead(
        card,
        tt("editor.elev_title", "Sun position · elevation"),
        tt("editor.elev_sub", "A shortcut for glare and shading rules"),
    );
    card.appendChild(
        el("p", {
            class: "de-sectionHelp",
            text: tt(
                "editor.elev_help",
                "Sun shading only when the sun stands between these two elevations: the high summer sun often glares through windows, the low evening sun usually does not. Choose a preset or enter the values yourself.",
            ),
        }),
    );
    const presets = el("div", { class: "de-presets" });
    let lo = (current && current[0]) ?? 10;
    let hi = (current && current[1]) ?? 45;
    const loInput = el("input", { type: "number", min: "-20", max: "90", step: "1" });
    const hiInput = el("input", { type: "number", min: "-20", max: "90", step: "1" });
    loInput.value = lo;
    hiInput.value = hi;
    presets.appendChild(
        el("div", {
            class: "de-stepLabel",
            text: tt("editor.elev_presets", "Presets:"),
        }),
    );
    for (const [slug, label, a, b] of ELEVATION_PRESETS) {
        presets.appendChild(
            el("button", {
                class: "de-chip",
                text: `${tt("editor.elev_preset." + slug, label)} (${a}–${b}°)`,
                onclick: () => {
                    loInput.value = a;
                    hiInput.value = b;
                },
            }),
        );
    }
    // eyedroppers beside both limits: "start shading from how high the sun
    // stands right now" is the question this dialog gets asked at noon.
    // They show even when sun.sun is unreadable, then dormant (D-2026-167)
    const nowEl = sunReading(hass, "elevation");
    const hasSun = Number.isFinite(nowEl);
    const sunBtn = (input) => {
        const b = el("button", {
            class: "de-grab",
            title: hasSun
                ? tt("editor.grab_value", "Take the value measured just now")
                : tt("editor.grab_value_none", "Nothing is measured here just now"),
            onclick: () => {
                if (Number.isFinite(nowEl)) input.value = String(Math.round(nowEl));
            },
        }, grabIcon());
        b.disabled = !hasSun;
        return b;
    };
    const row = el("div", { class: "de-row" },
        el("label", { text: tt("editor.elev_from", "from (°)") }), loInput,
        sunBtn(loInput),
        el("label", { text: tt("editor.elev_to", "to (°)") }), hiInput,
        sunBtn(hiInput));
    card.appendChild(el("div", {}, presets, row,
        el("small", { text: tt("editor.elev_tip", ELEV_TIP) })));
    footer(card, () => {
        onApply([Number(loInput.value), Number(hiInput.value)]);
        close();
    }, close, tt);
}

function buildAzimuthDialog(hass, card, current, onApply, close, tt = (k, fb) => fb) {
    dialogHead(
        card,
        tt("editor.compass.title", "Which direction does the façade face?"),
        tt(
            "editor.compass.sub",
            "Drag the needle or select a direction — the arc shows today's sun path at the current location.",
        ),
    );

    const lat = hass.config.latitude ?? 50;
    const now = new Date();
    const arc = sonnenStand(lat, now);

    let facadeAz = (current && ((current[0] + current[1]) / 2)) ?? 180; // default south
    // a saved band decides the capture width too (±45° / ±90°)
    let halfWidth = current
        ? [45, 90][Math.abs((current[1] - current[0]) / 2 - 45) <= 23 ? 0 : 1]
        : 45; // main side; 90 = both wall sides

    const R = 130;
    const CX = 150;
    const CY = 150;
    const polar = (az, elv) => {
        const r = R * (1 - Math.max(0, Math.min(90, elv)) / 90);
        return [CX + r * Math.sin(az * RAD), CY - r * Math.cos(az * RAD)];
    };

    const svg = el("svg", { viewBox: "0 0 300 300", class: "de-compass" });

    // dial plate + ticks + cardinal labels
    svg.appendChild(el("circle", { cx: CX, cy: CY, r: R + 12, class: "de-plate" }));
    for (let deg = 0; deg < 360; deg += 15) {
        const [x1, y1] = polar(deg, 0);
        const [x2, y2] = [
            CX + (R + 9) * Math.sin(deg * RAD),
            CY - (R + 9) * Math.cos(deg * RAD),
        ];
        svg.appendChild(el("line", { x1, y1, x2, y2, class: deg % 45 === 0 ? "de-tick-major" : "de-tick" }));
    }
    for (const [name, deg] of [["N", 0], ["E", 90], ["S", 180], ["W", 270]]) {
        const [x, y] = polar(deg, 18);
        svg.appendChild(el("text", { x, y, class: "de-cardinal", "text-anchor": "middle", "dominant-baseline": "middle", text: tt("editor.cardinal." + name, name) }));
    }

    // today's sun path (above horizon only)
    let pathStr = "";
    let started = false;
    for (const p of arc) {
        const [x, y] = polar(p.az, Math.max(p.el, 0));
        if (p.el >= 0) {
            pathStr += `${started ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
            started = true;
        } else started = false;
    }
    svg.appendChild(el("path", { d: pathStr, class: "de-sun-path" }));

    // hour dots on the path
    for (const hour of [6, 9, 12, 15, 18, 21]) {
        const p = arc.find((b) => Math.abs(b.hour - hour) < 0.09);
        if (p && p.el > 0) {
            const [x, y] = polar(p.az, p.el);
            svg.appendChild(el("circle", { cx: x, cy: y, r: 2.5, class: "de-hour-dot" }));
        }
    }

    // lit wedge of the facade
    const wedge = el("path", { class: "de-wedge" });
    svg.appendChild(wedge);
    const needle = el("g", { class: "de-needle" });
    const needleLine = el("line", { x1: CX, y1: CY, x2: CX, y2: CY - R, class: "de-needle" });
    const needleTip = el("circle", { cx: CX, cy: CY - R, r: 9, class: "de-handle" });
    needle.append(needleLine, needleTip);
    svg.appendChild(needle);

    // live sun position from sun.sun
    const live = el("circle", { r: 7, class: "de-sun" });
    const liveLabel = el("text", { class: "de-sun-label", "text-anchor": "middle" });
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
            liveLabel.textContent = tt(
                "editor.compass.sun_now",
                "Sun now: {el}° up, az {az}°"
            )
                .replaceAll("{el}", String(Math.round(elv)))
                .replaceAll("{az}", String(Math.round(az)));
        } else {
            live.style.opacity = 0;
            liveLabel.setAttribute("x", CX);
            liveLabel.setAttribute("y", 16);
            liveLabel.textContent = tt(
                "editor.compass.sun_below",
                "The sun is currently below the horizon"
            );
        }
    }

    const info = el("div", { class: "de-info" });

    function update() {
        const [tx, ty] = [
            CX + R * Math.sin(facadeAz * RAD),
            CY - R * Math.cos(facadeAz * RAD),
        ];
        needleLine.setAttribute("x2", tx);
        needleLine.setAttribute("y2", ty);
        needleTip.setAttribute("cx", tx);
        needleTip.setAttribute("cy", ty);
        // wedge between facadeAz ± halfWidth at the rim
        const a1 = facadeAz - halfWidth;
        const a2 = facadeAz + halfWidth;
        const [x1, y1] = polar(a1, 0);
        const [x2, y2] = polar(a2, 0);
        const large = 2 * halfWidth > 180 ? 1 : 0;
        wedge.setAttribute(
            "d",
            `M${CX} ${CY} L${x1} ${y1} A${R} ${R} 0 ${large} 1 ${x2} ${y2} Z`,
        );
        const lit = litPoints(arc, facadeAz, halfWidth);
        const name = directionName(facadeAz);
        const dirName = tt("editor.dir." + name.toLowerCase(), name);
        let text = tt(
            "editor.compass.faces",
            "Façade faces: {az}° ({name}) · captured sector ±{w}°"
        )
            .replaceAll("{az}", String(Math.round(facadeAz)))
            .replaceAll("{name}", dirName)
            .replaceAll("{w}", String(halfWidth));
        if (lit.length) {
            const fromT = lit[0].hour;
            const toT = lit[lit.length - 1].hour;
            const maxEl = Math.max(...lit.map((p) => p.el));
            text += tt(
                "editor.compass.direct_sun",
                " — in direct sun today approx. {from}–{to}, max {max}°"
            )
                .replaceAll("{from}", timeLabel(fromT))
                .replaceAll("{to}", timeLabel(toT))
                .replaceAll("{max}", String(Math.round(maxEl)));
        } else {
            text += tt("editor.compass.no_sun", " — no direct sun today");
        }
        info.textContent = text;
        updateLive();
    }

    // pointer drag on the dial
    let dragging = false;
    const setFromPointer = (ev) => {
        const rect = svg.getBoundingClientRect();
        const x = ((ev.clientX - rect.left) / rect.width) * 300 - CX;
        const y = CY - ((ev.clientY - rect.top) / rect.height) * 300;
        facadeAz = (Math.atan2(x, y) / RAD + 360) % 360;
        facadeAz = Math.round(facadeAz / 5) * 5 % 360;
        update();
    };
    svg.addEventListener("pointerdown", (ev) => {
        dragging = true;
        svg.setPointerCapture(ev.pointerId);
        setFromPointer(ev);
    });
    svg.addEventListener("pointermove", (ev) => dragging && setFromPointer(ev));
    svg.addEventListener("pointerup", () => (dragging = false));

    const dirRow = el("div", { class: "de-presets" });
    dirRow.appendChild(
        el("div", {
            class: "de-stepLabel",
            text: tt(
                "editor.compass.step_direction",
                "1 · Which direction does this wall face?",
            ),
        }),
    );
    for (const [name, deg] of DIRECTIONS) {
        dirRow.appendChild(
            el("button", {
                class: "de-chip",
                text: tt("editor.dir." + name.toLowerCase(), name),
                onclick: () => {
                    facadeAz = deg;
                    update();
                },
            }),
        );
    }
    // an eyedropper among the direction chips: point the wall at where the
    // sun sits this minute — the honest way to learn a window's direction.
    // Present even when sun.sun is unreadable, then dormant (D-2026-167)
    const nowAz = sunReading(hass, "azimuth");
    const hasAz = Number.isFinite(nowAz);
    const azChip = el(
        "button",
        {
            class: "de-chip de-grab",
            title: hasAz
                ? tt("editor.grab_value", "Take the value measured just now")
                : tt("editor.grab_value_none", "Nothing is measured here just now"),
            onclick: () => {
                if (!hasAz) return;
                facadeAz = (Math.round(nowAz / 5) * 5) % 360;
                update();
            },
        },
        grabIcon(),
        document.createTextNode(" " + tt("editor.grab_sun", "the sun's place"))
    );
    azChip.disabled = !hasAz;
    dirRow.appendChild(azChip);
    const halfWidthRow = el("div", { class: "de-row" });
    const radioFn = (val, isChecked) =>
        el("label", { class: "de-radio" },
            el("input", {
                type: "radio", name: "de-halfWidth", checked: isChecked === true,
                onclick: () => { halfWidth = val; update(); },
            }),
            document.createTextNode(
                val === 45
                    ? tt("editor.compass.main_side", "main side only (±45°)")
                    : tt("editor.compass.both_sides", "both wall sides (±90°)"),
            ),
        );
    halfWidthRow.append(
        el("small", {
            text: tt(
                "editor.compass.capture",
                "2 · Which part of the wall counts as sun-facing:",
            ),
        }),
        radioFn(45, halfWidth === 45),
        radioFn(90, halfWidth === 90),
    );
    const captureHelp = el("small", {
        class: "de-legend",
        text: tt(
            "editor.compass.capture_help",
            "For wide or angled windows: select \"both wall sides\" so that the entire glass surface is taken into account.",
        ),
    });

    // real phone compass: stand at the glass, point, the needle follows live
    const phone = phoneCompassControl({
        tt,
        onHeading: (h) => {
            facadeAz = h;
            update();
        },
        onUse: (h) => {
            facadeAz = h;
            update();
        },
    });

    card.append(
        el("div", { class: "de-compass-row" },
            svg,
            el("div", { class: "de-side" }, phone, info, dirRow, halfWidthRow, captureHelp,
                el("small", {
                    class: "de-legend",
                    text: tt(
                        "editor.compass.legend",
                        "Dashed arc: today's sun path · dot: current sun position · yellow sector: the selected area (north is up).",
                    ),
                }),
                el("small", { text: tt("editor.compass.hint", SUN_TRAVEL_HINT) }))),
    );

    update();

    footer(card, () => {
        let lo = facadeAz - halfWidth;
        let hi = facadeAz + halfWidth;
        if (lo >= 0 && hi <= 360) {
            onApply({ kind: "between", values: [mod360(lo), mod360(hi)] });
        } else {
            // wrap over north: split into azimuth >= lo' OR azimuth <= hi'
            const a = lo < 0 ? lo + 360 : lo;
            const b = hi > 360 ? hi - 360 : hi;
            onApply({
                kind: "or",
                groups: [
                    [{ key: "sun.azimuth", op: "at_least", value: mod360(a) }],
                    [{ key: "sun.azimuth", op: "at_most", value: mod360(b) }],
                ],
            });
        }
        close();
    }, close, tt);
}

function mod360(w) {
    return ((Math.round(w * 10) / 10) % 360 + 360) % 360;
}

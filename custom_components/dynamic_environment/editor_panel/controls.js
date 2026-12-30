// Dynamic Environment editor — small DOM controls the forms are built from (D-2026-26).
//
// Split mechanically from panel.js — no function body was rewritten.

import { el, icon } from "./compass.js";

export function toggleChip(text, on, onChange) {
    const label = document.createElement("label");
    label.className = on ? "isSet" : "";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = !!on;
    input.addEventListener("change", () => onChange(input.checked));
    label.append(input, document.createTextNode(text));
    return label;
}

export function numberField(label, help, value, onChange, { min, max, step } = {}) {
    const row = document.createElement("div");
    row.className = "de-fieldRow";
    const input = document.createElement("input");
    input.type = "number";
    input.value = Number.isFinite(value) ? value : "";
    if (min !== undefined) input.min = min;
    if (max !== undefined) input.max = max;
    if (step !== undefined) input.step = step;
    input.addEventListener("change", () => {
        if (input.value === "") return;
        onChange(Number(input.value));
    });
    row.append(labelText(label), input);
    if (help) row.appendChild(el("div", { class: "de-fieldHelp", text: help }));
    return row;
}

export function optionalNumber(value, onChange, min, max, step, mirror) {
    // mirror: the field shows the dashboard's counting (opening degrees)
    // while the config stores closing degrees (D-2026-100)
    const show = (v) => (mirror && v != null ? 100 - v : v);
    const input = document.createElement("input");
    input.type = "number";
    input.min = min;
    input.max = max;
    input.step = step;
    input.value = show(value) ?? "";
    input.addEventListener("change", () => {
        if (input.value === "") onChange(null);
        else {
            const v = Number(input.value);
            onChange(mirror ? 100 - v : v);
        }
    });
    return input;
}

export function timeInput(value, onChange) {
    const input = document.createElement("input");
    input.type = "time";
    input.value = value || "";
    input.addEventListener("change", () => {
        if (input.value) onChange(input.value);
    });
    return input;
}

export function iconButton(text, onclick, titleEl = "") {
    const b = button(text, { onclick, class: "de-iconButton" });
    if (!onclick) {
        b.disabled = true;
        b.style.opacity = 0.35;
    }
    if (titleEl) b.title = titleEl;
    return b;
}
export function hint(text) {
    const p = document.createElement("p");
    p.className = "de-hint";
    p.textContent = text;
    return p;
}

export function sectionTitle(iconName, text) {
    const d = document.createElement("div");
    d.className = "de-sectionTitle";
    d.append(icon(iconName, "de-cardIcon"), document.createTextNode(text));
    return d;
}

export function labelText(text) {
    const l = document.createElement("label");
    l.textContent = text;
    return l;
}

export function button(text, { onclick, class: kls } = {}) {
    const b = document.createElement("button");
    // "mdi:<name>" — the native icon; "mdi:<name> label" — icon + label
    if (typeof text === "string" && text.startsWith("mdi:")) {
        const sp = text.indexOf(" ");
        const name = sp < 0 ? text : text.slice(0, sp);
        const rest = sp < 0 ? "" : text.slice(sp + 1);
        b.appendChild(icon(name));
        if (rest) b.appendChild(document.createTextNode(rest));
    } else {
        b.textContent = text;
    }
    if (kls) b.className = kls;
    if (onclick) b.addEventListener("click", onclick);
    return b;
}

export function textInput(value, onChange, ph, dis) {
    const f = document.createElement("input");
    f.type = "text";
    f.value = value ?? "";
    f.placeholder = ph || "";
    f.disabled = !!dis;
    f.addEventListener("change", () => onChange(f.value));
    return f;
}

export function selectBox(opts, value, onChange, dis) {
    const sel = document.createElement("select");
    for (const o of opts) sel.appendChild(new Option(o.label ?? o.id, o.id));
    sel.value = value;
    sel.disabled = !!dis;
    sel.addEventListener("change", () => onChange(sel.value));
    return sel;
}

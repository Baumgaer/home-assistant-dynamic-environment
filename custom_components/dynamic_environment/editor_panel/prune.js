// Dynamic Environment editor — what may leave the browser — save pruning (D-2026-111) (D-2026-26).
//
// Split mechanically from panel.js — no function body was rewritten.


// half-filled condition nodes never leave the browser (D-2026-111) —
// the editor keeps what the user is typing, the payload only carries
// what could validate: leaves with their entity, groups with what
// survived inside them, time windows that actually say something
export function condComplete(node) {
    if (!node || typeof node !== "object") return false;
    for (const g of ["and", "or", "not"])
        if (Array.isArray(node[g])) return node[g].some(condComplete);
    if (node.time) {
        const t = node.time;
        return !!(t.from || t.to || (t.days || []).length);
    }
    if (node.scope) {
        const wanted = node.is;
        return !!(node.scope.id && (Array.isArray(wanted) ? wanted.length : wanted));
    }
    if (node.is !== undefined || node.state !== undefined) {
        const wanted = node.is ?? node.state;
        return !!(node.entity && (Array.isArray(wanted) ? wanted.length : wanted));
    }
    return !!(
        node.entity &&
    node.op &&
    node.value !== "" &&
    node.value !== undefined &&
    node.value !== null
    );
}

// a passage is one once it joins two rooms; its watcher stays
// optional (D-2026-171) — an empty sensor field means "unwatched" and
// leaves as null, never as the empty string the schema refuses
export function pruneEdges(edges) {
    return (edges || [])
        .filter((e) => (e.between || []).length >= 2)
        .map((e) => ({ ...e, sensor: e.sensor || null }));
}

export function pruneConds(list) {
    const out = [];
    for (const node of list || []) {
        if (!condComplete(node)) continue;
        const group = ["and", "or", "not"].find((g) => Array.isArray(node[g]));
        if (group) {
            node[group] = pruneConds(node[group]);
            out.push(node);
            continue;
        }
        if (node.time) {
            const t = node.time;
            if (!t.from) delete t.from;
            if (!t.to) delete t.to;
            if (!(t.days || []).length) delete t.days;
            out.push(node);
            continue;
        }
        if (node.is !== undefined || node.state !== undefined) {
            out.push(node); // the legacy shape validates as the state leaf
            continue;
        }
        if (typeof node.value === "string" && /^-?\d+(\.\d+)?$/.test(node.value.trim()))
            node.value = Number(node.value); // numbers compare as numbers
        out.push(node);
    }
    return out;
}

/// mode-script rows (house and rooms alike): only whole rows ship, the
/// optional when condition pruned along with them (D-2026-111)
export function pruneScriptRows(rows) {
    // one script per mode (D-2026-118): half-typed rows never leave the
    // browser, the retired when-condition is stripped, and a mode listed
    // twice collapses to its newest row — exactly the loader's rule
    const byMode = {};
    for (const s of rows || []) {
        if (!s.entity) continue;
        const { when, ...row } = s;
        byMode[s.mode] = row;
    }
    return Object.values(byMode);
}

// test hook: the headless render check exercises the save prune against
// this exact code (D-2026-111) — a harness-only window, the browser's
// is never armed
if (typeof window !== "undefined" && window.__dePanel)
    Object.assign(window.__dePanel, {
        condComplete,
        pruneConds,
        pruneEdges,
        pruneScriptRows,
    });

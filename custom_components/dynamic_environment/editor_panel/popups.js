// Dynamic Environment editor — the generic sheet (drawer) and dialog (modal) the whole editor pops in (D-2026-26).
//
// A feature mixin of the one custom element: panel.js folds all mixins back
// into DynamicEnvironmentEditor, so every `this` below is the live editor.
// Split mechanically from panel.js — no method body was rewritten.

import { el } from "./compass.js";
import { iconButton, button } from "./controls.js";

export const PopupsMixin = (Base) => class extends Base {

    // device settings sheet (D-2026-79): right drawer on desktop, bottom
    // sheet with grabber on phones. Editing is live (automation-editor
    // doctrine): closing — Done, scrim, Escape or a downward swipe —
    // keeps everything, and the head's discard button rewinds the sheet
    // to its state at open before closing (opts.onDiscard)
    _sheet(title, subtitle, bodyEl, onClose, opts = {}) {
        const scrim = el("div", { class: "de-sheetScrim" });
        // wide sheets are the desktop variant of the palette dialogs —
        // on phones the sheet stays the full-width bottom drawer it is;
        // fixed sheets keep their height, so tab changes never shove the
        // buttons out from under a thumb
        const sheet = el("div", {
            class:
                "de-sheet" +
        (opts.wide ? " de-sheetWide" : "") +
        (opts.fixed ? " de-sheetFixed" : ""),
            role: "dialog",
            "aria-modal": "true",
        });
        sheet.appendChild(el("div", { class: "de-sheetGrab" }));
        const head = el("div", { class: "de-dialog-head" });
        head.append(
            el("h3", { text: title }),
            el("small", { text: subtitle })
        );
        let closed = false;
        const close = () => {
            if (closed) return;
            closed = true;
            document.removeEventListener("keydown", onKey);
            scrim.classList.remove("is-in");
            sheet.classList.remove("is-in");
            const drop = () => {
                scrim.remove();
                sheet.remove();
            };
            if (typeof sheet.animate === "function") {
                const a = sheet.animate([], { duration: 200 });
                if (a && a.finished) a.finished.then(drop).catch(drop);
                else setTimeout(drop, 220);
            } else drop();
            if (onClose) onClose();
        };
        const onKey = (ev) => {
            if (ev.key === "Escape") close();
        };
        document.addEventListener("keydown", onKey);
        if (opts.onDiscard) {
            const headButtons = el("div", { class: "de-headButtons" });
            headButtons.appendChild(
                iconButton(
                    "mdi:close-circle-outline",
                    () => {
                        opts.onDiscard();
                        close();
                    },
                    opts.discardTitle ||
            this._t("editor.sheet_discard", "Discard the changes made here")
                )
            );
            headButtons.appendChild(
                iconButton("mdi:close", close, this._t("editor.close", "Close"))
            );
            head.appendChild(headButtons);
        } else {
            head.appendChild(iconButton("mdi:close", close, this._t("editor.close", "Close")));
        }
        const scroll = el("div", { class: "de-sheetScroll" }, bodyEl);
        // no footer: closing (X, scrim, Escape, swipe) is the accepting
        // gesture — the head's discard button is the way back
        sheet.append(head, scroll);
        scrim.addEventListener("pointerdown", (ev) => {
            if (ev.target === scrim) close();
        });
        // swipe down closes the bottom sheet once nothing the finger
        // touched can scroll up any further — inner lists (the palette's!)
        // keep their own scrolls, the phone muscle memory the desktop
        // drawer does not need
        const canScrollUp = (node) => {
            while (node && node !== sheet) {
                if (node.scrollTop > 0) return true;
                node = node.parentElement;
            }
            return false;
        };
        let dragFrom = null;
        let dragDy = 0;
        sheet.addEventListener(
            "touchstart",
            (ev) => {
                if (
                    window.matchMedia("(min-width:1024px)").matches ||
          ev.touches.length !== 1 ||
          canScrollUp(ev.target)
                )
                    return;
                dragFrom = ev.touches[0].clientY;
                dragDy = 0;
                sheet.style.transition = "none";
            },
            { passive: true }
        );
        sheet.addEventListener(
            "touchmove",
            (ev) => {
                if (dragFrom === null) return;
                dragDy = Math.max(0, ev.touches[0].clientY - dragFrom);
                if (dragDy <= 0) return;
                ev.preventDefault(); // no page rubber band under the sheet
                sheet.style.transform = `translateY(${dragDy}px)`;
            },
            { passive: false }
        );
        const endDrag = () => {
            if (dragFrom === null) return;
            dragFrom = null;
            sheet.style.transition = "";
            sheet.style.transform = "";
            if (dragDy > 96) close();
        };
        sheet.addEventListener("touchend", endDrag);
        sheet.addEventListener("touchcancel", endDrag);
        document.body.append(scrim, sheet);
        requestAnimationFrame(() => {
            scrim.classList.add("is-in");
            sheet.classList.add("is-in");
        });
        return { close, sheet };
    }

    // small generic popup in the compass dialogs' visual language
    _dialog(title, subtitle, bodyEl, onClose) {
        const overlay = el("div", { class: "de-overlay" });
        const card = el("div", { class: "de-dialog" });
        const head = el("div", { class: "de-dialog-head" });
        head.append(
            el("h3", { text: title }),
            el("small", { text: subtitle })
        );
        let closed = false;
        const close = () => {
            if (closed) return;
            closed = true;
            document.removeEventListener("keydown", onKey);
            overlay.remove();
            if (onClose) onClose();
        };
        const onKey = (ev) => {
            if (ev.key === "Escape") close();
        };
        document.addEventListener("keydown", onKey);
        head.appendChild(iconButton("mdi:close", close, this._t("editor.close", "Close")));
        card.append(head, bodyEl);
        const footer = el("div", { class: "de-dialog-footer" });
        footer.appendChild(
            button(this._t("editor.done", "Done"), {
                class: "de-primary",
                onclick: close,
            })
        );
        card.appendChild(footer);
        overlay.appendChild(card);
        overlay.addEventListener("pointerdown", (ev) => {
            if (ev.target === overlay) close();
        });
        document.body.appendChild(overlay);
        return { close, overlay };
    }
};

// Dynamic Environment — Environment editor panel (D-2026-26).
//
// Vanilla ES-module custom element, registered through panel_custom
// (webcomponent tag = panel url path). No build step, no dependencies.
//
// One page of pure configuration (the rules tab is gone — the engine's
// YAML rulesets stay untouched): a global card that applies to every
// room plus one collapsible card per room. Every room is visible at
// once; rooms are added and removed right here. Entities are picked
// with domain-filtered pickers, blinds come from the HA area (never
// re-assigned) and are aligned with the compass, people are configured
// on the room they sleep in — and every field explains itself inline.
//
// Talks to /api/dynamic_environment_editor; UI strings come from the
// integration translations (GET .../strings?lang=) so the editor
// follows the user's HA language; English is the source language.
// The element itself is assembled from feature mixins in editor_panel/ —
// styles.js injects the stylesheet on import; each mixin adds its methods
// to the one class, so a feature lives in one readable file again.

import "./styles.js";
import { BaseMixin } from "./base.js";
import { ConditionsMixin } from "./conditions.js";
import { GlobalsMixin } from "./globals.js";
import { RoomsMixin } from "./rooms.js";
import { ShadingMixin } from "./shading.js";
import { DevicesMixin } from "./devices.js";
import { PopupsMixin } from "./popups.js";
import { PersonsMixin } from "./persons.js";
import { PickerMixin } from "./picker.js";

class DynamicEnvironmentEditor extends
    ConditionsMixin(GlobalsMixin(RoomsMixin(ShadingMixin(DevicesMixin(PopupsMixin(PersonsMixin(PickerMixin(BaseMixin(HTMLElement))))))))) {}

// an HA restart hands the frontend a new ?v= token — a tab that slept
// through the restart then evaluates a SECOND module instance of this
// file in the same page, and defining the tag twice throws. The first
// instance's class is registered and serving the panel, so a second
// define is skipped rather than fatal.
const TAG = "dynamic-environment-editor";
if (!customElements.get(TAG)) customElements.define(TAG, DynamicEnvironmentEditor);

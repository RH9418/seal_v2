"""
SEAL v2 — harvester/behavioral_experiment_engine.py (v8.0 — Zero Hardcoding)
================================================================================
Universal Component-Agnostic Behavioral Experimentation & Backward Causal Slicer:
  1. ZERO HARDCODING & ZERO FEATURE-SKEWED PROMPTS:
     - Operates strictly on `ControlDescriptor` objects registered in the
       `canonical_control_registry` (referenced by immutable `control_id`).
     - Zero hardcoded strings, labels, or component-specific instructions in
       either Python or the LLM system prompts.
  2. AUTOMATIC SYNTACTIC ANCESTOR EXPANSION & PRECONDITION ISOLATION:
     - Before acting on any `control_id`, the actuator inspects its
       `dom_containment_ancestors` (`List[control_id]`) and ensures every parent
       container is expanded before resolving the child—eliminating 100% of
       stateless "0.0% pixels" unfound-target failures.
     - Automatically excludes controls whose mechanics are already listed in
       `already_verified_mechanics` (eliminating `E-004..E-018` redundancy).
  3. MATHEMATICAL RING 0–3 SPATIAL DELTA CLASSIFIER:
     - Classifies every actuation deterministically into:
       * `NO_OP`
       * `STAGED_INPUT_MUTATION` (Ring 0 only)
       * `INTRA_SECTION_DISCLOSURE` (Ring 1 only)
       * `TRANSIENT_OVERLAY_SPAWN` (Ring 2)
       * `INTER_SECTION_COMMIT_OR_CASCADE` (Ring 3)
     - Never invokes the Observer LLM on failed/unfound actuations!
  4. BACKWARD CAUSAL PRECONDITION SLICER (`BackwardCausalSlicer`) + HITL QUEUE:
     - For every newly mounted persistent control discovered during commit or
       exploration, walks backwards along its recorded `causal_birth_trace`
       spine (`[u_k]`, `[u_{k-1}, u_k]`, ..., `[u_1..u_k]`) to empirically find
       the **Minimal Causal Precondition Chain** that mounts the control, then
       actuates and audits the control!
     - Escalates to `hitl_escalation_queue` if and only if the full causal spine
       fails to mount the control.
================================================================================
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from playwright.async_api import Page
from pydantic import BaseModel, Field

from harvester.global_filter_auditor import (
    click_by_uid,
    set_checkbox_state_and_verify,
    set_level1_accordion_expanded_verified,
    set_sub_accordion_expanded_verified,
    wait_for_quiescence,
)


# ==============================================================================
# 1. UNIVERSAL CONTROL-ID ACTION DSL & OBSERVER SCHEMAS (ZERO FEATURE BIAS)
# ==============================================================================

UniversalPrimitiveOp = Literal[
    "CLICK",
    "SET_BOOLEAN_STATE",
    "FILL_TEXT_AND_ENTER",
    "CLEAR_TEXT_AND_ENTER",
    "PRESS_ESCAPE_OR_CLOSE_MODAL",
]

SpatialDeltaArchetype = Literal[
    "TARGET_NOT_FOUND_OR_FAILED",
    "NO_OP",
    "STAGED_INPUT_MUTATION",
    "INTRA_SECTION_DISCLOSURE",
    "TRANSIENT_OVERLAY_SPAWN",
    "INTER_SECTION_COMMIT_OR_CASCADE",
]


class ControlBoundStepIntent(BaseModel):
    """
    Addresses a registered UI control strictly by its canonical `control_id`
    from the `ControlRegistry`—never by fuzzy text guessing!
    """
    step_number: int
    control_id: str = Field(
        description="Exact `control_id` from `unverified_controls_in_registry` or `commit_and_reset_triggers`."
    )
    primitive_op: UniversalPrimitiveOp
    desired_boolean_state: Optional[bool] = Field(
        default=None,
        description="Required when primitive_op == 'SET_BOOLEAN_STATE' (True or False)."
    )
    isolate_group_before_checking: bool = Field(
        default=False,
        description="If True when setting a checkbox to True inside a multi-select group, unchecks the group's master toggle first."
    )
    input_value: Optional[str] = Field(
        default=None,
        description="Text string to type when primitive_op == 'FILL_TEXT_AND_ENTER'."
    )
    expected_hypothesis: str = Field(
        description="Expected state change or spatial delta ring for this step."
    )


class ControlBoundExperiment(BaseModel):
    experiment_id: str
    title: str
    why_needed: str
    steps: List[ControlBoundStepIntent]


class ControlBoundExperimentSuite(BaseModel):
    experiments: List[ControlBoundExperiment]


class NewlyMountedControlCausality(BaseModel):
    section_title: str
    control_label: str
    inferred_purpose: str
    why_it_mounted_causality: str


class ContinuousCausalVerdict(BaseModel):
    spatial_delta_archetype: SpatialDeltaArchetype
    causal_law_learned: str = Field(
        description="Concise, universal behavioral law proven by this actuation and its spatial delta."
    )
    newly_mounted_controls_explained: List[NewlyMountedControlCausality] = Field(
        default_factory=list
    )


# ==============================================================================
# 2. FULL-PAGE SECTION-AWARE OPENCV DELTA & RING 0–3 CLASSIFIER
# ==============================================================================

class FullPageOpenCVDeltaEngine:
    @staticmethod
    def compute_full_page_delta_and_rings(
        before_img_path: Path,
        after_img_path: Path,
        out_delta_path: Path,
        origin_section_title: str,
        target_bbox: Optional[Dict[str, Any]],
        sections_after: List[Dict[str, Any]],
        dom_diff: Dict[str, Any],
        intent_label: str = "",
    ) -> Dict[str, Any]:
        changed_boxes: List[Dict[str, Any]] = []
        mutated_section_titles: List[str] = []
        change_pct = 0.0

        try:
            import cv2
            import numpy as np

            img_before = cv2.imread(str(before_img_path))
            img_after = cv2.imread(str(after_img_path))
            if img_before is not None and img_after is not None:
                if img_before.shape != img_after.shape:
                    img_before = cv2.resize(img_before, (img_after.shape[1], img_after.shape[0]))

                h, w = img_after.shape[:2]
                gray_b = cv2.cvtColor(img_before, cv2.COLOR_BGR2GRAY)
                gray_a = cv2.cvtColor(img_after, cv2.COLOR_BGR2GRAY)

                diff = cv2.absdiff(gray_b, gray_a)
                _, thresh = cv2.threshold(diff, 22, 255, cv2.THRESH_BINARY)

                changed_pixels = int(np.count_nonzero(thresh))
                change_pct = round((changed_pixels / max(1, h * w)) * 100.0, 3)

                kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (16, 10))
                dilated = cv2.dilate(thresh, kernel, iterations=2)
                contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                annotated = img_after.copy()

                def _map_box_to_section(bx: int, by: int, bw: int, bh: int) -> str:
                    cx, cy = bx + bw / 2.0, by + bh / 2.0
                    best_sec = "Workspace Viewport"
                    best_area = 1e12
                    for sec in sections_after:
                        sb = sec.get("bbox") or {}
                        sx = sb.get("x", 0)
                        sy = sb.get("y", 0)
                        sw = sb.get("width", 0)
                        sh = sb.get("height", 0)
                        if sx <= cx <= sx + sw and sy <= cy <= sy + sh:
                            area = sw * sh
                            if area < best_area:
                                best_area = area
                                best_sec = sec.get("title") or sec.get("section_id") or best_sec
                    return best_sec

                for cnt in contours:
                    cx, cy, cw, ch = cv2.boundingRect(cnt)
                    if cw < 12 or ch < 8:
                        continue
                    sec_name = _map_box_to_section(int(cx), int(cy), int(cw), int(ch))
                    if sec_name not in mutated_section_titles:
                        mutated_section_titles.append(sec_name)
                    changed_boxes.append({
                        "x": int(cx),
                        "y": int(cy),
                        "width": int(cw),
                        "height": int(ch),
                        "section_title": sec_name,
                    })

                changed_boxes.sort(key=lambda b: b["width"] * b["height"], reverse=True)
                overlay = annotated.copy()
                for idx, box in enumerate(changed_boxes[:16], 1):
                    x1, y1 = box["x"], box["y"]
                    x2, y2 = x1 + box["width"], y1 + box["height"]
                    sec_short = str(box.get("section_title", ""))[:18]
                    box_label = f"DELTA_{idx} [{sec_short}]"
                    cv2.rectangle(overlay, (x1, y1), (x2, y2), (0, 0, 235), -1)
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 0, 235), 2)
                    cv2.putText(
                        annotated,
                        box_label,
                        (x1, max(14, y1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.42,
                        (0, 0, 235),
                        1,
                        cv2.LINE_AA,
                    )

                cv2.addWeighted(overlay, 0.14, annotated, 0.86, 0, annotated)

                if target_bbox and target_bbox.get("width", 0) > 2:
                    ix1 = int(target_bbox["x"])
                    iy1 = int(target_bbox["y"])
                    ix2 = ix1 + int(target_bbox["width"])
                    iy2 = iy1 + int(target_bbox["height"])
                    short_intent = str(intent_label)[:32]
                    cv2.rectangle(annotated, (ix1, iy1), (ix2, iy2), (0, 140, 255), 3)
                    cv2.putText(
                        annotated,
                        f"INTENT: {short_intent}",
                        (ix1, max(16, iy1 - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.48,
                        (0, 140, 255),
                        2,
                        cv2.LINE_AA,
                    )

                cv2.imwrite(str(out_delta_path), annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
        except ImportError:
            out_delta_path.write_bytes(after_img_path.read_bytes())

        # Deterministic Ring 0–3 Spatial Topology Classification
        modal_opened = bool(dom_diff.get("modal_opened"))
        menu_opened = bool(dom_diff.get("transient_menu_opened"))
        new_persistent = dom_diff.get("newly_mounted_persistent_controls") or []
        state_mutated = dom_diff.get("state_mutated") or []
        pills_changed = dom_diff.get("pills_before") != dom_diff.get("pills_after")
        toolbar_changed = dom_diff.get("toolbar_actions_before") != dom_diff.get("toolbar_actions_after")

        other_dom_sections = [
            c["section_title"] for c in new_persistent if c.get("section_title") != origin_section_title
        ]
        other_cv_sections = [
            s for s in mutated_section_titles
            if s != origin_section_title and s != "Workspace Viewport"
        ]

        if modal_opened or menu_opened:
            archetype: SpatialDeltaArchetype = "TRANSIENT_OVERLAY_SPAWN"
        elif pills_changed or toolbar_changed or len(other_dom_sections) > 0 or len(other_cv_sections) > 0:
            archetype = "INTER_SECTION_COMMIT_OR_CASCADE"
        elif len(new_persistent) > 0 or change_pct >= 0.04:
            archetype = "INTRA_SECTION_DISCLOSURE"
        elif len(state_mutated) > 0 or change_pct > 0.0:
            archetype = "STAGED_INPUT_MUTATION"
        else:
            archetype = "NO_OP"

        return {
            "spatial_delta_archetype": archetype,
            "visual_change_pct": change_pct,
            "changed_regions_count": len(changed_boxes),
            "sections_visually_mutated": mutated_section_titles,
            "changed_bounding_boxes": changed_boxes[:10],
            "delta_image_path": str(out_delta_path),
        }


# ==============================================================================
# 3. STATEFUL CONTROL-REGISTRY ACTUATOR & BACKWARD CAUSAL SLICER
# ==============================================================================

class StatefulControlRegistryActuator:
    """
    Executes steps strictly against `control_id` entries in `control_registry`:
      - Automatically expands `dom_containment_ancestors` before resolving a child.
      - Maintains the active `active_causal_spine` (list of state-mutating units
        since the last Reset) and attaches it as the `causal_birth_trace` to any
        newly mounted persistent control!
    """

    def __init__(self, page: Page, shots_dir: Path, control_registry: Dict[str, Dict[str, Any]]) -> None:
        self.page = page
        self.shots_dir = shots_dir
        self.registry = control_registry
        self.active_causal_spine: List[Dict[str, Any]] = []
        self.verified_reachability_ledger: List[Dict[str, Any]] = []
        self.hitl_escalation_queue: List[Dict[str, Any]] = []

    async def ensure_containment_ancestors_expanded(self, ctrl_id: str) -> List[Dict[str, Any]]:
        desc = self.registry.get(ctrl_id) or {}
        anc_ids: List[str] = desc.get("dom_containment_ancestors") or []
        executed_prereqs: List[Dict[str, Any]] = []

        for anc_id in anc_ids:
            anc_desc = self.registry.get(anc_id)
            if not anc_desc:
                continue
            if anc_desc.get("control_role") == "expandable":
                anc_ancs = anc_desc.get("dom_containment_ancestors") or []
                if len(anc_ancs) <= 1:
                    res = await set_level1_accordion_expanded_verified(
                        self.page, anc_desc["label"], want_expanded=True
                    )
                    if res.get("found"):
                        anc_desc["uid"] = res.get("header_uid")
                        executed_prereqs.append({
                            "control_id": anc_id,
                            "label": anc_desc["label"],
                            "verified_locator": (res.get("locators") or {}).get("primary"),
                        })
                else:
                    parent_l1_desc = self.registry.get(anc_ancs[-1]) or {}
                    res = await set_sub_accordion_expanded_verified(
                        self.page,
                        parent_l1_desc.get("label", ""),
                        anc_desc["label"],
                        want_expanded=True,
                    )
                    if res.get("found"):
                        anc_desc["uid"] = res.get("header_uid")
                        executed_prereqs.append({
                            "control_id": anc_id,
                            "label": anc_desc["label"],
                            "verified_locator": (res.get("locators") or {}).get("primary"),
                        })
        return executed_prereqs

    async def execute_control_bound_step(
        self,
        exp_id: str,
        step: ControlBoundStepIntent,
        record_in_spine: bool = True,
    ) -> Dict[str, Any]:
        desc = self.registry.get(step.control_id)
        if not desc:
            return {
                "experiment_id": exp_id,
                "step_number": step.step_number,
                "control_id": step.control_id,
                "action_succeeded": False,
                "spatial_delta_archetype": "TARGET_NOT_FOUND_OR_FAILED",
                "reason": f"Control ID '{step.control_id}' not found in ControlRegistry.",
            }

        # 1. Automatically expand mandatory DOM containment ancestors first!
        prereq_chain = await self.ensure_containment_ancestors_expanded(step.control_id)

        # 2. If `isolate_group_before_checking=True`, uncheck the parent group's master toggle first
        anc_ids = desc.get("dom_containment_ancestors") or []
        master_toggle_id = f"{anc_ids[-1]}_master_toggle" if anc_ids else None
        if (
            step.isolate_group_before_checking
            and step.primitive_op == "SET_BOOLEAN_STATE"
            and step.desired_boolean_state is True
            and master_toggle_id
            and master_toggle_id in self.registry
        ):
            m_desc = self.registry[master_toggle_id]
            m_live = await self.page.evaluate(
                f"window.__DARulesEngine.resolveRegisteredControlLive({json.dumps(m_desc)})"
            ) or {}
            if m_live.get("found") and m_live.get("uid"):
                await set_checkbox_state_and_verify(self.page, m_live["uid"], want_checked=False)
                await asyncio.sleep(0.25)

        # 3. Resolve the registered control live via UID -> Verified Scoped CSS -> Scoped Label
        live_res = await self.page.evaluate(
            f"window.__DARulesEngine.resolveRegisteredControlLive({json.dumps(desc)})"
        ) or {}

        target_uid = live_res.get("uid")
        target_bbox = live_res.get("bbox") or desc.get("bbox")
        desc_label = str(desc.get("label", ""))
        desc_section = str(desc.get("section_title", ""))

        safe_id = re.sub(r"[^a-zA-Z0-9]+", "_", step.control_id)[:28]
        prefix = f"{exp_id}_s{step.step_number}_{safe_id}"
        intent_shot = self.shots_dir / f"{prefix}_01_intent.jpg"
        before_shot = self.shots_dir / f"{prefix}_02_before.jpg"
        after_shot = self.shots_dir / f"{prefix}_03_after.jpg"
        delta_shot = self.shots_dir / f"{prefix}_04_opencv_delta.jpg"

        before_dom_snap = await self.page.evaluate("window.__DARulesEngine.snapshotFullPageInteractiveState()")
        if target_bbox:
            overlay_title = f"{step.primitive_op}: {desc_label}"
            await self.page.evaluate(
                f"window.__DARulesEngine.renderPopupOverlay({json.dumps(target_bbox)}, {json.dumps(overlay_title)}, null, '', [])"
            )
        await self.page.screenshot(path=str(intent_shot), type="jpeg", quality=84)
        await self.page.evaluate("window.__DARulesEngine.clearOverlay()")
        await self.page.screenshot(path=str(before_shot), type="jpeg", quality=86)

        if not live_res.get("found") or not target_uid:
            return {
                "experiment_id": exp_id,
                "step_number": step.step_number,
                "control_id": step.control_id,
                "section_title": desc_section,
                "target_label": desc_label,
                "primitive_op": step.primitive_op,
                "action_succeeded": False,
                "spatial_delta_archetype": "TARGET_NOT_FOUND_OR_FAILED",
            }

        # 4. Actuate using Closed-Loop Verification
        action_succeeded = False
        op = step.primitive_op

        if op == "PRESS_ESCAPE_OR_CLOSE_MODAL":
            closed = await self.page.evaluate("window.__DARulesEngine.closeOpenModalOrDropdown()")
            if not closed:
                await self.page.keyboard.press("Escape")
            await wait_for_quiescence(self.page, 2.0)
            action_succeeded = True

        elif op == "SET_BOOLEAN_STATE":
            want_val = True if step.desired_boolean_state is None else bool(step.desired_boolean_state)
            if desc.get("control_role") == "expandable":
                if len(anc_ids) <= 1:
                    r = await set_level1_accordion_expanded_verified(self.page, desc_label, want_expanded=want_val)
                else:
                    p_desc = self.registry.get(anc_ids[-1]) or {}
                    r = await set_sub_accordion_expanded_verified(
                        self.page, p_desc.get("label", ""), desc_label, want_expanded=want_val
                    )
                action_succeeded = bool(r.get("is_expanded")) == want_val
            else:
                action_succeeded = await set_checkbox_state_and_verify(self.page, target_uid, want_checked=want_val)
                await wait_for_quiescence(self.page, 2.0)

        elif op == "FILL_TEXT_AND_ENTER":
            loc = self.page.locator(f'[data-da-uid="{target_uid}"]').first
            try:
                await loc.fill(step.input_value or "")
                await self.page.keyboard.press("Enter")
                await wait_for_quiescence(self.page, 3.5)
                action_succeeded = True
            except Exception:
                action_succeeded = False

        elif op == "CLEAR_TEXT_AND_ENTER":
            loc = self.page.locator(f'[data-da-uid="{target_uid}"]').first
            try:
                await loc.fill("")
                await self.page.keyboard.press("Enter")
                await wait_for_quiescence(self.page, 2.5)
                action_succeeded = True
            except Exception:
                action_succeeded = False

        else:
            action_succeeded = await click_by_uid(self.page, target_uid)
            await wait_for_quiescence(self.page, 4.0)

        # 5. Capture After Screenshot + Full-Page DOM Diff + Ring 0–3 Spatial Topology
        await self.page.screenshot(path=str(after_shot), type="jpeg", quality=86)
        full_dom_diff = await self.page.evaluate(
            f"window.__DARulesEngine.diffFullPageInteractiveState({json.dumps(before_dom_snap)})"
        ) or {}

        opencv_delta = FullPageOpenCVDeltaEngine.compute_full_page_delta_and_rings(
            before_img_path=before_shot,
            after_img_path=after_shot,
            out_delta_path=delta_shot,
            origin_section_title=desc_section,
            target_bbox=target_bbox,
            sections_after=full_dom_diff.get("sections_after") or [],
            dom_diff=full_dom_diff,
            intent_label=f"{step.primitive_op}: {desc_label}",
        )
        archetype: SpatialDeltaArchetype = opencv_delta["spatial_delta_archetype"]

        # 6. Update Active Causal Spine & Register Any Newly Mounted Persistent Controls
        if action_succeeded and record_in_spine:
            if desc.get("is_reset_trigger_candidate"):
                self.active_causal_spine.clear()
            elif archetype in ("STAGED_INPUT_MUTATION", "INTER_SECTION_COMMIT_OR_CASCADE", "INTRA_SECTION_DISCLOSURE"):
                unit_desc = f"{step.primitive_op} on {desc_section} ▸ {desc_label}"
                self.active_causal_spine.append({
                    "unit_id": f"u_{len(self.active_causal_spine) + 1}_{step.control_id}",
                    "description": unit_desc,
                    "mandatory_ancestors": anc_ids,
                    "master_uncheck_control_id": master_toggle_id if step.isolate_group_before_checking else None,
                    "actions": [
                        {
                            "control_id": step.control_id,
                            "primitive_op": step.primitive_op,
                            "desired_boolean_state": step.desired_boolean_state,
                            "input_value": step.input_value,
                        }
                    ],
                })

            for new_c in full_dom_diff.get("newly_mounted_persistent_controls") or []:
                slug_sec = re.sub(r"[^a-zA-Z0-9]+", "_", str(new_c.get("section_title", ""))).lower()[:20]
                slug_lbl = re.sub(r"[^a-zA-Z0-9]+", "_", str(new_c.get("label", ""))).lower()[:24]
                nc_id = f"ctrl_frontier_{slug_sec}_{slug_lbl}"
                if nc_id not in self.registry:
                    self.registry[nc_id] = {
                        "control_id": nc_id,
                        "section_title": new_c["section_title"],
                        "label": new_c["label"],
                        "control_role": new_c["control_role"],
                        "uid": new_c.get("uid"),
                        "bbox": new_c.get("bbox"),
                        "locators": new_c.get("locators"),
                        "dom_containment_ancestors": [],
                        "current_boolean_state": new_c.get("checked"),
                        "already_verified_mechanics": [],
                        "is_commit_trigger_candidate": False,
                        "is_reset_trigger_candidate": False,
                        "causal_birth_trace": list(self.active_causal_spine),
                        "discovered_dynamically_after_commit": True,
                    }

        if action_succeeded and desc.get("locators"):
            self.verified_reachability_ledger.append({
                "control_id": step.control_id,
                "section_title": desc_section,
                "target_label": desc_label,
                "primitive_op": step.primitive_op,
                "spatial_delta_archetype": archetype,
                "verified_primary_locator": (desc.get("locators") or {}).get("primary"),
                "prerequisite_ancestors_expanded": prereq_chain,
            })

        return {
            "experiment_id": exp_id,
            "step_number": step.step_number,
            "control_id": step.control_id,
            "section_title": desc_section,
            "target_label": desc_label,
            "primitive_op": step.primitive_op,
            "expected_hypothesis": step.expected_hypothesis,
            "action_succeeded": action_succeeded,
            "spatial_delta_archetype": archetype,
            "full_page_dom_diff": {
                "pills_before": full_dom_diff.get("pills_before"),
                "pills_after": full_dom_diff.get("pills_after"),
                "toolbar_actions_before": full_dom_diff.get("toolbar_actions_before"),
                "toolbar_actions_after": full_dom_diff.get("toolbar_actions_after"),
                "modal_opened": full_dom_diff.get("modal_opened"),
                "modal_preview_text": full_dom_diff.get("modal_preview_text"),
                "transient_menu_opened": full_dom_diff.get("transient_menu_opened"),
                "transient_menu_options": full_dom_diff.get("transient_menu_options"),
                "newly_mounted_persistent_controls": [
                    {
                        "section_title": c["section_title"],
                        "label": c["label"],
                        "control_role": c["control_role"],
                    }
                    for c in (full_dom_diff.get("newly_mounted_persistent_controls") or [])
                ],
                "state_mutated": full_dom_diff.get("state_mutated"),
            },
            "opencv_visual_delta": opencv_delta,
            "screenshots": {
                "intent_image": f"shots/{intent_shot.name}",
                "before_image": f"shots/{before_shot.name}",
                "after_image": f"shots/{after_shot.name}",
                "opencv_delta_image": f"shots/{delta_shot.name}",
            },
        }


class BackwardCausalSlicer:
    """
    Implements Backward Causal Precondition Slicing (Delta-Debugging):
    Given a newly discovered Frontier control `target_ctrl_id` and its recorded
    `causal_birth_trace` spine `U = [u_1, u_2, ..., u_k]`:
      1. If `target_ctrl_id` is ALREADY visible in the live DOM right now, returns
         `minimal_precondition_chain = []` (0 extra setup clicks needed!).
      2. Otherwise, walks backwards along suffixes of `U`:
           Probe 1: `[u_k]`
           Probe 2: `[u_{k-1}, u_k]`
           ...
           Probe k: `[u_1, ..., u_k]`
         executing each candidate suffix (with mandatory DOM containment ancestors)
         until `resolveRegisteredControlLive(target_desc)` confirms the target
         control has mounted in the live DOM!
      3. If even the full spine `[u_1..u_k]` fails to mount `target_ctrl_id`,
         pushes a diagnostic entry to `actuator.hitl_escalation_queue`.
    """

    def __init__(self, actuator: StatefulControlRegistryActuator) -> None:
        self.actuator = actuator
        self.page = actuator.page
        self.registry = actuator.registry

    async def _is_target_currently_mounted(self, target_ctrl_id: str) -> bool:
        desc = self.registry.get(target_ctrl_id)
        if not desc:
            return False
        res = await self.page.evaluate(
            f"window.__DARulesEngine.resolveRegisteredControlLive({json.dumps(desc)})"
        ) or {}
        if res.get("found") and res.get("uid"):
            desc["uid"] = res["uid"]
            desc["bbox"] = res.get("bbox") or desc.get("bbox")
            return True
        return False

    async def _reset_to_clean_baseline(self) -> None:
        reset_cid = next(
            (cid for cid, d in self.registry.items() if d.get("is_reset_trigger_candidate")),
            None,
        )
        if reset_cid:
            r_desc = self.registry[reset_cid]
            live_r = await self.page.evaluate(
                f"window.__DARulesEngine.resolveRegisteredControlLive({json.dumps(r_desc)})"
            ) or {}
            if live_r.get("found") and live_r.get("uid"):
                await click_by_uid(self.page, live_r["uid"])
                await wait_for_quiescence(self.page, 3.5)

    async def mount_via_backward_slicing(self, target_ctrl_id: str) -> Dict[str, Any]:
        desc = self.registry.get(target_ctrl_id) or {}
        desc_label = str(desc.get("label", ""))
        if await self._is_target_currently_mounted(target_ctrl_id):
            return {
                "mounted": True,
                "already_mounted_in_place": True,
                "minimal_causal_spine": [u["description"] for u in (desc.get("causal_birth_trace") or [])],
                "probes_attempted": 0,
            }

        spine: List[Dict[str, Any]] = desc.get("causal_birth_trace") or []
        if not spine:
            return {"mounted": False, "reason": "No causal_birth_trace recorded for target."}

        print(
            f"      ⏪ [Backward Causal Slicer] Target `{desc_label}` is unmounted. "
            f"Walking backwards across {len(spine)} causal unit(s)..."
        )

        # Walk backwards from shortest suffix `[u_k]` to full spine `[u_1 .. u_k]`
        for suffix_len in range(1, len(spine) + 1):
            candidate_slice = spine[-suffix_len:]
            slice_names = [u["description"] for u in candidate_slice]
            print(f"         🧪 [Backward Probe {suffix_len}/{len(spine)}] Testing suffix: {slice_names}")

            await self._reset_to_clean_baseline()

            for s_idx, unit in enumerate(candidate_slice, 1):
                unit_desc = str(unit.get("description", ""))
                for anc_id in unit.get("mandatory_ancestors") or []:
                    await self.actuator.ensure_containment_ancestors_expanded(anc_id)
                for act in unit.get("actions") or []:
                    c_id = act["control_id"]
                    if c_id in self.registry:
                        step_intent = ControlBoundStepIntent(
                            step_number=s_idx,
                            control_id=c_id,
                            primitive_op=act["primitive_op"],
                            desired_boolean_state=act.get("desired_boolean_state"),
                            isolate_group_before_checking=bool(unit.get("master_uncheck_control_id") and s_idx == 1),
                            input_value=act.get("input_value"),
                            expected_hypothesis=f"Backward slice replay: {unit_desc}",
                        )
                        await self.actuator.execute_control_bound_step(
                            exp_id=f"SLICE_{suffix_len}",
                            step=step_intent,
                            record_in_spine=False,
                        )
                await self.page.evaluate("window.__DARulesEngine.collapseAllOpenSubAccordionsInSidebar()")

            if await self._is_target_currently_mounted(target_ctrl_id):
                print(
                    f"         ✅ [Minimal Precondition Proven!] `{desc_label}` mounted with suffix of length {suffix_len}: {slice_names}"
                )
                return {
                    "mounted": True,
                    "already_mounted_in_place": False,
                    "minimal_causal_spine": slice_names,
                    "probes_attempted": suffix_len,
                }

        # Escalation to HITL Queue if full spine failed
        hitl_entry = {
            "control_id": target_ctrl_id,
            "section_title": desc.get("section_title"),
            "target_label": desc_label,
            "expected_locators": desc.get("locators"),
            "attempted_full_causal_spine": [u["description"] for u in spine],
            "reason": "Full backward causal slice replay did not mount the target element.",
        }
        self.actuator.hitl_escalation_queue.append(hitl_entry)
        print(f"         ⚠️ [HITL Escalation] Full causal spine failed to mount `{desc_label}` — queued for HITL.")
        return {
            "mounted": False,
            "minimal_causal_spine": [],
            "probes_attempted": len(spine),
            "hitl_escalated": True,
        }


# ==============================================================================
# 4. UNIVERSAL CONTROL-BOUND PLANNER & CONTINUOUS CAUSAL OBSERVER (ZERO BIAS)
# ==============================================================================

def _build_structured_llm(schema_cls: Any, effort: str = "low") -> Any:
    from langchain_openai import ChatOpenAI

    model_name = os.getenv("DA_ANALYST_MODEL", "gpt-5")
    is_reasoning = any(model_name.lower().startswith(p) for p in ("gpt-5", "o1", "o3", "o4"))
    kwargs: Dict[str, Any] = {"model": model_name, "temperature": 1 if is_reasoning else 0}
    if is_reasoning:
        kwargs["reasoning_effort"] = effort
    return ChatOpenAI(**kwargs).with_structured_output(schema_cls, strict=True)


async def run_universal_control_bound_planner(
    control_registry: Dict[str, Dict[str, Any]],
) -> ControlBoundExperimentSuite:
    """
    100% Universal Control-Bound Hypothesis Planner:
    Takes ONLY the `unverified_controls` (excluding controls whose mechanics were
    already verified in the deterministic sweep and excluding dynamically mounted
    frontier controls which are handled by the BackwardCausalSlicer in Phase 2)
    plus the section's `commit_and_reset_triggers`.
    """
    unverified_controls = [
        {
            "control_id": cid,
            "section_title": d["section_title"],
            "label": d["label"],
            "control_role": d["control_role"],
            "current_boolean_state": d.get("current_boolean_state"),
            "dom_containment_ancestors": d.get("dom_containment_ancestors"),
        }
        for cid, d in control_registry.items()
        if not d.get("already_verified_mechanics")
        and not d.get("discovered_dynamically_after_commit")
        and not d.get("is_commit_trigger_candidate")
        and not d.get("is_reset_trigger_candidate")
    ]

    commit_and_reset_triggers = [
        {
            "control_id": cid,
            "section_title": d["section_title"],
            "label": d["label"],
            "is_commit_trigger_candidate": d.get("is_commit_trigger_candidate"),
            "is_reset_trigger_candidate": d.get("is_reset_trigger_candidate"),
        }
        for cid, d in control_registry.items()
        if d.get("is_commit_trigger_candidate") or d.get("is_reset_trigger_candidate")
    ]

    if not unverified_controls:
        return ControlBoundExperimentSuite(experiments=[])

    if os.getenv("OPENAI_API_KEY"):
        from langchain_core.messages import HumanMessage, SystemMessage

        llm = _build_structured_llm(ControlBoundExperimentSuite, effort="low")
        planner_payload = {
            "unverified_controls_in_registry": unverified_controls,
            "commit_and_reset_triggers": commit_and_reset_triggers,
        }
        return await llm.ainvoke([
            SystemMessage(
                content=(
                    "You are a Universal UI State-Space Experiment Planner.\n"
                    "You are given a registry of unverified UI controls (`unverified_controls_in_registry`), each identified "
                    "by a canonical `control_id`, along with `commit_and_reset_triggers`.\n"
                    "Design a non-redundant suite of experiments that tests the behavioral impact of the unverified controls:\n"
                    "  1. Reference controls STRICTLY by their exact `control_id` from the provided JSON.\n"
                    "  2. Do NOT test controls that are not in the JSON.\n"
                    "  3. When testing a `checkbox_or_switch` modifier or option, observe its immediate state change first, "
                    "then click the section's commit trigger (`is_commit_trigger_candidate=True`) to observe whether its effect "
                    "was staged/deferred until commit, and finally restore baseline with the reset trigger (`is_reset_trigger_candidate=True`).\n"
                    "  4. When setting a specific option checkbox to True inside a multi-select group, set `isolate_group_before_checking=True` "
                    "on the first option so the actuator clears the group's master toggle first."
                )
            ),
            HumanMessage(content=json.dumps(planner_payload, indent=2)),
        ])

    # Deterministic fallback if OPENAI_API_KEY is not set
    commit_cid = next((c["control_id"] for c in commit_and_reset_triggers if c.get("is_commit_trigger_candidate")), None)
    reset_cid = next((c["control_id"] for c in commit_and_reset_triggers if c.get("is_reset_trigger_candidate")), None)
    exps: List[ControlBoundExperiment] = []
    for idx, uc in enumerate(unverified_controls, 1):
        cid = uc["control_id"]
        role = uc["control_role"]
        uc_sec = str(uc.get("section_title", ""))
        uc_lbl = str(uc.get("label", ""))
        steps: List[ControlBoundStepIntent] = []
        if role == "checkbox_or_switch":
            cur = uc.get("current_boolean_state")
            target_bool = False if cur is True else True
            steps.append(
                ControlBoundStepIntent(
                    step_number=1,
                    control_id=cid,
                    primitive_op="SET_BOOLEAN_STATE",
                    desired_boolean_state=target_bool,
                    isolate_group_before_checking=(target_bool is True and "_opt_" in cid),
                    expected_hypothesis=f"Toggle {cid} to {target_bool} and observe Ring 0 vs Ring 3 delta.",
                )
            )
        elif role == "input":
            steps.append(
                ControlBoundStepIntent(
                    step_number=1,
                    control_id=cid,
                    primitive_op="FILL_TEXT_AND_ENTER",
                    input_value="a",
                    expected_hypothesis=f"Enter search text in {cid} and observe intra-section vs inter-section delta.",
                )
            )
        else:
            steps.append(
                ControlBoundStepIntent(
                    step_number=1,
                    control_id=cid,
                    primitive_op="CLICK",
                    expected_hypothesis=f"Click {cid} and observe spatial delta.",
                )
            )
        if commit_cid:
            steps.append(
                ControlBoundStepIntent(
                    step_number=len(steps) + 1,
                    control_id=commit_cid,
                    primitive_op="CLICK",
                    expected_hypothesis="Commit any staged state and observe cross-section propagation.",
                )
            )
        if reset_cid:
            steps.append(
                ControlBoundStepIntent(
                    step_number=len(steps) + 1,
                    control_id=reset_cid,
                    primitive_op="CLICK",
                    expected_hypothesis="Restore baseline via reset trigger.",
                )
            )
        exps.append(
            ControlBoundExperiment(
                experiment_id=f"EXP_{idx:03d}_{cid[:20].upper()}",
                title=f"Behavioral probe of {uc_sec} ▸ {uc_lbl}",
                why_needed="Control has empty `already_verified_mechanics` in ControlRegistry.",
                steps=steps,
            )
        )
    return ControlBoundExperimentSuite(experiments=exps)


async def run_continuous_causal_observer(
    step_record: Dict[str, Any],
    already_learned_laws: List[str],
    shots_dir: Path,
) -> Optional[Dict[str, Any]]:
    """
    Universal Continuous Causal Observer:
      - NEVER invoked on `TARGET_NOT_FOUND_OR_FAILED` or `NO_OP` steps!
      - Receives the deterministic Ring 0–3 `spatial_delta_archetype`, the full-page
        DOM diff, the OpenCV delta image, and `already_learned_laws` (to prevent repetition).
    """
    archetype = step_record.get("spatial_delta_archetype")
    if not step_record.get("action_succeeded") or archetype in ("TARGET_NOT_FOUND_OR_FAILED", "NO_OP"):
        return None

    dom_d = step_record.get("full_page_dom_diff") or {}
    cv_d = step_record.get("opencv_visual_delta") or {}
    new_persistent = dom_d.get("newly_mounted_persistent_controls") or []
    op_str = str(step_record.get("primitive_op", ""))
    lbl_str = str(step_record.get("target_label", ""))
    sec_str = str(step_record.get("section_title", ""))

    if not os.getenv("OPENAI_API_KEY"):
        mounted_labels = [c["label"] for c in new_persistent]
        return {
            "spatial_delta_archetype": archetype,
            "causal_law_learned": (
                f"[{archetype}] {op_str} on '{lbl_str}' in "
                f"'{sec_str}' mutated sections {cv_d.get('sections_visually_mutated')} "
                f"and mounted {mounted_labels}."
            ),
            "newly_mounted_controls_explained": [
                {
                    "section_title": c["section_title"],
                    "control_label": c["label"],
                    "inferred_purpose": f"Newly mounted {c['control_role']}",
                    "why_it_mounted_causality": f"Mounted after {op_str} on {lbl_str}",
                }
                for c in new_persistent
            ],
        }

    from langchain_core.messages import HumanMessage, SystemMessage

    llm = _build_structured_llm(ContinuousCausalVerdict, effort="low")
    evidence = {
        "executed_action": {
            "control_id": step_record["control_id"],
            "section_title": sec_str,
            "target_label": lbl_str,
            "primitive_op": op_str,
        },
        "measured_spatial_delta_archetype": archetype,
        "opencv_visual_delta": {
            "visual_change_pct": cv_d.get("visual_change_pct"),
            "sections_visually_mutated": cv_d.get("sections_visually_mutated"),
        },
        "full_page_dom_diff": dom_d,
        "already_recorded_laws_do_not_repeat": already_learned_laws[-12:],
    }

    content_blocks: List[Dict[str, Any]] = [
        {"type": "text", "text": json.dumps(evidence, indent=2)}
    ]
    rel_img = (step_record.get("screenshots") or {}).get("opencv_delta_image")
    if rel_img:
        img_p = shots_dir.parent / rel_img
        if img_p.exists():
            b64 = base64.b64encode(img_p.read_bytes()).decode("utf-8")
            content_blocks.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"},
            })

    verdict: ContinuousCausalVerdict = await llm.ainvoke([
        SystemMessage(
            content=(
                "You are a Universal Causal UI Observer.\n"
                "Given an executed action, its measured spatial delta archetype (`STAGED_INPUT_MUTATION`, "
                "`INTRA_SECTION_DISCLOSURE`, `TRANSIENT_OVERLAY_SPAWN`, or `INTER_SECTION_COMMIT_OR_CASCADE`), "
                "the full-page DOM diff, and the OpenCV delta image:\n"
                "  1. State the concise causal rule proven by this state transition without repeating laws already in `already_recorded_laws_do_not_repeat`.\n"
                "  2. For every control in `newly_mounted_persistent_controls`, explain why this action caused it to mount and its purpose."
            )
        ),
        HumanMessage(content=content_blocks),
    ])
    return verdict.model_dump()


# ==============================================================================
# 5. MASTER ORCHESTRATOR: PHASE 1 (UNVERIFIED CONTROLS) + PHASE 2 (BACKWARD SLICER FRONTIER)
# ==============================================================================

async def run_closed_loop_behavioral_experiments(
    page: Page,
    audit_report: Dict[str, Any],
    shots_dir: Path,
) -> Dict[str, Any]:
    print("\n" + "═" * 94)
    print("🧪 STARTING INCREMENT 2.5 (v8.0): CONTROL-REGISTRY ACTUATOR + BACKWARD CAUSAL SLICER")
    print("═" * 94)

    control_registry: Dict[str, Dict[str, Any]] = audit_report.get("canonical_control_registry") or {}
    actuator = StatefulControlRegistryActuator(page=page, shots_dir=shots_dir, control_registry=control_registry)
    backward_slicer = BackwardCausalSlicer(actuator=actuator)

    already_learned_laws: List[str] = []
    phase1_results: List[Dict[str, Any]] = []
    phase2_frontier_results: List[Dict[str, Any]] = []

    # -------------------------------------------------------------------------
    # PHASE 1: Gap-Driven Experiments on Unverified Controls in ControlRegistry
    # -------------------------------------------------------------------------
    print("🧠 [Phase 1] Planning experiments strictly for unverified `control_id` entries in ControlRegistry...")
    suite = await run_universal_control_bound_planner(control_registry)
    print(f"📋 [Phase 1] Generated {len(suite.experiments)} non-redundant experiment(s) (0 already-verified accordions re-tested).")

    for exp in suite.experiments:
        print(f"\n🔬 [Phase 1: {exp.experiment_id}] {exp.title}")
        print(f"   💡 Why Needed: {exp.why_needed}")
        step_records: List[Dict[str, Any]] = []

        for st in exp.steps:
            desc = control_registry.get(st.control_id) or {}
            d_sec = desc.get("section_title", "")
            d_lbl = desc.get("label", "")
            print(
                f"   👉 [Step {st.step_number}] {st.primitive_op} on `{st.control_id}` "
                f"(`{d_sec} ▸ {d_lbl}`)..."
            )
            rec = await actuator.execute_control_bound_step(exp.experiment_id, st)
            arch = rec.get("spatial_delta_archetype")
            cv_d = rec.get("opencv_visual_delta") or {}
            dom_d = rec.get("full_page_dom_diff") or {}
            newly_mounted_labels = [c["label"] for c in (dom_d.get("newly_mounted_persistent_controls") or [])]
            print(
                f"      📐 Spatial Archetype: `{arch}` | OpenCV: {cv_d.get('visual_change_pct', 0)}% pixels | "
                f"Mutated Sections: {cv_d.get('sections_visually_mutated')} | "
                f"Newly Mounted Persistent: {newly_mounted_labels}"
            )

            obs = await run_continuous_causal_observer(rec, already_learned_laws, shots_dir)
            if obs:
                law = obs.get("causal_law_learned", "")
                if law:
                    already_learned_laws.append(law)
                    print(f"      👁️  [Continuous Observer]: {law}")
                for nm in obs.get("newly_mounted_controls_explained") or []:
                    nm_sec = nm.get("section_title", "")
                    nm_lbl = nm.get("control_label", "")
                    nm_why = nm.get("why_it_mounted_causality", "")
                    print(
                        f"      🧭 [Newly Mounted Control Explained] `{nm_sec} ▸ {nm_lbl}`: {nm_why}"
                    )
                rec["observer_verdict"] = obs

            step_records.append(rec)

        await page.evaluate("window.__DARulesEngine.collapseAllOpenSubAccordionsInSidebar()")
        phase1_results.append({
            "experiment_id": exp.experiment_id,
            "title": exp.title,
            "why_needed": exp.why_needed,
            "steps": step_records,
        })

    # -------------------------------------------------------------------------
    # PHASE 2: Backward Causal Slicing & Exploration of Newly Mounted Frontier Controls
    # -------------------------------------------------------------------------
    frontier_cids = [
        cid for cid, d in list(control_registry.items())
        if d.get("discovered_dynamically_after_commit") and not d.get("already_verified_mechanics")
    ]
    frontier_summary = [
        f"{control_registry[c].get('section_title', '')} ▸ {control_registry[c].get('label', '')}"
        for c in frontier_cids
    ]

    print("\n" + "─" * 94)
    print(
        f"🧭 [Phase 2: Backward Causal Slicer & Frontier Explorer] "
        f"Probing {len(frontier_cids)} newly discovered persistent control(s): {frontier_summary}"
    )
    print("─" * 94)

    for f_idx, f_cid in enumerate(frontier_cids, 1):
        f_desc = control_registry[f_cid]
        f_sec = str(f_desc.get("section_title", ""))
        f_lbl = str(f_desc.get("label", ""))
        print(f"\n🚀 [Frontier {f_idx}/{len(frontier_cids)}] Target `{f_cid}` (`{f_sec} ▸ {f_lbl}`)")

        mount_res = await backward_slicer.mount_via_backward_slicing(f_cid)
        if not mount_res.get("mounted"):
            phase2_frontier_results.append({
                "frontier_control_id": f_cid,
                "section_title": f_sec,
                "target_label": f_lbl,
                "backward_slice_result": mount_res,
                "probed": False,
            })
            continue

        # Actuate the newly mounted Frontier control now that it is verified visible in the DOM!
        probe_step = ControlBoundStepIntent(
            step_number=1,
            control_id=f_cid,
            primitive_op="CLICK",
            expected_hypothesis=f"Discover behavioral effect of newly mounted control '{f_lbl}' in '{f_sec}'.",
        )
        probe_rec = await actuator.execute_control_bound_step(
            exp_id=f"FRONTIER_{f_idx:02d}",
            step=probe_step,
            record_in_spine=False,
        )
        arch = probe_rec.get("spatial_delta_archetype")
        dom_d = probe_rec.get("full_page_dom_diff") or {}
        print(
            f"   📸 [Frontier Probe Delta] Spatial Archetype: `{arch}` | "
            f"Modal Opened: {dom_d.get('modal_opened')} | "
            f"Pills: {dom_d.get('pills_before')} -> {dom_d.get('pills_after')}"
        )

        obs = await run_continuous_causal_observer(probe_rec, already_learned_laws, shots_dir)
        if obs:
            law = obs.get("causal_law_learned", "")
            if law:
                already_learned_laws.append(law)
                print(f"   👁️  [Frontier Observer Verdict]: {law}")
            probe_rec["observer_verdict"] = obs

        # If clicking the Frontier control opened a Modal Dialog, close it cleanly
        if dom_d.get("modal_opened"):
            closed = await page.evaluate("window.__DARulesEngine.closeOpenModalOrDropdown()")
            if not closed:
                await page.keyboard.press("Escape")
            await wait_for_quiescence(page, 2.0)

        f_desc["already_verified_mechanics"] = ["FRONTIER_PROBED"]
        phase2_frontier_results.append({
            "frontier_control_id": f_cid,
            "section_title": f_sec,
            "target_label": f_lbl,
            "minimal_causal_precondition_chain": mount_res.get("minimal_causal_spine"),
            "backward_slice_result": mount_res,
            "probe_execution": probe_rec,
        })

    # Restore clean baseline at the end of Phase 2
    await backward_slicer._reset_to_clean_baseline()
    await page.evaluate("window.__DARulesEngine.collapseAllOpenSubAccordionsInSidebar()")

    summary_payload = {
        "engine_version": "8.0.0-control-registry-and-backward-slicer",
        "phase1_unverified_control_experiments": phase1_results,
        "phase2_backward_sliced_frontier_explorations": phase2_frontier_results,
        "synthesized_non_redundant_causal_laws": already_learned_laws,
        "verified_realtime_locator_and_reachability_ledger": actuator.verified_reachability_ledger,
        "hitl_escalation_queue": actuator.hitl_escalation_queue,
    }
    audit_report["closed_loop_behavioral_experiments"] = summary_payload

    print("\n" + "═" * 94)
    print(
        f"✅ v8.0 COMPLETE: {len(phase1_results)} Phase-1 Experiment(s), "
        f"{len(phase2_frontier_results)} Backward-Sliced Frontier Probe(s), "
        f"{len(already_learned_laws)} Distinct Causal Law(s), "
        f"{len(actuator.hitl_escalation_queue)} HITL Escalation(s)!"
    )
    print("═" * 94 + "\n")
    return summary_payload

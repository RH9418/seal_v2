#!/usr/bin/env python3
"""
SEAL v2 — harvester/state_ledger.py
================================================================================
Universal Compositional Action-DSL Schemas, Pre/Post DOM Causal Diff Engine,
Session-Wide Persistent Shell Cache, and Deterministic Coverage State Ledger.
================================================================================
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


PhysicsPrimitiveType = Literal[
    "ACTIVATE",
    "CONTEXT_ACTIVATE",
    "HOVER_AND_ACTIVATE",
    "SET_VALUE",
    "RECURSIVE_EXPAND_SWEEP",
    "HORIZONTAL_COLUMN_SWEEP",
    "INSPECT_ACTIVE_OVERLAY",
    "REVERT_OR_CLOSE",
]


class DOMSearchDescriptor(BaseModel):
    section_title: str = Field(description="Title of the container section.")
    section_scope_selector: str = Field(description="Scoped CSS selector of the container.")
    section_dom_uid: Optional[str] = Field(default=None)
    candidate_id: Optional[str] = Field(default=None)
    semantic_category: str = Field(default="INTERACTIVE_CONTROL")
    label_contains: Optional[str] = Field(default=None)


class AtomicOperation(BaseModel):
    op_index: int
    primitive: PhysicsPrimitiveType
    target_search: DOMSearchDescriptor
    secondary_hover_or_commit_search: Optional[DOMSearchDescriptor] = None
    input_value: Optional[str] = None
    expect_effect: str


class CompositionalActionPlan(BaseModel):
    plan_id: str
    feature_goal: str
    target_component_id: str
    kb_domain_or_law_ref: str
    operations: List[AtomicOperation]
    leaves_downstream_mounted: bool = False


class ComponentSemanticClassification(BaseModel):
    component_id: str
    section_title: str
    assigned_layer: int
    archetype: str
    functional_summary: str


class WaveExplorationPlan(BaseModel):
    wave_index: int
    component_classifications: List[ComponentSemanticClassification]
    action_plans: List[CompositionalActionPlan]


class AdaptiveFollowupDecision(BaseModel):
    should_execute_followup: bool
    explanation: str
    followup_operation: Optional[AtomicOperation] = None
    learned_client_rule_note: Optional[str] = None


class CausalStep(BaseModel):
    step_index: int
    primitive: str
    action_type: str
    source_component_id: str
    source_section_title: str
    target_label: str
    feature_goal: str
    locators: Dict[str, Any]
    postcondition_summary: str


class CausalDelta(BaseModel):
    newly_mounted_sections: List[Dict[str, Any]] = Field(default_factory=list)
    newly_mounted_overlays: List[Dict[str, Any]] = Field(default_factory=list)
    mutated_sections: List[Dict[str, Any]] = Field(default_factory=list)
    newly_enabled_controls: List[Dict[str, Any]] = Field(default_factory=list)
    geometry_or_fullscreen_changes: List[Dict[str, Any]] = Field(default_factory=list)
    pill_chevron_stepping_mounted: bool = False
    active_pills_after: List[Dict[str, Any]] = Field(default_factory=list)


class SessionShellCache:
    """
    Caches persistent application-shell components (`Top Workspace Navigation Bar`,
    `Active Filter Summary Pill Bar`, `Global Filter Sidebar`) across tabs so
    Global Filter Waterfalls and `LAW_08` are audited ONCE per session instead of
    repeating on every tab!
    """
    def __init__(self) -> None:
        self.global_filter_audited: bool = False
        self.cached_global_filter_comp: Optional[Dict[str, Any]] = None
        self.cached_law08_evidence: Optional[Dict[str, Any]] = None


GLOBAL_SHELL_CACHE = SessionShellCache()


class CausalDiffEngine:
    """
    Computes structural, data, and state deltas between two workspace snapshots.
    Keys sections by `(tag, normalized_title)` so index shifts (`nth=0` vs `nth=1`)
    never register as fake "newly mounted" duplicate components!
    """

    @staticmethod
    def _section_key(sec: Dict[str, Any]) -> str:
        tag = (sec.get("tag") or "").strip().lower()
        title = (sec.get("title") or "").strip().lower()
        return f"{tag}::{title}"

    @classmethod
    def compute_delta(
        cls,
        before_snap: Dict[str, Any],
        after_snap: Dict[str, Any],
    ) -> CausalDelta:
        delta = CausalDelta(active_pills_after=after_snap.get("active_pills", []))
        before_map = {cls._section_key(s): s for s in before_snap.get("sections", [])}
        after_map = {cls._section_key(s): s for s in after_snap.get("sections", [])}

        for key, after_sec in after_map.items():
            before_sec = before_map.get(key)
            if not before_sec:
                delta.newly_mounted_sections.append(after_sec)
                continue

            before_grid = before_sec.get("grid_snapshot")
            after_grid = after_sec.get("grid_snapshot")
            if not before_grid and after_grid:
                delta.newly_mounted_sections.append(after_sec)
                continue

            mutations: Dict[str, Any] = {}
            if before_grid and after_grid:
                b_total = (before_grid.get("pagination_meta") or {}).get("total_items")
                a_total = (after_grid.get("pagination_meta") or {}).get("total_items")
                if b_total != a_total:
                    mutations["pagination_total_changed"] = {"before": b_total, "after": a_total}
                if before_grid.get("breadcrumbs") != after_grid.get("breadcrumbs"):
                    mutations["breadcrumbs_changed"] = {
                        "before": before_grid.get("breadcrumbs"),
                        "after": after_grid.get("breadcrumbs"),
                    }

            if before_sec.get("context_header_tokens") != after_sec.get("context_header_tokens"):
                mutations["context_header_changed"] = {
                    "before": before_sec.get("context_header_tokens"),
                    "after": after_sec.get("context_header_tokens"),
                }
            if mutations:
                delta.mutated_sections.append({
                    "section_title": after_sec.get("title"),
                    "section_scope_selector": after_sec.get("section_scope_selector"),
                    "mutations": mutations,
                })

            before_ctrls = {c.get("label"): c for c in before_sec.get("affordance_candidates", [])}
            for after_ctrl in after_sec.get("affordance_candidates", []):
                lbl = after_ctrl.get("label")
                b_ctrl = before_ctrls.get(lbl)
                if b_ctrl and b_ctrl.get("is_disabled") is True and after_ctrl.get("is_disabled") is False:
                    delta.newly_enabled_controls.append({
                        "section_title": after_sec.get("title"),
                        "section_scope_selector": after_sec.get("section_scope_selector"),
                        "control": after_ctrl,
                    })

        before_ov = {o.get("text_preview", "") for o in before_snap.get("active_overlays", [])}
        for ov in after_snap.get("active_overlays", []):
            if ov.get("text_preview", "") not in before_ov:
                delta.newly_mounted_overlays.append(ov)

        before_chev = any(p.get("has_stepping_chevrons") for p in before_snap.get("active_pills", []))
        after_chev = any(p.get("has_stepping_chevrons") for p in after_snap.get("active_pills", []))
        if not before_chev and after_chev:
            delta.pill_chevron_stepping_mounted = True

        return delta


class CoverageStateLedger:
    def __init__(self, tab_name: str) -> None:
        self.tab_name = tab_name
        self.comp_counter = 1
        self.components_by_key: Dict[str, Dict[str, Any]] = {}
        self.components_by_id: Dict[str, Dict[str, Any]] = {}
        self.executed_plan_keys: set[str] = set()
        self.law08_evidence: Optional[Dict[str, Any]] = GLOBAL_SHELL_CACHE.cached_law08_evidence

    def register_or_update_sections(
        self,
        sections: List[Dict[str, Any]],
        wave_index: int,
        triggering_chain: Optional[List[CausalStep]] = None,
        mounted_by_description: str = "Baseline (Immediate)",
    ) -> List[Dict[str, Any]]:
        newly_registered: List[Dict[str, Any]] = []
        chain_dicts = [s.model_dump() for s in (triggering_chain or [])]

        for sec in sections:
            key = CausalDiffEngine._section_key(sec)
            if key not in self.components_by_key:
                cid = f"COMP_{self.comp_counter}"
                self.comp_counter += 1
                tag = (sec.get("tag") or "").lower()

                # Assign accurate default archetype & layer immediately from structural signature
                grid_snap = sec.get("grid_snapshot")
                if tag == "aeap-primary-toolbar":
                    default_arch, default_layer = "ARCHETYPE_WORKSPACE_NAVIGATION_BAR", 1
                elif tag == "aeap-simple-active-toolbar":
                    default_arch, default_layer = "ARCHETYPE_ACTIVE_CONTEXT_PILL_BAR", 1
                elif tag == "esp-simple-side-filter-panel-v1":
                    default_arch, default_layer = "ARCHETYPE_PERSISTENT_MULTI_DIMENSION_FILTER_PANEL", 2
                elif grid_snap and grid_snap.get("is_temporal_matrix"):
                    default_arch, default_layer = "ARCHETYPE_TIME_SERIES_TEMPORAL_MATRIX_GRID", max(4, 3 + wave_index)
                elif sec.get("has_ag_grid"):
                    default_arch, default_layer = "ARCHETYPE_ENTITY_HIERARCHY_DATA_GRID", 3 if wave_index == 0 else (3 + wave_index)
                elif sec.get("has_svg_chart") or tag == "esp-chart-container":
                    default_arch, default_layer = "ARCHETYPE_TIME_SERIES_CHART_PANEL", max(4, 3 + wave_index)
                elif tag == "esp-complex-filter":
                    default_arch, default_layer = "ARCHETYPE_BATCH_COMMIT_COMPLEX_FILTER_PANEL", 3 if wave_index == 0 else (3 + wave_index)
                else:
                    default_arch, default_layer = "ARCHETYPE_AUTO_APPLY_LOCAL_FILTER_BAR", 3

                entry = {
                    "component_id": cid,
                    "tab_name": self.tab_name,
                    "title": sec.get("title"),
                    "tag": tag,
                    "section_scope_selector": sec.get("section_scope_selector"),
                    "dom_uid": sec.get("dom_uid"),
                    "bbox": sec.get("bbox"),
                    "has_ag_grid": bool(sec.get("has_ag_grid")),
                    "has_svg_chart": bool(sec.get("has_svg_chart")),
                    "discovered_in_wave": wave_index,
                    "mounted_on_initial_load": len(chain_dicts) == 0,
                    "mounted_by_causal_action": mounted_by_description,
                    "causal_reachability_chain": chain_dicts,
                    "assigned_layer": default_layer,
                    "archetype": default_arch,
                    "functional_summary": "",
                    "context_header_tokens": sec.get("context_header_tokens", []),
                    "affordance_candidates": sec.get("affordance_candidates", []),
                    "grid_snapshot": grid_snap,
                    "dimension_tab_states": {},
                    "popups_and_modals_audit": [],
                    "column_filters_audit": [],
                    "drill_context_menu_audit": None,
                    "inline_status_dropdown_audit": None,
                    "is_planned": False,
                }

                # Reuse cached Global Filter Sidebar audit if already completed on an earlier tab
                if tag == "esp-simple-side-filter-panel-v1" and GLOBAL_SHELL_CACHE.global_filter_audited and GLOBAL_SHELL_CACHE.cached_global_filter_comp:
                    cached = GLOBAL_SHELL_CACHE.cached_global_filter_comp
                    entry["dimension_tab_states"] = cached.get("dimension_tab_states", {})
                    entry["popups_and_modals_audit"] = cached.get("popups_and_modals_audit", [])
                    entry["mounted_by_causal_action"] = cached.get("mounted_by_causal_action", mounted_by_description)
                    entry["causal_reachability_chain"] = cached.get("causal_reachability_chain", chain_dicts)
                    entry["is_planned"] = True

                self.components_by_key[key] = entry
                self.components_by_id[cid] = entry
                if not entry["is_planned"]:
                    newly_registered.append(entry)
            else:
                existing = self.components_by_key[key]
                existing["dom_uid"] = sec.get("dom_uid")
                existing["section_scope_selector"] = sec.get("section_scope_selector")
                if sec.get("context_header_tokens"):
                    existing["context_header_tokens"] = sec["context_header_tokens"]
                if sec.get("grid_snapshot"):
                    existing["grid_snapshot"] = sec["grid_snapshot"]
                    existing["has_ag_grid"] = True

        return newly_registered

    def apply_classifications(self, classifications: List[ComponentSemanticClassification]) -> None:
        for cls_item in classifications:
            comp = self.components_by_id.get(cls_item.component_id)
            if comp:
                comp["assigned_layer"] = cls_item.assigned_layer
                comp["archetype"] = cls_item.archetype
                comp["functional_summary"] = cls_item.functional_summary
                comp["is_planned"] = True

    def get_unplanned_components(self) -> List[Dict[str, Any]]:
        return [c for c in self.components_by_id.values() if not c.get("is_planned")]

    def mark_plan_executed(self, comp_id: str, feature_goal: str) -> None:
        self.executed_plan_keys.add(f"{comp_id}::{feature_goal}")

    def is_plan_executed(self, comp_id: str, feature_goal: str) -> bool:
        return f"{comp_id}::{feature_goal}" in self.executed_plan_keys
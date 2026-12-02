#!/usr/bin/env python3
"""
SEAL v2 — harvester/kb_manager.py
================================================================================
Two-Tier Knowledge Base Manager:
  • Tier 1: `Config/Demand_Analysis/da_universal.json` (v4.0.0 Exhaustive Domain & Physics KB)
  • Tier 2: `Config/Demand_Analysis/clients/<client_id>_learned_kb.json` (Self-Learning Client KB)
================================================================================
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List


class KnowledgeBaseManager:
    def __init__(
        self,
        client_id: str,
        universal_kb_path: Path = Path("./Config/Demand_Analysis/da_universal.json"),
        clients_dir: Path = Path("./Config/Demand_Analysis/clients"),
    ) -> None:
        self.client_id = client_id.strip().lower()
        self.universal_kb_path = universal_kb_path
        self.clients_dir = clients_dir
        self.clients_dir.mkdir(parents=True, exist_ok=True)
        self.client_kb_path = self.clients_dir / f"{self.client_id}_learned_kb.json"

        self.universal_kb: Dict[str, Any] = self._load_universal_kb()
        self.client_kb: Dict[str, Any] = self._load_or_init_client_kb()

    def _load_universal_kb(self) -> Dict[str, Any]:
        if self.universal_kb_path.exists():
            return json.loads(self.universal_kb_path.read_text(encoding="utf-8"))
        raise FileNotFoundError(f"Universal DA KB not found at {self.universal_kb_path}")

    def _load_or_init_client_kb(self) -> Dict[str, Any]:
        if self.client_kb_path.exists():
            try:
                return json.loads(self.client_kb_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        initial = {
            "client_id": self.client_id,
            "last_updated": datetime.now().isoformat(),
            "discovered_workbooks_and_tabs": [],
            "discovered_global_dimensions": [],
            "tab_topologies": {},
            "verified_causal_rules": [],
        }
        self.client_kb_path.write_text(json.dumps(initial, indent=2), encoding="utf-8")
        return initial

    def build_wave_reasoning_context(
        self,
        tab_name: str,
        unplanned_sections: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        domains = self.universal_kb.get("2_exhaustive_behavioral_mechanics_by_domain") or {}
        selected_domains: Dict[str, Any] = {}

        has_nav = any(s.get("tag") in ("aeap-primary-toolbar", "aeap-simple-active-toolbar") for s in unplanned_sections)
        has_gfilter = any(s.get("tag") == "esp-simple-side-filter-panel-v1" for s in unplanned_sections)
        has_grid = any(s.get("has_ag_grid") for s in unplanned_sections)
        has_matrix = any((s.get("grid_snapshot") or {}).get("is_temporal_matrix") for s in unplanned_sections)
        has_chart = any(s.get("has_svg_chart") for s in unplanned_sections)
        has_cfilter = any(s.get("tag") == "esp-complex-filter" or "filter" in (s.get("title") or "").lower() for s in unplanned_sections)

        if has_nav:
            selected_domains["DOMAIN_01_AUTH_LAUNCHER_AND_TOP_LEVEL_NAVIGATION"] = domains.get("DOMAIN_01_AUTH_LAUNCHER_AND_TOP_LEVEL_NAVIGATION")
            selected_domains["DOMAIN_05_AGGREGATE_VALUES_MODE_AND_UNAGGREGATED_PILL_STEPPING"] = domains.get("DOMAIN_05_AGGREGATE_VALUES_MODE_AND_UNAGGREGATED_PILL_STEPPING")
        if has_gfilter:
            for k in (
                "DOMAIN_02_GLOBAL_FILTER_SIDEBAR_WATERFALLS_AND_CASCADING_SCOPE",
                "DOMAIN_03_GLOBAL_FILTER_SEARCH_MATCH_LIST_AND_RETAIN_SELECTION",
                "DOMAIN_04_SAVED_FILTER_PRESETS_BOOKMARKS_AND_DEFAULT_PROFILE",
                "DOMAIN_05_AGGREGATE_VALUES_MODE_AND_UNAGGREGATED_PILL_STEPPING",
            ):
                selected_domains[k] = domains.get(k)
        if has_grid:
            for k in (
                "DOMAIN_06_DATA_GRID_COLUMNS_SORTING_PINNING_EXPORT_AND_PREFERENCES",
                "DOMAIN_07_COLUMN_FILTER_MODAL_AND_DUAL_CONDITION_ALGEBRA",
                "DOMAIN_08_HIERARCHY_DRILL_UP_DOWN_ACROSS_AND_MULTI_SELECT",
                "DOMAIN_09_DOWNSTREAM_LOCATION_GRID_AND_SUMMARY_TOTALS_RECONCILIATION",
            ):
                selected_domains[k] = domains.get(k)
        if has_matrix:
            for k in (
                "DOMAIN_12_TEMPORAL_MATRIX_GRID_MATH_FLAGS_AND_TIMEZONE_GUARDS",
                "DOMAIN_13_FORECAST_OVERRIDE_AND_PLANNER_FLAG_MODALS_AND_DISAGGREGATION",
            ):
                selected_domains[k] = domains.get(k)
        if has_chart:
            selected_domains["DOMAIN_11_TIME_SERIES_CHART_AND_BIDIRECTIONAL_GRID_SYNC"] = domains.get("DOMAIN_11_TIME_SERIES_CHART_AND_BIDIRECTIONAL_GRID_SYNC")
        if has_cfilter:
            selected_domains["DOMAIN_10_LOCAL_AND_COMPLEX_FILTER_PANELS"] = domains.get("DOMAIN_10_LOCAL_AND_COMPLEX_FILTER_PANELS")

        selected_domains["DOMAIN_14_SPECIALIZED_WORKBENCHES_EXPORT_FVA_AND_NEW_ITEM_CLONING"] = domains.get(
            "DOMAIN_14_SPECIALIZED_WORKBENCHES_EXPORT_FVA_AND_NEW_ITEM_CLONING"
        )

        return {
            "active_tab": tab_name,
            "universal_physics_primitives_dsl": self.universal_kb.get("1_universal_browser_physics_primitives_dsl"),
            "applicable_behavioral_domains": selected_domains,
            "universal_mathematical_laws": self.universal_kb.get("3_universal_mathematical_and_reconciliation_laws"),
            "prior_learned_tab_topology": (self.client_kb.get("tab_topologies") or {}).get(tab_name, {}),
        }

    def record_tab_topology(self, tab_name: str, components: List[Dict[str, Any]]) -> None:
        self.client_kb.setdefault("tab_topologies", {})[tab_name] = {
            "recorded_at": datetime.now().isoformat(),
            "component_count": len(components),
            "components": [
                {
                    "component_id": c.get("component_id"),
                    "title": c.get("title"),
                    "archetype": c.get("archetype"),
                    "assigned_layer": c.get("assigned_layer"),
                    "mounted_by_causal_action": c.get("mounted_by_causal_action"),
                }
                for c in components
            ],
        }
        self.client_kb["last_updated"] = datetime.now().isoformat()
        self.client_kb_path.write_text(json.dumps(self.client_kb, indent=2), encoding="utf-8")

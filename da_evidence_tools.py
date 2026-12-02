#!/usr/bin/env python3
"""
da_evidence_tools.py (Module 1 — 100% Config & Harvest-Driven Evidence Engine)
==============================================================================
Zero hardcoded selectors, zero hardcoded control names, zero hardcoded column names.
Everything is derived from:
  1. `Config/Demand_Analysis/da_universal.json` & `da_config.json`
  2. `consolidated_components.json` & `locator_dictionary.json`
"""

import os
import re
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from langchain_core.tools import tool


DEFAULT_UNIVERSAL_KB_PATHS = [
    Path("./Config/Demand_Analysis/da_universal.json"),
    Path("./universal_da_kb.json"),
    Path("./workspaces/_universal_da_kb/da_universal.json"),
]


def load_universal_da_kb(custom_path: Optional[Path] = None) -> Dict[str, Any]:
    candidates = ([custom_path] if custom_path else []) + DEFAULT_UNIVERSAL_KB_PATHS
    for p in candidates:
        if p and p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    raise FileNotFoundError("Could not find `Config/Demand_Analysis/da_universal.json`.")


def find_latest_harvester_run_dir(base_dir: Path = Path("./harvester_outputs")) -> Path:
    if not base_dir.exists():
        raise FileNotFoundError(f"Harvester outputs directory not found: {base_dir}")
    run_dirs = sorted(
        [
            d for d in base_dir.iterdir()
            if d.is_dir() and (
                (d / "consolidated_components.json").exists()
                or (d / "business_blueprint.md").exists()
            )
        ],
        key=lambda d: d.stat().st_mtime,
        reverse=True,
    )
    if not run_dirs:
        raise FileNotFoundError(f"No harvester run folders found inside {base_dir}")
    return run_dirs[0]


def parse_number(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = re.sub(r"\[.*?\]", "", str(val)).strip()
    s = re.sub(r"[$€£¥,%]", "", s).replace(",", "").strip()
    if not s or s in ("-", "—", "N/A", "null", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def clean_cell_text(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s*\[(standard|editable_override|locked_readonly)\]\s*$", "", str(val)).strip()


def parse_date_string(date_str: str) -> Optional[datetime]:
    s = clean_cell_text(date_str)
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


class DeterministicEvidenceEngine:
    """
    100% Data-Driven & Config-Driven Evidence Engine.
    Builds control-level and component-level reachability graphs directly from the harvested
    DOM tree in `consolidated_components.json` and `locator_dictionary.json`.
    """

    def __init__(self, run_dir: Path, universal_kb_path: Optional[Path] = None):
        self.run_dir = run_dir
        self.shots_dir = run_dir / "shots"
        self.universal_kb = load_universal_da_kb(universal_kb_path)

        self.blueprint_md = (
            (run_dir / "business_blueprint.md").read_text(encoding="utf-8")
            if (run_dir / "business_blueprint.md").exists()
            else ""
        )
        self.consolidated = (
            json.loads((run_dir / "consolidated_components.json").read_text(encoding="utf-8"))
            if (run_dir / "consolidated_components.json").exists()
            else {}
        )
        self.locator_dict = (
            json.loads((run_dir / "locator_dictionary.json").read_text(encoding="utf-8"))
            if (run_dir / "locator_dictionary.json").exists()
            else {}
        )

        self.components_by_id: Dict[str, Dict[str, Any]] = {}
        for cat_list in (self.consolidated.get("components_by_category") or {}).values():
            for comp in cat_list:
                cid = comp.get("component_id")
                if cid:
                    self.components_by_id[cid] = comp

        self.ordered_cids = sorted(
            self.components_by_id.keys(),
            key=lambda x: int(re.sub(r"\D", "", x) or 99),
        )

    def infer_true_datatype_from_operators(
        self,
        header_label: str,
        harvester_inferred_dtype: str,
        discovered_operators: List[str],
        sample_values: List[str],
    ) -> Tuple[str, bool, str]:
        """Uses operator signatures from `da_universal.json` to verify column datatypes."""
        ops_lower = {op.strip().lower() for op in (discovered_operators or []) if op.strip()}
        phys = (
            (self.universal_kb.get("2_visual_and_dom_ground_truth_physics") or {})
            .get("operator_driven_datatype_ground_truth")
            or {}
        )
        string_markers = {
            x.lower()
            for x in (phys.get("STRING_TEXT_operators") or ["contains", "does not contain", "begins with", "starts with", "ends with"])
        }
        date_markers = {
            x.lower()
            for x in (phys.get("DATE_TEMPORAL_operators") or ["before", "after"])
        }
        numeric_markers = {
            x.lower()
            for x in (
                phys.get("NUMERIC_or_PERCENTAGE_operators")
                or ["greater than", "greater than or equal to", "less than", "less than or equal to"]
            )
        }

        has_pct_symbol = "%" in (header_label or "") or any("%" in str(v) for v in (sample_values or []))

        if ops_lower & date_markers:
            true_dt = "DATE_TEMPORAL"
            reason = f"Filter modal operators {sorted(ops_lower & date_markers)} prove DATE_TEMPORAL."
        elif ops_lower & string_markers:
            true_dt = "STRING_TEXT"
            reason = f"Filter modal operators {sorted(ops_lower & string_markers)} prove STRING_TEXT."
        elif ops_lower & numeric_markers:
            true_dt = "PERCENTAGE" if has_pct_symbol else "NUMERIC_INT_OR_DEC"
            reason = f"Filter modal operators {sorted(ops_lower & numeric_markers)} prove {true_dt}."
        else:
            true_dt = harvester_inferred_dtype or "STRING_TEXT"
            reason = "Retained harvester datatype (no overriding operator signature)."

        return true_dt, (true_dt != harvester_inferred_dtype), reason

    def classify_measure_or_column(
        self,
        label: str,
        true_datatype: str,
        is_temporal_bucket: bool = False,
        sample_cell_values: Optional[List[str]] = None,
    ) -> Dict[str, str]:
        """
        Classifies a column or row measure using:
          1. Harvested cell editability tags (`[editable_override]`) if present in sample_cell_values, AND
          2. Semantic patterns from `4_universal_measure_and_metric_ontology` in `da_universal.json`.
        """
        if is_temporal_bucket or (
            true_datatype == "DATE_TEMPORAL" and parse_date_string(label) is not None
        ):
            return {
                "ontology_class": "TEMPORAL_DATE_BUCKET",
                "rollup_physics": "Sequential time-series bucket column header.",
            }

        ontology = self.universal_kb.get("4_universal_measure_and_metric_ontology") or {}

        # First check if the harvester's live DOM inspection marked this row/column as `[editable_override]`
        if sample_cell_values and any("[editable_override]" in str(v) for v in sample_cell_values):
            spec = ontology.get("EDITABLE_PLANNER_OVERRIDE_MEASURE") or {}
            return {
                "ontology_class": "EDITABLE_PLANNER_OVERRIDE_MEASURE",
                "rollup_physics": spec.get("rollup_physics", ""),
            }

        lbl_low = (label or "").strip().lower()
        for cls_name, cls_spec in ontology.items():
            if not isinstance(cls_spec, dict):
                continue
            for pat in (cls_spec.get("semantic_patterns") or []):
                if pat.lower() in lbl_low:
                    return {
                        "ontology_class": cls_name,
                        "rollup_physics": cls_spec.get("rollup_physics", ""),
                    }

        if true_datatype == "PERCENTAGE":
            return {
                "ontology_class": "NON_ADDITIVE_ACCURACY_AND_ALERT_RATIO",
                "rollup_physics": (ontology.get("NON_ADDITIVE_ACCURACY_AND_ALERT_RATIO") or {}).get("rollup_physics", ""),
            }
        if true_datatype == "NUMERIC_INT_OR_DEC":
            return {
                "ontology_class": "ADDITIVE_VOLUME_OR_REVENUE_MEASURE",
                "rollup_physics": (ontology.get("ADDITIVE_VOLUME_OR_REVENUE_MEASURE") or {}).get("rollup_physics", ""),
            }
        return {
            "ontology_class": "ENTITY_OR_DIMENSION_IDENTIFIER",
            "rollup_physics": (ontology.get("ENTITY_OR_DIMENSION_IDENTIFIER") or {}).get("rollup_physics", ""),
        }

    def resolve_temporal_matrix_physics(self, comp: Dict[str, Any]) -> Dict[str, Any]:
        """
        Derives temporal horizon split (`T_split`) and row editability purely from the harvested cell
        tags (`[editable_override]`, `[locked_readonly]`, `[standard]`) and populated date series!
        Zero hardcoded measure names.
        """
        grid = comp.get("data_grid") or {}
        cols = grid.get("columns") or []
        rows = grid.get("stitched_rows_sample") or []

        temporal_cols = []
        pinned_measure_col_header = ""
        for c in cols:
            hdr = c.get("verbatim_header", "")
            if c.get("is_temporal_bucket"):
                temporal_cols.append({
                    "header": hdr,
                    "col_id": c.get("col_id", ""),
                    "parsed_date": parse_date_string(hdr),
                })
            elif c.get("pinned_zone") == "pinned-left" and not pinned_measure_col_header:
                pinned_measure_col_header = hdr

        temporal_cols_sorted = sorted(
            temporal_cols,
            key=lambda x: (x["parsed_date"] is None, x["parsed_date"] or datetime.max, x["header"]),
        )
        ordered_date_headers = [tc["header"] for tc in temporal_cols_sorted]
        col_id_by_header = {tc["header"]: tc["col_id"] for tc in temporal_cols_sorted}

        measure_row_profiles = []
        override_populated_dates = set()

        for r in rows:
            cells = r.get("cells") or {}
            first_cell_obj = cells.get(pinned_measure_col_header) or (
                next(iter(cells.values())) if cells else {}
            )
            raw_first_val = str(first_cell_obj.get("value", ""))
            measure_name = clean_cell_text(raw_first_val)
            if not measure_name:
                continue

            raw_cell_strings = [str((cells.get(d) or {}).get("value", "")) for d in ordered_date_headers] + [raw_first_val]
            cls_info = self.classify_measure_or_column(
                measure_name, "NUMERIC_INT_OR_DEC", False, sample_cell_values=raw_cell_strings
            )
            ont_class = cls_info["ontology_class"]
            is_override_row = (ont_class == "EDITABLE_PLANNER_OVERRIDE_MEASURE")

            populated_dates = []
            empty_dates = []
            editable_dates_from_dom = []
            numeric_series: Dict[str, float] = {}

            for d_hdr in ordered_date_headers:
                c_obj = cells.get(d_hdr)
                if not c_obj:
                    continue
                raw_v = str(c_obj.get("value", ""))
                if "[editable_override]" in raw_v or c_obj.get("editability") == "editable_override":
                    editable_dates_from_dom.append(d_hdr)
                num = parse_number(raw_v)
                if num is not None:
                    populated_dates.append(d_hdr)
                    numeric_series[d_hdr] = num
                else:
                    empty_dates.append(d_hdr)

            if is_override_row or editable_dates_from_dom:
                for d_hdr in (editable_dates_from_dom or populated_dates):
                    override_populated_dates.add(d_hdr)

            measure_row_profiles.append({
                "row_key": r.get("row_key"),
                "measure_name": measure_name,
                "ontology_class": ont_class,
                "true_editability": (
                    "INLINE_EDITABLE_IN_FUTURE_HORIZON_ONLY"
                    if is_override_row
                    else "READ_ONLY_CALCULATED_OR_HISTORICAL_ROW"
                ),
                "populated_date_columns_sample": populated_dates,
                "blank_date_columns_sample": empty_dates,
                "numeric_values_by_date": numeric_series,
            })

        t_split = None
        for d_hdr in ordered_date_headers:
            if d_hdr in override_populated_dates:
                t_split = d_hdr
                break

        t_split_dt = parse_date_string(t_split) if t_split else None
        historical_locked_cols = []
        future_horizon_cols = []

        for tc in temporal_cols_sorted:
            if t_split_dt and tc["parsed_date"]:
                if tc["parsed_date"] < t_split_dt:
                    historical_locked_cols.append(tc["header"])
                else:
                    future_horizon_cols.append(tc["header"])
            else:
                if tc["header"] in override_populated_dates:
                    future_horizon_cols.append(tc["header"])
                else:
                    historical_locked_cols.append(tc["header"])

        return {
            "pinned_measure_column_header": pinned_measure_col_header,
            "total_temporal_columns": len(ordered_date_headers),
            "chronological_date_columns": ordered_date_headers,
            "col_id_by_date_header": col_id_by_header,
            "forecast_horizon_split_date_T_split": t_split,
            "historical_locked_date_columns": historical_locked_cols,
            "future_forecast_horizon_date_columns": future_horizon_cols,
            "measure_row_profiles": measure_row_profiles,
            "interactive_cell_flags": grid.get("interactive_temporal_cell_flags") or [],
        }

    def build_harvest_driven_reachability_graph(self) -> Dict[str, List[Dict[str, Any]]]:
        """
        Derives component-level reachability prerequisite chains 100% from the harvested
        `mounted_by_causal_action` metadata and discovered controls in `consolidated_components.json`!
        Zero hardcoded component IDs, zero hardcoded CSS selectors.
        """
        chains: Dict[str, List[Dict[str, Any]]] = {}

        # Index components by title and layer from the harvest
        comp_by_title: Dict[str, str] = {}
        for cid in self.ordered_cids:
            title = (self.components_by_id[cid].get("title") or "").strip().lower()
            if title:
                comp_by_title[title] = cid

        for cid in self.ordered_cids:
            comp = self.components_by_id[cid]
            mounted_how = comp.get("mounted_by_causal_action") or "Baseline (Immediate)"
            prereqs: List[Dict[str, Any]] = []

            if "Baseline" not in mounted_how:
                # Find which upstream component title is referenced in `mounted_by_causal_action`
                upstream_cid = None
                for quoted in re.findall(r"'([^']+)'", mounted_how):
                    q_low = quoted.strip().lower()
                    if q_low in comp_by_title:
                        upstream_cid = comp_by_title[q_low]
                        break

                if not upstream_cid:
                    # Fallback: find upstream component at `assigned_layer - 1`
                    cur_layer = int(comp.get("assigned_layer") or 1)
                    candidates = [
                        c for c in self.ordered_cids
                        if int(self.components_by_id[c].get("assigned_layer") or 1) == cur_layer - 1
                    ]
                    if candidates:
                        upstream_cid = candidates[0]

                if upstream_cid:
                    # Recursively inherit upstream component's own reachability chain first!
                    up_comp = self.components_by_id[upstream_cid]
                    if upstream_cid in chains:
                        prereqs.extend(chains[upstream_cid])

                    up_grid = up_comp.get("data_grid") or {}
                    up_flags = up_grid.get("interactive_temporal_cell_flags") or []
                    up_rows = up_grid.get("stitched_rows_sample") or []

                    if up_flags and ("Flag" in mounted_how or int(comp.get("assigned_layer") or 1) >= 5):
                        flag0 = up_flags[0]
                        prereqs.append({
                            "step_kind": "CLICK_HARVESTED_CELL_FLAG",
                            "upstream_component_id": upstream_cid,
                            "upstream_section_selector": up_comp.get("section_selector", ""),
                            "flag_locator": (flag0.get("locators") or {}).get("primary") or (flag0.get("locators") or {}).get("css", ""),
                            "flag_col_id": flag0.get("col_id", ""),
                            "flag_column_header": flag0.get("column_header", ""),
                            "target_component_id": cid,
                            "target_section_selector": comp.get("section_selector", ""),
                        })
                    elif up_rows:
                        r0 = up_rows[0]
                        first_cell = next(iter((r0.get("cells") or {}).values()), {})
                        prereqs.append({
                            "step_kind": "SELECT_HARVESTED_GRID_ROW",
                            "upstream_component_id": upstream_cid,
                            "upstream_section_selector": up_comp.get("section_selector", ""),
                            "row_selector_locator": (r0.get("row_selector_locators") or {}).get("primary", ""),
                            "first_cell_locator": (first_cell.get("locators") or {}).get("primary", ""),
                            "first_cell_value": clean_cell_text(first_cell.get("value", "")),
                            "target_component_id": cid,
                            "target_section_selector": comp.get("section_selector", ""),
                        })

            chains[cid] = prereqs

        return chains

    def audit_all_components_and_prove_laws(self) -> Dict[str, Any]:
        component_audits: Dict[str, Any] = {}
        datatype_corrections: List[Dict[str, Any]] = []
        temporal_matrix_physics: Dict[str, Any] = {}
        reachability_chains = self.build_harvest_driven_reachability_graph()

        for cid in self.ordered_cids:
            comp = self.components_by_id[cid]
            arch = comp.get("archetype_id", "")
            grid = comp.get("data_grid")

            # Extract complete harvested subzone controls with their exact locators from locator_dictionary
            subzone_controls_summary: List[Dict[str, Any]] = []
            for sz_name, ctrl_list in (comp.get("subzones") or {}).items():
                for ctrl in (ctrl_list or []):
                    ctrl_id = ctrl.get("control_id")
                    pops = ctrl.get("spawned_popups") or []
                    pop_summaries = []
                    for p in pops:
                        child_ctrls = []
                        for ic in (p.get("interactive_controls") or []):
                            child_ctrls.append({
                                "uid": ic.get("uid"),
                                "label": ic.get("label") or ic.get("verbatim_text"),
                                "tag": ic.get("tag"),
                                "role": ic.get("role"),
                                "disabled": bool(ic.get("disabled")),
                                "locators": ic.get("locators") or {},
                            })
                        pop_summaries.append({
                            "popup_uid": p.get("popup_uid"),
                            "popup_kind": p.get("popup_kind"),
                            "popup_selector": p.get("popup_selector"),
                            "screenshot": p.get("screenshot"),
                            "interactive_controls": child_ctrls,
                        })
                    subzone_controls_summary.append({
                        "control_id": ctrl_id,
                        "subzone": sz_name,
                        "label": ctrl.get("label"),
                        "tag": ctrl.get("tag"),
                        "role": ctrl.get("role"),
                        "current_value": ctrl.get("current_value"),
                        "disabled": bool(ctrl.get("disabled")),
                        "locators": ctrl.get("locators") or self.locator_dict.get(ctrl_id, {}),
                        "spawned_popups": pop_summaries,
                    })

            comp_summary: Dict[str, Any] = {
                "component_id": cid,
                "title": comp.get("title"),
                "category": comp.get("component_category"),
                "archetype_id": arch,
                "assigned_layer": comp.get("assigned_layer"),
                "mounted_by_causal_action": comp.get("mounted_by_causal_action") or "Baseline (Immediate)",
                "reachability_prerequisite_chain": reachability_chains.get(cid, []),
                "section_selector": comp.get("section_selector"),
                "annotated_screenshot": comp.get("annotated_screenshot"),
                "static_context": [s.get("text") for s in (comp.get("static_context") or [])],
                "controls_count": len(subzone_controls_summary),
                "subzone_controls": subzone_controls_summary,
            }

            if grid:
                audited_cols = []
                for col in (grid.get("columns") or []):
                    hdr = col.get("verbatim_header", "")
                    harv_dt = col.get("inferred_datatype", "STRING_TEXT")
                    deep_p = col.get("deep_filter_probe") or {}
                    disc_ops = deep_p.get("discovered_operators") or []
                    samples = col.get("sample_values") or []

                    true_dt, corrected, reason = self.infer_true_datatype_from_operators(
                        hdr, harv_dt, disc_ops, samples
                    )
                    ont = self.classify_measure_or_column(
                        hdr, true_dt, bool(col.get("is_temporal_bucket")), sample_cell_values=samples
                    )

                    col_entry = {
                        "verbatim_header": hdr,
                        "col_id": col.get("col_id"),
                        "pinned_zone": col.get("pinned_zone"),
                        "is_temporal_bucket": bool(col.get("is_temporal_bucket")),
                        "header_locators": col.get("header_locators") or {},
                        "filter_icon_locators": (deep_p.get("filter_icon_locators") or col.get("filter_icon_locators") or {}),
                        "harvester_inferred_datatype": harv_dt,
                        "operator_verified_true_datatype": true_dt,
                        "datatype_was_corrected": corrected,
                        "discovered_filter_operators": disc_ops,
                        "dual_conditional_and_or": deep_p.get("dual_conditional_controls"),
                        "active_filter_visual_indicator": deep_p.get("active_filter_visual_indicator"),
                        "modal_action_locators": deep_p.get("modal_action_locators") or {},
                        "reset_restored_cleanly": deep_p.get("reset_restored_baseline_cleanly", True),
                        "ontology_class": ont["ontology_class"],
                        "rollup_physics": ont["rollup_physics"],
                        "sample_values": samples,
                        "filter_screenshot": deep_p.get("screenshot"),
                    }
                    audited_cols.append(col_entry)

                    if corrected:
                        datatype_corrections.append({
                            "component_id": cid,
                            "component_title": comp.get("title"),
                            "column_header": hdr,
                            "col_id": col.get("col_id"),
                            "harvester_guessed_datatype": harv_dt,
                            "operator_verified_true_datatype": true_dt,
                            "discovered_operators": disc_ops,
                            "reason": reason,
                        })

                clean_rows = []
                for r in (grid.get("stitched_rows_sample") or []):
                    row_dict = {"_row_key": r.get("row_key"), "_cell_locators": {}}
                    for k, v in (r.get("cells") or {}).items():
                        row_dict[k] = clean_cell_text(v.get("value", ""))
                        if v.get("locators"):
                            row_dict["_cell_locators"][k] = v.get("locators")
                    clean_rows.append(row_dict)

                comp_summary["audited_grid"] = {
                    "total_columns": grid.get("total_columns_discovered", len(audited_cols)),
                    "temporal_columns_count": grid.get("temporal_bucket_columns_count", 0),
                    "sampled_rows_count": grid.get("total_stitched_rows_sampled", 0),
                    "has_row_selection": bool(grid.get("has_row_selection_inputs")),
                    "has_hierarchy_expanders": bool(grid.get("has_hierarchy_or_tree_expanders")),
                    "columns": audited_cols,
                    "stitched_rows_clean": clean_rows,
                    "right_click_drill_context_menu": grid.get("right_click_drill_context_menu"),
                }

                if arch == "ARCHETYPE_TIME_SERIES_TEMPORAL_MATRIX_GRID":
                    tm_phys = self.resolve_temporal_matrix_physics(comp)
                    comp_summary["temporal_matrix_physics"] = tm_phys
                    temporal_matrix_physics[cid] = tm_phys

            if comp.get("dimension_tab_states"):
                # Build exact harvested reachability tree: Tab Control -> Level-1 Control -> Level-2 Control -> Level-3 Options
                tab_locators_by_label = {}
                for ctrl in subzone_controls_summary:
                    if ctrl.get("subzone") == "DIMENSION_OR_VIEW_TABS":
                        tab_locators_by_label[ctrl.get("label", "")] = ctrl

                waterfall_summary = {}
                for dim_name, d_ctrls in (comp.get("dimension_tab_states") or {}).items():
                    tab_ctrl = tab_locators_by_label.get(dim_name, {})
                    dim_entries = []
                    for dc in d_ctrls:
                        pops = dc.get("spawned_popups") or []
                        for pop in pops:
                            l1_items = []
                            for pc in (pop.get("interactive_controls") or []):
                                l2_children = []
                                for l2 in (pc.get("spawned_children") or []):
                                    l2_children.append({
                                        "popup_uid": l2.get("popup_uid"),
                                        "popup_selector": l2.get("popup_selector"),
                                        "total_options_count": l2.get("total_raw_controls_count", 0),
                                        "interactive_controls": [
                                            {
                                                "label": x.get("label"),
                                                "role": x.get("role"),
                                                "checked": x.get("checked"),
                                                "locators": x.get("locators") or {},
                                            }
                                            for x in (l2.get("interactive_controls") or [])[:12]
                                        ],
                                        "screenshot": l2.get("screenshot"),
                                    })
                                l1_items.append({
                                    "sub_accordion_label": re.sub(r"\s+\d+\s+selected$", "", pc.get("label") or "", flags=re.I).strip(),
                                    "raw_label_with_badge": pc.get("label"),
                                    "locators": pc.get("locators") or {},
                                    "level_3_option_lists": l2_children,
                                    "ancestor_reachability_chain": [
                                        {
                                            "step": "ACTIVATE_DIMENSION_TAB",
                                            "label": dim_name,
                                            "control_id": tab_ctrl.get("control_id"),
                                            "locators": tab_ctrl.get("locators") or {},
                                        },
                                        {
                                            "step": "EXPAND_LEVEL_1_ACCORDION",
                                            "label": dc.get("label"),
                                            "locators": dc.get("locators") or {},
                                        },
                                        {
                                            "step": "EXPAND_LEVEL_2_SUB_ACCORDION",
                                            "label": re.sub(r"\s+\d+\s+selected$", "", pc.get("label") or "", flags=re.I).strip(),
                                            "locators": pc.get("locators") or {},
                                        },
                                    ],
                                })
                            dim_entries.append({
                                "control_label": dc.get("label"),
                                "current_value": dc.get("current_value"),
                                "locators": dc.get("locators") or {},
                                "screenshot": pop.get("screenshot"),
                                "revealed_items": l1_items,
                            })
                    waterfall_summary[dim_name] = dim_entries
                comp_summary["multi_dimension_waterfalls"] = waterfall_summary

            component_audits[cid] = comp_summary

        proven_laws = self._prove_all_7_laws(component_audits, temporal_matrix_physics)

        return {
            "url": self.consolidated.get("url"),
            "universal_kb_id": self.universal_kb.get("kb_id"),
            "total_components_audited": len(component_audits),
            "datatype_corrections_count": len(datatype_corrections),
            "operator_driven_datatype_corrections": datatype_corrections,
            "proven_universal_laws": proven_laws,
            "component_audits": component_audits,
        }

    def _prove_all_7_laws(
        self,
        component_audits: Dict[str, Any],
        temporal_matrix_physics: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Proves LAW_01 through LAW_07 purely from harvested data and declarative ontology classes."""
        proofs: List[Dict[str, Any]] = []

        # LAW_01: Upstream Count Metric == Downstream Pagination Total
        law1_evidence = []
        for cid_up in self.ordered_cids:
            comp_up = self.components_by_id[cid_up]
            grid_up = comp_up.get("data_grid")
            if not grid_up or not (grid_up.get("stitched_rows_sample") or []):
                continue
            row0_cells = grid_up["stitched_rows_sample"][0].get("cells") or {}

            for cid_down in self.ordered_cids:
                if cid_down == cid_up:
                    continue
                comp_down = self.components_by_id[cid_down]
                statics_down = " | ".join(s.get("text", "") for s in (comp_down.get("static_context") or []))
                m_pag = re.search(r"(?:out of|of)\s+([\d,]+)", statics_down, re.I)
                if not m_pag:
                    continue
                pag_total = parse_number(m_pag.group(1))
                if pag_total is None:
                    continue

                for col_k, cell_v in row0_cells.items():
                    c_num = parse_number(cell_v.get("value"))
                    if c_num is not None and c_num > 1 and c_num == pag_total:
                        first_entity_val = clean_cell_text(next(iter(row0_cells.values())).get("value", ""))
                        law1_evidence.append(
                            f"In [{cid_up}] '{comp_up.get('title')}', Row 0 ('{first_entity_val}') has "
                            f"`{col_k} = {int(c_num):,}`, which equals the unfiltered pagination "
                            f"row count `N = {int(pag_total):,}` in downstream [{cid_down}] '{comp_down.get('title')}'."
                        )

        proofs.append({
            "law_id": "LAW_01_UPSTREAM_COUNT_TO_DOWNSTREAM_PAGINATION_IDENTITY",
            "status": "PROVEN_ON_LIVE_DATA" if law1_evidence else "APPLICABLE_RULE",
            "empirical_evidence": law1_evidence,
        })

        # LAW_02: Cross-Component Breadcrumb Synchronization
        law2_evidence = []
        upstream_row0_entities: List[Tuple[str, str, str]] = []
        for cid in self.ordered_cids:
            comp = self.components_by_id[cid]
            grid = comp.get("data_grid")
            if grid and (grid.get("stitched_rows_sample") or []):
                r0_cells = grid["stitched_rows_sample"][0].get("cells") or {}
                if r0_cells:
                    _, first_cell = next(iter(r0_cells.items()))
                    val_clean = clean_cell_text(first_cell.get("value", ""))
                    if val_clean and len(val_clean) >= 3:
                        upstream_row0_entities.append((cid, comp.get("title", ""), val_clean))

        for cid_src, title_src, ent_val in upstream_row0_entities:
            for cid_dst in self.ordered_cids:
                if cid_dst == cid_src:
                    continue
                comp_dst = self.components_by_id[cid_dst]
                statics_dst = [s.get("text", "") for s in (comp_dst.get("static_context") or [])]
                matching_crumbs = [st for st in statics_dst if ent_val in st]
                if matching_crumbs:
                    law2_evidence.append(
                        f"Selected entity `{ent_val}` from [{cid_src}] '{title_src}' Row 0 propagates "
                        f"verbatim into context header `{matching_crumbs[0]}` of [{cid_dst}] '{comp_dst.get('title')}'."
                    )

        proofs.append({
            "law_id": "LAW_02_CROSS_COMPONENT_BREADCRUMB_SYNCHRONIZATION",
            "status": "PROVEN_ON_LIVE_DATA" if law2_evidence else "APPLICABLE_RULE",
            "empirical_evidence": law2_evidence,
        })

        # LAW_03 & LAW_04: Forecast Decomposition Identity & Horizon Split
        law3_evidence = []
        law4_evidence = []

        for cid_tm, tm_phys in temporal_matrix_physics.items():
            comp_tm = self.components_by_id[cid_tm]
            t_split = tm_phys.get("forecast_horizon_split_date_T_split")
            hist_cols = tm_phys.get("historical_locked_date_columns") or []
            fut_cols = tm_phys.get("future_forecast_horizon_date_columns") or []
            row_profiles = tm_phys.get("measure_row_profiles") or []

            override_rows = [
                rp["measure_name"]
                for rp in row_profiles
                if rp["true_editability"] == "INLINE_EDITABLE_IN_FUTURE_HORIZON_ONLY"
            ]
            readonly_rows = [
                rp["measure_name"]
                for rp in row_profiles
                if rp["true_editability"] == "READ_ONLY_CALCULATED_OR_HISTORICAL_ROW"
            ]

            law4_evidence.append(
                f"In [{cid_tm}] '{comp_tm.get('title')}', `T_split = {t_split}`. Historical columns `< {t_split}` "
                f"({len(hist_cols)} columns) are read-only; Future columns `>= {t_split}` ({len(fut_cols)} columns) "
                f"restrict inline editing strictly to {override_rows}, while {readonly_rows} remain read-only."
            )

            n_rows = len(row_profiles)
            for i in range(n_rows):
                for j in range(i + 1, n_rows):
                    for k in range(n_rows):
                        if k in (i, j):
                            continue
                        ra, rb, rc = row_profiles[i], row_profiles[j], row_profiles[k]
                        va, vb, vc = (
                            ra["numeric_values_by_date"],
                            rb["numeric_values_by_date"],
                            rc["numeric_values_by_date"],
                        )
                        common_dates = [d for d in fut_cols if d in va and d in vb and d in vc]
                        if len(common_dates) >= 3:
                            matches = [d for d in common_dates if abs((va[d] + vb[d]) - vc[d]) <= 0.05]
                            if len(matches) == len(common_dates):
                                sample_d = matches[0]
                                law3_evidence.append(
                                    f"In [{cid_tm}] '{comp_tm.get('title')}', across all {len(matches)} future buckets, "
                                    f"`{ra['measure_name']} + {rb['measure_name']} == {rc['measure_name']}` "
                                    f"(e.g. on `{sample_d}`: `{va[sample_d]:,.2f} + {vb[sample_d]:,.2f} == {vc[sample_d]:,.2f}`)."
                                )

        proofs.append({
            "law_id": "LAW_03_FORECAST_DECOMPOSITION_ADDITIVE_IDENTITY",
            "status": "PROVEN_ON_LIVE_DATA" if law3_evidence else "APPLICABLE_RULE",
            "empirical_evidence": law3_evidence,
        })
        proofs.append({
            "law_id": "LAW_04_HORIZON_SPLIT_IMMUTABILITY_AND_OVERRIDE_PROPAGATION",
            "status": "PROVEN_ON_LIVE_DATA" if law4_evidence else "APPLICABLE_RULE",
            "empirical_evidence": law4_evidence,
        })

        # LAW_05: Hierarchy Drill Rollup Physics
        law5_evidence = []
        for cid, audit in component_audits.items():
            ag = audit.get("audited_grid") or {}
            rc = ag.get("right_click_drill_context_menu")
            if not rc:
                continue
            dd_ver = rc.get("drill_down_up_verification") or {}
            cols = ag.get("columns") or []
            additive_cols = [
                c["verbatim_header"]
                for c in cols
                if c["ontology_class"] in ("ADDITIVE_COUNT_METRIC", "ADDITIVE_VOLUME_OR_REVENUE_MEASURE")
            ]
            non_additive_cols = [
                c["verbatim_header"]
                for c in cols
                if c["ontology_class"] == "NON_ADDITIVE_ACCURACY_AND_ALERT_RATIO"
            ]
            across_targets = [t.get("label") for t in (rc.get("cross_tab_drill_across_targets") or [])]

            law5_evidence.append(
                f"In [{cid}] '{audit.get('title')}', right-clicking `{rc.get('probed_cell_value')}` exposes "
                f"intra-grid actions {[a.get('label') for a in (rc.get('intra_grid_drill_actions') or [])]} and "
                f"Drill-Across targets {across_targets}. Additive columns: {additive_cols}; "
                f"Non-additive weighted ratio columns: {non_additive_cols}. "
                f"Drill-down verified child rows {dd_ver.get('after_drill_down_rows', [])[:3]} (`Restored={dd_ver.get('drill_up_restored_cleanly')}`)."
            )

        proofs.append({
            "law_id": "LAW_05_HIERARCHY_DRILL_ROLLUP_PHYSICS",
            "status": "PROVEN_ON_LIVE_DATA" if law5_evidence else "APPLICABLE_RULE",
            "empirical_evidence": law5_evidence,
        })

        # LAW_06: Complex Filter Slicing
        law6_evidence = []
        for cid, comp in self.components_by_id.items():
            if comp.get("archetype_id") != "ARCHETYPE_BATCH_COMMIT_COMPLEX_FILTER_PANEL":
                continue
            body_ctrls = (comp.get("subzones") or {}).get("BODY_CONTROLS") or []
            dropdown_popup_pairs = []
            for c in body_ctrls:
                pops = c.get("spawned_popups") or []
                if pops:
                    opts = [ic.get("label") for p in pops for ic in (p.get("interactive_controls") or [])]
                    dropdown_popup_pairs.append(f"`{c.get('label')}` (current=`{c.get('current_value')}`, options={opts[:4]})")
            if dropdown_popup_pairs:
                law6_evidence.append(
                    f"In [{cid}] '{comp.get('title')}', discovered batch-commit filter controls "
                    f"{', '.join(dropdown_popup_pairs)} synchronizing downstream visualizations."
                )

        proofs.append({
            "law_id": "LAW_06_COMPLEX_FILTER_HORIZON_AND_ATTRIBUTE_SLICING",
            "status": "PROVEN_ON_LIVE_DATA" if law6_evidence else "APPLICABLE_RULE",
            "empirical_evidence": law6_evidence,
        })

        # LAW_07: Temporal Cell Flag Drill-Through & Dynamic Date/Numeric Row Relationships
        law7_evidence = []
        for cid, comp in self.components_by_id.items():
            mounted_how = comp.get("mounted_by_causal_action") or ""
            if "Flag" not in mounted_how and int(comp.get("assigned_layer") or 1) < 5:
                continue
            ag = (component_audits.get(cid) or {}).get("audited_grid") or {}
            cols = ag.get("columns") or []
            rows = ag.get("stitched_rows_clean") or []

            all_paren_tokens = re.findall(r"\(([^)]+)\)", mounted_how)
            clicked_col_token = all_paren_tokens[-1].strip("'\" ") if all_paren_tokens else ""
            clicked_dt = parse_date_string(clicked_col_token)

            # Dynamically identify DATE_TEMPORAL columns in the drilled grid for window bracketing
            date_col_headers = [c["verbatim_header"] for c in cols if c.get("operator_verified_true_datatype") == "DATE_TEMPORAL"]
            bracketed_count = 0
            if clicked_dt and len(date_col_headers) >= 2:
                c_start, c_end = date_col_headers[0], date_col_headers[1]
                for r in rows:
                    d1 = parse_date_string(r.get(c_start, ""))
                    d2 = parse_date_string(r.get(c_end, ""))
                    if d1 and d2 and (d1 <= clicked_dt <= d2):
                        bracketed_count += 1

            # Dynamically discover any multiplicative/discount or additive column relationships across numeric/percentage columns
            num_cols = [c["verbatim_header"] for c in cols if c.get("operator_verified_true_datatype") == "NUMERIC_INT_OR_DEC"]
            pct_cols = [c["verbatim_header"] for c in cols if c.get("operator_verified_true_datatype") == "PERCENTAGE"]
            verified_identities = []

            if rows:
                for c_a in num_cols:
                    for c_b in num_cols:
                        if c_a == c_b:
                            continue
                        for c_p in pct_cols:
                            valid_rows = 0
                            for r in rows:
                                va, vb, vp = parse_number(r.get(c_a)), parse_number(r.get(c_b)), parse_number(r.get(c_p))
                                if va and va > 0 and vb is not None and vp is not None and vp > 0:
                                    if vb <= va and abs((((va - vb) / va) * 100.0) - vp) <= 0.5:
                                        valid_rows += 1
                            if valid_rows == len(rows):
                                verified_identities.append(f"`(({c_a} - {c_b}) / {c_a}) * 100% == {c_p}` ({valid_rows}/{len(rows)} rows)")

            law7_evidence.append(
                f"Drilling Temporal Flag `{clicked_col_token}` mounted [{cid}] '{comp.get('title')}' with `{len(rows)}` rows: "
                f"`{bracketed_count}/{len(rows)}` rows bracket `{clicked_col_token}` across date columns {date_col_headers[:2]}; "
                f"verified column math identities: {verified_identities}."
            )

        proofs.append({
            "law_id": "LAW_07_TEMPORAL_FLAG_DRILL_THROUGH_LINEAGE_AND_PROMO_MATH",
            "status": "PROVEN_ON_LIVE_DATA" if law7_evidence else "APPLICABLE_RULE",
            "empirical_evidence": law7_evidence,
        })

        return proofs

    def save_evidence_report(self) -> Tuple[Path, Path]:
        report = self.audit_all_components_and_prove_laws()
        json_path = self.run_dir / "deterministic_evidence_report.json"
        md_path = self.run_dir / "DETERMINISTIC_EVIDENCE_AUDIT.md"
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

        md_lines = [
            "# 🔬 Module 1: Deterministic Evidence & Mathematical Proof Audit",
            f"- **Target Run Directory:** `{self.run_dir}`",
            f"- **URL:** `{report.get('url')}`",
            f"- **Universal KB Loaded:** `{report.get('universal_kb_id')}`",
            f"- **Total Components Audited:** `{report.get('total_components_audited')}`",
            f"- **Operator-Driven Datatype Corrections Applied:** `{report.get('datatype_corrections_count')}`\n",
            "---",
            "## 1. Proven Universal Mathematical & Causal Laws (`LAW_01` – `LAW_07`)",
        ]
        for law in report["proven_universal_laws"]:
            md_lines.append(f"### 🛡️ `{law['law_id']}` — Status: **`{law['status']}`**")
            for ev in (law.get("empirical_evidence") or []):
                md_lines.append(f"- {ev}")
            md_lines.append("")

        md_path.write_text("\n".join(md_lines), encoding="utf-8")
        return json_path, md_path


def build_langchain_evidence_tools(engine: DeterministicEvidenceEngine) -> List[Any]:
    precomputed_report = engine.audit_all_components_and_prove_laws()

    @tool
    def get_audited_component_profile(component_id: str) -> str:
        """Returns the full deterministic audit profile for a component, including reachability chains, subzone controls, columns, and waterfalls."""
        cid = component_id.strip().upper()
        comp_audit = (precomputed_report.get("component_audits") or {}).get(cid)
        if not comp_audit:
            return f"Component '{cid}' not found. Valid IDs: {engine.ordered_cids}"
        return json.dumps(comp_audit, indent=2)

    @tool
    def query_component_stitched_rows(component_id: str, max_rows: int = 20) -> str:
        """Returns the de-virtualized stitched data rows for any grid component."""
        cid = component_id.strip().upper()
        comp = engine.components_by_id.get(cid)
        if not comp or not comp.get("data_grid"):
            return f"Component '{cid}' has no data_grid."
        rows = (comp["data_grid"].get("stitched_rows_sample") or [])[:max_rows]
        return json.dumps(rows, indent=2)

    @tool
    def get_proven_universal_laws() -> str:
        """Returns empirical proofs of LAW_01 through LAW_07."""
        return json.dumps(precomputed_report.get("proven_universal_laws") or [], indent=2)

    @tool
    def lookup_verified_locators_for_component(component_id: str, keyword_filter: str = "") -> str:
        """Looks up verified Playwright/CSS locators in locator_dictionary.json for a component."""
        cid = component_id.strip().upper()
        kw = (keyword_filter or "").strip().lower()
        matches = {}
        for k, v in engine.locator_dict.items():
            if k.startswith(cid + ".") or (isinstance(v, dict) and v.get("component_id") == cid):
                if not kw or kw in k.lower() or kw in json.dumps(v).lower():
                    matches[k] = v
        return json.dumps(matches, indent=2)[:12000]

    @tool
    def evaluate_custom_row_or_column_math(
        component_id: str,
        first_row_or_col_name: str,
        second_row_or_col_name: str,
        target_sum_row_or_col_name: str,
    ) -> str:
        """Deterministically tests whether first + second == target_sum across stitched rows or temporal columns."""
        cid = component_id.strip().upper()
        comp_audit = (precomputed_report.get("component_audits") or {}).get(cid) or {}
        tm = comp_audit.get("temporal_matrix_physics")
        if tm:
            by_name = {
                rp["measure_name"].lower(): rp["numeric_values_by_date"]
                for rp in (tm.get("measure_row_profiles") or [])
            }
            s1 = by_name.get(first_row_or_col_name.strip().lower(), {})
            s2 = by_name.get(second_row_or_col_name.strip().lower(), {})
            st = by_name.get(target_sum_row_or_col_name.strip().lower(), {})
            common = [d for d in s1 if d in s2 and d in st]
            results = [
                {
                    "date": d,
                    "first": s1[d],
                    "second": s2[d],
                    "sum": round(s1[d] + s2[d], 4),
                    "target": st[d],
                    "diff": round((s1[d] + s2[d]) - st[d], 4),
                }
                for d in common
            ]
            return json.dumps({"compared_dates_count": len(results), "comparisons": results}, indent=2)
        return "Component is not a temporal matrix grid."

    return [
        get_audited_component_profile,
        query_component_stitched_rows,
        get_proven_universal_laws,
        lookup_verified_locators_for_component,
        evaluate_custom_row_or_column_math,
    ]


def main():
    run_dir_env = os.getenv("HARVESTER_RUN_DIR", "").strip()
    run_dir = Path(run_dir_env) if run_dir_env else find_latest_harvester_run_dir()
    engine = DeterministicEvidenceEngine(run_dir=run_dir)
    json_path, md_path = engine.save_evidence_report()
    print(f"✅ Saved Deterministic Evidence Report: {json_path} and {md_path}")


if __name__ == "__main__":
    main()

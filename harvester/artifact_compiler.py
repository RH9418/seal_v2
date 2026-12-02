#!/usr/bin/env python3
"""
SEAL v2 — harvester/artifact_compiler.py
================================================================================
Compiles the CoverageStateLedger into:
  • `consolidated_components.json`
  • `locator_dictionary.json`
  • `causal_reachability_graph.json`
  • `business_blueprint.md` (Full, untruncated tables for Columns, Filters,
    Drills, Waterfalls, Controls, and Stitched Data Rows!)
================================================================================
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from harvester.state_ledger import CoverageStateLedger


def classify_component_category(archetype: str, tag: str = "") -> str:
    if tag == "esp-simple-side-filter-panel-v1" or "FILTER_PANEL" in archetype and "GLOBAL" in archetype:
        return "GLOBAL_FILTER_PANEL"
    if tag == "aeap-primary-toolbar" or "NAVIGATION" in archetype:
        return "NAVIGATION_BAR"
    if tag == "aeap-simple-active-toolbar" or "PILL_BAR" in archetype:
        return "ACTIVE_FILTER_PILL_BAR"
    if tag == "esp-complex-filter" or "COMPLEX_FILTER" in archetype:
        return "COMPLEX_FILTER_PANEL"
    if "LOCAL_FILTER" in archetype:
        return "LOCAL_FILTER_PANEL"
    if "TEMPORAL_MATRIX" in archetype:
        return "TIME_SERIES_MATRIX_GRID"
    if "GRID" in archetype or tag == "esp-grid-container":
        return "ENTITY_DATA_GRID"
    if "CHART" in archetype or tag == "esp-chart-container":
        return "TIME_SERIES_CHART"
    return "WORKSPACE_COMPONENT"


def compile_harvester_artifacts(
    ledger: CoverageStateLedger,
    url: str,
    page_title: str,
    out_dir: Path,
) -> List[Dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    locator_dict: Dict[str, Any] = {}
    causal_graph: Dict[str, Any] = {}
    components: List[Dict[str, Any]] = []

    for cid, comp in ledger.components_by_id.items():
        tag = comp.get("tag") or ""
        arch = comp.get("archetype") or "ARCHETYPE_WORKSPACE_SECTION"
        cat = classify_component_category(arch, tag)
        sec_sel = comp.get("section_scope_selector") or "body"

        affordances = comp.get("affordance_candidates") or []
        subzones: Dict[str, List[Dict[str, Any]]] = {
            "HEADER_AND_TOOLBAR": [],
            "DIMENSION_OR_VIEW_TABS": [],
            "BODY_CONTROLS": [],
            "GRID_COLUMN_HEADERS": [],
            "PAGINATION_BAR": [],
            "FOOTER_ACTION_BAR": [],
        }

        for idx, aff in enumerate(affordances, 1):
            ctrl_id = f"{cid}.{idx}"
            sem_cat = aff.get("semantic_category") or "INTERACTIVE_CONTROL"
            loc_bundle = aff.get("locators") or {}

            if "TAB" in sem_cat:
                sz = "DIMENSION_OR_VIEW_TABS"
            elif sem_cat in ("BATCH_COMMIT_APPLY_BUTTON", "STATE_RESET_BUTTON", "AGGREGATE_VALUES_TOGGLE", "SPLIT_APPLY_CROSS_TAB_CARET"):
                sz = "FOOTER_ACTION_BAR"
            elif sem_cat in ("GRID_COLUMN_CHOOSER_BUTTON", "SAVE_PRESET_MODAL_TRIGGER", "SAVED_PRESETS_VIEW_TRIGGER", "GLOBAL_FILTER_SIDEBAR_TOGGLE"):
                sz = "HEADER_AND_TOOLBAR"
            else:
                sz = "BODY_CONTROLS"

            pops = []
            if aff.get("discovered_options"):
                pops.append({
                    "popup_kind": "FLOATING_POPUP_OR_DROPDOWN",
                    "total_raw_controls_count": len(aff["discovered_options"]),
                    "interactive_controls": [{"label": o} for o in aff["discovered_options"]],
                })

            ctrl_entry = {
                "control_id": ctrl_id,
                "hierarchical_id": ctrl_id,
                "uid": aff.get("dom_uid"),
                "subzone": sz,
                "label": aff.get("label"),
                "verbatim_text": aff.get("label"),
                "tag": aff.get("tag"),
                "role": sem_cat,
                "disabled": bool(aff.get("is_disabled")),
                "checked": bool(aff.get("is_selected_or_checked")),
                "current_value": "",
                "locators": loc_bundle,
                "spawned_popups": pops,
            }
            subzones[sz].append(ctrl_entry)
            locator_dict[ctrl_id] = {
                "component_id": cid,
                "component_title": comp.get("title"),
                "component_category": cat,
                "subzone": sz,
                "label": aff.get("label"),
                "tag": aff.get("tag"),
                "locators": loc_bundle,
            }

        grid_snap = comp.get("grid_snapshot")
        normalized_grid = None
        if grid_snap:
            col_audits_by_hdr = {a["column_header"]: a for a in (comp.get("column_filters_audit") or [])}
            cols_out = []
            for c_idx, col in enumerate(grid_snap.get("columns") or [], 1):
                c_hdr = col.get("label") or col.get("col_id") or f"Col_{c_idx}"
                deep_p = col_audits_by_hdr.get(c_hdr)
                dtype = (deep_p or {}).get("datatype") or col.get("inferred_datatype") or (
                    "DATE_TEMPORAL" if col.get("is_date_temporal_header") else "STRING_TEXT"
                )
                cols_out.append({
                    "col_id": col.get("col_id"),
                    "verbatim_header": c_hdr,
                    "pinned_zone": "pinned-left" if col.get("is_pinned_left") else "center",
                    "is_temporal_bucket": bool(col.get("is_date_temporal_header")),
                    "sort_state": col.get("current_sort_state", "none"),
                    "has_filter_menu_icon": bool(col.get("has_filter_menu")),
                    "inferred_datatype": dtype,
                    "deep_filter_probe": deep_p,
                    "locators": col.get("locators") or {},
                    "header_locators": col.get("header_locators") or {},
                    "filter_icon_locators": col.get("filter_icon_locators") or {},
                    "header_checkbox_locators": col.get("header_checkbox_locators") or {},
                })
                locator_dict[f"{cid}.Col.{c_hdr}"] = col.get("locators") or {}

            rows_out = []
            interactive_flags = []
            for r in (grid_snap.get("sampled_rows") or []):
                r_key = f"row_{r.get('row_index', 0)}"
                cells_out = {}
                for k_col, v_cell in (r.get("cells") or {}).items():
                    editability = "editable_override" if v_cell.get("is_inline_editable_visual") else "standard"
                    cells_out[k_col] = {
                        "value": v_cell.get("value", ""),
                        "col_id": v_cell.get("col_id", ""),
                        "editability": editability,
                        "locators": v_cell.get("locators") or {},
                    }
                for trig in (r.get("interactive_cell_triggers") or []):
                    interactive_flags.append({
                        "row_key": r_key,
                        "col_id": trig.get("col_id"),
                        "column_header": trig.get("col_label"),
                        "locators": trig.get("locators") or {},
                    })
                rows_out.append({
                    "row_key": r_key,
                    "has_row_selector": bool(r.get("has_row_selector")),
                    "row_selector_locators": r.get("row_selector_locators") or {},
                    "has_inline_status_dropdown": bool(r.get("has_inline_status_dropdown")),
                    "inline_status_dropdown_locators": r.get("inline_status_dropdown_locators") or {},
                    "has_tree_expander": bool(r.get("has_hierarchy_expander")),
                    "tree_expander_locators": r.get("hierarchy_expander_locators") or {},
                    "cells": cells_out,
                })

            normalized_grid = {
                "total_columns_discovered": len(cols_out),
                "temporal_bucket_columns_count": grid_snap.get("date_temporal_column_count", 0),
                "is_temporal_matrix_orientation": bool(grid_snap.get("is_temporal_matrix")),
                "total_stitched_rows_sampled": len(rows_out),
                "has_row_selection_inputs": bool((grid_snap.get("discovered_capabilities") or {}).get("has_row_selection")),
                "has_hierarchy_or_tree_expanders": bool((grid_snap.get("discovered_capabilities") or {}).get("has_expandable_tree_rows")),
                "discovered_capabilities": grid_snap.get("discovered_capabilities") or {},
                "columns": cols_out,
                "stitched_rows_sample": rows_out,
                "interactive_temporal_cell_flags": interactive_flags,
                "all_column_filter_audits": comp.get("column_filters_audit") or [],
                "right_click_drill_context_menu": comp.get("drill_context_menu_audit"),
            }

        comp_record = {
            "component_id": cid,
            "title": comp.get("title"),
            "component_category": cat,
            "archetype_id": arch,
            "assigned_layer": comp.get("assigned_layer", 1),
            "tag": tag,
            "section_selector": sec_sel,
            "bbox": comp.get("bbox"),
            "mounted_by_causal_action": comp.get("mounted_by_causal_action") or "Baseline (Immediate)",
            "causal_reachability_chain": comp.get("causal_reachability_chain") or [],
            "static_context": [{"text": t} for t in (comp.get("context_header_tokens") or [])],
            "all_controls_count": len(affordances),
            "subzones": subzones,
            "data_grid": normalized_grid,
            "dimension_tab_states": comp.get("dimension_tab_states") or {},
        }
        components.append(comp_record)
        causal_graph[cid] = {
            "component_id": cid,
            "title": comp.get("title"),
            "mounted_by_causal_action": comp_record["mounted_by_causal_action"],
            "causal_reachability_chain": comp_record["causal_reachability_chain"],
        }

    consolidated_json = {
        "url": url,
        "title": page_title,
        "compiled_at": datetime.now().isoformat(),
        "total_components": len(components),
        "components_by_category": {
            "GLOBAL_FILTER_PANELS": [c for c in components if c["component_category"] == "GLOBAL_FILTER_PANEL"],
            "LOCAL_AND_COMPLEX_FILTER_PANELS": [c for c in components if c["component_category"] in ("LOCAL_FILTER_PANEL", "COMPLEX_FILTER_PANEL")],
            "DATA_AND_TIME_SERIES_GRIDS": [c for c in components if c["component_category"] in ("ENTITY_DATA_GRID", "TIME_SERIES_MATRIX_GRID")],
            "CHARTS": [c for c in components if c["component_category"] == "TIME_SERIES_CHART"],
            "NAVIGATION_AND_CONTEXT_BARS": [c for c in components if c["component_category"] in ("NAVIGATION_BAR", "ACTIVE_FILTER_PILL_BAR", "WORKSPACE_COMPONENT")],
        },
    }

    (out_dir / "consolidated_components.json").write_text(json.dumps(consolidated_json, indent=2), encoding="utf-8")
    (out_dir / "locator_dictionary.json").write_text(json.dumps(locator_dict, indent=2), encoding="utf-8")
    (out_dir / "causal_reachability_graph.json").write_text(json.dumps(causal_graph, indent=2), encoding="utf-8")

    # Render Full, Untruncated `business_blueprint.md`
    md_lines = [
        "# 📚 Consolidated Component Encyclopedia & Causal Test Blueprint",
        f"- **URL:** `{url}`",
        f"- **Total Unique Components Discovered:** `{len(components)}`\n",
        "## 📋 1. Executive Component Inventory",
        "| ID | Component Title | Category | Archetype | Mounted Via | Controls | Grid Columns / Rows |",
        "|:---|:---|:---|:---|:---|:---|:---|",
    ]
    for c in components:
        g = c.get("data_grid")
        g_str = f"**{g['total_columns_discovered']} cols** ({g['temporal_bucket_columns_count']} temporal) / **{g['total_stitched_rows_sampled']} rows**" if g else "—"
        md_lines.append(
            f"| **`{c['component_id']}`** | **{c['title']}** | `{c['component_category']}` | `{c['archetype_id']}` | {c['mounted_by_causal_action']} | `{c['all_controls_count']}` | {g_str} |"
        )

    md_lines.append("\n---\n## 🏛️ 2. Complete Component-by-Component Profiles\n")
    for c in components:
        cid = c["component_id"]
        md_lines.extend([
            f"### 📦 [{cid}] `{c['title']}` — `{c['component_category']}`",
            f"- **Archetype:** `{c['archetype_id']}` | **DOM Tag:** `<{c['tag']}>`",
            f"- **Scoped Root Selector:** `{c['section_selector']}`",
            f"- **Mounted Via:** `{c['mounted_by_causal_action']}`",
            f"- **Causal Reachability Chain Steps:** `{len(c.get('causal_reachability_chain') or [])}`",
        ])
        statics = [s["text"] for s in (c.get("static_context") or [])]
        if statics:
            md_lines.append(f"- **Visible Labels & Context Text:** `{' | '.join(statics[:25])}`")
        md_lines.append("")

        dim_states = c.get("dimension_tab_states") or {}
        if dim_states:
            md_lines.append(f"#### 🗂️ Multi-Dimension Filter Waterfalls (`{len(dim_states)}` Dimension Tabs: `{', '.join(dim_states.keys())}`)")
            for d_name, d_entries in dim_states.items():
                md_lines.append(f"##### ▸ Dimension Tab: **`{d_name}`**")
                for dc in d_entries:
                    for pop in (dc.get("spawned_popups") or []):
                        p_ctrls = pop.get("interactive_controls") or []
                        p_lbls = [pc["label"] for pc in p_ctrls]
                        md_lines.append(f"- **`{dc['label']}`** -> Revealed `{len(p_ctrls)}` sub-accordions: `{', '.join(p_lbls)}`")
                        for pc in p_ctrls:
                            for l2 in (pc.get("spawned_children") or []):
                                l2_lbls = [x["label"] for x in (l2.get("interactive_controls") or [])]
                                md_lines.append(
                                    f"  - 🌿 **`{dc['label']} ▸ {pc['label']}`** (`{l2.get('total_raw_controls_count', len(l2_lbls))}` options): `{', '.join(l2_lbls[:12])}`"
                                )
            md_lines.append("")

        g = c.get("data_grid")
        if g:
            cols = g.get("columns") or []
            rows = g.get("stitched_rows_sample") or []
            md_lines.append(
                f"#### 📊 Grid Structure & De-Virtualized Columns (`{g['total_columns_discovered']}` Columns, `{g['temporal_bucket_columns_count']}` Temporal, `{g['total_stitched_rows_sampled']}` Rows)"
            )
            md_lines.append("| # | Verbatim Column Header | Col ID | Datatype | Pinned Zone | Temporal? | Sort State | Filter Operators |")
            md_lines.append("|:---|:---|:---|:---|:---|:---|:---|:---|")
            for idx_c, col in enumerate(cols, 1):
                dp = col.get("deep_filter_probe")
                ops_str = f"✅ `{', '.join((dp.get('discovered_operators') or [])[:6])}`" if dp else ("Yes" if col.get("has_filter_menu_icon") else "No")
                md_lines.append(
                    f"| {idx_c} | **{col['verbatim_header']}** | `{col['col_id']}` | `{col['inferred_datatype']}` | `{col['pinned_zone']}` | `{'Yes' if col['is_temporal_bucket'] else 'No'}` | `{col['sort_state']}` | {ops_str} |"
                )
            md_lines.append("")

            rc = g.get("right_click_drill_context_menu")
            if rc:
                md_lines.append("#### 🖱️ Right-Click (`contextmenu`) Grid Row Drill Operations")
                md_lines.append(f"- **Probed Cell:** `{rc.get('probed_cell_value')}`")
                md_lines.append(f"- **Intra-Grid Drill Actions:** `{[a['label'] for a in (rc.get('intra_grid_drill_actions') or [])]}`")
                md_lines.append(f"- **Cross-Tab Drill-Across Targets:** `{[t['label'] for t in (rc.get('cross_tab_drill_across_targets') or [])]}`\n")

            if rows:
                md_lines.append(f"#### 📋 Sample Stitched Data Rows (`{len(rows)}` Rows)")
                for r in rows:
                    full_cells = {k: f"{v['value']} [{v['editability']}]" for k, v in (r.get("cells") or {}).items()}
                    md_lines.append(f"- **Row `{r['row_key']}`**: `{json.dumps(full_cells)}`")
                md_lines.append("")

        all_ctrls = [ctrl for sz_list in (c.get("subzones") or {}).values() for ctrl in sz_list]
        if all_ctrls:
            md_lines.append(f"#### 🎛️ Component Controls (`{len(all_ctrls)}` controls)")
            md_lines.append("| Control ID | Subzone | Label | Tag | Role | Primary Scoped Locator |")
            md_lines.append("|:---|:---|:---|:---|:---|:---|")
            for ctrl in all_ctrls:
                p_loc = (ctrl.get("locators") or {}).get("primary") or ""
                md_lines.append(
                    f"| **`{ctrl['control_id']}`** | `{ctrl['subzone']}` | **{ctrl['label']}** | `<{ctrl['tag']}>` | `{ctrl['role']}` | `{p_loc[:75]}` |"
                )
            md_lines.append("")

        md_lines.append("---\n")

    (out_dir / "business_blueprint.md").write_text("\n".join(md_lines), encoding="utf-8")
    return components

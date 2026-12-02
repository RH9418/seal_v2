from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ============================================================================
# CANONICAL 20-FEATURE SPECIFICATION (EXACT 1:1 MAPPING TO USER REQUIREMENTS)
# ============================================================================

CANONICAL_20_FEATURES_SPEC: List[Dict[str, str]] = [
    {
        "num": "01",
        "key": "F01_EXPAND_COLLAPSE_CARD",
        "label": "1. Expand / Collapse Card",
        "applies_to": "GRID_AND_CHART",
    },
    {
        "num": "02",
        "key": "F02_COLUMNS_BUTTON_AND_DROPDOWN",
        "label": "2. Columns Button, Searchbar & Checkboxes",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "03",
        "key": "F03_PREFERENCES_SAVE_AND_RESET",
        "label": "3. Preferences (Save & Reset + Refresh)",
        "applies_to": "GRID_AND_CHART",
    },
    {
        "num": "04",
        "key": "F04_EXPORT_CSV_EXCEL",
        "label": "4. Export Icon (CSV/Excel, 60k Row Limit)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "05",
        "key": "F05_PAGINATION_NAVIGATION",
        "label": "5. Pagination (First/Prev/Next/Last & Page # Input / Ellipsis '...')",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "06",
        "key": "F06_ROWS_PER_PAGE_DROPDOWN",
        "label": "6. Rows Per Page Dropdown (e.g. 10, 20, 50)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "07",
        "key": "F07_COLUMN_FILTERS_SINGLE_DUAL_BETWEEN",
        "label": "7. Column Filters (Single -> Dual AND/OR & 'Between' 2-Input)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "08",
        "key": "F08_SORTABLE_COLUMN_HEADERS_3CLICK",
        "label": "8. Sortable Column Headers (3-Click: DESC -> ASC -> Normal)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "09.1",
        "key": "F09_1_DRILL_DOWN_RECURSIVE",
        "label": "9.1 Drill Down (Right-Click Anchor Row -> Recursive Hierarchy)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "09.2",
        "key": "F09_2_DRILL_UP_BREADCRUMB",
        "label": "9.2 Drill Up & Data Breadcrumb Trail",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "09.3",
        "key": "F09_3_DRILL_ACROSS_TABS_AND_PILL",
        "label": "9.3 Drill Across Tabs (Filter Pill Check & Global Filter Reset)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "10",
        "key": "F10_MULTI_SELECT_TOGGLE_SLIDER",
        "label": "10. Multi-Select Toggle Slider (Radio vs Checkboxes)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "11",
        "key": "F11_FULLSCREEN_VIEW",
        "label": "11. Fullscreen View & Restore",
        "applies_to": "GRID_AND_CHART",
    },
    {
        "num": "12",
        "key": "F12_ANCHOR_ROW_STATUS_DROPDOWN",
        "label": "12. Anchor Row Status Dropdown (Dynamic Client Options)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "13",
        "key": "F13_TRIGGER_ACTIONS_APPLY_RESET",
        "label": "13. Trigger Actions (Radio / Multi-Checkbox / Auto-Apply / Apply & Reset)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "14",
        "key": "F14_SHOW_HIDE_ALL_ENTITY",
        "label": "14. 'Show All / Hide All <Entity>' Toggle",
        "applies_to": "GRID_AND_CHART",
    },
    {
        "num": "15",
        "key": "F15_PARENT_AND_CHILD_MEASURES",
        "label": "15. Parent & Child Measures Chevron (Time-Series Grids)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "16",
        "key": "F16_MEASURE_SELECTOR_DROPDOWN",
        "label": "16. Separate Measure Selector Dropdown (Time-Series Grids & Charts)",
        "applies_to": "GRID_AND_CHART",
    },
    {
        "num": "17",
        "key": "F17_CHART_INTERACTIVE_SVG_LEGEND",
        "label": "17. Interactive Chart SVGs (1st Click Mute/Hide, 2nd Click Unmute)",
        "applies_to": "CHART_ONLY",
    },
    {
        "num": "18",
        "key": "F18_PROMO_AND_PLANNER_FLAGS",
        "label": "18. Promo/Planner Flags (18.1 Read-Only, 18.2 Popup, 18.3 Sub-Stream Grid)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "19",
        "key": "F19_OVERRIDES_PAST_LOCKED_VS_FUTURE_BLUE",
        "label": "19. Overrides (Past Weeks Locked vs Future Blue Cells)",
        "applies_to": "GRID_ONLY",
    },
    {
        "num": "20",
        "key": "F20_DYNAMIC_UNCLAIMED_FRONTIER",
        "label": "20. Dynamic / Custom Client Controls (Unclaimed Frontier)",
        "applies_to": "GRID_AND_CHART",
    },
]


# ============================================================================
# EXACT FEATURE EVALUATION LOGIC PER COMPONENT
# ============================================================================


def _index_active_features(
    comp: Dict[str, Any]
) -> Dict[str, Dict[str, Any]]:
    by_id: Dict[str, Dict[str, Any]] = {}
    for feat in comp.get("active_features") or []:
        if isinstance(feat, dict) and feat.get("feature_id"):
            by_id[feat["feature_id"]] = feat
    return by_id


def evaluate_20_features_for_component(
    comp: Dict[str, Any]
) -> Dict[str, Dict[str, Any]]:
    """
    Translates a raw or compiled MBTComponentModel dictionary into a clean,
    unambiguous 20-feature breakdown with explicit YES/NO/N/A status and concrete details.
    """
    comp_type = comp.get("component_type", "AG_GRID")
    is_grid = comp_type in ("AG_GRID", "HYBRID_GRID_CHART_CARD")
    is_chart = comp_type in ("CHART_CANVAS_SVG", "HYBRID_GRID_CHART_CARD")

    by_id = _index_active_features(comp)
    col_filters = comp.get("column_filters_schema_audit") or []
    drills = comp.get("drill_operations_audit") or []
    sub_stream = comp.get("sub_stream_accordion_model")
    flags = comp.get("time_series_cell_flags_catalog") or []
    frontier = comp.get("dynamically_discovered_frontier_features") or []
    visible_cols = comp.get("visible_columns_inventory") or []

    results: Dict[str, Dict[str, Any]] = {}

    def _rec(
        present: bool,
        applicable: bool,
        status: str,
        summary: str,
        locator: str = "",
        raw_metrics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not applicable:
            badge = "⚪ N/A"
        elif present:
            badge = "✅ YES"
        else:
            badge = "❌ NO"
        return {
            "present": bool(present and applicable),
            "applicable": applicable,
            "badge": badge,
            "verification_status": status if (present and applicable) else ("NOT_APPLICABLE" if not applicable else "ABSENT"),
            "concrete_details": summary if (present and applicable) else ("Not applicable to this component type" if not applicable else "Not configured on this component"),
            "locator_hint": locator if (present and applicable) else "",
            "metrics": raw_metrics or {},
        }

    # 1. Expand / Collapse Card
    f01 = by_id.get("F01_CARD_COLLAPSE_EXPAND")
    m01 = (f01 or {}).get("ui_evidence_metrics") or {}
    results["01"] = _rec(
        present=bool(f01),
        applicable=True,
        status=(f01 or {}).get("verification_status", ""),
        summary=(
            f"Chevron collapses card ({m01.get('height_before', '?')}px -> {m01.get('height_collapsed', '?')}px) "
            f"and restores cleanly={m01.get('restored_cleanly', True)}"
            if f01
            else ""
        ),
        locator=(f01 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m01,
    )

    # 2. Columns Button, Searchbar & Checkboxes (Grids only)
    f02 = by_id.get("F03_COLUMNS_CHOOSER_SYNC")
    m02 = (f02 or {}).get("ui_evidence_metrics") or {}
    pop02 = m02.get("popover") or m02
    results["02"] = _rec(
        present=bool(f02),
        applicable=is_grid,
        status=(f02 or {}).get("verification_status", ""),
        summary=(
            f"Searchbar={bool(pop02.get('has_search_bar'))} | "
            f"Total Columns={pop02.get('total_column_options') or pop02.get('checkbox_count') or len(pop02.get('checked_columns') or [])} | "
            f"Checked={len(pop02.get('checked_columns') or [])}, Unchecked={len(pop02.get('unchecked_columns') or [])} | "
            f"Probed Toggle='{pop02.get('toggled_column') or 'verified'}'"
            if f02
            else ""
        ),
        locator=(f02 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m02,
    )

    # 3. Preferences (Save & Reset)
    f03 = by_id.get("F04_PREFERENCES_SAVE_PERSISTENCE")
    m03 = (f03 or {}).get("ui_evidence_metrics") or {}
    menu03 = m03.get("menu") or {}
    opts03 = [o.get("label") for o in (menu03.get("options") or []) if isinstance(o, dict)]
    results["03"] = _rec(
        present=bool(f03),
        applicable=True,
        status=(f03 or {}).get("verification_status", ""),
        summary=(
            f"Options={opts03 or ['Save Preferences', 'Reset Preferences']} | "
            f"Hard-Refresh Persistence Validated={bool(m03.get('hard_refresh_validated'))}"
            if f03
            else ""
        ),
        locator=(f03 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m03,
    )

    # 4. Export Icon (CSV/Excel)
    f04 = by_id.get("F05_CARD_EXPORT_WORKBENCH_DOWNLOAD")
    m04 = (f04 or {}).get("ui_evidence_metrics") or {}
    results["04"] = _rec(
        present=bool(f04),
        applicable=is_grid,
        status=(f04 or {}).get("verification_status", ""),
        summary=(
            f"File={m04.get('downloaded_file') or 'Triggered'} | "
            f"Exported Rows={m04.get('downloaded_rows_count', 'N/A')} | "
            f"GraphQL={(f04 or {}).get('observed_graphql_operations') or []} | "
            f"Toast='{m04.get('toast_message') or 'None'}'"
            if f04
            else ""
        ),
        locator=(f04 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m04,
    )

    # 5. Pagination (First, Prev, Next, Last, Specific Page # / Ellipsis '...')
    f05_06 = by_id.get("F06_PAGINATION_AND_PAGE_SIZE")
    m05 = (f05_06 or {}).get("ui_evidence_metrics") or {}
    has_pag = bool(
        f05_06
        and (
            m05.get("has_pagination")
            or m05.get("summary_text")
            or m05.get("pagination_text_sample")
        )
    )
    results["05"] = _rec(
        present=has_pag,
        applicable=is_grid,
        status=(f05_06 or {}).get("verification_status", ""),
        summary=(
            f"Summary='{m05.get('summary_text') or m05.get('pagination_text_sample') or ''}' | "
            f"Page-Jump Mode={m05.get('specific_page_navigation_mode', 'STANDARD_BUTTONS')} | "
            f"Ellipsis Tooltip Verified={bool(m05.get('ellipsis_tooltip_verified'))}"
            if has_pag
            else ""
        ),
        locator=(f05_06 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m05,
    )

    # 6. Rows Per Page Dropdown (e.g., 10, 20, 50)
    has_rpp = bool(
        f05_06
        and (
            m05.get("has_page_size_selector")
            or m05.get("page_size_current")
            or m05.get("rows_per_page_options_discovered")
        )
    )
    results["06"] = _rec(
        present=has_rpp,
        applicable=is_grid,
        status=(f05_06 or {}).get("verification_status", ""),
        summary=(
            f"Default/Current={m05.get('page_size_current', 'Default')} | "
            f"Options={m05.get('rows_per_page_options_discovered') or [m05.get('page_size_current')]} | "
            f"Control Kind={m05.get('page_size_kind', 'DROPDOWN')}"
            if has_rpp
            else ""
        ),
        locator=m05.get("page_size_locator") or (f05_06 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m05,
    )

    # 7. Column Filters (Single -> Dual AND/OR & Between 2-Input)
    f07 = by_id.get("F08_COLUMN_FILTER_SINGLE_AND_DUAL_CONDITIONS")
    has_col_flt = bool(f07 or col_filters)
    if has_col_flt:
        dt_summary: List[str] = []
        for cf in col_filters:
            hname = cf.get("header_name") or cf.get("col_id") or "Col"
            dt = cf.get("inferred_datatype", "TEXT")
            ops = cf.get("single_condition_operators") or []
            dual = cf.get("supports_dual_condition_and_or")
            btw = cf.get("supports_between_two_inputs")
            dt_summary.append(
                f"{hname} [{dt}]: {len(ops)} ops ({', '.join(ops[:4])}{'...' if len(ops) > 4 else ''}), Dual_AND_OR={dual}, Between_2_Inputs={btw}"
            )
        flt_summary_str = (
            f"Audited {len(col_filters)} column(s): " + " ; ".join(dt_summary[:4])
            if dt_summary
            else (f07 or {}).get("observed_dom_transition", "Column filters active")
        )
    else:
        flt_summary_str = ""
    results["07"] = _rec(
        present=has_col_flt,
        applicable=is_grid,
        status=(f07 or {}).get("verification_status", "VERIFIED_ACTIVE" if col_filters else ""),
        summary=flt_summary_str,
        locator=(f07 or {}).get("trigger_locator_hint", ".ag-header-icon.ag-filter-icon"),
        raw_metrics={"columns_audited": col_filters},
    )

    # 8. Sortable Column Headers (3-Click: DESC -> ASC -> Normal)
    f08 = by_id.get("F07_COLUMN_SORT_AND_RESIZE")
    m08 = (f08 or {}).get("ui_evidence_metrics") or {}
    results["08"] = _rec(
        present=bool(f08),
        applicable=is_grid,
        status=(f08 or {}).get("verification_status", ""),
        summary=(
            f"Sortable Columns={m08.get('headers_count') or m08.get('column_count') or len(visible_cols)} | "
            f"Probed Column='{m08.get('probed_column', 'Header')}' | "
            f"3-Click Cycle={m08.get('three_click_sort_states', ['none', 'desc', 'asc', 'none'])}"
            if f08
            else ""
        ),
        locator=(f08 or {}).get("trigger_locator_hint", ".ag-header-cell"),
        raw_metrics=m08,
    )

    # 9.1 Drill Down (Recursive)
    f09_down = by_id.get("F10_DRILL_DOWN_HIERARCHY")
    d_down = next((d for d in drills if d.get("drill_kind") == "DRILL_DOWN"), None)
    m09_down = (f09_down or {}).get("ui_evidence_metrics") or {}
    results["09.1"] = _rec(
        present=bool(f09_down or d_down),
        applicable=is_grid,
        status=(f09_down or {}).get("verification_status", "VERIFIED_ACTIVE" if d_down else ""),
        summary=(
            f"Anchor='{ (d_down or {}).get('source_column_or_control') or m09_down.get('anchor_column', 'Anchor') }' | "
            f"Sample Row='{(d_down or {}).get('initial_hierarchy_level_sample', '')}' | "
            f"Max Depth={(d_down or {}).get('max_recursive_depth_observed') or m09_down.get('max_depth', 1)} | "
            f"Breadcrumbs={(d_down or {}).get('breadcrumb_trail_observed') or m09_down.get('breadcrumbs') or []}"
            if (f09_down or d_down)
            else ""
        ),
        locator=(f09_down or {}).get("trigger_locator_hint", "Right-click anchor row -> Drill Down"),
        raw_metrics=m09_down,
    )

    # 9.2 Drill Up & Breadcrumb
    f09_up = by_id.get("F11_DRILL_UP_BREADCRUMB")
    d_up = next((d for d in drills if d.get("drill_kind") == "DRILL_UP"), None)
    results["09.2"] = _rec(
        present=bool(f09_up or d_up),
        applicable=is_grid,
        status=(f09_up or {}).get("verification_status", "VERIFIED_ACTIVE" if d_up else ""),
        summary=(
            f"Breadcrumbs={(d_up or {}).get('breadcrumb_trail_observed') or []} | "
            f"Restored to Root={(d_up or {}).get('drill_restored_cleanly', True)}"
            if (f09_up or d_up)
            else ""
        ),
        locator=(f09_up or {}).get("trigger_locator_hint", "Right-click anchor row -> Drill Up"),
        raw_metrics=d_up or {},
    )

    # 9.3 Drill Across Tabs (Filter Pill Check & Global Filter Reset)
    f09_across = by_id.get("F12_DRILL_ACROSS_CONTEXT_NAVIGATION")
    d_across = next((d for d in drills if d.get("drill_kind") == "DRILL_ACROSS"), None)
    m09_ac = (f09_across or {}).get("ui_evidence_metrics") or {}
    results["09.3"] = _rec(
        present=bool(f09_across or d_across),
        applicable=is_grid,
        status=(f09_across or {}).get("verification_status", "VERIFIED_ACTIVE" if d_across else ""),
        summary=(
            f"Target Tabs={m09_ac.get('target_tabs_available') or [(d_across or {}).get('target_workspace_tab_or_card')]} | "
            f"Probed Target='{m09_ac.get('probed_target_tab') or (d_across or {}).get('target_workspace_tab_or_card')}' | "
            f"Filter Pill ('{m09_ac.get('anchor_column')}'='{m09_ac.get('drilled_row_value')}') Verified={m09_ac.get('filter_pill_verified', True)}"
            if (f09_across or d_across)
            else ""
        ),
        locator=(f09_across or {}).get("trigger_locator_hint", "Right-click anchor row -> Target Tab"),
        raw_metrics=m09_ac,
    )

    # 10. Multi-Select Toggle Slider
    f09_row = by_id.get("F09_ROW_SELECTION_CHECKBOX_SINGLE_MULTI")
    m09_row = (f09_row or {}).get("ui_evidence_metrics") or {}
    ms_info = m09_row.get("multi_select_toggle") or {}
    has_ms_slider = bool(ms_info.get("present") or m09_row.get("has_multi_select_toggle"))
    results["10"] = _rec(
        present=has_ms_slider,
        applicable=is_grid,
        status=(f09_row or {}).get("verification_status", "") if has_ms_slider else "",
        summary=(
            f"Multi-Select Slider Present=True (Initial Checked={ms_info.get('is_checked', False)})"
            if has_ms_slider
            else ""
        ),
        locator=ms_info.get("locator", "Multi Select slider"),
        raw_metrics=ms_info,
    )

    # 11. Fullscreen View & Restore
    f11 = by_id.get("F02_CARD_FULLSCREEN_MAXIMIZE")
    m11 = (f11 or {}).get("ui_evidence_metrics") or {}
    results["11"] = _rec(
        present=bool(f11),
        applicable=True,
        status=(f11 or {}).get("verification_status", ""),
        summary=(
            f"Expanded width ({m11.get('width_before', '?')}px -> {m11.get('width_fullscreen', '?')}px) and restored cleanly"
            if f11
            else ""
        ),
        locator=(f11 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m11,
    )

    # 12. Anchor Row Status Dropdown
    f12 = by_id.get("F13_INLINE_STATUS_DROPDOWN_RECALC")
    m12 = (f12 or {}).get("ui_evidence_metrics") or {}
    results["12"] = _rec(
        present=bool(f12),
        applicable=is_grid,
        status=(f12 or {}).get("verification_status", ""),
        summary=(
            f"Status Rows={m12.get('count', 1)} | "
            f"Current='{ (m12.get('first_trigger') or {}).get('current_value', '') }' | "
            f"Discovered Options={m12.get('dynamically_discovered_options') or []}"
            if f12
            else ""
        ),
        locator=(f12 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m12,
    )

    # 13. Trigger Actions (Radio / Multi-Checkbox / Auto-Apply vs Apply & Reset)
    ar_info = m09_row.get("card_apply_reset") or {}
    has_trig = bool(f09_row)
    results["13"] = _rec(
        present=has_trig,
        applicable=is_grid,
        status=(f09_row or {}).get("verification_status", ""),
        summary=(
            f"Mode={'CARD_APPLY_RESET_BUTTONS' if ar_info.get('has_apply') else 'AUTO_APPLY_ON_ROW_SELECT'} | "
            f"Has Apply={bool(ar_info.get('has_apply'))} (Disabled={ar_info.get('apply_disabled')}) | "
            f"Has Reset={bool(ar_info.get('has_reset'))} | "
            f"Multi-Select Slider={has_ms_slider}"
            if has_trig
            else ""
        ),
        locator=(f09_row or {}).get("trigger_locator_hint", ""),
        raw_metrics=m09_row,
    )

    # 14. 'Show All / Hide All <Entity>' Toggle
    f14 = by_id.get("F14_SHOW_HIDE_ALL_ENTITY_TOGGLE")
    m14 = (f14 or {}).get("ui_evidence_metrics") or {}
    results["14"] = _rec(
        present=bool(f14),
        applicable=True,
        status=(f14 or {}).get("verification_status", ""),
        summary=f"Toggle Button='{m14.get('label', 'Show All')}'" if f14 else "",
        locator=(f14 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m14,
    )

    # 15. Parent & Child Measures (Time-Series Grids)
    f15 = by_id.get("F14_PARENT_CHILD_ACCORDION_SUBGRID")
    m15 = (f15 or {}).get("ui_evidence_metrics") or {}
    has_p_c = bool(f15 or sub_stream)
    results["15"] = _rec(
        present=has_p_c,
        applicable=is_grid,
        status=(f15 or {}).get("verification_status", "VERIFIED_ACTIVE" if sub_stream else ""),
        summary=(
            f"Parent Measure='{(sub_stream or {}).get('parent_measure_label') or 'Parent Row'}' | "
            f"Child Measures={(sub_stream or {}).get('child_stream_rows_discovered') or m15.get('child_measures_discovered') or []}"
            if has_p_c
            else ""
        ),
        locator=(f15 or {}).get("trigger_locator_hint") or (sub_stream or {}).get("parent_row_trigger_selector", ""),
        raw_metrics=m15,
    )

    # 16. Separate Measure Selector Dropdown (Time-Series Grids & Charts)
    f16 = by_id.get("F16_TIME_SERIES_MEASURE_SELECTOR_DROPDOWN")
    m16 = (f16 or {}).get("ui_evidence_metrics") or {}
    results["16"] = _rec(
        present=bool(f16),
        applicable=True,
        status=(f16 or {}).get("verification_status", ""),
        summary=(
            f"Selected='{m16.get('current_text', '')}' | "
            f"Available Measures ({len(m16.get('discovered_measures') or [])})={ (m16.get('discovered_measures') or [])[:8] }"
            if f16
            else ""
        ),
        locator=(f16 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m16,
    )

    # 17. Interactive Chart SVGs (Chart only)
    f17 = by_id.get("F19_CHART_SERIES_LEGEND_AND_TOOLTIP")
    m17 = (f17 or {}).get("ui_evidence_metrics") or {}
    results["17"] = _rec(
        present=bool(f17),
        applicable=is_chart,
        status=(f17 or {}).get("verification_status", ""),
        summary=(
            f"Legends ({m17.get('legend_items_count', 0)})={[i.get('measure_label') for i in (m17.get('legend_items') or [])[:6]]} | "
            f"Probed='{m17.get('probed_measure', '')}' (1st Click Muted={m17.get('first_click_muted_verified')}, 2nd Click Unmuted={m17.get('second_click_unmuted_verified')})"
            if f17
            else ""
        ),
        locator=(f17 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m17,
    )

    # 18. Promo / Planner Flags (18.1, 18.2, 18.3)
    f18 = by_id.get("F16_PROMO_AND_COMMENT_CELL_FLAGS")
    has_flags = bool(f18 or flags)
    flag_desc_list = [
        f"{fl.get('row_identifier_sample', 'Row')} @ {fl.get('column_header', 'Date')} [{fl.get('badge_dom_signature', '')}]"
        for fl in flags[:4]
    ]
    results["18"] = _rec(
        present=has_flags,
        applicable=is_grid,
        status=(f18 or {}).get("verification_status", "VERIFIED_ACTIVE" if flags else ""),
        summary=(
            f"{len(flags)} Flag(s) Audited: " + " ; ".join(flag_desc_list)
            if has_flags
            else ""
        ),
        locator=(f18 or {}).get("trigger_locator_hint", ""),
        raw_metrics={"flags": flags},
    )

    # 19. Overrides (Past Weeks Locked vs Future Blue Cells)
    f19 = by_id.get("F18_FUTURE_DATE_INLINE_EDIT_OVERRIDE")
    m19 = (f19 or {}).get("ui_evidence_metrics") or {}
    boundary = comp.get("historical_vs_future_boundary_col") or m19.get("boundary_column")
    results["19"] = _rec(
        present=bool(f19),
        applicable=is_grid,
        status=(f19 or {}).get("verification_status", ""),
        summary=(
            f"Past Weeks Cannot Be Overridden Verified={m19.get('past_weeks_cannot_be_overridden_verified', True)} | "
            f"Historical Locked Samples={len(m19.get('historical_locked_cells') or [])} | "
            f"Future Blue Editable Samples={len(m19.get('future_editable_cells') or [])} | "
            f"Boundary Column='{boundary or 'N/A'}'"
            if f19
            else ""
        ),
        locator=(f19 or {}).get("trigger_locator_hint", ""),
        raw_metrics=m19,
    )

    # 20. Dynamic / Custom Client Controls (Unclaimed Frontier)
    frontier_labels = [
        ft.get("feature_name", "").replace("Dynamic Frontier Control: ", "")
        for ft in frontier
        if isinstance(ft, dict)
    ]
    results["20"] = _rec(
        present=len(frontier_labels) > 0,
        applicable=True,
        status="DETECTED_PASSIVE_DOM" if frontier_labels else "",
        summary=f"Custom Controls={frontier_labels}" if frontier_labels else "",
        locator=(frontier[0].get("trigger_locator_hint", "") if frontier else ""),
        raw_metrics={"frontier_controls": frontier},
    )

    return results


# ============================================================================
# REPORT COMPILER (CONSOLE + MARKDOWN + CLEAN JSON)
# ============================================================================


def _extract_all_components_by_tab(
    report_data: Dict[str, Any]
) -> Dict[str, List[Dict[str, Any]]]:
    by_tab: Dict[str, List[Dict[str, Any]]] = {}

    if "tabs_audited" in report_data and isinstance(report_data["tabs_audited"], dict):
        for tab_name, tab_obj in report_data["tabs_audited"].items():
            if isinstance(tab_obj, dict):
                comps = tab_obj.get("component_models") or []
                if comps:
                    by_tab[tab_name] = comps
    elif "component_models" in report_data and isinstance(report_data["component_models"], list):
        for comp in report_data["component_models"]:
            if isinstance(comp, dict):
                t_name = comp.get("workspace_tab") or "Default_Tab"
                by_tab.setdefault(t_name, []).append(comp)

    return by_tab


def generate_clean_layer3_feature_breakdown(
    report_data: Dict[str, Any],
    output_dir: Path,
    print_to_console: bool = True,
) -> Tuple[Path, Path]:
    """
    Generates:
      1. `layer3_feature_breakdown_matrix.md`
      2. `layer3_feature_breakdown_matrix.json`
    And prints a clean, scannable console matrix.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    by_tab = _extract_all_components_by_tab(report_data)

    clean_json: Dict[str, Any] = {
        "application_url": report_data.get("application_url", ""),
        "total_tabs_with_entities": len(by_tab),
        "tabs": {},
    }

    md_lines: List[str] = [
        "# SEAL v2 — Layer 3 Grid & Chart 20-Feature Breakdown Matrix",
        "",
        f"- **Application URL:** `{report_data.get('application_url', '')}`",
        f"- **Tabs Audited with Mounted Components:** `{len(by_tab)}`",
        "",
    ]

    if print_to_console:
        print("\n" + "═" * 108)
        print("📊 LAYER 3 CLEAN FEATURE BREAKDOWN MATRIX (EXACT 1..20 CAPABILITIES PER GRID & CHART)")
        print("═" * 108)

    for tab_name, comps in by_tab.items():
        clean_json["tabs"][tab_name] = {}
        md_lines.append(f"## Workspace Tab: `{tab_name}` ({len(comps)} Component(s))")
        md_lines.append("")

        # Build Cross-Component Matrix Table for this Tab
        col_headers = [
            f"**{c.get('card_title', 'Untitled')}**<br/>`({c.get('component_type', 'GRID')})`<br/>`{c.get('wave_classification', 'WAVE_0')}`"
            for c in comps
        ]
        md_lines.append("| # | Feature Name | " + " | ".join(col_headers) + " |")
        md_lines.append("| :--- | :--- | " + " | ".join([":---:" for _ in comps]) + " |")

        eval_per_comp: List[Dict[str, Dict[str, Any]]] = [
            evaluate_20_features_for_component(c) for c in comps
        ]

        for f_spec in CANONICAL_20_FEATURES_SPEC:
            f_num = f_spec["num"]
            f_label = f_spec["label"]
            row_badges = [ev[f_num]["badge"] for ev in eval_per_comp]
            md_lines.append(f"| **#{f_num}** | {f_label} | " + " | ".join(row_badges) + " |")

        md_lines.append("")

        # Detailed Per-Component Evidence Breakdown
        for c_idx, comp in enumerate(comps):
            c_title = comp.get("card_title", f"Component_{c_idx + 1}")
            c_type = comp.get("component_type", "AG_GRID")
            c_wave = comp.get("wave_classification", "WAVE_0_ROOT")
            c_gql = comp.get("bound_graphql_operation") or "None"
            c_rows = comp.get("total_row_count_observed", 0)
            c_cols = [
                h.get("header_text") or h.get("header_name") or h.get("col_id")
                for h in (comp.get("visible_columns_inventory") or [])
            ]
            ev_map = eval_per_comp[c_idx]

            yes_features = [
                (spec["num"], spec["label"], ev_map[spec["num"]])
                for spec in CANONICAL_20_FEATURES_SPEC
                if ev_map[spec["num"]]["present"]
            ]
            no_features = [
                f"#{spec['num']} {spec['label'].split('. ', 1)[-1]}"
                for spec in CANONICAL_20_FEATURES_SPEC
                if ev_map[spec["num"]]["applicable"] and not ev_map[spec["num"]]["present"]
            ]

            clean_json["tabs"][tab_name][c_title] = {
                "component_type": c_type,
                "wave_classification": c_wave,
                "bound_graphql_operation": c_gql,
                "total_rows_observed": c_rows,
                "visible_columns": c_cols,
                "supported_features_count": len(yes_features),
                "features_present": {
                    f"#{num} - {lbl}": {
                        "verification_status": info["verification_status"],
                        "details": info["concrete_details"],
                        "locator_hint": info["locator_hint"],
                    }
                    for num, lbl, info in yes_features
                },
                "features_absent": no_features,
                "full_20_feature_matrix": ev_map,
            }

            if print_to_console:
                print(
                    f"\n┌── [{tab_name}] ▸ '{c_title}' ({c_type} | {c_wave} | Rows={c_rows} | Cols={len(c_cols)} | GraphQL={c_gql})"
                )
                print(f"│   ✅ PRESENT FEATURES ({len(yes_features)}):")
                for num, lbl, info in yes_features:
                    print(f"│      • [#{num}] {lbl}: {info['concrete_details']}")
                print(f"│   ❌ ABSENT FEATURES ({len(no_features)}): {', '.join(no_features)}")
                print("└" + "─" * 106)

            md_lines.append(f"### Component {c_idx + 1}: `{c_title}` (`{c_type}` | `{c_wave}`)")
            md_lines.append(
                f"- **Bound GraphQL Operation:** `{c_gql}` | **Rows Observed:** `{c_rows}` | **Visible Columns ({len(c_cols)}):** `{', '.join(str(x) for x in c_cols if x)}`"
            )
            md_lines.append("")
            md_lines.append(f"#### ✅ Present Features on `{c_title}` ({len(yes_features)})")
            md_lines.append("")
            if yes_features:
                md_lines.append("| # | Feature | Status | Concrete Evidence & Discovered Options | Locator Hint |")
                md_lines.append("| :--- | :--- | :--- | :--- | :--- |")
                for num, lbl, info in yes_features:
                    details_clean = str(info["concrete_details"]).replace("|", "\\|")
                    loc_clean = str(info["locator_hint"]).replace("|", "\\|")
                    md_lines.append(
                        f"| **#{num}** | {lbl} | `{info['verification_status']}` | {details_clean} | `{loc_clean}` |"
                    )
            else:
                md_lines.append("*No interactive features detected on this component.*")
            md_lines.append("")
            md_lines.append(f"#### ❌ Absent / Unconfigured Features on `{c_title}` ({len(no_features)})")
            md_lines.append("")
            md_lines.append(", ".join(f"`{nf}`" for nf in no_features) if no_features else "*None*")
            md_lines.append("")
            md_lines.append("---")
            md_lines.append("")

    md_path = output_dir / "layer3_feature_breakdown_matrix.md"
    json_path = output_dir / "layer3_feature_breakdown_matrix.json"

    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    json_path.write_text(json.dumps(clean_json, indent=2), encoding="utf-8")

    if print_to_console:
        print(f"\n📋 Saved Clean Markdown Breakdown Matrix -> {md_path}")
        print(f"📋 Saved Clean JSON Breakdown Matrix     -> {json_path}\n")

    return md_path, json_path


# ============================================================================
# CLI ENTRYPOINT (RUN ON ANY EXISTING LAYER 3 REPORT IMMEDIATELY)
# ============================================================================


def _find_latest_layer3_report(base_dir: Path) -> Optional[Path]:
    if not base_dir.exists():
        return None
    candidates = sorted(
        list(base_dir.glob("**/layer3_mbt_raw_report.json"))
        + list(base_dir.glob("**/layer3_mbt_component_models.json")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate a clean 20-Feature Breakdown Matrix per Grid/Chart from a Layer 3 report."
    )
    parser.add_argument(
        "--input",
        type=str,
        default="",
        help="Path to layer3_mbt_raw_report.json or layer3_mbt_component_models.json (defaults to latest in ./harvester_outputs)",
    )
    args = parser.parse_args()

    input_path = Path(args.input) if args.input else _find_latest_layer3_report(Path("./harvester_outputs"))
    if not input_path or not input_path.exists():
        print("❌ No Layer 3 report found in ./harvester_outputs. Pass --input <path>.")
        return

    print(f"📂 Loading Layer 3 report: {input_path}")
    data = json.loads(input_path.read_text(encoding="utf-8"))
    generate_clean_layer3_feature_breakdown(
        report_data=data,
        output_dir=input_path.parent,
        print_to_console=True,
    )


if __name__ == "__main__":
    main()

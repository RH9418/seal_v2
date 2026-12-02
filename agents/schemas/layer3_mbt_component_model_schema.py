from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


KNOWN_ONTOLOGY_FEATURE_REGISTRY: Dict[str, str] = {
    "F01_CARD_COLLAPSE_EXPAND": "Card Collapse/Expand Toggle",
    "F02_CARD_FULLSCREEN_MAXIMIZE": "Card Fullscreen Maximize & Restore",
    "F03_COLUMNS_CHOOSER_SYNC": "Columns Popover Show/Hide Synchronization",
    "F04_PREFERENCES_SAVE_PERSISTENCE": "Preferences Save / Reset Persistence Across Refresh",
    "F05_CARD_EXPORT_WORKBENCH_DOWNLOAD": "Card Export / Download Trigger",
    "F06_PAGINATION_AND_PAGE_SIZE": "Pagination Controls & Page Size Selector",
    "F07_COLUMN_SORT_AND_RESIZE": "Column Header Sort & Resize Mechanics",
    "F08_COLUMN_FILTER_SINGLE_AND_DUAL_CONDITIONS": "Column Filter Menu (Single & Dual AND/OR + Between)",
    "F09_ROW_SELECTION_CHECKBOX_SINGLE_MULTI": "Row Selection Checkbox & Multi-Select Mode",
    "F10_DRILL_DOWN_HIERARCHY": "Recursive Hierarchy Drill-Down",
    "F11_DRILL_UP_BREADCRUMB": "Breadcrumb / Hierarchy Drill-Up Rollback",
    "F12_DRILL_ACROSS_ALTERNATE_HIERARCHY": "Cross-Dimension Drill-Across",
    "F13_INLINE_STATUS_DROPDOWN_RECALC": "Inline Row Status Dropdown Mutation & Recalculation",
    "F14_PARENT_CHILD_ACCORDION_SUBGRID": "Parent-Child Measure / Sub-Stream Accordion Expansion",
    "F15_CELL_EMBEDDED_INTERACTIVE_VISUAL": "Cell-Embedded Sparkline / Interactive SVG Tooltip",
    "F16_PROMO_AND_COMMENT_CELL_FLAGS": "Time-Series Promo / Comment / Alert Cell Flags",
    "F17_PLANNER_OVERRIDE_LOCK_FLAG": "Planner Override & Cell Lock Flag",
    "F18_FUTURE_DATE_INLINE_EDIT_OVERRIDE": "Future-Window Inline Cell Edit & Override Mutation",
    "F19_CHART_SERIES_LEGEND_AND_TOOLTIP": "Chart Legend Series Toggle & Hover Tooltip",
}


class MBTReachabilityStep(BaseModel):
    step_order: int = Field(..., description="1-based execution order to mount/populate the component.")
    action_type: Literal[
        "NAVIGATE_WORKSPACE_TAB",
        "WAVE0_AUTO_MOUNT",
        "SELECT_MASTER_GRID_ROW",
        "TOGGLE_MULTI_SELECT_DRIVER",
        "EXPAND_ACCORDION_DRAWER",
        "CLICK_SUB_TAB_OR_PILL",
        "POPULATE_MANDATORY_SLICER",
    ]
    source_component_title: str = Field(default="")
    target_selector_hint: str = Field(default="")
    trigger_graphql_operations: List[str] = Field(default_factory=list)
    verification_predicate: str = Field(default="")


class MBTFeatureCapabilityDescriptor(BaseModel):
    feature_id: str = Field(
        ...,
        description="Identifier for the capability (either a F01..F19 ID or a dynamically discovered ID).",
    )
    feature_name: str = Field(..., description="Human-readable capability name.")
    discovery_origin: Literal[
        "KNOWN_ONTOLOGY_PATTERN",
        "DYNAMIC_UNCLAIMED_FRONTIER_DISCOVERY",
    ] = Field(default="KNOWN_ONTOLOGY_PATTERN")
    ring_layer: Literal[
        "RING_A_CARD_SHELL",
        "RING_B_TOOLBAR_UTILITIES",
        "RING_C_HEADERS_FILTERS_PAGINATION",
        "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
        "RING_E_DYNAMIC_FRONTIER_CONTROL",
    ]
    is_supported: bool = Field(default=True)
    verification_status: Literal[
        "VERIFIED_ACTIVE",
        "DETECTED_PASSIVE_DOM",
        "DYNAMICALLY_PROBED_ACTIVE",
        "BLOCKED_OR_DISABLED",
    ] = Field(default="VERIFIED_ACTIVE")
    trigger_locator_hint: str = Field(default="")
    precondition_states: List[str] = Field(default_factory=list)
    observed_dom_transition: str = Field(default="")
    observed_graphql_operations: List[str] = Field(default_factory=list)
    ui_evidence_metrics: Dict[str, Any] = Field(default_factory=dict)
    mbt_test_generation_directives: List[str] = Field(default_factory=list)


class ColumnFilterDatatypeAudit(BaseModel):
    col_id: str
    header_name: str
    inferred_datatype: str = "TEXT_CATEGORICAL"
    filter_menu_opened: bool = False
    filter_ui_kind: str = "AG_SIMPLE_CONDITION"
    single_condition_operators: List[str] = Field(default_factory=list)
    supports_between_two_inputs: bool = False
    supports_dual_condition_and_or: bool = False
    dual_join_operators: List[str] = Field(default_factory=lambda: ["AND", "OR"])
    set_filter_values_sample: List[str] = Field(default_factory=list)
    sample_filter_probe_passed: bool = False



class DrillHierarchyAudit(BaseModel):
    drill_kind: Literal["DRILL_DOWN", "DRILL_UP", "DRILL_ACROSS"]
    source_column_or_control: str
    initial_hierarchy_level_sample: str = ""
    post_drill_hierarchy_level_sample: str = ""
    max_recursive_depth_observed: int = 0
    breadcrumb_trail_observed: List[str] = Field(default_factory=list)
    triggered_graphql_operations: List[str] = Field(default_factory=list)
    drill_restored_cleanly: bool = False


class SubStreamGridModel(BaseModel):
    parent_row_trigger_selector: str = ""
    parent_measure_label: str = ""
    child_stream_rows_discovered: List[str] = Field(default_factory=list)
    supports_nested_column_sort: bool = False
    triggered_graphql_operations: List[str] = Field(default_factory=list)


class CellFlagAuditRecord(BaseModel):
    flag_category: Literal[
        "PROMO_FLAG",
        "COMMENT_NOTE_FLAG",
        "PLANNER_OVERRIDE_LOCK_FLAG",
        "ALERT_EXCEPTION_FLAG",
        "CUSTOM_CELL_BADGE",
    ]
    column_header: str = ""
    row_identifier_sample: str = ""
    badge_dom_signature: str = ""
    hover_or_click_popover_text: str = ""
    is_interactive_modal_or_tooltip: bool = False


class MBTComponentModel(BaseModel):
    component_id: str
    workspace_tab: str
    card_title: str
    component_type: Literal["AG_GRID", "CHART_CANVAS_SVG", "HYBRID_GRID_CHART_CARD"]
    wave_classification: Literal["WAVE_0_ROOT", "WAVE_1_DEPENDENT", "WAVE_2_DEEP_DEPENDENT"] = "WAVE_0_ROOT"
    bound_graphql_operation: Optional[str] = None
    bound_graphql_response_root_key: Optional[str] = None
    component_mount_reachability_chain: List[MBTReachabilityStep] = Field(default_factory=list)
    visible_columns_inventory: List[Dict[str, Any]] = Field(default_factory=list)
    total_row_count_observed: int = 0
    has_horizontal_virtual_scroll: bool = False
    historical_vs_future_boundary_col: Optional[str] = None
    active_features: List[MBTFeatureCapabilityDescriptor] = Field(default_factory=list)
    dynamically_discovered_frontier_features: List[MBTFeatureCapabilityDescriptor] = Field(default_factory=list)
    absent_known_patterns: List[str] = Field(default_factory=list)
    column_filters_schema_audit: List[ColumnFilterDatatypeAudit] = Field(default_factory=list)
    drill_operations_audit: List[DrillHierarchyAudit] = Field(default_factory=list)
    sub_stream_accordion_model: Optional[SubStreamGridModel] = None
    time_series_cell_flags_catalog: List[CellFlagAuditRecord] = Field(default_factory=list)


class Layer3WorkbookMBTCatalogVerdict(BaseModel):
    application_url: str
    total_tabs_audited: int
    total_components_modeled: int
    total_active_capabilities_verified: int = 0
    total_dynamic_frontier_capabilities_discovered: int = 0
    component_models: List[MBTComponentModel] = Field(default_factory=list)
    executive_mbt_readiness_summary: str = ""
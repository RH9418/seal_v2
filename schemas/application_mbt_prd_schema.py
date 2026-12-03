# FILE: schemas/application_mbt_prd_schema.py
"""
SEAL v2 — Canonical Hierarchical Application MBT & PRD Schema (Stage B)
=======================================================================
Unifies Layer 1 (Topology & 1:1 GraphQL DAG), Layer 2.1 (Global Filter Sidebar,
Waterfalls, LAW_08 & OpenCV Behavioral Experiments), Layer 2.2 (Complex Filters,
Two-Phase Scope & Mathematical Grid Deltas), and Layer 3 (Multi-Tab Component
Feature Auditor v11.2) with ZERO data loss.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ScopedLocatorContract(BaseModel):
    card_scoped_css: str = ""
    playwright_hint: str = ""
    dom_path: str = ""
    primary: str = ""
    fallback_bbox: Optional[Dict[str, int]] = None
    raw_locator_bundle: Dict[str, Any] = Field(default_factory=dict)


class ReachabilityStepContract(BaseModel):
    step_index: int
    step_type: str  # TAB_SWITCH | UNFOLD_CARD | DRIVER_ROW_SELECT | DRIVER_CARD_APPLY | PROMO_FLAG_CLICK | GLOBAL_FILTER_OPEN
    target_component: str
    action_detail: str
    scoped_locator: str = ""
    raw_step_meta: Dict[str, Any] = Field(default_factory=dict)


# ==============================================================================
# LAYER 2.1: GLOBAL FILTER SIDEBAR & ACTIVE CONTEXT PILL BAR
# ==============================================================================

class GlobalFilterSubAccordionModel(BaseModel):
    sub_accordion_label: str
    parent_level1_label: str = ""  # e.g. "Hierarchy" or "Attribute"
    control_id: str = ""
    verbatim_header: str = ""
    total_options_count: int = 0
    has_select_all: bool = False
    has_search_box: bool = False
    sample_options: List[str] = Field(default_factory=list)
    level_3_controls: List[Dict[str, Any]] = Field(default_factory=list)
    scoped_locator: ScopedLocatorContract = Field(default_factory=ScopedLocatorContract)
    ancestor_reachability_chain: List[Dict[str, Any]] = Field(default_factory=list)
    screenshot: Optional[str] = None


class GlobalFilterDimensionModel(BaseModel):
    dimension_name: str
    hierarchy_levels: List[str] = Field(default_factory=list)
    attributes: List[str] = Field(default_factory=list)
    level_1_accordions: List[Dict[str, Any]] = Field(default_factory=list)
    sub_accordions: List[GlobalFilterSubAccordionModel] = Field(default_factory=list)
    supports_search: bool = True
    supports_match_list: bool = False
    supports_retain_previous_selection: bool = False
    sample_options: List[str] = Field(default_factory=list)
    scoped_locators: Dict[str, Any] = Field(default_factory=dict)


class GlobalFilterMBTModel(BaseModel):
    component_title: str = "Global Filter Sidebar & Active Context Pill Bar"
    initial_sidebar_state: Dict[str, Any] = Field(default_factory=dict)
    toggle_reachability_verified: bool = False
    drawer_toggle_locator: Dict[str, Any] = Field(default_factory=dict)
    causal_reachability_chain: List[Dict[str, Any]] = Field(default_factory=list)
    active_pills_baseline: List[Dict[str, Any]] = Field(default_factory=list)
    active_toolbar_actions_baseline: List[Dict[str, Any]] = Field(default_factory=list)
    header_preset_modals: Dict[str, Any] = Field(default_factory=dict)
    search_and_scope_controls: Dict[str, Any] = Field(default_factory=dict)
    dimensions: List[GlobalFilterDimensionModel] = Field(default_factory=list)
    supports_aggregate_values_toggle: bool = False
    aggregate_checkbox_locator: Dict[str, Any] = Field(default_factory=dict)
    reset_button_locator: Dict[str, Any] = Field(default_factory=dict)
    apply_filters_split_button_locator: Dict[str, Any] = Field(default_factory=dict)
    split_dropdown_caret_locator: Dict[str, Any] = Field(default_factory=dict)
    split_button_options: List[str] = Field(default_factory=list)
    reapply_filters_locator: Dict[str, Any] = Field(default_factory=dict)
    view_filter_summary_locator: Dict[str, Any] = Field(default_factory=dict)
    footer_controls_raw: Dict[str, Any] = Field(default_factory=dict)
    law08_unaggregated_pill_stepping: Dict[str, Any] = Field(default_factory=dict)
    frontier_novel_controls: List[Dict[str, Any]] = Field(default_factory=list)
    canonical_control_registry: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    closed_loop_behavioral_experiments: Dict[str, Any] = Field(default_factory=dict)
    agent2_supervision_verdict: Optional[Dict[str, Any]] = None
    screenshots: List[str] = Field(default_factory=list)


# ==============================================================================
# LAYER 2.2: COMPLEX FILTER CARDS, CALENDAR MODALS & GRID DELTA ORACLES
# ==============================================================================

class ComplexFilterSlicerModel(BaseModel):
    slicer_label: str
    slicer_kind: str = "DROPDOWN_SLICER"  # DROPDOWN_SLICER | CALENDAR_DATE_RANGE_TRIGGER
    selection_mode: str = "SINGLE_SELECT_OPTION"
    is_mandatory: bool = False
    disabled: bool = False
    default_value: str = ""
    currently_selected_options: List[str] = Field(default_factory=list)
    options_count: int = 0
    available_options: List[str] = Field(default_factory=list)
    supports_internal_search: bool = False
    calendar_modal_audit: Optional[Dict[str, Any]] = None
    scoped_locator: ScopedLocatorContract = Field(default_factory=ScopedLocatorContract)
    tested_option_transition: str = ""
    graphql_dimension_filters_injected: List[str] = Field(default_factory=list)
    grid_data_deltas: List[Dict[str, Any]] = Field(default_factory=list)
    derived_business_rule_and_test_oracle: str = ""
    raw_slicer_dict: Dict[str, Any] = Field(default_factory=dict)


class ComplexFilterComponentMBTModel(BaseModel):
    card_title: str
    card_tag: str = "esp-complex-filter"
    card_index: Optional[int] = None
    card_scoped_locator: str = ""
    lifecycle_stage: str = "PRE_TRIGGER_ROOT_FILTER"  # PRE_TRIGGER_ROOT_FILTER | POST_TRIGGER_DOWNSTREAM_FILTER
    mounted_in_wave: str = "WAVE_0_PRE_TRIGGER_ROOT"
    initial_expansion_state: str = "EXPANDED_ON_LOAD"
    unfold_trigger_locator: Optional[ScopedLocatorContract] = None
    reachability_chain: List[str] = Field(default_factory=list)
    structured_reachability_steps: List[ReachabilityStepContract] = Field(default_factory=list)
    commit_mechanic: str = "EXPLICIT_APPLY_BUTTON_COMMIT"
    slicers: List[ComplexFilterSlicerModel] = Field(default_factory=list)
    has_reset_button: bool = False
    reset_locator: ScopedLocatorContract = Field(default_factory=ScopedLocatorContract)
    has_deferred_apply_button: bool = False
    apply_locator: ScopedLocatorContract = Field(default_factory=ScopedLocatorContract)
    has_download_button: bool = False
    download_locator: ScopedLocatorContract = Field(default_factory=ScopedLocatorContract)
    has_preferences_control: bool = False
    direct_scope_grids: List[str] = Field(default_factory=list)
    indirect_cascaded_scope_grids: List[str] = Field(default_factory=list)
    affected_downstream_components: List[str] = Field(default_factory=list)
    multi_slicer_combination_rules: List[Dict[str, Any]] = Field(default_factory=list)
    verified_oracle_rules: List[Dict[str, Any]] = Field(default_factory=list)
    discarded_empty_probes: List[Dict[str, Any]] = Field(default_factory=list)
    layer3_toolbar_capabilities: List[Dict[str, Any]] = Field(default_factory=list)
    layer3_novel_controls: List[Dict[str, Any]] = Field(default_factory=list)
    raw_layer1_entity: Dict[str, Any] = Field(default_factory=dict)
    raw_layer2_2_card: Dict[str, Any] = Field(default_factory=dict)
    raw_layer3_card_bundle: Dict[str, Any] = Field(default_factory=dict)


# ==============================================================================
# LAYER 1 + LAYER 3: GRIDS & CHARTS
# ==============================================================================

class ColumnMBTModel(BaseModel):
    column_name: str
    col_id: str = ""
    datatype: str = "TEXT"  # TEXT | NUMERIC
    sortable: bool = False
    sort_target_uid: str = ""
    sort_semantic_key: str = ""
    sort_changes_observed: List[Any] = Field(default_factory=list)
    has_filter_funnel: bool = False
    is_deep_representative: bool = False
    filter_locator: ScopedLocatorContract = Field(default_factory=ScopedLocatorContract)
    condition_1_operators: List[str] = Field(default_factory=list)
    supports_dual_condition_and_or: bool = False
    join_radios: List[str] = Field(default_factory=list)
    condition_2_operators: List[str] = Field(default_factory=list)
    typed_val1: str = ""
    typed_val2: str = ""
    rows_baseline: Optional[int] = None
    rows_after_apply: Optional[int] = None
    rows_after_reset: Optional[int] = None
    sample_values: List[str] = Field(default_factory=list)
    raw_column_trace: Dict[str, Any] = Field(default_factory=dict)


class DrillCapabilityMBTModel(BaseModel):
    is_drillable: bool = False
    subtask_1_grid_archetype: str = ""
    archetype_reason: str = ""
    anchor_column_name: str = ""
    anchor_col_id: str = ""
    initial_row0_entity: str = ""
    anchor_cell_locator: ScopedLocatorContract = Field(default_factory=ScopedLocatorContract)
    context_menu_options: List[Dict[str, Any]] = Field(default_factory=list)
    max_drill_down_depth: int = 0
    observed_drill_down_transitions: List[Dict[str, Any]] = Field(default_factory=list)
    observed_drill_up_steps: List[Dict[str, Any]] = Field(default_factory=list)
    supports_symmetric_drill_up: bool = False
    drill_across_target_tabs: List[str] = Field(default_factory=list)
    drill_across_verifications: List[Dict[str, Any]] = Field(default_factory=list)
    raw_drill_trace: Dict[str, Any] = Field(default_factory=dict)


class PaginationCapabilityMBTModel(BaseModel):
    has_pagination: bool = False
    footer_pattern: str = ""
    page_size_dropdown_locator: ScopedLocatorContract = Field(default_factory=ScopedLocatorContract)
    page_size_options: List[str] = Field(default_factory=list)
    rows_per_page_transition: str = ""
    supports_next_page: bool = False
    supports_prev_page: bool = False
    supports_last_page: bool = False
    supports_first_page: bool = False
    footer_after_next: str = ""
    footer_after_prev: str = ""
    footer_after_last: str = ""
    footer_after_first: str = ""
    navigation_buttons: List[str] = Field(default_factory=list)
    raw_pagination_trace: Dict[str, Any] = Field(default_factory=dict)


class GridComponentMBTModel(BaseModel):
    section_id: str = ""
    card_title: str
    card_tag: str = "esp-grid-container"
    card_scoped_locator: str = ""
    section_scope_selector: str = ""
    entity_archetype: str = "MAIN_STANDARD_GRID"
    grid_archetype: str = "MASTER_DIMENSION_GRID"
    spatial_position: Dict[str, Any] = Field(default_factory=dict)
    mounted_in_wave: str = "WAVE_0_PRE_TRIGGER_ROOT"
    available_pre_trigger: bool = True
    initial_expansion_state: str = "EXPANDED_ON_LOAD"
    was_auto_expanded: bool = False
    unfold_trigger_locator: Optional[ScopedLocatorContract] = None
    reachability_chain: List[str] = Field(default_factory=list)
    structured_reachability_steps: List[ReachabilityStepContract] = Field(default_factory=list)
    upstream_driver_grids: List[str] = Field(default_factory=list)
    driver_trigger_mechanic: str = "NONE_NOT_A_DRIVER"
    driver_trigger_capabilities: Dict[str, Any] = Field(default_factory=dict)
    graphql_lineage: Dict[str, Any] = Field(default_factory=dict)
    grid_summary: Dict[str, Any] = Field(default_factory=dict)
    total_visible_rows: int = 0
    total_columns: int = 0
    all_column_names: List[str] = Field(default_factory=list)
    toolbar_capabilities: List[Dict[str, Any]] = Field(default_factory=list)
    drill_capabilities: DrillCapabilityMBTModel = Field(default_factory=DrillCapabilityMBTModel)
    row_level_capabilities: List[Dict[str, Any]] = Field(default_factory=list)
    promo_flag_capabilities: Dict[str, Any] = Field(default_factory=dict)
    columns: List[ColumnMBTModel] = Field(default_factory=list)
    pagination: PaginationCapabilityMBTModel = Field(default_factory=PaginationCapabilityMBTModel)
    novel_controls: List[Dict[str, Any]] = Field(default_factory=list)
    raw_layer1_entity: Dict[str, Any] = Field(default_factory=dict)
    raw_layer3_card_bundle: Dict[str, Any] = Field(default_factory=dict)


class ChartComponentMBTModel(BaseModel):
    section_id: str = ""
    card_title: str
    card_tag: str = "esp-chart-container"
    card_scoped_locator: str = ""
    section_scope_selector: str = ""
    spatial_position: Dict[str, Any] = Field(default_factory=dict)
    mounted_in_wave: str = "WAVE_1_POST_MASTER_TRIGGER"
    available_pre_trigger: bool = False
    initial_expansion_state: str = "EXPANDED_ON_LOAD"
    unfold_trigger_locator: Optional[ScopedLocatorContract] = None
    reachability_chain: List[str] = Field(default_factory=list)
    structured_reachability_steps: List[ReachabilityStepContract] = Field(default_factory=list)
    upstream_driver_grids: List[str] = Field(default_factory=list)
    co_moving_sibling_grid: str = "Weekly Summary"
    shared_graphql_operation: Optional[str] = None
    series_selector_dropdown_locator: Optional[ScopedLocatorContract] = None
    available_series_measures: List[str] = Field(default_factory=list)
    toolbar_capabilities: List[Dict[str, Any]] = Field(default_factory=list)
    novel_controls: List[Dict[str, Any]] = Field(default_factory=list)
    raw_layer1_entity: Dict[str, Any] = Field(default_factory=dict)
    raw_layer3_card_bundle: Dict[str, Any] = Field(default_factory=dict)


class WorkspaceTabMBTModel(BaseModel):
    tab_label: str
    tab_index_order: int
    tab_scoped_locator: str = ""
    is_passive_landing_tab: bool = False
    wave_0_root_entities: List[str] = Field(default_factory=list)
    wave_1_post_driver_entities: List[str] = Field(default_factory=list)
    wave_3_post_promo_entities: List[str] = Field(default_factory=list)
    cards_expanded_in_wave0: List[Dict[str, Any]] = Field(default_factory=list)
    grid_1to1_graphql_mapping: Dict[str, Any] = Field(default_factory=dict)
    causal_trigger_edges: List[Dict[str, Any]] = Field(default_factory=list)
    multi_parent_driver_map: Dict[str, List[str]] = Field(default_factory=dict)
    time_series_cell_flag_probes: List[Dict[str, Any]] = Field(default_factory=list)
    annotated_topology_screenshot: Optional[str] = None
    complex_filters: List[ComplexFilterComponentMBTModel] = Field(default_factory=list)
    grids: List[GridComponentMBTModel] = Field(default_factory=list)
    charts: List[ChartComponentMBTModel] = Field(default_factory=list)
    generic_cards: List[Dict[str, Any]] = Field(default_factory=list)
    layer1_tab_topology_synthesis: Optional[Dict[str, Any]] = None
    layer2_2_tab_verdict: Optional[Dict[str, Any]] = None


class HierarchicalApplicationPRDModel(BaseModel):
    application_name: str = "Zebra Workcloud Demand Analysis"
    target_url: str = ""
    workbook_id: str = ""
    ui_variant_fingerprint: str = ""
    generated_at: str = ""
    discovered_workspace_tabs: List[str] = Field(default_factory=list)
    initial_active_tab_detected: str = ""
    global_filters_model: GlobalFilterMBTModel = Field(default_factory=GlobalFilterMBTModel)
    workspace_tabs: List[WorkspaceTabMBTModel] = Field(default_factory=list)
    application_state_transition_ledger: List[Dict[str, Any]] = Field(default_factory=list)
    layer1_workbook_topology_verdict: Optional[Dict[str, Any]] = None
    layer2_2_workbook_verdict: Optional[Dict[str, Any]] = None
    verified_kb_laws_across_layers: List[str] = Field(default_factory=list)
    learned_filter_to_grid_causal_rules: List[str] = Field(default_factory=list)
    source_artifact_paths: Dict[str, str] = Field(default_factory=dict)

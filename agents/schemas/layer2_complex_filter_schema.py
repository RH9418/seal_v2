"""
SEAL v2 — agents/schemas/layer2_complex_filter_schema.py (v2.3)
================================================================================
Pydantic output contracts for the 3-Agent Layer 2 Complex Filter & Grid-Delta
Workflow:
  1. Agent 2A (`FilterCombinationPlannerAgent`):
     - `PlannedSlicerSelection`, `PlannedFilterExperiment`, `FilterExperimentPlanSuite`
  2. Agent 2B (`GridDataDeltaAnalystAgent`):
     - `GridDataDeltaVerdict`, `LiveExperimentDataAnalysisVerdict`
  3. Agent 2C (`ComplexFilterOracleSynthesizerAgent` / `Layer2ComplexFilterScopeAgent`):
     - `SlicerEffectBreakdown`, `CombinationInteractionRule`,
       `CardFilterBreakdown`, `TabComplexFilterBreakdown`,
       `Layer2ComplexFilterWorkbookVerdict`
================================================================================
"""

from __future__ import annotations

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


# ==============================================================================
# 1. AGENT 2A SCHEMAS: LIVE FILTER COMBINATION HYPOTHESIS PLANNER
# ==============================================================================

class PlannedSlicerSelection(BaseModel):
    slicer_field_label: str = Field(
        description="Exact `field_label` of the slicer inside the Complex Filter card."
    )
    target_option_to_select: str = Field(
        description="Exact option label from `option_labels` to select."
    )


class PlannedFilterExperiment(BaseModel):
    experiment_id: str = Field(
        description="Unique ID for this experiment, e.g., 'EXP_A1_ALERTS' or 'EXP_B1_TIME_AND_EVENT'."
    )
    experiment_kind: Literal["SINGLE_SLICER_SWEEP", "MULTI_SLICER_COMBINATION"] = Field(
        description="Whether this tests a single slicer change or a multi-slicer combination."
    )
    selections: List[PlannedSlicerSelection] = Field(
        description="1 selection for SINGLE_SLICER_SWEEP, or >= 2 selections for MULTI_SLICER_COMBINATION."
    )
    hypothesis_to_test: str = Field(
        description="Specific domain/mathematical hypothesis this filter selection tests on the directly impacted grids."
    )


class FilterExperimentPlanSuite(BaseModel):
    card_title: str
    planned_experiments: List[PlannedFilterExperiment]


# ==============================================================================
# 2. AGENT 2B SCHEMAS: LIVE BEFORE/AFTER GRID DATA-DELTA ANALYST
# ==============================================================================

class GridDataDeltaVerdict(BaseModel):
    grid_title: str = Field(
        description="Name of the directly impacted grid (or downloaded Export file)."
    )
    impact_scope: Literal[
        "DIRECT_IMPACT_SCOPE",
        "INDIRECT_CASCADED_SCOPE",
        "UNIMPACTED_BY_THIS_FILTER",
    ]
    bound_graphql_operation: Optional[str] = Field(
        default=None,
        description="1:1 GraphQL operation that fired for this grid.",
    )
    column_count_and_header_delta: str = Field(
        description="Exact before->after column counts, date-header counts (LAW_06 H+1+F), and added/removed columns."
    )
    row_count_and_pagination_delta: str = Field(
        description="Exact before->after visible row counts, pagination totals, and GraphQL pageInfo.totalRows."
    )
    cell_value_and_domain_math_invariants_proven: str = Field(
        description="Concrete mathematical & business rules proven from the cell values (e.g., min/max/sum, negative vs. positive bias, promo flags)."
    )


class LiveExperimentDataAnalysisVerdict(BaseModel):
    experiment_id: str
    selections_summary: str
    graphql_dimension_filters_injected: List[str]
    grid_deltas: List[GridDataDeltaVerdict]
    concrete_business_rule_proven: str = Field(
        description="Concise, concrete business rule and test assertion proven by this experiment on its direct scope grids."
    )


# ==============================================================================
# 3. AGENT 2C SCHEMAS: PER-CARD / PER-SLICER / PER-COMBINATION ORACLE CATALOG
# ==============================================================================

class SlicerEffectBreakdown(BaseModel):
    slicer_field_label: str
    slicer_kind: str
    selection_mode: str
    has_internal_search: bool
    total_options_count: int
    sample_options: List[str]
    baseline_default_value: str
    tested_option_transition: str
    graphql_dimension_filters_injected: List[str]
    grid_data_deltas: List[GridDataDeltaVerdict]
    derived_business_rule_and_test_oracle: str


class CombinationInteractionRule(BaseModel):
    experiment_id: str
    combined_selections: str
    graphql_compound_filters_verified: List[str]
    grid_data_deltas: List[GridDataDeltaVerdict]
    interaction_business_rule_proven: str


class CardFilterBreakdown(BaseModel):
    card_title: str
    lifecycle_stage: Literal["PRE_TRIGGER_ROOT_FILTER", "POST_TRIGGER_DOWNSTREAM_FILTER"]
    commit_mechanic: Literal[
        "AUTO_APPLY_ON_SELECTION",
        "EXPLICIT_APPLY_BUTTON_COMMIT",
        "EXPORT_DOWNLOAD_COMMIT",
    ]
    has_reset_button: bool
    has_preferences: bool
    direct_scope_grids: List[str] = Field(
        description="Grids whose bound 1:1 GraphQL query fires immediately upon committing this filter card."
    )
    indirect_cascaded_scope_grids: List[str] = Field(
        description="Downstream grids that depend on a direct_scope_grid via the Layer 1 Causal DAG and require re-selecting an upstream row."
    )
    slicer_breakdowns: List[SlicerEffectBreakdown]
    multi_slicer_combination_rules: List[CombinationInteractionRule]


class TabComplexFilterBreakdown(BaseModel):
    tab_label: str
    exploration_mode: str
    filter_cards: List[CardFilterBreakdown]


class Layer2ComplexFilterWorkbookVerdict(BaseModel):
    tabs_breakdown: List[TabComplexFilterBreakdown]
    verified_kb_laws: List[str]
    learned_filter_to_grid_causal_rules: List[str]

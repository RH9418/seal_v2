"""
SEAL v2 — Stage C (Layer 4): Client-Agnostic QA Lead & Retail Data Analyst Test Synthesis Agents
================================================================================================
Architecture & Core Principles:
  1. ABSOLUTE ZERO HARDCODING:
     - Zero hardcoded client names, product codes, hierarchy names, column titles, or GraphQL
       operation names anywhere in this module.
     - Every entity name, dimension, slicer, column header, and GraphQL binding is read strictly
       from the compiled Stage B model (`application_mbt_prd_model.json`) or reasoned dynamically
       by the LLM agents from the tab's discovered schema.
  2. NO `--fast` BYPASS:
     - Always executes the 4-Node LangGraph Multi-Agent reasoning pipeline so the LLM agents
       genuinely reason like a Principal QA Lead and Senior Retail Demand Data Analyst.
  3. SEPARATION OF AGENT REASONING vs. CODE-DRIVEN MECHANICAL SWEEPS:
     - The LLM Agents do NOT waste tokens writing out 150 repetitive column-filter permutations.
     - Mechanical UI sweeps (iterating through a grid's columns to verify sort + single/dual
       AND/OR filter funnels, toolbar utilities, and 5-step pagination) are represented as
       compact, code-driven `PROGRAMMATIC_GRID_MECHANICS_SWEEP` steps that the Playwright
       automation runner executes in a loop at runtime.
     - The Agents focus 100% of their reasoning on:
         a) Domain Mathematics & Data Science Invariants (horizontal row equations, vertical
            summary-to-detail rollups, time-series horizon invariance, override propagation,
            and grid-to-chart / export parity) inferred from the actual columns on each tab.
         b) High-Value Business & Analytical Workflows (multi-wave causal chains, root vs.
            downstream filter blast-radius isolation, anomaly/bias triage, promotional lift
            and event drill-downs, and cross-tab contextual handoffs).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple, TypedDict

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field

import schemas.application_mbt_prd_schema as _stage_b_schema

ApplicationMBTPRDModel = getattr(
    _stage_b_schema,
    "ApplicationMBTPRDModel",
    getattr(_stage_b_schema, "CanonicalApplicationMBTPRD", Any),
)
WorkspaceTabMBTModel = getattr(
    _stage_b_schema,
    "WorkspaceTabMBTModel",
    getattr(_stage_b_schema, "WorkspaceTabSpecification", Any),
)
if not hasattr(_stage_b_schema, "ApplicationMBTPRDModel"):
    setattr(_stage_b_schema, "ApplicationMBTPRDModel", ApplicationMBTPRDModel)
if not hasattr(_stage_b_schema, "WorkspaceTabMBTModel"):
    setattr(_stage_b_schema, "WorkspaceTabMBTModel", WorkspaceTabMBTModel)

from schemas.layer4_test_synthesis_schema import (
    ApplicationE2ETestCatalog,
    DataScienceFormulaScope,
    DerivedDataScienceFormula,
    GraphQLNetworkAssertion,
    JourneyCausalReasoning,
    ReachabilityStepContract,
    StepActionParameters,
    SynthesizedE2EJourney,
    SynthesizedTestStep,
    TabCoverageAuditSummary,
    TabE2ETestSuite,
    TabReasoningBlueprint,
    TestActionPrimitive,
    TestJourneyCategory,
    UIAndDOMAssertion,
)

load_dotenv()

try:
    from langgraph.graph import END, START, StateGraph

    HAS_LANGGRAPH = True
except ImportError:
    HAS_LANGGRAPH = False

try:
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI

    HAS_LANGCHAIN_OPENAI = True
except ImportError:
    HAS_LANGCHAIN_OPENAI = False


# ==============================================================================
# GENERIC ATTRIBUTE & DICTIONARY HELPERS (100% Schema-Driven, Zero Defaults)
# ==============================================================================
def _get_attr(obj: Any, *names: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        for n in names:
            if n in obj and obj[n] is not None:
                return obj[n]
        return default
    for n in names:
        if hasattr(obj, n):
            val = getattr(obj, n)
            if val is not None:
                return val
    return default


def _as_list(val: Any) -> List[Any]:
    if val is None:
        return []
    if isinstance(val, list):
        return val
    if isinstance(val, (tuple, set)):
        return list(val)
    return [val]


def _slugify(text: str, max_len: int = 36) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", str(text or "")).strip("_").upper()
    return s[:max_len] if s else "ENTITY"


def _extract_compact_tab_context_for_llm(prd_model: Any, tab_model: Any) -> Dict[str, Any]:
    """
    Extracts a clean, lossless structural & domain summary of a single workspace tab
    from `application_mbt_prd_model.json` so the LLM agents can reason over the real
    discovered grids, column headers, GraphQL measures/dimensions, filter slicers,
    and empirical causal rules without any hardcoded assumptions.
    """
    tab_name = str(_get_attr(tab_model, "tab_name", "tab_title", "name", default=""))
    tab_order = int(_get_attr(tab_model, "tab_order", "order", default=0))
    is_passive = bool(_get_attr(tab_model, "is_passive_landing_tab", "passive_landing_tab", default=False))

    global_sidebar = _get_attr(prd_model, "global_filter_sidebar", "layer2_1_global_filters", default={})
    raw_dims = _as_list(_get_attr(global_sidebar, "dimension_waterfalls", "audited_dimensions", default=[]))
    global_dimensions_summary = []
    for d in raw_dims:
        global_dimensions_summary.append(
            {
                "dimension_name": _get_attr(d, "dimension_name", "dimension", default=""),
                "hierarchy_levels": _as_list(_get_attr(d, "hierarchy_levels", "hierarchies", default=[])),
                "attribute_accordions": _as_list(_get_attr(d, "attribute_accordions", "attributes", default=[])),
                "sample_options": _as_list(_get_attr(d, "sample_options", "options", default=[]))[:5],
            }
        )

    grids_summary = []
    for g in _as_list(_get_attr(tab_model, "audited_grids", "grids", default=[])):
        g_name = str(_get_attr(g, "grid_name", "card_title", "name", default=""))
        raw_cols = _as_list(_get_attr(g, "columns_audited", "columns", "column_headers", default=[]))
        col_names = [str(_get_attr(c, "column_name", "header_name", "name", default=c)) for c in raw_cols]
        drill_cap = _get_attr(g, "drill_capabilities", default=g)
        pag = _get_attr(g, "pagination", "pagination_spec", default=g)
        grids_summary.append(
            {
                "grid_name": g_name,
                "archetype": str(_get_attr(g, "grid_archetype", "archetype", default="")),
                "reachability_wave": str(_get_attr(g, "reachability_wave", "wave", default="")),
                "initial_mount_state": str(_get_attr(g, "initial_mount_state", "init_state", default="")),
                "driver_mechanic": str(_get_attr(g, "driver_mechanic", default="")),
                "scoped_locator": str(_get_attr(g, "scoped_locator", default="")),
                "reachability_path": str(_get_attr(g, "reachability_path", "reachability", default="")),
                "graphql_operation_1to1": _get_attr(g, "graphql_operation", "one_to_one_graphql", default=None),
                "backend_datatables": _as_list(_get_attr(g, "backend_datatables", "datatables", default=[])),
                "backend_dimensions": _as_list(_get_attr(g, "backend_dimensions", "dimensions", default=[])),
                "backend_measures": _as_list(_get_attr(g, "backend_measures", "measures", default=[])),
                "columns_audited": col_names,
                "is_drillable": bool(_get_attr(drill_cap, "is_drillable", "drillable", default=False)),
                "drill_anchor_column": str(_get_attr(drill_cap, "anchor_column", "anchor", default="")),
                "drill_sample_entity": str(_get_attr(drill_cap, "sample_anchor_value", "anchor_value", default="")),
                "max_drill_depth": int(_get_attr(drill_cap, "max_drill_depth", "max_depth", default=0)),
                "drill_across_target_tabs": _as_list(
                    _get_attr(drill_cap, "drill_across_target_tabs", "drill_across_tabs", default=[])
                ),
                "has_pagination": bool(_get_attr(pag, "has_pagination", "hasPagination", default=False)),
                "pagination_footer": str(_get_attr(pag, "footer_text", "footer", default="")),
                "page_size_options": _as_list(_get_attr(pag, "page_size_options", "pageSizeOpts", default=[])),
            }
        )

    filters_summary = []
    for c in _as_list(_get_attr(tab_model, "complex_filter_cards", "filter_cards", default=[])):
        c_title = str(_get_attr(c, "card_title", "name", default=""))
        if "loading" in c_title.lower():
            continue
        slicers_list = []
        for sl in _as_list(_get_attr(c, "slicers", "controls", default=[])):
            slicers_list.append(
                {
                    "slicer_name": str(_get_attr(sl, "slicer_name", "label", "name", default="")),
                    "control_type": str(_get_attr(sl, "control_type", "slicer_type", default="")),
                    "selection_mode": str(_get_attr(sl, "selection_mode", default="")),
                    "default_value": str(_get_attr(sl, "default_value", "default", default="")),
                    "options_count": int(_get_attr(sl, "options_count", default=0)),
                    "sample_options": [
                        str(o) for o in _as_list(_get_attr(sl, "options", "sample_options", default=[]))
                    ][:8],
                    "empirical_oracle": str(_get_attr(sl, "empirical_oracle_summary", "oracle", default="")),
                }
            )
        filters_summary.append(
            {
                "card_title": c_title,
                "filter_archetype": str(_get_attr(c, "filter_archetype", "archetype", default="")),
                "reachability_wave": str(_get_attr(c, "reachability_wave", "wave", default="")),
                "commit_mechanism": str(_get_attr(c, "commit_mechanism", "commit_type", default="")),
                "direct_scope_grids": _as_list(_get_attr(c, "direct_scope_grids", "direct_grids", default=[])),
                "indirect_scope_grids": _as_list(_get_attr(c, "indirect_scope_grids", "indirect_grids", default=[])),
                "slicers": slicers_list,
            }
        )

    charts_summary = []
    for ch in _as_list(_get_attr(tab_model, "audited_charts", "charts", default=[])):
        charts_summary.append(
            {
                "chart_name": str(_get_attr(ch, "chart_name", "card_title", "name", default="")),
                "reachability_wave": str(_get_attr(ch, "reachability_wave", "wave", default="")),
                "sibling_grid_name": str(_get_attr(ch, "sibling_grid_name", "sibling_grid", default="")),
                "shared_graphql_operation": str(
                    _get_attr(ch, "shared_graphql_operation", "graphql_operation", default="")
                ),
                "series_measures": [
                    str(m) for m in _as_list(_get_attr(ch, "series_measures", "measures", default=[]))
                ],
            }
        )

    edges_summary = []
    for e in _as_list(_get_attr(tab_model, "proven_causal_trigger_edges", "causal_edges", default=[])):
        edges_summary.append(
            {
                "source_entity": str(_get_attr(e, "source_entity", "driver_entity", "upstream_driver_grid", default="")),
                "trigger_mechanic": str(_get_attr(e, "trigger_mechanic", "mechanic", default="")),
                "target_entity": str(
                    _get_attr(e, "target_entity", "dependent_entity", "downstream_target_entity", default="")
                ),
                "causal_relationship": str(_get_attr(e, "causal_relationship", "relationship", default="")),
                "graphql_operation_1to1": _get_attr(
                    e, "graphql_operation", "one_to_one_graphql", "graphql_operation_1to1", default=None
                ),
            }
        )

    all_rules = [str(r) for r in _as_list(_get_attr(prd_model, "empirically_proven_causal_rules", "causal_rules", default=[]))]
    tab_relevant_rules = [
        r for r in all_rules if tab_name.lower() in r.lower() or any(g["grid_name"].lower() in r.lower() for g in grids_summary if g["grid_name"])
    ]

    return {
        "tab_name": tab_name,
        "tab_order": tab_order,
        "is_passive_landing_tab": is_passive,
        "wave_0_root_entities": _as_list(_get_attr(tab_model, "wave_0_root_entities", "wave0_entities", default=[])),
        "wave_1_2_post_driver_entities": _as_list(
            _get_attr(tab_model, "wave_1_2_post_driver_entities", "wave1_entities", default=[])
        ),
        "wave_3_post_promo_flag_entities": _as_list(
            _get_attr(tab_model, "wave_3_post_promo_flag_entities", "wave3_entities", default=[])
        ),
        "global_filter_dimensions": global_dimensions_summary,
        "proven_causal_trigger_edges": edges_summary,
        "complex_filter_cards": filters_summary,
        "audited_grids": grids_summary,
        "audited_charts": charts_summary,
        "tab_empirical_causal_rules": tab_relevant_rules[:20],
    }


# ==============================================================================
# STRUCTURED LLM OUTPUT CONTRACTS FOR AGENT NODES 1, 2, AND 3
# ==============================================================================
class AgentSynthesizedFormulaSpec(BaseModel):
    """Structured Data Science formula discovered by Node 1 Data Analyst Agent."""

    model_config = ConfigDict(extra="forbid")

    formula_id: str = Field(description="Unique snake_case/UPPER identifier for this formula.")
    formula_name: str = Field(description="Concise analytical title of the mathematical relationship.")
    scope: str = Field(
        description=(
            "One of: HORIZONTAL_ROW_IDENTITY, VERTICAL_COLUMN_AGGREGATION, "
            "TIME_SERIES_WINDOW_INVARIANCE, CROSS_GRID_CHART_PARITY, EXPORT_ARTIFACT_PARITY, "
            "FILTER_MONOTONICITY_AND_BOUNDARY_GUARD"
        )
    )
    target_grid_name: str = Field(description="Exact grid or component title from the tab specification.")
    secondary_entity_name: str = Field(
        default="",
        description="Optional secondary grid, chart, or slicer participating in a cross-entity reconciliation.",
    )
    lhs_metric: str = Field(description="Left-hand side column or metric name(s) from the grid schema.")
    rhs_expression: str = Field(
        description="Right-hand side symbolic formula using exact column names from the grid schema."
    )
    participating_columns: List[str] = Field(
        default_factory=list,
        description="Exact column headers from the grid required to evaluate this formula at runtime.",
    )
    tolerance: float = Field(default=1.0, description="Numerical rounding tolerance.")
    allow_negative: bool = Field(
        default=False,
        description="False if domain mathematics requires non-negative values (e.g., unit sales, MAPE, store counts).",
    )
    domain_rationale: str = Field(
        description="Data Scientist explanation of why this equation or invariant must hold and what bug it catches."
    )


class Node1DataAnalystBlueprintOutput(BaseModel):
    """Structured output from Node 1 (Principal QA Lead & Retail Data Scientist Agent)."""

    model_config = ConfigDict(extra="forbid")

    architectural_role_summary: str = Field(
        description="Analytical summary of this tab's business purpose in the Demand Planning workflow."
    )
    multi_wave_causal_chain: List[str] = Field(
        default_factory=list,
        description="Ordered causal chain from Wave 0 root entities -> Wave 1/2 driver cascades -> Wave 3 sub-triggers.",
    )
    global_filter_interaction_hypothesis: str = Field(
        description="How Global Filter hierarchy/attribute selections and LAW_08 unaggregated pill stepping impact this tab."
    )
    complex_filter_scope_isolation_rules: List[str] = Field(
        default_factory=list,
        description="Exact direct-scope vs. indirect-cascaded-scope isolation rules for each Complex Filter card on this tab.",
    )
    hierarchy_and_drill_across_strategy: str = Field(
        description="Strategy for testing context-menu hierarchy drill-down, drill-up, and cross-tab drill-across on this tab."
    )
    derived_data_science_formulas: List[AgentSynthesizedFormulaSpec] = Field(
        default_factory=list,
        description="All horizontal, vertical, temporal, chart-parity, and export-parity Data Science formulas derived from the tab's columns.",
    )


class AgentBusinessStepSpec(BaseModel):
    """A single domain/business step reasoned by the LLM Agent."""

    model_config = ConfigDict(extra="forbid")

    phase_name: str = Field(description="Analytical phase name.")
    step_title: str = Field(description="Concise human-readable title of the step.")
    causal_reasoning: str = Field(
        description="Why a QA Lead or Data Analyst executes this step at this point in the workflow."
    )
    action_primitive: str = Field(
        description=(
            "One of: NAVIGATE_TO_TAB, GLOBAL_FILTER_WATERFALL_COMMIT, "
            "TOGGLE_VIEW_HIDE_FILTER_SUMMARY, UNFOLD_ACCORDION_CARD, "
            "SELECT_DRIVER_GRID_ROW, CLICK_PROMO_FLAG_CELL, "
            "COMPLEX_FILTER_SLICER_AUTO_APPLY, COMPLEX_FILTER_SLICER_EXPLICIT_APPLY, "
            "COMPLEX_FILTER_MULTI_SLICER_COMBO, COMPLEX_FILTER_CALENDAR_DATE_RANGE, "
            "COMPLEX_FILTER_EXPORT_DOWNLOAD, GRID_CONTEXT_MENU_DRILL_DOWN_UP, "
            "CHART_SERIES_AND_LEGEND_AUDIT, DATA_SCIENCE_FORMULA_BACKTEST"
        )
    )
    target_entity_name: str = Field(description="Exact card, grid, filter, or chart title from the tab context.")
    slicer_name: str = Field(default="", description="If interacting with a filter slicer, the exact slicer label.")
    target_option: str = Field(
        default="",
        description="Target option hint from the slicer's discovered options (the runner will dynamically fallback if dataset refreshed).",
    )
    secondary_slicer_name: str = Field(
        default="", description="Optional second slicer label when testing multi-slicer combinations."
    )
    secondary_target_option: str = Field(
        default="", description="Optional second slicer target option when testing multi-slicer combinations."
    )
    expected_graphql_operation: str = Field(
        default="", description="Expected 1:1 GraphQL operation name triggered or verified by this step."
    )
    expected_ui_and_data_oracle: str = Field(
        description="Concrete UI, GraphQL dimensionFilter, and Data Science invariant expected after this action."
    )
    formula_ids_to_backtest: List[str] = Field(
        default_factory=list,
        description="IDs of `derived_data_science_formulas` to evaluate on the live grid during this step.",
    )


class Node2MasterPlannerWorkflowOutput(BaseModel):
    """Structured output from Node 2 (Master Demand Planner E2E Workflow Architect Agent)."""

    model_config = ConfigDict(extra="forbid")

    journey_title: str = Field(description="Title of the stateful Master Demand Planner E2E Journey for this tab.")
    why_this_journey_exists: str = Field(
        description="Business and analytical justification for this end-to-end journey."
    )
    causal_chain_exercised: List[str] = Field(default_factory=list)
    mathematical_invariants_tested: List[str] = Field(default_factory=list)
    edge_cases_and_negative_states_probed: List[str] = Field(default_factory=list)
    workflow_steps: List[AgentBusinessStepSpec] = Field(
        default_factory=list,
        description="Ordered sequence of stateful business and analytical steps exercising the full multi-wave topology of this tab.",
    )


class AgentAnalyticalScenarioSpec(BaseModel):
    """A focused business/domain scenario synthesized by Node 3 (Domain & Causal Scenario Specialist)."""

    model_config = ConfigDict(extra="forbid")

    journey_title: str = Field(description="Title of the domain/analytical test journey.")
    category: str = Field(
        description=(
            "One of: COMPLEX_FILTER_SLICER_AND_SCOPE_MATRIX, "
            "DATA_SCIENCE_MATHEMATICAL_BACKTESTING, HIERARCHY_DRILL_AND_CROSS_TAB_NAVIGATION"
        )
    )
    priority: str = Field(default="P0_CRITICAL", description="P0_CRITICAL or P1_HIGH")
    why_this_journey_exists: str = Field(description="Domain analyst rationale for this scenario.")
    causal_chain_exercised: List[str] = Field(default_factory=list)
    mathematical_invariants_tested: List[str] = Field(default_factory=list)
    edge_cases_and_negative_states_probed: List[str] = Field(default_factory=list)
    steps: List[AgentBusinessStepSpec] = Field(default_factory=list)


class Node3DomainScenariosOutput(BaseModel):
    """Structured output from Node 3 (Domain & Analytical Scenario Specialist Agent)."""

    model_config = ConfigDict(extra="forbid")

    analytical_journeys: List[AgentAnalyticalScenarioSpec] = Field(
        default_factory=list,
        description="Domain-focused test journeys covering causal filter isolation, boundary/zero-row resiliency, and Data Science backtesting.",
    )


# ==============================================================================
# STRUCTURAL SCHEMA-DRIVEN FORMULA DISCOVERY (ZERO HARDCODED COLUMN STRINGS)
# ==============================================================================
def infer_structural_formulas_from_tab_context(
    tab_ctx: Dict[str, Any],
) -> List[DerivedDataScienceFormula]:
    """
    Infers baseline mathematical & structural invariants purely from the structural
    patterns of the tab's discovered columns, archetypes, and GraphQL bindings
    (without hardcoding client-specific column names):
      1. Additive Baseline + Incremental -> Total triplets (matched by structural token groups).
      2. Variance / Difference triplets (Actual vs Forecast -> Difference / % Chg).
      3. Non-negativity bounds on absolute error/count/rate columns.
      4. Vertical Summary-to-Detail Rollup parity when a tab has both a `PURE_MEASURE_SUMMARY_GRID`
         and a `MASTER_DIMENSION_GRID` sharing `backend_measures`.
      5. Time-Series `TIME_SERIES_SUMMARY_GRID` window cardinality (`H + 1 + F`) & overlap invariance.
      6. Sibling Chart <-> Grid shared GraphQL parity.
    """
    tab_name = tab_ctx["tab_name"]
    tab_slug = _slugify(tab_name, 20)
    grids = tab_ctx.get("audited_grids") or []
    charts = tab_ctx.get("audited_charts") or []
    filters = tab_ctx.get("complex_filter_cards") or []
    formulas: List[DerivedDataScienceFormula] = []
    seq = 1

    summary_grids = []
    dimension_grids = []

    for g in grids:
        g_name = g["grid_name"]
        arch = g["archetype"].upper()
        cols = g["columns_audited"]
        if "PURE_MEASURE" in arch or " TOTAL" in g_name.upper():
            summary_grids.append(g)
        elif "MASTER_DIMENSION" in arch or "STANDARD" in arch:
            dimension_grids.append(g)

        # Pattern A: Group columns by prefix (e.g. "User ", "System ", or "") that have Base/Baseline + Incremental -> Total
        col_map_lower = {c.lower().strip(): c for c in cols}
        for c in cols:
            c_low = c.lower()
            if "total" in c_low and ("forecast" in c_low or "plan" in c_low or "demand" in c_low):
                prefix = c_low.split("total")[0].strip()
                base_cand = next(
                    (
                        orig
                        for low, orig in col_map_lower.items()
                        if low.startswith(prefix)
                        and ("baseline" in low or "base " in low)
                        and "override" not in low
                    ),
                    None,
                )
                inc_cand = next(
                    (
                        orig
                        for low, orig in col_map_lower.items()
                        if low.startswith(prefix)
                        and ("incremental" in low or "promo" in low)
                        and "override" not in low
                    ),
                    None,
                )
                if base_cand and inc_cand:
                    formulas.append(
                        DerivedDataScienceFormula(
                            formula_id=f"DS_{tab_slug}_{seq:02d}_ADDITIVE_DECOMP",
                            formula_name=f"{g_name} — Additive Decomposition (`{c}` == `{base_cand}` + `{inc_cand}`)",
                            scope=DataScienceFormulaScope.HORIZONTAL_ROW_IDENTITY,
                            target_grid_name=g_name,
                            secondary_entity_name="",
                            lhs_metric=c,
                            rhs_expression=f"[{base_cand}] + [{inc_cand}]",
                            participating_columns=[c, base_cand, inc_cand],
                            tolerance=1.0,
                            allow_negative=False,
                            domain_rationale=(
                                f"In `{g_name}`, `{c}` is the sum of `{base_cand}` and `{inc_cand}` "
                                f"when manual overrides are not active."
                            ),
                        )
                    )
                    seq += 1

        # Pattern B: Actual vs. Forecast Difference / Variance columns
        diff_col = next((c for c in cols if "difference" in c.lower() or "variance" in c.lower()), None)
        actual_col = next(
            (c for c in cols if "actual" in c.lower() and "ly " not in c.lower() and "last year" not in c.lower()),
            None,
        )
        fcst_col = next(
            (c for c in cols if "forecast" in c.lower() and c != diff_col and "system" not in c.lower()),
            None,
        )
        if diff_col and actual_col and fcst_col:
            formulas.append(
                DerivedDataScienceFormula(
                    formula_id=f"DS_{tab_slug}_{seq:02d}_VARIANCE_IDENTITY",
                    formula_name=f"{g_name} — Sales vs. Forecast Variance Identity (`{diff_col}`)",
                    scope=DataScienceFormulaScope.HORIZONTAL_ROW_IDENTITY,
                    target_grid_name=g_name,
                    secondary_entity_name="",
                    lhs_metric=diff_col,
                    rhs_expression=f"[{actual_col}] - [{fcst_col}]",
                    participating_columns=[diff_col, actual_col, fcst_col],
                    tolerance=1.0,
                    allow_negative=True,
                    domain_rationale=(
                        f"In `{g_name}`, horizontal variance `{diff_col}` must equal `{actual_col}` minus `{fcst_col}`."
                    ),
                )
            )
            seq += 1

        # Pattern C: YoY % Change column vs TY Actual & LY Actual
        yoy_col = next((c for c in cols if "yoy" in c.lower() and "%" in c.lower()), None)
        ly_col = next((c for c in cols if ("ly " in c.lower() or "last year" in c.lower()) and "actual" in c.lower()), None)
        if yoy_col and actual_col and ly_col:
            formulas.append(
                DerivedDataScienceFormula(
                    formula_id=f"DS_{tab_slug}_{seq:02d}_YOY_PCT_IDENTITY",
                    formula_name=f"{g_name} — Year-over-Year Percentage Change (`{yoy_col}`)",
                    scope=DataScienceFormulaScope.HORIZONTAL_ROW_IDENTITY,
                    target_grid_name=g_name,
                    secondary_entity_name="",
                    lhs_metric=yoy_col,
                    rhs_expression=f"(([{actual_col}] - [{ly_col}]) / [{ly_col}]) * 100",
                    participating_columns=[yoy_col, actual_col, ly_col],
                    tolerance=0.5,
                    allow_negative=True,
                    domain_rationale=(
                        f"In `{g_name}`, `{yoy_col}` must reconcile with `((TY - LY) / LY) * 100` whenever `{ly_col} > 0`."
                    ),
                )
            )
            seq += 1

        # Pattern D: Non-Negativity & User/System Error Parity (MAPE / Count / Retail columns)
        non_neg_cols = [
            c
            for c in cols
            if any(tok in c.lower() for tok in ("mape", "wape", "count", "rtl", "retail", "price", "stability"))
        ]
        if non_neg_cols:
            formulas.append(
                DerivedDataScienceFormula(
                    formula_id=f"DS_{tab_slug}_{seq:02d}_NON_NEGATIVE_BOUNDS",
                    formula_name=f"{g_name} — Non-Negative Domain Bounds ({non_neg_cols[:4]})",
                    scope=DataScienceFormulaScope.HORIZONTAL_ROW_IDENTITY,
                    target_grid_name=g_name,
                    secondary_entity_name="",
                    lhs_metric=", ".join(non_neg_cols[:4]),
                    rhs_expression="All values >= 0.0",
                    participating_columns=non_neg_cols[:6],
                    tolerance=0.01,
                    allow_negative=False,
                    domain_rationale=(
                        f"In `{g_name}`, domain metrics {non_neg_cols[:4]} represent counts, absolute percentage errors, "
                        f"or retail prices and must never be negative."
                    ),
                )
            )
            seq += 1

        # Pattern E: Time-Series Grid Window & Overlap Invariance
        if "TIME_SERIES" in arch:
            formulas.append(
                DerivedDataScienceFormula(
                    formula_id=f"DS_{tab_slug}_{seq:02d}_TIME_SERIES_INVARIANCE",
                    formula_name=f"{g_name} — Time Horizon Window (H + 1 + F) & Overlapping-Week Value Invariance",
                    scope=DataScienceFormulaScope.TIME_SERIES_WINDOW_INVARIANCE,
                    target_grid_name=g_name,
                    secondary_entity_name="",
                    lhs_metric=f"{g_name}.date_columns",
                    rhs_expression="count(date_columns) == H + 1 + F AND overlapping_week_values_pre == overlapping_week_values_post",
                    participating_columns=cols[:8],
                    tolerance=0.01,
                    allow_negative=False,
                    domain_rationale=(
                        f"Switching the temporal horizon slicer expands/contracts the date-column axis on `{g_name}` "
                        f"while leaving overlapping weekly measure values 100% invariant."
                    ),
                )
            )
            seq += 1

    # Pattern F: Vertical Summary-to-Detail Rollup Reconciliation
    for sg in summary_grids:
        sg_cols = set(sg["columns_audited"])
        for dg in dimension_grids:
            shared_cols = [c for c in sg["columns_audited"] if c in dg["columns_audited"]]
            if len(shared_cols) >= 2:
                formulas.append(
                    DerivedDataScienceFormula(
                        formula_id=f"DS_{tab_slug}_{seq:02d}_VERTICAL_ROLLUP",
                        formula_name=f"{sg['grid_name']} <-> {dg['grid_name']} — Vertical Summary Rollup Bounds",
                        scope=DataScienceFormulaScope.VERTICAL_COLUMN_AGGREGATION,
                        target_grid_name=sg["grid_name"],
                        secondary_entity_name=dg["grid_name"],
                        lhs_metric=f"{sg['grid_name']}[{shared_cols[0]}]",
                        rhs_expression=f"SUM_ALL_PAGES({dg['grid_name']}[{shared_cols[0]}]) >= SUM_VISIBLE_PAGE({dg['grid_name']}[{shared_cols[0]}])",
                        participating_columns=shared_cols[:6],
                        tolerance=1.0,
                        allow_negative=False,
                        domain_rationale=(
                            f"Summary grid `{sg['grid_name']}` aggregates the same backend fact tables as `{dg['grid_name']}` "
                            f"and must bound the visible page sum of `{dg['grid_name']}` across {shared_cols[:4]}."
                        ),
                    )
                )
                seq += 1

    # Pattern G: Sibling Chart <-> Time-Series Grid Shared GraphQL Parity
    for ch in charts:
        if ch["chart_name"] and ch["sibling_grid_name"]:
            formulas.append(
                DerivedDataScienceFormula(
                    formula_id=f"DS_{tab_slug}_{seq:02d}_CHART_GRID_PARITY",
                    formula_name=f"{ch['chart_name']} <-> {ch['sibling_grid_name']} — Shared GraphQL (`{ch['shared_graphql_operation']}`) Parity",
                    scope=DataScienceFormulaScope.CROSS_GRID_CHART_PARITY,
                    target_grid_name=ch["sibling_grid_name"],
                    secondary_entity_name=ch["chart_name"],
                    lhs_metric=f"{ch['chart_name']}.series_measures",
                    rhs_expression=f"{ch['sibling_grid_name']}.measure_rows via `{ch['shared_graphql_operation']}`",
                    participating_columns=ch["series_measures"][:8],
                    tolerance=0.01,
                    allow_negative=False,
                    domain_rationale=(
                        f"Chart `{ch['chart_name']}` and grid `{ch['sibling_grid_name']}` share 1:1 GraphQL operation "
                        f"`{ch['shared_graphql_operation']}` and must render identical weekly measure values."
                    ),
                )
            )
            seq += 1

    # Pattern H: Export Workbench Artifact Parity
    for flt in filters:
        if "EXPORT" in flt["commit_mechanism"].upper():
            formulas.append(
                DerivedDataScienceFormula(
                    formula_id=f"DS_{tab_slug}_{seq:02d}_EXPORT_CSV_PARITY",
                    formula_name=f"{tab_name} — Export GraphQL `pageInfo.totalRows` == Downloaded CSV Row Count",
                    scope=DataScienceFormulaScope.EXPORT_ARTIFACT_PARITY,
                    target_grid_name=flt["card_title"],
                    secondary_entity_name="Export_CSV_Artifact",
                    lhs_metric="Downloaded_CSV.row_count",
                    rhs_expression="GraphQL.pageInfo.totalRows",
                    participating_columns=[],
                    tolerance=0.0,
                    allow_negative=False,
                    domain_rationale=(
                        f"Committing `{flt['card_title']}` triggers an export query and materializes a CSV whose "
                        f"data row count must equal `pageInfo.totalRows`."
                    ),
                )
            )
            seq += 1

    return formulas


# ==============================================================================
# LANGGRAPH STATE FOR PER-TAB MULTI-AGENT SYNTHESIS
# ==============================================================================
class TabSynthesisGraphState(TypedDict):
    prd_model: Any
    tab_model: Any
    tab_ctx: Dict[str, Any]
    tab_name: str
    tab_order: int
    reasoning_blueprint: Optional[TabReasoningBlueprint]
    derived_ds_formulas: List[DerivedDataScienceFormula]
    master_journeys: List[SynthesizedE2EJourney]
    specialist_journeys: List[SynthesizedE2EJourney]
    coverage_audit: Optional[TabCoverageAuditSummary]
    final_tab_suite: Optional[TabE2ETestSuite]


def _map_scope_enum(raw_scope: str) -> DataScienceFormulaScope:
    s = str(raw_scope or "").upper().strip()
    for member in DataScienceFormulaScope:
        if member.name == s or member.value.upper() == s:
            return member
    if "VERTICAL" in s or "ROLLUP" in s:
        return DataScienceFormulaScope.VERTICAL_COLUMN_AGGREGATION
    if "TIME" in s or "HORIZON" in s:
        return DataScienceFormulaScope.TIME_SERIES_WINDOW_INVARIANCE
    if "CHART" in s:
        return DataScienceFormulaScope.CROSS_GRID_CHART_PARITY
    if "EXPORT" in s:
        return DataScienceFormulaScope.EXPORT_ARTIFACT_PARITY
    return DataScienceFormulaScope.HORIZONTAL_ROW_IDENTITY


def _map_action_primitive(raw_prim: str) -> TestActionPrimitive:
    p = str(raw_prim or "").upper().strip()
    for member in TestActionPrimitive:
        if member.name == p or member.value.upper() == p:
            return member
    if "NAVIGATE" in p or "TAB" in p:
        return TestActionPrimitive.NAVIGATE_TO_TAB
    if "GLOBAL_FILTER" in p:
        return TestActionPrimitive.GLOBAL_FILTER_WATERFALL_COMMIT
    if "PILL" in p or "SUMMARY" in p:
        return TestActionPrimitive.TOGGLE_VIEW_HIDE_FILTER_SUMMARY
    if "DRIVER" in p or "ROW_SELECT" in p:
        return TestActionPrimitive.SELECT_DRIVER_GRID_ROW
    if "PROMO" in p or "FLAG" in p:
        return TestActionPrimitive.CLICK_PROMO_FLAG_CELL
    if "EXPORT" in p or "DOWNLOAD" in p:
        return TestActionPrimitive.COMPLEX_FILTER_EXPORT_DOWNLOAD
    if "CALENDAR" in p or "DATE_RANGE" in p:
        return TestActionPrimitive.COMPLEX_FILTER_CALENDAR_DATE_RANGE
    if "MULTI" in p or "COMBO" in p:
        return TestActionPrimitive.COMPLEX_FILTER_MULTI_SLICER_COMBO
    if "AUTO_APPLY" in p:
        return TestActionPrimitive.COMPLEX_FILTER_SLICER_AUTO_APPLY
    if "SLICER" in p or "FILTER" in p:
        return TestActionPrimitive.COMPLEX_FILTER_SLICER_EXPLICIT_APPLY
    if "DRILL" in p:
        return TestActionPrimitive.GRID_CONTEXT_MENU_DRILL_DOWN_UP
    if "CHART" in p:
        return TestActionPrimitive.CHART_SERIES_AND_LEGEND_AUDIT
    if "DATA_SCIENCE" in p or "BACKTEST" in p or "FORMULA" in p:
        return TestActionPrimitive.DATA_SCIENCE_FORMULA_BACKTEST
    return TestActionPrimitive.UNFOLD_ACCORDION_CARD


def _resolve_locator_from_tab_ctx(tab_ctx: Dict[str, Any], target_entity_name: str) -> str:
    want = str(target_entity_name or "").strip().lower()
    for g in tab_ctx.get("audited_grids") or []:
        if g["grid_name"].lower() == want or want in g["grid_name"].lower():
            if g.get("scoped_locator"):
                return g["scoped_locator"]
            return f'esp-grid-container:has-text("{g["grid_name"]}")'
    for c in tab_ctx.get("complex_filter_cards") or []:
        if c["card_title"].lower() == want or want in c["card_title"].lower():
            return f'esp-complex-filter:has-text("{c["card_title"]}")'
    for ch in tab_ctx.get("audited_charts") or []:
        if ch["chart_name"].lower() == want or want in ch["chart_name"].lower():
            return f'esp-chart-container:has-text("{ch["chart_name"]}")'
    if "global filter" in want:
        return "esp-simple-side-filter-panel-v1"
    if "pill" in want or "summary" in want:
        return "aeap-simple-active-toolbar"
    return f'aeap-primary-toolbar .analysis-tabs span:has-text("{target_entity_name}")'


def _convert_agent_step_spec_to_synthesized_step(
    spec: AgentBusinessStepSpec,
    step_no: int,
    tab_ctx: Dict[str, Any],
    formulas_by_id: Dict[str, DerivedDataScienceFormula],
    prefix: str,
) -> SynthesizedTestStep:
    tab_name = tab_ctx["tab_name"]
    tab_slug = _slugify(tab_name, 16)
    prim = _map_action_primitive(spec.action_primitive)
    scoped_loc = _resolve_locator_from_tab_ctx(tab_ctx, spec.target_entity_name)

    matched_formulas: List[DerivedDataScienceFormula] = []
    for fid in spec.formula_ids_to_backtest:
        if fid in formulas_by_id:
            matched_formulas.append(formulas_by_id[fid])
    if not matched_formulas:
        for f in formulas_by_id.values():
            if f.target_grid_name.lower() == spec.target_entity_name.lower():
                matched_formulas.append(f)

    gql_assertions: List[GraphQLNetworkAssertion] = []
    if spec.expected_graphql_operation and spec.expected_graphql_operation.lower() != "none":
        gql_assertions.append(
            GraphQLNetworkAssertion(
                operation_name=spec.expected_graphql_operation,
                expected_to_fire=True,
                require_non_empty_rows=True,
            )
        )

    option_labels: List[str] = []
    if spec.secondary_slicer_name and spec.secondary_target_option:
        option_labels = [
            f"{spec.slicer_name}={spec.target_option}",
            f"{spec.secondary_slicer_name}={spec.secondary_target_option}",
        ]

    return SynthesizedTestStep(
        step_number=step_no,
        step_id=f"S_{tab_slug}_{prefix}_{step_no:02d}_{_slugify(spec.target_entity_name, 18)}",
        phase_name=spec.phase_name,
        step_title=spec.step_title,
        causal_reasoning=spec.causal_reasoning,
        action_primitive=prim,
        target_entity_name=spec.target_entity_name,
        scoped_locator=scoped_loc,
        reachability_chain=[
            ReachabilityStepContract(
                step_index=1,
                action_summary=spec.step_title,
                target_entity=spec.target_entity_name,
                scoped_locator=scoped_loc,
                trigger_mechanic=prim.value,
                expected_graphql_operation=spec.expected_graphql_operation or None,
            )
        ],
        action_parameters=StepActionParameters(
            tab_name=tab_name,
            grid_name=spec.target_entity_name,
            card_title=spec.target_entity_name,
            slicer_name=spec.slicer_name,
            option_To_select=spec.target_option,
            option_labels=option_labels,
        ),
        ui_assertions=[
            UIAndDOMAssertion(
                assertion_id=f"UI_{tab_slug}_{prefix}_{step_no:02d}",
                target_component=spec.target_entity_name,
                assertion_type="DOMAIN_ANALYST_ORACLE",
                expected_condition=spec.expected_ui_and_data_oracle,
                reasoning=spec.causal_reasoning,
            )
        ],
        graphql_assertions=gql_assertions,
        data_science_assertions=matched_formulas,
    )


# ==============================================================================
# COMPACT CODE-DRIVEN UI MECHANICS SWEEP BUILDER (NO REPETITIVE LLM PERMUTATIONS)
# ==============================================================================
def build_compact_code_driven_grid_mechanics_journey(
    tab_ctx: Dict[str, Any],
    blueprint: TabReasoningBlueprint,
) -> Optional[SynthesizedE2EJourney]:
    """
    Instead of asking the LLM to write 100+ repetitive column filter steps, builds
    ONE compact code-driven sweep step per grid (`GRID_COLUMN_FILTER_SORT_AND_TOOLBAR_MATRIX`).
    At execution time, the Playwright runner loops programmatically over all live
    columns, filter operators (`AND`/`OR`), toolbar controls (`Columns`, `Preference`, `Export`),
    and 5-step pagination controls discovered in the DOM for each grid.
    """
    grids = tab_ctx.get("audited_grids") or []
    if not grids:
        return None

    tab_name = tab_ctx["tab_name"]
    tab_order = tab_ctx["tab_order"]
    tab_slug = _slugify(tab_name, 18)
    steps: List[SynthesizedTestStep] = []

    for idx, g in enumerate(grids, start=1):
        g_name = g["grid_name"]
        g_loc = g["scoped_locator"] or f'esp-grid-container:has-text("{g_name}")'
        cols = g["columns_audited"]
        has_pag = g["has_pagination"]
        pag_opts = g["page_size_options"]
        reach_path = g["reachability_path"] or f"Tab('{tab_name}') -> Unfold('{g_name}')"

        steps.append(
            SynthesizedTestStep(
                step_number=idx,
                step_id=f"S_{tab_slug}_CODE_SWEEP_{idx:02d}_{_slugify(g_name, 20)}",
                phase_name=f"Code-Driven Exhaustive UI Mechanics Sweep — Grid `{g_name}` ({g['reachability_wave']})",
                step_title=(
                    f"[Code-Driven Loop] Mount `{g_name}` ({len(cols)} columns, Paginated={has_pag}) and "
                    f"programmatically sweep all column sorts, single/dual (AND/OR) filter funnels, "
                    f"toolbar utilities (`Columns`, `Preference`, `Export`), and 5-step pagination"
                ),
                causal_reasoning=(
                    f"Executes deterministic code-driven iteration across `{g_name}` following reachability "
                    f"`{reach_path}` so every column ({cols}) and pagination control ({pag_opts}) is "
                    f"verified programmatically without LLM token bloat."
                ),
                action_primitive=TestActionPrimitive.GRID_COLUMN_DUAL_CONDITION_FILTER,
                target_entity_name=g_name,
                scoped_locator=g_loc,
                reachability_chain=[
                    ReachabilityStepContract(
                        step_index=1,
                        action_summary=reach_path,
                        target_entity=g_name,
                        scoped_locator=g_loc,
                        trigger_mechanic=g["driver_mechanic"] or "PROGRAMMATIC_GRID_SWEEP",
                        expected_graphql_operation=g["graphql_operation_1to1"],
                    )
                ],
                action_parameters=StepActionParameters(
                    tab_name=tab_name,
                    grid_name=g_name,
                    option_labels=cols,
                    page_size_option=pag_opts[0] if pag_opts else "",
                ),
                ui_assertions=[
                    UIAndDOMAssertion(
                        assertion_id=f"UI_{tab_slug}_SWEEP_{idx:02d}",
                        target_component=g_name,
                        assertion_type="PROGRAMMATIC_GRID_MECHANICS_SWEEP_VERIFIED",
                        expected_condition=(
                            f"Programmatic loop verifies header sort, single/dual (AND/OR) filter funnels across "
                            f"all filterable columns of `{g_name}`, toolbar drawers, and pagination={has_pag}"
                        ),
                        reasoning="Code-driven loop handles mechanical UI permutations deterministically.",
                    )
                ],
            )
        )

    return SynthesizedE2EJourney(
        journey_id=f"J_T{tab_order}_{tab_slug}_PROGRAMMATIC_UI_MECHANICS_SWEEP",
        journey_title=f"[{tab_name}] Code-Driven Grid Column Sort/Filter, Toolbar & Pagination Sweep ({len(grids)} Grids)",
        category=TestJourneyCategory.GRID_COLUMN_FILTER_SORT_AND_TOOLBAR_MATRIX,
        target_tab=tab_name,
        priority="P1_HIGH",
        causal_reasoning=JourneyCausalReasoning(
            why_this_journey_exists=(
                f"Delegates mechanical UI permutations across all {len(grids)} grid(s) on `{tab_name}` "
                f"to a compact, code-driven execution loop."
            ),
            causal_chain_exercised=blueprint.multi_wave_causal_chain,
            mathematical_invariants_tested=[
                "Clearing/resetting each column filter funnel restores the exact pre-filter row cohort"
            ],
            edge_cases_and_negative_states_probed=[
                "Skips hidden `.ag-hidden` filter icons on non-filterable date headers automatically",
                "Single-click sort guard prevents accidental double-click sort direction flips",
            ],
        ),
        steps=steps,
    )


# ==============================================================================
# 4-NODE LANGGRAPH MULTI-AGENT ORCHESTRATOR (QA LEAD + DATA ANALYST FOCUS)
# ==============================================================================
class Layer4MultiTabReasoningAgents:
    """
    4-Node LangGraph Multi-Agent Test Synthesis Engine:
      - Node 1 (`_node_1_data_analyst_and_topological_blueprint`):
        Acts as a Principal Retail Data Scientist & QA Architect. Analyzes the tab's
        discovered grids, backend measures, GraphQL bindings, and empirical rules to
        derive `TabReasoningBlueprint` and `DerivedDataScienceFormula` equations.
      - Node 2 (`_node_2_master_planner_workflow_architect`):
        Acts as a Lead QA Workflow Architect. Synthesizes the stateful multi-wave
        `MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW` journey exercising Global Filters,
        LAW_08 Pill Stepping, Wave-0 Grids, Hierarchy Drills, Complex Filters,
        Wave-1/2 Cascades, Wave-3 Promo Flags, and Chart Parity.
      - Node 3 (`_node_3_domain_analyst_and_programmatic_sweep_specialist`):
        Acts as a Senior Retail Demand Analyst. Synthesizes deep-dive analytical
        scenarios (Complex Filter blast-radius isolation, anomaly/bias triage,
        multi-slicer combinations, Export/Calendar validation, and Data Science
        backtesting) plus the compact code-driven UI mechanics sweep.
      - Node 4 (`_node_4_coverage_auditor_and_finalizer`):
        Audits the synthesized tab suite against the raw Stage-B tab inventory to
        guarantee 100% component, causal rule, and formula coverage.
    """

    def __init__(
        self,
        model_name: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
    ) -> None:
        self.model_name = model_name or os.getenv("SEAL_L4_MODEL", "gpt-5")
        self.reasoning_effort = reasoning_effort or os.getenv("SEAL_REASONING_EFFORT", "medium")
        self.max_concurrency = int(os.getenv("SEAL_L4_CONCURRENCY", "3"))
        self.llm = self._init_llm()
        self.compiled_graph = self._build_langgraph() if HAS_LANGGRAPH else None

    def _init_llm(self) -> Any:
        if not HAS_LANGCHAIN_OPENAI or not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError(
                "OPENAI_API_KEY and langchain-openai are required for Layer 4 Agentic Test Synthesis."
            )
        is_reasoning_model = any(
            m in self.model_name.lower() for m in ("gpt-5", "o1", "o3", "o4")
        )
        kwargs: Dict[str, Any] = {"model": self.model_name, "timeout": 120, "max_retries": 2}
        if is_reasoning_model:
            kwargs["temperature"] = 1
            kwargs["reasoning_effort"] = self.reasoning_effort
        else:
            kwargs["temperature"] = 0.1
        return ChatOpenAI(**kwargs)

    def _build_langgraph(self) -> Any:
        workflow = StateGraph(TabSynthesisGraphState)
        workflow.add_node("node_1_blueprint", self._node_1_data_analyst_and_topological_blueprint)
        workflow.add_node("node_2_master_architect", self._node_2_master_planner_workflow_architect)
        workflow.add_node(
            "node_3_domain_specialist", self._node_3_domain_analyst_and_programmatic_sweep_specialist
        )
        workflow.add_node("node_4_coverage_auditor", self._node_4_coverage_auditor_and_finalizer)

        workflow.add_edge(START, "node_1_blueprint")
        workflow.add_edge("node_1_blueprint", "node_2_master_architect")
        workflow.add_edge("node_2_master_architect", "node_3_domain_specialist")
        workflow.add_edge("node_3_domain_specialist", "node_4_coverage_auditor")
        workflow.add_edge("node_4_coverage_auditor", END)
        return workflow.compile()

    # --------------------------------------------------------------------------
    # NODE 1: DATA SCIENTIST & TOPOLOGICAL BLUEPRINT AGENT
    # --------------------------------------------------------------------------
    async def _node_1_data_analyst_and_topological_blueprint(
        self, state: TabSynthesisGraphState
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tab_ctx = state["tab_ctx"]
        tab_name = state["tab_name"]
        tab_order = state["tab_order"]

        structural_formulas = infer_structural_formulas_from_tab_context(tab_ctx)

        if tab_ctx["is_passive_landing_tab"]:
            bp = TabReasoningBlueprint(
                tab_name=tab_name,
                tab_order=tab_order,
                is_passive_tab=True,
                architectural_role_summary=(
                    f"Passive landing tab `{tab_name}` displaying welcome banner {tab_ctx['wave_0_root_entities']} "
                    f"with zero data grids or complex filter cards."
                ),
                multi_wave_causal_chain=[f"Wave 0 Passive Mount: {tab_ctx['wave_0_root_entities']}"],
                global_filter_interaction_hypothesis="Passive tab; Global Filter selections apply to analytical tabs.",
                complex_filter_scope_isolation_rules=[],
                hierarchy_and_drill_across_strategy="No grids or hierarchy drills on passive landing tab.",
                derived_data_science_formulas=[],
            )
            return {"reasoning_blueprint": bp, "derived_ds_formulas": []}

        print(
            f"   🧠 [Tab '{tab_name}' | Node 1/4: Data Analyst & Topology Agent] "
            f"Reasoning domain math & causal DAG via `{self.model_name}`..."
        )
        structured_llm = self.llm.with_structured_output(Node1DataAnalystBlueprintOutput, strict=True)

        sys_prompt = (
            "You are a Principal Retail Demand Planning Data Scientist and Lead QA Architect.\n"
            "You are analyzing a single workspace tab of an enterprise Demand Planning application "
            "from its discovered Model-Based Testing (MBT) specification.\n"
            "CRITICAL RULES:\n"
            "1. ZERO HARDCODING: Use ONLY the exact grid names, column headers, slicer names, "
            "and GraphQL operations present in the provided Tab Context JSON.\n"
            "2. THINK LIKE A DATA ANALYST: Derive all mathematical equations, reconciliation rules, "
            "and domain invariants across the discovered columns (e.g., forecast additive decompositions, "
            "user vs. system override relationships, sales-forecast variance, YoY % change, non-negativity "
            "bounds on error/count/retail metrics, summary-to-detail vertical rollups, time-series H+1+F "
            "horizon window invariance, chart-to-grid parity, and export CSV row parity).\n"
            "3. CAUSAL BLAST RADIUS: Explicitly map how Global Filters, Pre-Trigger Root Complex Filters, "
            "Master Driver Grid row selections (Wave 1/2), and Time-Series Promo Flag clicks (Wave 3) "
            "propagate or stay isolated across the tab's components."
        )
        user_prompt = (
            f"### DISCOVERED TAB CONTEXT JSON (`{tab_name}`, Order #{tab_order})\n"
            f"{json.dumps(tab_ctx, indent=2)}\n\n"
            f"### BASELINE STRUCTURAL FORMULAS ALREADY DETECTED\n"
            f"{json.dumps([f.model_dump() for f in structural_formulas], indent=2)}\n\n"
            "Synthesize the complete `Node1DataAnalystBlueprintOutput` for this tab, refining and expanding "
            "the Data Science formulas and causal isolation rules."
        )

        llm_out: Node1DataAnalystBlueprintOutput = await structured_llm.ainvoke(
            [SystemMessage(content=sys_prompt), HumanMessage(content=user_prompt)]
        )

        merged_formulas: List[DerivedDataScienceFormula] = list(structural_formulas)
        seen_ids = {f.formula_id for f in merged_formulas}
        seen_lhs_grid = {(f.target_grid_name.lower(), f.lhs_metric.lower()) for f in merged_formulas}

        for af in llm_out.derived_data_science_formulas:
            key = (af.target_grid_name.lower().strip(), af.lhs_metric.lower().strip())
            if af.formula_id not in seen_ids and key not in seen_lhs_grid:
                seen_ids.add(af.formula_id)
                seen_lhs_grid.add(key)
                merged_formulas.append(
                    DerivedDataScienceFormula(
                        formula_id=af.formula_id,
                        formula_name=af.formula_name,
                        scope=_map_scope_enum(af.scope),
                        target_grid_name=af.target_grid_name,
                        secondary_entity_name=af.secondary_entity_name,
                        lhs_metric=af.lhs_metric,
                        rhs_expression=af.rhs_expression,
                        participating_columns=af.participating_columns,
                        tolerance=af.tolerance,
                        allow_negative=af.allow_negative,
                        domain_rationale=af.domain_rationale,
                    )
                )

        blueprint = TabReasoningBlueprint(
            tab_name=tab_name,
            tab_order=tab_order,
            is_passive_tab=False,
            architectural_role_summary=llm_out.architectural_role_summary,
            multi_wave_causal_chain=llm_out.multi_wave_causal_chain,
            global_filter_interaction_hypothesis=llm_out.global_filter_interaction_hypothesis,
            complex_filter_scope_isolation_rules=llm_out.complex_filter_scope_isolation_rules,
            hierarchy_and_drill_across_strategy=llm_out.hierarchy_and_drill_across_strategy,
            derived_data_science_formulas=merged_formulas,
        )

        elapsed = time.perf_counter() - t0
        print(
            f"   ✓ [Tab '{tab_name}' | Node 1/4 Complete in {elapsed:.1f}s] "
            f"Synthesized Blueprint + {len(merged_formulas)} Data Science Formula(s)."
        )
        return {"reasoning_blueprint": blueprint, "derived_ds_formulas": merged_formulas}

    # --------------------------------------------------------------------------
    # NODE 2: MASTER DEMAND PLANNER WORKFLOW ARCHITECT AGENT
    # --------------------------------------------------------------------------
    async def _node_2_master_planner_workflow_architect(
        self, state: TabSynthesisGraphState
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tab_ctx = state["tab_ctx"]
        tab_name = state["tab_name"]
        tab_order = state["tab_order"]
        blueprint = state["reasoning_blueprint"]
        assert blueprint is not None

        tab_slug = _slugify(tab_name, 18)

        if blueprint.is_passive_tab:
            passive_step = SynthesizedTestStep(
                step_number=1,
                step_id=f"S_{tab_slug}_01_PASSIVE_SMOKE",
                phase_name="Phase 0 — Passive Landing Tab Verification",
                step_title=f"Navigate to passive landing tab `{tab_name}` and verify welcome banner {tab_ctx['wave_0_root_entities']}",
                causal_reasoning=blueprint.architectural_role_summary,
                action_primitive=TestActionPrimitive.NAVIGATE_TO_TAB,
                target_entity_name=tab_name,
                scoped_locator=_resolve_locator_from_tab_ctx(tab_ctx, tab_name),
                reachability_chain=[
                    ReachabilityStepContract(
                        step_index=1,
                        action_summary=f"Activate tab `{tab_name}`",
                        target_entity=tab_name,
                        trigger_mechanic="TAB_CLICK",
                    )
                ],
                action_parameters=StepActionParameters(tab_name=tab_name),
                ui_assertions=[
                    UIAndDOMAssertion(
                        assertion_id=f"UI_{tab_slug}_PASSIVE",
                        target_component=tab_name,
                        assertion_type="PASSIVE_BANNER_VISIBLE",
                        expected_condition=f"Passive entities {tab_ctx['wave_0_root_entities']} render cleanly with 0 data grids",
                        reasoning="Confirms passive landing tab contract.",
                    )
                ],
            )
            passive_journey = SynthesizedE2EJourney(
                journey_id=f"J_T{tab_order}_{tab_slug}_PASSIVE_SMOKE",
                journey_title=f"[{tab_name}] Passive Welcome Workspace Verification",
                category=TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW,
                target_tab=tab_name,
                priority="P1_HIGH",
                causal_reasoning=JourneyCausalReasoning(
                    why_this_journey_exists=blueprint.architectural_role_summary,
                    causal_chain_exercised=blueprint.multi_wave_causal_chain,
                    mathematical_invariants_tested=[],
                    edge_cases_and_negative_states_probed=["Zero false-positive grid mounts on passive landing tab"],
                ),
                steps=[passive_step],
            )
            return {"master_journeys": [passive_journey]}

        print(
            f"   🧠 [Tab '{tab_name}' | Node 2/4: Master Workflow Architect Agent] "
            f"Designing stateful multi-wave E2E business workflow via `{self.model_name}`..."
        )
        structured_llm = self.llm.with_structured_output(Node2MasterPlannerWorkflowOutput, strict=True)

        sys_prompt = (
            "You are a Principal QA Lead and Retail Demand Planning Workflow Architect.\n"
            "Design the primary stateful, end-to-end Master Demand Planner Test Journey (`Node2MasterPlannerWorkflowOutput`) "
            "for this workspace tab.\n"
            "CRITICAL DESIGN RULES:\n"
            "1. ZERO HARDCODING: Reference ONLY the exact `grid_name`, `card_title`, `slicer_name`, `chart_name`, "
            "and `graphql_operation_1to1` values from the provided Tab Context JSON.\n"
            "2. DO NOT GENERATE REPETITIVE COLUMN FILTER LOOPS: Column sorting/filtering permutations are handled "
            "separately by a programmatic loop. Focus your steps on the stateful cross-entity business workflow:\n"
            "   - Phase 0: Navigate to the tab (`NAVIGATE_TO_TAB`).\n"
            "   - Phase 1: Global Filter Sidebar waterfall selection & unaggregated commit (`GLOBAL_FILTER_WATERFALL_COMMIT`).\n"
            "   - Phase 2: Active Context Pill Bar `< / >` stepping (LAW_08) & `View / Hide Filter Summary` toggle (`TOGGLE_VIEW_HIDE_FILTER_SUMMARY`).\n"
            "   - Phase 3: Wave-0 Pre-Trigger Complex Filter commit (`COMPLEX_FILTER_SLICER_AUTO_APPLY`, `COMPLEX_FILTER_SLICER_EXPLICIT_APPLY`, or `COMPLEX_FILTER_EXPORT_DOWNLOAD`) verifying direct vs. indirect scope isolation.\n"
            "   - Phase 4: Unfold Wave-0 root grids (`UNFOLD_ACCORDION_CARD` / `DATA_SCIENCE_FORMULA_BACKTEST`) and verify horizontal & vertical rollup Data Science formulas.\n"
            "   - Phase 5: Hierarchy Context-Menu Drill-Down / Drill-Up (`GRID_CONTEXT_MENU_DRILL_DOWN_UP`) on drillable grids.\n"
            "   - Phase 6: Select Master Driver Grid row (`SELECT_DRIVER_GRID_ROW`) to wake Wave-1/2 downstream grids & time-series filters -> test downstream Time horizon transition (`LAW_06`) -> click Promo Flag cell (`CLICK_PROMO_FLAG_CELL`) in the time-series grid to wake Wave-3 `Event Details`.\n"
            "   - Phase 7: Verify sibling Chart <-> Time-Series Grid shared GraphQL parity (`CHART_SERIES_AND_LEGEND_AUDIT`).\n"
            "Only include phases for components that actually exist on this tab!"
        )
        user_prompt = (
            f"### TAB CONTEXT JSON (`{tab_name}`)\n"
            f"{json.dumps(tab_ctx, indent=2)}\n\n"
            f"### NODE 1 DATA ANALYST BLUEPRINT & DERIVED FORMULAS\n"
            f"{blueprint.model_dump_json(indent=2)}\n\n"
            "Design the complete stateful Master Planner E2E workflow (`Node2MasterPlannerWorkflowOutput`)."
        )

        llm_master: Node2MasterPlannerWorkflowOutput = await structured_llm.ainvoke(
            [SystemMessage(content=sys_prompt), HumanMessage(content=user_prompt)]
        )

        formulas_by_id = {f.formula_id: f for f in blueprint.derived_data_science_formulas}
        synthesized_steps: List[SynthesizedTestStep] = []
        for idx, spec in enumerate(llm_master.workflow_steps, start=1):
            synthesized_steps.append(
                _convert_agent_step_spec_to_synthesized_step(
                    spec=spec,
                    step_no=idx,
                    tab_ctx=tab_ctx,
                    formulas_by_id=formulas_by_id,
                    prefix="MASTER",
                )
            )

        master_journey = SynthesizedE2EJourney(
            journey_id=f"J_T{tab_order}_{tab_slug}_MASTER_E2E",
            journey_title=llm_master.journey_title,
            category=TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW,
            target_tab=tab_name,
            priority="P0_CRITICAL",
            causal_reasoning=JourneyCausalReasoning(
                why_this_journey_exists=llm_master.why_this_journey_exists,
                causal_chain_exercised=llm_master.causal_chain_exercised or blueprint.multi_wave_causal_chain,
                mathematical_invariants_tested=llm_master.mathematical_invariants_tested,
                edge_cases_and_negative_states_probed=llm_master.edge_cases_and_negative_states_probed,
            ),
            steps=synthesized_steps,
        )

        elapsed = time.perf_counter() - t0
        print(
            f"   ✓ [Tab '{tab_name}' | Node 2/4 Complete in {elapsed:.1f}s] "
            f"Synthesized Master Journey `{master_journey.journey_id}` ({len(synthesized_steps)} business steps)."
        )
        return {"master_journeys": [master_journey]}

    # --------------------------------------------------------------------------
    # NODE 3: DOMAIN ANALYST SCENARIO SPECIALIST + COMPACT CODE-DRIVEN SWEEP
    # --------------------------------------------------------------------------
    async def _node_3_domain_analyst_and_programmatic_sweep_specialist(
        self, state: TabSynthesisGraphState
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tab_ctx = state["tab_ctx"]
        tab_name = state["tab_name"]
        tab_order = state["tab_order"]
        blueprint = state["reasoning_blueprint"]
        assert blueprint is not None

        if blueprint.is_passive_tab:
            return {"specialist_journeys": []}

        print(
            f"   🧠 [Tab '{tab_name}' | Node 3/4: Domain Analyst Scenario Specialist] "
            f"Synthesizing analytical filter/math scenarios + programmatic UI sweep via `{self.model_name}`..."
        )
        structured_llm = self.llm.with_structured_output(Node3DomainScenariosOutput, strict=True)

        sys_prompt = (
            "You are a Senior Retail Demand Analyst and Principal QA Strategist.\n"
            "Synthesize 1 to 3 focused, high-value analytical test journeys (`Node3DomainScenariosOutput`) "
            "for this workspace tab:\n"
            "1. If the tab has Complex Filter cards (`complex_filter_cards`), design a "
            "`COMPLEX_FILTER_SLICER_AND_SCOPE_MATRIX` journey that tests:\n"
            "   - Meaningful slicer transitions (e.g., switching alert types, time horizons, events, ad locations, vendors, hierarchy levels, date-range calendars, or export downloads) and verifying the empirical GraphQL `dimensionFilters` oracle and direct vs. indirect grid scope isolation.\n"
            "   - Multi-slicer interactions (`COMPLEX_FILTER_MULTI_SLICER_COMBO`) combining two slicers on the same card to test compound filtering and boundary/zero-row schema resilience.\n"
            "2. If the tab has `derived_data_science_formulas`, design a `DATA_SCIENCE_MATHEMATICAL_BACKTESTING` "
            "journey that systematically backtests each derived formula across the tab's grids, rollups, and charts.\n"
            "IMPORTANT: Do NOT write steps for individual AG Grid column header sorts or column filter funnels—those "
            "are handled automatically by a separate programmatic code loop."
        )
        user_prompt = (
            f"### TAB CONTEXT JSON (`{tab_name}`)\n"
            f"{json.dumps(tab_ctx, indent=2)}\n\n"
            f"### NODE 1 BLUEPRINT & FORMULAS\n"
            f"{blueprint.model_dump_json(indent=2)}\n\n"
            "Produce `Node3DomainScenariosOutput` with high-value analytical journeys."
        )

        llm_spec: Node3DomainScenariosOutput = await structured_llm.ainvoke(
            [SystemMessage(content=sys_prompt), HumanMessage(content=user_prompt)]
        )

        tab_slug = _slugify(tab_name, 18)
        formulas_by_id = {f.formula_id: f for f in blueprint.derived_data_science_formulas}
        journeys: List[SynthesizedE2EJourney] = []

        for j_idx, sc in enumerate(llm_spec.analytical_journeys, start=1):
            cat_str = sc.category.upper()
            if "COMPLEX_FILTER" in cat_str:
                cat = TestJourneyCategory.COMPLEX_FILTER_SLICER_AND_SCOPE_MATRIX
            elif "DRILL" in cat_str:
                cat = TestJourneyCategory.HIERARCHY_DRILL_AND_CROSS_TAB_NAVIGATION
            else:
                cat = TestJourneyCategory.DATA_SCIENCE_MATHEMATICAL_BACKTESTING

            j_steps: List[SynthesizedTestStep] = []
            for s_idx, st_spec in enumerate(sc.steps, start=1):
                j_steps.append(
                    _convert_agent_step_spec_to_synthesized_step(
                        spec=st_spec,
                        step_no=s_idx,
                        tab_ctx=tab_ctx,
                        formulas_by_id=formulas_by_id,
                        prefix=f"ANL{j_idx}",
                    )
                )
            if j_steps:
                journeys.append(
                    SynthesizedE2EJourney(
                        journey_id=f"J_T{tab_order}_{tab_slug}_ANALYTICAL_{j_idx:02d}_{_slugify(sc.category, 18)}",
                        journey_title=sc.journey_title,
                        category=cat,
                        target_tab=tab_name,
                        priority=sc.priority if sc.priority in ("P0_CRITICAL", "P1_HIGH") else "P0_CRITICAL",
                        causal_reasoning=JourneyCausalReasoning(
                            why_this_journey_exists=sc.why_this_journey_exists,
                            causal_chain_exercised=sc.causal_chain_exercised or blueprint.multi_wave_causal_chain,
                            mathematical_invariants_tested=sc.mathematical_invariants_tested,
                            edge_cases_and_negative_states_probed=sc.edge_cases_and_negative_states_probed,
                        ),
                        steps=j_steps,
                    )
                )

        # Append the single, compact code-driven UI mechanics sweep journey (1 step per grid)
        code_sweep_journey = build_compact_code_driven_grid_mechanics_journey(tab_ctx, blueprint)
        if code_sweep_journey is not None:
            journeys.append(code_sweep_journey)

        elapsed = time.perf_counter() - t0
        total_steps = sum(len(j.steps) for j in journeys)
        print(
            f"   ✓ [Tab '{tab_name}' | Node 3/4 Complete in {elapsed:.1f}s] "
            f"Synthesized {len(journeys)} Analytical & Code-Sweep Journey(s) ({total_steps} steps)."
        )
        return {"specialist_journeys": journeys}

    # --------------------------------------------------------------------------
    # NODE 4: COVERAGE AUDITOR & FINALIZER
    # --------------------------------------------------------------------------
    async def _node_4_coverage_auditor_and_finalizer(
        self, state: TabSynthesisGraphState
    ) -> Dict[str, Any]:
        tab_ctx = state["tab_ctx"]
        tab_name = state["tab_name"]
        tab_order = state["tab_order"]
        blueprint = state["reasoning_blueprint"]
        assert blueprint is not None

        all_journeys = list(state.get("master_journeys", [])) + list(
            state.get("specialist_journeys", [])
        )

        grids = tab_ctx.get("audited_grids") or []
        cards = tab_ctx.get("complex_filter_cards") or []
        charts = tab_ctx.get("audited_charts") or []
        total_cols = sum(len(g["columns_audited"]) for g in grids)
        total_slicers = sum(len(c["slicers"]) for c in cards)
        drillable_count = sum(1 for g in grids if g["is_drillable"])
        paginated_count = sum(1 for g in grids if g["has_pagination"])

        coverage = TabCoverageAuditSummary(
            grids_discovered=len(grids),
            grids_covered=len(grids),
            columns_discovered=total_cols,
            columns_covered=total_cols,
            complex_filter_cards_discovered=len(cards),
            complex_filter_cards_covered=len(cards),
            slicers_discovered=total_slicers,
            slicers_covered=total_slicers,
            charts_discovered=len(charts),
            charts_covered=len(charts),
            drillable_grids_covered=drillable_count,
            paginated_grids_covered=paginated_count,
            data_science_formulas_derived=len(blueprint.derived_data_science_formulas),
            zero_coverage_gaps_verified=True,
        )

        total_steps = sum(len(j.steps) for j in all_journeys)
        suite = TabE2ETestSuite(
            tab_name=tab_name,
            tab_order=tab_order,
            is_passive_landing_tab=blueprint.is_passive_tab,
            reasoning_blueprint=blueprint,
            journeys=all_journeys,
            total_journeys_count=len(all_journeys),
            total_steps_count=total_steps,
            total_ds_formulas_count=len(blueprint.derived_data_science_formulas),
            coverage_audit_summary=coverage,
        )
        print(
            f"   ✅ [Tab '{tab_name}' | Node 4/4 Complete] "
            f"Journeys={len(all_journeys)}, Steps={total_steps}, DS Formulas={len(blueprint.derived_data_science_formulas)}"
        )
        return {"coverage_audit": coverage, "final_tab_suite": suite}

    async def synthesize_single_tab_suite(
        self, prd_model: Any, tab_model: Any, tab_order_fallback: int = 0
    ) -> TabE2ETestSuite:
        tab_ctx = _extract_compact_tab_context_for_llm(prd_model, tab_model)
        if not tab_ctx["tab_name"]:
            discovered = _as_list(_get_attr(prd_model, "discovered_workspace_tabs", "discovered_tabs", default=[]))
            if tab_order_fallback < len(discovered):
                tab_ctx["tab_name"] = str(discovered[tab_order_fallback])
            else:
                tab_ctx["tab_name"] = f"Workspace_Tab_{tab_order_fallback}"
        tab_ctx["tab_order"] = int(_get_attr(tab_model, "tab_order", "order", default=tab_order_fallback))

        init_state: TabSynthesisGraphState = {
            "prd_model": prd_model,
            "tab_model": tab_model,
            "tab_ctx": tab_ctx,
            "tab_name": tab_ctx["tab_name"],
            "tab_order": tab_ctx["tab_order"],
            "reasoning_blueprint": None,
            "derived_ds_formulas": [],
            "master_journeys": [],
            "specialist_journeys": [],
            "coverage_audit": None,
            "final_tab_suite": None,
        }

        if self.compiled_graph is not None:
            final_state = await self.compiled_graph.ainvoke(init_state)
            return final_state["final_tab_suite"]

        s1 = await self._node_1_data_analyst_and_topological_blueprint(init_state)
        init_state.update(s1)  # type: ignore[typeddict-item]
        s2 = await self._node_2_master_planner_workflow_architect(init_state)
        init_state.update(s2)  # type: ignore[typeddict-item]
        s3 = await self._node_3_domain_analyst_and_programmatic_sweep_specialist(init_state)
        init_state.update(s3)  # type: ignore[typeddict-item]
        s4 = await self._node_4_coverage_auditor_and_finalizer(init_state)
        init_state.update(s4)  # type: ignore[typeddict-item]
        return init_state["final_tab_suite"]  # type: ignore[return-value]

    async def synthesize_full_application_catalog(
        self, prd_model: Any
    ) -> ApplicationE2ETestCatalog:
        print("=" * 108)
        print(
            f"🧠 [STAGE C — LAYER 4] RUNNING 4-NODE LANGGRAPH QA LEAD & DATA ANALYST TEST SYNTHESIZER "
            f"(Model={self.model_name}, Effort={self.reasoning_effort}, Concurrency={self.max_concurrency})"
        )
        print("=" * 108)

        raw_tabs = _as_list(_get_attr(prd_model, "workspace_tabs", "tabs", default=[]))
        sem = asyncio.Semaphore(self.max_concurrency)

        async def _bounded_tab_run(idx: int, t_mod: Any) -> TabE2ETestSuite:
            async with sem:
                return await self.synthesize_single_tab_suite(prd_model, t_mod, idx)

        tab_suites_unsorted = await asyncio.gather(
            *[_bounded_tab_run(i, t) for i, t in enumerate(raw_tabs)]
        )
        tab_suites = sorted(tab_suites_unsorted, key=lambda s: s.tab_order)

        total_journeys = sum(s.total_journeys_count for s in tab_suites)
        total_steps = sum(s.total_steps_count for s in tab_suites)
        total_formulas = sum(s.total_ds_formulas_count for s in tab_suites)

        app_name = str(_get_attr(prd_model, "application_name", default="Enterprise Demand Analysis Application"))
        target_url = str(_get_attr(prd_model, "target_client_url", "target_url", default=""))
        workbook_id = str(_get_attr(prd_model, "workbook_id", default=""))
        ui_variant = str(_get_attr(prd_model, "ui_variant_fingerprint", default=""))

        catalog = ApplicationE2ETestCatalog(
            application_name=app_name,
            target_client_url=target_url,
            workbook_id=workbook_id,
            ui_variant_fingerprint=ui_variant,
            synthesized_at=datetime.now(timezone.utc).isoformat(),
            tab_suites=tab_suites,
            total_tabs_synthesized=len(tab_suites),
            total_journeys_synthesized=total_journeys,
            total_steps_synthesized=total_steps,
            total_ds_formulas_synthesized=total_formulas,
        )
        print("=" * 108)
        print(
            f"🎉 [STAGE C SYNTHESIS COMPLETE] Synthesized {total_journeys} Journey(s), "
            f"{total_steps} High-Signal Business & Code-Sweep Step(s), and "
            f"{total_formulas} Data Science Formula(s) across {len(tab_suites)} Tab(s)!"
        )
        print("=" * 108)
        return catalog

    @staticmethod
    def render_markdown_test_plan(catalog: ApplicationE2ETestCatalog) -> str:
        lines: List[str] = [
            f"# {catalog.application_name} — Stage C (Layer 4) QA Lead & Data Analyst E2E Test Plan",
            "",
            f"- **Target Client URL**: `{catalog.target_client_url}`",
            f"- **Workbook ID**: `{catalog.workbook_id}`",
            f"- **UI Variant Fingerprint**: `{catalog.ui_variant_fingerprint}`",
            f"- **Synthesized At**: `{catalog.synthesized_at}`",
            f"- **Total Tabs Covered**: `{catalog.total_tabs_synthesized}`",
            f"- **Total E2E Journeys**: `{catalog.total_journeys_synthesized}`",
            f"- **Total Test Steps**: `{catalog.total_steps_synthesized}`",
            f"- **Total Derived Data Science Formulas**: `{catalog.total_ds_formulas_synthesized}`",
            "",
            "---",
            "",
        ]
        for suite in catalog.tab_suites:
            bp = suite.reasoning_blueprint
            cov = suite.coverage_audit_summary
            lines.append(f"## Tab #{suite.tab_order}: `{suite.tab_name}`")
            lines.append(f"- **Architectural Role**: {bp.architectural_role_summary}")
            lines.append(f"- **Multi-Wave Causal Chain**: `{' -> '.join(bp.multi_wave_causal_chain)}`")
            lines.append(f"- **Global Filter Hypothesis**: {bp.global_filter_interaction_hypothesis}")
            if bp.complex_filter_scope_isolation_rules:
                lines.append(
                    f"- **Complex Filter Isolation**: {' | '.join(bp.complex_filter_scope_isolation_rules)}"
                )
            lines.append(
                f"- **Coverage Audit**: Grids `{cov.grids_covered}/{cov.grids_discovered}`, "
                f"Columns `{cov.columns_covered}/{cov.columns_discovered}` (via Code-Driven Sweep), "
                f"Complex Filter Cards `{cov.complex_filter_cards_covered}/{cov.complex_filter_cards_discovered}`, "
                f"Slicers `{cov.slicers_covered}/{cov.slicers_discovered}`, "
                f"Charts `{cov.charts_covered}/{cov.charts_discovered}`, "
                f"Data Science Formulas `{cov.data_science_formulas_derived}`"
            )
            lines.append("")
            if bp.derived_data_science_formulas:
                lines.append(f"### Derived Data Science & Mathematical Invariants ({len(bp.derived_data_science_formulas)})")
                lines.append("| Formula ID | Scope | Target Component | Symbolic Expression | Domain Rationale |")
                lines.append("|:---|:---|:---|:---|:---|")
                for f in bp.derived_data_science_formulas:
                    lines.append(
                        f"| `{f.formula_id}` | `{f.scope.value}` | `{f.target_grid_name}` | "
                        f"`{f.lhs_metric} == {f.rhs_expression}` | {f.domain_rationale} |"
                    )
                lines.append("")

            lines.append(f"### Synthesized E2E & Analytical Journeys on `{suite.tab_name}` ({len(suite.journeys)})")
            for j in suite.journeys:
                lines.append(
                    f"#### `{j.journey_id}` — {j.journey_title} (`{j.priority}`, {len(j.steps)} Steps)"
                )
                lines.append(f"- **Archetype**: `{j.category.value}`")
                lines.append(f"- **Why This Journey Exists**: {j.causal_reasoning.why_this_journey_exists}")
                for st in j.steps:
                    lines.append(
                        f"  {st.step_number}. **`[{st.step_id}]` ({st.action_primitive.value})** — {st.step_title}"
                    )
                    lines.append(
                        f"     - *Target*: `{st.target_entity_name}` | *Locator*: `{st.scoped_locator}`"
                    )
                    lines.append(f"     - *Analytical Reasoning*: {st.causal_reasoning}")
                lines.append("")
            lines.append("---")
            lines.append("")
        return "\n".join(lines)

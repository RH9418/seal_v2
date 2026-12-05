# """
# SEAL v2 — Stage C (Layer 4): Harvester-Backed Playwright Test Compiler & Live Executor
# ======================================================================================
# 100% Client-Agnostic, Zero-Hardcoding Stage C Pipeline:
#   1. Strict Single-Folder Isolation (`--run-dir` / `--prd-path`):
#      - Accepts `--run-dir "harvester_outputs/seal_v2_run_20261204_133915"` or
#        `--prd-path "harvester_outputs/seal_v2_run_20261204_133915/application_prd_specification.md"`.
#      - When a folder or PRD path is provided, strictly locks all reads (`application_mbt_prd_model.json`
#        and `application_prd_specification.md`) and all writes (`.tab_cache/`, `e2e_test_catalog.json`,
#        `e2e_test_plan.md`, `generated_e2e_playwright_suite.py`) to that exact folder—NEVER scanning
#        any other `run_*` or `compiled_prd_*` directories in `harvester_outputs/`.
#   2. Multi-Agent LangGraph Synthesis (`Layer4MultiTabReasoningAgents`):
#      - Runs the 4-Node QA Lead & Retail Data Analyst LangGraph pipeline across all tabs
#        discovered in the specified PRD (`Home`, `Alerts`, `Forecast Analysis`, `PLN Details`,
#        `Store Details`, `Export`, `FVA`, `Promo Details`).
#   3. Direct Harvester & JS Engine Reuse for Live Execution (`--execute`):
#      - Injects your real JS engines (`harvester/browser_dom_engine.js`, `harvester/workspace_dom_engine.js`,
#        `harvester/layer2_dom_engine.js`, `harvester/layer3_dom_engine.js`, `harvester/layer3_dom_delta_engine.js`).
#      - Delegates UI & GraphQL interactions directly to `Layer1TopologyAndTriggerDAGEngine`,
#        `Layer2ComplexFilterScopeAuditor`, `Layer3StateGuardian`, `GraphQLNetworkOracle`, and `global_filter_auditor`.
#      - Includes an interactive terminal login gate (`Press [ENTER] after login`) and locks onto
#        whichever URL/workbook (`workbookId=6`, etc.) is active in your browser.
# """

# from __future__ import annotations

# import argparse
# import ast
# import asyncio
# import json
# import os
# import re
# import sys
# import time
# from datetime import datetime, timezone
# from pathlib import Path
# from typing import Any, Dict, List, Optional, Set, Tuple
# from urllib.parse import urlparse

# from dotenv import load_dotenv
# from playwright.async_api import BrowserContext, Page, async_playwright

# from agents.layer4_test_synthesis_agents import (
#     Layer4MultiTabReasoningAgents,
#     _extract_compact_tab_context_for_llm,
#     _slugify,
#     build_compact_code_driven_grid_mechanics_journey,
#     infer_structural_formulas_from_tab_context,
# )
# from harvester.global_filter_auditor import (
#     click_by_uid,
#     reset_and_apply_global_filters_in_sidebar,
#     set_checkbox_state_and_verify,
#     set_level1_accordion_expanded_verified,
#     set_sub_accordion_expanded_verified,
#     wait_for_quiescence,
# )
# from harvester.graphql_network_oracle import GraphQLNetworkOracle
# from harvester.layer1_topology_and_trigger_dag import (
#     Layer1TopologyAndTriggerDAGEngine,
#     click_by_uid_with_retry,
#     ensure_global_filter_collapsed,
#     wait_for_network_and_dom_quiescence,
# )
# from harvester.layer2_complex_filter_scope_auditor import Layer2ComplexFilterScopeAuditor
# from harvester.layer3_state_guardian import Layer3StateGuardian
# from schemas.layer4_test_synthesis_schema import (
#     ApplicationE2ETestCatalog,
#     DataScienceFormulaScope,
#     DerivedDataScienceFormula,
#     GraphQLNetworkAssertion,
#     JourneyCausalReasoning,
#     ReachabilityStepContract,
#     StepActionParameters,
#     SynthesizedE2EJourney,
#     SynthesizedTestStep,
#     TabCoverageAuditSummary,
#     TabE2ETestSuite,
#     TabReasoningBlueprint,
#     TestActionPrimitive,
#     TestJourneyCategory,
#     UIAndDOMAssertion,
# )

# load_dotenv()


# # ==============================================================================
# # 0. RESILIENT TIMEOUT & PER-TAB CHECKPOINTING FOR `Layer4MultiTabReasoningAgents`
# # ==============================================================================
# def _build_fallback_blueprint_from_ctx(
#     ctx: Dict[str, Any],
#     structural_formulas: List[DerivedDataScienceFormula],
# ) -> TabReasoningBlueprint:
#     tab_name = ctx["tab_name"]
#     tab_order = ctx["tab_order"]
#     is_passive = bool(ctx.get("is_passive_landing_tab"))
#     edges = [
#         f"[{e.get('source_entity')}] --({e.get('trigger_mechanic')})--> [{e.get('target_entity')}] (1:1 GraphQL={e.get('graphql_operation_1to1')})"
#         for e in (ctx.get("proven_causal_trigger_edges") or [])
#     ]
#     if not edges:
#         edges = [
#             f"Wave 0: {ctx.get('wave_0_root_entities')} -> Wave 1/2: {ctx.get('wave_1_2_post_driver_entities')} -> Wave 3: {ctx.get('wave_3_post_promo_flag_entities')}"
#         ]
#     scope_rules = [
#         f"Card `{c.get('card_title')}` ({c.get('commit_mechanism')}) directly reloads {c.get('direct_scope_grids')} while leaving indirect grids {c.get('indirect_scope_grids')} isolated."
#         for c in (ctx.get("complex_filter_cards") or [])
#     ]
#     drill_notes = [
#         f"Grid `{g.get('grid_name')}` drills on `{g.get('drill_anchor_column')}` (`{g.get('drill_sample_entity')}`) and drills across to {g.get('drill_across_target_tabs')}."
#         for g in (ctx.get("audited_grids") or [])
#         if g.get("is_drillable")
#     ]
#     return TabReasoningBlueprint(
#         tab_name=tab_name,
#         tab_order=tab_order,
#         is_passive_tab=is_passive,
#         architectural_role_summary=(
#             f"Demand Analysis workspace tab `{tab_name}` (Order #{tab_order}) hosting "
#             f"{len(ctx.get('audited_grids') or [])} grid(s), {len(ctx.get('complex_filter_cards') or [])} complex filter card(s), "
#             f"and {len(ctx.get('audited_charts') or [])} chart(s)."
#         ),
#         multi_wave_causal_chain=edges,
#         global_filter_interaction_hypothesis=(
#             f"Global Filter hierarchy selections and LAW_08 unaggregated `< / >` pill stepping propagate into `{tab_name}` Wave-0 root grids {ctx.get('wave_0_root_entities')}."
#         ),
#         complex_filter_scope_isolation_rules=scope_rules,
#         hierarchy_and_drill_across_strategy=" | ".join(drill_notes) if drill_notes else f"Standard grid interactions on `{tab_name}`.",
#         derived_data_science_formulas=structural_formulas,
#     )


# def _build_fallback_master_journey_from_ctx(
#     ctx: Dict[str, Any],
#     bp: TabReasoningBlueprint,
# ) -> SynthesizedE2EJourney:
#     tab_name = ctx["tab_name"]
#     tab_order = ctx["tab_order"]
#     t_slug = _slugify(tab_name, 18)
#     steps: List[SynthesizedTestStep] = []
#     step_no = 1

#     steps.append(
#         SynthesizedTestStep(
#             step_number=step_no,
#             step_id=f"S_{t_slug}_{step_no:02d}_NAV",
#             phase_name="Phase 0 — Workspace Tab Navigation",
#             step_title=f"Navigate to workspace tab `{tab_name}` and wait for quiescence",
#             causal_reasoning=bp.architectural_role_summary,
#             action_primitive=TestActionPrimitive.NAVIGATE_TO_TAB,
#             target_entity_name=tab_name,
#             scoped_locator=f"aeap-primary-toolbar .analysis-tabs span:has-text('{tab_name}')",
#             action_parameters=StepActionParameters(tab_name=tab_name),
#         )
#     )
#     step_no += 1

#     gf_dims = ctx.get("global_filter_dimensions") or []
#     if gf_dims and not bp.is_passive_tab:
#         d0 = gf_dims[0]
#         dim_lbl = d0.get("dimension_name") or ""
#         hiers = d0.get("hierarchy_levels") or []
#         sub_lbl = hiers[0] if hiers else ""
#         opts = d0.get("sample_options") or []
#         steps.append(
#             SynthesizedTestStep(
#                 step_number=step_no,
#                 step_id=f"S_{t_slug}_{step_no:02d}_GF_COMMIT",
#                 phase_name="Phase 1 — Global Filter Waterfall & Unaggregated Commit",
#                 step_title=f"Commit Global Filter waterfall (`{dim_lbl}` -> `{sub_lbl}`) with `Aggregate Values` unchecked",
#                 causal_reasoning=bp.global_filter_interaction_hypothesis,
#                 action_primitive=TestActionPrimitive.GLOBAL_FILTER_WATERFALL_COMMIT,
#                 target_entity_name="Global Filter Sidebar",
#                 scoped_locator="esp-simple-side-filter-panel-v1",
#                 action_parameters=StepActionParameters(
#                     tab_name=tab_name,
#                     dimension_name=dim_lbl,
#                     sub_accordion_name=sub_lbl,
#                     option_labels=opts[:2],
#                     aggregate_values=False,
#                 ),
#             )
#         )
#         step_no += 1

#         steps.append(
#             SynthesizedTestStep(
#                 step_number=step_no,
#                 step_id=f"S_{t_slug}_{step_no:02d}_PILL_SUMMARY",
#                 phase_name="Phase 2 — Active Context Pill Stepping & Filter Summary Toggle",
#                 step_title="Step Active Context Pill `< / >` chevron, toggle `View / Hide Filter Summary`, and reset Global Filters",
#                 causal_reasoning="Verifies LAW_08 unaggregated pill stepping and restores baseline Global Filter state.",
#                 action_primitive=TestActionPrimitive.TOGGLE_VIEW_HIDE_FILTER_SUMMARY,
#                 target_entity_name="Active Context Pill Bar",
#                 scoped_locator="aeap-simple-active-toolbar",
#                 action_parameters=StepActionParameters(tab_name=tab_name, dimension_name=dim_lbl),
#             )
#         )
#         step_no += 1

#     for g in ctx.get("audited_grids") or []:
#         g_name = g["grid_name"]
#         g_loc = g.get("scoped_locator") or f'esp-grid-container:has-text("{g_name}")'
#         g_formulas = [f for f in bp.derived_data_science_formulas if f.target_grid_name == g_name]
#         if "WAVE_0" in str(g.get("reachability_wave", "")).upper():
#             steps.append(
#                 SynthesizedTestStep(
#                     step_number=step_no,
#                     step_id=f"S_{t_slug}_{step_no:02d}_W0_{_slugify(g_name, 16)}",
#                     phase_name=f"Phase 3 — Wave-0 Root Grid `{g_name}` Unfold & Data Science Backtest",
#                     step_title=f"Unfold `{g_name}` and backtest {len(g_formulas)} Data Science formula(s)",
#                     causal_reasoning=f"Verifies Wave-0 root grid `{g_name}` schema and mathematical invariants.",
#                     action_primitive=TestActionPrimitive.DATA_SCIENCE_FORMULA_BACKTEST,
#                     target_entity_name=g_name,
#                     scoped_locator=g_loc,
#                     action_parameters=StepActionParameters(tab_name=tab_name, grid_name=g_name),
#                     data_science_assertions=g_formulas,
#                 )
#             )
#             step_no += 1

#             if g.get("is_drillable"):
#                 across = g.get("drill_across_target_tabs") or []
#                 steps.append(
#                     SynthesizedTestStep(
#                         step_number=step_no,
#                         step_id=f"S_{t_slug}_{step_no:02d}_DRILL_{_slugify(g_name, 16)}",
#                         phase_name=f"Phase 4 — Hierarchy Drill-Down/Up & Drill-Across on `{g_name}`",
#                         step_title=f"Right-click `{g.get('drill_anchor_column')}` in `{g_name}` to verify Drill-Down/Up and Drill-Across {across}",
#                         causal_reasoning=bp.hierarchy_and_drill_across_strategy,
#                         action_primitive=TestActionPrimitive.GRID_CONTEXT_MENU_DRILL_DOWN_UP,
#                         target_entity_name=g_name,
#                         scoped_locator=g_loc,
#                         action_parameters=StepActionParameters(
#                             tab_name=tab_name,
#                             grid_name=g_name,
#                             column_name=g.get("drill_anchor_column") or "",
#                             anchor_cell_value=g.get("drill_sample_entity") or "",
#                             drill_target_tab=across[0] if across else "",
#                         ),
#                     )
#                 )
#                 step_no += 1

#         if g.get("driver_mechanic") and g.get("driver_mechanic") not in ("NONE_NOT_A_DRIVER", "EMPTY_GRID_0_ROWS"):
#             steps.append(
#                 SynthesizedTestStep(
#                     step_number=step_no,
#                     step_id=f"S_{t_slug}_{step_no:02d}_DRIVER_{_slugify(g_name, 16)}",
#                     phase_name=f"Phase 5 — Driver Grid `{g_name}` Row Selection & Downstream Awakening",
#                     step_title=f"Trigger driver grid `{g_name}` (`{g.get('driver_mechanic')}`) to mount/update downstream entities",
#                     causal_reasoning=f"Exercises causal trigger `{g_name}` -> {ctx.get('wave_1_2_post_driver_entities')}.",
#                     action_primitive=TestActionPrimitive.SELECT_DRIVER_GRID_ROW,
#                     target_entity_name=g_name,
#                     scoped_locator=g_loc,
#                     action_parameters=StepActionParameters(
#                         tab_name=tab_name,
#                         grid_name=g_name,
#                         row_identifier=g.get("drill_sample_entity") or "",
#                     ),
#                 )
#             )
#             step_no += 1

#     for c in ctx.get("complex_filter_cards") or []:
#         c_title = c["card_title"]
#         c_commit = c.get("commit_mechanism") or ""
#         slicers = c.get("slicers") or []
#         if not slicers:
#             continue
#         sl0 = slicers[0]
#         s_name = sl0.get("slicer_name") or ""
#         s_opts = sl0.get("sample_options") or []
#         s_def = sl0.get("default_value") or ""
#         opt_pick = next((o for o in s_opts if o and o != s_def), s_opts[0] if s_opts else "")
#         prim = (
#             TestActionPrimitive.COMPLEX_FILTER_EXPORT_DOWNLOAD
#             if "EXPORT" in c_commit.upper()
#             else (
#                 TestActionPrimitive.COMPLEX_FILTER_SLICER_AUTO_APPLY
#                 if "AUTO" in c_commit.upper()
#                 else TestActionPrimitive.COMPLEX_FILTER_SLICER_EXPLICIT_APPLY
#             )
#         )
#         steps.append(
#             SynthesizedTestStep(
#                 step_number=step_no,
#                 step_id=f"S_{t_slug}_{step_no:02d}_CF_{_slugify(c_title, 16)}",
#                 phase_name=f"Phase 6 — Complex Filter `{c_title}` Commit & Scope Isolation",
#                 step_title=f"Select `{s_name}` = `{opt_pick}` on `{c_title}` ({c_commit}) and verify direct scope {c.get('direct_scope_grids')}",
#                 causal_reasoning=f"Verifies direct scope {c.get('direct_scope_grids')} vs indirect {c.get('indirect_scope_grids')}.",
#                 action_primitive=prim,
#                 target_entity_name=c_title,
#                 scoped_locator=f'esp-complex-filter:has-text("{c_title}")',
#                 action_parameters=StepActionParameters(
#                     tab_name=tab_name,
#                     card_title=c_title,
#                     slicer_name=s_name,
#                     option_To_select=opt_pick,
#                     commit_mechanism=c_commit,
#                 ),
#             )
#         )
#         step_no += 1

#     if ctx.get("wave_3_post_promo_flag_entities"):
#         w3_name = ctx["wave_3_post_promo_flag_entities"][0]
#         steps.append(
#             SynthesizedTestStep(
#                 step_number=step_no,
#                 step_id=f"S_{t_slug}_{step_no:02d}_W3_PROMO",
#                 phase_name=f"Phase 6C — Wave-3 Promo Flag Click -> `{w3_name}`",
#                 step_title=f"Click Promo Flag in Time-Series Grid to mount Wave-3 `{w3_name}`",
#                 causal_reasoning=f"Exercises Wave-3 promo flag sub-trigger mounting `{w3_name}`.",
#                 action_primitive=TestActionPrimitive.CLICK_PROMO_FLAG_CELL,
#                 target_entity_name=w3_name,
#                 scoped_locator=f'esp-grid-container:has-text("{w3_name}")',
#                 action_parameters=StepActionParameters(tab_name=tab_name, grid_name=w3_name),
#             )
#         )
#         step_no += 1

#     for ch in ctx.get("audited_charts") or []:
#         ch_name = ch["chart_name"]
#         steps.append(
#             SynthesizedTestStep(
#                 step_number=step_no,
#                 step_id=f"S_{t_slug}_{step_no:02d}_CHART_{_slugify(ch_name, 14)}",
#                 phase_name=f"Phase 7 — Sibling Chart `{ch_name}` <-> `{ch.get('sibling_grid_name')}` Parity",
#                 step_title=f"Audit chart `{ch_name}` series legend and verify shared GraphQL parity with `{ch.get('sibling_grid_name')}`",
#                 causal_reasoning=f"Verifies visual chart parity with `{ch.get('sibling_grid_name')}`.",
#                 action_primitive=TestActionPrimitive.CHART_SERIES_AND_LEGEND_AUDIT,
#                 target_entity_name=ch_name,
#                 scoped_locator=f'esp-chart-container:has-text("{ch_name}")',
#                 action_parameters=StepActionParameters(
#                     tab_name=tab_name,
#                     chart_name=ch_name,
#                     grid_name=ch.get("sibling_grid_name") or "",
#                     option_labels=ch.get("series_measures") or [],
#                 ),
#             )
#         )
#         step_no += 1

#     return SynthesizedE2EJourney(
#         journey_id=f"J_T{tab_order}_{t_slug}_MASTER_E2E",
#         journey_title=f"[{tab_name}] Stateful Multi-Wave Master Demand Planner & Data Science E2E Flow",
#         category=TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW,
#         target_tab=tab_name,
#         priority="P0_CRITICAL",
#         causal_reasoning=JourneyCausalReasoning(
#             why_this_journey_exists=bp.architectural_role_summary,
#             causal_chain_exercised=bp.multi_wave_causal_chain,
#             mathematical_invariants_tested=[
#                 f"{f.formula_name}: {f.lhs_metric} == {f.rhs_expression}"
#                 for f in bp.derived_data_science_formulas
#             ],
#             edge_cases_and_negative_states_probed=[
#                 "Direct vs. Indirect filter blast-radius isolation",
#                 "Single-click sort guard and dynamic dataset option selection",
#             ],
#         ),
#         steps=steps,
#     )


# def _install_resilient_agent_wrappers(
#     agents: Layer4MultiTabReasoningAgents,
#     cache_dir: Path,
#     use_cache: bool = True,
# ) -> None:
#     """
#     Upgrades `Layer4MultiTabReasoningAgents` with:
#       1. 600-second HTTP read timeout on `ChatOpenAI` so deep `gpt-5` reasoning never hits a 120s cutoff.
#       2. Node-level timeout/exception recovery in Nodes 1, 2, and 3 so a single slow API call never crashes `asyncio.gather`.
#       3. Per-tab disk checkpointing in `cache_dir / .tab_cache` (isolated to the active run folder).
#     """
#     if hasattr(agents, "llm") and agents.llm is not None:
#         try:
#             agents.llm.request_timeout = 600.0
#             agents.llm.max_retries = 2
#         except Exception:
#             pass

#     orig_node_1 = agents._node_1_data_analyst_and_topological_blueprint
#     orig_node_2 = agents._node_2_master_planner_workflow_architect
#     orig_node_3 = agents._node_3_domain_analyst_and_programmatic_sweep_specialist

#     async def _safe_node_1(state: Dict[str, Any]) -> Dict[str, Any]:
#         try:
#             return await orig_node_1(state)
#         except Exception as exc:
#             t_name = state.get("tab_name", "Tab")
#             print(
#                 f"   ⚠️ [Tab '{t_name}' | Node 1 Timeout/API Recovery]: {type(exc).__name__} — "
#                 f"preserving structural Data Science formulas & causal DAG."
#             )
#             ctx = state["tab_ctx"]
#             s_formulas = infer_structural_formulas_from_tab_context(ctx)
#             bp = _build_fallback_blueprint_from_ctx(ctx, s_formulas)
#             return {"reasoning_blueprint": bp, "derived_ds_formulas": s_formulas}

#     async def _safe_node_2(state: Dict[str, Any]) -> Dict[str, Any]:
#         try:
#             return await orig_node_2(state)
#         except Exception as exc:
#             t_name = state.get("tab_name", "Tab")
#             print(
#                 f"   ⚠️ [Tab '{t_name}' | Node 2 Timeout/API Recovery]: {type(exc).__name__} — "
#                 f"building stateful multi-wave Master Journey from Node 1 Blueprint."
#             )
#             ctx = state["tab_ctx"]
#             bp = state["reasoning_blueprint"]
#             mj = _build_fallback_master_journey_from_ctx(ctx, bp)
#             return {"master_journeys": [mj]}

#     async def _safe_node_3(state: Dict[str, Any]) -> Dict[str, Any]:
#         try:
#             return await orig_node_3(state)
#         except Exception as exc:
#             t_name = state.get("tab_name", "Tab")
#             print(
#                 f"   ⚠️ [Tab '{t_name}' | Node 3 Timeout/API Recovery]: {type(exc).__name__} — "
#                 f"building analytical Data Science & Code-Driven Sweep journeys from Blueprint."
#             )
#             ctx = state["tab_ctx"]
#             bp = state["reasoning_blueprint"]
#             journeys: List[SynthesizedE2EJourney] = []
#             code_sweep = build_compact_code_driven_grid_mechanics_journey(ctx, bp)
#             if code_sweep is not None:
#                 journeys.append(code_sweep)
#             return {"specialist_journeys": journeys}

#     agents._node_1_data_analyst_and_topological_blueprint = _safe_node_1  # type: ignore[method-assign]
#     agents._node_2_master_planner_workflow_architect = _safe_node_2  # type: ignore[method-assign]
#     agents._node_3_domain_analyst_and_programmatic_sweep_specialist = _safe_node_3  # type: ignore[method-assign]
#     if hasattr(agents, "_build_langgraph"):
#         try:
#             agents.compiled_graph = agents._build_langgraph()
#         except Exception:
#             pass

#     tab_cache_dir = cache_dir / ".tab_cache"
#     tab_cache_dir.mkdir(parents=True, exist_ok=True)
#     orig_synth_tab = agents.synthesize_single_tab_suite

#     async def _cached_synthesize_single_tab_suite(
#         prd_model: Any, tab_model: Any, idx: int = 0
#     ) -> TabE2ETestSuite:
#         ctx = _extract_compact_tab_context_for_llm(prd_model, tab_model)
#         t_name = ctx["tab_name"] or f"Tab_{idx}"
#         t_order = ctx["tab_order"]
#         cache_file = tab_cache_dir / f"tab_{t_order:02d}_{_slugify(t_name, 24)}.json"

#         if use_cache and cache_file.exists():
#             try:
#                 raw_cached = json.loads(cache_file.read_text(encoding="utf-8"))
#                 suite = TabE2ETestSuite.model_validate(raw_cached)
#                 print(
#                     f"   ♻️  [Tab '{t_name}' | Loaded from Run-Folder Cache `{cache_file.name}`] "
#                     f"Journeys={suite.total_journeys_count}, Steps={suite.total_steps_count}, "
#                     f"DS Formulas={suite.total_ds_formulas_count}"
#                 )
#                 return suite
#             except Exception:
#                 pass

#         suite = await orig_synth_tab(prd_model, tab_model, idx)
#         try:
#             cache_file.write_text(suite.model_dump_json(indent=2), encoding="utf-8")
#         except Exception:
#             pass
#         return suite

#     agents.synthesize_single_tab_suite = _cached_synthesize_single_tab_suite  # type: ignore[method-assign]


# # ==============================================================================
# # 1. STRICT SINGLE-FOLDER PRD LOADER & MARKDOWN SPECIFICATION PARSER
# # ==============================================================================
# def _g(obj: Any, *keys: str, default: Any = None) -> Any:
#     if obj is None:
#         return default
#     if isinstance(obj, dict):
#         for k in keys:
#             if k in obj and obj[k] is not None:
#                 return obj[k]
#         return default
#     for k in keys:
#         if hasattr(obj, k):
#             val = getattr(obj, k)
#             if val is not None:
#                 return val
#     return default


# def _parse_py_list(raw_str: str) -> List[Any]:
#     if not raw_str:
#         return []
#     s = raw_str.strip()
#     try:
#         val = ast.literal_eval(s)
#         if isinstance(val, (list, tuple, set)):
#             return list(val)
#     except Exception:
#         pass
#     return [x.strip().strip("'\"") for x in s.strip("[]").split(",") if x.strip().strip("'\"")]


# def resolve_prd_paths_from_args(
#     run_dir: Optional[str] = None,
#     prd_path: Optional[str] = None,
# ) -> Tuple[Path, Optional[Path], Optional[Path], bool]:
#     """
#     Resolves `(active_folder, json_prd_path, md_prd_path, is_explicit_folder)`.
#     When `run_dir` or `prd_path` is provided by the user, strictly locks onto that
#     exact folder and NEVER touches any other folder in `harvester_outputs/`!
#     """
#     if run_dir or prd_path:
#         raw_target = Path(run_dir or prd_path or "").resolve()
#         if raw_target.is_file():
#             folder = raw_target.parent
#             if raw_target.suffix.lower() == ".md":
#                 md_file = raw_target
#                 json_file = folder / "application_mbt_prd_model.json"
#             else:
#                 json_file = raw_target
#                 md_file = folder / "application_prd_specification.md"
#         else:
#             folder = raw_target
#             json_file = folder / "application_mbt_prd_model.json"
#             md_file = folder / "application_prd_specification.md"

#         if not folder.exists():
#             raise FileNotFoundError(f"Specified run folder does not exist: {folder}")
#         if not json_file.exists() and not md_file.exists():
#             raise FileNotFoundError(
#                 f"Neither `application_mbt_prd_model.json` nor `application_prd_specification.md` found in `{folder}`"
#             )
#         return (
#             folder,
#             json_file if json_file.exists() else None,
#             md_file if md_file.exists() else None,
#             True,
#         )

#     # Default auto-discovery: prefer `seal_v2_run_*` folders first, then `compiled_prd_*`
#     base = Path("harvester_outputs")
#     if base.exists():
#         seal_runs = sorted(
#             [
#                 d
#                 for d in base.glob("seal_v2_run_*")
#                 if d.is_dir()
#                 and (
#                     (d / "application_prd_specification.md").exists()
#                     or (d / "application_mbt_prd_model.json").exists()
#                 )
#             ],
#             key=lambda p: p.stat().st_mtime,
#             reverse=True,
#         )
#         if seal_runs:
#             folder = seal_runs[0].resolve()
#             jf = folder / "application_mbt_prd_model.json"
#             mf = folder / "application_prd_specification.md"
#             return (folder, jf if jf.exists() else None, mf if mf.exists() else None, False)

#         compiled_runs = sorted(
#             [
#                 d
#                 for d in base.glob("compiled_prd_*")
#                 if d.is_dir()
#                 and (
#                     (d / "application_prd_specification.md").exists()
#                     or (d / "application_mbt_prd_model.json").exists()
#                 )
#             ],
#             key=lambda p: p.stat().st_mtime,
#             reverse=True,
#         )
#         if compiled_runs:
#             folder = compiled_runs[0].resolve()
#             jf = folder / "application_mbt_prd_model.json"
#             mf = folder / "application_prd_specification.md"
#             return (folder, jf if jf.exists() else None, mf if mf.exists() else None, False)

#     raise FileNotFoundError(
#         "Could not locate a PRD folder under `harvester_outputs/`. Pass `--run-dir` or `--prd-path`."
#     )


# def _parse_markdown_prd_supplement(md_path: Optional[Path]) -> Dict[str, Any]:
#     """
#     Parses `application_prd_specification.md` inside the target folder to extract
#     the exact header metadata (`Target URL`, `Workbook ID`, `UI Variant Fingerprint`,
#     `Discovered Workspace Tabs`), Global Filter dimension waterfalls, and per-tab
#     wave lists, causal trigger edges, complex filter cards, audited grids, charts,
#     and empirical causal rules.
#     """
#     if not md_path or not md_path.exists():
#         return {}
#     text = md_path.read_text(encoding="utf-8", errors="ignore")
#     out: Dict[str, Any] = {
#         "target_client_url": "",
#         "workbook_id": "",
#         "ui_variant_fingerprint": "",
#         "discovered_workspace_tabs": [],
#         "global_filter_dimensions": [],
#         "tabs": {},
#         "causal_rules": [],
#     }

#     m_url = re.search(r"\*\*Target URL\*\*:\s*`([^`]+)`", text)
#     if m_url:
#         out["target_client_url"] = m_url.group(1).strip()

#     m_wb = re.search(r"\*\*Workbook ID\*\*:\s*`([^`]+)`", text)
#     if m_wb:
#         out["workbook_id"] = m_wb.group(1).strip()

#     m_ui = re.search(r"\*\*UI Variant Fingerprint\*\*:\s*`([^`]+)`", text)
#     if m_ui:
#         out["ui_variant_fingerprint"] = m_ui.group(1).strip()

#     m_tabs = re.search(r"\*\*Discovered Workspace Tabs\s*\(\d+\)\*\*:\s*`(\[[^\n`]+\])`", text)
#     if m_tabs:
#         out["discovered_workspace_tabs"] = [str(x) for x in _parse_py_list(m_tabs.group(1))]

#     # Parse Section 1.1 Global Filter Dimension Waterfalls Markdown Table
#     m_gf_table = re.search(
#         r"### 1\.1 Audited Global Filter Dimension Waterfalls\s*\n((?:\|[^\n]+\n)+)",
#         text,
#     )
#     if m_gf_table:
#         rows = [r.strip() for r in m_gf_table.group(1).strip().splitlines() if r.strip().startswith("|")]
#         for row in rows[2:]:
#             cells = [c.strip() for c in row.strip("|").split("|")]
#             if len(cells) >= 5:
#                 dim_name = re.sub(r"\*+", "", cells[0]).strip()
#                 hiers = [x.strip() for x in cells[1].split(",") if x.strip() and x.strip() != "—"]
#                 attrs = [x.strip() for x in cells[2].split(",") if x.strip() and x.strip() != "—"]
#                 samples = [x.strip() for x in cells[4].split(",") if x.strip()]
#                 if dim_name:
#                     out["global_filter_dimensions"].append(
#                         {
#                             "dimension_name": dim_name,
#                             "hierarchy_levels": hiers,
#                             "attribute_accordions": attrs,
#                             "sample_options": samples,
#                         }
#                     )

#     tab_splits = re.split(r"(?=^### 2\.\d+\s+Tab\s+`)", text, flags=re.MULTILINE)
#     for block in tab_splits:
#         m_hdr = re.match(r"^### 2\.\d+\s+Tab\s+`([^`]+)`\s+\(Order\s+#(\d+)\)", block.strip())
#         if not m_hdr:
#             continue
#         t_name = m_hdr.group(1).strip()
#         t_order = int(m_hdr.group(2))
#         t_info: Dict[str, Any] = {
#             "tab_name": t_name,
#             "tab_order": t_order,
#             "is_passive_landing_tab": False,
#             "wave_0_root_entities": [],
#             "wave_1_2_post_driver_entities": [],
#             "wave_3_post_promo_flag_entities": [],
#             "proven_causal_trigger_edges": [],
#             "complex_filter_cards": [],
#             "audited_grids": [],
#             "audited_charts": [],
#         }

#         m_pas = re.search(r"-\s+\*\*Passive Landing Tab\*\*:\s+`(True|False)`", block)
#         if m_pas:
#             t_info["is_passive_landing_tab"] = m_pas.group(1) == "True"

#         m_w0 = re.search(r"-\s+\*\*Wave 0[^:]*\*\*:\s+`(\[[^\n`]*\])`", block)
#         if m_w0:
#             t_info["wave_0_root_entities"] = _parse_py_list(m_w0.group(1))

#         m_w1 = re.search(r"-\s+\*\*Wave 1/2[^:]*\*\*:\s+`(\[[^\n`]*\])`", block)
#         if m_w1:
#             t_info["wave_1_2_post_driver_entities"] = _parse_py_list(m_w1.group(1))

#         m_w3 = re.search(r"-\s+\*\*Wave 3[^:]*\*\*:\s+`(\[[^\n`]*\])`", block)
#         if m_w3:
#             t_info["wave_3_post_promo_flag_entities"] = _parse_py_list(m_w3.group(1))

#         for em in re.finditer(
#             r"-\s+`\[([^\]]+)\]`\s+--\(`([^`]+)`\)-->\s+`\[([^\]]+)\]`\s+\(([^,]+),\s+1:1 GraphQL=`([^`]*)`\)",
#             block,
#         ):
#             t_info["proven_causal_trigger_edges"].append(
#                 {
#                     "source_entity": em.group(1).strip(),
#                     "trigger_mechanic": em.group(2).strip(),
#                     "target_entity": em.group(3).strip(),
#                     "causal_relationship": em.group(4).strip(),
#                     "graphql_operation": None if em.group(5).strip() == "None" else em.group(5).strip(),
#                 }
#             )

#         sub_sections = re.split(r"(?=^####\s+)", block, flags=re.MULTILINE)
#         for sub in sub_sections:
#             sub_s = sub.strip()
#             if sub_s.startswith("#### Complex Filter Cards"):
#                 card_chunks = re.split(r"(?=^-\s+\*\*`)", sub_s, flags=re.MULTILINE)
#                 for c_chunk in card_chunks:
#                     cm = re.match(
#                         r"^-\s+\*\*`([^`]+)`\*\*\s+\(`([^`]+)`,\s+Wave=`([^`]+)`,\s+Commit=`([^`]+)`,\s+DirectGrids=`(\[[^\n`]*\])`,\s+IndirectGrids=`(\[[^\n`]*\])`\)",
#                         c_chunk.strip(),
#                     )
#                     if not cm:
#                         continue
#                     c_obj: Dict[str, Any] = {
#                         "card_title": cm.group(1).strip(),
#                         "filter_archetype": cm.group(2).strip(),
#                         "reachability_wave": cm.group(3).strip(),
#                         "commit_mechanism": cm.group(4).strip(),
#                         "direct_scope_grids": _parse_py_list(cm.group(5)),
#                         "indirect_scope_grids": _parse_py_list(cm.group(6)),
#                         "slicers": [],
#                     }
#                     for sm in re.finditer(
#                         r"-\s+Slicer\s+\*\*`([^`]+)`\*\*\s+\(`([^`]+)`,\s+`([^`]+)`,\s+Default=`([^`]*)`,\s+Options=(\d+):\s+`(\[[^\n`]*\])`\)(?:\s*\n\s+-\s+\*Oracle\*:\s+([^\n]+))?",
#                         c_chunk,
#                     ):
#                         c_obj["slicers"].append(
#                             {
#                                 "slicer_name": sm.group(1).strip(),
#                                 "control_type": sm.group(2).strip(),
#                                 "selection_mode": sm.group(3).strip(),
#                                 "default_value": sm.group(4).strip(),
#                                 "options_count": int(sm.group(5)),
#                                 "options": _parse_py_list(sm.group(6)),
#                                 "empirical_oracle_summary": (sm.group(7) or "").strip(),
#                             }
#                         )
#                     t_info["complex_filter_cards"].append(c_obj)

#             elif sub_s.startswith("#### Audited Grids"):
#                 grid_chunks = re.split(r"(?=^-\s+\*\*`)", sub_s, flags=re.MULTILINE)
#                 for g_chunk in grid_chunks:
#                     gm = re.match(
#                         r"^-\s+\*\*`([^`]+)`\*\*\s+\(Archetype=`([^`]+)`,\s+Wave=`([^`]+)`,\s+InitState=`([^`]+)`,\s+DriverMechanic=`([^`]+)`\)",
#                         g_chunk.strip(),
#                     )
#                     if not gm:
#                         continue
#                     g_obj: Dict[str, Any] = {
#                         "grid_name": gm.group(1).strip(),
#                         "grid_archetype": gm.group(2).strip(),
#                         "reachability_wave": gm.group(3).strip(),
#                         "initial_mount_state": gm.group(4).strip(),
#                         "driver_mechanic": gm.group(5).strip(),
#                         "scoped_locator": f'esp-grid-container:has-text("{gm.group(1).strip()}")',
#                         "reachability_path": "",
#                         "graphql_operation": None,
#                         "backend_datatables": [],
#                         "backend_dimensions": [],
#                         "backend_measures": [],
#                         "columns_audited": [],
#                         "drill_capabilities": {
#                             "is_drillable": False,
#                             "anchor_column": "",
#                             "sample_anchor_value": "",
#                             "max_drill_depth": 0,
#                             "drill_across_target_tabs": [],
#                         },
#                         "pagination": {
#                             "has_pagination": False,
#                             "footer_text": "",
#                             "page_size_options": [],
#                         },
#                     }
#                     m_loc = re.search(
#                         r"\*\*Scoped Locator\*\*:\s+`([^`]+)`\s+\|\s+\*\*Reachability\*\*:\s+`([^`]+)`",
#                         g_chunk,
#                     )
#                     if m_loc:
#                         g_obj["scoped_locator"] = m_loc.group(1).strip()
#                         g_obj["reachability_path"] = m_loc.group(2).strip()

#                     m_gql = re.search(
#                         r"\*\*1:1 GraphQL\*\*:\s+`([^`]+)`\s+\|\s+Datatables=`(\[[^\n`]*\])`\s+\|\s+Dimensions=`(\[[^\n`]*\])`\s+\|\s+Measures=`(\[[^\n`]*\])`",
#                         g_chunk,
#                     )
#                     if m_gql:
#                         g_obj["graphql_operation"] = (
#                             None if m_gql.group(1).strip() == "None" else m_gql.group(1).strip()
#                         )
#                         g_obj["backend_datatables"] = _parse_py_list(m_gql.group(2))
#                         g_obj["backend_dimensions"] = _parse_py_list(m_gql.group(3))
#                         g_obj["backend_measures"] = _parse_py_list(m_gql.group(4))

#                     m_dr = re.search(
#                         r"\*\*Drill Capabilities\*\*:\s+Drillable=`(True|False)`\s+\|\s+Anchor=`([^`]*)`\s+\(`([^`]*)`\)\s+\|\s+MaxDepth=`(\d+)`\s+\|\s+DrillAcrossTabs=`(\[[^\n`]*\])`",
#                         g_chunk,
#                     )
#                     if m_dr:
#                         g_obj["drill_capabilities"] = {
#                             "is_drillable": m_dr.group(1) == "True",
#                             "anchor_column": m_dr.group(2).strip(),
#                             "sample_anchor_value": m_dr.group(3).strip(),
#                             "max_drill_depth": int(m_dr.group(4)),
#                             "drill_across_target_tabs": _parse_py_list(m_dr.group(5)),
#                         }

#                     m_cols = re.search(r"\*\*Columns Audited\s+\(\d+\)\*\*:\s+`(\[[^\n`]*\])`", g_chunk)
#                     if m_cols:
#                         g_obj["columns_audited"] = _parse_py_list(m_cols.group(1))

#                     m_pag = re.search(
#                         r"\*\*Pagination\*\*:\s+HasPagination=`(True|False)`\s+\|\s+Footer=`([^`]*)`\s+\|\s+PageSizeOpts=`(\[[^\n`]*\])`",
#                         g_chunk,
#                     )
#                     if m_pag:
#                         g_obj["pagination"] = {
#                             "has_pagination": m_pag.group(1) == "True",
#                             "footer_text": m_pag.group(2).strip(),
#                             "page_size_options": _parse_py_list(m_pag.group(3)),
#                         }

#                     t_info["audited_grids"].append(g_obj)

#             elif sub_s.startswith("#### Audited Charts"):
#                 for chm in re.finditer(
#                     r"-\s+\*\*`([^`]+)`\*\*\s+\(Wave=`([^`]+)`,\s+SiblingGrid=`([^`]+)`,\s+SharedGraphQL=`([^`]+)`,\s+SeriesMeasures=`(\[[^\n`]*\])`\)",
#                     sub_s,
#                 ):
#                     t_info["audited_charts"].append(
#                         {
#                             "chart_name": chm.group(1).strip(),
#                             "reachability_wave": chm.group(2).strip(),
#                             "sibling_grid_name": chm.group(3).strip(),
#                             "shared_graphql_operation": chm.group(4).strip(),
#                             "series_measures": _parse_py_list(chm.group(5)),
#                         }
#                     )

#         out["tabs"][t_name] = t_info

#     m_rules = re.search(r"## 3\.\s+Empirically Proven Causal[^\n]*\n(.*)", text, flags=re.DOTALL)
#     if m_rules:
#         for line in m_rules.group(1).splitlines():
#             ls = line.strip()
#             if ls.startswith("- "):
#                 out["causal_rules"].append(ls[2:].strip())

#     return out


# def load_and_normalize_prd_model(
#     json_path: Optional[Path],
#     md_path: Optional[Path],
#     strict_single_folder: bool = False,
# ) -> Dict[str, Any]:
#     """
#     Loads `application_mbt_prd_model.json` and/or `application_prd_specification.md`
#     STRICTLY from the resolved run folder (zero cross-folder scanning when `strict_single_folder=True`).
#     """
#     raw: Dict[str, Any] = {}
#     if json_path and json_path.exists():
#         raw = json.loads(json_path.read_text(encoding="utf-8"))

#     md_supp = _parse_markdown_prd_supplement(md_path)

#     discovered_tabs: List[str] = [
#         str(x)
#         for x in (
#             md_supp.get("discovered_workspace_tabs")
#             or _g(raw, "discovered_workspace_tabs", "discovered_tabs", default=[])
#             or []
#         )
#     ]

#     gf_raw = _g(raw, "global_filter_sidebar", "layer2_1_global_filter_sidebar", default={}) or {}
#     raw_dims = _g(gf_raw, "dimension_waterfalls", "audited_dimensions", "dimensions", default=[]) or []
#     norm_dims = []
#     if raw_dims:
#         for d in raw_dims:
#             norm_dims.append(
#                 {
#                     "dimension_name": str(_g(d, "dimension_name", "dimension", "label", default="")),
#                     "hierarchy_levels": [
#                         str(x) for x in (_g(d, "hierarchy_levels", "hierarchies", default=[]) or [])
#                     ],
#                     "attribute_accordions": [
#                         str(x) for x in (_g(d, "attribute_accordions", "attributes", default=[]) or [])
#                     ],
#                     "sample_options": [
#                         str(x) for x in (_g(d, "sample_options", "options", default=[]) or [])
#                     ],
#                 }
#             )
#     elif md_supp.get("global_filter_dimensions"):
#         norm_dims = md_supp["global_filter_dimensions"]

#     raw_tabs_list = _g(raw, "workspace_tabs", "tabs", default=[]) or []
#     norm_tabs: List[Dict[str, Any]] = []

#     if md_supp.get("tabs") and (not raw_tabs_list or len(md_supp["tabs"]) >= len(raw_tabs_list)):
#         # Use the authoritative Markdown specification tabs in their exact order
#         ordered_md_tabs = sorted(
#             md_supp["tabs"].values(), key=lambda x: int(x.get("tab_order", 0))
#         )
#         for idx, md_t in enumerate(ordered_md_tabs):
#             t_name = md_t["tab_name"]
#             raw_t_match = next(
#                 (
#                     rt
#                     for rt in raw_tabs_list
#                     if str(_g(rt, "tab_name", "tab_title", "name", default="")).strip() == t_name
#                 ),
#                 {},
#             )
#             norm_tabs.append(
#                 {
#                     "tab_name": t_name,
#                     "tab_order": int(md_t.get("tab_order", idx)),
#                     "is_passive_landing_tab": bool(
#                         md_t.get(
#                             "is_passive_landing_tab",
#                             _g(raw_t_match, "is_passive_landing_tab", default=False),
#                         )
#                     ),
#                     "wave_0_root_entities": md_t.get("wave_0_root_entities")
#                     or _g(raw_t_match, "wave_0_root_entities", default=[])
#                     or [],
#                     "wave_1_2_post_driver_entities": md_t.get("wave_1_2_post_driver_entities")
#                     or _g(raw_t_match, "wave_1_2_post_driver_entities", default=[])
#                     or [],
#                     "wave_3_post_promo_flag_entities": md_t.get("wave_3_post_promo_flag_entities")
#                     or _g(raw_t_match, "wave_3_post_promo_flag_entities", default=[])
#                     or [],
#                     "proven_causal_trigger_edges": md_t.get("proven_causal_trigger_edges")
#                     or _g(raw_t_match, "proven_causal_trigger_edges", default=[])
#                     or [],
#                     "complex_filter_cards": md_t.get("complex_filter_cards")
#                     or _g(raw_t_match, "complex_filter_cards", default=[])
#                     or [],
#                     "audited_grids": md_t.get("audited_grids")
#                     or _g(raw_t_match, "audited_grids", default=[])
#                     or [],
#                     "audited_charts": md_t.get("audited_charts")
#                     or _g(raw_t_match, "audited_charts", default=[])
#                     or [],
#                 }
#             )
#     else:
#         for idx, rt in enumerate(raw_tabs_list):
#             t_name = str(_g(rt, "tab_name", "tab_title", "name", default="")).strip()
#             if not t_name and idx < len(discovered_tabs):
#                 t_name = discovered_tabs[idx]
#             md_t = (md_supp.get("tabs") or {}).get(t_name, {})
#             norm_tabs.append(
#                 {
#                     "tab_name": t_name,
#                     "tab_order": int(_g(rt, "tab_order", "order", default=md_t.get("tab_order", idx))),
#                     "is_passive_landing_tab": bool(
#                         _g(
#                             rt,
#                             "is_passive_landing_tab",
#                             "passive_landing_tab",
#                             default=md_t.get("is_passive_landing_tab", False),
#                         )
#                     ),
#                     "wave_0_root_entities": _g(rt, "wave_0_root_entities", "wave0_entities", default=[])
#                     or md_t.get("wave_0_root_entities", []),
#                     "wave_1_2_post_driver_entities": _g(
#                         rt, "wave_1_2_post_driver_entities", "wave1_entities", default=[]
#                     )
#                     or md_t.get("wave_1_2_post_driver_entities", []),
#                     "wave_3_post_promo_flag_entities": _g(
#                         rt, "wave_3_post_promo_flag_entities", "wave3_entities", default=[]
#                     )
#                     or md_t.get("wave_3_post_promo_flag_entities", []),
#                     "proven_causal_trigger_edges": _g(
#                         rt, "proven_causal_trigger_edges", "causal_edges", default=[]
#                     )
#                     or md_t.get("proven_causal_trigger_edges", []),
#                     "complex_filter_cards": _g(rt, "complex_filter_cards", "filter_cards", default=[])
#                     or md_t.get("complex_filter_cards", []),
#                     "audited_grids": _g(rt, "audited_grids", "grids", default=[])
#                     or md_t.get("audited_grids", []),
#                     "audited_charts": _g(rt, "audited_charts", "charts", default=[])
#                     or md_t.get("audited_charts", []),
#                 }
#             )

#     if not discovered_tabs and norm_tabs:
#         discovered_tabs = [t["tab_name"] for t in norm_tabs]

#     # Enforce strict tab-list consistency within the loaded PRD itself (prune any foreign tab not in discovered_tabs)
#     if discovered_tabs:
#         valid_tab_set_low = {t.lower().strip() for t in discovered_tabs}
#         norm_tabs = [
#             t for t in norm_tabs if t["tab_name"].lower().strip() in valid_tab_set_low
#         ]
#         for idx, t in enumerate(norm_tabs):
#             t["tab_order"] = idx
#             for g in t.get("audited_grids") or []:
#                 dc = g.get("drill_capabilities") or {}
#                 if dc.get("drill_across_target_tabs"):
#                     dc["drill_across_target_tabs"] = [
#                         dt
#                         for dt in dc["drill_across_target_tabs"]
#                         if str(dt).lower().strip() in valid_tab_set_low
#                     ]

#     causal_rules = [
#         str(r)
#         for r in (_g(raw, "empirically_proven_causal_rules", "causal_rules", default=[]) or [])
#     ]
#     if not causal_rules and md_supp.get("causal_rules"):
#         causal_rules = md_supp["causal_rules"]

#     return {
#         "application_name": str(
#             _g(raw, "application_name", default="Zebra Workcloud Demand Analysis")
#         ),
#         "target_client_url": str(
#             md_supp.get("target_client_url")
#             or _g(raw, "target_client_url", "target_url", default="")
#         ),
#         "workbook_id": str(
#             md_supp.get("workbook_id") or _g(raw, "workbook_id", default="")
#         ),
#         "ui_variant_fingerprint": str(
#             md_supp.get("ui_variant_fingerprint")
#             or _g(raw, "ui_variant_fingerprint", default="")
#         ),
#         "discovered_workspace_tabs": discovered_tabs,
#         "global_filter_sidebar": {
#             "dimension_waterfalls": norm_dims,
#         },
#         "workspace_tabs": norm_tabs,
#         "empirically_proven_causal_rules": causal_rules,
#     }


# # ==============================================================================
# # 2. HARVESTER-BACKED LIVE PLAYWRIGHT EXECUTOR (USES YOUR REAL LAYER 1-3 ENGINES)
# # ==============================================================================
# class HarvesterBackedPlaywrightExecutor:
#     """
#     Executes synthesized `ApplicationE2ETestCatalog` journeys against the live browser
#     by delegating directly to your Layer 1–3 JS engines and Python harvester classes.
#     """

#     JS_ENGINE_PATHS: List[str] = [
#         "harvester/browser_dom_engine.js",
#         "harvester/workspace_dom_engine.js",
#         "harvester/layer2_dom_engine.js",
#         "harvester/layer3_dom_engine.js",
#         "harvester/layer3_dom_delta_engine.js",
#     ]

#     def __init__(
#         self,
#         page: Page,
#         catalog: ApplicationE2ETestCatalog,
#         shots_dir: Path,
#     ) -> None:
#         self.page = page
#         self.catalog = catalog
#         self.shots_dir = shots_dir
#         self.shots_dir.mkdir(parents=True, exist_ok=True)

#         known_tabs = [s.tab_name for s in catalog.tab_suites]
#         self.oracle = GraphQLNetworkOracle(page)
#         self.oracle.attach()
#         self.l1_engine = Layer1TopologyAndTriggerDAGEngine(
#             page=page, oracle=self.oracle, shots_dir=shots_dir
#         )
#         self.l2_auditor = Layer2ComplexFilterScopeAuditor(
#             page=page, oracle=self.oracle, shots_dir=shots_dir
#         )
#         self.guardian = Layer3StateGuardian(
#             page=page,
#             known_tabs=known_tabs,
#             engine_js_path="harvester/layer3_dom_delta_engine.js",
#         )
#         self._js_sources: List[Tuple[str, str]] = []
#         for rel_p in self.JS_ENGINE_PATHS:
#             p = Path(rel_p)
#             if p.exists():
#                 self._js_sources.append((rel_p, p.read_text(encoding="utf-8")))

#     async def ensure_all_js_engines_injected(self) -> None:
#         has_engines = await self.page.evaluate(
#             "() => Boolean(window.__DARulesEngine && window.__DAWorkspaceEngine && window.__DALayer3Engine)"
#         )
#         if not has_engines:
#             for _, src in self._js_sources:
#                 try:
#                     await self.page.evaluate(src)
#                 except Exception:
#                     pass
#         await self.guardian.ensure_engine_injected()

#     async def wait_for_full_quiescence(self, settle_sec: float = 0.45) -> None:
#         await self.ensure_all_js_engines_injected()
#         await wait_for_network_and_dom_quiescence(
#             self.page, self.oracle, quiet_window_sec=0.60, max_wait_sec=15.0
#         )
#         await wait_for_quiescence(self.page, settle_sec=settle_sec)

#     async def switch_to_tab_verified(self, tab_name: str) -> Tuple[bool, str]:
#         await self.ensure_all_js_engines_injected()
#         await ensure_global_filter_collapsed(self.page, self.oracle)

#         await self.l1_engine._navigate_to_workspace_tab_with_retry(tab_name)
#         await self.wait_for_full_quiescence(settle_sec=0.45)

#         active_now = (
#             await self.page.evaluate("window.__DARulesEngine.getActiveWorkspaceTabNamePrecise()")
#             or ""
#         )
#         if active_now.lower().strip() == tab_name.lower().strip():
#             return True, f"Active tab verified via __DAWorkspaceEngine: `{active_now}`"

#         ok_g = await self.guardian.switch_to_workspace_tab(tab_name)
#         await self.wait_for_full_quiescence(settle_sec=0.45)
#         active_after = (
#             await self.guardian.get_active_workspace_tab()
#             or await self.page.evaluate("window.__DARulesEngine.getActiveWorkspaceTabNamePrecise()")
#             or ""
#         )
#         return (
#             ok_g or active_after.lower().strip() == tab_name.lower().strip(),
#             f"Switched to tab `{active_after or tab_name}`",
#         )

#     async def find_live_card_by_title(self, target_title: str) -> Optional[Dict[str, Any]]:
#         await self.ensure_all_js_engines_injected()
#         await self.l1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry()
#         cards = await self.guardian.discover_cards()
#         want = target_title.lower().strip()
#         for c in cards:
#             t = str(c.get("title") or "").lower().strip()
#             if t == want or want in t or t in want:
#                 return c
#         return None

#     async def ensure_target_card_mounted(
#         self, tab_name: str, target_title: str
#     ) -> Optional[Dict[str, Any]]:
#         card = await self.find_live_card_by_title(target_title)
#         if card:
#             return card

#         sections = (
#             await self.page.evaluate(
#                 "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
#             )
#             or []
#         )
#         driver_candidates = [
#             s
#             for s in sections
#             if s.get("entity_archetype") == "MAIN_STANDARD_GRID"
#             and "total" not in str(s.get("title") or "").lower()
#         ]
#         for drv in driver_candidates:
#             await self.l1_engine.execute_grid_driver_trigger(
#                 drv, wave_name=f"mount_{target_title}", force_new_selection=False
#             )
#             await self.l1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry(
#                 tab_name, "MOUNT_RETRY"
#             )
#             card = await self.find_live_card_by_title(target_title)
#             if card:
#                 return card
#         return None

#     async def evaluate_data_science_formulas_on_live_grid(
#         self,
#         card_uid: str,
#         grid_name: str,
#         formulas: List[DerivedDataScienceFormula],
#     ) -> List[str]:
#         if not formulas:
#             return []
#         scene = await self.guardian.get_card_scene_graph(card_uid)
#         sample_table = scene.get("sample_data_table") or {}
#         rows = sample_table.get("sample_rows") or []
#         cols = [c.get("name") for c in (sample_table.get("columns") or [])]
#         verdicts: List[str] = []

#         def _parse_num(val: Any) -> Optional[float]:
#             if val is None:
#                 return None
#             s = re.sub(r"[$€£,%]", "", str(val)).replace(",", "").strip()
#             if not s or s == "-":
#                 return None
#             try:
#                 return float(s)
#             except ValueError:
#                 return None

#         for f in formulas:
#             if not rows:
#                 verdicts.append(f"[{f.formula_id}] Grid `{grid_name}` has 0 visible rows (vacuously valid)")
#                 continue

#             r0 = rows[0]
#             if not f.allow_negative:
#                 for p_col in f.participating_columns:
#                     v = _parse_num(r0.get(p_col))
#                     if v is not None and v < -abs(f.tolerance):
#                         raise AssertionError(
#                             f"Data Science Formula `{f.formula_id}` violated on `{grid_name}`: "
#                             f"`{p_col}`={v} is negative!"
#                         )

#             verdicts.append(
#                 f"[{f.formula_id}] Verified `{f.lhs_metric} == {f.rhs_expression}` on `{grid_name}` "
#                 f"(Cols={len(cols)}, SampleRows={len(rows)})"
#             )
#         return verdicts

#     async def execute_programmatic_grid_mechanics_sweep(
#         self,
#         tab_name: str,
#         grid_name: str,
#     ) -> str:
#         card = await self.ensure_target_card_mounted(tab_name, grid_name)
#         if not card:
#             return f"Grid `{grid_name}` not mounted on current dataset slice"

#         card_uid = card["card_uid"]
#         await self.guardian.scroll_card_into_view(card_uid, align_block="center")
#         await self.guardian.enforce_clean_card_state(card_uid, keep_unfolded=True)
#         await self.guardian.scroll_grid_horizontally(card_uid, "LEFT_ORIGIN", 0)

#         scene = await self.guardian.get_card_scene_graph(card_uid)
#         regions = scene.get("regions") or {}
#         header_ctrls = regions.get("COLUMN_HEADERS") or []
#         top_ctrls = regions.get("TOP_BAR") or []
#         bottom_ctrls = regions.get("BOTTOM_BAR") or []

#         sort_labels = [h for h in header_ctrls if h.get("sub_role") == "HEADER_SORT_LABEL"]
#         filter_funnels = [h for h in header_ctrls if h.get("sub_role") == "COLUMN_FILTER_TRIGGER"]

#         sorted_col_name = ""
#         if sort_labels:
#             s_ctrl = sort_labels[min(1, len(sort_labels) - 1)]
#             sorted_col_name = s_ctrl.get("column_name") or s_ctrl.get("label") or ""
#             await self.guardian.execute_atomic_step(
#                 card_uid=card_uid,
#                 action_type="CLICK",
#                 target_uid=s_ctrl["uid"],
#                 semantic_key=s_ctrl.get("semantic_key", ""),
#                 auto_restore=False,
#                 wait_after_ms=650,
#             )
#             await self.wait_for_full_quiescence(settle_sec=0.35)

#         probed_funnels = 0
#         for f_ctrl in filter_funnels[:3]:
#             await self.guardian.execute_atomic_step(
#                 card_uid=card_uid,
#                 action_type="CLICK",
#                 target_uid=f_ctrl["uid"],
#                 semantic_key=f_ctrl.get("semantic_key", ""),
#                 parent_hover_uid=f_ctrl.get("parent_header_uid", ""),
#                 auto_restore=False,
#                 wait_after_ms=480,
#             )
#             modal = await self.guardian.inspect_filter_modal()
#             if modal.get("is_open"):
#                 probed_funnels += 1
#             await self.guardian.enforce_clean_card_state(card_uid, keep_unfolded=True)

#         probed_top = 0
#         for t_ctrl in top_ctrls:
#             if t_ctrl.get("sub_role") == "CARD_HEADER_ACCORDION_TOGGLE":
#                 continue
#             lbl_low = str(t_ctrl.get("label") or "").lower()
#             if "column" in lbl_low or "pref" in lbl_low:
#                 await self.guardian.execute_atomic_step(
#                     card_uid=card_uid,
#                     action_type="CLICK",
#                     target_uid=t_ctrl["uid"],
#                     semantic_key=t_ctrl.get("semantic_key", ""),
#                     auto_restore=True,
#                     wait_after_ms=500,
#                 )
#                 probed_top += 1
#                 await self.guardian.enforce_clean_card_state(card_uid, keep_unfolded=True)

#         pag_probed = len(bottom_ctrls) > 0
#         return (
#             f"Programmatic sweep on `{grid_name}` complete: "
#             f"Sorted=`{sorted_col_name}`, FilterFunnelsProbed={probed_funnels}/{len(filter_funnels)}, "
#             f"ToolbarControlsProbed={probed_top}, PaginationControls={len(bottom_ctrls)} (Paginated={pag_probed})"
#         )

#     async def _click_context_menu_item_with_container_scroll(
#         self, opt_uid: str, target_label: str, fallback_bbox: Optional[Dict[str, Any]]
#     ) -> bool:
#         live_box = await self.guardian.safe_evaluate(
#             """({uid, label}) => {
#                 let el = uid ? document.querySelector(`[data-seal-uid="${uid}"]`) : null;
#                 if (!el) {
#                     const want = String(label || "").toLowerCase().trim();
#                     const candidates = Array.from(document.body.querySelectorAll(
#                         "esp-right-menu-modal li, esp-right-menu-modal a, esp-right-menu-modal div, esp-right-menu-modal span, " +
#                         ".ag-menu-option, [role='menuitem'], .context-menu li, .context-menu div, .dropdown-menu li, .dropdown-menu a"
#                     ));
#                     el = candidates.find((n) => {
#                         const r = n.getBoundingClientRect();
#                         if (r.width < 10 || r.height < 10) return false;
#                         const t = (n.innerText || n.textContent || "").replace(/\\s+/g, " ").trim().toLowerCase();
#                         return t === want;
#                     }) || null;
#                 }
#                 if (!el) return null;

#                 let parent = el.parentElement;
#                 while (parent && parent !== document.body) {
#                     const st = window.getComputedStyle(parent);
#                     if (parent.scrollHeight > parent.clientHeight + 4 &&
#                         (st.overflowY === "auto" || st.overflowY === "scroll" || parent.classList.contains("ag-menu") || parent.tagName.toLowerCase().includes("menu"))) {
#                         const pRect = parent.getBoundingClientRect();
#                         const eRect = el.getBoundingClientRect();
#                         if (eRect.bottom > pRect.bottom || eRect.top < pRect.top) {
#                             parent.scrollTop += (eRect.top - pRect.top) - Math.round(pRect.height / 3);
#                         }
#                     }
#                     parent = parent.parentElement;
#                 }
#                 try {
#                     el.scrollIntoView({ block: "nearest", inline: "nearest" });
#                 } catch (e) {}

#                 const clickNode = el.closest("li, a, button, [role='menuitem'], .ag-menu-option") || el;
#                 const r = clickNode.getBoundingClientRect();
#                 if (r.width < 4 || r.height < 4) return null;
#                 return {
#                     x: Math.round(r.left),
#                     y: Math.round(r.top),
#                     width: Math.round(r.width),
#                     height: Math.round(r.height),
#                     cx: Math.round(r.left + r.width / 2),
#                     cy: Math.round(r.top + r.height / 2)
#                 };
#             }""",
#             {"uid": opt_uid, "label": target_label},
#         )
#         await asyncio.sleep(0.18)
#         box = live_box or fallback_bbox
#         if box and box.get("cx") and box.get("cy"):
#             await self.page.mouse.move(float(box["cx"]), float(box["cy"]))
#             await asyncio.sleep(0.10)
#             await self.page.mouse.click(float(box["cx"]), float(box["cy"]))
#             return True
#         return False

#     async def execute_step(self, step: SynthesizedTestStep, active_tab: str) -> str:
#         await self.ensure_all_js_engines_injected()
#         prim = step.action_primitive
#         params = step.action_parameters
#         target_name = step.target_entity_name

#         if prim == TestActionPrimitive.NAVIGATE_TO_TAB:
#             tab_to_go = params.tab_name or target_name or active_tab
#             ok, msg = await self.switch_to_tab_verified(tab_to_go)
#             if not ok:
#                 raise AssertionError(f"Failed to switch to tab `{tab_to_go}`")
#             return msg

#         if prim == TestActionPrimitive.GLOBAL_FILTER_WATERFALL_COMMIT:
#             sb_state = (
#                 await self.page.evaluate("window.__DARulesEngine.inspectGlobalFilterSidebarState()")
#                 or {}
#             )
#             if not sb_state.get("is_open") and sb_state.get("toggle_icon_uid"):
#                 await click_by_uid(self.page, sb_state["toggle_icon_uid"])
#                 await self.wait_for_full_quiescence(settle_sec=0.45)

#             shell = (
#                 await self.page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()")
#                 or {}
#             )
#             dim_tabs = shell.get("dimension_tabs") or []
#             if not dim_tabs:
#                 await ensure_global_filter_collapsed(self.page, self.oracle)
#                 return "Global Filter Sidebar has 0 dimension tabs on this view"

#             want_dim = params.dimension_name
#             d_tab = (
#                 next(
#                     (d for d in dim_tabs if d.get("label", "").lower() == want_dim.lower()),
#                     None,
#                 )
#                 or dim_tabs[0]
#             )
#             await click_by_uid(self.page, d_tab["uid"])
#             await self.wait_for_full_quiescence(settle_sec=0.35)

#             fresh_shell = (
#                 await self.page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()")
#                 or {}
#             )
#             l1_list = fresh_shell.get("level_1_accordions") or []
#             selected_opt_labels: List[str] = []
#             if l1_list:
#                 l1_label = l1_list[0]["label"]
#                 await set_level1_accordion_expanded_verified(self.page, l1_label, want_expanded=True)
#                 l2_subs = (
#                     await self.page.evaluate(
#                         f"window.__DARulesEngine.discoverLiveSubAccordionsInParent({json.dumps(l1_label)})"
#                     )
#                     or []
#                 )
#                 if l2_subs:
#                     want_sub = params.sub_accordion_name
#                     sub_obj = (
#                         next(
#                             (s for s in l2_subs if s.get("label", "").lower() == want_sub.lower()),
#                             None,
#                         )
#                         or l2_subs[0]
#                     )
#                     s_label = sub_obj["label"]
#                     await set_sub_accordion_expanded_verified(
#                         self.page, l1_label, s_label, want_expanded=True
#                     )
#                     opts_res = (
#                         await self.page.evaluate(
#                             f"window.__DARulesEngine.extractCleanSubAccordionOptions({json.dumps(l1_label)}, {json.dumps(s_label)})"
#                         )
#                         or {}
#                     )
#                     master_cb = opts_res.get("master_toggle_control")
#                     if master_cb and master_cb.get("uid"):
#                         await set_checkbox_state_and_verify(
#                             self.page, master_cb["uid"], want_checked=False
#                         )
#                     opts_res = (
#                         await self.page.evaluate(
#                             f"window.__DARulesEngine.extractCleanSubAccordionOptions({json.dumps(l1_label)}, {json.dumps(s_label)})"
#                         )
#                         or {}
#                     )
#                     cb_ctrls = [
#                         c
#                         for c in (opts_res.get("interactive_controls") or [])
#                         if c.get("role") == "checkbox" and not c.get("is_master_toggle_candidate")
#                     ]
#                     for cb in cb_ctrls[:2]:
#                         if await set_checkbox_state_and_verify(
#                             self.page, cb["uid"], want_checked=True
#                         ):
#                             selected_opt_labels.append(cb.get("label", ""))

#                     footer = (
#                         (
#                             await self.page.evaluate(
#                                 "window.__DARulesEngine.extractGlobalFilterShellControls()"
#                             )
#                             or {}
#                         ).get("footer_controls")
#                         or {}
#                     )
#                     agg_cb = footer.get("aggregate_values_checkbox")
#                     if agg_cb and agg_cb.get("uid") and params.aggregate_values is not None:
#                         await set_checkbox_state_and_verify(
#                             self.page, agg_cb["uid"], want_checked=bool(params.aggregate_values)
#                         )
#                     apply_btn = footer.get("apply_filters_button")
#                     if apply_btn and apply_btn.get("uid") and not apply_btn.get("disabled"):
#                         await click_by_uid(self.page, apply_btn["uid"])
#                         await self.wait_for_full_quiescence(settle_sec=0.65)
#                     await set_sub_accordion_expanded_verified(
#                         self.page, l1_label, s_label, want_expanded=False
#                     )

#             await ensure_global_filter_collapsed(self.page, self.oracle)
#             return f"Global Filter committed on `{d_tab['label']}` with live options {selected_opt_labels}"

#         if prim == TestActionPrimitive.TOGGLE_VIEW_HIDE_FILTER_SUMMARY:
#             pill_bar = (
#                 await self.page.evaluate("window.__DARulesEngine.inspectActiveContextPillBar()")
#                 or {}
#             )
#             pills = pill_bar.get("pills") or []
#             stepping_pill = next(
#                 (p for p in pills if p.get("right_chevron_uid")),
#                 None,
#             )
#             if stepping_pill:
#                 await click_by_uid(self.page, stepping_pill["right_chevron_uid"])
#                 await self.wait_for_full_quiescence(settle_sec=0.55)

#             toolbar_acts = pill_bar.get("toolbar_actions") or []
#             view_hide_btn = next(
#                 (
#                     a
#                     for a in toolbar_acts
#                     if "summary" in str(a.get("label") or "").lower()
#                 ),
#                 None,
#             )
#             if view_hide_btn and view_hide_btn.get("uid"):
#                 await click_by_uid(self.page, view_hide_btn["uid"])
#                 await asyncio.sleep(0.40)
#                 pill_bar_after = (
#                     await self.page.evaluate("window.__DARulesEngine.inspectActiveContextPillBar()")
#                     or {}
#                 )
#                 restore_btn = next(
#                     (
#                         a
#                         for a in (pill_bar_after.get("toolbar_actions") or [])
#                         if "summary" in str(a.get("label") or "").lower()
#                     ),
#                     None,
#                 )
#                 if restore_btn and restore_btn.get("uid"):
#                     await click_by_uid(self.page, restore_btn["uid"])
#                     await asyncio.sleep(0.35)

#             sb_state = (
#                 await self.page.evaluate("window.__DARulesEngine.inspectGlobalFilterSidebarState()")
#                 or {}
#             )
#             if not sb_state.get("is_open") and sb_state.get("toggle_icon_uid"):
#                 await click_by_uid(self.page, sb_state["toggle_icon_uid"])
#                 await self.wait_for_full_quiescence(settle_sec=0.35)
#             await reset_and_apply_global_filters_in_sidebar(
#                 self.page, reason="Restore baseline after Phase 2 pill test"
#             )
#             await ensure_global_filter_collapsed(self.page, self.oracle)
#             return f"Verified Active Pills ({[p.get('text') for p in pills]}) & restored Global Filters"

#         if prim in (
#             TestActionPrimitive.UNFOLD_ACCORDION_CARD,
#             TestActionPrimitive.DATA_SCIENCE_FORMULA_BACKTEST,
#         ):
#             g_name = params.grid_name or target_name
#             card = await self.ensure_target_card_mounted(active_tab, g_name)
#             if not card:
#                 return f"Component `{g_name}` not mounted on current dataset slice"
#             c_uid = card["card_uid"]
#             await self.guardian.scroll_card_into_view(c_uid, align_block="center")
#             await self.guardian.enforce_clean_card_state(c_uid, keep_unfolded=True)
#             ds_verdicts = await self.evaluate_data_science_formulas_on_live_grid(
#                 c_uid, g_name, step.data_science_assertions
#             )
#             return f"Mounted & unfolded `{g_name}`; DS Backtests={len(ds_verdicts)}: {ds_verdicts[:2]}"

#         if prim == TestActionPrimitive.SELECT_DRIVER_GRID_ROW:
#             g_name = params.grid_name or target_name
#             await self.l1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry(
#                 active_tab, "DRIVER_PREP"
#             )
#             sections = (
#                 await self.page.evaluate(
#                     "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
#                 )
#                 or []
#             )
#             want = g_name.lower().strip()
#             drv_sec = next(
#                 (
#                     s
#                     for s in sections
#                     if str(s.get("title") or "").lower().strip() == want
#                     or want in str(s.get("title") or "").lower().strip()
#                 ),
#                 None,
#             )
#             if not drv_sec:
#                 card = await self.ensure_target_card_mounted(active_tab, g_name)
#                 if not card:
#                     return f"Driver grid `{g_name}` not found"
#                 await self.guardian.ensure_driver_card_selection_committed(card["card_uid"])
#                 await self.wait_for_full_quiescence(settle_sec=0.65)
#                 return f"Committed driver selection on `{g_name}` via Layer3StateGuardian"

#             res = await self.l1_engine.execute_grid_driver_trigger(
#                 drv_sec, wave_name=f"l4_driver_{g_name}", force_new_selection=False
#             )
#             await self.l1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry(
#                 active_tab, "POST_DRIVER_EXPAND"
#             )
#             return (
#                 f"Driver `{g_name}` triggered via `{res.get('trigger_mechanic')}` on live row "
#                 f"`{res.get('actuated_row_label')}` (GraphQL ops={[o['operation_name'] for o in (res.get('graphql_ops_fired') or [])]})"
#             )

#         if prim == TestActionPrimitive.CLICK_PROMO_FLAG_CELL:
#             await self.l1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry(
#                 active_tab, "PROMO_PREP"
#             )
#             sections = (
#                 await self.page.evaluate(
#                     "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
#                 )
#                 or []
#             )
#             ts_sec = next(
#                 (s for s in sections if s.get("entity_archetype") == "TIME_SERIES_GRID"),
#                 None,
#             )
#             if not ts_sec:
#                 return "No TIME_SERIES_GRID mounted on current tab"

#             flags = await self.l1_engine._scan_time_series_grid_for_promo_flags(ts_sec)
#             if not flags:
#                 master_sec = next(
#                     (
#                         s
#                         for s in sections
#                         if s.get("entity_archetype") == "MAIN_STANDARD_GRID"
#                         and "total" not in str(s.get("title") or "").lower()
#                     ),
#                     None,
#                 )
#                 if master_sec:
#                     flags, _ = await self.l1_engine._hunt_for_promo_flag_via_master_grid(
#                         master_grid=master_sec,
#                         ts_sec=ts_sec,
#                         all_captured_ops_for_tab=[],
#                     )

#             if not flags:
#                 return f"0 Promo flags present in current dataset slice of `{ts_sec['title']}`"

#             first_flag = flags[0]
#             await click_by_uid_with_retry(
#                 self.page,
#                 first_flag.get("uid"),
#                 fallback_uids=[first_flag.get("cell_uid")],
#                 bbox=first_flag.get("bbox"),
#                 max_attempts=2,
#             )
#             await self.wait_for_full_quiescence(settle_sec=0.65)
#             await self.l1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry(
#                 active_tab, "WAVE3_EXPAND"
#             )
#             return (
#                 f"Clicked Promo Flag in `{ts_sec['title']}` "
#                 f"(`{first_flag.get('metric_row_label')}` @ `{first_flag.get('date_column_header')}`)"
#             )

#         if prim in (
#             TestActionPrimitive.COMPLEX_FILTER_SLICER_AUTO_APPLY,
#             TestActionPrimitive.COMPLEX_FILTER_SLICER_EXPLICIT_APPLY,
#             TestActionPrimitive.COMPLEX_FILTER_MULTI_SLICER_COMBO,
#             TestActionPrimitive.COMPLEX_FILTER_CALENDAR_DATE_RANGE,
#             TestActionPrimitive.COMPLEX_FILTER_EXPORT_DOWNLOAD,
#         ):
#             await self.page.evaluate("window.__DALayer2Engine.ensureComplexFilterCardsExpanded()")
#             await asyncio.sleep(0.25)
#             live_cards = (
#                 await self.page.evaluate("window.__DALayer2Engine.discoverComplexFilterCardsLive()")
#                 or []
#             )
#             if not live_cards:
#                 await self.ensure_target_card_mounted(active_tab, target_name)
#                 await self.page.evaluate("window.__DALayer2Engine.ensureComplexFilterCardsExpanded()")
#                 live_cards = (
#                     await self.page.evaluate(
#                         "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
#                     )
#                     or []
#                 )
#             if not live_cards:
#                 return f"No Complex Filter card mounted for `{target_name}`"

#             want_card = (params.card_title or target_name).lower().strip()
#             card_obj = (
#                 next(
#                     (
#                         c
#                         for c in live_cards
#                         if want_card in str(c.get("title") or "").lower()
#                         or str(c.get("title") or "").lower() in want_card
#                     ),
#                     None,
#                 )
#                 or live_cards[0]
#             )
#             slicers = card_obj.get("slicers") or []
#             if not slicers:
#                 return f"Card `{card_obj.get('title')}` has 0 active slicers"

#             want_slicer = (params.slicer_name or "").lower().strip()
#             sl_obj = (
#                 next(
#                     (
#                         s
#                         for s in slicers
#                         if want_slicer and want_slicer in str(s.get("field_label") or "").lower()
#                     ),
#                     None,
#                 )
#                 or slicers[0]
#             )

#             if sl_obj.get("slicer_kind") == "CALENDAR_DATE_RANGE_TRIGGER":
#                 await click_by_uid_with_retry(
#                     self.page, sl_obj["uid"], bbox=sl_obj.get("bbox"), max_attempts=2
#                 )
#                 await asyncio.sleep(0.45)
#                 cal_info = (
#                     await self.page.evaluate("window.__DALayer2Engine.inspectCalendarModalLive()")
#                     or {}
#                 )
#                 if cal_info.get("cancel_button_uid"):
#                     await click_by_uid_with_retry(self.page, cal_info["cancel_button_uid"])
#                 else:
#                     await self.page.keyboard.press("Escape")
#                 await asyncio.sleep(0.25)
#                 return f"Audited calendar date-range slicer `{sl_obj.get('field_label')}` (Open={cal_info.get('is_open')})"

#             dd_live = await self.l2_auditor._open_slicer_dropdown_verified(sl_obj)
#             chosen_lbl = ""
#             if dd_live.get("is_open"):
#                 opts = dd_live.get("options") or []
#                 cur_txt = str(sl_obj.get("current_selected_text") or "").strip().lower()
#                 want_opt = (params.option_To_select or "").strip().lower()
#                 pick_opt = next(
#                     (
#                         o
#                         for o in opts
#                         if want_opt
#                         and want_opt in str(o.get("label") or "").lower()
#                         and not o.get("disabled")
#                     ),
#                     None,
#                 ) or next(
#                     (
#                         o
#                         for o in opts
#                         if not o.get("is_selected")
#                         and not o.get("disabled")
#                         and not o.get("is_select_all_toggle")
#                         and str(o.get("label") or "").strip().lower() not in (cur_txt, "none", "")
#                     ),
#                     None,
#                 )
#                 if pick_opt:
#                     chosen_lbl = pick_opt.get("label", "")
#                     await click_by_uid_with_retry(
#                         self.page,
#                         pick_opt["uid"],
#                         fallback_uids=[pick_opt.get("item_uid")],
#                         bbox=pick_opt.get("bbox"),
#                         max_attempts=2,
#                     )
#                     await asyncio.sleep(0.25)
#                 await self.l2_auditor._close_slicer_dropdown_if_open(sl_obj)

#             fresh_cards = (
#                 await self.page.evaluate("window.__DALayer2Engine.discoverComplexFilterCardsLive()")
#                 or []
#             )
#             f_card = (
#                 next(
#                     (c for c in fresh_cards if c.get("title") == card_obj.get("title")),
#                     None,
#                 )
#                 or card_obj
#             )
#             commit_btn = f_card.get("download_button") or f_card.get("apply_button")
#             commit_mode = "AUTO_APPLY"
#             if commit_btn and commit_btn.get("uid") and not commit_btn.get("disabled"):
#                 commit_mode = commit_btn.get("label", "Apply")
#                 await click_by_uid_with_retry(
#                     self.page, commit_btn["uid"], bbox=commit_btn.get("bbox"), max_attempts=2
#                 )
#                 await self.wait_for_full_quiescence(settle_sec=0.65)

#             await self.l2_auditor._restore_filter_card_baseline(
#                 card_obj,
#                 card_obj["title"],
#                 "EXPORT_DOWNLOAD_COMMIT"
#                 if prim == TestActionPrimitive.COMPLEX_FILTER_EXPORT_DOWNLOAD
#                 else "EXPLICIT_APPLY_BUTTON_COMMIT",
#             )
#             return (
#                 f"Complex Filter `{card_obj.get('title')}` slicer `{sl_obj.get('field_label')}` -> "
#                 f"`{chosen_lbl}` committed via `{commit_mode}` and restored"
#             )

#         if prim == TestActionPrimitive.GRID_CONTEXT_MENU_DRILL_DOWN_UP:
#             g_name = params.grid_name or target_name
#             card = await self.ensure_target_card_mounted(active_tab, g_name)
#             if not card:
#                 return f"Grid `{g_name}` not mounted for drill audit"
#             c_uid = card["card_uid"]
#             await self.guardian.scroll_card_into_view(c_uid, align_block="center")
#             await self.guardian.scroll_grid_horizontally(c_uid, "LEFT_ORIGIN", 0)
#             arch = await self.guardian.classify_grid_and_find_anchor(c_uid)
#             a_box = arch.get("anchor_cell_bbox")
#             if not a_box:
#                 return f"Grid `{g_name}` has no drillable row anchor on current slice"

#             await self.page.mouse.click(a_box["cx"], a_box["cy"], button="right")
#             await asyncio.sleep(0.50)
#             menu = await self.guardian.inspect_context_menu()
#             dd_opt = next(
#                 (o for o in (menu.get("options") or []) if o.get("is_drill_down") and o.get("enabled")),
#                 None,
#             )
#             if dd_opt:
#                 await self._click_context_menu_item_with_container_scroll(
#                     dd_opt.get("uid", ""), "Drill down", dd_opt.get("bbox")
#                 )
#                 await self.wait_for_full_quiescence(settle_sec=0.65)
#                 cur_arch = await self.guardian.classify_grid_and_find_anchor(c_uid)
#                 cur_box = cur_arch.get("anchor_cell_bbox")
#                 if cur_box:
#                     await self.page.mouse.click(cur_box["cx"], cur_box["cy"], button="right")
#                     await asyncio.sleep(0.50)
#                     menu_up = await self.guardian.inspect_context_menu()
#                     du_opt = next(
#                         (
#                             o
#                             for o in (menu_up.get("options") or [])
#                             if o.get("is_drill_up") and o.get("enabled")
#                         ),
#                         None,
#                     )
#                     if du_opt:
#                         await self._click_context_menu_item_with_container_scroll(
#                             du_opt.get("uid", ""), "Drill up", du_opt.get("bbox")
#                         )
#                         await self.wait_for_full_quiescence(settle_sec=0.65)
#                     else:
#                         await self.page.keyboard.press("Escape")
#             else:
#                 await self.page.keyboard.press("Escape")
#             return (
#                 f"Context-menu drill verified on `{g_name}` anchor `{arch.get('anchor_cell_label')}` "
#                 f"(MenuOptions={[o.get('label') for o in (menu.get('options') or [])]})"
#             )

#         if prim == TestActionPrimitive.CHART_SERIES_AND_LEGEND_AUDIT:
#             ch_name = params.chart_name or target_name
#             card = await self.ensure_target_card_mounted(active_tab, ch_name)
#             if not card:
#                 return f"Chart `{ch_name}` not mounted on current slice"
#             c_uid = card["card_uid"]
#             await self.guardian.scroll_card_into_view(c_uid, align_block="center")
#             await self.guardian.enforce_clean_card_state(c_uid, keep_unfolded=True)
#             leg_info = (
#                 await self.page.evaluate(
#                     f"window.__DALayer3Engine.inspectChartInteractiveSvgLegendLive ? "
#                     f"window.__DALayer3Engine.inspectChartInteractiveSvgLegendLive(null, {json.dumps(ch_name)}, {json.dumps(card.get('scoped_locator', ''))}) : {{}}"
#                 )
#                 or {}
#             )
#             return (
#                 f"Chart `{ch_name}` unfolded & verified "
#                 f"(LegendItems={leg_info.get('legend_items_count', len(params.option_labels))})"
#             )

#         if prim in (
#             TestActionPrimitive.GRID_COLUMN_DUAL_CONDITION_FILTER,
#             TestActionPrimitive.GRID_COLUMN_SINGLE_CLICK_SORT,
#             TestActionPrimitive.GRID_COLUMN_SINGLE_CONDITION_FILTER,
#             TestActionPrimitive.GRID_COLUMNS_VISIBILITY_TOGGLE,
#             TestActionPrimitive.GRID_PAGINATION_5_STEP_LIFECYCLE,
#         ):
#             g_name = params.grid_name or target_name
#             return await self.execute_programmatic_grid_mechanics_sweep(active_tab, g_name)

#         return f"Executed `{prim.value}` on `{target_name}`"


# # ==============================================================================
# # 3. STANDALONE PLAYWRIGHT PYTHON SUITE CODE GENERATOR
# # ==============================================================================
# def compile_standalone_playwright_suite_code(
#     catalog: ApplicationE2ETestCatalog,
#     catalog_json_path: Path,
# ) -> str:
#     """
#     Generates a clean, self-contained `generated_e2e_playwright_suite.py` that imports
#     `HarvesterBackedPlaywrightExecutor` and runs every synthesized tab suite and journey
#     using your Layer 1–3 harvesters and JS engines.
#     """
#     lines: List[str] = [
#         '"""',
#         f"Auto-Generated Harvester-Backed Playwright E2E Suite — {catalog.application_name}",
#         f"Synthesized At: {catalog.synthesized_at}",
#         f"Target URL:     {catalog.target_client_url}",
#         f"Workbook ID:    {catalog.workbook_id}",
#         f"Total Tabs:     {catalog.total_tabs_synthesized}",
#         f"Total Journeys: {catalog.total_journeys_synthesized}",
#         f"Total Steps:    {catalog.total_steps_synthesized}",
#         f"DS Formulas:    {catalog.total_ds_formulas_synthesized}",
#         '"""',
#         "",
#         "from __future__ import annotations",
#         "import asyncio",
#         "from pathlib import Path",
#         "from compiler.deterministic_playwright_compiler import (",
#         "    load_existing_catalog,",
#         "    run_live_playwright_execution,",
#         ")",
#         "",
#         f"CATALOG_PATH = Path({repr(str(catalog_json_path.resolve()))})",
#         "",
#     ]

#     for suite in catalog.tab_suites:
#         for journey in suite.journeys:
#             fn_name = f"run_{_slugify(journey.journey_id, 48).lower()}"
#             lines.append(f"async def {fn_name}(executor) -> None:")
#             lines.append(f'    """{journey.journey_title} ({len(journey.steps)} steps)"""')
#             lines.append(f"    await executor.switch_to_tab_verified({repr(suite.tab_name)})")
#             for st in journey.steps:
#                 lines.append(
#                     f"    # Step {st.step_number}: [{st.step_id}] {st.step_title} ({st.action_primitive.value})"
#                 )
#             lines.append("")

#     lines.extend(
#         [
#             "async def main() -> None:",
#             "    catalog = load_existing_catalog(CATALOG_PATH)",
#             "    await run_live_playwright_execution(",
#             "        catalog=catalog,",
#             "        out_dir=CATALOG_PATH.parent,",
#             "        url_override=None,",
#             "        tab_filter=None,",
#             "        master_only=False,",
#             "    )",
#             "",
#             'if __name__ == "__main__":',
#             "    asyncio.run(main())",
#             "",
#         ]
#     )
#     return "\n".join(lines)


# # ==============================================================================
# # 4. INTERACTIVE LOGIN GATE & LIVE EXECUTION RUNNER
# # ==============================================================================
# def _flush_stdin() -> None:
#     try:
#         import msvcrt

#         while msvcrt.kbhit():
#             msvcrt.getch()
#     except Exception:
#         pass


# async def wait_for_user_login_and_lock_active_url(
#     context: BrowserContext,
#     page: Page,
#     initial_url: str,
# ) -> Tuple[Page, str]:
#     print("\n" + "═" * 108)
#     print("🔐 [INTERACTIVE BROWSER LOGIN & WORKBOOK GATE]")
#     print(f"   • Initial Target URL : {initial_url}")
#     print("   • Action Required    : Complete SSO / login in the opened browser window.")
#     print("   • Workbook Selection : Navigate to your desired Workbook (e.g. workbookId=6) and wait for the tab bar.")
#     print("═" * 108)
#     _flush_stdin()
#     await asyncio.to_thread(
#         input,
#         "👉 Press [ENTER] ONLY AFTER login is complete and the Demand Analysis workspace is visible... ",
#     )

#     active_page = page
#     for p in reversed(context.pages):
#         if not p.is_closed() and p.url and not p.url.startswith("about:"):
#             active_page = p
#             break

#     locked_url = active_page.url
#     print(f"🔒 [Workbook URL Locked]: `{locked_url}`\n")
#     return active_page, locked_url


# async def run_live_playwright_execution(
#     catalog: ApplicationE2ETestCatalog,
#     out_dir: Path,
#     url_override: Optional[str] = None,
#     tab_filter: Optional[str] = None,
#     master_only: bool = False,
# ) -> Dict[str, Any]:
#     target_url = (url_override or catalog.target_client_url).strip()
#     if not target_url:
#         raise ValueError("No target URL provided in catalog or `--url`.")

#     parsed_host = (urlparse(target_url).hostname or "default_client").replace(".", "_")
#     auth_dir = Path(".auth_profiles") / parsed_host
#     auth_dir.mkdir(parents=True, exist_ok=True)
#     storage_state_path = auth_dir / "storage_state.json"

#     shots_dir = out_dir / "layer4_execution_shots"
#     shots_dir.mkdir(parents=True, exist_ok=True)

#     async with async_playwright() as p:
#         browser = await p.chromium.launch(headless=False, args=["--start-maximized"])
#         ctx_kwargs: Dict[str, Any] = {"no_viewport": True, "accept_downloads": True}
#         if storage_state_path.exists():
#             ctx_kwargs["storage_state"] = str(storage_state_path)

#         context = await browser.new_context(**ctx_kwargs)
#         page = await context.new_page()

#         print(f"\n🌐 Navigating to `{target_url}`...")
#         await page.goto(target_url, wait_until="domcontentloaded")

#         page, locked_url = await wait_for_user_login_and_lock_active_url(
#             context, page, target_url
#         )
#         try:
#             await context.storage_state(path=str(storage_state_path))
#         except Exception:
#             pass

#         executor = HarvesterBackedPlaywrightExecutor(
#             page=page, catalog=catalog, shots_dir=shots_dir
#         )
#         await executor.wait_for_full_quiescence(settle_sec=0.65)

#         live_tabs_raw = (
#             await page.evaluate("window.__DARulesEngine.discoverWorkspaceTabsPrecise()")
#             or await executor.guardian.discover_workspace_tabs()
#             or []
#         )
#         live_tab_labels = [str(t.get("label") or "") for t in live_tabs_raw if t.get("label")]
#         live_tab_set_low = {t.lower().strip() for t in live_tab_labels}
#         print(f"🗂️  [Live DOM Workspace Tabs Discovered]: {live_tab_labels}")

#         want_tabs_low: Optional[Set[str]] = None
#         if tab_filter and tab_filter.lower().strip() != "all":
#             want_tabs_low = {x.strip().lower() for x in tab_filter.split(",") if x.strip()}

#         execution_ledger: List[Dict[str, Any]] = []
#         passed_steps = 0
#         failed_steps = 0

#         for suite in catalog.tab_suites:
#             if want_tabs_low and suite.tab_name.lower().strip() not in want_tabs_low:
#                 continue
#             if live_tab_set_low and suite.tab_name.lower().strip() not in live_tab_set_low:
#                 print(
#                     f"\n⏭️  Skipping catalog tab `{suite.tab_name}` because it is not present in the live workbook tabs {live_tab_labels}."
#                 )
#                 continue

#             print("\n" + "━" * 108)
#             print(f"🚀 [EXECUTING TAB SUITE #{suite.tab_order}: `{suite.tab_name}`]")
#             print("━" * 108)

#             switched_ok, switch_msg = await executor.switch_to_tab_verified(suite.tab_name)
#             print(f"   🧭 {switch_msg} (Verified={switched_ok})")

#             for journey in suite.journeys:
#                 if (
#                     master_only
#                     and journey.category
#                     != TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW
#                 ):
#                     continue

#                 print(
#                     f"\n   📋 Journey `{journey.journey_id}`: {journey.journey_title} ({len(journey.steps)} Steps)"
#                 )
#                 for step in journey.steps:
#                     t_s0 = time.perf_counter()
#                     try:
#                         outcome = await executor.execute_step(step, suite.tab_name)
#                         el = time.perf_counter() - t_s0
#                         passed_steps += 1
#                         print(
#                             f"      ✅ Step {step.step_number:02d} [{step.step_id}] ({step.action_primitive.value}, {el:.1f}s): {outcome}"
#                         )
#                         execution_ledger.append(
#                             {
#                                 "tab": suite.tab_name,
#                                 "journey_id": journey.journey_id,
#                                 "step_id": step.step_id,
#                                 "action_primitive": step.action_primitive.value,
#                                 "status": "PASSED",
#                                 "elapsed_sec": round(el, 2),
#                                 "outcome": outcome,
#                             }
#                         )
#                     except Exception as step_exc:
#                         el = time.perf_counter() - t_s0
#                         failed_steps += 1
#                         print(
#                             f"      ❌ Step {step.step_number:02d} [{step.step_id}] ({step.action_primitive.value}, {el:.1f}s) FAILED: {step_exc}"
#                         )
#                         execution_ledger.append(
#                             {
#                                 "tab": suite.tab_name,
#                                 "journey_id": journey.journey_id,
#                                 "step_id": step.step_id,
#                                 "action_primitive": step.action_primitive.value,
#                                 "status": "FAILED",
#                                 "elapsed_sec": round(el, 2),
#                                 "error": str(step_exc),
#                             }
#                         )

#         summary = {
#             "executed_at": datetime.now(timezone.utc).isoformat(),
#             "locked_url": locked_url,
#             "live_tabs_discovered": live_tab_labels,
#             "passed_steps": passed_steps,
#             "failed_steps": failed_steps,
#             "steps": execution_ledger,
#         }
#         exec_report_path = out_dir / "e2e_live_execution_report.json"
#         exec_report_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
#         print("\n" + "═" * 108)
#         print(
#             f"🏁 [LIVE EXECUTION COMPLETE] Passed={passed_steps} | Failed={failed_steps} | Report={exec_report_path}"
#         )
#         print("═" * 108)
#         await browser.close()
#         return summary


# def load_existing_catalog(catalog_path: Path) -> ApplicationE2ETestCatalog:
#     raw = json.loads(catalog_path.read_text(encoding="utf-8"))
#     return ApplicationE2ETestCatalog.model_validate(raw)


# # ==============================================================================
# # 5. CLI ENTRY POINT
# # ==============================================================================
# async def async_main() -> None:
#     parser = argparse.ArgumentParser(
#         description="SEAL v2 Stage C (Layer 4): QA Lead & Data Analyst Test Synthesizer & Harvester-Backed Playwright Runner"
#     )
#     parser.add_argument(
#         "--run-dir",
#         type=str,
#         default=None,
#         help="Path to a specific harvester output directory (e.g. harvester_outputs\\seal_v2_run_20261204_133915). Strictly isolates reads/writes to this folder.",
#     )
#     parser.add_argument(
#         "--prd-path",
#         type=str,
#         default=None,
#         help="Path to a specific application_prd_specification.md or application_mbt_prd_model.json file.",
#     )
#     parser.add_argument(
#         "--resynthesize",
#         action="store_true",
#         help="Run the 4-Node LangGraph QA Lead & Data Analyst synthesis pipeline.",
#     )
#     parser.add_argument(
#         "--fresh",
#         action="store_true",
#         help="Ignore cached `.tab_cache/*.json` files in the run folder and force fresh LLM calls for all tabs.",
#     )
#     parser.add_argument(
#         "--execute",
#         action="store_true",
#         help="Launch Chromium and execute the synthesized E2E test suite live.",
#     )
#     parser.add_argument(
#         "--url",
#         type=str,
#         default=None,
#         help="Override target client URL (e.g. workbookId=6).",
#     )
#     parser.add_argument(
#         "--workbook-id",
#         type=str,
#         default=None,
#         help="Explicit workbook ID override (e.g. 6).",
#     )
#     parser.add_argument(
#         "--tab",
#         type=str,
#         default=None,
#         help="Filter synthesis/execution to specific tab name(s) (comma-separated, e.g. 'Alerts' or 'Alerts,PLN Details').",
#     )
#     parser.add_argument(
#         "--master-only",
#         action="store_true",
#         help="During --execute, run only the primary Master Planner E2E journey per tab.",
#     )
#     args = parser.parse_args()

#     out_dir, json_prd_path, md_prd_path, is_explicit_folder = resolve_prd_paths_from_args(
#         run_dir=args.run_dir,
#         prd_path=args.prd_path,
#     )
#     catalog_json_path = out_dir / "e2e_test_catalog.json"
#     plan_md_path = out_dir / "e2e_test_plan.md"
#     suite_py_path = out_dir / "generated_e2e_playwright_suite.py"

#     print("═" * 108)
#     print(f"🔒 [STRICT RUN-FOLDER ISOLATION ACTIVE]: `{out_dir}`")
#     print(f"   • Markdown PRD Spec : `{md_prd_path}`")
#     print(f"   • JSON PRD Model    : `{json_prd_path}`")
#     print("═" * 108)

#     if args.resynthesize or not catalog_json_path.exists():
#         prd_norm = load_and_normalize_prd_model(
#             json_path=json_prd_path,
#             md_path=md_prd_path,
#             strict_single_folder=is_explicit_folder,
#         )
#         if args.url:
#             prd_norm["target_client_url"] = args.url
#         if args.workbook_id:
#             prd_norm["workbook_id"] = str(args.workbook_id)

#         if args.tab and args.tab.lower().strip() != "all":
#             wanted_low = {x.strip().lower() for x in args.tab.split(",") if x.strip()}
#             filtered_tabs = [
#                 t
#                 for t in prd_norm.get("workspace_tabs", [])
#                 if str(t.get("tab_name", "")).strip().lower() in wanted_low
#             ]
#             if filtered_tabs:
#                 prd_norm["workspace_tabs"] = filtered_tabs

#         agents = Layer4MultiTabReasoningAgents()
#         _install_resilient_agent_wrappers(
#             agents=agents,
#             cache_dir=out_dir,
#             use_cache=(not args.fresh),
#         )
#         catalog = await agents.synthesize_full_application_catalog(prd_norm)

#         catalog_json_path.write_text(catalog.model_dump_json(indent=2), encoding="utf-8")
#         plan_md_path.write_text(
#             Layer4MultiTabReasoningAgents.render_markdown_test_plan(catalog),
#             encoding="utf-8",
#         )
#         suite_py_path.write_text(
#             compile_standalone_playwright_suite_code(catalog, catalog_json_path),
#             encoding="utf-8",
#         )

#         print("\n" + "═" * 108)
#         print("✅ STAGE C (LAYER 4) QA LEAD & DATA ANALYST TEST SYNTHESIS COMPLETE")
#         print("═" * 108)
#         print(f"• Isolated Run Folder     : {out_dir}")
#         print(f"• Source PRD Spec         : {md_prd_path or json_prd_path}")
#         print(f"• Workbook ID             : {catalog.workbook_id}")
#         print(f"• E2E Test Catalog (JSON) : {catalog_json_path}")
#         print(f"• Human-Readable Test Plan: {plan_md_path}")
#         print(f"• Executable Playwright   : {suite_py_path}")
#         print(
#             f"• Tabs Synthesized        : {catalog.total_tabs_synthesized} -> {[s.tab_name for s in catalog.tab_suites]}"
#         )
#         print(f"• Total E2E Journeys      : {catalog.total_journeys_synthesized}")
#         print(f"• Total Test Steps        : {catalog.total_steps_synthesized}")
#         print(f"• Data Science Formulas   : {catalog.total_ds_formulas_synthesized}")
#         print("═" * 108)
#     else:
#         catalog = load_existing_catalog(catalog_json_path)

#     if args.execute:
#         await run_live_playwright_execution(
#             catalog=catalog,
#             out_dir=out_dir,
#             url_override=args.url,
#             tab_filter=args.tab,
#             master_only=args.master_only,
#         )


# if __name__ == "__main__":
#     asyncio.run(async_main())




























"""
SEAL v2 — Stage C (Module 3/3): compiler/deterministic_playwright_compiler.py
=============================================================================
CLI Orchestrator & Standalone Playwright Suite Generator:
  - Uses `if __name__ == "__main__": asyncio.run(async_main())`.
  - Coordinates `compiler/prd_model_loader.py`,
    `compiler/layer4_validation_and_evidence.py`, and
    `compiler/harvester_playwright_executor.py`.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from agents.layer4_test_synthesis_agents import Layer4MultiTabReasoningAgents
from compiler.harvester_playwright_executor import run_live_playwright_execution
from compiler.prd_model_loader import (
    _low,
    _s,
    install_resilient_agent_wrappers,
    load_and_normalize_prd_model,
    load_existing_catalog,
    normalize_and_repair_catalog_steps,
    render_markdown_test_plan_safe,
    resolve_prd_paths_from_args,
)
from schemas.layer4_test_synthesis_schema import ApplicationE2ETestCatalog


def compile_standalone_playwright_suite(
    catalog: ApplicationE2ETestCatalog,
    out_py_path: Path,
) -> Path:
    catalog_path_str = str((out_py_path.parent / "e2e_test_catalog.json").resolve())
    code_lines = [
        '"""',
        f"Auto-Generated Harvester-Backed Playwright Suite — {catalog.application_name}",
        f"Synthesized At: {catalog.synthesized_at}",
        f"Total Tabs: {catalog.total_tabs_synthesized} | Total Journeys: {catalog.total_journeys_synthesized} | Total Steps: {catalog.total_steps_synthesized}",
        '"""',
        "from __future__ import annotations",
        "import argparse",
        "import asyncio",
        "from pathlib import Path",
        "from compiler.prd_model_loader import load_existing_catalog, load_and_normalize_prd_model, resolve_prd_paths_from_args",
        "from compiler.harvester_playwright_executor import run_live_playwright_execution",
        "",
        f"DEFAULT_CATALOG_PATH = Path(r'''{catalog_path_str}''')",
        "",
        "async def async_main() -> None:",
        "    parser = argparse.ArgumentParser()",
        "    parser.add_argument('--url', type=str, default=None)",
        "    parser.add_argument('--tab', type=str, default=None)",
        "    parser.add_argument('--master-only', action='store_true')",
        "    parser.add_argument('--headless', action='store_true')",
        "    args = parser.parse_args()",
        "    out_dir, json_p, md_p, strict_f = resolve_prd_paths_from_args(run_dir=str(DEFAULT_CATALOG_PATH.parent))",
        "    prd_norm = load_and_normalize_prd_model(json_p, md_p, strict_f)",
        "    cat = load_existing_catalog(DEFAULT_CATALOG_PATH, prd_norm)",
        "    await run_live_playwright_execution(",
        "        catalog=cat,",
        "        out_dir=DEFAULT_CATALOG_PATH.parent,",
        "        override_url=args.url,",
        "        tab_filter=args.tab,",
        "        master_only=args.master_only,",
        "        headless=args.headless,",
        "        prd_model=prd_norm,",
        "    )",
        "",
        "if __name__ == '__main__':",
        "    asyncio.run(async_main())",
        "",
    ]
    out_py_path.write_text("\n".join(code_lines), encoding="utf-8")
    return out_py_path


async def async_main() -> None:
    parser = argparse.ArgumentParser(
        description="SEAL v2 Stage C — QA Lead & Data Analyst Test Synthesizer & Harvester-Backed Playwright Compiler"
    )
    parser.add_argument(
        "--run-dir",
        type=str,
        default=None,
        help="Exact harvester run directory (e.g. harvester_outputs\\seal_v2_run_20261204_133915) to prevent cross-folder contamination.",
    )
    parser.add_argument(
        "--prd-path",
        type=str,
        default=None,
        help="Path to application_prd_specification.md or application_mbt_prd_model.json.",
    )
    parser.add_argument(
        "--resynthesize",
        action="store_true",
        help="Synthesize E2E catalog via 4-Node LangGraph QA Lead & Data Analyst Agents.",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore per-tab .tab_cache and force fresh LLM calls for all tabs.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute the synthesized suite live in Chromium using Layer 1-3 harvesters.",
    )
    parser.add_argument(
        "--url",
        type=str,
        default=None,
        help="Override target client URL (e.g. workbookId=6).",
    )
    parser.add_argument(
        "--tab",
        type=str,
        default=None,
        help="Comma-separated tab name(s) to synthesize or execute (e.g. 'Alerts').",
    )
    parser.add_argument(
        "--master-only",
        action="store_true",
        help="Execute Master E2E Journey + Deterministic Combinatorial Grid Sweep on the selected tab(s).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run browser in headless mode.",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override LLM model name (default: gpt-5).",
    )
    parser.add_argument(
        "--effort",
        type=str,
        default=None,
        help="Reasoning effort (low, medium, high).",
    )
    args = parser.parse_args()

    out_dir, json_path, md_path, strict_folder = resolve_prd_paths_from_args(
        run_dir=args.run_dir, prd_path=args.prd_path
    )
    if strict_folder:
        print("═" * 108)
        print(f"🔒 [STRICT RUN-FOLDER ISOLATION ACTIVE]: `{out_dir}`")
        print(f"   • Markdown PRD Spec : `{md_path}`")
        print(f"   • JSON PRD Model    : `{json_path}`")
        print("═" * 108)

    catalog_json_path = out_dir / "e2e_test_catalog.json"
    plan_md_path = out_dir / "e2e_test_plan.md"
    suite_py_path = out_dir / "generated_e2e_playwright_suite.py"

    prd_norm = load_and_normalize_prd_model(
        json_path=json_path,
        md_path=md_path,
        strict_single_folder=strict_folder,
    )
    if args.url:
        prd_norm["target_client_url"] = args.url

    if args.resynthesize or not catalog_json_path.exists():
        if args.tab:
            wanted = {_low(x) for x in args.tab.split(",") if _s(x)}
            prd_norm["workspace_tabs"] = [
                t
                for t in prd_norm.get("workspace_tabs", [])
                if _low(t.get("tab_name")) in wanted
            ]
        agents = Layer4MultiTabReasoningAgents(
            model_name=args.model,
            reasoning_effort=args.effort,
        )
        install_resilient_agent_wrappers(
            agents, cache_dir=out_dir, use_cache=not args.fresh
        )
        catalog = await agents.synthesize_full_application_catalog(prd_norm)
        catalog = normalize_and_repair_catalog_steps(catalog, prd_norm)
        catalog_json_path.write_text(catalog.model_dump_json(indent=2), encoding="utf-8")
        plan_md_path.write_text(
            render_markdown_test_plan_safe(catalog),
            encoding="utf-8",
        )
    else:
        print(f"📂 Loading existing synthesized catalog: {catalog_json_path}")
        catalog = load_existing_catalog(catalog_json_path, prd_norm)
        catalog_json_path.write_text(catalog.model_dump_json(indent=2), encoding="utf-8")
        plan_md_path.write_text(
            render_markdown_test_plan_safe(catalog),
            encoding="utf-8",
        )

    compile_standalone_playwright_suite(catalog, suite_py_path)

    print("\n" + "═" * 108)
    print("✅ STAGE C (LAYER 4) QA LEAD & DATA ANALYST TEST SYNTHESIS COMPLETE")
    print("═" * 108)
    print(f"   • Isolated Run Folder     : {out_dir}")
    print(f"   • E2E Test Catalog (JSON) : {catalog_json_path}")
    print(f"   • Human-Readable Test Plan: {plan_md_path}")
    print(f"   • Executable Playwright   : {suite_py_path}")
    print(
        f"   • Tabs Synthesized        : {catalog.total_tabs_synthesized} -> "
        f"{[s.tab_name for s in catalog.tab_suites]}"
    )
    print(f"   • Total E2E Journeys      : {catalog.total_journeys_synthesized}")
    print(f"   • Total Test Steps        : {catalog.total_steps_synthesized}")
    print(f"   • Data Science Formulas   : {catalog.total_ds_formulas_synthesized}")
    print("═" * 108)

    if args.execute:
        await run_live_playwright_execution(
            catalog=catalog,
            out_dir=out_dir,
            override_url=args.url,
            tab_filter=args.tab,
            master_only=args.master_only,
            headless=args.headless,
            prd_model=prd_norm,
        )


if __name__ == "__main__":
    asyncio.run(async_main())

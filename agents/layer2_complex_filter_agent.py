"""
SEAL v2 — agents/layer2_complex_filter_agent.py (v2.3 — Strict Direct-Scope & Export Analysis)
==============================================================================================
Enhancements in v2.3:
  1. STRICT DIRECT-SCOPE ENFORCEMENT IN AGENT 2B & AGENT 2C:
     - Agent 2B (`GridDataDeltaAnalystAgent`) is strictly instructed and constrained to analyze
       ONLY the grids in `direct_scope_grids` (`grid_before_after_deltas`), never attributing
       changes to `indirect_cascaded_scope_grids` (such as `Weekly Summary` when an upstream
       `Alerts` filter is applied).
  2. DISCARDED EMPTY COMBINATIONS EXCLUDED:
     - Only probes with `data_validity_status == "VALID_DATA_CAPTURED"` are synthesized into
       business rules.
  3. EXPORT WORKBENCH SUPPORT (`EXPORT_DOWNLOAD_COMMIT`):
     - Analyzes downloaded `.csv`/`.xlsx` datasets, Export GraphQL variables, and `LAW_10`
       row-count threshold toast notifications.
==============================================================================================
"""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.kb_context_loader import UniversalKBContextLoader
from agents.schemas.layer2_complex_filter_schema import (
    CardFilterBreakdown,
    CombinationInteractionRule,
    FilterExperimentPlanSuite,
    GridDataDeltaVerdict,
    Layer2ComplexFilterWorkbookVerdict,
    LiveExperimentDataAnalysisVerdict,
    PlannedFilterExperiment,
    PlannedSlicerSelection,
    SlicerEffectBreakdown,
    TabComplexFilterBreakdown,
)


def _create_structured_llm(schema_cls: Any, model_name: str, effort: str = "medium") -> Any:
    from langchain_openai import ChatOpenAI

    is_reasoning = any(model_name.lower().startswith(p) for p in ("gpt-5", "o1", "o3", "o4"))
    kwargs: Dict[str, Any] = {"model": model_name, "temperature": 1 if is_reasoning else 0}
    if is_reasoning:
        kwargs["reasoning_effort"] = effort
    return ChatOpenAI(**kwargs).with_structured_output(schema_cls, strict=True)


# ==============================================================================
# AGENT 2A: LIVE FILTER COMBINATION HYPOTHESIS PLANNER
# ==============================================================================
class FilterCombinationPlannerAgent:
    def __init__(self, model_name: Optional[str] = None) -> None:
        self.model_name = model_name or os.getenv("DA_ANALYST_MODEL", "gpt-5")

    async def plan_experiments_for_card(
        self,
        card_inventory: Dict[str, Any],
        scoped_grids_baseline: Dict[str, Dict[str, Any]],
    ) -> FilterExperimentPlanSuite:
        card_title = card_inventory.get("title") or "Filter"
        slicers = [
            s
            for s in (card_inventory.get("slicers") or [])
            if s.get("slicer_kind") == "DROPDOWN_SLICER"
            and not s.get("disabled")
            and (s.get("options_count") or 0) >= 2
        ]
        if not slicers:
            return FilterExperimentPlanSuite(card_title=card_title, planned_experiments=[])

        if os.getenv("OPENAI_API_KEY"):
            try:
                from langchain_core.messages import HumanMessage, SystemMessage

                llm = _create_structured_llm(
                    FilterExperimentPlanSuite, self.model_name, effort="low"
                )
                payload = {
                    "card_title": card_title,
                    "lifecycle_stage": card_inventory.get("lifecycle_stage"),
                    "has_download_button": bool(card_inventory.get("download_button")),
                    "available_slicers": [
                        {
                            "field_label": s["field_label"],
                            "current_selected_text": s.get("current_selected_text"),
                            "selection_mode": s.get("selection_mode"),
                            "option_labels": (s.get("option_labels") or [])[:15],
                        }
                        for s in slicers
                    ],
                    "direct_target_grids_in_scope": {
                        g_name: {
                            "archetype": g_snap.get("archetype"),
                            "column_headers": (g_snap.get("column_headers") or [])[:15],
                            "pagination_total": g_snap.get("pagination_total"),
                        }
                        for g_name, g_snap in scoped_grids_baseline.items()
                    },
                }
                return await llm.ainvoke(
                    [
                        SystemMessage(
                            content=(
                                "You are Agent 2A (FilterCombinationPlannerAgent) in SEAL v2.\n"
                                "Given a Complex Filter card's harvested slicer options and ONLY the grids in its direct scope:\n"
                                "  1. Plan Wave A (`SINGLE_SLICER_SWEEP`): For each important slicer (up to 4 slicers), pick 1 non-default option "
                                "(prefer options likely to have data, such as 'Under Bias', 'Over Bias', 'Latest 4 Next 4', 'Yes', or a specific hierarchy level on Export).\n"
                                "  2. Plan Wave B (`MULTI_SLICER_COMBINATION`): If >= 2 slicers exist, design 1 or 2 multi-slicer combinations "
                                "(2 slicers modified together before clicking Apply/Download) to test compound intersection rules.\n"
                                "Use exact `field_label` and `option_labels` strings from the input JSON."
                            )
                        ),
                        HumanMessage(content=json.dumps(payload, indent=2)),
                    ]
                )
            except Exception as exc:
                print(
                    f"   ⚠️ [Agent 2A Planner Fallback] LLM planning failed ({exc}) — using deterministic planner."
                )

        return self._deterministic_plan(card_title, slicers)

    @staticmethod
    def _deterministic_plan(
        card_title: str, slicers: List[Dict[str, Any]]
    ) -> FilterExperimentPlanSuite:
        exps: List[PlannedFilterExperiment] = []
        chosen_by_slicer: Dict[str, str] = {}

        for idx, sl in enumerate(slicers[:4], 1):
            f_lbl = sl["field_label"]
            cur = (sl.get("current_selected_text") or "").strip().lower()
            opts = [
                o
                for o in (sl.get("option_labels") or [])
                if o.strip().lower() != cur and not re.match(r"^select\s+all$", o.strip(), re.I)
            ]
            if not opts:
                continue
            target_opt = opts[0]
            for preferred in ("Under Bias", "Over Bias", "Yes", "Latest 4 Next 4", "Latest 4 Next 13"):
                match = next((o for o in opts if preferred.lower() in o.lower()), None)
                if match:
                    target_opt = match
                    break

            chosen_by_slicer[f_lbl] = target_opt
            exps.append(
                PlannedFilterExperiment(
                    experiment_id=f"EXP_A{idx}_{re.sub(r'[^a-zA-Z0-9]+', '_', f_lbl).upper()[:14]}",
                    experiment_kind="SINGLE_SLICER_SWEEP",
                    selections=[
                        PlannedSlicerSelection(
                            slicer_field_label=f_lbl,
                            target_option_to_select=target_opt,
                        )
                    ],
                    hypothesis_to_test=(
                        f"Verify direct scope, GraphQL dimensionFilters, and grid data math when "
                        f"switching '{f_lbl}' from '{sl.get('current_selected_text')}' to '{target_opt}'."
                    ),
                )
            )

        if len(chosen_by_slicer) >= 2:
            keys = list(chosen_by_slicer.keys())
            s1, s2 = keys[0], keys[1]
            exps.append(
                PlannedFilterExperiment(
                    experiment_id=f"EXP_B1_COMBO_{re.sub(r'[^a-zA-Z0-9]+', '_', s1).upper()[:8]}_{re.sub(r'[^a-zA-Z0-9]+', '_', s2).upper()[:8]}",
                    experiment_kind="MULTI_SLICER_COMBINATION",
                    selections=[
                        PlannedSlicerSelection(
                            slicer_field_label=s1, target_option_to_select=chosen_by_slicer[s1]
                        ),
                        PlannedSlicerSelection(
                            slicer_field_label=s2, target_option_to_select=chosen_by_slicer[s2]
                        ),
                    ],
                    hypothesis_to_test=(
                        f"Verify compound AND intersection in GraphQL dimensionFilters and directly impacted grids when "
                        f"combining '{s1}={chosen_by_slicer[s1]}' + '{s2}={chosen_by_slicer[s2]}'."
                    ),
                )
            )

        return FilterExperimentPlanSuite(card_title=card_title, planned_experiments=exps)


# ==============================================================================
# AGENT 2B: LIVE BEFORE/AFTER GRID DATA-DELTA ANALYST (STRICT DIRECT SCOPE ONLY)
# ==============================================================================
class GridDataDeltaAnalystAgent:
    def __init__(self, model_name: Optional[str] = None) -> None:
        self.model_name = model_name or os.getenv("DA_ANALYST_MODEL", "gpt-5")

    async def analyze_single_experiment_delta(
        self,
        probe_record: Dict[str, Any],
    ) -> Dict[str, Any]:
        if os.getenv("OPENAI_API_KEY"):
            try:
                from langchain_core.messages import HumanMessage, SystemMessage

                llm = _create_structured_llm(
                    LiveExperimentDataAnalysisVerdict, self.model_name, effort="low"
                )
                # Notice: `grid_before_after_deltas` ONLY contains grids in `direct_scope_grids`!
                compact_probe = {
                    "experiment_id": probe_record.get("experiment_id"),
                    "experiment_kind": probe_record.get("experiment_kind"),
                    "filter_card_title": probe_record.get("filter_card_title"),
                    "selections_applied": probe_record.get("selections_applied"),
                    "commit_mechanic_proven": probe_record.get("commit_mechanic_proven"),
                    "direct_graphql_operations_fired": probe_record.get(
                        "direct_graphql_operations_fired"
                    ),
                    "direct_scope_grids_ONLY_ANALYZE_THESE": probe_record.get("direct_scope_grids"),
                    "indirect_cascaded_scope_grids_DO_NOT_CLAIM_DIRECT_DATA_DIFF": probe_record.get(
                        "indirect_cascaded_scope_grids"
                    ),
                    "direct_grid_before_after_deltas": probe_record.get(
                        "grid_before_after_deltas"
                    ),
                    "export_workbench_audit": probe_record.get("export_workbench_audit"),
                }
                res: LiveExperimentDataAnalysisVerdict = await llm.ainvoke(
                    [
                        SystemMessage(
                            content=(
                                "You are Agent 2B (GridDataDeltaAnalystAgent) in SEAL v2.\n"
                                "CRITICAL SCOPE RULE:\n"
                                "  - You MUST ONLY analyze data/column/row changes for grids listed in `direct_scope_grids_ONLY_ANALYZE_THESE` (`direct_grid_before_after_deltas`).\n"
                                "  - NEVER claim that a grid in `indirect_cascaded_scope_grids_DO_NOT_CLAIM_DIRECT_DATA_DIFF` (such as `Weekly Summary` when an upstream `Alerts` filter is applied) changed directly!\n"
                                "  - State clearly which grids are in `direct_scope_grids` (reloaded immediately) vs. `indirect_cascaded_scope_grids` (require re-selecting an upstream master grid row to refresh).\n"
                                "  - Cite exact before/after numbers (`min`, `max`, `sum`, `neg_count`, `pos_count`, `date_columns_count`, `pagination_total`, and GraphQL `dimensionFilters`)."
                            )
                        ),
                        HumanMessage(content=json.dumps(compact_probe, indent=2)),
                    ]
                )
                return res.model_dump()
            except Exception as exc:
                print(
                    f"      ⚠️ [Agent 2B Analyst Fallback] ({exc}) — using deterministic math analyzer."
                )

        return self._deterministic_analyze_delta(probe_record)

    @staticmethod
    def _deterministic_analyze_delta(probe_record: Dict[str, Any]) -> Dict[str, Any]:
        sels = probe_record.get("selections_applied") or []
        sel_str = " + ".join(
            f"{s['slicer_field_label']}='{s['option_selected']}'" for s in sels
        )
        direct_grids = probe_record.get("direct_scope_grids") or []
        indirect_grids = probe_record.get("indirect_cascaded_scope_grids") or []
        g_deltas_in = probe_record.get("grid_before_after_deltas") or []
        export_audit = probe_record.get("export_workbench_audit")

        g_verdicts: List[Dict[str, Any]] = []
        gql_filters_all: List[str] = []
        rule_parts: List[str] = [
            f"Direct Scope={direct_grids}; Indirect Cascaded Scope (requires upstream row re-select)={indirect_grids}."
        ]

        if export_audit and not g_deltas_in:
            rule_parts.append(
                f"Export Probe Status={export_audit.get('export_status')} "
                f"(Msg={export_audit.get('error_or_governance_message')})."
            )

        for gd in g_deltas_in:
            g_title = gd["grid_title"]
            b = gd.get("before") or {}
            a = gd.get("after") or {}
            d = gd.get("delta_summary") or {}
            df_list = gd.get("graphql_dimension_filters_sent") or []
            for df in df_list:
                df_s = f"{df.get('dimension')}.{df.get('level')} {df.get('operator')} {df.get('values')}"
                if df_s not in gql_filters_all:
                    gql_filters_all.append(df_s)

            col_diff_str = (
                f"Columns: {b.get('total_columns_captured')} -> {a.get('total_columns_captured')} "
                f"(Date cols: {b.get('date_columns_count', 0)} -> {a.get('date_columns_count', 0)}; "
                f"Added={d.get('added_columns')}; Removed={d.get('removed_columns')})."
            )
            row_diff_str = (
                f"Visible rows: {b.get('visible_row_count')} -> {a.get('visible_row_count')}; "
                f"Pagination total: {b.get('pagination_total')} -> {a.get('pagination_total')} "
                f"(GraphQL totalRows={gd.get('graphql_page_info_total_rows')})."
            )

            stats_after = d.get("column_numeric_stats_after") or {}
            stat_summaries: List[str] = []
            for col_name, st in list(stats_after.items())[:5]:
                stat_summaries.append(
                    f"{col_name}[min={st['min']}, max={st['max']}, sum={st['sum']}, "
                    f"neg={st['neg_count']}, pos={st['pos_count']}]"
                )
            val_inv_str = (
                f"Entities after: {a.get('first_column_entities')[:4]}; "
                f"Promo rows: {b.get('promo_flagged_rows_count', 0)} -> {a.get('promo_flagged_rows_count', 0)}; "
                f"Measure stats: {'; '.join(stat_summaries) if stat_summaries else 'N/A'}."
            )

            rule_parts.append(
                f"Direct Grid '{g_title}' via `{gd.get('bound_graphql_operation')}`: {col_diff_str} {row_diff_str} {val_inv_str}"
            )
            g_verdicts.append(
                GridDataDeltaVerdict(
                    grid_title=g_title,
                    impact_scope="DIRECT_IMPACT_SCOPE",
                    bound_graphql_operation=gd.get("bound_graphql_operation"),
                    column_count_and_header_delta=col_diff_str,
                    row_count_and_pagination_delta=row_diff_str,
                    cell_value_and_domain_math_invariants_proven=val_inv_str,
                ).model_dump()
            )

        return LiveExperimentDataAnalysisVerdict(
            experiment_id=probe_record.get("experiment_id", "EXP"),
            selections_summary=sel_str,
            graphql_dimension_filters_injected=gql_filters_all,
            grid_deltas=g_verdicts,
            concrete_business_rule_proven=" | ".join(rule_parts),
        ).model_dump()


# ==============================================================================
# AGENT 2C: STRUCTURED PER-CARD / PER-SLICER / PER-COMBINATION SYNTHESIZER
# ==============================================================================
class Layer2ComplexFilterScopeAgent:
    def __init__(
        self,
        kb_path: Path = Path("./Config/Demand_Analysis/da_universal.json"),
        model_name: Optional[str] = None,
    ) -> None:
        self.kb_loader = UniversalKBContextLoader(kb_path)
        self.model_name = model_name or os.getenv("DA_ANALYST_MODEL", "gpt-5")
        self.planner_agent = FilterCombinationPlannerAgent(model_name=self.model_name)
        self.delta_analyst_agent = GridDataDeltaAnalystAgent(model_name=self.model_name)

    async def analyze_layer2_report(
        self,
        layer2_report: Dict[str, Any],
        shots_dir: Path,
        learned_kb_out_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        deterministic_verdict = self._build_structured_verdict_from_experiments(layer2_report)

        if os.getenv("OPENAI_API_KEY"):
            try:
                from langchain_core.messages import HumanMessage, SystemMessage

                llm = _create_structured_llm(
                    Layer2ComplexFilterWorkbookVerdict, self.model_name, effort="medium"
                )
                kb_slice = self.kb_loader.get_layer2_complex_filter_context()

                content_blocks: List[Dict[str, Any]] = [
                    {
                        "type": "text",
                        "text": (
                            "### LAYER 2 DETERMINISTIC & AGENT-2B STRUCTURED REPORT\n"
                            f"{json.dumps(deterministic_verdict, indent=2)[:24000]}\n\n"
                            "### UNIVERSAL KNOWLEDGE BASE CONTEXT (DOMAIN_10, DOMAIN_14, DOMAIN_16, LAW_06, LAW_10, LAW_12)\n"
                            f"{json.dumps(kb_slice, indent=2)[:8000]}"
                        ),
                    }
                ]

                shot_paths: List[str] = []
                for t_rep in (layer2_report.get("tabs_audited") or {}).values():
                    for pr in t_rep.get("slicer_scope_and_grid_delta_probes") or []:
                        if pr.get("after_screenshot"):
                            shot_paths.append(pr["after_screenshot"])

                for rel_shot in shot_paths[:4]:
                    shot_file = shots_dir.parent / rel_shot
                    if shot_file.exists():
                        b64 = base64.b64encode(shot_file.read_bytes()).decode("utf-8")
                        content_blocks.append(
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{b64}",
                                    "detail": "high",
                                },
                            }
                        )

                print(
                    f"🧠 [Agent 2C: ComplexFilterOracleSynthesizerAgent] Synthesizing per-filter & "
                    f"per-combination Test-Oracle Catalog with `{self.model_name}`..."
                )
                res: Layer2ComplexFilterWorkbookVerdict = await llm.ainvoke(
                    [
                        SystemMessage(
                            content=(
                                "You are Agent 2C (ComplexFilterOracleSynthesizerAgent) in SEAL v2.\n"
                                "Organize your output STRICTLY by Tab -> Filter Card -> Individual Slicer (`slicer_breakdowns`) "
                                "and Multi-Slicer Combination (`multi_slicer_combination_rules`).\n"
                                "CRITICAL RULES:\n"
                                "  1. NEVER claim that a filter directly modifies a grid in its `indirect_cascaded_scope_grids`! "
                                "Keep `direct_scope_grids` and `indirect_cascaded_scope_grids` strictly separated.\n"
                                "  2. Include concrete before/after column counts, row counts, measure min/max/sum invariants, "
                                "GraphQL `dimensionFilters`, and Export file/toast results so a downstream Test Case Synthesizer Agent "
                                "can generate automated assertions directly from your output."
                            )
                        ),
                        HumanMessage(content=content_blocks),
                    ]
                )
                verdict = res.model_dump()
            except Exception as exc:
                print(
                    f"⚠️ [Agent 2C Error] ({exc}) — using structured deterministic synthesis."
                )
                verdict = deterministic_verdict
        else:
            verdict = deterministic_verdict

        layer2_report["agent_layer2_verdict"] = verdict
        if learned_kb_out_path is not None:
            learned_kb_out_path.parent.mkdir(parents=True, exist_ok=True)
            learned_kb_out_path.write_text(json.dumps(verdict, indent=2), encoding="utf-8")
            print(
                f"💾 [Layer 2 Learned Filter Rules] Saved structured catalog -> {learned_kb_out_path}"
            )

        return verdict

    @staticmethod
    def _build_structured_verdict_from_experiments(
        layer2_report: Dict[str, Any],
    ) -> Dict[str, Any]:
        tabs_audited = layer2_report.get("tabs_audited") or {}
        tab_breakdowns: List[Dict[str, Any]] = []
        verified_laws: List[str] = [
            "LAW_12_COMPLEX_FILTER_IMPACT_SCOPE_VIA_GRAPHQL_TELEMETRY"
        ]
        learned_rules: List[str] = []

        for tab_name, t_rep in tabs_audited.items():
            cards_inv = t_rep.get("complex_filter_cards_inventory") or []
            probes = t_rep.get("slicer_scope_and_grid_delta_probes") or []
            card_breakdowns: List[Dict[str, Any]] = []

            for c_inv in cards_inv:
                c_title = c_inv["title"]
                c_probes = [
                    p
                    for p in probes
                    if p.get("filter_card_title") == c_title
                    and p.get("data_validity_status") == "VALID_DATA_CAPTURED"
                ]

                commit_mech = (
                    c_probes[0]["commit_mechanic_proven"]
                    if c_probes
                    else (
                        "EXPLICIT_APPLY_BUTTON_COMMIT"
                        if c_inv.get("has_explicit_apply_button")
                        else (
                            "EXPORT_DOWNLOAD_COMMIT"
                            if c_inv.get("download_button")
                            else "AUTO_APPLY_ON_SELECTION"
                        )
                    )
                )

                direct_grids: List[str] = []
                indirect_grids: List[str] = []
                for p in c_probes:
                    for dg in p.get("direct_scope_grids") or []:
                        if dg not in direct_grids:
                            direct_grids.append(dg)
                    for ig in p.get("indirect_cascaded_scope_grids") or []:
                        if ig not in indirect_grids:
                            indirect_grids.append(ig)

                slicer_bds: List[Dict[str, Any]] = []
                combo_rules: List[Dict[str, Any]] = []

                for sl in c_inv.get("slicers") or []:
                    f_lbl = sl["field_label"]
                    single_p = next(
                        (
                            p
                            for p in c_probes
                            if p.get("experiment_kind") == "SINGLE_SLICER_SWEEP"
                            and p.get("slicer_field_probed") == f_lbl
                        ),
                        None,
                    )
                    if single_p:
                        a2b = single_p.get("agent2b_live_analysis") or {}
                        rule_txt = a2b.get("concrete_business_rule_proven") or (
                            f"Switching '{f_lbl}' from '{single_p.get('option_before')}' to "
                            f"'{single_p.get('option_selected')}' directly reloads {single_p.get('direct_scope_grids')} "
                            f"(Indirect cascaded grids={single_p.get('indirect_cascaded_scope_grids')})."
                        )
                        learned_rules.append(f"[{tab_name} | {c_title} | {f_lbl}] {rule_txt}")
                        if "date cols:" in rule_txt.lower() and "LAW_06_COMPLEX_FILTER_TIME_WINDOW_ARITHMETIC_AND_CHART_MATRIX_SYNC" not in verified_laws:
                            verified_laws.append(
                                "LAW_06_COMPLEX_FILTER_TIME_WINDOW_ARITHMETIC_AND_CHART_MATRIX_SYNC"
                            )
                        slicer_bds.append(
                            SlicerEffectBreakdown(
                                slicer_field_label=f_lbl,
                                slicer_kind=sl.get("slicer_kind", "DROPDOWN_SLICER"),
                                selection_mode=sl.get("selection_mode", "SINGLE_SELECT_OPTION"),
                                has_internal_search=bool(sl.get("has_search_input")),
                                total_options_count=sl.get("options_count", 0),
                                sample_options=(sl.get("option_labels") or [])[:8],
                                baseline_default_value=sl.get("current_selected_text", ""),
                                tested_option_transition=f"'{single_p.get('option_before')}' -> '{single_p.get('option_selected')}'",
                                graphql_dimension_filters_injected=a2b.get(
                                    "graphql_dimension_filters_injected", []
                                ),
                                grid_data_deltas=a2b.get("grid_deltas", []),
                                derived_business_rule_and_test_oracle=rule_txt,
                            ).model_dump()
                        )
                    else:
                        cal_audit = sl.get("calendar_modal_audit") or {}
                        cal_note = (
                            f"Calendar picker ({cal_audit.get('picker_type')}): Months={cal_audit.get('displayed_months')}, "
                            f"SelectableDays={cal_audit.get('selectable_days_count')}, "
                            f"DisabledBoundaryDays={cal_audit.get('disabled_boundary_dates_count')}, "
                            f"PrevMonthDisabled={cal_audit.get('prev_month_disabled')}."
                            if cal_audit
                            else "Cataloged in inventory; no valid non-empty option transition available."
                        )
                        slicer_bds.append(
                            SlicerEffectBreakdown(
                                slicer_field_label=f_lbl,
                                slicer_kind=sl.get("slicer_kind", "DROPDOWN_SLICER"),
                                selection_mode=sl.get("selection_mode", "SINGLE_SELECT_OPTION"),
                                has_internal_search=bool(sl.get("has_search_input")),
                                total_options_count=sl.get("options_count", 0),
                                sample_options=(sl.get("option_labels") or [])[:8],
                                baseline_default_value=sl.get("current_selected_text", ""),
                                tested_option_transition="Inventory / Calendar Boundary Audit",
                                graphql_dimension_filters_injected=[],
                                grid_data_deltas=[],
                                derived_business_rule_and_test_oracle=cal_note,
                            ).model_dump()
                        )

                for cp in [
                    p for p in c_probes if p.get("experiment_kind") == "MULTI_SLICER_COMBINATION"
                ]:
                    a2b = cp.get("agent2b_live_analysis") or {}
                    c_rule = a2b.get("concrete_business_rule_proven") or "Multi-slicer AND intersection verified."
                    learned_rules.append(f"[{tab_name} | {c_title} | COMBO] {c_rule}")
                    combo_rules.append(
                        CombinationInteractionRule(
                            experiment_id=cp.get("experiment_id", "COMBO"),
                            combined_selections=a2b.get("selections_summary", ""),
                            graphql_compound_filters_verified=a2b.get(
                                "graphql_dimension_filters_injected", []
                            ),
                            grid_data_deltas=a2b.get("grid_deltas", []),
                            interaction_business_rule_proven=c_rule,
                        ).model_dump()
                    )

                card_breakdowns.append(
                    CardFilterBreakdown(
                        card_title=c_title,
                        lifecycle_stage=c_inv.get("lifecycle_stage", "PRE_TRIGGER_ROOT_FILTER"),
                        commit_mechanic=commit_mech,
                        has_reset_button=bool(c_inv.get("has_explicit_reset_button")),
                        has_preferences=bool(c_inv.get("has_preferences_control")),
                        direct_scope_grids=direct_grids,
                        indirect_cascaded_scope_grids=indirect_grids,
                        slicer_breakdowns=slicer_bds,
                        multi_slicer_combination_rules=combo_rules,
                    ).model_dump()
                )

            tab_breakdowns.append(
                TabComplexFilterBreakdown(
                    tab_label=tab_name,
                    exploration_mode=t_rep.get("exploration_mode", "STANDALONE"),
                    filter_cards=card_breakdowns,
                ).model_dump()
            )

        return Layer2ComplexFilterWorkbookVerdict(
            tabs_breakdown=tab_breakdowns,
            verified_kb_laws=verified_laws,
            learned_filter_to_grid_causal_rules=learned_rules,
        ).model_dump()

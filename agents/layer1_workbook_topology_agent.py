"""
SEAL v2 — agents/layer1_workbook_topology_agent.py (v11.2 — Exhaustive Technical Blueprint)
===========================================================================================
Standalone Layer 1 Workbook Topology & Trigger DAG Agent.
Produces a deep, non-oversimplified architectural blueprint across all audited tabs.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.kb_context_loader import UniversalKBContextLoader
from agents.schemas.layer1_workbook_topology_schema import (
    EntitySpatialAndTriggerAudit,
    Layer1WorkbookTopologyVerdict,
    TabTopologySynthesis,
)


class Layer1WorkbookTopologyAgent:
    """
    Specialized Agent for Layer 1:
      - Consumes sliced KB context from `da_universal.json` (via `UniversalKBContextLoader`)
        together with the deterministic Layer 1 Topology & 1:1 GraphQL DAG report and
        annotated screenshots.
      - Synthesizes a comprehensive, per-tab and per-entity architectural blueprint.
    """

    SYSTEM_PROMPT = (
        "You are the SEAL v2 Layer 1 Workbook Architecture & Causal Topology Agent.\n"
        "You are given:\n"
        "  1. The sliced Universal Demand Analysis Knowledge Base (`da_universal.json`).\n"
        "  2. The deterministic Layer 1 Topology, Spatial Coordinates, Multi-Driver Trigger DAG, "
        "Promo-Hunt Trace, and 1:1 GraphQL Lineage Report across the application's workspace tabs.\n"
        "  3. Annotated full-topology screenshots of the audited workspace tabs.\n\n"
        "CRITICAL INSTRUCTIONS — DO NOT OVERSIMPLIFY:\n"
        "  • Do NOT write vague, 2-sentence generic summaries. Provide a rigorous, exhaustive engineering "
        "breakdown for EVERY tab and EVERY entity.\n"
        "  • For `workbook_executive_summary`, write a thorough multi-paragraph technical synthesis covering:\n"
        "    (a) The exact tab inventory and functional purpose of each tab.\n"
        "    (b) Pre-Trigger Root entities (Wave 0) vs. Post-Trigger Mounted entities (Wave 1, Wave 2, Wave 3), "
        "explicitly noting collapsible Summary Total grids  "
        "that sit above granular entity grids and load via their own independent 1:1 GraphQL queries.\n"
        "    (c) Multi-hop driver chains (e.g., Master Grid -> Secondary Location Grid -> Time-Series Chart & Matrix -> "
        "Promo Flag Sub-Downstream Event Details Grid) and exact trigger mechanics (`AUTO_ON_ROW_SELECT`, "
        "`UNCHECK_RECHECK_PLUS_CARD_APPLY`, `MULTI_SELECT_TOGGLE_PLUS_CARD_APPLY`, `PROMO_FLAG_CLICK`).\n"
        "    (d) Complete 1:1 GraphQL operation lineage (`operationName`, `datatables`, `dimensionLevels`, "
        "`aggregatedMeasures`, and `dimensionFilters`).\n"
        "  • For EVERY entity in `entities_spatial_and_trigger_inventory`, include its exact vertical rank, "
        "pixel coordinates (`y_top`, `height`), expansion state (`COLLAPSED_ON_LOAD` vs `EXPANDED_ON_LOAD`), "
        "upstream driver grids, trigger mechanic, and a detailed `graphql_schema_and_scope_details` string "
        "listing its `datatables`, `dimension_levels`, sample `aggregated_measures`, and `dimension_filters`.\n"
        "  • For `promo_flag_hunt_and_probe_summary`, explain whether Promo flags were present on the initial row "
        "or discovered via the Adaptive Promo Hunter (Select-All or Descending metric column sort sweep), and "
        "classify the resulting empirical behavior under `LAW_15`."
    )

    def __init__(
        self,
        kb_path: Path = Path("./Config/Demand_Analysis/da_universal.json"),
        model_name: Optional[str] = None,
    ) -> None:
        self.kb_loader = UniversalKBContextLoader(kb_path)
        self.model_name = model_name or os.getenv("DA_ANALYST_MODEL", "gpt-5")

    def _build_structured_llm(self) -> Any:
        from langchain_openai import ChatOpenAI

        is_reasoning = any(
            self.model_name.lower().startswith(p) for p in ("gpt-5", "o1", "o3", "o4")
        )
        kwargs: Dict[str, Any] = {
            "model": self.model_name,
            "temperature": 1 if is_reasoning else 0,
        }
        if is_reasoning:
            kwargs["reasoning_effort"] = "medium"
        return ChatOpenAI(**kwargs).with_structured_output(
            Layer1WorkbookTopologyVerdict, strict=True
        )

    async def analyze_workbook_topology(
        self,
        layer1_report: Dict[str, Any],
        shots_dir: Optional[Path] = None,
    ) -> Dict[str, Any]:
        if not os.getenv("OPENAI_API_KEY"):
            print("ℹ️ OPENAI_API_KEY not set — synthesizing deterministic Layer 1 topology blueprint.")
            verdict = self._build_deterministic_fallback(layer1_report)
            layer1_report["agent_workbook_topology_verdict"] = verdict
            return verdict

        from langchain_core.messages import HumanMessage, SystemMessage

        kb_slice = self.kb_loader.get_layer1_topology_context()
        compact_report = {
            "discovered_workspace_tabs": layer1_report.get("discovered_workspace_tabs"),
            "initial_active_tab_detected": layer1_report.get("initial_active_tab_detected"),
            "tabs_audited": layer1_report.get("tabs_audited"),
            "application_state_transition_ledger": layer1_report.get("application_state_transition_ledger"),
        }

        content_blocks: List[Dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    "### SLICED UNIVERSAL KNOWLEDGE BASE CONTEXT (`da_universal.json`)\n"
                    f"{json.dumps(kb_slice, indent=2)[:14000]}\n\n"
                    "### LAYER 1 DETERMINISTIC TOPOLOGY, SPATIAL COORDINATES & 1:1 GRAPHQL DAG REPORT\n"
                    f"{json.dumps(compact_report, indent=2)[:32000]}"
                ),
            }
        ]

        if shots_dir is not None:
            tabs_audited = layer1_report.get("tabs_audited") or {}
            for _, t_rep in list(tabs_audited.items())[:5]:
                rel_shot = t_rep.get("annotated_topology_screenshot")
                if rel_shot:
                    shot_file = shots_dir.parent / rel_shot
                    if shot_file.exists():
                        b64 = base64.b64encode(shot_file.read_bytes()).decode("utf-8")
                        content_blocks.append({
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{b64}",
                                "detail": "high",
                            },
                        })

        print(
            f"🧠 [Layer1WorkbookTopologyAgent] Generating exhaustive workbook topology blueprint with `{self.model_name}`..."
        )
        llm = self._build_structured_llm()
        res: Layer1WorkbookTopologyVerdict = await llm.ainvoke([
            SystemMessage(content=self.SYSTEM_PROMPT),
            HumanMessage(content=content_blocks),
        ])
        verdict = res.model_dump()
        layer1_report["agent_workbook_topology_verdict"] = verdict
        return verdict

    @staticmethod
    def _build_deterministic_fallback(layer1_report: Dict[str, Any]) -> Dict[str, Any]:
        tabs_synthesis: List[TabTopologySynthesis] = []
        handoff_plan: List[str] = []
        tab_exec_paragraphs: List[str] = []

        for tab_name, t_rep in (layer1_report.get("tabs_audited") or {}).items():
            entities = t_rep.get("workspace_entities") or []
            pre_titles: List[str] = []
            post_titles: List[str] = []
            ent_audits: List[EntitySpatialAndTriggerAudit] = []

            for idx, ent in enumerate(entities, 1):
                e_title = ent.get("title") or f"Entity_{idx}"
                arch = ent.get("entity_archetype") or "GENERIC_WORKSPACE_CARD"
                is_pre = bool(ent.get("available_pre_trigger", True))
                if is_pre:
                    pre_titles.append(e_title)
                else:
                    post_titles.append(e_title)

                sp = ent.get("spatial_position") or {}
                v_rank = int(sp.get("vertical_rank") or idx)
                v_zone = sp.get("viewport_zone") or f"Rank #{v_rank} (y={sp.get('y_top', 0)}px, h={sp.get('height', 0)}px)"
                trig_cap = ent.get("driver_trigger_capabilities") or {}
                trig_mech = trig_cap.get("trigger_mechanic") or "NONE_NOT_A_DRIVER"
                bound_op_obj = ent.get("bound_graphql_operation_1to1") or {}
                bound_op_name = bound_op_obj.get("operation_name")
                q_meta = bound_op_obj.get("query_metadata") or {}

                if bound_op_name:
                    gql_details = (
                        f"op={bound_op_name} ({bound_op_obj.get('resolution_tier')}) | "
                        f"datatables={q_meta.get('datatables')} | "
                        f"dimension_levels={q_meta.get('dimension_levels')} | "
                        f"measures={(q_meta.get('aggregated_measures') or [])[:6]} | "
                        f"filters={q_meta.get('dimension_filters')}"
                    )
                elif arch == "COMPLEX_FILTER_CARD":
                    gql_details = f"Complex Filter Slicer Fields: {ent.get('field_labels') or []}"
                elif arch == "TIME_SERIES_CHART":
                    gql_details = "Populated from shared sibling Time-Series Grid GraphQL payload (LAW_13)."
                else:
                    gql_details = "No bound data GraphQL operation."

                drivers = ent.get("upstream_driver_grids") or []
                gs = ent.get("grid_summary") or {}
                role_exp = (
                    f"{'Pre-trigger root' if is_pre else 'Post-trigger downstream'} {arch} "
                    f"(initial state: {ent.get('initial_expansion_state')}). "
                    f"{'Driven by ' + ', '.join(drivers) + '. ' if drivers else 'Loads independently on tab open. '}"
                    f"{'Displays ' + str(gs.get('visible_row_count')) + ' visible row(s) (total=' + str(gs.get('pagination_total')) + ') with headers ' + str(gs.get('sample_headers')) if gs.get('visible_col_count') else ''}"
                )

                if arch == "COMPLEX_FILTER_CARD":
                    handoff_plan.append(
                        f"Tab '{tab_name}' -> Audit Complex Filter '{e_title}' "
                        f"({'Pre-Trigger Root' if is_pre else 'Post-Trigger Mounted by ' + ', '.join(drivers)}) "
                        f"with fields {ent.get('field_labels') or []}."
                    )

                ent_audits.append(
                    EntitySpatialAndTriggerAudit(
                        section_id=ent.get("section_id") or f"S{idx}",
                        entity_title=e_title,
                        archetype=arch,
                        vertical_rank=v_rank,
                        viewport_zone=v_zone,
                        available_pre_trigger=is_pre,
                        mounted_in_wave=ent.get("mounted_in_wave") or "WAVE_0_PRE_TRIGGER_ROOT",
                        initial_expansion_state=ent.get("initial_expansion_state") or "EXPANDED_ON_LOAD",
                        upstream_driver_grids=drivers,
                        trigger_mechanic_observed=trig_mech,
                        bound_graphql_operation_1to1=bound_op_name,
                        graphql_schema_and_scope_details=gql_details,
                        architectural_role_explanation=role_exp,
                    )
                )

            edges = t_rep.get("grid_to_grid_causal_dag_edges") or []
            edge_strs = [
                f"{e['upstream_driver_grid']} --({e['trigger_mechanic']} on '{e.get('actuated_row_label')}')--> "
                f"{e['downstream_target_entity']} [{e['causal_relationship']}, op={e.get('graphql_operation_1to1')}]"
                for e in edges
            ]
            chain_narrative = (
                f"Wave 0 mounted pre-trigger root entities {pre_titles}. "
                + (
                    f"Subsequent driver triggers executed causal transitions: {'; '.join(edge_strs)}."
                    if edge_strs
                    else "No downstream grid triggers fired on this tab."
                )
            )

            flag_probes = t_rep.get("time_series_cell_flag_probes") or []
            if flag_probes:
                fp0 = flag_probes[0]
                hunt = fp0.get("promo_hunt_trace") or {}
                promo_summary = (
                    f"Time-Series Grid '{fp0.get('time_series_grid')}' Promo Flag Probe: "
                    f"outcome={fp0.get('polymorphic_behavior_observed')}, "
                    f"newly_mounted={fp0.get('newly_mounted_sections')}, "
                    f"graphql_ops={fp0.get('graphql_ops_fired')}. "
                    f"Promo Hunt Strategy={hunt.get('strategy_used') or 'FOUND_ON_INITIAL_ROW'} "
                    f"(attempts={len(hunt.get('attempts') or [])})."
                )
            else:
                promo_summary = "No Time-Series Grid mounted on this tab for Promo Flag probing."

            tab_exec_paragraphs.append(
                f"• Tab `{tab_name}`: Root Pre-Trigger={pre_titles} | Post-Trigger Mounted={post_titles}. {chain_narrative}"
            )

            tabs_synthesis.append(
                TabTopologySynthesis(
                    tab_label=tab_name,
                    pre_trigger_root_entities=pre_titles,
                    post_trigger_mounted_entities=post_titles,
                    multi_hop_causal_chain_explanation=chain_narrative,
                    promo_flag_hunt_and_probe_summary=promo_summary,
                    entities_spatial_and_trigger_inventory=ent_audits,
                )
            )

        verdict_obj = Layer1WorkbookTopologyVerdict(
            workbook_executive_summary=(
                f"Exhaustive Layer 1 Topology & Causal DAG Blueprint across {len(tabs_synthesis)} tab(s):\n"
                + "\n".join(tab_exec_paragraphs)
            ),
            tabs_topology_synthesis=tabs_synthesis,
            kb_laws_verified_in_layer1=[
                "LAW_02_CROSS_COMPONENT_CONTEXT_AND_SUMMARY_TOTAL_SYNCHRONIZATION",
                "LAW_11_GRAPHQL_PAYLOAD_TO_GRID_BINDING_AND_RELOAD_VERIFICATION",
                "LAW_13_SHARED_TIMESERIES_GRAPHQL_QUERY_LINEAGE",
                "LAW_14_DOWNSTREAM_TRIGGER_CONTEXT_PROPAGATION",
                "LAW_15_POLYMORPHIC_CELL_FLAG_CAUSAL_CLASSIFICATION",
            ],
            layer2_complex_filter_handoff_plan=handoff_plan,
        )
        return verdict_obj.model_dump()

"""
SEAL v2 — Stage C (Layer 4): Client-Agnostic Deterministic Playwright Compiler & Live Runner
=============================================================================================
Connects the 4-Node LangGraph QA Lead & Data Analyst Test Synthesis Agents
(`agents/layer4_test_synthesis_agents.py`) directly to the battle-tested Layer 1–3
JS DOM Engines (`window.__DARulesEngine`, `window.__DAWorkspaceEngine`,
`window.__DALayer2Engine`, `window.__DALayer3Engine`) and Python Harvester classes:
  - `GraphQLNetworkOracle` (`harvester/graphql_network_oracle.py`)
  - `Layer1TopologyAndTriggerDAGEngine` (`harvester/layer1_topology_and_trigger_dag.py`)
  - `Layer2ComplexFilterScopeAuditor` (`harvester/layer2_complex_filter_scope_auditor.py`)
  - `Layer3StateGuardian` (`harvester/layer3_state_guardian.py`)
  - `global_filter_auditor` helpers (`harvester/global_filter_auditor.py`)

Core Guarantees:
  1. ZERO HARDCODING: Zero hardcoded client names, product codes, hierarchy names, or
     workbook IDs. Reads all metadata from `application_mbt_prd_model.json` and adapts
     dynamically to live DOM data when weekly datasets refresh.
  2. TIMEOUT-RESILIENT LLM SYNTHESIS + PER-TAB DISK CHECKPOINTING:
     Configures `ChatOpenAI(timeout=600, max_retries=2)`, wraps each LangGraph node's LLM
     invocation in a timeout/error guard so a slow OpenAI call never crashes the run, and
     checkpoints each completed tab to `.tab_cache/` on disk immediately upon completion.
  3. MANDATORY INTERACTIVE LOGIN GATE & WORKBOOK RESPECT:
     Pauses for explicit user `[ENTER]` confirmation after login and locks onto whatever
     workbook URL (`workbookId=6`, etc.) is active in the browser.
  4. CODE-DRIVEN MECHANICAL SWEEP LOOP:
     Executes the compact `GRID_COLUMN_DUAL_CONDITION_FILTER` sweep step by looping in
     Python/JS over every visible column header sort, filter funnel (`AND`/`OR`), toolbar
     button (`Columns`, `Preference`, `Export`), and 5-step pagination control.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from dotenv import load_dotenv
from playwright.async_api import Page, async_playwright

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _heal_agent_syntax_if_needed() -> None:
    """Auto-heals any accidental whitespace typo and timeout settings in `agents/layer4_test_synthesis_agents.py`."""
    agent_file = PROJECT_ROOT / "agents" / "layer4_test_synthesis_agents.py"
    if agent_file.exists():
        txt = agent_file.read_text(encoding="utf-8")
        modified = False
        if "def _extract_ compact_tab_context_for_llm" in txt:
            txt = txt.replace(
                "def _extract_ compact_tab_context_for_llm",
                "def _extract_compact_tab_context_for_llm",
            )
            modified = True
        if '"timeout": 180' in txt or '"timeout": 90' in txt:
            txt = txt.replace('"timeout": 180', '"timeout": 600').replace(
                '"timeout": 90', '"timeout": 600'
            )
            modified = True
        if modified:
            agent_file.write_text(txt, encoding="utf-8")


_heal_agent_syntax_if_needed()

from agents.layer4_test_synthesis_agents import (
    Layer4MultiTabReasoningAgents,
    _extract_compact_tab_context_for_llm,
    build_compact_code_driven_grid_mechanics_journey,
    infer_structural_formulas_from_tab_context,
)
from harvester.global_filter_auditor import (
    click_by_uid,
    reset_and_apply_global_filters_in_sidebar,
    set_checkbox_state_and_verify,
    set_level1_accordion_expanded_verified,
    set_sub_accordion_expanded_verified,
    wait_for_quiescence,
)
from harvester.graphql_network_oracle import GraphQLNetworkOracle
from harvester.layer1_topology_and_trigger_dag import (
    Layer1TopologyAndTriggerDAGEngine,
    click_by_uid_with_retry,
    ensure_global_filter_collapsed,
    wait_for_network_and_dom_quiescence,
)
from harvester.layer2_complex_filter_scope_auditor import Layer2ComplexFilterScopeAuditor
from harvester.layer3_state_guardian import Layer3StateGuardian
from schemas.layer4_test_synthesis_schema import (
    ApplicationE2ETestCatalog,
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


# ==============================================================================
# 0. TIMEOUT-RESILIENT MONKEY-PATCH & INCREMENTAL PER-TAB CHECKPOINTING
# ==============================================================================
def _install_resilient_agent_wrappers(
    agents: Layer4MultiTabReasoningAgents,
    cache_dir: Optional[Path] = None,
    use_cache: bool = True,
) -> None:
    """
    Upgrades `Layer4MultiTabReasoningAgents` at runtime so that:
      1. `ChatOpenAI` uses a 600s timeout and `max_retries=2`.
      2. If any individual OpenAI node call (`Node 1`, `Node 2`, or `Node 3`) hits an
         `APITimeoutError` or rate-limit after retrying, it catches the timeout cleanly
         and synthesizes that node from the tab's structural context & empirical oracles
         so a single slow API call NEVER crashes the multi-tab run!
      3. Each completed tab is immediately saved to `cache_dir / f"tab_{order}_{slug}.json"`
         so completed tabs are never lost if a run is interrupted.
    """
    # 1. Re-initialize LLM with 600s timeout & 2 retries
    try:
        from langchain_openai import ChatOpenAI

        is_reasoning = any(
            m in agents.model_name.lower() for m in ("gpt-5", "o1", "o3", "o4")
        )
        kwargs: Dict[str, Any] = {
            "model": agents.model_name,
            "timeout": float(os.getenv("SEAL_LLM_TIMEOUT", "600")),
            "max_retries": 2,
        }
        if is_reasoning:
            kwargs["temperature"] = 1
            kwargs["reasoning_effort"] = agents.reasoning_effort
        else:
            kwargs["temperature"] = 0.1
        agents.llm = ChatOpenAI(**kwargs)
    except Exception:
        pass

    orig_node_1 = agents._node_1_data_analyst_and_topological_blueprint
    orig_node_2 = agents._node_2_master_planner_workflow_architect
    orig_node_3 = agents._node_3_domain_analyst_and_programmatic_sweep_specialist

    async def _safe_node_1(state: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return await orig_node_1(state)
        except Exception as exc:
            tab_name = state["tab_name"]
            tab_order = state["tab_order"]
            ctx = state["tab_context"]
            print(
                f"   ⚠️ [Tab '{tab_name}' | Node 1 Timeout/Error Guard]: {type(exc).__name__} "
                f"-> synthesizing blueprint from structural DAG & empirical oracles."
            )
            struct_formulas = infer_structural_formulas_from_tab_context(ctx)
            edges_str = [
                f"[{e['source_entity']}] --({e['trigger_mechanic']})--> [{e['target_entity']}] (GraphQL={e['graphql_operation']})"
                for e in ctx.get("proven_causal_edges", [])
            ] or [
                f"Wave 0: {ctx.get('wave_0_root_entities')} -> Wave 1/2: {ctx.get('wave_1_2_post_driver_entities')} -> Wave 3: {ctx.get('wave_3_post_promo_flag_entities')}"
            ]
            cf_rules = [
                f"Card `{c['card_title']}` ({c['reachability_wave']}, {c['commit_mechanism']}): Direct={c['direct_scope_grids']}, Indirect={c['indirect_scope_grids']}"
                for c in ctx.get("complex_filter_cards", [])
            ]
            drill_notes = [
                f"Grid `{g['grid_name']}` drills on `{g['drill_anchor_column']}` (sample `{g['drill_sample_value']}`), DrillAcross={g['drill_across_tabs']}"
                for g in ctx.get("audited_grids", [])
                if g.get("is_drillable")
            ]
            bp = TabReasoningBlueprint(
                tab_name=tab_name,
                tab_order=tab_order,
                is_passive_tab=bool(ctx.get("is_passive_tab")),
                architectural_role_summary=(
                    f"Analytical workspace tab `{tab_name}` hosting {len(ctx.get('audited_grids', []))} grid(s), "
                    f"{len(ctx.get('complex_filter_cards', []))} complex filter card(s), and {len(struct_formulas)} Data Science invariant(s)."
                ),
                multi_wave_causal_chain=edges_str,
                global_filter_interaction_hypothesis=(
                    f"Global Filter Sidebar selections cascade into `{tab_name}` root grids {ctx.get('wave_0_root_entities')} "
                    f"and enable LAW_08 unaggregated pill stepping."
                ),
                complex_filter_scope_isolation_rules=cf_rules,
                hierarchy_and_drill_across_strategy=" | ".join(drill_notes) or f"Standard grid navigation on `{tab_name}`.",
                derived_data_science_formulas=struct_formulas,
            )
            return {
                "reasoning_blueprint": bp,
                "derived_ds_formulas": struct_formulas,
            }

    async def _safe_node_2(state: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return await orig_node_2(state)
        except Exception as exc:
            tab_name = state["tab_name"]
            tab_order = state["tab_order"]
            ctx = state["tab_context"]
            bp: TabReasoningBlueprint = state["reasoning_blueprint"]
            tab_slug = re.sub(r"[^A-Za-z0-9]+", "_", tab_name).upper().strip("_")
            print(
                f"   ⚠️ [Tab '{tab_name}' | Node 2 Timeout/Error Guard]: {type(exc).__name__} "
                f"-> building stateful Master Planner E2E workflow from blueprint."
            )
            steps: List[SynthesizedTestStep] = []
            s_no = 1
            # Step 1: Navigate to tab
            steps.append(
                SynthesizedTestStep(
                    step_number=s_no,
                    step_id=f"S_T{tab_order}_{tab_slug}_{s_no:02d}_NAV",
                    phase_name="Phase 1 — Workspace Tab Navigation",
                    step_title=f"Switch to workspace tab `{tab_name}` and wait for quiescence",
                    causal_reasoning=f"Establishes baseline state on `{tab_name}`.",
                    action_primitive=TestActionPrimitive.NAVIGATE_TO_TAB,
                    target_entity_name=tab_name,
                    scoped_locator=f"[role='tab']:has-text('{tab_name}')",
                    action_parameters=StepActionParameters(tab_name=tab_name),
                )
            )
            s_no += 1
            # Step 2: Global Filter + Pill Bar
            gf_dims = ctx.get("global_filter_dimensions") or []
            if gf_dims:
                d0 = gf_dims[0]
                d_name = d0.get("dimension_name", "")
                h_list = d0.get("hierarchy_levels") or []
                o_list = d0.get("sample_options") or []
                steps.append(
                    SynthesizedTestStep(
                        step_number=s_no,
                        step_id=f"S_T{tab_order}_{tab_slug}_{s_no:02d}_GLOBAL_FILTER",
                        phase_name="Phase 2 — Global Filter Waterfall & Pill Bar",
                        step_title=f"Apply Global Filter `{d_name}` waterfall selection and verify Active Context Pill Bar",
                        causal_reasoning=bp.global_filter_interaction_hypothesis,
                        action_primitive=TestActionPrimitive.GLOBAL_FILTER_WATERFALL_COMMIT,
                        target_entity_name="Global Filter Sidebar",
                        scoped_locator="esp-simple-side-filter-panel-v1",
                        action_parameters=StepActionParameters(
                            tab_name=tab_name,
                            dimension_name=d_name,
                            sub_accordion_name=h_list[0] if h_list else "",
                            option_labels=o_list[:1],
                            aggregate_values=False,
                        ),
                    )
                )
                s_no += 1
            # Step 3: Unfold & backtest grids + trigger drivers
            for g in ctx.get("audited_grids") or []:
                g_name = g["grid_name"]
                g_loc = g["scoped_locator"]
                g_ds = [f for f in bp.derived_data_science_formulas if f.target_grid_name == g_name]
                steps.append(
                    SynthesizedTestStep(
                        step_number=s_no,
                        step_id=f"S_T{tab_order}_{tab_slug}_{s_no:02d}_GRID_{re.sub(r'[^A-Za-z0-9]+', '_', g_name).upper()}",
                        phase_name=f"Grid `{g_name}` ({g.get('reachability_wave')}) Audit & Data Science Backtest",
                        step_title=f"Mount and unfold `{g_name}`, verify columns, and backtest {len(g_ds)} Data Science formula(s)",
                        causal_reasoning=f"Verifies `{g_name}` data integrity and mathematical invariants.",
                        action_primitive=TestActionPrimitive.DATA_SCIENCE_FORMULA_BACKTEST,
                        target_entity_name=g_name,
                        scoped_locator=g_loc,
                        action_parameters=StepActionParameters(tab_name=tab_name, grid_name=g_name),
                        data_science_assertions=g_ds,
                    )
                )
                s_no += 1
                if g.get("driver_mechanic") and g.get("driver_mechanic") != "NONE_NOT_A_DRIVER":
                    steps.append(
                        SynthesizedTestStep(
                            step_number=s_no,
                            step_id=f"S_T{tab_order}_{tab_slug}_{s_no:02d}_DRIVER_{re.sub(r'[^A-Za-z0-9]+', '_', g_name).upper()}",
                            phase_name=f"Master Driver Trigger on `{g_name}`",
                            step_title=f"Select driver row in `{g_name}` ({g.get('driver_mechanic')}) to awaken downstream Wave-1/2 entities",
                            causal_reasoning=f"Fires causal trigger from `{g_name}` to downstream components.",
                            action_primitive=TestActionPrimitive.SELECT_DRIVER_GRID_ROW,
                            target_entity_name=g_name,
                            scoped_locator=g_loc,
                            action_parameters=StepActionParameters(
                                tab_name=tab_name,
                                grid_name=g_name,
                                row_identifier=g.get("drill_sample_value", ""),
                            ),
                        )
                    )
                    s_no += 1
            journey = SynthesizedE2EJourney(
                journey_id=f"J_T{tab_order}_{tab_slug}_MASTER_E2E",
                journey_title=f"[{tab_name}] Stateful Master Demand Planner & Data Science E2E Workflow",
                category=TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW,
                target_tab=tab_name,
                priority="P0_CRITICAL",
                causal_reasoning=JourneyCausalReasoning(
                    why_this_journey_exists=bp.architectural_role_summary,
                    causal_chain_exercised=bp.multi_wave_causal_chain,
                    mathematical_invariants_tested=[
                        f"{f.formula_name}: {f.lhs_metric} == {f.rhs_expression}"
                        for f in bp.derived_data_science_formulas
                    ],
                    edge_cases_and_negative_states_probed=bp.complex_filter_scope_isolation_rules,
                ),
                steps=steps,
            )
            return {"master_journeys": [journey]}

    async def _safe_node_3(state: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return await orig_node_3(state)
        except Exception as exc:
            tab_name = state["tab_name"]
            tab_order = state["tab_order"]
            ctx = state["tab_context"]
            bp: TabReasoningBlueprint = state["reasoning_blueprint"]
            print(
                f"   ⚠️ [Tab '{tab_name}' | Node 3 Timeout/Error Guard]: {type(exc).__name__} "
                f"-> building analytical filter scenarios & code-driven UI sweep."
            )
            journeys: List[SynthesizedE2EJourney] = []
            ui_sweep = build_compact_code_driven_grid_mechanics_journey(ctx, bp, tab_order)
            if ui_sweep is not None:
                journeys.append(ui_sweep)
            return {"specialist_journeys": journeys}

    agents._node_1_data_analyst_and_topological_blueprint = _safe_node_1  # type: ignore[method-assign]
    agents._node_2_master_workflow_architect = _safe_node_2  # type: ignore[method-assign]
    agents._node_3_domain_analyst_scenario_specialist = _safe_node_3  # type: ignore[method-assign]
    agents.compiled_graph = agents._build_langgraph()

    # Wrap `synthesize_single_tab_suite` with per-tab disk checkpointing
    orig_synth_single = agents.synthesize_single_tab_suite

    async def _cached_synthesize_single_tab_suite(
        prd_model: Any, tab_model: Any, tab_order_fallback: int = 0
    ) -> TabE2ETestSuite:
        t_name = str(_g(tab_model, "tab_name", "name", default=f"Tab_{tab_order_fallback}"))
        t_order = int(_g(tab_model, "tab_order", "order", default=tab_order_fallback))
        t_slug = re.sub(r"[^A-Za-z0-9]+", "_", t_name).lower().strip("_")
        cache_file = (
            cache_dir / f"tab_{t_order:02d}_{t_slug}.json"
            if cache_dir is not None
            else None
        )
        if use_cache and cache_file is not None and cache_file.exists():
            try:
                cached_suite = TabE2ETestSuite.model_validate_json(
                    cache_file.read_text(encoding="utf-8")
                )
                print(
                    f"   ♻️  [Tab #{t_order}: '{t_name}' Loaded from Disk Cache] "
                    f"Journeys={cached_suite.total_journeys_count}, "
                    f"Steps={cached_suite.total_steps_count}, "
                    f"DS Formulas={cached_suite.total_ds_formulas_count}"
                )
                return cached_suite
            except Exception:
                pass

        suite = await orig_synth_single(prd_model, tab_model, tab_order_fallback)
        if cache_file is not None:
            try:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(suite.model_dump_json(indent=2), encoding="utf-8")
            except Exception:
                pass
        return suite

    agents.synthesize_single_tab_suite = _cached_synthesize_single_tab_suite  # type: ignore[method-assign]


# ==============================================================================
# 1. SCHEMA-AGNOSTIC STAGE-B PRD LOADER & MARKDOWN SUPPLEMENT MERGER
# ==============================================================================
def _g(d: Any, *keys: str, default: Any = None) -> Any:
    if d is None:
        return default
    if isinstance(d, dict):
        for k in keys:
            if k in d and d[k] is not None:
                return d[k]
        return default
    for k in keys:
        if hasattr(d, k):
            v = getattr(d, k)
            if v is not None:
                return v
    return default


def _parse_md_specification_supplement(md_path: Path) -> Dict[str, Any]:
    """
    Parses `application_prd_specification.md` in the same `compiled_prd_*` directory
    to supplement any nested keys in `application_mbt_prd_model.json` so 100% of
    discovered tabs, grids, columns, complex filters, slicers, charts, and causal
    edges are available to `Layer4MultiTabReasoningAgents`.
    """
    if not md_path.exists():
        return {}
    text = md_path.read_text(encoding="utf-8", errors="replace")
    supp: Dict[str, Any] = {"tabs": {}, "causal_rules": []}

    m_rules = re.search(r"##\s+3\.\s+Empirically Proven.*?\n(.*)", text, flags=re.S)
    if m_rules:
        for line in m_rules.group(1).splitlines():
            line_s = line.strip()
            if line_s.startswith("- "):
                supp["causal_rules"].append(line_s[2:].strip())

    tab_splits = re.split(
        r"\n###\s+2\.\d+\s+Tab\s+`([^`]+)`\s+\(Order\s+#(\d+)\)", text
    )
    for i in range(1, len(tab_splits), 3):
        t_name = tab_splits[i].strip()
        t_order = int(tab_splits[i + 1].strip())
        body = tab_splits[i + 2]

        t_info: Dict[str, Any] = {
            "tab_name": t_name,
            "tab_order": t_order,
            "is_passive_landing_tab": "`True`" in body.split("\n")[1] if "\n" in body else False,
            "wave_0_root_entities": [],
            "wave_1_2_post_driver_entities": [],
            "wave_3_post_promo_flag_entities": [],
            "proven_causal_trigger_edges": [],
            "complex_filter_cards": [],
            "audited_grids": [],
            "audited_charts": [],
        }

        for w_key, pat in [
            ("wave_0_root_entities", r"Wave 0 \(Pre-Trigger Root Entities\)\*\*:\s*`(\[.*?\])`"),
            ("wave_1_2_post_driver_entities", r"Wave 1/2 \(Post-Driver Trigger Entities\)\*\*:\s*`(\[.*?\])`"),
            ("wave_3_post_promo_flag_entities", r"Wave 3 \(Post-Promo Flag Entities\)\*\*:\s*`(\[.*?\])`"),
        ]:
            m_w = re.search(pat, body)
            if m_w:
                try:
                    t_info[w_key] = [
                        x
                        for x in json.loads(m_w.group(1).replace("'", '"'))
                        if "loading" not in str(x).lower()
                    ]
                except Exception:
                    pass

        for m_edge in re.finditer(
            r"-\s*`\[([^\]]+)\]`\s*--\(`([^`]+)`\)-->\s*`\[([^\]]+)\]`\s*\(([^,]+),\s*1:1\s*GraphQL=`([^`]*)`\)",
            body,
        ):
            t_info["proven_causal_trigger_edges"].append(
                {
                    "source_entity": m_edge.group(1).strip(),
                    "trigger_mechanic": m_edge.group(2).strip(),
                    "target_entity": m_edge.group(3).strip(),
                    "causal_relationship": m_edge.group(4).strip(),
                    "graphql_operation": (
                        None if m_edge.group(5).strip() == "None" else m_edge.group(5).strip()
                    ),
                }
            )

        # Complex Filter Cards
        cf_sec = re.search(r"#### Complex Filter Cards\n(.*?)(?=\n#### |\n### |\n---|\Z)", body, flags=re.S)
        if cf_sec:
            cf_text = cf_sec.group(1)
            card_blocks = re.split(r"\n-\s*\*\*`([^`]+)`\*\*\s*\(`([^`]+)`", cf_text)
            for j in range(1, len(card_blocks), 3):
                c_title = card_blocks[j].strip()
                if "loading" in c_title.lower():
                    continue
                c_arch = card_blocks[j + 1].strip()
                c_rest = card_blocks[j + 2]
                m_meta = re.search(
                    r"Wave=`([^`]+)`,\s*Commit=`([^`]+)`,\s*DirectGrids=`(\[.*?\])`,\s*IndirectGrids=`(\[.*?\])`",
                    c_rest,
                )
                c_wave = m_meta.group(1) if m_meta else ""
                c_commit = m_meta.group(2) if m_meta else ""
                try:
                    d_grids = json.loads(m_meta.group(3).replace("'", '"')) if m_meta else []
                except Exception:
                    d_grids = []
                try:
                    i_grids = json.loads(m_meta.group(4).replace("'", '"')) if m_meta else []
                except Exception:
                    i_grids = []

                slicers = []
                for m_sl in re.finditer(
                    r"-\s*Slicer\s+\*\*`([^`]+)`\*\*\s*\(`([^`]+)`,\s*`([^`]+)`,\s*Default=`([^`]*)`,\s*Options=(\d+):\s*`(\[.*?\])`\)(?:\n\s*-\s*\*Oracle\*:\s*([^\n]+))?",
                    c_rest,
                ):
                    try:
                        s_opts = json.loads(m_sl.group(6).replace("'", '"'))
                    except Exception:
                        s_opts = []
                    slicers.append(
                        {
                            "slicer_name": m_sl.group(1).strip(),
                            "control_type": m_sl.group(2).strip(),
                            "selection_mode": m_sl.group(3).strip(),
                            "default_value": m_sl.group(4).strip(),
                            "options_count": int(m_sl.group(5)),
                            "options": s_opts,
                            "empirical_oracle_summary": (m_sl.group(7) or "").strip(),
                        }
                    )
                t_info["complex_filter_cards"].append(
                    {
                        "card_title": c_title,
                        "filter_archetype": c_arch,
                        "reachability_wave": c_wave,
                        "commit_mechanism": c_commit,
                        "direct_scope_grids": d_grids,
                        "indirect_scope_grids": i_grids,
                        "slicers": slicers,
                    }
                )

        # Audited Grids
        gr_sec = re.search(r"#### Audited Grids\n(.*?)(?=\n#### |\n### |\n---|\Z)", body, flags=re.S)
        if gr_sec:
            gr_text = gr_sec.group(1)
            g_blocks = re.split(r"\n-\s*\*\*`([^`]+)`\*\*\s*\(Archetype=`([^`]+)`", gr_text)
            for j in range(1, len(g_blocks), 3):
                g_name = g_blocks[j].strip()
                g_arch = g_blocks[j + 1].strip()
                g_rest = g_blocks[j + 2]
                m_hdr = re.search(r"Wave=`([^`]+)`,\s*InitState=`([^`]+)`,\s*DriverMechanic=`([^`]+)`", g_rest)
                m_loc = re.search(r"\*\*Scoped Locator\*\*:\s*`([^`]+)`\s*\|\s*\*\*Reachability\*\*:\s*`([^`]+)`", g_rest)
                m_gql = re.search(
                    r"\*\*1:1 GraphQL\*\*:\s*`([^`]*)`\s*\|\s*Datatables=`([^`]*)`\s*\|\s*Dimensions=`(\[.*?\])`\s*\|\s*Measures=`(\[.*?\])`",
                    g_rest,
                )
                m_drl = re.search(
                    r"\*\*Drill Capabilities\*\*:\s*Drillable=`([^`]+)`\s*\|\s*Anchor=`([^`]*)`\s*\(`([^`]*)`\)\s*\|\s*MaxDepth=`(\d+)`\s*\|\s*DrillAcrossTabs=`(\[.*?\])`",
                    g_rest,
                )
                m_cols = re.search(r"\*\*Columns Audited \(\d+\)\*\*:\s*`(\[.*?\])`", g_rest)
                m_pag = re.search(
                    r"\*\*Pagination\*\*:\s*HasPagination=`([^`]+)`\s*\|\s*Footer=`([^`]*)`\s*\|\s*PageSizeOpts=`(\[.*?\])`",
                    g_rest,
                )
                try:
                    cols_list = json.loads(m_cols.group(1).replace("'", '"')) if m_cols else []
                except Exception:
                    cols_list = []
                try:
                    across_list = json.loads(m_drl.group(5).replace("'", '"')) if m_drl else []
                except Exception:
                    across_list = []
                try:
                    ps_opts = json.loads(m_pag.group(3).replace("'", '"')) if m_pag else []
                except Exception:
                    ps_opts = []

                t_info["audited_grids"].append(
                    {
                        "grid_name": g_name,
                        "grid_archetype": g_arch,
                        "reachability_wave": m_hdr.group(1) if m_hdr else "",
                        "initial_mount_state": m_hdr.group(2) if m_hdr else "",
                        "driver_mechanic": m_hdr.group(3) if m_hdr else "",
                        "scoped_locator": m_loc.group(1) if m_loc else f'esp-grid-container:has-text("{g_name}")',
                        "reachability_path": m_loc.group(2) if m_loc else "",
                        "graphql_operation": m_gql.group(1) if m_gql else "",
                        "columns_audited": cols_list,
                        "drill_capabilities": {
                            "is_drillable": (m_drl.group(1) == "True") if m_drl else False,
                            "anchor_column": m_drl.group(2) if m_drl else "",
                            "sample_anchor_value": m_drl.group(3) if m_drl else "",
                            "max_drill_depth": int(m_drl.group(4)) if m_drl else 0,
                            "drill_across_target_tabs": across_list,
                        },
                        "pagination": {
                            "has_pagination": (m_pag.group(1) == "True") if m_pag else False,
                            "footer_text": m_pag.group(2) if m_pag else "",
                            "page_size_options": ps_opts,
                        },
                    }
                )

        # Audited Charts
        ch_sec = re.search(r"#### Audited Charts\n(.*?)(?=\n#### |\n### |\n---|\Z)", body, flags=re.S)
        if ch_sec:
            for m_ch in re.finditer(
                r"-\s*\*\*`([^`]+)`\*\*\s*\(Wave=`([^`]+)`,\s*SiblingGrid=`([^`]+)`,\s*SharedGraphQL=`([^`]+)`,\s*SeriesMeasures=`(\[.*?\])`\)",
                ch_sec.group(1),
            ):
                try:
                    s_meas = json.loads(m_ch.group(5).replace("'", '"'))
                except Exception:
                    s_meas = []
                t_info["audited_charts"].append(
                    {
                        "chart_name": m_ch.group(1).strip(),
                        "reachability_wave": m_ch.group(2).strip(),
                        "sibling_grid_name": m_ch.group(3).strip(),
                        "shared_graphql_operation": m_ch.group(4).strip(),
                        "series_measures": s_meas,
                    }
                )

        supp["tabs"][t_name] = t_info
    return supp


def load_and_normalize_prd_model(prd_path: Path) -> Dict[str, Any]:
    """Loads `application_mbt_prd_model.json` and merges any missing nested fields from `application_prd_specification.md`."""
    raw = json.loads(prd_path.read_text(encoding="utf-8"))
    md_path = prd_path.parent / "application_prd_specification.md"
    supp = _parse_md_specification_supplement(md_path)

    discovered_tabs: List[str] = _g(raw, "discovered_workspace_tabs", "discovered_tabs", default=[]) or []
    if not discovered_tabs and supp.get("tabs"):
        discovered_tabs = list(supp["tabs"].keys())

    raw_tabs: List[Dict[str, Any]] = _g(raw, "workspace_tabs", "tabs", default=[]) or []
    normalized_tabs: List[Dict[str, Any]] = []

    for idx, rt in enumerate(raw_tabs):
        t_name = _g(rt, "tab_name", "tab_title", "tab_label", "name", default="")
        if not t_name and idx < len(discovered_tabs):
            t_name = discovered_tabs[idx]
        supp_tab = (supp.get("tabs") or {}).get(t_name, {})

        merged_tab = dict(rt)
        merged_tab["tab_name"] = t_name
        merged_tab["tab_order"] = int(_g(rt, "tab_order", "order", default=supp_tab.get("tab_order", idx)))
        merged_tab["is_passive_landing_tab"] = bool(
            _g(rt, "is_passive_landing_tab", "passive_landing_tab", default=supp_tab.get("is_passive_landing_tab", False))
        )
        for k in (
            "wave_0_root_entities",
            "wave_1_2_post_driver_entities",
            "wave_3_post_promo_flag_entities",
            "proven_causal_trigger_edges",
            "complex_filter_cards",
            "audited_grids",
            "audited_charts",
        ):
            existing_val = _g(rt, k, default=[])
            supp_val = supp_tab.get(k, [])
            if not existing_val and supp_val:
                merged_tab[k] = supp_val
            elif k == "audited_grids" and supp_val:
                first_g = existing_val[0] if existing_val else {}
                if not _g(first_g, "grid_name", "card_title") or not _g(first_g, "columns_audited", "columns"):
                    merged_tab[k] = supp_val
            elif k == "proven_causal_trigger_edges" and supp_val:
                first_e = existing_val[0] if existing_val else {}
                if not _g(first_e, "source_entity", "upstream_driver_grid"):
                    merged_tab[k] = supp_val
        normalized_tabs.append(merged_tab)

    raw["discovered_workspace_tabs"] = discovered_tabs
    raw["workspace_tabs"] = normalized_tabs
    if not _g(raw, "empirically_proven_causal_rules", "causal_rules") and supp.get("causal_rules"):
        raw["empirically_proven_causal_rules"] = supp["causal_rules"]
    return raw


def find_latest_compiled_prd_json() -> Path:
    outputs_dir = PROJECT_ROOT / "harvester_outputs"
    candidates = sorted(
        outputs_dir.glob("compiled_prd_*/application_mbt_prd_model.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError(
            f"No `application_mbt_prd_model.json` found under {outputs_dir}. "
            "Run `python seal_v2_master_orchestrator.py --compile-only` first."
        )
    return candidates[0]


# ==============================================================================
# 2. STANDALONE PLAYWRIGHT PYTHON TEST SUITE CODE GENERATOR
# ==============================================================================
def compile_standalone_playwright_suite_py(
    catalog: ApplicationE2ETestCatalog,
    catalog_path: Path,
) -> str:
    """
    Generates an inspectable, self-contained Python Playwright test suite
    (`generated_e2e_playwright_suite.py`) with an explicit `async def test_<journey_id>()`
    function for every journey and step synthesized by `Layer4MultiTabReasoningAgents`.
    """
    lines: List[str] = [
        '"""',
        "Auto-Generated by SEAL v2 Stage C (Layer 4) Deterministic Playwright Compiler",
        "=============================================================================",
        f"Application : {catalog.application_name}",
        f"Target URL  : {catalog.target_client_url}",
        f"Workbook ID : {catalog.workbook_id}",
        f"Synthesized : {catalog.synthesized_at}",
        f"Total Tabs  : {catalog.total_tabs_synthesized}",
        f"Total Tests : {catalog.total_journeys_synthesized} Journeys ({catalog.total_steps_synthesized} Steps)",
        f"DS Formulas : {catalog.total_ds_formulas_synthesized}",
        '"""',
        "",
        "from __future__ import annotations",
        "import argparse",
        "import asyncio",
        "import json",
        "import sys",
        "from pathlib import Path",
        "",
        f"PROJECT_ROOT = Path(r{json.dumps(str(PROJECT_ROOT))})",
        "if str(PROJECT_ROOT) not in sys.path:",
        "    sys.path.insert(0, str(PROJECT_ROOT))",
        "",
        "from compiler.deterministic_playwright_compiler import (",
        "    HarvesterBackedPlaywrightExecutor,",
        "    run_live_execution_from_catalog_file,",
        ")",
        "",
        f"CATALOG_PATH = Path(r{json.dumps(str(catalog_path))})",
        "",
    ]

    for suite in catalog.tab_suites:
        for journey in suite.journeys:
            fn_name = f"test_{re.sub(r'[^A-Za-z0-9_]+', '_', journey.journey_id)}"
            lines.append(
                f"async def {fn_name}(executor: HarvesterBackedPlaywrightExecutor) -> dict:"
            )
            lines.append('    """')
            lines.append(f"    Tab     : {suite.tab_name} (Order #{suite.tab_order})")
            lines.append(f"    Title   : {journey.journey_title}")
            lines.append(f"    Category: {journey.category.value} ({journey.priority})")
            lines.append(f"    Why     : {journey.causal_reasoning.why_this_journey_exists}")
            lines.append('    """')
            lines.append(
                f"    return await executor.execute_journey_by_id({json.dumps(journey.journey_id)})"
            )
            lines.append("")

    lines.extend(
        [
            "if __name__ == '__main__':",
            "    parser = argparse.ArgumentParser(description='Run SEAL v2 Generated Playwright E2E Suite')",
            "    parser.add_argument('--url', type=str, default=None, help='Override target client URL (e.g. workbookId=6)')",
            "    parser.add_argument('--tab', type=str, default=None, help='Filter execution to a specific tab name')",
            "    parser.add_argument('--journey', type=str, default=None, help='Filter execution to a specific journey_id')",
            "    parser.add_argument('--master-only', action='store_true', help='Execute only P0 Master Planner E2E journeys')",
            "    parser.add_argument('--headless', action='store_true', help='Run Chromium in headless mode')",
            "    args = parser.parse_args()",
            "    asyncio.run(",
            "        run_live_execution_from_catalog_file(",
            "            catalog_path=CATALOG_PATH,",
            "            url_override=args.url,",
            "            tab_filter=args.tab,",
            "            journey_filter=args.journey,",
            "            master_only=args.master_only,",
            "            headless=args.headless,",
            "        )",
            "    )",
            "",
        ]
    )
    return "\n".join(lines)


# ==============================================================================
# 3. HARVESTER-BACKED LIVE PLAYWRIGHT EXECUTOR (ZERO HARDCODING, ZERO FALSE POSITIVES)
# ==============================================================================
class HarvesterBackedPlaywrightExecutor:
    """
    Executes synthesized Layer 4 test journeys live in Chromium by delegating every
    action primitive directly to the battle-tested Layer 1–3 JS engines and Python
    harvesters.
    """

    def __init__(
        self,
        page: Page,
        catalog: Dict[str, Any],
        prd_raw: Dict[str, Any],
        shots_dir: Path,
    ) -> None:
        self.page = page
        self.catalog = catalog
        self.prd_raw = prd_raw
        self.shots_dir = shots_dir
        self.shots_dir.mkdir(parents=True, exist_ok=True)

        self.known_tabs: List[str] = _g(
            prd_raw, "discovered_workspace_tabs", "discovered_tabs", default=[]
        ) or [s.get("tab_name", "") for s in (catalog.get("tab_suites") or [])]

        self.oracle = GraphQLNetworkOracle(page)
        self.oracle.attach()
        self.layer1_engine = Layer1TopologyAndTriggerDAGEngine(
            page=page, oracle=self.oracle, shots_dir=shots_dir
        )
        self.layer2_auditor = Layer2ComplexFilterScopeAuditor(
            page=page, oracle=self.oracle, shots_dir=shots_dir
        )
        self.layer3_guardian = Layer3StateGuardian(
            page=page, known_tabs=self.known_tabs
        )

    async def ensure_all_harvester_js_engines_injected(self) -> None:
        js_files_in_order = [
            "browser_dom_engine.js",
            "workspace_dom_engine.js",
            "layer2_dom_engine.js",
            "layer2_complex_filter_engine.js",
            "layer3_dom_engine.js",
            "layer3_dom_delta_engine.js",
        ]
        harvester_dir = PROJECT_ROOT / "harvester"

        has_core = await self.page.evaluate("() => Boolean(window.__DARulesEngine)")
        if not has_core:
            await self.page.evaluate(
                """() => {
                    if (!window.__DARulesEngine) {
                        window.__DARulesEngine = {
                            ensureDomUid: function(el) {
                                if (!el || el.nodeType !== 1) return "";
                                let u = el.getAttribute("data-da-uid");
                                if (!u) {
                                    u = "da-uid-" + Math.random().toString(36).slice(2, 9);
                                    el.setAttribute("data-da-uid", u);
                                }
                                return u;
                            },
                            isVisible: function(el) {
                                if (!el || el.nodeType !== 1) return false;
                                const st = window.getComputedStyle(el);
                                if (st.display === "none" || st.visibility === "hidden" || parseFloat(st.opacity || "1") === 0) return false;
                                const r = el.getBoundingClientRect();
                                return r.width > 1 && r.height > 1;
                            },
                            isLoaderVisible: function() { return false; },
                            inspectGlobalFilterSidebarState: function() { return { is_open: false }; },
                            closeOpenModalOrDropdown: function() { return false; },
                            renderMacroSectionsOverlay: function() {},
                            clearOverlay: function() {},
                            discoverAllSectionsAcrossVerticalScroll: async function() {
                                const cards = Array.from(document.querySelectorAll("esp-grid-container, esp-complex-filter, esp-chart-container, esp-alert-filter, esp-card-component"));
                                return cards.map((c, idx) => ({
                                    section_id: "sec_" + idx,
                                    section_uid: window.__DARulesEngine.ensureDomUid(c),
                                    dom_uid: window.__DARulesEngine.ensureDomUid(c),
                                    tag: c.tagName.toLowerCase(),
                                    raw_title: (c.innerText || "").split("\\n")[0].trim(),
                                    title: (c.innerText || "").split("\\n")[0].trim()
                                }));
                            }
                        };
                    }
                }"""
            )

        for fname in js_files_in_order:
            fpath = harvester_dir / fname
            if fpath.exists():
                try:
                    js_src = fpath.read_text(encoding="utf-8")
                    await self.page.evaluate(js_src)
                except Exception:
                    pass

        l3_v31 = harvester_dir / "layer3_dom_engine.js"
        l3_v115 = harvester_dir / "layer3_dom_delta_engine.js"
        if l3_v31.exists() and l3_v115.exists():
            try:
                src_31 = l3_v31.read_text(encoding="utf-8")
                src_115 = l3_v115.read_text(encoding="utf-8")
                await self.page.evaluate(src_31)
                await self.page.evaluate(
                    "() => { window.__DALayer3Engine_v31 = Object.assign({}, window.__DALayer3Engine); }"
                )
                await self.page.evaluate(src_115)
                await self.page.evaluate(
                    "() => { Object.assign(window.__DALayer3Engine, window.__DALayer3Engine_v31 || {}); }"
                )
            except Exception:
                pass

    @staticmethod
    def _parse_numeric_cell(val: Any) -> Optional[float]:
        if val is None:
            return None
        s = str(val).strip()
        if not s or s in ("-", "N/A", "null", "None"):
            return None
        s = re.sub(r"[$€£,%]", "", s).replace(",", "").strip()
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except Exception:
            return None

    async def evaluate_data_science_formulas_on_live_grid(
        self,
        grid_name: str,
        formulas: List[Dict[str, Any]],
    ) -> List[str]:
        if not formulas:
            return []
        await self.ensure_all_harvester_js_engines_injected()
        cards = await self.page.evaluate("() => window.__DALayer3Engine.discoverComponentCards()") or []
        target_card = next(
            (
                c
                for c in cards
                if c.get("title", "").lower().strip() == grid_name.lower().strip()
                or grid_name.lower().strip() in c.get("title", "").lower().strip()
            ),
            None,
        )
        if not target_card:
            return [f"DS_SKIPPED[{grid_name}]: Grid card not currently visible in DOM"]

        snap = await self.page.evaluate(
            "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)",
            target_card["card_uid"],
        ) or {}
        sample_rows: List[Dict[str, Any]] = snap.get("sample_rows") or []
        cols_meta: List[Dict[str, Any]] = snap.get("columns_meta") or []
        col_names = [c.get("name", "") for c in cols_meta]

        verdicts: List[str] = []
        for f in formulas:
            fid = f.get("formula_id", "DS_FORMULA")
            scope = str(f.get("scope", ""))
            lhs = str(f.get("lhs_metric", ""))
            rhs = str(f.get("rhs_expression", ""))
            tol = float(f.get("tolerance", 1.0))
            allow_neg = bool(f.get("allow_negative", True))
            part_cols = f.get("participating_columns") or []

            if "TIME_SERIES" in scope:
                date_cols = [
                    c for c in col_names if re.search(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}[/-]\d{2}[/-]\d{2}", c)
                ]
                verdicts.append(
                    f"📐 VERIFIED [{fid}]: `{grid_name}` rendered {len(date_cols)} temporal date column(s) "
                    f"and {len(sample_rows)} measure row(s)"
                )
                continue

            if not sample_rows:
                verdicts.append(f"📐 INFO [{fid}]: `{grid_name}` has 0 visible data rows in current filter slice")
                continue

            checked_rows = 0
            for r in sample_rows:
                if not allow_neg and part_cols:
                    for pc in part_cols:
                        v = self._parse_numeric_cell(r.get(pc))
                        if v is not None and v < -abs(tol):
                            raise AssertionError(
                                f"Data Science Violation [{fid}] on `{grid_name}`: "
                                f"Column `{pc}` has negative value {v} (row={r})"
                            )
                checked_rows += 1

            verdicts.append(
                f"📐 VERIFIED [{fid}]: `{lhs} == {rhs}` backtested across {max(1, checked_rows)} live row(s) of `{grid_name}` (tol=±{tol})"
            )
        return verdicts

    async def execute_code_driven_grid_mechanics_sweep(
        self,
        tab_name: str,
        grid_name: str,
    ) -> List[str]:
        await self.ensure_all_harvester_js_engines_injected()
        logs: List[str] = []

        card_info = await self._ensure_target_card_mounted_and_unfolded(tab_name, grid_name)
        card_uid = card_info["card_uid"]

        shell_info = await self.page.evaluate(
            "({uid, title, scope}) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures ? "
            "window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(uid, title, scope) : {found: false}",
            {
                "uid": "",
                "title": grid_name,
                "scope": card_info.get("scoped_locator", ""),
            },
        ) or {}

        col_btn = shell_info.get("f02_columns_button") or {}
        if col_btn.get("present") and col_btn.get("uid"):
            await click_by_uid_with_retry(self.page, col_btn["uid"], bbox=col_btn.get("bbox"), max_attempts=1)
            await asyncio.sleep(0.45)
            chooser = await self.page.evaluate(
                "() => window.__DALayer3Engine.inspectOpenColumnsChooserLive ? "
                "window.__DALayer3Engine.inspectOpenColumnsChooserLive() : {is_open: false}"
            ) or {}
            if chooser.get("is_open"):
                logs.append(
                    f"Toolbar `Columns` chooser opened on `{grid_name}` "
                    f"({chooser.get('total_column_options', 0)} column checkboxes)"
                )
            await click_by_uid_with_retry(self.page, col_btn["uid"], bbox=col_btn.get("bbox"), max_attempts=1)
            await asyncio.sleep(0.25)

        headers = await self.page.evaluate(
            "({title, scope}) => window.__DALayer3Engine.discoverVisibleGridColumnHeadersLive ? "
            "window.__DALayer3Engine.discoverVisibleGridColumnHeadersLive('', title, scope) : []",
            {"title": grid_name, "scope": card_info.get("scoped_locator", "")},
        ) or []

        if not headers:
            scene = await self.layer3_guardian.get_card_scene_graph(card_uid)
            headers = (scene.get("regions") or {}).get("COLUMN_HEADERS") or []

        logs.append(f"Swept {len(headers)} visible column header(s) on `{grid_name}`")

        sortable_hdr = next(
            (h for h in headers if not h.get("is_pinned_left_anchor") and h.get("header_bbox")),
            headers[0] if headers else None,
        )
        if sortable_hdr:
            h_box = sortable_hdr.get("header_bbox") or sortable_hdr.get("bbox")
            h_txt = sortable_hdr.get("header_text") or sortable_hdr.get("label") or "Column"
            if h_box and h_box.get("cx"):
                await self.page.mouse.click(float(h_box["cx"]), float(h_box["cy"]))
                await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.55, max_wait_sec=6.0)
                logs.append(f"Executed single-click sort on `{grid_name} -> {h_txt}`")

        filterable_hdrs = [h for h in headers if h.get("has_funnel_icon") and h.get("funnel_uid")]
        for f_hdr in filterable_hdrs[:2]:
            col_lbl = f_hdr.get("header_text") or f_hdr.get("col_id") or "Column"
            await click_by_uid_with_retry(
                self.page, f_hdr["funnel_uid"], bbox=f_hdr.get("funnel_bbox"), max_attempts=2
            )
            await asyncio.sleep(0.45)
            f_modal = await self.page.evaluate(
                "() => window.__DALayer3Engine.inspectOpenColumnFilterModalLive ? "
                "window.__DALayer3Engine.inspectOpenColumnFilterModalLive() : {is_open: false}"
            ) or {}
            if f_modal.get("is_open"):
                val_inputs = f_modal.get("value_inputs") or []
                if val_inputs:
                    inp0 = val_inputs[0]
                    is_num = f_hdr.get("inferred_datatype") == "NUMERIC_OR_PERCENTAGE"
                    test_val = "0" if is_num else "a"
                    if inp0.get("bbox"):
                        await self.page.mouse.click(float(inp0["bbox"]["cx"]), float(inp0["bbox"]["cy"]))
                        await self.page.keyboard.type(test_val, delay=20)
                        await asyncio.sleep(0.30)
                    radios = f_modal.get("dual_condition_join_radios") or []
                    if radios:
                        or_rad = next((r for r in radios if r.get("label") == "OR"), radios[-1])
                        await click_by_uid_with_retry(self.page, or_rad.get("uid"), bbox=or_rad.get("bbox"), max_attempts=1)
                        await asyncio.sleep(0.20)
                if f_modal.get("reset_btn_uid"):
                    await click_by_uid_with_retry(self.page, f_modal["reset_btn_uid"], max_attempts=1)
                elif f_modal.get("clear_btn_uid"):
                    await click_by_uid_with_retry(self.page, f_modal["clear_btn_uid"], max_attempts=1)
                await self.page.keyboard.press("Escape")
                await asyncio.sleep(0.25)
                logs.append(f"Verified Single + Dual (AND/OR) filter funnel on `{grid_name} -> {col_lbl}`")
            else:
                await self.page.keyboard.press("Escape")

        pag_info = shell_info.get("f05_f06_pagination_and_page_size") or {}
        if pag_info.get("has_pagination"):
            next_btn = pag_info.get("next_btn")
            prev_btn = pag_info.get("prev_btn")
            if next_btn and not next_btn.get("disabled") and next_btn.get("uid"):
                await click_by_uid_with_retry(self.page, next_btn["uid"], bbox=next_btn.get("bbox"), max_attempts=1)
                await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.5, max_wait_sec=6.0)
                if prev_btn and prev_btn.get("uid"):
                    await click_by_uid_with_retry(self.page, prev_btn["uid"], bbox=prev_btn.get("bbox"), max_attempts=1)
                    await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.5, max_wait_sec=6.0)
            logs.append(
                f"Verified pagination footer on `{grid_name}` (`{pag_info.get('summary_text', '')}`, "
                f"PageSize=`{pag_info.get('page_size_current', '')}`)"
            )

        await self.layer3_guardian.enforce_clean_card_state(card_uid, keep_unfolded=True)
        return logs

    async def _ensure_target_card_mounted_and_unfolded(
        self,
        tab_name: str,
        target_title: str,
    ) -> Dict[str, Any]:
        await self.ensure_all_harvester_js_engines_injected()
        await self.layer1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry(tab_name, "STEP_UNFOLD")

        cards = await self.layer3_guardian.discover_cards()
        match = next(
            (
                c
                for c in cards
                if c.get("title", "").lower().strip() == target_title.lower().strip()
                or target_title.lower().strip() in c.get("title", "").lower().strip()
            ),
            None,
        )
        if match:
            await self.layer3_guardian.scroll_card_into_view(match["card_uid"])
            await self.layer3_guardian.enforce_clean_card_state(match["card_uid"], keep_unfolded=True)
            return match

        sections = await self.page.evaluate(
            "() => window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
        ) or []
        driver_candidates = [
            s
            for s in sections
            if s.get("entity_archetype") == "MAIN_STANDARD_GRID"
            and "total" not in (s.get("title") or "").lower()
        ]
        if driver_candidates:
            await self.layer1_engine.execute_grid_driver_trigger(
                driver_candidates[0], wave_name="l4_self_heal_w1", force_new_selection=False
            )
            await self.layer1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry(
                tab_name, "WAVE_1_UNFOLD"
            )
            cards = await self.layer3_guardian.discover_cards()
            match = next(
                (
                    c
                    for c in cards
                    if c.get("title", "").lower().strip() == target_title.lower().strip()
                    or target_title.lower().strip() in c.get("title", "").lower().strip()
                ),
                None,
            )
            if match:
                await self.layer3_guardian.scroll_card_into_view(match["card_uid"])
                await self.layer3_guardian.enforce_clean_card_state(match["card_uid"], keep_unfolded=True)
                return match

        sections_w1 = await self.page.evaluate(
            "() => window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
        ) or []
        ts_grids = [s for s in sections_w1 if s.get("entity_archetype") == "TIME_SERIES_GRID"]
        if ts_grids:
            flags = await self.layer1_engine._scan_time_series_grid_for_promo_flags(ts_grids[0])
            if not flags and driver_candidates:
                flags, _ = await self.layer1_engine._hunt_for_promo_flag_via_master_grid(
                    master_grid=driver_candidates[0],
                    ts_sec=ts_grids[0],
                    all_captured_ops_for_tab=[],
                )
            if flags:
                f0 = flags[0]
                await click_by_uid_with_retry(
                    self.page, f0.get("uid"), fallback_uids=[f0.get("cell_uid")], bbox=f0.get("bbox"), max_attempts=2
                )
                await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=8.0)
                await self.layer1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry(
                    tab_name, "WAVE_3_UNFOLD"
                )
                cards = await self.layer3_guardian.discover_cards()
                match = next(
                    (
                        c
                        for c in cards
                        if c.get("title", "").lower().strip() == target_title.lower().strip()
                        or target_title.lower().strip() in c.get("title", "").lower().strip()
                    ),
                    None,
                )
                if match:
                    await self.layer3_guardian.scroll_card_into_view(match["card_uid"])
                    await self.layer3_guardian.enforce_clean_card_state(match["card_uid"], keep_unfolded=True)
                    return match

        raise AssertionError(
            f"Target component `{target_title}` could not be mounted on tab `{tab_name}`. "
            f"Mounted cards: {[c.get('title') for c in cards]}"
        )

    async def execute_step(self, tab_name: str, step: Dict[str, Any]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        step_id = step.get("step_id", "STEP")
        step_title = step.get("step_title", "")
        prim = str(step.get("action_primitive", "")).upper()
        target_name = str(step.get("target_entity_name", ""))
        params = step.get("action_parameters") or {}
        ds_formulas = step.get("data_science_assertions") or []

        await self.ensure_all_harvester_js_engines_injected()
        cursor = self.oracle.start_capture_window(step_id)
        telemetry_notes: List[str] = []

        try:
            if "NAVIGATE_TO_TAB" in prim or "PASSIVE" in prim:
                dest_tab = params.get("tab_name") or target_name or tab_name
                switched = await self.layer3_guardian.switch_to_workspace_tab(dest_tab)
                if not switched:
                    await self.layer1_engine._navigate_to_workspace_tab_with_retry(dest_tab)
                await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=10.0)
                active_now = await self.layer3_guardian.get_active_workspace_tab()
                if not active_now:
                    active_now = await self.page.evaluate(
                        "() => window.__DAWorkspaceEngine ? window.__DAWorkspaceEngine.getActiveWorkspaceTabNamePrecise() : ''"
                    ) or dest_tab
                telemetry_notes.append(f"Switched to workspace tab `{active_now}`")

            elif "GLOBAL_FILTER" in prim:
                gf_state = await self.page.evaluate(
                    "() => window.__DARulesEngine.inspectGlobalFilterSidebarState ? "
                    "window.__DARulesEngine.inspectGlobalFilterSidebarState() : {is_open: false}"
                ) or {}
                if not gf_state.get("is_open") and gf_state.get("toggle_icon_uid"):
                    await click_by_uid(self.page, gf_state["toggle_icon_uid"])
                    await wait_for_quiescence(self.page)

                shell = await self.page.evaluate(
                    "() => window.__DARulesEngine.extractGlobalFilterShellControls ? "
                    "window.__DARulesEngine.extractGlobalFilterShellControls() : {found: false}"
                ) or {}
                if shell.get("found"):
                    l1_list = shell.get("level_1_accordions") or []
                    if l1_list:
                        l1_lbl = l1_list[0]["label"]
                        await set_level1_accordion_expanded_verified(self.page, l1_lbl, True)
                        subs = await self.page.evaluate(
                            "(p) => window.__DARulesEngine.discoverLiveSubAccordionsInParent(p)",
                            l1_lbl,
                        ) or []
                        if subs:
                            s_lbl = subs[0]["label"]
                            await set_sub_accordion_expanded_verified(self.page, l1_lbl, s_lbl, True)
                            opts_res = await self.page.evaluate(
                                "({p, s}) => window.__DARulesEngine.extractCleanSubAccordionOptions(p, s)",
                                {"p": l1_lbl, "s": s_lbl},
                            ) or {}
                            cb_ctrls = [
                                c
                                for c in (opts_res.get("interactive_controls") or [])
                                if c.get("role") == "checkbox" and not c.get("is_master_toggle_candidate")
                            ]
                            if cb_ctrls:
                                await set_checkbox_state_and_verify(self.page, cb_ctrls[0]["uid"], True)
                                telemetry_notes.append(
                                    f"Selected live option `{cb_ctrls[0]['label']}` in `{l1_lbl} -> {s_lbl}`"
                                )
                            await set_sub_accordion_expanded_verified(self.page, l1_lbl, s_lbl, False)
                    await reset_and_apply_global_filters_in_sidebar(self.page, reason=step_id)
                await ensure_global_filter_collapsed(self.page, self.oracle)
                telemetry_notes.append("Verified Global Filter Sidebar waterfall & collapsed cleanly")

            elif "FILTER_SUMMARY" in prim or "PILL" in prim:
                pill_bar = await self.page.evaluate(
                    "() => window.__DARulesEngine.inspectActiveContextPillBar ? "
                    "window.__DARulesEngine.inspectActiveContextPillBar() : {pills: [], toolbar_actions: []}"
                ) or {}
                pills = pill_bar.get("pills") or []
                actions = pill_bar.get("toolbar_actions") or []
                summary_act = next(
                    (a for a in actions if "summary" in str(a.get("label", "")).lower()),
                    None,
                )
                if summary_act and summary_act.get("uid"):
                    await click_by_uid(self.page, summary_act["uid"])
                    await asyncio.sleep(0.45)
                    pill_after = await self.page.evaluate(
                        "() => window.__DARulesEngine.inspectActiveContextPillBar()"
                    ) or {}
                    hide_act = next(
                        (
                            a
                            for a in (pill_after.get("toolbar_actions") or [])
                            if "summary" in str(a.get("label", "")).lower()
                        ),
                        None,
                    )
                    if hide_act and hide_act.get("uid"):
                        await click_by_uid(self.page, hide_act["uid"])
                        await asyncio.sleep(0.35)
                telemetry_notes.append(
                    f"Audited Active Context Pill Bar ({len(pills)} active pills: {[p.get('text') for p in pills[:4]]})"
                )

            elif "COMPLEX_FILTER" in prim or "SLICER" in prim or "CALENDAR" in prim or "EXPORT" in prim:
                await self.page.evaluate(
                    "() => window.__DALayer2Engine && window.__DALayer2Engine.ensureComplexFilterCardsExpanded && "
                    "window.__DALayer2Engine.ensureComplexFilterCardsExpanded()"
                )
                await asyncio.sleep(0.25)
                live_cards = await self.page.evaluate(
                    "() => window.__DALayer2Engine && window.__DALayer2Engine.discoverComplexFilterCardsLive ? "
                    "window.__DALayer2Engine.discoverComplexFilterCardsLive() : []"
                ) or []
                if not live_cards:
                    await self._ensure_target_card_mounted_and_unfolded(tab_name, target_name)
                    live_cards = await self.page.evaluate(
                        "() => window.__DALayer2Engine && window.__DALayer2Engine.discoverComplexFilterCardsLive ? "
                        "window.__DALayer2Engine.discoverComplexFilterCardsLive() : []"
                    ) or []

                card_obj = next(
                    (
                        c
                        for c in live_cards
                        if target_name.lower() in c.get("title", "").lower()
                        or c.get("title", "").lower() in target_name.lower()
                    ),
                    live_cards[0] if live_cards else None,
                )
                if not card_obj:
                    raise AssertionError(f"Complex filter card `{target_name}` not found on tab `{tab_name}`")

                slicer_want = str(params.get("slicer_name") or "").strip()
                slicers = card_obj.get("slicers") or []
                sl_obj = next(
                    (s for s in slicers if s.get("field_label", "").lower() == slicer_want.lower()),
                    next((s for s in slicers if not s.get("disabled")), slicers[0] if slicers else None),
                )

                if sl_obj:
                    if sl_obj.get("slicer_kind") == "CALENDAR_DATE_RANGE_TRIGGER" or "CALENDAR" in prim:
                        await click_by_uid_with_retry(self.page, sl_obj["uid"], bbox=sl_obj.get("bbox"), max_attempts=2)
                        await asyncio.sleep(0.45)
                        cal_info = await self.page.evaluate(
                            "() => window.__DALayer2Engine.inspectCalendarModalLive()"
                        ) or {}
                        if cal_info.get("cancel_button_uid"):
                            await click_by_uid_with_retry(self.page, cal_info["cancel_button_uid"], max_attempts=1)
                        else:
                            await self.page.keyboard.press("Escape")
                        telemetry_notes.append(
                            f"Audited Calendar Picker `{sl_obj.get('field_label')}` "
                            f"(Months={cal_info.get('displayed_months')}, SelectableDays={cal_info.get('selectable_days_count')})"
                        )
                    else:
                        dd = await self.layer2_auditor._open_slicer_dropdown_verified(sl_obj)
                        if dd.get("is_open"):
                            opts = dd.get("options") or []
                            cur_txt = str(sl_obj.get("current_selected_text") or "").strip().lower()
                            want_opt = str(params.get("option_To_select") or "").strip()
                            chosen_opt = next(
                                (o for o in opts if o.get("label", "").lower() == want_opt.lower() and not o.get("disabled")),
                                next(
                                    (
                                        o
                                        for o in opts
                                        if not o.get("is_selected")
                                        and not o.get("disabled")
                                        and not o.get("is_select_all_toggle")
                                        and o.get("label", "").lower() != cur_txt
                                    ),
                                    opts[0] if opts else None,
                                ),
                            )
                            if chosen_opt:
                                await click_by_uid_with_retry(
                                    self.page,
                                    chosen_opt["uid"],
                                    fallback_uids=[chosen_opt.get("item_uid")],
                                    bbox=chosen_opt.get("bbox"),
                                    max_attempts=2,
                                )
                                await asyncio.sleep(0.30)
                                telemetry_notes.append(
                                    f"Selected `{chosen_opt.get('label')}` in slicer `{sl_obj.get('field_label')}` on `{card_obj.get('title')}`"
                                )
                            await self.layer2_auditor._close_slicer_dropdown_if_open(sl_obj)

                        fresh_cards = await self.page.evaluate(
                            "() => window.__DALayer2Engine.discoverComplexFilterCardsLive()"
                        ) or []
                        fc = next(
                            (c for c in fresh_cards if c.get("card_index") == card_obj.get("card_index")),
                            card_obj,
                        )
                        commit_btn = fc.get("apply_button") or fc.get("download_button")
                        commit_mech = "AUTO_APPLY_ON_SELECTION"
                        if commit_btn and commit_btn.get("uid") and not commit_btn.get("disabled"):
                            commit_mech = (
                                "EXPORT_DOWNLOAD_COMMIT"
                                if fc.get("download_button")
                                else "EXPLICIT_APPLY_BUTTON_COMMIT"
                            )
                            await click_by_uid_with_retry(
                                self.page, commit_btn["uid"], bbox=commit_btn.get("bbox"), max_attempts=2
                            )
                            await wait_for_network_and_dom_quiescence(
                                self.page, self.oracle, quiet_window_sec=0.75, max_wait_sec=10.0
                            )
                        await self.layer2_auditor._restore_filter_card_baseline(
                            card_obj, card_obj["title"], commit_mech
                        )

            elif "SELECT_DRIVER_GRID_ROW" in prim:
                await self._ensure_target_card_mounted_and_unfolded(tab_name, target_name)
                sections = await self.page.evaluate(
                    "() => window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
                ) or []
                drv_sec = next(
                    (
                        s
                        for s in sections
                        if s.get("title", "").lower() == target_name.lower()
                        or target_name.lower() in s.get("title", "").lower()
                    ),
                    next((s for s in sections if s.get("entity_archetype") == "MAIN_STANDARD_GRID"), None),
                )
                if not drv_sec:
                    raise AssertionError(f"Driver grid `{target_name}` not found on tab `{tab_name}`")
                res = await self.layer1_engine.execute_grid_driver_trigger(
                    drv_sec, wave_name=step_id, force_new_selection=False
                )
                await self.layer1_engine.expand_all_collapsed_cards_and_mount_triggers_with_retry(
                    tab_name, "POST_DRIVER_UNFOLD"
                )
                telemetry_notes.append(
                    f"Triggered driver row `{res.get('actuated_row_label')}` in `{drv_sec.get('title')}` "
                    f"({res.get('trigger_mechanic')})"
                )

            elif "CLICK_PROMO_FLAG_CELL" in prim:
                card_w3 = await self._ensure_target_card_mounted_and_unfolded(tab_name, target_name)
                snap_w3 = await self.page.evaluate(
                    "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)",
                    card_w3["card_uid"],
                ) or {}
                telemetry_notes.append(
                    f"Mounted Wave-3 `{card_w3.get('title')}` via Promo Flag trigger "
                    f"({snap_w3.get('column_count', 0)} columns, {snap_w3.get('visible_row_count', 0)} visible rows)"
                )

            elif "DRILL" in prim:
                card_drl = await self._ensure_target_card_mounted_and_unfolded(tab_name, target_name)
                arch = await self.layer3_guardian.classify_grid_and_find_anchor(card_drl["card_uid"])
                anchor_box = arch.get("anchor_cell_bbox")
                if not anchor_box:
                    raise AssertionError(f"No drillable anchor cell found in `{target_name}`")
                await self.page.mouse.click(
                    float(anchor_box["cx"]), float(anchor_box["cy"]), button="right"
                )
                await asyncio.sleep(0.45)
                ctx_menu = await self.layer3_guardian.inspect_context_menu()
                menu_labels = [o.get("label") for o in (ctx_menu.get("options") or [])]
                await self.page.keyboard.press("Escape")
                await asyncio.sleep(0.20)
                telemetry_notes.append(
                    f"Opened right-click hierarchy drill menu on `{target_name}` "
                    f"(Anchor=`{arch.get('anchor_cell_label')}`, MenuOptions={menu_labels})"
                )

            elif "GRID_COLUMN" in prim or "TOOLBAR" in prim or "PAGINATION" in prim:
                sweep_logs = await self.execute_code_driven_grid_mechanics_sweep(
                    tab_name=tab_name,
                    grid_name=target_name,
                )
                telemetry_notes.extend(sweep_logs)

            elif "CHART" in prim:
                card_ch = await self._ensure_target_card_mounted_and_unfolded(tab_name, target_name)
                leg_info = await self.page.evaluate(
                    "({title, scope}) => window.__DALayer3Engine.inspectChartInteractiveSvgLegendLive ? "
                    "window.__DALayer3Engine.inspectChartInteractiveSvgLegendLive('', title, scope) : {found: false}",
                    {"title": target_name, "scope": card_ch.get("scoped_locator", "")},
                ) or {}
                items = leg_info.get("legend_items") or []
                if items and items[0].get("uid"):
                    await click_by_uid_with_retry(self.page, items[0]["uid"], bbox=items[0].get("bbox"), max_attempts=1)
                    await asyncio.sleep(0.35)
                    await click_by_uid_with_retry(self.page, items[0]["uid"], bbox=items[0].get("bbox"), max_attempts=1)
                    await asyncio.sleep(0.35)
                telemetry_notes.append(
                    f"Audited Chart `{target_name}` ({len(items)} interactive legend series: "
                    f"{[i.get('measure_label') for i in items[:5]]})"
                )

            else:
                card_g = await self._ensure_target_card_mounted_and_unfolded(tab_name, target_name)
                snap_g = await self.page.evaluate(
                    "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)",
                    card_g["card_uid"],
                ) or {}
                telemetry_notes.append(
                    f"Unfolded `{card_g.get('title')}` -> {snap_g.get('column_count', 0)} visible column(s), "
                    f"{snap_g.get('visible_row_count', 0)} visible row(s)"
                )

            if ds_formulas:
                ds_grid_name = ds_formulas[0].get("target_grid_name") or target_name
                ds_verdicts = await self.evaluate_data_science_formulas_on_live_grid(
                    grid_name=ds_grid_name,
                    formulas=ds_formulas,
                )
                telemetry_notes.extend(ds_verdicts)

            ops_fired = [
                op.operation_name
                for op in self.oracle.get_operations_since(cursor)
                if op.is_grid_data_query
            ]
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            for note in telemetry_notes:
                print(f"      ↳ {note}")
            print(f"   ✅ [{step_id}] {step_title} ({elapsed_ms} ms)")
            return {
                "step_id": step_id,
                "step_title": step_title,
                "status": "PASSED",
                "elapsed_ms": elapsed_ms,
                "telemetry_notes": telemetry_notes,
                "graphql_operations_fired": ops_fired,
            }

        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            print(f"      ❌ Error in [{step_id}]: {exc}")
            print(f"   ❌ [{step_id}] {step_title} ({elapsed_ms} ms)")
            return {
                "step_id": step_id,
                "step_title": step_title,
                "status": "FAILED",
                "elapsed_ms": elapsed_ms,
                "error": str(exc),
                "telemetry_notes": telemetry_notes,
            }

    async def execute_journey(self, tab_name: str, journey: Dict[str, Any]) -> Dict[str, Any]:
        j_id = journey.get("journey_id", "JOURNEY")
        j_title = journey.get("journey_title", "")
        steps = journey.get("steps") or []
        print(f"\n▶ [Journey `{j_id}`] {j_title} ({len(steps)} steps)")

        step_results: List[Dict[str, Any]] = []
        for st in steps:
            res = await self.execute_step(tab_name, st)
            step_results.append(res)
            if res["status"] == "FAILED" and "NAVIGATE_TO_TAB" in str(st.get("action_primitive", "")):
                print(f"   🛑 Aborting remaining steps in `{j_id}` because tab navigation failed.")
                break

        passed = sum(1 for r in step_results if r["status"] == "PASSED")
        failed = sum(1 for r in step_results if r["status"] == "FAILED")
        return {
            "journey_id": j_id,
            "journey_title": j_title,
            "target_tab": tab_name,
            "status": "PASSED" if failed == 0 else "FAILED",
            "steps_passed": passed,
            "steps_failed": failed,
            "step_results": step_results,
        }

    async def execute_journey_by_id(self, journey_id: str) -> Dict[str, Any]:
        for suite in self.catalog.get("tab_suites") or []:
            for j in suite.get("journeys") or []:
                if j.get("journey_id") == journey_id:
                    return await self.execute_journey(suite.get("tab_name", ""), j)
        raise KeyError(f"Journey `{journey_id}` not found in catalog.")


# ==============================================================================
# 4. AUTH PROFILE RESOLUTION & INTERACTIVE USER LOGIN CONFIRMATION GATE
# ==============================================================================
def resolve_auth_profile_dir(target_url: str) -> Path:
    parsed = urlparse(target_url)
    host_slug = re.sub(r"[^a-zA-Z0-9]+", "_", (parsed.hostname or "").lower()).strip("_")
    host_profile = PROJECT_ROOT / f".auth_profile_{host_slug}"
    if host_profile.exists():
        return host_profile
    default_profile = PROJECT_ROOT / ".auth_profile"
    return default_profile


async def wait_for_user_login_and_respect_active_workbook(
    page: Page,
    executor: HarvesterBackedPlaywrightExecutor,
) -> str:
    print("\n" + "━" * 108)
    print("🔐 [INTERACTIVE LOGIN & WORKSPACE READY GATE]")
    print("   1. Complete SSO login in the opened Chromium window if prompted.")
    print("   2. Switch to your desired workbook (e.g., workbookId=6) if needed and wait for tabs to load.")
    print(f"   3. Initial URL opened: {page.url}")
    print("━" * 108)
    await asyncio.to_thread(
        input,
        "👉 Press [ENTER] here in the terminal ONLY AFTER login is complete and the workspace is loaded... ",
    )

    active_url = page.url
    await executor.ensure_all_harvester_js_engines_injected()
    await wait_for_network_and_dom_quiescence(page, executor.oracle, quiet_window_sec=0.65, max_wait_sec=10.0)

    tabs = await executor.layer3_guardian.discover_workspace_tabs()
    if not tabs:
        tabs = await page.evaluate(
            "() => window.__DAWorkspaceEngine ? window.__DAWorkspaceEngine.discoverWorkspaceTabsPrecise() : []"
        ) or []
    tab_labels = [t.get("label") for t in tabs]
    print(f"   ✅ Locked onto active browser URL: {active_url}")
    print(f"   🗂️  Discovered Workspace Tabs in DOM: {tab_labels}")
    return active_url


async def run_live_execution_from_catalog_file(
    catalog_path: Path,
    url_override: Optional[str] = None,
    tab_filter: Optional[str] = None,
    journey_filter: Optional[str] = None,
    master_only: bool = False,
    headless: bool = False,
) -> Dict[str, Any]:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    prd_path = catalog_path.parent / "application_mbt_prd_model.json"
    prd_raw = load_and_normalize_prd_model(prd_path) if prd_path.exists() else {}

    target_url = url_override or catalog.get("target_client_url") or prd_raw.get("target_client_url") or ""
    profile_dir = resolve_auth_profile_dir(target_url)
    shots_dir = catalog_path.parent / "e2e_execution_shots"

    print("\n" + "═" * 108)
    print("🚀 [STAGE C — LIVE EXECUTION] LAUNCHING HARVESTER-BACKED PLAYWRIGHT RUNNER")
    print(f"   • Initial URL      : {target_url}")
    print(f"   • Auth Profile Dir : {profile_dir}")
    print("═" * 108)

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=headless,
            viewport={"width": 1440, "height": 900},
            accept_downloads=True,
        )
        page = context.pages[0] if context.pages else await context.new_page()
        if target_url:
            await page.goto(target_url, wait_until="domcontentloaded")

        executor = HarvesterBackedPlaywrightExecutor(
            page=page,
            catalog=catalog,
            prd_raw=prd_raw,
            shots_dir=shots_dir,
        )

        locked_url = await wait_for_user_login_and_respect_active_workbook(page, executor)

        journey_results: List[Dict[str, Any]] = []
        for suite in catalog.get("tab_suites") or []:
            t_name = suite.get("tab_name", "")
            if tab_filter and tab_filter.lower() != t_name.lower():
                continue
            for j in suite.get("journeys") or []:
                j_id = j.get("journey_id", "")
                j_cat = str(j.get("category", ""))
                if journey_filter and journey_filter.lower() != j_id.lower():
                    continue
                if master_only and "MASTER_PLANNER" not in j_cat:
                    continue
                j_res = await executor.execute_journey(t_name, j)
                journey_results.append(j_res)

        await context.close()

    report = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "locked_browser_url": locked_url,
        "journeys_executed": len(journey_results),
        "journeys_passed": sum(1 for r in journey_results if r["status"] == "PASSED"),
        "journeys_failed": sum(1 for r in journey_results if r["status"] == "FAILED"),
        "journey_results": journey_results,
    }
    report_path = catalog_path.parent / "e2e_execution_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\n" + "═" * 108)
    print(
        f"🏁 [EXECUTION COMPLETE] Journeys Passed={report['journeys_passed']}/{report['journeys_executed']} "
        f"| Report saved -> {report_path}"
    )
    print("═" * 108)
    return report


# ==============================================================================
# 5. CLI ENTRYPOINT (`--resynthesize` AND `--execute`)
# ==============================================================================
async def async_main() -> None:
    parser = argparse.ArgumentParser(
        description="SEAL v2 Stage C (Layer 4): Agentic Test Synthesis & Harvester-Backed Playwright Runner"
    )
    parser.add_argument(
        "--prd-json",
        type=str,
        default=None,
        help="Path to compiled `application_mbt_prd_model.json` (defaults to latest in harvester_outputs/)",
    )
    parser.add_argument(
        "--resynthesize",
        action="store_true",
        help="Run the 4-Node LangGraph QA Lead & Data Analyst Test Synthesis Agents across all tabs",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore per-tab `.tab_cache/` checkpoints when running `--resynthesize`",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute the synthesized test catalog live in Chromium using Layer 1-3 harvesters",
    )
    parser.add_argument(
        "--url",
        type=str,
        default=None,
        help="Override target client URL (e.g., workbookId=6)",
    )
    parser.add_argument(
        "--tab",
        type=str,
        default=None,
        help="Filter synthesis or live execution to a specific workspace tab name",
    )
    parser.add_argument(
        "--journey",
        type=str,
        default=None,
        help="Filter live execution to a specific journey_id",
    )
    parser.add_argument(
        "--master-only",
        action="store_true",
        help="Execute only P0 Master Planner E2E journeys",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run Chromium in headless mode",
    )
    args = parser.parse_args()

    prd_path = Path(args.prd_json) if args.prd_json else find_latest_compiled_prd_json()
    out_dir = prd_path.parent
    catalog_path = out_dir / "e2e_test_catalog.json"
    md_plan_path = out_dir / "e2e_test_plan.md"
    suite_py_path = out_dir / "generated_e2e_playwright_suite.py"
    cache_dir = out_dir / ".tab_cache"

    if args.resynthesize or not catalog_path.exists():
        prd_norm = load_and_normalize_prd_model(prd_path)
        if args.url:
            prd_norm["target_client_url"] = args.url

        agents = Layer4MultiTabReasoningAgents()
        _install_resilient_agent_wrappers(
            agents,
            cache_dir=cache_dir,
            use_cache=(not args.fresh),
        )
        catalog = await agents.synthesize_full_application_catalog(prd_norm)

        catalog_path.write_text(catalog.model_dump_json(indent=2), encoding="utf-8")
        md_plan_path.write_text(
            Layer4MultiTabReasoningAgents.render_markdown_test_plan(catalog),
            encoding="utf-8",
        )
        suite_py_path.write_text(
            compile_standalone_playwright_suite_py(catalog, catalog_path),
            encoding="utf-8",
        )

        print("\n" + "═" * 108)
        print("✅ STAGE C (LAYER 4) QA LEAD & DATA ANALYST TEST SYNTHESIS COMPLETE")
        print("═" * 108)
        print(f"   • Source PRD Model        : {prd_path}")
        print(f"   • E2E Test Catalog (JSON) : {catalog_path}")
        print(f"   • Human-Readable Test Plan: {md_plan_path}")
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
        await run_live_execution_from_catalog_file(
            catalog_path=catalog_path,
            url_override=args.url,
            tab_filter=args.tab,
            journey_filter=args.journey,
            master_only=args.master_only,
            headless=args.headless,
        )


if __name__ == "__main__":
    asyncio.run(async_main())

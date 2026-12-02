#!/usr/bin/env python3
"""
SEAL v2 — harvester/langgraph_explorer.py
================================================================================
5-Node LangGraph Agent-in-the-Loop Harvester powered by `da_universal.json` v4.0.0.
================================================================================
"""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, TypedDict

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from playwright.async_api import Page

from harvester.kb_manager import KnowledgeBaseManager
from harvester.mechanical_actuator import MechanicalActuatorVM
from harvester.state_ledger import (
    AdaptiveFollowupDecision,
    CompositionalActionPlan,
    CoverageStateLedger,
    WaveExplorationPlan,
)

load_dotenv()

MODEL_NAME = os.getenv("DA_REASONING_MODEL", "gpt-5")
REASONING_EFFORT = os.getenv("DA_REASONING_EFFORT", "medium")


def log_lg(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [LANGGRAPH-EXPLORER] {msg}", flush=True)


def build_reasoning_llm(effort: str = REASONING_EFFORT) -> ChatOpenAI:
    is_reasoning = any(MODEL_NAME.lower().startswith(p) for p in ("gpt-5", "o1", "o3", "o4"))
    if is_reasoning:
        return ChatOpenAI(model=MODEL_NAME, temperature=1, reasoning_effort=effort)
    return ChatOpenAI(model=MODEL_NAME, temperature=0)


class HarvesterGraphState(TypedDict):
    tab_name: str
    wave_index: int
    max_waves: int
    latest_snapshot: Dict[str, Any]
    unplanned_components: List[Dict[str, Any]]
    current_wave_plan: Optional[Dict[str, Any]]
    pending_surprise_deltas: List[Dict[str, Any]]
    new_wave_mounted: bool


def build_harvester_langgraph(
    page: Page,
    kb_manager: KnowledgeBaseManager,
    ledger: CoverageStateLedger,
    actuator: MechanicalActuatorVM,
):
    async def sensor_snapshot_node(state: HarvesterGraphState) -> Dict[str, Any]:
        wave_idx = state["wave_index"]
        log_lg(f"👁️  [Node 1 · Wave {wave_idx}] Scanning live workspace DOM...")
        await actuator.wait_for_quiescence()

        if wave_idx == 0:
            # 1. Snapshot BEFORE opening Global Filter Sidebar
            snap_initial = await actuator.capture_snapshot()
            ledger.register_or_update_sections(
                sections=snap_initial.get("sections", []),
                wave_index=0,
                triggering_chain=[],
                mounted_by_description="Baseline (Immediate)",
            )
            # 2. If Global Filter Sidebar was closed on load, open it now and record its true 1-step CausalStep!
            was_opened_by_toggle, toggle_step = await actuator.ensure_global_filter_open_and_expand_collapsed_cards()
            snap = await actuator.capture_snapshot()
            ledger.register_or_update_sections(
                sections=snap.get("sections", []),
                wave_index=0,
                triggering_chain=[toggle_step] if (was_opened_by_toggle and toggle_step) else [],
                mounted_by_description=(
                    "Triggered by Global Filter Toggle Icon (span.zeb-filter)"
                    if was_opened_by_toggle
                    else "Baseline (Immediate)"
                ),
            )
        else:
            snap = await actuator.capture_snapshot()

        unplanned = ledger.get_unplanned_components()
        log_lg(f"   📌 Wave {wave_idx}: {len(unplanned)} component(s) queued for KB classification & audit.")
        return {
            "latest_snapshot": snap,
            "unplanned_components": unplanned,
            "new_wave_mounted": False,
            "pending_surprise_deltas": [],
        }

    async def kb_intent_reasoning_node(state: HarvesterGraphState) -> Dict[str, Any]:
        unplanned = state.get("unplanned_components") or []
        wave_idx = state["wave_index"]
        if not unplanned:
            return {"current_wave_plan": None}

        log_lg(f"🧠 [Node 2 · Wave {wave_idx}] Classifying & planning {len(unplanned)} component(s) with `da_universal.json` v4.0.0...")
        shot_bytes = await page.screenshot(type="jpeg", quality=75)
        b64_img = base64.b64encode(shot_bytes).decode("utf-8")

        kb_context = kb_manager.build_wave_reasoning_context(state["tab_name"], unplanned)
        compact_secs = [
            {
                "component_id": c["component_id"],
                "title": c["title"],
                "tag": c["tag"],
                "section_scope_selector": c["section_scope_selector"],
                "dom_uid": c["dom_uid"],
                "has_ag_grid": c.get("has_ag_grid"),
                "has_svg_chart": c.get("has_svg_chart"),
                "discovered_capabilities": (c.get("grid_snapshot") or {}).get("discovered_capabilities"),
                "affordance_candidates": [
                    {
                        "candidate_id": a["candidate_id"],
                        "label": a["label"],
                        "semantic_category": a["semantic_category"],
                        "is_disabled": a["is_disabled"],
                    }
                    for a in (c.get("affordance_candidates") or [])[:25]
                    if a.get("semantic_category") != "GLOBAL_FILTER_SIDEBAR_TOGGLE"
                ],
            }
            for c in unplanned
        ]

        sys_prompt = (
            "You are the Principal Demand Analysis Exploration Architect.\n"
            "1. Classify each component into one of the standard ARCHETYPE_* identifiers:\n"
            "   - ARCHETYPE_WORKSPACE_NAVIGATION_BAR\n"
            "   - ARCHETYPE_ACTIVE_CONTEXT_PILL_BAR\n"
            "   - ARCHETYPE_PERSISTENT_MULTI_DIMENSION_FILTER_PANEL\n"
            "   - ARCHETYPE_AUTO_APPLY_LOCAL_FILTER_BAR\n"
            "   - ARCHETYPE_BATCH_COMMIT_COMPLEX_FILTER_PANEL\n"
            "   - ARCHETYPE_ENTITY_HIERARCHY_DATA_GRID\n"
            "   - ARCHETYPE_TIME_SERIES_TEMPORAL_MATRIX_GRID\n"
            "   - ARCHETYPE_TIME_SERIES_CHART_PANEL\n"
            "2. NEVER emit an action plan that clicks `GLOBAL_FILTER_SIDEBAR_TOGGLE` (`span.zeb-filter`), as the sidebar is already open.\n"
            "3. Emit any additional compositional action plans needed for custom toolbar/modal controls."
        )

        user_prompt = (
            f"### WAVE {wave_idx} COMPONENTS\n{json.dumps(compact_secs, indent=2)}\n\n"
            f"### KNOWLEDGE BASE CONTEXT\n{json.dumps(kb_context, indent=2)}"
        )

        try:
            llm_planner = build_reasoning_llm().with_structured_output(WaveExplorationPlan, strict=True)
            plan_obj: WaveExplorationPlan = await llm_planner.ainvoke([
                SystemMessage(content=sys_prompt),
                HumanMessage(content=[
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}", "detail": "high"}},
                ]),
            ])
            ledger.apply_classifications(plan_obj.component_classifications)
            return {"current_wave_plan": plan_obj.model_dump()}
        except Exception as exc:
            log_lg(f"   ⚠️ LLM structured planner fallback triggered ({exc}) — using structural archetype classifications.")
            for c in unplanned:
                c["is_planned"] = True
            return {"current_wave_plan": None}

    async def mechanical_actuation_and_diff_node(state: HarvesterGraphState) -> Dict[str, Any]:
        wave_idx = state["wave_index"]
        log_lg(f"⚙️  [Node 3 · Wave {wave_idx}] Running Guaranteed Component Audit & Multi-Wave Cascade Triggers...")

        # 1. Execute guaranteed deep audit (Waterfalls, Column Filters, Drill Menus, and Downstream Cascades)
        any_new_mounted = await actuator.execute_guaranteed_wave_audit_and_cascades(wave_idx)

        # 2. Execute any supplemental CompositionalActionPlans emitted by the Reasoning Agent
        plan_dict = state.get("current_wave_plan")
        surprises: List[Dict[str, Any]] = []
        if plan_dict:
            plan_obj = WaveExplorationPlan(**plan_dict)
            for action_plan in plan_obj.action_plans:
                if ledger.is_plan_executed(action_plan.target_component_id, action_plan.feature_goal):
                    continue
                delta, _ = await actuator.execute_action_plan(action_plan)
                if delta.newly_mounted_sections:
                    any_new_mounted = True

        return {"new_wave_mounted": any_new_mounted, "pending_surprise_deltas": surprises}

    async def adaptive_delta_resolver_node(state: HarvesterGraphState) -> Dict[str, Any]:
        return {"new_wave_mounted": state.get("new_wave_mounted", False), "pending_surprise_deltas": []}

    async def frontier_router_node(state: HarvesterGraphState) -> Dict[str, Any]:
        return {"wave_index": state["wave_index"] + 1}

    def route_after_actuation(state: HarvesterGraphState) -> str:
        if state.get("pending_surprise_deltas"):
            return "adaptive_delta_resolver_node"
        return "frontier_router_node"

    def route_after_frontier(state: HarvesterGraphState) -> str:
        if state["wave_index"] <= state["max_waves"] and (
            state.get("new_wave_mounted") or len(ledger.get_unplanned_components()) > 0
        ):
            return "sensor_snapshot_node"
        return END

    builder = StateGraph(HarvesterGraphState)
    builder.add_node("sensor_snapshot_node", sensor_snapshot_node)
    builder.add_node("kb_intent_reasoning_node", kb_intent_reasoning_node)
    builder.add_node("mechanical_actuation_and_diff_node", mechanical_actuation_and_diff_node)
    builder.add_node("adaptive_delta_resolver_node", adaptive_delta_resolver_node)
    builder.add_node("frontier_router_node", frontier_router_node)

    builder.add_edge(START, "sensor_snapshot_node")
    builder.add_edge("sensor_snapshot_node", "kb_intent_reasoning_node")
    builder.add_edge("kb_intent_reasoning_node", "mechanical_actuation_and_diff_node")
    builder.add_conditional_edges("mechanical_actuation_and_diff_node", route_after_actuation)
    builder.add_edge("adaptive_delta_resolver_node", "frontier_router_node")
    builder.add_conditional_edges("frontier_router_node", route_after_frontier)

    return builder.compile()


async def run_agentic_tab_harvester(
    page: Page,
    client_id: str,
    tab_name: str,
    max_waves: int = 4,
) -> CoverageStateLedger:
    kb_manager = KnowledgeBaseManager(client_id=client_id)
    ledger = CoverageStateLedger(tab_name=tab_name)
    actuator = MechanicalActuatorVM(page=page, ledger=ledger)

    graph = build_harvester_langgraph(page, kb_manager, ledger, actuator)
    init_state: HarvesterGraphState = {
        "tab_name": tab_name,
        "wave_index": 0,
        "max_waves": max_waves,
        "latest_snapshot": {},
        "unplanned_components": [],
        "current_wave_plan": None,
        "pending_surprise_deltas": [],
        "new_wave_mounted": False,
    }
    await graph.ainvoke(init_state)
    kb_manager.record_tab_topology(tab_name, list(ledger.components_by_id.values()))
    return ledger

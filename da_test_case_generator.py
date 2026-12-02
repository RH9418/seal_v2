#!/usr/bin/env python3
"""
da_test_case_generator.py (Module 3 — 100% Config & Harvest-Driven E2E Test Case Generator)
============================================================================================
Zero hardcoded selectors, zero hardcoded control names, zero hardcoded column/entity names.
All reachability chains, combinatorial filter/waterfall loops, and cross-component workflows
are dynamically derived from:
  1. `deterministic_evidence_report.json` (harvested controls, locators, columns, waterfalls, reachability graph)
  2. `screen_domain_model.json` (causal dependency edges & functional specifications)
  3. `Config/Demand_Analysis/da_universal.json` (canonical test templates & universal laws)
"""

import os
import re
import time
import json
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage

from da_evidence_tools import (
    load_universal_da_kb,
    find_latest_harvester_run_dir,
    DeterministicEvidenceEngine,
    build_langchain_evidence_tools,
)

load_dotenv()

MODEL_NAME = os.getenv("DA_GENERATOR_MODEL", "gpt-5")
REASONING_EFFORT = os.getenv("DA_GENERATOR_REASONING_EFFORT", "high")
FORCE_REGENERATE = os.getenv("FORCE_REGENERATE", "0").strip() == "1"


def log_rt(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def build_llm(model_name: str = MODEL_NAME, reasoning_effort: str = REASONING_EFFORT) -> ChatOpenAI:
    is_reasoning_model = any(
        model_name.lower().startswith(prefix)
        for prefix in ("gpt-5", "o1", "o3", "o4")
    )
    if is_reasoning_model:
        return ChatOpenAI(model=model_name, temperature=1, reasoning_effort=reasoning_effort)
    return ChatOpenAI(model=model_name, temperature=0)


# =====================================================================
# 1. PYDANTIC SCHEMAS FOR E2E TEST SUITES
# =====================================================================
class TestStepSpec(BaseModel):
    step_number: int = Field(description="Sequential step number starting at 1")
    component_id: str = Field(description="Target component ID from consolidated_components.json")
    control_id_or_key: str = Field(description="Exact harvested control_id (e.g. COMP_2.14) or column col_id from locator_dictionary.json")
    action_type: str = Field(
        description="Standard action primitive: ENSURE_REACHABLE, CLICK, RIGHT_CLICK, DOUBLE_CLICK_EDIT, HOVER_FILTER_ICON, FILL, SELECT_OPTION, RELOAD_PAGE, or ASSERT_DOM_OR_MATH"
    )
    target_control_or_cell: str = Field(description="Human-readable name of the control, column header, or cell")
    verified_locator: str = Field(description="Exact harvested primary/playwright locator from locator_dictionary.json or audited component profile")
    input_value_or_data: str = Field(description="Concrete input value from harvested options/samples or 'N/A'")
    expected_ui_and_math_oracle: str = Field(description="Exact expected UI state change and mathematical oracle")


class EndToEndTestCase(BaseModel):
    test_case_id: str = Field(description="Unique ID")
    title: str = Field(description="Descriptive E2E business logic test case title")
    priority: str = Field(description="P0_CRITICAL, P1_HIGH, or P2_MEDIUM")
    canonical_template_ids: List[str] = Field(description="Mapped canonical template IDs from da_universal.json")
    governed_laws: List[str] = Field(description="Universal laws proven by this test case")
    components_exercised: List[str] = Field(description="All component IDs exercised in this test case")
    preconditions: List[str] = Field(description="Initial workspace state and reachability preconditions")
    steps: List[TestStepSpec] = Field(description="Ordered, self-contained execution steps including reachability setup, combinatorial checks, and cleanup")
    mathematical_and_visual_invariants_proven: List[str] = Field(description="Summary of mathematical identities and visual physics proven")
    non_destructive_cleanup_steps: str = Field(description="How the test restores baseline state using harvested reset controls")


class TestSuiteOutput(BaseModel):
    suite_id: str = Field(description="Suite ID")
    suite_title: str = Field(description="Suite Title")
    suite_objective: str = Field(description="Comprehensive objective of this test suite")
    target_components: List[str] = Field(description="Target component IDs covered")
    test_cases: List[EndToEndTestCase] = Field(description="Complete list of grounded E2E test cases")


# =====================================================================
# 2. DYNAMIC SUITE PLANNER (DRIVEN PURELY BY CAUSAL GRAPH & ARCHETYPES)
# =====================================================================
def build_dynamic_suite_blueprints(
    evidence_report: Dict[str, Any],
    domain_model: Dict[str, Any],
    universal_kb: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Dynamically plans test suites by inspecting:
      1. The discovered components and their `archetype_id` / `assigned_layer`
      2. The `causal_edges` from `screen_domain_model.json`
      3. The `canonical_test_templates` for each archetype in `da_universal.json`
    Zero hardcoded component IDs, zero hardcoded strings.
    """
    comp_audits: Dict[str, Any] = evidence_report.get("component_audits") or {}
    ordered_cids = sorted(comp_audits.keys(), key=lambda x: int(re.sub(r"\D", "", x) or 99))
    arch_catalog = universal_kb.get("3_component_archetype_catalog_and_test_templates") or {}
    causal_edges = ((domain_model.get("macro_causal_architecture") or {}).get("causal_edges") or [])

    # Group components by causal layer and archetype
    by_layer: Dict[int, List[str]] = {}
    for cid in ordered_cids:
        lyr = int(comp_audits[cid].get("assigned_layer") or 1)
        by_layer.setdefault(lyr, []).append(cid)

    suites: List[Dict[str, Any]] = []

    # 1. Layer 1 & Layer 2 Global Context & Multi-Dimension Waterfall Suite
    l1_l2_cids = by_layer.get(1, []) + by_layer.get(2, [])
    if l1_l2_cids:
         downstream_from_l2 = [
             d for edge in causal_edges
             if edge.get("upstream_component_id") in l1_l2_cids
             for d in (edge.get("downstream_component_ids") or [])
             if d in comp_audits and d not in l1_l2_cids
         ]
         target_group = l1_l2_cids + downstream_from_l2[:1]
         tpls = [
             t["template_id"]
             for cid in l1_l2_cids
             for t in ((arch_catalog.get(comp_audits[cid].get("archetype_id", "")) or {}).get("canonical_test_templates") or [])
             if isinstance(t, dict) and t.get("template_id")
         ]
         suites.append({
             "suite_id": "SUITE_01_GLOBAL_CONTEXT_NAVIGATION_AND_WATERFALL_CHAINS",
             "suite_title": "Global Navigation, Exhaustive Multi-Dimension Waterfall Reachability, Preset Persistence & Downstream Sync",
             "target_components": target_group,
             "governed_laws": ["LAW_02_CROSS_COMPONENT_BREADCRUMB_SYNCHRONIZATION"],
             "canonical_templates": tpls,
             "focus_instructions": (
                 "Using ONLY the harvested `subzone_controls`, `multi_dimension_waterfalls`, and `ancestor_reachability_chain` "
                 "from the provided component profiles, synthesize exhaustive, multi-step E2E test cases that:\n"
                 "1. Exercise every navigation/switcher control in Layer 1.\n"
                 "2. Traverse EVERY discovered dimension tab and EVERY discovered waterfall sub-accordion in Layer 2 by strictly executing "
                 "its `ancestor_reachability_chain` (activating the dimension tab, expanding the Level-1 accordion, expanding the Level-2 sub-accordion, "
                 "and interacting with the discovered Level-3 options), then committing via the discovered apply control and verifying synchronization "
                 "in the Active Context Pill Bar and downstream grid.\n"
                 "3. Chain multi-component workflows: Global Filter selection -> Preset Save Modal -> Apply -> Page Reload (`RELOAD_PAGE`) -> Reset, "
                 "and toggling aggregation controls -> Apply -> Pill Bar synchronization -> Reset."
             ),
         })

    # 2. Per-Grid Exhaustive Column Filter, Sort, Pagination & Drill Suites
    for lyr in sorted(k for k in by_layer.keys() if k >= 3):
        layer_cids = by_layer[lyr]
        # Find upstream and downstream connected components from causal_edges
        connected_cids = list(layer_cids)
        for edge in causal_edges:
            if edge.get("upstream_component_id") in layer_cids:
                for d in (edge.get("downstream_component_ids") or []):
                    if d in comp_audits and d not in connected_cids:
                        connected_cids.append(d)

        tpls = []
        for cid in layer_cids:
            arch_id = comp_audits[cid].get("archetype_id", "")
            for t in ((arch_catalog.get(arch_id) or {}).get("canonical_test_templates") or []):
                if isinstance(t, dict) and t.get("template_id") and t["template_id"] not in tpls:
                    tpls.append(t["template_id"])

        titles = ", ".join(f"{cid} ({comp_audits[cid].get('title')})" for cid in layer_cids)
        suites.append({
            "suite_id": f"SUITE_LAYER_{lyr}_EXHAUSTIVE_COMBINATORIAL_AND_CAUSAL_CHAINS",
            "suite_title": f"Layer {lyr} Exhaustive Combinatorial Verification & Cross-Component Causal Chains: {titles}",
            "target_components": connected_cids,
            "governed_laws": [l["law_id"] for l in (evidence_report.get("proven_universal_laws") or [])],
            "canonical_templates": tpls,
            "focus_instructions": (
                f"Synthesize exhaustive, reachability-aware, cross-component E2E test cases for Layer {lyr} components ({titles}) "
                f"and their connected components ({connected_cids}):\n"
                "1. **REACHABILITY PREREQUISITES FIRST**: For every component whose `reachability_prerequisite_chain` is non-empty, "
                "your test case MUST begin with `ENSURE_REACHABLE` steps executing each prerequisite in `reachability_prerequisite_chain` "
                "using the exact harvested locators from `reachability_prerequisite_chain`!\n"
                "2. **EXHAUSTIVE COLUMN FILTER PERMUTATIONS**: For every grid component in this layer, iterate through ALL discovered filterable "
                "columns in `audited_grid.columns` (using each column's harvested `filter_icon_locators`, `discovered_filter_operators`, "
                "`dual_conditional_and_or`, `active_filter_visual_indicator`, and `modal_action_locators`). Do NOT stop after 1 column!\n"
                "3. **CROSS-COMPONENT CHAINED WORKFLOWS**: Chain Column Filter -> Buttonless Column Sort -> Pagination Navigation -> "
                "Row Selection / Inline Override / Cell Flag Click -> Downstream Component Synchronization -> Non-Destructive Reset."
            ),
        })

    return suites


# =====================================================================
# 3. MARKDOWN RENDERER & REAL-TIME CHECKPOINT WRITER
# =====================================================================
def render_test_suite_markdown(
    ev_report: Dict[str, Any],
    suites: Dict[str, Dict[str, Any]],
    suite_blueprints: List[Dict[str, Any]],
    is_partial: bool = False,
) -> str:
    completed_suites = len(suites)
    total_suites = len(suite_blueprints)
    total_tcs = sum(len(s.get("test_cases") or []) for s in suites.values())
    total_steps = sum(
        len(tc.get("steps") or [])
        for s in suites.values()
        for tc in (s.get("test_cases") or [])
    )

    status_str = (
        f"⏳ **REAL-TIME PROGRESS: {completed_suites}/{total_suites} Suites Synthesized ({total_tcs} Test Cases, {total_steps} Steps)...**"
        if is_partial
        else f"✅ **COMPLETE: All {total_suites}/{total_suites} Suites Synthesized ({total_tcs} Test Cases, {total_steps} Steps)**"
    )

    lines = [
        "# 🧪 Autonomous E2E Business Logic, Reachability & Combinatorial Verification Test Suite",
        f"- **Status:** {status_str}",
        f"- **Last Updated:** `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`",
        f"- **Target Application URL:** `{ev_report.get('url')}`",
        f"- **Universal DA Knowledge Base:** `{ev_report.get('universal_kb_id')}`",
        f"- **Total Dynamic Test Suites:** `{completed_suites} / {total_suites}`",
        f"- **Total Grounded E2E Test Cases:** `{total_tcs}` (`{total_steps}` executable steps)\n",
        "---",
        "## 📊 Executive Coverage Matrix",
        "| Suite ID | Suite Title | Target Components | Test Cases | Total Steps | Status |",
        "|:---|:---|:---|:---|:---|:---|",
    ]

    for bp in suite_blueprints:
        sid = bp["suite_id"]
        s_obj = suites.get(sid)
        t_comps = ", ".join(f"`{c}`" for c in bp["target_components"])
        if s_obj:
            tc_cnt = len(s_obj.get("test_cases") or [])
            st_cnt = sum(len(tc.get("steps") or []) for tc in (s_obj.get("test_cases") or []))
            lines.append(f"| **`{sid}`** | {bp['suite_title']} | {t_comps} | **`{tc_cnt}`** | **`{st_cnt}`** | ✅ Complete |")
        else:
            lines.append(f"| **`{sid}`** | {bp['suite_title']} | {t_comps} | — | — | ⏳ Pending |")

    lines.append("\n---\n")

    for bp in suite_blueprints:
        sid = bp["suite_id"]
        s_obj = suites.get(sid)
        if not s_obj:
            continue

        lines.extend([
            f"## 📂 `{sid}` — {s_obj.get('suite_title')}",
            f"- **Suite Objective:** {s_obj.get('suite_objective')}",
            f"- **Target Components:** {', '.join(f'`{c}`' for c in (s_obj.get('target_components') or []))}\n",
        ])

        for tc in (s_obj.get("test_cases") or []):
            lines.extend([
                f"### 🧪 `{tc.get('test_case_id')}`: {tc.get('title')}",
                f"- **Priority:** **`{tc.get('priority')}`**",
                f"- **Canonical Templates:** {', '.join(f'`{t}`' for t in (tc.get('canonical_template_ids') or []))}",
                f"- **Governed Laws:** {', '.join(f'`{l}`' for l in (tc.get('governed_laws') or []))}",
                f"- **Components Exercised:** {', '.join(f'`{c}`' for c in (tc.get('components_exercised') or []))}\n",
                "#### 📋 Preconditions & Reachability Chain",
            ])
            for pre in (tc.get("preconditions") or []):
                lines.append(f"- {pre}")

            lines.extend([
                "\n#### ⚡ Step-by-Step Playwright Execution & Verification Plan",
                "| Step | Component | Control / Col ID | Action | Target Control / Cell | Verified Harvested Locator | Concrete Input Data | Expected UI & Mathematical Oracle |",
                "|:---|:---|:---|:---|:---|:---|:---|:---|",
            ])
            for st in (tc.get("steps") or []):
                loc_clean = str(st.get("verified_locator", "")).replace("|", "\\|").replace("\n", " ")
                inp_clean = str(st.get("input_value_or_data", "")).replace("|", "\\|").replace("\n", " ")
                exp_clean = str(st.get("expected_ui_and_math_oracle", "")).replace("|", "\\|").replace("\n", " ")
                tgt_clean = str(st.get("target_control_or_cell", "")).replace("|", "\\|").replace("\n", " ")
                cid_key = str(st.get("control_id_or_key", "")).replace("|", "\\|")
                lines.append(
                    f"| **`{st.get('step_number')}`** | `{st.get('component_id')}` | `{cid_key}` | **`{st.get('action_type')}`** | "
                    f"{tgt_clean} | `{loc_clean}` | `{inp_clean}` | {exp_clean} |"
                )

            lines.append("\n#### 📐 Mathematical & Visual Invariants Proven")
            for inv in (tc.get("mathematical_and_visual_invariants_proven") or []):
                lines.append(f"- {inv}")

            lines.append(f"\n#### 🧹 Non-Destructive Cleanup & Baseline Restoration\n- {tc.get('non_destructive_cleanup_steps')}\n")
            lines.append("---\n")

    return "\n".join(lines)


def save_realtime_testsuite_checkpoint(
    run_dir: Path,
    ev_report: Dict[str, Any],
    suites: Dict[str, Dict[str, Any]],
    suite_blueprints: List[Dict[str, Any]],
    is_partial: bool = True,
) -> None:
    total_tcs = sum(len(s.get("test_cases") or []) for s in suites.values())
    total_steps = sum(
        len(tc.get("steps") or [])
        for s in suites.values()
        for tc in (s.get("test_cases") or [])
    )
    payload = {
        "url": ev_report.get("url"),
        "universal_kb_id": ev_report.get("universal_kb_id"),
        "is_partial_checkpoint": is_partial,
        "completed_suites_count": len(suites),
        "total_suites_count": len(suite_blueprints),
        "total_test_cases_count": total_tcs,
        "total_steps_count": total_steps,
        "suites": {
            bp["suite_id"]: suites[bp["suite_id"]]
            for bp in suite_blueprints
            if bp["suite_id"] in suites
        },
    }

    partial_path = run_dir / "e2e_test_suites.partial.json"
    partial_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_path = run_dir / "E2E_BUSINESS_LOGIC_TEST_SUITE.md"
    md_text = render_test_suite_markdown(ev_report, suites, suite_blueprints, is_partial=is_partial)
    md_path.write_text(md_text, encoding="utf-8")


async def synthesize_single_suite_with_tools(
    suite_bp: Dict[str, Any],
    ev_report: Dict[str, Any],
    domain_model: Dict[str, Any],
    ukb: Dict[str, Any],
    tools: List[Any],
) -> Dict[str, Any]:
    sid = suite_bp["suite_id"]
    target_cids = suite_bp["target_components"]

    per_component_digests = {}
    for cid in target_cids:
        ca = (ev_report.get("component_audits") or {}).get(cid, {})
        dm = (domain_model.get("components") or {}).get(cid, {})
        per_component_digests[cid] = {
            "component_id": cid,
            "title": ca.get("title"),
            "archetype_id": ca.get("archetype_id"),
            "assigned_layer": ca.get("assigned_layer"),
            "mounted_by_causal_action": ca.get("mounted_by_causal_action"),
            "reachability_prerequisite_chain": ca.get("reachability_prerequisite_chain"),
            "section_selector": ca.get("section_selector"),
            "static_context": ca.get("static_context"),
            "subzone_controls": ca.get("subzone_controls"),
            "audited_grid": ca.get("audited_grid"),
            "temporal_matrix_physics": ca.get("temporal_matrix_physics"),
            "multi_dimension_waterfalls": ca.get("multi_dimension_waterfalls"),
            "domain_model_specification": dm,
        }

    tools_by_name = {t.name: t for t in tools}
    llm_with_tools = build_llm().bind_tools(tools)
    structured_llm = build_llm().with_structured_output(TestSuiteOutput, strict=True)

    combinatorial_policies = ukb.get("5_declarative_combinatorial_and_reachability_rules") or {}

    sys_prompt = (
        "You are a Principal Autonomous QA Architect.\n"
        f"You are synthesizing E2E Test Suite `{sid}` (`{suite_bp['suite_title']}`).\n"
        "You must strictly obey the declarative reachability and combinatorial expansion policies from `da_universal.json`:\n"
        "1. Every step must reference an actual harvested `control_id_or_key` and `verified_locator` from the provided component profiles or `lookup_verified_locators_for_component` tool.\n"
        "2. Never interact with a nested waterfall option or downstream component without first emitting the `ENSURE_REACHABLE` / ancestor activation steps from `reachability_prerequisite_chain` and `ancestor_reachability_chain`.\n"
        "3. Never generate single-column or single-option toy checks: iterate across all discovered filterable columns, operator families, dual conditional controls, and waterfall sub-accordions."
    )

    user_prompt = (
        f"### 1. SUITE SPECIFICATION\n"
        f"{json.dumps(suite_bp, indent=2)}\n\n"
        f"### 2. DECLARATIVE COMBINATORIAL & REACHABILITY POLICIES (`da_universal.json`)\n"
        f"{json.dumps(combinatorial_policies, indent=2)}\n\n"
        f"### 3. PROVEN MATHEMATICAL & CAUSAL LAWS\n"
        f"{json.dumps(ev_report.get('proven_universal_laws'), indent=2)}\n\n"
        f"### 4. COMPLETE HARVESTED PROFILES & REACHABILITY CHAINS FOR {target_cids}\n"
        f"{json.dumps(per_component_digests, indent=2)}"
    )

    messages: List[Any] = [
        SystemMessage(content=sys_prompt),
        HumanMessage(content=user_prompt),
    ]

    for _ in range(2):
        ai_msg = await llm_with_tools.ainvoke(messages)
        messages.append(ai_msg)
        if not getattr(ai_msg, "tool_calls", None):
            break
        for tc in ai_msg.tool_calls:
            t_name = tc["name"]
            t_args = tc["args"]
            log_rt(f"   🔧 [{sid} · Tool Call] {t_name}({json.dumps(t_args)})")
            tool_fn = tools_by_name.get(t_name)
            tool_out = tool_fn.invoke(t_args) if tool_fn else f"Unknown tool: {t_name}"
            messages.append(ToolMessage(content=str(tool_out), tool_call_id=tc["id"]))

    messages.append(
        HumanMessage(
            content=f"Now emit the complete `TestSuiteOutput` for `{sid}` following all reachability chains and exhaustive combinatorial policies."
        )
    )

    res: TestSuiteOutput = await structured_llm.ainvoke(messages)
    return res.model_dump()


async def main():
    run_dir_env = os.getenv("HARVESTER_RUN_DIR", "").strip()
    run_dir = Path(run_dir_env) if run_dir_env else find_latest_harvester_run_dir()

    print("\n" + "═" * 92, flush=True)
    log_rt(f"🧪 STARTING MODULE 3: CONFIG & HARVEST-DRIVEN E2E GENERATOR ({MODEL_NAME}) ON: {run_dir}")
    print("═" * 92, flush=True)

    engine = DeterministicEvidenceEngine(run_dir=run_dir)
    ev_json_path, _ = engine.save_evidence_report()
    ev_report = json.loads(ev_json_path.read_text(encoding="utf-8"))
    ukb = load_universal_da_kb()
    tools = build_langchain_evidence_tools(engine)

    dm_path = run_dir / "screen_domain_model.json"
    if not dm_path.exists():
        dm_path = run_dir / "screen_domain_model.partial.json"
    domain_model = json.loads(dm_path.read_text(encoding="utf-8")) if dm_path.exists() else {}

    suite_blueprints = build_dynamic_suite_blueprints(ev_report, domain_model, ukb)
    log_rt(f"📋 Dynamically planned {len(suite_blueprints)} suites from harvested causal layers.")

    suites: Dict[str, Dict[str, Any]] = {}
    partial_path = run_dir / "e2e_test_suites.partial.json"
    if partial_path.exists() and not FORCE_REGENERATE:
        try:
            saved = json.loads(partial_path.read_text(encoding="utf-8"))
            suites.update(saved.get("suites") or {})
        except Exception:
            pass

    for idx, s_bp in enumerate(suite_blueprints, start=1):
        sid = s_bp["suite_id"]
        if sid in suites:
            log_rt(f"⏭️  [{idx}/{len(suite_blueprints)}] Skipping `{sid}` (already in checkpoint).")
            continue

        t0 = time.perf_counter()
        log_rt(f"🚀 [{idx}/{len(suite_blueprints)}] Synthesizing `{sid}` (Targets: {s_bp['target_components']})...")

        suite_dict = await synthesize_single_suite_with_tools(
            suite_bp=s_bp,
            ev_report=ev_report,
            domain_model=domain_model,
            ukb=ukb,
            tools=tools,
        )
        suites[sid] = suite_dict

        elapsed = time.perf_counter() - t0
        tc_count = len(suite_dict.get("test_cases") or [])
        step_count = sum(len(tc.get("steps") or []) for tc in (suite_dict.get("test_cases") or []))
        log_rt(f"   ✅ [{sid} Complete in {elapsed:.1f}s] Generated {tc_count} test cases ({step_count} steps).")

        save_realtime_testsuite_checkpoint(
            run_dir=run_dir,
            ev_report=ev_report,
            suites=suites,
            suite_blueprints=suite_blueprints,
            is_partial=(len(suites) < len(suite_blueprints)),
        )

    final_json_path = run_dir / "e2e_test_suites.json"
    final_md_path = run_dir / "E2E_BUSINESS_LOGIC_TEST_SUITE.md"
    final_payload = json.loads((run_dir / "e2e_test_suites.partial.json").read_text(encoding="utf-8"))
    final_payload["is_partial_checkpoint"] = False
    final_json_path.write_text(json.dumps(final_payload, indent=2), encoding="utf-8")
    final_md_path.write_text(
        render_test_suite_markdown(ev_report, suites, suite_blueprints, is_partial=False),
        encoding="utf-8",
    )

    print("\n" + "═" * 92, flush=True)
    log_rt(f"🎉 MODULE 3 COMPLETE: Saved {final_json_path} and {final_md_path}")
    print("═" * 92 + "\n", flush=True)


if __name__ == "__main__":
    asyncio.run(main())

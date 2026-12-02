#!/usr/bin/env python3
"""
da_domain_analyst.py (Module 2 of 3 — Multimodal Domain Analyst Agent)
======================================================================
100% Client-Agnostic LangGraph + OpenAI `gpt-5` (`reasoning_effort="high"`)
Multimodal Domain Analyst with REAL-TIME INCREMENTAL UPDATES & CHECKPOINTING.

Inputs (Automatically resolved via `da_evidence_tools.py`):
  1. `Config/Demand_Analysis/da_universal.json` (Universal Demand Analysis KB)
  2. Latest harvester run folder (`consolidated_components.json`, `business_blueprint.md`,
     `locator_dictionary.json`, `shots/*.jpg`)
  3. Pre-computed deterministic audit & mathematical proofs from `da_evidence_tools.py`

Real-Time Features:
  • Live console telemetry (`flush=True`) for every node, screenshot attachment,
    `@tool` call, and component completion with elapsed timing.
  • Incremental real-time file updates: writes and updates `APPLICATION_DOMAIN_MODEL.md`
    and `screen_domain_model.partial.json` immediately after Node 1 and after EVERY
    single component (`COMP_1`..`COMP_9`) in Node 2! You can keep `APPLICATION_DOMAIN_MODEL.md`
    open in your editor and watch each component specification appear live.
  • Automatic checkpoint resume: if interrupted, re-running `python da_domain_analyst.py`
    resumes from the exact component where it left off (set `FORCE_REANALYZE=1` to start fresh).

Outputs (Saved in `<run_dir>/`):
  • `screen_domain_model.json` (Structured JSON Domain Model for Module 3)
  • `APPLICATION_DOMAIN_MODEL.md` (Human-readable Reverse-Engineered Functional Spec)
"""

import os
import time
import json
import base64
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, TypedDict

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from langgraph.graph import StateGraph, START, END

from da_evidence_tools import (
    load_universal_da_kb,
    find_latest_harvester_run_dir,
    DeterministicEvidenceEngine,
    build_langchain_evidence_tools,
)

load_dotenv()

MODEL_NAME = os.getenv("DA_ANALYST_MODEL", "gpt-5")
REASONING_EFFORT = os.getenv("DA_ANALYST_REASONING_EFFORT", "high")
FORCE_REANALYZE = os.getenv("FORCE_REANALYZE", "0").strip() == "1"


def log_rt(msg: str) -> None:
    """Prints a real-time timestamped log line with immediate stdout flush."""
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def build_llm(model_name: str = MODEL_NAME, reasoning_effort: str = REASONING_EFFORT) -> ChatOpenAI:
    """
    Builds the ChatOpenAI client.
    Note: OpenAI reasoning models (`gpt-5`, `o1`, `o3`, `o4-mini`) strictly require `temperature=1`
    when `reasoning_effort` is used (passing temperature=0 raises a 400 BadRequestError).
    Non-reasoning models (`gpt-4o`, `gpt-4.1`) use `temperature=0`.
    """
    is_reasoning_model = any(
        model_name.lower().startswith(prefix)
        for prefix in ("gpt-5", "o1", "o3", "o4")
    )
    if is_reasoning_model:
        return ChatOpenAI(
            model=model_name,
            temperature=1,
            reasoning_effort=reasoning_effort,
        )
    return ChatOpenAI(
        model=model_name,
        temperature=0,
    )


# =====================================================================
# 1. PYDANTIC SCHEMAS FOR STRICT STRUCTURED OUTPUT
# =====================================================================
class CausalEdgeSpec(BaseModel):
    upstream_component_id: str = Field(description="Source component ID, e.g., COMP_2, COMP_5, COMP_6, COMP_8")
    upstream_trigger_control: str = Field(description="Exact control or interaction in the upstream component that fires the transition")
    downstream_component_ids: List[str] = Field(description="Target component IDs that mount, filter, or synchronize")
    synchronization_physics: str = Field(description="Exact data/context propagation rule (e.g. Store Count == Pagination Total, Breadcrumb Entity Sync, Promo Date Window)")


class MacroCausalArchitecture(BaseModel):
    executive_purpose: str = Field(description="Comprehensive domain summary of what this Demand Analysis screen does for retail demand planners")
    layer_1_to_5_topology_summary: str = Field(description="How the 5 causal layers interact from Global Navigation & Filter Sidebar down to Sub-Downstream Event Details")
    causal_edges: List[CausalEdgeSpec] = Field(description="All causal edges connecting COMP_1 through COMP_9")
    global_invariants_applicable: List[str] = Field(description="List of proven universal laws (LAW_01..LAW_07) and how they bind components together on this screen")


class ControlFunctionalSpec(BaseModel):
    control_id_or_label: str = Field(description="Control ID (e.g. COMP_2.6, COMP_5.2) or exact column/waterfall label")
    ui_pattern: str = Field(description="UI pattern: e.g., Single-Open Waterfall Accordion, Dual-Condition Column Filter Modal, Inline Override Cell, Batch-Commit Multiselect")
    business_purpose: str = Field(description="What this control/column means in Demand Analysis business terms")
    expected_interaction_behavior: str = Field(description="Exact expected UI & data state change when interacted with")


class ComponentDomainSpecification(BaseModel):
    component_id: str = Field(description="Component ID, e.g., COMP_1 .. COMP_9")
    verbatim_title: str = Field(description="Exact component title from the blueprint")
    archetype_id: str = Field(description="Assigned structural archetype ID")
    assigned_layer: int = Field(description="Causal layer (1 to 5)")
    mounted_via: str = Field(description="How this component mounts in the workspace")
    functional_role_in_workflow: str = Field(description="Detailed explanation of this component's role in the planner's workflow")
    visual_and_dom_observations: List[str] = Field(description="Specific visual insights verified from the attached component/popup screenshots and DOM audit")
    key_controls_and_columns: List[ControlFunctionalSpec] = Field(description="Detailed specification of controls, waterfalls, or audited grid columns/measures")
    governing_mathematical_and_causal_laws: List[str] = Field(description="Exact mathematical formulas, rollup physics, horizon split rules, or filter invariants governing this component")
    applicable_test_template_ids: List[str] = Field(description="Applicable canonical test template IDs from the Universal KB (e.g. TPL_GFILTER_01, TPL_EGRID_05, TPL_TGRID_02)")
    edge_cases_and_guardrails: List[str] = Field(description="Crucial QA guardrails (e.g. use Reset not Clear in column filter modal; only Override rows are editable in >= T_split)")


# =====================================================================
# 2. LANGGRAPH STATE DEFINITION
# =====================================================================
class DomainAnalystGraphState(TypedDict):
    run_dir: str
    universal_kb: Dict[str, Any]
    evidence_report: Dict[str, Any]
    ordered_component_ids: List[str]
    macro_architecture: Optional[Dict[str, Any]]
    component_specs: Dict[str, Dict[str, Any]]
    domain_model_json_path: str
    domain_model_md_path: str


# =====================================================================
# 3. MULTIMODAL IMAGE ENCODING & REAL-TIME COMPILER HELPERS
# =====================================================================
def encode_image_to_data_url(img_path: Path) -> Optional[str]:
    """Reads a local JPEG/PNG screenshot and returns a base64 data URL."""
    if not img_path or not img_path.exists():
        return None
    ext = img_path.suffix.lower().lstrip(".")
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else "image/png"
    b64 = base64.b64encode(img_path.read_bytes()).decode("utf-8")
    return f"data:{mime};base64,{b64}"


def collect_component_screenshots(run_dir: Path, comp_audit: Dict[str, Any], max_images: int = 4) -> List[Path]:
    """Collects the main annotated component screenshot plus up to 3 representative popup/filter screenshots."""
    paths: List[Path] = []
    main_shot = comp_audit.get("annotated_screenshot")
    if main_shot:
        p = run_dir / main_shot
        if p.exists():
            paths.append(p)

    wf = comp_audit.get("multi_dimension_waterfalls") or {}
    for dim_entries in wf.values():
        for entry in dim_entries:
            sp = entry.get("screenshot")
            if sp and (run_dir / sp).exists() and (run_dir / sp) not in paths:
                paths.append(run_dir / sp)
            for rev in (entry.get("revealed_items") or []):
                for l3 in (rev.get("level_3_option_lists") or []):
                    l3_sp = l3.get("screenshot")
                    if l3_sp and (run_dir / l3_sp).exists() and (run_dir / l3_sp) not in paths:
                        paths.append(run_dir / l3_sp)

    ag = comp_audit.get("audited_grid") or {}
    for col in (ag.get("columns") or []):
        f_sp = col.get("filter_screenshot")
        if f_sp and (run_dir / f_sp).exists() and (run_dir / f_sp) not in paths:
            paths.append(run_dir / f_sp)

    rc = ag.get("right_click_drill_context_menu") or {}
    rc_sp = rc.get("screenshot")
    if rc_sp and (run_dir / rc_sp).exists() and (run_dir / rc_sp) not in paths:
        paths.append(run_dir / rc_sp)

    return paths[:max_images]


def render_domain_model_markdown(
    ev_report: Dict[str, Any],
    macro: Dict[str, Any],
    comp_specs: Dict[str, Dict[str, Any]],
    ordered_cids: List[str],
    is_partial: bool = False,
) -> str:
    """Renders `APPLICATION_DOMAIN_MODEL.md` (supports both live in-progress updates and final output)."""
    completed_count = len(comp_specs)
    total_count = len(ordered_cids)
    status_banner = (
        f"⏳ **REAL-TIME PROGRESS: {completed_count}/{total_count} Components Analyzed...**"
        if is_partial
        else f"✅ **COMPLETE: All {total_count}/{total_count} Components Analyzed**"
    )

    md_lines = [
        "# 🏛️ Application Domain Model & Reverse-Engineered Functional Specification",
        f"- **Status:** {status_banner}",
        f"- **Last Updated:** `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`",
        f"- **Target URL:** `{ev_report.get('url')}`",
        f"- **Universal DA Knowledge Base:** `{ev_report.get('universal_kb_id')}`",
        f"- **Total Components Analyzed:** `{completed_count} / {total_count}`\n",
        "---",
        "## 🌐 1. Executive Purpose & Macro 5-Layer Causal Architecture",
        f"{macro.get('executive_purpose', '_Pending Node 1 analysis..._')}\n",
        "### 🔗 Layer 1 -> Layer 5 Causal Topology Summary",
        f"{macro.get('layer_1_to_5_topology_summary', '_Pending Node 1 analysis..._')}\n",
        "### ⚡ Causal Dependency Graph (Upstream Trigger -> Downstream Synchronization)",
        "| Upstream Component | Trigger Control / Action | Downstream Component(s) | Synchronization & Data Physics |",
        "|:---|:---|:---|:---|",
    ]

    for edge in (macro.get("causal_edges") or []):
        downs = ", ".join(f"`{d}`" for d in (edge.get("downstream_component_ids") or []))
        md_lines.append(
            f"| **`{edge.get('upstream_component_id')}`** | `{edge.get('upstream_trigger_control')}` | "
            f"{downs} | {edge.get('synchronization_physics')} |"
        )

    md_lines.extend([
        "\n### 🛡️ Proven Screen-Wide Mathematical & Causal Invariants (`LAW_01` – `LAW_07`)",
    ])
    for law in (ev_report.get("proven_universal_laws") or []):
        md_lines.append(f"- **`{law['law_id']}`** (`{law['status']}`):")
        for ev in (law.get("empirical_evidence") or []):
            md_lines.append(f"  - {ev}")

    md_lines.extend([
        "\n---",
        "## 🧩 2. Component-by-Component Functional Specifications",
    ])

    for cid in ordered_cids:
        spec = comp_specs.get(cid)
        if not spec:
            md_lines.append(f"\n### ⏳ [{cid}] *(Analysis in progress...)*\n")
            continue

        md_lines.extend([
            f"\n### 📦 [{cid}] `{spec.get('verbatim_title')}` (`{spec.get('archetype_id')}` · Layer `{spec.get('assigned_layer')}`)",
            f"- **Mounted Via:** `{spec.get('mounted_via')}`",
            f"- **Functional Role in Planner Workflow:** {spec.get('functional_role_in_workflow')}\n",
            "#### 👁️ Visual & DOM Ground-Truth Observations",
        ])
        for obs in (spec.get("visual_and_dom_observations") or []):
            md_lines.append(f"- {obs}")

        md_lines.extend([
            "\n#### 🎛️ Key Controls, Waterfalls & Columns Specification",
            "| Control / Column / Measure | UI Pattern | Business Meaning | Expected Interaction & State Behavior |",
            "|:---|:---|:---|:---|",
        ])
        for ctrl in (spec.get("key_controls_and_columns") or []):
            md_lines.append(
                f"| **`{ctrl.get('control_id_or_label')}`** | `{ctrl.get('ui_pattern')}` | "
                f"{ctrl.get('business_purpose')} | {ctrl.get('expected_interaction_behavior')} |"
            )

        md_lines.append("\n#### 📐 Governing Mathematical & Causal Laws")
        for gl in (spec.get("governing_mathematical_and_causal_laws") or []):
            md_lines.append(f"- {gl}")

        md_lines.append("\n#### 🧪 Applicable Canonical Test Templates")
        for tpl in (spec.get("applicable_test_template_ids") or []):
            md_lines.append(f"- `{tpl}`")

        md_lines.append("\n#### ⚠️ QA Edge Cases & Automation Guardrails")
        for eg in (spec.get("edge_cases_and_guardrails") or []):
            md_lines.append(f"- {eg}")

        md_lines.append("\n---")

    return "\n".join(md_lines)


def save_realtime_domain_model_checkpoint(
    run_dir: Path,
    ev_report: Dict[str, Any],
    macro: Dict[str, Any],
    comp_specs: Dict[str, Dict[str, Any]],
    ordered_cids: List[str],
    is_partial: bool = True,
) -> None:
    """
    Writes real-time progress to both `screen_domain_model.partial.json` and
    `APPLICATION_DOMAIN_MODEL.md` after Node 1 and after every single component in Node 2.
    """
    payload = {
        "url": ev_report.get("url"),
        "universal_kb_id": ev_report.get("universal_kb_id"),
        "is_partial_checkpoint": is_partial,
        "completed_components_count": len(comp_specs),
        "total_components_count": len(ordered_cids),
        "macro_causal_architecture": macro,
        "proven_universal_laws": ev_report.get("proven_universal_laws"),
        "operator_driven_datatype_corrections": ev_report.get("operator_driven_datatype_corrections"),
        "components": {cid: comp_specs[cid] for cid in ordered_cids if cid in comp_specs},
    }

    partial_json_path = run_dir / "screen_domain_model.partial.json"
    partial_json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_path = run_dir / "APPLICATION_DOMAIN_MODEL.md"
    md_text = render_domain_model_markdown(ev_report, macro, comp_specs, ordered_cids, is_partial=is_partial)
    md_path.write_text(md_text, encoding="utf-8")


# =====================================================================
# 4. LANGGRAPH NODES (NODE 1, NODE 2, NODE 3)
# =====================================================================
async def node_1_macro_topology_architect(state: DomainAnalystGraphState) -> Dict[str, Any]:
    """
    Node 1: Synthesizes the Macro 5-Layer Causal Dependency Graph (DAG) across COMP_1..COMP_9
    using `shots/00_macro_sections.jpg`, the component inventory, and proven laws `LAW_01`..`LAW_07`.
    """
    run_dir = Path(state["run_dir"])
    ev_report = state["evidence_report"]
    ukb = state["universal_kb"]
    ordered_cids = state["ordered_component_ids"]

    # Check if we can resume from an existing real-time checkpoint
    partial_json_path = run_dir / "screen_domain_model.partial.json"
    if partial_json_path.exists() and not FORCE_REANALYZE:
        try:
            saved = json.loads(partial_json_path.read_text(encoding="utf-8"))
            if saved.get("macro_causal_architecture", {}).get("causal_edges"):
                macro_arch = saved["macro_causal_architecture"]
                log_rt(
                    f"♻️  [Node 1/3] Loaded Macro 5-Layer Causal Topology from real-time checkpoint "
                    f"({len(macro_arch.get('causal_edges', []))} causal edges)."
                )
                return {"macro_architecture": macro_arch}
        except Exception:
            pass

    log_rt("🏗️  [Node 1/3] Synthesizing Macro 5-Layer Causal Topology with `gpt-5`...")
    t0 = time.perf_counter()

    llm = build_llm().with_structured_output(MacroCausalArchitecture, strict=True)

    comp_overview = []
    for cid in ordered_cids:
        ca = ev_report["component_audits"][cid]
        comp_overview.append({
            "component_id": cid,
            "title": ca.get("title"),
            "category": ca.get("category"),
            "archetype_id": ca.get("archetype_id"),
            "assigned_layer": ca.get("assigned_layer"),
            "mounted_by_causal_action": ca.get("mounted_by_causal_action"),
            "static_context": ca.get("static_context"),
        })

    sys_prompt = (
        "You are a Principal Enterprise Demand Analysis (DA) Domain Architect.\n"
        "You are analyzing a harvested Demand Analysis web application workspace.\n"
        "Using the Universal DA Knowledge Base (`da_universal.json`), the pre-computed mathematical proofs "
        "(`LAW_01` through `LAW_07`), the 9 discovered components (`COMP_1`..`COMP_9`), and the Macro Overview Screenshot, "
        "construct the complete Macro 5-Layer Causal Architecture of this screen."
    )

    user_text = (
        f"### TARGET URL\n{ev_report.get('url')}\n\n"
        f"### UNIVERSAL CAUSAL TOPOLOGY MODEL\n"
        f"{json.dumps(ukb.get('1_universal_5_layer_causal_topology'), indent=2)}\n\n"
        f"### DISCOVERED COMPONENTS OVERVIEW (COMP_1..COMP_9)\n"
        f"{json.dumps(comp_overview, indent=2)}\n\n"
        f"### PRE-PROVEN UNIVERSAL MATHEMATICAL & CAUSAL LAWS (LAW_01..LAW_07)\n"
        f"{json.dumps(ev_report.get('proven_universal_laws'), indent=2)}\n"
    )

    content_blocks: List[Dict[str, Any]] = [{"type": "text", "text": user_text}]
    macro_shot = run_dir / "shots" / "00_macro_sections.jpg"
    data_url = encode_image_to_data_url(macro_shot)
    if data_url:
        log_rt(f"   📸 Attached macro screenshot: {macro_shot.name}")
        content_blocks.append({
            "type": "image_url",
            "image_url": {"url": data_url, "detail": "high"},
        })

    res: MacroCausalArchitecture = await llm.ainvoke([
        SystemMessage(content=sys_prompt),
        HumanMessage(content=content_blocks),
    ])

    macro_dict = res.model_dump()
    elapsed = time.perf_counter() - t0
    log_rt(
        f"   ✅ [Node 1/3 Complete in {elapsed:.1f}s] Mapped {len(macro_dict['causal_edges'])} causal edges across Layers 1–5."
    )
    for edge in macro_dict["causal_edges"]:
        log_rt(
            f"      🔗 {edge['upstream_component_id']} ({edge['upstream_trigger_control']}) "
            f"──► {edge['downstream_component_ids']}"
        )

    # Write immediate real-time update to disk!
    save_realtime_domain_model_checkpoint(
        run_dir=run_dir,
        ev_report=ev_report,
        macro=macro_dict,
        comp_specs={},
        ordered_cids=ordered_cids,
        is_partial=True,
    )
    log_rt(f"   💾 [Real-Time Update] Initialized `{run_dir / 'APPLICATION_DOMAIN_MODEL.md'}` with Macro Architecture.")

    return {"macro_architecture": macro_dict}


async def node_2_per_component_multimodal_analyst(state: DomainAnalystGraphState) -> Dict[str, Any]:
    """
    Node 2: Iterates through COMP_1..COMP_9 one component at a time so no component is truncated.
    For each component:
      1. Passes the deterministic audit slice, Universal Archetype SOP, and up to 4 screenshots.
      2. Allows `gpt-5` to invoke deterministic evidence tools (`da_evidence_tools.py`) if it needs
         additional stitched rows, custom math checks, or verified locators.
      3. Produces a strict `ComponentDomainSpecification` and immediately updates
         `APPLICATION_DOMAIN_MODEL.md` and `screen_domain_model.partial.json` in real time!
    """
    run_dir = Path(state["run_dir"])
    ev_report = state["evidence_report"]
    ukb = state["universal_kb"]
    ordered_cids = state["ordered_component_ids"]
    macro_arch = state.get("macro_architecture") or {}

    engine = DeterministicEvidenceEngine(run_dir=run_dir)
    tools = build_langchain_evidence_tools(engine)
    tools_by_name = {t.name: t for t in tools}

    llm_with_tools = build_llm().bind_tools(tools)
    llm_structured = build_llm().with_structured_output(ComponentDomainSpecification, strict=True)

    component_specs: Dict[str, Dict[str, Any]] = {}

    # Load any already-completed components from real-time checkpoint
    partial_json_path = run_dir / "screen_domain_model.partial.json"
    if partial_json_path.exists() and not FORCE_REANALYZE:
        try:
            saved = json.loads(partial_json_path.read_text(encoding="utf-8"))
            saved_comps = saved.get("components") or {}
            if saved_comps:
                component_specs.update(saved_comps)
                log_rt(
                    f"♻️  [Node 2/3] Loaded {len(component_specs)}/{len(ordered_cids)} previously analyzed components "
                    f"from real-time checkpoint: {list(component_specs.keys())}"
                )
        except Exception:
            pass

    archetype_catalog = ukb.get("3_component_archetype_catalog_and_test_templates") or {}
    visual_physics = ukb.get("2_visual_and_dom_ground_truth_physics") or {}

    for idx, cid in enumerate(ordered_cids, start=1):
        comp_audit = ev_report["component_audits"][cid]
        arch_id = comp_audit.get("archetype_id", "")
        arch_kb = archetype_catalog.get(arch_id) or {}

        if cid in component_specs:
            log_rt(f"⏭️  [Node 2/3 · {idx}/{len(ordered_cids)}] Skipping [{cid}] '{comp_audit.get('title')}' (already in checkpoint).")
            continue

        t_comp_start = time.perf_counter()
        shots = collect_component_screenshots(run_dir, comp_audit, max_images=4)
        shot_names = [p.name for p in shots]
        log_rt(
            f"🔎 [Node 2/3 · {idx}/{len(ordered_cids)}] Analyzing [{cid}] '{comp_audit.get('title')}' "
            f"({arch_id}) with {len(shots)} screenshot(s): {shot_names}..."
        )

        comp_blueprint_slice = ""
        bp_marker = f"### 📦 [{cid}]"
        if bp_marker in engine.blueprint_md:
            after_marker = engine.blueprint_md.split(bp_marker, 1)[1]
            comp_blueprint_slice = bp_marker + after_marker.split("\n### 📦 [COMP_", 1)[0]

        sys_prompt = (
            "You are a Senior Multimodal Demand Analysis Domain Analyst.\n"
            f"You are performing a deep-dive functional and visual analysis of component `{cid}` "
            f"(`{comp_audit.get('title')}`, Archetype `{arch_id}`).\n"
            "You have access to deterministic evidence tools (`get_audited_component_profile`, "
            "`query_component_stitched_rows`, `get_proven_universal_laws`, `lookup_verified_locators_for_component`, "
            "`evaluate_custom_row_or_column_math`).\n"
            "1. First, call any tool if you want to inspect additional stitched rows, verify row/column math, "
            "or check specific locators.\n"
            "2. Carefully inspect the attached component and popup screenshots alongside the operator-verified "
            "column datatypes, waterfall hierarchies, and proven mathematical laws.\n"
            "3. Never trust naive header names over operator-verified datatypes (e.g., if `Ad Rtl` has string "
            "operators `Contains, Begins with`, it is `STRING_TEXT`; if `Buy $` or `Get Pts` has numeric operators, "
            "it is `NUMERIC_INT_OR_DEC`).\n"
            "4. For Temporal Matrix Grids (`Weekly Summary`), strictly enforce `T_split = 11/15/2026` and ensure "
            "only `User Baseline Override` and `User Incremental Override` are marked inline-editable in future columns."
        )

        user_prompt = (
            f"### 1. DETERMINISTIC COMPONENT AUDIT FOR `{cid}`\n"
            f"{json.dumps(comp_audit, indent=2)}\n\n"
            f"### 2. UNIVERSAL ARCHETYPE RULES & CANONICAL TEST TEMPLATES (`{arch_id}`)\n"
            f"{json.dumps(arch_kb, indent=2)}\n\n"
            f"### 3. UNIVERSAL VISUAL & DOM GROUND-TRUTH PHYSICS\n"
            f"{json.dumps(visual_physics, indent=2)}\n\n"
            f"### 4. PROVEN SCREEN-WIDE LAWS (`LAW_01`..`LAW_07`)\n"
            f"{json.dumps(ev_report.get('proven_universal_laws'), indent=2)}\n\n"
            f"### 5. RAW BLUEPRINT SECTION FOR `{cid}`\n"
            f"{comp_blueprint_slice[:14000]}\n"
        )

        human_content: List[Dict[str, Any]] = [{"type": "text", "text": user_prompt}]
        for sp in shots:
            d_url = encode_image_to_data_url(sp)
            if d_url:
                human_content.append({
                    "type": "image_url",
                    "image_url": {"url": d_url, "detail": "high"},
                })

        messages: List[Any] = [
            SystemMessage(content=sys_prompt),
            HumanMessage(content=human_content),
        ]

        # Allow up to 2 rounds of optional deterministic tool calls
        for round_idx in range(2):
            log_rt(f"   🤖 [{cid}] Calling `gpt-5` reasoning pass (round {round_idx + 1})...")
            ai_msg = await llm_with_tools.ainvoke(messages)
            messages.append(ai_msg)
            if not getattr(ai_msg, "tool_calls", None):
                break
            for tc in ai_msg.tool_calls:
                t_name = tc["name"]
                t_args = tc["args"]
                log_rt(f"   🔧 [{cid} · Tool Call] {t_name}({json.dumps(t_args)})")
                tool_fn = tools_by_name.get(t_name)
                if tool_fn:
                    tool_out = tool_fn.invoke(t_args)
                else:
                    tool_out = f"Unknown tool: {t_name}"
                messages.append(ToolMessage(content=str(tool_out), tool_call_id=tc["id"]))

        # Final strict structured output pass for this component
        log_rt(f"   📐 [{cid}] Compiling strict `ComponentDomainSpecification`...")
        messages.append(
            HumanMessage(
                content=(
                    f"Now synthesize the complete, untruncated `ComponentDomainSpecification` for `{cid}` "
                    f"(`{comp_audit.get('title')}`). Include all discovered controls, waterfalls, or columns, "
                    "exact visual observations from the screenshots, governing mathematical laws, and applicable "
                    "canonical test template IDs."
                )
            )
        )
        spec_obj: ComponentDomainSpecification = await llm_structured.ainvoke(messages)
        spec_dict = spec_obj.model_dump()
        component_specs[cid] = spec_dict

        comp_elapsed = time.perf_counter() - t_comp_start
        log_rt(
            f"   ✅ [{cid} Complete in {comp_elapsed:.1f}s] "
            f"Cataloged {len(spec_dict['key_controls_and_columns'])} controls/columns | "
            f"{len(spec_dict['governing_mathematical_and_causal_laws'])} laws | "
            f"Templates: {spec_dict['applicable_test_template_ids']}"
        )

        # Save real-time incremental checkpoint & update APPLICATION_DOMAIN_MODEL.md immediately!
        save_realtime_domain_model_checkpoint(
            run_dir=run_dir,
            ev_report=ev_report,
            macro=macro_arch,
            comp_specs=component_specs,
            ordered_cids=ordered_cids,
            is_partial=(len(component_specs) < len(ordered_cids)),
        )
        log_rt(
            f"   💾 [Real-Time Update] Updated `APPLICATION_DOMAIN_MODEL.md` & `screen_domain_model.partial.json` "
            f"({len(component_specs)}/{len(ordered_cids)} components written)."
        )

    return {"component_specs": component_specs}


async def node_3_domain_model_compiler(state: DomainAnalystGraphState) -> Dict[str, Any]:
    """
    Node 3: Finalizes `screen_domain_model.json` and `APPLICATION_DOMAIN_MODEL.md`
    inside `state["run_dir"]`.
    """
    run_dir = Path(state["run_dir"])
    ev_report = state["evidence_report"]
    macro = state["macro_architecture"] or {}
    comp_specs = state["component_specs"] or {}
    ordered_cids = state["ordered_component_ids"]

    domain_model_payload = {
        "url": ev_report.get("url"),
        "universal_kb_id": ev_report.get("universal_kb_id"),
        "completed_at": datetime.now().isoformat(),
        "macro_causal_architecture": macro,
        "proven_universal_laws": ev_report.get("proven_universal_laws"),
        "operator_driven_datatype_corrections": ev_report.get("operator_driven_datatype_corrections"),
        "components": {cid: comp_specs[cid] for cid in ordered_cids if cid in comp_specs},
    }

    json_path = run_dir / "screen_domain_model.json"
    md_path = run_dir / "APPLICATION_DOMAIN_MODEL.md"

    json_path.write_text(json.dumps(domain_model_payload, indent=2), encoding="utf-8")
    md_text = render_domain_model_markdown(ev_report, macro, comp_specs, ordered_cids, is_partial=False)
    md_path.write_text(md_text, encoding="utf-8")

    log_rt(f"🎉 [Node 3/3] Finalized `{json_path.name}` and `{md_path.name}`!")

    return {
        "domain_model_json_path": str(json_path),
        "domain_model_md_path": str(md_path),
    }


def build_domain_analyst_graph():
    builder = StateGraph(DomainAnalystGraphState)
    builder.add_node("node_1_macro_topology_architect", node_1_macro_topology_architect)
    builder.add_node("node_2_per_component_multimodal_analyst", node_2_per_component_multimodal_analyst)
    builder.add_node("node_3_domain_model_compiler", node_3_domain_model_compiler)

    builder.add_edge(START, "node_1_macro_topology_architect")
    builder.add_edge("node_1_macro_topology_architect", "node_2_per_component_multimodal_analyst")
    builder.add_edge("node_2_per_component_multimodal_analyst", "node_3_domain_model_compiler")
    builder.add_edge("node_3_domain_model_compiler", END)
    return builder.compile()


async def main():
    run_dir_env = os.getenv("HARVESTER_RUN_DIR", "").strip()
    run_dir = Path(run_dir_env) if run_dir_env else find_latest_harvester_run_dir()

    print("\n" + "═" * 88, flush=True)
    log_rt(f"🧠 STARTING MODULE 2: MULTIMODAL DOMAIN ANALYST AGENT ({MODEL_NAME}) ON: {run_dir}")
    print("═" * 88, flush=True)

    # Step 1: Run deterministic evidence engine & save report via `save_evidence_report()`
    engine = DeterministicEvidenceEngine(run_dir=run_dir)
    ev_json_path, ev_md_path = engine.save_evidence_report()
    evidence_report = json.loads(ev_json_path.read_text(encoding="utf-8"))
    universal_kb = load_universal_da_kb()

    log_rt(
        f"🔬 [Pre-Check] Loaded Deterministic Evidence Audit ({evidence_report['total_components_audited']} components, "
        f"{evidence_report['datatype_corrections_count']} operator-driven datatype corrections)."
    )

    graph = build_domain_analyst_graph()
    initial_state: DomainAnalystGraphState = {
        "run_dir": str(run_dir),
        "universal_kb": universal_kb,
        "evidence_report": evidence_report,
        "ordered_component_ids": engine.ordered_cids,
        "macro_architecture": None,
        "component_specs": {},
        "domain_model_json_path": "",
        "domain_model_md_path": "",
    }

    final_state = await graph.ainvoke(initial_state)

    print("\n" + "═" * 88, flush=True)
    log_rt("✅ MODULE 2 COMPLETE: APPLICATION DOMAIN MODEL GENERATED")
    print("═" * 88, flush=True)
    print(f"  📄 Structured Domain Model JSON: {final_state['domain_model_json_path']}", flush=True)
    print(f"  📘 Functional Specification MD:  {final_state['domain_model_md_path']}", flush=True)
    print("═" * 88 + "\n", flush=True)


if __name__ == "__main__":
    asyncio.run(main())

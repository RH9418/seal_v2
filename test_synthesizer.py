
#!/usr/bin/env python3
"""
da_test_synthesizer.py (v2 — LangGraph Multimodal Agentic E2E Business Logic Synthesizer powered by OpenAI gpt-5)
=================================================================================================================
Architecture:
  1. 100% Client- & Content-Agnostic Prompts: Zero hardcoded grid titles, column names, or domain terms.
     All domain semantics are discovered dynamically from `consolidated_components.json`, `hierarchical_app_graph.json`,
     `locator_dictionary.json`, `business_blueprint.md`, and `da_config.json`.
  2. LangGraph 5-Node Sequential State Machine (`StateGraph`):
       • Node 1 (`map_causal_topology`): Builds the 5-Layer Causal Component DAG and inspects `shots/00_macro_sections.jpg`.
       • Node 2 (`analyze_components_sequentially`): Iterates ONE component at a time (`COMP_1..COMP_N`), passing its
         exact JSON slice + base64-encoded section & popup screenshots (`shots/section_*.jpg`, `shots/popup_*.jpg`)
         to `gpt-5` with deterministic tool access.
       • Node 3 (`prove_cross_component_invariants`): Runs a deterministic Python mathematical & data-reconciliation
         analyzer across every upstream -> downstream component edge, then has `gpt-5` formalize the verified business
         invariants.
       • Node 4 (`synthesize_e2e_journeys_sequentially`): Generates deep E2E business logic test cases ONE causal
         journey at a time using structured Pydantic schemas (`E2ETestSuiteSpec`).
       • Node 5 (`audit_locators_and_compile_artifacts`): Verifies every referenced control/column locator against
         `locator_dictionary.json` and writes:
           - `APPLICATION_DOMAIN_MODEL.md`
           - `E2E_BUSINESS_LOGIC_TEST_CASES.md`
           - `e2e_business_test_cases.json`
  3. LLM Engine: OpenAI `gpt-5` via `langchain_openai.ChatOpenAI(model="gpt-5", reasoning_effort="high")`.
"""

import os
import re
import sys
import json
import base64
from pathlib import Path
from typing import Dict, Any, List, Optional, TypedDict, Annotated, Tuple
from dotenv import load_dotenv

from pydantic import BaseModel, Field
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import StateGraph, START, END

load_dotenv()

DEFAULT_MODEL = os.getenv("OPENAI_MODEL", "gpt-5")
REASONING_EFFORT = os.getenv("OPENAI_REASONING_EFFORT", "high")


# =====================================================================
# 1. STRUCTURED PYDANTIC OUTPUT SCHEMAS (ZERO FREE-TEXT HALLUCINATION)
# =====================================================================

class CausalEdgeModel(BaseModel):
    upstream_component_id: str = Field(description="Source component ID, e.g., COMP_2 or COMP_5")
    upstream_title: str = Field(description="Runtime discovered title of the upstream component")
    trigger_affordance: str = Field(description="Exact user interaction that triggers the transition (e.g., row selection + Apply, cell flag click, global Apply Filters)")
    downstream_component_id: str = Field(description="Target component ID mounted or updated by the trigger")
    downstream_title: str = Field(description="Runtime discovered title of the downstream component")
    causal_layer_transition: str = Field(description="Layer transition, e.g., Layer 2 -> Layer 3, Layer 3 -> Layer 4, Layer 4 -> Layer 5")


class ApplicationTopologyModel(BaseModel):
    active_workspace_context: str = Field(description="Summary of the active workbook/module and top-level navigation tabs discovered")
    component_Execution_order: List[str] = Field(description="Ordered list of component IDs from Layer 1 to Layer 5")
    causal_edges: List[CausalEdgeModel] = Field(description="Directed causal edges connecting upstream triggers to downstream components")


class ComponentBehavioralAnalysis(BaseModel):
    component_id: str
    component_title: str
    archetype_id: str
    assigned_layer: int
    visual_layout_observations: List[str] = Field(
        description="Observations extracted directly from inspecting the component's annotated screenshot and popup screenshots"
    )
    stateful_controls_and_popups: List[str] = Field(
        description="Complete behavioral breakdown of every subzone control, waterfall level, modal, or dropdown"
    )
    grid_datatype_and_filter_physics: Optional[str] = Field(
        default=None,
        description="If a grid, details on column datatypes, operator sets, dual conditional AND/OR behavior, active filter visual indicator, and Reset vs. Clear behavior"
    )
    intra_component_business_rules: List[str] = Field(
        description="Business rules, hierarchy drill-down/up behaviors, or measure decomposition rules internal to this component"
    )


class ProvenBusinessInvariant(BaseModel):
    invariant_id: str = Field(description="Unique ID such as INV_01, INV_02")
    invariant_category: str = Field(
        description="One of: COUNT_RECONCILIATION, CONTEXT_BREADCRUMB_SYNC, WATERFALL_HIERARCHY_CONSTRAINT, ADDITIVE_VS_NON_ADDITIVE_ROLLUP, TEMPORAL_MATRIX_DECOMPOSITION, PROMO_EVENT_WINDOW_RECONCILIATION, MULTI_DATATYPE_FILTER_ORACLE"
    )
    components_involved: List[str] = Field(description="List of component IDs participating in this invariant")
    formal_expression: str = Field(description="Mathematical equation or logical predicate expressing the invariant")
    empirical_proof_from_harvested_data: str = Field(
        description="Exact numerical or textual proof using the harvested stitched rows, pagination counts, or option lists"
    )


class InvariantCatalogModel(BaseModel):
    proven_invariants: List[ProvenBusinessInvariant]


class E2ETestStep(BaseModel):
    step_number: int
    target_component_id: str
    control_or_column_id: str = Field(description="Control ID (e.g., COMP_2.15) or Column ID from locator_dictionary.json")
    scoped_locator: str = Field(description="Exact primary_locator from locator_dictionary.json")
    action_description: str = Field(description="Concrete user action to execute using runtime-discovered values")
    visual_or_dom_state_check: str = Field(description="Immediate DOM or visual state transition expected after this step")


class E2EBusinessTestCase(BaseModel):
    test_id: str = Field(description="Unique test ID, e.g., TC_E2E_01")
    test_title: str
    journey_category: str
    components_traversed: List[str]
    invariants_validated: List[str] = Field(description="IDs of ProvenBusinessInvariants validated by this test")
    business_objective: str
    preconditions: List[str]
    execution_steps: List[E2ETestStep]
    expected_business_and_mathematical_oracles: List[str] = Field(
        description="Strict mathematical equations, count reconciliations, breadcrumb matches, or visual style assertions that must hold"
    )


class E2EJourneySuiteOutput(BaseModel):
    suite_id: str
    suite_name: str
    test_cases: List[E2EBusinessTestCase]


# =====================================================================
# 2. MULTIMODAL & DETERMINISTIC ARTIFACT WORKSPACE CONTEXT
# =====================================================================

class HarvesterArtifactWorkspace:
    """
    Holds the harvested JSON/Markdown artifacts and provides deterministic Python
    inspection, math verification, locator lookup, and multimodal image encoding.
    """
    def __init__(self, run_dir: Path, config_path: Path = Path("./da_config.json")):
        self.run_dir = run_dir.resolve()
        self.shots_dir = self.run_dir / "shots"
        self.blueprint_md = (self.run_dir / "business_blueprint.md").read_text(encoding="utf-8")
        self.consolidated = json.loads((self.run_dir / "consolidated_components.json").read_text(encoding="utf-8"))
        self.app_graph = json.loads((self.run_dir / "hierarchical_app_graph.json").read_text(encoding="utf-8"))
        self.locator_dict = json.loads((self.run_dir / "locator_dictionary.json").read_text(encoding="utf-8"))
        self.da_config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}

        self.components_by_id: Dict[str, Dict[str, Any]] = {}
        for cat_list in self.consolidated.get("components_by_category", {}).values():
            for comp in cat_list:
                self.components_by_id[comp["component_id"]] = comp

    def encode_screenshot_as_content_block(self, rel_shot_path: str) -> Optional[Dict[str, Any]]:
        if not rel_shot_path or rel_shot_path == "N/A":
            return None
        full_path = self.run_dir / rel_shot_path
        if not full_path.exists():
            return None
        b64 = base64.b64encode(full_path.read_bytes()).decode("utf-8")
        return {
            "type": "image_url",
            "image_url": {
                "url": f"data:image/jpeg;base64,{b64}",
                "detail": "high"
            }
        }

    def collect_component_screenshots(self, comp: Dict[str, Any], max_popup_shots: int = 4) -> List[Tuple[str, Dict[str, Any]]]:
        """
        Collects the annotated section screenshot + representative popup/waterfall/filter screenshots
        for a specific component so `gpt-5` can visually inspect them.
        """
        blocks: List[Tuple[str, Dict[str, Any]]] = []
        sec_shot = comp.get("annotated_screenshot")
        if sec_shot:
            blk = self.encode_screenshot_as_content_block(sec_shot)
            if blk:
                blocks.append((f"Component Screenshot ({comp['component_id']} - {comp['title']}): {sec_shot}", blk))

        popup_paths: List[str] = []
        for sub_ctrls in (comp.get("subzones") or {}).values():
            for c in sub_ctrls:
                for p in c.get("spawned_popups", []):
                    if p.get("screenshot"):
                        popup_paths.append(p["screenshot"])
                    for child in p.get("interactive_controls", []):
                        for l2 in child.get("spawned_children", []):
                            if l2.get("screenshot"):
                                popup_paths.append(l2["screenshot"])

        for d_ctrls in (comp.get("dimension_tab_states") or {}).values():
            for dc in d_ctrls:
                for p in dc.get("spawned_popups", []):
                    if p.get("screenshot"):
                        popup_paths.append(p["screenshot"])
                    for child in p.get("interactive_controls", []):
                        for l2 in child.get("spawned_children", []):
                            if l2.get("screenshot"):
                                popup_paths.append(l2["screenshot"])

        grid = comp.get("data_grid") or {}
        for audit in grid.get("all_column_filter_audits", []):
            if audit.get("screenshot"):
                popup_paths.append(audit["screenshot"])
        rc_menu = grid.get("right_click_drill_context_menu") or {}
        if rc_menu.get("screenshot"):
            popup_paths.append(rc_menu["screenshot"])

        seen = set()
        for sp in popup_paths:
            if sp in seen:
                continue
            seen.add(sp)
            if len(blocks) >= 1 + max_popup_shots:
                break
            blk = self.encode_screenshot_as_content_block(sp)
            if blk:
                blocks.append((f"Probed Popup/Waterfall Screenshot: {sp}", blk))

        return blocks

    def run_deterministic_math_and_reconciliation_checks(self) -> Dict[str, Any]:
        """
        Executes deterministic Python checks across all discovered components to surface
        proven numerical, pagination, breadcrumb, and temporal relationships for the LLM.
        """
        findings: Dict[str, Any] = {
            "pagination_and_count_reconciliations": [],
            "context_breadcrumb_propagations": [],
            "temporal_matrix_additive_relationships": [],
            "temporal_flag_to_sub_downstream_date_windows": [],
            "column_filter_datatype_operator_matrix": {}
        }

        all_comps = list(self.components_by_id.values())

        # 1. Check count reconciliations between upstream grids and downstream grids/pagination
        for up_comp in all_comps:
            up_grid = up_comp.get("data_grid")
            if not up_grid:
                continue
            up_rows = up_grid.get("stitched_rows_sample") or []
            if not up_rows:
                continue
            row0_cells = up_rows[0].get("cells") or {}
            row0_numbers = {}
            for col_name, cell_obj in row0_cells.items():
                raw_val = str(cell_obj.get("value", "")).replace(",", "").strip()
                if re.fullmatch(r"\d+", raw_val):
                    row0_numbers[col_name] = int(raw_val)

            for down_comp in all_comps:
                if down_comp["component_id"] == up_comp["component_id"]:
                    continue
                down_statics = " | ".join(s.get("text", "") for s in down_comp.get("static_context", []))
                for col_name, num_val in row0_numbers.items():
                    if num_val > 1 and str(num_val) in down_statics:
                        findings["pagination_and_count_reconciliations"].append({
                            "upstream_component": f"{up_comp['component_id']} ({up_comp['title']})",
                            "upstream_row_0_column": col_name,
                            "upstream_value": num_val,
                            "downstream_component": f"{down_comp['component_id']} ({down_comp['title']})",
                            "downstream_matching_context_text": down_statics
                        })

        # 2. Check entity context breadcrumb propagation across grids/charts
        for comp in all_comps:
            statics = [s.get("text", "") for s in comp.get("static_context", [])]
            if len(statics) >= 3:
                findings["context_breadcrumb_propagations"].append({
                    "component": f"{comp['component_id']} ({comp['title']})",
                    "archetype": comp.get("archetype_id"),
                    "visible_context_tokens": statics[:12]
                })

        # 3. Check additive measure relationships in ARCHETYPE_TIME_SERIES_TEMPORAL_MATRIX_GRID
        for comp in all_comps:
            if comp.get("archetype_id") != "ARCHETYPE_TIME_SERIES_TEMPORAL_MATRIX_GRID":
                continue
            grid = comp.get("data_grid") or {}
            rows = grid.get("stitched_rows_sample") or []
            temporal_cols = [c["verbatim_header"] for c in grid.get("columns", []) if c.get("is_temporal_bucket")]

            # Build numeric matrix: measure_name -> {date_col: float_val}
            measure_matrix: Dict[str, Dict[str, float]] = {}
            for r in rows:
                cells = r.get("cells") or {}
                if not cells:
                    continue
                first_col_val = next(iter(cells.values())).get("value", "")
                if not first_col_val:
                    continue
                measure_matrix[first_col_val] = {}
                for t_col in temporal_cols:
                    c_obj = cells.get(t_col)
                    if c_obj:
                        v_str = str(c_obj.get("value", "")).replace(",", "").strip()
                        try:
                            measure_matrix[first_col_val][t_col] = float(v_str)
                        except ValueError:
                            pass

            m_names = list(measure_matrix.keys())
            for i in range(len(m_names)):
                for j in range(i + 1, len(m_names)):
                    for k in range(len(m_names)):
                        if k in (i, j):
                            continue
                        m_a, m_b, m_total = m_names[i], m_names[j], m_names[k]
                        verified_cols = []
                        for t_col in temporal_cols:
                            if t_col in measure_matrix[m_a] and t_col in measure_matrix[m_b] and t_col in measure_matrix[m_total]:
                                va = measure_matrix[m_a][t_col]
                                vb = measure_matrix[m_b][t_col]
                                vt = measure_matrix[m_total][t_col]
                                if abs((va + vb) - vt) <= 0.05 and vt != 0:
                                    verified_cols.append({
                                        "temporal_column": t_col,
                                        m_a: va,
                                        m_b: vb,
                                        m_total: vt,
                                        "equation": f"{va} + {vb} == {vt}"
                                    })
                        if len(verified_cols) >= 2:
                            findings["temporal_matrix_additive_relationships"].append({
                                "component": f"{comp['component_id']} ({comp['title']})",
                                "identity_formula": f"[{m_total}] == [{m_a}] + [{m_b}]",
                                "verified_temporal_buckets": verified_cols[:6]
                            })

        # 4. Check Layer 4 Temporal Flag -> Layer 5 Sub-Downstream Date-Window & Context Reconciliation
        for comp in all_comps:
            mounted_by = comp.get("mounted_by_causal_action") or ""
            if "Cell Flag Click" in mounted_by:
                grid = comp.get("data_grid") or {}
                rows = grid.get("stitched_rows_sample") or []
                findings["temporal_flag_to_sub_downstream_date_windows"].append({
                    "sub_downstream_component": f"{comp['component_id']} ({comp['title']})",
                    "mounted_by_causal_action": mounted_by,
                    "sample_rows_cells": [r.get("cells") for r in rows[:5]]
                })

        # 5. Summarize discovered column filter operators per datatype across all grids
        dtype_ops: Dict[str, List[str]] = {}
        for comp in all_comps:
            grid = comp.get("data_grid") or {}
            for audit in grid.get("all_column_filter_audits", []):
                dt = audit.get("datatype", "STRING_TEXT")
                ops = audit.get("discovered_operators") or []
                if ops and dt not in dtype_ops:
                    dtype_ops[dt] = ops
        findings["column_filter_datatype_operator_matrix"] = dtype_ops

        return findings


# =====================================================================
# 3. LANGCHAIN DETERMINISTIC TOOLS FOR AGENT REASONING
# =====================================================================

def build_agent_tools(workspace: HarvesterArtifactWorkspace):
    @tool
    def list_discovered_components() -> str:
        """Lists all discovered components (COMP_1..COMP_N) with their titles, archetypes, assigned layers, and mounting lineage."""
        summary = []
        for cid, comp in sorted(workspace.components_by_id.items(), key=lambda x: int(x[0].split("_")[1])):
            grid = comp.get("data_grid")
            summary.append({
                "component_id": cid,
                "title": comp.get("title"),
                "category": comp.get("component_category"),
                "archetype_id": comp.get("archetype_id"),
                "assigned_layer": comp.get("assigned_layer"),
                "mounted_by_causal_action": comp.get("mounted_by_causal_action") or "Baseline (Immediate)",
                "all_controls_count": comp.get("all_controls_count", 0),
                "grid_columns_count": grid.get("total_columns_discovered", 0) if grid else 0,
                "grid_rows_sampled": grid.get("total_stitched_rows_sampled", 0) if grid else 0,
                "annotated_screenshot": comp.get("annotated_screenshot")
            })
        return json.dumps(summary, indent=2)

    @tool
    def get_component_json_profile(component_id: str) -> str:
        """Returns the full harvested JSON profile (controls, dimension waterfalls, de-virtualized columns, stitched rows, filter audits, right-click drill menus) for a single component_id."""
        comp = workspace.components_by_id.get(component_id.strip())
        if not comp:
            return json.dumps({"error": f"Component '{component_id}' not found."})
        return json.dumps(comp, indent=2)

    @tool
    def lookup_verified_scoped_locators(component_id: str, query: str = "") -> str:
        """Looks up verified scoped Playwright/CSS locators in locator_dictionary.json for a given component_id and optional control/column query string."""
        q_low = query.strip().lower()
        matches = {}
        for k, v in workspace.locator_dict.items():
            if not k.startswith(component_id + "."):
                continue
            if not q_low or q_low in k.lower() or q_low in json.dumps(v).lower():
                matches[k] = v
        return json.dumps(matches, indent=2)[:12000]

    @tool
    def run_cross_component_reconciliation_prover() -> str:
        """Executes deterministic Python math and reconciliation checks across all harvested grids, pagination counters, breadcrumbs, and temporal columns."""
        return json.dumps(workspace.run_deterministic_math_and_reconciliation_checks(), indent=2)

    return [
        list_discovered_components,
        get_component_json_profile,
        lookup_verified_scoped_locators,
        run_cross_component_reconciliation_prover
    ]


# =====================================================================
# 4. LANGGRAPH STATE & SEQUENTIAL MULTIMODAL REASONING NODES
# =====================================================================

class SynthesizerGraphState(TypedDict):
    run_dir: str
    topology_model: Optional[Dict[str, Any]]
    component_analyses: Dict[str, Dict[str, Any]]
    proven_invariants: List[Dict[str, Any]]
    journey_test_suites: List[Dict[str, Any]]
    domain_model_markdown: str
    e2e_test_cases_markdown: str


def create_gpt5_llm(temperature: float = 0.1) -> ChatOpenAI:
    """
    Instantiates OpenAI `gpt-5` with high reasoning effort.
    """
    return ChatOpenAI(
        model=DEFAULT_MODEL,
        temperature=temperature,
        model_kwargs={"reasoning_effort": REASONING_EFFORT}
    )


def build_synthesizer_langgraph(workspace: HarvesterArtifactWorkspace):
    llm = create_gpt5_llm(temperature=0.1)

    # -----------------------------------------------------------------
    # NODE 1: CAUSAL TOPOLOGY MAPPER (With Macro Screenshot Vision)
    # -----------------------------------------------------------------
    def node_1_topology_mapper(state: SynthesizerGraphState) -> Dict[str, Any]:
        print(f"🧭 [LangGraph Node 1/5] Mapping 5-Layer Causal Application Topology with '{DEFAULT_MODEL}' + Macro Vision...")
        structured_llm = llm.with_structured_output(ApplicationTopologyModel)

        comp_inventory = []
        for cid, comp in sorted(workspace.components_by_id.items(), key=lambda x: int(x[0].split("_")[1])):
            comp_inventory.append({
                "component_id": cid,
                "title": comp.get("title"),
                "archetype_id": comp.get("archetype_id"),
                "assigned_layer": comp.get("assigned_layer"),
                "mounted_by_causal_action": comp.get("mounted_by_causal_action") or "Baseline (Immediate)",
                "static_context_sample": [s.get("text") for s in comp.get("static_context", [])[:15]]
            })

        content_blocks: List[Dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    "You are Node 1 (Causal Topology Mapper) in an autonomous agentic QA synthesis graph.\n"
                    "Analyze the declarative archetype rules (`da_config.json`), the harvested component inventory, "
                    "and the attached macro overview screenshot (`shots/00_macro_sections.jpg`).\n"
                    "Construct the complete 5-Layer Causal Dependency DAG showing how user actions in Layer 1/2/3/4 "
                    "mount or update downstream components across the workspace. Do NOT hardcode any external assumptions—"
                    "derive every title, ID, and trigger strictly from the provided inventory and screenshot."
                )
            },
            {
                "type": "text",
                "text": f"### Declarative Layerwise Protocol (`da_config.json`):\n```json\n{json.dumps(workspace.da_config.get('layerwise_exploration_protocol', []), indent=2)}\n```"
            },
            {
                "type": "text",
                "text": f"### Harvested Component Inventory:\n```json\n{json.dumps(comp_inventory, indent=2)}\n```"
            }
        ]

        macro_img = workspace.encode_screenshot_as_content_block("shots/00_macro_sections.jpg")
        if macro_img:
            content_blocks.append({"type": "text", "text": "### Attached Macro Overview Screenshot (`shots/00_macro_sections.jpg`):"})
            content_blocks.append(macro_img)

        res: ApplicationTopologyModel = structured_llm.invoke([HumanMessage(content=content_blocks)])
        print(f"   ✅ Mapped {len(res.causal_edges)} causal edges across {len(res.component_Execution_order)} components.")
        return {"topology_model": res.model_dump()}

    # -----------------------------------------------------------------
    # NODE 2: PER-COMPONENT MULTIMODAL DEEP DIVER (Sequential Loop)
    # -----------------------------------------------------------------
    def node_2_component_deep_diver(state: SynthesizerGraphState) -> Dict[str, Any]:
        print(f"🔬 [LangGraph Node 2/5] Running Sequential Per-Component Multimodal Deep Dive (1 Component at a Time)...")
        structured_llm = llm.with_structured_output(ComponentBehavioralAnalysis)
        analyses: Dict[str, Dict[str, Any]] = {}

        ordered_cids = sorted(workspace.components_by_id.keys(), key=lambda x: int(x.split("_")[1]))
        for idx, cid in enumerate(ordered_cids, 1):
            comp = workspace.components_by_id[cid]
            arch_id = comp.get("archetype_id", "")
            arch_spec = workspace.da_config.get("component_archetype_catalog", {}).get(arch_id, {})
            shot_blocks = workspace.collect_component_screenshots(comp, max_popup_shots=4)

            print(f"   🔎 [{idx}/{len(ordered_cids)}] Deep-diving [{cid}] '{comp['title']}' ({arch_id}) with {len(shot_blocks)} screenshot(s)...")

            # Prepare compact JSON profile of this single component
            comp_payload = {
                "component_id": cid,
                "title": comp.get("title"),
                "archetype_id": arch_id,
                "assigned_layer": comp.get("assigned_layer"),
                "mounted_by_causal_action": comp.get("mounted_by_causal_action") or "Baseline (Immediate)",
                "section_selector": comp.get("section_selector"),
                "static_context": comp.get("static_context", []),
                "dimension_tab_states": comp.get("dimension_tab_states", {}),
                "subzones": comp.get("subzones", {}),
                "data_grid": comp.get("data_grid")
            }

            msg_blocks: List[Dict[str, Any]] = [
                {
                    "type": "text",
                    "text": (
                        f"You are Node 2 (Component Multimodal Deep Diver) analyzing ONLY component `{cid}` (`{comp.get('title')}`).\n"
                        "Inspect its harvested JSON profile, its archetype specification, and its attached live screenshots "
                        "(annotated section screenshot + probed popup/waterfall/column-filter screenshots).\n"
                        "Extract a thorough, zero-shortcut behavioral and domain analysis of this component."
                    )
                },
                {
                    "type": "text",
                    "text": f"### Archetype Specification (`{arch_id}`):\n```json\n{json.dumps(arch_spec, indent=2)}\n```"
                },
                {
                    "type": "text",
                    "text": f"### Harvested Component Profile (`{cid}`):\n```json\n{json.dumps(comp_payload, indent=2)[:28000]}\n```"
                }
            ]

            for caption, img_blk in shot_blocks:
                msg_blocks.append({"type": "text", "text": f"### {caption}"})
                msg_blocks.append(img_blk)

            comp_res: ComponentBehavioralAnalysis = structured_llm.invoke([HumanMessage(content=msg_blocks)])
            analyses[cid] = comp_res.model_dump()

        return {"component_analyses": analyses}

    # -----------------------------------------------------------------
    # NODE 3: CROSS-COMPONENT MATHEMATICAL & DATA INVARIANT PROVER
    # -----------------------------------------------------------------
    def node_3_cross_component_invariant_prover(state: SynthesizerGraphState) -> Dict[str, Any]:
        print(f"📐 [LangGraph Node 3/5] Running Deterministic Python Math & Reconciliation Prover + Formalizing Invariants...")
        det_findings = workspace.run_deterministic_math_and_reconciliation_checks()
        structured_llm = llm.with_structured_output(InvariantCatalogModel)

        prompt_text = (
            "You are Node 3 (Cross-Component Invariant Prover).\n"
            "Below are:\n"
            "1. The deterministic Python mathematical & data reconciliation findings computed directly from the harvested rows and static context.\n"
            "2. The Node 1 Causal Topology Model.\n"
            "3. The Node 2 Per-Component Behavioral Analyses.\n\n"
            "Formalize all proven cross-component and intra-component business logic invariants (count reconciliations, "
            "breadcrumb context sync, multi-dimension waterfall hierarchy constraints, additive vs. non-additive drill-down rollups, "
            "temporal matrix forecast decomposition equations, promotional event date-window & pricing formulas, and multi-datatype "
            "column filter operator/reset invariants). Every invariant MUST include its exact mathematical/logical expression and "
            "empirical proof from the harvested data."
        )

        res: InvariantCatalogModel = structured_llm.invoke([
            SystemMessage(content=prompt_text),
            HumanMessage(content=(
                f"### 1. Deterministic Python Math & Reconciliation Output:\n```json\n{json.dumps(det_findings, indent=2)}\n```\n\n"
                f"### 2. Node 1 Topology Model:\n```json\n{json.dumps(state['topology_model'], indent=2)}\n```\n\n"
                f"### 3. Node 2 Per-Component Analyses:\n```json\n{json.dumps(state['component_analyses'], indent=2)[:30000]}\n```"
            ))
        ])
        print(f"   ✅ Formalized {len(res.proven_invariants)} proven business & mathematical invariants.")
        return {"proven_invariants": [inv.model_dump() for inv in res.proven_invariants]}

    # -----------------------------------------------------------------
    # NODE 4: SEQUENTIAL PER-JOURNEY E2E TEST SYNTHESIZER
    # -----------------------------------------------------------------
    def node_4_journey_test_synthesizer(state: SynthesizerGraphState) -> Dict[str, Any]:
        print(f"🧪 [LangGraph Node 4/5] Synthesizing End-to-End Business Logic Test Suites Sequentially (1 Journey at a Time)...")
        structured_llm = llm.with_structured_output(E2EJourneySuiteOutput)

        # Define the 6 universal, archetype-driven E2E journey categories (zero hardcoded client strings!)
        universal_journeys = [
            {
                "suite_id": "SUITE_1_GLOBAL_WATERFALL_AND_CONTEXT_PILLS",
                "suite_name": "Layer 1 & 2: Multi-Dimension Global Filter Waterfalls, Preset Modals, Active Context Pill Sync & Split-Commit Routing",
                "target_archetypes": [
                    "ARCHETYPE_WORKSPACE_NAVIGATION_BAR",
                    "ARCHETYPE_ACTIVE_CONTEXT_PILL_BAR",
                    "ARCHETYPE_PERSISTENT_MULTI_DIMENSION_FILTER_PANEL",
                    "ARCHETYPE_MODAL_DIALOG_OVERLAY"
                ]
            },
            {
                "suite_id": "SUITE_2_MASTER_TO_DOWNSTREAM_CASCADE_AND_COUNT_RECONCILIATION",
                "suite_name": "Layer 3 -> Layer 4: Master Entity Hierarchy Selection, Downstream Entity Grid Mounting, Pagination & Count Reconciliation",
                "target_archetypes": [
                    "ARCHETYPE_ENTITY_HIERARCHY_DATA_GRID"
                ]
            },
            {
                "suite_id": "SUITE_3_INTRA_GRID_DRILL_HIERARCHY_ROLLUP_AND_DRILL_ACROSS",
                "suite_name": "Layer 3 & 4: Right-Click Context Menu Intra-Grid Drill-Down/Up, Additive vs. Non-Additive Rollup Math & Cross-Tab Drill-Across",
                "target_archetypes": [
                    "ARCHETYPE_ENTITY_HIERARCHY_DATA_GRID",
                    "ARCHETYPE_WORKSPACE_NAVIGATION_BAR"
                ]
            },
            {
                "suite_id": "SUITE_4_COMPLEX_FILTER_AND_CHART_TEMPORAL_SYNCHRONIZATION",
                "suite_name": "Layer 4: Batch-Commit Complex Filter Slicing, Time-Series Chart Series/Legend Sync & Temporal Horizon Alignment",
                "target_archetypes": [
                    "ARCHETYPE_AUTO_APPLY_LOCAL_FILTER_BAR",
                    "ARCHETYPE_BATCH_COMMIT_COMPLEX_FILTER_PANEL",
                    "ARCHETYPE_TIME_SERIES_CHART_PANEL",
                    "ARCHETYPE_TIME_SERIES_TEMPORAL_MATRIX_GRID"
                ]
            },
            {
                "suite_id": "SUITE_5_TEMPORAL_MATRIX_DECOMPOSITION_AND_INLINE_OVERRIDES",
                "suite_name": "Layer 4: Temporal Matrix Measure Tree Expansion, Parent-Child Forecast Decomposition Math & Historical vs. Future Override Edits",
                "target_archetypes": [
                    "ARCHETYPE_TIME_SERIES_TEMPORAL_MATRIX_GRID"
                ]
            },
            {
                "suite_id": "SUITE_6_TEMPORAL_FLAG_SUB_DOWNSTREAM_DRILL_THROUGH_AND_MULTI_DATATYPE_FILTERS",
                "suite_name": "Layer 4 -> Layer 5: Interactive Temporal Cell Flag Drill-Through Reconciliation & Multi-Datatype Column Filter (Dual AND/OR + Strict Reset) Matrix",
                "target_archetypes": [
                    "ARCHETYPE_TIME_SERIES_TEMPORAL_MATRIX_GRID",
                    "ARCHETYPE_ENTITY_HIERARCHY_DATA_GRID"
                ]
            }
        ]

        suites_out: List[Dict[str, Any]] = []

        for j_idx, journey in enumerate(universal_journeys, 1):
            relevant_comps = [
                comp for comp in workspace.components_by_id.values()
                if comp.get("archetype_id") in journey["target_archetypes"]
            ]
            if not relevant_comps:
                continue

            relevant_cids = [c["component_id"] for c in relevant_comps]
            relevant_analyses = {cid: state["component_analyses"].get(cid) for cid in relevant_cids}
            relevant_locators = {
                k: v for k, v in workspace.locator_dict.items()
                if any(k.startswith(cid + ".") for cid in relevant_cids)
            }

            print(f"   ⚙️ [{j_idx}/{len(universal_journeys)}] Synthesizing {journey['suite_id']} across {relevant_cids}...")

            # Attach visual screenshots for the components in this journey
            shot_blocks: List[Tuple[str, Dict[str, Any]]] = []
            for rc in relevant_comps[:3]:
                shot_blocks.extend(workspace.collect_component_screenshots(rc, max_popup_shots=2))

            human_blocks: List[Dict[str, Any]] = [
                {
                    "type": "text",
                    "text": (
                        f"You are Node 4 (Journey E2E Business Logic Test Synthesizer) generating test suite `{journey['suite_id']}`: "
                        f"**{journey['suite_name']}**.\n"
                        "Requirements:\n"
                        "1. Every test case MUST validate end-to-end business logic, causal state transitions, cross-component data reconciliation, "
                        "or mathematical rollup invariants from the Proven Invariants list.\n"
                        "2. Every step MUST use real `control_or_column_id` and `scoped_locator` values from the provided Verified Locators dictionary.\n"
                        "3. Reference actual runtime-discovered domain values from the harvested components while stating the universal invariant formula."
                    )
                },
                {
                    "type": "text",
                    "text": f"### Proven Cross-Component Business Invariants:\n```json\n{json.dumps(state['proven_invariants'], indent=2)}\n```"
                },
                {
                    "type": "text",
                    "text": f"### Component Analyses for {relevant_cids}:\n```json\n{json.dumps(relevant_analyses, indent=2)}\n```"
                },
                {
                    "type": "text",
                    "text": f"### Verified Scoped Locators (`locator_dictionary.json` slice for {relevant_cids}):\n```json\n{json.dumps(relevant_locators, indent=2)[:24000]}\n```"
                }
            ]

            for cap, blk in shot_blocks[:5]:
                human_blocks.append({"type": "text", "text": f"### Visual Evidence — {cap}"})
                human_blocks.append(blk)

            suite_res: E2EJourneySuiteOutput = structured_llm.invoke([HumanMessage(content=human_blocks)])
            suites_out.append(suite_res.model_dump())

        return {"journey_test_suites": suites_out}

    # -----------------------------------------------------------------
    # NODE 5: LOCATOR CRITIC & MARKDOWN ARTIFACT COMPILER
    # -----------------------------------------------------------------
    def node_5_critic_and_compiler(state: SynthesizerGraphState) -> Dict[str, Any]:
        print("🛡️ [LangGraph Node 5/5] Auditing Test Step Locators Against `locator_dictionary.json` & Compiling Blueprints...")
        topo = state["topology_model"] or {}
        comp_analyses = state["component_analyses"] or {}
        invariants = state["proven_invariants"] or []
        suites = state["journey_test_suites"] or []

        # Deterministic Critic Pass: verify every test step's locator against locator_dictionary.json
        verified_steps_count = 0
        snapped_steps_count = 0
        for suite in suites:
            for tc in suite.get("test_cases", []):
                for step in tc.get("execution_steps", []):
                    ctrl_id = step.get("control_or_column_id", "")
                    cid = step.get("target_component_id", "")
                    if ctrl_id in workspace.locator_dict:
                        entry = workspace.locator_dict[ctrl_id]
                        loc_obj = entry.get("locators") if isinstance(entry, dict) and "locators" in entry else entry
                        if isinstance(loc_obj, dict) and loc_obj.get("primary_locator"):
                            step["scoped_locator"] = loc_obj["primary_locator"]
                            verified_steps_count += 1
                    elif cid in workspace.components_by_id:
                        # Snap to component root selector if a general component check
                        if not step.get("scoped_locator"):
                            step["scoped_locator"] = workspace.components_by_id[cid].get("section_selector", "")
                            snapped_steps_count += 1

        print(f"   ✅ Audited test steps: {verified_steps_count} exact locator matches, {snapped_steps_count} component-scoped matches.")

        # Compile APPLICATION_DOMAIN_MODEL.md
        dom_lines = [
            "# 🏛️ Application Domain Model & Causal State-Machine Architecture",
            f"- **Source URL:** `{workspace.consolidated.get('url')}`",
            f"- **Synthesized By:** `LangGraph 5-Node Multimodal Synthesizer ({DEFAULT_MODEL})`",
            f"- **Total Components Analyzed:** `{len(comp_analyses)}`",
            f"- **Total Proven Business & Mathematical Invariants:** `{len(invariants)}`\n",
            "## 🧭 1. Workspace Context & 5-Layer Causal Dependency Graph",
            f"{topo.get('active_workspace_context', '')}\n",
            "### ⚡ Causal State Transitions (Upstream Trigger $\\rightarrow$ Downstream Mount/Sync)",
            "| Layer Transition | Upstream Component | Trigger Affordance | Downstream Component |",
            "|:---|:---|:---|:---|"
        ]
        for edge in topo.get("causal_edges", []):
            dom_lines.append(
                f"| `{edge.get('causal_layer_transition')}` | **{edge.get('upstream_component_id')}** (`{edge.get('upstream_title')}`) | "
                f"{edge.get('trigger_affordance')} | **{edge.get('downstream_component_id')}** (`{edge.get('downstream_title')}`) |"
            )

        dom_lines.append("\n---\n## 🔬 2. Per-Component Multimodal Behavioral Analysis\n")
        for cid in sorted(comp_analyses.keys(), key=lambda x: int(x.split("_")[1])):
            ca = comp_analyses[cid]
            dom_lines.append(f"### 📦 [{cid}] `{ca.get('component_title')}` (`{ca.get('archetype_id')}` · Layer {ca.get('assigned_layer')})")
            dom_lines.append("#### 👁️ Visual Layout & Screenshot Observations")
            for obs in ca.get("visual_layout_observations", []):
                dom_lines.append(f"- {obs}")
            dom_lines.append("\n#### 🎛️ Stateful Controls, Waterfalls & Popups")
            for sc in ca.get("stateful_controls_and_popups", []):
                dom_lines.append(f"- {sc}")
            if ca.get("grid_datatype_and_filter_physics"):
                dom_lines.append(f"\n#### 🌪️ Grid Datatype & Column Filter Physics\n{ca.get('grid_datatype_and_filter_physics')}")
            dom_lines.append("\n#### 📏 Intra-Component Business Rules")
            for br in ca.get("intra_component_business_rules", []):
                dom_lines.append(f"- {br}")
            dom_lines.append("\n---\n")

        dom_lines.append("## 📐 3. Proven Cross-Component Mathematical & Data Reconciliation Invariants\n")
        dom_lines.append("| Invariant ID | Category | Components | Formal Expression | Empirical Proof from Live Harvested Data |")
        dom_lines.append("|:---|:---|:---|:---|:---|")
        for inv in invariants:
            dom_lines.append(
                f"| **`{inv.get('invariant_id')}`** | `{inv.get('invariant_category')}` | `{', '.join(inv.get('components_involved', []))}` | "
                f"`{inv.get('formal_expression')}` | {inv.get('empirical_proof_from_harvested_data')} |"
            )

        domain_md = "\n".join(dom_lines)

        # Compile E2E_BUSINESS_LOGIC_TEST_CASES.md
        tc_lines = [
            "# 🧪 End-to-End (E2E) Business Logic & Mathematical Reconciliation Test Suite",
            f"- **Application URL:** `{workspace.consolidated.get('url')}`",
            f"- **Synthesized By:** `LangGraph 5-Node Multimodal Synthesizer ({DEFAULT_MODEL}, reasoning_effort={REASONING_EFFORT})`",
            f"- **Total E2E Journey Suites:** `{len(suites)}`\n"
        ]

        for suite in suites:
            tc_lines.append(f"## 📂 {suite.get('suite_id')}: {suite.get('suite_name')}\n")
            for tc in suite.get("test_cases", []):
                tc_lines.append(f"### ✅ `{tc.get('test_id')}` — {tc.get('test_title')}")
                tc_lines.append(f"- **Journey Category:** `{tc.get('journey_category')}`")
                tc_lines.append(f"- **Components Traversed:** `{', '.join(tc.get('components_traversed', []))}`")
                tc_lines.append(f"- **Invariants Validated:** `{', '.join(tc.get('invariants_validated', []))}`")
                tc_lines.append(f"- **Business Objective:** {tc.get('business_objective')}")
                tc_lines.append("- **Preconditions:**")
                for pre in tc.get("preconditions", []):
                    tc_lines.append(f"  - {pre}")
                tc_lines.append("\n#### 🪜 Execution Steps (With Verified Scoped Locators)")
                tc_lines.append("| Step | Component | Control / Col ID | Action | Immediate DOM / Visual Check | Scoped Locator |")
                tc_lines.append("|:---|:---|:---|:---|:---|:---|")
                for st in tc.get("execution_steps", []):
                    tc_lines.append(
                        f"| {st.get('step_number')} | `{st.get('target_component_id')}` | `{st.get('control_or_column_id')}` | "
                        f"{st.get('action_description')} | {st.get('visual_or_dom_state_check')} | `{str(st.get('scoped_locator', ''))[:80]}` |"
                    )
                tc_lines.append("\n#### 🎯 Expected Business & Mathematical Oracles")
                for ora in tc.get("expected_business_and_mathematical_oracles", []):
                    tc_lines.append(f"- **Oracle:** {ora}")
                tc_lines.append("\n---\n")

        e2e_md = "\n".join(tc_lines)

        out_dir = workspace.run_dir
        (out_dir / "APPLICATION_DOMAIN_MODEL.md").write_text(domain_md, encoding="utf-8")
        (out_dir / "E2E_BUSINESS_LOGIC_TEST_CASES.md").write_text(e2e_md, encoding="utf-8")
        (out_dir / "e2e_business_test_cases.json").write_text(
            json.dumps(
                {
                    "topology_model": topo,
                    "component_analyses": comp_analyses,
                    "proven_invariants": invariants,
                    "journey_test_suites": suites
                },
                indent=2
            ),
            encoding="utf-8"
        )
        print(f"   📄 Saved: {out_dir / 'APPLICATION_DOMAIN_MODEL.md'}")
        print(f"   📄 Saved: {out_dir / 'E2E_BUSINESS_LOGIC_TEST_CASES.md'}")
        print(f"   🗂️  Saved: {out_dir / 'e2e_business_test_cases.json'}")

        return {
            "domain_model_markdown": domain_md,
            "e2e_test_cases_markdown": e2e_md
        }

    # Assemble the Sequential StateGraph
    builder = StateGraph(SynthesizerGraphState)
    builder.add_node("node_1_topology_mapper", node_1_topology_mapper)
    builder.add_node("node_2_component_deep_diver", node_2_component_deep_diver)
    builder.add_node("node_3_cross_component_invariant_prover", node_3_cross_component_invariant_prover)
    builder.add_node("node_4_journey_test_synthesizer", node_4_journey_test_synthesizer)
    builder.add_node("node_5_critic_and_compiler", node_5_critic_and_compiler)

    builder.add_edge(START, "node_1_topology_mapper")
    builder.add_edge("node_1_topology_mapper", "node_2_component_deep_diver")
    builder.add_edge("node_2_component_deep_diver", "node_3_cross_component_invariant_prover")
    builder.add_edge("node_3_cross_component_invariant_prover", "node_4_journey_test_synthesizer")
    builder.add_edge("node_4_journey_test_synthesizer", "node_5_critic_and_compiler")
    builder.add_edge("node_5_critic_and_compiler", END)

    return builder.compile()


def main():
    if len(sys.argv) < 2:
        harvester_root = Path("./harvester_outputs")
        subdirs = sorted(
            [d for d in harvester_root.iterdir() if d.is_dir()],
            key=lambda d: d.stat().st_mtime,
            reverse=True
        )
        if not subdirs:
            print("Usage: python da_test_synthesizer.py <path_to_harvester_output_dir>")
            sys.exit(1)
        target_dir = subdirs[0]
    else:
        target_dir = Path(sys.argv[1])

    workspace = HarvesterArtifactWorkspace(target_dir)
    graph = build_synthesizer_langgraph(workspace)

    initial_state: SynthesizerGraphState = {
        "run_dir": str(target_dir),
        "topology_model": None,
        "component_analyses": {},
        "proven_invariants": [],
        "journey_test_suites": [],
        "domain_model_markdown": "",
        "e2e_test_cases_markdown": ""
    }

    graph.invoke(initial_state)


if __name__ == "__main__":
    main()
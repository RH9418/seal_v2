# 🦭 SEAL v2 — Autonomous Agentic QA Exploration & Test Synthesis Framework

**SEAL v2** (**S**elf-Healing **E**xploration & **A**gentic **L**ocator Suite) is a **client-agnostic, zero-hardcoding autonomous QA exploration and deterministic test-generation framework** engineered for enterprise **Angular + ag-Grid + Highcharts Demand Analysis (DA)** web applications.

Rather than relying on brittle static selectors or human-authored page objects, SEAL v2 deploys in-browser JavaScript DOM/Geometry sensors alongside passive GraphQL network sniffers and multi-agent LLM supervisors to progressively discover application topology, causal triggers, global/in-tab filter scopes, component micro-interactions, and mathematical reconciliation laws. It then collates this multi-layer knowledge into a **Master Test Case Synthesis Agent** and compiles executable **Playwright/Pytest scripts** anchored strictly to **5-Tier Scoped Locators**.

---

## 📊 1. Project Roadmap & Implementation Status

SEAL v2 follows a **7-Stage Progressive Exploration & Synthesis Pipeline**:

| Stage | Layer ID | Module / Subsystem | Status | Completion | Key Capabilities |
|---|---|---|---|---|---|
| **Stage 1** | **Layer 1** | **Workbook Topology & Causal Trigger DAG** | ✅ **Completed** | **100%** | Multi-tab discovery, Wave 0 root inventory, Waves 1..N Master-to-Downstream grid causal DAG, Adaptive Promo Flag Hunter, Exclusive 3-Tier 1:1 GraphQL-to-Grid binding. |
| **Stage 2** | **Layer 2.1** | **Global Filter Sidebar & Pill Bar Auditor** | ✅ **Completed** | **100%** | 6-Stage Global Filter Sidebar audit, Preset modals, Search/Match-List, Dimension Tabs $\times$ L1/L2/L3 hierarchy waterfalls, `LAW_08` unaggregated pill stepping (`< / >`), OpenCV Ring 0–3 Behavioral Engine & Backward Causal Slicer. |
| **Stage 3** | **Layer 2.2** | **In-Tab Complex Filter & Export Scope Auditor** | ✅ **Completed** | **100%** | Two-Phase execution (`PRE_TRIGGER_ROOT_FILTER` $\rightarrow$ `POST_TRIGGER_DOWNSTREAM_FILTER`), Slicer & Calendar modal inventory, Direct vs. Indirect grid scope, Blank-Grid Validity Gate (`> 0` rows auto-retry), Universal `.csv`/`.xlsx` Export & `LAW_10` Toast inspector. |
| **Stage 4** | **Layer 3.1** | **Grid & Chart Feature Audits (State Guardian)** | 🚧 **In Progress** | **~65%** | 6-Zone card interactive inventory, Pre-action hover tooltip sweep, Dual-Condition AG Grid Filter Funnel algebra (`AND`/`OR`), 5-Tier Blast-Radius classification & self-healing rollback (`recover_to_bookmark`). |
| **Stage 5** | **Layer 3.2** | **Grid Data Analysis & Reconciliation Agent** | 📋 **Planned** | **0%** | Backend-to-UI mathematical parity auditing (`DOMAIN_11..14` in `da_universal.json`), Rolling 4W/12W/26W/52W demand verification, FVA/MAPE laws, Promo lift & LTD Unit ST % validation against 1:1 GraphQL `datatable` payloads. |
| **Stage 6** | **Stage 6** | **End-to-End Master Test Case Synthesis Agent** | 📋 **Planned** | **0%** | Collates JSON artifacts from Layers 1, 2.1, 2.2, 3.1, and 3.2 + `<client>_learned_kb.json` into a `UnifiedApplicationBlueprint` to synthesize non-redundant E2E test specifications with causal preconditions and oracle assertions. |
| **Stage 7** | **Stage 7** | **Deterministic Playwright Script Generator** | 📋 **Planned** | **0%** | Compiles structured test specifications into standalone `pytest` / `async_playwright` scripts by resolving every step's `control_id` to its harvested **5-Tier Scoped Locator Bundle** (zero runtime LLM guessing). |

---

## 🏛️ 2. High-Level System Architecture

```mermaid
flowchart TD
    subgraph KB["Two-Tier Knowledge Base (harvester/kb_manager.py)"]
        UKB[("Tier 1: Universal DA Physics & Laws<br/>Config/Demand_Analysis/da_universal.json")]
        LKB[("Tier 2: Client Self-Learning KB<br/>Config/Demand_Analysis/clients/*_learned_kb.json")]
    end

    subgraph S1["Stage 1 — Layer 1: Topology & Causal DAG (✅ Completed)"]
        L1["Layer1TopologyAndTriggerDAGEngine<br/>+ GraphQLNetworkOracle (1:1 Grid Binding)<br/>+ Adaptive Promo Flag Hunter"]
    end

    subgraph S2["Stage 2 & 3 — Layer 2: Unified Filter Layer (✅ Completed)"]
        L21["Layer 2.1: GlobalFilterAndPillBarAuditor<br/>+ OpenCV Ring 0-3 Behavioral Engine<br/>+ BackwardCausalSlicer"]
        L22["Layer 2.2: Layer2ComplexFilterScopeAuditor<br/>+ Layer2GridDiffEngine (Blank-Grid Gate)<br/>+ Export File & LAW_10 Toast Inspector"]
        L21 -->|Reset & Collapse Sidebar| L22
    end

    subgraph S3["Stage 4 & 5 — Layer 3: Component & Data Audits"]
        L31["Layer 3.1 (🚧 WIP): Layer3StateGuardian<br/>+ 6-Zone Micro-Interaction Delta Engine<br/>+ 5-Tier Self-Healing Rollback"]
        L32["Layer 3.2 (📋 Planned): Grid Data Analysis Agent<br/>+ UI-to-GraphQL Mathematical Reconciliation<br/>(Rolling Weeks, FVA/MAPE, Promo Lift)"]
        L31 --> L32
    end

    subgraph S4["Stage 6 & 7 — Master Synthesis & Codegen (📋 Planned)"]
        Collate["Master Context Collator<br/>(UnifiedApplicationBlueprint)"]
        MasterAgent["Stage 6: Master Test Case Synthesis Agent<br/>(Preconditions + Actions + Multi-Layer Oracles)"]
        CodeGen["Stage 7: Deterministic Playwright Script Compiler<br/>(5-Tier Scoped Locators + Self-Healing Teardowns)"]
        Collate --> MasterAgent --> CodeGen
    end

    UKB --> L1 & L21 & L22 & L31 & L32 & MasterAgent
    L1 -->|Causal DAG + 1:1 GraphQL Map| L22 & L31 & Collate
    L21 -->|canonical_control_registry + Causal Laws| Collate
    L22 -->|Slicer Scopes + Valid Cohorts + Oracles| Collate
    L31 -->|Zone Receipts + Restorer Candidates| Collate
    L32 -->|Verified Formula & Parity Assertions| Collate
    L1 & L21 & L22 & L31 -->|Persist Discovered Rules| LKB
    LKB --> Collate
```

---

## 🔬 3. Detailed Layer Execution Flowcharts

### 3.1 Stage 1 (Layer 1): Workbook Topology, Multi-Wave Trigger DAG & 1:1 GraphQL Lineage

Layer 1 discovers every workspace tab, unfolds collapsed cards, triggers master grids across multiple waves to wake up downstream components, hunts for promotional flags in Time-Series matrices, and binds every UI grid 1:1 to its underlying GraphQL operation.

```mermaid
flowchart TD
    Start(["Start Layer 1 (test_layer1.py)"]) --> Init["Inject browser_dom_engine.js + workspace_dom_engine.js<br/>Attach Passive GraphQLNetworkOracle(page)"]
    Init --> Guard["Global Filter Guard:<br/>ensure_global_filter_collapsed()"]
    Guard --> DiscoverTabs["Discover Workspace Tabs<br/>discoverWorkspaceTabsPrecise()"]
    DiscoverTabs --> Wave0["Wave 0 (WAVE_0_PRE_TRIGGER_ROOT):<br/>Scroll 0.0 -> 0.45 -> 0.90 -> 0.0<br/>Expand Collapsed Cards & Mount Triggers"]
    Wave0 --> Snap0["Inventory Wave 0 Entities &<br/>Capture Initial Tab-Load GraphQL Ops"]

    Snap0 --> HasDriver{"Unprobed Candidate<br/>Driver Grid Exists?"}
    HasDriver -- Yes --> Stage1["Stage 1: Click Row Radio/Checkbox<br/>(or Uncheck-Recheck Cycle) + Click Apply"]
    Stage1 --> FiredCheck1{"GraphQL Op Fired or<br/>New Entity Mounted?"}
    FiredCheck1 -- No --> Stage2["Stage 2 Escalation:<br/>Toggle 'Multi Select' ON -> Select Row -> Click Apply"]
    Stage2 --> FiredCheck2{"GraphQL Op Fired or<br/>New Entity Mounted?"}
    FiredCheck2 -- No --> Stage3["Stage 3 Escalation:<br/>Right-Click Row 0 -> Click 'Drill-down' -> Select Child Row"]
    FiredCheck1 -- Yes --> RecordEdge["Record Directed Causal Edge in<br/>grid_to_grid_causal_dag_edges<br/>(MOUNTED_AND_POPULATED / REQUERIED)"]
    FiredCheck2 -- Yes --> RecordEdge
    Stage3 --> RecordEdge
    RecordEdge --> HasDriver

    HasDriver -- No --> HasTS{"TIME_SERIES_GRID<br/>Mounted on Tab?"}
    HasTS -- Yes --> ScanPromo["Scan 'Promos' / 'LY Promos' Row<br/>Across Horizontal Scroll (0.0, 0.5, 1.0)"]
    ScanPromo --> PromoFound{"Promo Flag<br/>Found?"}
    PromoFound -- No --> HuntMode{"Master Grid<br/>Selection Mode?"}
    HuntMode -- "Multi-Select / Checkbox" --> PathA["Path A: Enable Multi-Select -> Check Master Select-All<br/>-> Click Apply -> Re-scan Time-Series Grid"]
    HuntMode -- "Single-Select Radio" --> PathB["Path B: Loop Sortable Metric Columns -> Sort DESC<br/>-> Select Top Row 0 -> Re-scan Time-Series Grid"]
    PathA --> ClickPromo["Click Promo Flag Cell<br/>(WAVE_3_POST_PROMO_FLAG_TRIGGER)"]
    PathB --> ClickPromo
    PromoFound -- Yes --> ClickPromo

    ClickPromo --> Bind1to1["3-Tier Exclusive 1:1 GraphQL-to-Grid Resolver:<br/>Tier 1 (Op Name) -> Tier 2 (Columns/Measures) -> Tier 3 (Row Count/Values)"]
    HasTS -- No --> Bind1to1
    Bind1to1 --> SaveL1["Run Layer1WorkbookTopologyAgent<br/>& Save layer1_topology_and_graphql_dag.json"]
```

---

### 3.2 Stages 2 & 3 (Layer 2): Unified Global Filter (2.1) $\rightarrow$ Complex Filter (2.2) Pipeline

Layer 2 is divided into two sequential sub-layers:
1. **Layer 2.1 (Global Filter Auditor):** Opens the left Global Filter Sidebar, audits all hierarchy accordions, presets, search controls, `LAW_08` unaggregated pill stepping, and runs the **Backward Causal Slicer** to prove minimal precondition chains for dynamically mounted controls.
2. **Layer 2.2 (Complex Filter Scope Auditor):** Collapses the Global Filter Sidebar, loads Layer 1's DAG, and audits in-tab Complex Filter cards (`PRE_TRIGGER_ROOT_FILTER` $\rightarrow$ `POST_TRIGGER_DOWNSTREAM_FILTER`) with automatic retry on 0-row combinations (`Blank-Grid Validity Gate`) and full `.csv`/`.xlsx` export inspection.

```mermaid
flowchart TD
    subgraph L21["Stage 2 — Layer 2.1: Global Filter Sidebar & Pill Bar Audit (test2_globalfilters.py)"]
        GF1["Stage 1: Open Global Filter Sidebar (span.zeb-filter)<br/>& Baseline Active Context Pill Bar"] --> GF2["Stages 2 & 3: Probe Header Preset Modals,<br/>Search Scope Dropdown, Match List & Retain Selection"]
        GF2 --> GF3["Stage 4: Sweep All Dimension Tabs x L1 Accordions<br/>x L2 Sub-Accordions x L3 Options<br/>Build canonical_control_registry + 3-Step Ancestor Chains"]
        GF3 --> GF4["Stages 5 & 6 (LAW_08): Probe Split-Apply Caret (▾)<br/>Uncheck Select-All -> Select 2 Options -> Uncheck Aggregate Values -> Apply<br/>Verify Unaggregated Pill Stepping (< / >) & Reset"]
        GF4 --> GF5["Increment 2.5 Closed-Loop Behavioral Engine:<br/>Phase 1: Ring 0-3 OpenCV/DOM Delta Classification<br/>Phase 2: BackwardCausalSlicer Minimal Precondition Proof"]
    end

    subgraph L22["Stage 3 — Layer 2.2: In-Tab Complex Filter & Export Audit (test_layer2_complexfilters.py)"]
        CF1["Collapse Global Filter Sidebar (ensure_global_filter_collapsed)<br/>& Load Layer 1 Causal DAG + 1:1 GraphQL Map"] --> CF2["Phase 1 (PRE_TRIGGER_ROOT_FILTER):<br/>Inventory Root Complex Filter Slicers & Calendar Modals"]
        CF2 --> CF3["Agent 2A (FilterCombinationPlannerAgent):<br/>Plan SINGLE_SLICER_SWEEP & MULTI_SLICER_COMBINATION Probes"]
        CF3 --> CF4["Execute Probe:<br/>Pre-populate Mandatory Export Levels if 'None'<br/>Select Slicer Option(s) & Click Apply / Download"]
        CF4 --> CFType{"Export / Download<br/>Workbench Card?"}
        CFType -- "Yes (Export)" --> CFExp["Universal Download Scanner:<br/>Intercept .csv/.xlsx & parse_downloaded_export_file()<br/>Capture Export GraphQL & <esp-toast> (LAW_10)"]
        CFType -- "No (Grid Filter)" --> CFScope["Resolve Scope:<br/>Direct Scope = 1:1 GraphQL Fired<br/>Indirect Scope = Layer 1 DAG Downstream"]
        CFScope --> CFDiff["Layer2GridDiffEngine:<br/>Compute Row, Cohort, Column & Numeric Stats Diffs"]
        CFDiff --> CFGate{"Blank-Grid Gate:<br/>Any Direct Grid == 0 Rows?"}
        CFGate -- "Yes (0 Rows)" --> CFRetry["Mark EMPTY_NO_DATA_DISCARDED<br/>Reset Card & Auto-Retry __NEXT_UNTRIED_OPTION__"]
        CFRetry --> CF4
        CFGate -- "No (> 0 Rows Valid)" --> CFNext["Reset Card & Record Valid Probe"]
        CFExp --> CFNext
        CFNext --> CFPhase2{"Phase 1 Done &<br/>Master Driver Exists?"}
        CFPhase2 -- Yes --> CFWake["Phase 2 (POST_TRIGGER_DOWNSTREAM_FILTER):<br/>Trigger Master Grid Row (execute_grid_driver_trigger)<br/>to Mount & Audit Downstream Complex Filters"]
        CFWake --> CF2
        CFPhase2 -- No --> CFAgent["Agents 2B & 2C:<br/>Map UI Slicers to GraphQL Variables &<br/>Emit proven_test_oracle_assertions"]
    end

    GF5 -->|Baseline Restored| CF1
```

---

### 3.3 Stage 4 (Layer 3.1 — In Progress): Component Micro-Interactions & 5-Tier State Guardian

```mermaid
flowchart TD
    L3Start(["Start Layer 3.1 (test_layer3_stage1_delta.py)"]) --> L3Init["Inject layer3_dom_delta_engine.js (__SEALDomDeltaEngine)<br/>Attach GraphQLNetworkOracle & Collapse Global Filter Sidebar"]
    L3Init --> L3Cards["Discover Wave 0 Component Cards<br/>+ Wake Wave 1/2 Downstream Cards"]
    L3Cards --> L3Hover["Pre-Action Non-Destructive Tooltip Sweep:<br/>Hover ZONE_CARD_HEADER_TOOLBAR Icons & Cache data-seal-tooltip"]
    L3Hover --> L3Inv["Extract 6-Zone Interactive Inventory per Card:<br/>1. ZONE_CARD_HEADER_TOOLBAR<br/>2. ZONE_GRID_COLUMN_HEADERS (Sort + Hover Filter Funnel)<br/>3. ZONE_GRID_PINNED_LEFT_ANCHOR (Row Chevrons/Dropdowns)<br/>4. ZONE_GRID_BODY_CELLS<br/>5. ZONE_CARD_BODY_OR_CHART (Highcharts Legends)<br/>6. ZONE_FOOTER_PAGINATION"]
    L3Inv --> L3Act["Capture ApplicationStateBookmark -> Execute Action -> Diff DOM & Network<br/>(Includes Dual-Condition Funnel Probe: Condition 1 -> AND/OR -> Condition 2)"]
    L3Act --> L3Tier["Classify Blast Radius (TIER_0 through TIER_4)<br/>& Self-Heal via recover_to_bookmark(restorer_candidates)"]
```

---

## 📂 4. Repository Directory Structure

```text
seal_v2/
├── Config/
│   └── Demand_Analysis/
│       ├── da_universal.json                       # Tier 1: Immutable Universal DA Physics & Laws (DOMAIN_01..14)
│       └── clients/
│           └── <client_id>_learned_kb.json         # Tier 2: Self-learning client topology & verified rules
├── agents/
│   ├── layer1_workbook_topology_agent.py           # Layer 1 Multi-Modal Topology & Causal DAG Supervisor
│   └── layer2_complex_filter_agent.py              # Layer 2 Agents 2A (Planner), 2B (Delta Analyst), 2C (KB Synthesizer)
├── harvester/
│   ├── browser_dom_engine.js                       # v8.0 Core DOM Inspector & 5-Tier Scoped Locator Synthesizer (__DARulesEngine)
│   ├── workspace_dom_engine.js                     # Layer 1 Workspace Card, AG Grid & Promo Flag Sensor
│   ├── layer2_dom_engine.js                        # Layer 2.2 Complex Filter Slicer & Calendar Modal Sensor (__DALayer2Engine)
│   ├── layer3_dom_delta_engine.js                  # Layer 3.1 6-Zone Micro-Interaction & Restorer Sensor (__SEALDomDeltaEngine)
│   ├── kb_manager.py                               # Two-Tier Knowledge Base Manager & Domain Context Slicer
│   ├── graphql_network_oracle.py                   # Passive GraphQL Sniffer & 3-Tier 1:1 Grid-to-GraphQL Resolver
│   ├── layer1_topology_and_trigger_dag.py          # Stage 1 (Layer 1): Multi-Wave Topology & Causal Trigger DAG Engine
│   ├── global_filter_auditor.py                    # Stage 2 (Layer 2.1): 6-Stage Global Filter Sidebar & Pill Bar Auditor
│   ├── behavioral_experiment_engine.py             # Stage 2 (Layer 2.1): OpenCV Ring 0-3 Delta Engine & BackwardCausalSlicer
│   ├── layer2_complex_filter_scope_auditor.py      # Stage 3 (Layer 2.2): Two-Phase In-Tab Complex Filter & Export Auditor
│   ├── layer2_grid_diff_engine.py                  # Stage 3 (Layer 2.2): Quantitative Grid Diff & .csv/.xlsx Export Parser
│   └── layer3_state_guardian.py                    # Stage 4 (Layer 3.1 WIP): Transactional Executor & 5-Tier Self-Healing Guardian
├── test_layer1.py                                  # Interactive CLI Runner for Stage 1 (Layer 1 Topology & DAG)
├── test2_globalfilters.py                          # Interactive CLI Runner for Stage 2 (Layer 2.1 Global Filters)
├── test_layer2_complexfilters.py                   # Interactive CLI Runner for Stage 3 (Layer 2.2 Complex Filters & Export)
├── test_layer3_stage1_delta.py                     # Interactive CLI Runner for Stage 4 (Layer 3.1 Component Micro-Interactions)
├── requirements.txt                                # Python package dependencies
├── .env                                            # Environment configuration (API keys, TARGET_APP_URL, CLIENT_ID)
└── README.md                                       # Project documentation
```

---

## ⚙️ 5. Installation & Environment Setup

### 5.1 Create Virtual Environment & Install Dependencies

```powershell
python -m venv venv
.\venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
playwright install chromium
```

### 5.2 Configure `.env`
Create a `.env` file in the root directory:

```ini
CLIENT_ID=shopbop
TARGET_APP_URL=https://stage.shopbop.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=6&tabIndex=2

# LLM Configuration for Multi-Agent Supervisors
OPENAI_API_KEY=your_api_key_here
OPENAI_MODEL=gpt-5
MODEL_REASONING='high'

# Optional: Explicit Layer 1 Report Path for Layer 2.2 (auto-discovered if omitted)
LAYER1_REPORT_PATH=
NODE_TLS_REJECT_UNAUTHORIZED=0
```

---

## 🚀 6. Running Each Exploration Layer

Each runner launches a persistent Chromium profile (`./workspaces/<client_id>/outputs/auth_profile`) so MFA login cookies persist across runs.

### Stage 1 — Layer 1: Workbook Topology & Causal Trigger DAG
```powershell
python test_layer1.py
```
* **`[Enter]`**: Audit **Current Tab Only** (Wave 0 $\rightarrow$ Waves 1..N Driver Triggers $\rightarrow$ Promo Flag Hunter $\rightarrow$ 1:1 GraphQL Binding).
* **`a` + `[Enter]`**: Audit **Current Tab + Layer 1 Topology Agent** (updates `<client>_learned_kb.json`).
* **`f` + `[Enter]`**: Audit **ALL Workspace Tabs** across the application.

### Stage 2 — Layer 2.1: Global Filter Sidebar & Behavioral Experiments
```powershell
python test2_globalfilters.py
```
* **`[Enter]`**: Run **6-Stage Deterministic Global Filter + Waterfall + `LAW_08` Audit**.
* **`a` + `[Enter]`**: Run **6-Stage Audit + Agent 2 (Known-Feature Supervisor)**.
* **`e` + `[Enter]`**: Run **6-Stage Audit + Agent 2 + Increment 2.5 Closed-Loop OpenCV Behavioral Experiments & Backward Causal Slicer**.

### Stage 3 — Layer 2.2: In-Tab Complex Filter Scope, Grid Diffs & Export Auditor
```powershell
python test_layer2_complexfilters.py
```
* **`[Enter]`**: Audit **Current Tab** (Deterministic Slicer + Grid Delta + Export Audit).
* **`a` + `[Enter]`**: Audit **Current Tab + Layer 2 Multi-Agent Supervisor (Agents 2A + 2B + 2C)**.
* **`f` + `[Enter]`**: Audit **ALL Workspace Tabs + Export Tab + Multi-Agent**.

### Stage 4 — Layer 3.1 (WIP): Grid & Chart Feature Audits (State Guardian)
```powershell
python test_layer3_stage1_delta.py
```
* **`[Enter]`**: Sweep **Wave 0 Component Cards** (Toolbar tooltips, Column Sorts, Dual-Condition Filter Funnels, Pinned-Left Anchors, Chart Legends).
* **`w` + `[Enter]`**: **Wake Wave 1/2 Downstream Cards** via Master Grid trigger, then sweep all cards on the tab.
* **`c` + `[Enter]`**: Audit a **single Component Card** by substring match.

"""
SEAL v2 — Layer 4 Coordinator: harvester/layer4_ui_db_pipeline_runner.py
========================================================================
Bridges the Live UI-DB Grid Harvester (`test_ui_db_grid_harvester.py`) and the
3-Agent Read-Only Database Validation Pipeline (`Agent 1` -> `Agent 2` -> `Agent 3`)
into `seal_v2_master_orchestrator.py` as Layer 4.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from playwright.async_api import Page

from compiler.card_state_and_reachability import CardStateAndReachabilityEngine
from harvester.agent1_fact_and_dim_discovery import (
    FactAndDimensionJoinAgent,
    resolve_harvester_dir_and_entries,
)
from harvester.agent2_measure_resolution import TieredMeasureResolutionAgent
from harvester.agent3_sql_assembler_and_hitl import run_agent3_pipeline
from harvester.graphql_network_oracle import GraphQLNetworkOracle
from harvester.layer1_topology_and_trigger_dag import (
    Layer1TopologyAndTriggerDAGEngine,
    ensure_global_filter_collapsed,
)
from harvester.layer3_state_guardian import Layer3StateGuardian
from harvester.measure_metadata_catalog import MeasureMetadataCatalog
from harvester.safe_readonly_db_adapter import SafeReadOnlyDatabaseAdapter
from test_ui_db_grid_harvester import (
    FullPayloadGraphQLSniffer,
    ensure_all_js_engines_injected,
    harvest_single_tab,
    wait_for_complete_quiescence,
)


class Layer4UIDBValidationRunner:
    """
    Executes Layer 4 (Glass-to-Wire-to-Database Validation):
      - Step 4.1: Live UI Grid + GraphQL Payload Harvesting on the active Playwright `page`
                  using `harvest_single_tab` from `test_ui_db_grid_harvester.py`
      - Step 4.2: Agent 1 (`FactAndDimensionJoinAgent`) — Fact Table & Dimension (`_dim_desc` / `*xref*`) Joins
      - Step 4.3: Agent 2 (`TieredMeasureResolutionAgent`) — 4-Tier Measure & Dependency Formula Resolution
      - Step 4.4: Agent 3 (`run_agent3_pipeline`) — Scoped SQL Assembly, 4-Gate `EXPLAIN` Guardrails, & HITL Execution Gate
    """

    def __init__(
        self,
        run_dir: Path,
        l1_report_path: Optional[Path] = None,
        prd_model_dict: Optional[Dict[str, Any]] = None,
        explain_only: bool = False,
        skip_ui_scrape_if_payloads_exist: bool = False,
        current_tab_only: bool = False,
    ) -> None:
        self.run_dir = run_dir.resolve()
        self.ui_db_dir = self.run_dir / "ui_db_harvester"
        self.ui_db_dir.mkdir(parents=True, exist_ok=True)
        self.l1_report_path = l1_report_path or (
            self.run_dir / "layer1_topology_and_graphql_dag.json"
        )
        self.prd_model_dict = prd_model_dict or {}
        self.explain_only = explain_only
        self.skip_ui_scrape_if_payloads_exist = skip_ui_scrape_if_payloads_exist
        self.current_tab_only = current_tab_only

    async def run_step4_1_live_ui_grid_scraper(
        self,
        page: Page,
        base_oracle: Optional[GraphQLNetworkOracle] = None,
    ) -> Path:
        """
        Runs the live UI-DB Grid Harvester (`harvest_single_tab` from `test_ui_db_grid_harvester.py`)
        on the existing Playwright `page`, saving `payloads/*_request.json`, `*_response.json`,
        and `ui_grids/*_ui_table.json` inside `self.ui_db_dir`.
        """
        payloads_dir = self.ui_db_dir / "payloads"
        existing_reqs = (
            list(payloads_dir.glob("*_request.json"))
            if payloads_dir.exists()
            else []
        )
        if self.skip_ui_scrape_if_payloads_exist and existing_reqs:
            print(
                f"   ⏭️  [Layer 4.1 UI Scrape Skipped] Found {len(existing_reqs)} existing `*_request.json` payload(s) in `{payloads_dir}`."
            )
            return self.ui_db_dir

        if not self.l1_report_path.exists():
            print(
                f"   ⚠️  [Layer 4.1] Layer 1 topology file not found at `{self.l1_report_path}`. Skipping live UI scrape."
            )
            return self.ui_db_dir

        l1_report = json.loads(self.l1_report_path.read_text(encoding="utf-8"))
        known_tabs = [
            str(t) for t in (l1_report.get("discovered_workspace_tabs") or [])
        ]

        oracle = base_oracle or GraphQLNetworkOracle(page)
        sniffer = FullPayloadGraphQLSniffer(page, oracle)
        sniffer.attach()

        await ensure_all_js_engines_injected(page)
        await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=1.0)

        l1_engine = Layer1TopologyAndTriggerDAGEngine(
            page=page, oracle=oracle, shots_dir=self.ui_db_dir / "shots"
        )
        l3_guardian = Layer3StateGuardian(page=page, known_tabs=known_tabs)

        reach_engine = CardStateAndReachabilityEngine(
            page=page,
            l1_engine=l1_engine,
            l3_guardian=l3_guardian,
            prd_model=self.prd_model_dict,
            wait_quiescent_coro=lambda q=0.8, m=30.0: wait_for_complete_quiescence(
                page, sniffer, quiet_window_sec=q
            ),
            collapse_gf_coro=lambda: ensure_global_filter_collapsed(
                page, oracle
            ),
        )

        tabs_audited_l1 = l1_report.get("tabs_audited") or {}
        active_tab_now = str(
            await page.evaluate(
                "window.__DAWorkspaceEngine ? window.__DAWorkspaceEngine.getActiveWorkspaceTabNamePrecise() : ''"
            )
            or ""
        ).strip()

        ordered_tab_names = list(tabs_audited_l1.keys())
        if active_tab_now and active_tab_now in ordered_tab_names:
            ordered_tab_names.remove(active_tab_now)
            ordered_tab_names.insert(0, active_tab_now)

        if self.current_tab_only and ordered_tab_names:
            ordered_tab_names = [ordered_tab_names[0]]

        manifest_tabs: Dict[str, Any] = {}
        all_grids_flat: List[Dict[str, Any]] = []

        for t_name in ordered_tab_names:
            t_l1_data = tabs_audited_l1.get(t_name) or {}
            has_grids_in_l1 = any(
                e.get("entity_archetype")
                in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID")
                for e in (t_l1_data.get("workspace_entities") or [])
            )
            if not has_grids_in_l1:
                continue

            tab_cursor = sniffer.get_cursor()
            cur_active = str(
                await page.evaluate(
                    "window.__DAWorkspaceEngine ? window.__DAWorkspaceEngine.getActiveWorkspaceTabNamePrecise() : ''"
                )
                or ""
            ).strip()

            if cur_active.lower() != t_name.lower():
                print(f"\n🚀 [Layer 4.1] Switching to Workspace Tab `{t_name}`...")
                tab_cursor = sniffer.get_cursor()
                await l1_engine._navigate_to_workspace_tab_with_retry(t_name)
                await ensure_all_js_engines_injected(page)
                await wait_for_complete_quiescence(
                    page, sniffer, quiet_window_sec=1.1
                )

            tab_res = await harvest_single_tab(
                page=page,
                sniffer=sniffer,
                reach_engine=reach_engine,
                l1_engine=l1_engine,
                tab_label=t_name,
                l1_tab_data=t_l1_data,
                out_dir=self.ui_db_dir,
                tab_load_cursor=tab_cursor,
            )
            manifest_tabs[t_name] = tab_res
            for g in tab_res.get("grids") or []:
                if g.get("graphql_request_file"):
                    req_stem = Path(g["graphql_request_file"]).name[: -len("_request.json")]
                    all_grids_flat.append(
                        {
                            "tab_name": t_name,
                            "grid_name": req_stem,
                            "ui_grid_title": g.get("grid_title"),
                            "graphql_request_file": g.get("graphql_request_file"),
                            "graphql_response_file": g.get("graphql_response_file"),
                            "ui_table_file": g.get("ui_table_file"),
                        }
                    )

        manifest = {
            "harvested_at": datetime.now(timezone.utc).isoformat(),
            "run_dir": str(self.run_dir),
            "layer1_input_path": str(self.l1_report_path),
            "locked_browser_url": page.url,
            "tabs_harvested": manifest_tabs,
            "grids": all_grids_flat,
        }
        (self.ui_db_dir / "ui_graphql_grid_parity_manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        (self.ui_db_dir / "ui_db_harvester_manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        print(
            f"\n✅ [Layer 4.1 UI-DB Grid Harvester Complete] Harvested {len(all_grids_flat)} grid(s) into `{self.ui_db_dir}`"
        )
        return self.ui_db_dir

    def run_step4_2_to_4_4_db_agents(
        self, target_harvester_dir: Optional[Path] = None
    ) -> Dict[str, Any]:
        """
        Runs Agent 1 -> Agent 2 -> Agent 3 sequentially against `target_harvester_dir`
        (falling back to the latest `ui_db_harvester` directory with payloads if the
        current `run_dir` has no `*_request.json` files yet).
        """
        chosen_dir = str(target_harvester_dir or self.ui_db_dir)
        harvester_dir, _, grids = resolve_harvester_dir_and_entries(chosen_dir)
        if not harvester_dir or not grids:
            harvester_dir, _, grids = resolve_harvester_dir_and_entries("")

        if not harvester_dir or not grids:
            print(
                "⚠️  [Layer 4 DB Validation] No `*_request.json` payloads found in `harvester_outputs`."
            )
            return {"status": "NO_PAYLOADS_FOUND", "grids_processed": 0}

        print("\n" + "█" * 106)
        print(
            f"🚀 [STAGE A — LAYER 4] RUNNING 3-AGENT UI-DB VALIDATION PIPELINE ON `{harvester_dir}` ({len(grids)} GRIDS)"
        )
        print("█" * 106)

        adapter = SafeReadOnlyDatabaseAdapter()

        # ------------------------------------------------------------------
        # STEP 4.2: AGENT 1 (`FactAndDimensionJoinAgent`)
        # ------------------------------------------------------------------
        print("\n" + "─" * 100)
        print(
            "🧭 [LAYER 4 — AGENT 1/3] RESOLVING FACT TABLES & DIMENSION (`_dim_desc` / `*xref*`) JOINS..."
        )
        print("─" * 100)
        agent1 = FactAndDimensionJoinAgent(adapter=adapter)
        bp1_list: List[Dict[str, Any]] = []
        for g_entry in grids:
            bp1 = agent1.build_blueprint_for_grid_entry(g_entry, harvester_dir)
            if bp1:
                bp1_list.append(asdict(bp1))

        bp1_out = harvester_dir / "agent1_fact_and_dim_blueprints.json"
        bp1_out.write_text(
            json.dumps({"blueprints": bp1_list}, indent=2), encoding="utf-8"
        )
        print(
            f"   ✅ [Agent 1 Complete] Resolved {len(bp1_list)} grid blueprint(s) -> `{bp1_out}`"
        )

        # ------------------------------------------------------------------
        # STEP 4.3: AGENT 2 (`TieredMeasureResolutionAgent`)
        # ------------------------------------------------------------------
        print("\n" + "─" * 100)
        print(
            "🧮 [LAYER 4 — AGENT 2/3] RESOLVING 4-TIER MEASURES (`measure_aggregations` / `measures` / `dependencies`)..."
        )
        print("─" * 100)
        catalog = MeasureMetadataCatalog(adapter=adapter)
        agent2 = TieredMeasureResolutionAgent(catalog=catalog)
        bp2_list: List[Dict[str, Any]] = []
        for g_entry in grids:
            bp2 = agent2.build_measure_blueprint_for_grid(g_entry, harvester_dir)
            if bp2:
                bp2_list.append(asdict(bp2))

        bp2_out = harvester_dir / "agent2_measure_resolved_blueprints.json"
        bp2_out.write_text(
            json.dumps({"measure_blueprints": bp2_list}, indent=2), encoding="utf-8"
        )
        print(
            f"   ✅ [Agent 2 Complete] Resolved measures for {len(bp2_list)} grid(s) -> `{bp2_out}`"
        )

        # ------------------------------------------------------------------
        # STEP 4.4: AGENT 3 (`run_agent3_pipeline`)
        # ------------------------------------------------------------------
        print("\n" + "─" * 100)
        print(
            "🛡️  [LAYER 4 — AGENT 3/3] ASSEMBLING SCOPED SQL, RUNNING 4-GATE `EXPLAIN` CHECKS, & HITL GATE..."
        )
        print("─" * 100)
        ledger = run_agent3_pipeline(
            harvester_dir=harvester_dir,
            auto_approve_explain_only=self.explain_only,
        )

        return {
            "status": "COMPLETED",
            "harvester_dir": str(harvester_dir),
            "agent1_blueprints_path": str(bp1_out),
            "agent2_blueprints_path": str(bp2_out),
            "agent3_report_path": str(
                harvester_dir / "agent3_verified_sql_and_parity_report.json"
            ),
            "grids_processed": len(ledger),
            "grids_passed_all_4_gates": sum(
                1 for r in ledger if r.get("passed_all_4_gates")
            ),
        }

    async def execute_full_layer4(
        self,
        page: Optional[Page] = None,
        base_oracle: Optional[GraphQLNetworkOracle] = None,
        target_harvester_dir: Optional[Path] = None,
    ) -> Dict[str, Any]:
        if page is not None and target_harvester_dir is None:
            await self.run_step4_1_live_ui_grid_scraper(
                page=page, base_oracle=base_oracle
            )
        return await asyncio.to_thread(
            self.run_step4_2_to_4_4_db_agents, target_harvester_dir
        )

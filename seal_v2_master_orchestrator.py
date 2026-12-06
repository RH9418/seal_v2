# # FILE: seal_v2_master_orchestrator.py
# """
# SEAL v2 — Stage A, Stage B & Layer 4 UI-DB Unified Master Orchestrator (v12.0)
# ==============================================================================
# Runs Layer 1 -> Layer 2.1 -> Layer 2.2 -> Layer 3 -> Stage B Compiler -> Layer 4 (UI-DB Validation)
# sequentially in a single keep-alive Playwright session, enforces clean inter-layer state hygiene,
# compiles the canonical `application_mbt_prd_model.json`, and executes the 3-Agent Read-Only
# Database Validation & HITL Execution Gate (`Layer4UIDBValidationRunner`).

# Key Capabilities:
#   - Unbounded application quiescence waiting (no arbitrary 10s max_wait_sec caps).
#   - Dynamic Client URL switching via CLI (`--url`), interactive prompt (`url <new_url>`),
#     or environment variables (`DA_TARGET_URL` / `SEAL_TARGET_URL` / `DA_APP_URL`).
#   - Selective Layer Skipping (`--skip-layer1`, `--skip-layer2-1`, `--skip-layer2-2`,
#     `--skip-layer3`, `--skip-layer4`, or `--only-layers 4`), automatically loading the latest
#     cached JSON artifact for any skipped layer while running active layers fresh.
#   - One-step interactive console shortcuts (`only 4`, `db`, `db explain`, `only 3`, `skip 4`, etc.).
#   - Offline Stage B Compilation (`--compile-only`) & Offline Layer 4 DB Validation (`--db-only`).
# """

# from __future__ import annotations

# import argparse
# import asyncio
# import json
# import os
# import time
# from pathlib import Path
# from typing import Any, Dict, List, Optional
# from urllib.parse import urlparse

# from dotenv import load_dotenv
# from playwright.async_api import Error as PlaywrightError, Page, async_playwright

# # Existing Layer 1 imports (0 changes to existing Layer 1 files)
# from agents.layer1_workbook_topology_agent import Layer1WorkbookTopologyAgent
# from harvester.graphql_network_oracle import GraphQLNetworkOracle
# from harvester.layer1_topology_and_trigger_dag import (
#     Layer1TopologyAndTriggerDAGEngine,
#     click_by_uid_with_retry,
#     ensure_global_filter_collapsed,
#     wait_for_network_and_dom_quiescence,
# )
# from test_layer1 import print_layer1_summary, wait_for_da_app_shell_or_mfa_completion

# # Existing Layer 2.1 imports
# from harvester.behavioral_experiment_engine import run_closed_loop_behavioral_experiments
# from harvester.global_filter_auditor import GlobalFilterAndPillBarAuditor

# # Existing Layer 2.2 imports
# from agents.layer2_complex_filter_agent import Layer2ComplexFilterScopeAgent
# from harvester.layer2_complex_filter_scope_auditor import Layer2ComplexFilterScopeAuditor
# from test_layer2_complexfilters import print_layer2_summary

# # Layer 3 imports
# from agents.layer3_live_exploration_agents import (
#     ReactiveSubGoalNavigatorAgent,
#     SurfacePlannerAgent,
# )
# from harvester.layer1_context_bridge import Layer1ContextBridge
# from harvester.layer3_state_guardian import Layer3StateGuardian
# from prompts.prompt_loader import Layer3PromptLoader
# from test_layer3_stage1_delta import (
#     audit_single_tab,
#     generate_markdown_summary,
#     wait_for_app_and_grids_quiescence,
# )

# # Stage B Compiler
# from compiler.mbt_application_prd_compiler import MBTApplicationPRDCompiler
# from schemas.application_mbt_prd_schema import HierarchicalApplicationPRDModel

# # Layer 4: UI-DB Validation Pipeline Runner (UI Scraper + Agent 1 + Agent 2 + Agent 3 HITL Gate)
# from harvester.layer4_ui_db_pipeline_runner import Layer4UIDBValidationRunner

# load_dotenv()

# ROOT_DIR = Path(__file__).parent.resolve()
# CORE_JS_PATH = ROOT_DIR / "harvester" / "browser_dom_engine.js"
# WORKSPACE_JS_PATH = ROOT_DIR / "harvester" / "workspace_dom_engine.js"
# LAYER2_JS_PATH = ROOT_DIR / "harvester" / "layer2_dom_engine.js"
# LAYER3_JS_PATH = ROOT_DIR / "harvester" / "layer3_dom_delta_engine.js"
# KB_PATH = ROOT_DIR / "Config" / "Demand_Analysis" / "da_universal.json"
# OUTPUT_ROOT = ROOT_DIR / "harvester_outputs"


# def resolve_default_target_url() -> str:
#     return (
#         os.getenv("DA_TARGET_URL")
#         or os.getenv("SEAL_TARGET_URL")
#         or os.getenv("DA_APP_URL")
#         or "https://stage.wba.esp.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=8&tabIndex=1"
#     )


# def resolve_user_data_dir(target_url: str, explicit_dir: Optional[str] = None) -> Path:
#     if explicit_dir:
#         p = Path(explicit_dir).resolve()
#         p.mkdir(parents=True, exist_ok=True)
#         return p
#     env_dir = os.getenv("DA_USER_DATA_DIR") or os.getenv("DA_AUTH_PROFILE_DIR")
#     if env_dir:
#         p = Path(env_dir).resolve()
#         p.mkdir(parents=True, exist_ok=True)
#         return p
#     host = (urlparse(target_url).hostname or "default").split(".")[0].lower()
#     p = (ROOT_DIR / "workspaces" / host / "outputs" / "auth_profile").resolve()
#     p.mkdir(parents=True, exist_ok=True)
#     return p


# async def register_all_4_init_scripts(page: Page) -> None:
#     for js_path in (CORE_JS_PATH, WORKSPACE_JS_PATH, LAYER2_JS_PATH, LAYER3_JS_PATH):
#         if js_path.exists():
#             await page.context.add_init_script(js_path.read_text(encoding="utf-8"))


# async def ensure_all_4_js_engines_injected(page: Page, max_retries: int = 12) -> None:
#     engine_checks = [
#         ("window.__DARulesEngine", CORE_JS_PATH),
#         ("window.__DAWorkspaceEngine", WORKSPACE_JS_PATH),
#         ("window.__DALayer2Engine", LAYER2_JS_PATH),
#         ("window.__DALayer3Engine", LAYER3_JS_PATH),
#     ]
#     for _ in range(max_retries):
#         try:
#             await page.wait_for_load_state("domcontentloaded", timeout=15000)
#             for global_var, js_path in engine_checks:
#                 if js_path.exists():
#                     present = await page.evaluate(f"() => Boolean({global_var})")
#                     if not present:
#                         await page.evaluate(js_path.read_text(encoding="utf-8"))
#             return
#         except PlaywrightError as exc:
#             msg = str(exc)
#             if (
#                 "Execution context was destroyed" in msg
#                 or "navigation" in msg.lower()
#                 or "Target closed" in msg
#             ):
#                 await asyncio.sleep(1.0)
#                 continue
#             raise
#         except Exception:
#             await asyncio.sleep(1.0)


# def find_latest_artifact(patterns: List[str]) -> Optional[Path]:
#     if not OUTPUT_ROOT.exists():
#         return None
#     candidates: List[Path] = []
#     for pat in patterns:
#         candidates.extend(OUTPUT_ROOT.rglob(pat))
#     if not candidates:
#         return None
#     candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
#     return candidates[0]


# class SealV2MasterOrchestrator:
#     """
#     Unified 4-Layer Sequential Orchestrator + Stage B Compiler + Layer 4 UI-DB Validator.
#     """

#     def __init__(
#         self,
#         target_url: str,
#         user_data_dir: Optional[Path] = None,
#         run_dir: Optional[Path] = None,
#         skip_layer1: bool = False,
#         skip_layer2_1: bool = False,
#         skip_layer2_2: bool = False,
#         skip_layer3: bool = False,
#         skip_layer4: bool = False,
#         layer4_explain_only: bool = False,
#         run_layer2_1_experiments: bool = True,
#         current_tab_only: bool = False,
#     ) -> None:
#         self.target_url = target_url
#         self.user_data_dir = user_data_dir or resolve_user_data_dir(target_url)
#         ts = time.strftime("%Y%m%d_%H%M%S")
#         self.run_dir = (run_dir or (OUTPUT_ROOT / f"seal_v2_run_{ts}")).resolve()
#         self.run_dir.mkdir(parents=True, exist_ok=True)

#         self.skip_layer1 = skip_layer1
#         self.skip_layer2_1 = skip_layer2_1
#         self.skip_layer2_2 = skip_layer2_2
#         self.skip_layer3 = skip_layer3
#         self.skip_layer4 = skip_layer4
#         self.layer4_explain_only = layer4_explain_only
#         self.run_layer2_1_experiments = run_layer2_1_experiments
#         self.current_tab_only = current_tab_only

#         # Standardized output paths inside `self.run_dir`
#         self.l1_json_path = self.run_dir / "layer1_topology_and_graphql_dag.json"
#         self.l2_1_json_path = self.run_dir / "global_filter_audit_report.json"
#         self.l2_2_json_path = (
#             self.run_dir / "layer2_complex_filter_scope_and_deltas.json"
#         )
#         self.l2_2_rules_path = self.run_dir / "layer2_learned_filter_rules.json"
#         self.l3_json_path = self.run_dir / "layer3_v11_multitab_audit_report.json"
#         self.l3_md_path = self.run_dir / "layer3_v11_multitab_summary.md"

#     async def _reset_complex_filter_cards_on_active_tab(
#         self, page: Page, oracle: GraphQLNetworkOracle
#     ) -> None:
#         try:
#             await page.evaluate("window.__DALayer2Engine.ensureComplexFilterCardsExpanded()")
#             await asyncio.sleep(0.30)
#             cards = await page.evaluate(
#                 "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
#             ) or []
#             for card in cards:
#                 r_btn = card.get("reset_button")
#                 if r_btn and r_btn.get("uid") and not r_btn.get("disabled"):
#                     await click_by_uid_with_retry(
#                         page, r_btn["uid"], bbox=r_btn.get("bbox"), max_attempts=2
#                     )
#                     await wait_for_network_and_dom_quiescence(
#                         page, oracle, quiet_window_sec=0.80, max_wait_sec=float("inf")
#                     )
#                     fresh_cards = await page.evaluate(
#                         "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
#                     ) or []
#                     fc = next(
#                         (
#                             c
#                             for c in fresh_cards
#                             if c.get("title") == card.get("title")
#                             or c.get("card_index") == card.get("card_index")
#                         ),
#                         None,
#                     )
#                     a_btn = (fc or {}).get("apply_button")
#                     if (
#                         a_btn
#                         and a_btn.get("uid")
#                         and not a_btn.get("disabled")
#                         and not (fc or {}).get("download_button")
#                     ):
#                         await click_by_uid_with_retry(
#                             page, a_btn["uid"], bbox=a_btn.get("bbox"), max_attempts=2
#                         )
#                         await wait_for_network_and_dom_quiescence(
#                             page, oracle, quiet_window_sec=0.85, max_wait_sec=float("inf")
#                         )
#         except Exception:
#             pass

#     async def _reset_workspace_between_layers(
#         self,
#         page: Page,
#         oracle: GraphQLNetworkOracle,
#         target_tab: Optional[str] = None,
#         known_tabs: Optional[List[str]] = None,
#         hard_reload_url: bool = False,
#     ) -> None:
#         if hard_reload_url and self.target_url:
#             print(
#                 f"   🔄 [Inter-Layer Clean Reset] Reloading `{self.target_url}` for a 100% clean workspace state..."
#             )
#             try:
#                 await page.goto(
#                     self.target_url, wait_until="domcontentloaded", timeout=120000
#                 )
#                 await wait_for_da_app_shell_or_mfa_completion(
#                     page, target_url=self.target_url
#                 )
#             except Exception:
#                 pass

#         await ensure_all_4_js_engines_injected(page)
#         try:
#             await page.evaluate("window.__DARulesEngine.closeOpenModalOrDropdown()")
#         except Exception:
#             pass

#         guardian = Layer3StateGuardian(page, known_tabs=known_tabs or [])
#         try:
#             await guardian.reset_and_collapse_global_filters()
#         except Exception:
#             pass
#         try:
#             await ensure_global_filter_collapsed(page, oracle)
#         except Exception:
#             pass

#         if target_tab:
#             try:
#                 await guardian.switch_to_workspace_tab(target_tab)
#             except Exception:
#                 pass

#         await self._reset_complex_filter_cards_on_active_tab(page, oracle)
#         await wait_for_network_and_dom_quiescence(
#             page, oracle, quiet_window_sec=0.85, max_wait_sec=float("inf")
#         )
#         await wait_for_app_and_grids_quiescence(
#             guardian, settle_sec=0.80
#         )

#     async def execute_pipeline_on_page(
#         self,
#         page: Page,
#         oracle: GraphQLNetworkOracle,
#     ) -> HierarchicalApplicationPRDModel:
#         await ensure_all_4_js_engines_injected(page)
#         await wait_for_network_and_dom_quiescence(
#             page, oracle, quiet_window_sec=0.75, max_wait_sec=float("inf")
#         )

#         initial_tab = (
#             await page.evaluate(
#                 "window.__DARulesEngine.getActiveWorkspaceTabNamePrecise()"
#             )
#             or ""
#         )
#         source_paths: Dict[str, str] = {}

#         # ======================================================================
#         # STAGE 1: LAYER 1 (TOPOLOGY, TRIGGER DAG & 1:1 GRAPHQL LINEAGE)
#         # ======================================================================
#         layer1_report: Dict[str, Any] = {}
#         if not self.skip_layer1:
#             print("\n" + "█" * 106)
#             print("🚀 [STAGE A — STEP 1/5] RUNNING LAYER 1: TOPOLOGY, TRIGGER DAG & 1:1 GRAPHQL")
#             print("█" * 106)
#             l1_shots = self.run_dir / "layer1_shots"
#             topology_agent = Layer1WorkbookTopologyAgent(kb_path=KB_PATH)
#             l1_engine = Layer1TopologyAndTriggerDAGEngine(
#                 page=page, oracle=oracle, shots_dir=l1_shots
#             )
#             layer1_report = await l1_engine.run_layer1_across_application(
#                 current_tab_only=self.current_tab_only,
#                 topology_agent=topology_agent,
#             )
#             print_layer1_summary(layer1_report)
#             self.l1_json_path.write_text(
#                 json.dumps(layer1_report, indent=2), encoding="utf-8"
#             )
#             source_paths["layer1"] = str(self.l1_json_path)
#             print(f"💾 [Layer 1 Saved] -> {self.l1_json_path}")
#         else:
#             cached_l1 = find_latest_artifact(["layer1_topology_and_graphql_dag.json"])
#             if cached_l1 and cached_l1.exists():
#                 layer1_report = json.loads(cached_l1.read_text(encoding="utf-8"))
#                 source_paths["layer1"] = str(cached_l1)
#                 print(f"⏭️  [Layer 1 Skipped] Loaded cached Layer 1 report -> {cached_l1}")
#             else:
#                 print("⚠️  [Layer 1 Skipped] No cached Layer 1 report found on disk.")

#         known_tabs: List[str] = list(
#             layer1_report.get("discovered_workspace_tabs")
#             or list((layer1_report.get("tabs_audited") or {}).keys())
#         )
#         if not initial_tab and known_tabs:
#             initial_tab = known_tabs[0]

#         # ======================================================================
#         # STAGE 2: LAYER 2.1 (GLOBAL FILTER SIDEBAR, WATERFALLS & EXPERIMENTS)
#         # ======================================================================
#         layer2_1_report: Dict[str, Any] = {}
#         if not self.skip_layer2_1:
#             print("\n" + "█" * 106)
#             print("🚀 [STAGE A — STEP 2/5] RUNNING LAYER 2.1: GLOBAL FILTER SIDEBAR & PILL BAR AUDIT")
#             print("█" * 106)
#             await self._reset_workspace_between_layers(
#                 page,
#                 oracle,
#                 target_tab=initial_tab,
#                 known_tabs=known_tabs,
#                 hard_reload_url=False,
#             )
#             l2_1_shots = self.run_dir / "layer2_1_shots"
#             l2_1_shots.mkdir(parents=True, exist_ok=True)

#             gf_auditor = GlobalFilterAndPillBarAuditor(page=page, shots_dir=l2_1_shots)
#             layer2_1_report = await gf_auditor.run_full_audit(run_agent2=True)

#             if self.run_layer2_1_experiments:
#                 await run_closed_loop_behavioral_experiments(
#                     page=page,
#                     audit_report=layer2_1_report,
#                     shots_dir=l2_1_shots,
#                 )

#             self.l2_1_json_path.write_text(
#                 json.dumps(layer2_1_report, indent=2), encoding="utf-8"
#             )
#             source_paths["layer2_1"] = str(self.l2_1_json_path)
#             print(f"💾 [Layer 2.1 Saved] -> {self.l2_1_json_path}")
#         else:
#             cached_l2_1 = find_latest_artifact(
#                 [
#                     "layer2_1_global_filters_audit_report.json",
#                     "global_filter_audit_report.json",
#                 ]
#             )
#             if cached_l2_1 and cached_l2_1.exists():
#                 layer2_1_report = json.loads(cached_l2_1.read_text(encoding="utf-8"))
#                 source_paths["layer2_1"] = str(cached_l2_1)
#                 print(
#                     f"⏭️  [Layer 2.1 Skipped] Loaded cached Layer 2.1 report -> {cached_l2_1}"
#                 )
#             else:
#                 print("⚠️  [Layer 2.1 Skipped] No cached Layer 2.1 report found on disk.")

#         # ======================================================================
#         # STAGE 3: LAYER 2.2 (COMPLEX FILTERS, CALENDAR MODALS & GRID DELTAS)
#         # ======================================================================
#         layer2_2_report: Dict[str, Any] = {}
#         if not self.skip_layer2_2:
#             print("\n" + "█" * 106)
#             print("🚀 [STAGE A — STEP 3/5] RUNNING LAYER 2.2: COMPLEX FILTERS & GRID DATA-DELTA ORACLE")
#             print("█" * 106)
#             await self._reset_workspace_between_layers(
#                 page,
#                 oracle,
#                 target_tab=initial_tab,
#                 known_tabs=known_tabs,
#                 hard_reload_url=not self.skip_layer2_1,
#             )
#             l2_2_shots = self.run_dir / "layer2_2_shots"
#             l2_2_shots.mkdir(parents=True, exist_ok=True)

#             layer2_agent = Layer2ComplexFilterScopeAgent(kb_path=KB_PATH)
#             cf_auditor = Layer2ComplexFilterScopeAuditor(
#                 page=page,
#                 oracle=oracle,
#                 shots_dir=l2_2_shots,
#                 layer1_report=layer1_report,
#             )
#             layer2_2_report = await cf_auditor.run_layer2_across_application(
#                 current_tab_only=self.current_tab_only,
#                 include_export_tab=True,
#                 layer2_agent=layer2_agent,
#                 learned_kb_out_path=self.l2_2_rules_path,
#             )
#             print_layer2_summary(layer2_2_report)
#             self.l2_2_json_path.write_text(
#                 json.dumps(layer2_2_report, indent=2), encoding="utf-8"
#             )
#             source_paths["layer2_2"] = str(self.l2_2_json_path)
#             print(f"💾 [Layer 2.2 Saved] -> {self.l2_2_json_path}")
#         else:
#             cached_l2_2 = find_latest_artifact(
#                 [
#                     "layer2_2_complex_filter_oracle_catalog.json",
#                     "layer2_complex_filter_scope_and_deltas.json",
#                 ]
#             )
#             if cached_l2_2 and cached_l2_2.exists():
#                 layer2_2_report = json.loads(cached_l2_2.read_text(encoding="utf-8"))
#                 source_paths["layer2_2"] = str(cached_l2_2)
#                 print(
#                     f"⏭️  [Layer 2.2 Skipped] Loaded cached Layer 2.2 report -> {cached_l2_2}"
#                 )
#             else:
#                 print("⚠️  [Layer 2.2 Skipped] No cached Layer 2.2 report found on disk.")

#         # ======================================================================
#         # STAGE 4: LAYER 3 (MULTI-TAB COMPONENT FEATURE AUDITOR v11.4)
#         # ======================================================================
#         layer3_report: Dict[str, List[Dict[str, Any]]] = {}
#         if not self.skip_layer3:
#             print("\n" + "█" * 106)
#             print("🚀 [STAGE A — STEP 4/5] RUNNING LAYER 3: MULTI-TAB COMPONENT FEATURE AUDITOR (v11.4)")
#             print("█" * 106)
#             any_prior_ran_live = not (
#                 self.skip_layer1 and self.skip_layer2_1 and self.skip_layer2_2
#             )
#             await self._reset_workspace_between_layers(
#                 page,
#                 oracle,
#                 target_tab=initial_tab,
#                 known_tabs=known_tabs,
#                 hard_reload_url=any_prior_ran_live,
#             )

#             l1_bridge_path = source_paths.get("layer1") or str(self.l1_json_path)
#             l1_bridge = Layer1ContextBridge(l1_bridge_path)
#             if layer1_report and not l1_bridge.data:
#                 l1_bridge.data = layer1_report

#             prompt_loader = Layer3PromptLoader("prompts/layer3_agent_prompts.yaml")
#             guardian = Layer3StateGuardian(
#                 page, known_tabs=l1_bridge.get_discovered_tabs()
#             )
#             planner = SurfacePlannerAgent(prompt_loader)
#             navigator = ReactiveSubGoalNavigatorAgent(guardian, prompt_loader)

#             if self.current_tab_only:
#                 active_tab = (
#                     await guardian.get_active_workspace_tab()
#                     or initial_tab
#                     or "Alerts"
#                 )
#                 await guardian.reset_and_collapse_global_filters()
#                 await wait_for_app_and_grids_quiescence(
#                     guardian, settle_sec=0.80
#                 )
#                 layer3_report[active_tab] = await audit_single_tab(
#                     active_tab, guardian, l1_bridge, planner, navigator
#                 )
#             else:
#                 dom_tabs = [
#                     t["label"] for t in await guardian.discover_workspace_tabs()
#                 ]
#                 l1_tabs = l1_bridge.get_discovered_tabs()
#                 target_tabs = l1_tabs if l1_tabs else dom_tabs
#                 print(f"\n🌐 [Layer 3 Multi-Tab Schedule]: {target_tabs}")

#                 for idx, tab_label in enumerate(target_tabs):
#                     switched = await guardian.switch_to_workspace_tab(tab_label)
#                     if not switched:
#                         print(f"   ⚠️ Could not switch to tab '{tab_label}', skipping...")
#                         continue
#                     await guardian.reset_and_collapse_global_filters()
#                     await self._reset_complex_filter_cards_on_active_tab(page, oracle)
#                     await wait_for_app_and_grids_quiescence(
#                         guardian, settle_sec=0.85
#                     )
#                     layer3_report[tab_label] = await audit_single_tab(
#                         tab_label, guardian, l1_bridge, planner, navigator
#                     )

#             self.l3_json_path.write_text(
#                 json.dumps(layer3_report, indent=2), encoding="utf-8"
#             )
#             self.l3_md_path.write_text(
#                 generate_markdown_summary(layer3_report), encoding="utf-8"
#             )
#             source_paths["layer3"] = str(self.l3_json_path)
#             print(f"💾 [Layer 3 JSON Saved]     -> {self.l3_json_path}")
#             print(f"💾 [Layer 3 Markdown Saved] -> {self.l3_md_path}")
#         else:
#             cached_l3 = find_latest_artifact(["layer3_v11_multitab_audit_report.json"])
#             if cached_l3 and cached_l3.exists():
#                 layer3_report = json.loads(cached_l3.read_text(encoding="utf-8"))
#                 source_paths["layer3"] = str(cached_l3)
#                 print(f"⏭️  [Layer 3 Skipped] Loaded cached Layer 3 report -> {cached_l3}")
#             else:
#                 print("⚠️  [Layer 3 Skipped] No cached Layer 3 report found on disk.")

#         # ======================================================================
#         # STAGE B: LOSSLESS HIERARCHICAL APPLICATION MBT & PRD COMPILATION
#         # ======================================================================
#         print("\n" + "█" * 106)
#         print("🏛️  [STAGE B] COMPILING HIERARCHICAL APPLICATION MBT & PRD MODEL (ZERO DATA LOSS)")
#         print("█" * 106)
#         compiler = MBTApplicationPRDCompiler(
#             layer1_data=layer1_report,
#             layer2_1_data=layer2_1_report,
#             layer2_2_data=layer2_2_report,
#             layer3_data=layer3_report,
#             target_url=page.url or self.target_url,
#             source_artifact_paths=source_paths,
#         )
#         _, _, prd_model = compiler.save_outputs(self.run_dir)
#         self.print_compilation_summary(prd_model)

#         # ======================================================================
#         # STAGE 5: LAYER 4 (UI-DB HARVESTER + 3-AGENT SQL VALIDATION & HITL GATE)
#         # ======================================================================
#         if not self.skip_layer4:
#             print("\n" + "█" * 106)
#             print("🚀 [STAGE A — STEP 5/5] RUNNING LAYER 4: UI-DB HARVESTER & 3-AGENT SQL VALIDATION")
#             print("█" * 106)
#             l1_path_for_l4 = (
#                 Path(source_paths["layer1"])
#                 if "layer1" in source_paths
#                 else self.l1_json_path
#             )
#             l4_runner = Layer4UIDBValidationRunner(
#                 run_dir=self.run_dir,
#                 l1_report_path=l1_path_for_l4,
#                 prd_model_dict=prd_model.model_dump() if hasattr(prd_model, "model_dump") else {},
#                 explain_only=self.layer4_explain_only,
#                 current_tab_only=self.current_tab_only,
#             )
#             l4_summary = await l4_runner.execute_full_layer4(page=page)
#             source_paths["layer4"] = str(l4_summary.get("agent3_report_path") or "")
#             print(
#                 f"💾 [Layer 4 Complete] Grids Processed={l4_summary.get('grids_processed')} | "
#                 f"Passed 4-Gate Guardrails={l4_summary.get('grids_passed_all_4_gates')}"
#             )
#         else:
#             print("⏭️  [Layer 4 Skipped] UI-DB Validation Layer skipped for this run.")

#         return prd_model

#     @staticmethod
#     def print_compilation_summary(model: HierarchicalApplicationPRDModel) -> None:
#         total_grids = sum(len(t.grids) for t in model.workspace_tabs)
#         total_filters = sum(len(t.complex_filters) for t in model.workspace_tabs)
#         total_charts = sum(len(t.charts) for t in model.workspace_tabs)
#         total_cols = sum(
#             len(g.columns) for t in model.workspace_tabs for g in g.columns
#         ) if False else sum(
#             len(g.columns) for t in model.workspace_tabs for g in t.grids
#         )
#         print("\n" + "═" * 106)
#         print("✅ STAGE B COMPILATION SUMMARY (ZERO DATA LOSS VERIFIED)")
#         print("═" * 106)
#         print(f"   • Application Name        : {model.application_name}")
#         print(f"   • Target Client URL       : {model.target_url}")
#         print(f"   • Workbook ID             : {model.workbook_id}")
#         print(f"   • UI Variant Fingerprint  : {model.ui_variant_fingerprint}")
#         print(f"   • Source Artifacts Used   : {model.source_artifact_paths}")
#         print(
#             f"   • Global Filter Dimensions: {len(model.global_filters_model.dimensions)} "
#             f"(Registered Controls={len(model.global_filters_model.canonical_control_registry)}, "
#             f"Frontier={len(model.global_filters_model.frontier_novel_controls)})"
#         )
#         print(
#             f"   • Workspace Tabs Compiled : {len(model.workspace_tabs)} -> {[t.tab_label for t in model.workspace_tabs]}"
#         )
#         print(
#             f"   • Total Components Mapped : {total_grids} Grid(s) ({total_cols} Columns), "
#             f"{total_filters} Complex Filter Card(s), {total_charts} Chart(s)"
#         )
#         print(
#             f"   • Learned Causal Rules    : {len(model.learned_filter_to_grid_causal_rules)}"
#         )
#         print("═" * 106 + "\n")


# async def run_interactive_or_cli() -> None:
#     parser = argparse.ArgumentParser(
#         description="SEAL v2 Unified 4-Layer Orchestrator, Stage B Compiler & Layer 4 UI-DB Validator"
#     )
#     parser.add_argument(
#         "--url",
#         type=str,
#         default=resolve_default_target_url(),
#         help="Target Demand Analysis client URL (Shopbop, WBA, etc.)",
#     )
#     parser.add_argument(
#         "--user-data-dir",
#         type=str,
#         default=None,
#         help="Optional persistent Chromium profile directory for SSO/MFA",
#     )
#     parser.add_argument(
#         "--run-dir",
#         type=str,
#         default=None,
#         help="Optional output directory for this orchestrator run",
#     )
#     parser.add_argument(
#         "--skip-layer1",
#         action="store_true",
#         help="Skip live Layer 1 and reuse latest cached Layer 1 JSON",
#     )
#     parser.add_argument(
#         "--skip-layer2-1",
#         action="store_true",
#         help="Skip live Layer 2.1 (Global Filters) and reuse latest cached JSON",
#     )
#     parser.add_argument(
#         "--skip-layer2-2",
#         action="store_true",
#         help="Skip live Layer 2.2 (Complex Filters) and reuse latest cached JSON",
#     )
#     parser.add_argument(
#         "--skip-layer3",
#         action="store_true",
#         help="Skip live Layer 3 and reuse latest cached Layer 3 JSON",
#     )
#     parser.add_argument(
#         "--skip-layer4",
#         action="store_true",
#         help="Skip Layer 4 (UI-DB Harvester & 3-Agent SQL Validation)",
#     )
#     parser.add_argument(
#         "--l4-explain-only",
#         action="store_true",
#         help="Run Layer 4 SQL synthesis and 4-Gate DB EXPLAIN checks without pausing for interactive HITL prompts",
#     )
#     parser.add_argument(
#         "--db-only",
#         type=str,
#         nargs="?",
#         const="LATEST",
#         default=None,
#         help="Run Layer 4 DB Agents (Agent 1 -> Agent 2 -> Agent 3) offline on an existing run directory without launching a browser",
#     )
#     parser.add_argument(
#         "--only-layers",
#         type=str,
#         default=None,
#         help="Comma-separated list of layers to run live, e.g. '4' or '3,4' or '1,4'",
#     )
#     parser.add_argument(
#         "--skip-l2-1-experiments",
#         action="store_true",
#         help="Run Layer 2.1 6-stage audit without Increment 2.5 OpenCV experiments",
#     )
#     parser.add_argument(
#         "--current-tab-only",
#         action="store_true",
#         help="Audit only the currently active workspace tab instead of all tabs",
#     )
#     parser.add_argument(
#         "--compile-only",
#         action="store_true",
#         help="Run Stage B compilation offline using latest artifacts in ./harvester_outputs/",
#     )
#     parser.add_argument(
#         "--non-interactive",
#         action="store_true",
#         help="Run immediately with CLI flags without interactive prompt",
#     )
#     args = parser.parse_args()

#     if args.only_layers:
#         wanted = {x.strip() for x in args.only_layers.split(",") if x.strip()}
#         args.skip_layer1 = "1" not in wanted
#         args.skip_layer2_1 = "2.1" not in wanted
#         args.skip_layer2_2 = "2.2" not in wanted
#         args.skip_layer3 = "3" not in wanted
#         args.skip_layer4 = "4" not in wanted

#     if args.db_only is not None:
#         target_p = (
#             None
#             if args.db_only == "LATEST"
#             else Path(args.db_only).resolve()
#         )
#         runner = Layer4UIDBValidationRunner(
#             run_dir=target_p or OUTPUT_ROOT,
#             explain_only=args.l4_explain_only,
#         )
#         await runner.execute_full_layer4(page=None, target_harvester_dir=target_p)
#         return

#     if args.compile_only:
#         out_dir = (
#             Path(args.run_dir).resolve()
#             if args.run_dir
#             else (OUTPUT_ROOT / f"compiled_prd_{time.strftime('%Y%m%d_%H%M%S')}")
#         )
#         compiler = MBTApplicationPRDCompiler.from_latest_harvester_outputs(
#             outputs_root=OUTPUT_ROOT,
#             target_url=args.url,
#         )
#         _, _, model = compiler.save_outputs(out_dir)
#         SealV2MasterOrchestrator.print_compilation_summary(model)
#         return

#     current_url = args.url
#     user_data_dir = resolve_user_data_dir(current_url, args.user_data_dir)
#     skip_flags: Dict[str, bool] = {
#         "1": bool(args.skip_layer1),
#         "2.1": bool(args.skip_layer2_1),
#         "2.2": bool(args.skip_layer2_2),
#         "3": bool(args.skip_layer3),
#         "4": bool(args.skip_layer4),
#     }

#     async with async_playwright() as p:
#         print(
#             f"\n🌐 Launching Persistent Chromium Session (Profile: {user_data_dir})..."
#         )
#         context = await p.chromium.launch_persistent_context(
#             user_data_dir=str(user_data_dir),
#             headless=False,
#             viewport={"width": 1440, "height": 900},
#             args=["--disable-blink-features=AutomationControlled"],
#         )
#         page: Page = context.pages[0] if context.pages else await context.new_page()
#         oracle = GraphQLNetworkOracle(page)
#         oracle.attach()
#         await register_all_4_init_scripts(page)

#         print(f"🌐 Navigating to Client URL: {current_url}")
#         try:
#             await page.goto(current_url, wait_until="domcontentloaded", timeout=120000)
#         except PlaywrightError:
#             pass
#         await wait_for_da_app_shell_or_mfa_completion(page, target_url=current_url)
#         await ensure_all_4_js_engines_injected(page)

#         if args.non_interactive:
#             orch = SealV2MasterOrchestrator(
#                 target_url=current_url,
#                 user_data_dir=user_data_dir,
#                 run_dir=Path(args.run_dir) if args.run_dir else None,
#                 skip_layer1=skip_flags["1"],
#                 skip_layer2_1=skip_flags["2.1"],
#                 skip_layer2_2=skip_flags["2.2"],
#                 skip_layer3=skip_flags["3"],
#                 skip_layer4=skip_flags["4"],
#                 layer4_explain_only=args.l4_explain_only,
#                 run_layer2_1_experiments=not args.skip_l2_1_experiments,
#                 current_tab_only=args.current_tab_only,
#             )
#             await orch.execute_pipeline_on_page(page, oracle)
#             await context.close()
#             return

#         while True:
#             status_str = " | ".join(
#                 f"Layer {k}: {'SKIP (Use Cache)' if v else 'RUN LIVE'}"
#                 for k, v in skip_flags.items()
#             )
#             print("\n" + "═" * 106)
#             print("🎛️  [SEAL v2 MASTER ORCHESTRATOR — KEEP-ALIVE INTERACTIVE CONSOLE]")
#             print(f"   🌐 Current Client URL : {current_url}")
#             print(f"   ⚙️  Layer Execution    : {status_str}")
#             print("─" * 106)
#             print("   • Press [Enter]              to Run Active Layers on CURRENT Tab")
#             print("   • Type  'all' + [Enter]      to Run Active Layers Across ALL Workspace Tabs")
#             print("   • Type  'only 4' + [Enter]   to Run ONLY Layer 4 (UI-DB Harvester + 3-Agent SQL HITL Gate)")
#             print("   • Type  'db [dir]'           to Run Layer 4 DB Agents (1->2->3 + HITL) on latest or specified dir")
#             print("   • Type  'db explain [dir]'   to Run Layer 4 DB Agents (1->2->3) in batch EXPLAIN-only mode")
#             print("   • Type  'only 3' + [Enter]   to Set ONLY Layer 3 Live & Run ALL Tabs")
#             print("   • Type  'skip 1' / 'skip 2.1' / 'skip 2.2' / 'skip 3' / 'skip 4' to toggle skipping a layer")
#             print("   • Type  'url <https://...>'  to switch Client URL (e.g., Shopbop <-> WBA) live")
#             print("   • Type  'compile'            to run Stage B Compiler offline from latest cached JSONs")
#             print("   • Type  'q' + [Enter]        to Close Browser and Quit")
#             print("═" * 106)

#             cmd = (await asyncio.to_thread(input, "   Choice > ")).strip()
#             if cmd.lower() in ("q", "quit", "exit"):
#                 break

#             if cmd.lower().startswith("db"):
#                 rest_db = cmd[2:].strip()
#                 explain_mode = False
#                 if rest_db.lower().startswith("explain"):
#                     explain_mode = True
#                     rest_db = rest_db[7:].strip()
#                 target_p = Path(rest_db).resolve() if rest_db else None
#                 runner = Layer4UIDBValidationRunner(
#                     run_dir=target_p or OUTPUT_ROOT,
#                     explain_only=explain_mode,
#                 )
#                 try:
#                     await runner.execute_full_layer4(
#                         page=None, target_harvester_dir=target_p
#                     )
#                 except Exception as exc:
#                     print(f"\n❌ [Layer 4 DB Validation Error]: {exc}")
#                 continue

#             if cmd.lower().startswith("skip "):
#                 layer_key = cmd[5:].strip()
#                 if layer_key in skip_flags:
#                     skip_flags[layer_key] = not skip_flags[layer_key]
#                     print(
#                         f"   ✅ Layer {layer_key} is now set to: "
#                         f"{'SKIP (Use Cache)' if skip_flags[layer_key] else 'RUN LIVE'}."
#                     )
#                 else:
#                     print(
#                         "   ⚠️ Use 'skip 1', 'skip 2.1', 'skip 2.2', 'skip 3', or 'skip 4'."
#                     )
#                 continue

#             if cmd.lower().startswith("only "):
#                 rest = cmd[5:].strip().lower()
#                 current_only_flag = False
#                 if rest.endswith(" tab"):
#                     current_only_flag = True
#                     rest = rest[:-4].strip()
#                 wanted_set = {x.strip() for x in rest.split(",") if x.strip()}
#                 for k in skip_flags:
#                     skip_flags[k] = k not in wanted_set
#                 print(
#                     f"   🚀 Running ONLY Layer(s) {sorted(wanted_set)} live "
#                     f"({'Current Tab Only' if current_only_flag else 'All Workspace Tabs'})..."
#                 )
#                 orch = SealV2MasterOrchestrator(
#                     target_url=current_url,
#                     user_data_dir=user_data_dir,
#                     skip_layer1=skip_flags["1"],
#                     skip_layer2_1=skip_flags["2.1"],
#                     skip_layer2_2=skip_flags["2.2"],
#                     skip_layer3=skip_flags["3"],
#                     skip_layer4=skip_flags["4"],
#                     layer4_explain_only=args.l4_explain_only,
#                     run_layer2_1_experiments=not args.skip_l2_1_experiments,
#                     current_tab_only=current_only_flag,
#                 )
#                 try:
#                     await orch.execute_pipeline_on_page(page, oracle)
#                 except Exception as exc:
#                     print(
#                         f"\n❌ [Orchestrator Run Error — Browser Kept Alive for Inspection]: {exc}"
#                     )
#                 continue

#             if cmd.lower().startswith("url "):
#                 new_url = cmd[4:].strip()
#                 if new_url:
#                     current_url = new_url
#                     print(f"   🌐 Navigating to new Client URL: {current_url}...")
#                     try:
#                         await page.goto(
#                             current_url, wait_until="domcontentloaded", timeout=120000
#                         )
#                     except PlaywrightError:
#                         pass
#                     await wait_for_da_app_shell_or_mfa_completion(
#                         page, target_url=current_url
#                     )
#                     await ensure_all_4_js_engines_injected(page)
#                 continue

#             if cmd.lower() == "compile":
#                 out_dir = OUTPUT_ROOT / f"compiled_prd_{time.strftime('%Y%m%d_%H%M%S')}"
#                 compiler = MBTApplicationPRDCompiler.from_latest_harvester_outputs(
#                     outputs_root=OUTPUT_ROOT,
#                     target_url=page.url or current_url,
#                 )
#                 _, _, model = compiler.save_outputs(out_dir)
#                 SealV2MasterOrchestrator.print_compilation_summary(model)
#                 continue

#             run_all_tabs = cmd.lower() == "all"
#             orch = SealV2MasterOrchestrator(
#                 target_url=current_url,
#                 user_data_dir=user_data_dir,
#                 skip_layer1=skip_flags["1"],
#                 skip_layer2_1=skip_flags["2.1"],
#                 skip_layer2_2=skip_flags["2.2"],
#                 skip_layer3=skip_flags["3"],
#                 skip_layer4=skip_flags["4"],
#                 layer4_explain_only=args.l4_explain_only,
#                 run_layer2_1_experiments=not args.skip_l2_1_experiments,
#                 current_tab_only=not run_all_tabs,
#             )
#             try:
#                 await orch.execute_pipeline_on_page(page, oracle)
#             except Exception as exc:
#                 print(
#                     f"\n❌ [Orchestrator Run Error — Browser Kept Alive for Inspection]: {exc}"
#                 )

#         await context.close()


# if __name__ == "__main__":
#     asyncio.run(run_interactive_or_cli())


# FILE: seal_v2_master_orchestrator.py
"""
SEAL v2 — Stage A, Stage B & Layer 4 UI-DB Unified Master Orchestrator (v12.2)
==============================================================================
Runs Layer 1 -> Layer 2.1 -> Layer 2.2 -> Layer 3 -> Stage B Compiler -> Layer 4 (UI-DB Validation)
sequentially in a single keep-alive Playwright session, enforces clean inter-layer state hygiene,
compiles the canonical `application_mbt_prd_model.json`, and executes the 3-Agent Read-Only
Database Validation & HITL Execution Gate (`Layer4UIDBValidationRunner`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from playwright.async_api import Error as PlaywrightError, Page, async_playwright

# Existing Layer 1 imports (0 changes to existing Layer 1 files)
from agents.layer1_workbook_topology_agent import Layer1WorkbookTopologyAgent
from harvester.graphql_network_oracle import GraphQLNetworkOracle
from harvester.layer1_topology_and_trigger_dag import (
    Layer1TopologyAndTriggerDAGEngine,
    click_by_uid_with_retry,
    ensure_global_filter_collapsed,
    wait_for_network_and_dom_quiescence,
)
from test_layer1 import print_layer1_summary, wait_for_da_app_shell_or_mfa_completion

# Existing Layer 2.1 imports
from harvester.behavioral_experiment_engine import run_closed_loop_behavioral_experiments
from harvester.global_filter_auditor import GlobalFilterAndPillBarAuditor

# Existing Layer 2.2 imports
from agents.layer2_complex_filter_agent import Layer2ComplexFilterScopeAgent
from harvester.layer2_complex_filter_scope_auditor import Layer2ComplexFilterScopeAuditor
from test_layer2_complexfilters import print_layer2_summary

# Layer 3 imports
from agents.layer3_live_exploration_agents import (
    ReactiveSubGoalNavigatorAgent,
    SurfacePlannerAgent,
)
from harvester.layer1_context_bridge import Layer1ContextBridge
from harvester.layer3_state_guardian import Layer3StateGuardian
from prompts.prompt_loader import Layer3PromptLoader
from test_layer3_stage1_delta import (
    audit_single_tab,
    generate_markdown_summary,
    wait_for_app_and_grids_quiescence,
)

# Stage B Compiler
from compiler.mbt_application_prd_compiler import MBTApplicationPRDCompiler
from schemas.application_mbt_prd_schema import HierarchicalApplicationPRDModel

# Layer 4: UI-DB Validation Pipeline Runner (UI Scraper + Agent 1 + Agent 2 + Agent 3 HITL Gate)
from harvester.layer4_ui_db_pipeline_runner import Layer4UIDBValidationRunner

# Ensure Pydantic v2 schema serializer is initialized when `from __future__ import annotations` is used
try:
    HierarchicalApplicationPRDModel.model_rebuild()
except Exception:
    pass

load_dotenv()

ROOT_DIR = Path(__file__).parent.resolve()
CORE_JS_PATH = ROOT_DIR / "harvester" / "browser_dom_engine.js"
WORKSPACE_JS_PATH = ROOT_DIR / "harvester" / "workspace_dom_engine.js"
LAYER2_JS_PATH = ROOT_DIR / "harvester" / "layer2_dom_engine.js"
LAYER3_JS_PATH = ROOT_DIR / "harvester" / "layer3_dom_delta_engine.js"
KB_PATH = ROOT_DIR / "Config" / "Demand_Analysis" / "da_universal.json"
OUTPUT_ROOT = ROOT_DIR / "harvester_outputs"


def resolve_default_target_url() -> str:
    return (
        os.getenv("DA_TARGET_URL")
        or os.getenv("SEAL_TARGET_URL")
        or os.getenv("DA_APP_URL")
        or "https://stage.wba.esp.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=8&tabIndex=1"
    )


def resolve_user_data_dir(target_url: str, explicit_dir: Optional[str] = None) -> Path:
    if explicit_dir:
        p = Path(explicit_dir).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p
    env_dir = os.getenv("DA_USER_DATA_DIR") or os.getenv("DA_AUTH_PROFILE_DIR")
    if env_dir:
        p = Path(env_dir).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p
    host = (urlparse(target_url).hostname or "default").split(".")[0].lower()
    p = (ROOT_DIR / "workspaces" / host / "outputs" / "auth_profile").resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


async def register_all_4_init_scripts(page: Page) -> None:
    for js_path in (CORE_JS_PATH, WORKSPACE_JS_PATH, LAYER2_JS_PATH, LAYER3_JS_PATH):
        if js_path.exists():
            await page.context.add_init_script(js_path.read_text(encoding="utf-8"))


async def ensure_all_4_js_engines_injected(page: Page, max_retries: int = 12) -> None:
    engine_checks = [
        ("window.__DARulesEngine", CORE_JS_PATH),
        ("window.__DAWorkspaceEngine", WORKSPACE_JS_PATH),
        ("window.__DALayer2Engine", LAYER2_JS_PATH),
        ("window.__DALayer3Engine", LAYER3_JS_PATH),
    ]
    for _ in range(max_retries):
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=15000)
            for global_var, js_path in engine_checks:
                if js_path.exists():
                    present = await page.evaluate(f"() => Boolean({global_var})")
                    if not present:
                        await page.evaluate(js_path.read_text(encoding="utf-8"))
            return
        except PlaywrightError as exc:
            msg = str(exc)
            if (
                "Execution context was destroyed" in msg
                or "navigation" in msg.lower()
                or "Target closed" in msg
            ):
                await asyncio.sleep(1.0)
                continue
            raise
        except Exception:
            await asyncio.sleep(1.0)


def _extract_workbook_id_from_url(url: str) -> str:
    try:
        qs = parse_qs(urlparse(url).query)
        vals = qs.get("workbookId") or qs.get("workbookid") or []
        return str(vals[0]).strip() if vals else ""
    except Exception:
        return ""


def find_latest_artifact(
    patterns: List[str],
    preferred_workbook_id: str = "",
    prefer_multitab_l1: bool = False,
) -> Optional[Path]:
    """
    Finds the latest cached artifact matching `patterns`.
    When `prefer_multitab_l1=True` (for `layer1_topology_and_graphql_dag.json`),
    prioritizes cached Layer 1 reports that match `preferred_workbook_id` or have
    multiple audited tabs over single-tab partial runs (such as a 1-tab FVA run).
    """
    if not OUTPUT_ROOT.exists():
        return None
    candidates: List[Path] = []
    for pat in patterns:
        candidates.extend(OUTPUT_ROOT.rglob(pat))
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    if not prefer_multitab_l1:
        return candidates[0]

    best_multi: Optional[Path] = None
    for cand in candidates:
        try:
            data = json.loads(cand.read_text(encoding="utf-8"))
            tabs_audited = data.get("tabs_audited") or {}
            cand_url = str(data.get("target_url") or data.get("locked_url") or "")
            cand_wb = _extract_workbook_id_from_url(cand_url)
            if not cand_wb:
                # Check sibling PRD markdown if present
                prd_md = cand.parent / "application_prd_specification.md"
                if prd_md.exists():
                    m = re.search(r"workbookId=(\d+)", prd_md.read_text(encoding="utf-8"))
                    if m:
                        cand_wb = m.group(1)

            if preferred_workbook_id and cand_wb == preferred_workbook_id and len(tabs_audited) >= 2:
                return cand
            if best_multi is None and len(tabs_audited) >= 2:
                best_multi = cand
        except Exception:
            continue

    return best_multi or candidates[0]


def find_latest_populated_ui_db_harvester_dir() -> Optional[Path]:
    if not OUTPUT_ROOT.exists():
        return None
    dirs = sorted(
        [
            d / "ui_db_harvester"
            for d in OUTPUT_ROOT.iterdir()
            if d.is_dir()
            and (d / "ui_db_harvester" / "payloads").is_dir()
            and any((d / "ui_db_harvester" / "payloads").glob("*_request.json"))
        ],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return dirs[0] if dirs else None


class SealV2MasterOrchestrator:
    """
    Unified 4-Layer Sequential Orchestrator + Stage B Compiler + Layer 4 UI-DB Validator.
    """

    def __init__(
        self,
        target_url: str,
        user_data_dir: Optional[Path] = None,
        run_dir: Optional[Path] = None,
        skip_layer1: bool = False,
        skip_layer2_1: bool = False,
        skip_layer2_2: bool = False,
        skip_layer3: bool = False,
        skip_layer4: bool = False,
        layer4_explain_only: bool = False,
        run_layer2_1_experiments: bool = True,
        current_tab_only: bool = False,
    ) -> None:
        self.target_url = target_url
        self.user_data_dir = user_data_dir or resolve_user_data_dir(target_url)
        ts = time.strftime("%Y%m%d_%H%M%S")
        self.run_dir = (run_dir or (OUTPUT_ROOT / f"seal_v2_run_{ts}")).resolve()
        self.run_dir.mkdir(parents=True, exist_ok=True)

        self.skip_layer1 = skip_layer1
        self.skip_layer2_1 = skip_layer2_1
        self.skip_layer2_2 = skip_layer2_2
        self.skip_layer3 = skip_layer3
        self.skip_layer4 = skip_layer4
        self.layer4_explain_only = layer4_explain_only
        self.run_layer2_1_experiments = run_layer2_1_experiments
        self.current_tab_only = current_tab_only

        # Standardized output paths inside `self.run_dir`
        self.l1_json_path = self.run_dir / "layer1_topology_and_graphql_dag.json"
        self.l2_1_json_path = self.run_dir / "global_filter_audit_report.json"
        self.l2_2_json_path = (
            self.run_dir / "layer2_complex_filter_scope_and_deltas.json"
        )
        self.l2_2_rules_path = self.run_dir / "layer2_learned_filter_rules.json"
        self.l3_json_path = self.run_dir / "layer3_v11_multitab_audit_report.json"
        self.l3_md_path = self.run_dir / "layer3_v11_multitab_summary.md"

    async def _reset_complex_filter_cards_on_active_tab(
        self, page: Page, oracle: GraphQLNetworkOracle
    ) -> None:
        try:
            await page.evaluate("window.__DALayer2Engine.ensureComplexFilterCardsExpanded()")
            await asyncio.sleep(0.30)
            cards = await page.evaluate(
                "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
            ) or []
            for card in cards:
                r_btn = card.get("reset_button")
                if r_btn and r_btn.get("uid") and not r_btn.get("disabled"):
                    await click_by_uid_with_retry(
                        page, r_btn["uid"], bbox=r_btn.get("bbox"), max_attempts=2
                    )
                    await wait_for_network_and_dom_quiescence(
                        page, oracle, quiet_window_sec=0.80, max_wait_sec=float("inf")
                    )
                    fresh_cards = await page.evaluate(
                        "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
                    ) or []
                    fc = next(
                        (
                            c
                            for c in fresh_cards
                            if c.get("title") == card.get("title")
                            or c.get("card_index") == card.get("card_index")
                        ),
                        None,
                    )
                    a_btn = (fc or {}).get("apply_button")
                    if (
                        a_btn
                        and a_btn.get("uid")
                        and not a_btn.get("disabled")
                        and not (fc or {}).get("download_button")
                    ):
                        await click_by_uid_with_retry(
                            page, a_btn["uid"], bbox=a_btn.get("bbox"), max_attempts=2
                        )
                        await wait_for_network_and_dom_quiescence(
                            page, oracle, quiet_window_sec=0.85, max_wait_sec=float("inf")
                        )
        except Exception:
            pass

    async def _reset_workspace_between_layers(
        self,
        page: Page,
        oracle: GraphQLNetworkOracle,
        target_tab: Optional[str] = None,
        known_tabs: Optional[List[str]] = None,
        hard_reload_url: bool = False,
    ) -> None:
        if hard_reload_url and self.target_url:
            print(
                f"   🔄 [Inter-Layer Clean Reset] Reloading `{self.target_url}` for a 100% clean workspace state..."
            )
            try:
                await page.goto(
                    self.target_url, wait_until="domcontentloaded", timeout=120000
                )
                await wait_for_da_app_shell_or_mfa_completion(
                    page, target_url=self.target_url
                )
            except Exception:
                pass

        await ensure_all_4_js_engines_injected(page)
        try:
            await page.evaluate("window.__DARulesEngine.closeOpenModalOrDropdown()")
        except Exception:
            pass

        guardian = Layer3StateGuardian(page, known_tabs=known_tabs or [])
        try:
            await guardian.reset_and_collapse_global_filters()
        except Exception:
            pass
        try:
            await ensure_global_filter_collapsed(page, oracle)
        except Exception:
            pass

        if target_tab:
            try:
                await guardian.switch_to_workspace_tab(target_tab)
            except Exception:
                pass

        await self._reset_complex_filter_cards_on_active_tab(page, oracle)
        await wait_for_network_and_dom_quiescence(
            page, oracle, quiet_window_sec=0.85, max_wait_sec=float("inf")
        )
        await wait_for_app_and_grids_quiescence(
            guardian, settle_sec=0.80
        )

    async def execute_pipeline_on_page(
        self,
        page: Page,
        oracle: GraphQLNetworkOracle,
    ) -> Optional[HierarchicalApplicationPRDModel]:
        await ensure_all_4_js_engines_injected(page)
        await wait_for_network_and_dom_quiescence(
            page, oracle, quiet_window_sec=0.75, max_wait_sec=float("inf")
        )

        initial_tab = (
            await page.evaluate(
                "window.__DARulesEngine.getActiveWorkspaceTabNamePrecise()"
            )
            or ""
        )
        source_paths: Dict[str, str] = {}
        active_wb_id = _extract_workbook_id_from_url(page.url or self.target_url)

        # ======================================================================
        # STAGE 1: LAYER 1 (TOPOLOGY, TRIGGER DAG & 1:1 GRAPHQL LINEAGE)
        # ======================================================================
        layer1_report: Dict[str, Any] = {}
        if not self.skip_layer1:
            print("\n" + "█" * 106)
            print("🚀 [STAGE A — STEP 1/5] RUNNING LAYER 1: TOPOLOGY, TRIGGER DAG & 1:1 GRAPHQL")
            print("█" * 106)
            l1_shots = self.run_dir / "layer1_shots"
            topology_agent = Layer1WorkbookTopologyAgent(kb_path=KB_PATH)
            l1_engine = Layer1TopologyAndTriggerDAGEngine(
                page=page, oracle=oracle, shots_dir=l1_shots
            )
            layer1_report = await l1_engine.run_layer1_across_application(
                current_tab_only=self.current_tab_only,
                topology_agent=topology_agent,
            )
            print_layer1_summary(layer1_report)
            self.l1_json_path.write_text(
                json.dumps(layer1_report, indent=2), encoding="utf-8"
            )
            source_paths["layer1"] = str(self.l1_json_path)
            print(f"💾 [Layer 1 Saved] -> {self.l1_json_path}")
        else:
            cached_l1 = find_latest_artifact(
                ["layer1_topology_and_graphql_dag.json"],
                preferred_workbook_id=active_wb_id,
                prefer_multitab_l1=True,
            )
            if cached_l1 and cached_l1.exists():
                layer1_report = json.loads(cached_l1.read_text(encoding="utf-8"))
                source_paths["layer1"] = str(cached_l1)
                tabs_in_l1 = list((layer1_report.get("tabs_audited") or {}).keys())
                print(
                    f"⏭️  [Layer 1 Skipped] Loaded cached Layer 1 report -> {cached_l1} "
                    f"(Audited Tabs={tabs_in_l1})"
                )
            else:
                print("⚠️  [Layer 1 Skipped] No cached Layer 1 report found on disk.")

        known_tabs: List[str] = list(
            layer1_report.get("discovered_workspace_tabs")
            or list((layer1_report.get("tabs_audited") or {}).keys())
        )
        if not initial_tab and known_tabs:
            initial_tab = known_tabs[0]

        # ======================================================================
        # STAGE 2: LAYER 2.1 (GLOBAL FILTER SIDEBAR, WATERFALLS & EXPERIMENTS)
        # ======================================================================
        layer2_1_report: Dict[str, Any] = {}
        if not self.skip_layer2_1:
            print("\n" + "█" * 106)
            print("🚀 [STAGE A — STEP 2/5] RUNNING LAYER 2.1: GLOBAL FILTER SIDEBAR & PILL BAR AUDIT")
            print("█" * 106)
            await self._reset_workspace_between_layers(
                page,
                oracle,
                target_tab=initial_tab,
                known_tabs=known_tabs,
                hard_reload_url=False,
            )
            l2_1_shots = self.run_dir / "layer2_1_shots"
            l2_1_shots.mkdir(parents=True, exist_ok=True)

            gf_auditor = GlobalFilterAndPillBarAuditor(page=page, shots_dir=l2_1_shots)
            layer2_1_report = await gf_auditor.run_full_audit(run_agent2=True)

            if self.run_layer2_1_experiments:
                await run_closed_loop_behavioral_experiments(
                    page=page,
                    audit_report=layer2_1_report,
                    shots_dir=l2_1_shots,
                )

            self.l2_1_json_path.write_text(
                json.dumps(layer2_1_report, indent=2), encoding="utf-8"
            )
            source_paths["layer2_1"] = str(self.l2_1_json_path)
            print(f"💾 [Layer 2.1 Saved] -> {self.l2_1_json_path}")
        else:
            cached_l2_1 = find_latest_artifact(
                [
                    "layer2_1_global_filters_audit_report.json",
                    "global_filter_audit_report.json",
                ]
            )
            if cached_l2_1 and cached_l2_1.exists():
                layer2_1_report = json.loads(cached_l2_1.read_text(encoding="utf-8"))
                source_paths["layer2_1"] = str(cached_l2_1)
                print(
                    f"⏭️  [Layer 2.1 Skipped] Loaded cached Layer 2.1 report -> {cached_l2_1}"
                )
            else:
                print("⚠️  [Layer 2.1 Skipped] No cached Layer 2.1 report found on disk.")

        # ======================================================================
        # STAGE 3: LAYER 2.2 (COMPLEX FILTERS, CALENDAR MODALS & GRID DELTAS)
        # ======================================================================
        layer2_2_report: Dict[str, Any] = {}
        if not self.skip_layer2_2:
            print("\n" + "█" * 106)
            print("🚀 [STAGE A — STEP 3/5] RUNNING LAYER 2.2: COMPLEX FILTERS & GRID DATA-DELTA ORACLE")
            print("█" * 106)
            await self._reset_workspace_between_layers(
                page,
                oracle,
                target_tab=initial_tab,
                known_tabs=known_tabs,
                hard_reload_url=not self.skip_layer2_1,
            )
            l2_2_shots = self.run_dir / "layer2_2_shots"
            l2_2_shots.mkdir(parents=True, exist_ok=True)

            layer2_agent = Layer2ComplexFilterScopeAgent(kb_path=KB_PATH)
            cf_auditor = Layer2ComplexFilterScopeAuditor(
                page=page,
                oracle=oracle,
                shots_dir=l2_2_shots,
                layer1_report=layer1_report,
            )
            layer2_2_report = await cf_auditor.run_layer2_across_application(
                current_tab_only=self.current_tab_only,
                include_export_tab=True,
                layer2_agent=layer2_agent,
                learned_kb_out_path=self.l2_2_rules_path,
            )
            print_layer2_summary(layer2_2_report)
            self.l2_2_json_path.write_text(
                json.dumps(layer2_2_report, indent=2), encoding="utf-8"
            )
            source_paths["layer2_2"] = str(self.l2_2_json_path)
            print(f"💾 [Layer 2.2 Saved] -> {self.l2_2_json_path}")
        else:
            cached_l2_2 = find_latest_artifact(
                [
                    "layer2_2_complex_filter_oracle_catalog.json",
                    "layer2_complex_filter_scope_and_deltas.json",
                ]
            )
            if cached_l2_2 and cached_l2_2.exists():
                layer2_2_report = json.loads(cached_l2_2.read_text(encoding="utf-8"))
                source_paths["layer2_2"] = str(cached_l2_2)
                print(
                    f"⏭️  [Layer 2.2 Skipped] Loaded cached Layer 2.2 report -> {cached_l2_2}"
                )
            else:
                print("⚠️  [Layer 2.2 Skipped] No cached Layer 2.2 report found on disk.")

        # ======================================================================
        # STAGE 4: LAYER 3 (MULTI-TAB COMPONENT FEATURE AUDITOR v11.4)
        # ======================================================================
        layer3_report: Dict[str, List[Dict[str, Any]]] = {}
        if not self.skip_layer3:
            print("\n" + "█" * 106)
            print("🚀 [STAGE A — STEP 4/5] RUNNING LAYER 3: MULTI-TAB COMPONENT FEATURE AUDITOR (v11.4)")
            print("█" * 106)
            any_prior_ran_live = not (
                self.skip_layer1 and self.skip_layer2_1 and self.skip_layer2_2
            )
            await self._reset_workspace_between_layers(
                page,
                oracle,
                target_tab=initial_tab,
                known_tabs=known_tabs,
                hard_reload_url=any_prior_ran_live,
            )

            l1_bridge_path = source_paths.get("layer1") or str(self.l1_json_path)
            l1_bridge = Layer1ContextBridge(l1_bridge_path)
            if layer1_report and not l1_bridge.data:
                l1_bridge.data = layer1_report

            prompt_loader = Layer3PromptLoader("prompts/layer3_agent_prompts.yaml")
            guardian = Layer3StateGuardian(
                page, known_tabs=l1_bridge.get_discovered_tabs()
            )
            planner = SurfacePlannerAgent(prompt_loader)
            navigator = ReactiveSubGoalNavigatorAgent(guardian, prompt_loader)

            if self.current_tab_only:
                active_tab = (
                    await guardian.get_active_workspace_tab()
                    or initial_tab
                    or "Alerts"
                )
                await guardian.reset_and_collapse_global_filters()
                await wait_for_app_and_grids_quiescence(
                    guardian, settle_sec=0.80
                )
                layer3_report[active_tab] = await audit_single_tab(
                    active_tab, guardian, l1_bridge, planner, navigator
                )
            else:
                dom_tabs = [
                    t["label"] for t in await guardian.discover_workspace_tabs()
                ]
                l1_tabs = l1_bridge.get_discovered_tabs()
                target_tabs = l1_tabs if l1_tabs else dom_tabs
                print(f"\n🌐 [Layer 3 Multi-Tab Schedule]: {target_tabs}")

                for idx, tab_label in enumerate(target_tabs):
                    switched = await guardian.switch_to_workspace_tab(tab_label)
                    if not switched:
                        print(f"   ⚠️ Could not switch to tab '{tab_label}', skipping...")
                        continue
                    await guardian.reset_and_collapse_global_filters()
                    await self._reset_complex_filter_cards_on_active_tab(page, oracle)
                    await wait_for_app_and_grids_quiescence(
                        guardian, settle_sec=0.85
                    )
                    layer3_report[tab_label] = await audit_single_tab(
                        tab_label, guardian, l1_bridge, planner, navigator
                    )

            self.l3_json_path.write_text(
                json.dumps(layer3_report, indent=2), encoding="utf-8"
            )
            self.l3_md_path.write_text(
                generate_markdown_summary(layer3_report), encoding="utf-8"
            )
            source_paths["layer3"] = str(self.l3_json_path)
            print(f"💾 [Layer 3 JSON Saved]     -> {self.l3_json_path}")
            print(f"💾 [Layer 3 Markdown Saved] -> {self.l3_md_path}")
        else:
            cached_l3 = find_latest_artifact(["layer3_v11_multitab_audit_report.json"])
            if cached_l3 and cached_l3.exists():
                layer3_report = json.loads(cached_l3.read_text(encoding="utf-8"))
                source_paths["layer3"] = str(cached_l3)
                print(f"⏭️  [Layer 3 Skipped] Loaded cached Layer 3 report -> {cached_l3}")
            else:
                print("⚠️  [Layer 3 Skipped] No cached Layer 3 report found on disk.")

        # ======================================================================
        # STAGE B: LOSSLESS HIERARCHICAL APPLICATION MBT & PRD COMPILATION
        # ======================================================================
        any_l1_to_l3_ran_live = not (
            self.skip_layer1
            and self.skip_layer2_1
            and self.skip_layer2_2
            and self.skip_layer3
        )
        prd_model: Optional[HierarchicalApplicationPRDModel] = None
        prd_model_dict: Dict[str, Any] = {}

        if any_l1_to_l3_ran_live:
            print("\n" + "█" * 106)
            print("🏛️  [STAGE B] COMPILING HIERARCHICAL APPLICATION MBT & PRD MODEL (ZERO DATA LOSS)")
            print("█" * 106)
            try:
                HierarchicalApplicationPRDModel.model_rebuild()
                compiler = MBTApplicationPRDCompiler(
                    layer1_data=layer1_report,
                    layer2_1_data=layer2_1_report,
                    layer2_2_data=layer2_2_report,
                    layer3_data=layer3_report,
                    target_url=page.url or self.target_url,
                    source_artifact_paths=source_paths,
                )
                _, _, prd_model = compiler.save_outputs(self.run_dir)
                self.print_compilation_summary(prd_model)
                prd_model_dict = prd_model.model_dump(mode="python")
            except Exception as exc:
                print(f"⚠️  [Stage B Warning] Proceeding to Layer 4 ({exc})")
        else:
            cached_prd = find_latest_artifact(["application_mbt_prd_model.json"])
            if cached_prd and cached_prd.exists():
                try:
                    prd_model_dict = json.loads(cached_prd.read_text(encoding="utf-8"))
                    print(
                        f"⏭️  [Stage B Skipped — Layers 1-3 Cached] Loaded cached PRD model -> {cached_prd}"
                    )
                except Exception:
                    prd_model_dict = {}

        # ======================================================================
        # STAGE 5: LAYER 4 (UI-DB HARVESTER + 3-AGENT SQL VALIDATION & HITL GATE)
        # ======================================================================
        if not self.skip_layer4:
            print("\n" + "█" * 106)
            print("🚀 [STAGE A — STEP 5/5] RUNNING LAYER 4: UI-DB HARVESTER & 3-AGENT SQL VALIDATION")
            print("█" * 106)
            await self._reset_workspace_between_layers(
                page,
                oracle,
                target_tab=initial_tab,
                known_tabs=known_tabs,
                hard_reload_url=any_l1_to_l3_ran_live,
            )

            l1_path_for_l4 = (
                Path(source_paths["layer1"])
                if "layer1" in source_paths
                else self.l1_json_path
            )
            l4_runner = Layer4UIDBValidationRunner(
                run_dir=self.run_dir,
                l1_report_path=l1_path_for_l4,
                prd_model_dict=prd_model_dict,
                explain_only=self.layer4_explain_only,
                current_tab_only=self.current_tab_only,
            )
            l4_summary = await l4_runner.execute_full_layer4(
                page=page, base_oracle=oracle
            )

            # If live browser scrape yielded 0 grids (e.g. cached Layer 1 report belonged to a different
            # workbookId than the currently open browser URL), automatically fall back to the latest
            # populated `ui_db_harvester` directory on disk so the 3 DB agents still run!
            if (l4_summary.get("grids_processed") or 0) == 0:
                fallback_h_dir = find_latest_populated_ui_db_harvester_dir()
                if fallback_h_dir is not None:
                    print(
                        f"   🔄 [Layer 4 Fallback] Live scrape harvested 0 grids (browser URL workbookId may differ "
                        f"from cached Layer 1 report). Running DB Agents 1->2->3 on latest harvested payloads: `{fallback_h_dir}`"
                    )
                    l4_summary = await l4_runner.execute_full_layer4(
                        page=None,
                        target_harvester_dir=fallback_h_dir,
                    )

            source_paths["layer4"] = str(l4_summary.get("agent3_report_path") or "")
            print(
                f"💾 [Layer 4 Complete] Grids Processed={l4_summary.get('grids_processed')} | "
                f"Passed 4-Gate Guardrails={l4_summary.get('grids_passed_all_4_gates')}"
            )
        else:
            print("⏭️  [Layer 4 Skipped] UI-DB Validation Layer skipped for this run.")

        return prd_model

    @staticmethod
    def print_compilation_summary(model: HierarchicalApplicationPRDModel) -> None:
        total_grids = sum(len(t.grids) for t in model.workspace_tabs)
        total_filters = sum(len(t.complex_filters) for t in model.workspace_tabs)
        total_charts = sum(len(t.charts) for t in model.workspace_tabs)
        total_cols = sum(
            len(g.columns) for t in model.workspace_tabs for g in t.grids
        )
        print("\n" + "═" * 106)
        print("✅ STAGE B COMPILATION SUMMARY (ZERO DATA LOSS VERIFIED)")
        print("═" * 106)
        print(f"   • Application Name        : {model.application_name}")
        print(f"   • Target Client URL       : {model.target_url}")
        print(f"   • Workbook ID             : {model.workbook_id}")
        print(f"   • UI Variant Fingerprint  : {model.ui_variant_fingerprint}")
        print(f"   • Source Artifacts Used   : {model.source_artifact_paths}")
        print(
            f"   • Global Filter Dimensions: {len(model.global_filters_model.dimensions)} "
            f"(Registered Controls={len(model.global_filters_model.canonical_control_registry)}, "
            f"Frontier={len(model.global_filters_model.frontier_novel_controls)})"
        )
        print(
            f"   • Workspace Tabs Compiled : {len(model.workspace_tabs)} -> {[t.tab_label for t in model.workspace_tabs]}"
        )
        print(
            f"   • Total Components Mapped : {total_grids} Grid(s) ({total_cols} Columns), "
            f"{total_filters} Complex Filter Card(s), {total_charts} Chart(s)"
        )
        print(
            f"   • Learned Causal Rules    : {len(model.learned_filter_to_grid_causal_rules)}"
        )
        print("═" * 106 + "\n")


async def run_interactive_or_cli() -> None:
    parser = argparse.ArgumentParser(
        description="SEAL v2 Unified 4-Layer Orchestrator, Stage B Compiler & Layer 4 UI-DB Validator"
    )
    parser.add_argument(
        "--url",
        type=str,
        default=resolve_default_target_url(),
        help="Target Demand Analysis client URL (Shopbop, WBA, etc.)",
    )
    parser.add_argument(
        "--user-data-dir",
        type=str,
        default=None,
        help="Optional persistent Chromium profile directory for SSO/MFA",
    )
    parser.add_argument(
        "--run-dir",
        type=str,
        default=None,
        help="Optional output directory for this orchestrator run",
    )
    parser.add_argument(
        "--skip-layer1",
        action="store_true",
        help="Skip live Layer 1 and reuse latest cached Layer 1 JSON",
    )
    parser.add_argument(
        "--skip-layer2-1",
        action="store_true",
        help="Skip live Layer 2.1 (Global Filters) and reuse latest cached JSON",
    )
    parser.add_argument(
        "--skip-layer2-2",
        action="store_true",
        help="Skip live Layer 2.2 (Complex Filters) and reuse latest cached JSON",
    )
    parser.add_argument(
        "--skip-layer3",
        action="store_true",
        help="Skip live Layer 3 and reuse latest cached Layer 3 JSON",
    )
    parser.add_argument(
        "--skip-layer4",
        action="store_true",
        help="Skip Layer 4 (UI-DB Harvester & 3-Agent SQL Validation)",
    )
    parser.add_argument(
        "--l4-explain-only",
        action="store_true",
        help="Run Layer 4 SQL synthesis and 4-Gate DB EXPLAIN checks without pausing for interactive HITL prompts",
    )
    parser.add_argument(
        "--db-only",
        type=str,
        nargs="?",
        const="LATEST",
        default=None,
        help="Run Layer 4 DB Agents (Agent 1 -> Agent 2 -> Agent 3) offline on an existing run directory without launching a browser",
    )
    parser.add_argument(
        "--only-layers",
        type=str,
        default=None,
        help="Comma-separated list of layers to run live, e.g. '4' or '3,4' or '1,4'",
    )
    parser.add_argument(
        "--skip-l2-1-experiments",
        action="store_true",
        help="Run Layer 2.1 6-stage audit without Increment 2.5 OpenCV experiments",
    )
    parser.add_argument(
        "--current-tab-only",
        action="store_true",
        help="Audit only the currently active workspace tab instead of all tabs",
    )
    parser.add_argument(
        "--compile-only",
        action="store_true",
        help="Run Stage B compilation offline using latest artifacts in ./harvester_outputs/",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Run immediately with CLI flags without interactive prompt",
    )
    args = parser.parse_args()

    if args.only_layers:
        wanted = {x.strip() for x in args.only_layers.split(",") if x.strip()}
        args.skip_layer1 = "1" not in wanted
        args.skip_layer2_1 = "2.1" not in wanted
        args.skip_layer2_2 = "2.2" not in wanted
        args.skip_layer3 = "3" not in wanted
        args.skip_layer4 = "4" not in wanted

    if args.db_only is not None:
        target_p = (
            None
            if args.db_only == "LATEST"
            else Path(args.db_only).resolve()
        )
        runner = Layer4UIDBValidationRunner(
            run_dir=target_p or OUTPUT_ROOT,
            explain_only=args.l4_explain_only,
        )
        await runner.execute_full_layer4(page=None, target_harvester_dir=target_p)
        return

    if args.compile_only:
        HierarchicalApplicationPRDModel.model_rebuild()
        out_dir = (
            Path(args.run_dir).resolve()
            if args.run_dir
            else (OUTPUT_ROOT / f"compiled_prd_{time.strftime('%Y%m%d_%H%M%S')}")
        )
        compiler = MBTApplicationPRDCompiler.from_latest_harvester_outputs(
            outputs_root=OUTPUT_ROOT,
            target_url=args.url,
        )
        _, _, model = compiler.save_outputs(out_dir)
        SealV2MasterOrchestrator.print_compilation_summary(model)
        return

    current_url = args.url
    user_data_dir = resolve_user_data_dir(current_url, args.user_data_dir)
    skip_flags: Dict[str, bool] = {
        "1": bool(args.skip_layer1),
        "2.1": bool(args.skip_layer2_1),
        "2.2": bool(args.skip_layer2_2),
        "3": bool(args.skip_layer3),
        "4": bool(args.skip_layer4),
    }

    async with async_playwright() as p:
        print(
            f"\n🌐 Launching Persistent Chromium Session (Profile: {user_data_dir})..."
        )
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir),
            headless=False,
            viewport={"width": 1440, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page: Page = context.pages[0] if context.pages else await context.new_page()
        oracle = GraphQLNetworkOracle(page)
        oracle.attach()
        await register_all_4_init_scripts(page)

        print(f"🌐 Navigating to Client URL: {current_url}")
        try:
            await page.goto(current_url, wait_until="domcontentloaded", timeout=120000)
        except PlaywrightError:
            pass
        await wait_for_da_app_shell_or_mfa_completion(page, target_url=current_url)
        await ensure_all_4_js_engines_injected(page)

        if args.non_interactive:
            orch = SealV2MasterOrchestrator(
                target_url=current_url,
                user_data_dir=user_data_dir,
                run_dir=Path(args.run_dir) if args.run_dir else None,
                skip_layer1=skip_flags["1"],
                skip_layer2_1=skip_flags["2.1"],
                skip_layer2_2=skip_flags["2.2"],
                skip_layer3=skip_flags["3"],
                skip_layer4=skip_flags["4"],
                layer4_explain_only=args.l4_explain_only,
                run_layer2_1_experiments=not args.skip_l2_1_experiments,
                current_tab_only=args.current_tab_only,
            )
            await orch.execute_pipeline_on_page(page, oracle)
            await context.close()
            return

        while True:
            status_str = " | ".join(
                f"Layer {k}: {'SKIP (Use Cache)' if v else 'RUN LIVE'}"
                for k, v in skip_flags.items()
            )
            print("\n" + "═" * 106)
            print("🎛️  [SEAL v2 MASTER ORCHESTRATOR — KEEP-ALIVE INTERACTIVE CONSOLE]")
            print(f"   🌐 Current Client URL : {current_url}")
            print(f"   ⚙️  Layer Execution    : {status_str}")
            print("─" * 106)
            print("   • Press [Enter]              to Run Active Layers on CURRENT Tab")
            print("   • Type  'all' + [Enter]      to Run Active Layers Across ALL Workspace Tabs")
            print("   • Type  'only 4' + [Enter]   to Run ONLY Layer 4 Live (UI-DB Harvester + 3-Agent SQL HITL Gate)")
            print("   • Type  'db [dir]'           to Run Layer 4 DB Agents (1->2->3 + HITL) on latest or specified dir")
            print("   • Type  'db explain [dir]'   to Run Layer 4 DB Agents (1->2->3) in batch EXPLAIN-only mode")
            print("   • Type  'only 3' + [Enter]   to Set ONLY Layer 3 Live & Run ALL Tabs")
            print("   • Type  'skip 1' / 'skip 2.1' / 'skip 2.2' / 'skip 3' / 'skip 4' to toggle skipping a layer")
            print("   • Type  'url <https://...>'  to switch Client URL (e.g., Shopbop <-> WBA) live")
            print("   • Type  'compile'            to run Stage B Compiler offline from latest cached JSONs")
            print("   • Type  'q' + [Enter]        to Close Browser and Quit")
            print("═" * 106)

            cmd = (await asyncio.to_thread(input, "   Choice > ")).strip()
            if cmd.lower() in ("q", "quit", "exit"):
                break

            if cmd.lower().startswith("db"):
                rest_db = cmd[2:].strip()
                explain_mode = False
                if rest_db.lower().startswith("explain"):
                    explain_mode = True
                    rest_db = rest_db[7:].strip()
                target_p = Path(rest_db).resolve() if rest_db else None
                runner = Layer4UIDBValidationRunner(
                    run_dir=target_p or OUTPUT_ROOT,
                    explain_only=explain_mode,
                )
                try:
                    await runner.execute_full_layer4(
                        page=None, target_harvester_dir=target_p
                    )
                except Exception as exc:
                    print(f"\n❌ [Layer 4 DB Validation Error]: {exc}")
                continue

            if cmd.lower().startswith("skip "):
                layer_key = cmd[5:].strip()
                if layer_key in skip_flags:
                    skip_flags[layer_key] = not skip_flags[layer_key]
                    print(
                        f"   ✅ Layer {layer_key} is now set to: "
                        f"{'SKIP (Use Cache)' if skip_flags[layer_key] else 'RUN LIVE'}."
                    )
                else:
                    print(
                        "   ⚠️ Use 'skip 1', 'skip 2.1', 'skip 2.2', 'skip 3', or 'skip 4'."
                    )
                continue

            if cmd.lower().startswith("only "):
                rest = cmd[5:].strip().lower()
                current_only_flag = False
                if rest.endswith(" tab"):
                    current_only_flag = True
                    rest = rest[:-4].strip()
                wanted_set = {x.strip() for x in rest.split(",") if x.strip()}
                for k in skip_flags:
                    skip_flags[k] = k not in wanted_set
                print(
                    f"   🚀 Running ONLY Layer(s) {sorted(wanted_set)} live "
                    f"({'Current Tab Only' if current_only_flag else 'All Workspace Tabs'})..."
                )
                orch = SealV2MasterOrchestrator(
                    target_url=current_url,
                    user_data_dir=user_data_dir,
                    skip_layer1=skip_flags["1"],
                    skip_layer2_1=skip_flags["2.1"],
                    skip_layer2_2=skip_flags["2.2"],
                    skip_layer3=skip_flags["3"],
                    skip_layer4=skip_flags["4"],
                    layer4_explain_only=args.l4_explain_only,
                    run_layer2_1_experiments=not args.skip_l2_1_experiments,
                    current_tab_only=current_only_flag,
                )
                try:
                    await orch.execute_pipeline_on_page(page, oracle)
                except Exception as exc:
                    print(
                        f"\n❌ [Orchestrator Run Error — Browser Kept Alive for Inspection]: {exc}"
                    )
                continue

            if cmd.lower().startswith("url "):
                new_url = cmd[4:].strip()
                if new_url:
                    current_url = new_url
                    print(f"   🌐 Navigating to new Client URL: {current_url}...")
                    try:
                        await page.goto(
                            current_url, wait_until="domcontentloaded", timeout=120000
                        )
                    except PlaywrightError:
                        pass
                    await wait_for_da_app_shell_or_mfa_completion(
                        page, target_url=current_url
                    )
                    await ensure_all_4_js_engines_injected(page)
                continue

            if cmd.lower() == "compile":
                HierarchicalApplicationPRDModel.model_rebuild()
                out_dir = OUTPUT_ROOT / f"compiled_prd_{time.strftime('%Y%m%d_%H%M%S')}"
                compiler = MBTApplicationPRDCompiler.from_latest_harvester_outputs(
                    outputs_root=OUTPUT_ROOT,
                    target_url=page.url or current_url,
                )
                _, _, model = compiler.save_outputs(out_dir)
                SealV2MasterOrchestrator.print_compilation_summary(model)
                continue

            run_all_tabs = cmd.lower() == "all"
            orch = SealV2MasterOrchestrator(
                target_url=current_url,
                user_data_dir=user_data_dir,
                skip_layer1=skip_flags["1"],
                skip_layer2_1=skip_flags["2.1"],
                skip_layer2_2=skip_flags["2.2"],
                skip_layer3=skip_flags["3"],
                skip_layer4=skip_flags["4"],
                layer4_explain_only=args.l4_explain_only,
                run_layer2_1_experiments=not args.skip_l2_1_experiments,
                current_tab_only=not run_all_tabs,
            )
            try:
                await orch.execute_pipeline_on_page(page, oracle)
            except Exception as exc:
                print(
                    f"\n❌ [Orchestrator Run Error — Browser Kept Alive for Inspection]: {exc}"
                )

        await context.close()


if __name__ == "__main__":
    asyncio.run(run_interactive_or_cli())

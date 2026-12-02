"""
SEAL v2 — test_layer2_complex_filters.py (Increment 3B — Layer 2 Runner v2.0)
=============================================================================
Prints the structured Per-Tab -> Per-Card -> Per-Slicer -> Per-Combination
Test-Oracle Catalog produced by Agents 2A, 2B, and 2C.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from playwright.async_api import Error as PlaywrightError, Page, async_playwright

from agents.layer2_complex_filter_agent import Layer2ComplexFilterScopeAgent
from harvester.graphql_network_oracle import GraphQLNetworkOracle
from harvester.layer2_complex_filter_scope_auditor import Layer2ComplexFilterScopeAuditor


load_dotenv()

CORE_JS_PATH = Path(__file__).parent / "harvester" / "browser_dom_engine.js"
WORKSPACE_JS_PATH = Path(__file__).parent / "harvester" / "workspace_dom_engine.js"
LAYER2_JS_PATH = Path(__file__).parent / "harvester" / "layer2_dom_engine.js"


def find_latest_layer1_report() -> Optional[Path]:
    out_root = Path("./harvester_outputs")
    if not out_root.exists():
        return None
    candidates = sorted(
        out_root.glob("layer1_dag_*/layer1_topology_and_graphql_dag.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


async def register_all_init_scripts_once(page: Page) -> None:
    await page.add_init_script(CORE_JS_PATH.read_text(encoding="utf-8"))
    await page.add_init_script(WORKSPACE_JS_PATH.read_text(encoding="utf-8"))
    await page.add_init_script(LAYER2_JS_PATH.read_text(encoding="utf-8"))


async def ensure_all_engines_injected(page: Page, max_retries: int = 12) -> None:
    core_code = CORE_JS_PATH.read_text(encoding="utf-8")
    ws_code = WORKSPACE_JS_PATH.read_text(encoding="utf-8")
    l2_code = LAYER2_JS_PATH.read_text(encoding="utf-8")

    for _ in range(max_retries):
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=5000)
            if not await page.evaluate("() => Boolean(window.__DARulesEngine)"):
                await page.evaluate(core_code)
            if not await page.evaluate("() => Boolean(window.__DAWorkspaceEngine)"):
                await page.evaluate(ws_code)
            if not await page.evaluate("() => Boolean(window.__DALayer2Engine)"):
                await page.evaluate(l2_code)
            return
        except PlaywrightError as exc:
            if "Execution context was destroyed" in str(exc) or "Target closed" in str(exc):
                await asyncio.sleep(1.0)
                continue
            raise
        except Exception:
            await asyncio.sleep(1.0)


async def wait_for_da_app_shell_ready(page: Page, max_wait_sec: float = 180.0) -> None:
    t0 = time.time()
    while (time.time() - t0) < max_wait_sec:
        try:
            ready = await page.evaluate(
                """() => Boolean(
                    document.querySelector('aeap-primary-toolbar') ||
                    document.querySelector('aeap-simple-active-toolbar') ||
                    document.querySelector('.ag-root-wrapper')
                )"""
            )
            if ready:
                await ensure_all_engines_injected(page)
                return
        except Exception:
            pass
        await asyncio.sleep(1.2)


def print_layer2_summary(report: Dict[str, Any]) -> None:
    print("\n" + "═" * 116)
    print("📊 LAYER 2 (v2.0): STRUCTURED PER-CARD, PER-SLICER & MULTI-COMBINATION TEST-ORACLE CATALOG")
    print("═" * 116)

    verdict = report.get("agent_layer2_complex_filter_verdict") or {}
    tab_verdicts = {tv["tab_label"]: tv for tv in (verdict.get("tabs_filter_verdicts") or [])}

    for tab_name, t_rep in (report.get("tabs_audited") or {}).items():
        cards = t_rep.get("complex_filter_cards_inventory") or []
        probes = t_rep.get("slicer_scope_and_grid_delta_probes") or []
        print(
            f"\n🗂️  TAB: `{tab_name}` | Mode: `{t_rep.get('exploration_mode')}` | "
            f"Complex Filter Cards: {len(cards)} | Live Experiments Executed: {len(probes)}"
        )

        tv = tab_verdicts.get(tab_name) or {}
        for cb in tv.get("filter_cards_breakdown") or []:
            print("   " + "─" * 110)
            print(
                f"   🎛️  CARD: `{cb['filter_card_title']}` [{cb['lifecycle_stage']}] | "
                f"Commit: `{cb['commit_mechanic']}` | "
                f"Direct Grids: {cb['direct_impact_scope_grids']} | "
                f"Indirect Grids: {cb['indirect_cascaded_scope_grids']}"
            )
            print("      🔹 Individual Slicer Breakdown:")
            for sl_eff in cb.get("individual_slicer_effects") or []:
                print(
                    f"         • Slicer `{sl_eff['slicer_field_label']}` ({sl_eff['selection_mode']}, "
                    f"Default='{sl_eff['default_selected_value']}', "
                    f"Opts={sl_eff['discovered_options_sample'][:5]}):"
                )
                print(f"           - GraphQL Mapping : {sl_eff['graphql_variable_mapping']}")
                print(f"           - Direct Impact   : {sl_eff['direct_grid_impact_summary']}")
                print(f"           - Indirect Impact : {sl_eff['indirect_grid_impact_summary']}")
                for ast in sl_eff.get("proven_test_oracle_assertions") or []:
                    print(f"           - Test Oracle     : {ast}")

            combos = cb.get("multi_slicer_combination_effects") or []
            if combos:
                print("      🔸 Multi-Slicer Combination Experiments:")
                for cm in combos:
                    print(
                        f"         • [{cm['combination_id']}] {cm['slicers_combined']} = {cm['applied_values']}:"
                    )
                    print(f"           - GraphQL Intersection : {cm['graphql_intersection_variables']}")
                    print(f"           - Grid Data Effect     : {cm['observed_grid_data_intersection_effect']}")
                    print(f"           - Oracle Assertion     : {cm['combination_test_oracle_assertion']}")

    if verdict.get("learned_filter_to_grid_rules_for_kb"):
        print("\n" + "━" * 116)
        print("📏 LEARNED FILTER-TO-GRID CAUSAL RULES (Saved to layer2_learned_filter_rules.json):")
        for rule in verdict.get("learned_filter_to_grid_rules_for_kb") or []:
            print(f"   • {rule}")
    print("═" * 116 + "\n")


async def main() -> None:
    target_url = os.getenv(
        "DA_TARGET_URL",
        "https://stage.wba.esp.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=8&tabIndex=1",
    )
    user_data_dir = os.path.abspath(
        os.getenv("DA_USER_DATA_DIR", "./workspaces/shopbop/outputs/auth_profile")
    )
    os.makedirs(user_data_dir, exist_ok=True)

    latest_l1_path = find_latest_layer1_report()
    layer1_report: Optional[Dict[str, Any]] = None
    if latest_l1_path and latest_l1_path.exists():
        try:
            layer1_report = json.loads(latest_l1_path.read_text(encoding="utf-8"))
            print(f"🔗 Loaded Layer 1 Topology & 1:1 GraphQL Report -> {latest_l1_path}")
        except Exception:
            layer1_report = None

    layer2_agent = Layer2ComplexFilterScopeAgent(
        kb_path=Path("./Config/Demand_Analysis/da_universal.json")
    )

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=False,
            viewport={"width": 1440, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page: Page = context.pages[0] if context.pages else await context.new_page()

        oracle = GraphQLNetworkOracle(page)
        oracle.attach()

        await register_all_init_scripts_once(page)
        print(f"🌐 Navigating to {target_url}...")
        try:
            await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
        except PlaywrightError:
            pass

        await wait_for_da_app_shell_ready(page)

        while True:
            print("\n👉 [Increment 3B — Layer 2 (v2.0): Multi-Agent Closed-Loop Complex Filter Auditor]")
            print("   • Press [Enter]       to Run Layer 2 on the CURRENT Active Tab")
            print("   • Type  'all' + [Enter] to Run Layer 2 Across ALL Workspace Tabs (including Export)")
            print("   • Type  'q'   + [Enter] to Quit")
            choice = (await asyncio.to_thread(input, "   Choice > ")).strip().lower()
            if choice in ("q", "quit", "exit"):
                break

            await ensure_all_engines_injected(page)
            out_dir = Path(f"./harvester_outputs/layer2_filters_{time.strftime('%H%M%S')}")
            shots_dir = out_dir / "shots"
            learned_kb_path = out_dir / "layer2_learned_filter_rules.json"

            auditor = Layer2ComplexFilterScopeAuditor(
                page=page,
                oracle=oracle,
                shots_dir=shots_dir,
                layer1_report=layer1_report,
            )
            report = await auditor.run_layer2_across_application(
                current_tab_only=(choice != "all"),
                include_export_tab=True,
                layer2_agent=layer2_agent,
                learned_kb_out_path=learned_kb_path,
            )
            print_layer2_summary(report)

            out_file = out_dir / "layer2_complex_filter_scope_and_deltas.json"
            out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(f"💾 Saved Layer 2 Report -> {out_file}")

        await context.close()


if __name__ == "__main__":
    asyncio.run(main())

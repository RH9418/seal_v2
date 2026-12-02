"""
SEAL v2 — test_layer1.py (Increment 3A — Layer 1 Live Verification Harness v11.2)
=================================================================================
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

from dotenv import load_dotenv
from playwright.async_api import Error as PlaywrightError, Page, async_playwright

from agents.layer1_workbook_topology_agent import Layer1WorkbookTopologyAgent
from harvester.graphql_network_oracle import GraphQLNetworkOracle
from harvester.layer1_topology_and_trigger_dag import Layer1TopologyAndTriggerDAGEngine


load_dotenv()

CORE_JS_PATH = Path(__file__).parent / "harvester" / "browser_dom_engine.js"
WORKSPACE_JS_PATH = Path(__file__).parent / "harvester" / "workspace_dom_engine.js"
KB_PATH = Path(__file__).parent / "Config" / "Demand_Analysis" / "da_universal.json"

_INIT_SCRIPTS_REGISTERED = False


async def register_init_scripts_once(page: Page) -> None:
    global _INIT_SCRIPTS_REGISTERED
    if _INIT_SCRIPTS_REGISTERED:
        return
    core_code = CORE_JS_PATH.read_text(encoding="utf-8")
    ws_code = WORKSPACE_JS_PATH.read_text(encoding="utf-8")
    await page.context.add_init_script(core_code)
    await page.context.add_init_script(ws_code)
    _INIT_SCRIPTS_REGISTERED = True


async def ensure_engines_injected(page: Page, max_retries: int = 12) -> None:
    await register_init_scripts_once(page)
    core_code = CORE_JS_PATH.read_text(encoding="utf-8")
    ws_code = WORKSPACE_JS_PATH.read_text(encoding="utf-8")

    for attempt in range(1, max_retries + 1):
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=10000)
            has_core = await page.evaluate("() => Boolean(window.__DARulesEngine)")
            if not has_core:
                await page.evaluate(core_code)
            has_ws = await page.evaluate("() => Boolean(window.__DAWorkspaceEngine)")
            if not has_ws:
                await page.evaluate(ws_code)
            return
        except PlaywrightError as exc:
            msg = str(exc)
            if "Execution context was destroyed" in msg or "navigation" in msg.lower() or "Target closed" in msg:
                print(f"   ⏳ [Navigation/MFA Redirect in progress — attempt {attempt}/{max_retries}] Waiting for page to settle...")
                await asyncio.sleep(1.5)
                continue
            raise
        except Exception:
            await asyncio.sleep(1.0)


async def wait_for_da_app_shell_or_mfa_completion(
    page: Page,
    target_url: str,
    max_wait_sec: float = 300.0,
) -> None:
    target_host = (urlparse(target_url).hostname or "").lower()
    t0 = time.time()
    notified_mfa = False

    while (time.time() - t0) < max_wait_sec:
        try:
            cur_url = page.url
            cur_host = (urlparse(cur_url).hostname or "").lower()

            is_auth_redirect = (
                (target_host and cur_host and cur_host != target_host)
                or any(k in cur_url.lower() for k in ("login", "oauth", "saml", "sso", "microsoftonline", "okta", "auth"))
            )
            if is_auth_redirect:
                if not notified_mfa:
                    print(f"🔐 [MFA / SSO Login Detected] Currently at `{cur_url[:80]}...` — please complete MFA if prompted.")
                    notified_mfa = True
                await asyncio.sleep(1.5)
                continue

            shell_ready = await page.evaluate(
                """() => Boolean(
                    document.querySelector('aeap-primary-toolbar, aeap-simple-active-toolbar, .analysis-tabs, .ag-root-wrapper, aeap-welcome')
                )"""
            )
            if shell_ready:
                await ensure_engines_injected(page)
                print(f"✅ [DA Application Shell Ready] Loaded `{page.url}`")
                return
        except PlaywrightError:
            pass
        except Exception:
            pass

        await asyncio.sleep(1.2)

    await ensure_engines_injected(page)


def print_layer1_summary(report: Dict[str, Any]) -> None:
    print("\n" + "═" * 122)
    print("📊 LAYER 1 SUMMARY: SPATIAL POSITION, PRE/POST-TRIGGER LIFECYCLE, UPSTREAM DRIVERS & 1:1 GRAPHQL")
    print("═" * 122)
    for tab_name, t_rep in (report.get("tabs_audited") or {}).items():
        print(
            f"\n🗂️  TAB: `{tab_name}` | Entities Mounted: {t_rep['total_workspace_entities_mounted']} | "
            f"Pre-Trigger Root Entities: {t_rep.get('pre_trigger_root_entities')}"
        )
        print("   " + "─" * 116)
        print(
            f"   {'Rank':<4} | {'Entity Title':<26} | {'Archetype':<21} | "
            f"{'Lifecycle':<14} | {'Upstream Driver(s)':<22} | {'1:1 Bound GraphQL Op'}"
        )
        print("   " + "─" * 116)
        for ent in t_rep.get("workspace_entities") or []:
            sp = ent.get("spatial_position") or {}
            v_rank = f"#{sp.get('vertical_rank', '?')}"
            lifecycle = "PRE-TRIGGER" if ent.get("available_pre_trigger") else "POST-TRIGGER"
            drivers = ", ".join(ent.get("upstream_driver_grids") or []) or "ROOT (Independent)"
            b_1to1 = ent.get("bound_graphql_operation_1to1")
            if b_1to1:
                gql_str = f"{b_1to1['operation_name']} ({b_1to1.get('resolution_tier', 'TIER_1')})"
            else:
                gql_str = "— (Non-Grid)" if ent.get("entity_archetype") not in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID") else "—"
            print(
                f"   {v_rank:<4} | {ent['title'][:26]:<26} | {ent['entity_archetype']:<21} | "
                f"{lifecycle:<14} | {drivers[:22]:<22} | {gql_str}"
            )

        edges = t_rep.get("grid_to_grid_causal_dag_edges") or []
        if edges:
            print("\n   🔗 Proven Multi-Hop Causal Trigger Edges:")
            for e in edges:
                op_1to1 = e.get("graphql_operation_1to1") or (e.get("graphql_operations_triggered") or [None])[0]
                print(
                    f"      • [{e['upstream_driver_grid']}] ──({e['trigger_mechanic']})──► "
                    f"[{e['downstream_target_entity']}] ({e['causal_relationship']}) "
                    f"via 1:1 GraphQL `{op_1to1}`"
                )

    verdict = report.get("agent_workbook_topology_verdict")
    if verdict:
        print("\n" + "═" * 122)
        print("🧠 [LAYER 1 WORKBOOK TOPOLOGY AGENT — EXHAUSTIVE ARCHITECTURAL BLUEPRINT]")
        print("═" * 122)
        print(f"\n📌 EXECUTIVE ARCHITECTURE SYNTHESIS:\n{verdict.get('workbook_executive_summary')}\n")

        for t_syn in verdict.get("tabs_topology_synthesis") or []:
            print("─" * 122)
            print(f"📑 TAB BLUEPRINT: `{t_syn.get('tab_label')}`")
            print(f"   • Pre-Trigger Root Entities:     {t_syn.get('pre_trigger_root_entities')}")
            print(f"   • Post-Trigger Mounted Entities: {t_syn.get('post_trigger_mounted_entities')}")
            print(f"   • Causal Trigger Chain:          {t_syn.get('multi_hop_causal_chain_explanation')}")
            print(f"   • Promo Flag Hunt & Probe:       {t_syn.get('promo_flag_hunt_and_probe_summary')}")
            print("   • Per-Entity Spatial & GraphQL Breakdown:")
            for ea in t_syn.get("entities_spatial_and_trigger_inventory") or []:
                print(
                    f"      [{ea.get('vertical_rank')}] `{ea.get('entity_title')}` ({ea.get('archetype')}) | "
                    f"Zone: {ea.get('viewport_zone')} | Wave: {ea.get('mounted_in_wave')} | "
                    f"InitState: {ea.get('initial_expansion_state')}"
                )
                print(
                    f"          ↳ Drivers: {ea.get('upstream_driver_grids') or 'ROOT'} | "
                    f"Trigger Mechanic: {ea.get('trigger_mechanic_observed')} | "
                    f"1:1 GraphQL: {ea.get('bound_graphql_operation_1to1')}"
                )
                print(f"          ↳ Schema/Scope: {ea.get('graphql_schema_and_scope_details')}")
                print(f"          ↳ Role: {ea.get('architectural_role_explanation')}")

        print("\n" + "─" * 122)
        print("✅ VERIFIED KB LAWS:")
        for law in verdict.get("kb_laws_verified_in_layer1") or []:
            print(f"   • {law}")

        print("\n🚀 LAYER 2 COMPLEX FILTER HANDOFF PLAN:")
        for item in verdict.get("layer2_complex_filter_handoff_plan") or []:
            print(f"   • {item}")
    print("═" * 122 + "\n")


async def main() -> None:
    target_url = os.getenv(
        "DA_TARGET_URL",
        "https://stage.wba.esp.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=8&tabIndex=1",
    )
    user_data_dir = os.path.abspath(
        os.getenv("DA_USER_DATA_DIR", "./workspaces/shopbop/outputs/auth_profile")
    )
    os.makedirs(user_data_dir, exist_ok=True)

    topology_agent = Layer1WorkbookTopologyAgent(kb_path=KB_PATH)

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

        await register_init_scripts_once(page)

        print(f"🌐 Navigating to {target_url} (Persistent MFA Profile: {user_data_dir})...")
        await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)

        await wait_for_da_app_shell_or_mfa_completion(page, target_url=target_url)

        while True:
            print("\n👉 [Increment 3A — Layer 1 v11.2: Strict Promo Flag Targeting, Promo Hunter & Detailed Agent]")
            print("   • Press [Enter]       to Run Layer 1 on the CURRENT Active Tab")
            print("   • Type  'all' + [Enter] to Run Layer 1 Across ALL Workspace Tabs")
            print("   • Type  'q'   + [Enter] to Quit")
            choice = (await asyncio.to_thread(input, "   Choice > ")).strip().lower()
            if choice in ("q", "quit", "exit"):
                break

            await wait_for_da_app_shell_or_mfa_completion(page, target_url=target_url)
            out_dir = Path(f"./harvester_outputs/layer1_dag_{time.strftime('%H%M%S')}")
            shots_dir = out_dir / "shots"

            engine = Layer1TopologyAndTriggerDAGEngine(page=page, oracle=oracle, shots_dir=shots_dir)
            report = await engine.run_layer1_across_application(
                current_tab_only=(choice != "all"),
                topology_agent=topology_agent,
            )
            print_layer1_summary(report)

            out_file = out_dir / "layer1_topology_and_graphql_dag.json"
            out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(f"💾 Saved Layer 1 Topology, 1:1 GraphQL & Agent Verdict -> {out_file}")

        await context.close()


if __name__ == "__main__":
    asyncio.run(main())

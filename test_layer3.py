from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

from playwright.async_api import Page, async_playwright

from agents.kb_context_loader import UniversalKBContextLoader
from agents.layer3_mbt_architect_agent import Layer3MBTArchitectAgent
from harvester.layer3_mbt_grid_chart_auditor import (
    GraphQLNetworkOracle,
    Layer3MBTGridChartAuditor,
)

TARGET_URL = os.getenv(
    "SEAL_TARGET_URL",
    "https://stage.wba.esp.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=8&tabIndex=1",
)
CHROME_USER_DATA_DIR = Path("./chrome_profile_wba")

JS_ENGINES = [
    Path("harvester/dom_rules_engine.js"),
    Path("harvester/layer2_dom_engine.js"),
    Path("harvester/layer3_dom_engine.js"),
]


async def register_init_scripts_once(context: Any) -> None:
    for js_path in JS_ENGINES:
        if js_path.exists():
            code = js_path.read_text(encoding="utf-8")
            await context.add_init_script(code)


async def ensure_all_engines_injected(page: Page) -> None:
    for js_path in JS_ENGINES:
        if not js_path.exists():
            continue
        code = js_path.read_text(encoding="utf-8")
        try:
            await page.evaluate(code)
        except Exception:
            await asyncio.sleep(0.5)


async def wait_for_da_app_shell_or_mfa_completion(
    page: Page, max_wait_sec: float = 180.0
) -> None:
    t0 = time.time()
    notified_mfa = False
    while (time.time() - t0) < max_wait_sec:
        url = (page.url or "").lower()
        if any(
            tok in url
            for tok in [
                "login",
                "microsoftonline",
                "okta",
                "sso",
                "auth",
                "saml",
                "oauth",
            ]
        ):
            if not notified_mfa:
                print(
                    "   ⏳ [Auth/MFA Guard] Detected SSO/MFA redirect in progress — waiting for authentication to complete..."
                )
                notified_mfa = True
            await asyncio.sleep(1.2)
            continue

        try:
            ready_state = await page.evaluate(
                """() => {
                    const grids = document.querySelectorAll('.ag-root-wrapper, ag-grid-angular, .card-header');
                    const tabs = document.querySelectorAll('.nav-tabs li, [role="tab"], .header-tabs a');
                    return {
                        grid_count: grids.length,
                        tab_count: tabs.length
                    };
                }"""
            )
            if (ready_state or {}).get("grid_count", 0) > 0 or (
                ready_state or {}
            ).get("tab_count", 0) > 0:
                return
        except Exception:
            pass
        await asyncio.sleep(1.0)


def find_latest_layer1_report() -> Optional[Path]:
    base = Path("./harvester_outputs")
    if not base.exists():
        return None
    candidates = list(base.glob("**/layer1_topology_and_graphql_dag.json"))
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


async def main() -> None:
    run_id = time.strftime("%H%M%S")
    out_dir = Path(f"./harvester_outputs/layer3_mbt_{run_id}")
    shots_dir = out_dir / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    shots_dir.mkdir(parents=True, exist_ok=True)

    latest_l1_path = find_latest_layer1_report()
    layer1_report: Dict[str, Any] = {}
    if latest_l1_path and latest_l1_path.exists():
        print(
            f"🔗 Loaded Layer 1 Topology & 1:1 GraphQL Report -> {latest_l1_path}"
        )
        try:
            layer1_report = json.loads(
                latest_l1_path.read_text(encoding="utf-8")
            )
        except Exception:
            layer1_report = {}

    kb_loader = UniversalKBContextLoader(Path("da_universal.json"))
    mbt_agent = Layer3MBTArchitectAgent(kb_loader=kb_loader)

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(CHROME_USER_DATA_DIR),
            headless=False,
            viewport={"width": 1600, "height": 960},
            args=["--disable-blink-features=AutomationControlled"],
        )
        await register_init_scripts_once(context)
        page = context.pages[0] if context.pages else await context.new_page()

        oracle = GraphQLNetworkOracle(page)
        oracle.attach()

        print(f"🌐 Navigating to {TARGET_URL}...")
        try:
            await page.goto(
                TARGET_URL, wait_until="domcontentloaded", timeout=60000
            )
        except Exception as exc:
            print(f"   ⚠️ Initial goto notice: {exc}")

        await wait_for_da_app_shell_or_mfa_completion(page)
        await ensure_all_engines_injected(page)

        print(
            "\n👉 [Increment 3C/3D — Layer 3 (v2.4): Self-Contained Dynamic MBT Grid & Chart Auditor]"
        )
        print(
            "   • Press [Enter]         to Run Layer 3 MBT Audit on the CURRENT Active Tab"
        )
        print(
            "   • Type  'all' + [Enter] to Run Layer 3 MBT Audit Across ALL Workspace Tabs"
        )
        print("   • Type  'q'   + [Enter] to Quit")

        choice = (await asyncio.to_thread(input, "   Choice > ")).strip().lower()
        if choice == "q":
            await context.close()
            return

        current_tab_only = choice != "all"

        await wait_for_da_app_shell_or_mfa_completion(page)
        await ensure_all_engines_injected(page)

        auditor = Layer3MBTGridChartAuditor(
            page=page,
            oracle=oracle,
            shots_dir=shots_dir,
            layer1_report=layer1_report,
            layer1_report_path=latest_l1_path,
        )

        raw_report_path = out_dir / "layer3_mbt_raw_report.json"
        models_out_path = out_dir / "layer3_mbt_component_models.json"

        report = await auditor.run_layer3_across_application(
            current_tab_only=current_tab_only,
            verify_preferences_via_refresh=False,
            mbt_agent=mbt_agent,
            output_models_path=models_out_path,
        )

        raw_report_path.write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        print(f"\n✅ Saved Raw Layer 3 Report -> {raw_report_path}")
        print(f"✅ Saved Compiled MBT Component Models -> {models_out_path}")

        await context.close()


if __name__ == "__main__":
    asyncio.run(main())

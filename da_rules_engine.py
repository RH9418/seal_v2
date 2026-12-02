#!/usr/bin/env python3
"""
da_rules_engine.py (v5.1 — MFA-Ready Agentic Harvester & Multi-Tab Orchestrator)
================================================================================
Preserves the exact persistent Chromium profile (`launch_persistent_context`) and
interactive MFA login pause from the legacy script, while running the modular
LangGraph + `da_universal.json` v4.0.0 Compositional Action-DSL Harvester.
================================================================================
"""

import os
import re
import json
import time
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List
from dotenv import load_dotenv
from playwright.async_api import async_playwright, Page

from harvester.langgraph_explorer import run_agentic_tab_harvester
from harvester.artifact_compiler import compile_harvester_artifacts

load_dotenv()
os.environ["NODE_TLS_REJECT_UNAUTHORIZED"] = os.getenv("NODE_TLS_REJECT_UNAUTHORIZED", "0")

CONFIG_PATH = Path("./da_config.json")
BROWSER_JS_PATH = Path("./harvester/browser_dom_engine.js")


async def ensure_browser_engine_loaded(page: Page, config: Dict[str, Any]) -> None:
    if not BROWSER_JS_PATH.exists():
        raise FileNotFoundError(f"Missing JS DOM sensor at {BROWSER_JS_PATH}")
    js_code = BROWSER_JS_PATH.read_text(encoding="utf-8")
    await page.evaluate(js_code)
    await page.evaluate("cfg => window.__DARulesEngine.configure(cfg)", config)


async def harvest_current_tab(
    page: Page,
    config: Dict[str, Any],
    client_id: str,
    run_interactive_agent: bool = True,
) -> Path:
    t0 = time.time()
    await ensure_browser_engine_loaded(page, config)

    active_tab_name = await page.evaluate(
        """() => {
            const activeTab = document.querySelector('.analysis-tabs .active, .analysis-tabs .selected, aeap-primary-toolbar [aria-selected="true"]');
            if (activeTab && activeTab.innerText) return activeTab.innerText.trim();
            return 'Active_Tab';
        }"""
    ) or "Active_Tab"

    slug = re.sub(r"[^a-zA-Z0-9]+", "_", page.url.split("//")[-1])[:40].strip("_")
    ts = datetime.now().strftime("%H%M%S")
    out_dir = Path("./harvester_outputs") / f"{ts}_{slug}"
    shots_dir = out_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    print("\n" + "═" * 86, flush=True)
    print(f"🚀 STARTING SEAL v2 AGENTIC EXPLORATION ON TAB '{active_tab_name}': {page.url}", flush=True)
    print("═" * 86, flush=True)

    await page.screenshot(path=str(shots_dir / "00_macro_sections.jpg"), type="jpeg", quality=86)

    if run_interactive_agent:
        ledger = await run_agentic_tab_harvester(
            page=page,
            client_id=client_id,
            tab_name=active_tab_name,
            max_waves=4,
        )
    else:
        from harvester.state_ledger import CoverageStateLedger
        snap = await page.evaluate("() => window.__DARulesEngine.captureFullWorkspaceSnapshot()")
        ledger = CoverageStateLedger(tab_name=active_tab_name)
        ledger.register_or_update_sections(snap.get("sections", []), wave_index=0)

    page_title = await page.title()
    components = compile_harvester_artifacts(
        ledger=ledger,
        url=page.url,
        page_title=page_title,
        out_dir=out_dir,
    )

    try:
        await page.context.storage_state(path="auth_state.json")
    except Exception:
        pass

    elapsed = round(time.time() - t0, 1)
    print("\n" + "╔" + "═" * 84 + "╗", flush=True)
    print(f"║ 📚 CONSOLIDATED COMPONENT INVENTORY ({len(components)} Components in {elapsed}s) -> {str(out_dir)[-24:]:<24} ║", flush=True)
    print("╠" + "═" * 84 + "╣", flush=True)
    for comp in components:
        cid = comp["component_id"]
        cat = comp["component_category"]
        grid = comp.get("data_grid")
        grid_info = (
            f" | Grid: {grid['total_columns_discovered']} cols ({grid.get('temporal_bucket_columns_count', 0)} temporal), {grid['total_stitched_rows_sampled']} rows"
            if grid else ""
        )
        line = f"[{cid}] {comp['title']} [{cat}]: {comp['all_controls_count']} ctrls{grid_info}"
        print(f"║  • {line[:80]:<80} ║", flush=True)
    print("╠" + "═" * 84 + "╣", flush=True)
    print(f"║  📄 Component Blueprint: {str(out_dir / 'business_blueprint.md'):<58} ║", flush=True)
    print(f"║  🗂️  Consolidated JSON:   {str(out_dir / 'consolidated_components.json'):<58} ║", flush=True)
    print(f"║  🔗 Causal Graph JSON:    {str(out_dir / 'causal_reachability_graph.json'):<58} ║", flush=True)
    print("╚" + "═" * 84 + "╝\n", flush=True)
    return out_dir


async def harvest_all_workspace_tabs(
    page: Page,
    config: Dict[str, Any],
    client_id: str,
) -> None:
    await ensure_browser_engine_loaded(page, config)
    tab_labels: List[str] = await page.evaluate(
        """() => {
            const tabs = Array.from(document.querySelectorAll('.analysis-tabs span, aeap-primary-toolbar [role="tab"]'));
            return tabs
                .filter(el => el.offsetWidth > 5 && el.offsetHeight > 5)
                .map(el => (el.innerText || '').trim())
                .filter(t => t.length > 0 && t.toLowerCase() !== 'export');
        }"""
    ) or []

    if not tab_labels:
        await harvest_current_tab(page, config, client_id, run_interactive_agent=True)
        return

    print(f"🌐 Discovered {len(tab_labels)} Workspace Tabs to Harvest: {tab_labels}", flush=True)
    for idx, t_lbl in enumerate(tab_labels, 1):
        print(f"\n🧭 [{idx}/{len(tab_labels)}] Switching to Workspace Tab: '{t_lbl}'...", flush=True)
        try:
            tab_loc = page.locator(f'.analysis-tabs span:has-text("{t_lbl}"), aeap-primary-toolbar [role="tab"]:has-text("{t_lbl}")').first
            if await tab_loc.is_visible(timeout=3000):
                await tab_loc.click()
                await page.wait_for_timeout(2500)
                await harvest_current_tab(page, config, client_id, run_interactive_agent=True)
        except Exception as exc:
            print(f"   ⚠️ Could not switch to tab '{t_lbl}': {exc}", flush=True)


async def main() -> None:
    config: Dict[str, Any] = {}
    if CONFIG_PATH.exists():
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    client_id = os.getenv("CLIENT_ID", "wba").strip().lower()
    start_url = os.getenv("TARGET_APP_URL", "https://stage.wba.esp.antuit.ai/dp/")

    auth_dir = Path(f"./workspaces/{client_id}/outputs/auth_profile").resolve()
    auth_dir.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(auth_dir),
            headless=False,
            no_viewport=True,
            ignore_https_errors=True,
            args=[
                "--start-maximized",
                "--window-position=0,0",
                "--ignore-certificate-errors",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        page = context.pages[0] if context.pages else await context.new_page()

        print(f"🌐 Launching Persistent MFA Browser Profile ({auth_dir})...", flush=True)
        print(f"🔗 Navigating to {start_url}...", flush=True)
        await page.goto(start_url, wait_until="domcontentloaded")

        while True:
            cmd = await asyncio.to_thread(
                input,
                "\n👉 [SEAL v2 MFA-Ready Agentic Harvester Controls]\n"
                "   1. Complete MFA sign-in in the open browser window and navigate to your target screen.\n"
                "   2. Press [Enter] to Run Agentic Harvester on Current Tab (Includes Downstream Cascades)\n"
                "   3. Type  'a' + [Enter] to Harvest ALL Workspace Tabs Automatically\n"
                "   4. Type  's' + [Enter] for Fast Static Component Inventory (~1s)\n"
                "   5. Type  'q' + [Enter] to Quit\n"
                "   Choice > ",
            )
            choice = cmd.strip().lower()
            if choice == "q":
                break

            page = context.pages[-1]

            if choice == "a":
                await harvest_all_workspace_tabs(page, config, client_id)
            else:
                await harvest_current_tab(
                    page=page,
                    config=config,
                    client_id=client_id,
                    run_interactive_agent=(choice != "s"),
                )


if __name__ == "__main__":
    asyncio.run(main())

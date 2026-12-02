"""
SEAL v2 — test2_globalfilters.py
================================================================================
Interactive CLI Test Runner for:
  - Increment 2: 6-Stage Deterministic Global Filter Sidebar & Active Pill Bar Audit
  - Agent 2: Known-Feature Supervisor (`run_agent2_global_filter_supervisor`)
  - Increment 2.5 (v8.0): Registry-Grounded Behavioral Experiments, Continuous
    Spatial Observer (`Ring 0`–`Ring 3`), and Backward Causal Precondition Slicer
    (`run_closed_loop_behavioral_experiments`)
================================================================================
"""

from __future__ import annotations

import asyncio
import datetime
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from playwright.async_api import Page, async_playwright

from harvester.behavioral_experiment_engine import run_closed_loop_behavioral_experiments
from harvester.global_filter_auditor import GlobalFilterAndPillBarAuditor

load_dotenv()

APP_URL = os.getenv(
    "DA_APP_URL",
    "https://stage.shopbop.antuit.ai/dp/",
)
AUTH_PROFILE_DIR = Path(
    os.getenv(
        "DA_AUTH_PROFILE_DIR",
        "./workspaces/shopbop/outputs/auth_profile",
    )
).resolve()

JS_CORE_PATH = Path("./harvester/browser_dom_engine.js").resolve()
OUTPUT_ROOT = Path("./harvester_outputs").resolve()


async def ensure_js_sensor_injected(page: Page) -> None:
    """Injects `harvester/browser_dom_engine.js` into the active page if not present."""
    if not JS_CORE_PATH.exists():
        raise FileNotFoundError(f"Missing JS sensor file at: {JS_CORE_PATH}")
    js_code = JS_CORE_PATH.read_text(encoding="utf-8")
    await page.evaluate(js_code)
    has_engine = await page.evaluate("Boolean(window.__DARulesEngine)")
    if not has_engine:
        raise RuntimeError("Failed to initialize `window.__DARulesEngine` on page!")


async def main() -> None:
    AUTH_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        print(f"\n🌐 Navigating to {APP_URL} (Persistent MFA Profile: {AUTH_PROFILE_DIR})...")
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(AUTH_PROFILE_DIR),
            headless=False,
            viewport={"width": 1440, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = context.pages[0] if context.pages else await context.new_page()

        js_code = JS_CORE_PATH.read_text(encoding="utf-8")
        await context.add_init_script(js_code)
        await page.goto(APP_URL, wait_until="domcontentloaded", timeout=90000)

        while True:
            print("\n👉 [Increment 2 + 2.5: Global Filter Auditor & OpenCV Behavioral Experiment Controls]")
            print("   • Press [Enter]     to Run 6-Stage Global Filter + Waterfall + LAW_08 Audit")
            print("   • Type  'a' + [Enter] to Run Audit + Agent 2 (Known-Feature Supervisor)")
            print("   • Type  'e' + [Enter] to Run Audit + Agent 2 + Closed-Loop OpenCV Behavioral Experiments (Agent A + Agent B)")
            print("   • Type  'q' + [Enter] to Quit")

            choice = (await asyncio.to_thread(input, "   Choice > ")).strip().lower()
            if choice == "q":
                break

            await ensure_js_sensor_injected(page)

            ts = datetime.datetime.now().strftime("%H%M%S")
            run_dir = OUTPUT_ROOT / f"inc2_global_filter_{ts}"
            shots_dir = run_dir / "shots"
            shots_dir.mkdir(parents=True, exist_ok=True)

            auditor = GlobalFilterAndPillBarAuditor(page=page, shots_dir=shots_dir)
            report = await auditor.run_full_audit(run_agent2=(choice in ("a", "e")))

            if choice == "e":
                await run_closed_loop_behavioral_experiments(
                    page=page,
                    audit_report=report,
                    shots_dir=shots_dir,
                )

            report_path = run_dir / "global_filter_audit_report.json"
            report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(f"💾 Saved Global Filter Audit Report -> {report_path}")
            print(f"📸 Saved annotated screenshots in   -> {shots_dir}")

        await context.close()


if __name__ == "__main__":
    asyncio.run(main())

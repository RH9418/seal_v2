#!/usr/bin/env python3
"""
test_step1_sensor.py — Increment 1 (v6.3 — Shopbop Ancestor Scroll + Live Scroll-Synced Highlights)
====================================================================================================
Verifies:
  1. Ancestor-walk scroll container discovery finds downstream sections on Shopbop & WBA.
  2. Live Scroll-Synced Highlights move smoothly when you scroll the page and never overlap!
  3. Typing 't' + [Enter] clicks Row 0 in the Master Grid to mount downstream sections first,
     then scans and highlights all baseline + downstream sections.
"""

import os
import json
import asyncio
from pathlib import Path
from dotenv import load_dotenv
from playwright.async_api import async_playwright, Page

load_dotenv()
os.environ["NODE_TLS_REJECT_UNAUTHORIZED"] = os.getenv("NODE_TLS_REJECT_UNAUTHORIZED", "0")

DOM_ENGINE_PATH = Path("./harvester/browser_dom_engine.js")


async def ensure_dom_engine_injected(page: Page) -> None:
    js_source = DOM_ENGINE_PATH.read_text(encoding="utf-8")
    await page.evaluate(js_source)
    is_bound = await page.evaluate("() => typeof window.__DARulesEngine !== 'undefined'")
    if not is_bound:
        raise RuntimeError(
            "window.__DARulesEngine is undefined after evaluating harvester/browser_dom_engine.js!"
        )


async def main() -> None:
    if not DOM_ENGINE_PATH.exists():
        raise FileNotFoundError(f"Missing {DOM_ENGINE_PATH}. Save browser_dom_engine.js first.")

    client_id = os.getenv("CLIENT_ID", "shopbop").strip().lower()
    start_url = os.getenv(
        "TARGET_APP_URL",
        "https://stage.shopbop.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=6&tabIndex=2",
    )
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

        print(f"🌐 Navigating to {start_url}...")
        await page.goto(start_url, wait_until="domcontentloaded", timeout=60000)

        while True:
            cmd = await asyncio.to_thread(
                input,
                "\n👉 [Increment 1 Sensor Controls (Shopbop & WBA)]\n"
                "   • Press [Enter]     to Scan All Sections Across Vertical Scroll + Live Scroll-Synced Highlights\n"
                "   • Type  't' + [Enter] to Click Row 0 in Master Grid (Mount Downstream) + Scan All Sections\n"
                "   • Type  'c' + [Enter] to Clear Visual Overlay\n"
                "   • Type  'q' + [Enter] to Quit\n"
                "   Choice > ",
            )
            choice = cmd.strip().lower()
            if choice == "q":
                break
            page = context.pages[-1]
            await ensure_dom_engine_injected(page)

            if choice == "c":
                await page.evaluate("window.__DARulesEngine.clearOverlay()")
                print("🧹 Cleared visual overlay.")
                continue

            if choice == "t":
                res = await page.evaluate("window.__DARulesEngine.ensureMasterGridRow0Selected()")
                print(f"⚡ Master Grid Row 0 Trigger: {res}")
                await asyncio.sleep(2.5)

            active_tab = await page.evaluate("window.__DARulesEngine.getActiveWorkspaceTabName()")
            all_tabs = await page.evaluate("window.__DARulesEngine.discoverWorkspaceTabs()")
            sections = await page.evaluate("window.__DARulesEngine.discoverAllSectionsAcrossVerticalScroll()")
            drawn_count = await page.evaluate(
                f"window.__DARulesEngine.renderMacroSectionsOverlay({json.dumps(sections)})"
            )

            print("\n" + "═" * 128)
            print(f"🧭 ACTIVE WORKSPACE TAB: '{active_tab}' | ALL TABS: {[t['label'] for t in all_tabs]}")
            print(f"📦 TOTAL SECTIONS DISCOVERED ACROSS VERTICAL SCROLL: {len(sections)} ({drawn_count} currently visible in viewport)")
            print("─" * 128)
            print(
                f"{'ID':<4} | {'Unique Disambiguated Title':<34} | {'Initial State':<18} | {'DOM Tag':<28} | {'Ctrls':<5} | {'Grid / Slicer Details'}"
            )
            print("─" * 128)
            for s in sections:
                g = s.get("grid_summary")
                if g:
                    pag = f", total={g['pagination_total']}" if g.get("pagination_total") else ""
                    detail = f"Grid: {g['visible_col_count']} cols, {g['visible_row_count']} vis rows{pag} -> {g['sample_headers'][:4]}"
                elif s.get("has_svg_chart"):
                    detail = "Chart: SVG / Time-Series Canvas"
                elif s.get("field_labels"):
                    detail = f"Fields: {s['field_labels'][:6]}"
                else:
                    detail = "—"
                init_state = s.get("initial_expansion_state", "EXPANDED_ON_LOAD")
                print(
                    f"{s['section_id']:<4} | {s['title'][:34]:<34} | {init_state:<18} | <{s['tag']}>{'':<{max(0, 26 - len(s['tag']))}} | "
                    f"{s.get('controls_count', 0):<5} | {detail}"
                )
            print("═" * 128)
            print("✨ Try scrolling the browser up and down now — the green/amber highlight boxes move live with the page!")


if __name__ == "__main__":
    asyncio.run(main())

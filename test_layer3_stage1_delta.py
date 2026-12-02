import asyncio
from datetime import datetime
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from playwright.async_api import async_playwright

from prompts.prompt_loader import Layer3PromptLoader
from harvester.layer3_state_guardian import Layer3StateGuardian
from agents.layer3_live_exploration_agents import (
    SurfacePlannerAgent,
    ReactiveSubGoalNavigatorAgent,
)

load_dotenv()

TARGET_URL = os.getenv(
    "SEAL_TARGET_URL",
    "https://qa.shopbop.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=6&tabIndex=2",
)


async def wake_downstream_wave1_cards(guardian: Layer3StateGuardian) -> None:
    """Clicks Row 0 of the primary master grid if downstream Wave 1 cards haven't mounted yet."""
    cards = await guardian.discover_cards()
    grid_cards = [c for c in cards if c.get("has_grid")]
    if len(grid_cards) == 1:
        master_uid = grid_cards[0]["card_uid"]
        scene = await guardian.get_card_scene_graph(master_uid)
        row_targets = scene.get("regions", {}).get("DATA_ROWS", [])
        anchor = next(
            (
                r
                for r in row_targets
                if r.get("sub_role") == "ROW_PRIMARY_ANCHOR_TEXT"
            ),
            None,
        )
        if anchor:
            await guardian.execute_atomic_step(
                card_uid=master_uid,
                action_type="CLICK",
                target_uid=anchor["uid"],
                semantic_key=anchor.get("semantic_key", ""),
                auto_restore=False,
            )
            await asyncio.sleep(1.8)


async def main() -> None:
    prompt_loader = Layer3PromptLoader("prompts/layer3_agent_prompts.yaml")

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False, args=["--start-maximized"]
        )
        context = await browser.new_context(no_viewport=True)
        page = await context.new_page()

        print(f"\n🌐 Navigating to {TARGET_URL}...")
        await page.goto(TARGET_URL, wait_until="domcontentloaded")
        print("   ⏳ Waiting for Demand Analysis workspace shell to finish loading...")

        print(
            "\n👉 [STAGE 1 — ZERO-FEATURE-CODE MULTI-AGENT SUITE (v6.0)]\n"
            "   • Press [Enter] once the dashboard is visible to run Agent 3A & Agent 3B\n"
            "   • Type 'q' + [Enter] to Quit"
        )
        choice = input("   Choice > ").strip().lower()
        if choice == "q":
            await browser.close()
            return

        guardian = Layer3StateGuardian(page)
        planner = SurfacePlannerAgent(prompt_loader)
        navigator = ReactiveSubGoalNavigatorAgent(guardian, prompt_loader)

        initial_cards = await guardian.discover_cards()
        print(
            f"\n🔍 Discovered {len(initial_cards)} Initial Component Card(s): "
            f"{[c['title'] for c in initial_cards]}"
        )

        await wake_downstream_wave1_cards(guardian)
        all_cards = await guardian.discover_cards()
        print(
            f"🔍 Total Active Component Card(s) After Wavefront Wake-Up: "
            f"{len(all_cards)} -> {[c['title'] for c in all_cards]}"
        )

        full_report = []

        for card in all_cards:
            card_uid = card["card_uid"]
            title = card["title"]
            scene = await guardian.get_card_scene_graph(card_uid)
            tooltips = await guardian.sweep_top_bar_tooltips(card_uid)
            plan = planner.create_plan(card, scene, tooltips)

            print("\n" + "━" * 104)
            print(
                f"📦 COMPONENT: '{title}' ({card['tag']}) | "
                f"Grid={card['has_grid']} | Chart={card['has_chart']} | "
                f"VisibleRows={plan.total_visible_rows} | Columns={plan.total_columns}"
            )
            if tooltips:
                print(f"   🏷️  TOP_BAR Tooltips: {list(tooltips.values())}")
            print(
                f"   🧠 [Agent 3A Plan]: Scheduled {len(plan.goals)} Goal(s) | "
                f"Representative Filter Columns={plan.selected_filter_columns} | "
                f"PaginationDetected={plan.pagination_detected} ('{plan.bottom_bar_summary}')"
            )
            for g in plan.goals:
                if g.goal_type == "COLUMN_FILTER_LIFECYCLE":
                    print(
                        f"      • Filter Goal [{g.column_name} ({g.datatype})] -> "
                        f"Sample-Derived Cond1='{g.test_value_1}', Cond2='{g.test_value_2}'"
                    )
            print("━" * 104)

            card_traces = []
            for goal in plan.goals:
                trace = await navigator.execute_goal(card_uid, goal, tooltips)
                card_traces.append(trace)

            full_report.append(
                {
                    "card": card,
                    "plan": plan.model_dump(),
                    "traces": card_traces,
                }
            )

        out_dir = Path("harvester_outputs") / f"stage1_v6_{datetime.now().strftime('%H%M%S')}"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "stage1_v6_multi_agent_report.json"
        out_file.write_text(json.dumps(full_report, indent=2), encoding="utf-8")
        print(f"\n✅ Saved v6.0 Multi-Agent Report -> {out_file}")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())

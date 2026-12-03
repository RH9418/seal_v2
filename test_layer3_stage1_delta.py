# # FILE: test_layer3_stage1_delta.py
# import asyncio
# import json
# import os
# from datetime import datetime
# from pathlib import Path
# from typing import Any, Dict, List, Optional
# from dotenv import load_dotenv
# from playwright.async_api import async_playwright

# from prompts.prompt_loader import Layer3PromptLoader
# from harvester.layer1_context_bridge import Layer1ContextBridge
# from harvester.layer3_state_guardian import Layer3StateGuardian
# from agents.layer3_live_exploration_agents import (
#     SurfacePlannerAgent,
#     ReactiveSubGoalNavigatorAgent,
# )

# load_dotenv()

# TARGET_URL = os.getenv(
#     "SEAL_TARGET_URL",
#     "https://stage.wba.esp.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=8&tabIndex=1",
# )


# def flush_stdin() -> None:
#     try:
#         import msvcrt

#         while msvcrt.kbhit():
#             msvcrt.getch()
#     except ImportError:
#         pass


# async def wake_downstream_wave1_wave2_cards(
#     guardian: Layer3StateGuardian,
#     l1_bridge: Layer1ContextBridge,
#     active_tab: str,
# ) -> None:
#     await guardian.switch_to_workspace_tab(active_tab)
#     cards = await guardian.discover_cards()
#     grid_cards = [c for c in cards if c.get("has_grid")]
#     if not grid_cards:
#         return

#     # Pick the primary driver grid (skipping `NONE_NOT_A_DRIVER` summary totals like `Product Total` / `Location Total`)
#     master = grid_cards[0]
#     for c in grid_cards:
#         l1_ent = l1_bridge.match_entity_metadata(
#             active_tab, c["title"], c.get("sample_headers", [])
#         )
#         if l1_ent:
#             trig_caps = l1_ent.get("driver_trigger_capabilities") or {}
#             if (
#                 trig_caps
#                 and trig_caps.get("trigger_mechanic") != "NONE_NOT_A_DRIVER"
#             ):
#                 master = c
#                 break

#     master_uid = master["card_uid"]
#     await guardian.enforce_clean_card_state(master_uid, keep_unfolded=True)
#     await guardian.scroll_grid_horizontally(master_uid, "LEFT_ORIGIN", 0)
#     arch = await guardian.classify_grid_and_find_anchor(master_uid)

#     if arch.get("is_drillable_dimension_grid") and arch.get("anchor_cell_bbox"):
#         l1_master = l1_bridge.match_entity_metadata(
#             active_tab, master["title"], master.get("sample_headers", [])
#         )
#         trig_mech = (
#             (l1_master.get("driver_trigger_capabilities") or {}).get(
#                 "trigger_mechanic", ""
#             )
#             if l1_master
#             else ""
#         )
#         if trig_mech == "DRILL_DOWN_THEN_ROW_SELECT" and not arch.get(
#             "row_selector_bbox"
#         ):
#             a_box = arch["anchor_cell_bbox"]
#             await guardian.page.mouse.click(
#                 a_box["cx"], a_box["cy"], button="right"
#             )
#             await asyncio.sleep(0.50)
#             ctx = await guardian.inspect_context_menu()
#             dd = next(
#                 (
#                     o
#                     for o in ctx.get("options", [])
#                     if o.get("is_drill_down") and o.get("enabled")
#                 ),
#                 None,
#             )
#             if dd:
#                 await guardian.page.mouse.click(
#                     dd["bbox"]["cx"], dd["bbox"]["cy"]
#                 )
#                 await asyncio.sleep(1.20)
#                 arch = await guardian.classify_grid_and_find_anchor(master_uid)

#     if arch.get("row_selector_bbox") and not arch.get("row_selector_checked"):
#         box = arch["row_selector_bbox"]
#         await guardian.page.mouse.click(box["cx"], box["cy"])
#         await asyncio.sleep(1.60)
#     elif arch.get("anchor_cell_bbox") and not arch.get("row_selector_bbox"):
#         box = arch["anchor_cell_bbox"]
#         await guardian.page.mouse.click(box["cx"], box["cy"])
#         await asyncio.sleep(1.20)

#     cards_w1 = await guardian.discover_cards()
#     for c in cards_w1:
#         l1_ent = l1_bridge.match_entity_metadata(
#             active_tab, c["title"], c.get("sample_headers", [])
#         )
#         c_title = (l1_ent.get("title") if l1_ent else c["title"]) or ""
#         if "location" in c_title.lower() or (
#             l1_ent
#             and (l1_ent.get("driver_trigger_capabilities") or {}).get(
#                 "has_card_apply_button"
#             )
#         ):
#             await guardian.ensure_driver_card_selection_committed(c["card_uid"])

#     await guardian.safe_evaluate("() => window.scrollBy(0, 600)")
#     await asyncio.sleep(0.80)


# async def wake_wave3_promo_flag_cards(
#     guardian: Layer3StateGuardian,
#     l1_bridge: Layer1ContextBridge,
#     active_tab: str,
# ) -> None:
#     """
#     Checks if `Weekly Summary` is mounted and clicks a Promo Flag cell/icon
#     (unfolding `Weekly Summary` first if collapsed) to wake Wave 3 `Event Details`.
#     """
#     cards = await guardian.discover_cards()
#     weekly_card = next(
#         (c for c in cards if "weekly summary" in c.get("title", "").lower()),
#         None,
#     )
#     if not weekly_card:
#         return

#     w_uid = weekly_card["card_uid"]
#     await guardian.enforce_clean_card_state(w_uid, keep_unfolded=True)
#     promo_target = await guardian.find_promo_flag_in_card(w_uid)
#     if promo_target and promo_target.get("bbox"):
#         p_box = promo_target["bbox"]
#         print(
#             f"   🚩 [Wave 3 Promo-Flag Wake-Up]: Clicking Promo Flag in 'Weekly Summary' (Col='{promo_target.get('col_id', '')}')..."
#         )
#         await guardian.page.mouse.click(p_box["cx"], p_box["cy"])
#         await asyncio.sleep(1.50)
#         await guardian.safe_evaluate("() => window.scrollBy(0, 500)")
#         await asyncio.sleep(0.60)


# async def ensure_card_mounted_and_rebound(
#     target_title: str,
#     active_tab: str,
#     guardian: Layer3StateGuardian,
#     l1_bridge: Layer1ContextBridge,
# ) -> Optional[Dict[str, Any]]:
#     await guardian.switch_to_workspace_tab(active_tab)
#     cards = await guardian.discover_cards()
#     for c in cards:
#         l1_ent = l1_bridge.match_entity_metadata(
#             active_tab, c["title"], c.get("sample_headers", [])
#         )
#         resolved_title = (
#             l1_ent.get("title") if l1_ent else c["title"]
#         ) or c["title"]
#         if resolved_title.lower() == target_title.lower():
#             c["title"] = resolved_title
#             c["scoped_locator"] = f"{c['tag']}:has-text(\"{resolved_title}\")"
#             scene = await guardian.get_card_scene_graph(c["card_uid"])
#             cols = len(scene.get("sample_data_table", {}).get("columns", []))
#             top_ctrls = len(scene.get("regions", {}).get("TOP_BAR", []))
#             if cols > 0 or top_ctrls > 0:
#                 return c

#     print(
#         f"   🔄 [Layer 1 Self-Healer]: Card '{target_title}' was dismounted/empty -> Replaying Layer 1 upstream trigger chain on '{active_tab}'..."
#     )
#     await wake_downstream_wave1_wave2_cards(guardian, l1_bridge, active_tab)
#     cards_after = await guardian.discover_cards()
#     for c in cards_after:
#         l1_ent = l1_bridge.match_entity_metadata(
#             active_tab, c["title"], c.get("sample_headers", [])
#         )
#         resolved_title = (
#             l1_ent.get("title") if l1_ent else c["title"]
#         ) or c["title"]
#         if resolved_title.lower() == target_title.lower():
#             c["title"] = resolved_title
#             c["scoped_locator"] = f"{c['tag']}:has-text(\"{resolved_title}\")"
#             return c
#     return None


# async def audit_single_card(
#     card: Dict[str, Any],
#     active_tab: str,
#     is_downstream: bool,
#     guardian: Layer3StateGuardian,
#     l1_bridge: Layer1ContextBridge,
#     planner: SurfacePlannerAgent,
#     navigator: ReactiveSubGoalNavigatorAgent,
# ) -> Dict[str, Any]:
#     await guardian.switch_to_workspace_tab(active_tab)
#     await guardian.enforce_clean_card_state(keep_unfolded=False)
#     card_uid = card["card_uid"]
#     l1_ent = l1_bridge.match_entity_metadata(
#         active_tab, card["title"], card.get("sample_headers", [])
#     )
#     if l1_ent and l1_ent.get("title"):
#         card["title"] = l1_ent["title"]
#         card["scoped_locator"] = f"{card['tag']}:has-text(\"{card['title']}\")"

#     title = card["title"]
#     reachability = l1_bridge.build_reachability_chain(
#         active_tab, l1_ent, title
#     )

#     scene = await guardian.get_card_scene_graph(card_uid)
#     if (
#         is_downstream
#         and len(scene.get("sample_data_table", {}).get("columns", [])) == 0
#         and len(scene.get("regions", {}).get("TOP_BAR", [])) == 0
#     ):
#         healed_card = await ensure_card_mounted_and_rebound(
#             title, active_tab, guardian, l1_bridge
#         )
#         if healed_card:
#             card = healed_card
#             card_uid = healed_card["card_uid"]
#             scene = await guardian.get_card_scene_graph(card_uid)

#     tooltips = await guardian.sweep_top_bar_tooltips(card_uid)
#     plan = planner.create_plan(
#         active_tab,
#         card,
#         scene,
#         tooltips,
#         reachability,
#         l1_ent,
#         was_unfolded=False,
#     )

#     prefix = (
#         "📦 [DOWNSTREAM WAVE] COMPONENT" if is_downstream else "📦 COMPONENT"
#     )
#     print("\n" + "━" * 112)
#     print(
#         f"{prefix} [{active_tab}]: '{title}' ({card['tag']}) | Archetype={plan.grid_archetype} (Drillable={plan.is_drillable_dimension_grid}) | "
#         f"VisibleRows={plan.total_visible_rows} | Columns={plan.total_columns}"
#     )
#     print(f"   🧭 Card Scoped Locator: `{plan.card_scoped_locator}`")
#     print(
#         f"   🔗 Reachability Chain:  {' -> '.join(plan.card_reachability_chain)}"
#     )
#     if tooltips:
#         print(f"   🏷️  TOP_BAR Tooltips:    {list(tooltips.values())}")
#     print(
#         f"   🧠 [Agent 3A Plan]: Scheduled {len(plan.goals)} Goal(s) across ALL {plan.total_columns} Columns {plan.all_columns}"
#     )
#     print("━" * 112)

#     card_traces = []
#     active_uid = card_uid

#     for goal in plan.goals:
#         trace = await navigator.execute_goal(active_uid, goal, tooltips)
#         card_traces.append(trace)

#         if trace.get("rebound_card_uid"):
#             active_uid = trace["rebound_card_uid"]

#         if goal.goal_type == "CARD_EXPANSION_UNFOLD" and trace.get("unfolded"):
#             scene_unfolded = await guardian.get_card_scene_graph(active_uid)
#             tooltips_unfolded = await guardian.sweep_top_bar_tooltips(
#                 active_uid
#             )
#             unfolded_plan = planner.create_plan(
#                 active_tab,
#                 card,
#                 scene_unfolded,
#                 tooltips_unfolded,
#                 reachability,
#                 l1_ent,
#                 was_unfolded=True,
#             )
#             print(
#                 f"   🧠 [Agent 3A Dynamic Re-Plan on Unfolded '{title}']: "
#                 f"Scheduled {len(unfolded_plan.goals)} Goal(s) across ALL {unfolded_plan.total_columns} Columns {unfolded_plan.all_columns}"
#             )
#             for sub_goal in unfolded_plan.goals:
#                 sub_trace = await navigator.execute_goal(
#                     active_uid, sub_goal, tooltips_unfolded
#                 )
#                 card_traces.append(sub_trace)
#                 if sub_trace.get("rebound_card_uid"):
#                     active_uid = sub_trace["rebound_card_uid"]

#     if l1_ent and l1_ent.get("driver_trigger_capabilities"):
#         trig_mech = (l1_ent.get("driver_trigger_capabilities") or {}).get(
#             "trigger_mechanic", ""
#         )
#         if trig_mech != "NONE_NOT_A_DRIVER":
#             committed = await guardian.ensure_driver_card_selection_committed(
#                 active_uid
#             )
#             if committed:
#                 print(
#                     f"   🔒 [Driver State Preserved on '{title}']: {' + '.join(committed)}"
#                 )

#     return {
#         "tab": active_tab,
#         "card": card,
#         "plan": plan.model_dump(),
#         "traces": card_traces,
#     }


# async def audit_single_tab(
#     active_tab: str,
#     guardian: Layer3StateGuardian,
#     l1_bridge: Layer1ContextBridge,
#     planner: SurfacePlannerAgent,
#     navigator: ReactiveSubGoalNavigatorAgent,
# ) -> List[Dict[str, Any]]:
#     await guardian.switch_to_workspace_tab(active_tab)
#     await guardian.wait_for_navigation_stability(settle_seconds=0.8)
#     await guardian.safe_evaluate("() => window.scrollTo(0, 0)")
#     await asyncio.sleep(0.35)

#     initial_cards = await guardian.discover_cards()
#     for c in initial_cards:
#         l1_ent = l1_bridge.match_entity_metadata(
#             active_tab, c["title"], c.get("sample_headers", [])
#         )
#         if l1_ent and l1_ent.get("title"):
#             c["title"] = l1_ent["title"]
#             c["scoped_locator"] = f"{c['tag']}:has-text(\"{c['title']}\")"

#     print(
#         f"\n================================================================================================================\n"
#         f"🗂️  WORKSPACE TAB: '{active_tab}' | Discovered {len(initial_cards)} Wave-0 Component Card(s): {[c['title'] for c in initial_cards]}\n"
#         f"================================================================================================================"
#     )

#     tab_report: List[Dict[str, Any]] = []
#     audited_titles = set()

#     for card in initial_cards:
#         res = await audit_single_card(
#             card, active_tab, False, guardian, l1_bridge, planner, navigator
#         )
#         audited_titles.add(res["card"]["title"])
#         tab_report.append(res)

#     # Wake Wave 1 / Wave 2 downstream cards
#     await wake_downstream_wave1_wave2_cards(guardian, l1_bridge, active_tab)
#     post_wake_cards = await guardian.discover_cards()

#     for card in post_wake_cards:
#         l1_ent = l1_bridge.match_entity_metadata(
#             active_tab, card["title"], card.get("sample_headers", [])
#         )
#         if l1_ent and l1_ent.get("title"):
#             card["title"] = l1_ent["title"]
#             c_title = card["title"]
#             card["scoped_locator"] = f"{card['tag']}:has-text(\"{c_title}\")"

#         if card["title"] in audited_titles:
#             continue
#         audited_titles.add(card["title"])

#         res = await audit_single_card(
#             card, active_tab, True, guardian, l1_bridge, planner, navigator
#         )
#         tab_report.append(res)

#     # Wake Wave 3 Promo-Flag downstream cards (e.g., `Event Details`)
#     await wake_wave3_promo_flag_cards(guardian, l1_bridge, active_tab)
#     wave3_cards = await guardian.discover_cards()

#     for card in wave3_cards:
#         l1_ent = l1_bridge.match_entity_metadata(
#             active_tab, card["title"], card.get("sample_headers", [])
#         )
#         if l1_ent and l1_ent.get("title"):
#             card["title"] = l1_ent["title"]
#             c_title = card["title"]
#             card["scoped_locator"] = f"{card['tag']}:has-text(\"{c_title}\")"

#         if card["title"] in audited_titles:
#             continue
#         audited_titles.add(card["title"])

#         res = await audit_single_card(
#             card, active_tab, True, guardian, l1_bridge, planner, navigator
#         )
#         tab_report.append(res)

#     return tab_report


# def generate_markdown_summary(
#     multitab_report: Dict[str, List[Dict[str, Any]]]
# ) -> str:
#     lines = [
#         "# SEAL v2 — Layer 3 Multi-Tab & Cross-UI Capability Matrix (`v11.1`)",
#         "",
#         "| Workspace Tab | Component Card | Tag | Archetype | Drillable | Columns | Goals Executed | Reachability Chain |",
#         "| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
#     ]
#     for tab_name, cards_list in multitab_report.items():
#         for item in cards_list:
#             c = item.get("card", {})
#             p = item.get("plan", {})
#             t = item.get("traces", [])
#             chain_str = " -> ".join(p.get("card_reachability_chain", []))
#             lines.append(
#                 f"| **{tab_name}** | `{c.get('title', '')}` | `{c.get('tag', '')}` | "
#                 f"`{p.get('grid_archetype', '')}` | `{p.get('is_drillable_dimension_grid', False)}` | "
#                 f"{p.get('total_columns', 0)} | {len(t)} | {chain_str} |"
#             )
#     return "\n".join(lines) + "\n"


# async def run_audit_pass(
#     mode: str,
#     guardian: Layer3StateGuardian,
#     l1_bridge: Layer1ContextBridge,
#     planner: SurfacePlannerAgent,
#     navigator: ReactiveSubGoalNavigatorAgent,
# ) -> None:
#     await guardian.wait_for_navigation_stability(settle_seconds=1.0)
#     multitab_report: Dict[str, List[Dict[str, Any]]] = {}

#     if mode.lower() == "all":
#         dom_tabs = [t["label"] for t in await guardian.discover_workspace_tabs()]
#         l1_tabs = l1_bridge.get_discovered_tabs()
#         target_tabs = l1_tabs if l1_tabs else dom_tabs
#         print(f"\n🌐 [MULTI-TAB AUDIT MODE]: Scheduled Tabs -> {target_tabs}")

#         for idx, tab_label in enumerate(target_tabs):
#             switched = await guardian.switch_to_workspace_tab(tab_label)
#             if not switched:
#                 print(f"   ⚠️ Could not switch to tab '{tab_label}', skipping...")
#                 continue
#             if idx > 0:
#                 await guardian.reset_and_collapse_global_filters()
#             multitab_report[tab_label] = await audit_single_tab(
#                 tab_label, guardian, l1_bridge, planner, navigator
#             )
#     elif mode.strip():
#         tab_label = mode.strip()
#         switched = await guardian.switch_to_workspace_tab(tab_label)
#         if not switched:
#             tab_label = await guardian.get_active_workspace_tab() or tab_label
#         multitab_report[tab_label] = await audit_single_tab(
#             tab_label, guardian, l1_bridge, planner, navigator
#         )
#     else:
#         active_tab = await guardian.get_active_workspace_tab() or "Alerts"
#         multitab_report[active_tab] = await audit_single_tab(
#             active_tab, guardian, l1_bridge, planner, navigator
#         )

#     out_dir = (
#         Path("harvester_outputs")
#         / f"layer3_v11_{datetime.now().strftime('%H%M%S')}"
#     )
#     out_dir.mkdir(parents=True, exist_ok=True)
#     json_file = out_dir / "layer3_v11_multitab_audit_report.json"
#     md_file = out_dir / "layer3_v11_multitab_summary.md"

#     json_file.write_text(json.dumps(multitab_report, indent=2), encoding="utf-8")
#     md_file.write_text(generate_markdown_summary(multitab_report), encoding="utf-8")
#     print(f"\n✅ Saved v11.1 Multi-Tab JSON Report     -> {json_file}")
#     print(f"✅ Saved v11.1 Multi-Tab Markdown Matrix -> {md_file}")


# async def main() -> None:
#     prompt_loader = Layer3PromptLoader("prompts/layer3_agent_prompts.yaml")
#     l1_bridge = Layer1ContextBridge("layer1_topology_and_graphql_dag.json")

#     p = await async_playwright().start()
#     browser = await p.chromium.launch(headless=False, args=["--start-maximized"])
#     context = await browser.new_context(no_viewport=True)
#     page = await context.new_page()

#     print(f"\n🌐 Navigating to {TARGET_URL}...")
#     await page.goto(TARGET_URL, wait_until="domcontentloaded")
#     print(
#         "   ⏳ Waiting for Demand Analysis workspace shell (or SSO login) to finish loading..."
#     )
#     await asyncio.sleep(1.0)

#     guardian = Layer3StateGuardian(
#         page, known_tabs=l1_bridge.get_discovered_tabs()
#     )
#     planner = SurfacePlannerAgent(prompt_loader)
#     navigator = ReactiveSubGoalNavigatorAgent(guardian, prompt_loader)

#     while True:
#         flush_stdin()
#         print(
#             "\n👉 [STAGE 1 — CLIENT-AGNOSTIC MULTI-TAB & CROSS-UI SUITE (v11.1 — KEEP-ALIVE MODE)]\n"
#             "   • Press [Enter] to audit the current active tab\n"
#             "   • Type 'all' + [Enter] to autonomously audit ALL workspace tabs sequentially\n"
#             "   • Or type a specific tab name + [Enter]\n"
#             "   • Type 'q' + [Enter] when YOU want to close the browser and quit"
#         )
#         choice = await asyncio.to_thread(input, "   Choice > ")
#         cmd = choice.strip()
#         if cmd.lower() == "q":
#             break
#         try:
#             prompt_loader.reload()
#             await run_audit_pass(cmd, guardian, l1_bridge, planner, navigator)
#         except Exception as err:
#             print(f"\n❌ [Audit Pass Error — Browser Kept Open for Inspection]: {err}")

#     await browser.close()
#     await p.stop()


# if __name__ == "__main__":
#     asyncio.run(main())








# FILE: test_layer3_stage1_delta.py
import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from dotenv import load_dotenv
from playwright.async_api import async_playwright

from prompts.prompt_loader import Layer3PromptLoader
from harvester.layer1_context_bridge import Layer1ContextBridge
from harvester.layer3_state_guardian import Layer3StateGuardian
from agents.layer3_live_exploration_agents import (
    SurfacePlannerAgent,
    ReactiveSubGoalNavigatorAgent,
)

load_dotenv()

TARGET_URL = os.getenv(
    "SEAL_TARGET_URL",
    "https://qa.shopbop.antuit.ai/dp/demand-planning/executive-dashboard?workbookId=6&tabIndex=0",
)


def flush_stdin() -> None:
    try:
        import msvcrt

        while msvcrt.kbhit():
            msvcrt.getch()
    except ImportError:
        pass


def resolve_primary_driver_grid(
    grid_cards: List[Dict[str, Any]],
    l1_bridge: Layer1ContextBridge,
    active_tab: str,
) -> Optional[Dict[str, Any]]:
    if not grid_cards:
        return None
    for c in grid_cards:
        l1_ent = l1_bridge.match_entity_metadata(
            active_tab, c["title"], c.get("sample_headers", [])
        )
        if l1_ent:
            trig_caps = l1_ent.get("driver_trigger_capabilities") or {}
            if (
                trig_caps
                and trig_caps.get("trigger_mechanic") != "NONE_NOT_A_DRIVER"
            ):
                return c
    return grid_cards[0]


async def wake_downstream_wave1_wave2_cards(
    guardian: Layer3StateGuardian,
    l1_bridge: Layer1ContextBridge,
    active_tab: str,
) -> None:
    await guardian.switch_to_workspace_tab(active_tab)
    cards = await guardian.discover_cards()
    grid_cards = [c for c in cards if c.get("has_grid")]
    master = resolve_primary_driver_grid(grid_cards, l1_bridge, active_tab)
    if not master:
        return

    master_uid = master["card_uid"]
    await guardian.enforce_clean_card_state(master_uid, keep_unfolded=True)
    await guardian.scroll_grid_horizontally(master_uid, "LEFT_ORIGIN", 0)
    arch = await guardian.classify_grid_and_find_anchor(master_uid)

    if arch.get("is_drillable_dimension_grid") and arch.get("anchor_cell_bbox"):
        l1_master = l1_bridge.match_entity_metadata(
            active_tab, master["title"], master.get("sample_headers", [])
        )
        trig_mech = (
            (l1_master.get("driver_trigger_capabilities") or {}).get(
                "trigger_mechanic", ""
            )
            if l1_master
            else ""
        )
        if trig_mech == "DRILL_DOWN_THEN_ROW_SELECT" and not arch.get(
            "row_selector_bbox"
        ):
            a_box = arch["anchor_cell_bbox"]
            await guardian.page.mouse.click(
                a_box["cx"], a_box["cy"], button="right"
            )
            await asyncio.sleep(0.50)
            ctx = await guardian.inspect_context_menu()
            dd = next(
                (
                    o
                    for o in ctx.get("options", [])
                    if o.get("is_drill_down") and o.get("enabled")
                ),
                None,
            )
            if dd:
                await guardian.page.mouse.click(
                    dd["bbox"]["cx"], dd["bbox"]["cy"]
                )
                await asyncio.sleep(1.20)
                arch = await guardian.classify_grid_and_find_anchor(master_uid)

    if arch.get("row_selector_bbox") and not arch.get("row_selector_checked"):
        box = arch["row_selector_bbox"]
        await guardian.page.mouse.click(box["cx"], box["cy"])
        await asyncio.sleep(1.60)
    elif arch.get("anchor_cell_bbox") and not arch.get("row_selector_bbox"):
        box = arch["anchor_cell_bbox"]
        await guardian.page.mouse.click(box["cx"], box["cy"])
        await asyncio.sleep(1.20)

    cards_w1 = await guardian.discover_cards()
    for c in cards_w1:
        l1_ent = l1_bridge.match_entity_metadata(
            active_tab, c["title"], c.get("sample_headers", [])
        )
        c_title = (l1_ent.get("title") if l1_ent else c["title"]) or ""
        if "location" in c_title.lower() or (
            l1_ent
            and (l1_ent.get("driver_trigger_capabilities") or {}).get(
                "has_card_apply_button"
            )
        ):
            if c.get("tag") == "esp-grid-container" and not c.get(
                "sample_headers"
            ):
                await guardian.enforce_clean_card_state(
                    c["card_uid"], keep_unfolded=True
                )
            await guardian.ensure_driver_card_selection_committed(c["card_uid"])

    await guardian.safe_evaluate("() => window.scrollBy(0, 600)")
    await asyncio.sleep(0.80)


async def wake_and_discover_wave3_promo_flag_cards(
    guardian: Layer3StateGuardian,
    l1_bridge: Layer1ContextBridge,
    active_tab: str,
    already_audited_uids: Set[str],
    already_audited_titles: Set[str],
) -> List[Dict[str, Any]]:
    """
    Executes the Adaptive Master-Grid Descending Sort Promo-Flag Hunter (just like Layer 1):
    1. Checks `Weekly Summary` for a Promo flag inside the `Promo` row.
    2. If no Promo flag is on the initially selected master row, sorts the upstream master driver
       grid's metric columns in DESCENDING order one by one and selects Row 0 until a Promo flag
       is revealed in `Weekly Summary`.
    3. Clicks the Promo flag, scrolls down, rescans the DOM, and returns ONLY the newly spawned
       Wave-3 card(s) (e.g., `Event Details`) so we never re-test existing cards on the page.
    """
    if not l1_bridge.tab_has_promo_flag_wave(active_tab):
        return []

    cards_before = await guardian.discover_cards()
    weekly_card = next(
        (
            c
            for c in cards_before
            if "weekly summary" in c.get("title", "").lower()
        ),
        None,
    )
    if not weekly_card:
        return []

    w_uid = weekly_card["card_uid"]
    await guardian.scroll_card_into_view(w_uid, align_block="center")
    await guardian.enforce_clean_card_state(w_uid, keep_unfolded=True)

    promo_target = await guardian.find_promo_flag_in_card(w_uid)

    # If `Weekly Summary` has a `Promo` row (or Layer 1 recorded a Promo Flag wave) but no flag on the initial row,
    # run the Adaptive Master-Grid Descending Sort Sweep!
    if not (promo_target and promo_target.get("found")):
        grid_cards = [c for c in cards_before if c.get("has_grid")]
        master_card = resolve_primary_driver_grid(
            grid_cards, l1_bridge, active_tab
        )
        if (
            master_card
            and master_card["card_uid"] != w_uid
            and (
                (promo_target and promo_target.get("has_promo_row"))
                or l1_bridge.tab_has_promo_flag_wave(active_tab)
            )
        ):
            m_uid = master_card["card_uid"]
            await guardian.scroll_card_into_view(m_uid, align_block="center")
            await guardian.scroll_grid_horizontally(m_uid, "LEFT_ORIGIN", 0)
            m_arch = await guardian.classify_grid_and_find_anchor(m_uid)
            metric_headers = [
                h
                for h in m_arch.get("headers", [])
                if not h.get("is_auto_group") and h.get("index", 0) > 0
            ]
            print(
                f"   🔎 [Promo Hunter — Single-Select Sort Sweep]: No Promo flag on initial row in 'Weekly Summary'. "
                f"Checking up to {len(metric_headers)} metric column(s) in '{master_card['title']}' via DESC sort + Row 0 selection..."
            )
            for idx_h, h_info in enumerate(metric_headers[:8], start=1):
                col_title = h_info.get("title", "")
                await guardian.scroll_card_into_view(
                    m_uid, align_block="center"
                )
                fresh_arch = await guardian.classify_grid_and_find_anchor(m_uid)
                live_h = next(
                    (
                        x
                        for x in fresh_arch.get("headers", [])
                        if x.get("title") == col_title
                    ),
                    None,
                )
                if not live_h or not live_h.get("bbox"):
                    continue

                print(
                    f"      📉 [Sort Probe {idx_h}/{len(metric_headers)}] Sorting '{master_card['title']}' by '{col_title}' DESC..."
                )
                h_box = live_h["bbox"]
                await guardian.page.mouse.click(h_box["cx"], h_box["cy"])
                await asyncio.sleep(0.85)

                check_arch = await guardian.classify_grid_and_find_anchor(m_uid)
                check_h = next(
                    (
                        x
                        for x in check_arch.get("headers", [])
                        if x.get("title") == col_title
                    ),
                    None,
                )
                if check_h and check_h.get("sort_state") == "ascending":
                    await guardian.page.mouse.click(
                        check_h["bbox"]["cx"], check_h["bbox"]["cy"]
                    )
                    await asyncio.sleep(0.85)
                    check_arch = await guardian.classify_grid_and_find_anchor(
                        m_uid
                    )

                row0_lbl = check_arch.get("anchor_cell_label", "Row_0")
                print(
                    f"         👉 Selecting top-ranked Row 0 '{row0_lbl}' (sorted by '{col_title}' DESC)..."
                )
                if check_arch.get("row_selector_bbox"):
                    s_box = check_arch["row_selector_bbox"]
                    await guardian.page.mouse.click(s_box["cx"], s_box["cy"])
                elif check_arch.get("anchor_cell_bbox"):
                    a_box = check_arch["anchor_cell_bbox"]
                    await guardian.page.mouse.click(a_box["cx"], a_box["cy"])
                await asyncio.sleep(1.75)

                # Re-locate Weekly Summary and check for Promo Flag
                cards_now = await guardian.discover_cards()
                w_now = next(
                    (
                        c
                        for c in cards_now
                        if "weekly summary" in c.get("title", "").lower()
                    ),
                    None,
                )
                if not w_now:
                    continue
                w_uid = w_now["card_uid"]
                await guardian.scroll_card_into_view(
                    w_uid, align_block="center"
                )
                await guardian.enforce_clean_card_state(
                    w_uid, keep_unfolded=True
                )
                promo_target = await guardian.find_promo_flag_in_card(w_uid)
                if promo_target and promo_target.get("found"):
                    print(
                        f"      🎯 [Promo Flag Discovered!] Sorting '{col_title}' DESC -> Row '{row0_lbl}' revealed Promo flag in 'Weekly Summary' (Date='{promo_target.get('col_title', '')}')!"
                    )
                    break

    if not (promo_target and promo_target.get("found") and promo_target.get("bbox")):
        return []

    p_box = promo_target["bbox"]
    print(
        f"   🚩 [Wave 3 Promo-Flag Wake-Up]: Clicking verified Promo Flag in 'Weekly Summary' "
        f"(Row='{promo_target.get('row_label', 'Promo')}', Date='{promo_target.get('col_title', promo_target.get('col_id', ''))}')..."
    )
    await guardian.page.mouse.click(p_box["cx"], p_box["cy"])
    await asyncio.sleep(1.80)

    # Scroll down to reveal any newly spawned Wave-3 grid below Weekly Summary (`Event Details`)
    await guardian.safe_evaluate(
        "() => window.scrollTo(0, document.body.scrollHeight)"
    )
    await asyncio.sleep(0.85)

    cards_after = await guardian.discover_cards()
    newly_spawned_cards: List[Dict[str, Any]] = []

    for c in cards_after:
        l1_ent = l1_bridge.match_entity_metadata(
            active_tab, c["title"], c.get("sample_headers", [])
        )
        if l1_ent and l1_ent.get("title"):
            c["title"] = l1_ent["title"]
            c["scoped_locator"] = f"{c['tag']}:has-text(\"{c['title']}\")"

        if (
            c["card_uid"] not in already_audited_uids
            and c["title"] not in already_audited_titles
        ):
            newly_spawned_cards.append(c)

    if newly_spawned_cards:
        print(
            f"   ✅ [Wave 3 Promo-Flag Spawn Verified]: Newly Mounted Grid(s) -> {[c['title'] for c in newly_spawned_cards]}"
        )
    else:
        print(
            "   ℹ️ [Wave 3 Promo-Flag Probe]: Promo flag clicked, no new downstream grid mounted."
        )

    return newly_spawned_cards


async def ensure_card_mounted_and_rebound(
    target_title: str,
    active_tab: str,
    guardian: Layer3StateGuardian,
    l1_bridge: Layer1ContextBridge,
) -> Optional[Dict[str, Any]]:
    await guardian.switch_to_workspace_tab(active_tab)
    cards = await guardian.discover_cards()
    for c in cards:
        l1_ent = l1_bridge.match_entity_metadata(
            active_tab, c["title"], c.get("sample_headers", [])
        )
        resolved_title = (
            l1_ent.get("title") if l1_ent else c["title"]
        ) or c["title"]
        if resolved_title.lower() == target_title.lower():
            c["title"] = resolved_title
            c["scoped_locator"] = f"{c['tag']}:has-text(\"{resolved_title}\")"
            scene = await guardian.get_card_scene_graph(c["card_uid"])
            cols = len(scene.get("sample_data_table", {}).get("columns", []))
            top_ctrls = len(scene.get("regions", {}).get("TOP_BAR", []))
            if cols > 0 or top_ctrls > 0:
                return c

    print(
        f"   🔄 [Layer 1 Self-Healer]: Card '{target_title}' was dismounted/empty -> Replaying Layer 1 upstream trigger chain on '{active_tab}'..."
    )
    await wake_downstream_wave1_wave2_cards(guardian, l1_bridge, active_tab)
    cards_after = await guardian.discover_cards()
    for c in cards_after:
        l1_ent = l1_bridge.match_entity_metadata(
            active_tab, c["title"], c.get("sample_headers", [])
        )
        resolved_title = (
            l1_ent.get("title") if l1_ent else c["title"]
        ) or c["title"]
        if resolved_title.lower() == target_title.lower():
            c["title"] = resolved_title
            c["scoped_locator"] = f"{c['tag']}:has-text(\"{resolved_title}\")"
            return c
    return None


async def audit_single_card(
    card: Dict[str, Any],
    active_tab: str,
    is_downstream: bool,
    guardian: Layer3StateGuardian,
    l1_bridge: Layer1ContextBridge,
    planner: SurfacePlannerAgent,
    navigator: ReactiveSubGoalNavigatorAgent,
) -> Dict[str, Any]:
    await guardian.switch_to_workspace_tab(active_tab)
    await guardian.enforce_clean_card_state(keep_unfolded=False)
    card_uid = card["card_uid"]
    await guardian.scroll_card_into_view(card_uid, align_block="center")

    l1_ent = l1_bridge.match_entity_metadata(
        active_tab, card["title"], card.get("sample_headers", [])
    )
    if l1_ent and l1_ent.get("title"):
        card["title"] = l1_ent["title"]
        card["scoped_locator"] = f"{card['tag']}:has-text(\"{card['title']}\")"

    title = card["title"]
    reachability = l1_bridge.build_reachability_chain(
        active_tab, l1_ent, title
    )

    scene = await guardian.get_card_scene_graph(card_uid)
    if (
        is_downstream
        and len(scene.get("sample_data_table", {}).get("columns", [])) == 0
        and len(scene.get("regions", {}).get("TOP_BAR", [])) == 0
    ):
        healed_card = await ensure_card_mounted_and_rebound(
            title, active_tab, guardian, l1_bridge
        )
        if healed_card:
            card = healed_card
            card_uid = healed_card["card_uid"]
            await guardian.scroll_card_into_view(card_uid, align_block="center")
            scene = await guardian.get_card_scene_graph(card_uid)

    tooltips = await guardian.sweep_top_bar_tooltips(card_uid)
    plan = planner.create_plan(
        active_tab,
        card,
        scene,
        tooltips,
        reachability,
        l1_ent,
        was_unfolded=False,
    )

    prefix = (
        "📦 [DOWNSTREAM WAVE] COMPONENT" if is_downstream else "📦 COMPONENT"
    )
    print("\n" + "━" * 112)
    print(
        f"{prefix} [{active_tab}]: '{title}' ({card['tag']}) | Archetype={plan.grid_archetype} (Drillable={plan.is_drillable_dimension_grid}) | "
        f"VisibleRows={plan.total_visible_rows} | Columns={plan.total_columns}"
    )
    print(f"   🧭 Card Scoped Locator: `{plan.card_scoped_locator}`")
    print(
        f"   🔗 Reachability Chain:  {' -> '.join(plan.card_reachability_chain)}"
    )
    if tooltips:
        print(f"   🏷️  TOP_BAR Tooltips:    {list(tooltips.values())}")
    print(
        f"   🧠 [Agent 3A Plan]: Scheduled {len(plan.goals)} Goal(s) across ALL {plan.total_columns} Columns {plan.all_columns}"
    )
    print("━" * 112)

    card_traces = []
    active_uid = card_uid

    for goal in plan.goals:
        trace = await navigator.execute_goal(active_uid, goal, tooltips)
        card_traces.append(trace)

        if trace.get("rebound_card_uid"):
            active_uid = trace["rebound_card_uid"]

        if goal.goal_type == "CARD_EXPANSION_UNFOLD" and trace.get("unfolded"):
            scene_unfolded = await guardian.get_card_scene_graph(active_uid)
            tooltips_unfolded = await guardian.sweep_top_bar_tooltips(
                active_uid
            )
            unfolded_plan = planner.create_plan(
                active_tab,
                card,
                scene_unfolded,
                tooltips_unfolded,
                reachability,
                l1_ent,
                was_unfolded=True,
            )
            print(
                f"   🧠 [Agent 3A Dynamic Re-Plan on Unfolded '{title}']: "
                f"Scheduled {len(unfolded_plan.goals)} Goal(s) across ALL {unfolded_plan.total_columns} Columns {unfolded_plan.all_columns}"
            )
            for sub_goal in unfolded_plan.goals:
                sub_trace = await navigator.execute_goal(
                    active_uid, sub_goal, tooltips_unfolded
                )
                card_traces.append(sub_trace)
                if sub_trace.get("rebound_card_uid"):
                    active_uid = sub_trace["rebound_card_uid"]

    if l1_ent and l1_ent.get("driver_trigger_capabilities"):
        trig_mech = (l1_ent.get("driver_trigger_capabilities") or {}).get(
            "trigger_mechanic", ""
        )
        if trig_mech != "NONE_NOT_A_DRIVER":
            committed = await guardian.ensure_driver_card_selection_committed(
                active_uid
            )
            if committed:
                print(
                    f"   🔒 [Driver State Preserved on '{title}']: {' + '.join(committed)}"
                )

    return {
        "tab": active_tab,
        "card": card,
        "plan": plan.model_dump(),
        "traces": card_traces,
    }


async def audit_single_tab(
    active_tab: str,
    guardian: Layer3StateGuardian,
    l1_bridge: Layer1ContextBridge,
    planner: SurfacePlannerAgent,
    navigator: ReactiveSubGoalNavigatorAgent,
) -> List[Dict[str, Any]]:
    await guardian.switch_to_workspace_tab(active_tab)
    await guardian.wait_for_navigation_stability(settle_seconds=0.8)
    await guardian.safe_evaluate("() => window.scrollTo(0, 0)")
    await asyncio.sleep(0.35)

    initial_cards = await guardian.discover_cards()
    for c in initial_cards:
        l1_ent = l1_bridge.match_entity_metadata(
            active_tab, c["title"], c.get("sample_headers", [])
        )
        if l1_ent and l1_ent.get("title"):
            c["title"] = l1_ent["title"]
            c["scoped_locator"] = f"{c['tag']}:has-text(\"{c['title']}\")"

    print(
        f"\n================================================================================================================\n"
        f"🗂️  WORKSPACE TAB: '{active_tab}' | Discovered {len(initial_cards)} Wave-0 Component Card(s): {[c['title'] for c in initial_cards]}\n"
        f"================================================================================================================"
    )

    tab_report: List[Dict[str, Any]] = []
    audited_titles: Set[str] = set()
    audited_uids: Set[str] = set()

    for card in initial_cards:
        res = await audit_single_card(
            card, active_tab, False, guardian, l1_bridge, planner, navigator
        )
        audited_titles.add(res["card"]["title"])
        audited_uids.add(res["card"]["card_uid"])
        tab_report.append(res)

    # Wake Wave 1 / Wave 2 downstream cards
    await wake_downstream_wave1_wave2_cards(guardian, l1_bridge, active_tab)
    post_wake_cards = await guardian.discover_cards()

    for card in post_wake_cards:
        l1_ent = l1_bridge.match_entity_metadata(
            active_tab, card["title"], card.get("sample_headers", [])
        )
        if l1_ent and l1_ent.get("title"):
            card["title"] = l1_ent["title"]
            c_title = card["title"]
            card["scoped_locator"] = f"{card['tag']}:has-text(\"{c_title}\")"

        if card["title"] in audited_titles or card["card_uid"] in audited_uids:
            continue
        audited_titles.add(card["title"])
        audited_uids.add(card["card_uid"])

        res = await audit_single_card(
            card, active_tab, True, guardian, l1_bridge, planner, navigator
        )
        tab_report.append(res)

    # Wake Wave 3 Promo-Flag downstream cards (with Adaptive Descending Sort Sweep)
    # and audit ONLY the newly spawned grid(s) (`Event Details`)!
    newly_spawned_wave3_cards = await wake_and_discover_wave3_promo_flag_cards(
        guardian, l1_bridge, active_tab, audited_uids, audited_titles
    )

    for w3_card in newly_spawned_wave3_cards:
        audited_titles.add(w3_card["title"])
        audited_uids.add(w3_card["card_uid"])
        res = await audit_single_card(
            w3_card, active_tab, True, guardian, l1_bridge, planner, navigator
        )
        tab_report.append(res)

    return tab_report


def generate_markdown_summary(
    multitab_report: Dict[str, List[Dict[str, Any]]]
) -> str:
    lines = [
        "# SEAL v2 — Layer 3 Multi-Tab & Cross-UI Capability Matrix (`v11.2`)",
        "",
        "| Workspace Tab | Component Card | Tag | Archetype | Drillable | Columns | Goals Executed | Reachability Chain |",
        "| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
    ]
    for tab_name, cards_list in multitab_report.items():
        for item in cards_list:
            c = item.get("card", {})
            p = item.get("plan", {})
            t = item.get("traces", [])
            chain_str = " -> ".join(p.get("card_reachability_chain", []))
            lines.append(
                f"| **{tab_name}** | `{c.get('title', '')}` | `{c.get('tag', '')}` | "
                f"`{p.get('grid_archetype', '')}` | `{p.get('is_drillable_dimension_grid', False)}` | "
                f"{p.get('total_columns', 0)} | {len(t)} | {chain_str} |"
            )
    return "\n".join(lines) + "\n"


async def run_audit_pass(
    mode: str,
    guardian: Layer3StateGuardian,
    l1_bridge: Layer1ContextBridge,
    planner: SurfacePlannerAgent,
    navigator: ReactiveSubGoalNavigatorAgent,
) -> None:
    await guardian.wait_for_navigation_stability(settle_seconds=1.0)
    multitab_report: Dict[str, List[Dict[str, Any]]] = {}

    if mode.lower() == "all":
        dom_tabs = [t["label"] for t in await guardian.discover_workspace_tabs()]
        l1_tabs = l1_bridge.get_discovered_tabs()
        target_tabs = l1_tabs if l1_tabs else dom_tabs
        print(f"\n🌐 [MULTI-TAB AUDIT MODE]: Scheduled Tabs -> {target_tabs}")

        for idx, tab_label in enumerate(target_tabs):
            switched = await guardian.switch_to_workspace_tab(tab_label)
            if not switched:
                print(f"   ⚠️ Could not switch to tab '{tab_label}', skipping...")
                continue
            if idx > 0:
                await guardian.reset_and_collapse_global_filters()
            multitab_report[tab_label] = await audit_single_tab(
                tab_label, guardian, l1_bridge, planner, navigator
            )
    elif mode.strip():
        tab_label = mode.strip()
        switched = await guardian.switch_to_workspace_tab(tab_label)
        if not switched:
            tab_label = await guardian.get_active_workspace_tab() or tab_label
        multitab_report[tab_label] = await audit_single_tab(
            tab_label, guardian, l1_bridge, planner, navigator
        )
    else:
        active_tab = await guardian.get_active_workspace_tab() or "Alerts"
        multitab_report[active_tab] = await audit_single_tab(
            active_tab, guardian, l1_bridge, planner, navigator
        )

    out_dir = (
        Path("harvester_outputs")
        / f"layer3_v11_{datetime.now().strftime('%H%M%S')}"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    json_file = out_dir / "layer3_v11_multitab_audit_report.json"
    md_file = out_dir / "layer3_v11_multitab_summary.md"

    json_file.write_text(json.dumps(multitab_report, indent=2), encoding="utf-8")
    md_file.write_text(generate_markdown_summary(multitab_report), encoding="utf-8")
    print(f"\n✅ Saved v11.2 Multi-Tab JSON Report     -> {json_file}")
    print(f"✅ Saved v11.2 Multi-Tab Markdown Matrix -> {md_file}")


async def main() -> None:
    prompt_loader = Layer3PromptLoader("prompts/layer3_agent_prompts.yaml")
    l1_bridge = Layer1ContextBridge("layer1_topology_and_graphql_dag.json")

    p = await async_playwright().start()
    browser = await p.chromium.launch(headless=False, args=["--start-maximized"])
    context = await browser.new_context(no_viewport=True)
    page = await context.new_page()

    print(f"\n🌐 Navigating to {TARGET_URL}...")
    await page.goto(TARGET_URL, wait_until="domcontentloaded")
    print(
        "   ⏳ Waiting for Demand Analysis workspace shell (or SSO login) to finish loading..."
    )
    await asyncio.sleep(1.0)

    guardian = Layer3StateGuardian(
        page, known_tabs=l1_bridge.get_discovered_tabs()
    )
    planner = SurfacePlannerAgent(prompt_loader)
    navigator = ReactiveSubGoalNavigatorAgent(guardian, prompt_loader)

    while True:
        flush_stdin()
        print(
            "\n👉 [STAGE 1 — CLIENT-AGNOSTIC MULTI-TAB & CROSS-UI SUITE (v11.2 — KEEP-ALIVE MODE)]\n"
            "   • Press [Enter] to audit the current active tab\n"
            "   • Type 'all' + [Enter] to autonomously audit ALL workspace tabs sequentially\n"
            "   • Or type a specific tab name + [Enter]\n"
            "   • Type 'q' + [Enter] when YOU want to close the browser and quit"
        )
        choice = await asyncio.to_thread(input, "   Choice > ")
        cmd = choice.strip()
        if cmd.lower() == "q":
            break
        try:
            prompt_loader.reload()
            await run_audit_pass(cmd, guardian, l1_bridge, planner, navigator)
        except Exception as err:
            print(f"\n❌ [Audit Pass Error — Browser Kept Open for Inspection]: {err}")

    await browser.close()
    await p.stop()


if __name__ == "__main__":
    asyncio.run(main())

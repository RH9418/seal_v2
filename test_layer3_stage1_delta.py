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


async def wait_for_app_and_grids_quiescence(
    guardian: Layer3StateGuardian,
    settle_sec: float = 0.85,
) -> None:
    """
    Waits WITHOUT an arbitrary max_wait_sec cutoff while the application is executing
    complex operations. Polls the live DOM for any visible spinner, progress bar, or
    AG Grid loading overlay until the application has been continuously quiet for 3
    consecutive checks, then waits `settle_sec` for virtual DOM rows/columns to paint.
    """
    await asyncio.sleep(0.45)
    quiet_streak = 0

    while True:
        try:
            is_busy = await guardian.safe_evaluate(
                """() => {
                    if (window.__DARulesEngine && typeof window.__DARulesEngine.isLoaderVisible === 'function') {
                        if (window.__DARulesEngine.isLoaderVisible()) return true;
                    }
                    const loaderSelectors = [
                        '.ag-overlay-loading-center',
                        '.ag-overlay-loading-wrapper:not(.ag-hidden)',
                        'esp-loader',
                        '.loader-container',
                        '.spinner',
                        '.loading-indicator',
                        '.ngx-spinner-overlay',
                        '[class*="loader-overlay"]',
                        '[class*="loading-spinner"]'
                    ];
                    for (const sel of loaderSelectors) {
                        const els = document.querySelectorAll(sel);
                        for (const el of els) {
                            const st = window.getComputedStyle(el);
                            const r = el.getBoundingClientRect();
                            if (
                                st.display !== 'none' &&
                                st.visibility !== 'hidden' &&
                                parseFloat(st.opacity || '1') > 0.05 &&
                                r.width > 4 &&
                                r.height > 4
                            ) {
                                return true;
                            }
                        }
                    }
                    return false;
                }"""
            )
        except Exception:
            is_busy = False

        if not is_busy:
            quiet_streak += 1
            if quiet_streak >= 3:
                break
        else:
            quiet_streak = 0

        await asyncio.sleep(0.40)

    await asyncio.sleep(settle_sec)


async def wait_for_card_grid_populated(
    guardian: Layer3StateGuardian,
    card_uid: str,
) -> Dict[str, Any]:
    """
    Waits for all application loaders to finish (with no max_wait_sec cap), and then
    polls `get_card_scene_graph(card_uid)` until columns and rows are mounted in the DOM
    (or the card is genuinely collapsed or displays an explicit "No Rows To Show" overlay).
    """
    empty_settled_streak = 0

    while True:
        await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.45)
        scene = await guardian.get_card_scene_graph(card_uid)
        cols = scene.get("sample_data_table", {}).get("columns", [])
        rows = scene.get("sample_data_table", {}).get("visible_row_count", 0)
        top_ctrls = scene.get("regions", {}).get("TOP_BAR", [])

        if len(cols) > 0 and rows > 0:
            return scene

        card_dom_state = await guardian.safe_evaluate(
            """(uid) => {
                const card = document.querySelector(`[data-seal-uid="${uid}"]`);
                if (!card) return { exists: false };
                const agRoot = card.querySelector('.ag-root-wrapper');
                const agVisible = Boolean(agRoot && agRoot.getBoundingClientRect().height > 15);
                const noRowsOverlay = card.querySelector('.ag-overlay-no-rows-center');
                const isExplicitEmpty = Boolean(
                    noRowsOverlay &&
                    window.getComputedStyle(noRowsOverlay).display !== 'none' &&
                    noRowsOverlay.getBoundingClientRect().height > 4
                );
                return {
                    exists: true,
                    agVisible: agVisible,
                    isExplicitEmpty: isExplicitEmpty
                };
            }""",
            card_uid,
        ) or {}

        if not card_dom_state.get("exists"):
            return scene

        has_unfold_affordance = any(
            c.get("sub_role") == "CARD_HEADER_ACCORDION_TOGGLE"
            or "show" in (c.get("label") or "").lower()
            or "expand" in (c.get("label") or "").lower()
            for c in top_ctrls
        )
        if not card_dom_state.get("agVisible") and has_unfold_affordance:
            return scene

        if card_dom_state.get("isExplicitEmpty"):
            return scene

        empty_settled_streak += 1
        if empty_settled_streak >= 6:
            return scene

        await asyncio.sleep(0.55)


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
    for c in grid_cards:
        if "total" not in (c.get("title") or "").lower():
            return c
    return grid_cards[0]


async def wake_downstream_wave1_wave2_cards(
    guardian: Layer3StateGuardian,
    l1_bridge: Layer1ContextBridge,
    active_tab: str,
) -> None:
    await guardian.switch_to_workspace_tab(active_tab)
    await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.85)

    cards = await guardian.discover_cards()
    grid_cards = [c for c in cards if c.get("has_grid")]
    master = resolve_primary_driver_grid(grid_cards, l1_bridge, active_tab)
    if not master:
        return

    master_uid = master["card_uid"]
    await guardian.scroll_card_into_view(master_uid, align_block="center")
    await guardian.enforce_clean_card_state(master_uid, keep_unfolded=True)
    await wait_for_card_grid_populated(guardian, master_uid)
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
            await asyncio.sleep(0.65)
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
                await wait_for_app_and_grids_quiescence(
                    guardian, settle_sec=1.0
                )
                arch = await guardian.classify_grid_and_find_anchor(master_uid)

    if arch.get("row_selector_bbox") and not arch.get("row_selector_checked"):
        box = arch["row_selector_bbox"]
        await guardian.page.mouse.click(box["cx"], box["cy"])
        await wait_for_app_and_grids_quiescence(guardian, settle_sec=1.15)
    elif arch.get("anchor_cell_bbox") and not arch.get("row_selector_bbox"):
        box = arch["anchor_cell_bbox"]
        await guardian.page.mouse.click(box["cx"], box["cy"])
        await wait_for_app_and_grids_quiescence(guardian, settle_sec=1.0)

    cards_w1 = await guardian.discover_cards()
    for c in cards_w1:
        l1_ent = l1_bridge.match_entity_metadata(
            active_tab, c["title"], c.get("sample_headers", [])
        )
        c_title = (l1_ent.get("title") if l1_ent else c["title"]) or ""
        if (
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
                await wait_for_app_and_grids_quiescence(
                    guardian, settle_sec=0.85
                )
            await guardian.ensure_driver_card_selection_committed(c["card_uid"])
            await wait_for_app_and_grids_quiescence(guardian, settle_sec=1.0)

    await guardian.safe_evaluate(
        "() => window.__DALayer3Engine.scrollAllWorkspaceContainersToBottom()"
    )
    await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.85)


async def _scan_weekly_summary_for_promo_flag_with_scroll(
    guardian: Layer3StateGuardian,
    w_uid: str,
) -> Optional[Dict[str, Any]]:
    """
    Waits for the Time-Series Grid (`w_uid`) to finish loading, ensures it is unfolded,
    and scans for a Promo Flag across horizontal scroll fractions `0.0`, `0.35`, `0.70`, `1.0`.
    IMPORTANT: When a Promo Flag is found at a given horizontal fraction, leaves the grid
    at that exact horizontal scroll position so the returned `uid` and `bbox` remain
    in the live viewport for clicking!
    """
    await guardian.scroll_card_into_view(w_uid, align_block="center")
    await guardian.enforce_clean_card_state(w_uid, keep_unfolded=True)
    await wait_for_card_grid_populated(guardian, w_uid)

    last_res: Optional[Dict[str, Any]] = None
    for frac in (0.0, 0.35, 0.70, 1.0):
        scroll_res = await guardian.scroll_grid_horizontally(
            w_uid, "RIGHT_FRACTION", frac
        )
        await asyncio.sleep(0.35)
        promo_target = await guardian.find_promo_flag_in_card(w_uid)
        last_res = promo_target
        if promo_target and promo_target.get("found"):
            return promo_target
        if frac == 0.0 and scroll_res.get("maxScrollLeft", 0) < 20:
            break

    await guardian.scroll_grid_horizontally(w_uid, "LEFT_ORIGIN", 0)
    await asyncio.sleep(0.25)
    return last_res


async def _click_promo_flag_and_verify_mount(
    guardian: Layer3StateGuardian,
    promo_target: Dict[str, Any],
) -> None:
    """
    Clicks the discovered Promo Flag using both Playwright locator (`[data-seal-uid]`)
    and mouse coordinates, waits for application quiescence, and scrolls all inner
    workspace containers to the bottom so newly spawned Wave-3 grids (`Event Details`)
    mount and expand into the DOM.
    """
    flag_uid = promo_target.get("uid")
    cell_uid = promo_target.get("cell_uid")
    p_box = promo_target.get("bbox")

    clicked = False
    for cand_uid in (flag_uid, cell_uid):
        if not cand_uid:
            continue
        loc = guardian.page.locator(f'[data-seal-uid="{cand_uid}"]').first
        try:
            if await loc.is_visible(timeout=800):
                await loc.scroll_into_view_if_needed(timeout=1200)
                await loc.click(timeout=2000)
                clicked = True
                break
        except Exception:
            pass

    if not clicked and p_box and p_box.get("cx") and p_box.get("cy"):
        await guardian.page.mouse.click(float(p_box["cx"]), float(p_box["cy"]))

    await wait_for_app_and_grids_quiescence(guardian, settle_sec=1.50)

    # Scroll all inner workspace containers to bottom & expand any newly mounted collapsed card
    await guardian.safe_evaluate(
        "() => window.__DALayer3Engine.scrollAllWorkspaceContainersToBottom()"
    )
    await wait_for_app_and_grids_quiescence(guardian, settle_sec=1.0)
    try:
        await guardian.safe_evaluate(
            """() => {
                if (window.__DARulesEngine && typeof window.__DARulesEngine.expandOnlyTrulyCollapsedWorkspaceCards === 'function') {
                    window.__DARulesEngine.expandOnlyTrulyCollapsedWorkspaceCards();
                }
            }"""
        )
    except Exception:
        pass
    await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.85)


async def wake_and_discover_wave3_promo_flag_cards(
    guardian: Layer3StateGuardian,
    l1_bridge: Layer1ContextBridge,
    active_tab: str,
    already_audited_uids: Set[str],
    already_audited_titles: Set[str],
) -> List[Dict[str, Any]]:
    """
    Executes the deliberate, single-click Master-Grid Sort Promo-Flag Hunter:
      1. Waits for the Time-Series Grid (`Weekly Summary`) to load and scans for a Promo Flag
         across all horizontal scroll positions (`0.0`, `0.35`, `0.70`, `1.0`).
      2. If no Promo flag is on the initially selected master row, iterates through the
         upstream master driver grid's metric columns:
           - Clicks each column header STRICTLY ONCE (never double-clicking!).
           - Waits for full application & AG Grid sort quiescence (`wait_for_app_and_grids_quiescence`).
           - Selects the newly sorted top row (Row 0) and waits for `Weekly Summary` to finish
             reloading before scanning `Weekly Summary` for a Promo flag.
      3. Clicks the discovered Promo flag, scrolls inner workspace containers to the bottom,
         unfolds any newly mounted Wave-3 card (`Event Details`), and returns ONLY the newly
         spawned Wave-3 card(s).
    """
    if not l1_bridge.tab_has_promo_flag_wave(active_tab):
        return []

    await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.80)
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
    promo_target = await _scan_weekly_summary_for_promo_flag_with_scroll(
        guardian, w_uid
    )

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
            await guardian.enforce_clean_card_state(m_uid, keep_unfolded=True)
            await wait_for_card_grid_populated(guardian, m_uid)
            await guardian.scroll_grid_horizontally(m_uid, "LEFT_ORIGIN", 0)
            m_arch = await guardian.classify_grid_and_find_anchor(m_uid)

            metric_headers = [
                h
                for h in m_arch.get("headers", [])
                if not h.get("is_auto_group") and h.get("index", 0) > 0
            ]
            print(
                f"   🔎 [Promo Hunter — Deliberate Single-Click Sort Sweep]: No Promo flag on initial row in '{weekly_card['title']}'. "
                f"Checking up to {len(metric_headers)} metric column(s) in '{master_card['title']}' (1 click per column + full load wait)..."
            )
            visited_row0_labels: Set[str] = set()
            init_lbl = (m_arch.get("anchor_cell_label") or "").strip()
            if init_lbl:
                visited_row0_labels.add(init_lbl)

            for idx_h, h_info in enumerate(metric_headers[:8], start=1):
                col_title = h_info.get("title", "")
                await guardian.scroll_card_into_view(
                    m_uid, align_block="center"
                )
                await guardian.scroll_grid_horizontally(m_uid, "LEFT_ORIGIN", 0)
                await asyncio.sleep(0.35)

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
                    f"      📉 [Sort Probe {idx_h}/{len(metric_headers)}] Clicking column header '{col_title}' ONCE in '{master_card['title']}' and waiting for sort reload..."
                )
                h_box = live_h["bbox"]
                # STRICT SINGLE CLICK ON COLUMN HEADER — NEVER DOUBLE-CLICK!
                await guardian.page.mouse.click(h_box["cx"], h_box["cy"])
                await wait_for_app_and_grids_quiescence(
                    guardian, settle_sec=1.35
                )

                check_arch = await guardian.classify_grid_and_find_anchor(m_uid)
                row0_lbl = (
                    check_arch.get("anchor_cell_label") or "Row_0"
                ).strip()
                is_already_checked = bool(
                    check_arch.get("row_selector_checked")
                )

                if not is_already_checked or row0_lbl not in visited_row0_labels:
                    visited_row0_labels.add(row0_lbl)
                    print(
                        f"         👉 Selecting sorted top Row 0 '{row0_lbl}' and waiting for '{weekly_card['title']}' reload..."
                    )
                    if check_arch.get("row_selector_bbox"):
                        s_box = check_arch["row_selector_bbox"]
                        await guardian.page.mouse.click(
                            s_box["cx"], s_box["cy"]
                        )
                    elif check_arch.get("anchor_cell_bbox"):
                        a_box = check_arch["anchor_cell_bbox"]
                        await guardian.page.mouse.click(
                            a_box["cx"], a_box["cy"]
                        )

                    await wait_for_app_and_grids_quiescence(
                        guardian, settle_sec=1.50
                    )
                    if check_arch.get(
                        "card_apply_bbox"
                    ) and not check_arch.get("card_apply_disabled"):
                        ap_box = check_arch["card_apply_bbox"]
                        await guardian.page.mouse.click(
                            ap_box["cx"], ap_box["cy"]
                        )
                        await wait_for_app_and_grids_quiescence(
                            guardian, settle_sec=1.50
                        )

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
                promo_target = (
                    await _scan_weekly_summary_for_promo_flag_with_scroll(
                        guardian, w_uid
                    )
                )
                if promo_target and promo_target.get("found"):
                    print(
                        f"      🎯 [Promo Flag Discovered!] Single-click sort on '{col_title}' -> Row '{row0_lbl}' "
                        f"revealed Promo flag in '{weekly_card['title']}' (Date='{promo_target.get('col_title', '')}')!"
                    )
                    break

    if not (
        promo_target
        and promo_target.get("found")
        and promo_target.get("bbox")
    ):
        return []

    print(
        f"   🚩 [Wave 3 Promo-Flag Wake-Up]: Clicking verified Promo Flag in '{weekly_card['title']}' "
        f"(Row='{promo_target.get('row_label', 'Promo')}', Date='{promo_target.get('col_title', promo_target.get('col_id', ''))}')..."
    )
    await _click_promo_flag_and_verify_mount(guardian, promo_target)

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
    await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.80)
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
            scene = await wait_for_card_grid_populated(guardian, c["card_uid"])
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
            await wait_for_card_grid_populated(guardian, c["card_uid"])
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

    if card.get("has_grid") or card.get("tag") == "esp-grid-container":
        await guardian.scroll_grid_horizontally(card_uid, "LEFT_ORIGIN", 0)
        scene = await wait_for_card_grid_populated(guardian, card_uid)
    else:
        await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.50)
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
            scene = await wait_for_card_grid_populated(guardian, card_uid)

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

        if goal.goal_type == "CARD_EXPANSION_UNFOLD":
            scene_unfolded = await wait_for_card_grid_populated(
                guardian, active_uid
            )
            cols_unfolded = len(
                scene_unfolded.get("sample_data_table", {}).get("columns", [])
            )
            if trace.get("unfolded") or cols_unfolded > 0:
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
                await wait_for_app_and_grids_quiescence(
                    guardian, settle_sec=0.90
                )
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
    await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.90)
    await guardian.safe_evaluate("() => window.scrollTo(0, 0)")
    await asyncio.sleep(0.45)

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
        "# SEAL v2 — Layer 3 Multi-Tab & Cross-UI Capability Matrix (`v11.5`)",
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
    await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.85)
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
            await guardian.reset_and_collapse_global_filters()
            await wait_for_app_and_grids_quiescence(
                guardian, settle_sec=0.85
            )
            multitab_report[tab_label] = await audit_single_tab(
                tab_label, guardian, l1_bridge, planner, navigator
            )
    elif mode.strip():
        tab_label = mode.strip()
        switched = await guardian.switch_to_workspace_tab(tab_label)
        if not switched:
            tab_label = await guardian.get_active_workspace_tab() or tab_label
        await guardian.reset_and_collapse_global_filters()
        await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.85)
        multitab_report[tab_label] = await audit_single_tab(
            tab_label, guardian, l1_bridge, planner, navigator
        )
    else:
        active_tab = await guardian.get_active_workspace_tab() or "Alerts"
        await guardian.reset_and_collapse_global_filters()
        await wait_for_app_and_grids_quiescence(guardian, settle_sec=0.85)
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
    print(f"\n✅ Saved v11.5 Multi-Tab JSON Report     -> {json_file}")
    print(f"✅ Saved v11.5 Multi-Tab Markdown Matrix -> {md_file}")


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
            "\n👉 [STAGE 1 — CLIENT-AGNOSTIC MULTI-TAB & CROSS-UI SUITE (v11.5 — KEEP-ALIVE MODE)]\n"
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

"""
SEAL v2 — harvester/layer1_topology_and_trigger_dag.py (Increment 3A — Layer 1 v11.2)
================================================================================
Enhancements in v11.2:
  1. STRICT PROMO-ONLY FLAG TARGETING + HORIZONTAL VIEWPORT SCAN:
     - Scans `TIME_SERIES_GRID` for true `Promos` / `LY Promos` row flags (never
       clicking `Planner Flag` or `Forecast Explainability` icons).
     - Scans across horizontal scroll positions (`0.0`, `0.5`, `1.0`, `0.0`) of the
       Time-Series Grid in case promo weeks are scrolled off-screen to the right.
  2. ADAPTIVE PROMO-HUNTING ESCALATION (`_hunt_for_promo_flag_via_master_grid`):
     - If the currently loaded `TIME_SERIES_GRID` has 0 Promo flags:
       * Path A (Multi-Select / Checkbox Master Grid):
         Toggles `Multi Select` ON (if present and OFF), clicks the Header Master
         Select-All Checkbox (or checks all visible rows), clicks `Apply`, waits
         for `Weekly Summary` to reload, and checks for Promo flags. If still 0
         flags appear across all rows, concludes the dataset has no promotions.
       * Path B (Single-Select Radio Master Grid):
         Discovers all sortable metric columns in the master grid. Iterates through
         each metric column one at a time, sorting it in DESCENDING (`desc`) order
         (waiting for the single-column sort reload each time), selects Row 0
         (the highest-volume row for that metric), and checks if the reloaded
         `Weekly Summary` has a Promo flag—stopping immediately once a Promo flag
         is found or after all metric columns have been checked!
================================================================================
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from playwright.async_api import Page

from harvester.graphql_network_oracle import GraphQLNetworkOracle


SHELL_TAGS = (
    "aeap-primary-toolbar",
    "aeap-simple-active-toolbar",
    "esp-simple-side-filter-panel-v1",
)


async def wait_for_network_and_dom_quiescence(
    page: Page,
    oracle: Optional[GraphQLNetworkOracle] = None,
    quiet_window_sec: float = 0.65,
    max_wait_sec: float = 12.0,
) -> None:
    await asyncio.sleep(0.35)
    t0 = time.time()
    consecutive_quiet_checks = 0

    while (time.time() - t0) < max_wait_sec:
        try:
            dom_busy = await page.evaluate("window.__DARulesEngine.isLoaderVisible()")
        except Exception:
            dom_busy = False

        net_busy = False
        if oracle is not None:
            since_last_net = time.time() - oracle.last_network_activity_ts
            if oracle.in_flight_requests > 0 or since_last_net < quiet_window_sec:
                net_busy = True

        if not dom_busy and not net_busy:
            consecutive_quiet_checks += 1
            if consecutive_quiet_checks >= 2:
                break
        else:
            consecutive_quiet_checks = 0

        await asyncio.sleep(0.25)

    await asyncio.sleep(0.25)


async def click_by_uid_with_retry(
    page: Page,
    uid: Optional[str],
    fallback_uids: Optional[List[Optional[str]]] = None,
    bbox: Optional[Dict[str, Any]] = None,
    button: str = "left",
    max_attempts: int = 3,
) -> bool:
    candidates = [u for u in ([uid] + (fallback_uids or [])) if u]

    for attempt in range(1, max_attempts + 1):
        for cand_uid in candidates:
            loc = page.locator(f'[data-da-uid="{cand_uid}"]').first
            try:
                if await loc.is_visible(timeout=500):
                    await loc.scroll_into_view_if_needed(timeout=1000)
                    await loc.click(button=button, timeout=1800, force=(attempt >= 2))
                    return True
            except Exception:
                pass

        if bbox and bbox.get("cx") and bbox.get("cy"):
            try:
                await page.mouse.click(
                    float(bbox["cx"]),
                    float(bbox["cy"]),
                    button=button,
                )
                return True
            except Exception:
                pass

        if button == "left" and candidates:
            try:
                clicked_js = await page.evaluate(
                    f"() => {{ const el = document.querySelector('[data-da-uid={json.dumps(candidates[0])}]'); if (el) {{ el.click(); return true; }} return false; }}"
                )
                if clicked_js:
                    return True
            except Exception:
                pass

        await asyncio.sleep(0.30 * attempt)

    return False


async def ensure_global_filter_collapsed(
    page: Page,
    oracle: Optional[GraphQLNetworkOracle] = None,
) -> Dict[str, Any]:
    state_before = await page.evaluate("window.__DARulesEngine.inspectGlobalFilterSidebarState()") or {}
    was_open = bool(state_before.get("is_open"))
    if not was_open:
        print("   🔒 [Global Filter Guard] Global Filter Sidebar is already COLLAPSED — leaving as is.")
        return {
            "was_open_initially": False,
            "action_taken": "NONE_ALREADY_COLLAPSED",
            "is_collapsed_verified": True,
        }

    print("   📁 [Global Filter Guard] Global Filter Sidebar is OPEN — collapsing it now...")
    for _ in range(3):
        state_cur = await page.evaluate("window.__DARulesEngine.inspectGlobalFilterSidebarState()") or {}
        if not state_cur.get("is_open"):
            break
        toggle_uid = state_cur.get("toggle_icon_uid")
        if toggle_uid:
            await click_by_uid_with_retry(page, toggle_uid, max_attempts=2)
            await wait_for_network_and_dom_quiescence(page, oracle, quiet_window_sec=0.4, max_wait_sec=3.0)

    state_after = await page.evaluate("window.__DARulesEngine.inspectGlobalFilterSidebarState()") or {}
    is_collapsed = not bool(state_after.get("is_open"))
    print(f"   ✅ [Global Filter Guard] Global Filter Sidebar Collapsed Verified = {is_collapsed}")
    return {
        "was_open_initially": True,
        "action_taken": "COLLAPSED_VIA_TOGGLE_ICON",
        "is_collapsed_verified": is_collapsed,
        "toggle_locators": state_before.get("toggle_icon_locators"),
    }


def build_compact_workspace_state_snapshot(
    active_tab: str,
    sections: List[Dict[str, Any]],
) -> Dict[str, Any]:
    entities = []
    for s in sections:
        if s.get("tag") in SHELL_TAGS:
            continue
        gs = s.get("grid_summary") or {}
        entities.append({
            "title": s.get("title"),
            "archetype": s.get("entity_archetype"),
            "visible_row_count": gs.get("visible_row_count"),
            "pagination_total": gs.get("pagination_total"),
            "sample_rows": (gs.get("pinned_left_samples") or [])[:3],
        })
    return {
        "active_tab": active_tab,
        "mounted_entity_titles": [e["title"] for e in entities],
        "entities": entities,
    }


async def _measure_sections_spatial_positions(
    page: Page,
    sections: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    await page.evaluate("window.__DARulesEngine.scrollWorkspaceContainerToFraction(0.0)")
    await asyncio.sleep(0.15)

    sec_uids = [
        s.get("section_uid")
        for s in sections
        if s.get("tag") not in SHELL_TAGS and s.get("section_uid")
    ]
    raw_boxes: Dict[str, Dict[str, int]] = await page.evaluate(
        """(uids) => {
            const out = {};
            for (const uid of uids) {
                const el = document.querySelector(`[data-da-sec-uid="${uid}"]`);
                if (!el) continue;
                const r = el.getBoundingClientRect();
                out[uid] = {
                    x_left: Math.round(r.left),
                    y_top: Math.round(r.top),
                    width: Math.round(r.width),
                    height: Math.round(r.height)
                };
            }
            return out;
        }""",
        sec_uids,
    ) or {}

    ordered_uids = sorted(
        sec_uids,
        key=lambda u: (
            (raw_boxes.get(u) or {}).get("y_top", 99999),
            (raw_boxes.get(u) or {}).get("x_left", 99999),
        ),
    )
    total = max(1, len(ordered_uids))
    spatial_map: Dict[str, Dict[str, Any]] = {}

    for rank_idx, uid in enumerate(ordered_uids, 1):
        b = raw_boxes.get(uid) or {"x_left": 0, "y_top": 0, "width": 0, "height": 0}
        if rank_idx == 1:
            zone = f"Top Root Zone (#1 of {total}, y={b['y_top']}px)"
        elif rank_idx == total and total > 1:
            zone = f"Bottom Downstream Zone (#{rank_idx} of {total}, y={b['y_top']}px)"
        else:
            zone = f"Middle Workspace Zone (#{rank_idx} of {total}, y={b['y_top']}px)"

        spatial_map[uid] = {
            "vertical_rank": rank_idx,
            "total_entities_on_tab": total,
            "x_left": b["x_left"],
            "y_top": b["y_top"],
            "width": b["width"],
            "height": b["height"],
            "viewport_zone": zone,
        }

    return spatial_map


class Layer1TopologyAndTriggerDAGEngine:
    def __init__(self, page: Page, oracle: GraphQLNetworkOracle, shots_dir: Path) -> None:
        self.page = page
        self.oracle = oracle
        self.shots_dir = shots_dir
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        self.oracle.attach()
        self.state_transition_ledger: List[Dict[str, Any]] = []
        self._step_seq: int = 1

    def _record_state_transition(
        self,
        tab_label: str,
        wave: str,
        action_type: str,
        target_entity: str,
        target_label: str,
        locators: Optional[Dict[str, Any]],
        state_before: Dict[str, Any],
        state_after: Dict[str, Any],
        data_graphql_ops_fired: List[str],
        grid_1to1_bindings_updated: Dict[str, Any],
    ) -> Dict[str, Any]:
        before_titles = set(state_before.get("mounted_entity_titles") or [])
        newly_mounted = [t for t in (state_after.get("mounted_entity_titles") or []) if t not in before_titles]

        entry = {
            "transition_id": f"T_{self._step_seq:03d}",
            "tab_label": tab_label,
            "wave": wave,
            "action_type": action_type,
            "target_entity": target_entity,
            "target_label": target_label,
            "verified_locators": locators,
            "state_before": state_before,
            "state_after": state_after,
            "state_delta": {
                "tab_changed": state_before.get("active_tab") != state_after.get("active_tab"),
                "newly_mounted_entities": newly_mounted,
                "data_graphql_operations_fired": data_graphql_ops_fired,
                "grid_1to1_graphql_bindings": {
                    g_name: (b_list[0]["operation_name"] if b_list else None)
                    for g_name, b_list in grid_1to1_bindings_updated.items()
                },
            },
        }
        self._step_seq += 1
        self.state_transition_ledger.append(entry)
        return entry

    async def expand_all_collapsed_cards_and_mount_triggers_with_retry(
        self,
        tab_label: str = "",
        wave_label: str = "CARD_EXPANSION",
    ) -> List[Dict[str, Any]]:
        expanded_records: List[Dict[str, Any]] = []
        expanded_verified_labels: Set[str] = set()

        for scroll_frac in (0.0, 0.45, 0.90, 0.0):
            await self.page.evaluate(
                f"window.__DARulesEngine.scrollWorkspaceContainerToFraction({scroll_frac})"
            )
            await asyncio.sleep(0.25)

            triggers = await self.page.evaluate(
                "window.__DARulesEngine.findCollapsedCardsAndMountTriggers()"
            ) or []
            pending = [t for t in triggers if t.get("label") not in expanded_verified_labels]
            if not pending:
                continue

            for trig in pending:
                lbl = trig.get("label") or "Collapsed Card"
                card_uid = trig.get("card_uid")
                kind = trig.get("kind")
                cursor = self.oracle.start_capture_window(f"expand_{lbl}")

                print(f"      🔓 [Card/Mount Expander] Expanding `{lbl}` ({kind})...")
                is_now_expanded = False

                target_sequence = [
                    ("CHEVRON_ICON", trig.get("chevron_uid"), trig.get("bbox")),
                    ("TITLE_TEXT", trig.get("title_text_uid"), trig.get("title_bbox")),
                    ("TITLE_BAR", trig.get("title_bar_uid"), trig.get("title_bbox")),
                    ("NATIVE_JS_EXPAND", None, None),
                ]

                for strategy_name, cand_uid, cand_bbox in target_sequence:
                    pre_op_len = len(self.oracle.operations)
                    if strategy_name == "NATIVE_JS_EXPAND":
                        await self.page.evaluate(
                            f"window.__DARulesEngine.triggerNativeCardExpand({json.dumps(card_uid)}, {json.dumps(trig.get('chevron_uid'))}, {json.dumps(trig.get('title_text_uid'))}, {json.dumps(trig.get('title_bar_uid'))})"
                        )
                    elif cand_uid:
                        await click_by_uid_with_retry(
                            self.page,
                            cand_uid,
                            bbox=cand_bbox,
                            max_attempts=1,
                        )
                    else:
                        continue

                    await wait_for_network_and_dom_quiescence(
                        self.page, self.oracle, quiet_window_sec=0.55, max_wait_sec=6.0
                    )

                    if kind == "DEDICATED_SHOW_MOUNT_TRIGGER":
                        still_triggers = await self.page.evaluate(
                            "window.__DARulesEngine.findCollapsedCardsAndMountTriggers()"
                        ) or []
                        still_there = any(t.get("label") == lbl for t in still_triggers)
                        if not still_there or len(self.oracle.operations) > pre_op_len:
                            is_now_expanded = True
                            break
                    else:
                        v_state = await self.page.evaluate(
                            f"window.__DARulesEngine.verifyCardExpandedLive({json.dumps(card_uid)})"
                        ) or {}
                        if v_state.get("is_expanded") or len(self.oracle.operations) > pre_op_len:
                            is_now_expanded = True
                            break

                expanded_verified_labels.add(lbl)
                ops = [op.operation_name for op in self.oracle.get_operations_since(cursor) if op.is_grid_data_query]
                print(
                    f"         ↳ `{lbl}` Expanded Verified={is_now_expanded} | "
                    f"Data GraphQL Ops Fired={ops}"
                )
                expanded_records.append({
                    "label": lbl,
                    "kind": kind,
                    "expanded_verified": is_now_expanded,
                    "locators": trig.get("locators"),
                    "data_graphql_ops_fired": ops,
                })

        await self.page.evaluate("window.__DARulesEngine.scrollWorkspaceContainerToFraction(0.0)")
        await asyncio.sleep(0.20)
        return expanded_records

    async def _poll_grid_affordances_until_ready(
        self,
        sec_uid: str,
        sec_title: str,
        scope_sel: str,
        max_wait_sec: float = 6.0,
    ) -> Dict[str, Any]:
        await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.5, max_wait_sec=5.0)
        t0 = time.time()
        last_aff: Dict[str, Any] = {}
        while (time.time() - t0) < max_wait_sec:
            last_aff = await self.page.evaluate(
                f"window.__DARulesEngine.inspectGridDriverTriggerAffordances({json.dumps(sec_uid)}, {json.dumps(sec_title)}, {json.dumps(scope_sel)})"
            ) or {}
            if last_aff.get("found") and last_aff.get("visible_row_count", 0) > 0:
                return last_aff
            await asyncio.sleep(0.40)
        return last_aff

    async def _click_single_row_selector(
        self,
        sec_uid: str,
        sec_title: str,
        scope_sel: str,
        target_row: Dict[str, Any],
        want_selected: Optional[bool] = None,
    ) -> bool:
        target_row_idx = target_row.get("row_index")
        clicked_ok = False

        for attempt in range(1, 4):
            pre_op_count = len(self.oracle.operations)
            if attempt == 1:
                clicked_ok = await click_by_uid_with_retry(
                    self.page,
                    target_row.get("visual_selector_uid") or target_row.get("uid"),
                    fallback_uids=[target_row.get("raw_input_uid")],
                    bbox=target_row.get("bbox"),
                    max_attempts=1,
                )
            elif attempt == 2:
                await self.page.evaluate(
                    f"window.__DARulesEngine.triggerNativeRowInputClick({json.dumps(target_row.get('raw_input_uid'))}, {json.dumps(target_row.get('visual_selector_uid'))}, {json.dumps(target_row.get('row_uid'))})"
                )
                left_pt = target_row.get("cell_left_selector_point")
                if left_pt and left_pt.get("cx") and left_pt.get("cy"):
                    try:
                        await self.page.mouse.click(float(left_pt["cx"]), float(left_pt["cy"]))
                        clicked_ok = True
                    except Exception:
                        pass
            else:
                clicked_ok = await click_by_uid_with_retry(
                    self.page,
                    target_row.get("anchor_cell_uid"),
                    bbox=target_row.get("anchor_bbox"),
                    max_attempts=1,
                )

            await wait_for_network_and_dom_quiescence(
                self.page, self.oracle, quiet_window_sec=0.45, max_wait_sec=6.0
            )

            check_aff = await self.page.evaluate(
                f"window.__DARulesEngine.inspectGridDriverTriggerAffordances({json.dumps(sec_uid)}, {json.dumps(sec_title)}, {json.dumps(scope_sel)})"
            ) or {}
            post_rows = check_aff.get("row_candidates") or []
            matched_row = next((r for r in post_rows if r.get("row_index") == target_row_idx), None)

            if len(self.oracle.operations) > pre_op_count:
                return True
            if matched_row is not None:
                if want_selected is None and matched_row.get("is_selected"):
                    return True
                if want_selected is not None and bool(matched_row.get("is_selected")) == want_selected:
                    return True

        return clicked_ok

    async def _actuate_row_and_optional_apply_with_retry(
        self,
        sec_uid: str,
        sec_title: str,
        scope_sel: str,
        affordances: Dict[str, Any],
        force_new_selection: bool,
    ) -> Dict[str, Any]:
        row_candidates = affordances.get("row_candidates") or []
        has_apply_btn = bool(affordances.get("has_card_apply_button"))
        target_row = row_candidates[0]
        uncheck_recheck_performed = False

        if not has_apply_btn:
            if affordances.get("any_row_currently_selected") and force_new_selection and len(row_candidates) >= 2:
                unselected = next((r for r in row_candidates if not r.get("is_selected")), row_candidates[1])
                target_row = unselected
            clicked_row = await self._click_single_row_selector(
                sec_uid, sec_title, scope_sel, target_row, want_selected=True
            )
            return {
                "clicked_row": clicked_row,
                "uncheck_recheck_cycle": False,
                "target_row": target_row,
                "apply_clicked": False,
                "apply_btn": None,
            }

        unselected_rows = [r for r in row_candidates if not r.get("is_selected")]
        selected_rows = [r for r in row_candidates if r.get("is_selected")]

        if unselected_rows:
            target_row = unselected_rows[0]
            clicked_row = await self._click_single_row_selector(
                sec_uid, sec_title, scope_sel, target_row, want_selected=True
            )
        else:
            target_row = selected_rows[-1] if len(selected_rows) > 1 else row_candidates[0]
            print(
                f"      🔄 [Dirty-State Cycle] Row `{target_row.get('row_label')}` in `{sec_title}` is already "
                f"selected — unchecking and re-checking to enable `Apply`..."
            )
            await self._click_single_row_selector(
                sec_uid, sec_title, scope_sel, target_row, want_selected=False
            )
            await asyncio.sleep(0.25)

            mid_aff = await self.page.evaluate(
                f"window.__DARulesEngine.inspectGridDriverTriggerAffordances({json.dumps(sec_uid)}, {json.dumps(sec_title)}, {json.dumps(scope_sel)})"
            ) or {}
            mid_apply = mid_aff.get("card_apply_button") or {}

            if len(row_candidates) == 1 or mid_apply.get("disabled", True):
                await self._click_single_row_selector(
                    sec_uid, sec_title, scope_sel, target_row, want_selected=True
                )
                await asyncio.sleep(0.25)

            clicked_row = True
            uncheck_recheck_performed = True

        fresh_aff = await self.page.evaluate(
            f"window.__DARulesEngine.inspectGridDriverTriggerAffordances({json.dumps(sec_uid)}, {json.dumps(sec_title)}, {json.dumps(scope_sel)})"
        ) or {}
        apply_btn = fresh_aff.get("card_apply_button")

        if apply_btn and apply_btn.get("disabled") and fresh_aff.get("has_header_master_checkbox"):
            hdr_uid = fresh_aff.get("header_master_checkbox_uid")
            hdr_bbox = fresh_aff.get("header_master_checkbox_bbox")
            if hdr_uid:
                print(f"      🔄 [Header Master Checkbox Cycle] Toggling header select-all in `{sec_title}` to enable `Apply`...")
                await click_by_uid_with_retry(self.page, hdr_uid, bbox=hdr_bbox, max_attempts=1)
                await asyncio.sleep(0.30)
                await click_by_uid_with_retry(self.page, hdr_uid, bbox=hdr_bbox, max_attempts=1)
                await asyncio.sleep(0.30)
                uncheck_recheck_performed = True
                fresh_aff = await self.page.evaluate(
                    f"window.__DARulesEngine.inspectGridDriverTriggerAffordances({json.dumps(sec_uid)}, {json.dumps(sec_title)}, {json.dumps(scope_sel)})"
                ) or {}
                apply_btn = fresh_aff.get("card_apply_button")

        apply_clicked = False
        if apply_btn and apply_btn.get("uid"):
            for attempt in range(2):
                pre_apply_ops = len(self.oracle.operations)
                apply_clicked = await click_by_uid_with_retry(
                    self.page,
                    apply_btn["uid"],
                    bbox=apply_btn.get("bbox"),
                    max_attempts=2,
                )
                await wait_for_network_and_dom_quiescence(
                    self.page, self.oracle, quiet_window_sec=0.75, max_wait_sec=10.0
                )
                if len(self.oracle.operations) > pre_apply_ops:
                    break
                if attempt == 0 and len(row_candidates) >= 2:
                    await self._click_single_row_selector(
                        sec_uid, sec_title, scope_sel, target_row, want_selected=False
                    )
                    await asyncio.sleep(0.25)

        return {
            "clicked_row": clicked_row,
            "uncheck_recheck_cycle": uncheck_recheck_performed,
            "target_row": target_row,
            "apply_clicked": apply_clicked,
            "apply_btn": apply_btn,
        }

    async def execute_grid_driver_trigger(
        self,
        grid_sec: Dict[str, Any],
        wave_name: str,
        force_new_selection: bool = False,
    ) -> Dict[str, Any]:
        sec_uid = grid_sec["section_uid"]
        sec_title = grid_sec["title"]
        scope_sel = grid_sec.get("section_scope_selector") or ""

        await self.page.evaluate(
            f"window.__DARulesEngine.scrollSectionIntoWorkspaceView({json.dumps(sec_uid)}, {json.dumps(sec_title)}, {json.dumps(scope_sel)})"
        )
        await asyncio.sleep(0.35)

        affordances = await self._poll_grid_affordances_until_ready(sec_uid, sec_title, scope_sel)

        if not affordances.get("found"):
            return {
                "executed": False,
                "section_title": sec_title,
                "trigger_mechanic": "GRID_NOT_FOUND_IN_DOM",
                "reason": affordances.get("reason"),
            }

        if affordances.get("is_empty_grid") and affordances.get("visible_row_count", 0) == 0:
            print(f"      ℹ️  Grid `{sec_title}` is currently EMPTY (0 rows displayed) — skipping row trigger.")
            return {
                "executed": False,
                "section_title": sec_title,
                "is_empty_grid": True,
                "visible_row_count": 0,
                "pagination_total": affordances.get("pagination_total"),
                "trigger_mechanic": "EMPTY_GRID_0_ROWS",
                "graphql_ops_fired": [],
                "raw_captured_ops": [],
                "actions_executed_trace": [],
            }

        cursor = self.oracle.start_capture_window(f"{wave_name}_trigger_{sec_title}")
        multi_select_toggled_on = False
        drilled_down_to_find_selector = False
        act_res: Dict[str, Any] = {}
        actions_trace: List[Dict[str, Any]] = []

        if affordances.get("has_explicit_radio_or_checkbox") and affordances.get("row_candidates"):
            act_res = await self._actuate_row_and_optional_apply_with_retry(
                sec_uid, sec_title, scope_sel, affordances, force_new_selection
            )
            t_row = act_res.get("target_row") or {}
            actions_trace.append({
                "step": "UNCHECK_RECHECK_ROW_SELECTOR" if act_res.get("uncheck_recheck_cycle") else "SELECT_GRID_ROW",
                "row_label": t_row.get("row_label"),
                "selector_type": t_row.get("selector_type"),
                "locators": t_row.get("locators"),
            })
            if act_res.get("apply_clicked") and act_res.get("apply_btn"):
                actions_trace.append({
                    "step": "CLICK_CARD_APPLY_BUTTON",
                    "locators": act_res["apply_btn"].get("locators"),
                })

        ops_so_far = [op for op in self.oracle.get_operations_since(cursor) if op.is_grid_data_query]

        if (
            len(ops_so_far) == 0
            and affordances.get("has_multi_select_toggle")
            and not affordances.get("multi_select_is_on")
            and affordances.get("multi_select_toggle_uid")
        ):
            print(f"      🔀 [Stage 2 Escalation] Toggling `Multi Select` ON in `{sec_title}` to reveal row checkboxes & `Apply`...")
            await click_by_uid_with_retry(self.page, affordances["multi_select_toggle_uid"], max_attempts=2)
            actions_trace.append({
                "step": "TOGGLE_MULTI_SELECT_ON",
                "locators": affordances.get("multi_select_toggle_locators"),
            })
            await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.45, max_wait_sec=4.0)
            multi_select_toggled_on = True
            affordances = await self._poll_grid_affordances_until_ready(sec_uid, sec_title, scope_sel, max_wait_sec=3.0)
            if affordances.get("row_candidates"):
                act_res = await self._actuate_row_and_optional_apply_with_retry(
                    sec_uid, sec_title, scope_sel, affordances, force_new_selection=True
                )
                t_row = act_res.get("target_row") or {}
                actions_trace.append({
                    "step": "SELECT_GRID_ROW_AFTER_MULTI_SELECT",
                    "row_label": t_row.get("row_label"),
                    "locators": t_row.get("locators"),
                })
                if act_res.get("apply_clicked") and act_res.get("apply_btn"):
                    actions_trace.append({
                        "step": "CLICK_CARD_APPLY_BUTTON",
                        "locators": act_res["apply_btn"].get("locators"),
                    })

        ops_so_far = [op for op in self.oracle.get_operations_since(cursor) if op.is_grid_data_query]

        if (
            len(ops_so_far) == 0
            and not affordances.get("has_explicit_radio_or_checkbox")
            and affordances.get("row_candidates")
        ):
            row0 = affordances["row_candidates"][0]
            anchor_uid = row0.get("anchor_cell_uid") or row0.get("uid")
            if anchor_uid:
                print(
                    f"      🧭 [Stage 3 Escalation] 0 data GraphQL ops fired at current grain — "
                    f"right-clicking `{row0.get('row_label')}` in `{sec_title}` to check for `Drill-down`..."
                )
                if await click_by_uid_with_retry(
                    self.page,
                    anchor_uid,
                    bbox=row0.get("anchor_bbox"),
                    button="right",
                    max_attempts=2,
                ):
                    await asyncio.sleep(0.45)
                    drill_opt = await self.page.evaluate("window.__DARulesEngine.findDrillDownMenuOption()") or {}
                    if drill_opt.get("found") and drill_opt.get("uid"):
                        print(f"         ↳ Clicking `Drill-down` on `{row0.get('row_label')}`...")
                        await click_by_uid_with_retry(self.page, drill_opt["uid"], bbox=drill_opt.get("bbox"), max_attempts=2)
                        actions_trace.append({
                            "step": "RIGHT_CLICK_AND_DRILL_DOWN",
                            "row_label": row0.get("row_label"),
                            "anchor_locators": row0.get("locators"),
                            "drill_menu_locators": drill_opt.get("locators"),
                        })
                        await wait_for_network_and_dom_quiescence(
                            self.page, self.oracle, quiet_window_sec=0.75, max_wait_sec=10.0
                        )
                        drilled_down_to_find_selector = True
                        post_drill_aff = await self._poll_grid_affordances_until_ready(sec_uid, sec_title, scope_sel, max_wait_sec=4.0)
                        if post_drill_aff.get("row_candidates"):
                            act_res = await self._actuate_row_and_optional_apply_with_retry(
                                sec_uid, sec_title, scope_sel, post_drill_aff, force_new_selection=True
                            )
                            t_row = act_res.get("target_row") or {}
                            actions_trace.append({
                                "step": "SELECT_CHILD_ROW_AFTER_DRILL_DOWN",
                                "row_label": t_row.get("row_label"),
                                "locators": t_row.get("locators"),
                            })
                            affordances = post_drill_aff
                    else:
                        await self.page.keyboard.press("Escape")

        total_ops_fired = [op for op in self.oracle.get_operations_since(cursor) if op.is_grid_data_query]
        target_row = act_res.get("target_row") or ((affordances.get("row_candidates") or [{}])[0])
        apply_clicked = bool(act_res.get("apply_clicked"))
        apply_btn = act_res.get("apply_btn")

        if drilled_down_to_find_selector:
            trigger_mechanic = "DRILL_DOWN_THEN_ROW_SELECT"
        elif multi_select_toggled_on and apply_clicked:
            trigger_mechanic = "MULTI_SELECT_TOGGLE_PLUS_CARD_APPLY"
        elif act_res.get("uncheck_recheck_cycle") and apply_clicked:
            trigger_mechanic = "UNCHECK_RECHECK_PLUS_CARD_APPLY"
        elif apply_clicked:
            trigger_mechanic = "ROW_SELECT_PLUS_CARD_APPLY"
        elif affordances.get("has_explicit_radio_or_checkbox"):
            trigger_mechanic = "AUTO_ON_ROW_SELECT"
        else:
            trigger_mechanic = "ANCHOR_ROW_CLICK"

        return {
            "executed": bool(act_res.get("clicked_row") or drilled_down_to_find_selector),
            "section_title": sec_title,
            "section_uid": sec_uid,
            "is_empty_grid": False,
            "visible_row_count": affordances.get("visible_row_count"),
            "pagination_total": affordances.get("pagination_total"),
            "selector_kind": affordances.get("selector_kind"),
            "has_explicit_radio_or_checkbox": affordances.get("has_explicit_radio_or_checkbox"),
            "multi_select_toggled_on": multi_select_toggled_on,
            "uncheck_recheck_cycle": bool(act_res.get("uncheck_recheck_cycle")),
            "drilled_down_to_find_selector": drilled_down_to_find_selector,
            "has_multi_select_toggle": affordances.get("has_multi_select_toggle"),
            "has_card_apply_button": bool(affordances.get("has_card_apply_button")),
            "has_card_reset_button": bool(affordances.get("has_card_reset_button")),
            "trigger_mechanic": trigger_mechanic,
            "actuated_row_index": target_row.get("row_index"),
            "actuated_row_label": target_row.get("row_label"),
            "actuated_row_locators": target_row.get("locators"),
            "card_apply_clicked": apply_clicked,
            "card_apply_locators": apply_btn.get("locators") if apply_btn else None,
            "actions_executed_trace": actions_trace,
            "graphql_ops_fired": [
                {
                    "capture_id": op.capture_id,
                    "operation_name": op.operation_name,
                    "query_signature_hash": op.query_signature_hash,
                    "datatables": op.query_metadata.get("datatables"),
                    "dimension_levels": op.query_metadata.get("dimension_levels"),
                    "dimension_filters": op.query_metadata.get("dimension_filters"),
                    "page_info_total_rows": list(op.exact_page_info_totals),
                }
                for op in total_ops_fired
            ],
            "raw_captured_ops": total_ops_fired,
        }

    # ==========================================================================
    # ADAPTIVE PROMO-HUNTING ESCALATION (NEW v11.2)
    # ==========================================================================
    async def _scan_time_series_grid_for_promo_flags(
        self,
        ts_sec: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """
        Scans a `TIME_SERIES_GRID` for strict `Promos` / `LY Promos` cell flags,
        including horizontal scroll positions (`0.0`, `0.5`, `1.0`, `0.0`) in case
        promotional weeks sit outside the initial horizontal viewport.
        """
        ts_uid = ts_sec["section_uid"]
        ts_title = ts_sec["title"]
        ts_scope = ts_sec.get("section_scope_selector") or ""

        await self.page.evaluate(
            f"window.__DARulesEngine.scrollSectionIntoWorkspaceView({json.dumps(ts_uid)}, {json.dumps(ts_title)}, {json.dumps(ts_scope)})"
        )
        await asyncio.sleep(0.25)

        flags = await self.page.evaluate(
            f"window.__DARulesEngine.findClickableTimeSeriesCellFlags({json.dumps(ts_uid)}, {json.dumps(ts_title)}, {json.dumps(ts_scope)})"
        ) or []
        interactive = [f for f in flags if f.get("is_likely_interactive_trigger")]
        if interactive:
            return interactive

        # Check horizontal scroll positions in case promo weeks are further right
        for h_frac in (0.5, 1.0):
            scrolled = await self.page.evaluate(
                f"window.__DARulesEngine.scrollGridCenterViewportToFraction({json.dumps(ts_uid)}, {json.dumps(ts_title)}, {json.dumps(ts_scope)}, {h_frac})"
            )
            if not scrolled:
                break
            await asyncio.sleep(0.25)
            flags = await self.page.evaluate(
                f"window.__DARulesEngine.findClickableTimeSeriesCellFlags({json.dumps(ts_uid)}, {json.dumps(ts_title)}, {json.dumps(ts_scope)})"
            ) or []
            interactive = [f for f in flags if f.get("is_likely_interactive_trigger")]
            if interactive:
                return interactive

        await self.page.evaluate(
            f"window.__DARulesEngine.scrollGridCenterViewportToFraction({json.dumps(ts_uid)}, {json.dumps(ts_title)}, {json.dumps(ts_scope)}, 0.0)"
        )
        return []

    async def _sort_master_grid_column_descending(
        self,
        master_uid: str,
        master_title: str,
        master_scope: str,
        col_info: Dict[str, Any],
    ) -> bool:
        """
        Clicks a single metric column header in the master grid until its sort state
        transitions to `desc` (waiting for the single-column sort GraphQL reload after each click).
        """
        col_key = col_info.get("col_id") or col_info.get("header_text") or ""
        for click_num in range(1, 4):
            live_col = await self.page.evaluate(
                f"window.__DARulesEngine.inspectColumnSortState({json.dumps(master_uid)}, {json.dumps(master_title)}, {json.dumps(master_scope)}, {json.dumps(col_key)})"
            ) or {}
            if live_col.get("sort_state") == "desc":
                return True

            target_uid = live_col.get("click_target_uid") or col_info.get("click_target_uid") or col_info.get("header_uid")
            target_bbox = live_col.get("bbox") or col_info.get("bbox")

            await click_by_uid_with_retry(self.page, target_uid, bbox=target_bbox, max_attempts=2)
            await wait_for_network_and_dom_quiescence(
                self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=9.0
            )

            after_col = await self.page.evaluate(
                f"window.__DARulesEngine.inspectColumnSortState({json.dumps(master_uid)}, {json.dumps(master_title)}, {json.dumps(master_scope)}, {json.dumps(col_key)})"
            ) or {}
            if after_col.get("sort_state") == "desc":
                return True

        return False

    async def _hunt_for_promo_flag_via_master_grid(
        self,
        master_grid: Dict[str, Any],
        ts_sec: Dict[str, Any],
        all_captured_ops_for_tab: List[Any],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Adaptive Promo-Hunting Escalation:
          1. If `master_grid` supports `Multi Select` (or already has checkboxes + header select-all):
             - Enables `Multi Select` (if present and OFF).
             - Clicks the Header Master Select-All Checkbox (or checks all visible rows) and clicks `Apply`.
             - Re-scans `ts_sec` (`Weekly Summary`) for Promo flags.
             - If still 0 flags, concludes the dataset has no Promo flags.
          2. If `master_grid` is a Single-Select Radio Grid:
             - Discovers all sortable metric columns in `master_grid`.
             - Iterates through each metric column, sorts it in DESCENDING (`desc`) order
               (waiting for the sort reload), selects Row 0, and checks `ts_sec` for Promo flags.
             - Stops as soon as a Promo flag is found or all metric columns are exhausted.
        """
        m_uid = master_grid["section_uid"]
        m_title = master_grid["title"]
        m_scope = master_grid.get("section_scope_selector") or ""
        ts_title = ts_sec["title"]

        hunt_trace: Dict[str, Any] = {
            "master_grid": m_title,
            "time_series_grid": ts_title,
            "strategy_used": None,
            "attempts": [],
            "promo_flag_found": False,
        }

        await self.page.evaluate(
            f"window.__DARulesEngine.scrollSectionIntoWorkspaceView({json.dumps(m_uid)}, {json.dumps(m_title)}, {json.dumps(m_scope)})"
        )
        await asyncio.sleep(0.30)

        aff = await self._poll_grid_affordances_until_ready(m_uid, m_title, m_scope, max_wait_sec=4.0)
        if not aff.get("found") or aff.get("is_empty_grid"):
            return [], hunt_trace

        is_multi_capable = Boolean_or_flag = bool(
            aff.get("has_multi_select_toggle")
            or aff.get("selector_kind") == "CHECKBOX"
            or aff.get("has_header_master_checkbox")
        )

        # ----------------------------------------------------------------------
        # PATH A: MULTI-SELECT / CHECKBOX GRID -> SELECT ALL + APPLY
        # ----------------------------------------------------------------------
        if is_multi_capable:
            hunt_trace["strategy_used"] = "MULTI_SELECT_ALL_ROWS_AND_APPLY"
            print(
                f"      🔎 [Promo Hunter — Multi-Select Path] No Promo flag on initial row in `{ts_title}`. "
                f"Selecting ALL rows in `{m_title}` and clicking `Apply`..."
            )
            cursor_ms = self.oracle.start_capture_window(f"promo_hunt_multiselect_{m_title}")

            if aff.get("has_multi_select_toggle") and not aff.get("multi_select_is_on") and aff.get("multi_select_toggle_uid"):
                await click_by_uid_with_retry(self.page, aff["multi_select_toggle_uid"], max_attempts=2)
                await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.45, max_wait_sec=4.0)
                aff = await self._poll_grid_affordances_until_ready(m_uid, m_title, m_scope, max_wait_sec=3.0)

            if aff.get("has_header_master_checkbox") and aff.get("header_master_checkbox_uid"):
                if not aff.get("header_master_checkbox_checked"):
                    await click_by_uid_with_retry(
                        self.page,
                        aff["header_master_checkbox_uid"],
                        bbox=aff.get("header_master_checkbox_bbox"),
                        max_attempts=2,
                    )
                    await asyncio.sleep(0.30)
            else:
                for r_cand in (aff.get("row_candidates") or [])[:5]:
                    if not r_cand.get("is_selected"):
                        await self._click_single_row_selector(m_uid, m_title, m_scope, r_cand, want_selected=True)

            fresh_aff = await self.page.evaluate(
                f"window.__DARulesEngine.inspectGridDriverTriggerAffordances({json.dumps(m_uid)}, {json.dumps(m_title)}, {json.dumps(m_scope)})"
            ) or {}
            apply_btn = fresh_aff.get("card_apply_button")
            if apply_btn and apply_btn.get("uid") and not apply_btn.get("disabled"):
                await click_by_uid_with_retry(self.page, apply_btn["uid"], bbox=apply_btn.get("bbox"), max_attempts=2)
                await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.75, max_wait_sec=10.0)

            ms_ops = [op for op in self.oracle.get_operations_since(cursor_ms) if op.is_grid_data_query]
            all_captured_ops_for_tab.extend(ms_ops)

            found_flags = await self._scan_time_series_grid_for_promo_flags(ts_sec)
            hunt_trace["attempts"].append({
                "action": "SELECT_ALL_AND_APPLY",
                "graphql_ops_fired": [op.operation_name for op in ms_ops],
                "promo_flags_found": len(found_flags),
            })
            hunt_trace["promo_flag_found"] = len(found_flags) > 0
            return found_flags, hunt_trace

        # ----------------------------------------------------------------------
        # PATH B: SINGLE-SELECT RADIO GRID -> DESCENDING METRIC COLUMN SORT LOOP
        # ----------------------------------------------------------------------
        hunt_trace["strategy_used"] = "SINGLE_SELECT_DESCENDING_METRIC_COLUMN_SORT_SWEEP"
        sortable_cols = await self.page.evaluate(
            f"window.__DARulesEngine.discoverSortableMetricColumnsInGrid({json.dumps(m_uid)}, {json.dumps(m_title)}, {json.dumps(m_scope)})"
        ) or []

        print(
            f"      🔎 [Promo Hunter — Single-Select Sort Sweep] No Promo flag on initial row in `{ts_title}`. "
            f"Checking up to {len(sortable_cols)} metric column(s) in `{m_title}` via Descending sort + Row 0 selection..."
        )

        visited_top_row_labels: Set[str] = set()
        init_selected = aff.get("currently_selected_row_labels") or []
        for lbl in init_selected:
            visited_top_row_labels.add(lbl)

        for c_idx, col_info in enumerate(sortable_cols, 1):
            col_hdr = col_info.get("header_text") or col_info.get("col_id") or f"Col_{c_idx}"
            await self.page.evaluate(
                f"window.__DARulesEngine.scrollSectionIntoWorkspaceView({json.dumps(m_uid)}, {json.dumps(m_title)}, {json.dumps(m_scope)})"
            )
            await asyncio.sleep(0.20)

            cursor_sort = self.oracle.start_capture_window(f"promo_hunt_sort_{col_hdr}")
            print(f"         📉 [Sort Probe {c_idx}/{len(sortable_cols)}] Sorting `{m_title}` by `{col_hdr}` DESC...")
            sorted_desc = await self._sort_master_grid_column_descending(m_uid, m_title, m_scope, col_info)

            post_sort_aff = await self._poll_grid_affordances_until_ready(m_uid, m_title, m_scope, max_wait_sec=4.0)
            row_cands = post_sort_aff.get("row_candidates") or []
            if not row_cands:
                continue

            top_row = row_cands[0]
            top_row_lbl = top_row.get("row_label") or ""

            # Click Row 0 if it is not currently selected OR if sorting changed the top row
            if not top_row.get("is_selected") or top_row_lbl not in visited_top_row_labels:
                visited_top_row_labels.add(top_row_lbl)
                print(f"            👉 Selecting top-ranked Row 0 `{top_row_lbl}` (sorted by `{col_hdr}` DESC)...")
                await self._click_single_row_selector(m_uid, m_title, m_scope, top_row, want_selected=True)
                await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.75, max_wait_sec=9.0)

            sort_ops = [op for op in self.oracle.get_operations_since(cursor_sort) if op.is_grid_data_query]
            all_captured_ops_for_tab.extend(sort_ops)

            found_flags = await self._scan_time_series_grid_for_promo_flags(ts_sec)
            hunt_trace["attempts"].append({
                "column_sorted_desc": col_hdr,
                "sorted_desc_verified": sorted_desc,
                "top_row_selected": top_row_lbl,
                "graphql_ops_fired": [op.operation_name for op in sort_ops],
                "promo_flags_found": len(found_flags),
            })

            if found_flags:
                print(
                    f"         🎯 [Promo Flag Discovered!] Sorting `{col_hdr}` DESC -> Row `{top_row_lbl}` "
                    f"revealed {len(found_flags)} Promo flag(s) in `{ts_title}`!"
                )
                hunt_trace["promo_flag_found"] = True
                return found_flags, hunt_trace

        print(
            f"      ℹ️  [Promo Hunter Complete] Checked all {len(sortable_cols)} metric column(s) in `{m_title}` — "
            f"0 Promo flags present in `{ts_title}`."
        )
        return [], hunt_trace

    @staticmethod
    def _is_candidate_driver_grid(sec: Dict[str, Any]) -> bool:
        if sec.get("entity_archetype") != "MAIN_STANDARD_GRID":
            return False
        title_low = (sec.get("title") or "").lower()
        if "total" in title_low and ((sec.get("grid_summary") or {}).get("visible_row_count") or 0) <= 1:
            return False
        return True

    async def audit_single_tab_layer1(self, tab_label: str, tab_load_cursor: int = 0) -> Dict[str, Any]:
        t0 = time.time()
        print("\n" + "━" * 94)
        print(f"🧭 [LAYER 1 TAB AUDIT] Tab: `{tab_label}`")
        print("━" * 94)

        gf_guard = await ensure_global_filter_collapsed(self.page, self.oracle)
        await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.70, max_wait_sec=10.0)

        w0_expanded = await self.expand_all_collapsed_cards_and_mount_triggers_with_retry(tab_label, "WAVE_0_EXPAND")

        current_sections = await self.page.evaluate(
            "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
        ) or []
        baseline_titles = [
            s["title"] for s in current_sections
            if s["tag"] not in SHELL_TAGS
        ]
        wave0_pre_trigger_title_set: Set[str] = set(baseline_titles)
        entity_mount_wave: Dict[str, str] = {t: "WAVE_0_PRE_TRIGGER_ROOT" for t in baseline_titles}

        tab_load_ops = [op for op in self.oracle.get_operations_since(tab_load_cursor) if op.is_grid_data_query]
        print(
            f"   📡 [Wave 0 — Pre-Trigger Baseline] Discovered {len(baseline_titles)} pre-trigger entity section(s): "
            f"{baseline_titles} | Grid-Data GraphQL Ops: {[op.operation_name for op in tab_load_ops]}"
        )

        dag_edges: List[Dict[str, Any]] = []
        driver_triggers_catalog: Dict[str, Any] = {}
        all_captured_ops_for_tab = list(tab_load_ops)

        probed_driver_titles: Set[str] = set()
        first_master_driver_sec: Optional[Dict[str, Any]] = None
        wave_idx = 1

        while wave_idx <= 6:
            unprobed_drivers = [
                s for s in current_sections
                if self._is_candidate_driver_grid(s) and s["title"] not in probed_driver_titles
            ]
            if not unprobed_drivers:
                break

            driver_grid = unprobed_drivers[0]
            driver_title = driver_grid["title"]
            probed_driver_titles.add(driver_title)
            if first_master_driver_sec is None:
                first_master_driver_sec = driver_grid

            is_root_driver = driver_title in wave0_pre_trigger_title_set and wave_idx == 1
            wave_tag = f"WAVE_{wave_idx}_{'MASTER' if is_root_driver else 'DOWNSTREAM'}_GRID_TRIGGER"
            print(f"   ⚡ [{wave_tag}] Probing driver grid `{driver_title}`...")

            pre_wave_titles = {s["title"] for s in current_sections if s["tag"] not in SHELL_TAGS}
            state_before_wave = build_compact_workspace_state_snapshot(tab_label, current_sections)

            downstream_already_mounted = any(
                s.get("entity_archetype") in ("TIME_SERIES_GRID", "TIME_SERIES_CHART")
                or (s["title"] != driver_title and s.get("entity_archetype") == "MAIN_STANDARD_GRID")
                for s in current_sections
            )

            trig_res = await self.execute_grid_driver_trigger(
                driver_grid,
                wave_name=f"wave{wave_idx}_{driver_title}",
                force_new_selection=downstream_already_mounted,
            )
            driver_triggers_catalog[driver_title] = {
                k: v for k, v in trig_res.items() if k != "raw_captured_ops"
            }

            cursor_expand = self.oracle.start_capture_window(f"wave{wave_idx}_auto_expand_cards")
            await self.expand_all_collapsed_cards_and_mount_triggers_with_retry(tab_label, f"WAVE_{wave_idx}_EXPAND")
            post_wave_sections = await self.page.evaluate(
                "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
            ) or []

            await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=8.0)
            expand_ops = [op for op in self.oracle.get_operations_since(cursor_expand) if op.is_grid_data_query]

            wave_all_ops = (trig_res.get("raw_captured_ops") or []) + expand_ops
            wave_fired_op_names: Set[str] = {op.operation_name for op in wave_all_ops}
            all_captured_ops_for_tab.extend(wave_all_ops)

            cumulative_bindings = self.oracle.bind_operations_to_sections(all_captured_ops_for_tab, post_wave_sections)
            wave_step_bindings = {
                g_title: b_list
                for g_title, b_list in cumulative_bindings.items()
                if b_list and b_list[0]["operation_name"] in wave_fired_op_names
            }
            state_after_wave = build_compact_workspace_state_snapshot(tab_label, post_wave_sections)

            self._record_state_transition(
                tab_label=tab_label,
                wave=wave_tag,
                action_type=trig_res.get("trigger_mechanic") or "GRID_TRIGGER",
                target_entity=driver_title,
                target_label=trig_res.get("actuated_row_label") or "",
                locators=trig_res.get("actuated_row_locators"),
                state_before=state_before_wave,
                state_after=state_after_wave,
                data_graphql_ops_fired=[op.operation_name for op in wave_all_ops],
                grid_1to1_bindings_updated=wave_step_bindings,
            )

            newly_mounted_in_wave = [
                s["title"] for s in post_wave_sections
                if s["title"] not in pre_wave_titles
                and s["tag"] not in SHELL_TAGS
            ]
            for nm_title in newly_mounted_in_wave:
                entity_mount_wave[nm_title] = (
                    "WAVE_1_POST_MASTER_TRIGGER"
                    if is_root_driver
                    else f"WAVE_{wave_idx}_POST_{driver_title.upper()}_TRIGGER"
                )

            ts_grid_op_fired_in_wave: Optional[str] = None
            for sec in post_wave_sections:
                if sec.get("entity_archetype") == "TIME_SERIES_GRID":
                    b_ops = wave_step_bindings.get(sec["title"]) or []
                    if b_ops:
                        ts_grid_op_fired_in_wave = b_ops[0]["operation_name"]
                        break

            updated_downstream_list: List[str] = []
            for sec in post_wave_sections:
                s_title = sec["title"]
                if s_title == driver_title or sec["tag"] in SHELL_TAGS:
                    continue
                arch = sec.get("entity_archetype")
                was_newly_mounted = s_title in newly_mounted_in_wave
                bound_wave_ops = wave_step_bindings.get(s_title) or []
                op_1to1 = bound_wave_ops[0]["operation_name"] if bound_wave_ops else None

                if was_newly_mounted:
                    shared_op = op_1to1 or (ts_grid_op_fired_in_wave if arch == "TIME_SERIES_CHART" else None)
                    updated_downstream_list.append(s_title)
                    dag_edges.append({
                        "upstream_driver_grid": driver_title,
                        "downstream_target_entity": s_title,
                        "downstream_archetype": arch,
                        "trigger_mechanic": trig_res.get("trigger_mechanic"),
                        "actuated_row_label": trig_res.get("actuated_row_label"),
                        "causal_relationship": "MOUNTED_AND_POPULATED" if shared_op else "MOUNTED_POST_TRIGGER",
                        "graphql_operation_1to1": shared_op,
                        "graphql_operations_triggered": [shared_op] if shared_op else [],
                    })
                elif bound_wave_ops:
                    already_parent_of_driver = any(
                        e["upstream_driver_grid"] == s_title and e["downstream_target_entity"] == driver_title
                        for e in dag_edges
                    )
                    if not already_parent_of_driver:
                        updated_downstream_list.append(s_title)
                        dag_edges.append({
                            "upstream_driver_grid": driver_title,
                            "downstream_target_entity": s_title,
                            "downstream_archetype": arch,
                            "trigger_mechanic": trig_res.get("trigger_mechanic"),
                            "actuated_row_label": trig_res.get("actuated_row_label"),
                            "causal_relationship": (
                                "REQUERIED_ON_DRIVER_SELECTION"
                                if is_root_driver
                                else "SECONDARY_DRIVER_REQUERY"
                            ),
                            "graphql_operation_1to1": op_1to1,
                            "graphql_operations_triggered": [op_1to1] if op_1to1 else [],
                        })
                elif arch == "TIME_SERIES_CHART" and ts_grid_op_fired_in_wave and trig_res.get("executed"):
                    updated_downstream_list.append(s_title)
                    dag_edges.append({
                        "upstream_driver_grid": driver_title,
                        "downstream_target_entity": s_title,
                        "downstream_archetype": arch,
                        "trigger_mechanic": trig_res.get("trigger_mechanic"),
                        "actuated_row_label": trig_res.get("actuated_row_label"),
                        "causal_relationship": "REQUERIED_VIA_SHARED_TIMESERIES_QUERY",
                        "graphql_operation_1to1": ts_grid_op_fired_in_wave,
                        "graphql_operations_triggered": [ts_grid_op_fired_in_wave],
                    })

            print(
                f"      ✅ Driver Grid `{driver_title}` ({trig_res.get('trigger_mechanic')} on "
                f"`{trig_res.get('actuated_row_label')}`) -> "
                f"Fired {len(wave_all_ops)} Data GraphQL op(s): {[op.operation_name for op in wave_all_ops]} | "
                f"Newly Mounted: {newly_mounted_in_wave} | Downstream Updated: {updated_downstream_list}"
            )

            current_sections = post_wave_sections
            wave_idx += 1

        # ======================================================================
        # FINAL WAVE: STRICT TIME-SERIES PROMO FLAG PROBE + PROMO HUNTER
        # ======================================================================
        ts_grids = [
            s for s in current_sections
            if s.get("entity_archetype") == "TIME_SERIES_GRID"
        ]
        wave3_sections = current_sections
        cell_flag_triggers: List[Dict[str, Any]] = []

        for ts_sec in ts_grids:
            ts_title = ts_sec["title"]
            interactive_flags = await self._scan_time_series_grid_for_promo_flags(ts_sec)
            promo_hunt_trace: Optional[Dict[str, Any]] = None

            # If 0 Promo flags on initial row, run Adaptive Promo Hunter on the upstream master grid!
            if not interactive_flags and first_master_driver_sec is not None:
                interactive_flags, promo_hunt_trace = await self._hunt_for_promo_flag_via_master_grid(
                    master_grid=first_master_driver_sec,
                    ts_sec=ts_sec,
                    all_captured_ops_for_tab=all_captured_ops_for_tab,
                )

            if not interactive_flags:
                cell_flag_triggers.append({
                    "time_series_grid": ts_title,
                    "flag_probed": None,
                    "clicked": False,
                    "polymorphic_behavior_observed": "NO_PROMO_FLAGS_IN_DATASET_SLICE",
                    "promo_hunt_trace": promo_hunt_trace,
                    "newly_mounted_sections": [],
                    "graphql_ops_fired": [],
                })
                continue

            first_flag = interactive_flags[0]
            print(
                f"   🚩 [Wave Promo Flag Probe] Clicking strictly verified Promo flag in `{ts_title}` "
                f"(Row=`{first_flag.get('metric_row_label')}`, Date=`{first_flag.get('date_column_header')}`)..."
            )
            state_before_w3 = build_compact_workspace_state_snapshot(tab_label, wave3_sections)
            pre_w3_titles = {s["title"] for s in wave3_sections if s["tag"] not in SHELL_TAGS}
            cursor_w3 = self.oracle.start_capture_window(f"wave3_flag_{ts_title}")

            clicked_flag = await click_by_uid_with_retry(
                self.page,
                first_flag.get("uid"),
                fallback_uids=[first_flag.get("cell_uid")],
                bbox=first_flag.get("bbox"),
                max_attempts=2,
            )
            await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=8.0)
            await self.expand_all_collapsed_cards_and_mount_triggers_with_retry(tab_label, "WAVE_3_EXPAND")
            w3_ops = [op for op in self.oracle.get_operations_since(cursor_w3) if op.is_grid_data_query]
            w3_fired_op_names: Set[str] = {op.operation_name for op in w3_ops}
            all_captured_ops_for_tab.extend(w3_ops)

            wave3_sections = await self.page.evaluate(
                "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
            ) or []
            cumulative_w3_bindings = self.oracle.bind_operations_to_sections(all_captured_ops_for_tab, wave3_sections)
            w3_step_bindings = {
                g_title: b_list
                for g_title, b_list in cumulative_w3_bindings.items()
                if b_list and b_list[0]["operation_name"] in w3_fired_op_names
            }
            state_after_w3 = build_compact_workspace_state_snapshot(tab_label, wave3_sections)

            self._record_state_transition(
                tab_label=tab_label,
                wave="WAVE_PROMO_FLAG_TRIGGER",
                action_type="CLICK_PROMO_FLAG",
                target_entity=ts_title,
                target_label=f"{first_flag.get('metric_row_label')} @ {first_flag.get('date_column_header')}",
                locators=first_flag.get("locators"),
                state_before=state_before_w3,
                state_after=state_after_w3,
                data_graphql_ops_fired=[op.operation_name for op in w3_ops],
                grid_1to1_bindings_updated=w3_step_bindings,
            )

            new_w3_sections = [
                s for s in wave3_sections
                if s["title"] not in pre_w3_titles and s["tag"] not in SHELL_TAGS
            ]
            for ns in new_w3_sections:
                entity_mount_wave[ns["title"]] = "WAVE_3_POST_PROMO_FLAG_TRIGGER"

            modal_closed = await self.page.evaluate("window.__DARulesEngine.closeOpenModalOrDropdown()")

            flag_outcome = "STATIC_DECORATIVE_ICON"
            if new_w3_sections:
                flag_outcome = "MOUNTED_DOWNSTREAM_GRID"
                for ns in new_w3_sections:
                    ns_bound = w3_step_bindings.get(ns["title"]) or []
                    op_1to1 = ns_bound[0]["operation_name"] if ns_bound else (w3_ops[0].operation_name if w3_ops else None)
                    dag_edges.append({
                        "upstream_driver_grid": ts_title,
                        "downstream_target_entity": ns["title"],
                        "downstream_archetype": ns.get("entity_archetype"),
                        "trigger_mechanic": f"PROMO_FLAG_CLICK ({first_flag.get('metric_row_label')} @ {first_flag.get('date_column_header')})",
                        "causal_relationship": "SUB_DOWNSTREAM_MOUNT_ON_PROMO_FLAG",
                        "graphql_operation_1to1": op_1to1,
                        "graphql_operations_triggered": [op_1to1] if op_1to1 else [],
                    })
            elif modal_closed:
                flag_outcome = "OPENED_MODAL_POPUP"
            elif w3_ops:
                flag_outcome = "REQUERIED_DOWNSTREAM_SECTION"

            cell_flag_triggers.append({
                "time_series_grid": ts_title,
                "flag_probed": first_flag,
                "clicked": clicked_flag,
                "polymorphic_behavior_observed": flag_outcome,
                "promo_hunt_trace": promo_hunt_trace,
                "newly_mounted_sections": [ns["title"] for ns in new_w3_sections],
                "graphql_ops_fired": [op.operation_name for op in w3_ops],
            })
            print(
                f"      ✅ Promo Flag Outcome: `{flag_outcome}` | "
                f"Newly Mounted: {[ns['title'] for ns in new_w3_sections]} | "
                f"Data GraphQL Ops: {[op.operation_name for op in w3_ops]}"
            )

        final_sections = wave3_sections
        all_bindings = self.oracle.bind_operations_to_sections(all_captured_ops_for_tab, final_sections)
        spatial_positions = await _measure_sections_spatial_positions(self.page, final_sections)

        await self.page.evaluate(f"window.__DARulesEngine.renderMacroSectionsOverlay({json.dumps(final_sections)})")
        await asyncio.sleep(0.25)
        safe_tab = re.sub(r"[^a-zA-Z0-9]+", "_", tab_label)[:28]
        shot_path = self.shots_dir / f"layer1_tab_{safe_tab}_full_topology.jpg"
        await self.page.screenshot(path=str(shot_path), type="jpeg", quality=86)

        multi_driver_map: Dict[str, List[str]] = {}
        for edge in dag_edges:
            child = edge["downstream_target_entity"]
            parent = edge["upstream_driver_grid"]
            multi_driver_map.setdefault(child, [])
            if parent not in multi_driver_map[child]:
                multi_driver_map[child].append(parent)

        workspace_entities = []
        grid_1to1_summary: Dict[str, Any] = {}

        for s in final_sections:
            if s["tag"] in SHELL_TAGS:
                continue
            s_title = s["title"]
            s_uid = s.get("section_uid")
            arch = s.get("entity_archetype")
            is_grid = arch in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID")
            bound_list = all_bindings.get(s_title) if is_grid else None
            winning_binding = bound_list[0] if bound_list else None

            if is_grid:
                grid_1to1_summary[s_title] = winning_binding

            workspace_entities.append({
                "section_id": s["section_id"],
                "title": s_title,
                "tag": s["tag"],
                "section_scope_selector": s.get("section_scope_selector"),
                "entity_archetype": arch,
                "spatial_position": spatial_positions.get(s_uid, {}),
                "mounted_in_wave": entity_mount_wave.get(s_title, "WAVE_0_PRE_TRIGGER_ROOT"),
                "available_pre_trigger": s_title in wave0_pre_trigger_title_set,
                "initial_expansion_state": s.get("initial_expansion_state"),
                "was_auto_expanded": s.get("was_auto_expanded"),
                "field_labels": s.get("field_labels"),
                "grid_summary": s.get("grid_summary"),
                "upstream_driver_grids": multi_driver_map.get(s_title, []),
                "driver_trigger_capabilities": driver_triggers_catalog.get(s_title),
                "bound_graphql_operation_1to1": winning_binding,
                "bound_graphql_operations": [winning_binding] if winning_binding else [],
            })

        workspace_entities.sort(
            key=lambda e: (e.get("spatial_position") or {}).get("vertical_rank", 999)
        )

        return {
            "tab_label": tab_label,
            "elapsed_sec": round(time.time() - t0, 1),
            "global_filter_collapse_guard": gf_guard,
            "cards_expanded_in_wave0": w0_expanded,
            "pre_trigger_root_entities": baseline_titles,
            "total_workspace_entities_mounted": len(workspace_entities),
            "grid_1to1_graphql_mapping": grid_1to1_summary,
            "workspace_entities": workspace_entities,
            "grid_to_grid_causal_dag_edges": dag_edges,
            "multi_parent_driver_map": multi_driver_map,
            "time_series_cell_flag_probes": cell_flag_triggers,
            "annotated_topology_screenshot": f"shots/{shot_path.name}",
        }

    async def _navigate_to_workspace_tab_with_retry(self, target_label: str) -> int:
        cursor = self.oracle.start_capture_window(f"tab_switch_{target_label}")

        for _ in range(3):
            live_tabs = await self.page.evaluate("window.__DARulesEngine.discoverWorkspaceTabsPrecise()") or []
            t_info = next((t for t in live_tabs if t["label"].lower() == target_label.lower()), None)
            if not t_info:
                break

            await click_by_uid_with_retry(
                self.page,
                t_info.get("dom_uid"),
                fallback_uids=[t_info.get("wrapper_uid")],
                bbox=t_info.get("bbox"),
                max_attempts=2,
            )
            await wait_for_network_and_dom_quiescence(
                self.page, self.oracle, quiet_window_sec=0.80, max_wait_sec=12.0
            )

            new_active = await self.page.evaluate("window.__DARulesEngine.getActiveWorkspaceTabNamePrecise()") or ""
            if new_active.lower() == target_label.lower() or len(self.oracle.get_operations_since(cursor)) > 0:
                break

        return cursor

    async def run_layer1_across_application(
        self,
        current_tab_only: bool = False,
        topology_agent: Optional[Any] = None,
    ) -> Dict[str, Any]:
        t_start = time.time()
        await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=10.0)
        await ensure_global_filter_collapsed(self.page, self.oracle)

        tabs = await self.page.evaluate("window.__DARulesEngine.discoverWorkspaceTabsPrecise()") or []
        active_tab_name = await self.page.evaluate("window.__DARulesEngine.getActiveWorkspaceTabNamePrecise()")

        print("\n" + "═" * 94)
        print("🏛️  STARTING INCREMENT 3A (LAYER 1 v11.2): MULTI-DRIVER FRONTIER, PROMO HUNTER & AGENT")
        print("═" * 94)
        print(f"🗂️  Discovered {len(tabs)} Workspace Tab(s): {[t['label'] for t in tabs]} (Current Active: `{active_tab_name}`)")

        tab_reports: Dict[str, Any] = {}

        if current_tab_only or not tabs:
            rep = await self.audit_single_tab_layer1(active_tab_name, tab_load_cursor=0)
            tab_reports[active_tab_name] = rep
        else:
            active_tab_obj = next((t for t in tabs if t["label"].lower() == active_tab_name.lower()), None)
            other_tabs = [t for t in tabs if t["label"].lower() != active_tab_name.lower()]
            ordered_tabs = ([active_tab_obj] if active_tab_obj else []) + other_tabs

            for idx, t_info in enumerate(ordered_tabs):
                if not t_info:
                    continue
                t_label = t_info["label"]
                if t_info.get("is_export_action"):
                    print(f"\n⏭️  Skipping direct-export action tab `{t_label}` during Layer 1 topology sweep.")
                    continue

                if idx == 0:
                    rep = await self.audit_single_tab_layer1(t_label, tab_load_cursor=0)
                    tab_reports[t_label] = rep
                else:
                    print(f"\n🚀 Navigating to Workspace Tab `{t_label}`...")
                    tab_cursor = await self._navigate_to_workspace_tab_with_retry(t_label)
                    rep = await self.audit_single_tab_layer1(t_label, tab_load_cursor=tab_cursor)
                    tab_reports[t_label] = rep

        full_report: Dict[str, Any] = {
            "layer": "LAYER_1_APPLICATION_TOPOLOGY_TRIGGER_DAG_AND_1TO1_GRAPHQL_LINEAGE",
            "version": "11.2.0-strict-promo-hunter-and-detailed-agent",
            "elapsed_sec": round(time.time() - t_start, 1),
            "discovered_workspace_tabs": [t["label"] for t in tabs],
            "initial_active_tab_detected": active_tab_name,
            "tabs_audited": tab_reports,
            "application_state_transition_ledger": self.state_transition_ledger,
        }

        if topology_agent is not None:
            await topology_agent.analyze_workbook_topology(
                layer1_report=full_report,
                shots_dir=self.shots_dir,
            )

        return full_report



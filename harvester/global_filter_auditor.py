# """
# SEAL v2 — harvester/layer2_complex_filter_scope_auditor.py (Increment 3B — Layer 2 v2.3)
# ========================================================================================
# Major Upgrades in v2.3:
#   1. STRICT DIRECT-SCOPE ATTRIBUTION (NO FALSE `Weekly Summary` DIFF ON `Alert Filter`):
#      - Never clicks a master grid row in the middle of a Complex Filter probe!
#      - `direct_scope_grids` are strictly the grids whose bound 1:1 GraphQL operation
#        fired when the Complex Filter committed.
#      - `indirect_cascaded_scope_grids` are inferred cleanly from the Layer 1 Causal DAG
#        (`grid_to_grid_causal_dag_edges`) without mutating downstream grids during the probe.
#      - Agent 2A (Planner) only receives baseline snapshots of the card's target scope grids.
#   2. BLANK-GRID / 0-ROW DATA VALIDITY CHECK & AUTOMATIC DISCARD + RETRY:
#      - Checks `Layer2GridDiffEngine.evaluate_probe_data_validity(grid_deltas)` after every probe.
#      - If a filter combination yields 0 rows / blank grid, marks the probe as
#        `EMPTY_NO_DATA_DISCARDED`, skips Agent 2B rule synthesis on the blank grid, and
#        automatically tries the next available option in that slicer so valid data is captured.
#   3. EXPORT WORKBENCH (`Download` Button, File + GraphQL Capture & Failure Resilience):
#      - Detects Export cards (`download_button` present and 0 on-screen grids).
#      - Executes the `Download` trigger inside `page.expect_download()`, intercepts any
#        Export GraphQL operations and `<esp-toast>` error/governance notifications (`LAW_10`),
#        parses the downloaded `.csv`/`.xlsx` file on disk, and synthesizes a virtual grid
#        delta so Agent 2B/2C can analyze actual exported rows and failure conditions.
# ========================================================================================
# """

# from __future__ import annotations

# import asyncio
# import json
# import re
# import time
# from pathlib import Path
# from typing import Any, Dict, List, Optional, Set, Tuple

# from playwright.async_api import Page

# from agents.schemas.layer2_complex_filter_schema import (
#     PlannedFilterExperiment,
#     PlannedSlicerSelection,
# )
# from harvester.graphql_network_oracle import CapturedGraphQLOperation, GraphQLNetworkOracle
# from harvester.layer1_topology_and_trigger_dag import (
#     Layer1TopologyAndTriggerDAGEngine,
#     click_by_uid_with_retry,
#     ensure_global_filter_collapsed,
#     wait_for_network_and_dom_quiescence,
# )
# from harvester.layer2_grid_diff_engine import Layer2GridDiffEngine


# class Layer2ComplexFilterScopeAuditor:
#     def __init__(
#         self,
#         page: Page,
#         oracle: GraphQLNetworkOracle,
#         shots_dir: Path,
#         layer1_report: Optional[Dict[str, Any]] = None,
#     ) -> None:
#         self.page = page
#         self.oracle = oracle
#         self.shots_dir = shots_dir
#         self.shots_dir.mkdir(parents=True, exist_ok=True)
#         self.exports_dir = self.shots_dir.parent / "downloads"
#         self.exports_dir.mkdir(parents=True, exist_ok=True)
#         self.oracle.attach()
#         self.layer1_report = layer1_report or {}
#         self.layer1_helper = Layer1TopologyAndTriggerDAGEngine(
#             page=page, oracle=oracle, shots_dir=shots_dir
#         )

#     # --------------------------------------------------------------------------
#     # 1. CLOSED-LOOP DROPDOWN OPENER & CLOSER (MATCHES `.dropdown-options`)
#     # --------------------------------------------------------------------------
#     async def _open_slicer_dropdown_verified(
#         self,
#         slicer: Dict[str, Any],
#     ) -> Dict[str, Any]:
#         root_uid = slicer.get("root_uid")

#         already = await self.page.evaluate(
#             f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
#         ) or {}
#         if already.get("is_open") and already.get("options_count", 0) > 0:
#             return already

#         target_attempts = [
#             ("TOGGLE_UID", slicer.get("uid"), slicer.get("bbox")),
#             ("BUTTON_UID", slicer.get("button_uid"), slicer.get("bbox")),
#             ("CARET_UID", slicer.get("caret_uid"), slicer.get("caret_bbox")),
#             ("ANGULAR_NATIVE_OPEN", None, None),
#         ]

#         for strat_name, cand_uid, cand_bbox in target_attempts:
#             if strat_name == "ANGULAR_NATIVE_OPEN":
#                 await self.page.evaluate(
#                     f"window.__DALayer2Engine.triggerNativeDropdownOpen({json.dumps(root_uid)}, {json.dumps(slicer.get('uid'))}, {json.dumps(slicer.get('caret_uid'))})"
#                 )
#             elif cand_uid:
#                 await click_by_uid_with_retry(
#                     self.page, cand_uid, bbox=cand_bbox, max_attempts=1
#                 )
#             else:
#                 continue

#             for _ in range(5):
#                 await asyncio.sleep(0.22)
#                 dd_info = await self.page.evaluate(
#                     f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
#                 ) or {"is_open": False}
#                 if dd_info.get("is_open") and (
#                     dd_info.get("options_count", 0) > 0 or dd_info.get("has_search_input")
#                 ):
#                     return dd_info

#         return await self.page.evaluate(
#             f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
#         ) or {"is_open": False, "options_count": 0, "options": []}

#     async def _close_slicer_dropdown_if_open(self, slicer: Dict[str, Any]) -> None:
#         root_uid = slicer.get("root_uid")
#         dd_info = await self.page.evaluate(
#             f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
#         ) or {}
#         if not dd_info.get("is_open"):
#             return

#         await click_by_uid_with_retry(
#             self.page, slicer.get("uid"), bbox=slicer.get("bbox"), max_attempts=1
#         )
#         await asyncio.sleep(0.22)

#         still_open = await self.page.evaluate(
#             f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
#         ) or {}
#         if still_open.get("is_open"):
#             await self.page.keyboard.press("Escape")
#             await asyncio.sleep(0.20)

#     # --------------------------------------------------------------------------
#     # 2. MOUNT POST-TRIGGER FILTERS & RESOLVE CAUSAL DAG EDGES FROM LAYER 1
#     # --------------------------------------------------------------------------
#     def _get_downstream_cascaded_grids_from_dag(
#         self,
#         tab_label: str,
#         direct_grid_titles: List[str],
#     ) -> List[str]:
#         """
#         Uses the Layer 1 Causal DAG (`grid_to_grid_causal_dag_edges`) to identify
#         downstream grids that depend on `direct_grid_titles` (without clicking the
#         master grid during the filter probe and corrupting `grids_after`!).
#         """
#         l1_tabs = self.layer1_report.get("tabs_audited") or {}
#         l1_tab_data = l1_tabs.get(tab_label) or {}
#         edges = l1_tab_data.get("grid_to_grid_causal_dag_edges") or []

#         cascaded: List[str] = []
#         queue = list(direct_grid_titles)
#         visited = set(direct_grid_titles)

#         while queue:
#             curr = queue.pop(0)
#             for e in edges:
#                 if e.get("upstream_driver_grid") == curr:
#                     child = e.get("downstream_target_entity")
#                     if child and child not in visited:
#                         visited.add(child)
#                         cascaded.append(child)
#                         queue.append(child)
#         return cascaded

#     def _filter_baseline_grids_for_card_lifecycle(
#         self,
#         audited_card: Dict[str, Any],
#         tab_label: str,
#         grids_baseline: Dict[str, Dict[str, Any]],
#         pre_trigger_grid_titles: Set[str],
#     ) -> Dict[str, Dict[str, Any]]:
#         """
#         Scopes the baseline grids sent to Agent 2A (Planner) so a `PRE_TRIGGER_ROOT_FILTER`
#         card only plans against pre-trigger grids (e.g., `Alerts Summary`, `Products`, `Forecast Total`),
#         and a `POST_TRIGGER_DOWNSTREAM_FILTER` card plans against downstream grids (`Weekly Summary`, `Event Details`).
#         """
#         lifecycle = audited_card.get("lifecycle_stage")
#         if lifecycle == "PRE_TRIGGER_ROOT_FILTER" and pre_trigger_grid_titles:
#             scoped = {
#                 g: snap for g, snap in grids_baseline.items() if g in pre_trigger_grid_titles
#             }
#             if scoped:
#                 return scoped
#         elif lifecycle == "POST_TRIGGER_DOWNSTREAM_FILTER" and pre_trigger_grid_titles:
#             scoped = {
#                 g: snap for g, snap in grids_baseline.items() if g not in pre_trigger_grid_titles
#             }
#             if scoped:
#                 return scoped
#         return grids_baseline

#     async def _ensure_full_tab_entities_mounted(
#         self,
#         tab_label: str,
#         tab_load_cursor: int,
#     ) -> Tuple[
#         str,
#         Set[str],
#         Set[str],
#         Dict[str, Any],
#         List[Dict[str, Any]],
#         List[CapturedGraphQLOperation],
#     ]:
#         await ensure_global_filter_collapsed(self.page, self.oracle)
#         await wait_for_network_and_dom_quiescence(
#             self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=10.0
#         )

#         await self.page.evaluate("window.__DALayer2Engine.ensureComplexFilterCardsExpanded()")
#         await asyncio.sleep(0.25)

#         w0_cards = await self.page.evaluate(
#             "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
#         ) or []
#         pre_trigger_filter_titles: Set[str] = {c["title"] for c in w0_cards}

#         w0_sections = await self.page.evaluate(
#             "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
#         ) or []
#         pre_trigger_grid_titles: Set[str] = {
#             s["title"]
#             for s in w0_sections
#             if s.get("entity_archetype") in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID")
#         }

#         baseline_ops = [
#             op for op in self.oracle.get_operations_since(tab_load_cursor) if op.is_grid_data_query
#         ]

#         l1_tabs = self.layer1_report.get("tabs_audited") or {}
#         l1_tab_data = l1_tabs.get(tab_label)

#         has_downstream_mounted = any(
#             s.get("entity_archetype") in ("TIME_SERIES_GRID", "TIME_SERIES_CHART")
#             for s in w0_sections
#         )

#         std_grids = [
#             s
#             for s in w0_sections
#             if s.get("entity_archetype") == "MAIN_STANDARD_GRID"
#             and "total" not in (s.get("title") or "").lower()
#             and not ((s.get("grid_summary") or {}).get("is_empty_grid"))
#         ]

#         if std_grids and not has_downstream_mounted:
#             master_grid = std_grids[0]
#             print(
#                 f"   ⚡ [Layer 2 Mount Prerequisite] Triggering upstream driver grid "
#                 f"`{master_grid['title']}` so post-trigger Complex Filter cards mount..."
#             )
#             w1_res = await self.layer1_helper.execute_grid_driver_trigger(
#                 master_grid, wave_name="l2_mount_prereq", force_new_selection=False
#             )
#             baseline_ops.extend(w1_res.get("raw_captured_ops") or [])
#             await self.page.evaluate("window.__DALayer2Engine.ensureComplexFilterCardsExpanded()")
#             await asyncio.sleep(0.30)

#         final_sections = await self.page.evaluate(
#             "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
#         ) or []
#         await self.page.evaluate("window.__DALayer2Engine.ensureComplexFilterCardsExpanded()")
#         live_bindings = self.oracle.bind_operations_to_sections(baseline_ops, final_sections)

#         grid_1to1_map: Dict[str, Any] = {}
#         if l1_tab_data and l1_tab_data.get("grid_1to1_graphql_mapping"):
#             exploration_mode = "LAYER1_ASSISTED_TOPOLOGY"
#             grid_1to1_map = dict(l1_tab_data["grid_1to1_graphql_mapping"])
#             for g_title, b_list in live_bindings.items():
#                 if b_list and not grid_1to1_map.get(g_title):
#                     grid_1to1_map[g_title] = b_list[0]
#         else:
#             exploration_mode = "STANDALONE_ON_THE_FLY_DISCOVERY"
#             for g_title, b_list in live_bindings.items():
#                 if b_list:
#                     grid_1to1_map[g_title] = b_list[0]

#         return (
#             exploration_mode,
#             pre_trigger_filter_titles,
#             pre_trigger_grid_titles,
#             grid_1to1_map,
#             final_sections,
#             baseline_ops,
#         )

#     # --------------------------------------------------------------------------
#     # 3. INVENTORY ALL SLICERS & BS-DATEPICKER POPUPS IN A COMPLEX FILTER CARD
#     # --------------------------------------------------------------------------
#     async def _inventory_complex_filter_card(
#         self,
#         card_info: Dict[str, Any],
#         tab_label: str,
#         is_pre_trigger: bool,
#     ) -> Dict[str, Any]:
#         card_title = card_info["title"]
#         slicers_audited: List[Dict[str, Any]] = []

#         print(
#             f"   🗂️  [Complex Filter Inventory] Card `{card_title}` "
#             f"({'PRE-TRIGGER ROOT' if is_pre_trigger else 'POST-TRIGGER DOWNSTREAM'}) — "
#             f"{len(card_info.get('slicers') or [])} Slicer(s): {card_info.get('field_labels')}"
#         )

#         for sl in card_info.get("slicers") or []:
#             f_label = sl["field_label"]
#             s_kind = sl["slicer_kind"]
#             s_uid = sl["uid"]

#             if sl.get("disabled"):
#                 slicers_audited.append(
#                     {
#                         **sl,
#                         "audit_status": "DISABLED_SLICER",
#                         "options_count": 0,
#                         "option_labels": [],
#                     }
#                 )
#                 continue

#             if s_kind == "CALENDAR_DATE_RANGE_TRIGGER":
#                 if await click_by_uid_with_retry(
#                     self.page, s_uid, bbox=sl.get("bbox"), max_attempts=2
#                 ):
#                     await asyncio.sleep(0.45)
#                     cal_info = await self.page.evaluate(
#                         "window.__DALayer2Engine.inspectCalendarModalLive()"
#                     ) or {"is_open": False}
#                     if cal_info.get("is_open"):
#                         safe_c = re.sub(
#                             r"[^a-zA-Z0-9]+", "_", f"{tab_label}_{card_title}_{f_label}"
#                         )[:36]
#                         shot_cal = self.shots_dir / f"l2_cal_{safe_c}.jpg"
#                         await self.page.screenshot(path=str(shot_cal), type="jpeg", quality=85)
#                         cal_info["screenshot"] = f"shots/{shot_cal.name}"
#                         print(
#                             f"      📅 Calendar Slicer `{f_label}` ({cal_info.get('picker_type')}): "
#                             f"Months={cal_info.get('displayed_months')} | "
#                             f"Selected Days={cal_info.get('selected_day_numbers')} | "
#                             f"Selectable Days={cal_info.get('selectable_days_count')} | "
#                             f"Disabled Boundary Days={cal_info.get('disabled_boundary_dates_count')} | "
#                             f"PrevMonthDisabled={cal_info.get('prev_month_disabled')}"
#                         )
#                         if cal_info.get("cancel_button_uid"):
#                             await click_by_uid_with_retry(
#                                 self.page, cal_info["cancel_button_uid"], max_attempts=2
#                             )
#                         else:
#                             await self.page.keyboard.press("Escape")
#                             await self.page.mouse.click(20, 120)
#                         await asyncio.sleep(0.30)
#                     slicers_audited.append(
#                         {
#                             **sl,
#                             "calendar_modal_audit": cal_info,
#                             "options_count": cal_info.get("selectable_days_count", 0),
#                             "option_labels": cal_info.get("selectable_days_sample", []),
#                         }
#                     )
#                 continue

#             dd_info = await self._open_slicer_dropdown_verified(sl)
#             if dd_info.get("is_open"):
#                 print(
#                     f"      🔽 Slicer `{f_label}` ({dd_info.get('selection_mode')}, "
#                     f"Search={dd_info.get('has_search_input')}, Current=`{sl.get('current_selected_text')}`): "
#                     f"{dd_info.get('options_count')} option(s) -> {(dd_info.get('option_labels') or [])[:8]}"
#                 )
#                 await self._close_slicer_dropdown_if_open(sl)
#             else:
#                 print(
#                     f"      ⚠️ Slicer `{f_label}` did not reveal dropdown options "
#                     f"(Current=`{sl.get('current_selected_text')}`)."
#                 )

#             slicers_audited.append(
#                 {
#                     **sl,
#                     "selection_mode": dd_info.get("selection_mode", "SINGLE_SELECT_OPTION"),
#                     "has_search_input": dd_info.get("has_search_input", False),
#                     "options_count": dd_info.get("options_count", 0),
#                     "option_labels": dd_info.get("option_labels", []),
#                     "currently_selected_options": dd_info.get("currently_selected_options", []),
#                 }
#             )

#         return {
#             **card_info,
#             "lifecycle_stage": (
#                 "PRE_TRIGGER_ROOT_FILTER" if is_pre_trigger else "POST_TRIGGER_DOWNSTREAM_FILTER"
#             ),
#             "slicers": slicers_audited,
#         }

#     # --------------------------------------------------------------------------
#     # 4. EXPORT WORKBENCH DOWNLOAD & TOAST/GRAPHQL INSPECTOR (`DOMAIN_14` / `LAW_10`)
#     # --------------------------------------------------------------------------
#     async def _inspect_toast_messages_live(self) -> List[str]:
#         try:
#             return await self.page.evaluate(
#                 """() => {
#                     const toasts = Array.from(document.querySelectorAll(
#                         "esp-toast, .toast-container, .toast, .toast-message, [role='alert'], .alert"
#                     ));
#                     const msgs = [];
#                     for (const t of toasts) {
#                         const s = window.getComputedStyle(t);
#                         if (s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity) > 0) {
#                             const txt = (t.innerText || t.textContent || '').replace(/\\s+/g, ' ').trim();
#                             if (txt && txt.length >= 3) msgs.push(txt);
#                         }
#                     }
#                     return Array.from(new Set(msgs));
#                 }"""
#             ) or []
#         except Exception:
#             return []

#     async def _execute_export_download_probe(
#         self,
#         download_btn: Dict[str, Any],
#         card_title: str,
#         cursor_exp: int,
#     ) -> Dict[str, Any]:
#         """
#         Clicks the `Download` / `Export` button on the Export workbench while monitoring:
#           1. Playwright `page.expect_download()` for `.csv` or `.xlsx` file downloads.
#           2. Toast notifications (`esp-toast` / `.toast-error` for `LAW_10` row-limit blocks or export start).
#           3. All GraphQL/XHR requests fired during the export.
#         """
#         print(
#             f"      📥 [Export Workbench Probe] Clicking `{download_btn.get('label', 'Download')}` "
#             f"on `{card_title}` and monitoring download + GraphQL + toast notifications..."
#         )
#         downloaded_file_info: Dict[str, Any] = {"file_downloaded": False}
#         export_status = "UNKNOWN"
#         error_reason: Optional[str] = None

#         try:
#             async with self.page.expect_download(timeout=14000) as download_info:
#                 await click_by_uid_with_retry(
#                     self.page,
#                     download_btn["uid"],
#                     bbox=download_btn.get("bbox"),
#                     max_attempts=2,
#                 )
#             download = await download_info.value
#             failure = await download.failure()
#             if failure:
#                 export_status = "EXPORT_DOWNLOAD_FAILED"
#                 error_reason = f"Browser download failure: {failure}"
#             else:
#                 suggested_name = download.suggested_filename or f"export_{int(time.time())}.csv"
#                 save_path = self.exports_dir / suggested_name
#                 await download.save_as(str(save_path))
#                 parsed_export = Layer2GridDiffEngine.parse_downloaded_export_file(save_path)
#                 downloaded_file_info = {
#                     "file_downloaded": True,
#                     "saved_path": str(save_path),
#                     **parsed_export,
#                 }
#                 export_status = (
#                     "EXPORT_EMPTY_FILE"
#                     if parsed_export.get("is_empty_export")
#                     else "EXPORT_DOWNLOAD_SUCCEEDED"
#                 )
#                 print(
#                     f"      ✅ [Export File Downloaded] `{suggested_name}` -> "
#                     f"Cols={parsed_export.get('total_columns')}, Rows={parsed_export.get('total_data_rows')}"
#                 )
#         except Exception as exc:
#             # No browser file download completed within timeout — check toast messages & GraphQL!
#             await wait_for_network_and_dom_quiescence(
#                 self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=5.0
#             )
#             toasts = await self._inspect_toast_messages_live()
#             all_ops_since = self.oracle.get_operations_since(cursor_exp)
#             if any(re.search(r"error|exceeds|maximum|failed|invalid", t, re.I) for t in toasts):
#                 export_status = "EXPORT_BLOCKED_OR_ERROR_TOAST"
#                 error_reason = f"Toast error: {toasts}"
#                 print(f"      ⚠️ [Export Governance/Error Toast Detected]: {toasts}")
#             elif all_ops_since:
#                 export_status = "EXPORT_API_FIRED_ASYNC_OR_NO_FILE"
#                 error_reason = f"Fired {[op.operation_name for op in all_ops_since]} (Toasts={toasts})"
#                 print(f"      ℹ️  [Export API Fired] Ops={[op.operation_name for op in all_ops_since]} | Toasts={toasts}")
#             else:
#                 export_status = "EXPORT_NO_RESPONSE_OR_TIMEOUT"
#                 error_reason = f"Download timeout ({str(exc)[:80]}) | Toasts={toasts}"
#                 print(f"      ⚠️ [Export Probe Timeout/No Action]: {error_reason}")

#         toasts_after = await self._inspect_toast_messages_live()
#         all_export_ops = self.oracle.get_operations_since(cursor_exp)

#         return {
#             "export_status": export_status,
#             "error_or_governance_message": error_reason,
#             "toast_messages_observed": toasts_after,
#             "graphql_operations_captured": [
#                 {
#                     "operation_name": op.operation_name,
#                     "query_metadata": op.query_metadata,
#                     "response_row_count": op.response_row_count,
#                     "page_info_total_rows": list(op.exact_page_info_totals),
#                     "sample_entities": list(op.dimension_member_strings)[:10],
#                 }
#                 for op in all_export_ops
#             ],
#             "downloaded_file_audit": downloaded_file_info,
#         }

#     # --------------------------------------------------------------------------
#     # 5. EXECUTE PLANNED SINGLE-SLICER & MULTI-SLICER COMBINATION EXPERIMENTS
#     # --------------------------------------------------------------------------
#     async def _execute_planned_experiment_on_card(
#         self,
#         audited_card: Dict[str, Any],
#         exp: PlannedFilterExperiment,
#         tab_label: str,
#         grid_1to1_map: Dict[str, Any],
#         layer2_agent: Optional[Any] = None,
#         tried_empty_options_by_slicer: Optional[Dict[str, Set[str]]] = None,
#     ) -> Optional[Dict[str, Any]]:
#         card_title = audited_card["title"]
#         lifecycle = audited_card["lifecycle_stage"]
#         if tried_empty_options_by_slicer is None:
#             tried_empty_options_by_slicer = {}

#         grids_before: Dict[str, Dict[str, Any]] = await self.page.evaluate(
#             "window.__DALayer2Engine.captureAllMountedGridsSnapshot()"
#         ) or {}

#         cursor_exp = self.oracle.start_capture_window(f"l2_{exp.experiment_id}_{card_title}")
#         selections_applied: List[Dict[str, Any]] = []

#         for sel_act in exp.selections:
#             f_label = sel_act.slicer_field_label
#             want_opt_label = sel_act.target_option_to_select
#             bad_opts = tried_empty_options_by_slicer.get(f_label, set())

#             live_cards = await self.page.evaluate(
#                 "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
#             ) or []
#             live_card = next(
#                 (
#                     c
#                     for c in live_cards
#                     if c["title"] == card_title or c["card_index"] == audited_card["card_index"]
#                 ),
#                 None,
#             )
#             if not live_card:
#                 continue
#             live_sl = next(
#                 (
#                     s
#                     for s in (live_card.get("slicers") or [])
#                     if s["field_label"].lower() == f_label.lower()
#                 ),
#                 None,
#             )
#             if not live_sl:
#                 continue

#             option_before = live_sl.get("current_selected_text") or ""
#             dd_live = await self._open_slicer_dropdown_verified(live_sl)
#             if not dd_live.get("is_open"):
#                 continue

#             target_opt = None
#             if want_opt_label not in bad_opts:
#                 match_res = await self.page.evaluate(
#                     f"window.__DALayer2Engine.findOptionTargetInOpenDropdown({json.dumps(live_sl['root_uid'])}, {json.dumps(want_opt_label)})"
#                 ) or {"found": False}
#                 target_opt = match_res.get("option")

#             if not target_opt or target_opt.get("label") in bad_opts:
#                 opts = dd_live.get("options") or []
#                 target_opt = next(
#                     (
#                         o
#                         for o in opts
#                         if not o.get("is_selected")
#                         and not o.get("disabled")
#                         and not o.get("is_select_all_toggle")
#                         and o.get("label", "").lower() != option_before.lower()
#                         and o.get("label") not in bad_opts
#                     ),
#                     None,
#                 )
#             if not target_opt:
#                 await self._close_slicer_dropdown_if_open(live_sl)
#                 continue

#             option_selected = target_opt["label"]
#             await click_by_uid_with_retry(
#                 self.page,
#                 target_opt["uid"],
#                 fallback_uids=[target_opt.get("item_uid")],
#                 bbox=target_opt.get("bbox"),
#                 max_attempts=2,
#             )
#             await asyncio.sleep(0.30)
#             await self._close_slicer_dropdown_if_open(live_sl)

#             selections_applied.append(
#                 {
#                     "slicer_field_label": f_label,
#                     "option_before": option_before,
#                     "option_selected": option_selected,
#                 }
#             )

#         if not selections_applied:
#             return None

#         sel_log_str = " + ".join(
#             f"`{s['slicer_field_label']}`: `{s['option_before']}`->`{s['option_selected']}`"
#             for s in selections_applied
#         )
#         print(
#             f"   🧪 [{exp.experiment_id} — {exp.experiment_kind}] Card `{card_title}`: {sel_log_str}"
#         )

#         await wait_for_network_and_dom_quiescence(
#             self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=5.0
#         )
#         ops_on_select = [
#             op for op in self.oracle.get_operations_since(cursor_exp) if op.is_grid_data_query
#         ]

#         fresh_cards = await self.page.evaluate(
#             "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
#         ) or []
#         fresh_card = next(
#             (
#                 c
#                 for c in fresh_cards
#                 if c["title"] == card_title or c["card_index"] == audited_card["card_index"]
#             ),
#             {},
#         )
#         apply_btn = fresh_card.get("apply_button")
#         download_btn = fresh_card.get("download_button")

#         commit_mechanic = "AUTO_APPLY_ON_SELECTION"
#         export_audit_result: Optional[Dict[str, Any]] = None

#         if apply_btn and apply_btn.get("uid") and not apply_btn.get("disabled"):
#             commit_mechanic = "EXPLICIT_APPLY_BUTTON_COMMIT"
#             print(
#                 f"      🔘 Clicking explicit `{apply_btn.get('label', 'Apply')}` button on `{card_title}`..."
#             )
#             await click_by_uid_with_retry(
#                 self.page, apply_btn["uid"], bbox=apply_btn.get("bbox"), max_attempts=2
#             )
#             await wait_for_network_and_dom_quiescence(
#                 self.page, self.oracle, quiet_window_sec=0.80, max_wait_sec=12.0
#             )
#         elif len(ops_on_select) == 0 and download_btn and download_btn.get("uid") and not download_btn.get("disabled"):
#             commit_mechanic = "EXPORT_DOWNLOAD_COMMIT"
#             export_audit_result = await self._execute_export_download_probe(
#                 download_btn, card_title, cursor_exp
#             )

#         # ----------------------------------------------------------------------
#         # STRICT DIRECT-SCOPE RESOLUTION (ZERO ARTIFICIAL MASTER-GRID CLICKS!)
#         # ----------------------------------------------------------------------
#         direct_ops = [
#             op for op in self.oracle.get_operations_since(cursor_exp) if op.is_grid_data_query
#         ]
#         post_commit_sections = await self.page.evaluate(
#             "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
#         ) or []
#         direct_bindings = self.oracle.bind_operations_to_sections(direct_ops, post_commit_sections)

#         direct_grid_to_op: Dict[str, CapturedGraphQLOperation] = {}
#         op_by_name = {op.operation_name: op for op in direct_ops}
#         for g_title, b_list in direct_bindings.items():
#             if b_list:
#                 op_name = b_list[0]["operation_name"]
#                 if op_name in op_by_name:
#                     direct_grid_to_op[g_title] = op_by_name[op_name]

#         for g_title, known_b in grid_1to1_map.items():
#             if (
#                 known_b
#                 and known_b.get("operation_name") in op_by_name
#                 and g_title not in direct_grid_to_op
#             ):
#                 direct_grid_to_op[g_title] = op_by_name[known_b["operation_name"]]

#         direct_scope_grids = list(direct_grid_to_op.keys())
#         # Derive Indirect (Cascaded) Scope cleanly from the Layer 1 Causal DAG without clicking master rows!
#         indirect_scope_grids = [
#             g
#             for g in self._get_downstream_cascaded_grids_from_dag(tab_label, direct_scope_grids)
#             if g not in direct_grid_to_op
#         ]

#         grids_after: Dict[str, Dict[str, Any]] = await self.page.evaluate(
#             "window.__DALayer2Engine.captureAllMountedGridsSnapshot()"
#         ) or {}

#         # Compute before/after diffs STRICTLY for `direct_grid_to_op`
#         grid_deltas = Layer2GridDiffEngine.compute_before_after_grid_diffs(
#             grids_before=grids_before,
#             grids_after=grids_after,
#             direct_grid_to_op=direct_grid_to_op,
#             indirect_grid_names=indirect_scope_grids,
#         )

#         # If this was an Export Workbench probe (`EXPORT_DOWNLOAD_COMMIT`), synthesize a virtual grid delta from the file/GraphQL
#         if commit_mechanic == "EXPORT_DOWNLOAD_COMMIT" and export_audit_result:
#             dl_file = export_audit_result.get("downloaded_file_audit") or {}
#             gql_caps = export_audit_result.get("graphql_operations_captured") or []
#             if dl_file.get("file_downloaded") and dl_file.get("file_parsed"):
#                 grid_deltas.append(
#                     {
#                         "grid_title": f"Export File ({dl_file.get('file_name')})",
#                         "archetype": "EXPORT_DOWNLOADED_DATASET",
#                         "impact_scope": "DIRECT_IMPACT_SCOPE",
#                         "bound_graphql_operation": (
#                             gql_caps[0]["operation_name"] if gql_caps else "export_file_download"
#                         ),
#                         "graphql_dimension_filters_sent": (
#                             (gql_caps[0].get("query_metadata") or {}).get("dimension_filters", [])
#                             if gql_caps
#                             else []
#                         ),
#                         "graphql_aggregated_measures": (
#                             (gql_caps[0].get("query_metadata") or {}).get("aggregated_measures", [])
#                             if gql_caps
#                             else []
#                         ),
#                         "graphql_page_info_total_rows": [dl_file.get("total_data_rows", 0)],
#                         "before": {"total_columns_captured": 0, "visible_row_count": 0},
#                         "after": {
#                             "is_empty_grid": dl_file.get("is_empty_export", False),
#                             "total_columns_captured": dl_file.get("total_columns", 0),
#                             "visible_row_count": len(dl_file.get("sample_rows") or []),
#                             "pagination_total": dl_file.get("total_data_rows", 0),
#                         },
#                         "delta_summary": {
#                             "column_count_changed": True,
#                             "added_columns": (dl_file.get("column_headers") or [])[:15],
#                             "removed_columns": [],
#                             "date_headers_before_count": 0,
#                             "date_headers_after_count": 0,
#                             "row_count_changed": True,
#                             "entity_cohort_changed": True,
#                             "column_numeric_stats_before": {},
#                             "column_numeric_stats_after": dl_file.get(
#                                 "column_numeric_stats_sample", {}
#                             ),
#                             "sample_rows_before": [],
#                             "sample_rows_after": dl_file.get("sample_rows", []),
#                         },
#                     }
#                 )

#         # ----------------------------------------------------------------------
#         # DATA VALIDITY GATE: CHECK FOR BLANK / 0-ROW GRIDS & DISCARD
#         # ----------------------------------------------------------------------
#         is_valid_data, validity_reason = Layer2GridDiffEngine.evaluate_probe_data_validity(
#             grid_deltas
#         )
#         if commit_mechanic == "EXPORT_DOWNLOAD_COMMIT" and export_audit_result:
#             exp_st = export_audit_result.get("export_status", "")
#             if exp_st in ("EXPORT_DOWNLOAD_SUCCEEDED", "EXPORT_BLOCKED_OR_ERROR_TOAST"):
#                 is_valid_data = True
#                 validity_reason = f"Export probe completed with status: {exp_st}"

#         safe_probe = re.sub(
#             r"[^a-zA-Z0-9]+", "_", f"{tab_label}_{card_title}_{exp.experiment_id}"
#         )[:42]
#         shot_after = self.shots_dir / f"l2_probe_{safe_probe}.jpg"
#         await self.page.screenshot(path=str(shot_after), type="jpeg", quality=85)

#         first_sel = selections_applied[0]
#         raw_probe_record: Dict[str, Any] = {
#             "experiment_id": exp.experiment_id,
#             "experiment_kind": exp.experiment_kind,
#             "hypothesis_tested": exp.hypothesis_to_test,
#             "filter_card_title": card_title,
#             "lifecycle_stage": lifecycle,
#             "slicer_field_probed": first_sel["slicer_field_label"],
#             "option_before": first_sel["option_before"],
#             "option_selected": first_sel["option_selected"],
#             "selections_applied": selections_applied,
#             "commit_mechanic_proven": commit_mechanic,
#             "data_validity_status": (
#                 "VALID_DATA_CAPTURED" if is_valid_data else "EMPTY_NO_DATA_DISCARDED"
#             ),
#             "data_validity_reason": validity_reason,
#             "direct_graphql_operations_fired": [op.operation_name for op in direct_ops],
#             "direct_scope_grids": direct_scope_grids,
#             "indirect_cascaded_scope_grids": indirect_scope_grids,
#             "grid_before_after_deltas": grid_deltas if is_valid_data else [],
#             "export_workbench_audit": export_audit_result,
#             "after_screenshot": f"shots/{shot_after.name}",
#         }

#         if not is_valid_data:
#             print(
#                 f"      🗑️  [Blank/Empty Data Discarded] {validity_reason} — "
#                 f"discarding combination {sel_log_str} from rule derivation."
#             )
#             for s in selections_applied:
#                 tried_empty_options_by_slicer.setdefault(s["slicer_field_label"], set()).add(
#                     s["option_selected"]
#                 )
#             await self._restore_filter_card_baseline(audited_card, card_title, commit_mechanic)
#             return raw_probe_record

#         if layer2_agent is not None and hasattr(layer2_agent, "delta_analyst_agent"):
#             live_analysis = await layer2_agent.delta_analyst_agent.analyze_single_experiment_delta(
#                 raw_probe_record
#             )
#             raw_probe_record["agent2b_live_analysis"] = live_analysis
#             print(
#                 f"      🧠 [Agent 2B Direct-Scope Data Verdict "
#                 f"(Direct={direct_scope_grids}, Indirect={indirect_scope_grids})]: "
#                 f"{live_analysis.get('concrete_business_rule_proven')}"
#             )

#         await self._restore_filter_card_baseline(audited_card, card_title, commit_mechanic)
#         return raw_probe_record

#     async def _restore_filter_card_baseline(
#         self,
#         audited_card: Dict[str, Any],
#         card_title: str,
#         commit_mechanic: str,
#     ) -> None:
#         post_cards = await self.page.evaluate(
#             "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
#         ) or []
#         post_card = next(
#             (
#                 c
#                 for c in post_cards
#                 if c["title"] == card_title or c["card_index"] == audited_card["card_index"]
#             ),
#             None,
#         )
#         if post_card and post_card.get("reset_button") and not post_card["reset_button"].get("disabled"):
#             r_btn = post_card["reset_button"]
#             await click_by_uid_with_retry(
#                 self.page, r_btn["uid"], bbox=r_btn.get("bbox"), max_attempts=2
#             )
#             await wait_for_network_and_dom_quiescence(
#                 self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=8.0
#             )
#             post_reset_cards = await self.page.evaluate(
#                 "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
#             ) or []
#             pr_card = next(
#                 (
#                     c
#                     for c in post_reset_cards
#                     if c["title"] == card_title or c["card_index"] == audited_card["card_index"]
#                 ),
#                 None,
#             )
#             if (
#                 pr_card
#                 and commit_mechanic == "EXPLICIT_APPLY_BUTTON_COMMIT"
#                 and pr_card.get("apply_button")
#                 and not pr_card["apply_button"].get("disabled")
#             ):
#                 await click_by_uid_with_retry(
#                     self.page,
#                     pr_card["apply_button"]["uid"],
#                     bbox=pr_card["apply_button"].get("bbox"),
#                     max_attempts=1,
#                 )
#                 await wait_for_network_and_dom_quiescence(
#                     self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=8.0
#                 )

#     # --------------------------------------------------------------------------
#     # 6. AUDIT SINGLE TAB & FULL APPLICATION ORCHESTRATOR
#     # --------------------------------------------------------------------------
#     async def audit_single_tab_layer2(
#         self,
#         tab_label: str,
#         tab_load_cursor: int = 0,
#         layer2_agent: Optional[Any] = None,
#     ) -> Dict[str, Any]:
#         t0 = time.time()
#         print("\n" + "━" * 98)
#         print(f"🔎 [LAYER 2 MULTI-AGENT COMPLEX FILTER & GRID-DELTA AUDIT] Tab: `{tab_label}`")
#         print("━" * 98)

#         (
#             exploration_mode,
#             pre_trigger_filter_titles,
#             pre_trigger_grid_titles,
#             grid_1to1_map,
#             _,
#             _,
#         ) = await self._ensure_full_tab_entities_mounted(tab_label, tab_load_cursor)

#         raw_cards = await self.page.evaluate(
#             "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
#         ) or []

#         if not raw_cards:
#             print(f"   ℹ️  No Complex Filter cards found on tab `{tab_label}`.")
#             return {
#                 "tab_label": tab_label,
#                 "elapsed_sec": round(time.time() - t0, 1),
#                 "exploration_mode": exploration_mode,
#                 "grid_1to1_graphql_mapping": grid_1to1_map,
#                 "complex_filter_cards_inventory": [],
#                 "slicer_scope_and_grid_delta_probes": [],
#                 "discarded_empty_probes": [],
#             }

#         cards_inventory: List[Dict[str, Any]] = []
#         for c_info in raw_cards:
#             is_pre = c_info["title"] in pre_trigger_filter_titles
#             audited_c = await self._inventory_complex_filter_card(c_info, tab_label, is_pre)
#             cards_inventory.append(audited_c)

#         valid_probes: List[Dict[str, Any]] = []
#         discarded_empty_probes: List[Dict[str, Any]] = []
#         grids_baseline: Dict[str, Dict[str, Any]] = await self.page.evaluate(
#             "window.__DALayer2Engine.captureAllMountedGridsSnapshot()"
#         ) or {}

#         for audited_c in cards_inventory:
#             # Strictly scope the baseline grids given to Agent 2A so it only plans for this card's scope!
#             scoped_baseline_grids = self._filter_baseline_grids_for_card_lifecycle(
#                 audited_c, tab_label, grids_baseline, pre_trigger_grid_titles
#             )

#             if layer2_agent is not None and hasattr(layer2_agent, "planner_agent"):
#                 plan_suite = await layer2_agent.planner_agent.plan_experiments_for_card(
#                     audited_c, scoped_baseline_grids
#                 )
#             else:
#                 from agents.layer2_complex_filter_agent import FilterCombinationPlannerAgent

#                 plan_suite = await FilterCombinationPlannerAgent().plan_experiments_for_card(
#                     audited_c, scoped_baseline_grids
#                 )

#             print(
#                 f"   🧭 [Agent 2A Experiment Plan] Card `{audited_c['title']}` "
#                 f"(Target Grids={list(scoped_baseline_grids.keys())}): "
#                 f"{len(plan_suite.planned_experiments)} experiment(s) planned."
#             )

#             tried_empty_options_by_slicer: Dict[str, Set[str]] = {}

#             for exp in plan_suite.planned_experiments:
#                 rec = await self._execute_planned_experiment_on_card(
#                     audited_card=audited_c,
#                     exp=exp,
#                     tab_label=tab_label,
#                     grid_1to1_map=grid_1to1_map,
#                     layer2_agent=layer2_agent,
#                     tried_empty_options_by_slicer=tried_empty_options_by_slicer,
#                 )
#                 if not rec:
#                     continue

#                 if rec.get("data_validity_status") == "VALID_DATA_CAPTURED":
#                     valid_probes.append(rec)
#                 else:
#                     discarded_empty_probes.append(rec)
#                     # Automatic fallback retry if a SINGLE_SLICER_SWEEP hit an empty option
#                     if exp.experiment_kind == "SINGLE_SLICER_SWEEP" and len(exp.selections) == 1:
#                         sl_lbl = exp.selections[0].slicer_field_label
#                         retry_exp = PlannedFilterExperiment(
#                             experiment_id=f"{exp.experiment_id}_RETRY",
#                             experiment_kind="SINGLE_SLICER_SWEEP",
#                             selections=[
#                                 PlannedSlicerSelection(
#                                     slicer_field_label=sl_lbl,
#                                     target_option_to_select="__NEXT_UNTRIED_OPTION__",
#                                 )
#                             ],
#                             hypothesis_to_test=f"Retry {sl_lbl} with next non-empty option.",
#                         )
#                         retry_rec = await self._execute_planned_experiment_on_card(
#                             audited_card=audited_c,
#                             exp=retry_exp,
#                             tab_label=tab_label,
#                             grid_1to1_map=grid_1to1_map,
#                             layer2_agent=layer2_agent,
#                             tried_empty_options_by_slicer=tried_empty_options_by_slicer,
#                         )
#                         if retry_rec:
#                             if retry_rec.get("data_validity_status") == "VALID_DATA_CAPTURED":
#                                 valid_probes.append(retry_rec)
#                             else:
#                                 discarded_empty_probes.append(retry_rec)

#         return {
#             "tab_label": tab_label,
#             "elapsed_sec": round(time.time() - t0, 1),
#             "exploration_mode": exploration_mode,
#             "grid_1to1_graphql_mapping": grid_1to1_map,
#             "complex_filter_cards_inventory": cards_inventory,
#             "slicer_scope_and_grid_delta_probes": valid_probes,
#             "discarded_empty_probes": discarded_empty_probes,
#         }

#     async def run_layer2_across_application(
#         self,
#         current_tab_only: bool = False,
#         include_export_tab: bool = True,
#         layer2_agent: Optional[Any] = None,
#         learned_kb_out_path: Optional[Path] = None,
#     ) -> Dict[str, Any]:
#         t_start = time.time()
#         await wait_for_network_and_dom_quiescence(
#             self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=10.0
#         )
#         await ensure_global_filter_collapsed(self.page, self.oracle)

#         tabs = await self.page.evaluate(
#             "window.__DARulesEngine.discoverWorkspaceTabsPrecise()"
#         ) or []
#         active_tab_name = await self.page.evaluate(
#             "window.__DARulesEngine.getActiveWorkspaceTabNamePrecise()"
#         )

#         print("\n" + "═" * 98)
#         print(
#             "🏛️  STARTING INCREMENT 3B (LAYER 2 v2.3): STRICT DIRECT SCOPE, "
#             "BLANK-DATA FILTER & EXPORT INSPECTOR"
#         )
#         print("═" * 98)

#         tab_reports: Dict[str, Any] = {}

#         if current_tab_only or not tabs:
#             rep = await self.audit_single_tab_layer2(
#                 active_tab_name, tab_load_cursor=0, layer2_agent=layer2_agent
#             )
#             tab_reports[active_tab_name] = rep
#         else:
#             active_tab_obj = next(
#                 (t for t in tabs if t["label"].lower() == active_tab_name.lower()), None
#             )
#             other_tabs = [
#                 t for t in tabs if t["label"].lower() != active_tab_name.lower()
#             ]
#             ordered_tabs = ([active_tab_obj] if active_tab_obj else []) + other_tabs

#             for idx, t_info in enumerate(ordered_tabs):
#                 if not t_info:
#                     continue
#                 t_label = t_info["label"]
#                 if t_info.get("is_export_action") and not include_export_tab:
#                     continue

#                 if idx == 0:
#                     rep = await self.audit_single_tab_layer2(
#                         t_label, tab_load_cursor=0, layer2_agent=layer2_agent
#                     )
#                     tab_reports[t_label] = rep
#                 else:
#                     print(f"\n🚀 [Layer 2] Navigating to Workspace Tab `{t_label}`...")
#                     tab_cursor = await self.layer1_helper._navigate_to_workspace_tab_with_retry(
#                         t_label
#                     )
#                     await self.page.evaluate("window.__DARulesEngine.closeOpenModalOrDropdown()")
#                     rep = await self.audit_single_tab_layer2(
#                         t_label, tab_load_cursor=tab_cursor, layer2_agent=layer2_agent
#                     )
#                     tab_reports[t_label] = rep

#         full_report: Dict[str, Any] = {
#             "layer": "LAYER_2_COMPLEX_FILTER_SCOPE_AND_FULL_GRID_DATA_DELTA",
#             "version": "2.3.0-strict-direct-scope-and-export-inspector",
#             "elapsed_sec": round(time.time() - t_start, 1),
#             "used_layer1_report": bool(self.layer1_report),
#             "tabs_audited": tab_reports,
#         }

#         if layer2_agent is not None:
#             await layer2_agent.analyze_layer2_report(
#                 full_report,
#                 self.shots_dir,
#                 learned_kb_out_path=learned_kb_out_path,
#             )

#         return full_report










# FILE: harvester/global_filter_auditor.py
"""
SEAL v2 — harvester/global_filter_auditor.py (v8.1)
================================================================================
Exhaustive, Non-Destructive Global Filter Sidebar (`<esp-simple-side-filter-panel-v1>`)
and Active Context Pill Bar (`<aeap-simple-active-toolbar>`) Auditor + Agent 2 Supervisor.

Key Capabilities & v8.1 Upgrades:
  - Unbounded `wait_for_quiescence`: Never cuts off slow backend operations at 5s/10s;
    waits until all loaders/spinners in the DOM have genuinely completed.
  - Dimension Transition Hygiene (`reset_and_apply_global_filters_in_sidebar`):
    Always clicks `Reset` and `Apply Filters` (or `Reapply Filters`) and waits for
    quiescence before moving to the next Dimension Tab (and after Stage 6 LAW_08).
  - Enforces Closed-Loop State Verification for every Level-1 Accordion,
    Level-2 Sub-Accordion, and Custom Checkbox (`Select All`, Options, `Aggregate Values`).
  - Builds a `canonical_control_registry` mapping immutable `control_id` keys
    to their verified scoped locator bundles, bounding boxes, and `dom_containment_ancestors`.
================================================================================
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from playwright.async_api import Page
from pydantic import BaseModel, Field


class SupervisedGlobalFilterAuditVerdict(BaseModel):
    """Structured output for Agent 2 (KnownFeatureSupervisorAgent)."""
    kb_compliance_verified: bool = Field(description="True if Global Filter & Pill Bar mechanics match KB.")
    verified_behaviors_summary: List[str] = Field(description="Verified behaviors from DOM audit and screenshots.")
    waterfall_hierarchy_observations: List[str] = Field(description="Observations on Hierarchy and Attribute waterfalls.")
    law08_unaggregated_stepping_verdict: str = Field(description="Verdict on LAW_08 unaggregated pill stepping.")
    client_specific_nuances_for_learned_kb: List[str] = Field(description="Nuances to cache in <client>_learned_kb.json.")


def _make_control_id(section: str, role: str, label: str, parents: Optional[List[str]] = None) -> str:
    chain = "_".join(parents or [])
    raw = f"{section}_{chain}_{role}_{label}"
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", raw).strip("_").lower()
    return cleaned[:80]


async def wait_for_quiescence(page: Page, settle_sec: float = 0.35) -> None:
    """
    Waits WITHOUT an arbitrary max_wait_sec timeout while the application is busy.
    Polls `window.__DARulesEngine.isLoaderVisible()` and common spinner/overlay
    selectors until the application is quiet for 3 consecutive checks.
    """
    await asyncio.sleep(0.25)
    quiet_streak = 0
    while True:
        try:
            busy = await page.evaluate(
                """() => {
                    if (window.__DARulesEngine && typeof window.__DARulesEngine.isLoaderVisible === 'function') {
                        if (window.__DARulesEngine.isLoaderVisible()) return true;
                    }
                    const selectors = [
                        '.ag-overlay-loading-center',
                        '.ag-overlay-loading-wrapper:not(.ag-hidden)',
                        'esp-loader',
                        '.spinner',
                        '.loading-indicator',
                        '.ngx-spinner-overlay',
                        '[class*="loader-overlay"]',
                        '[class*="loading-spinner"]'
                    ];
                    for (const sel of selectors) {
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
            busy = False

        if not busy:
            quiet_streak += 1
            if quiet_streak >= 3:
                break
        else:
            quiet_streak = 0
        await asyncio.sleep(0.25)

    await asyncio.sleep(settle_sec)


async def click_by_uid(page: Page, uid: Optional[str]) -> bool:
    """Executes a real Playwright CDP mouse click on `[data-da-uid="<uid>"]`."""
    if not uid:
        return False
    loc = page.locator(f'[data-da-uid="{uid}"]').first
    try:
        if await loc.is_visible(timeout=500):
            await loc.scroll_into_view_if_needed(timeout=1000)
            await loc.click(timeout=1500)
            return True
    except Exception:
        pass
    try:
        return bool(
            await page.evaluate(
                f"() => {{ const el = document.querySelector('[data-da-uid={json.dumps(uid)}]'); if (el) {{ el.click(); return true; }} return false; }}"
            )
        )
    except Exception:
        return False


async def reset_and_apply_global_filters_in_sidebar(
    page: Page,
    reason: str = "",
) -> Dict[str, Any]:
    """
    Ensures Global Filters are cleanly reset AND applied before switching dimensions
    or concluding a test stage:
      1. Collapses any open Level-2 sub-accordions.
      2. Re-extracts the footer controls (`Reset` and `Apply Filters`) live.
      3. Clicks `Reset` (if present and not disabled) and waits for full quiescence.
      4. Re-extracts `Apply Filters` (and checks the top pill bar for `Reapply Filters`).
      5. Clicks `Apply Filters` (if enabled) or `Reapply Filters` (if mounted) and waits
         for full application quiescence so the reset state is committed to the backend.
    """
    await page.evaluate("window.__DARulesEngine.collapseAllOpenSubAccordionsInSidebar()")
    await asyncio.sleep(0.20)

    shell_now = await page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()") or {}
    footer_now = shell_now.get("footer_controls") or {}
    reset_btn = footer_now.get("reset_button")

    reset_clicked = False
    apply_clicked = False

    if reset_btn and reset_btn.get("uid") and not reset_btn.get("disabled"):
        reset_clicked = await click_by_uid(page, reset_btn["uid"])
        await wait_for_quiescence(page, settle_sec=0.50)

    # Re-query footer after clicking Reset in case Apply Filters became enabled
    shell_after_reset = await page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()") or {}
    footer_after = shell_after_reset.get("footer_controls") or {}
    apply_btn = footer_after.get("apply_filters_button")

    if apply_btn and apply_btn.get("uid") and not apply_btn.get("disabled"):
        apply_clicked = await click_by_uid(page, apply_btn["uid"])
        await wait_for_quiescence(page, settle_sec=0.65)
    else:
        # Check if `Reapply Filters` link is mounted in the Active Context Pill Bar
        pill_bar = await page.evaluate("window.__DARulesEngine.inspectActiveContextPillBar()") or {}
        reapply_act = next(
            (
                a
                for a in (pill_bar.get("toolbar_actions") or [])
                if "reapply" in str(a.get("label") or "").lower()
            ),
            None,
        )
        if reapply_act and reapply_act.get("uid"):
            apply_clicked = await click_by_uid(page, reapply_act["uid"])
            await wait_for_quiescence(page, settle_sec=0.65)

    if reset_clicked or apply_clicked:
        print(
            f"   🔄 [Global Filter Reset & Apply ({reason})]: "
            f"ResetClicked={reset_clicked} | ApplyClicked={apply_clicked}"
        )

    return {
        "reason": reason,
        "reset_clicked": reset_clicked,
        "apply_clicked": apply_clicked,
    }


async def set_level1_accordion_expanded_verified(page: Page, l1_label: str, want_expanded: bool) -> Dict[str, Any]:
    """
    Closed-Loop Level-1 Accordion State Setter:
    Re-queries the Level-1 accordion live by label, clicks its header/icon if
    `is_expanded !== want_expanded`, and verifies the post-click state in the DOM.
    """
    state = await page.evaluate(f"window.__DARulesEngine.inspectLevel1AccordionLive({json.dumps(l1_label)})") or {}
    if not state.get("found"):
        return {"found": False, "is_expanded": False}

    if bool(state.get("is_expanded")) == want_expanded:
        return state

    for target_uid in (state.get("header_uid"), state.get("icon_uid")):
        if not target_uid:
            continue
        await click_by_uid(page, target_uid)
        await wait_for_quiescence(page)
        after = await page.evaluate(f"window.__DARulesEngine.inspectLevel1AccordionLive({json.dumps(l1_label)})") or {}
        if bool(after.get("is_expanded")) == want_expanded:
            return after

    return await page.evaluate(f"window.__DARulesEngine.inspectLevel1AccordionLive({json.dumps(l1_label)})") or {}


async def set_sub_accordion_expanded_verified(
    page: Page,
    parent_label: str,
    sub_label: str,
    want_expanded: bool,
) -> Dict[str, Any]:
    """
    Closed-Loop Level-2 Sub-Accordion State Setter:
    Re-queries `<esp-filter-sub-accordion-v1>` live by `sub_label`, clicks the
    exact open/close target if `is_expanded !== want_expanded`, waits for any
    lazy-loaded options loader to finish, and verifies `is_expanded === want_expanded`.
    """
    state = await page.evaluate(
        f"window.__DARulesEngine.inspectSubAccordionLive({json.dumps(parent_label)}, {json.dumps(sub_label)})"
    ) or {}
    if not state.get("found"):
        return {"found": False, "is_expanded": False}

    if bool(state.get("is_expanded")) == want_expanded:
        return state

    primary_uid = state.get("open_target_uid") if want_expanded else state.get("close_target_uid")
    fallback_uid = state.get("header_uid") if primary_uid != state.get("header_uid") else state.get("sub_uid")

    for cand_uid in (primary_uid, fallback_uid):
        if not cand_uid:
            continue
        await click_by_uid(page, cand_uid)
        await wait_for_quiescence(page, settle_sec=0.30)
        after_final = await page.evaluate(
            f"window.__DARulesEngine.inspectSubAccordionLive({json.dumps(parent_label)}, {json.dumps(sub_label)})"
        ) or {}
        if bool(after_final.get("is_expanded")) == want_expanded:
            return after_final

    return await page.evaluate(
        f"window.__DARulesEngine.inspectSubAccordionLive({json.dumps(parent_label)}, {json.dumps(sub_label)})"
    ) or {}


async def set_checkbox_state_and_verify(page: Page, uid: str, want_checked: bool) -> bool:
    """
    Closed-Loop Checkbox Setter:
    Reads the live `.custom-checkbox-checked` / `.custom-checkbox-unchecked` state
    before and after clicking. Tries `box_uid`, `text_uid`, `uid`, and `wrapper_uid`
    until `checked == want_checked` is verified in the live DOM.
    """
    info = await page.evaluate(f"window.__DARulesEngine.inspectCheckboxStateByUid({json.dumps(uid)})") or {}
    if not info.get("found"):
        return False
    if bool(info.get("checked")) == want_checked:
        return True

    for target_uid in (info.get("box_uid"), info.get("text_uid"), uid, info.get("wrapper_uid")):
        if not target_uid:
            continue
        await click_by_uid(page, target_uid)
        await asyncio.sleep(0.30)
        after = await page.evaluate(f"window.__DARulesEngine.inspectCheckboxStateByUid({json.dumps(uid)})") or {}
        if bool(after.get("checked")) == want_checked:
            return True

    return False


async def run_exhaustive_global_filter_and_pill_audit(
    page: Page,
    shots_dir: Path,
) -> Dict[str, Any]:
    shots_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    control_registry: Dict[str, Dict[str, Any]] = {}
    newly_mounted_frontier_queue: List[Dict[str, Any]] = []

    def register_control(
        section_title: str,
        control_role: str,
        label: str,
        uid: Optional[str],
        bbox: Optional[Dict[str, Any]],
        locators: Optional[Dict[str, Any]],
        dom_containment_ancestors: Optional[List[str]] = None,
        already_verified_mechanics: Optional[List[str]] = None,
        current_state: Optional[Any] = None,
    ) -> str:
        cid = _make_control_id(section_title, control_role, label, dom_containment_ancestors)
        existing = control_registry.get(cid, {})
        merged_verified = list(
            set((existing.get("already_verified_mechanics") or []) + (already_verified_mechanics or []))
        )
        control_registry[cid] = {
            "control_id": cid,
            "section_title": section_title,
            "control_role": control_role,
            "label": label,
            "uid": uid,
            "bbox": bbox,
            "locators": locators,
            "dom_containment_ancestors": dom_containment_ancestors or [],
            "already_verified_mechanics": merged_verified,
            "current_state": current_state,
        }
        return cid

    report: Dict[str, Any] = {
        "component_title": "Global Filter Sidebar & Active Context Pill Bar",
        "initial_sidebar_state": {},
        "toggle_reachability_verified": False,
        "causal_reachability_chain": [],
        "active_pills_baseline": [],
        "active_toolbar_actions_baseline": [],
        "header_preset_modals": {},
        "search_and_scope_controls": {},
        "dimension_waterfalls": {},
        "footer_controls_and_split_apply": {},
        "law08_unaggregated_pill_stepping": {},
        "canonical_control_registry": control_registry,
        "newly_mounted_frontier_seed": newly_mounted_frontier_queue,
        "screenshots": [],
    }

    print("\n" + "═" * 94)
    print("🔬 STARTING INCREMENT 2: EXHAUSTIVE GLOBAL FILTER SIDEBAR & ACTIVE PILL BAR AUDIT (v8.1)")
    print("═" * 94)

    # -------------------------------------------------------------------------
    # STAGE 1: Empirical Open/Close Reachability (`span.zeb-filter`)
    # -------------------------------------------------------------------------
    init_state = await page.evaluate("window.__DARulesEngine.inspectGlobalFilterSidebarState()") or {}
    report["initial_sidebar_state"] = {
        "was_open_on_initial_load": bool(init_state.get("is_open")),
        "toggle_icon_visible": bool(init_state.get("toggle_icon_visible")),
        "toggle_icon_locators": init_state.get("toggle_icon_locators"),
    }

    if not init_state.get("is_open") and init_state.get("toggle_icon_uid"):
        print("🔓 [Stage 1/6] Global Filter Sidebar is CLOSED on load — clicking `span.zeb-filter` to open...")
        shot_before = shots_dir / "gf_01_sidebar_closed_before.jpg"
        await page.screenshot(path=str(shot_before), type="jpeg", quality=85)
        await click_by_uid(page, init_state["toggle_icon_uid"])
        await wait_for_quiescence(page)
        after_open = await page.evaluate("window.__DARulesEngine.inspectGlobalFilterSidebarState()") or {}
        report["toggle_reachability_verified"] = bool(after_open.get("is_open"))
        report["causal_reachability_chain"] = [
            {
                "step_index": 1,
                "action_type": "CLICK",
                "target_label": "Filter Sidebar Toggle Icon (span.zeb-filter)",
                "locators": init_state.get("toggle_icon_locators"),
                "postcondition": "Global Filter Sidebar (<esp-simple-side-filter-panel-v1>) is visible",
            }
        ]
    else:
        print("✅ [Stage 1/6] Global Filter Sidebar is ALREADY OPEN on load (Toggle reachability verified).")
        report["toggle_reachability_verified"] = True

    pill_baseline = await page.evaluate("window.__DARulesEngine.inspectActiveContextPillBar()") or {}
    report["active_pills_baseline"] = pill_baseline.get("pills", [])
    report["active_toolbar_actions_baseline"] = pill_baseline.get("toolbar_actions", [])

    for p in report["active_pills_baseline"]:
        register_control(
            section_title="Active Filter Summary Pill Bar",
            control_role="button_or_link",
            label=p["text"],
            uid=p.get("uid"),
            bbox=p.get("bbox"),
            locators=p.get("locators"),
            already_verified_mechanics=["BASELINE_READ"],
        )
    for ta in report["active_toolbar_actions_baseline"]:
        register_control(
            section_title="Active Filter Summary Pill Bar",
            control_role="button_or_link",
            label=ta["label"],
            uid=ta.get("uid"),
            bbox=ta.get("bbox"),
            locators=ta.get("locators"),
            already_verified_mechanics=[],
        )

    print(
        f"💊 [Pill Bar Baseline] Discovered {len(report['active_pills_baseline'])} Active Context Pill(s): "
        f"{[p['text'] for p in report['active_pills_baseline']]} | "
        f"Toolbar Actions: {[a['label'] for a in report['active_toolbar_actions_baseline']]}"
    )

    shell = await page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()") or {}
    if not shell.get("found"):
        print("⚠️ Global Filter Sidebar not found in DOM!")
        return report

    # -------------------------------------------------------------------------
    # STAGE 2: Header Preset Modals (`View` Saved Presets & `Save` Filter Modal)
    # -------------------------------------------------------------------------
    print("🗂️  [Stage 2/6] Probing Header Preset Modals (`View` Bookmark & `Save` Diskette)...")
    hdr_ctrls = shell.get("header_controls") or {}
    for key in ("view_saved_presets", "save_preset"):
        ctrl = hdr_ctrls.get(key)
        if not ctrl or not ctrl.get("uid"):
            continue
        register_control(
            section_title="Global Filter Sidebar",
            control_role="button_or_link",
            label=ctrl["label"],
            uid=ctrl["uid"],
            bbox=ctrl.get("bbox"),
            locators=ctrl.get("locators"),
            already_verified_mechanics=["OPEN_CLOSE_MODAL"],
        )
        before_dom = await page.evaluate("window.__DARulesEngine.snapshotVisibleDomState()")
        ok = await click_by_uid(page, ctrl["uid"])
        if ok:
            await wait_for_quiescence(page)
            diff = await page.evaluate(f"window.__DARulesEngine.diffFloatingOverlayOrModal({json.dumps(before_dom)})") or {"detected": False}
            if diff.get("detected"):
                await page.evaluate(
                    f"window.__DARulesEngine.renderPopupOverlay({json.dumps(ctrl.get('bbox'))}, {json.dumps(ctrl['label'])}, {json.dumps(diff['bbox'])}, {json.dumps(ctrl['label'])}, {json.dumps(diff.get('interactive_controls', []))})"
                )
                shot_p = shots_dir / f"gf_02_{key}_modal.jpg"
                await page.screenshot(path=str(shot_p), type="jpeg", quality=85)
                await page.evaluate("window.__DARulesEngine.clearOverlay()")
                diff["screenshot"] = f"shots/{shot_p.name}"
                report["screenshots"].append(diff["screenshot"])
                report["header_preset_modals"][key] = {
                    "trigger": ctrl,
                    "modal_audit": diff,
                }
                print(f"   📦 Header Trigger '{ctrl['label']}' revealed {diff['controls_count']} control(s): {diff.get('option_labels', [])[:8]}")
            closed = await page.evaluate("window.__DARulesEngine.closeOpenModalOrDropdown()")
            if not closed:
                await page.keyboard.press("Escape")
            await wait_for_quiescence(page)

    # -------------------------------------------------------------------------
    # STAGE 3: Search & Scope Controls (`Search In`, Search Input, Match List, Retain Selection)
    # -------------------------------------------------------------------------
    print("🔎 [Stage 3/6] Auditing `Search In` Scope Dropdown, `Match List` & `Retain Previous Selection`...")
    search_ctrls = shell.get("search_controls") or {}
    search_in = search_ctrls.get("search_in_dropdown")
    if search_in and search_in.get("uid"):
        before_si = await page.evaluate("window.__DARulesEngine.snapshotVisibleDomState()")
        if await click_by_uid(page, search_in["uid"]):
            await asyncio.sleep(0.35)
            si_diff = await page.evaluate(f"window.__DARulesEngine.diffFloatingOverlayOrModal({json.dumps(before_si)})") or {"detected": False}
            if si_diff.get("detected"):
                await page.evaluate(
                    f"window.__DARulesEngine.renderPopupOverlay({json.dumps(search_in.get('bbox'))}, {json.dumps(search_in.get('current_value', 'Scope'))}, {json.dumps(si_diff['bbox'])}, 'Search Scopes', {json.dumps(si_diff.get('interactive_controls', []))})"
                )
                shot_si = shots_dir / "gf_03_search_in_scopes.jpg"
                await page.screenshot(path=str(shot_si), type="jpeg", quality=85)
                await page.evaluate("window.__DARulesEngine.clearOverlay()")
                search_in["discovered_scopes"] = si_diff.get("option_labels", [])
                search_in["screenshot"] = f"shots/{shot_si.name}"
                report["screenshots"].append(search_in["screenshot"])
                print(f"   🎯 `Search In` Scope Options ({len(search_in['discovered_scopes'])}): {search_in['discovered_scopes']}")
            await click_by_uid(page, search_in["uid"])
            await asyncio.sleep(0.25)
        register_control(
            section_title="Global Filter Sidebar",
            control_role="dropdown",
            label=search_in.get("current_value") or "Search Scope",
            uid=search_in["uid"],
            bbox=search_in.get("bbox"),
            locators=search_in.get("locators"),
            already_verified_mechanics=["OPEN_CLOSE_DROPDOWN"],
            current_state={"discovered_options": search_in.get("discovered_scopes", [])},
        )

    s_inp = search_ctrls.get("search_input")
    if s_inp and s_inp.get("uid"):
        register_control(
            section_title="Global Filter Sidebar",
            control_role="input",
            label=s_inp.get("placeholder") or "Search Input",
            uid=s_inp["uid"],
            bbox=s_inp.get("bbox"),
            locators=s_inp.get("locators"),
            already_verified_mechanics=[],
        )

    m_tog = search_ctrls.get("match_list_toggle")
    if m_tog and m_tog.get("uid"):
        register_control(
            section_title="Global Filter Sidebar",
            control_role="checkbox_or_switch",
            label=m_tog.get("label") or "Match List",
            uid=m_tog["uid"],
            bbox=m_tog.get("bbox"),
            locators=m_tog.get("locators"),
            already_verified_mechanics=[],
            current_state=m_tog.get("checked"),
        )

    ret_cb = search_ctrls.get("retain_previous_selection")
    if ret_cb and ret_cb.get("uid"):
        register_control(
            section_title="Global Filter Sidebar",
            control_role="checkbox_or_switch",
            label=ret_cb.get("label") or "Retain Previous Selection",
            uid=ret_cb["uid"],
            bbox=ret_cb.get("bbox"),
            locators=ret_cb.get("locators"),
            already_verified_mechanics=[],
            current_state=ret_cb.get("checked"),
        )

    report["search_and_scope_controls"] = search_ctrls

    # -------------------------------------------------------------------------
    # STAGE 4: Stateful Dimension Tabs x Level-1 -> Level-2 -> Level-3 Waterfalls
    # -------------------------------------------------------------------------
    dim_tabs = shell.get("dimension_tabs") or []
    print(f"🌿 [Stage 4/6] Sweeping {len(dim_tabs)} Dimension Tab(s): {[d['label'] for d in dim_tabs]}...")

    for d_idx, d_tab in enumerate(dim_tabs, 1):
        d_label = d_tab["label"]
        register_control(
            section_title="Global Filter Sidebar",
            control_role="button_or_link",
            label=d_label,
            uid=d_tab["uid"],
            bbox=d_tab.get("bbox"),
            locators=d_tab.get("locators"),
            already_verified_mechanics=["ACTIVATE_TAB"],
        )

        # Always Reset & Apply Filters before moving to another Dimension Tab!
        if d_idx > 1:
            await reset_and_apply_global_filters_in_sidebar(
                page, reason=f"Before switching to Dimension '{d_label}'"
            )
            # Re-fetch dimension tab UID live in case Reset/Apply re-rendered the tab strip
            live_shell_for_tab = await page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()") or {}
            live_dim_tab = next(
                (
                    dt
                    for dt in (live_shell_for_tab.get("dimension_tabs") or [])
                    if dt.get("label") == d_label
                ),
                d_tab,
            )
            await click_by_uid(page, live_dim_tab["uid"])
            await wait_for_quiescence(page)
        elif not d_tab.get("is_selected"):
            await click_by_uid(page, d_tab["uid"])
            await wait_for_quiescence(page)

        fresh_shell = await page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()") or {}
        l1_accordions = fresh_shell.get("level_1_accordions") or []
        l1_labels = [a["label"] for a in l1_accordions]
        dim_waterfall_tree: List[Dict[str, Any]] = []

        print(f"   🗂️  [Dimension {d_idx}/{len(dim_tabs)}: '{d_label}'] Auditing {len(l1_labels)} Level-1 Accordion(s): {l1_labels}")

        for l1_label in l1_labels:
            await page.evaluate("window.__DARulesEngine.collapseAllOpenSubAccordionsInSidebar()")
            for other_l1 in l1_labels:
                if other_l1 != l1_label:
                    await set_level1_accordion_expanded_verified(page, other_l1, want_expanded=False)

            l1_live = await set_level1_accordion_expanded_verified(page, l1_label, want_expanded=True)
            l1_cid = register_control(
                section_title="Global Filter Sidebar",
                control_role="expandable",
                label=l1_label,
                uid=l1_live.get("header_uid"),
                bbox=l1_live.get("bbox"),
                locators=l1_live.get("locators"),
                dom_containment_ancestors=[],
                already_verified_mechanics=["EXPAND_COLLAPSE"],
                current_state=l1_live.get("is_expanded"),
            )

            l2_subs = await page.evaluate(
                f"window.__DARulesEngine.discoverLiveSubAccordionsInParent({json.dumps(l1_label)})"
            ) or []
            sub_labels = [s["label"] for s in l2_subs]
            print(f"      📂 Level-1 '{l1_label}' (Expanded={l1_live.get('is_expanded')}) -> Discovered {len(sub_labels)} Level-2 Sub-Accordion(s): {sub_labels}")

            l2_audited_list: List[Dict[str, Any]] = []
            for s_idx, s_label in enumerate(sub_labels, 1):
                sub_open_state = await set_sub_accordion_expanded_verified(
                    page, l1_label, s_label, want_expanded=True
                )
                l2_cid = register_control(
                    section_title="Global Filter Sidebar",
                    control_role="expandable",
                    label=s_label,
                    uid=sub_open_state.get("header_uid"),
                    bbox=sub_open_state.get("bbox"),
                    locators=sub_open_state.get("locators"),
                    dom_containment_ancestors=[l1_cid],
                    already_verified_mechanics=["EXPAND_COLLAPSE"],
                    current_state=sub_open_state.get("is_expanded"),
                )

                opts_res = await page.evaluate(
                    f"window.__DARulesEngine.extractCleanSubAccordionOptions({json.dumps(l1_label)}, {json.dumps(s_label)})"
                ) or {"detected": False}

                for opt_ctrl in (opts_res.get("interactive_controls") or [])[:6]:
                    register_control(
                        section_title="Global Filter Sidebar",
                        control_role="checkbox_or_switch" if opt_ctrl.get("role") == "checkbox" else "input",
                        label=opt_ctrl["label"],
                        uid=opt_ctrl.get("uid"),
                        bbox=(opt_ctrl.get("locators") or {}).get("bounding_box"),
                        locators=opt_ctrl.get("locators"),
                        dom_containment_ancestors=[l1_cid, l2_cid],
                        already_verified_mechanics=[],
                        current_state=opt_ctrl.get("checked"),
                    )

                shot_l2_name = None
                if opts_res.get("detected"):
                    safe_lbl = re.sub(r"[^a-zA-Z0-9]+", "_", f"{d_label}_{l1_label}_{s_label}")[:32]
                    shot_l2 = shots_dir / f"gf_04_wf_{safe_lbl}.jpg"
                    await page.evaluate(
                        f"window.__DARulesEngine.renderPopupOverlay({json.dumps(sub_open_state.get('bbox'))}, {json.dumps(s_label)}, {json.dumps(opts_res['bbox'])}, {json.dumps(f'{d_label} > {l1_label} > {s_label}')}, {json.dumps(opts_res.get('interactive_controls', []))})"
                    )
                    await page.screenshot(path=str(shot_l2), type="jpeg", quality=84)
                    await page.evaluate("window.__DARulesEngine.clearOverlay()")
                    shot_l2_name = f"shots/{shot_l2.name}"
                    report["screenshots"].append(shot_l2_name)

                print(
                    f"         🌿 [{s_idx}/{len(sub_labels)}] '{d_label} ▸ {l1_label} ▸ {s_label}' -> "
                    f"{opts_res.get('total_options_count', 0)} option(s) "
                    f"(Select All={opts_res.get('has_select_all')}, Search={opts_res.get('has_search_box')}): "
                    f"{(opts_res.get('sample_options') or [])[:5]}"
                )

                l2_audited_list.append({
                    "sub_accordion_label": s_label,
                    "control_id": l2_cid,
                    "verbatim_header": sub_open_state.get("verbatim_header"),
                    "locators": sub_open_state.get("locators"),
                    "total_options_count": opts_res.get("total_options_count", 0),
                    "has_select_all": opts_res.get("has_select_all", False),
                    "has_search_box": opts_res.get("has_search_box", False),
                    "sample_options": opts_res.get("sample_options", []),
                    "level_3_controls": opts_res.get("interactive_controls", []),
                    "screenshot": shot_l2_name,
                    "ancestor_reachability_chain": [
                        {"step": 1, "action": "ACTIVATE_DIMENSION_TAB", "label": d_label, "locators": d_tab.get("locators")},
                        {"step": 2, "action": "EXPAND_LEVEL_1_ACCORDION", "label": l1_label, "control_id": l1_cid, "locators": l1_live.get("locators")},
                        {"step": 3, "action": "EXPAND_LEVEL_2_SUB_ACCORDION", "label": s_label, "control_id": l2_cid, "locators": sub_open_state.get("locators")},
                    ],
                })

                await set_sub_accordion_expanded_verified(page, l1_label, s_label, want_expanded=False)

            dim_waterfall_tree.append({
                "level_1_label": l1_label,
                "control_id": l1_cid,
                "locators": l1_live.get("locators"),
                "level_2_sub_accordions": l2_audited_list,
            })

        report["dimension_waterfalls"][d_label] = dim_waterfall_tree

    if len(dim_tabs) > 1:
        await reset_and_apply_global_filters_in_sidebar(
            page, reason=f"Before returning to first Dimension '{dim_tabs[0]['label']}'"
        )
        live_shell_return = await page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()") or {}
        first_dt = next(
            (
                dt
                for dt in (live_shell_return.get("dimension_tabs") or [])
                if dt.get("label") == dim_tabs[0]["label"]
            ),
            dim_tabs[0],
        )
        await click_by_uid(page, first_dt["uid"])
        await wait_for_quiescence(page)

    # -------------------------------------------------------------------------
    # STAGE 5: Footer Controls & Split-Apply Caret Cross-Tab Menu
    # -------------------------------------------------------------------------
    print("📐 [Stage 5/6] Auditing Footer Controls & `Split-Apply Caret (▾)` Cross-Tab Menu...")
    footer = (await page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()") or {}).get("footer_controls") or {}
    agg_ctrl = footer.get("aggregate_values_checkbox")
    if agg_ctrl and agg_ctrl.get("uid"):
        register_control(
            section_title="Global Filter Sidebar",
            control_role="checkbox_or_switch",
            label=agg_ctrl["label"],
            uid=agg_ctrl["uid"],
            bbox=agg_ctrl.get("bbox"),
            locators=agg_ctrl.get("locators"),
            already_verified_mechanics=[],
            current_state=agg_ctrl.get("checked"),
        )
    rst_ctrl = footer.get("reset_button")
    if rst_ctrl and rst_ctrl.get("uid"):
        register_control(
            section_title="Global Filter Sidebar",
            control_role="button_or_link",
            label=rst_ctrl["label"],
            uid=rst_ctrl["uid"],
            bbox=rst_ctrl.get("bbox"),
            locators=rst_ctrl.get("locators"),
            already_verified_mechanics=[],
        )
    app_ctrl = footer.get("apply_filters_button")
    if app_ctrl and app_ctrl.get("uid"):
        register_control(
            section_title="Global Filter Sidebar",
            control_role="button_or_link",
            label=app_ctrl["label"],
            uid=app_ctrl["uid"],
            bbox=app_ctrl.get("bbox"),
            locators=app_ctrl.get("locators"),
            already_verified_mechanics=[],
        )

    caret = footer.get("split_dropdown_caret")
    if caret and caret.get("uid") and not caret.get("disabled"):
        before_ct = await page.evaluate("window.__DARulesEngine.snapshotVisibleDomState()")
        if await click_by_uid(page, caret["uid"]):
            await asyncio.sleep(0.35)
            ct_diff = await page.evaluate(f"window.__DARulesEngine.diffFloatingOverlayOrModal({json.dumps(before_ct)})") or {"detected": False}
            if ct_diff.get("detected"):
                await page.evaluate(
                    f"window.__DARulesEngine.renderPopupOverlay({json.dumps(caret.get('bbox'))}, {json.dumps(caret['label'])}, {json.dumps(ct_diff['bbox'])}, 'Cross-Tab Targets', {json.dumps(ct_diff.get('interactive_controls', []))})"
                )
                shot_ct = shots_dir / "gf_05_split_apply_menu.jpg"
                await page.screenshot(path=str(shot_ct), type="jpeg", quality=85)
                await page.evaluate("window.__DARulesEngine.clearOverlay()")
                caret["target_workspace_tabs"] = ct_diff.get("option_labels", [])
                caret["screenshot"] = f"shots/{shot_ct.name}"
                report["screenshots"].append(caret["screenshot"])
                print(f"   🚀 Split-Apply Caret Target Views ({len(caret['target_workspace_tabs'])}): {caret['target_workspace_tabs']}")
            await click_by_uid(page, caret["uid"])
            await asyncio.sleep(0.25)
        register_control(
            section_title="Global Filter Sidebar",
            control_role="dropdown",
            label=caret["label"],
            uid=caret["uid"],
            bbox=caret.get("bbox"),
            locators=caret.get("locators"),
            already_verified_mechanics=["OPEN_CLOSE_DROPDOWN"],
            current_state={"target_views": caret.get("target_workspace_tabs", [])},
        )
    report["footer_controls_and_split_apply"] = footer

    # -------------------------------------------------------------------------
    # STAGE 6: Live `LAW_08` Unaggregated Multi-Select Pill `< / >` Chevron Probe
    # -------------------------------------------------------------------------
    print("🧪 [Stage 6/6] Probing `LAW_08` (Unaggregated Multi-Select Pill `< / >` Chevron Stepping)...")
    law08_result: Dict[str, Any] = {"executed": False}
    first_dim_label = dim_tabs[0]["label"] if dim_tabs else None
    first_dim_tree = report["dimension_waterfalls"].get(first_dim_label, []) if first_dim_label else []

    if first_dim_tree and first_dim_tree[0].get("level_2_sub_accordions"):
        l1_first_node = first_dim_tree[0]
        l2_first_node = l1_first_node["level_2_sub_accordions"][0]
        l1_first_label = l1_first_node["level_1_label"]
        l2_first_label = l2_first_node["sub_accordion_label"]
        l1_first_cid = l1_first_node["control_id"]
        l2_first_cid = l2_first_node["control_id"]

        await set_level1_accordion_expanded_verified(page, l1_first_label, want_expanded=True)
        await set_sub_accordion_expanded_verified(page, l1_first_label, l2_first_label, want_expanded=True)

        live_opts = await page.evaluate(
            f"window.__DARulesEngine.extractCleanSubAccordionOptions({json.dumps(l1_first_label)}, {json.dumps(l2_first_label)})"
        ) or {}
        master_toggle_ctrl = live_opts.get("master_toggle_control")

        master_cid = None
        if master_toggle_ctrl and master_toggle_ctrl.get("uid"):
            master_cid = register_control(
                section_title="Global Filter Sidebar",
                control_role="checkbox_or_switch",
                label=master_toggle_ctrl["label"],
                uid=master_toggle_ctrl["uid"],
                bbox=(master_toggle_ctrl.get("locators") or {}).get("bounding_box"),
                locators=master_toggle_ctrl.get("locators"),
                dom_containment_ancestors=[l1_first_cid, l2_first_cid],
            )
            await set_checkbox_state_and_verify(page, master_toggle_ctrl["uid"], want_checked=False)
            await asyncio.sleep(0.25)

        live_opts = await page.evaluate(
            f"window.__DARulesEngine.extractCleanSubAccordionOptions({json.dumps(l1_first_label)}, {json.dumps(l2_first_label)})"
        ) or {}
        checkbox_ctrls = [
            c for c in (live_opts.get("interactive_controls") or [])
            if c.get("role") == "checkbox" and not c.get("is_master_toggle_candidate")
        ]

        if len(checkbox_ctrls) >= 2:
            opt1, opt2 = checkbox_ctrls[0], checkbox_ctrls[1]
            opt1_cid = register_control(
                section_title="Global Filter Sidebar",
                control_role="checkbox_or_switch",
                label=opt1["label"],
                uid=opt1["uid"],
                bbox=(opt1.get("locators") or {}).get("bounding_box"),
                locators=opt1.get("locators"),
                dom_containment_ancestors=[l1_first_cid, l2_first_cid],
            )
            opt2_cid = register_control(
                section_title="Global Filter Sidebar",
                control_role="checkbox_or_switch",
                label=opt2["label"],
                uid=opt2["uid"],
                bbox=(opt2.get("locators") or {}).get("bounding_box"),
                locators=opt2.get("locators"),
                dom_containment_ancestors=[l1_first_cid, l2_first_cid],
            )

            opt1_verified = await set_checkbox_state_and_verify(page, opt1["uid"], want_checked=True)
            opt2_verified = await set_checkbox_state_and_verify(page, opt2["uid"], want_checked=True)

            fresh_footer = (await page.evaluate("window.__DARulesEngine.extractGlobalFilterShellControls()") or {}).get("footer_controls") or {}
            agg_cb = fresh_footer.get("aggregate_values_checkbox")
            apply_btn = fresh_footer.get("apply_filters_button")

            agg_unchecked_verified = False
            agg_cid = None
            if agg_cb and agg_cb.get("uid"):
                agg_cid = register_control(
                    section_title="Global Filter Sidebar",
                    control_role="checkbox_or_switch",
                    label=agg_cb["label"],
                    uid=agg_cb["uid"],
                    bbox=agg_cb.get("bbox"),
                    locators=agg_cb.get("locators"),
                )
                agg_unchecked_verified = await set_checkbox_state_and_verify(page, agg_cb["uid"], want_checked=False)

            apply_cid = None
            if apply_btn and apply_btn.get("uid"):
                apply_cid = register_control(
                    section_title="Global Filter Sidebar",
                    control_role="button_or_link",
                    label=apply_btn["label"],
                    uid=apply_btn["uid"],
                    bbox=apply_btn.get("bbox"),
                    locators=apply_btn.get("locators"),
                )

            print(
                f"   🔎 [Pre-Apply State Verified] '{opt1['label']}' Checked={opt1_verified} | "
                f"'{opt2['label']}' Checked={opt2_verified} | "
                f"`{agg_cb.get('label') if agg_cb else 'Aggregate'}` Unchecked={agg_unchecked_verified}"
            )

            if apply_btn and apply_btn.get("uid"):
                before_commit_snap = await page.evaluate("window.__DARulesEngine.snapshotFullPageInteractiveState()")
                await click_by_uid(page, apply_btn["uid"])
                await wait_for_quiescence(page, settle_sec=0.65)
                commit_diff = await page.evaluate(
                    f"window.__DARulesEngine.diffFullPageInteractiveState({json.dumps(before_commit_snap)})"
                ) or {}

                pill_after = await page.evaluate("window.__DARulesEngine.inspectActiveContextPillBar()") or {}
                shot_law08 = shots_dir / "gf_06_law08_unaggregated_pills.jpg"
                await page.screenshot(path=str(shot_law08), type="jpeg", quality=85)
                report["screenshots"].append(f"shots/{shot_law08.name}")

                birth_spine: List[Dict[str, Any]] = []
                if master_cid and opt1_cid and opt2_cid:
                    birth_spine.append({
                        "unit_id": "U1_SELECT_OPTIONS",
                        "description": f"Uncheck master toggle and select '{opt1['label']}' + '{opt2['label']}' inside '{l2_first_label}'",
                        "dom_containment_ancestors": [l1_first_cid, l2_first_cid],
                        "steps": [
                            {"control_id": master_cid, "primitive_op": "SET_BOOLEAN_STATE", "desired_boolean_state": False},
                            {"control_id": opt1_cid, "primitive_op": "SET_BOOLEAN_STATE", "desired_boolean_state": True},
                            {"control_id": opt2_cid, "primitive_op": "SET_BOOLEAN_STATE", "desired_boolean_state": True},
                        ],
                    })
                if agg_cid:
                    birth_spine.append({
                        "unit_id": "U2_UNCHECK_AGGREGATE",
                        "description": f"Set '{agg_cb['label']}' to False",
                        "dom_containment_ancestors": [],
                        "steps": [
                            {"control_id": agg_cid, "primitive_op": "SET_BOOLEAN_STATE", "desired_boolean_state": False},
                        ],
                    })
                if apply_cid:
                    birth_spine.append({
                        "unit_id": "U3_CLICK_COMMIT",
                        "description": f"Click '{apply_btn['label']}'",
                        "dom_containment_ancestors": [],
                        "steps": [
                            {"control_id": apply_cid, "primitive_op": "CLICK"},
                        ],
                    })

                for new_ctrl in commit_diff.get("newly_mounted_persistent_controls") or []:
                    new_cid = register_control(
                        section_title=new_ctrl["section_title"],
                        control_role=new_ctrl["control_role"],
                        label=new_ctrl["label"],
                        uid=new_ctrl["uid"],
                        bbox=new_ctrl["bbox"],
                        locators=new_ctrl["locators"],
                        dom_containment_ancestors=[],
                    )
                    newly_mounted_frontier_queue.append({
                        "control_id": new_cid,
                        "section_title": new_ctrl["section_title"],
                        "control_role": new_ctrl["control_role"],
                        "label": new_ctrl["label"],
                        "bbox": new_ctrl["bbox"],
                        "locators": new_ctrl["locators"],
                        "causal_birth_trace": birth_spine,
                    })

                pills_after_list = pill_after.get("pills", [])
                toolbar_actions_after = pill_after.get("toolbar_actions", [])

                stepping_pill = next(
                    (p for p in pills_after_list if p.get("has_right_chevron") or p.get("has_left_chevron") or "+" in p.get("text", "")),
                    pills_after_list[0] if pills_after_list else None,
                )

                stepped_text_after_chevron = None
                if stepping_pill and stepping_pill.get("right_chevron_uid"):
                    chev_cid = register_control(
                        section_title="Active Filter Summary Pill Bar",
                        control_role="button_or_link",
                        label="Pill Right Stepper Chevron (>)",
                        uid=stepping_pill["right_chevron_uid"],
                        bbox=stepping_pill.get("right_chevron_bbox"),
                        locators=stepping_pill.get("right_chevron_locators"),
                    )
                    newly_mounted_frontier_queue.append({
                        "control_id": chev_cid,
                        "section_title": "Active Filter Summary Pill Bar",
                        "control_role": "button_or_link",
                        "label": "Pill Right Stepper Chevron (>)",
                        "bbox": stepping_pill.get("right_chevron_bbox"),
                        "locators": stepping_pill.get("right_chevron_locators"),
                        "causal_birth_trace": birth_spine,
                    })
                    await click_by_uid(page, stepping_pill["right_chevron_uid"])
                    await wait_for_quiescence(page, settle_sec=0.65)
                    pill_stepped = await page.evaluate("window.__DARulesEngine.inspectActiveContextPillBar()") or {}
                    stepped_text_after_chevron = [p["text"] for p in pill_stepped.get("pills", [])]

                law08_result = {
                    "executed": True,
                    "selected_entities": [opt1["label"], opt2["label"]],
                    "opt1_checked_verified": opt1_verified,
                    "opt2_checked_verified": opt2_verified,
                    "aggregate_values_unchecked_verified": agg_unchecked_verified,
                    "pills_after_unaggregated_apply": pills_after_list,
                    "toolbar_actions_mounted_after_apply": toolbar_actions_after,
                    "stepped_pill_text_after_right_chevron": stepped_text_after_chevron,
                    "screenshot": f"shots/{shot_law08.name}",
                }
                print(
                    f"   ✅ `LAW_08` Probed: Selected [{opt1['label']}, {opt2['label']}] -> "
                    f"Active Pills: {[p['text'] for p in pills_after_list]} | "
                    f"Mounted Toolbar Links: {[a['label'] for a in toolbar_actions_after]}"
                )

                await reset_and_apply_global_filters_in_sidebar(
                    page, reason="Restore Global Filter & Active Context Pills after Stage 6 LAW_08"
                )

        await set_sub_accordion_expanded_verified(page, l1_first_label, l2_first_label, want_expanded=False)

    report["law08_unaggregated_pill_stepping"] = law08_result
    report["elapsed_sec"] = round(time.time() - t0, 1)

    print("═" * 94)
    print(f"🎉 INCREMENT 2 GLOBAL FILTER & PILL BAR AUDIT COMPLETE IN {report['elapsed_sec']}s!")
    print("═" * 94 + "\n")
    return report


async def run_agent2_global_filter_supervisor(
    audit_report: Dict[str, Any],
    shots_dir: Path,
    universal_kb_path: Path = Path("./Config/Demand_Analysis/da_universal.json"),
) -> Optional[Dict[str, Any]]:
    if not os.getenv("OPENAI_API_KEY"):
        print("ℹ️ OPENAI_API_KEY not set — skipping Agent 2 LLM supervision pass.")
        return None

    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI

    model_name = os.getenv("DA_ANALYST_MODEL", "gpt-5")
    is_reasoning = any(model_name.lower().startswith(p) for p in ("gpt-5", "o1", "o3", "o4"))
    llm_kwargs: Dict[str, Any] = {"model": model_name, "temperature": 1 if is_reasoning else 0}
    if is_reasoning:
        llm_kwargs["reasoning_effort"] = "medium"

    llm = ChatOpenAI(**llm_kwargs).with_structured_output(SupervisedGlobalFilterAuditVerdict, strict=True)

    kb_slice = {}
    if universal_kb_path.exists():
        try:
            full_kb = json.loads(universal_kb_path.read_text(encoding="utf-8"))
            domains = (
                full_kb.get("2_exhaustive_behavioral_mechanics_by_domain")
                or full_kb.get("1_exhaustive_behavioral_mechanics_by_domain")
                or {}
            )
            kb_slice = {
                k: v for k, v in domains.items()
                if any(tag in k for tag in ("GLOBAL_FILTER", "PRESETS", "AGGREGATE_VALUES"))
            }
        except Exception:
            pass

    compact_for_agent2 = {
        k: v for k, v in audit_report.items()
        if k not in ("canonical_control_registry", "newly_mounted_frontier_seed")
    }

    content_blocks: List[Dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "### DETERMINISTIC AUDIT REPORT\n"
                f"{json.dumps(compact_for_agent2, indent=2)[:18000]}\n\n"
                "### APPLICABLE UNIVERSAL KB RULES\n"
                f"{json.dumps(kb_slice, indent=2)[:10000]}"
            ),
        }
    ]

    for rel_shot in (audit_report.get("screenshots") or [])[:4]:
        shot_file = shots_dir.parent / rel_shot
        if shot_file.exists():
            b64 = base64.b64encode(shot_file.read_bytes()).decode("utf-8")
            content_blocks.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"},
            })

    print(f"🧠 [Agent 2: KnownFeatureSupervisorAgent] Supervising audit with `{model_name}`...")
    res: SupervisedGlobalFilterAuditVerdict = await llm.ainvoke([
        SystemMessage(
            content=(
                "You are Agent 2 (Known-Feature Supervisor).\n"
                "Verify the harvested UI component structure, modals, hierarchical containers, action controls, "
                "and state transitions against the Universal KB and attached screenshots."
            )
        ),
        HumanMessage(content=content_blocks),
    ])
    verdict = res.model_dump()
    audit_report["agent2_supervision_verdict"] = verdict
    print("📋 [Agent 2 Supervision Summary]:")
    print(json.dumps(verdict, indent=2))
    return verdict


class GlobalFilterAndPillBarAuditor:
    """Wrapper class for `test2_globalfilters.py`."""

    def __init__(self, page: Page, shots_dir: Path) -> None:
        self.page = page
        self.shots_dir = shots_dir

    async def run_full_audit(self, run_agent2: bool = False) -> Dict[str, Any]:
        report = await run_exhaustive_global_filter_and_pill_audit(self.page, self.shots_dir)
        if run_agent2:
            await run_agent2_global_filter_supervisor(report, self.shots_dir)
        return report

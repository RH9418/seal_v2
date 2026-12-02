"""
SEAL v2 — harvester/layer2_complex_filter_scope_auditor.py (Increment 3B — Layer 2 v2.5)
========================================================================================
Enhancements in v2.5:
  1. UNIVERSAL DOWNLOAD SCANNER ON APPLY / DOWNLOAD (`_build_export_or_headless_graphql_delta`):
     - On the Export tab (such as WBA / Shopbop), the button is labeled `Apply` (or `Download`)
       and there are 0 on-screen grids (`Target Grids=[]`). Clicking `Apply` either triggers a
       browser file download (`.csv` / `.xlsx`), fires an export GraphQL query, or triggers a
       row-limit / validation toast (`Error : Current selection size exceeds...`).
     - Previously, `if apply_btn:` ran standard UI-grid diffing and never entered the download
       scanner, causing `NO_DIRECT_GRIDS_IMPACTED`!
     - Now, the auditor attaches a continuous `page.on("download")` listener AND detects whenever
       a card has 0 on-screen grids (or is an Export workbench). When clicking `Apply` or `Download`,
       it actively scans for browser downloads, parses any downloaded `.csv` / `.xlsx` file on disk,
       captures any export GraphQL payload (`graphql_operations_captured`), and inspects `<esp-toast>`
       notifications!
  2. STRICT TWO-PHASE EXECUTION ORDER PRESERVED:
     - Phase 1: Audits Pre-Trigger Root Complex Filters before clicking any master grid row.
     - Phase 2: Triggers the master grid row and audits newly mounted Post-Trigger Downstream Filters.
========================================================================================
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from playwright.async_api import Download, Page

from agents.schemas.layer2_complex_filter_schema import (
    PlannedFilterExperiment,
    PlannedSlicerSelection,
)
from harvester.graphql_network_oracle import CapturedGraphQLOperation, GraphQLNetworkOracle
from harvester.layer1_topology_and_trigger_dag import (
    Layer1TopologyAndTriggerDAGEngine,
    click_by_uid_with_retry,
    ensure_global_filter_collapsed,
    wait_for_network_and_dom_quiescence,
)
from harvester.layer2_grid_diff_engine import Layer2GridDiffEngine


class Layer2ComplexFilterScopeAuditor:
    def __init__(
        self,
        page: Page,
        oracle: GraphQLNetworkOracle,
        shots_dir: Path,
        layer1_report: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.page = page
        self.oracle = oracle
        self.shots_dir = shots_dir
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir = self.shots_dir.parent / "downloads"
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        self.oracle.attach()
        self.layer1_report = layer1_report or {}
        self.layer1_helper = Layer1TopologyAndTriggerDAGEngine(
            page=page, oracle=oracle, shots_dir=shots_dir
        )
        # Continuous download queue so no download is ever missed whether triggered by Apply or Download
        self._captured_downloads: List[Download] = []
        self.page.on("download", self._on_download_event)

    def _on_download_event(self, download: Download) -> None:
        self._captured_downloads.append(download)

    # --------------------------------------------------------------------------
    # 1. CLOSED-LOOP DROPDOWN OPENER & CLOSER (MATCHES `.dropdown-options`)
    # --------------------------------------------------------------------------
    async def _open_slicer_dropdown_verified(
        self,
        slicer: Dict[str, Any],
    ) -> Dict[str, Any]:
        root_uid = slicer.get("root_uid")

        already = await self.page.evaluate(
            f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
        ) or {}
        if already.get("is_open") and already.get("options_count", 0) > 0:
            return already

        target_attempts = [
            ("TOGGLE_UID", slicer.get("uid"), slicer.get("bbox")),
            ("BUTTON_UID", slicer.get("button_uid"), slicer.get("bbox")),
            ("CARET_UID", slicer.get("caret_uid"), slicer.get("caret_bbox")),
            ("ANGULAR_NATIVE_OPEN", None, None),
        ]

        for strat_name, cand_uid, cand_bbox in target_attempts:
            if strat_name == "ANGULAR_NATIVE_OPEN":
                await self.page.evaluate(
                    f"window.__DALayer2Engine.triggerNativeDropdownOpen({json.dumps(root_uid)}, {json.dumps(slicer.get('uid'))}, {json.dumps(slicer.get('caret_uid'))})"
                )
            elif cand_uid:
                await click_by_uid_with_retry(
                    self.page, cand_uid, bbox=cand_bbox, max_attempts=1
                )
            else:
                continue

            for _ in range(5):
                await asyncio.sleep(0.22)
                dd_info = await self.page.evaluate(
                    f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
                ) or {"is_open": False}
                if dd_info.get("is_open") and (
                    dd_info.get("options_count", 0) > 0 or dd_info.get("has_search_input")
                ):
                    return dd_info

        return await self.page.evaluate(
            f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
        ) or {"is_open": False, "options_count": 0, "options": []}

    async def _close_slicer_dropdown_if_open(self, slicer: Dict[str, Any]) -> None:
        root_uid = slicer.get("root_uid")
        dd_info = await self.page.evaluate(
            f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
        ) or {}
        if not dd_info.get("is_open"):
            return

        await click_by_uid_with_retry(
            self.page, slicer.get("uid"), bbox=slicer.get("bbox"), max_attempts=1
        )
        await asyncio.sleep(0.22)

        still_open = await self.page.evaluate(
            f"window.__DALayer2Engine.inspectOpenDropdownOptionsLive({json.dumps(root_uid)})"
        ) or {}
        if still_open.get("is_open"):
            await self.page.keyboard.press("Escape")
            await asyncio.sleep(0.20)

    # --------------------------------------------------------------------------
    # 2. LAYER 1 CAUSAL DAG HELPERS
    # --------------------------------------------------------------------------
    def _get_downstream_cascaded_grids_from_dag(
        self,
        tab_label: str,
        direct_grid_titles: List[str],
    ) -> List[str]:
        l1_tabs = self.layer1_report.get("tabs_audited") or {}
        l1_tab_data = l1_tabs.get(tab_label) or {}
        edges = l1_tab_data.get("grid_to_grid_causal_dag_edges") or []

        cascaded: List[str] = []
        queue = list(direct_grid_titles)
        visited = set(direct_grid_titles)

        while queue:
            curr = queue.pop(0)
            for e in edges:
                if e.get("upstream_driver_grid") == curr:
                    child = (
                        e.get("downstream_target_entity")
                        if e.get("downstream_archetype")
                        in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID")
                        else None
                    )
                    if child and child not in visited:
                        visited.add(child)
                        cascaded.append(child)
                        queue.append(child)
        return cascaded

    # --------------------------------------------------------------------------
    # 3. INVENTORY A SINGLE COMPLEX FILTER CARD
    # --------------------------------------------------------------------------
    async def _inventory_complex_filter_card(
        self,
        card_info: Dict[str, Any],
        tab_label: str,
        is_pre_trigger: bool,
    ) -> Dict[str, Any]:
        card_title = card_info["title"]
        slicers_audited: List[Dict[str, Any]] = []

        print(
            f"   🗂️  [Complex Filter Inventory] Card `{card_title}` "
            f"({'PHASE 1: PRE-TRIGGER ROOT' if is_pre_trigger else 'PHASE 2: POST-TRIGGER DOWNSTREAM'}) — "
            f"{len(card_info.get('slicers') or [])} Slicer(s): {card_info.get('field_labels')}"
        )

        for sl in card_info.get("slicers") or []:
            f_label = sl["field_label"]
            s_kind = sl["slicer_kind"]
            s_uid = sl["uid"]

            if sl.get("disabled"):
                slicers_audited.append(
                    {
                        **sl,
                        "audit_status": "DISABLED_SLICER",
                        "options_count": 0,
                        "option_labels": [],
                    }
                )
                continue

            if s_kind == "CALENDAR_DATE_RANGE_TRIGGER":
                if await click_by_uid_with_retry(
                    self.page, s_uid, bbox=sl.get("bbox"), max_attempts=2
                ):
                    await asyncio.sleep(0.45)
                    cal_info = await self.page.evaluate(
                        "window.__DALayer2Engine.inspectCalendarModalLive()"
                    ) or {"is_open": False}
                    if cal_info.get("is_open"):
                        safe_c = re.sub(
                            r"[^a-zA-Z0-9]+", "_", f"{tab_label}_{card_title}_{f_label}"
                        )[:36]
                        shot_cal = self.shots_dir / f"l2_cal_{safe_c}.jpg"
                        await self.page.screenshot(path=str(shot_cal), type="jpeg", quality=85)
                        cal_info["screenshot"] = f"shots/{shot_cal.name}"
                        print(
                            f"      📅 Calendar Slicer `{f_label}` ({cal_info.get('picker_type')}): "
                            f"Months={cal_info.get('displayed_months')} | "
                            f"Selected Days={cal_info.get('selected_day_numbers')} | "
                            f"Selectable Days={cal_info.get('selectable_days_count')} | "
                            f"Disabled Boundary Days={cal_info.get('disabled_boundary_dates_count')} | "
                            f"PrevMonthDisabled={cal_info.get('prev_month_disabled')}"
                        )
                        if cal_info.get("cancel_button_uid"):
                            await click_by_uid_with_retry(
                                self.page, cal_info["cancel_button_uid"], max_attempts=2
                            )
                        else:
                            await self.page.keyboard.press("Escape")
                            await self.page.mouse.click(20, 120)
                        await asyncio.sleep(0.30)
                    slicers_audited.append(
                        {
                            **sl,
                            "calendar_modal_audit": cal_info,
                            "options_count": cal_info.get("selectable_days_count", 0),
                            "option_labels": cal_info.get("selectable_days_sample", []),
                        }
                    )
                continue

            dd_info = await self._open_slicer_dropdown_verified(sl)
            if dd_info.get("is_open"):
                print(
                    f"      🔽 Slicer `{f_label}` ({dd_info.get('selection_mode')}, "
                    f"Search={dd_info.get('has_search_input')}, Current=`{sl.get('current_selected_text')}`): "
                    f"{dd_info.get('options_count')} option(s) -> {(dd_info.get('option_labels') or [])[:8]}"
                )
                await self._close_slicer_dropdown_if_open(sl)
            else:
                print(
                    f"      ⚠️ Slicer `{f_label}` did not reveal dropdown options "
                    f"(Current=`{sl.get('current_selected_text')}`)."
                )

            slicers_audited.append(
                {
                    **sl,
                    "selection_mode": dd_info.get("selection_mode", "SINGLE_SELECT_OPTION"),
                    "has_search_input": dd_info.get("has_search_input", False),
                    "options_count": dd_info.get("options_count", 0),
                    "option_labels": dd_info.get("option_labels", []),
                    "currently_selected_options": dd_info.get("currently_selected_options", []),
                }
            )

        return {
            **card_info,
            "lifecycle_stage": (
                "PRE_TRIGGER_ROOT_FILTER" if is_pre_trigger else "POST_TRIGGER_DOWNSTREAM_FILTER"
            ),
            "slicers": slicers_audited,
        }

    # --------------------------------------------------------------------------
    # 4. UNIVERSAL DOWNLOAD SCANNER, FILE PARSER & TOAST/GRAPHQL INSPECTOR
    # --------------------------------------------------------------------------
    async def _inspect_toast_messages_live(self) -> List[str]:
        try:
            return await self.page.evaluate(
                """() => {
                    const toasts = Array.from(document.querySelectorAll(
                        "esp-toast, .toast-container, .toast, .toast-message, [role='alert'], .alert, .sn-content, .notifier__notification"
                    ));
                    const msgs = [];
                    for (const t of toasts) {
                        const s = window.getComputedStyle(t);
                        if (s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity) > 0) {
                            const txt = (t.innerText || t.textContent || '').replace(/\\s+/g, ' ').trim();
                            if (txt && txt.length >= 3) msgs.push(txt);
                        }
                    }
                    return Array.from(new Set(msgs));
                }"""
            ) or []
        except Exception:
            return []

    async def _harvest_and_parse_any_downloads_since(
        self,
        dl_cursor: int,
        wait_for_download_sec: float = 0.0,
    ) -> Dict[str, Any]:
        """
        Checks `self._captured_downloads[dl_cursor:]` (waiting up to `wait_for_download_sec`
        if requested) and saves + parses any downloaded `.csv` or `.xlsx` file on disk.
        """
        t0 = time.time()
        while (time.time() - t0) < wait_for_download_sec:
            if len(self._captured_downloads) > dl_cursor:
                break
            await asyncio.sleep(0.30)

        new_downloads = self._captured_downloads[dl_cursor:]
        if not new_downloads:
            return {"file_downloaded": False}

        dl = new_downloads[-1]
        try:
            failure = await dl.failure()
            if failure:
                return {
                    "file_downloaded": False,
                    "download_failed": True,
                    "failure_reason": str(failure),
                }
            suggested_name = dl.suggested_filename or f"export_{int(time.time())}.csv"
            save_path = self.exports_dir / f"{int(time.time() * 1000)}_{suggested_name}"
            await dl.save_as(str(save_path))
            parsed_export = Layer2GridDiffEngine.parse_downloaded_export_file(save_path)
            print(
                f"      📥 [Download Captured & Parsed] `{suggested_name}` -> "
                f"Cols={parsed_export.get('total_columns')}, "
                f"Rows={parsed_export.get('total_data_rows')}, "
                f"Headers={(parsed_export.get('column_headers') or [])[:6]}"
            )
            return {
                "file_downloaded": True,
                "saved_path": str(save_path),
                **parsed_export,
            }
        except Exception as exc:
            return {
                "file_downloaded": False,
                "download_failed": True,
                "failure_reason": str(exc),
            }

    async def _build_export_or_headless_graphql_delta(
        self,
        dl_cursor: int,
        cursor_exp: int,
        is_export_tab_or_headless: bool,
    ) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        When a filter commit triggers a file download OR runs on a tab with 0 on-screen grids
        (like `Export`), builds:
          1. `export_audit_result` (status, toast messages, GraphQL operations, downloaded file audit)
          2. `synthetic_grid_deltas` (from the downloaded CSV/Excel file AND/OR the intercepted
             GraphQL response payload so Agent 2B/2C can analyze the actual exported data & columns!).
        """
        wait_sec = 8.0 if is_export_tab_or_headless else 0.5
        dl_info = await self._harvest_and_parse_any_downloads_since(
            dl_cursor, wait_for_download_sec=wait_sec
        )
        toasts = await self._inspect_toast_messages_live()
        all_ops = self.oracle.get_operations_since(cursor_exp)
        data_ops = [op for op in all_ops if op.is_grid_data_query] or all_ops

        if not dl_info.get("file_downloaded") and not is_export_tab_or_headless:
            return None, []

        export_status = "UNKNOWN"
        error_reason: Optional[str] = None

        if dl_info.get("file_downloaded"):
            export_status = (
                "EXPORT_EMPTY_FILE"
                if dl_info.get("is_empty_export")
                else "EXPORT_DOWNLOAD_SUCCEEDED"
            )
        elif dl_info.get("download_failed"):
            export_status = "EXPORT_DOWNLOAD_FAILED"
            error_reason = dl_info.get("failure_reason")
        elif any(
            re.search(
                r"error|exceeds|maximum|failed|invalid|select\s+at\s+least|required", t, re.I
            )
            for t in toasts
        ):
            export_status = "EXPORT_BLOCKED_OR_ERROR_TOAST"
            error_reason = f"Toast notification: {toasts}"
            print(f"      ⚠️ [Export Toast / Governance Message]: {toasts}")
        elif data_ops:
            export_status = "EXPORT_GRAPHQL_PAYLOAD_CAPTURED"
            print(
                f"      📡 [Export GraphQL Captured] Ops={[op.operation_name for op in data_ops]} "
                f"(Rows={[op.response_row_count for op in data_ops]}) | Toasts={toasts}"
            )
        else:
            export_status = "EXPORT_NO_FILE_OR_API_FIRED"
            error_reason = (
                f"No file download or GraphQL query fired (Toasts={toasts}). "
                "Export may require mandatory level slicers (e.g. Product Level / Location Level != None)."
            )
            print(f"      ⚠️ [Export Probe No-Op]: {error_reason}")

        export_audit_result = {
            "export_status": export_status,
            "error_or_governance_message": error_reason,
            "toast_messages_observed": toasts,
            "graphql_operations_captured": [
                {
                    "operation_name": op.operation_name,
                    "query_metadata": op.query_metadata,
                    "response_row_count": op.response_row_count,
                    "page_info_total_rows": list(op.exact_page_info_totals),
                    "sample_entities": list(op.dimension_member_strings)[:12],
                    "sample_numerics": list(op.sample_numeric_values)[:12],
                }
                for op in data_ops
            ],
            "downloaded_file_audit": dl_info,
        }

        synthetic_deltas: List[Dict[str, Any]] = []

        # Path A: Downloaded CSV / Excel file was captured and parsed
        if dl_info.get("file_downloaded") and dl_info.get("file_parsed"):
            primary_op = data_ops[-1] if data_ops else None
            synthetic_deltas.append(
                {
                    "grid_title": f"Downloaded Export ({dl_info.get('file_name')})",
                    "archetype": "EXPORT_DOWNLOADED_FILE",
                    "impact_scope": "DIRECT_IMPACT_SCOPE",
                    "bound_graphql_operation": (
                        primary_op.operation_name if primary_op else "browser_file_download"
                    ),
                    "graphql_dimension_filters_sent": (
                        (primary_op.query_metadata or {}).get("dimension_filters", [])
                        if primary_op
                        else []
                    ),
                    "graphql_aggregated_measures": (
                        (primary_op.query_metadata or {}).get("aggregated_measures", [])
                        if primary_op
                        else (dl_info.get("column_headers") or [])
                    ),
                    "graphql_page_info_total_rows": [dl_info.get("total_data_rows", 0)],
                    "before": {"total_columns_captured": 0, "visible_row_count": 0},
                    "after": {
                        "is_empty_grid": dl_info.get("is_empty_export", False),
                        "total_columns_captured": dl_info.get("total_columns", 0),
                        "visible_row_count": len(dl_info.get("sample_rows") or []),
                        "pagination_total": dl_info.get("total_data_rows", 0),
                    },
                    "delta_summary": {
                        "column_count_changed": True,
                        "added_columns": (dl_info.get("column_headers") or [])[:20],
                        "removed_columns": [],
                        "date_headers_before_count": 0,
                        "date_headers_after_count": 0,
                        "row_count_changed": True,
                        "entity_cohort_changed": True,
                        "column_numeric_stats_before": {},
                        "column_numeric_stats_after": dl_info.get(
                            "column_numeric_stats_sample", {}
                        ),
                        "sample_rows_before": [],
                        "sample_rows_after": dl_info.get("sample_rows", []),
                    },
                }
            )

        # Path B: GraphQL Export response was intercepted (even if browser didn't save a file or streamed via API)
        elif data_ops:
            primary_op = data_ops[-1]
            q_meta = primary_op.query_metadata or {}
            cols = (q_meta.get("dimension_levels") or []) + (
                q_meta.get("aggregated_measures") or []
            )
            if not cols:
                cols = list(primary_op.response_field_keys)[:20]
            total_rows = (
                next(iter(primary_op.exact_page_info_totals))
                if primary_op.exact_page_info_totals
                else primary_op.response_row_count
            )
            sample_ents = list(primary_op.dimension_member_strings)[:10]
            sample_nums = list(primary_op.sample_numeric_values)[:10]
            synthetic_rows = [
                {
                    "row_index": str(idx),
                    "cells": {
                        "entity": ent,
                        "sample_value": sample_nums[idx] if idx < len(sample_nums) else "",
                    },
                }
                for idx, ent in enumerate(sample_ents[:8])
            ]
            synthetic_deltas.append(
                {
                    "grid_title": f"Export GraphQL Payload ({primary_op.operation_name})",
                    "archetype": "EXPORT_GRAPHQL_DATASET",
                    "impact_scope": "DIRECT_IMPACT_SCOPE",
                    "bound_graphql_operation": primary_op.operation_name,
                    "graphql_dimension_filters_sent": q_meta.get("dimension_filters", []),
                    "graphql_aggregated_measures": (
                        q_meta.get("aggregated_measures") or []
                    )[:25],
                    "graphql_page_info_total_rows": list(primary_op.exact_page_info_totals),
                    "before": {"total_columns_captured": 0, "visible_row_count": 0},
                    "after": {
                        "is_empty_grid": total_rows == 0 and len(sample_ents) == 0,
                        "total_columns_captured": max(1, len(cols)),
                        "visible_row_count": max(
                            len(synthetic_rows), primary_op.response_row_count
                        ),
                        "pagination_total": total_rows,
                    },
                    "delta_summary": {
                        "column_count_changed": True,
                        "added_columns": cols[:20],
                        "removed_columns": [],
                        "date_headers_before_count": 0,
                        "date_headers_after_count": len(primary_op.date_literals),
                        "row_count_changed": True,
                        "entity_cohort_changed": True,
                        "column_numeric_stats_before": {},
                        "column_numeric_stats_after": {},
                        "sample_rows_before": [],
                        "sample_rows_after": synthetic_rows
                        or [{"row_index": "0", "cells": {"total_rows": str(total_rows)}}],
                    },
                }
            )

        return export_audit_result, synthetic_deltas

    # --------------------------------------------------------------------------
    # 5. EXPORT PREREQUISITE LEVEL CONFIGURER (ENSURES VALID EXPORT LEVEL IS SET)
    # --------------------------------------------------------------------------
    async def _ensure_export_mandatory_levels_populated(
        self,
        audited_card: Dict[str, Any],
        selections: List[PlannedSlicerSelection],
    ) -> List[PlannedSlicerSelection]:
        """
        On Export tabs (like WBA / Shopbop), slicers such as `Product Level` and
        `Location Level` often default to `None`. Clicking `Apply` / `Download` while
        both are `None` does nothing or triggers a validation error!
        If the card has `Product Level` or `Total By` currently set to `None` and the
        experiment hasn't already selected a value for it, we automatically prepend a
        valid hierarchy level selection so the export actually executes!
        """
        already_selected_labels = {s.slicer_field_label.lower() for s in selections}
        augmented = list(selections)

        for sl in audited_card.get("slicers") or []:
            f_lbl = sl.get("field_label", "")
            cur_txt = (sl.get("current_selected_text") or "").strip().lower()
            opts = sl.get("option_labels") or []
            if (
                re.search(r"product\s*level|total\s*by|hierarchy\s*level", f_lbl, re.I)
                and cur_txt in ("none", "select", "")
                and f_lbl.lower() not in already_selected_labels
                and len(opts) >= 2
            ):
                non_none_opt = next(
                    (o for o in opts if o.strip().lower() not in ("none", "select", "")),
                    None,
                )
                if non_none_opt:
                    augmented.insert(
                        0,
                        PlannedSlicerSelection(
                            slicer_field_label=f_lbl,
                            target_option_to_select=non_none_opt,
                        ),
                    )
        return augmented

    # --------------------------------------------------------------------------
    # 6. EXECUTE PLANNED SINGLE-SLICER & MULTI-SLICER COMBINATION EXPERIMENTS
    # --------------------------------------------------------------------------
    async def _execute_planned_experiment_on_card(
        self,
        audited_card: Dict[str, Any],
        exp: PlannedFilterExperiment,
        tab_label: str,
        grid_1to1_map: Dict[str, Any],
        layer2_agent: Optional[Any] = None,
        tried_empty_options_by_slicer: Optional[Dict[str, Set[str]]] = None,
    ) -> Optional[Dict[str, Any]]:
        card_title = audited_card["title"]
        lifecycle = audited_card["lifecycle_stage"]
        if tried_empty_options_by_slicer is None:
            tried_empty_options_by_slicer = {}

        grids_before: Dict[str, Dict[str, Any]] = await self.page.evaluate(
            "window.__DALayer2Engine.captureAllMountedGridsSnapshot()"
        ) or {}
        is_headless_or_export_tab = (
            len(grids_before) == 0 or "export" in tab_label.lower()
        )

        effective_selections = exp.selections
        if is_headless_or_export_tab:
            effective_selections = await self._ensure_export_mandatory_levels_populated(
                audited_card, exp.selections
            )

        cursor_exp = self.oracle.start_capture_window(f"l2_{exp.experiment_id}_{card_title}")
        dl_cursor = len(self._captured_downloads)
        selections_applied: List[Dict[str, Any]] = []

        for sel_act in effective_selections:
            f_label = sel_act.slicer_field_label
            want_opt_label = sel_act.target_option_to_select
            bad_opts = tried_empty_options_by_slicer.get(f_label, set())

            live_cards = await self.page.evaluate(
                "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
            ) or []
            live_card = next(
                (
                    c
                    for c in live_cards
                    if c["title"] == card_title or c["card_index"] == audited_card["card_index"]
                ),
                None,
            )
            if not live_card:
                continue
            live_sl = next(
                (
                    s
                    for s in (live_card.get("slicers") or [])
                    if s["field_label"].lower() == f_label.lower()
                ),
                None,
            )
            if not live_sl:
                continue

            option_before = live_sl.get("current_selected_text") or ""
            dd_live = await self._open_slicer_dropdown_verified(live_sl)
            if not dd_live.get("is_open"):
                continue

            target_opt = None
            if want_opt_label not in bad_opts:
                match_res = await self.page.evaluate(
                    f"window.__DALayer2Engine.findOptionTargetInOpenDropdown({json.dumps(live_sl['root_uid'])}, {json.dumps(want_opt_label)})"
                ) or {"found": False}
                target_opt = match_res.get("option")

            if not target_opt or target_opt.get("label") in bad_opts:
                opts = dd_live.get("options") or []
                target_opt = next(
                    (
                        o
                        for o in opts
                        if not o.get("is_selected")
                        and not o.get("disabled")
                        and not o.get("is_select_all_toggle")
                        and o.get("label", "").lower() != option_before.lower()
                        and o.get("label") not in bad_opts
                    ),
                    None,
                )
            if not target_opt:
                await self._close_slicer_dropdown_if_open(live_sl)
                continue

            option_selected = target_opt["label"]
            await click_by_uid_with_retry(
                self.page,
                target_opt["uid"],
                fallback_uids=[target_opt.get("item_uid")],
                bbox=target_opt.get("bbox"),
                max_attempts=2,
            )
            await asyncio.sleep(0.30)
            await self._close_slicer_dropdown_if_open(live_sl)

            selections_applied.append(
                {
                    "slicer_field_label": f_label,
                    "option_before": option_before,
                    "option_selected": option_selected,
                }
            )

        if not selections_applied:
            return None

        sel_log_str = " + ".join(
            f"`{s['slicer_field_label']}`: `{s['option_before']}`->`{s['option_selected']}`"
            for s in selections_applied
        )
        print(
            f"   🧪 [{exp.experiment_id} — {exp.experiment_kind}] Card `{card_title}`: {sel_log_str}"
        )

        await wait_for_network_and_dom_quiescence(
            self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=5.0
        )

        fresh_cards = await self.page.evaluate(
            "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
        ) or []
        fresh_card = next(
            (
                c
                for c in fresh_cards
                if c["title"] == card_title or c["card_index"] == audited_card["card_index"]
            ),
            {},
        )
        apply_btn = fresh_card.get("apply_button")
        download_btn = fresh_card.get("download_button")
        commit_btn = download_btn or apply_btn

        commit_mechanic = "AUTO_APPLY_ON_SELECTION"
        if commit_btn and commit_btn.get("uid") and not commit_btn.get("disabled"):
            btn_lbl = commit_btn.get("label", "Apply")
            commit_mechanic = (
                "EXPORT_DOWNLOAD_COMMIT"
                if (download_btn or is_headless_or_export_tab)
                else "EXPLICIT_APPLY_BUTTON_COMMIT"
            )
            print(
                f"      🔘 Clicking explicit `{btn_lbl}` button on `{card_title}`"
                f"{' (scanning for file downloads + export GraphQL + toasts)' if is_headless_or_export_tab else ''}..."
            )
            await click_by_uid_with_retry(
                self.page, commit_btn["uid"], bbox=commit_btn.get("bbox"), max_attempts=2
            )
            await wait_for_network_and_dom_quiescence(
                self.page, self.oracle, quiet_window_sec=0.80, max_wait_sec=12.0
            )

        # ----------------------------------------------------------------------
        # STRICT DIRECT-SCOPE RESOLUTION + UNIVERSAL DOWNLOAD SCANNER
        # ----------------------------------------------------------------------
        direct_ops = [
            op for op in self.oracle.get_operations_since(cursor_exp) if op.is_grid_data_query
        ]
        post_commit_sections = await self.page.evaluate(
            "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
        ) or []
        direct_bindings = self.oracle.bind_operations_to_sections(direct_ops, post_commit_sections)

        direct_grid_to_op: Dict[str, CapturedGraphQLOperation] = {}
        op_by_name = {op.operation_name: op for op in direct_ops}
        for g_title, b_list in direct_bindings.items():
            if b_list:
                op_name = b_list[0]["operation_name"]
                if op_name in op_by_name:
                    direct_grid_to_op[g_title] = op_by_name[op_name]

        for g_title, known_b in grid_1to1_map.items():
            if (
                known_b
                and known_b.get("operation_name") in op_by_name
                and g_title not in direct_grid_to_op
            ):
                direct_grid_to_op[g_title] = op_by_name[known_b["operation_name"]]

        direct_scope_grids = list(direct_grid_to_op.keys())
        indirect_scope_grids = [
            g
            for g in self._get_downstream_cascaded_grids_from_dag(tab_label, direct_scope_grids)
            if g not in direct_grid_to_op
        ]

        grids_after: Dict[str, Dict[str, Any]] = await self.page.evaluate(
            "window.__DALayer2Engine.captureAllMountedGridsSnapshot()"
        ) or {}

        grid_deltas = Layer2GridDiffEngine.compute_before_after_grid_diffs(
            grids_before=grids_before,
            grids_after=grids_after,
            direct_grid_to_op=direct_grid_to_op,
            indirect_grid_names=indirect_scope_grids,
        )

        # Scan for any browser downloads or headless export GraphQL responses!
        export_audit_result, synthetic_export_deltas = (
            await self._build_export_or_headless_graphql_delta(
                dl_cursor=dl_cursor,
                cursor_exp=cursor_exp,
                is_export_tab_or_headless=(
                    is_headless_or_export_tab or len(self._captured_downloads) > dl_cursor
                ),
            )
        )
        if synthetic_export_deltas:
            commit_mechanic = "EXPORT_DOWNLOAD_COMMIT"
            grid_deltas.extend(synthetic_export_deltas)
            for sd in synthetic_export_deltas:
                if sd["grid_title"] not in direct_scope_grids:
                    direct_scope_grids.append(sd["grid_title"])

        is_valid_data, validity_reason = Layer2GridDiffEngine.evaluate_probe_data_validity(
            grid_deltas
        )
        if export_audit_result:
            exp_st = export_audit_result.get("export_status", "")
            if exp_st in (
                "EXPORT_DOWNLOAD_SUCCEEDED",
                "EXPORT_GRAPHQL_PAYLOAD_CAPTURED",
                "EXPORT_BLOCKED_OR_ERROR_TOAST",
            ):
                is_valid_data = True
                validity_reason = f"Export workbench outcome: {exp_st}"

        safe_probe = re.sub(
            r"[^a-zA-Z0-9]+", "_", f"{tab_label}_{card_title}_{exp.experiment_id}"
        )[:42]
        shot_after = self.shots_dir / f"l2_probe_{safe_probe}.jpg"
        await self.page.screenshot(path=str(shot_after), type="jpeg", quality=85)

        first_sel = selections_applied[0]
        raw_probe_record: Dict[str, Any] = {
            "experiment_id": exp.experiment_id,
            "experiment_kind": exp.experiment_kind,
            "hypothesis_tested": exp.hypothesis_to_test,
            "filter_card_title": card_title,
            "lifecycle_stage": lifecycle,
            "slicer_field_probed": first_sel["slicer_field_label"],
            "option_before": first_sel["option_before"],
            "option_selected": first_sel["option_selected"],
            "selections_applied": selections_applied,
            "commit_mechanic_proven": commit_mechanic,
            "data_validity_status": (
                "VALID_DATA_CAPTURED" if is_valid_data else "EMPTY_NO_DATA_DISCARDED"
            ),
            "data_validity_reason": validity_reason,
            "direct_graphql_operations_fired": [op.operation_name for op in direct_ops],
            "direct_scope_grids": direct_scope_grids,
            "indirect_cascaded_scope_grids": indirect_scope_grids,
            "grid_before_after_deltas": grid_deltas if is_valid_data else [],
            "export_workbench_audit": export_audit_result,
            "after_screenshot": f"shots/{shot_after.name}",
        }

        if not is_valid_data:
            print(
                f"      🗑️  [Blank/Empty Data Discarded] {validity_reason} — "
                f"discarding combination {sel_log_str} from rule derivation."
            )
            for s in selections_applied:
                tried_empty_options_by_slicer.setdefault(s["slicer_field_label"], set()).add(
                    s["option_selected"]
                )
            await self._restore_filter_card_baseline(audited_card, card_title, commit_mechanic)
            return raw_probe_record

        if layer2_agent is not None and hasattr(layer2_agent, "delta_analyst_agent"):
            live_analysis = await layer2_agent.delta_analyst_agent.analyze_single_experiment_delta(
                raw_probe_record
            )
            raw_probe_record["agent2b_live_analysis"] = live_analysis
            print(
                f"      🧠 [Agent 2B Direct-Scope Data Verdict "
                f"(Direct={direct_scope_grids}, Indirect={indirect_scope_grids})]: "
                f"{live_analysis.get('concrete_business_rule_proven')}"
            )

        await self._restore_filter_card_baseline(audited_card, card_title, commit_mechanic)
        return raw_probe_record

    async def _restore_filter_card_baseline(
        self,
        audited_card: Dict[str, Any],
        card_title: str,
        commit_mechanic: str,
    ) -> None:
        post_cards = await self.page.evaluate(
            "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
        ) or []
        post_card = next(
            (
                c
                for c in post_cards
                if c["title"] == card_title or c["card_index"] == audited_card["card_index"]
            ),
            None,
        )
        if (
            post_card
            and post_card.get("reset_button")
            and not post_card["reset_button"].get("disabled")
        ):
            r_btn = post_card["reset_button"]
            await click_by_uid_with_retry(
                self.page, r_btn["uid"], bbox=r_btn.get("bbox"), max_attempts=2
            )
            await wait_for_network_and_dom_quiescence(
                self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=8.0
            )
            # Do NOT click Apply after Reset on an Export Download card (avoids triggering an extra download)
            if commit_mechanic == "EXPLICIT_APPLY_BUTTON_COMMIT":
                post_reset_cards = await self.page.evaluate(
                    "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
                ) or []
                pr_card = next(
                    (
                        c
                        for c in post_reset_cards
                        if c["title"] == card_title or c["card_index"] == audited_card["card_index"]
                    ),
                    None,
                )
                if (
                    pr_card
                    and pr_card.get("apply_button")
                    and not pr_card["apply_button"].get("disabled")
                ):
                    await click_by_uid_with_retry(
                        self.page,
                        pr_card["apply_button"]["uid"],
                        bbox=pr_card["apply_button"].get("bbox"),
                        max_attempts=1,
                    )
                    await wait_for_network_and_dom_quiescence(
                        self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=8.0
                    )

    async def _run_card_experiments_suite(
        self,
        audited_c: Dict[str, Any],
        scoped_baseline_grids: Dict[str, Dict[str, Any]],
        tab_label: str,
        grid_1to1_map: Dict[str, Any],
        layer2_agent: Optional[Any],
        valid_probes: List[Dict[str, Any]],
        discarded_empty_probes: List[Dict[str, Any]],
    ) -> None:
        if layer2_agent is not None and hasattr(layer2_agent, "planner_agent"):
            plan_suite = await layer2_agent.planner_agent.plan_experiments_for_card(
                audited_c, scoped_baseline_grids
            )
        else:
            from agents.layer2_complex_filter_agent import FilterCombinationPlannerAgent

            plan_suite = await FilterCombinationPlannerAgent().plan_experiments_for_card(
                audited_c, scoped_baseline_grids
            )

        print(
            f"   🧭 [Agent 2A Experiment Plan] Card `{audited_c['title']}` "
            f"(Target Grids={list(scoped_baseline_grids.keys())}): "
            f"{len(plan_suite.planned_experiments)} experiment(s) planned."
        )

        tried_empty_options_by_slicer: Dict[str, Set[str]] = {}

        for exp in plan_suite.planned_experiments:
            rec = await self._execute_planned_experiment_on_card(
                audited_card=audited_c,
                exp=exp,
                tab_label=tab_label,
                grid_1to1_map=grid_1to1_map,
                layer2_agent=layer2_agent,
                tried_empty_options_by_slicer=tried_empty_options_by_slicer,
            )
            if not rec:
                continue

            if rec.get("data_validity_status") == "VALID_DATA_CAPTURED":
                valid_probes.append(rec)
            else:
                discarded_empty_probes.append(rec)
                if exp.experiment_kind == "SINGLE_SLICER_SWEEP" and len(exp.selections) == 1:
                    sl_lbl = exp.selections[0].slicer_field_label
                    retry_exp = PlannedFilterExperiment(
                        experiment_id=f"{exp.experiment_id}_RETRY",
                        experiment_kind="SINGLE_SLICER_SWEEP",
                        selections=[
                            PlannedSlicerSelection(
                                slicer_field_label=sl_lbl,
                                target_option_to_select="__NEXT_UNTRIED_OPTION__",
                            )
                        ],
                        hypothesis_to_test=f"Retry {sl_lbl} with next non-empty option.",
                    )
                    retry_rec = await self._execute_planned_experiment_on_card(
                        audited_card=audited_c,
                        exp=retry_exp,
                        tab_label=tab_label,
                        grid_1to1_map=grid_1to1_map,
                        layer2_agent=layer2_agent,
                        tried_empty_options_by_slicer=tried_empty_options_by_slicer,
                    )
                    if retry_rec:
                        if retry_rec.get("data_validity_status") == "VALID_DATA_CAPTURED":
                            valid_probes.append(retry_rec)
                        else:
                            discarded_empty_probes.append(retry_rec)

    # --------------------------------------------------------------------------
    # 7. STRICT TWO-PHASE SINGLE-TAB AUDITOR
    # --------------------------------------------------------------------------
    async def audit_single_tab_layer2(
        self,
        tab_label: str,
        tab_load_cursor: int = 0,
        layer2_agent: Optional[Any] = None,
    ) -> Dict[str, Any]:
        t0 = time.time()
        print("\n" + "━" * 98)
        print(f"🔎 [LAYER 2 TWO-PHASE COMPLEX FILTER & GRID-DELTA AUDIT] Tab: `{tab_label}`")
        print("━" * 98)

        await ensure_global_filter_collapsed(self.page, self.oracle)
        await wait_for_network_and_dom_quiescence(
            self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=10.0
        )
        await self.page.evaluate("window.__DALayer2Engine.ensureComplexFilterCardsExpanded()")
        await asyncio.sleep(0.25)

        l1_tabs = self.layer1_report.get("tabs_audited") or {}
        l1_tab_data = l1_tabs.get(tab_label)
        exploration_mode = (
            "LAYER1_ASSISTED_TOPOLOGY" if l1_tab_data else "STANDALONE_ON_THE_FLY_DISCOVERY"
        )
        grid_1to1_map: Dict[str, Any] = dict(
            (l1_tab_data or {}).get("grid_1to1_graphql_mapping") or {}
        )

        # ======================================================================
        # PHASE 1: PRE-TRIGGER ROOT COMPLEX FILTERS (BEFORE ANY MASTER GRID CLICK!)
        # ======================================================================
        w0_sections = await self.page.evaluate(
            "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
        ) or []
        w0_ops = [
            op for op in self.oracle.get_operations_since(tab_load_cursor) if op.is_grid_data_query
        ]
        w0_bindings = self.oracle.bind_operations_to_sections(w0_ops, w0_sections)
        for g_title, b_list in w0_bindings.items():
            if b_list and not grid_1to1_map.get(g_title):
                grid_1to1_map[g_title] = b_list[0]

        pre_trigger_cards_raw = await self.page.evaluate(
            "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
        ) or []
        pre_trigger_card_titles: Set[str] = {c["title"] for c in pre_trigger_cards_raw}

        cards_inventory: List[Dict[str, Any]] = []
        valid_probes: List[Dict[str, Any]] = []
        discarded_empty_probes: List[Dict[str, Any]] = []

        if pre_trigger_cards_raw:
            print(
                f"   🟢 [Phase 1 — Pre-Trigger Root Filters] Auditing {len(pre_trigger_cards_raw)} "
                f"root Complex Filter card(s) BEFORE any master grid trigger: "
                f"{[c['title'] for c in pre_trigger_cards_raw]}"
            )
            grids_baseline_phase1: Dict[str, Dict[str, Any]] = await self.page.evaluate(
                "window.__DALayer2Engine.captureAllMountedGridsSnapshot()"
            ) or {}

            for c_info in pre_trigger_cards_raw:
                audited_c = await self._inventory_complex_filter_card(
                    c_info, tab_label, is_pre_trigger=True
                )
                cards_inventory.append(audited_c)
                await self._run_card_experiments_suite(
                    audited_c=audited_c,
                    scoped_baseline_grids=grids_baseline_phase1,
                    tab_label=tab_label,
                    grid_1to1_map=grid_1to1_map,
                    layer2_agent=layer2_agent,
                    valid_probes=valid_probes,
                    discarded_empty_probes=discarded_empty_probes,
                )

        # ======================================================================
        # PHASE 2: TRIGGER MASTER GRID -> AUDIT NEWLY MOUNTED POST-TRIGGER FILTERS
        # ======================================================================
        w0_sections_after_p1 = await self.page.evaluate(
            "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
        ) or []
        pre_trigger_grid_titles: Set[str] = {
            s["title"]
            for s in w0_sections_after_p1
            if s.get("entity_archetype") in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID")
        }

        std_grids = [
            s
            for s in w0_sections_after_p1
            if s.get("entity_archetype") == "MAIN_STANDARD_GRID"
            and "total" not in (s.get("title") or "").lower()
            and not ((s.get("grid_summary") or {}).get("is_empty_grid"))
        ]

        if std_grids:
            master_grid = std_grids[0]
            print(
                f"   ⚡ [Phase 2 — Master Grid Trigger] Phase 1 complete. Triggering `{master_grid['title']}` "
                f"to check for post-trigger Complex Filter cards..."
            )
            w1_res = await self.layer1_helper.execute_grid_driver_trigger(
                master_grid, wave_name="l2_phase2_mount", force_new_selection=False
            )
            w1_ops = w1_res.get("raw_captured_ops") or []
            await self.page.evaluate("window.__DALayer2Engine.ensureComplexFilterCardsExpanded()")
            await asyncio.sleep(0.30)

            post_sections = await self.page.evaluate(
                "window.__DARulesEngine.discoverAllWorkspaceEntitiesWithFingerprints()"
            ) or []
            w1_bindings = self.oracle.bind_operations_to_sections(w1_ops + w0_ops, post_sections)
            for g_title, b_list in w1_bindings.items():
                if b_list and not grid_1to1_map.get(g_title):
                    grid_1to1_map[g_title] = b_list[0]

            all_cards_now = await self.page.evaluate(
                "window.__DALayer2Engine.discoverComplexFilterCardsLive()"
            ) or []
            post_trigger_cards_raw = [
                c for c in all_cards_now if c["title"] not in pre_trigger_card_titles
            ]

            if post_trigger_cards_raw:
                print(
                    f"   🔵 [Phase 2 — Post-Trigger Downstream Filters] Discovered "
                    f"{len(post_trigger_cards_raw)} newly mounted downstream Complex Filter card(s): "
                    f"{[c['title'] for c in post_trigger_cards_raw]}"
                )
                all_grids_phase2: Dict[str, Dict[str, Any]] = await self.page.evaluate(
                    "window.__DALayer2Engine.captureAllMountedGridsSnapshot()"
                ) or {}
                downstream_only_grids = {
                    g: snap
                    for g, snap in all_grids_phase2.items()
                    if g not in pre_trigger_grid_titles
                } or all_grids_phase2

                for c_info in post_trigger_cards_raw:
                    audited_c = await self._inventory_complex_filter_card(
                        c_info, tab_label, is_pre_trigger=False
                    )
                    cards_inventory.append(audited_c)
                    await self._run_card_experiments_suite(
                        audited_c=audited_c,
                        scoped_baseline_grids=downstream_only_grids,
                        tab_label=tab_label,
                        grid_1to1_map=grid_1to1_map,
                        layer2_agent=layer2_agent,
                        valid_probes=valid_probes,
                        discarded_empty_probes=discarded_empty_probes,
                    )

        if not cards_inventory:
            print(f"   ℹ️  No Complex Filter cards found on tab `{tab_label}`.")

        return {
            "tab_label": tab_label,
            "elapsed_sec": round(time.time() - t0, 1),
            "exploration_mode": exploration_mode,
            "grid_1to1_graphql_mapping": grid_1to1_map,
            "complex_filter_cards_inventory": cards_inventory,
            "slicer_scope_and_grid_delta_probes": valid_probes,
            "discarded_empty_probes": discarded_empty_probes,
        }

    async def run_layer2_across_application(
        self,
        current_tab_only: bool = False,
        include_export_tab: bool = True,
        layer2_agent: Optional[Any] = None,
        learned_kb_out_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        t_start = time.time()
        await wait_for_network_and_dom_quiescence(
            self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=10.0
        )
        await ensure_global_filter_collapsed(self.page, self.oracle)

        tabs = await self.page.evaluate(
            "window.__DARulesEngine.discoverWorkspaceTabsPrecise()"
        ) or []
        active_tab_name = await self.page.evaluate(
            "window.__DARulesEngine.getActiveWorkspaceTabNamePrecise()"
        )

        print("\n" + "═" * 98)
        print(
            "🏛️  STARTING INCREMENT 3B (LAYER 2 v2.5): EXPORT DOWNLOAD SCANNER & "
            "TWO-PHASE COMPLEX FILTER AUDITOR"
        )
        print("═" * 98)

        tab_reports: Dict[str, Any] = {}

        if current_tab_only or not tabs:
            rep = await self.audit_single_tab_layer2(
                active_tab_name, tab_load_cursor=0, layer2_agent=layer2_agent
            )
            tab_reports[active_tab_name] = rep
        else:
            active_tab_obj = next(
                (t for t in tabs if t["label"].lower() == active_tab_name.lower()), None
            )
            other_tabs = [
                t for t in tabs if t["label"].lower() != active_tab_name.lower()
            ]
            ordered_tabs = ([active_tab_obj] if active_tab_obj else []) + other_tabs

            for idx, t_info in enumerate(ordered_tabs):
                if not t_info:
                    continue
                t_label = t_info["label"]
                if t_info.get("is_export_action") and not include_export_tab:
                    continue

                if idx == 0:
                    rep = await self.audit_single_tab_layer2(
                        t_label, tab_load_cursor=0, layer2_agent=layer2_agent
                    )
                    tab_reports[t_label] = rep
                else:
                    print(f"\n🚀 [Layer 2] Navigating to Workspace Tab `{t_label}`...")
                    tab_cursor = await self.layer1_helper._navigate_to_workspace_tab_with_retry(
                        t_label
                    )
                    await self.page.evaluate("window.__DARulesEngine.closeOpenModalOrDropdown()")
                    rep = await self.audit_single_tab_layer2(
                        t_label, tab_load_cursor=tab_cursor, layer2_agent=layer2_agent
                    )
                    tab_reports[t_label] = rep

        full_report: Dict[str, Any] = {
            "layer": "LAYER_2_COMPLEX_FILTER_SCOPE_AND_FULL_GRID_DATA_DELTA",
            "version": "2.5.0-export-download-scanner-and-two-phase-auditor",
            "elapsed_sec": round(time.time() - t_start, 1),
            "used_layer1_report": bool(self.layer1_report),
            "tabs_audited": tab_reports,
        }

        if layer2_agent is not None:
            await layer2_agent.analyze_layer2_report(
                full_report,
                self.shots_dir,
                learned_kb_out_path=learned_kb_out_path,
            )

        return full_report

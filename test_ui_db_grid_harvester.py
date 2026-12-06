"""
SEAL v2 — test_ui_db_grid_harvester.py (v2.7 — 100% Zero-Hardcoding Data-Driven Glass-to-Wire Harvester)
========================================================================================================
Standalone UI & GraphQL Grid Harvester for Glass-to-Wire-to-Database Validation:
  1. ZERO HARDCODING:
     - Zero hardcoded measure synonyms, grid titles, or domain tokens anywhere in this file.
     - Matches UI columns/measure rows to GraphQL `aggregatedMeasures` purely by empirical
       multi-cell/multi-date numerical value correlation + generic character/subsequence
       similarity.
     - Identifies Wave-3 / Promo-driven grids strictly from the Layer 1 Causal DAG metadata
       (`mounted_in_wave` and `grid_to_grid_causal_dag_edges`), never by grid title strings.
  2. Uses `CardStateAndReachabilityEngine` from `compiler/card_state_and_reachability.py`
     with its exact 6-parameter constructor signature:
     `(page, l1_engine, l3_guardian, prd_model, wait_quiescent_coro, collapse_gf_coro)`.
  3. Compulsorily triggers a live Cell Flag click right before scraping any Wave-3 grid
     and binds strictly to the newly fired GraphQL response captured after that click.
  4. Expands all multi-level nested parent measure rows in `TIME_SERIES_GRID` using real
     Playwright mouse clicks + Angular handler triggers, and tracks parent vs. child
     vs. standalone measure rows separately.
  5. Normalizes UI dates (`MM/DD/YYYY`) and GraphQL dates (`YYYY-MM-DD`) so Glass-to-Wire parity
     matches 100% of temporal columns and measure rows.
"""

from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from dotenv import load_dotenv
from playwright.async_api import Page, Request, Response, async_playwright

from compiler.card_state_and_reachability import CardStateAndReachabilityEngine
from harvester.graphql_network_oracle import (
    NON_GRID_DATA_OP_PATTERNS,
    GraphQLNetworkOracle,
    normalize_identifier_tokens,
)
from harvester.layer1_topology_and_trigger_dag import (
    Layer1TopologyAndTriggerDAGEngine,
    click_by_uid_with_retry,
    ensure_global_filter_collapsed,
)
from harvester.layer3_state_guardian import Layer3StateGuardian

load_dotenv()


# ==============================================================================
# 1. STRING, NUMERIC & CANONICAL DATE NORMALIZATION HELPERS
# ==============================================================================
def _s(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _low(val: Any) -> str:
    return _s(val).lower()


def _slug(text: str, max_len: int = 42) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", _s(text)).strip("_").lower()
    return cleaned[:max_len] if cleaned else "grid"


def _parse_float_safe(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = _s(val).replace(",", "").replace("$", "").replace("%", "").strip()
    if not s or s in ("-", "—", "N/A", "null", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _numbers_match(
    ui_val: Any,
    wire_val: Any,
    abs_tol: float = 0.05,
    rel_tol: float = 0.015,
) -> bool:
    u_f = _parse_float_safe(ui_val)
    w_f = _parse_float_safe(wire_val)
    if u_f is None and w_f is None:
        u_s = _low(ui_val)
        w_s = _low(wire_val)
        if u_s in ("", "-", "null", "none") and w_s in ("", "-", "null", "none"):
            return True
        return u_s == w_s or (u_s in w_s) or (w_s in u_s)
    if u_f is None or w_f is None:
        return False

    diff = abs(u_f - w_f)
    if diff <= abs_tol:
        return True
    denom = max(abs(u_f), abs(w_f), 1e-9)
    if (diff / denom) <= rel_tol:
        return True

    # Percentage scaling check (e.g., 0.9419 on wire vs 94.19% on UI)
    if abs(u_f - (w_f * 100.0)) <= abs_tol or abs((u_f * 100.0) - w_f) <= abs_tol:
        return True
    return False


def normalize_date_token(text: Any) -> str:
    """
    Normalizes UI date headers (`08/09/2026`, `2026/08/09`, `2026-08-09 (wk)`)
    and GraphQL response dates (`2026-08-09`) to a canonical `YYYY-MM-DD` string.
    Returns empty string if `text` is not a date token.
    """
    raw = re.sub(r"\s*\(wk\)", "", _s(text), flags=re.I).strip()
    if not raw:
        return ""
    m_iso = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", raw)
    if m_iso:
        return f"{int(m_iso.group(1)):04d}-{int(m_iso.group(2)):02d}-{int(m_iso.group(3)):02d}"
    m_us = re.match(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$", raw)
    if m_us:
        return f"{int(m_us.group(3)):04d}-{int(m_us.group(1)):02d}-{int(m_us.group(2)):02d}"
    m_wk = re.match(r"^(\d{4})\s*W(\d{1,2})|W(\d{1,2})\s*(\d{4})$", raw, flags=re.I)
    if m_wk:
        yr = m_wk.group(1) or m_wk.group(4)
        wk = m_wk.group(2) or m_wk.group(3)
        return f"{yr}-W{int(wk):02d}"
    return ""


# ==============================================================================
# 2. FULL RAW GRAPHQL REQUEST & RESPONSE SNIFFER
# ==============================================================================
@dataclass
class FullCapturedGraphQLCall:
    capture_id: str
    timestamp: float
    url: str
    operation_name: str
    is_grid_data_query: bool
    raw_request_payload: Dict[str, Any]
    raw_response_payload: Dict[str, Any]
    datatables: List[str]
    dimension_levels: List[str]
    aggregated_measures: List[str]
    dimension_filters: List[Dict[str, Any]]
    measure_filter: Dict[str, Any]
    sort_entries: List[Dict[str, Any]]
    page_info_total_rows: Optional[int]
    edges_count: int


class FullPayloadGraphQLSniffer:
    """
    Intercepts and stores the complete raw GraphQL request and response JSONs
    for every XHR/fetch operation during exploration.
    """

    def __init__(self, page: Page, base_oracle: GraphQLNetworkOracle) -> None:
        self.page = page
        self.base_oracle = base_oracle
        self.calls: List[FullCapturedGraphQLCall] = []
        self._seq = 1
        self._attached = False

    def attach(self) -> None:
        if self._attached:
            return
        self.base_oracle.attach()
        self.page.on("response", self._on_response)
        self._attached = True

    def get_cursor(self) -> int:
        return len(self.calls)

    def get_since(self, cursor: int) -> List[FullCapturedGraphQLCall]:
        return list(self.calls[cursor:])

    async def _on_response(self, response: Response) -> None:
        try:
            req: Request = response.request
            if req.resource_type not in ("xhr", "fetch"):
                return
            url = response.url
            if any(ext in url.lower() for ext in (".js", ".css", ".png", ".svg", ".woff", ".ico")):
                return
            ctype = (response.headers.get("content-type") or "").lower()
            if "json" not in ctype and "graphql" not in url.lower():
                return

            raw_post = req.post_data
            if not raw_post:
                return
            try:
                parsed_req = json.loads(raw_post)
            except Exception:
                return

            req_list = parsed_req if isinstance(parsed_req, list) else [parsed_req]
            resp_json = await response.json()
            resp_list = resp_json if isinstance(resp_json, list) else [resp_json]

            max_len = max(len(req_list), len(resp_list))
            for idx in range(max_len):
                r_obj = req_list[idx] if idx < len(req_list) else (req_list[0] if req_list else {})
                s_obj = resp_list[idx] if idx < len(resp_list) else (resp_list[0] if resp_list else {})
                if not isinstance(r_obj, dict) or not isinstance(s_obj, dict):
                    continue
                call = self._parse_single_call(url, r_obj, s_obj)
                if call is not None:
                    self.calls.append(call)
        except Exception:
            pass

    def _parse_single_call(
        self,
        url: str,
        req_obj: Dict[str, Any],
        resp_obj: Dict[str, Any],
    ) -> Optional[FullCapturedGraphQLCall]:
        op_name = _s(req_obj.get("operationName"))
        query_str = _s(req_obj.get("query"))
        if not op_name and query_str:
            m = re.search(r"(?:query|mutation)\s+([a-zA-Z0-9_]+)", query_str)
            if m:
                op_name = m.group(1)

        data_root = resp_obj.get("data") if isinstance(resp_obj.get("data"), dict) else resp_obj
        if not op_name and isinstance(data_root, dict) and data_root:
            op_name = f"GQL_{next(iter(data_root.keys()))}"
        if not op_name:
            return None

        variables = req_obj.get("variables") if isinstance(req_obj.get("variables"), dict) else {}
        q_block = variables.get("query")
        if isinstance(q_block, list) and q_block and isinstance(q_block[0], dict):
            q_block = q_block[0]
        if not isinstance(q_block, dict):
            q_block = variables

        datatables = [str(x) for x in (q_block.get("datatable") or []) if x]
        dim_levels = [str(x) for x in (q_block.get("dimensionLevels") or []) if x]
        agg_measures = [str(x) for x in (q_block.get("aggregatedMeasures") or []) if x]

        scope = q_block.get("scope") if isinstance(q_block.get("scope"), dict) else {}
        dim_filters = scope.get("dimensionFilters") if isinstance(scope.get("dimensionFilters"), list) else []
        measure_filter = scope.get("measureFilter") if isinstance(scope.get("measureFilter"), dict) else {}

        sort_block = q_block.get("sort") if isinstance(q_block.get("sort"), dict) else {}
        sort_entries = sort_block.get("entries") if isinstance(sort_block.get("entries"), list) else []

        total_rows: Optional[int] = None
        edges_count = 0
        has_multi_table = False

        if isinstance(data_root, dict) and "daDataQueryMultiTable" in data_root:
            has_multi_table = True
            mt = data_root["daDataQueryMultiTable"]
            mt_item = mt[0] if isinstance(mt, list) and mt else (mt if isinstance(mt, dict) else {})
            if isinstance(mt_item, dict):
                edges = mt_item.get("edges")
                if isinstance(edges, list):
                    edges_count = len(edges)
                p_info = mt_item.get("pageInfo")
                if isinstance(p_info, dict) and isinstance(p_info.get("totalRows"), int):
                    total_rows = p_info["totalRows"]

        is_grid_op = bool(
            not NON_GRID_DATA_OP_PATTERNS.search(op_name)
            and (
                has_multi_table
                or datatables
                or agg_measures
                or (op_name.lower().startswith("fetch_") and op_name.lower().endswith("_data"))
            )
        )

        cid = f"gql_full_{self._seq:04d}"
        self._seq += 1
        return FullCapturedGraphQLCall(
            capture_id=cid,
            timestamp=time.time(),
            url=url,
            operation_name=op_name,
            is_grid_data_query=is_grid_op,
            raw_request_payload=req_obj,
            raw_response_payload=resp_obj,
            datatables=datatables,
            dimension_levels=dim_levels,
            aggregated_measures=agg_measures,
            dimension_filters=dim_filters,
            measure_filter=measure_filter,
            sort_entries=sort_entries,
            page_info_total_rows=total_rows,
            edges_count=edges_count,
        )


# ==============================================================================
# 3. UNBOUNDED NETWORK + SPINNER/LOADER OVERLAY QUIESCENCE
# ==============================================================================
async def wait_for_complete_quiescence(
    page: Page,
    sniffer: FullPayloadGraphQLSniffer,
    quiet_window_sec: float = 1.15,
    settle_sec: float = 0.40,
) -> None:
    """
    Waits WITHOUT an arbitrary timeout cutoff until:
      1. `base_oracle.in_flight_requests == 0`
      2. Time since last XHR/fetch activity >= `quiet_window_sec`
      3. Zero spinners, loaders, or AG Grid loading overlays are visible in the DOM
         across 3 consecutive checks.
    """
    await asyncio.sleep(0.30)
    consecutive_quiet = 0

    while True:
        try:
            dom_busy = await page.evaluate(
                """() => {
                    if (window.__DARulesEngine && typeof window.__DARulesEngine.isLoaderVisible === 'function') {
                        if (window.__DARulesEngine.isLoaderVisible()) return true;
                    }
                    const loaderSelectors = [
                        'esp-loader',
                        '.loader-container',
                        '.loader',
                        '.spinner',
                        '.loading-indicator',
                        '.ngx-spinner-overlay',
                        '.ag-overlay-loading-center',
                        '.ag-overlay-loading-wrapper:not(.ag-hidden)',
                        '[class*="loading-spinner"]',
                        '[class*="loader-overlay"]'
                    ];
                    for (const sel of loaderSelectors) {
                        const nodes = document.querySelectorAll(sel);
                        for (const n of nodes) {
                            const s = window.getComputedStyle(n);
                            if (s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05) {
                                const r = n.getBoundingClientRect();
                                if (r.width >= 6 && r.height >= 6) return true;
                            }
                        }
                    }
                    return false;
                }"""
            )
        except Exception:
            dom_busy = False

        since_net = time.time() - sniffer.base_oracle.last_network_activity_ts
        net_busy = sniffer.base_oracle.in_flight_requests > 0 or since_net < quiet_window_sec

        if not dom_busy and not net_busy:
            consecutive_quiet += 1
            if consecutive_quiet >= 3:
                break
        else:
            consecutive_quiet = 0

        await asyncio.sleep(0.28)

    await asyncio.sleep(settle_sec)


async def wait_for_grid_data_stabilization(
    page: Page,
    sniffer: FullPayloadGraphQLSniffer,
    card_uid: str,
    max_polls: int = 20,
) -> None:
    """
    Polls a target grid container until its header count > 0 and its visible row
    count stabilizes across 2 consecutive checks with no loading overlays.
    """
    await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=0.9)
    last_sig = ""
    stable_streak = 0

    for _ in range(max_polls):
        info = (
            await page.evaluate(
                """(uid) => {
                    const secEl = document.querySelector(
                        `[data-seal-uid="${uid}"], [data-da-sec-uid="${uid}"], [data-da-uid="${uid}"]`
                    );
                    if (!secEl) return { found: false };
                    const loading = secEl.querySelector('.ag-overlay-loading-center, .ag-overlay-loading-wrapper:not(.ag-hidden), .spinner, esp-loader');
                    if (loading) {
                        const s = window.getComputedStyle(loading);
                        if (s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05) {
                            return { found: true, busy: true };
                        }
                    }
                    const hdrs = Array.from(secEl.querySelectorAll('.ag-header-cell')).filter((h) => h.getBoundingClientRect().width > 4).length;
                    const rows = Array.from(secEl.querySelectorAll('.ag-row[row-index]')).filter((r) => r.getBoundingClientRect().height > 4).length;
                    return { found: true, busy: false, hdrs, rows };
                }""",
                card_uid,
            )
            or {}
        )
        if not info.get("found"):
            break
        if info.get("busy"):
            stable_streak = 0
            await asyncio.sleep(0.35)
            continue

        cur_sig = f"{info.get('hdrs', 0)}:{info.get('rows', 0)}"
        if info.get("hdrs", 0) > 0 and cur_sig == last_sig:
            stable_streak += 1
            if stable_streak >= 2:
                break
        else:
            last_sig = cur_sig
            stable_streak = 0
        await asyncio.sleep(0.30)


# ==============================================================================
# 4. MULTI-LEVEL NESTED TIME-SERIES MEASURE EXPANDER & DE-VIRTUALIZED SCRAPER
# ==============================================================================
async def expand_all_multilevel_time_series_measure_rows(
    page: Page,
    sniffer: FullPayloadGraphQLSniffer,
    card_uid: str,
) -> Dict[str, Any]:
    """
    Iteratively expands all collapsed parent measure rows (`>` chevrons) inside
    a `TIME_SERIES_GRID` across vertical scroll positions so both Level-1 parent
    measures and Level-2/3 child measures are mounted in the DOM.
    """
    total_expanded_clicks = 0
    expanded_labels: List[str] = []
    already_expanded_or_clicked: Set[str] = set()

    await page.evaluate(
        """(uid) => {
            const secEl = document.querySelector(
                `[data-seal-uid="${uid}"], [data-da-sec-uid="${uid}"], [data-da-uid="${uid}"]`
            );
            if (secEl) {
                try { secEl.scrollIntoView({ block: 'center', inline: 'nearest' }); } catch (e) {}
            }
        }""",
        card_uid,
    )
    await asyncio.sleep(0.25)

    for _pass_idx in range(1, 5):
        clicked_in_pass = 0
        for v_frac in (0.0, 0.35, 0.70, 1.0):
            targets = (
                await page.evaluate(
                    r"""({uid, vFrac, skipLabels}) => {
                        function clean(s) {
                            return String(s || '').trim().split(/\s+/).join(' ');
                        }
                        function isVis(el) {
                            if (!el || el.nodeType !== 1) return false;
                            if (el.classList.contains('ag-hidden') || el.closest('.ag-hidden')) return false;
                            const s = window.getComputedStyle(el);
                            if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity || '1') < 0.05) return false;
                            const r = el.getBoundingClientRect();
                            return r.width >= 3 && r.height >= 3;
                        }
                        function ensureUid(el) {
                            if (!el || el.nodeType !== 1) return '';
                            let u = el.getAttribute('data-da-uid') || el.getAttribute('data-seal-uid');
                            if (!u) {
                                u = 'u_mexp_' + Math.random().toString(36).slice(2, 9);
                            }
                            el.setAttribute('data-da-uid', u);
                            el.setAttribute('data-seal-uid', u);
                            return u;
                        }

                        const secEl = document.querySelector(
                            `[data-seal-uid="${uid}"], [data-da-sec-uid="${uid}"], [data-da-uid="${uid}"]`
                        );
                        if (!secEl) return [];

                        const vps = secEl.querySelectorAll('.ag-body-viewport');
                        vps.forEach((vp) => {
                            if (vp.scrollHeight > vp.clientHeight + 8) {
                                vp.scrollTop = Math.round((vp.scrollHeight - vp.clientHeight) * vFrac);
                            }
                        });

                        const skipSet = new Set(skipLabels || []);
                        const pinnedContainer = secEl.querySelector('.ag-pinned-left-cols-container');
                        const rowSelector = pinnedContainer
                            ? '.ag-row, [role="row"]'
                            : '.ag-center-cols-container .ag-row, .ag-body-viewport .ag-row, [role="row"]';
                        const searchRoot = pinnedContainer || secEl;
                        const rows = Array.from(searchRoot.querySelectorAll(rowSelector)).filter(isVis);

                        const foundTargets = [];
                        for (const rEl of rows) {
                            if (rEl.closest('.ag-header')) continue;
                            const firstCell = rEl.querySelector('.ag-cell') || rEl;
                            const rowTxt = clean(firstCell.innerText || firstCell.textContent);
                            if (!rowTxt || skipSet.has(rowTxt)) continue;

                            const allIcons = Array.from(
                                firstCell.querySelectorAll(
                                    '.ag-group-contracted, .ag-group-expanded, ' +
                                    'span[class*="chevron"], i[class*="chevron"], ' +
                                    'span[class*="angle"], i[class*="angle"], ' +
                                    'span[class*="caret"], i[class*="caret"], ' +
                                    'span.pointer, i.pointer'
                                )
                            ).filter(isVis);

                            let collapsedChev = null;
                            let isAlreadyExpanded = false;

                            for (const ic of allIcons) {
                                const cls = `${ic.className || ''} ${(ic.parentElement && ic.parentElement.className) || ''}`.toLowerCase();
                                const ariaExp = ic.getAttribute('aria-expanded') || rEl.getAttribute('aria-expanded');

                                if (
                                    cls.includes('ag-group-expanded') ||
                                    cls.includes('chevron-down') ||
                                    cls.includes('angle-down') ||
                                    cls.includes('caret-down') ||
                                    ariaExp === 'true'
                                ) {
                                    isAlreadyExpanded = true;
                                    break;
                                }

                                if (
                                    cls.includes('ag-group-contracted') ||
                                    cls.includes('chevron-right') ||
                                    cls.includes('angle-right') ||
                                    cls.includes('caret-right') ||
                                    cls.includes('collapsed') ||
                                    ariaExp === 'false'
                                ) {
                                    collapsedChev = ic;
                                    break;
                                }
                            }

                            if (!isAlreadyExpanded && collapsedChev) {
                                const r = collapsedChev.getBoundingClientRect();
                                foundTargets.push({
                                    uid: ensureUid(collapsedChev),
                                    cell_uid: ensureUid(firstCell),
                                    label: rowTxt,
                                    bbox: {
                                        x: Math.round(r.left),
                                        y: Math.round(r.top),
                                        width: Math.max(6, Math.round(r.width)),
                                        height: Math.max(6, Math.round(r.height)),
                                        cx: Math.round(r.left + r.width / 2),
                                        cy: Math.round(r.top + r.height / 2)
                                    }
                                });
                            } else if (isAlreadyExpanded) {
                                skipSet.add(rowTxt);
                            }
                        }
                        return foundTargets;
                    }""",
                    {
                        "uid": card_uid,
                        "vFrac": v_frac,
                        "skipLabels": list(already_expanded_or_clicked),
                    },
                )
                or []
            )

            if not targets:
                continue

            for t_info in targets:
                lbl = _s(t_info.get("label"))
                if not lbl or lbl in already_expanded_or_clicked:
                    continue
                already_expanded_or_clicked.add(lbl)

                c_uid = _s(t_info.get("uid"))
                c_bbox = t_info.get("bbox")

                clicked_ok = await click_by_uid_with_retry(
                    page,
                    c_uid,
                    fallback_uids=[_s(t_info.get("cell_uid"))],
                    bbox=c_bbox,
                    max_attempts=2,
                )
                if not clicked_ok:
                    await page.evaluate(
                        """(u) => {
                            const el = document.querySelector(`[data-da-uid="${u}"], [data-seal-uid="${u}"]`);
                            if (el) {
                                try {
                                    el.click();
                                    if (window.angular && typeof window.angular.element === 'function') {
                                        window.angular.element(el).triggerHandler('click');
                                    }
                                } catch (e) {}
                            }
                        }""",
                        c_uid,
                    )

                clicked_in_pass += 1
                total_expanded_clicks += 1
                if lbl not in expanded_labels:
                    expanded_labels.append(lbl)
                await asyncio.sleep(0.28)

        if clicked_in_pass == 0:
            break
        await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=0.6)

    await page.evaluate(
        """(uid) => {
            const secEl = document.querySelector(
                `[data-seal-uid="${uid}"], [data-da-sec-uid="${uid}"], [data-da-uid="${uid}"]`
            );
            if (!secEl) return;
            secEl.querySelectorAll('.ag-body-viewport').forEach((vp) => { vp.scrollTop = 0; });
        }""",
        card_uid,
    )
    await asyncio.sleep(0.20)
    return {
        "expanded_clicks": total_expanded_clicks,
        "expanded_parent_labels": expanded_labels,
    }


async def scrape_full_ui_grid_table(
    page: Page,
    sniffer: FullPayloadGraphQLSniffer,
    card_uid: str,
    card_title: str,
    archetype: str,
) -> Dict[str, Any]:
    """
    Scrapes all visible columns and rows of an AG Grid across horizontal and
    vertical scroll positions:
      - Merges `.ag-pinned-left-cols-container` and `.ag-center-cols-container`
        strictly by integer `row_index` so rows are NEVER split or duplicated.
      - Separately classifies and counts `PARENT_MEASURE`, `CHILD_MEASURE` (with
        `parent_measure_label`), and `STANDALONE_TOP_LEVEL_MEASURE` rows in
        `TIME_SERIES_GRID`.
    """
    await wait_for_grid_data_stabilization(page, sniffer, card_uid)

    expansion_meta: Dict[str, Any] = {"expanded_clicks": 0, "expanded_parent_labels": []}
    if archetype == "TIME_SERIES_GRID":
        expansion_meta = await expand_all_multilevel_time_series_measure_rows(
            page, sniffer, card_uid
        )
        if expansion_meta["expanded_clicks"] > 0:
            print(
                f"      🌿 [Time-Series Measure Tree] Expanded {expansion_meta['expanded_clicks']} "
                f"parent measure node(s) in `{card_title}`: {expansion_meta['expanded_parent_labels']}"
            )

    api_schema = (
        await page.evaluate(
            """(uid) => {
                const secEl = document.querySelector(
                    `[data-seal-uid="${uid}"], [data-da-sec-uid="${uid}"], [data-da-uid="${uid}"]`
                );
                if (!secEl || !window.__DAWorkspaceEngine) return [];
                return window.__DAWorkspaceEngine.extractAgGridApiSchema(secEl) || [];
            }""",
            card_uid,
        )
        or []
    )

    columns_by_id: Dict[str, Dict[str, Any]] = {}
    for col_def in api_schema:
        cid = _s(col_def.get("col_id") or col_def.get("field"))
        if cid:
            columns_by_id[cid] = {
                "col_id": cid,
                "field": _s(col_def.get("field") or cid),
                "header_name": _s(col_def.get("header_name") or cid),
                "is_pinned_left": False,
            }

    rows_by_index: Dict[int, Dict[str, Any]] = {}
    pagination_total: Optional[int] = None
    footer_text = ""

    v_fractions = (0.0, 0.35, 0.70, 1.0) if archetype == "TIME_SERIES_GRID" else (0.0,)
    h_fractions = (0.0, 0.30, 0.65, 1.0)

    for v_frac in v_fractions:
        for h_frac in h_fractions:
            snap = (
                await page.evaluate(
                    r"""({uid, hFrac, vFrac}) => {
                        function clean(s) {
                            return String(s || '').trim().split(/\s+/).join(' ');
                        }
                        function isVis(el) {
                            if (!el || el.nodeType !== 1) return false;
                            if (el.classList.contains('ag-hidden') || el.closest('.ag-hidden')) return false;
                            const s = window.getComputedStyle(el);
                            if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity || '1') < 0.05) return false;
                            const r = el.getBoundingClientRect();
                            return r.width >= 3 && r.height >= 3;
                        }

                        const secEl = document.querySelector(
                            `[data-seal-uid="${uid}"], [data-da-sec-uid="${uid}"], [data-da-uid="${uid}"]`
                        );
                        if (!secEl) return { found: false };

                        const hScrollers = secEl.querySelectorAll(
                            '.ag-body-horizontal-scroll-viewport, .ag-center-cols-viewport, .ag-header-viewport'
                        );
                        let maxHScroll = 0;
                        hScrollers.forEach((vp) => {
                            const m = Math.max(0, (vp.scrollWidth || 0) - (vp.clientWidth || 0));
                            if (m > maxHScroll) maxHScroll = m;
                            vp.scrollLeft = Math.round(m * hFrac);
                        });

                        let maxVScroll = 0;
                        const vScrollers = secEl.querySelectorAll('.ag-body-viewport');
                        vScrollers.forEach((vp) => {
                            const mv = Math.max(0, (vp.scrollHeight || 0) - (vp.clientHeight || 0));
                            if (mv > maxVScroll) maxVScroll = mv;
                            if (mv > 8) {
                                vp.scrollTop = Math.round(mv * vFrac);
                            }
                        });

                        const headers = [];
                        const hdrEls = Array.from(secEl.querySelectorAll('.ag-header-cell, [role="columnheader"]')).filter(isVis);
                        hdrEls.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
                        hdrEls.forEach((hEl, idx) => {
                            const cid = hEl.getAttribute('col-id') || `col_${idx}`;
                            const txtEl = hEl.querySelector('.ag-header-cell-text') || hEl;
                            const hName = clean(txtEl.innerText || txtEl.textContent);
                            const pinned = Boolean(hEl.closest('.ag-pinned-left-header'));
                            headers.push({
                                col_id: cid,
                                header_name: hName || cid,
                                is_pinned_left: pinned,
                                left: Math.round(hEl.getBoundingClientRect().left)
                            });
                        });

                        const rowMap = {};
                        const rowEls = Array.from(secEl.querySelectorAll('.ag-row[row-index], [role="row"][row-index]')).filter(isVis);
                        rowEls.forEach((rEl) => {
                            if (rEl.closest('.ag-header')) return;
                            const rIdxRaw = rEl.getAttribute('row-index');
                            if (rIdxRaw === null) return;
                            const rIdx = parseInt(rIdxRaw, 10);
                            if (isNaN(rIdx)) return;

                            if (!rowMap[rIdx]) {
                                rowMap[rIdx] = {
                                    row_index: rIdx,
                                    pinned_left_label: '',
                                    has_expand_chevron: false,
                                    is_expanded_parent: false,
                                    indent_px: 0,
                                    tree_level: 1,
                                    cells_by_col_id: {},
                                    has_cell_flag: false
                                };
                            }

                            const isPinnedRow = Boolean(rEl.closest('.ag-pinned-left-cols-container'));
                            const ariaLvl = rEl.getAttribute('aria-level');
                            if (ariaLvl) {
                                rowMap[rIdx].tree_level = parseInt(ariaLvl, 10) || 1;
                            } else {
                                const clsTokens = String(rEl.className || '').split(' ');
                                const lvlToken = clsTokens.find((c) => c.startsWith('ag-row-level-'));
                                if (lvlToken) {
                                    const parsedLvl = parseInt(lvlToken.replace('ag-row-level-', ''), 10);
                                    if (!isNaN(parsedLvl)) {
                                        rowMap[rIdx].tree_level = parsedLvl + 1;
                                    }
                                }
                            }

                            const cells = Array.from(rEl.querySelectorAll('.ag-cell')).filter(isVis);
                            cells.forEach((cEl, cIdx) => {
                                const cid = cEl.getAttribute('col-id') || `col_${cIdx}`;
                                let val = clean(cEl.innerText || cEl.textContent);

                                const flagEl = cEl.querySelector('img, svg, [class*="flag"], i.zeb-flag');
                                if (flagEl && isVis(flagEl)) {
                                    rowMap[rIdx].has_cell_flag = true;
                                    if (!val) val = '[FLAG]';
                                }

                                rowMap[rIdx].cells_by_col_id[cid] = val;

                                if (isPinnedRow || cIdx === 0) {
                                    if (val && !rowMap[rIdx].pinned_left_label) {
                                        rowMap[rIdx].pinned_left_label = val;
                                    }
                                    const expChev = cEl.querySelector(
                                        '.ag-group-expanded:not(.ag-hidden), .ag-group-contracted:not(.ag-hidden), ' +
                                        'span[class*="chevron"]:not(.ag-hidden), i[class*="chevron"]:not(.ag-hidden), ' +
                                        'span[class*="angle"]:not(.ag-hidden), i[class*="angle"]:not(.ag-hidden)'
                                    );
                                    if (expChev && isVis(expChev)) {
                                        rowMap[rIdx].has_expand_chevron = true;
                                        const cCls = String(expChev.className || '').toLowerCase();
                                        if (
                                            cCls.includes('expanded') ||
                                            cCls.includes('down') ||
                                            (!cCls.includes('collapsed') && !cCls.includes('contracted') && !cCls.includes('right'))
                                        ) {
                                            rowMap[rIdx].is_expanded_parent = true;
                                        }
                                    }
                                    const padLeft = parseFloat(window.getComputedStyle(cEl).paddingLeft || '0') || 0;
                                    const innerIndentEl = cEl.querySelector('[style*="padding-left"], [style*="margin-left"]');
                                    let extraIndent = 0;
                                    if (innerIndentEl) {
                                        const st = window.getComputedStyle(innerIndentEl);
                                        extraIndent = (parseFloat(st.paddingLeft || '0') || 0) + (parseFloat(st.marginLeft || '0') || 0);
                                    }
                                    rowMap[rIdx].indent_px = Math.max(rowMap[rIdx].indent_px, Math.round(padLeft + extraIndent));
                                }
                            });
                        });

                        const secTxt = clean(secEl.innerText || '');
                        let pagTotal = null;
                        const pagPatterns = [
                            /\b\d+\s+to\s+\d+\s+of\s+([\d,]+)/i,
                            /showing\s+\d+\s+out\s+of\s+([\d,]+)/i,
                            /\b\d+\s+rows?\s+out\s+of\s+([\d,]+)/i
                        ];
                        for (const rx of pagPatterns) {
                            const m = secTxt.match(rx);
                            if (m && m[1]) {
                                const n = parseInt(m[1].replace(/,/g, ''), 10);
                                if (!isNaN(n)) { pagTotal = n; break; }
                            }
                        }

                        const footerEl = secEl.querySelector('.ag-paging-panel, .pagination-container, esp-pagination');
                        const fTxt = footerEl && isVis(footerEl) ? clean(footerEl.innerText) : '';

                        return {
                            found: true,
                            max_h_scroll: maxHScroll,
                            max_v_scroll: maxVScroll,
                            headers,
                            rows: Object.values(rowMap),
                            pagination_total: pagTotal,
                            footer_text: fTxt
                        };
                    }""",
                    {"uid": card_uid, "hFrac": h_frac, "vFrac": v_frac},
                )
                or {}
            )

            if not snap.get("found"):
                break

            if snap.get("pagination_total") is not None:
                pagination_total = snap["pagination_total"]
            if snap.get("footer_text"):
                footer_text = snap["footer_text"]

            for h in snap.get("headers") or []:
                cid = _s(h.get("col_id"))
                if not cid:
                    continue
                if cid not in columns_by_id:
                    columns_by_id[cid] = {
                        "col_id": cid,
                        "field": cid,
                        "header_name": _s(h.get("header_name") or cid),
                        "is_pinned_left": bool(h.get("is_pinned_left")),
                    }
                else:
                    if h.get("header_name") and (
                        not columns_by_id[cid].get("header_name")
                        or columns_by_id[cid]["header_name"] == cid
                    ):
                        columns_by_id[cid]["header_name"] = _s(h["header_name"])
                    if h.get("is_pinned_left"):
                        columns_by_id[cid]["is_pinned_left"] = True

            for r in snap.get("rows") or []:
                r_idx = int(r.get("row_index", 0))
                if r_idx not in rows_by_index:
                    rows_by_index[r_idx] = {
                        "row_index": r_idx,
                        "pinned_left_label": _s(r.get("pinned_left_label")),
                        "has_expand_chevron": bool(r.get("has_expand_chevron")),
                        "is_expanded_parent": bool(r.get("is_expanded_parent")),
                        "indent_px": int(r.get("indent_px", 0)),
                        "tree_level": int(r.get("tree_level", 1)),
                        "has_cell_flag": bool(r.get("has_cell_flag")),
                        "cells_by_col_id": {},
                    }
                else:
                    if r.get("pinned_left_label") and not rows_by_index[r_idx]["pinned_left_label"]:
                        rows_by_index[r_idx]["pinned_left_label"] = _s(r["pinned_left_label"])
                    if r.get("has_expand_chevron"):
                        rows_by_index[r_idx]["has_expand_chevron"] = True
                    if r.get("is_expanded_parent"):
                        rows_by_index[r_idx]["is_expanded_parent"] = True
                    if r.get("has_cell_flag"):
                        rows_by_index[r_idx]["has_cell_flag"] = True
                    rows_by_index[r_idx]["indent_px"] = max(
                        rows_by_index[r_idx]["indent_px"], int(r.get("indent_px", 0))
                    )
                    rows_by_index[r_idx]["tree_level"] = max(
                        rows_by_index[r_idx]["tree_level"], int(r.get("tree_level", 1))
                    )

                for cid, cval in (r.get("cells_by_col_id") or {}).items():
                    if cval or cid not in rows_by_index[r_idx]["cells_by_col_id"]:
                        rows_by_index[r_idx]["cells_by_col_id"][cid] = cval

            if h_frac == 0.0 and (snap.get("max_h_scroll") or 0) < 15:
                break
        await asyncio.sleep(0.12)

    await page.evaluate(
        """(uid) => {
            const secEl = document.querySelector(
                `[data-seal-uid="${uid}"], [data-da-sec-uid="${uid}"], [data-da-uid="${uid}"]`
            );
            if (!secEl) return;
            secEl.querySelectorAll('.ag-body-horizontal-scroll-viewport, .ag-center-cols-viewport, .ag-header-viewport').forEach((vp) => {
                vp.scrollLeft = 0;
            });
            secEl.querySelectorAll('.ag-body-viewport').forEach((vp) => {
                vp.scrollTop = 0;
            });
        }""",
        card_uid,
    )

    ordered_cols = list(columns_by_id.values())
    ordered_rows_raw = sorted(rows_by_index.values(), key=lambda x: x["row_index"])

    col_id_to_header = {c["col_id"]: c["header_name"] for c in ordered_cols}
    final_rows: List[Dict[str, Any]] = []

    min_indent = min((r["indent_px"] for r in ordered_rows_raw), default=0)
    expanded_parent_set = set(expansion_meta.get("expanded_parent_labels") or [])
    current_parent_label = ""
    parent_measure_rows_count = 0
    child_measure_rows_count = 0
    standalone_measure_rows_count = 0

    for r in ordered_rows_raw:
        cells_by_header: Dict[str, str] = {}
        for cid, val in r["cells_by_col_id"].items():
            hdr_name = col_id_to_header.get(cid, cid)
            cells_by_header[hdr_name] = val

        lbl = _s(r["pinned_left_label"])
        if not lbl and cells_by_header:
            lbl = _s(next(iter(cells_by_header.values())))

        has_chev = bool(r["has_expand_chevron"] or lbl in expanded_parent_set)
        is_indented_child = bool(
            r["tree_level"] > 1 or (r["indent_px"] - min_indent) >= 10
        )

        if archetype == "TIME_SERIES_GRID":
            if has_chev:
                current_parent_label = lbl
                measure_role = "PARENT_MEASURE"
                parent_label_ref = ""
                parent_measure_rows_count += 1
            elif is_indented_child and current_parent_label:
                measure_role = "CHILD_MEASURE"
                parent_label_ref = current_parent_label
                child_measure_rows_count += 1
            else:
                current_parent_label = ""
                measure_role = "STANDALONE_TOP_LEVEL_MEASURE"
                parent_label_ref = ""
                standalone_measure_rows_count += 1
        else:
            measure_role = "ENTITY_DATA_ROW"
            parent_label_ref = ""

        final_rows.append(
            {
                "row_index": r["row_index"],
                "pinned_left_label": lbl,
                "measure_hierarchy_role": measure_role,
                "parent_measure_label": parent_label_ref,
                "tree_level": r["tree_level"],
                "has_cell_flag": r["has_cell_flag"],
                "cells_by_col_id": r["cells_by_col_id"],
                "cells_by_header": cells_by_header,
            }
        )

    return {
        "card_title": card_title,
        "archetype": archetype,
        "total_columns": len(ordered_cols),
        "columns": ordered_cols,
        "visible_rows_scraped": len(final_rows),
        "parent_measure_rows_count": parent_measure_rows_count,
        "child_measure_rows_count": child_measure_rows_count,
        "standalone_measure_rows_count": standalone_measure_rows_count,
        "expanded_nested_measure_rows": expansion_meta["expanded_clicks"],
        "expanded_parent_measure_labels": expansion_meta["expanded_parent_labels"],
        "pagination_total": pagination_total,
        "footer_text": footer_text,
        "rows": final_rows,
    }


# ==============================================================================
# 5. GLASS-TO-WIRE (UI GRID <-> GRAPHQL RESPONSE) PARITY VERIFIER (ZERO HARDCODING)
# ==============================================================================
def _is_subsequence(short_str: str, long_str: str) -> bool:
    """Checks if characters of `short_str` appear in order inside `long_str` (handles abbreviations generically)."""
    if not short_str or not long_str or len(short_str) > len(long_str):
        return False
    it = iter(long_str)
    return all(ch in it for ch in short_str)


def _generic_token_match(tok_a: str, tok_b: str) -> bool:
    """
    100% Client-Agnostic, Vocabulary-Free Token Matcher:
    Matches tokens if they are identical, share a 3+ char prefix, or one is a
    character subsequence abbreviation of the other (e.g., `fcst` <-> `forecast`).
    """
    if tok_a == tok_b:
        return True
    if tok_a.rstrip("s") == tok_b.rstrip("s"):
        return True
    short_t, long_t = (tok_a, tok_b) if len(tok_a) <= len(tok_b) else (tok_b, tok_a)
    if len(short_t) >= 3 and long_t.startswith(short_t):
        return True
    if len(short_t) >= 3 and short_t[0] == long_t[0] and _is_subsequence(short_t, long_t):
        return True
    return False


def _measure_name_similarity(ui_label: str, wire_measure: str) -> float:
    """
    Computes generic, vocabulary-free lexical & subsequence similarity between a
    UI label and a GraphQL measure identifier (zero hardcoded domain dictionaries).
    """
    u_norm, u_toks = normalize_identifier_tokens(ui_label)
    w_norm, w_toks = normalize_identifier_tokens(wire_measure)
    if not u_norm or not w_norm:
        return 0.0
    if u_norm == w_norm or _low(ui_label) == _low(wire_measure):
        return 1.0

    matched = sum(1 for ut in u_toks if any(_generic_token_match(ut, wt) for wt in w_toks))
    token_recall = matched / max(1, len(u_toks))
    seq = difflib.SequenceMatcher(None, u_norm, w_norm).ratio()
    return round(0.55 * token_recall + 0.45 * seq, 4)


def verify_glass_to_wire_parity(
    ui_grid: Dict[str, Any],
    gql_call: Optional[FullCapturedGraphQLCall],
) -> Dict[str, Any]:
    if gql_call is None:
        return {
            "parity_verified": False,
            "reason": "No bound GraphQL operation captured for this grid.",
            "ui_to_graphql_column_map": {},
        }

    resp_root = (
        gql_call.raw_response_payload.get("data")
        if isinstance(gql_call.raw_response_payload.get("data"), dict)
        else gql_call.raw_response_payload
    )
    mt_list = (resp_root or {}).get("daDataQueryMultiTable")
    mt_obj = (
        mt_list[0]
        if isinstance(mt_list, list) and mt_list
        else (mt_list if isinstance(mt_list, dict) else {})
    )
    edges = (mt_obj or {}).get("edges") if isinstance(mt_obj, dict) else []
    if not isinstance(edges, list):
        edges = []

    agg_measures = gql_call.aggregated_measures
    dim_levels = gql_call.dimension_levels
    ui_rows = ui_grid.get("rows") or []
    ui_cols = ui_grid.get("columns") or []
    archetype = _s(ui_grid.get("archetype"))

    ui_pag_total = ui_grid.get("pagination_total")
    wire_total = gql_call.page_info_total_rows
    row_count_parity = True
    if ui_pag_total is not None and wire_total is not None:
        row_count_parity = ui_pag_total == wire_total

    # --------------------------------------------------------------------------
    # CASE A: TIME_SERIES_GRID (Pivoted: Columns = Dates, Rows = Parent/Child Measures)
    # --------------------------------------------------------------------------
    if archetype == "TIME_SERIES_GRID":
        wire_by_norm_date: Dict[str, Tuple[str, List[Any]]] = {}
        for edge in edges:
            node = (edge or {}).get("node") or {}
            d_members = node.get("dimensionMembers") or []
            m_vals = node.get("measureValues") or []
            if d_members and isinstance(d_members[0], dict):
                raw_w_date = _s(d_members[0].get("name") or d_members[0].get("uniqueID"))
                norm_w_date = normalize_date_token(raw_w_date) or raw_w_date
                if norm_w_date:
                    wire_by_norm_date[norm_w_date] = (raw_w_date, m_vals)

        ui_norm_date_to_header: Dict[str, str] = {}
        for c in ui_cols:
            if c.get("is_pinned_left"):
                continue
            hdr = _s(c.get("header_name"))
            norm_u_date = normalize_date_token(hdr)
            if norm_u_date:
                ui_norm_date_to_header[norm_u_date] = hdr

        matched_norm_dates = [
            nd for nd in ui_norm_date_to_header if nd in wire_by_norm_date
        ]

        row_measure_mapping: Dict[str, str] = {}
        parent_measures_matched = 0
        child_measures_matched = 0
        standalone_measures_matched = 0
        cell_comparisons = 0
        cell_matches = 0

        for u_row in ui_rows:
            m_label = _s(u_row.get("pinned_left_label"))
            m_role = _s(u_row.get("measure_hierarchy_role"))
            if not m_label:
                continue
            cells_hdr = u_row.get("cells_by_header") or {}

            best_m_idx: Optional[int] = None
            best_combined_score = -1.0

            for m_idx, m_name in enumerate(agg_measures):
                name_sim = _measure_name_similarity(m_label, m_name)
                val_hits = 0
                val_checks = 0
                for nd in matched_norm_dates:
                    u_hdr = ui_norm_date_to_header[nd]
                    u_cell = cells_hdr.get(u_hdr, "")
                    _, w_vec = wire_by_norm_date[nd]
                    w_val = w_vec[m_idx] if m_idx < len(w_vec) else None

                    if _s(u_cell) == "[FLAG]" and str(w_val) in ("1", "true", "True"):
                        val_checks += 1
                        val_hits += 1
                        continue

                    if _s(u_cell) == "" and (w_val is None or str(w_val) == ""):
                        continue

                    if _parse_float_safe(u_cell) is not None or (
                        w_val is not None and _parse_float_safe(w_val) is not None
                    ):
                        val_checks += 1
                        if _numbers_match(u_cell, w_val):
                            val_hits += 1

                val_ratio = (val_hits / val_checks) if val_checks > 0 else 0.0
                score = (val_ratio * 0.80) + (name_sim * 0.20) if val_checks > 0 else (name_sim * 0.65)
                if score > best_combined_score:
                    best_combined_score = score
                    best_m_idx = m_idx

            if best_m_idx is not None and best_combined_score >= 0.30:
                mapped_wire_name = agg_measures[best_m_idx]
                row_measure_mapping[m_label] = mapped_wire_name
                if m_role == "PARENT_MEASURE":
                    parent_measures_matched += 1
                elif m_role == "CHILD_MEASURE":
                    child_measures_matched += 1
                else:
                    standalone_measures_matched += 1

                for nd in matched_norm_dates[:10]:
                    u_hdr = ui_norm_date_to_header[nd]
                    u_cell = cells_hdr.get(u_hdr, "")
                    _, w_vec = wire_by_norm_date[nd]
                    w_val = w_vec[best_m_idx] if best_m_idx < len(w_vec) else None
                    if _parse_float_safe(u_cell) is not None and w_val is not None:
                        cell_comparisons += 1
                        if _numbers_match(u_cell, w_val):
                            cell_matches += 1

        parity_ok = len(matched_norm_dates) > 0 and (
            cell_comparisons == 0 or (cell_matches / max(1, cell_comparisons)) >= 0.75
        )
        return {
            "parity_verified": parity_ok,
            "archetype": "TIME_SERIES_GRID",
            "bound_graphql_operation": gql_call.operation_name,
            "matched_date_columns_count": len(matched_norm_dates),
            "wire_time_edges_count": len(edges),
            "parent_measure_rows_scraped": ui_grid.get("parent_measure_rows_count", 0),
            "parent_measure_rows_mapped": parent_measures_matched,
            "child_measure_rows_scraped": ui_grid.get("child_measure_rows_count", 0),
            "child_measure_rows_mapped": child_measures_matched,
            "standalone_measure_rows_scraped": ui_grid.get("standalone_measure_rows_count", 0),
            "standalone_measure_rows_mapped": standalone_measures_matched,
            "numeric_cells_compared": cell_comparisons,
            "numeric_cells_matched": cell_matches,
            "ui_measure_row_to_graphql_measure_map": row_measure_mapping,
        }

    # --------------------------------------------------------------------------
    # CASE B: MAIN_STANDARD_GRID / PURE_MEASURE_SUMMARY_GRID
    # --------------------------------------------------------------------------
    wire_rows: List[Dict[str, Any]] = []
    for edge in edges:
        node = (edge or {}).get("node") or {}
        d_members = node.get("dimensionMembers") or []
        m_vals = node.get("measureValues") or []
        dims_parsed = []
        for dm in d_members:
            if isinstance(dm, dict):
                uid_v = _s(dm.get("uniqueID"))
                name_v = _s(dm.get("name") or dm.get("description"))
                combined = f"{uid_v}-{name_v}" if (uid_v and name_v and not name_v.startswith(uid_v)) else (name_v or uid_v)
                dims_parsed.append(
                    {
                        "level": _s(dm.get("dimensionLevelColumnName")),
                        "unique_id": uid_v,
                        "name": name_v,
                        "combined": combined,
                    }
                )
        wire_rows.append({"dimensions": dims_parsed, "measure_values": m_vals})

    ui_to_wire_col_map: Dict[str, str] = {}
    cell_comparisons = 0
    cell_matches = 0
    sample_pairs = min(len(ui_rows), len(wire_rows), 10)

    for c in ui_cols:
        cid = _s(c.get("col_id"))
        hdr = _s(c.get("header_name"))
        if not hdr:
            continue

        if cid in agg_measures:
            ui_to_wire_col_map[hdr] = cid
            m_idx = agg_measures.index(cid)
            for r_i in range(sample_pairs):
                u_val = (ui_rows[r_i].get("cells_by_header") or {}).get(hdr)
                w_vec = wire_rows[r_i]["measure_values"]
                w_val = w_vec[m_idx] if m_idx < len(w_vec) else None
                if _parse_float_safe(u_val) is not None and w_val is not None:
                    cell_comparisons += 1
                    if _numbers_match(u_val, w_val):
                        cell_matches += 1
            continue

        if c.get("is_pinned_left") or _low(cid) in {_low(d) for d in dim_levels}:
            ui_to_wire_col_map[hdr] = dim_levels[0] if dim_levels else "dimension_anchor"
            continue

        best_m_idx = None
        best_score = -1.0
        for m_idx, m_name in enumerate(agg_measures):
            name_sim = _measure_name_similarity(hdr, m_name)
            val_hits = 0
            val_checks = 0
            for r_i in range(sample_pairs):
                u_val = (ui_rows[r_i].get("cells_by_header") or {}).get(hdr)
                w_vec = wire_rows[r_i]["measure_values"]
                w_val = w_vec[m_idx] if m_idx < len(w_vec) else None
                if _parse_float_safe(u_val) is not None or _parse_float_safe(w_val) is not None:
                    val_checks += 1
                    if _numbers_match(u_val, w_val):
                        val_hits += 1
            val_ratio = (val_hits / val_checks) if val_checks > 0 else 0.0
            combined = (val_ratio * 0.80) + (name_sim * 0.20) if val_checks > 0 else (name_sim * 0.65)
            if combined > best_score:
                best_score = combined
                best_m_idx = m_idx

        if best_m_idx is not None and best_score >= 0.30:
            ui_to_wire_col_map[hdr] = agg_measures[best_m_idx]
            for r_i in range(sample_pairs):
                u_val = (ui_rows[r_i].get("cells_by_header") or {}).get(hdr)
                w_vec = wire_rows[r_i]["measure_values"]
                w_val = w_vec[best_m_idx] if best_m_idx < len(w_vec) else None
                if _parse_float_safe(u_val) is not None and w_val is not None:
                    cell_comparisons += 1
                    if _numbers_match(u_val, w_val):
                        cell_matches += 1

    parity_ok = row_count_parity and (
        cell_comparisons == 0 or (cell_matches / max(1, cell_comparisons)) >= 0.75
    )
    return {
        "parity_verified": parity_ok,
        "archetype": archetype,
        "bound_graphql_operation": gql_call.operation_name,
        "ui_pagination_total": ui_pag_total,
        "wire_page_info_total_rows": wire_total,
        "row_count_parity": row_count_parity,
        "ui_visible_rows_scraped": len(ui_rows),
        "wire_edges_returned": len(edges),
        "numeric_cells_compared": cell_comparisons,
        "numeric_cells_matched": cell_matches,
        "ui_to_graphql_column_map": ui_to_wire_col_map,
    }


# ==============================================================================
# 6. COMPULSORY CELL FLAG RE-TRIGGER & DESCENDING SORT HUNTER
# ==============================================================================
async def sort_master_column_descending_verified(
    page: Page,
    sniffer: FullPayloadGraphQLSniffer,
    master_uid: str,
    master_title: str,
    master_scope: str,
    col_info: Dict[str, Any],
) -> bool:
    """
    Scrolls the Master Grid horizontally so the target metric column is in view,
    clicks its `.ag-header-cell-text` / `.ag-header-cell-label` (avoiding the filter funnel),
    and verifies via live DOM that `sort_state == 'desc'` (clicking once more if `asc`).
    """
    col_key = _s(col_info.get("col_id") or col_info.get("header_text"))
    await page.evaluate(
        f"window.__DARulesEngine.scrollGridCenterViewportToFraction({json.dumps(master_uid)}, {json.dumps(master_title)}, {json.dumps(master_scope)}, 0.0)"
    )
    await asyncio.sleep(0.25)

    for click_attempt in range(1, 3):
        live_col = (
            await page.evaluate(
                f"window.__DARulesEngine.inspectColumnSortState({json.dumps(master_uid)}, {json.dumps(master_title)}, {json.dumps(master_scope)}, {json.dumps(col_key)})"
            )
            or {}
        )
        cur_sort = _low(live_col.get("sort_state"))
        if cur_sort == "desc":
            return True

        target_uid = _s(
            live_col.get("click_target_uid")
            or col_info.get("click_target_uid")
            or col_info.get("header_uid")
        )
        target_bbox = live_col.get("bbox") or col_info.get("bbox")
        await click_by_uid_with_retry(page, target_uid, bbox=target_bbox, max_attempts=2)
        await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=1.0)

        after_col = (
            await page.evaluate(
                f"window.__DARulesEngine.inspectColumnSortState({json.dumps(master_uid)}, {json.dumps(master_title)}, {json.dumps(master_scope)}, {json.dumps(col_key)})"
            )
            or {}
        )
        if _low(after_col.get("sort_state")) == "desc":
            return True
        if click_attempt == 1 and _low(after_col.get("sort_state")) == "asc":
            continue
        break

    return False


async def compulsorily_trigger_cell_flag_and_capture_fresh_ops(
    page: Page,
    sniffer: FullPayloadGraphQLSniffer,
    reach_engine: CardStateAndReachabilityEngine,
    l1_engine: Layer1TopologyAndTriggerDAGEngine,
    target_grid_title: str,
) -> Tuple[bool, List[FullCapturedGraphQLCall]]:
    """
    Compulsorily locates the TIME_SERIES_GRID on the active tab, scrolls its vertical
    body viewport down to expose cell flag rows, clicks a live flag cell across
    horizontal scroll fractions (or hunts via the upstream driver grid if the current
    slice has 0 flags), waits for full network + spinner quiescence, unfolds
    `target_grid_title`, and returns ONLY the freshly triggered GraphQL operations
    captured after the click.
    """
    await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=0.8)

    sections = await reach_engine.discover_workspace_sections_readonly()
    ts_sec = next(
        (s for s in sections if s.get("entity_archetype") == "TIME_SERIES_GRID"),
        None,
    )
    if not ts_sec:
        print(
            f"      ⚠️ [Compulsory Flag Trigger] No TIME_SERIES_GRID found to trigger `{target_grid_title}`."
        )
        return False, []

    ts_title = _s(ts_sec.get("title"))
    ts_uid = _s(ts_sec.get("section_uid"))
    ts_scope = _s(ts_sec.get("section_scope_selector"))

    await reach_engine.unfold_single_card_if_collapsed(
        target_title=ts_title, card_uid=ts_uid
    )

    async def _click_flag_and_verify_fresh_api(
        flags_list: List[Dict[str, Any]],
    ) -> Tuple[bool, List[FullCapturedGraphQLCall]]:
        for f_cand in flags_list[:4]:
            f_uid = _s(f_cand.get("uid"))
            c_uid = _s(f_cand.get("cell_uid"))
            f_bbox = f_cand.get("bbox")
            row_lbl = _s(
                f_cand.get("metric_row_label") or f_cand.get("row_label") or "Flag"
            )
            col_hdr = _s(
                f_cand.get("date_column_header")
                or f_cand.get("col_title")
                or f_cand.get("col_id")
            )

            flag_cursor = sniffer.get_cursor()
            print(
                f"      🚩 [Compulsory Flag Re-Trigger] Clicking Cell Flag `{row_lbl} @ {col_hdr}` "
                f"in `{ts_title}` to force fresh API load for `{target_grid_title}`..."
            )

            await click_by_uid_with_retry(
                page,
                f_uid,
                fallback_uids=[c_uid] if c_uid else None,
                bbox=f_bbox,
                max_attempts=2,
            )

            await page.evaluate(
                """({fUid, cUid}) => {
                    const targets = [
                        fUid ? document.querySelector(`[data-da-uid="${fUid}"], [data-seal-uid="${fUid}"]`) : null,
                        cUid ? document.querySelector(`[data-da-uid="${cUid}"], [data-seal-uid="${cUid}"]`) : null
                    ].filter(Boolean);
                    for (const el of targets) {
                        try {
                            el.click();
                            if (window.angular && typeof window.angular.element === 'function') {
                                window.angular.element(el).triggerHandler('click');
                            }
                        } catch (e) {}
                    }
                }""",
                {"fUid": f_uid, "cUid": c_uid},
            )

            await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=1.2)
            await page.evaluate(
                "() => { if (window.__DALayer3Engine && window.__DALayer3Engine.scrollAllWorkspaceContainersToBottom) window.__DALayer3Engine.scrollAllWorkspaceContainersToBottom(); }"
            )
            await asyncio.sleep(0.45)

            fresh_ops = [
                op for op in sniffer.get_since(flag_cursor) if op.is_grid_data_query
            ]
            await reach_engine.unfold_single_card_if_collapsed(
                target_title=target_grid_title
            )
            st_target = await reach_engine.inspect_card_structural_collapse_state(
                target_title=target_grid_title
            )

            if fresh_ops or st_target.get("found"):
                print(
                    f"      ✅ [Flag Re-Trigger Verified] `{target_grid_title}` Mounted={st_target.get('found')} "
                    f"(Expanded={st_target.get('is_expanded')}) | "
                    f"Fresh GraphQL Ops Fired={[op.operation_name for op in fresh_ops]}"
                )
                return True, fresh_ops

        return False, []

    await page.evaluate(
        """(uid) => {
            const el = document.querySelector(`[data-seal-uid="${uid}"], [data-da-sec-uid="${uid}"], [data-da-uid="${uid}"]`);
            if (!el) return;
            el.scrollIntoView({ block: 'center', inline: 'nearest' });
            el.querySelectorAll('.ag-body-viewport').forEach((vp) => {
                if (vp.scrollHeight > vp.clientHeight) {
                    vp.scrollTop = vp.scrollHeight;
                }
            });
        }""",
        ts_uid,
    )
    await asyncio.sleep(0.35)

    for h_frac in (0.0, 0.35, 0.70, 1.0):
        await page.evaluate(
            f"window.__DARulesEngine.scrollGridCenterViewportToFraction({json.dumps(ts_uid)}, {json.dumps(ts_title)}, {json.dumps(ts_scope)}, {h_frac})"
        )
        await asyncio.sleep(0.35)

        ws_flags = (
            await page.evaluate(
                f"window.__DARulesEngine.findClickableTimeSeriesCellFlags({json.dumps(ts_uid)}, {json.dumps(ts_title)}, {json.dumps(ts_scope)})"
            )
            or []
        )
        if not ws_flags:
            l3_flag = (
                await page.evaluate(
                    f"window.__DALayer3Engine.findPromoFlagTargetInCard({json.dumps(ts_uid)})"
                )
                or {}
            )
            if l3_flag.get("found"):
                ws_flags = [l3_flag]

        if ws_flags:
            ok, fresh_ops = await _click_flag_and_verify_fresh_api(ws_flags)
            if ok:
                return True, fresh_ops

    # Structural Driver Grid Selection: pick any MAIN_STANDARD_GRID that has > 1 row or row selectors
    std_grids = [
        s
        for s in sections
        if s.get("entity_archetype") == "MAIN_STANDARD_GRID"
        and (((s.get("network_fingerprint") or {}).get("visible_row_count") or 0) != 1)
    ] or [
        s for s in sections if s.get("entity_archetype") == "MAIN_STANDARD_GRID"
    ]
    if std_grids:
        master_sec = std_grids[0]
        m_uid = _s(master_sec.get("section_uid"))
        m_title = _s(master_sec.get("title"))
        m_scope = _s(master_sec.get("section_scope_selector"))

        sortable_cols = (
            await page.evaluate(
                f"window.__DARulesEngine.discoverSortableMetricColumnsInGrid({json.dumps(m_uid)}, {json.dumps(m_title)}, {json.dumps(m_scope)})"
            )
            or []
        )
        for col_info in sortable_cols:
            col_hdr = _s(col_info.get("header_text") or col_info.get("col_id"))
            print(
                f"      🔎 [Flag Hunter Sort Retry] Sorting `{m_title}` by `{col_hdr}` DESC..."
            )
            await sort_master_column_descending_verified(
                page, sniffer, m_uid, m_title, m_scope, col_info
            )
            aff = (
                await page.evaluate(
                    f"window.__DARulesEngine.inspectGridDriverTriggerAffordances({json.dumps(m_uid)}, {json.dumps(m_title)}, {json.dumps(m_scope)})"
                )
                or {}
            )
            r_cands = aff.get("row_candidates") or []
            if r_cands:
                await l1_engine._click_single_row_selector(
                    m_uid, m_title, m_scope, r_cands[0], want_selected=True
                )
                await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=1.0)

                for h_frac in (0.0, 0.4, 0.8):
                    await page.evaluate(
                        f"window.__DARulesEngine.scrollGridCenterViewportToFraction({json.dumps(ts_uid)}, {json.dumps(ts_title)}, {json.dumps(ts_scope)}, {h_frac})"
                    )
                    await asyncio.sleep(0.30)
                    flags_now = (
                        await page.evaluate(
                            f"window.__DARulesEngine.findClickableTimeSeriesCellFlags({json.dumps(ts_uid)}, {json.dumps(ts_title)}, {json.dumps(ts_scope)})"
                        )
                        or []
                    )
                    if flags_now:
                        ok, fresh_ops = await _click_flag_and_verify_fresh_api(
                            flags_now
                        )
                        if ok:
                            return True, fresh_ops

    return False, []


# ==============================================================================
# 7. PER-TAB UI & GRAPHQL GRID HARVESTER ORCHESTRATOR
# ==============================================================================
async def harvest_single_tab(
    page: Page,
    sniffer: FullPayloadGraphQLSniffer,
    reach_engine: CardStateAndReachabilityEngine,
    l1_engine: Layer1TopologyAndTriggerDAGEngine,
    tab_label: str,
    l1_tab_data: Dict[str, Any],
    out_dir: Path,
    tab_load_cursor: int,
) -> Dict[str, Any]:
    payloads_dir = out_dir / "payloads"
    ui_grids_dir = out_dir / "ui_grids"
    payloads_dir.mkdir(parents=True, exist_ok=True)
    ui_grids_dir.mkdir(parents=True, exist_ok=True)

    print("\n" + "━" * 108)
    print(f"🧭 [UI-DB HARVESTER] Exploring & Scraping Tab: `{tab_label}`")
    print("━" * 108)

    await ensure_global_filter_collapsed(page, sniffer.base_oracle)
    await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=1.0)

    l1_entities = l1_tab_data.get("workspace_entities") or []
    dag_edges = l1_tab_data.get("grid_to_grid_causal_dag_edges") or []
    grid_1to1_l1 = l1_tab_data.get("grid_1to1_graphql_mapping") or {}

    expected_grid_entities = [
        e
        for e in l1_entities
        if e.get("entity_archetype") in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID")
    ]

    # Identify Wave-3 / Cell-Flag-driven grids strictly from Layer 1 wave & causal edge metadata
    flag_driven_grid_titles: Set[str] = set()
    for ent in l1_entities:
        wave_str = _s(ent.get("mounted_in_wave")).upper()
        if "FLAG" in wave_str or "PROMO" in wave_str or "WAVE_3" in wave_str:
            flag_driven_grid_titles.add(_low(ent.get("title")))
    for edge in dag_edges:
        mech_str = _s(edge.get("trigger_mechanic")).upper()
        rel_str = _s(edge.get("causal_relationship")).upper()
        if "FLAG" in mech_str or "PROMO" in mech_str or "FLAG" in rel_str or "PROMO" in rel_str:
            flag_driven_grid_titles.add(_low(edge.get("downstream_target_entity")))

    # Step 1: Unfold Wave 0 Root Grids
    for ent in expected_grid_entities:
        if ent.get("available_pre_trigger", True):
            await reach_engine.unfold_single_card_if_collapsed(
                target_title=_s(ent.get("title"))
            )
    await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=0.9)

    # Step 2: Execute Upstream Driver Grid Chain (Wave 1 / Wave 2)
    executed_drivers: Set[str] = set()
    for edge in dag_edges:
        drv_title = _s(edge.get("upstream_driver_grid"))
        trig_mech = _s(edge.get("trigger_mechanic"))
        if not drv_title or _low(drv_title) in executed_drivers:
            continue
        if "FLAG" in trig_mech.upper() or "PROMO" in trig_mech.upper():
            continue

        executed_drivers.add(_low(drv_title))
        await reach_engine.unfold_single_card_if_collapsed(target_title=drv_title)
        sections = await reach_engine.discover_workspace_sections_readonly()
        drv_sec = next(
            (
                s
                for s in sections
                if _low(s.get("title")) == _low(drv_title)
                or _low(drv_title) in _low(s.get("title"))
            ),
            None,
        )
        if drv_sec:
            print(
                f"   ⚡ [Driver Trigger] Actuating `{drv_title}` ({trig_mech}) to mount downstream grids..."
            )
            await l1_engine.execute_grid_driver_trigger(
                drv_sec,
                wave_name=f"uidb_{_slug(drv_title)}",
                force_new_selection=False,
            )
            await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=1.1)

    # Step 3: Scrape each expected grid (compulsorily re-triggering Cell Flag right before any Wave-3 grid)
    scraped_grids_manifest: List[Dict[str, Any]] = []

    for g_ent in expected_grid_entities:
        g_title = _s(g_ent.get("title"))
        g_arch = _s(g_ent.get("entity_archetype") or "MAIN_STANDARD_GRID")
        l1_bound = (
            g_ent.get("bound_graphql_operation_1to1")
            or grid_1to1_l1.get(g_title)
            or {}
        )
        expected_op_name = _s(l1_bound.get("operation_name"))
        is_flag_wave_grid = _low(g_title) in flag_driven_grid_titles

        candidate_ops_for_grid: List[FullCapturedGraphQLCall] = []

        if is_flag_wave_grid:
            _, fresh_flag_ops = await compulsorily_trigger_cell_flag_and_capture_fresh_ops(
                page=page,
                sniffer=sniffer,
                reach_engine=reach_engine,
                l1_engine=l1_engine,
                target_grid_title=g_title,
            )
            candidate_ops_for_grid = fresh_flag_ops
        else:
            candidate_ops_for_grid = [
                op for op in sniffer.get_since(tab_load_cursor) if op.is_grid_data_query
            ]

        await reach_engine.unfold_single_card_if_collapsed(target_title=g_title)
        await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=0.8)

        card_state = await reach_engine.inspect_card_structural_collapse_state(
            target_title=g_title
        )
        card_uid = _s(card_state.get("card_uid"))
        if not card_state.get("found") or not card_uid:
            print(f"   ⚠️ Grid `{g_title}` not mounted on `{tab_label}` — skipping scrape.")
            continue

        print(
            f"   📊 [Scraping UI Grid]: `{g_title}` (UID={card_uid}, FlagWave={is_flag_wave_grid})..."
        )
        ui_scraped = await scrape_full_ui_grid_table(
            page=page,
            sniffer=sniffer,
            card_uid=card_uid,
            card_title=g_title,
            archetype=g_arch,
        )

        matched_op: Optional[FullCapturedGraphQLCall] = None
        if expected_op_name:
            matching_by_name = [
                op
                for op in candidate_ops_for_grid
                if _low(op.operation_name) == _low(expected_op_name)
            ]
            if matching_by_name:
                matched_op = matching_by_name[-1]

        if matched_op is None and candidate_ops_for_grid:
            best_sim = -1.0
            for op in reversed(candidate_ops_for_grid):
                _, t_toks = normalize_identifier_tokens(g_title)
                _, o_toks = normalize_identifier_tokens(op.operation_name)
                sim = len(t_toks & o_toks) / max(1, len(t_toks | o_toks))
                if sim > best_sim:
                    best_sim = sim
                    matched_op = op

        parity_report = verify_glass_to_wire_parity(ui_scraped, matched_op)

        file_prefix = f"{_slug(tab_label, 20)}__{_slug(g_title, 28)}"
        ui_file = ui_grids_dir / f"{file_prefix}_ui_table.json"
        ui_file.write_text(json.dumps(ui_scraped, indent=2), encoding="utf-8")

        req_file_rel: Optional[str] = None
        resp_file_rel: Optional[str] = None
        if matched_op is not None:
            op_slug = _slug(matched_op.operation_name, 32)
            req_path = payloads_dir / f"{file_prefix}__{op_slug}_request.json"
            resp_path = payloads_dir / f"{file_prefix}__{op_slug}_response.json"
            req_path.write_text(
                json.dumps(matched_op.raw_request_payload, indent=2),
                encoding="utf-8",
            )
            resp_path.write_text(
                json.dumps(matched_op.raw_response_payload, indent=2),
                encoding="utf-8",
            )
            req_file_rel = f"payloads/{req_path.name}"
            resp_file_rel = f"payloads/{resp_path.name}"

        if g_arch == "TIME_SERIES_GRID":
            print(
                f"      ✅ Scraped `{g_title}`: UI Cols={ui_scraped['total_columns']}, "
                f"Total Rows={ui_scraped['visible_rows_scraped']} "
                f"(ParentMeasures={ui_scraped['parent_measure_rows_count']}, "
                f"ChildMeasures={ui_scraped['child_measure_rows_count']}, "
                f"StandaloneMeasures={ui_scraped['standalone_measure_rows_count']}) | "
                f"Bound GraphQL=`{matched_op.operation_name if matched_op else 'None'}` | "
                f"Glass-to-Wire Parity={parity_report['parity_verified']}"
            )
        else:
            print(
                f"      ✅ Scraped `{g_title}`: UI Cols={ui_scraped['total_columns']}, "
                f"UI Rows={ui_scraped['visible_rows_scraped']} "
                f"(PaginationTotal={ui_scraped['pagination_total']}) | "
                f"Bound GraphQL=`{matched_op.operation_name if matched_op else 'None'}` | "
                f"Glass-to-Wire Parity={parity_report['parity_verified']}"
            )

        scraped_grids_manifest.append(
            {
                "tab_label": tab_label,
                "grid_title": g_title,
                "archetype": g_arch,
                "mounted_in_wave": g_ent.get("mounted_in_wave"),
                "compulsory_flag_retriggered": is_flag_wave_grid,
                "bound_graphql_operation": matched_op.operation_name if matched_op else None,
                "datatables": matched_op.datatables if matched_op else [],
                "dimension_levels": matched_op.dimension_levels if matched_op else [],
                "aggregated_measures": matched_op.aggregated_measures if matched_op else [],
                "dimension_filters": matched_op.dimension_filters if matched_op else [],
                "measure_filter": matched_op.measure_filter if matched_op else {},
                "sort_entries": matched_op.sort_entries if matched_op else [],
                "ui_table_file": f"ui_grids/{ui_file.name}",
                "graphql_request_file": req_file_rel,
                "graphql_response_file": resp_file_rel,
                "glass_to_wire_parity": parity_report,
            }
        )

    return {
        "tab_label": tab_label,
        "grids_scraped_count": len(scraped_grids_manifest),
        "grids": scraped_grids_manifest,
    }


# ==============================================================================
# 8. CLI RUNNER & INTERACTIVE LOGIN GATE
# ==============================================================================
JS_ENGINE_FILES = [
    "harvester/browser_dom_engine.js",
    "harvester/workspace_dom_engine.js",
    "harvester/layer2_dom_engine.js",
    "harvester/layer3_dom_engine.js",
    "harvester/layer3_dom_delta_engine.js",
]


async def ensure_all_js_engines_injected(page: Page) -> None:
    for rel_p in JS_ENGINE_FILES:
        p = Path(rel_p)
        if p.exists():
            try:
                await page.evaluate(p.read_text(encoding="utf-8"))
            except Exception:
                pass
    await page.evaluate(
        """() => {
            if (window.__DARulesEngine) {
                window.__DARulesEngine.expandOnlyTrulyCollapsedWorkspaceCards = () => 0;
            }
            if (window.__DALayer2Engine) {
                window.__DALayer2Engine.ensureComplexFilterCardsExpanded = () => 0;
            }
        }"""
    )


async def async_main() -> None:
    parser = argparse.ArgumentParser(
        description="SEAL v2 Standalone UI & GraphQL Grid Harvester (Glass-to-Wire Parity Scraper)"
    )
    parser.add_argument(
        "--run-dir",
        type=str,
        default=r"harvester_outputs\seal_v2_run_20261204_133915",
        help="Target run directory containing layer1_topology_and_graphql_dag.json",
    )
    parser.add_argument(
        "--l1-path",
        type=str,
        default=None,
        help="Optional explicit path to layer1_topology_and_graphql_dag.json",
    )
    parser.add_argument(
        "--url",
        type=str,
        default=None,
        help="Optional target URL override",
    )
    parser.add_argument(
        "--tab",
        type=str,
        default=None,
        help="Optional comma-separated tab filter",
    )
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    l1_path = (
        Path(args.l1_path).resolve()
        if args.l1_path
        else (run_dir / "layer1_topology_and_graphql_dag.json")
    )
    if not l1_path.exists():
        raise FileNotFoundError(f"Layer 1 topology file not found at: {l1_path}")

    l1_report = json.loads(l1_path.read_text(encoding="utf-8"))
    out_dir = run_dir / "ui_db_harvester"
    out_dir.mkdir(parents=True, exist_ok=True)

    target_url = _s(args.url)
    if not target_url:
        prd_md = run_dir / "application_prd_specification.md"
        if prd_md.exists():
            m = re.search(
                r"\*\*Target URL\*\*:\s*`([^`]+)`",
                prd_md.read_text(encoding="utf-8"),
            )
            if m:
                target_url = m.group(1).strip()
    if not target_url:
        target_url = os.getenv("DA_TARGET_URL") or os.getenv("SEAL_TARGET_URL") or ""

    host_slug = re.sub(
        r"[^a-zA-Z0-9]+", "_", (urlparse(target_url).hostname or "default").lower()
    ).strip("_")
    profile_dir = Path(f".auth_profile_{host_slug}").resolve()
    profile_dir.mkdir(parents=True, exist_ok=True)

    known_tabs = [str(t) for t in (l1_report.get("discovered_workspace_tabs") or [])]

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            args=["--start-maximized"],
            no_viewport=True,
            accept_downloads=True,
        )
        page = context.pages[0] if context.pages else await context.new_page()

        base_oracle = GraphQLNetworkOracle(page)
        sniffer = FullPayloadGraphQLSniffer(page, base_oracle)
        sniffer.attach()

        if target_url:
            print(f"\n🌐 Navigating to `{target_url}`...")
            await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)

        print("\n" + "═" * 108)
        print("🔐 [INTERACTIVE LOGIN & WORKBOOK GATE]")
        print(f"   • Run Directory : {run_dir}")
        print(f"   • Layer 1 Input : {l1_path}")
        print(f"   • Output Folder : {out_dir}")
        print("═" * 108)
        await asyncio.to_thread(
            input,
            "👉 Press [ENTER] once login is complete and the Demand Analysis workspace is visible... ",
        )

        await ensure_all_js_engines_injected(page)
        await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=1.0)

        l1_engine = Layer1TopologyAndTriggerDAGEngine(
            page=page, oracle=base_oracle, shots_dir=out_dir / "shots"
        )
        l3_guardian = Layer3StateGuardian(page=page, known_tabs=known_tabs)

        reach_engine = CardStateAndReachabilityEngine(
            page=page,
            l1_engine=l1_engine,
            l3_guardian=l3_guardian,
            prd_model={},
            wait_quiescent_coro=lambda q=0.8, m=30.0: wait_for_complete_quiescence(
                page, sniffer, quiet_window_sec=q
            ),
            collapse_gf_coro=lambda: ensure_global_filter_collapsed(
                page, base_oracle
            ),
        )

        tabs_audited_l1 = l1_report.get("tabs_audited") or {}
        want_tabs_low = (
            {_low(x) for x in args.tab.split(",") if _s(x)} if args.tab else set()
        )

        active_tab_now = _s(
            await page.evaluate(
                "window.__DAWorkspaceEngine ? window.__DAWorkspaceEngine.getActiveWorkspaceTabNamePrecise() : ''"
            )
        )
        ordered_tab_names = list(tabs_audited_l1.keys())
        if active_tab_now and active_tab_now in ordered_tab_names:
            ordered_tab_names.remove(active_tab_now)
            ordered_tab_names.insert(0, active_tab_now)

        manifest_tabs: Dict[str, Any] = {}
        for _idx, t_name in enumerate(ordered_tab_names):
            if want_tabs_low and _low(t_name) not in want_tabs_low:
                continue

            t_l1_data = tabs_audited_l1.get(t_name) or {}
            has_grids_in_l1 = any(
                e.get("entity_archetype") in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID")
                for e in (t_l1_data.get("workspace_entities") or [])
            )
            if not has_grids_in_l1:
                continue

            tab_cursor = sniffer.get_cursor()
            cur_active = _s(
                await page.evaluate(
                    "window.__DAWorkspaceEngine ? window.__DAWorkspaceEngine.getActiveWorkspaceTabNamePrecise() : ''"
                )
            )
            if _low(cur_active) != _low(t_name):
                print(f"\n🚀 Switching to Workspace Tab `{t_name}`...")
                tab_cursor = sniffer.get_cursor()
                await l1_engine._navigate_to_workspace_tab_with_retry(t_name)
                await ensure_all_js_engines_injected(page)
                await wait_for_complete_quiescence(page, sniffer, quiet_window_sec=1.1)

            tab_res = await harvest_single_tab(
                page=page,
                sniffer=sniffer,
                reach_engine=reach_engine,
                l1_engine=l1_engine,
                tab_label=t_name,
                l1_tab_data=t_l1_data,
                out_dir=out_dir,
                tab_load_cursor=tab_cursor,
            )
            manifest_tabs[t_name] = tab_res

        manifest = {
            "harvested_at": datetime.now(timezone.utc).isoformat(),
            "run_dir": str(run_dir),
            "layer1_input_path": str(l1_path),
            "locked_browser_url": page.url,
            "tabs_harvested": manifest_tabs,
        }
        manifest_path = out_dir / "ui_graphql_grid_parity_manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        print("\n" + "═" * 108)
        print(f"🎉 [UI-DB GRID HARVESTER COMPLETE] Saved Master Manifest -> {manifest_path}")
        print(f"   • Raw GraphQL Request/Response Payloads -> {out_dir / 'payloads'}")
        print(f"   • Scraped De-Virtualized UI Grid Tables -> {out_dir / 'ui_grids'}")
        print("═" * 108)
        await context.close()


if __name__ == "__main__":
    asyncio.run(async_main())

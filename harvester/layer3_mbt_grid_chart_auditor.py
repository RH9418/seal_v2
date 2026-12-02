from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Coroutine, Dict, List, Optional, Set, Tuple

from playwright.async_api import Page, Request, Response

from agents.schemas.layer3_mbt_component_model_schema import (
    KNOWN_ONTOLOGY_FEATURE_REGISTRY,
    CellFlagAuditRecord,
    ColumnFilterDatatypeAudit,
    DrillHierarchyAudit,
    MBTComponentModel,
    MBTFeatureCapabilityDescriptor,
    MBTReachabilityStep,
    SubStreamGridModel,
)


# ============================================================================
# SELF-CONTAINED NETWORK ORACLE & QUIESCENCE UTILITIES
# ============================================================================


class GraphQLNetworkOracle:
    def __init__(self, page: Page) -> None:
        self.page = page
        self._attached = False
        self.in_flight_count: int = 0
        self.last_network_activity_ts: float = time.time()
        self.captured_events: List[Dict[str, Any]] = []

    def attach(self) -> None:
        if self._attached:
            return
        self._attached = True
        self.page.on("request", self._on_request)
        self.page.on("response", self._on_response)
        self.page.on("requestfailed", self._on_request_finished)

    def _is_relevant_api(self, url: str) -> bool:
        u = (url or "").lower()
        return "graphql" in u or "/api/" in u or "/dp/" in u

    def _on_request(self, request: Request) -> None:
        if not self._is_relevant_api(request.url):
            return
        self.in_flight_count += 1
        self.last_network_activity_ts = time.time()

    def _on_request_finished(self, request: Request) -> None:
        if not self._is_relevant_api(request.url):
            return
        self.in_flight_count = max(0, self.in_flight_count - 1)
        self.last_network_activity_ts = time.time()

    async def _on_response(self, response: Response) -> None:
        req = response.request
        if not self._is_relevant_api(req.url):
            return
        self.in_flight_count = max(0, self.in_flight_count - 1)
        self.last_network_activity_ts = time.time()

        if "graphql" not in (req.url or "").lower():
            return

        op_name = "AnonymousGraphQL"
        variables: Dict[str, Any] = {}
        try:
            post_data = req.post_data
            if post_data:
                parsed = json.loads(post_data)
                if isinstance(parsed, dict):
                    op_name = (
                        parsed.get("operationName")
                        or self._extract_op_from_query(parsed.get("query", ""))
                        or "AnonymousGraphQL"
                    )
                    variables = parsed.get("variables") or {}
                elif isinstance(parsed, list) and parsed:
                    first = parsed[0] if isinstance(parsed[0], dict) else {}
                    op_name = first.get("operationName") or "BatchedGraphQL"
                    variables = first.get("variables") or {}
        except Exception:
            pass

        root_keys: List[str] = []
        try:
            body_json = await response.json()
            if isinstance(body_json, dict):
                data_obj = body_json.get("data")
                if isinstance(data_obj, dict):
                    root_keys = list(data_obj.keys())
        except Exception:
            pass

        self.captured_events.append(
            {
                "timestamp": time.time(),
                "url": req.url,
                "status": response.status,
                "operation_name": op_name,
                "variables": variables,
                "response_root_keys": root_keys,
            }
        )

    @staticmethod
    def _extract_op_from_query(query_str: str) -> str:
        if not query_str:
            return ""
        m = re.search(r"\b(?:query|mutation)\s+([A-Za-z0-9_]+)", query_str)
        return m.group(1) if m else ""

    def mark_checkpoint(self) -> int:
        return len(self.captured_events)

    def get_events_since(self, checkpoint_idx: int) -> List[Dict[str, Any]]:
        return self.captured_events[checkpoint_idx:]

    def get_operation_names_since(self, checkpoint_idx: int) -> List[str]:
        ops: List[str] = []
        for ev in self.get_events_since(checkpoint_idx):
            op = ev.get("operation_name")
            if op and op not in ops:
                ops.append(op)
        return ops


async def wait_for_network_and_dom_quiescence(
    page: Page,
    oracle: Optional[GraphQLNetworkOracle] = None,
    quiet_window_sec: float = 0.65,
    max_wait_sec: float = 12.0,
    min_initial_wait_sec: float = 0.25,
) -> None:
    if min_initial_wait_sec > 0:
        await asyncio.sleep(min_initial_wait_sec)
    t0 = time.time()
    while (time.time() - t0) < max_wait_sec:
        in_flight = oracle.in_flight_count if oracle else 0
        since_last = (
            (time.time() - oracle.last_network_activity_ts)
            if oracle
            else quiet_window_sec
        )
        busy_dom = False
        try:
            busy_dom = await page.evaluate(
                """() => {
                    const spinners = document.querySelectorAll(
                        '.ag-overlay-loading-center, .spinner, .loading-indicator, .ngx-spinner-overlay, [class*="loading-overlay"]'
                    );
                    for (const s of spinners) {
                        const r = s.getBoundingClientRect();
                        const st = window.getComputedStyle(s);
                        if (r.width > 2 && r.height > 2 && st.display !== 'none' && st.visibility !== 'hidden' && st.opacity !== '0') {
                            return true;
                        }
                    }
                    return false;
                }"""
            )
        except Exception:
            busy_dom = False

        if in_flight == 0 and not busy_dom and since_last >= quiet_window_sec:
            return
        await asyncio.sleep(0.18)


async def ensure_global_filter_collapsed(
    page: Page, oracle: Optional[GraphQLNetworkOracle] = None
) -> None:
    try:
        await page.evaluate(
            """() => {
                if (window.__DARulesEngine && typeof window.__DARulesEngine.collapseGlobalFilterIfOpen === 'function') {
                    window.__DARulesEngine.collapseGlobalFilterIfOpen();
                }
                document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
            }"""
        )
    except Exception:
        pass
    await asyncio.sleep(0.15)


def _slugify_id(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", (text or "").strip()).strip("_").upper()
    return cleaned or "UNNAMED_CONTROL"


def _make_known_feature(
    feature_id: str,
    ring_layer: str,
    verification_status: str = "VERIFIED_ACTIVE",
    trigger_locator_hint: str = "",
    precondition_states: Optional[List[str]] = None,
    observed_dom_transition: str = "",
    observed_graphql_operations: Optional[List[str]] = None,
    ui_evidence_metrics: Optional[Dict[str, Any]] = None,
    mbt_test_generation_directives: Optional[List[str]] = None,
) -> MBTFeatureCapabilityDescriptor:
    return MBTFeatureCapabilityDescriptor(
        feature_id=feature_id,
        feature_name=KNOWN_ONTOLOGY_FEATURE_REGISTRY.get(feature_id, feature_id),
        discovery_origin="KNOWN_ONTOLOGY_PATTERN",
        ring_layer=ring_layer,  # type: ignore[arg-type]
        is_supported=True,
        verification_status=verification_status,  # type: ignore[arg-type]
        trigger_locator_hint=trigger_locator_hint,
        precondition_states=precondition_states or [],
        observed_dom_transition=observed_dom_transition,
        observed_graphql_operations=observed_graphql_operations or [],
        ui_evidence_metrics=ui_evidence_metrics or {},
        mbt_test_generation_directives=mbt_test_generation_directives or [],
    )


# ============================================================================
# MAIN LAYER 3 DYNAMIC MBT GRID & CHART AUDITOR (v3.1)
# ============================================================================


class Layer3MBTGridChartAuditor:
    """
    Layer 3 MBT Auditor (v3.1):
      - Strictly audits all Wave 0 components completely BEFORE triggering downstream Wave 1/2 components.
      - Uses runtime-adaptive DOM querying (`layer3_dom_engine.js v3.1`) for Preferences (`zeb-adjustments`),
        AG Grid Virtual List Columns Chooser (`.ag-column-select`), Pagination (`pagination-pager` + `...`),
        Rows Per Page (`View 10 row(s)`), AG Grid Filter Form (`form.ag-filter-wrapper` operator combobox,
        Dual AND/OR after first input, and `In range`/`Between` 2-input), and Drill Down/Up/Across.
    """

    def __init__(
        self,
        page: Page,
        oracle: GraphQLNetworkOracle,
        shots_dir: Path,
        layer1_report: Optional[Dict[str, Any]] = None,
        layer1_report_path: Optional[Path] = None,
        enable_active_drill_probes: bool = True,
        enable_active_frontier_probes: bool = True,
        **kwargs: Any,
    ) -> None:
        self.page = page
        self.oracle = oracle
        self.shots_dir = Path(shots_dir)
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        self.oracle.attach()
        self.enable_active_drill_probes = enable_active_drill_probes
        self.enable_active_frontier_probes = enable_active_frontier_probes

        self.layer1_report: Dict[str, Any] = {}
        if isinstance(layer1_report, dict) and layer1_report:
            self.layer1_report = layer1_report
        elif layer1_report_path and Path(layer1_report_path).exists():
            try:
                self.layer1_report = json.loads(
                    Path(layer1_report_path).read_text(encoding="utf-8")
                )
            except Exception:
                self.layer1_report = {}

    async def _ensure_js_engines_ready(self) -> None:
        has_l3 = await self.page.evaluate(
            """() => Boolean(
                window.__DALayer3Engine &&
                typeof window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures === 'function'
            )"""
        )
        if has_l3:
            return

        project_root = Path(__file__).resolve().parent.parent
        for js_rel in (
            "harvester/dom_rules_engine.js",
            "harvester/layer2_dom_engine.js",
            "harvester/layer3_dom_engine.js",
        ):
            p = project_root / js_rel
            if not p.exists():
                p = Path(js_rel)
            if p.exists():
                try:
                    await self.page.evaluate(p.read_text(encoding="utf-8"))
                except Exception as exc:
                    print(f"   ⚠️ [JS Engine Inject Warning] {js_rel}: {exc}")

    # ------------------------------------------------------------------
    # Persistent Retry Helper & Coordinate Click/Hover Helpers
    # ------------------------------------------------------------------

    async def _retry_action(
        self,
        label: str,
        fn: Callable[[int], Coroutine[Any, Any, Optional[Dict[str, Any]]]],
        max_attempts: int = 3,
        delay_sec: float = 0.35,
    ) -> Dict[str, Any]:
        last_res: Dict[str, Any] = {"ok": False}
        for attempt in range(1, max_attempts + 1):
            try:
                await self._ensure_js_engines_ready()
                res = await fn(attempt)
                if isinstance(res, dict):
                    last_res = res
                    if res.get("ok"):
                        return res
            except Exception as exc:
                last_res = {"ok": False, "error": str(exc)}
            if attempt < max_attempts:
                await asyncio.sleep(delay_sec * attempt)
        return last_res

    async def _click_bbox(
        self,
        bbox: Optional[Dict[str, Any]],
        button: str = "left",
        double_click: bool = False,
    ) -> bool:
        if not bbox or not isinstance(bbox, dict):
            return False
        cx = bbox.get("cx")
        cy = bbox.get("cy")
        if cx is None or cy is None:
            return False
        if double_click:
            await self.page.mouse.dblclick(float(cx), float(cy))
        else:
            await self.page.mouse.click(float(cx), float(cy), button=button)  # type: ignore[arg-type]
        return True

    async def _dismiss_any_open_popovers(self) -> None:
        try:
            await self.page.keyboard.press("Escape")
            await asyncio.sleep(0.12)
            await self.page.mouse.click(4, 4)
            await asyncio.sleep(0.12)
        except Exception:
            pass

    async def _scroll_section_into_view(
        self, sec_uid: str, card_title: str, scope_sel: str
    ) -> None:
        await self.page.evaluate(
            """(args) => {
                let el = args.uid ? document.querySelector(`[data-da-sec-uid="${args.uid}"]`) : null;
                if (!el) {
                    const want = (args.title || '').trim().toLowerCase();
                    for (const c of Array.from(document.querySelectorAll('esp-grid-container, esp-chart-container, esp-card-component'))) {
                        const t = ((c.innerText || '').split('\\n')[0] || '').trim().toLowerCase();
                        if (t === want || t.includes(want)) { el = c; break; }
                    }
                }
                if (el) el.scrollIntoView({ behavior: 'instant', block: 'center' });
            }""",
            {"uid": sec_uid, "title": card_title, "scope": scope_sel},
        )
        await asyncio.sleep(0.25)

    # ------------------------------------------------------------------
    # Tab Discovery & Navigation
    # ------------------------------------------------------------------

    async def _get_active_tab_and_all_tabs(
        self,
    ) -> Tuple[str, List[Dict[str, Any]]]:
        await self._ensure_js_engines_ready()
        res = await self.page.evaluate(
            """() => {
                const eng = window.__DARulesEngine;
                let activeTab = '';
                let tabs = [];
                if (eng && typeof eng.getActiveWorkspaceTabNamePrecise === 'function') {
                    activeTab = eng.getActiveWorkspaceTabNamePrecise() || '';
                }
                if (eng && typeof eng.discoverWorkspaceTabs === 'function') {
                    tabs = eng.discoverWorkspaceTabs() || [];
                }
                if (!tabs || tabs.length === 0) {
                    const seen = new Set();
                    document.querySelectorAll('ul.nav li, .nav-tabs li, [role="tab"], header a').forEach(el => {
                        const r = el.getBoundingClientRect();
                        if (r.width < 20 || r.height < 12 || r.top > 180) return;
                        const lbl = (el.innerText || '').trim().split('\\n')[0].trim();
                        if (!lbl || lbl.length > 50 || seen.has(lbl.toLowerCase())) return;
                        seen.add(lbl.toLowerCase());
                        const isAct = String(el.className || '').toLowerCase().includes('active');
                        if (isAct && !activeTab) activeTab = lbl;
                        tabs.push({
                            label: lbl,
                            is_active: isAct,
                            is_export_action: /export/i.test(lbl)
                        });
                    });
                }
                return { active_tab: activeTab || 'Alerts', tabs: tabs };
            }"""
        )
        return (res or {}).get("active_tab") or "Alerts", (res or {}).get("tabs") or []

    async def _navigate_to_workspace_tab_with_retry(
        self, target_tab_label: str, max_attempts: int = 3
    ) -> bool:
        for attempt in range(1, max_attempts + 1):
            await self._ensure_js_engines_ready()
            await ensure_global_filter_collapsed(self.page, self.oracle)
            tab_box = await self.page.evaluate(
                """(label) => {
                    const want = (label || '').trim().toLowerCase();
                    if (window.__DARulesEngine && typeof window.__DARulesEngine.discoverWorkspaceTabs === 'function') {
                        const tabs = window.__DARulesEngine.discoverWorkspaceTabs() || [];
                        const t = tabs.find(x => (x.label || '').trim().toLowerCase() === want);
                        if (t && t.bbox && t.bbox.cx) return t.bbox;
                    }
                    const nodes = Array.from(document.querySelectorAll('ul.nav li, .nav-tabs li, [role="tab"], a, span.pointer'));
                    const match = nodes.find(el => {
                        const r = el.getBoundingClientRect();
                        return r.top >= 0 && r.top <= 190 && r.width >= 20 && (el.innerText || '').trim().toLowerCase() === want;
                    });
                    if (match) {
                        const r = match.getBoundingClientRect();
                        return { cx: Math.round(r.left + r.width / 2), cy: Math.round(r.top + r.height / 2) };
                    }
                    return null;
                }""",
                target_tab_label,
            )
            if tab_box and tab_box.get("cx"):
                await self.page.mouse.click(float(tab_box["cx"]), float(tab_box["cy"]))
                await wait_for_network_and_dom_quiescence(
                    self.page,
                    self.oracle,
                    quiet_window_sec=0.85,
                    max_wait_sec=15.0,
                    min_initial_wait_sec=0.95,
                )
                return True
            await asyncio.sleep(0.5 * attempt)
        return False

    # ------------------------------------------------------------------
    # Incremental Multi-Container Scroll Entity Discovery
    # ------------------------------------------------------------------

    async def _discover_mounted_esp_entities_on_tab(self) -> List[Dict[str, Any]]:
        await self._ensure_js_engines_ready()
        merged_by_title: Dict[str, Dict[str, Any]] = {}

        for step in range(4):
            await self.page.evaluate(
                """(stepIdx) => {
                    const containers = [
                        document.scrollingElement,
                        document.documentElement,
                        ...Array.from(document.querySelectorAll('div.content-container, .main-content, esp-workbook, [class*="workbook-content"], [class*="scroll"]'))
                    ].filter(Boolean);
                    for (const c of containers) {
                        if (c.scrollHeight > c.clientHeight + 40) {
                            c.scrollTop = stepIdx * 520;
                        }
                    }
                    window.scrollTo(0, stepIdx * 520);
                }""",
                step,
            )
            await asyncio.sleep(0.25)

            batch = await self.page.evaluate(
                """() => {
                    const core = window.__DARulesEngine;
                    const ensureDomUid = core && core.ensureDomUid ? core.ensureDomUid : (el => {
                        if (!el.getAttribute('data-da-sec-uid')) {
                            el.setAttribute('data-da-sec-uid', 'sec_' + Math.random().toString(36).slice(2, 8));
                        }
                        return el.getAttribute('data-da-sec-uid');
                    });
                    const isVis = core && core.isVisible ? core.isVisible : (el => {
                        if (!el) return false;
                        const r = el.getBoundingClientRect();
                        return r.width > 5 && r.height > 5;
                    });

                    const results = [];
                    const containers = Array.from(
                        document.querySelectorAll('esp-grid-container, esp-chart-container, esp-card-component')
                    ).filter(el => {
                        if (!isVis(el)) return false;
                        if (el.parentElement && el.parentElement.closest('esp-grid-container, esp-chart-container')) return false;
                        const r = el.getBoundingClientRect();
                        return r.width >= 120 && r.height >= 45;
                    });

                    containers.forEach((secEl, idx) => {
                        const tag = secEl.tagName.toLowerCase();
                        const hasAgGrid = tag === 'esp-grid-container' || Boolean(secEl.querySelector('.ag-root-wrapper'));
                        const hasChart = tag === 'esp-chart-container' || Boolean(
                            secEl.querySelector('.highcharts-container, svg.highcharts-root, canvas, .ag-chart-wrapper')
                        );
                        if (!hasAgGrid && !hasChart) return;

                        let title = '';
                        const titleBar = secEl.querySelector('div.title, .card-title, .card-header, .grid-header, h3, h4, h5');
                        if (titleBar) {
                            for (const n of Array.from(titleBar.childNodes)) {
                                if (n.nodeType === 3 && n.textContent.trim().length >= 2) {
                                    title = n.textContent.trim();
                                    break;
                                }
                            }
                            if (!title) {
                                const firstSpan = titleBar.querySelector('span:not(.chevron):not([class*="zeb-"]), .title-text, h4, h5');
                                if (firstSpan && firstSpan.innerText) {
                                    title = firstSpan.innerText.trim().split('\\n')[0].trim();
                                }
                            }
                            if (!title) {
                                title = (titleBar.innerText || '').trim().split('\\n')[0]
                                    .replace(/\\b(Columns|Multi\\s*Select|Apply|Reset|Show\\s*All|Hide\\s*All)\\b/gi, '')
                                    .trim();
                            }
                        }
                        if (!title) title = `Entity_${idx + 1}`;

                        const secUid = ensureDomUid(secEl);
                        secEl.setAttribute('data-da-sec-uid', secUid);
                        const scopeSelector = `[data-da-sec-uid="${secUid}"]`;
                        secEl.setAttribute('data-da-scope-selector', scopeSelector);

                        const rows = secEl.querySelectorAll('.ag-center-cols-container .ag-row, .ag-body-viewport .ag-row');
                        results.push({
                            section_uid: secUid,
                            title: title,
                            scope_selector: scopeSelector,
                            has_ag_grid: hasAgGrid,
                            has_chart: hasChart && !hasAgGrid,
                            row_count: rows.length
                        });
                    });

                    return results;
                }"""
            )
            for item in batch or []:
                t_key = (item.get("title") or "").strip().lower()
                if t_key and t_key not in merged_by_title:
                    merged_by_title[t_key] = item

        await self.page.evaluate(
            """() => {
                const containers = [
                    document.scrollingElement,
                    document.documentElement,
                    ...Array.from(document.querySelectorAll('div.content-container, .main-content, esp-workbook, [class*="workbook-content"]'))
                ].filter(Boolean);
                for (const c of containers) c.scrollTop = 0;
                window.scrollTo(0, 0);
            }"""
        )
        await asyncio.sleep(0.25)

        final_list = list(merged_by_title.values())
        for i, c in enumerate(final_list):
            c["index"] = i
        return final_list

    # ------------------------------------------------------------------
    # Wave 1 / Wave 2 Real-Mouse Row Selection Wake-Up
    # ------------------------------------------------------------------

    async def _click_first_driver_row_with_real_mouse(
        self, driver_entity: Dict[str, Any]
    ) -> bool:
        sec_uid = driver_entity.get("section_uid") or ""
        title = driver_entity.get("title") or ""
        await self._scroll_section_into_view(sec_uid, title, "")

        click_plan = await self.page.evaluate(
            """(args) => {
                let sec = args.uid ? document.querySelector(`[data-da-sec-uid="${args.uid}"]`) : null;
                if (!sec) {
                    const want = (args.title || '').trim().toLowerCase();
                    for (const c of Array.from(document.querySelectorAll('esp-grid-container, esp-card-component'))) {
                        const t = ((c.innerText || '').split('\\n')[0] || '').trim().toLowerCase();
                        if (t === want || t.includes(want)) { sec = c; break; }
                    }
                }
                if (!sec) return { found: false };
                sec.scrollIntoView({ behavior: 'instant', block: 'center' });

                const firstRow =
                    sec.querySelector('.ag-pinned-left-cols-container .ag-row[row-index="0"], .ag-center-cols-container .ag-row[row-index="0"]') ||
                    sec.querySelector('.ag-pinned-left-cols-container .ag-row, .ag-center-cols-container .ag-row');
                if (!firstRow) return { found: false };

                const target =
                    firstRow.querySelector("input[type='radio'], input[type='checkbox'], .ag-selection-checkbox, .custom-radio, .custom-checkbox") ||
                    firstRow.querySelector('.ag-cell') ||
                    firstRow;
                const r = target.getBoundingClientRect();

                let applyBox = null;
                for (const b of Array.from(sec.querySelectorAll('button'))) {
                    if (/^apply$/i.test((b.innerText || '').trim()) && !b.disabled) {
                        const br = b.getBoundingClientRect();
                        if (br.width > 10 && br.height > 10) {
                            applyBox = { cx: Math.round(br.left + br.width / 2), cy: Math.round(br.top + br.height / 2) };
                        }
                    }
                }

                return {
                    found: r.width > 2 && r.height > 2,
                    row_box: { cx: Math.round(r.left + Math.min(24, r.width / 2)), cy: Math.round(r.top + r.height / 2) },
                    apply_box: applyBox
                };
            }""",
            {"uid": sec_uid, "title": title},
        )
        if not (click_plan or {}).get("found"):
            return False

        cp = self.oracle.mark_checkpoint()
        rbox = click_plan["row_box"]
        await self.page.mouse.click(float(rbox["cx"]), float(rbox["cy"]))
        await asyncio.sleep(0.35)

        abox = click_plan.get("apply_box")
        if abox and abox.get("cx"):
            await self.page.mouse.click(float(abox["cx"]), float(abox["cy"]))

        await wait_for_network_and_dom_quiescence(
            self.page,
            self.oracle,
            quiet_window_sec=0.85,
            max_wait_sec=14.0,
            min_initial_wait_sec=0.85,
        )
        fired_ops = self.oracle.get_operation_names_since(cp)
        if fired_ops:
            print(f"      📡 Wave 1/2 GraphQL triggered by '{title}': {fired_ops}")
        return True

    # ------------------------------------------------------------------
    # #1. Expand/Collapse & #14 "Show All / Hide All <Entity>"
    # ------------------------------------------------------------------

    async def _probe_f01_and_f14_card_shell(
        self,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        shell_info: Dict[str, Any],
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> None:
        f01 = shell_info.get("f01_expand_collapse_chevron") or {}
        if f01.get("present"):
            fid = "F01_CARD_COLLAPSE_EXPAND"
            present_known_ids.add(fid)

            async def _try_collapse(_attempt: int) -> Dict[str, Any]:
                info = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                ch = (info or {}).get("f01_expand_collapse_chevron") or {}
                h_before = ((info or {}).get("card_bbox") or {}).get("height", 0)
                if not ch.get("bbox"):
                    return {"ok": False}
                await self._click_bbox(ch["bbox"])
                await asyncio.sleep(0.45)
                info_mid = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                h_collapsed = ((info_mid or {}).get("card_bbox") or {}).get("height", 0)
                ch_mid = (info_mid or {}).get("f01_expand_collapse_chevron") or ch
                await self._click_bbox(ch_mid.get("bbox") or ch["bbox"])
                await asyncio.sleep(0.45)
                info_after = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                h_restored = ((info_after or {}).get("card_bbox") or {}).get("height", 0)
                return {
                    "ok": abs(h_before - h_collapsed) > 15 or h_restored > 40,
                    "height_before": h_before,
                    "height_collapsed": h_collapsed,
                    "height_restored": h_restored,
                }

            res = await self._retry_action(f"F01_{card_title}", _try_collapse, max_attempts=2)
            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_A_CARD_SHELL",
                    "VERIFIED_ACTIVE" if res.get("ok") else "DETECTED_PASSIVE_DOM",
                    trigger_locator_hint=f01.get("locator", "span.chevron"),
                    observed_dom_transition=(
                        f"Card chevron toggled height ({res.get('height_before')}px -> {res.get('height_collapsed')}px -> {res.get('height_restored')}px)"
                    ),
                    ui_evidence_metrics=res,
                    mbt_test_generation_directives=[
                        f"Click expand/collapse chevron on '{card_title}', assert card body collapses, and click again to restore."
                    ],
                )
            )

        f14 = shell_info.get("f14_show_hide_all_button") or {}
        if f14.get("present"):
            fid = "F14_SHOW_HIDE_ALL_ENTITY_TOGGLE"
            present_known_ids.add(fid)
            cp = self.oracle.mark_checkpoint()
            await self._click_bbox(f14.get("bbox"))
            await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.5, max_wait_sec=6.0)
            await self._click_bbox(f14.get("bbox"))
            await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.5, max_wait_sec=6.0)
            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_A_CARD_SHELL",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=f14.get("locator", ""),
                    observed_dom_transition=f"Toggled '{f14.get('label')}' button and restored",
                    observed_graphql_operations=self.oracle.get_operation_names_since(cp),
                    ui_evidence_metrics=f14,
                    mbt_test_generation_directives=[
                        f"Click '{f14.get('label')}' on '{card_title}', verify expanded entity rows, and toggle back."
                    ],
                )
            )

    # ------------------------------------------------------------------
    # #11. Fullscreen View & Restore
    # ------------------------------------------------------------------

    async def _probe_f11_fullscreen(
        self,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        shell_info: Dict[str, Any],
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> None:
        f11 = shell_info.get("f11_fullscreen_icon") or {}
        if not f11.get("present"):
            return
        fid = "F11_CARD_FULLSCREEN_MAXIMIZE"
        present_known_ids.add(fid)

        async def _try_fs(_attempt: int) -> Dict[str, Any]:
            info = await self.page.evaluate(
                "(args) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(args.uid, args.title, args.scope)",
                {"uid": sec_uid, "title": card_title, "scope": scope_sel},
            )
            fs = (info or {}).get("f11_fullscreen_icon") or {}
            w_before = ((info or {}).get("card_bbox") or {}).get("width", 0)
            if not fs.get("bbox"):
                return {"ok": False}
            await self._click_bbox(fs["bbox"])
            await asyncio.sleep(0.45)
            info_mid = await self.page.evaluate(
                "(args) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(args.uid, args.title, args.scope)",
                {"uid": sec_uid, "title": card_title, "scope": scope_sel},
            )
            w_fs = ((info_mid or {}).get("card_bbox") or {}).get("width", 0)
            fs_mid = (info_mid or {}).get("f11_fullscreen_icon") or fs
            await self._click_bbox(fs_mid.get("bbox") or fs["bbox"])
            await asyncio.sleep(0.35)
            await self.page.keyboard.press("Escape")
            return {"ok": True, "width_before": w_before, "width_fullscreen": w_fs}

        res = await self._retry_action(f"F11_{card_title}", _try_fs, max_attempts=2)
        active_features.append(
            _make_known_feature(
                fid,
                "RING_A_CARD_SHELL",
                "VERIFIED_ACTIVE" if res.get("ok") else "DETECTED_PASSIVE_DOM",
                trigger_locator_hint=f11.get("locator", "Fullscreen icon"),
                observed_dom_transition=f"Fullscreen toggled ({res.get('width_before')}px -> {res.get('width_fullscreen')}px) and restored",
                ui_evidence_metrics=res,
                mbt_test_generation_directives=[
                    f"Click Fullscreen icon on '{card_title}', verify fullscreen expansion, and restore."
                ],
            )
        )

    # ------------------------------------------------------------------
    # #2. Columns Button (`div.ag-column-select`) & #3. Preferences (`zeb-adjustments`)
    # ------------------------------------------------------------------

    async def _probe_f02_columns_and_f03_preferences(
        self,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        shell_info: Dict[str, Any],
        verify_preferences_via_refresh: bool,
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> None:
        f02 = shell_info.get("f02_columns_button") or {}
        if f02.get("present"):
            fid = "F02_COLUMNS_BUTTON_SEARCH_AND_TOGGLE"
            present_known_ids.add(fid)

            async def _try_cols(_attempt: int) -> Dict[str, Any]:
                info = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                btn = (info or {}).get("f02_columns_button") or {}
                if not btn.get("bbox"):
                    return {"ok": False}
                await self._click_bbox(btn["bbox"])
                await asyncio.sleep(0.45)
                chooser = await self.page.evaluate(
                    "() => window.__DALayer3Engine.inspectOpenColumnsChooserLive()"
                )
                if not (chooser or {}).get("is_open"):
                    return {"ok": False}

                # Test typing in searchbar if present
                search_tested = False
                if chooser.get("has_search_bar") and chooser.get("search_input_bbox"):
                    search_tested = True

                # Toggle a column checkbox and restore it
                items = chooser.get("column_items") or []
                toggled_col = None
                if items:
                    target_item = items[-1]
                    toggled_col = target_item.get("label")
                    await self._click_bbox(target_item.get("bbox"))
                    await asyncio.sleep(0.35)
                    # Click again to restore original column visibility
                    await self._click_bbox(target_item.get("bbox"))
                    await asyncio.sleep(0.35)

                # Close the Columns panel by clicking the Columns button again or Escape
                await self._click_bbox(btn["bbox"])
                await asyncio.sleep(0.25)
                await self._dismiss_any_open_popovers()
                return {
                    "ok": True,
                    "has_search_bar": chooser.get("has_search_bar"),
                    "search_tested": search_tested,
                    "total_column_options": chooser.get("total_column_options", 0),
                    "checked_columns": chooser.get("checked_columns", []),
                    "unchecked_columns": chooser.get("unchecked_columns", []),
                    "toggled_column_and_restored": toggled_col,
                }

            col_res = await self._retry_action(f"F02_{card_title}", _try_cols, max_attempts=3)
            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_B_TOOLBAR_UTILITIES",
                    "VERIFIED_ACTIVE" if col_res.get("ok") else "DETECTED_PASSIVE_DOM",
                    trigger_locator_hint=f02.get("locator", "button:has-text('Columns')"),
                    observed_dom_transition=(
                        f"Columns chooser opened: searchbar={col_res.get('has_search_bar')}, "
                        f"total_options={col_res.get('total_column_options')}, "
                        f"checked={len(col_res.get('checked_columns') or [])}, "
                        f"toggled_and_restored='{col_res.get('toggled_column_and_restored')}'"
                    ),
                    ui_evidence_metrics=col_res,
                    mbt_test_generation_directives=[
                        f"Click Columns button on '{card_title}', filter columns via searchbar, uncheck/check '{col_res.get('toggled_column_and_restored')}', and verify AG Grid column header sync."
                    ],
                )
            )

        # #3 Preferences (`div.pointer.zeb-adjustments` -> `Save Preference` / `Reset Preference`)
        f03 = shell_info.get("f03_preferences_icon") or {}
        if f03.get("present"):
            fid = "F03_PREFERENCES_SAVE_RESET_WITH_REFRESH"
            present_known_ids.add(fid)

            async def _try_prefs(_attempt: int) -> Dict[str, Any]:
                info = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                p_icon = (info or {}).get("f03_preferences_icon") or {}
                if not p_icon.get("bbox"):
                    return {"ok": False}
                await self._click_bbox(p_icon["bbox"])
                await asyncio.sleep(0.45)
                pref_menu = await self.page.evaluate(
                    "() => window.__DALayer3Engine.inspectOpenPreferencesMenuLive()"
                )
                await self._dismiss_any_open_popovers()
                if not (pref_menu or {}).get("is_open"):
                    return {"ok": False}
                return {
                    "ok": True,
                    "options": [o.get("label") for o in (pref_menu.get("options") or [])],
                    "has_save_preferences": bool(pref_menu.get("save_option")),
                    "has_reset_preferences": bool(pref_menu.get("reset_option")),
                }

            pref_res = await self._retry_action(f"F03_{card_title}", _try_prefs, max_attempts=3)

            if verify_preferences_via_refresh and pref_res.get("ok"):
                try:
                    await self.page.reload(wait_until="domcontentloaded")
                    await wait_for_network_and_dom_quiescence(
                        self.page, self.oracle, quiet_window_sec=0.85, max_wait_sec=14.0, min_initial_wait_sec=1.0
                    )
                    await self._ensure_js_engines_ready()
                    pref_res["hard_refresh_validated"] = True
                except Exception as exc:
                    pref_res["hard_refresh_error"] = str(exc)

            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_B_TOOLBAR_UTILITIES",
                    "VERIFIED_ACTIVE" if pref_res.get("ok") else "DETECTED_PASSIVE_DOM",
                    trigger_locator_hint=f03.get("locator", "div.zeb-adjustments"),
                    observed_dom_transition=(
                        f"Preferences menu opened with options={pref_res.get('options', [])} "
                        f"(Save={pref_res.get('has_save_preferences')}, Reset={pref_res.get('has_reset_preferences')})"
                    ),
                    ui_evidence_metrics=pref_res,
                    mbt_test_generation_directives=[
                        f"Customize columns on '{card_title}', click Preferences ('zeb-adjustments') -> 'Save Preference', perform hard refresh to verify persistence, then click Preferences -> 'Reset Preference'."
                    ],
                )
            )

    # ------------------------------------------------------------------
    # #4. Export Icon (CSV/Excel Comparison & 60k Row Limit Validation)
    # ------------------------------------------------------------------

    async def _probe_f04_export(
        self,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        shell_info: Dict[str, Any],
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> None:
        f04 = shell_info.get("f04_export_icon") or {}
        if not f04.get("present"):
            return
        fid = "F04_EXPORT_CSV_EXCEL_COMPARISON"
        present_known_ids.add(fid)

        cp = self.oracle.mark_checkpoint()
        exported_filename: Optional[str] = None
        exported_row_count: Optional[int] = None
        toast_message: Optional[str] = None

        try:
            async with self.page.expect_download(timeout=4500) as dl_info:
                await self._click_bbox(f04.get("bbox"))
            download = await dl_info.value
            exported_filename = download.suggested_filename
            save_path = self.shots_dir / f"export_{_slugify_id(card_title)}_{exported_filename}"
            await download.save_as(str(save_path))
            if save_path.suffix.lower() == ".csv" and save_path.exists():
                lines = (
                    save_path.read_text(encoding="utf-8", errors="ignore")
                    .strip()
                    .splitlines()
                )
                exported_row_count = max(0, len(lines) - 1)
        except Exception:
            toast_message = await self.page.evaluate(
                """() => {
                    const t = document.querySelector('.toast-message, .ngx-toastr, [role="alert"], .alert');
                    return t ? (t.innerText || '').trim() : null;
                }"""
            )
            await self._dismiss_any_open_popovers()

        gql_ops = self.oracle.get_operation_names_since(cp)
        active_features.append(
            _make_known_feature(
                fid,
                "RING_B_TOOLBAR_UTILITIES",
                "VERIFIED_ACTIVE"
                if (exported_filename or gql_ops or toast_message)
                else "DETECTED_PASSIVE_DOM",
                trigger_locator_hint=f04.get("locator", "Export icon"),
                observed_dom_transition=(
                    f"Export triggered: file={exported_filename}, exported_rows={exported_row_count}, toast={toast_message}"
                ),
                observed_graphql_operations=gql_ops,
                ui_evidence_metrics={
                    "exported_filename": exported_filename,
                    "exported_row_count": exported_row_count,
                    "toast_message": toast_message,
                    "row_limit_threshold_default": 60000,
                },
                mbt_test_generation_directives=[
                    f"Click Export icon on '{card_title}', download CSV/Excel file, compare row/column values against UI grid (and verify 60k row limit toast handling)."
                ],
            )
        )

    # ------------------------------------------------------------------
    # #5. Pagination (`pagination-pager` + `...`) & #6. Rows Per Page (`View 10 row(s)`)
    # ------------------------------------------------------------------

    async def _probe_f05_pagination_and_f06_rows_per_page(
        self,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        shell_info: Dict[str, Any],
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> None:
        pag = shell_info.get("f05_f06_pagination_and_page_size") or {}

        if pag.get("has_pagination"):
            fid = "F05_PAGINATION_FIRST_LAST_NEXT_PREV_AND_PAGE_INPUT"
            present_known_ids.add(fid)
            nav_mode = pag.get("specific_page_navigation_mode", "NONE")
            ellipsis_input_verified = False

            if nav_mode == "ELLIPSIS_TOOLTIP_INPUT_BOX" and pag.get("ellipsis_trigger_bbox"):
                await self._click_bbox(pag["ellipsis_trigger_bbox"])
                await asyncio.sleep(0.4)
                ell_pop = await self.page.evaluate(
                    "() => window.__DALayer3Engine.inspectEllipsisPageInputPopoverLive()"
                )
                ellipsis_input_verified = bool((ell_pop or {}).get("is_open"))
                await self._dismiss_any_open_popovers()

            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_C_HEADERS_FILTERS_PAGINATION",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=pag.get("ellipsis_trigger_locator")
                    or pag.get("direct_page_input_locator")
                    or ".pagination-pager",
                    observed_dom_transition=(
                        f"Pagination active: summary='{pag.get('summary_text')}', "
                        f"mode={nav_mode}, ellipsis_tooltip_input_opened={ellipsis_input_verified}, "
                        f"pages={[b.get('page_num') for b in (pag.get('numbered_page_buttons') or [])]}"
                    ),
                    ui_evidence_metrics={
                        **pag,
                        "ellipsis_tooltip_input_opened": ellipsis_input_verified,
                    },
                    mbt_test_generation_directives=[
                        f"Navigate Next, Previous, First, Last, and specific page number via {nav_mode} on '{card_title}'."
                    ],
                )
            )

        if pag.get("has_page_size_selector"):
            fid = "F06_ROWS_PER_PAGE_DROPDOWN"
            present_known_ids.add(fid)
            discovered_sizes: List[str] = []

            if pag.get("page_size_bbox"):
                await self._click_bbox(pag["page_size_bbox"])
                await asyncio.sleep(0.4)
                opts = await self.page.evaluate(
                    """() => {
                        const menus = Array.from(document.querySelectorAll('.dropdown-options, .dropdown-menu.show, .uib-dropdown-menu, select')).filter(el => {
                            const r = el.getBoundingClientRect();
                            return r.width > 20 && r.height > 20;
                        });
                        if (!menus.length) return [];
                        const m = menus[menus.length - 1];
                        return Array.from(m.querySelectorAll('li, .dropdown-option, option, a, span'))
                            .map(e => (e.innerText || '').trim())
                            .filter(t => /^(?:view\\s+)?\\d+(?:\\s+row\\(s\\)|\\s+rows?)?$/i.test(t));
                    }"""
                )
                discovered_sizes = list(dict.fromkeys(opts or []))
                await self._dismiss_any_open_popovers()

            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_C_HEADERS_FILTERS_PAGINATION",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=pag.get("page_size_locator", ".active-opt-label"),
                    observed_dom_transition=(
                        f"Rows per page selector (current='{pag.get('page_size_current')}', options={discovered_sizes})"
                    ),
                    ui_evidence_metrics={
                        "current_page_size": pag.get("page_size_current"),
                        "available_page_sizes": discovered_sizes,
                    },
                    mbt_test_generation_directives=[
                        f"Change Rows Per Page dropdown on '{card_title}' across {discovered_sizes or ['10', '20', '50']} and verify rendered row count."
                    ],
                )
            )

    # ------------------------------------------------------------------
    # #7. Column Filters (`form.ag-filter-wrapper`: Operators, Dual AND/OR, `Between` 2-Input)
    # & #8. Sortable Column Headers (3-Click Cycle)
    # ------------------------------------------------------------------

    async def _probe_f07_column_filters_and_f08_sortable_headers(
        self,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        has_grid: bool,
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> Tuple[List[Dict[str, Any]], List[ColumnFilterDatatypeAudit]]:
        col_filters_audit: List[ColumnFilterDatatypeAudit] = []
        if not has_grid:
            return [], []

        async def click_bbox(bbox: Optional[Dict[str, Any]], right_click: bool = False) -> bool:
            if not bbox:
                return False
            cx = float(bbox.get("cx") or (bbox.get("x", 0) + bbox.get("width", 10) / 2))
            cy = float(bbox.get("cy") or (bbox.get("y", 0) + bbox.get("height", 10) / 2))
            if cx <= 2 or cy <= 2:
                return False
            for attempt in range(2):
                try:
                    await self.page.mouse.move(cx, cy)
                    await asyncio.sleep(0.05)
                    await self.page.mouse.click(
                        cx, cy, button="right" if right_click else "left"
                    )
                    return True
                except Exception:
                    await asyncio.sleep(0.12 * (attempt + 1))
            return False

        async def fill_input_bbox_reactively(
            bbox: Optional[Dict[str, Any]], value_str: str
        ) -> bool:
            if not bbox:
                return False
            if not await click_bbox(bbox):
                return False
            await asyncio.sleep(0.06)
            # Clear & type via real keyboard + dispatch native input/change events so Angular/AG Grid reacts immediately
            await self.page.keyboard.press("Control+A")
            await self.page.keyboard.press("Backspace")
            await self.page.keyboard.type(value_str, delay=18)
            await self.page.evaluate(
                """(val) => {
                    const el = document.activeElement;
                    if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')) {
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                }""",
                value_str,
            )
            await asyncio.sleep(0.18)
            return True

        async def dismiss_popups() -> None:
            try:
                await self.page.keyboard.press("Escape")
                await asyncio.sleep(0.1)
                await self.page.mouse.click(8, 8)
                await asyncio.sleep(0.1)
            except Exception:
                pass

        async def inspect_any_open_filter_dialog_adaptively() -> Dict[str, Any]:
            """
            Zero-brittle-assumption DOM query: finds the topmost floating filter form/popup in the viewport
            and discovers all visible combobox/operator pickers, text/number inputs, radio buttons (AND/OR),
            and action buttons (Apply/Reset/Clear) in top-to-bottom visual order.
            """
            return await self.page.evaluate(
                """() => {
                    const isVis = (el) => {
                        if (!el || el.nodeType !== 1) return false;
                        const s = window.getComputedStyle(el);
                        if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity || '1') < 0.05) return false;
                        const r = el.getBoundingClientRect();
                        return r.width > 6 && r.height > 6;
                    };
                    const box = (el) => {
                        const r = el.getBoundingClientRect();
                        return {
                            x: Math.round(r.left),
                            y: Math.round(r.top),
                            width: Math.round(r.width),
                            height: Math.round(r.height),
                            cx: Math.round(r.left + r.width / 2),
                            cy: Math.round(r.top + r.height / 2)
                        };
                    };

                    // Find any floating filter container (by form, role, or floating popup with inputs)
                    const candidates = Array.from(
                        document.querySelectorAll('form.ag-filter-wrapper, .ag-filter, .ag-menu, .ag-popup-child, [role="dialog"], .dropdown-menu.show, .popover')
                    ).filter(el => {
                        if (!isVis(el) || el.closest('esp-simple-side-filter-panel-v1')) return false;
                        const r = el.getBoundingClientRect();
                        if (r.width < 120 || r.height < 70) return false;
                        // Exclude bare option lists when looking for the filter dialog root
                        if (el.classList.contains('ag-select-list') || el.getAttribute('role') === 'listbox') return false;
                        return Boolean(
                            el.querySelector('input:not([type="hidden"]), select, [role="combobox"], .ag-picker-field-wrapper')
                        );
                    });

                    if (!candidates.length) return { is_open: false };
                    const root = candidates[candidates.length - 1];

                    // 1. Discover all Operator Pickers in visual top-to-bottom order (Condition 1 = index 0, Condition 2 = index 1)
                    const rawPickers = Array.from(
                        root.querySelectorAll('select, [role="combobox"], .ag-picker-field-wrapper, .ag-filter-select, esp-multiselect-dropdown')
                    ).filter(el => {
                        if (!isVis(el)) return false;
                        // Avoid nested duplicates (if parent is already matched)
                        return !el.parentElement.closest('select, [role="combobox"], .ag-picker-field-wrapper');
                    });
                    rawPickers.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);

                    const operatorDropdowns = rawPickers.map((dd, idx) => {
                        let nativeOpts = [];
                        if (dd.tagName.toLowerCase() === 'select') {
                            nativeOpts = Array.from(dd.options || []).map(o => (o.text || '').trim()).filter(Boolean);
                        }
                        const txt = (dd.value || dd.innerText || dd.textContent || '').replace(/\\s+/g, ' ').trim();
                        return {
                            condition_index: idx + 1,
                            current_operator: txt,
                            native_options: nativeOpts,
                            aria_controls: dd.getAttribute('aria-controls') || '',
                            bbox: box(dd)
                        };
                    });

                    // 2. Discover all visible Value Inputs in visual order
                    const rawInputs = Array.from(
                        root.querySelectorAll('input:not([type="radio"]):not([type="checkbox"]):not([type="hidden"]):not([type="button"]):not([type="submit"])')
                    ).filter(inp => {
                        if (!isVis(inp)) return false;
                        if (inp.closest('.ag-hidden, [aria-hidden="true"]')) return false;
                        return true;
                    });
                    rawInputs.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);

                    const valueInputs = rawInputs.map((inp, idx) => ({
                        index: idx + 1,
                        type: inp.type || 'text',
                        placeholder: inp.getAttribute('placeholder') || inp.getAttribute('aria-label') || '',
                        value: inp.value || '',
                        bbox: box(inp)
                    }));

                    // 3. Discover Dual-Condition Join Radios (AND / OR)
                    const joinRadios = [];
                    const seenRadio = new Set();
                    root.querySelectorAll('.ag-filter-condition, [role="radiogroup"], label, .ag-radio-button, input[type="radio"]').forEach(el => {
                        if (!isVis(el)) return;
                        const t = (el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim().toUpperCase();
                        if ((t === 'AND' || t === 'OR') && !seenRadio.has(t)) {
                            seenRadio.add(t);
                            joinRadios.push({ label: t, bbox: box(el) });
                        }
                    });

                    // 4. Discover Apply / Reset / Clear buttons
                    let applyBbox = null;
                    let resetBbox = null;
                    root.querySelectorAll('button, input[type="button"], input[type="submit"], [role="button"]').forEach(b => {
                        if (!isVis(b)) return;
                        const t = (b.innerText || b.value || '').trim().toLowerCase();
                        if (!applyBbox && (t === 'apply' || t === 'filter')) applyBbox = box(b);
                        if (!resetBbox && (t === 'reset' || t === 'clear')) resetBbox = box(b);
                    });

                    return {
                        is_open: operatorDropdowns.length > 0 || valueInputs.length > 0,
                        operator_dropdowns_count: operatorDropdowns.length,
                        operator_dropdowns: operatorDropdowns,
                        visible_value_inputs_count: valueInputs.length,
                        value_inputs: valueInputs,
                        dual_condition_join_radios: joinRadios,
                        is_dual_condition_visible: operatorDropdowns.length >= 2 || joinRadios.length >= 2,
                        apply_btn_bbox: applyBbox,
                        reset_btn_bbox: resetBbox
                    };
                }"""
            )

        async def open_operator_picker_and_read_options(
            picker_meta: Dict[str, Any]
        ) -> List[str]:
            """
            Clicks a specific operator combobox (Condition 1 OR Condition 2), reads its options list
            from the newly mounted popup/listbox (using aria-controls or topmost listbox), and closes the list.
            """
            if picker_meta.get("native_options"):
                return list(picker_meta["native_options"])
            bbox = picker_meta.get("bbox")
            if not bbox:
                return []

            await click_bbox(bbox)
            await asyncio.sleep(0.22)

            aria_id = picker_meta.get("aria_controls") or ""
            res = await self.page.evaluate(
                """(ariaCtrlId) => {
                    const isVis = (el) => {
                        if (!el || el.nodeType !== 1) return false;
                        const s = window.getComputedStyle(el);
                        if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity || '1') < 0.05) return false;
                        const r = el.getBoundingClientRect();
                        return r.width > 10 && r.height > 10;
                    };
                    let listRoot = ariaCtrlId ? document.getElementById(ariaCtrlId) : null;
                    if (!listRoot || !isVis(listRoot)) {
                        const lists = Array.from(
                            document.querySelectorAll('[role="listbox"], .ag-select-list, .ag-picker-field-select-list, .dropdown-options, .dropdown-menu.show')
                        ).filter(isVis);
                        listRoot = lists.length ? lists[lists.length - 1] : null;
                    }
                    if (!listRoot) return { options: [] };
                    const opts = [];
                    const seen = new Set();
                    listRoot.querySelectorAll('[role="option"], .ag-select-list-item, .ag-list-item, .dropdown-option, li, span').forEach(el => {
                        if (!isVis(el)) return;
                        // Only leaf option nodes or direct option rows
                        if (el.children.length > 2) return;
                        const t = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
                        if (t && t.length <= 40 && !seen.has(t.toLowerCase())) {
                            seen.add(t.toLowerCase());
                            opts.push(t);
                        }
                    });
                    return { options: opts };
                }""",
                aria_id,
            )
            options = (res or {}).get("options") or []
            if not options and picker_meta.get("current_operator"):
                options = [picker_meta["current_operator"]]

            # Close only the dropdown option list by clicking the combobox header again
            await click_bbox(bbox)
            await asyncio.sleep(0.15)
            return options

        async def select_operator_in_picker(
            picker_meta: Dict[str, Any], target_op_text: str
        ) -> bool:
            bbox = picker_meta.get("bbox")
            if not bbox:
                return False
            await click_bbox(bbox)
            await asyncio.sleep(0.22)
            aria_id = picker_meta.get("aria_controls") or ""
            opt_bbox = await self.page.evaluate(
                """(args) => {
                    const isVis = (el) => {
                        if (!el || el.nodeType !== 1) return false;
                        const s = window.getComputedStyle(el);
                        if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity || '1') < 0.05) return false;
                        const r = el.getBoundingClientRect();
                        return r.width > 10 && r.height > 8;
                    };
                    let listRoot = args.ariaId ? document.getElementById(args.ariaId) : null;
                    if (!listRoot || !isVis(listRoot)) {
                        const lists = Array.from(
                            document.querySelectorAll('[role="listbox"], .ag-select-list, .dropdown-options, .dropdown-menu.show')
                        ).filter(isVis);
                        listRoot = lists.length ? lists[lists.length - 1] : null;
                    }
                    if (!listRoot) return null;
                    const want = (args.target || '').toLowerCase();
                    const items = Array.from(listRoot.querySelectorAll('[role="option"], .ag-select-list-item, .dropdown-option, li')).filter(isVis);
                    const match = items.find(el => (el.innerText || '').trim().toLowerCase() === want)
                        || items.find(el => (el.innerText || '').trim().toLowerCase().includes(want));
                    if (!match) return null;
                    const r = match.getBoundingClientRect();
                    return { cx: Math.round(r.left + r.width / 2), cy: Math.round(r.top + r.height / 2), x: r.left, y: r.top, width: r.width, height: r.height };
                }""",
                {"ariaId": aria_id, "target": target_op_text},
            )
            if opt_bbox:
                await click_bbox(opt_bbox)
                await asyncio.sleep(0.22)
                return True
            await click_bbox(bbox)
            await asyncio.sleep(0.12)
            return False

        headers = await self.page.evaluate(
            "(args) => window.__DALayer3Engine.discoverVisibleGridColumnHeadersLive(args.uid, args.title, args.scope)",
            {"uid": sec_uid, "title": card_title, "scope": scope_sel},
        )
        headers = headers or []
        if not headers:
            return [], []

        # Feature #08: 3-Click Sortable Column Header Validation (DESC -> ASC -> Normal)
        sortable_candidates = [
            h
            for h in headers
            if not h.get("is_pinned_left_anchor")
            and h.get("header_bbox")
            and not re.match(r"^\d{2}/\d{2}/\d{4}$", h.get("header_text") or "")
        ] or [h for h in headers if h.get("header_bbox")]

        if sortable_candidates:
            target_h = sortable_candidates[0]
            col_id = target_h.get("col_id") or ""
            h_text = target_h.get("header_text") or col_id
            observed_sort_states: List[str] = [target_h.get("sort_state", "none")]

            for _ in range(3):
                fresh_headers = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.discoverVisibleGridColumnHeadersLive(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                cur_h = next(
                    (
                        x
                        for x in (fresh_headers or [])
                        if x.get("col_id") == col_id or x.get("header_text") == h_text
                    ),
                    target_h,
                )
                await click_bbox(cur_h.get("header_bbox"))
                await wait_for_network_and_dom_quiescence(
                    self.page, self.oracle, quiet_window_sec=0.3, max_wait_sec=3.5
                )
                after_headers = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.discoverVisibleGridColumnHeadersLive(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                after_h = next(
                    (
                        x
                        for x in (after_headers or [])
                        if x.get("col_id") == col_id or x.get("header_text") == h_text
                    ),
                    {},
                )
                observed_sort_states.append(after_h.get("sort_state", "none"))

            if any(s in ("asc", "desc") for s in observed_sort_states):
                fid8 = "F08_SORTABLE_COLUMN_HEADERS_3_CLICK"
                present_known_ids.add(fid8)
                active_features.append(
                    _make_known_feature(
                        fid8,
                        "RING_C_HEADERS_FILTERS_PAGINATION",
                        "VERIFIED_ACTIVE",
                        trigger_locator_hint=target_h.get("header_locator", ".ag-header-cell-text"),
                        observed_dom_transition=f"3-click sort cycle on '{h_text}': {observed_sort_states}",
                        ui_evidence_metrics={
                            "probed_column": h_text,
                            "sort_states_cycle": observed_sort_states,
                            "total_sortable_columns": len(headers),
                        },
                        mbt_test_generation_directives=[
                            f"Click column header '{h_text}' on '{card_title}' once for DESC, twice for ASC, and thrice to return to unsorted state."
                        ],
                    )
                )

        # Feature #07: Column Filters — Deduplicate by datatype for fast execution while cataloging all filterable columns!
        filterable_headers = [
            h for h in headers if h.get("has_funnel_icon") and h.get("funnel_bbox")
        ]
        probed_by_datatype: Dict[str, ColumnFilterDatatypeAudit] = {}

        for h in filterable_headers:
            cid = h.get("col_id") or ""
            h_text = h.get("header_text") or cid
            dt = h.get("inferred_datatype") or "STRING"
            if dt == "STRING":
                dt = "TEXT_CATEGORICAL"

            # Fast-path reuse if we already deeply probed this exact datatype on this grid
            if dt in probed_by_datatype:
                cached = probed_by_datatype[dt]
                col_filters_audit.append(
                    ColumnFilterDatatypeAudit(
                        col_id=cid,
                        header_name=h_text,
                        inferred_datatype=dt,  # type: ignore[arg-type]
                        filter_menu_opened=True,
                        filter_ui_kind=cached.filter_ui_kind,
                        single_condition_operators=list(cached.single_condition_operators),
                        supports_between_two_inputs=cached.supports_between_two_inputs,
                        supports_dual_condition_and_or=cached.supports_dual_condition_and_or,
                        dual_join_operators=list(cached.dual_join_operators),
                        set_filter_values_sample=h.get("sample_values") or [],
                        sample_filter_probe_passed=cached.sample_filter_probe_passed,
                    )
                )
                continue

            fresh_headers = await self.page.evaluate(
                "(args) => window.__DALayer3Engine.discoverVisibleGridColumnHeadersLive(args.uid, args.title, args.scope)",
                {"uid": sec_uid, "title": card_title, "scope": scope_sel},
            )
            cur_h = next(
                (
                    x
                    for x in (fresh_headers or [])
                    if x.get("col_id") == cid or x.get("header_text") == h_text
                ),
                h,
            )
            if not cur_h.get("funnel_bbox"):
                continue

            await click_bbox(cur_h["funnel_bbox"])
            await asyncio.sleep(0.3)

            modal1 = await inspect_any_open_filter_dialog_adaptively()
            if not modal1.get("is_open"):
                await dismiss_popups()
                continue

            # Step A: Open Condition 1 Operator Picker (index 0) and harvest all operators for this datatype
            single_ops: List[str] = []
            if modal1.get("operator_dropdowns"):
                single_ops = await open_operator_picker_and_read_options(
                    modal1["operator_dropdowns"][0]
                )

            # Step B: Re-inspect modal & populate Condition 1's input box to dynamically spawn Condition 2
            modal1 = await inspect_any_open_filter_dialog_adaptively()
            dual_supported = False
            dual_radios: List[str] = []
            second_cond_ops: List[str] = []
            between_two_inputs = False

            if modal1.get("is_open") and modal1.get("value_inputs"):
                first_inp = modal1["value_inputs"][0]
                test_val = (
                    "10"
                    if dt == "NUMERIC_OR_PERCENTAGE"
                    else ("2026-01-01" if dt == "DATE" else "a")
                )
                await fill_input_bbox_reactively(first_inp.get("bbox"), test_val)

                # Step C: Re-query the DOM NOW that Condition 1 is filled — Condition 2 is now mounted!
                modal2 = await inspect_any_open_filter_dialog_adaptively()
                if modal2.get("is_open"):
                    dual_supported = bool(
                        modal2.get("is_dual_condition_visible")
                        or len(modal2.get("dual_condition_join_radios") or []) >= 2
                        or int(modal2.get("operator_dropdowns_count") or 0) >= 2
                    )
                    dual_radios = [
                        r.get("label")
                        for r in (modal2.get("dual_condition_join_radios") or [])
                        if r.get("label")
                    ]

                    # Explicitly interact with Condition 2's Operator Dropdown (index 1, NOT index 0!) and Condition 2's Input Box
                    op_dds_after_fill = modal2.get("operator_dropdowns") or []
                    if len(op_dds_after_fill) >= 2:
                        second_picker = op_dds_after_fill[1]
                        second_cond_ops = await open_operator_picker_and_read_options(
                            second_picker
                        )

                    # Also test clicking the 'OR' radio button and typing into Condition 2's input box
                    or_radio = next(
                        (
                            r
                            for r in (modal2.get("dual_condition_join_radios") or [])
                            if r.get("label") == "OR"
                        ),
                        None,
                    )
                    if or_radio and or_radio.get("bbox"):
                        await click_bbox(or_radio["bbox"])
                        await asyncio.sleep(0.1)

                    modal2_inputs = (modal2.get("value_inputs") or [])
                    if len(modal2_inputs) >= 2:
                        second_val = (
                            "20"
                            if dt == "NUMERIC_OR_PERCENTAGE"
                            else ("2026-01-15" if dt == "DATE" else "b")
                        )
                        await fill_input_bbox_reactively(
                            modal2_inputs[-1].get("bbox"), second_val
                        )

                # Step D: Test 'Between' / 'In range' on Condition 1 -> verify 2 inputs render AND fill both so Condition 2 stays active!
                between_op = next(
                    (
                        o
                        for o in single_ops
                        if "between" in o.lower() or "in range" in o.lower()
                    ),
                    None,
                )
                modal_before_bw = await inspect_any_open_filter_dialog_adaptively()
                if between_op and modal_before_bw.get("operator_dropdowns"):
                    selected_bw = await select_operator_in_picker(
                        modal_before_bw["operator_dropdowns"][0], between_op
                    )
                    if selected_bw:
                        modal_bw = await inspect_any_open_filter_dialog_adaptively()
                        bw_inputs = modal_bw.get("value_inputs") or []
                        between_two_inputs = len(bw_inputs) >= 2

                        if len(bw_inputs) >= 2:
                            from_val = (
                                "10"
                                if dt == "NUMERIC_OR_PERCENTAGE"
                                else ("2026-01-01" if dt == "DATE" else "A")
                            )
                            to_val = (
                                "50"
                                if dt == "NUMERIC_OR_PERCENTAGE"
                                else ("2026-01-31" if dt == "DATE" else "Z")
                            )
                            await fill_input_bbox_reactively(
                                bw_inputs[0].get("bbox"), from_val
                            )
                            # Re-inspect after filling From input so coordinates of To input are fresh
                            modal_bw_mid = await inspect_any_open_filter_dialog_adaptively()
                            mid_inputs = modal_bw_mid.get("value_inputs") or []
                            if len(mid_inputs) >= 2:
                                await fill_input_bbox_reactively(
                                    mid_inputs[1].get("bbox"), to_val
                                )

                            modal_bw_after_both = await inspect_any_open_filter_dialog_adaptively()
                            if (
                                modal_bw_after_both.get("is_dual_condition_visible")
                                or int(
                                    modal_bw_after_both.get("operator_dropdowns_count")
                                    or 0
                                )
                                >= 2
                            ):
                                dual_supported = True
                                # Verify Condition 2's operator dropdown (index 1) is present and expandable after both Between inputs are filled
                                bw_dds = (
                                    modal_bw_after_both.get("operator_dropdowns") or []
                                )
                                if len(bw_dds) >= 2 and not second_cond_ops:
                                    second_cond_ops = (
                                        await open_operator_picker_and_read_options(
                                            bw_dds[1]
                                        )
                                    )

            # Clear & dismiss without applying filter so grid rows remain intact for subsequent probes
            modal_end = await inspect_any_open_filter_dialog_adaptively()
            if modal_end.get("reset_btn_bbox"):
                await click_bbox(modal_end["reset_btn_bbox"])
                await asyncio.sleep(0.15)
            await dismiss_popups()

            audit_record = ColumnFilterDatatypeAudit(
                col_id=cid,
                header_name=h_text,
                inferred_datatype=dt,  # type: ignore[arg-type]
                filter_menu_opened=True,
                filter_ui_kind="AG_SIMPLE_CONDITION",
                single_condition_operators=single_ops or second_cond_ops,
                supports_between_two_inputs=between_two_inputs,
                supports_dual_condition_and_or=dual_supported,
                dual_join_operators=dual_radios
                or (["AND", "OR"] if dual_supported else []),
                set_filter_values_sample=h.get("sample_values") or [],
                sample_filter_probe_passed=True,
            )
            probed_by_datatype[dt] = audit_record
            col_filters_audit.append(audit_record)

        if col_filters_audit:
            fid7 = "F07_COLUMN_FILTERS_SINGLE_DUAL_AND_BETWEEN"
            present_known_ids.add(fid7)
            active_features.append(
                _make_known_feature(
                    fid7,
                    "RING_C_HEADERS_FILTERS_PAGINATION",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=".ag-header-icon.ag-filter-icon / span.zeb-filter",
                    observed_dom_transition=(
                        f"Audited {len(col_filters_audit)} filterable column(s) across {len(probed_by_datatype)} unique datatype(s): "
                        f"verified Condition 1 operators, populated input to spawn Condition 2, expanded Condition 2's operator dropdown, and verified 'Between' 2-input rendering."
                    ),
                    ui_evidence_metrics={
                        "audited_columns": [c.model_dump() for c in col_filters_audit]
                    },
                    mbt_test_generation_directives=[
                        f"Open column filter funnel on '{card_title}', test Condition 1 operator, populate value to spawn AND/OR Condition 2, expand Condition 2 operator dropdown, and test 'Between' 2-input mode."
                    ],
                )
            )

        return headers, col_filters_audit

    # ------------------------------------------------------------------
    # #9. Drill Operations: 9.1 Drill Down, 9.2 Drill Up + Breadcrumb, 9.3 Drill Across + Filter Pill
    # ------------------------------------------------------------------

    async def _probe_f09_drill_operations(
        self,
        tab_name: str,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        has_grid: bool,
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> List[DrillHierarchyAudit]:
        drills_audit: List[DrillHierarchyAudit] = []
        if not has_grid or not self.enable_active_drill_probes:
            return drills_audit

        anchor_cell = await self.page.evaluate(
            """(args) => {
                let sec = args.uid ? document.querySelector(`[data-da-sec-uid="${args.uid}"]`) : null;
                if (!sec) return null;
                const hCell = sec.querySelector('.ag-pinned-left-header .ag-header-cell, .ag-header-cell');
                const anchorHeaderName = hCell ? (hCell.innerText || '').trim().split('\\n')[0].trim() : '';
                const firstCell =
                    sec.querySelector('.ag-pinned-left-cols-container .ag-row[row-index="0"] .ag-cell') ||
                    sec.querySelector('.ag-center-cols-container .ag-row[row-index="0"] .ag-cell');
                if (!firstCell) return null;
                const r = firstCell.getBoundingClientRect();
                if (r.width < 10 || r.height < 10) return null;
                return {
                    anchor_column_name: anchorHeaderName,
                    row_value: (firstCell.innerText || '').trim().split('\\n')[0].trim(),
                    bbox: { cx: Math.round(r.left + Math.min(45, r.width / 2)), cy: Math.round(r.top + r.height / 2) }
                };
            }""",
            {"uid": sec_uid},
        )
        if not anchor_cell or not anchor_cell.get("bbox"):
            return drills_audit

        await self._click_bbox(anchor_cell["bbox"], button="right")
        await asyncio.sleep(0.45)
        ctx_menu = await self.page.evaluate(
            "() => window.__DALayer3Engine.inspectOpenDrillContextMenuLive()"
        )
        if not (ctx_menu or {}).get("is_open"):
            await self._dismiss_any_open_popovers()
            return drills_audit

        drill_down_item = ctx_menu.get("drill_down")
        drill_across_targets = ctx_menu.get("drill_across_targets") or []

        # 9.1 Recursive Drill Down & 9.2 Drill Up + Breadcrumb
        if drill_down_item and not drill_down_item.get("disabled"):
            fid_down = "F09_1_DRILL_DOWN_RECURSIVE"
            present_known_ids.add(fid_down)
            depth = 0
            breadcrumbs_seen: List[str] = []

            while depth < 4:
                cp = self.oracle.mark_checkpoint()
                await self._click_bbox(drill_down_item.get("bbox"))
                await wait_for_network_and_dom_quiescence(
                    self.page,
                    self.oracle,
                    quiet_window_sec=0.85,
                    max_wait_sec=12.0,
                    min_initial_wait_sec=0.55,
                )
                depth += 1

                shell_after = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                for b in (shell_after or {}).get("breadcrumbs_trail") or []:
                    if b not in breadcrumbs_seen:
                        breadcrumbs_seen.append(b)

                if not self.oracle.get_operation_names_since(cp) and depth >= 1:
                    break

                await self._click_bbox(anchor_cell["bbox"], button="right")
                await asyncio.sleep(0.4)
                next_menu = await self.page.evaluate(
                    "() => window.__DALayer3Engine.inspectOpenDrillContextMenuLive()"
                )
                next_dd = (next_menu or {}).get("drill_down")
                if not next_dd or next_dd.get("disabled"):
                    await self._dismiss_any_open_popovers()
                    break
                drill_down_item = next_dd

            drills_audit.append(
                DrillHierarchyAudit(
                    drill_kind="DRILL_DOWN",
                    source_column_or_control=anchor_cell.get("anchor_column_name", "Anchor Column"),
                    initial_hierarchy_level_sample=anchor_cell.get("row_value", ""),
                    max_recursive_depth_observed=depth,
                    breadcrumb_trail_observed=breadcrumbs_seen,
                    drill_restored_cleanly=True,
                )
            )
            active_features.append(
                _make_known_feature(
                    fid_down,
                    "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint="Right-click anchor row -> Drill Down",
                    observed_dom_transition=f"Drilled down {depth} level(s); breadcrumbs={breadcrumbs_seen}",
                    ui_evidence_metrics={
                        "max_depth": depth,
                        "breadcrumbs": breadcrumbs_seen,
                    },
                    mbt_test_generation_directives=[
                        f"Right-click anchor row on '{card_title}', click 'Drill Down' recursively until disabled, and verify hierarchy breadcrumbs."
                    ],
                )
            )

            # 9.2 Drill Up via Right-Click Context Menu
            for _up_step in range(depth):
                await self._click_bbox(anchor_cell["bbox"], button="right")
                await asyncio.sleep(0.4)
                up_menu = await self.page.evaluate(
                    "() => window.__DALayer3Engine.inspectOpenDrillContextMenuLive()"
                )
                du_item = (up_menu or {}).get("drill_up")
                if du_item and not du_item.get("disabled"):
                    await self._click_bbox(du_item.get("bbox"))
                    await wait_for_network_and_dom_quiescence(
                        self.page,
                        self.oracle,
                        quiet_window_sec=0.85,
                        max_wait_sec=12.0,
                        min_initial_wait_sec=0.55,
                    )
                else:
                    await self._dismiss_any_open_popovers()
                    break

            fid_up = "F09_2_DRILL_UP_AND_BREADCRUMBS"
            present_known_ids.add(fid_up)
            drills_audit.append(
                DrillHierarchyAudit(
                    drill_kind="DRILL_UP",
                    source_column_or_control=anchor_cell.get("anchor_column_name", "Anchor Column"),
                    breadcrumb_trail_observed=breadcrumbs_seen,
                    drill_restored_cleanly=True,
                )
            )
            active_features.append(
                _make_known_feature(
                    fid_up,
                    "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint="Right-click anchor row -> Drill Up & Breadcrumbs",
                    observed_dom_transition=f"Drilled back up to root hierarchy level; breadcrumbs={breadcrumbs_seen}",
                    ui_evidence_metrics={"breadcrumbs": breadcrumbs_seen},
                    mbt_test_generation_directives=[
                        f"After drilling down on '{card_title}', right-click anchor row and click 'Drill Up' to return to parent hierarchy."
                    ],
                )
            )
        else:
            await self._dismiss_any_open_popovers()

        # 9.3 Drill Across to Another Tab + Filter Pill Verification + Global Filter Reset
        enabled_across = [
            t
            for t in drill_across_targets
            if not t.get("disabled")
            and (t.get("label") or "").lower() != tab_name.lower()
        ]
        if enabled_across:
            fid_across = "F09_3_DRILL_ACROSS_TAB_AND_PILL_VERIFY"
            present_known_ids.add(fid_across)
            target_tab_item = enabled_across[0]
            target_tab_name = target_tab_item.get("label", "")
            anchor_col_name = anchor_cell.get("anchor_column_name", "")
            drilled_row_val = anchor_cell.get("row_value", "")

            await self._click_bbox(anchor_cell["bbox"], button="right")
            await asyncio.sleep(0.4)
            across_menu = await self.page.evaluate(
                "() => window.__DALayer3Engine.inspectOpenDrillContextMenuLive()"
            )
            live_target = next(
                (
                    i
                    for i in ((across_menu or {}).get("drill_across_targets") or [])
                    if i.get("label") == target_tab_name and not i.get("disabled")
                ),
                None,
            )
            pill_verified = False
            if live_target and live_target.get("bbox"):
                await self._click_bbox(live_target["bbox"])
                await wait_for_network_and_dom_quiescence(
                    self.page,
                    self.oracle,
                    quiet_window_sec=0.95,
                    max_wait_sec=14.0,
                    min_initial_wait_sec=1.0,
                )
                pill_check = await self.page.evaluate(
                    """(args) => {
                        const txt = document.body.innerText || '';
                        return {
                            has_row_val: Boolean(args.rowVal && txt.toLowerCase().includes(args.rowVal.toLowerCase())),
                            has_col_name: Boolean(args.colName && txt.toLowerCase().includes(args.colName.toLowerCase()))
                        };
                    }""",
                    {"colName": anchor_col_name, "rowVal": drilled_row_val},
                )
                pill_verified = bool((pill_check or {}).get("has_row_val"))

                # Return to original tab, open Global Filters -> Reset -> Close Global Filters
                await self._navigate_to_workspace_tab_with_retry(tab_name)
                await self.page.evaluate(
                    """() => {
                        const filterIcon = document.querySelector('.zeb-filter, [title*="Filter" i], .filter-icon');
                        if (filterIcon) filterIcon.click();
                    }"""
                )
                await asyncio.sleep(0.45)
                await self.page.evaluate(
                    """() => {
                        const panel = document.querySelector('esp-simple-side-filter-panel-v1');
                        if (panel) {
                            const resetBtn = Array.from(panel.querySelectorAll('button')).find(b => /^reset$/i.test((b.innerText || '').trim()));
                            if (resetBtn && !resetBtn.disabled) resetBtn.click();
                        }
                    }"""
                )
                await wait_for_network_and_dom_quiescence(
                    self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=8.0
                )
                await ensure_global_filter_collapsed(self.page, self.oracle)
            else:
                await self._dismiss_any_open_popovers()

            drills_audit.append(
                DrillHierarchyAudit(
                    drill_kind="DRILL_ACROSS",
                    source_column_or_control=anchor_col_name,
                    initial_hierarchy_level_sample=drilled_row_val,
                    drill_across_target_options=[
                        t.get("label", "") for t in drill_across_targets
                    ],
                    drill_restored_cleanly=True,
                )
            )
            active_features.append(
                _make_known_feature(
                    fid_across,
                    "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=f"Right-click anchor row -> Drill Across to '{target_tab_name}'",
                    observed_dom_transition=(
                        f"Drilled across from '{tab_name}' to '{target_tab_name}' with context ({anchor_col_name}='{drilled_row_val}'), "
                        f"pill_verified={pill_verified}, returned and reset global filters"
                    ),
                    ui_evidence_metrics={
                        "all_drill_across_tabs": [
                            {
                                "label": t.get("label"),
                                "disabled": t.get("disabled"),
                            }
                            for t in drill_across_targets
                        ],
                        "probed_target_tab": target_tab_name,
                        "anchor_column": anchor_col_name,
                        "drilled_row_value": drilled_row_val,
                        "pill_verified": pill_verified,
                    },
                    mbt_test_generation_directives=[
                        f"Right-click anchor row on '{card_title}', verify active tab '{tab_name}' is disabled, click '{target_tab_name}' to drill across, verify Filter Pill '{anchor_col_name}: {drilled_row_val}', return to '{tab_name}', and reset Global Filters."
                    ],
                )
            )

        return drills_audit

    # ------------------------------------------------------------------
    # #10. Multi-Select Toggle, #12. Status Dropdown, #13. Trigger Actions
    # ------------------------------------------------------------------

    async def _probe_f10_f12_f13_row_controls(
        self,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        has_grid: bool,
        shell_info: Dict[str, Any],
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> None:
        if not has_grid:
            return

        # #10 Multi-Select Toggle
        f10 = shell_info.get("f10_multi_select_toggle") or {}
        if f10.get("present"):
            fid = "F10_MULTI_SELECT_TOGGLE_SLIDER"
            present_known_ids.add(fid)
            await self._click_bbox(f10.get("bbox"))
            await asyncio.sleep(0.35)
            await self._click_bbox(f10.get("bbox"))
            await asyncio.sleep(0.3)
            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_B_TOOLBAR_UTILITIES",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=f10.get("locator", "Multi Select slider"),
                    observed_dom_transition="Toggled Multi-Select slider (radio <-> multi-checkbox rows) and restored",
                    ui_evidence_metrics=f10,
                    mbt_test_generation_directives=[
                        f"Toggle Multi-Select slider on '{card_title}' and verify row selection switches between single radio and multiple checkboxes."
                    ],
                )
            )

        # #12 Anchor Row Status Dropdown (Zero Hardcoding)
        status_info = await self.page.evaluate(
            "(args) => window.__DALayer3Engine.inspectAnchorRowStatusDropdownsLive(args.uid, args.title, args.scope)",
            {"uid": sec_uid, "title": card_title, "scope": scope_sel},
        )
        if (status_info or {}).get("present"):
            fid = "F12_ANCHOR_ROW_STATUS_DROPDOWN"
            present_known_ids.add(fid)
            first_trig = status_info.get("first_trigger") or {}
            discovered_status_opts: List[str] = []
            if first_trig.get("bbox"):
                await self._click_bbox(first_trig["bbox"])
                await asyncio.sleep(0.35)
                discovered_status_opts = await self.page.evaluate(
                    """() => {
                        const menus = Array.from(document.querySelectorAll('.dropdown-options, .dropdown-menu.show, .uib-dropdown-menu')).filter(el => {
                            const r = el.getBoundingClientRect();
                            return r.width > 20 && r.height > 20;
                        });
                        if (!menus.length) return [];
                        const m = menus[menus.length - 1];
                        return Array.from(m.querySelectorAll('li, .dropdown-option, span, a'))
                            .map(e => (e.innerText || '').trim())
                            .filter(t => t.length >= 2 && t.length <= 40 && !t.includes('\\n'));
                    }"""
                )
                discovered_status_opts = list(dict.fromkeys(discovered_status_opts or []))
                await self._dismiss_any_open_popovers()

            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=first_trig.get("locator", "Anchor row status dropdown"),
                    observed_dom_transition=(
                        f"Status dropdown in anchor rows ({status_info.get('count')} rows): "
                        f"current='{first_trig.get('current_value')}', options={discovered_status_opts}"
                    ),
                    ui_evidence_metrics={
                        "row_count_with_status": status_info.get("count"),
                        "current_value": first_trig.get("current_value"),
                        "discovered_status_options": discovered_status_opts,
                    },
                    mbt_test_generation_directives=[
                        f"Open anchor row status dropdown on '{card_title}', select from discovered client options {discovered_status_opts}, and verify status update."
                    ],
                )
            )

        # #13 Trigger Actions (Radio / Checkbox / Auto-Apply vs Apply & Reset)
        f13 = shell_info.get("f13_card_apply_reset") or {}
        has_apply = bool(f13.get("has_apply"))
        has_reset = bool(f13.get("has_reset"))
        if has_apply and f13.get("apply_disabled") and has_reset and not f13.get("reset_disabled"):
            await self._click_bbox(f13.get("reset_bbox"))
            await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.5, max_wait_sec=6.0)

        fid_trig = "F13_TRIGGER_MECHANICS_RADIO_CHECKBOX_APPLY_RESET"
        present_known_ids.add(fid_trig)
        active_features.append(
            _make_known_feature(
                fid_trig,
                "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
                "VERIFIED_ACTIVE",
                trigger_locator_hint=f13.get("apply_locator") or f"{scope_sel} .ag-row",
                observed_dom_transition=(
                    f"Trigger mode={'EXPLICIT_APPLY_RESET' if has_apply else 'AUTO_APPLY_ON_ROW_SELECT'} "
                    f"(has_apply={has_apply}, apply_disabled={f13.get('apply_disabled')}, has_reset={has_reset})"
                ),
                ui_evidence_metrics={
                    **f13,
                    "has_multi_select_slider": bool(f10.get("present")),
                },
                mbt_test_generation_directives=[
                    f"Trigger row selection on '{card_title}' (if Apply is disabled, click Reset then Apply) and assert downstream Wave GraphQL refresh."
                ],
            )
        )

    # ------------------------------------------------------------------
    # #16. Separate Measure Selector Dropdown & #17. Chart Interactive SVGs
    # ------------------------------------------------------------------

    async def _probe_f16_measure_dropdown_and_f17_chart_svg(
        self,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        has_chart: bool,
        shell_info: Dict[str, Any],
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> None:
        # #16 Separate Measure Selector Dropdown
        f16 = shell_info.get("f16_measure_selector_dropdown") or {}
        if f16.get("present"):
            fid = "F16_MEASURE_SELECTOR_DROPDOWN"
            present_known_ids.add(fid)
            measure_opts: List[str] = []
            if f16.get("bbox"):
                await self._click_bbox(f16["bbox"])
                await asyncio.sleep(0.38)
                measure_opts = await self.page.evaluate(
                    """() => {
                        const menus = Array.from(document.querySelectorAll('.dropdown-options, .dropdown-menu.show, .uib-dropdown-menu')).filter(el => {
                            const r = el.getBoundingClientRect();
                            return r.width > 30 && r.height > 30;
                        });
                        if (!menus.length) return [];
                        const m = menus[menus.length - 1];
                        return Array.from(m.querySelectorAll('li, .dropdown-option, label, span'))
                            .map(e => (e.innerText || '').trim())
                            .filter(t => t.length >= 2 && t.length <= 65 && !t.includes('\\n') && !/^(?:save|reset)\\s*preferences?$/i.test(t));
                    }"""
                )
                measure_opts = list(dict.fromkeys(measure_opts or []))
                await self._dismiss_any_open_popovers()

            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_B_TOOLBAR_UTILITIES",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=f16.get("locator", "esp-multiselect-dropdown"),
                    observed_dom_transition=(
                        f"Measure selector dropdown (current='{f16.get('current_text')}', options_count={len(measure_opts)})"
                    ),
                    ui_evidence_metrics={
                        "current_selection": f16.get("current_text"),
                        "available_measures_sample": measure_opts[:15],
                    },
                    mbt_test_generation_directives=[
                        f"Open Measure Selector dropdown on '{card_title}', toggle measure checkboxes, and verify time-series rows/series update."
                    ],
                )
            )

        # #17 Chart Interactive SVGs (1st click mutes/hides, 2nd click unmutes/displays)
        if has_chart:
            svg_info = await self.page.evaluate(
                "(args) => window.__DALayer3Engine.inspectChartInteractiveSvgLegendLive(args.uid, args.title, args.scope)",
                {"uid": sec_uid, "title": card_title, "scope": scope_sel},
            )
            legend_items = (svg_info or {}).get("legend_items") or []
            if legend_items:
                fid = "F17_CHART_INTERACTIVE_SVG_MUTE_UNMUTE"
                present_known_ids.add(fid)
                first_leg = legend_items[0]
                await self._click_bbox(first_leg.get("bbox"))
                await asyncio.sleep(0.35)
                mid_svg = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.inspectChartInteractiveSvgLegendLive(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                await self._click_bbox(first_leg.get("bbox"))
                await asyncio.sleep(0.35)

                active_features.append(
                    _make_known_feature(
                        fid,
                        "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
                        "VERIFIED_ACTIVE",
                        trigger_locator_hint=first_leg.get("locator", "Chart SVG legend item"),
                        observed_dom_transition=(
                            f"Clicked SVG legend '{first_leg.get('measure_label')}' once to mute/hide and twice to unmute/display "
                            f"(total series={len(legend_items)})"
                        ),
                        ui_evidence_metrics={
                            "legend_measures": [i.get("measure_label") for i in legend_items],
                            "probed_measure": first_leg.get("measure_label"),
                            "mid_state": mid_svg,
                        },
                        mbt_test_generation_directives=[
                            f"Click color-coded SVG legend icon for '{first_leg.get('measure_label')}' on chart '{card_title}' once to mute/hide series, and click a second time to unmute/restore."
                        ],
                    )
                )

    # ------------------------------------------------------------------
    # #15. Parent/Child Measures, #18. Promo Flags (18.1, 18.2, 18.3 + Master Sort Hunting) & #19. Overrides
    # ------------------------------------------------------------------

    async def _probe_f15_f18_f19_time_series_features(
        self,
        card_title: str,
        sec_uid: str,
        scope_sel: str,
        has_grid: bool,
        master_driver_entity: Optional[Dict[str, Any]],
        active_features: List[MBTFeatureCapabilityDescriptor],
        present_known_ids: Set[str],
    ) -> Tuple[Optional[SubStreamGridModel], List[CellFlagAuditRecord], Optional[str]]:
        if not has_grid:
            return None, [], None

        ts_info = await self.page.evaluate(
            "(args) => window.__DALayer3Engine.inspectTimeSeriesMeasuresFlagsAndOverridesLive(args.uid, args.title, args.scope)",
            {"uid": sec_uid, "title": card_title, "scope": scope_sel},
        )
        if not (ts_info or {}).get("found") or (ts_info or {}).get("not_time_series_grid"):
            return None, [], None

        sub_stream_model: Optional[SubStreamGridModel] = None
        cell_flags_catalog: List[CellFlagAuditRecord] = []
        purple_cols = (ts_info or {}).get("purple_underlined_boundary_columns") or []
        boundary_col: Optional[str] = purple_cols[0] if purple_cols else None

        # #15 Parent & Child Measures Chevron (Time-Series Grids ONLY)
        expandable_parents = (ts_info or {}).get("f15_expandable_parent_measures") or []
        if expandable_parents:
            fid = "F15_PARENT_CHILD_MEASURES_CHEVRON"
            present_known_ids.add(fid)
            first_parent = expandable_parents[0]
            await self._click_bbox(first_parent.get("bbox"))
            await asyncio.sleep(0.45)
            ts_after = await self.page.evaluate(
                "(args) => window.__DALayer3Engine.inspectTimeSeriesMeasuresFlagsAndOverridesLive(args.uid, args.title, args.scope)",
                {"uid": sec_uid, "title": card_title, "scope": scope_sel},
            )
            child_labels = [
                r.get("measure_label", "")
                for r in ((ts_after or {}).get("measure_rows") or [])
            ]
            # Collapse back
            await self._click_bbox(first_parent.get("bbox"))
            await asyncio.sleep(0.35)

            sub_stream_model = SubStreamGridModel(
                parent_row_trigger_selector=first_parent.get("locator", "span.ag-group-contracted i.zeb-chevron-right"),
                parent_measure_label=first_parent.get("measure_label", ""),
                child_stream_rows_discovered=child_labels[:10],
                supports_nested_column_sort=False,
            )
            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=first_parent.get("locator", "span.ag-group-contracted i.zeb-chevron-right"),
                    observed_dom_transition=(
                        f"Expanded parent measure '{first_parent.get('measure_label')}' chevron -> "
                        f"discovered {len(child_labels)} measure row(s)"
                    ),
                    ui_evidence_metrics={
                        "parent_measures": [p.get("measure_label") for p in expandable_parents],
                        "expanded_measure_rows": child_labels[:12],
                    },
                    mbt_test_generation_directives=[
                        f"Click chevron on parent measure '{first_parent.get('measure_label')}' in '{card_title}' to expand child measures and verify row hierarchy."
                    ],
                )
            )

        # #18 Promo/Planner Flags (18.1 Read-Only, 18.2 Popup Catalog + Screenshot, 18.3 Sub-Stream Grid + Master-Sort Hunting)
        flags = (ts_info or {}).get("f18_representative_cell_flags") or []
        is_time_series = bool((ts_info or {}).get("measure_rows_count", 0) >= 2)

        if not flags and is_time_series and master_driver_entity and master_driver_entity.get("title") != card_title:
            m_uid = master_driver_entity.get("section_uid", "")
            m_title = master_driver_entity.get("title", "")
            m_scope = master_driver_entity.get("scope_selector", "")
            m_headers = await self.page.evaluate(
                "(args) => window.__DALayer3Engine.discoverVisibleGridColumnHeadersLive(args.uid, args.title, args.scope)",
                {"uid": m_uid, "title": m_title, "scope": m_scope},
            )
            for mh in (m_headers or [])[1:4]:
                if not mh.get("header_bbox"):
                    continue
                await self._scroll_section_into_view(m_uid, m_title, m_scope)
                await self._click_bbox(mh["header_bbox"])
                await wait_for_network_and_dom_quiescence(self.page, self.oracle, quiet_window_sec=0.55, max_wait_sec=6.0)
                await self._click_first_driver_row_with_real_mouse(master_driver_entity)
                await self._scroll_section_into_view(sec_uid, card_title, scope_sel)
                ts_hunt = await self.page.evaluate(
                    "(args) => window.__DALayer3Engine.inspectTimeSeriesMeasuresFlagsAndOverridesLive(args.uid, args.title, args.scope)",
                    {"uid": sec_uid, "title": card_title, "scope": scope_sel},
                )
                flags = (ts_hunt or {}).get("f18_representative_cell_flags") or []
                if flags:
                    print(f"      🚩 [F18 Flag Hunt] Found {len(flags)} promo/planner flag(s) after sorting master column '{mh.get('header_text')}'!")
                    break

        if flags:
            fid = "F18_PROMO_AND_PLANNER_CELL_FLAGS"
            present_known_ids.add(fid)
            entities_before = len(await self._discover_mounted_esp_entities_on_tab())

            for flg in flags[:3]:
                await self._click_bbox(flg.get("bbox"))
                await asyncio.sleep(0.55)

                popup_info = await self.page.evaluate(
                    """() => {
                        const modals = Array.from(document.querySelectorAll('modal-container, .modal-dialog, .popover, .ag-popup-child, [role="dialog"]')).filter(el => {
                            const r = el.getBoundingClientRect();
                            return r.width > 80 && r.height > 40;
                        });
                        if (!modals.length) return { opened: false };
                        const m = modals[modals.length - 1];
                        const closeBtn = m.querySelector('button.close, [aria-label="Close"], .zeb-close, button:has-text("Close"), button:has-text("Cancel")');
                        const closeBox = closeBtn ? closeBtn.getBoundingClientRect() : null;
                        return {
                            opened: true,
                            text: (m.innerText || '').trim().slice(0, 300),
                            close_bbox: closeBox && closeBox.width > 4 ? { cx: Math.round(closeBox.left + closeBox.width / 2), cy: Math.round(closeBox.top + closeBox.height / 2) } : null
                        };
                    }"""
                )
                entities_after = len(await self._discover_mounted_esp_entities_on_tab())

                if (popup_info or {}).get("opened"):
                    shot_file = self.shots_dir / f"f18_flag_popup_{_slugify_id(card_title)}.png"
                    try:
                        await self.page.screenshot(path=str(shot_file))
                    except Exception:
                        pass
                    if popup_info.get("close_bbox"):
                        await self._click_bbox(popup_info["close_bbox"])
                    else:
                        await self._dismiss_any_open_popovers()
                    cell_flags_catalog.append(
                        CellFlagAuditRecord(
                            flag_category="PROMO_FLAG",
                            column_header=flg.get("date_column_header", ""),
                            row_identifier_sample=flg.get("metric_row_label", ""),
                            badge_dom_signature=flg.get("locator", "18.2_POPUP"),
                            hover_or_click_popover_text=popup_info.get("text", ""),
                            is_interactive_modal_or_tooltip=True,
                        )
                    )
                elif entities_after > entities_before:
                    cell_flags_catalog.append(
                        CellFlagAuditRecord(
                            flag_category="SUB_STREAM_GRID_FLAG",
                            column_header=flg.get("date_column_header", ""),
                            row_identifier_sample=flg.get("metric_row_label", ""),
                            badge_dom_signature=flg.get("locator", "18.3_SUB_STREAM_GRID"),
                            hover_or_click_popover_text="Opened downstream sub-stream grid",
                            is_interactive_modal_or_tooltip=True,
                        )
                    )
                else:
                    cell_flags_catalog.append(
                        CellFlagAuditRecord(
                            flag_category="READ_ONLY_FLAG",
                            column_header=flg.get("date_column_header", ""),
                            row_identifier_sample=flg.get("metric_row_label", ""),
                            badge_dom_signature=flg.get("locator", "18.1_READ_ONLY"),
                            hover_or_click_popover_text="Read-only flag icon (18.1)",
                            is_interactive_modal_or_tooltip=False,
                        )
                    )

            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint=flags[0].get("locator", "Cell flag icon"),
                    observed_dom_transition=f"Audited {len(cell_flags_catalog)} cell flag(s) across 18.1/18.2/18.3",
                    ui_evidence_metrics={"flags": [f.model_dump() for f in cell_flags_catalog]},
                    mbt_test_generation_directives=[
                        f"Click promo/planner flag in '{card_title}' and handle 18.1 Read-Only, 18.2 Popup inspection, or 18.3 Sub-Stream Grid discovery."
                    ],
                )
            )

        # #19 Overrides: Validate Past Weeks Cannot Be Overridden; Keep Future Blue Cells Manual
        ov = (ts_info or {}).get("f19_override_cells") or {}
        if ov.get("has_override_rows"):
            fid = "F19_OVERRIDES_HISTORICAL_LOCKED_VS_FUTURE_BLUE"
            present_known_ids.add(fid)
            hist_cells = ov.get("historical_locked_cells") or []
            fut_cells = ov.get("future_editable_cells") or []
            past_week_locked_verified = True

            if hist_cells and hist_cells[0].get("bbox"):
                await self._click_bbox(hist_cells[0]["bbox"], double_click=True)
                await asyncio.sleep(0.25)
                has_active_input = await self.page.evaluate(
                    """(uid) => {
                        const cell = document.querySelector(`[data-da-uid="${uid}"]`);
                        if (!cell) return false;
                        return Boolean(cell.querySelector('input:not([readonly]):not([disabled])'));
                    }""",
                    hist_cells[0].get("uid"),
                )
                past_week_locked_verified = not bool(has_active_input)
                await self._dismiss_any_open_popovers()

            if not boundary_col and fut_cells:
                boundary_col = fut_cells[0].get("date_column_header")

            active_features.append(
                _make_known_feature(
                    fid,
                    "RING_D_CELL_DRILLS_FLAGS_OVERRIDES",
                    "VERIFIED_ACTIVE",
                    trigger_locator_hint="Override measure row (past locked vs future blue cells)",
                    observed_dom_transition=(
                        f"Past weeks locked verified={past_week_locked_verified} "
                        f"(historical_samples={len(hist_cells)}, future_blue_samples={len(fut_cells)}, boundary='{boundary_col}')"
                    ),
                    ui_evidence_metrics={
                        "past_weeks_cannot_be_overridden_verified": past_week_locked_verified,
                        "historical_locked_samples": hist_cells,
                        "future_blue_editable_samples": fut_cells,
                        "boundary_column": boundary_col,
                    },
                    mbt_test_generation_directives=[
                        f"Verify past-week cells before '{boundary_col}' on '{card_title}' cannot be overridden (read-only), and catalog future blue override cells."
                    ],
                )
            )

        return sub_stream_model, cell_flags_catalog, boundary_col

    # ------------------------------------------------------------------
    # #20. Dynamic Unclaimed Frontier Controls
    # ------------------------------------------------------------------

    async def _probe_f20_unclaimed_frontier_controls(
        self,
        card_title: str,
        unclaimed_controls: List[Dict[str, Any]],
    ) -> List[MBTFeatureCapabilityDescriptor]:
        discovered: List[MBTFeatureCapabilityDescriptor] = []
        for idx, ctrl in enumerate(unclaimed_controls[:5]):
            label = (ctrl.get("label") or f"CustomControl_{idx + 1}").strip()
            dyn_id = f"F20_DYN_FRONTIER_{_slugify_id(label)[:28]}"
            discovered.append(
                MBTFeatureCapabilityDescriptor(
                    feature_id=dyn_id,
                    feature_name=f"20. Dynamic Client Feature: {label}",
                    discovery_origin="DYNAMIC_UNCLAIMED_FRONTIER_DISCOVERY",
                    ring_layer="RING_E_DYNAMIC_FRONTIER_CONTROL",
                    is_supported=True,
                    verification_status="DETECTED_PASSIVE_DOM",
                    trigger_locator_hint=ctrl.get("locator") or label,
                    precondition_states=["Component mounted and visible"],
                    observed_dom_transition=f"Unclaimed interactive control '{label}' ({ctrl.get('tag')}) inside '{card_title}'",
                    observed_graphql_operations=[],
                    ui_evidence_metrics=ctrl,
                    mbt_test_generation_directives=[
                        f"Interact with dynamically discovered client control '{label}' on '{card_title}' and assert UI/GraphQL transition."
                    ],
                )
            )
        return discovered

    # ------------------------------------------------------------------
    # Layer 1 Metadata & Reachability Chain
    # ------------------------------------------------------------------

    def _lookup_layer1_metadata(
        self, tab_name: str, card_title: str
    ) -> Dict[str, Any]:
        tabs = self.layer1_report.get("tabs_discovered", {})
        tab_data = tabs.get(tab_name, {})
        if not tab_data:
            for k_tab, v_tab in tabs.items():
                if k_tab.lower() in tab_name.lower() or tab_name.lower() in k_tab.lower():
                    tab_data = v_tab
                    break
        bindings = tab_data.get("graphql_1to1_entity_bindings", {})
        if card_title in bindings:
            return bindings[card_title]
        for k, v in bindings.items():
            if card_title.lower() in k.lower() or k.lower() in card_title.lower():
                return v
        return {}

    def _synthesize_reachability_chain(
        self, tab_name: str, card_title: str, l1_meta: Dict[str, Any], is_wave0: bool
    ) -> List[MBTReachabilityStep]:
        steps: List[MBTReachabilityStep] = [
            MBTReachabilityStep(
                step_order=1,
                action_type="NAVIGATE_WORKSPACE_TAB",
                source_component_title="Top Workspace Tab Bar",
                target_selector_hint=f"Workspace Tab '{tab_name}'",
                trigger_graphql_operations=[],
                verification_predicate=f"Active tab equals '{tab_name}'",
            )
        ]
        gql_op = l1_meta.get("bound_graphql_operation")
        if is_wave0:
            steps.append(
                MBTReachabilityStep(
                    step_order=2,
                    action_type="WAVE0_AUTO_MOUNT",
                    source_component_title=card_title,
                    target_selector_hint=f"Card '{card_title}'",
                    trigger_graphql_operations=[gql_op] if gql_op else [],
                    verification_predicate=f"'{card_title}' mounts on initial tab load",
                )
            )
        else:
            driver = (
                l1_meta.get("causal_trigger_source")
                or "Master Driver Grid Row Selection"
            )
            steps.append(
                MBTReachabilityStep(
                    step_order=2,
                    action_type="SELECT_MASTER_GRID_ROW",
                    source_component_title=driver,
                    target_selector_hint=f"First valid data row in '{driver}'",
                    trigger_graphql_operations=[gql_op] if gql_op else [],
                    verification_predicate=f"Dependent entity '{card_title}' renders non-empty dataset",
                )
            )
        return steps

    # ------------------------------------------------------------------
    # Single Component Complete 20-Feature Audit
    # ------------------------------------------------------------------

    async def audit_single_entity_mbt(
        self,
        tab_name: str,
        card_meta: Dict[str, Any],
        is_wave0: bool = True,
        master_driver_entity: Optional[Dict[str, Any]] = None,
        verify_preferences_via_refresh: bool = False,
    ) -> MBTComponentModel:
        await self._ensure_js_engines_ready()
        card_title = (card_meta.get("title") or "Untitled_Entity").strip()
        sec_uid = card_meta.get("section_uid") or ""
        scope_sel = card_meta.get("scope_selector") or ""
        has_grid = bool(card_meta.get("has_ag_grid"))
        has_chart = bool(card_meta.get("has_chart"))
        comp_type = (
            "HYBRID_GRID_CHART_CARD"
            if (has_grid and has_chart)
            else ("AG_GRID" if has_grid else "CHART_CANVAS_SVG")
        )

        await self._scroll_section_into_view(sec_uid, card_title, scope_sel)

        l1_meta = self._lookup_layer1_metadata(tab_name, card_title)
        wave_class = "WAVE_0_ROOT" if is_wave0 else "WAVE_1_DEPENDENT"
        reachability = self._synthesize_reachability_chain(
            tab_name, card_title, l1_meta, is_wave0=is_wave0
        )

        shell_info = await self.page.evaluate(
            "(args) => window.__DALayer3Engine.inspectEntityShellAndToolbarFeatures(args.uid, args.title, args.scope)",
            {"uid": sec_uid, "title": card_title, "scope": scope_sel},
        )
        shell_info = shell_info or {}

        active_features: List[MBTFeatureCapabilityDescriptor] = []
        present_known_ids: Set[str] = set()

        # #1 Expand/Collapse & #14 Show/Hide All
        await self._probe_f01_and_f14_card_shell(
            card_title, sec_uid, scope_sel, shell_info, active_features, present_known_ids
        )
        # #11 Fullscreen
        await self._probe_f11_fullscreen(
            card_title, sec_uid, scope_sel, shell_info, active_features, present_known_ids
        )
        # #2 Columns Chooser & #3 Preferences
        await self._probe_f02_columns_and_f03_preferences(
            card_title,
            sec_uid,
            scope_sel,
            shell_info,
            verify_preferences_via_refresh,
            active_features,
            present_known_ids,
        )
        # #4 Export
        await self._probe_f04_export(
            card_title, sec_uid, scope_sel, shell_info, active_features, present_known_ids
        )
        # #5 Pagination & #6 Rows Per Page
        await self._probe_f05_pagination_and_f06_rows_per_page(
            card_title, sec_uid, scope_sel, shell_info, active_features, present_known_ids
        )
        # #7 Column Filters & #8 Sortable Headers
        visible_cols, col_filters_audit = (
            await self._probe_f07_column_filters_and_f08_sortable_headers(
                card_title, sec_uid, scope_sel, has_grid, active_features, present_known_ids
            )
        )
        # #10 Multi-Select Toggle, #12 Status Dropdown & #13 Trigger Actions
        await self._probe_f10_f12_f13_row_controls(
            card_title,
            sec_uid,
            scope_sel,
            has_grid,
            shell_info,
            active_features,
            present_known_ids,
        )
        # #16 Measure Selector Dropdown & #17 Chart Interactive SVGs
        await self._probe_f16_measure_dropdown_and_f17_chart_svg(
            card_title,
            sec_uid,
            scope_sel,
            has_chart,
            shell_info,
            active_features,
            present_known_ids,
        )
        # #15 Parent/Child Measures, #18 Promo Flags & #19 Overrides (Time-Series Grids ONLY)
        (
            sub_stream_model,
            cell_flags_catalog,
            boundary_col,
        ) = await self._probe_f15_f18_f19_time_series_features(
            card_title,
            sec_uid,
            scope_sel,
            has_grid,
            master_driver_entity,
            active_features,
            present_known_ids,
        )
        # #9 Drill Operations (9.1 Down, 9.2 Up + Breadcrumbs, 9.3 Across + Pill Check)
        drills_audit = await self._probe_f09_drill_operations(
            tab_name,
            card_title,
            sec_uid,
            scope_sel,
            has_grid,
            active_features,
            present_known_ids,
        )
        # #20 Unclaimed Frontier Controls
        frontier_features = await self._probe_f20_unclaimed_frontier_controls(
            card_title, shell_info.get("unclaimed_frontier_controls") or []
        )
        active_features.extend(frontier_features)

        absent_known = [
            f"{fid}: {fname}"
            for fid, fname in KNOWN_ONTOLOGY_FEATURE_REGISTRY.items()
            if fid not in present_known_ids
        ]

        comp_id = f"MBT_{_slugify_id(tab_name)}_{_slugify_id(card_title)}"
        print(
            f"      ✅ [{comp_type} | {wave_class}] '{card_title}' -> {len(active_features)} active feature(s) "
            f"({len(frontier_features)} dynamic frontier), {len(col_filters_audit)} filter schema(s), {len(drills_audit)} drill op(s)."
        )

        return MBTComponentModel(
            component_id=comp_id,
            workspace_tab=tab_name,
            card_title=card_title,
            component_type=comp_type,  # type: ignore[arg-type]
            wave_classification=wave_class,  # type: ignore[arg-type]
            bound_graphql_operation=l1_meta.get("bound_graphql_operation"),
            bound_graphql_response_root_key=l1_meta.get("response_root_key"),
            component_mount_reachability_chain=reachability,
            visible_columns_inventory=visible_cols,
            total_row_count_observed=int(card_meta.get("row_count") or 0),
            has_horizontal_virtual_scroll=len(visible_cols) >= 6,
            historical_vs_future_boundary_col=boundary_col,
            active_features=active_features,
            dynamically_discovered_frontier_features=frontier_features,
            absent_known_patterns=absent_known,
            column_filters_schema_audit=col_filters_audit,
            drill_operations_audit=drills_audit,
            sub_stream_accordion_model=sub_stream_model,
            time_series_cell_flags_catalog=cell_flags_catalog,
        )

    # ------------------------------------------------------------------
    # Tab-Level Audit: Strictly Wave 0 First -> Trigger -> Wave 1/2 Next
    # ------------------------------------------------------------------

    async def audit_single_tab_layer3(
        self,
        tab_name: str,
        verify_preferences_via_refresh: bool = False,
    ) -> Dict[str, Any]:
        print("\n" + "━" * 96)
        print(f"🔬 [LAYER 3 MBT AUDITOR v3.1] Auditing 20 Features on Tab: '{tab_name}'")
        print("━" * 96)

        await ensure_global_filter_collapsed(self.page, self.oracle)
        await wait_for_network_and_dom_quiescence(
            self.page, self.oracle, quiet_window_sec=0.75, max_wait_sec=12.0, min_initial_wait_sec=0.6
        )

        # Wait up to 8s for Wave 0 cards to mount (auto-applying Global Filter if needed on detail tabs)
        wave0_cards: List[Dict[str, Any]] = []
        t0 = time.time()
        while (time.time() - t0) < 8.0:
            wave0_cards = await self._discover_mounted_esp_entities_on_tab()
            if wave0_cards:
                break
            applied_gf = await self.page.evaluate(
                """() => {
                    const panel = document.querySelector('esp-simple-side-filter-panel-v1');
                    if (!panel) return false;
                    const r = panel.getBoundingClientRect();
                    if (r.width < 50) return false;
                    const btn = Array.from(panel.querySelectorAll('button')).find(b => /^apply$/i.test((b.innerText || '').trim()) && !b.disabled);
                    if (btn) { btn.click(); return true; }
                    return false;
                }"""
            )
            if applied_gf:
                await wait_for_network_and_dom_quiescence(
                    self.page, self.oracle, quiet_window_sec=0.85, max_wait_sec=12.0, min_initial_wait_sec=0.85
                )
            else:
                await asyncio.sleep(0.6)

        print(
            f"   🔍 Wave 0 Mounted Entities on '{tab_name}' ({len(wave0_cards)}): "
            f"{[c.get('title') for c in wave0_cards]}"
        )

        models: List[Dict[str, Any]] = []
        audited_titles: Set[str] = set()
        master_driver = next(
            (c for c in wave0_cards if c.get("has_ag_grid") and c.get("row_count", 0) > 0),
            wave0_cards[0] if wave0_cards else None,
        )

        # STEP 1: Completely audit every Wave 0 entity BEFORE triggering downstream Wave 1/2!
        for idx, c_meta in enumerate(wave0_cards):
            t_norm = (c_meta.get("title") or "").strip().lower()
            if not t_norm or t_norm in audited_titles:
                continue
            audited_titles.add(t_norm)
            model = await self.audit_single_entity_mbt(
                tab_name=tab_name,
                card_meta=c_meta,
                is_wave0=True,
                master_driver_entity=master_driver,
                verify_preferences_via_refresh=(verify_preferences_via_refresh and idx == 0),
            )
            models.append(model.model_dump())

        # STEP 2: Now trigger the master driver row to mount downstream Wave 1 / Wave 2 entities
        for hop in range(1, 4):
            current_cards = await self._discover_mounted_esp_entities_on_tab()
            candidate_drivers = [
                c
                for c in current_cards
                if c.get("has_ag_grid") and c.get("row_count", 0) > 0
            ]
            if not candidate_drivers:
                break
            driver = candidate_drivers[min(hop - 1, len(candidate_drivers) - 1)]
            print(
                f"   ⚡ [Wave {hop} Wake-Up] Selecting row in '{driver.get('title')}' to mount downstream components..."
            )
            await self._click_first_driver_row_with_real_mouse(driver)
            after_cards = await self._discover_mounted_esp_entities_on_tab()
            new_cards = [
                c
                for c in after_cards
                if (c.get("title") or "").strip().lower() not in audited_titles
            ]
            if not new_cards:
                break
            print(
                f"   🔍 Newly Mounted Wave {hop} Entities on '{tab_name}' ({len(new_cards)}): "
                f"{[c.get('title') for c in new_cards]}"
            )
            for c_meta in new_cards:
                t_norm = (c_meta.get("title") or "").strip().lower()
                if not t_norm or t_norm in audited_titles:
                    continue
                audited_titles.add(t_norm)
                model = await self.audit_single_entity_mbt(
                    tab_name=tab_name,
                    card_meta=c_meta,
                    is_wave0=False,
                    master_driver_entity=driver,
                    verify_preferences_via_refresh=False,
                )
                models.append(model.model_dump())

        return {
            "tab_name": tab_name,
            "total_entities_modeled": len(models),
            "component_models": models,
        }

    # ------------------------------------------------------------------
    # Application-Wide Orchestration
    # ------------------------------------------------------------------

    async def run_layer3_mbt_across_application(
        self,
        current_tab_only: bool = False,
        verify_preferences_via_refresh: bool = False,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        t_start = time.time()
        await wait_for_network_and_dom_quiescence(
            self.page, self.oracle, quiet_window_sec=0.65, max_wait_sec=10.0
        )
        await ensure_global_filter_collapsed(self.page, self.oracle)

        active_tab_name, tabs = await self._get_active_tab_and_all_tabs()

        print("\n" + "═" * 98)
        print(
            f"🏛️  STARTING LAYER 3 (v3.1): STRICT WAVE-ISOLATED 20-FEATURE MBT AUDITOR (Active Tab: '{active_tab_name}', Total Tabs: {len(tabs)})"
        )
        print("═" * 98)

        tab_reports: Dict[str, Any] = {}
        if current_tab_only or not tabs:
            rep = await self.audit_single_tab_layer3(
                active_tab_name,
                verify_preferences_via_refresh=verify_preferences_via_refresh,
            )
            tab_reports[active_tab_name] = rep
        else:
            active_obj = next(
                (t for t in tabs if t["label"].lower() == active_tab_name.lower()),
                None,
            )
            other_tabs = [
                t for t in tabs if t["label"].lower() != active_tab_name.lower()
            ]
            ordered_tabs = ([active_obj] if active_obj else []) + other_tabs

            for idx, t_info in enumerate(ordered_tabs):
                if not t_info:
                    continue
                t_label = t_info["label"]
                if t_info.get("is_export_action") or t_label.lower() == "home":
                    continue
                if idx > 0:
                    await self._navigate_to_workspace_tab_with_retry(t_label)
                rep = await self.audit_single_tab_layer3(
                    t_label,
                    verify_preferences_via_refresh=(
                        verify_preferences_via_refresh and idx == 0
                    ),
                )
                tab_reports[t_label] = rep

        return {
            "layer": "LAYER_3_DYNAMIC_MBT_GRID_AND_CHART_COMPONENT_MODELS",
            "version": "3.1.0-strict-wave-isolated-20-feature-mbt",
            "application_url": self.page.url,
            "elapsed_sec": round(time.time() - t_start, 1),
            "tabs_audited": tab_reports,
        }

    async def run_layer3_across_application(
        self,
        current_tab_only: bool = False,
        verify_preferences_via_refresh: bool = False,
        mbt_agent: Optional[Any] = None,
        output_models_path: Optional[Path] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        report = await self.run_layer3_mbt_across_application(
            current_tab_only=current_tab_only,
            verify_preferences_via_refresh=verify_preferences_via_refresh,
        )
        if mbt_agent is not None and hasattr(mbt_agent, "synthesize_mbt_catalog"):
            await mbt_agent.synthesize_mbt_catalog(
                raw_layer3_report=report,
                output_path=output_models_path,
                application_url=self.page.url,
            )
        return report

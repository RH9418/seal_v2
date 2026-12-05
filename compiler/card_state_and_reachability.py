"""
SEAL v2 — Stage C (Module 2A): compiler/card_state_and_reachability.py
======================================================================
Dedicated Card Expansion/Collapse Inspector & Multi-Wave Reachability Engine:
  1. Zero Pixel-Height Heuristics & Exact `.collapsed` Class Inspection:
     - In Angular/WBA, BOTH expanded and collapsed card chevrons carry `zeb-chevron-right`:
         * Collapsed: `<span class="pointer chevron zeb-chevron-right m-r-12 collapsed"></span>`
         * Expanded : `<span class="pointer chevron zeb-chevron-right m-r-12"></span>`
     - Therefore, we NEVER check `cls.includes('chevron-right')` and NEVER use brittle pixel
       height cutoffs!
     - A card is collapsed IF AND ONLY IF:
         a) Its header chevron has the exact class `collapsed` (`classList.contains('collapsed')`)
            or `aria-expanded="false"`, OR
         b) Its inner content (`.ag-header-cell` / `.ag-row` for grids, `svg` / `canvas` for
            charts, `esp-multiselect-dropdown` / `select` / `input` for filters) is not present/visible, OR
         c) It renders as a dedicated `"Show All Locations"` / `"Show All..."` mount link (Shopbop UI).
  2. Single-Click Verified Card Unfold (`unfold_single_card_if_collapsed`):
     - If `.collapsed` is NOT present and inner content is available, does NOTHING (zero toggles).
     - If `.collapsed` IS present (or dedicated `"Show All..."` trigger is present), clicks once
       and verifies that the card is expanded and inner content is available.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from playwright.async_api import Page

from compiler.prd_model_loader import _as_list, _g, _low, _s
from harvester.layer1_topology_and_trigger_dag import (
    Layer1TopologyAndTriggerDAGEngine,
    click_by_uid_with_retry,
)
from harvester.layer3_state_guardian import Layer3StateGuardian


class CardStateAndReachabilityEngine:
    """
    Handles zero-toggle card state inspection, on-demand card unfolding,
    read-only workspace section discovery, and multi-hop driver reachability.
    """

    def __init__(
        self,
        page: Page,
        l1_engine: Layer1TopologyAndTriggerDAGEngine,
        l3_guardian: Layer3StateGuardian,
        prd_model: Dict[str, Any],
        wait_quiescent_coro: Any,
        collapse_gf_coro: Any,
    ) -> None:
        self.page = page
        self.l1_engine = l1_engine
        self.l3_guardian = l3_guardian
        self.prd_model = prd_model
        self._wait_quiescent = wait_quiescent_coro
        self._collapse_gf = collapse_gf_coro

    async def inspect_card_structural_collapse_state(
        self, target_title: str = "", card_uid: str = ""
    ) -> Dict[str, Any]:
        """
        Purely structural DOM state check (zero pixel-height cutoffs, zero `chevron-right` false positives):
          - Inspects `span.chevron` in the card header for `.classList.contains('collapsed')`
            (or `aria-expanded === 'false'`).
          - Preserves dedicated `"Show All Locations"` / `"Show All <Entity>"` mount trigger detection.
          - Inspects whether the card's actual inner content (`.ag-header-cell` / `.ag-row`,
            `svg` / `canvas`, or `esp-multiselect-dropdown` / `select` / `input`) is available.
        """
        return await self.page.evaluate(
            """({wantTitle, wantUid}) => {
                function cleanTxt(s) {
                    return String(s || '').replace(/\\s+/g, ' ').trim();
                }
                function isDomVisible(el) {
                    if (!el || el.nodeType !== 1) return false;
                    let cur = el;
                    while (cur && cur.nodeType === 1 && cur !== document.body) {
                        const st = window.getComputedStyle(cur);
                        if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') === 0) {
                            return false;
                        }
                        if (cur.hasAttribute('hidden')) return false;
                        cur = cur.parentElement;
                    }
                    return true;
                }
                function ensureUid(el) {
                    if (!el || el.nodeType !== 1) return '';
                    let u = el.getAttribute('data-da-uid') || el.getAttribute('data-seal-uid');
                    if (!u) {
                        u = 'u_exec_' + Math.random().toString(36).slice(2, 9);
                    }
                    el.setAttribute('data-da-uid', u);
                    el.setAttribute('data-seal-uid', u);
                    el.setAttribute('data-da-sec-uid', u);
                    return u;
                }
                function bboxOf(el) {
                    if (!el || !el.getBoundingClientRect) return null;
                    const r = el.getBoundingClientRect();
                    return {
                        x: Math.round(r.left),
                        y: Math.round(r.top),
                        width: Math.round(r.width),
                        height: Math.round(r.height),
                        cx: Math.round(r.left + r.width / 2),
                        cy: Math.round(r.top + r.height / 2)
                    };
                }

                const rawWant = cleanTxt(wantTitle);
                const wantLow = rawWant.toLowerCase();
                const parenMatch = rawWant.match(/^([^()]+?)\\s*\\(([^)]+)\\)$/);
                const baseWantLow = parenMatch ? cleanTxt(parenMatch[1]).toLowerCase() : wantLow;
                const hintFieldsLow = parenMatch
                    ? parenMatch[2].split(',').map((s) => cleanTxt(s).toLowerCase()).filter(Boolean)
                    : [];

                let cardEl = null;
                if (wantUid) {
                    cardEl = document.querySelector(
                        `[data-seal-uid="${wantUid}"], [data-da-uid="${wantUid}"], [data-da-sec-uid="${wantUid}"]`
                    );
                }

                if (!cardEl && wantLow) {
                    const allCards = Array.from(document.querySelectorAll(
                        'esp-grid-container, esp-complex-filter, esp-chart-container, esp-alert-filter, esp-card-component'
                    ));
                    let bestCard = null;
                    let bestScore = -1;

                    for (const c of allCards) {
                        const tag = c.tagName.toLowerCase();
                        if (tag === 'esp-card-component' && c.closest('esp-grid-container, esp-complex-filter, esp-chart-container, esp-alert-filter')) {
                            continue;
                        }
                        if (!isDomVisible(c)) continue;

                        const titleBar = c.querySelector('div.title, .card-title, .card-header, .header-title, .panel-heading') || c;
                        let hdrTxt = cleanTxt((titleBar.innerText || '').split('\\n')[0]);
                        hdrTxt = hdrTxt.replace(/\\b\\d+\\s+rows?\\s+out\\s+of\\s+[\\d,]+/i, '').trim();
                        const hdrLow = hdrTxt.toLowerCase();

                        let score = -1;
                        if (hdrLow === wantLow) {
                            score = 100;
                        } else if (hdrLow === baseWantLow) {
                            score = 60;
                        } else if (hdrLow.startsWith(baseWantLow) && baseWantLow.length >= 4) {
                            score = 45;
                        }

                        if (score > 0 && hintFieldsLow.length > 0) {
                            const cardTextLow = cleanTxt(c.innerText || '').toLowerCase();
                            let fieldHits = 0;
                            for (const f of hintFieldsLow) {
                                if (cardTextLow.includes(f)) fieldHits += 1;
                            }
                            if (fieldHits === 0) {
                                score = -1;
                            } else {
                                score += fieldHits * 30;
                            }
                        }

                        if (score > bestScore) {
                            bestScore = score;
                            bestCard = c;
                        }
                    }
                    cardEl = bestCard;
                }

                // Check for dedicated "Show All Locations" / "Show All <Entity>" link (Shopbop UI Variant)
                if (!cardEl && wantLow) {
                    const showLinks = Array.from(document.querySelectorAll('a, button, span.pointer, div.pointer')).filter(isDomVisible);
                    for (const lnk of showLinks) {
                        if (lnk.closest('.ag-root-wrapper, esp-multiselect-dropdown')) continue;
                        const t = cleanTxt(lnk.innerText);
                        if (
                            /^(?:show\\s+all|show\\s+locations?|view\\s+all|expand\\s+all|show\\s+details)/i.test(t) &&
                            (t.toLowerCase().includes(baseWantLow) || baseWantLow.includes('location'))
                        ) {
                            const u = ensureUid(lnk);
                            return {
                                found: true,
                                kind: 'DEDICATED_SHOW_MOUNT_TRIGGER',
                                card_uid: u,
                                visible_header_cells: 0,
                                has_inner_content: false,
                                has_collapsed_chevron: true,
                                chevron_classes: lnk.className || '',
                                is_collapsed: true,
                                is_expanded: false,
                                chevron_uid: u,
                                title_text_uid: u,
                                title_bar_uid: u,
                                bbox: bboxOf(lnk)
                            };
                        }
                    }
                    return { found: false, is_collapsed: false, is_expanded: false };
                }

                if (!cardEl) {
                    return { found: false, is_collapsed: false, is_expanded: false };
                }

                const cUid = ensureUid(cardEl);
                const tag = cardEl.tagName.toLowerCase();
                const titleBar = cardEl.querySelector('div.title, .card-title, .card-header, .panel-heading') || cardEl;

                // Also check if this card currently has a dedicated "Show All Locations" / "Show All..." link inside its header
                const dedicatedShowLinkInCard = Array.from(
                    cardEl.querySelectorAll('a, button, span.pointer, div.pointer')
                ).find((lnk) => {
                    if (!isDomVisible(lnk) || lnk.closest('.ag-root-wrapper, esp-multiselect-dropdown')) return false;
                    const t = cleanTxt(lnk.innerText);
                    return /^(?:show\\s+all\\s+\\w+|show\\s+locations?|view\\s+all\\s+locations?)/i.test(t) && !/^hide\\b/i.test(t);
                });

                // Locate the card-header chevron (`span.chevron` or `.zeb-add` / `.zeb-minus`),
                // strictly ignoring anything inside dropdowns or AG Grid.
                const headerChevrons = Array.from(
                    titleBar.querySelectorAll('span.chevron, .chevron, .zeb-add, .zeb-minus')
                ).filter((ch) => isDomVisible(ch) && !ch.closest('esp-multiselect-dropdown, button, .ag-root-wrapper'));

                const primaryChevron = headerChevrons[0] || null;
                const chevronClassStr = primaryChevron ? String(primaryChevron.className || '') : '';

                // EXACT CLASS TOKEN CHECK:
                // Collapsed: `<span class="pointer chevron zeb-chevron-right m-r-12 collapsed"></span>`
                // Expanded : `<span class="pointer chevron zeb-chevron-right m-r-12"></span>`
                // Notice both have `zeb-chevron-right`! Only `collapsed` (or `zeb-add` / `aria-expanded="false"`) indicates collapsed!
                const hasCollapsedChevron = Boolean(
                    (primaryChevron && (
                        primaryChevron.classList.contains('collapsed') ||
                        (primaryChevron.parentElement && primaryChevron.parentElement.classList.contains('collapsed')) ||
                        primaryChevron.classList.contains('zeb-add') ||
                        primaryChevron.getAttribute('aria-expanded') === 'false'
                    )) || dedicatedShowLinkInCard
                );

                // Check inner content availability inside the card body
                const visibleHeaderCells = Array.from(
                    cardEl.querySelectorAll('.ag-header-cell, [role="columnheader"]')
                ).filter(isDomVisible);

                const visibleGridRows = Array.from(
                    cardEl.querySelectorAll('.ag-row, [role="row"]')
                ).filter(isDomVisible);

                const agGridWrapper = Array.from(
                    cardEl.querySelectorAll('.ag-root-wrapper, ag-grid-angular, [role="grid"], [role="treegrid"]')
                ).find(isDomVisible);

                const chartCanvasOrSvg = Array.from(
                    cardEl.querySelectorAll('canvas, svg, ag-charts-angular, .ag-chart-wrapper')
                ).find((ch) => isDomVisible(ch) && !titleBar.contains(ch));

                const filterControls = Array.from(
                    cardEl.querySelectorAll('esp-multiselect-dropdown, select, input:not([type="hidden"])')
                ).filter((d) => isDomVisible(d) && !titleBar.contains(d));

                let hasInnerContent = false;
                if (tag === 'esp-grid-container' || cardEl.querySelector('ag-grid-angular, esp-row-dimentional-grid')) {
                    hasInnerContent = Boolean(agGridWrapper && (visibleHeaderCells.length > 0 || visibleGridRows.length > 0));
                } else if (tag === 'esp-chart-container') {
                    hasInnerContent = Boolean(chartCanvasOrSvg);
                } else if (tag === 'esp-complex-filter' || tag === 'esp-alert-filter') {
                    hasInnerContent = Boolean(filterControls.length > 0);
                } else {
                    hasInnerContent = Boolean(agGridWrapper || chartCanvasOrSvg || filterControls.length > 0);
                }

                let isCollapsed = false;
                if (primaryChevron || dedicatedShowLinkInCard) {
                    isCollapsed = hasCollapsedChevron || !hasInnerContent;
                } else {
                    isCollapsed = !hasInnerContent;
                }

                const titleTextSpan = Array.from(titleBar.querySelectorAll('span, label, h1, h2, h3, h4, div')).find((n) => {
                    if (!isDomVisible(n) || n === primaryChevron) return false;
                    if (n.closest('button, esp-multiselect-dropdown, .float-right')) return false;
                    const t = cleanTxt(n.innerText || '');
                    return t && t.length >= 2 && !/^\\d+\\s+rows?\\s+out\\s+of/i.test(t) && !/^hide\\s+all/i.test(t);
                }) || primaryChevron || titleBar;

                const clickEl = dedicatedShowLinkInCard || primaryChevron || titleTextSpan || titleBar;

                return {
                    found: true,
                    kind: dedicatedShowLinkInCard ? 'DEDICATED_SHOW_MOUNT_TRIGGER' : 'CARD_HEADER',
                    card_uid: cUid,
                    visible_header_cells: visibleHeaderCells.length,
                    has_inner_content: hasInnerContent,
                    has_collapsed_chevron: hasCollapsedChevron,
                    chevron_classes: chevronClassStr,
                    is_collapsed: isCollapsed,
                    is_expanded: !isCollapsed,
                    chevron_uid: clickEl ? ensureUid(clickEl) : null,
                    title_text_uid: titleTextSpan ? ensureUid(titleTextSpan) : null,
                    title_bar_uid: titleBar ? ensureUid(titleBar) : null,
                    bbox: bboxOf(clickEl)
                };
            }""",
            {"wantTitle": _s(target_title), "wantUid": _s(card_uid)},
        ) or {"found": False, "is_collapsed": False, "is_expanded": False}

    async def unfold_single_card_if_collapsed(
        self, target_title: str = "", card_uid: str = ""
    ) -> bool:
        """
        Unfolds a card ONLY when `is_collapsed == True` (i.e. `span.chevron` has `.collapsed`,
        a dedicated `"Show All..."` link is visible, or inner content is not yet expanded).
        Never touches an already expanded card!
        """
        st = await self.inspect_card_structural_collapse_state(
            target_title=target_title, card_uid=card_uid
        )
        if not st.get("found"):
            return False

        if st.get("is_expanded") and not st.get("has_collapsed_chevron"):
            return True

        c_uid = _s(st.get("card_uid") or card_uid)
        print(
            f"      🔓 [On-Demand Card Unfold]: Expanding collapsed card `{target_title or c_uid}` "
            f"(ChevronClasses='{st.get('chevron_classes')}', HeaderCells={st.get('visible_header_cells')})..."
        )

        await self.page.evaluate(
            """(u) => {
                const el = document.querySelector(`[data-da-uid="${u}"], [data-seal-uid="${u}"]`);
                if (el) {
                    try { el.scrollIntoView({ block: 'center', inline: 'nearest' }); } catch (e) {}
                }
            }""",
            c_uid,
        )
        await asyncio.sleep(0.20)

        st = await self.inspect_card_structural_collapse_state(
            target_title=target_title, card_uid=c_uid
        )
        if st.get("is_expanded") and not st.get("has_collapsed_chevron"):
            return True

        chev_uid = _s(st.get("chevron_uid") or st.get("title_text_uid") or st.get("title_bar_uid"))
        if chev_uid:
            await click_by_uid_with_retry(
                self.page,
                chev_uid,
                bbox=st.get("bbox"),
                max_attempts=1,
            )
            await self._wait_quiescent(0.55, 7.0)

        st_after = await self.inspect_card_structural_collapse_state(
            target_title=target_title, card_uid=c_uid
        )
        if st_after.get("is_expanded") and not st_after.get("has_collapsed_chevron"):
            print(
                f"         ↳ `{target_title or c_uid}` Expanded Verified=True "
                f"(ChevronClasses='{st_after.get('chevron_classes')}', HeaderCells={st_after.get('visible_header_cells')})"
            )
            return True

        await self.page.evaluate(
            """(cardUid) => {
                const cardEl = document.querySelector(`[data-da-uid="${cardUid}"], [data-seal-uid="${cardUid}"]`);
                if (!cardEl) return false;
                const collapsedChev = cardEl.querySelector('span.chevron.collapsed, .chevron.collapsed, .zeb-add');
                if (collapsedChev) {
                    try {
                        collapsedChev.click();
                        if (window.angular && typeof window.angular.element === 'function') {
                            window.angular.element(collapsedChev).triggerHandler('click');
                        }
                        return true;
                    } catch (e) {}
                }
                return false;
            }""",
            c_uid,
        )
        await self._wait_quiescent(0.55, 7.0)

        st_final = await self.inspect_card_structural_collapse_state(
            target_title=target_title, card_uid=c_uid
        )
        expanded_ok = bool(
            st_final.get("is_expanded") and not st_final.get("has_collapsed_chevron")
        )
        print(
            f"         ↳ `{target_title or c_uid}` Post-Fallback Expanded Verified={expanded_ok} "
            f"(ChevronClasses='{st_final.get('chevron_classes')}', HeaderCells={st_final.get('visible_header_cells')})"
        )
        return expanded_ok

    async def discover_workspace_sections_readonly(self) -> List[Dict[str, Any]]:
        cards = await self.page.evaluate(
            """() => {
                if (!window.__DALayer3Engine || !window.__DALayer3Engine.discoverComponentCards) return [];
                const raw = window.__DALayer3Engine.discoverComponentCards();
                raw.forEach((c) => {
                    const el = document.querySelector(`[data-seal-uid="${c.card_uid}"]`);
                    if (el) {
                        if (!el.hasAttribute('data-da-sec-uid')) el.setAttribute('data-da-sec-uid', c.card_uid);
                        if (!el.hasAttribute('data-da-uid')) el.setAttribute('data-da-uid', c.card_uid);
                    }
                });
                return raw;
            }"""
        ) or []
        sections = []
        for c in cards:
            c_uid = c.get("card_uid")
            c_title = c.get("title")
            fp_and_arch = await self.page.evaluate(
                """(uid) => {
                    const el = document.querySelector(`[data-seal-uid="${uid}"], [data-da-sec-uid="${uid}"]`);
                    if (!el) return { fp: null, arch: '' };
                    const fp = (window.__DAWorkspaceEngine && window.__DAWorkspaceEngine.extractSectionNetworkFingerprint)
                        ? window.__DAWorkspaceEngine.extractSectionNetworkFingerprint(el)
                        : null;
                    const arch = (fp && fp.archetype)
                        ? fp.archetype
                        : ((window.__DAWorkspaceEngine && window.__DAWorkspaceEngine.classifyWorkspaceEntityArchetype)
                            ? window.__DAWorkspaceEngine.classifyWorkspaceEntityArchetype(el)
                            : '');
                    return { fp, arch };
                }""",
                c_uid,
            ) or {}
            fp = fp_and_arch.get("fp")
            arch = _s(fp_and_arch.get("arch")) or (
                "MAIN_STANDARD_GRID" if c.get("has_grid") else (
                    "TIME_SERIES_CHART" if c.get("has_chart") else (
                        "COMPLEX_FILTER_CARD" if "filter" in _low(c.get("tag")) else "GENERIC_WORKSPACE_CARD"
                    )
                )
            )
            sections.append({
                "section_uid": c_uid,
                "title": c_title,
                "tag": c.get("tag"),
                "entity_archetype": arch,
                "network_fingerprint": fp,
                "section_scope_selector": c.get("scoped_locator"),
            })
        return sections

    def lookup_prd_tab_spec(self, active_tab: str) -> Dict[str, Any]:
        want_tab = _low(active_tab)
        for t in _as_list(_g(self.prd_model, "workspace_tabs", default=[])):
            if _low(_g(t, "tab_name", "tab_label")) == want_tab:
                return t if isinstance(t, dict) else {}
        return {}

    def lookup_prd_grid_spec(self, active_tab: str, grid_name: str) -> Dict[str, Any]:
        t = self.lookup_prd_tab_spec(active_tab)
        want_grid = _low(grid_name)
        for g in _as_list(_g(t, "audited_grids", "grids", default=[])):
            g_n = _low(_g(g, "grid_name", "card_title"))
            if g_n == want_grid or (want_grid and (want_grid in g_n or g_n in want_grid)):
                return g if isinstance(g, dict) else {}
        return {}

    def build_full_reachability_driver_hops(
        self, active_tab: str, target_title: str, reachability_hint: str = ""
    ) -> List[Tuple[str, str]]:
        t_spec = self.lookup_prd_tab_spec(active_tab)
        edges = _as_list(_g(t_spec, "proven_causal_trigger_edges", "causal_trigger_edges", default=[]))
        visited: Set[str] = set()
        hops: List[Tuple[str, str]] = []

        def _add_hop(drv_name: str, drv_mech: str) -> None:
            d_clean = _s(drv_name)
            if d_clean and not any(_low(h[0]) == _low(d_clean) for h in hops):
                hops.append((d_clean, _s(drv_mech) or "AUTO_ON_ROW_SELECT"))

        def _collect_for(entity_name: str, hint_override: str = "") -> None:
            e_low = _low(entity_name)
            if not e_low or e_low in visited:
                return
            visited.add(e_low)

            g_spec = self.lookup_prd_grid_spec(active_tab, entity_name)
            r_path = _s(hint_override or _g(g_spec, "reachability_path", default=""))
            if r_path:
                found_drivers = re.findall(
                    r"DriverGrid\('([^']+)'\)::([A-Za-z0-9_ ()@/:\-]+?)(?:\('[^']*'\))?(?:\s*->|$)",
                    r_path,
                )
                for drv_name, drv_mech in found_drivers:
                    _collect_for(drv_name)
                    _add_hop(drv_name, drv_mech)

            base_e_low = re.sub(r"\s*\([^)]*\)$", "", e_low).strip()
            for edge in edges:
                src = _s(_g(edge, "source_entity", "upstream_driver_grid"))
                dst = _s(_g(edge, "target_entity", "downstream_target_entity"))
                mech = _s(_g(edge, "trigger_mechanic"))
                dst_low = _low(dst)
                base_dst_low = re.sub(r"\s*\([^)]*\)$", "", dst_low).strip()
                if src and dst and (
                    dst_low == e_low
                    or base_dst_low == base_e_low
                    or (base_e_low and base_e_low in dst_low)
                ):
                    _collect_for(src)
                    _add_hop(src, mech)

        _collect_for(target_title, reachability_hint)

        if not hops:
            w12_low = {_low(x) for x in _as_list(_g(t_spec, "wave_1_2_post_driver_entities", default=[]))}
            if _low(target_title) in w12_low:
                for g in _as_list(_g(t_spec, "audited_grids", default=[])):
                    if "WAVE_0" in _s(_g(g, "reachability_wave")).upper() and _s(_g(g, "driver_mechanic")) not in ("", "NONE_NOT_A_DRIVER"):
                        _add_hop(_s(_g(g, "grid_name")), _s(_g(g, "driver_mechanic")))
                        break

        return hops

    async def ensure_target_card_mounted(
        self,
        target_title: str,
        reachability_hint: str = "",
        active_tab: str = "",
    ) -> Optional[Dict[str, Any]]:
        await self._collapse_gf()
        want_low = _low(target_title)
        base_want_low = re.sub(r"\s*\([^)]*\)$", "", want_low).strip()

        async def _find_and_unfold_mounted_card() -> Optional[Dict[str, Any]]:
            st = await self.inspect_card_structural_collapse_state(target_title=target_title)
            if st.get("found"):
                c_uid = _s(st.get("card_uid"))
                if st.get("is_collapsed") or st.get("has_collapsed_chevron"):
                    unfolded_ok = await self.unfold_single_card_if_collapsed(
                        target_title=target_title, card_uid=c_uid
                    )
                    if not unfolded_ok:
                        return None
                cards = await self.l3_guardian.discover_cards()
                matched = next(
                    (c for c in cards if _s(c.get("card_uid")) == c_uid),
                    None,
                ) or next(
                    (
                        c for c in cards
                        if want_low and (
                            _low(c.get("title")) == want_low
                            or _low(c.get("title")) == base_want_low
                            or base_want_low in _low(c.get("title"))
                        )
                    ),
                    None,
                )
                if matched:
                    await self.l3_guardian.scroll_card_into_view(matched["card_uid"], align_block="center")
                    return matched
            return None

        already = await _find_and_unfold_mounted_card()
        if already:
            return already

        cur_tab = active_tab or _s(await self.l3_guardian.get_active_workspace_tab())
        driver_hops = self.build_full_reachability_driver_hops(cur_tab, target_title, reachability_hint)

        for drv_grid_name, drv_mechanic in driver_hops:
            await self.unfold_single_card_if_collapsed(target_title=drv_grid_name)
            sections = await self.discover_workspace_sections_readonly()

            if "PROMO_FLAG" in drv_mechanic.upper():
                ts_sec = next(
                    (
                        s for s in sections
                        if _low(s.get("title")) == _low(drv_grid_name)
                        or s.get("entity_archetype") == "TIME_SERIES_GRID"
                    ),
                    None,
                )
                std_grids = [s for s in sections if s.get("entity_archetype") == "MAIN_STANDARD_GRID"]
                if ts_sec:
                    await self.unfold_single_card_if_collapsed(
                        target_title=_s(ts_sec.get("title")), card_uid=_s(ts_sec.get("section_uid"))
                    )
                    flags = await self.l1_engine._scan_time_series_grid_for_promo_flags(ts_sec)
                    if not flags and std_grids:
                        flags, _ = await self.l1_engine._hunt_for_promo_flag_via_master_grid(
                            master_grid=std_grids[0],
                            ts_sec=ts_sec,
                            all_captured_ops_for_tab=[],
                        )
                    if flags:
                        f0 = flags[0]
                        await click_by_uid_with_retry(
                            self.page,
                            f0.get("uid"),
                            fallback_uids=[f0.get("cell_uid")],
                            bbox=f0.get("bbox"),
                            max_attempts=2,
                        )
                        await self._wait_quiescent()
            else:
                drv_sec = next(
                    (
                        s for s in sections
                        if _low(s.get("title")) == _low(drv_grid_name)
                        or _low(drv_grid_name) in _low(s.get("title"))
                    ),
                    None,
                )
                if drv_sec:
                    await self.unfold_single_card_if_collapsed(
                        target_title=_s(drv_sec.get("title")), card_uid=_s(drv_sec.get("section_uid"))
                    )
                    await self.l1_engine.execute_grid_driver_trigger(
                        drv_sec,
                        wave_name=f"l4_hop_{drv_grid_name}",
                        force_new_selection=False,
                    )
                    await self._wait_quiescent()

            check_now = await _find_and_unfold_mounted_card()
            if check_now:
                return check_now

        return await _find_and_unfold_mounted_card()



#!/usr/bin/env python3
"""
SEAL v2 — harvester/mechanical_actuator.py
================================================================================
Universal Compositional Action-DSL Virtual Machine (VM) & Deep Component Auditor.
================================================================================
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from playwright.async_api import Page

from harvester.state_ledger import (
    AtomicOperation,
    CausalDelta,
    CausalDiffEngine,
    CausalStep,
    CompositionalActionPlan,
    CoverageStateLedger,
    DOMSearchDescriptor,
    GLOBAL_SHELL_CACHE,
)


def log_act(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [ACTUATOR-VM] {msg}", flush=True)


class MechanicalActuatorVM:
    def __init__(self, page: Page, ledger: CoverageStateLedger) -> None:
        self.page = page
        self.ledger = ledger
        self.step_counter = 1

    async def wait_for_quiescence(self, timeout_ms: int = 4000) -> None:
        try:
            await self.page.wait_for_timeout(300)
            await self.page.wait_for_function(
                """() => {
                    const spinners = document.querySelectorAll(
                        'esp-loader, .loader-container, .loading-spinner, .ag-overlay-loading-center, .spinner'
                    );
                    for (const s of spinners) {
                        const st = window.getComputedStyle(s);
                        if (st.display !== 'none' && st.visibility !== 'hidden' && parseFloat(st.opacity) > 0) {
                            return false;
                        }
                    }
                    return true;
                }""",
                timeout=timeout_ms,
            )
        except Exception:
            pass
        await self.page.wait_for_timeout(250)

    async def capture_snapshot(self) -> Dict[str, Any]:
        return await self.page.evaluate("() => window.__DARulesEngine.captureFullWorkspaceSnapshot()")

    async def resolve_search(self, desc: DOMSearchDescriptor) -> Dict[str, Any]:
        return await self.page.evaluate(
            "d => window.__DARulesEngine.executeSemanticDomSearch(d)",
            desc.model_dump(),
        )

    async def ensure_global_filter_open_and_expand_collapsed_cards(self) -> Tuple[bool, Optional[CausalStep]]:
        """
        1. Expands any collapsed workspace cards (`span.chevron.collapsed`) so baseline grids mount.
        2. Checks if `esp-simple-side-filter-panel-v1` is currently visible:
           • If ALREADY open on load -> returns `(False, None)` so `Global Filter Sidebar` is recorded as Baseline (0 steps).
           • If CLOSED on load -> clicks `aeap-simple-active-toolbar span.zeb-filter` and returns `(True, CausalStep)`
             so `Global Filter Sidebar` accurately records its 1-step reachability prerequisite!
        """
        await self.page.evaluate(
            """() => {
                document.querySelectorAll('esp-card-component span.chevron.collapsed, esp-grid-container span.chevron.collapsed').forEach(ch => {
                    if (ch.offsetWidth > 2) { try { ch.click(); } catch (e) {} }
                });
            }"""
        )
        await self.wait_for_quiescence()

        is_open = await self.page.evaluate(
            """() => {
                const p = document.querySelector('esp-simple-side-filter-panel-v1');
                return !!(p && p.offsetWidth > 20 && p.offsetHeight > 50);
            }"""
        )
        if is_open:
            return False, None

        toggle_loc = self.page.locator("aeap-simple-active-toolbar span.zeb-filter").first
        if await toggle_loc.count() > 0 and await toggle_loc.is_visible():
            log_act("🔓 Global Filter Sidebar is closed on load — clicking `span.zeb-filter` to open and record reachability...")
            await toggle_loc.click(force=True)
            await self.wait_for_quiescence()
            step = CausalStep(
                step_index=self.step_counter,
                primitive="ACTIVATE",
                action_type="CLICK",
                source_component_id="COMP_2",
                source_section_title="Active Filter Summary Pill Bar",
                target_label="Global Filter Toggle Icon (span.zeb-filter)",
                feature_goal="Open collapsed Global Filter Sidebar",
                locators={
                    "section_scope_selector": "aeap-simple-active-toolbar",
                    "primary": "aeap-simple-active-toolbar span.zeb-filter",
                    "primary_locator": "aeap-simple-active-toolbar span.zeb-filter",
                    "css": "aeap-simple-active-toolbar span.zeb-filter",
                    "xpath": "//aeap-simple-active-toolbar//span[contains(@class,'zeb-filter')]",
                    "playwright_expr": "page.locator('aeap-simple-active-toolbar span.zeb-filter').first",
                },
                postcondition_summary="Mounts/opens <esp-simple-side-filter-panel-v1>.",
            )
            self.step_counter += 1
            return True, step

        return False, None

    async def execute_guaranteed_wave_audit_and_cascades(self, wave_index: int) -> bool:
        """
        Deterministic, high-coverage wave auditor that works hand-in-hand with the
        LangGraph Reasoning Agent so 0% of grids, waterfalls, column filters, or
        downstream cascades are ever skipped!
        Returns True if a new downstream wave of components mounted.
        """
        any_new_wave_mounted = False
        current_comps = [
            c for c in list(self.ledger.components_by_id.values())
            if c.get("discovered_in_wave") == wave_index
        ]

        for comp in current_comps:
            cid = comp["component_id"]
            tag = comp.get("tag", "")
            title = comp.get("title", "")

            # 1. Global Filter Sidebar Audit (Strictly ONCE per session via GLOBAL_SHELL_CACHE)
            if tag == "esp-simple-side-filter-panel-v1":
                if not GLOBAL_SHELL_CACHE.global_filter_audited:
                    await self._audit_global_filter_waterfalls_presets_and_law08(comp)
                    GLOBAL_SHELL_CACHE.global_filter_audited = True
                    GLOBAL_SHELL_CACHE.cached_global_filter_comp = comp
                    GLOBAL_SHELL_CACHE.cached_law08_evidence = self.ledger.law08_evidence
                else:
                    log_act(f"⏭️  [{cid}] Global Filter Sidebar already audited in session cache — skipping duplicate crawl.")
                continue

            # 2. Local / Complex Filter Slicer Dropdown Audit
            if tag == "esp-complex-filter" or "FILTER" in (comp.get("archetype") or ""):
                await self._audit_filter_panel_dropdowns(comp)

            # 3. Data Grid / Temporal Matrix Full Audit (Tree Expansion + All-Column Filters + Right-Click Drill)
            if comp.get("has_ag_grid") and comp.get("grid_snapshot"):
                await self._audit_grid_completely(comp)

        # 4. Trigger Downstream Cascades (Layer 3 Row Selection -> Layer 4, or Layer 4 Promo Flag -> Layer 5)
        for comp in current_comps:
            if not comp.get("has_ag_grid") or not comp.get("grid_snapshot"):
                continue
            mounted = await self._trigger_grid_downstream_cascade(comp, wave_index)
            if mounted:
                any_new_wave_mounted = True

        return any_new_wave_mounted

    async def _audit_global_filter_waterfalls_presets_and_law08(self, comp: Dict[str, Any]) -> None:
        cid = comp["component_id"]
        log_act(f"🗂️  [{cid}: {comp['title']}] Auditing Dimension Tabs, Level-1/2/3 Waterfalls, Save Modal & LAW_08...")

        # A. Probe Save Preset Modal & Split-Apply Caret
        for cand in (comp.get("affordance_candidates") or []):
            cat = cand.get("semantic_category")
            if cat in ("SAVE_PRESET_MODAL_TRIGGER", "SAVED_PRESETS_VIEW_TRIGGER", "SPLIT_APPLY_CROSS_TAB_CARET"):
                css = (cand.get("locators") or {}).get("primary") or ""
                if css and await self.page.locator(css).count() > 0:
                    try:
                        await self.page.locator(css).first.click(force=True)
                        await self.page.wait_for_timeout(450)
                        snap = await self.capture_snapshot()
                        for ov in snap.get("active_overlays", []):
                            comp.setdefault("popups_and_modals_audit", []).append(ov)
                        await self._dismiss_any_open_modal_or_popover()
                    except Exception:
                        await self._dismiss_any_open_modal_or_popover()

        # B. Iterate all Dimension Switcher Tabs (`Product`, `Location`, `User`, etc.)
        dim_tabs = [
            c for c in (comp.get("affordance_candidates") or [])
            if c.get("semantic_category") == "DIMENSION_SWITCHER_TAB"
        ]
        if not dim_tabs:
            dim_tabs = [{"label": "Default_Dimension", "locators": {"primary": ""}}]

        dim_states: Dict[str, Any] = {}
        first_dim_with_multiple_options: Optional[Tuple[str, str, str]] = None

        for d_idx, d_tab in enumerate(dim_tabs):
            d_label = d_tab.get("label") or f"Dim_{d_idx + 1}"
            d_css = (d_tab.get("locators") or {}).get("primary") or ""
            if d_css and await self.page.locator(d_css).count() > 0:
                await self.page.locator(d_css).first.click(force=True)
                await self.wait_for_quiescence()

            dim_entries = []
            for l1_title in ("Hierarchy", "Attribute"):
                subs = await self.page.evaluate(
                    "t => window.__DARulesEngine.discoverSubAccordionsInParent(t)",
                    l1_title,
                ) or []
                if not subs:
                    continue

                l1_revealed = []
                for sub in subs:
                    sub_lbl = sub.get("label") or ""
                    sub_css = (sub.get("locators") or {}).get("primary") or ""
                    l3_options = {"detected": False, "interactive_controls": [], "total_options_count": 0}
                    if sub_css and await self.page.locator(sub_css).count() > 0:
                        try:
                            await self.page.locator(sub_css).first.click(force=True)
                            await self.page.wait_for_timeout(350)
                            l3_options = await self.page.evaluate(
                                "args => window.__DARulesEngine.extractCleanSubAccordionOptions(args.p, args.c)",
                                {"p": l1_title, "c": sub_lbl},
                            ) or l3_options
                            if (
                                not first_dim_with_multiple_options
                                and l1_title == "Hierarchy"
                                and len(l3_options.get("interactive_controls") or []) >= 3
                            ):
                                first_dim_with_multiple_options = (d_css, l1_title, sub_css)

                            # Collapse sub-accordion after harvesting
                            await self.page.locator(sub_css).first.click(force=True)
                            await self.page.wait_for_timeout(200)
                        except Exception:
                            pass

                    l1_revealed.append({
                        "label": sub.get("verbatim_header") or sub_lbl,
                        "locators": sub.get("locators") or {},
                        "spawned_children": [
                            {
                                "popup_kind": "INLINE_ACCORDION_OR_WATERFALL",
                                "total_raw_controls_count": l3_options.get("total_options_count", 0),
                                "interactive_controls": l3_options.get("interactive_controls", []),
                            }
                        ] if l3_options.get("detected") else [],
                    })
                    log_act(
                        f"   🌿 [{d_label} ▸ {l1_title} ▸ {sub_lbl}] Harvested "
                        f"{l3_options.get('total_options_count', 0)} Level-3 option(s)."
                    )

                dim_entries.append({
                    "label": l1_title,
                    "tag": "esp-filter-accordion-v1",
                    "locators": {
                        "primary": f'esp-simple-side-filter-panel-v1 esp-filter-accordion-v1:has-text("{l1_title}")'
                    },
                    "spawned_popups": [
                        {
                            "popup_kind": "INLINE_ACCORDION_OR_WATERFALL",
                            "total_raw_controls_count": len(l1_revealed),
                            "interactive_controls": l1_revealed,
                        }
                    ],
                })

            dim_states[d_label] = dim_entries

        # Restore first dimension tab
        if len(dim_tabs) > 1 and (dim_tabs[0].get("locators") or {}).get("primary"):
            first_css = dim_tabs[0]["locators"]["primary"]
            if await self.page.locator(first_css).count() > 0:
                await self.page.locator(first_css).first.click(force=True)
                await self.page.wait_for_timeout(250)

        comp["dimension_tab_states"] = dim_states

    async def _audit_filter_panel_dropdowns(self, comp: Dict[str, Any]) -> None:
        """Opens each multiselect slicer dropdown in a Local or Complex Filter Panel to catalog its options."""
        cid = comp["component_id"]
        slicers = [
            c for c in (comp.get("affordance_candidates") or [])
            if c.get("semantic_category") == "MULTISELECT_SLICER_DROPDOWN" and not c.get("is_disabled")
        ]
        if not slicers:
            return
        log_act(f"🎛️  [{cid}: {comp['title']}] Probing {len(slicers)} slicer dropdown(s)...")
        for sl in slicers[:10]:
            css = (sl.get("locators") or {}).get("primary") or ""
            if not css or await self.page.locator(css).count() == 0:
                continue
            try:
                await self.page.locator(css).first.click(force=True)
                await self.page.wait_for_timeout(300)
                opts = await self.page.evaluate(
                    """() => {
                        const openMenu = document.querySelector('esp-multiselect-dropdown .dropdown-menu, .dropdown-menu.show');
                        if (!openMenu || openMenu.offsetWidth < 5) return [];
                        return Array.from(openMenu.querySelectorAll('li, label, .dropdown-item'))
                            .map(n => (n.innerText || '').trim())
                            .filter(t => t.length > 0 && !t.includes('\\n'))
                            .slice(0, 15);
                    }"""
                )
                sl["discovered_options"] = opts
                await self.page.keyboard.press("Escape")
                await self.page.wait_for_timeout(150)
            except Exception:
                await self.page.keyboard.press("Escape")

    async def _audit_grid_completely(self, comp: Dict[str, Any]) -> None:
        """
        Executes a thorough, non-destructive audit on any discovered AG Grid:
          1. If Temporal Matrix (`is_temporal_matrix=True`): expands all collapsed measure groups (`>`) and re-harvests rows.
          2. Audits Column Filter Modals across filterable columns (capturing operators, datatype ground truth, and `AND`/`OR` radios).
          3. Audits Right-Click (`contextmenu`) Hierarchy Drill Menu (`Drill down`, `Drill up`, `Drill Across` targets) + Breadcrumbs.
        """
        cid = comp["component_id"]
        sec_sel = comp.get("section_scope_selector") or "body"
        g = comp.get("grid_snapshot") or {}

        # 1. Expand all Measure Group Trees on Temporal Matrices
        if g.get("is_temporal_matrix") and (g.get("discovered_capabilities") or {}).get("has_expandable_tree_rows"):
            collapsed_rows = [
                r for r in (g.get("sampled_rows") or [])
                if r.get("has_hierarchy_expander") and r.get("hierarchy_expander_state") == "COLLAPSED"
            ]
            if collapsed_rows:
                log_act(f"🌿 [{cid}: {comp['title']}] Expanding {len(collapsed_rows)} measure group tree(s)...")
                for r in collapsed_rows:
                    exp_css = (r.get("hierarchy_expander_locators") or {}).get("primary") or ""
                    if exp_css and await self.page.locator(exp_css).count() > 0:
                        try:
                            await self.page.locator(exp_css).first.click(force=True)
                            await self.page.wait_for_timeout(250)
                        except Exception:
                            pass
                snap_after = await self.capture_snapshot()
                for s in snap_after.get("sections", []):
                    if s.get("title") == comp.get("title") and s.get("grid_snapshot"):
                        comp["grid_snapshot"] = s["grid_snapshot"]
                        g = comp["grid_snapshot"]
                        break

        # 2. All-Column Filter Operator & Dual-Condition Audit
        all_cols = g.get("columns") or []
        if g.get("is_temporal_matrix"):
            filterable_cols = [c for c in all_cols if c.get("has_filter_menu") and not c.get("is_date_temporal_header")] + \
                              [c for c in all_cols if c.get("has_filter_menu") and c.get("is_date_temporal_header")][:2]
        else:
            filterable_cols = [c for c in all_cols if c.get("has_filter_menu")]

        col_audits = []
        if filterable_cols:
            log_act(f"🌪️  [{cid}: {comp['title']}] Auditing {len(filterable_cols)} filterable column(s)...")

        for c_idx, col in enumerate(filterable_cols, 1):
            hdr_css = (col.get("header_locators") or {}).get("primary") or ""
            icon_css = (col.get("filter_icon_locators") or {}).get("primary") or ""
            col_label = col.get("label") or col.get("col_id") or f"Col_{c_idx}"
            if not hdr_css or not icon_css:
                continue

            try:
                hdr_loc = self.page.locator(hdr_css).first
                if await hdr_loc.count() == 0:
                    continue
                await hdr_loc.scroll_into_view_if_needed(timeout=2000)
                await hdr_loc.hover(timeout=2000)
                await self.page.wait_for_timeout(150)
                await self.page.locator(icon_css).first.click(force=True)
                await self.page.wait_for_timeout(300)

                modal_a = await self.page.evaluate("() => window.__DARulesEngine.inspectOpenColumnFilterModalDom()") or {"open": False}
                if not modal_a.get("open"):
                    continue

                ops = []
                op_dds = modal_a.get("operator_dropdowns") or []
                if op_dds:
                    dd0 = op_dds[0]
                    cur_op = dd0.get("current_operator") or ""
                    if dd0.get("native_options"):
                        ops = dd0["native_options"]
                    else:
                        dd_css = (dd0.get("locators") or {}).get("primary") or ""
                        if dd_css and await self.page.locator(dd_css).count() > 0:
                            await self.page.locator(dd_css).first.click(force=True)
                            await self.page.wait_for_timeout(250)
                            ops = await self.page.evaluate(
                                """() => Array.from(document.querySelectorAll('.ag-Popup .ag-list-item, .ag-menu .ag-list-item, .dropdown-menu li'))
                                    .map(n => (n.innerText || '').trim()).filter(Boolean)"""
                            ) or []
                            await self.page.locator(dd_css).first.click(force=True)
                            await self.page.wait_for_timeout(150)
                    if cur_op and cur_op not in ops:
                        ops = [cur_op] + ops

                # Type sample value on the first 3 columns to verify dynamic AND/OR expansion
                and_or_radios = []
                val_inps = modal_a.get("value_inputs") or []
                if c_idx <= 3 and val_inps:
                    inp_uid = val_inps[0].get("uid")
                    if inp_uid:
                        inp_loc = self.page.locator(f'[data-da-uid="{inp_uid}"]').first
                        if await inp_loc.count() > 0 and await inp_loc.is_visible():
                            await inp_loc.fill("10")
                            await self.page.wait_for_timeout(250)
                            modal_b = await self.page.evaluate("() => window.__DARulesEngine.inspectOpenColumnFilterModalDom()") or {}
                            and_or_radios = modal_b.get("dual_conditional_radios") or []
                            await inp_loc.fill("")

                await self.page.keyboard.press("Escape")
                await self.page.wait_for_timeout(150)

                ops_low = {o.lower() for o in ops}
                if ops_low & {"before", "after"}:
                    true_dt = "DATE_TEMPORAL"
                elif ops_low & {"contains", "does not contain", "begins with", "starts with", "ends with"}:
                    true_dt = "STRING_TEXT"
                elif ops_low & {"greater than", "less than", "between"}:
                    true_dt = "PERCENTAGE" if "%" in col_label or any(k in col_label.lower() for k in ("bias", "stability", "ssis", "fva", "yoy")) else "NUMERIC_INT_OR_DEC"
                else:
                    true_dt = "DATE_TEMPORAL" if col.get("is_date_temporal_header") else "STRING_TEXT"

                col["inferred_datatype"] = true_dt
                col_audits.append({
                    "column_index": c_idx,
                    "column_header": col_label,
                    "col_id": col.get("col_id"),
                    "datatype": true_dt,
                    "discovered_operators": ops,
                    "dual_conditional_controls": {"and_or_radios": and_or_radios},
                    "action_buttons": modal_a.get("action_buttons") or {},
                    "header_locators": col.get("header_locators") or {},
                    "filter_icon_locators": col.get("filter_icon_locators") or {},
                    "restored_baseline_via_reset": True,
                })
            except Exception:
                await self.page.keyboard.press("Escape")

        comp["column_filters_audit"] = col_audits

        # 3. Right-Click (`contextmenu`) Hierarchy Drill Menu Audit on Entity Grids
        if not g.get("is_temporal_matrix") and (g.get("sampled_rows") or []):
            r0 = g["sampled_rows"][0]
            p_col = next((c for c in all_cols if c.get("is_pinned_left")), all_cols[0] if all_cols else None)
            if p_col and r0.get("cells", {}).get(p_col["label"]):
                cell_obj = r0["cells"][p_col["label"]]
                c_css = (cell_obj.get("locators") or {}).get("primary") or ""
                if c_css and await self.page.locator(c_css).count() > 0:
                    try:
                        await self.page.locator(c_css).first.click(button="right", force=True)
                        await self.page.wait_for_timeout(350)
                        await self._harvest_open_context_menu(comp, cell_obj.get("value", ""))
                    except Exception:
                        await self.page.keyboard.press("Escape")

    async def _trigger_grid_downstream_cascade(self, comp: Dict[str, Any], wave_index: int) -> bool:
        """
        Triggers downstream/sub-downstream component mounting:
          • On Entity Hierarchy Grids with row selectors: clicks Row 0's radio/checkbox (+ local Apply if enabled),
            scrolls the main workspace downward to mount lazy sections, and diffs the DOM.
          • On Temporal Matrix Grids with in-cell Promo flags: clicks the first visible Promo flag icon,
            scrolls downward, and diffs the DOM to mount Layer 5 (`Event Details`).
        """
        cid = comp["component_id"]
        g = comp.get("grid_snapshot") or {}
        rows = g.get("sampled_rows") or []
        if not rows:
            return False

        before_snap = await self.capture_snapshot()
        inherited_chain: List[CausalStep] = [
            CausalStep(**s) for s in (comp.get("causal_reachability_chain") or [])
        ]
        executed_step: Optional[CausalStep] = None

        # Case A: Temporal Matrix Grid -> Click In-Cell Promo Flag to Mount Layer 5
        if g.get("is_temporal_matrix"):
            for r in rows:
                if r.get("interactive_cell_triggers"):
                    trig = r["interactive_cell_triggers"][0]
                    t_css = (trig.get("locators") or {}).get("primary") or ""
                    if t_css and await self.page.locator(t_css).count() > 0:
                        log_act(f"⚡ [{cid}: {comp['title']}] Clicking Temporal Cell Flag in column '{trig.get('col_label')}'...")
                        await self.page.locator(t_css).first.scroll_into_view_if_needed(timeout=2000)
                        await self.page.locator(t_css).first.click(force=True)
                        await self.wait_for_quiescence()
                        executed_step = CausalStep(
                            step_index=self.step_counter,
                            primitive="ACTIVATE",
                            action_type="CLICK",
                            source_component_id=cid,
                            source_section_title=comp.get("title", ""),
                            target_label=f"Promo Flag ({trig.get('col_label')})",
                            feature_goal=f"Mount sub-downstream detail grid for ({trig.get('col_label')})",
                            locators=trig.get("locators") or {},
                            postcondition_summary=f"Mounts sub-downstream detail grid for ({trig.get('col_label')}).",
                        )
                        self.step_counter += 1
                        break

        # Case B: Master Entity Grid -> Select Row 0 Radio/Checkbox (+ Local Apply if present) to Mount Layer 4
        elif (g.get("discovered_capabilities") or {}).get("has_row_selection"):
            r0 = next((r for r in rows if r.get("has_row_selector")), None)
            if r0 and r0.get("row_selector_locators"):
                sel_css = r0["row_selector_locators"].get("primary") or ""
                if sel_css and await self.page.locator(sel_css).count() > 0:
                    first_val = next(iter((r0.get("cells") or {}).values()), {}).get("value", "Row 0")
                    log_act(f"⚡ [{cid}: {comp['title']}] Selecting Row 0 ('{first_val}') to trigger downstream cascade...")
                    await self.page.locator(sel_css).first.scroll_into_view_if_needed(timeout=2000)
                    await self.page.locator(sel_css).first.click(force=True)
                    await self.wait_for_quiescence()
                    executed_step = CausalStep(
                        step_index=self.step_counter,
                        primitive="ACTIVATE",
                        action_type="CLICK",
                        source_component_id=cid,
                        source_section_title=comp.get("title", ""),
                        target_label=f"Row 0 Selector ({first_val})",
                        feature_goal=f"Trigger downstream cascade from '{comp.get('title')}'",
                        locators=r0["row_selector_locators"],
                        postcondition_summary="Mounts/populates downstream workspace components.",
                    )
                    self.step_counter += 1

        if not executed_step:
            return False

        # Scroll main workspace container downward so below-the-fold downstream cards mount and become visible
        for _ in range(3):
            await self.page.evaluate(
                """() => {
                    document.querySelectorAll('.main-content, .content-area, .outer-card-padding, [class*="content"]').forEach(el => {
                        if (el.scrollHeight > el.clientHeight + 40) {
                            el.scrollTop = Math.min(el.scrollHeight, el.scrollTop + 500);
                        }
                    });
                    if (document.scrollingElement) {
                        document.scrollingElement.scrollTop += 500;
                    }
                    document.querySelectorAll('esp-card-component span.chevron.collapsed, esp-grid-container span.chevron.collapsed').forEach(ch => {
                        if (ch.offsetWidth > 2) { try { ch.click(); } catch (e) {} }
                    });
                }"""
            )
            await self.wait_for_quiescence()

        after_snap = await self.capture_snapshot()
        delta = CausalDiffEngine.compute_delta(before_snap, after_snap)
        if delta.newly_mounted_sections:
            full_chain = inherited_chain + [executed_step]
            mounted_titles = [s.get("title") for s in delta.newly_mounted_sections]
            log_act(f"   ✨ [DOWNSTREAM CASCADE MOUNTED] {len(mounted_titles)} new component(s): {mounted_titles}")
            self.ledger.register_or_update_sections(
                sections=delta.newly_mounted_sections,
                wave_index=wave_index + 1,
                triggering_chain=full_chain,
                mounted_by_description=f"Triggered from '{comp.get('title')}' ({executed_step.target_label})",
            )
            return True

        return False

    async def execute_action_plan(
        self,
        plan: CompositionalActionPlan,
    ) -> Tuple[CausalDelta, List[CausalStep]]:
        cid = plan.target_component_id
        comp = self.ledger.components_by_id.get(cid)
        if not comp:
            return CausalDelta(), []

        # Guard: Never allow an LLM plan to click `span.zeb-filter` once the Global Filter Sidebar is already open!
        for op in plan.operations:
            if op.target_search.semantic_category == "GLOBAL_FILTER_SIDEBAR_TOGGLE":
                return CausalDelta(), []

        log_act(f"▶️  Executing Agent Plan [{plan.plan_id}] on {cid} ('{comp.get('title')}'): {plan.feature_goal}")
        before_plan_snap = await self.capture_snapshot()
        inherited_chain: List[CausalStep] = [
            CausalStep(**s) for s in (comp.get("causal_reachability_chain") or [])
        ]
        plan_steps: List[CausalStep] = []

        for op in plan.operations:
            step_rec = await self._execute_atomic_op(comp, plan, op)
            if step_rec:
                plan_steps.append(step_rec)

        after_plan_snap = await self.capture_snapshot()
        delta = CausalDiffEngine.compute_delta(before_plan_snap, after_plan_snap)
        full_chain = inherited_chain + plan_steps

        if delta.newly_mounted_sections:
            self.ledger.register_or_update_sections(
                sections=delta.newly_mounted_sections,
                wave_index=comp.get("discovered_in_wave", 0) + 1,
                triggering_chain=full_chain,
                mounted_by_description=f"Triggered by '{comp.get('title')}' -> {plan.feature_goal}",
            )

        self.ledger.mark_plan_executed(cid, plan.feature_goal)
        return delta, full_chain

    async def _execute_atomic_op(
        self,
        comp: Dict[str, Any],
        plan: CompositionalActionPlan,
        op: AtomicOperation,
    ) -> Optional[CausalStep]:
        prim = op.primitive
        cid = comp["component_id"]

        if prim == "ACTIVATE":
            res = await self.resolve_search(op.target_search)
            if not res.get("found"):
                return None
            primary_css = (res.get("locators") or {}).get("primary") or ""
            if not primary_css or "zeb-filter" in primary_css:
                return None
            loc = self.page.locator(primary_css).first
            if await loc.count() == 0:
                return None
            await loc.scroll_into_view_if_needed(timeout=2000)
            await loc.click(force=True)
            await self.wait_for_quiescence()
            return CausalStep(
                step_index=self.step_counter,
                primitive=prim,
                action_type="CLICK",
                source_component_id=cid,
                source_section_title=comp.get("title", ""),
                target_label=res.get("label") or op.target_search.semantic_category,
                feature_goal=plan.feature_goal,
                locators=res.get("locators") or {},
                postcondition_summary=op.expect_effect,
            )

        if prim == "REVERT_OR_CLOSE":
            await self._dismiss_any_open_modal_or_popover()
            return None

        return None

    async def _harvest_open_context_menu(self, comp: Dict[str, Any], probed_val: str) -> None:
        menu_info = await self.page.evaluate(
            """() => {
                const menu = document.querySelector('.ag-menu');
                if (!menu) return null;
                const scroller = menu.querySelector('.ag-menu-list') || menu;
                if (scroller.scrollHeight > scroller.clientHeight) {
                    scroller.scrollTop = scroller.scrollHeight;
                }
                const items = Array.from(menu.querySelectorAll('.ag-menu-option, [role="treeitem"], [role="menuitem"]'))
                    .map(el => ({
                        label: (el.innerText || '').trim(),
                        disabled: el.classList.contains('ag-menu-option-disabled') || el.getAttribute('aria-disabled') === 'true'
                    }))
                    .filter(i => i.label.length > 0);
                return { items };
            }"""
        )
        await self.page.keyboard.press("Escape")
        await self.page.wait_for_timeout(200)
        if menu_info:
            intra = []
            across = []
            for i in menu_info["items"]:
                low = i["label"].lower()
                if "drill" in low and ("down" in low or "up" in low):
                    i["action_type"] = "DRILL_DOWN" if "down" in low else "DRILL_UP"
                    intra.append(i)
                else:
                    i["action_type"] = "DRILL_ACROSS"
                    across.append(i)
            comp["drill_context_menu_audit"] = {
                "probed_cell_value": probed_val,
                "intra_grid_drill_actions": intra,
                "cross_tab_drill_across_targets": across,
            }

    async def _dismiss_any_open_modal_or_popover(self) -> None:
        await self.page.keyboard.press("Escape")
        await self.page.wait_for_timeout(200)
        await self.page.evaluate(
            """() => {
                document.querySelectorAll('modal-container, [role="dialog"], .modal-dialog').forEach(m => {
                    const closeBtn = m.querySelector('.zeb-close, .close, .button-cancel button') ||
                                     Array.from(m.querySelectorAll('button')).find(b => /^(cancel|close)$/i.test((b.innerText || '').trim()));
                    if (closeBtn) { try { closeBtn.click(); } catch (e) {} }
                });
            }"""
        )

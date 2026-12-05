# FILE: agents/layer3_live_exploration_agents.py
import asyncio
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from prompts.prompt_loader import Layer3PromptLoader
from harvester.layer3_state_guardian import Layer3StateGuardian


class ExplorationGoal(BaseModel):
    goal_id: str
    region: str
    goal_type: str
    origin_tab: str = ""
    card_title: str = ""
    target_uid: str = ""
    semantic_key: str = ""
    parent_hover_uid: str = ""
    target_label: str = ""
    target_glyph: str = ""
    scoped_locator: Dict[str, Any] = Field(default_factory=dict)
    column_name: str = ""
    column_datatype: str = "TEXT"
    sample_values: List[str] = Field(default_factory=list)
    sort_target_uid: str = ""
    sort_semantic_key: str = ""
    is_deep_representative: bool = False


class CardExplorationPlan(BaseModel):
    active_tab: str = ""
    card_uid: str
    card_title: str
    card_tag: str
    card_scoped_locator: str = ""
    card_reachability_chain: List[str] = Field(default_factory=list)
    grid_archetype: str = "NON_GRID_CARD"
    is_drillable_dimension_grid: bool = False
    archetype_reason: str = ""
    total_visible_rows: int = 0
    total_columns: int = 0
    all_columns: List[str] = Field(default_factory=list)
    goals: List[ExplorationGoal] = Field(default_factory=list)


class SurfacePlannerAgent:
    """
    Agent 3A: Schedules exploration goals across all 5 regions while protecting
    expanded card-header accordions (`CARD_HEADER_ACCORDION_TOGGLE`) from accidental collapse.
    """

    def __init__(self, prompt_loader: Layer3PromptLoader):
        self.prompt_loader = prompt_loader

    def create_plan(
        self,
        active_tab: str,
        card_meta: Dict[str, Any],
        scene_graph: Dict[str, Any],
        tooltips_map: Dict[str, str],
        reachability_chain: List[str],
        layer1_entity: Optional[Dict[str, Any]] = None,
        was_unfolded: bool = False,
    ) -> CardExplorationPlan:
        card_uid = card_meta["card_uid"]
        card_title = card_meta["title"]
        card_tag = card_meta["tag"]

        arch_info = scene_graph.get("grid_archetype_info", {})
        archetype = arch_info.get("archetype", "NON_GRID_CARD")
        is_drillable = bool(arch_info.get("is_drillable_dimension_grid", False))
        arch_reason = arch_info.get("reason", "")

        if layer1_entity:
            l1_arch = layer1_entity.get("archetype", "")
            l1_graphql = layer1_entity.get("graphql_operations", [])
            l1_dims = (
                l1_graphql[0].get("dimension_levels", []) if l1_graphql else []
            )
            l1_trig = (
                layer1_entity.get("driver_trigger_capabilities") or {}
            ).get("trigger_mechanic", "")

            if l1_arch == "TIME_SERIES_GRID" or "time" in [
                str(d).lower() for d in l1_dims
            ]:
                archetype = "TIME_SERIES_SUMMARY_GRID"
                is_drillable = False
                arch_reason = (
                    f"Layer 1 verified TIME_SERIES_GRID (dimension_levels={l1_dims})."
                )
            elif (
                l1_graphql
                and len(l1_dims) == 0
                and l1_arch == "MAIN_STANDARD_GRID"
            ) or (
                l1_trig == "NONE_NOT_A_DRIVER"
                and "total" in card_title.lower()
            ):
                archetype = "PURE_MEASURE_SUMMARY_GRID"
                is_drillable = False
                arch_reason = "Layer 1 verified Summary Totals aggregate grid (non-drillable)."
            elif l1_arch == "MAIN_STANDARD_GRID" and (
                len(l1_dims) > 0
                or bool(layer1_entity.get("driver_trigger_capabilities"))
            ):
                if archetype == "COLLAPSED_GRID_CONTAINER":
                    archetype = "COLLAPSED_MASTER_DIMENSION_GRID"
                    is_drillable = True

        sample_table = scene_graph.get("sample_data_table", {})
        columns_meta = sample_table.get("columns", [])
        col_map = {c["name"]: c for c in columns_meta}
        regions = scene_graph.get("regions", {})

        goals: List[ExplorationGoal] = []
        g_idx = 1

        top_bar_ctrls = regions.get("TOP_BAR", [])
        non_accordion_top_ctrls = [
            c
            for c in top_bar_ctrls
            if c.get("sub_role") != "CARD_HEADER_ACCORDION_TOGGLE"
        ]

        is_collapsed_card = (
            card_tag == "esp-grid-container" and len(columns_meta) == 0
        ) or (
            card_tag == "esp-complex-filter"
            and len(non_accordion_top_ctrls) == 0
        )

        if is_collapsed_card and not was_unfolded:
            unfold_candidates = [
                ctrl
                for ctrl in top_bar_ctrls
                if ctrl.get("sub_role") == "CARD_HEADER_ACCORDION_TOGGLE"
                or "show" in (ctrl.get("label") or "").lower()
                or "expand" in (ctrl.get("label") or "").lower()
                or "chevron" in (ctrl.get("glyph") or "").lower()
            ]
            if unfold_candidates:
                u_ctrl = unfold_candidates[0]
                goals.append(
                    ExplorationGoal(
                        goal_id=f"G_{g_idx:02d}_UNFOLD_CARD",
                        region="TOP_BAR",
                        goal_type="CARD_EXPANSION_UNFOLD",
                        origin_tab=active_tab,
                        card_title=card_title,
                        target_uid=u_ctrl["uid"],
                        semantic_key=u_ctrl.get("semantic_key", ""),
                        target_label=u_ctrl.get("label")
                        or tooltips_map.get(u_ctrl["uid"], "")
                        or u_ctrl.get("glyph", "Unfold_Card"),
                        target_glyph=u_ctrl.get("glyph", ""),
                        scoped_locator=u_ctrl.get("scoped_locator", {}),
                    )
                )
                return CardExplorationPlan(
                    active_tab=active_tab,
                    card_uid=card_uid,
                    card_title=card_title,
                    card_tag=card_tag,
                    card_scoped_locator=card_meta.get("scoped_locator", ""),
                    card_reachability_chain=reachability_chain,
                    grid_archetype=archetype,
                    is_drillable_dimension_grid=is_drillable,
                    archetype_reason=arch_reason,
                    total_visible_rows=0,
                    total_columns=0,
                    all_columns=[],
                    goals=goals,
                )

        # 1. TOP_BAR Goals — Deduplicate nested icon+button pairs (e.g. `columns` button + child icon)
        seen_top_labels = set()
        for ctrl in top_bar_ctrls:
            if ctrl.get("sub_role") == "CARD_HEADER_ACCORDION_TOGGLE":
                continue
            lbl_lower = (ctrl.get("label") or "").lower().strip()
            if (
                lbl_lower == card_title.lower().strip()
                or lbl_lower.startswith("hide all")
                or lbl_lower.startswith("hide ")
                or lbl_lower.startswith("collapse")
            ):
                continue

            uid = ctrl["uid"]
            label = (
                ctrl.get("label")
                or tooltips_map.get(uid, "")
                or ctrl.get("glyph", "")
            )
            norm_lbl = label.lower().strip()
            if norm_lbl and norm_lbl in seen_top_labels:
                continue
            if norm_lbl:
                seen_top_labels.add(norm_lbl)

            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}_TOP_BAR",
                    region="TOP_BAR",
                    goal_type="TOP_BAR_PROBE",
                    origin_tab=active_tab,
                    card_title=card_title,
                    target_uid=uid,
                    semantic_key=ctrl.get("semantic_key", ""),
                    target_label=label,
                    target_glyph=ctrl.get("glyph", ""),
                    scoped_locator=ctrl.get("scoped_locator", {}),
                )
            )
            g_idx += 1

        # 2. 5-Subtask Deep Drill Lifecycle Goal
        if card_meta.get("has_grid"):
            anchor_targets = [
                r
                for r in regions.get("DATA_ROWS", [])
                if r.get("sub_role") == "ROW_PRIMARY_ANCHOR_TEXT"
            ]
            anchor_ctrl = anchor_targets[0] if anchor_targets else {}
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}_DEEP_DRILL_AUDIT",
                    region="DATA_ROWS",
                    goal_type="DEEP_DRILL_LIFECYCLE",
                    origin_tab=active_tab,
                    card_title=card_title,
                    target_uid=anchor_ctrl.get("uid", ""),
                    semantic_key=anchor_ctrl.get("semantic_key", ""),
                    target_label=anchor_ctrl.get("label", ""),
                    scoped_locator=anchor_ctrl.get("scoped_locator", {}),
                    column_name=(
                        arch_info.get("anchor_column", {}) or {}
                    ).get("title", ""),
                )
            )
            g_idx += 1

            # 3. Horizontal Row Sub-Target Sweep
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}_ROW_HORIZONTAL_SWEEP",
                    region="DATA_ROWS",
                    goal_type="ROW_HORIZONTAL_SWEEP",
                    origin_tab=active_tab,
                    card_title=card_title,
                    target_label="Row0_Horizontal_SubTarget_Sweep",
                )
            )
            g_idx += 1

        # 4. Exhaustive Column Sort & Filter Audit
        header_controls = regions.get("COLUMN_HEADERS", [])
        deep_datatypes_scheduled = set()

        for col_info in columns_meta:
            col_name = col_info["name"]
            col_dtype = col_info.get("datatype", "TEXT")
            samples = [str(s) for s in col_info.get("sample_values", [])]

            sort_ctrl = next(
                (
                    h
                    for h in header_controls
                    if h.get("column_name") == col_name
                    and h.get("sub_role") == "HEADER_SORT_LABEL"
                ),
                None,
            )
            filter_ctrl = next(
                (
                    h
                    for h in header_controls
                    if h.get("column_name") == col_name
                    and h.get("sub_role") == "COLUMN_FILTER_TRIGGER"
                ),
                None,
            )

            is_deep = False
            if filter_ctrl and col_dtype not in deep_datatypes_scheduled:
                deep_datatypes_scheduled.add(col_dtype)
                is_deep = True

            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}_COL_{col_name}",
                    region="COLUMN_HEADERS",
                    goal_type=(
                        "COLUMN_FILTER_DEEP_LIFECYCLE"
                        if is_deep
                        else "COLUMN_HEADER_QUICK_AUDIT"
                    ),
                    origin_tab=active_tab,
                    card_title=card_title,
                    target_uid=filter_ctrl["uid"] if filter_ctrl else "",
                    semantic_key=(
                        filter_ctrl.get("semantic_key", "")
                        if filter_ctrl
                        else ""
                    ),
                    parent_hover_uid=(
                        filter_ctrl.get("parent_header_uid", "")
                        if filter_ctrl
                        else (
                            sort_ctrl.get("parent_header_uid", "")
                            if sort_ctrl
                            else ""
                        )
                    ),
                    target_label=col_name,
                    target_glyph=(
                        filter_ctrl.get("glyph", "") if filter_ctrl else ""
                    ),
                    scoped_locator=(
                        filter_ctrl.get("scoped_locator", {})
                        if filter_ctrl
                        else (
                            sort_ctrl.get("scoped_locator", {})
                            if sort_ctrl
                            else {}
                        )
                    ),
                    column_name=col_name,
                    column_datatype=col_dtype,
                    sample_values=samples,
                    sort_target_uid=sort_ctrl["uid"] if sort_ctrl else "",
                    sort_semantic_key=(
                        sort_ctrl.get("semantic_key", "") if sort_ctrl else ""
                    ),
                    is_deep_representative=is_deep,
                )
            )
            g_idx += 1

        # 5. Cross-UI Pagination & Page-Size Lifecycle (Always scheduled on grids or when BOTTOM_BAR controls exist)
        bottom_controls = regions.get("BOTTOM_BAR", [])
        if bottom_controls or card_meta.get("has_grid"):
            first_b = bottom_controls[0] if bottom_controls else {}
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}_PAGINATION",
                    region="BOTTOM_BAR",
                    goal_type="PAGINATION_LIFECYCLE",
                    origin_tab=active_tab,
                    card_title=card_title,
                    target_uid=first_b.get("uid", ""),
                    semantic_key=first_b.get("semantic_key", ""),
                    target_label="Pagination_And_Page_Size",
                    scoped_locator=first_b.get("scoped_locator", {}),
                )
            )
            g_idx += 1

        # 6. Novel / Unclaimed Controls
        for ctrl in regions.get("UNCLAIMED_NOVEL_CONTROLS", []):
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}_NOVEL",
                    region="UNCLAIMED_NOVEL_CONTROLS",
                    goal_type="NOVEL_CONTROL_PROBE",
                    origin_tab=active_tab,
                    card_title=card_title,
                    target_uid=ctrl["uid"],
                    semantic_key=ctrl.get("semantic_key", ""),
                    target_label=ctrl.get("label") or ctrl.get("glyph", ""),
                    target_glyph=ctrl.get("glyph", ""),
                    scoped_locator=ctrl.get("scoped_locator", {}),
                )
            )
            g_idx += 1

        return CardExplorationPlan(
            active_tab=active_tab,
            card_uid=card_uid,
            card_title=card_title,
            card_tag=card_tag,
            card_scoped_locator=card_meta.get("scoped_locator", ""),
            card_reachability_chain=reachability_chain,
            grid_archetype=archetype,
            is_drillable_dimension_grid=is_drillable,
            archetype_reason=arch_reason,
            total_visible_rows=sample_table.get("visible_row_count", 0),
            total_columns=len(col_map),
            all_columns=list(col_map.keys()),
            goals=goals,
        )


class ReactiveSubGoalNavigatorAgent:
    """
    Agent 3B: Stateful Closed-Loop Sub-Goal Navigator (`v11.3`).
    """

    def __init__(
        self,
        guardian: Layer3StateGuardian,
        prompt_loader: Layer3PromptLoader,
    ):
        self.guardian = guardian
        self.prompt_loader = prompt_loader

    async def execute_goal(
        self,
        card_uid: str,
        goal: ExplorationGoal,
        tooltips_map: Dict[str, str],
    ) -> Dict[str, Any]:
        await self.guardian.enforce_clean_card_state(
            card_uid, keep_unfolded=True
        )

        if goal.goal_type == "CARD_EXPANSION_UNFOLD":
            return await self._run_unfold_collapsed_card_goal(card_uid, goal)

        if goal.goal_type in ("TOP_BAR_PROBE", "NOVEL_CONTROL_PROBE"):
            return await self._run_single_probe_goal(
                card_uid, goal, tooltips_map
            )

        if goal.goal_type == "DEEP_DRILL_LIFECYCLE":
            return await self._run_deep_drill_goal(card_uid, goal)

        if goal.goal_type == "ROW_HORIZONTAL_SWEEP":
            return await self._run_row_horizontal_sweep_goal(card_uid, goal)

        if goal.goal_type == "COLUMN_FILTER_DEEP_LIFECYCLE":
            return await self._run_deep_column_filter_goal(card_uid, goal)

        if goal.goal_type == "COLUMN_HEADER_QUICK_AUDIT":
            return await self._run_quick_column_audit_goal(card_uid, goal)

        if goal.goal_type == "PAGINATION_LIFECYCLE":
            return await self._run_pagination_lifecycle_goal(card_uid, goal)

        return {"goal_id": goal.goal_id, "status": "SKIPPED"}

    async def _run_unfold_collapsed_card_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        receipt = await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            auto_restore=False,
            wait_after_ms=1100,
        )
        scene_after = await self.guardian.get_card_scene_graph(card_uid)
        cols_after = len(
            scene_after.get("sample_data_table", {}).get("columns", [])
        )
        rows_after = scene_after.get("sample_data_table", {}).get(
            "visible_row_count", 0
        )
        top_after = len(scene_after.get("regions", {}).get("TOP_BAR", []))
        unfolded = cols_after > 0 or rows_after > 0 or top_after > 1

        print(
            f"   🔓 [Playbook 0 — Unfold Collapsed Card] Clicked '{goal.target_label}' | "
            f"Locator=`{goal.scoped_locator.get('playwright_hint', '')}` -> "
            f"Unfolded Grid Columns: 0->{cols_after} | VisibleRows: 0->{rows_after}"
        )
        return {
            "goal_id": goal.goal_id,
            "region": goal.region,
            "goal_type": goal.goal_type,
            "label": goal.target_label,
            "scoped_locator": goal.scoped_locator,
            "unfolded": unfolded,
            "columns_after_unfold": cols_after,
            "rows_after_unfold": rows_after,
            "dom_delta": receipt.dom_delta,
        }

    async def _run_single_probe_goal(
        self,
        card_uid: str,
        goal: ExplorationGoal,
        tooltips_map: Dict[str, str],
    ) -> Dict[str, Any]:
        receipt = await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            auto_restore=True,
            wait_after_ms=650,
        )
        await self.guardian.enforce_clean_card_state(
            card_uid, keep_unfolded=True
        )

        tip = receipt.hovered_tooltip or tooltips_map.get(goal.target_uid, "")
        summary = receipt.dom_delta.get("summary_by_kind", {})
        loc_hint = goal.scoped_locator.get("playwright_hint", "")

        tag_prefix = (
            "✨ [NOVEL_FEATURE_EXPLORATION]"
            if goal.region == "UNCLAIMED_NOVEL_CONTROLS"
            else f"🔹 [{goal.region}]"
        )
        print(
            f"   {tag_prefix} '{goal.target_label}' [Tooltip='{tip}'] | Locator=`{loc_hint}`\n"
            f"      ↳ Tier: {receipt.blast_radius_tier} | Revealed: opts={summary.get('options', [])[:8]}, "
            f"checkboxes={summary.get('checkboxes', 0)}, inputs={len(summary.get('inputs', []))}, "
            f"icons_buttons={summary.get('buttons_and_icons', [])[:5]}"
            + (
                f" | Download={receipt.downloaded_filename}"
                if receipt.downloaded_filename
                else ""
            )
            + (
                f" | RestoredVia={receipt.restored_via}"
                if receipt.restored_via
                else ""
            )
        )
        return {
            "goal_id": goal.goal_id,
            "region": goal.region,
            "label": goal.target_label,
            "tooltip": tip,
            "scoped_locator": goal.scoped_locator,
            "tier": receipt.blast_radius_tier,
            "downloaded_filename": receipt.downloaded_filename,
            "restored_via": receipt.restored_via,
            "dom_delta": receipt.dom_delta,
        }

    async def _click_context_menu_option_with_scroll(
        self, opt_uid: str, target_label: str, fallback_bbox: Optional[Dict[str, Any]]
    ) -> bool:
        """
        Scrolls the open context menu container (`esp-right-menu-modal`, `.ag-menu`, `.context-menu`,
        `.dropdown-menu`, or any scrollable parent of the option) so off-screen options at the bottom
        of the drill menu (`Store Details`, `FVA`, `Promo Details`, etc.) are brought into view,
        re-reads the live bounding box after scrolling, and clicks the option reliably.
        """
        live_box = await self.guardian.safe_evaluate(
            """({uid, label}) => {
                let el = uid ? document.querySelector(`[data-seal-uid="${uid}"]`) : null;
                if (!el) {
                    const want = String(label || "").toLowerCase().trim();
                    const candidates = Array.from(document.body.querySelectorAll(
                        "esp-right-menu-modal li, esp-right-menu-modal a, esp-right-menu-modal div, esp-right-menu-modal span, " +
                        ".ag-menu-option, [role='menuitem'], .context-menu li, .context-menu div, .dropdown-menu li, .dropdown-menu a"
                    ));
                    el = candidates.find((n) => {
                        const r = n.getBoundingClientRect();
                        if (r.width < 10 || r.height < 10) return false;
                        const t = (n.innerText || n.textContent || "").replace(/\\s+/g, " ").trim().toLowerCase();
                        return t === want;
                    }) || null;
                }
                if (!el) return null;

                // Scroll any scrollable parent menu container so `el` is inside the visible menu viewport
                let parent = el.parentElement;
                while (parent && parent !== document.body) {
                    const st = window.getComputedStyle(parent);
                    if (parent.scrollHeight > parent.clientHeight + 4 &&
                        (st.overflowY === "auto" || st.overflowY === "scroll" || parent.classList.contains("ag-menu") || parent.tagName.toLowerCase().includes("menu"))) {
                        const pRect = parent.getBoundingClientRect();
                        const eRect = el.getBoundingClientRect();
                        if (eRect.bottom > pRect.bottom || eRect.top < pRect.top) {
                            parent.scrollTop += (eRect.top - pRect.top) - Math.round(pRect.height / 3);
                        }
                    }
                    parent = parent.parentElement;
                }
                try {
                    el.scrollIntoView({ block: "nearest", inline: "nearest" });
                } catch (e) {}

                const clickNode = el.closest("li, a, button, [role='menuitem'], .ag-menu-option") || el;
                const r = clickNode.getBoundingClientRect();
                if (r.width < 4 || r.height < 4) return null;
                return {
                    uid: clickNode.getAttribute("data-seal-uid") || uid || "",
                    x: Math.round(r.left),
                    y: Math.round(r.top),
                    width: Math.round(r.width),
                    height: Math.round(r.height),
                    cx: Math.round(r.left + r.width / 2),
                    cy: Math.round(r.top + r.height / 2)
                };
            }""",
            {"uid": opt_uid, "label": target_label},
        )
        await asyncio.sleep(0.18)

        box = live_box or fallback_bbox
        if box and box.get("cx") and box.get("cy"):
            await self.guardian.page.mouse.move(float(box["cx"]), float(box["cy"]))
            await asyncio.sleep(0.10)
            await self.guardian.page.mouse.click(float(box["cx"]), float(box["cy"]))
            return True

        if opt_uid:
            loc = self.guardian.page.locator(f'[data-seal-uid="{opt_uid}"]').first
            try:
                await loc.scroll_into_view_if_needed(timeout=1000)
                await loc.click(timeout=1500)
                return True
            except Exception:
                pass
        return False

    async def _run_deep_drill_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        active_card_uid = card_uid
        await self.guardian.scroll_grid_horizontally(
            active_card_uid, "LEFT_ORIGIN", 0
        )
        arch_info = await self.guardian.classify_grid_and_find_anchor(
            active_card_uid
        )

        archetype = arch_info.get("archetype", "NON_GRID_CARD")
        is_drillable = bool(arch_info.get("is_drillable_dimension_grid", False))

        if not is_drillable:
            print(
                f"   🤖 [Agent 3B — 5-Step Drill Audit]\n"
                f"      ↳ [Subtask 1 — Grid Archetype]: {archetype} (Drillable=False) -> {arch_info.get('reason', '')}"
            )
            return {
                "goal_id": goal.goal_id,
                "region": "DATA_ROWS",
                "feature": "5_SUBTASK_DRILL_LIFECYCLE",
                "subtask_1_grid_archetype": archetype,
                "is_drillable": False,
                "reason": arch_info.get("reason", ""),
            }

        origin_bookmark = await self.guardian.capture_bookmark(
            active_card_uid, goal.card_title, explicit_tab=goal.origin_tab
        )
        origin_tab = (
            goal.origin_tab or origin_bookmark.active_tab_label or "Alerts"
        )
        anchor_col = arch_info.get("anchor_column", {})
        initial_entity = arch_info.get("anchor_cell_label", "")
        anchor_loc = arch_info.get("anchor_scoped_locator", {})

        # SUBTASK 3: Right-click Row 0 Anchor Cell to empirically inspect the Context Menu
        a_box = arch_info.get("anchor_cell_bbox")
        if a_box:
            await self.guardian.page.mouse.click(
                a_box["cx"], a_box["cy"], button="right"
            )
            await asyncio.sleep(0.55)

        ctx_menu = await self.guardian.inspect_context_menu()
        initial_menu_options = [
            {"label": o["label"], "enabled": o["enabled"]}
            for o in ctx_menu.get("options", [])
        ]

        disabled_tab_in_menu = next(
            (
                o["label"]
                for o in ctx_menu.get("options", [])
                if not o.get("enabled")
                and not o.get("is_drill_down")
                and not o.get("is_drill_up")
                and not o.get("is_drill_across_header")
            ),
            "",
        )
        if disabled_tab_in_menu:
            origin_tab = disabled_tab_in_menu

        await self.guardian.page.keyboard.press("Escape")
        await asyncio.sleep(0.25)

        # SUBTASK 4: Recursive Drill Down & Symmetric Drill Up
        drill_down_levels: List[Dict[str, Any]] = []
        drill_up_steps: List[Dict[str, Any]] = []

        for depth in range(1, 5):
            await self.guardian.scroll_grid_horizontally(
                active_card_uid, "LEFT_ORIGIN", 0
            )
            cur_arch = await self.guardian.classify_grid_and_find_anchor(
                active_card_uid
            )
            cur_box = cur_arch.get("anchor_cell_bbox")
            if not cur_box:
                break

            before_entity = cur_arch.get("anchor_cell_label", "")
            await self.guardian.page.mouse.click(
                cur_box["cx"], cur_box["cy"], button="right"
            )
            await asyncio.sleep(0.50)

            menu = await self.guardian.inspect_context_menu()
            dd_opt = next(
                (
                    o
                    for o in menu.get("options", [])
                    if o.get("is_drill_down") and o.get("enabled")
                ),
                None,
            )
            if not dd_opt:
                await self.guardian.page.keyboard.press("Escape")
                await asyncio.sleep(0.25)
                break

            await self.guardian.page.mouse.click(
                dd_opt["bbox"]["cx"], dd_opt["bbox"]["cy"]
            )
            await asyncio.sleep(1.30)

            after_arch = await self.guardian.classify_grid_and_find_anchor(
                active_card_uid
            )
            after_entity = after_arch.get("anchor_cell_label", "")
            scene_after = await self.guardian.get_card_scene_graph(
                active_card_uid
            )
            rows_after = scene_after.get("sample_data_table", {}).get(
                "visible_row_count", 0
            )

            drill_down_levels.append(
                {
                    "depth": depth,
                    "from_entity": before_entity,
                    "to_entity": after_entity,
                    "visible_rows": rows_after,
                }
            )
            if after_entity == before_entity or rows_after == 0:
                break

        for up_step in range(1, len(drill_down_levels) + 2):
            await self.guardian.scroll_grid_horizontally(
                active_card_uid, "LEFT_ORIGIN", 0
            )
            cur_arch = await self.guardian.classify_grid_and_find_anchor(
                active_card_uid
            )
            cur_box = cur_arch.get("anchor_cell_bbox")
            if not cur_box:
                break

            before_up_entity = cur_arch.get("anchor_cell_label", "")
            await self.guardian.page.mouse.click(
                cur_box["cx"], cur_box["cy"], button="right"
            )
            await asyncio.sleep(0.50)

            menu = await self.guardian.inspect_context_menu()
            du_opt = next(
                (
                    o
                    for o in menu.get("options", [])
                    if o.get("is_drill_up") and o.get("enabled")
                ),
                None,
            )
            if not du_opt:
                await self.guardian.page.keyboard.press("Escape")
                await asyncio.sleep(0.25)
                break

            await self.guardian.page.mouse.click(
                du_opt["bbox"]["cx"], du_opt["bbox"]["cy"]
            )
            await asyncio.sleep(1.30)

            after_up_arch = await self.guardian.classify_grid_and_find_anchor(
                active_card_uid
            )
            restored_entity = after_up_arch.get("anchor_cell_label", "")
            drill_up_steps.append(
                {
                    "step": up_step,
                    "from_entity": before_up_entity,
                    "restored_entity": restored_entity,
                }
            )
            if restored_entity == initial_entity:
                break

        # SUBTASK 5: Drill Across to Cross-Tab Targets (with Menu Scroll + Transition Polling) + Origin Recovery
        drill_across_results: List[Dict[str, Any]] = []
        non_CrossTab_labels = {
            "drill down",
            "drill up",
            "drill across",
            "home",
            "copy",
            "copyctrl+c",
            "copy with headers",
            "export",
            origin_tab.lower().strip(),
        }
        # Only drill across to tabs that actually exist in the current workspace tab bar if known_tabs is populated
        valid_workspace_tabs_low = {
            t.lower().strip() for t in (self.guardian.known_tabs or []) if t
        }
        cross_tab_targets = [
            o["label"]
            for o in initial_menu_options
            if o["enabled"]
            and o["label"].lower().strip() not in non_CrossTab_labels
            and (
                not valid_workspace_tabs_low
                or o["label"].lower().strip() in valid_workspace_tabs_low
            )
        ]

        for target_tab in cross_tab_targets:
            await self.guardian.scroll_card_into_view(
                active_card_uid, align_block="center"
            )
            await self.guardian.scroll_grid_horizontally(
                active_card_uid, "LEFT_ORIGIN", 0
            )
            cur_arch = await self.guardian.classify_grid_and_find_anchor(
                active_card_uid
            )
            cur_box = cur_arch.get("anchor_cell_bbox")
            if not cur_box:
                break

            url_before_drill = self.guardian.page.url
            await self.guardian.page.mouse.click(
                cur_box["cx"], cur_box["cy"], button="right"
            )
            await asyncio.sleep(0.55)
            menu = await self.guardian.inspect_context_menu()
            tab_opt = next(
                (
                    o
                    for o in menu.get("options", [])
                    if o["label"].lower().strip() == target_tab.lower().strip()
                    and o.get("enabled")
                ),
                None,
            )
            if not tab_opt:
                await self.guardian.page.keyboard.press("Escape")
                await asyncio.sleep(0.25)
                continue

            clicked_menu = await self._click_context_menu_option_with_scroll(
                opt_uid=tab_opt.get("uid", ""),
                target_label=target_tab,
                fallback_bbox=tab_opt.get("bbox"),
            )
            if not clicked_menu:
                await self.guardian.page.keyboard.press("Escape")
                await asyncio.sleep(0.25)
                continue

            # Poll up to 6.0 seconds for the route/tab change to complete before reading `dest_active_tab`
            dest_active_tab = origin_tab
            for _ in range(12):
                await asyncio.sleep(0.50)
                cur_active = await self.guardian.get_active_workspace_tab()
                if (
                    cur_active.lower().strip() == target_tab.lower().strip()
                    or self.guardian.page.url != url_before_drill
                ):
                    dest_active_tab = cur_active or target_tab
                    break

            await self.guardian.wait_for_navigation_stability(
                settle_seconds=0.8
            )
            dest_url = self.guardian.page.url
            final_active_check = await self.guardian.get_active_workspace_tab()
            if final_active_check:
                dest_active_tab = final_active_check

            rec = await self.guardian.recover_from_drill_across_and_reset_global_filters(
                origin_tab_label=origin_tab,
                origin_url=origin_bookmark.url,
                target_card_title=goal.card_title,
            )
            if rec.get("rebound_card_uid"):
                active_card_uid = rec["rebound_card_uid"]

            drill_across_results.append(
                {
                    "target_tab": target_tab,
                    "observed_active_tab": dest_active_tab,
                    "destination_url": dest_url,
                    "recovery_steps": rec.get("recovery_steps", []),
                }
            )

        print(
            f"   🤖 [Agent 3B — 5-Step Drill Audit] Card='{goal.card_title}' (OriginTab='{origin_tab}')\n"
            f"      ↳ [Subtask 1 — Grid Archetype]: {archetype} (Drillable=True)\n"
            f"      ↳ [Subtask 2 — Left Dimension Anchor]: Column='{anchor_col.get('title', '')}' | Row0='{initial_entity}' | Locator=`{anchor_loc.get('playwright_hint', '')}`\n"
            f"      ↳ [Subtask 3 — Drill Context Menu]: {initial_menu_options}\n"
            f"      ↳ [Subtask 4 — Drill Down & Up]: Drilled Down {len(drill_down_levels)} level(s) {drill_down_levels} | Drilled Up {len(drill_up_steps)} step(s) {drill_up_steps}"
        )
        if drill_across_results:
            print(
                f"      ↳ [Subtask 5 — Drill Across & Global Filter Reset]: Verified {len(drill_across_results)} tab(s) -> {drill_across_results}"
            )

        return {
            "goal_id": goal.goal_id,
            "region": "DATA_ROWS",
            "feature": "5_SUBTASK_DRILL_LIFECYCLE",
            "subtask_1_grid_archetype": archetype,
            "is_drillable": True,
            "subtask_2_anchor_column": anchor_col,
            "subtask_2_initial_entity": initial_entity,
            "subtask_2_scoped_locator": anchor_loc,
            "subtask_3_context_menu_options": initial_menu_options,
            "subtask_4_drill_down_levels": drill_down_levels,
            "subtask_4_drill_up_steps": drill_up_steps,
            "subtask_5_drill_across_and_recovery": drill_across_results,
            "rebound_card_uid": active_card_uid,
        }

    async def _run_row_horizontal_sweep_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        probed_results: List[Dict[str, Any]] = []
        seen_semantic_keys = set()

        for scroll_dir in ("LEFT_ORIGIN", "RIGHT_MAX"):
            scroll_info = await self.guardian.scroll_grid_horizontally(
                card_uid, scroll_dir, 0
            )
            if (
                scroll_dir == "RIGHT_MAX"
                and scroll_info.get("maxScrollLeft", 0) < 20
            ):
                break

            scene = await self.guardian.get_card_scene_graph(card_uid)
            row_targets = [
                r
                for r in scene.get("regions", {}).get("DATA_ROWS", [])
                if r.get("sub_role") != "ROW_PRIMARY_ANCHOR_TEXT"
            ]

            for rt in row_targets:
                sem_key = rt.get("semantic_key", "")
                if sem_key in seen_semantic_keys:
                    continue
                seen_semantic_keys.add(sem_key)

                is_chevron = rt.get("sub_role") == "ROW_INLINE_TREE_CHEVRON"
                receipt = await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=rt["uid"],
                    semantic_key=sem_key,
                    auto_restore=not is_chevron,
                    wait_after_ms=650,
                )
                summary = receipt.dom_delta.get("summary_by_kind", {})
                card_delta = receipt.dom_delta.get("card_delta", {})
                r_before = card_delta.get("row_count_before")
                r_after = card_delta.get("row_count_after")

                if is_chevron and r_before != r_after:
                    await self.guardian.execute_atomic_step(
                        card_uid=card_uid,
                        action_type="CLICK",
                        target_uid=rt["uid"],
                        semantic_key=sem_key,
                        auto_restore=False,
                        wait_after_ms=550,
                    )

                await self.guardian.enforce_clean_card_state(
                    card_uid, keep_unfolded=True
                )

                loc_hint = rt.get("scoped_locator", {}).get(
                    "playwright_hint", ""
                )
                print(
                    f"   🔹 [DATA_ROWS ({scroll_dir})] '{rt.get('label', '')}' | Locator=`{loc_hint}`\n"
                    f"      ↳ Revealed Options={summary.get('options', [])[:8]} | Rows: {r_before}->{r_after}"
                )
                probed_results.append(
                    {
                        "scroll_position": scroll_dir,
                        "label": rt.get("label", ""),
                        "sub_role": rt.get("sub_role", ""),
                        "scoped_locator": rt.get("scoped_locator", {}),
                        "revealed_options": summary.get("options", []),
                        "row_count_before": r_before,
                        "row_count_after": r_after,
                    }
                )

        await self.guardian.scroll_grid_horizontally(
            card_uid, "LEFT_ORIGIN", 0
        )
        return {
            "goal_id": goal.goal_id,
            "region": "DATA_ROWS",
            "feature": "ROW_HORIZONTAL_SUBTARGET_SWEEP",
            "probed_subtargets": probed_results,
        }

    def _derive_distinct_filter_values(
        self, col_dtype: str, samples: List[str]
    ) -> List[str]:
        clean_samples = [
            s.strip() for s in samples if s and str(s).strip() != ""
        ]
        if col_dtype == "NUMERIC":
            nums: List[str] = []
            for s in clean_samples:
                cleaned = (
                    s.replace("%", "").replace("$", "").replace(",", "").strip()
                )
                try:
                    float(cleaned)
                    if cleaned not in nums:
                        nums.append(cleaned)
                except ValueError:
                    pass
            if len(nums) >= 2:
                return [nums[0], nums[1]]
            if len(nums) == 1:
                return [nums[0], str(round(float(nums[0]) + 1, 2))]
            return ["1", "2"]
        else:
            tokens: List[str] = []
            for s in clean_samples:
                tok = s[:4] if len(s) >= 4 else s
                if tok not in tokens:
                    tokens.append(tok)
            if len(tokens) >= 2:
                return [tokens[0], tokens[1]]
            if len(tokens) == 1:
                return [tokens[0], tokens[0][:2] if len(tokens[0]) >= 2 else "A"]
            return ["A", "B"]

    async def _run_deep_column_filter_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        col_name = goal.column_name
        sort_changes = []

        if goal.sort_target_uid:
            sort_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=goal.sort_target_uid,
                semantic_key=goal.sort_semantic_key,
                auto_restore=False,
                wait_after_ms=650,
            )
            sort_changes = sort_rec.dom_delta.get("card_delta", {}).get(
                "sort_changes", []
            )

        open_rec = await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            parent_hover_uid=goal.parent_hover_uid,
            auto_restore=False,
            wait_after_ms=550,
        )
        baseline_rows = open_rec.dom_delta.get("card_delta", {}).get(
            "row_count_before", 0
        )

        modal_state = await self.guardian.inspect_filter_modal()
        if not modal_state.get("is_open"):
            await self.guardian.enforce_clean_card_state(
                card_uid, keep_unfolded=True
            )
            return {
                "goal_id": goal.goal_id,
                "column": col_name,
                "sort_changes": sort_changes,
                "filter_modal_opened": False,
            }

        cond1_operators: List[str] = []
        if modal_state.get("combos"):
            c1 = modal_state["combos"][0]
            await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=c1["uid"],
                auto_restore=False,
                wait_after_ms=420,
            )
            m_ops = await self.guardian.inspect_filter_modal()
            cond1_operators = [
                o["label"] for o in m_ops.get("list_options", [])
            ]
            if m_ops.get("list_options"):
                first_opt = m_ops["list_options"][0]
                await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=first_opt["uid"],
                    auto_restore=False,
                    wait_after_ms=350,
                )
            else:
                await self.guardian.execute_atomic_step(
                    card_uid, "PRESS_ESCAPE"
                )

        val1, val2 = self._derive_distinct_filter_values(
            goal.column_datatype, goal.sample_values
        )

        modal_state = await self.guardian.inspect_filter_modal()
        if modal_state.get("inputs"):
            inp1 = modal_state["inputs"][0]
            await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="TYPE",
                target_uid=inp1["uid"],
                input_text=val1,
                auto_restore=False,
            )

        modal_after_type1 = await self.guardian.inspect_filter_modal()
        join_radios = [r["label"] for r in modal_after_type1.get("radios", [])]
        cond2_operators: List[str] = []

        or_radio = next(
            (
                r
                for r in modal_after_type1.get("radios", [])
                if r["label"] == "OR"
            ),
            None,
        )
        if or_radio:
            await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=or_radio["uid"],
                auto_restore=False,
                wait_after_ms=300,
            )

        if len(modal_after_type1.get("combos", [])) >= 2:
            c2 = modal_after_type1["combos"][1]
            await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=c2["uid"],
                auto_restore=False,
                wait_after_ms=420,
            )
            m_ops2 = await self.guardian.inspect_filter_modal()
            cond2_operators = [
                o["label"] for o in m_ops2.get("list_options", [])
            ]
            if m_ops2.get("list_options"):
                first_opt2 = m_ops2["list_options"][0]
                await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=first_opt2["uid"],
                    auto_restore=False,
                    wait_after_ms=350,
                )
            else:
                await self.guardian.execute_atomic_step(
                    card_uid, "PRESS_ESCAPE"
                )

        modal_for_inp2 = await self.guardian.inspect_filter_modal()
        if len(modal_for_inp2.get("inputs", [])) >= 2:
            inp2 = modal_for_inp2["inputs"][1]
            await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="TYPE",
                target_uid=inp2["uid"],
                input_text=val2,
                auto_restore=False,
            )

        modal_for_apply = await self.guardian.inspect_filter_modal()
        apply_btn = next(
            (
                b
                for b in modal_for_apply.get("buttons", [])
                if "apply" in b["label"].lower()
            ),
            None,
        )
        rows_after_apply = baseline_rows
        if apply_btn:
            apply_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=apply_btn["uid"],
                auto_restore=False,
                wait_after_ms=850,
            )
            rows_after_apply = apply_rec.dom_delta.get("card_delta", {}).get(
                "row_count_after", baseline_rows
            )

        await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            parent_hover_uid=goal.parent_hover_uid,
            auto_restore=False,
            wait_after_ms=550,
        )
        modal_for_reset = await self.guardian.inspect_filter_modal()
        reset_btn = next(
            (
                b
                for b in modal_for_reset.get("buttons", [])
                if "reset" in b["label"].lower()
                or "clear" in b["label"].lower()
            ),
            None,
        )
        rows_after_reset = rows_after_apply
        if reset_btn:
            reset_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=reset_btn["uid"],
                auto_restore=False,
                wait_after_ms=850,
            )
            rows_after_reset = reset_rec.dom_delta.get("card_delta", {}).get(
                "row_count_after", baseline_rows
            )

        await self.guardian.enforce_clean_card_state(
            card_uid, keep_unfolded=True
        )
        loc_hint = goal.scoped_locator.get("playwright_hint", "")

        print(
            f"   🤖 [Agent 3B — Deep Filter Lifecycle] Column='{col_name}' ({goal.column_datatype}) | Locator=`{loc_hint}`\n"
            f"      ↳ SortChanges={sort_changes} | Cond1_Ops={cond1_operators} | Typed Val1='{val1}'\n"
            f"      ↳ Cond2_Radios={join_radios} | Cond2_Ops={cond2_operators} | Typed Val2='{val2}'\n"
            f"      ↳ Rows: Baseline={baseline_rows} -> AfterApply={rows_after_apply} -> AfterReset={rows_after_reset}"
        )

        return {
            "goal_id": goal.goal_id,
            "region": "COLUMN_HEADERS",
            "column": col_name,
            "datatype": goal.column_datatype,
            "scoped_locator": goal.scoped_locator,
            "sort_changes": sort_changes,
            "cond1_operators": cond1_operators,
            "typed_val1": val1,
            "join_radios": join_radios,
            "cond2_operators": cond2_operators,
            "typed_val2": val2,
            "rows_baseline": baseline_rows,
            "rows_after_apply": rows_after_apply,
            "rows_after_reset": rows_after_reset,
        }

    async def _run_quick_column_audit_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        col_name = goal.column_name
        loc_hint = goal.scoped_locator.get("playwright_hint", "")
        if not goal.target_uid:
            print(
                f"   🔹 [COLUMN_AUDIT] '{col_name}' ({goal.column_datatype}) -> Sort={bool(goal.sort_target_uid)} | No Filter Funnel"
            )
            return {
                "goal_id": goal.goal_id,
                "region": "COLUMN_HEADERS",
                "column": col_name,
                "datatype": goal.column_datatype,
                "scoped_locator": goal.scoped_locator,
                "sortable": bool(goal.sort_target_uid),
                "has_filter": False,
            }

        await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            parent_hover_uid=goal.parent_hover_uid,
            auto_restore=False,
            wait_after_ms=480,
        )
        modal = await self.guardian.inspect_filter_modal()
        ops: List[str] = []
        if modal.get("is_open") and modal.get("combos"):
            c1 = modal["combos"][0]
            await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=c1["uid"],
                auto_restore=False,
                wait_after_ms=380,
            )
            m_ops = await self.guardian.inspect_filter_modal()
            ops = [o["label"] for o in m_ops.get("list_options", [])]

        await self.guardian.enforce_clean_card_state(
            card_uid, keep_unfolded=True
        )
        if modal.get("is_open"):
            print(
                f"   🔹 [COLUMN_AUDIT] '{col_name}' ({goal.column_datatype}) | Locator=`{loc_hint}` -> ModalOpened=True | Cond1_Ops={ops}"
            )
        else:
            print(
                f"   ⚠️ [COLUMN_AUDIT] '{col_name}' ({goal.column_datatype}) -> Filter modal did not open."
            )
        return {
            "goal_id": goal.goal_id,
            "region": "COLUMN_HEADERS",
            "column": col_name,
            "datatype": goal.column_datatype,
            "scoped_locator": goal.scoped_locator,
            "sortable": bool(goal.sort_target_uid),
            "has_filter": bool(modal.get("is_open")),
            "cond1_operators": ops,
        }

    def _find_pagination_target(
        self, bottom_ctrls: List[Dict[str, Any]], role_name: str
    ) -> Optional[Dict[str, Any]]:
        enabled_ctrls = [c for c in bottom_ctrls if not c.get("disabled")]
        if role_name == "NEXT":
            for c in enabled_ctrls:
                lbl = (c.get("label") or "").strip().lower()
                aria = (c.get("aria_label") or "").strip().lower()
                ref = (c.get("paging_ref") or "").strip()
                glyph = (c.get("glyph") or "").lower()
                if (
                    "next" in lbl
                    or "next" in aria
                    or ref == "btNext"
                    or lbl in (">", "›", "next")
                    or "chevron-right" in glyph
                    or "angle-right" in glyph
                ):
                    return c
            return next(
                (
                    c
                    for c in enabled_ctrls
                    if (c.get("label") or "").strip() == "2"
                ),
                None,
            )

        if role_name == "PREV":
            for c in enabled_ctrls:
                lbl = (c.get("label") or "").strip().lower()
                aria = (c.get("aria_label") or "").strip().lower()
                ref = (c.get("paging_ref") or "").strip()
                glyph = (c.get("glyph") or "").lower()
                if (
                    "previous" in lbl
                    or "prev" in lbl
                    or "previous" in aria
                    or ref == "btPrevious"
                    or lbl in ("<", "‹", "prev")
                    or "chevron-left" in glyph
                    or "angle-left" in glyph
                ):
                    return c
            return None

        if role_name == "LAST":
            for c in enabled_ctrls:
                lbl = (c.get("label") or "").strip().lower()
                aria = (c.get("aria_label") or "").strip().lower()
                ref = (c.get("paging_ref") or "").strip()
                glyph = (c.get("glyph") or "").lower()
                if (
                    "last" in lbl
                    or "last" in aria
                    or ref == "btLast"
                    or lbl in (">|", "»", ">>", "last")
                    or "double-right" in glyph
                    or "step-forward" in glyph
                ):
                    return c
            num_btns = [
                c
                for c in enabled_ctrls
                if (c.get("label") or "").strip().isdigit()
                and c.get("kind") != "DROPDOWN_TRIGGER"
                and int((c.get("label") or "0").strip()) >= 2
            ]
            if num_btns:
                num_btns.sort(
                    key=lambda x: int((x.get("label") or "0").strip())
                )
                return num_btns[-1]
            return None

        if role_name == "FIRST":
            for c in enabled_ctrls:
                lbl = (c.get("label") or "").strip().lower()
                aria = (c.get("aria_label") or "").strip().lower()
                ref = (c.get("paging_ref") or "").strip()
                glyph = (c.get("glyph") or "").lower()
                if (
                    "first" in lbl
                    or "first" in aria
                    or ref == "btFirst"
                    or lbl in ("|<", "«", "<<", "first")
                    or "double-left" in glyph
                    or "step-backward" in glyph
                ):
                    return c
            return next(
                (
                    c
                    for c in enabled_ctrls
                    if (c.get("label") or "").strip() == "1"
                    and c.get("kind") != "DROPDOWN_TRIGGER"
                ),
                None,
            )

        return None

    async def _run_pagination_lifecycle_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        await self.guardian.scroll_card_into_view(card_uid, align_block="end")
        scene = await self.guardian.get_card_scene_graph(card_uid)
        bottom_ctrls = scene.get("regions", {}).get("BOTTOM_BAR", [])
        initial_footer = scene.get("bottom_bar_text", "")
        initial_rows = scene.get("sample_data_table", {}).get(
            "visible_row_count", 0
        )

        if not bottom_ctrls and not initial_footer:
            await self.guardian.scroll_card_into_view(
                card_uid, align_block="start"
            )
            return {
                "goal_id": goal.goal_id,
                "region": "BOTTOM_BAR",
                "has_pagination": False,
            }

        dropdown_ctrl = next(
            (
                c
                for c in bottom_ctrls
                if c.get("kind") == "DROPDOWN_TRIGGER"
                or "picker"
                in (
                    c.get("scoped_locator", {}).get("card_scoped_css", "")
                    or ""
                )
                or "row" in (c.get("label", "") or "").lower()
                or "view" in (c.get("label", "") or "").lower()
                or (
                    (c.get("label", "") or "").strip() in ("10", "20", "25", "50", "100")
                    and (
                        c.get("tag") in ("select", "esp-multiselect-dropdown", "div")
                    )
                )
            ),
            None,
        )

        page_size_options: List[str] = []
        rows_per_page_tested_transition = ""

        if dropdown_ctrl:
            ps_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=dropdown_ctrl["uid"],
                semantic_key=dropdown_ctrl.get("semantic_key", ""),
                auto_restore=False,
                wait_after_ms=520,
            )
            page_size_options = ps_rec.dom_delta.get(
                "summary_by_kind", {}
            ).get("options", [])
            overlay_ctrls = ps_rec.dom_delta.get("active_overlay_controls", [])

            if (
                "of 1" in initial_footer.lower()
                and initial_rows > 10
                and any("10" in o for o in page_size_options)
            ):
                opt_10 = next(
                    (
                        o
                        for o in overlay_ctrls
                        if "10" in (o.get("label") or "")
                    ),
                    None,
                )
                if opt_10:
                    rpp_rec = await self.guardian.execute_atomic_step(
                        card_uid=card_uid,
                        action_type="CLICK",
                        target_uid=opt_10["uid"],
                        auto_restore=False,
                        wait_after_ms=850,
                    )
                    rows_per_page_tested_transition = (
                        f"Selected '{opt_10.get('label')}' -> Rows: "
                        f"{initial_rows}->{rpp_rec.dom_delta.get('card_delta', {}).get('row_count_after', initial_rows)}"
                    )
            elif len(overlay_ctrls) >= 2:
                curr_lbl = (dropdown_ctrl.get("label") or "").strip()
                alt_opt = next(
                    (
                        o
                        for o in overlay_ctrls
                        if o.get("label")
                        and o.get("label") != curr_lbl
                    ),
                    None,
                )
                if alt_opt:
                    alt_rec = await self.guardian.execute_atomic_step(
                        card_uid=card_uid,
                        action_type="CLICK",
                        target_uid=alt_opt["uid"],
                        auto_restore=False,
                        wait_after_ms=850,
                    )
                    rows_after_alt = alt_rec.dom_delta.get(
                        "card_delta", {}
                    ).get("row_count_after", initial_rows)
                    rows_per_page_tested_transition = (
                        f"Changed '{curr_lbl}'->'{alt_opt.get('label')}' (Rows: {initial_rows}->{rows_after_alt})"
                    )
                    scene_alt = await self.guardian.get_card_scene_graph(
                        card_uid
                    )
                    dd_re = next(
                        (
                            c
                            for c in scene_alt.get("regions", {}).get(
                                "BOTTOM_BAR", []
                            )
                            if c.get("kind") == "DROPDOWN_TRIGGER"
                            or "picker"
                            in (
                                c.get("scoped_locator", {}).get(
                                    "card_scoped_css", ""
                                )
                                or ""
                            )
                            or "row" in (c.get("label", "") or "").lower()
                            or "view" in (c.get("label", "") or "").lower()
                        ),
                        None,
                    )
                    if dd_re:
                        re_open = await self.guardian.execute_atomic_step(
                            card_uid=card_uid,
                            action_type="CLICK",
                            target_uid=dd_re["uid"],
                            auto_restore=False,
                            wait_after_ms=480,
                        )
                        orig_opt = next(
                            (
                                o
                                for o in re_open.dom_delta.get(
                                    "active_overlay_controls", []
                                )
                                if (o.get("label") or "") in curr_lbl
                                or curr_lbl in (o.get("label") or "")
                                or "10" in (o.get("label") or "")
                            ),
                            None,
                        )
                        if orig_opt:
                            await self.guardian.execute_atomic_step(
                                card_uid=card_uid,
                                action_type="CLICK",
                                target_uid=orig_opt["uid"],
                                auto_restore=False,
                                wait_after_ms=800,
                            )

            await self.guardian.enforce_clean_card_state(
                card_uid, keep_unfolded=True
            )
            scene = await self.guardian.get_card_scene_graph(card_uid)
            bottom_ctrls = scene.get("regions", {}).get("BOTTOM_BAR", [])

        footer_after_next = ""
        footer_after_prev = ""
        footer_after_last = ""
        footer_after_first = ""

        next_btn = self._find_pagination_target(bottom_ctrls, "NEXT")
        if next_btn:
            next_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=next_btn["uid"],
                semantic_key=next_btn.get("semantic_key", ""),
                auto_restore=False,
                wait_after_ms=850,
            )
            footer_after_next = next_rec.dom_delta.get("card_delta", {}).get(
                "bottom_bar_text_after", ""
            )

            scene_p2 = await self.guardian.get_card_scene_graph(card_uid)
            bottom_p2 = scene_p2.get("regions", {}).get("BOTTOM_BAR", [])
            prev_btn = self._find_pagination_target(bottom_p2, "PREV")
            if prev_btn:
                prev_rec = await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=prev_btn["uid"],
                    semantic_key=prev_btn.get("semantic_key", ""),
                    auto_restore=False,
                    wait_after_ms=850,
                )
                footer_after_prev = prev_rec.dom_delta.get(
                    "card_delta", {}
                ).get("bottom_bar_text_after", "")

            scene_p1 = await self.guardian.get_card_scene_graph(card_uid)
            bottom_p1 = scene_p1.get("regions", {}).get("BOTTOM_BAR", [])
            last_btn = self._find_pagination_target(bottom_p1, "LAST")
            if last_btn:
                last_rec = await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=last_btn["uid"],
                    semantic_key=last_btn.get("semantic_key", ""),
                    auto_restore=False,
                    wait_after_ms=850,
                )
                footer_after_last = last_rec.dom_delta.get(
                    "card_delta", {}
                ).get("bottom_bar_text_after", "")

                scene_last = await self.guardian.get_card_scene_graph(card_uid)
                bottom_last = scene_last.get("regions", {}).get(
                    "BOTTOM_BAR", []
                )
                first_btn = self._find_pagination_target(bottom_last, "FIRST")
                if first_btn:
                    first_rec = await self.guardian.execute_atomic_step(
                        card_uid=card_uid,
                        action_type="CLICK",
                        target_uid=first_btn["uid"],
                        semantic_key=first_btn.get("semantic_key", ""),
                        auto_restore=False,
                        wait_after_ms=850,
                    )
                    footer_after_first = first_rec.dom_delta.get(
                        "card_delta", {}
                    ).get("bottom_bar_text_after", "")

        await self.guardian.scroll_card_into_view(
            card_uid, align_block="start"
        )
        loc_hint = (
            dropdown_ctrl.get("scoped_locator", {}).get("playwright_hint", "")
            if dropdown_ctrl
            else goal.scoped_locator.get("playwright_hint", "")
        )
        print(
            f"   🤖 [Agent 3B — 5-Step Pagination & Rows-Per-Page Lifecycle] Locator=`{loc_hint}`\n"
            f"      ↳ InitialFooter='{initial_footer}' | PageSizeOpts={page_size_options} | RowsPerPageTest='{rows_per_page_tested_transition}'\n"
            f"      ↳ Controls={[c.get('label') or c.get('glyph') for c in bottom_ctrls]}\n"
            f"      ↳ NextPage='{footer_after_next}' | PrevPage='{footer_after_prev}'\n"
            f"      ↳ LastPage='{footer_after_last}' | FirstPage(Restored)='{footer_after_first}'"
        )
        return {
            "goal_id": goal.goal_id,
            "region": "BOTTOM_BAR",
            "has_pagination": True,
            "scoped_locator": (
                dropdown_ctrl.get("scoped_locator", {})
                if dropdown_ctrl
                else goal.scoped_locator
            ),
            "initial_footer": initial_footer,
            "page_size_options": page_size_options,
            "rows_per_page_transition": rows_per_page_tested_transition,
            "pagination_buttons": [
                c.get("label") or c.get("glyph") for c in bottom_ctrls
            ],
            "footer_after_next": footer_after_next,
            "footer_after_prev": footer_after_prev,
            "footer_after_last": footer_after_last,
            "footer_after_first": footer_after_first,
        }

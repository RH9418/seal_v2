# FILE: agents/layer3_live_exploration_agents.py
import asyncio
import re
from typing import Any, Callable, Dict, List
from pydantic import BaseModel, Field

from prompts.prompt_loader import Layer3PromptLoader
from harvester.layer3_state_guardian import Layer3StateGuardian


class ExplorationGoal(BaseModel):
    goal_id: str
    goal_type: str
    region: str
    target_uid: str
    semantic_key: str = ""
    parent_hover_uid: str = ""
    label: str = ""
    origin_tab: str = ""
    card_title: str = ""
    column_name: str = ""
    datatype: str = ""
    grid_archetype: str = ""
    deep_filter_lifecycle: bool = True
    test_value_1: str = ""
    test_value_2: str = ""
    scoped_locator: Dict[str, Any] = Field(default_factory=dict)
    reachability_chain: List[str] = Field(default_factory=list)
    rationale: str = ""


class ComponentExplorationPlan(BaseModel):
    card_title: str
    origin_tab: str = ""
    grid_archetype: str = "NON_GRID_CARD"
    is_drillable_dimension_grid: bool = False
    archetype_rationale: str = ""
    card_scoped_locator: str = ""
    card_reachability_chain: List[str] = Field(default_factory=list)
    total_visible_rows: int = 0
    total_columns: int = 0
    all_columns: List[str] = Field(default_factory=list)
    pagination_detected: bool = False
    bottom_bar_summary: str = ""
    goals: List[ExplorationGoal] = Field(default_factory=list)


class SurfacePlannerAgent:
    """
    Agent 3A (v10.1):
    Plans goals across all card regions with explicit `origin_tab` binding so Drill Across
    recovery always returns to the exact workspace tab being audited.
    """

    def __init__(self, prompt_loader: Layer3PromptLoader):
        self.prompt_loader = prompt_loader

    @staticmethod
    def _derive_sample_values(datatype: str, samples: List[str]) -> tuple[str, str]:
        clean_samples = [str(s).strip() for s in samples if str(s).strip()]
        if datatype == "NUMERIC":
            nums: List[str] = []
            for s in clean_samples:
                m = re.search(r"[-+]?\d+(\.\d+)?", s.replace(",", ""))
                if m:
                    nums.append(m.group(0))
            v1 = nums[0] if len(nums) >= 1 else "0"
            v2 = nums[1] if len(nums) >= 2 else v1
            return v1, v2
        else:
            if clean_samples:
                first = clean_samples[0]
                token1 = first[:4] if len(first) >= 4 else first
                second = clean_samples[1] if len(clean_samples) >= 2 else first
                token2 = second[:4] if len(second) >= 4 else second
                return token1, token2
            return "A", "E"

    def create_plan(
        self,
        active_tab: str,
        card_meta: Dict[str, Any],
        scene_graph: Dict[str, Any],
        tooltips: Dict[str, str],
        card_reachability: List[str],
        l1_entity_meta: Dict[str, Any],
        was_unfolded: bool = False,
    ) -> ComponentExplorationPlan:
        regions = scene_graph.get("regions", {})
        sample_table = scene_graph.get("sample_data_table", {})
        columns = sample_table.get("columns", [])
        bottom_text = scene_graph.get("bottom_bar_text", "")
        bottom_controls = regions.get("BOTTOM_BAR", [])
        card_title = card_meta.get("title", "")

        archetype_info = scene_graph.get("grid_archetype_info", {})
        dom_archetype = archetype_info.get("archetype", "NON_GRID_CARD")
        is_drillable = bool(archetype_info.get("is_drillable_dimension_grid", False))
        archetype_reason = archetype_info.get("reason", "")

        if l1_entity_meta:
            l1_arch = l1_entity_meta.get("entity_archetype", "")
            gql_op = l1_entity_meta.get("bound_graphql_operation_1to1") or {}
            dim_levels = gql_op.get("query_metadata", {}).get("dimension_levels", [])
            if l1_arch == "TIME_SERIES_GRID" or "time" in dim_levels:
                dom_archetype = "TIME_SERIES_SUMMARY_GRID"
                is_drillable = False
                archetype_reason = (
                    f"Layer 1 verified TIME_SERIES_GRID (dimension_levels={dim_levels}); "
                    "columns are dates/weeks and rows are measures (non-drillable)."
                )
            elif l1_arch == "MAIN_STANDARD_GRID" and dim_levels == []:
                dom_archetype = "PURE_MEASURE_SUMMARY_GRID"
                is_drillable = False
                archetype_reason = (
                    "Layer 1 verified pure aggregate summary grid (dimension_levels=[]); non-drillable."
                )
            elif l1_arch == "MAIN_STANDARD_GRID" and len(columns) == 0:
                dom_archetype = "COLLAPSED_MASTER_DIMENSION_GRID"
                is_drillable = bool(dim_levels)
                archetype_reason = (
                    f"Layer 1 verified MAIN_STANDARD_GRID (dimension_levels={dim_levels}), "
                    "currently in collapsed/hidden state (0 columns visible); requires unfolding first."
                )

        goals: List[ExplorationGoal] = []
        g_idx = 1

        # PLAYBOOK 0: Collapsed grid container check
        if (
            not was_unfolded
            and card_meta.get("tag") == "esp-grid-container"
            and len(columns) == 0
        ):
            unfold_candidates = [
                ctrl
                for ctrl in regions.get("TOP_BAR", [])
                if any(
                    kw in (ctrl.get("label") or "").lower()
                    or kw in (ctrl.get("glyph") or "").lower()
                    for kw in (
                        "show",
                        "expand",
                        "location",
                        "forecast total",
                        "chevron-right",
                        "chevron-down",
                        card_title.lower(),
                    )
                )
                and "fullscreen" not in (tooltips.get(ctrl.get("uid", ""), "")).lower()
                and "full-screen" not in (ctrl.get("glyph") or "").lower()
            ]
            if unfold_candidates:
                u_ctrl = unfold_candidates[0]
                u_lbl = u_ctrl.get("label") or u_ctrl.get("glyph") or "Unfold_Card"
                goals.append(
                    ExplorationGoal(
                        goal_id=f"G_{g_idx:02d}",
                        goal_type="CARD_EXPANSION_UNFOLD",
                        region="TOP_BAR",
                        target_uid=u_ctrl["uid"],
                        semantic_key=u_ctrl.get("semantic_key", ""),
                        label=u_lbl,
                        origin_tab=active_tab,
                        card_title=card_title,
                        scoped_locator=u_ctrl.get("scoped_locator", {}),
                        reachability_chain=card_reachability
                        + [f"Card('{card_title}') -> UnfoldTrigger('{u_lbl}')"],
                        rationale=f"Playbook 0: Card '{card_title}' has 0 visible columns; click '{u_lbl}' to unfold hidden grid and dynamically re-plan.",
                    )
                )
                return ComponentExplorationPlan(
                    card_title=card_title,
                    origin_tab=active_tab,
                    grid_archetype=dom_archetype,
                    is_drillable_dimension_grid=is_drillable,
                    archetype_rationale=archetype_reason,
                    card_scoped_locator=card_meta.get("scoped_locator", ""),
                    card_reachability_chain=card_reachability,
                    total_visible_rows=0,
                    total_columns=0,
                    all_columns=[],
                    pagination_detected=False,
                    bottom_bar_summary="",
                    goals=goals,
                )

        # 1. TOP_BAR Controls
        seen_top_labels = set()
        for ctrl in regions.get("TOP_BAR", []):
            uid = ctrl.get("uid", "")
            tip = tooltips.get(uid, "")
            raw_ctrl_lbl = (ctrl.get("label") or "").strip()
            glyph_lbl = (ctrl.get("glyph") or "").strip()
            label = (tip or raw_ctrl_lbl or glyph_lbl or "Toolbar_Control").strip()
            norm_lbl = label.lower()

            if (
                norm_lbl.startswith("hide ")
                or raw_ctrl_lbl.lower().startswith("hide ")
                or (
                    was_unfolded
                    and ("chevron-down" in glyph_lbl or "chevron-right" in glyph_lbl)
                    and ctrl.get("kind") != "DROPDOWN_TRIGGER"
                )
            ):
                continue

            if norm_lbl in seen_top_labels:
                continue
            seen_top_labels.add(norm_lbl)

            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="TOP_BAR_PROBE",
                    region="TOP_BAR",
                    target_uid=uid,
                    semantic_key=ctrl.get("semantic_key", ""),
                    label=label,
                    origin_tab=active_tab,
                    card_title=card_title,
                    scoped_locator=ctrl.get("scoped_locator", {}),
                    reachability_chain=card_reachability
                    + [f"Card('{card_title}') -> TOP_BAR -> '{label}'"],
                    rationale=f"Audit TOP_BAR control '{label}' and enforce clean state restoration.",
                )
            )
            g_idx += 1

        # 2. 5-SUBTASK DEEP DRILL LIFECYCLE
        if card_meta.get("has_grid") and len(columns) > 0:
            anchor_uid = archetype_info.get("anchor_cell_uid", "")
            anchor_label = archetype_info.get(
                "anchor_cell_label", "Anchor_Dimension_Row_0"
            )
            anchor_loc = archetype_info.get("anchor_scoped_locator", {})
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="DEEP_DRILL_LIFECYCLE",
                    region="DATA_ROWS",
                    target_uid=anchor_uid,
                    semantic_key="DATA_ROWS::ROW_PRIMARY_ANCHOR_TEXT::0",
                    label=anchor_label,
                    origin_tab=active_tab,
                    card_title=card_title,
                    grid_archetype=dom_archetype,
                    scoped_locator=anchor_loc,
                    reachability_chain=card_reachability
                    + [
                        f"Card('{card_title}') -> ScrollLeft(0) -> AnchorColumn -> RightClick('{anchor_label}')"
                    ],
                    rationale=archetype_reason,
                )
            )
            g_idx += 1

        # 3. DATA_ROWS: Inline Tree Chevrons ('>'), Alert Status Dropdowns & Horizontal Sweep
        if card_meta.get("has_grid") and len(columns) > 0:
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="ROW_HORIZONTAL_SWEEP_AND_INTERACTION",
                    region="DATA_ROWS",
                    target_uid="",
                    label="Row0_Interactive_Cells_And_Status_Sweep",
                    origin_tab=active_tab,
                    card_title=card_title,
                    reachability_chain=card_reachability
                    + [f"Card('{card_title}') -> DATA_ROWS[0] -> HorizontalSweep"],
                    rationale="Playbook 4: Sweep Row 0 from left to right to audit inline tree chevrons ('>'), in-cell status dropdowns ('Alert Status'), and override/flag cells.",
                )
            )
            g_idx += 1

        # 4. EXHAUSTIVE COLUMN HEADERS AUDIT
        header_controls = regions.get("COLUMN_HEADERS", [])
        seen_dtypes_for_deep_apply = set()

        for col_info in columns:
            col_name = col_info["name"]
            dt = col_info.get("datatype", "TEXT")
            v1, v2 = self._derive_sample_values(dt, col_info.get("sample_values", []))

            sort_ctrl = next(
                (
                    h
                    for h in header_controls
                    if h.get("sub_role") == "HEADER_SORT_LABEL"
                    and h.get("column_name") == col_name
                ),
                None,
            )
            funnel_ctrl = next(
                (
                    h
                    for h in header_controls
                    if h.get("sub_role") == "COLUMN_FILTER_TRIGGER"
                    and h.get("column_name") == col_name
                ),
                None,
            )

            do_full_apply_cycle = dt not in seen_dtypes_for_deep_apply
            if do_full_apply_cycle:
                seen_dtypes_for_deep_apply.add(dt)

            target_ctrl = funnel_ctrl or sort_ctrl
            if not target_ctrl:
                continue

            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="COLUMN_AUDIT",
                    region="COLUMN_HEADERS",
                    target_uid=target_ctrl["uid"],
                    semantic_key=target_ctrl.get("semantic_key", ""),
                    parent_hover_uid=target_ctrl.get("parent_header_uid", ""),
                    label=f"Column_{col_name}",
                    origin_tab=active_tab,
                    card_title=card_title,
                    column_name=col_name,
                    datatype=dt,
                    deep_filter_lifecycle=do_full_apply_cycle,
                    test_value_1=v1,
                    test_value_2=v2,
                    scoped_locator=target_ctrl.get("scoped_locator", {}),
                    reachability_chain=card_reachability
                    + [
                        f"Card('{card_title}') -> COLUMN_HEADERS('{col_name}') -> HoverHeader -> ClickFilterIcon"
                    ],
                    rationale=f"Audit column '{col_name}' ({dt}) sort + filter capabilities.",
                )
            )
            g_idx += 1

        # 5. BOTTOM_BAR: Cross-UI Pagination & Page-Size Navigation
        has_pagination = bool(
            bottom_controls
            and (
                re.search(
                    r"\bof\b|\bpage\b|\bshowing\b|\brow", bottom_text, re.IGNORECASE
                )
                or len(bottom_controls) >= 2
            )
        )
        if has_pagination:
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="PAGINATION_LIFECYCLE",
                    region="BOTTOM_BAR",
                    target_uid=bottom_controls[0]["uid"],
                    semantic_key=bottom_controls[0].get("semantic_key", ""),
                    label=bottom_text or "Pagination_Footer",
                    origin_tab=active_tab,
                    card_title=card_title,
                    scoped_locator=bottom_controls[0].get("scoped_locator", {}),
                    reachability_chain=card_reachability
                    + [f"Card('{card_title}') -> BOTTOM_BAR -> PaginationControls"],
                    rationale="Playbook 5: Cross-UI Pagination & Rows-per-Page lifecycle (UI 1 & UI 2).",
                )
            )
            g_idx += 1

        # 6. UNCLAIMED_NOVEL_CONTROLS
        for n_ctrl in regions.get("UNCLAIMED_NOVEL_CONTROLS", []):
            n_label = n_ctrl.get("label") or n_ctrl.get("glyph") or "Novel_Control"
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="NOVEL_FEATURE_EXPLORATION",
                    region="UNCLAIMED_NOVEL_CONTROLS",
                    target_uid=n_ctrl["uid"],
                    semantic_key=n_ctrl.get("semantic_key", ""),
                    label=n_label,
                    origin_tab=active_tab,
                    card_title=card_title,
                    scoped_locator=n_ctrl.get("scoped_locator", {}),
                    reachability_chain=card_reachability
                    + [f"Card('{card_title}') -> UNCLAIMED_NOVEL_CONTROLS -> '{n_label}'"],
                    rationale=f"Open-ended reactive exploration of novel feature '{n_label}'.",
                )
            )
            g_idx += 1

        return ComponentExplorationPlan(
            card_title=card_title,
            origin_tab=active_tab,
            grid_archetype=dom_archetype,
            is_drillable_dimension_grid=is_drillable,
            archetype_rationale=archetype_reason,
            card_scoped_locator=card_meta.get("scoped_locator", ""),
            card_reachability_chain=card_reachability,
            total_visible_rows=sample_table.get("visible_row_count", 0),
            total_columns=len(columns),
            all_columns=[c["name"] for c in columns],
            pagination_detected=has_pagination,
            bottom_bar_summary=bottom_text,
            goals=goals,
        )


class ReactiveSubGoalNavigatorAgent:
    """
    Agent 3B (v10.1):
    Executes goals with strict one-feature-at-a-time isolation and exact `origin_tab` recovery.
    """

    def __init__(
        self, guardian: Layer3StateGuardian, prompt_loader: Layer3PromptLoader
    ):
        self.guardian = guardian
        self.prompt_loader = prompt_loader
        self._playbook_registry: Dict[str, Callable] = {
            "CARD_EXPANSION_UNFOLD": self._run_card_unfold_goal,
            "TOP_BAR_PROBE": self._run_top_bar_goal,
            "DEEP_DRILL_LIFECYCLE": self._run_deep_drill_goal,
            "ROW_HORIZONTAL_SWEEP_AND_INTERACTION": self._run_row_horizontal_sweep_goal,
            "COLUMN_AUDIT": self._run_column_audit_goal,
            "PAGINATION_LIFECYCLE": self._run_pagination_lifecycle_goal,
            "NOVEL_FEATURE_EXPLORATION": self._run_open_ended_reactive_probe,
        }

    async def execute_goal(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        try:
            is_unfold = goal.goal_type == "CARD_EXPANSION_UNFOLD"
            await self.guardian.enforce_clean_card_state(
                card_uid, keep_unfolded=not is_unfold
            )
            handler = self._playbook_registry.get(
                goal.goal_type, self._run_open_ended_reactive_probe
            )
            result = await handler(card_uid, goal, tooltips)
            active_uid = result.get("rebound_card_uid") or card_uid
            await self.guardian.enforce_clean_card_state(
                active_uid, keep_unfolded=True
            )
            return result
        except Exception as err:
            print(f"   ⚠️ [Goal Error in {goal.goal_id} '{goal.label}']: {err}")
            await self.guardian.enforce_clean_card_state(card_uid, keep_unfolded=True)
            return {"goal_id": goal.goal_id, "label": goal.label, "error": str(err)}

    async def _run_card_unfold_goal(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        receipt = await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            auto_restore=False,
            wait_after_ms=950,
        )
        c_delta = receipt.dom_delta.get("card_delta", {})
        cols_after = c_delta.get("column_count_after", 0)
        rows_after = c_delta.get("row_count_after", 0)
        print(
            f"   🔓 [Playbook 0 — Unfold Collapsed Card] Clicked '{goal.label}' | "
            f"Locator=`{goal.scoped_locator.get('playwright_hint', '')}` -> "
            f"Unfolded Grid Columns: 0->{cols_after} | VisibleRows: 0->{rows_after}"
        )
        return {
            "goal_id": goal.goal_id,
            "goal_type": goal.goal_type,
            "label": goal.label,
            "unfolded": cols_after > 0 or rows_after > 0,
            "columns_after": cols_after,
            "rows_after": rows_after,
        }

    async def _run_deep_drill_goal(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        drill_trace: Dict[str, Any] = {
            "goal_id": goal.goal_id,
            "card_title": goal.card_title,
            "origin_tab": goal.origin_tab,
            "rebound_card_uid": card_uid,
            "subtask_1_archetype": {},
            "subtask_2_anchor_column": {},
            "subtask_3_initial_drill_menu": [],
            "subtask_4_drill_down_levels": [],
            "subtask_4_drill_up_levels": [],
            "subtask_5_drill_across_verifications": [],
        }

        await self.guardian.scroll_grid_horizontally(card_uid, "LEFT_ORIGIN", 0)
        arch_info = await self.guardian.classify_grid_and_find_anchor(card_uid)

        archetype = goal.grid_archetype or arch_info.get("archetype", "UNKNOWN")
        if archetype == "COLLAPSED_MASTER_DIMENSION_GRID":
            archetype = "MASTER_DIMENSION_GRID"
        is_drillable = arch_info.get("is_drillable_dimension_grid", False) and (
            archetype == "MASTER_DIMENSION_GRID"
        )
        drill_trace["subtask_1_archetype"] = {
            "archetype": archetype,
            "is_drillable_dimension_grid": is_drillable,
            "rationale": arch_info.get("reason", "") or goal.rationale,
        }

        if not is_drillable:
            print(
                f"   🤖 [Agent 3B — 5-Step Drill Audit]\n"
                f"      ↳ [Subtask 1 — Grid Archetype]: {archetype} (Drillable=False) -> {drill_trace['subtask_1_archetype']['rationale']}"
            )
            return drill_trace

        anchor_col = arch_info.get("anchor_column", {})
        anchor_label = arch_info.get("anchor_cell_label", goal.label)
        anchor_loc = arch_info.get("anchor_scoped_locator", goal.scoped_locator)
        drill_trace["subtask_2_anchor_column"] = {
            "column_name": anchor_col.get("title", ""),
            "col_id": anchor_col.get("col_id", ""),
            "row_0_entity_label": anchor_label,
            "scoped_locator": anchor_loc,
        }

        origin_bookmark = await self.guardian.capture_bookmark(
            card_uid, card_title=goal.card_title, explicit_tab=goal.origin_tab
        )
        origin_url = origin_bookmark.url

        anchor_bbox = arch_info.get("anchor_cell_bbox")
        if anchor_bbox:
            await self.guardian.page.mouse.click(
                anchor_bbox["cx"], anchor_bbox["cy"], button="right"
            )
            await asyncio.sleep(0.55)

        menu_state = await self.guardian.inspect_context_menu()
        drill_trace["subtask_3_initial_drill_menu"] = [
            {"label": m["label"], "enabled": m["enabled"]}
            for m in menu_state.get("options", [])
        ]

        # Ground-truth origin tab check: in the drill menu, the current active tab is disabled (enabled=False)!
        disabled_tab_in_menu = next(
            (
                m["label"]
                for m in drill_trace["subtask_3_initial_drill_menu"]
                if not m.get("enabled")
                and m["label"].lower()
                not in ("drill down", "drill up", "drill across", "home")
            ),
            "",
        )
        origin_tab = (
            goal.origin_tab
            or disabled_tab_in_menu
            or origin_bookmark.active_tab_label
            or "Alerts"
        )
        drill_trace["origin_tab"] = origin_tab

        print(
            f"   🤖 [Agent 3B — 5-Step Drill Audit] Card='{goal.card_title}' (OriginTab='{origin_tab}')\n"
            f"      ↳ [Subtask 1 — Grid Archetype]: {archetype} (Drillable=True)\n"
            f"      ↳ [Subtask 2 — Left Dimension Anchor]: Column='{anchor_col.get('title', '')}' | Row0='{anchor_label}' | Locator=`{anchor_loc.get('playwright_hint', '')}`\n"
            f"      ↳ [Subtask 3 — Drill Context Menu]: {drill_trace['subtask_3_initial_drill_menu']}"
        )

        await self.guardian.enforce_clean_card_state(card_uid, keep_unfolded=True)

        max_depth = 6
        current_depth = 0
        last_entity_label = anchor_label

        while current_depth < max_depth:
            await self.guardian.scroll_grid_horizontally(card_uid, "LEFT_ORIGIN", 0)
            live_arch = await self.guardian.classify_grid_and_find_anchor(card_uid)
            live_bbox = live_arch.get("anchor_cell_bbox")
            if not live_bbox:
                break

            await self.guardian.page.mouse.click(
                live_bbox["cx"], live_bbox["cy"], button="right"
            )
            await asyncio.sleep(0.50)

            m_now = await self.guardian.inspect_context_menu()
            dd_opt = next(
                (
                    o
                    for o in m_now.get("options", [])
                    if o.get("is_drill_down") and o.get("enabled")
                ),
                None,
            )
            if not dd_opt:
                await self.guardian.enforce_clean_card_state(
                    card_uid, keep_unfolded=True
                )
                break

            await self.guardian.page.mouse.click(
                dd_opt["bbox"]["cx"], dd_opt["bbox"]["cy"]
            )
            await asyncio.sleep(1.10)

            after_arch = await self.guardian.classify_grid_and_find_anchor(card_uid)
            new_entity_label = after_arch.get("anchor_cell_label", "")
            scene_after = await self.guardian.get_card_scene_graph(card_uid)
            rows_after = scene_after.get("sample_data_table", {}).get(
                "visible_row_count", 0
            )

            current_depth += 1
            drill_trace["subtask_4_drill_down_levels"].append(
                {
                    "depth": current_depth,
                    "from_entity": last_entity_label,
                    "to_entity": new_entity_label,
                    "visible_rows": rows_after,
                }
            )
            if new_entity_label == last_entity_label:
                break
            last_entity_label = new_entity_label

        for step_idx in range(current_depth + 2):
            await self.guardian.scroll_grid_horizontally(card_uid, "LEFT_ORIGIN", 0)
            live_arch = await self.guardian.classify_grid_and_find_anchor(card_uid)
            live_bbox = live_arch.get("anchor_cell_bbox")
            if not live_bbox:
                break

            await self.guardian.page.mouse.click(
                live_bbox["cx"], live_bbox["cy"], button="right"
            )
            await asyncio.sleep(0.50)

            m_up = await self.guardian.inspect_context_menu()
            du_opt = next(
                (
                    o
                    for o in m_up.get("options", [])
                    if o.get("is_drill_up") and o.get("enabled")
                ),
                None,
            )
            if not du_opt:
                await self.guardian.enforce_clean_card_state(
                    card_uid, keep_unfolded=True
                )
                break

            before_up_lbl = live_arch.get("anchor_cell_label", "")
            await self.guardian.page.mouse.click(
                du_opt["bbox"]["cx"], du_opt["bbox"]["cy"]
            )
            await asyncio.sleep(1.10)

            after_up_arch = await self.guardian.classify_grid_and_find_anchor(card_uid)
            after_up_lbl = after_up_arch.get("anchor_cell_label", "")
            drill_trace["subtask_4_drill_up_levels"].append(
                {
                    "step": step_idx + 1,
                    "from_entity": before_up_lbl,
                    "restored_entity": after_up_lbl,
                }
            )
            if after_up_lbl == before_up_lbl:
                break

        print(
            f"      ↳ [Subtask 4 — Drill Down & Up]: Drilled Down {len(drill_trace['subtask_4_drill_down_levels'])} level(s) {drill_trace['subtask_4_drill_down_levels']} | "
            f"Drilled Up {len(drill_trace['subtask_4_drill_up_levels'])} step(s) {drill_trace['subtask_4_drill_up_levels']}"
        )

        # Subtask 5: Drill Across across all enabled cross-tab options (excluding 'Home' and `origin_tab`)
        cross_tab_targets = [
            m["label"]
            for m in drill_trace["subtask_3_initial_drill_menu"]
            if m.get("enabled")
            and not any(
                k == m["label"].lower().strip()
                or k in m["label"].lower()
                for k in (
                    "drill down",
                    "drill up",
                    "drill across",
                    "home",
                    origin_tab.lower().strip(),
                )
            )
        ]

        active_card_uid = card_uid
        for target_tab_name in cross_tab_targets:
            await self.guardian.scroll_grid_horizontally(
                active_card_uid, "LEFT_ORIGIN", 0
            )
            live_arch = await self.guardian.classify_grid_and_find_anchor(
                active_card_uid
            )
            live_bbox = live_arch.get("anchor_cell_bbox")
            if not live_bbox:
                break

            await self.guardian.page.mouse.click(
                live_bbox["cx"], live_bbox["cy"], button="right"
            )
            await asyncio.sleep(0.50)

            m_da = await self.guardian.inspect_context_menu()
            da_opt = next(
                (
                    o
                    for o in m_da.get("options", [])
                    if o.get("label", "").lower() == target_tab_name.lower()
                    and o.get("enabled")
                ),
                None,
            )
            if not da_opt:
                await self.guardian.enforce_clean_card_state(
                    active_card_uid, keep_unfolded=True
                )
                continue

            await self.guardian.page.mouse.click(
                da_opt["bbox"]["cx"], da_opt["bbox"]["cy"]
            )
            await asyncio.sleep(1.50)

            dest_tab = await self.guardian.get_active_workspace_tab()
            dest_url = self.guardian.page.url

            recovery = (
                await self.guardian.recover_from_drill_across_and_reset_global_filters(
                    origin_tab_label=origin_tab,
                    origin_url=origin_url,
                    target_card_title=goal.card_title,
                )
            )
            if recovery.get("rebound_card_uid"):
                active_card_uid = recovery["rebound_card_uid"]
                drill_trace["rebound_card_uid"] = active_card_uid

            drill_trace["subtask_5_drill_across_verifications"].append(
                {
                    "target_tab": target_tab_name,
                    "observed_active_tab": dest_tab,
                    "destination_url": dest_url,
                    "recovery_steps": recovery.get("recovery_steps", []),
                }
            )

        if drill_trace["subtask_5_drill_across_verifications"]:
            print(
                f"      ↳ [Subtask 5 — Drill Across & Global Filter Reset]: Verified {len(drill_trace['subtask_5_drill_across_verifications'])} tab(s) -> {drill_trace['subtask_5_drill_across_verifications']}"
            )
        return drill_trace

    async def _run_row_horizontal_sweep_goal(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        interactions: List[Dict[str, Any]] = []
        probed_keys = set()

        for scroll_dir in ("LEFT_ORIGIN", "RIGHT_MAX"):
            scroll_res = await self.guardian.scroll_grid_horizontally(
                card_uid, scroll_dir, 0
            )
            scene = await self.guardian.get_card_scene_graph(card_uid)
            row_ctrls = scene.get("regions", {}).get("DATA_ROWS", [])

            for r_ctrl in row_ctrls:
                sub_role = r_ctrl.get("sub_role", "")
                if sub_role == "ROW_PRIMARY_ANCHOR_TEXT":
                    continue
                dedup = f"{sub_role}::{r_ctrl.get('col_id', '')}"
                if dedup in probed_keys:
                    continue
                probed_keys.add(dedup)

                is_inline_chevron = sub_role == "ROW_INLINE_TREE_CHEVRON"
                click_rec = await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=r_ctrl["uid"],
                    semantic_key=r_ctrl.get("semantic_key", ""),
                    auto_restore=not is_inline_chevron,
                    wait_after_ms=650,
                )
                summary = click_rec.dom_delta.get("summary_by_kind", {})
                c_delta = click_rec.dom_delta.get("card_delta", {})
                opts = summary.get("options", [])
                r_before = c_delta.get("row_count_before", 0)
                r_after = c_delta.get("row_count_after", 0)

                if is_inline_chevron and r_before != r_after:
                    await self.guardian.execute_atomic_step(
                        card_uid=card_uid,
                        action_type="CLICK",
                        target_uid=r_ctrl["uid"],
                        semantic_key=r_ctrl.get("semantic_key", ""),
                        auto_restore=False,
                        wait_after_ms=600,
                    )

                lbl = r_ctrl.get("label") or sub_role
                loc_hint = r_ctrl.get("scoped_locator", {}).get("playwright_hint", "")
                print(
                    f"   🔹 [DATA_ROWS ({scroll_dir})] '{lbl}' | Locator=`{loc_hint}`\n"
                    f"      ↳ Revealed Options={opts} | Rows: {r_before}->{r_after}"
                )
                interactions.append(
                    {
                        "scroll_position": scroll_dir,
                        "label": lbl,
                        "sub_role": sub_role,
                        "col_id": r_ctrl.get("col_id", ""),
                        "scoped_locator": r_ctrl.get("scoped_locator", {}),
                        "options_revealed": opts,
                        "row_count_before": r_before,
                        "row_count_after": r_after,
                    }
                )
            if scroll_res.get("maxScrollLeft", 0) < 20:
                break

        await self.guardian.scroll_grid_horizontally(card_uid, "LEFT_ORIGIN", 0)
        return {
            "goal_id": goal.goal_id,
            "goal_type": goal.goal_type,
            "interactions": interactions,
        }

    async def _run_open_ended_reactive_probe(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        receipt = await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            auto_restore=True,
            wait_after_ms=500,
        )
        committed_actions: List[str] = []
        if goal.label.lower() in ("reset", "apply"):
            committed_actions = (
                await self.guardian.ensure_driver_card_selection_committed(card_uid)
            )

        summary = receipt.dom_delta.get("summary_by_kind", {})
        loc_str = goal.scoped_locator.get("playwright_hint", "")
        restore_note = receipt.restored_via
        if committed_actions:
            restore_note = (
                f"{restore_note}+{'+'.join(committed_actions)}"
                if restore_note
                else "+".join(committed_actions)
            )

        print(
            f"   ✨ [NOVEL_FEATURE_EXPLORATION] '{goal.label}' [Tooltip='{receipt.hovered_tooltip}'] | Locator=`{loc_str}`\n"
            f"      ↳ Tier: {receipt.blast_radius_tier} | "
            f"Revealed: opts={summary.get('options', [])[:8]}, "
            f"checkboxes={summary.get('checkboxes', 0)}, "
            f"inputs={len(summary.get('inputs', []))}, "
            f"icons_buttons={summary.get('buttons_and_icons', [])[:5]}"
            + (f" | RestoredVia={restore_note}" if restore_note else "")
        )
        return {
            "goal_id": goal.goal_id,
            "goal_type": goal.goal_type,
            "label": goal.label,
            "tooltip": receipt.hovered_tooltip,
            "scoped_locator": goal.scoped_locator,
            "reachability_chain": goal.reachability_chain,
            "tier": receipt.blast_radius_tier,
            "summary_by_kind": summary,
            "restored_via": restore_note,
        }

    async def _run_top_bar_goal(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        is_export = "export" in goal.label.lower() or "download" in goal.label.lower()
        wait_ms = 1100 if is_export else 480

        receipt = await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            auto_restore=True,
            wait_after_ms=wait_ms,
        )
        cleanups = await self.guardian.enforce_clean_card_state(
            card_uid, keep_unfolded=True
        )
        restored_via = receipt.restored_via or ("+".join(cleanups) if cleanups else "")

        summary = receipt.dom_delta.get("summary_by_kind", {})
        tip = tooltips.get(goal.target_uid) or receipt.hovered_tooltip
        loc_str = goal.scoped_locator.get("playwright_hint", "")
        print(
            f"   🔹 [TOP_BAR] '{goal.label}' [Tooltip='{tip}'] | Locator=`{loc_str}`\n"
            f"      ↳ Tier: {receipt.blast_radius_tier} | "
            f"Revealed: opts={summary.get('options', [])[:8]}, "
            f"checkboxes={summary.get('checkboxes', 0)}, "
            f"inputs={len(summary.get('inputs', []))}, "
            f"icons_buttons={summary.get('buttons_and_icons', [])[:5]}"
            + (
                f" | Download={receipt.downloaded_filename}"
                if receipt.downloaded_filename
                else ""
            )
            + (f" | RestoredVia={restored_via}" if restored_via else "")
        )
        return {
            "goal_id": goal.goal_id,
            "goal_type": goal.goal_type,
            "label": goal.label,
            "tooltip": tip,
            "scoped_locator": goal.scoped_locator,
            "reachability_chain": goal.reachability_chain,
            "tier": receipt.blast_radius_tier,
            "summary_by_kind": summary,
            "downloaded_filename": receipt.downloaded_filename,
            "restored_via": restored_via,
        }

    async def _run_column_audit_goal(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        scene = await self.guardian.get_card_scene_graph(card_uid)
        headers = scene.get("regions", {}).get("COLUMN_HEADERS", [])
        baseline_rows = scene.get("sample_data_table", {}).get("visible_row_count", 0)

        sort_ctrl = next(
            (
                h
                for h in headers
                if h.get("sub_role") == "HEADER_SORT_LABEL"
                and h.get("column_name") == goal.column_name
            ),
            None,
        )
        funnel_ctrl = next(
            (
                h
                for h in headers
                if h.get("sub_role") == "COLUMN_FILTER_TRIGGER"
                and h.get("column_name") == goal.column_name
            ),
            None,
        )

        trace: Dict[str, Any] = {
            "goal_id": goal.goal_id,
            "column": goal.column_name,
            "datatype": goal.datatype,
            "scoped_locator": goal.scoped_locator,
            "reachability_chain": goal.reachability_chain,
            "sort_verified": False,
            "sort_changes": [],
            "filter_modal_opened": False,
            "cond1_operators": [],
            "typed_val1": "",
            "cond2_radios": [],
            "cond2_operators": [],
            "typed_val2": "",
            "rows_before_apply": baseline_rows,
            "rows_after_apply": baseline_rows,
            "rows_after_reset": baseline_rows,
        }

        if sort_ctrl and goal.deep_filter_lifecycle:
            s_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=sort_ctrl["uid"],
                semantic_key=sort_ctrl.get("semantic_key", ""),
                auto_restore=False,
            )
            s_changes = s_rec.dom_delta.get("card_delta", {}).get("sort_changes", [])
            trace["sort_changes"] = s_changes
            trace["sort_verified"] = len(s_changes) > 0

        if not funnel_ctrl:
            print(
                f"   🔹 [COLUMN_AUDIT] '{goal.column_name}' ({goal.datatype}) -> Sort={trace['sort_verified']} | No Filter Funnel"
            )
            return trace

        await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=funnel_ctrl["uid"],
            semantic_key=funnel_ctrl.get("semantic_key", ""),
            parent_hover_uid=funnel_ctrl.get("parent_header_uid", ""),
            auto_restore=False,
        )

        modal_info = await self.guardian.inspect_filter_modal()
        if not modal_info.get("is_open"):
            print(
                f"   ⚠️ [COLUMN_AUDIT] '{goal.column_name}' ({goal.datatype}) -> Filter modal did not open."
            )
            return trace

        trace["filter_modal_opened"] = True

        combos = modal_info.get("combos", [])
        if combos:
            c1 = combos[0]
            await self.guardian.page.mouse.click(c1["bbox"]["cx"], c1["bbox"]["cy"])
            await asyncio.sleep(0.35)
            modal_after_c1 = await self.guardian.inspect_filter_modal()
            opts1 = [o["label"] for o in modal_after_c1.get("list_options", [])]
            trace["cond1_operators"] = opts1
            if modal_after_c1.get("list_options"):
                first_opt = modal_after_c1["list_options"][0]
                await self.guardian.page.mouse.click(
                    first_opt["bbox"]["cx"], first_opt["bbox"]["cy"]
                )
                await asyncio.sleep(0.25)

        if not goal.deep_filter_lifecycle:
            await self.guardian.enforce_clean_card_state(card_uid, keep_unfolded=True)
            print(
                f"   🔹 [COLUMN_AUDIT] '{goal.column_name}' ({goal.datatype}) | "
                f"Locator=`{goal.scoped_locator.get('playwright_hint', '')}` -> "
                f"ModalOpened=True | Cond1_Ops={trace['cond1_operators'][:7]}"
            )
            return trace

        modal_mid = await self.guardian.inspect_filter_modal()
        inputs = modal_mid.get("inputs", [])
        if inputs:
            in1 = inputs[0]
            trace["typed_val1"] = goal.test_value_1
            await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="TYPE",
                target_uid=in1["uid"],
                input_text=goal.test_value_1,
                auto_restore=False,
            )

            modal_cond2 = await self.guardian.inspect_filter_modal()
            radios = [r["label"] for r in modal_cond2.get("radios", [])]
            trace["cond2_radios"] = radios

            or_radio = next(
                (r for r in modal_cond2.get("radios", []) if r["label"] == "OR"),
                None,
            )
            if or_radio:
                await self.guardian.page.mouse.click(
                    or_radio["bbox"]["cx"], or_radio["bbox"]["cy"]
                )
                await asyncio.sleep(0.25)

            combos_c2 = modal_cond2.get("combos", [])
            if len(combos_c2) >= 2:
                c2 = combos_c2[1]
                await self.guardian.page.mouse.click(c2["bbox"]["cx"], c2["bbox"]["cy"])
                await asyncio.sleep(0.35)
                modal_c2_opts = await self.guardian.inspect_filter_modal()
                trace["cond2_operators"] = [
                    o["label"] for o in modal_c2_opts.get("list_options", [])
                ]
                if modal_c2_opts.get("list_options"):
                    opt2 = modal_c2_opts["list_options"][0]
                    await self.guardian.page.mouse.click(
                        opt2["bbox"]["cx"], opt2["bbox"]["cy"]
                    )
                    await asyncio.sleep(0.25)

            modal_for_in2 = await self.guardian.inspect_filter_modal()
            inputs_c2 = modal_for_in2.get("inputs", [])
            if len(inputs_c2) >= 2:
                in2 = inputs_c2[1]
                trace["typed_val2"] = goal.test_value_2
                await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="TYPE",
                    target_uid=in2["uid"],
                    input_text=goal.test_value_2,
                    auto_restore=False,
                )

            modal_pre_apply = await self.guardian.inspect_filter_modal()
            apply_btn = next(
                (
                    b
                    for b in modal_pre_apply.get("buttons", [])
                    if "apply" in b["label"].lower()
                ),
                None,
            )
            if apply_btn:
                await self.guardian.page.mouse.click(
                    apply_btn["bbox"]["cx"], apply_btn["bbox"]["cy"]
                )
                await asyncio.sleep(0.65)
                scene_after_apply = await self.guardian.get_card_scene_graph(card_uid)
                trace["rows_after_apply"] = scene_after_apply.get(
                    "sample_data_table", {}
                ).get("visible_row_count", 0)

                await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=funnel_ctrl["uid"],
                    semantic_key=funnel_ctrl.get("semantic_key", ""),
                    parent_hover_uid=funnel_ctrl.get("parent_header_uid", ""),
                    auto_restore=False,
                )
                modal_reopen = await self.guardian.inspect_filter_modal()
                btns = modal_reopen.get("buttons", [])
                reset_btn = next(
                    (b for b in btns if "reset" in b["label"].lower()),
                    None,
                ) or next(
                    (b for b in btns if "clear" in b["label"].lower()),
                    None,
                )
                if reset_btn:
                    await self.guardian.page.mouse.click(
                        reset_btn["bbox"]["cx"], reset_btn["bbox"]["cy"]
                    )
                    await asyncio.sleep(0.55)

                modal_still_open = await self.guardian.inspect_filter_modal()
                if modal_still_open.get("is_open"):
                    apply_after = next(
                        (
                            b
                            for b in modal_still_open.get("buttons", [])
                            if "apply" in b["label"].lower()
                        ),
                        None,
                    )
                    if apply_after:
                        await self.guardian.page.mouse.click(
                            apply_after["bbox"]["cx"], apply_after["bbox"]["cy"]
                        )
                        await asyncio.sleep(0.65)

                scene_after_reset = await self.guardian.get_card_scene_graph(card_uid)
                rows_now = scene_after_reset.get("sample_data_table", {}).get(
                    "visible_row_count", 0
                )

                if rows_now == 0 and baseline_rows > 0:
                    await self.guardian.execute_atomic_step(
                        card_uid=card_uid,
                        action_type="CLICK",
                        target_uid=funnel_ctrl["uid"],
                        semantic_key=funnel_ctrl.get("semantic_key", ""),
                        parent_hover_uid=funnel_ctrl.get("parent_header_uid", ""),
                        auto_restore=False,
                    )
                    m_retry = await self.guardian.inspect_filter_modal()
                    r_only = next(
                        (
                            b
                            for b in m_retry.get("buttons", [])
                            if "reset" in b["label"].lower()
                        ),
                        None,
                    )
                    if r_only:
                        await self.guardian.page.mouse.click(
                            r_only["bbox"]["cx"], r_only["bbox"]["cy"]
                        )
                        await asyncio.sleep(0.65)
                    scene_after_reset = await self.guardian.get_card_scene_graph(
                        card_uid
                    )
                    rows_now = scene_after_reset.get("sample_data_table", {}).get(
                        "visible_row_count", 0
                    )

                trace["rows_after_reset"] = rows_now

        await self.guardian.enforce_clean_card_state(card_uid, keep_unfolded=True)
        print(
            f"   🤖 [Agent 3B — Deep Filter Lifecycle] Column='{goal.column_name}' ({goal.datatype}) | "
            f"Locator=`{goal.scoped_locator.get('playwright_hint', '')}`\n"
            f"      ↳ SortChanges={trace['sort_changes']} | Cond1_Ops={trace['cond1_operators'][:7]} | Typed Val1='{trace['typed_val1']}'\n"
            f"      ↳ Cond2_Radios={trace['cond2_radios']} | Cond2_Ops={trace['cond2_operators'][:7]} | Typed Val2='{trace['typed_val2']}'\n"
            f"      ↳ Rows: Baseline={trace['rows_before_apply']} -> AfterApply={trace['rows_after_apply']} -> AfterReset={trace['rows_after_reset']}"
        )
        return trace

    async def _run_pagination_lifecycle_goal(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        scene = await self.guardian.get_card_scene_graph(card_uid)
        bottom_controls = scene.get("regions", {}).get("BOTTOM_BAR", [])
        initial_text = scene.get("bottom_bar_text", "")
        visible_rows = scene.get("sample_data_table", {}).get("visible_row_count", 0)

        result: Dict[str, Any] = {
            "goal_id": goal.goal_id,
            "scoped_locator": goal.scoped_locator,
            "reachability_chain": goal.reachability_chain,
            "initial_footer": initial_text,
            "page_size_options": [],
            "lowered_page_size_to": "",
            "navigation_buttons_discovered": [
                c.get("label") or c.get("glyph") for c in bottom_controls
            ],
            "after_next_page_footer": "",
            "after_prev_page_footer": "",
        }

        dropdown = next(
            (
                c
                for c in bottom_controls
                if c.get("kind") == "DROPDOWN_TRIGGER"
                or "size" in (c.get("label") or "").lower()
                or "row" in (c.get("label") or "").lower()
                or "view" in (c.get("label") or "").lower()
            ),
            None,
        )
        initial_size_label = dropdown.get("label", "") if dropdown else ""

        if dropdown:
            dd_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=dropdown["uid"],
                semantic_key=dropdown.get("semantic_key", ""),
                auto_restore=False,
            )
            active_opts = dd_rec.dom_delta.get("active_overlay_controls", [])
            opts = [o.get("label") for o in active_opts if o.get("label")]
            if not opts:
                opts = dd_rec.dom_delta.get("summary_by_kind", {}).get("options", [])
            result["page_size_options"] = opts

            is_single_page = bool(re.search(r"\bof\s+1\b", initial_text, re.IGNORECASE))
            smaller_opt = next(
                (
                    o
                    for o in active_opts
                    if is_single_page
                    and visible_rows > 10
                    and ("10" in (o.get("label") or ""))
                    and o.get("label") != initial_size_label
                ),
                None,
            )
            if smaller_opt and smaller_opt.get("bbox"):
                await self.guardian.page.mouse.click(
                    smaller_opt["bbox"]["cx"], smaller_opt["bbox"]["cy"]
                )
                await asyncio.sleep(0.85)
                result["lowered_page_size_to"] = smaller_opt.get("label", "")
            else:
                await self.guardian.enforce_clean_card_state(
                    card_uid, keep_unfolded=True
                )

        scene_nav = await self.guardian.get_card_scene_graph(card_uid)
        b_ctrls = scene_nav.get("regions", {}).get("BOTTOM_BAR", [])

        next_btn = next(
            (
                c
                for c in b_ctrls
                if not c.get("disabled")
                and c.get("kind") != "DROPDOWN_TRIGGER"
                and (
                    c.get("paging_ref") == "btNext"
                    or "next" in (c.get("aria_label") or "").lower()
                    or "next" in (c.get("label") or "").lower()
                    or c.get("label") in ("2", ">", "›")
                    or "right" in (c.get("glyph") or "").lower()
                )
            ),
            None,
        )
        if next_btn:
            nav_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=next_btn["uid"],
                auto_restore=False,
                wait_after_ms=800,
            )
            result["after_next_page_footer"] = (
                nav_rec.dom_delta.get("card_delta", {}).get("bottom_bar_text_after", "")
            )

            scene_after = await self.guardian.get_card_scene_graph(card_uid)
            prev_btn = next(
                (
                    c
                    for c in scene_after.get("regions", {}).get("BOTTOM_BAR", [])
                    if not c.get("disabled")
                    and c.get("kind") != "DROPDOWN_TRIGGER"
                    and (
                        c.get("paging_ref") in ("btPrevious", "btFirst")
                        or "prev" in (c.get("aria_label") or "").lower()
                        or "first" in (c.get("aria_label") or "").lower()
                        or c.get("label") in ("1", "<", "‹", "Prev", "Previous")
                        or "left" in (c.get("glyph") or "").lower()
                    )
                ),
                None,
            )
            if prev_btn:
                prev_rec = await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=prev_btn["uid"],
                    auto_restore=False,
                    wait_after_ms=800,
                )
                result["after_prev_page_footer"] = (
                    prev_rec.dom_delta.get("card_delta", {}).get(
                        "bottom_bar_text_after", ""
                    )
                )

        print(
            f"   🤖 [Agent 3B — Pagination Lifecycle] Locator=`{goal.scoped_locator.get('playwright_hint', '')}`\n"
            f"      ↳ InitialFooter='{initial_text}' | PageSizeOpts={result['page_size_options']} | Buttons={result['navigation_buttons_discovered']}\n"
            f"      ↳ AfterNextPage='{result['after_next_page_footer']}' | RestoredPage1='{result['after_prev_page_footer']}'"
        )
        return result
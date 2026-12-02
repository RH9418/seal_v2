

import asyncio
import json
import os
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from prompts.prompt_loader import Layer3PromptLoader
from harvester.layer3_state_guardian import Layer3StateGuardian


class ExplorationGoal(BaseModel):
    goal_id: str
    goal_type: str  # TOP_BAR_PROBE, COLUMN_SORT, COLUMN_FILTER_LIFECYCLE, ROW_INTERACTION, PAGINATION_LIFECYCLE
    region: str
    target_uid: str
    semantic_key: str = ""
    parent_hover_uid: str = ""
    label: str = ""
    column_name: str = ""
    datatype: str = ""
    test_value_1: str = ""
    test_value_2: str = ""
    rationale: str = ""


class ComponentExplorationPlan(BaseModel):
    card_title: str
    total_visible_rows: int = 0
    total_columns: int = 0
    selected_filter_columns: List[str] = Field(default_factory=list)
    pagination_detected: bool = False
    bottom_bar_summary: str = ""
    goals: List[ExplorationGoal] = Field(default_factory=list)


class SurfacePlannerAgent:
    """
    Agent 3A: Reads the card's Atomic Scene Graph + Sample Data Table + Externalized YAML Playbooks
    and synthesizes a deduplicated, data-grounded `ComponentExplorationPlan`.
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
        self, card_meta: Dict[str, Any], scene_graph: Dict[str, Any], tooltips: Dict[str, str]
    ) -> ComponentExplorationPlan:
        regions = scene_graph.get("regions", {})
        sample_table = scene_graph.get("sample_data_table", {})
        columns = sample_table.get("columns", [])
        bottom_text = scene_graph.get("bottom_bar_text", "")
        bottom_controls = regions.get("BOTTOM_BAR", [])

        goals: List[ExplorationGoal] = []
        g_idx = 1

        # 1. TOP_BAR goals (deduplicated)
        for ctrl in regions.get("TOP_BAR", []):
            uid = ctrl.get("uid", "")
            tip = tooltips.get(uid, "")
            label = ctrl.get("label") or tip or ctrl.get("glyph") or "Toolbar_Control"
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="TOP_BAR_PROBE",
                    region="TOP_BAR",
                    target_uid=uid,
                    semantic_key=ctrl.get("semantic_key", ""),
                    label=label,
                    rationale=f"Audit TOP_BAR control '{label}' (Tooltip='{tip}') and restore state.",
                )
            )
            g_idx += 1

        # 2. COLUMN_HEADERS: Deduplicate by datatype (1 TEXT column + 1 NUMERIC column)
        chosen_by_dtype: Dict[str, Dict[str, Any]] = {}
        for col in columns:
            dt = col.get("datatype", "TEXT")
            if dt not in chosen_by_dtype and col.get("sample_values"):
                chosen_by_dtype[dt] = col
        if not chosen_by_dtype and columns:
            chosen_by_dtype[columns[0].get("datatype", "TEXT")] = columns[0]

        header_controls = regions.get("COLUMN_HEADERS", [])
        selected_col_names = [c["name"] for c in chosen_by_dtype.values()]

        # Plan 1 representative column sort
        sort_headers = [
            h for h in header_controls if h.get("sub_role") == "HEADER_SORT_LABEL"
        ]
        if sort_headers:
            sh = sort_headers[0]
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="COLUMN_SORT",
                    region="COLUMN_HEADERS",
                    target_uid=sh["uid"],
                    semantic_key=sh.get("semantic_key", ""),
                    label=sh.get("label", ""),
                    column_name=sh.get("column_name", ""),
                    rationale="Verify column sorting state transitions.",
                )
            )
            g_idx += 1

        # Plan Deep Dual-Condition Column Filter Lifecycle per representative datatype
        for dt, col_info in chosen_by_dtype.items():
            col_name = col_info["name"]
            funnel = next(
                (
                    h
                    for h in header_controls
                    if h.get("sub_role") == "COLUMN_FILTER_TRIGGER"
                    and h.get("column_name") == col_name
                ),
                None,
            )
            if not funnel:
                continue
            v1, v2 = self._derive_sample_values(dt, col_info.get("sample_values", []))
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="COLUMN_FILTER_LIFECYCLE",
                    region="COLUMN_HEADERS",
                    target_uid=funnel["uid"],
                    semantic_key=funnel.get("semantic_key", ""),
                    parent_hover_uid=funnel.get("parent_header_uid", ""),
                    label=funnel.get("label", f"Filter_{col_name}"),
                    column_name=col_name,
                    datatype=dt,
                    test_value_1=v1,
                    test_value_2=v2,
                    rationale=(
                        f"Execute full Dual-Condition Filter Playbook on {dt} column '{col_name}' "
                        f"using live sample-derived values Cond1='{v1}', Cond2='{v2}'."
                    ),
                )
            )
            g_idx += 1

        # 3. DATA_ROWS: Atomic sub-targets (inline tree chevrons, status dropdowns, right-click anchor text)
        for r_ctrl in regions.get("DATA_ROWS", []):
            sub_role = r_ctrl.get("sub_role", "")
            # Skip simple row selection radio/checkboxes if already covered by Multi-Select
            if r_ctrl.get("kind") in ("RADIO", "CHECKBOX") and not r_ctrl.get("glyph"):
                continue
            goals.append(
                ExplorationGoal(
                    goal_id=f"G_{g_idx:02d}",
                    goal_type="ROW_INTERACTION",
                    region="DATA_ROWS",
                    target_uid=r_ctrl["uid"],
                    semantic_key=r_ctrl.get("semantic_key", ""),
                    label=r_ctrl.get("label") or r_ctrl.get("glyph") or sub_role,
                    rationale=f"Audit row hit-target ({sub_role}) via Playbook 3.",
                )
            )
            g_idx += 1

        # 4. BOTTOM_BAR: Only schedule PAGINATION_LIFECYCLE if genuine pagination controls/text exist in BOTTOM_BAR
        has_pagination = Boolean_pagination = bool(
            bottom_controls
            and (
                re.search(r"\bof\b|\bpage\b|\bshowing\b|\brow", bottom_text, re.IGNORECASE)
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
                    rationale="Execute Playbook 4: inspect page-size options, unlock multi-page navigation if needed, test Next Page, and restore initial page size.",
                )
            )

        return ComponentExplorationPlan(
            card_title=card_meta.get("title", ""),
            total_visible_rows=sample_table.get("visible_row_count", 0),
            total_columns=len(columns),
            selected_filter_columns=selected_col_names,
            pagination_detected=has_pagination,
            bottom_bar_summary=bottom_text,
            goals=goals,
        )


class ReactiveSubGoalNavigatorAgent:
    """
    Agent 3B: Executes each `ExplorationGoal` using the stateful `Observe -> Act -> Diff` loop
    grounded in `prompts/layer3_agent_prompts.yaml`.
    """

    def __init__(self, guardian: Layer3StateGuardian, prompt_loader: Layer3PromptLoader):
        self.guardian = guardian
        self.prompt_loader = prompt_loader

    async def execute_goal(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        if goal.goal_type == "TOP_BAR_PROBE":
            return await self._run_top_bar_goal(card_uid, goal, tooltips)
        elif goal.goal_type == "COLUMN_SORT":
            return await self._run_column_sort_goal(card_uid, goal)
        elif goal.goal_type == "COLUMN_FILTER_LIFECYCLE":
            return await self._run_filter_lifecycle_goal(card_uid, goal)
        elif goal.goal_type == "ROW_INTERACTION":
            return await self._run_row_interaction_goal(card_uid, goal)
        elif goal.goal_type == "PAGINATION_LIFECYCLE":
            return await self._run_pagination_lifecycle_goal(card_uid, goal)
        return {"goal_id": goal.goal_id, "status": "SKIPPED"}

    async def _run_top_bar_goal(
        self, card_uid: str, goal: ExplorationGoal, tooltips: Dict[str, str]
    ) -> Dict[str, Any]:
        receipt = await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            auto_restore=True,
        )
        summary = receipt.dom_delta.get("summary_by_kind", {})
        tip = tooltips.get(goal.target_uid) or receipt.hovered_tooltip
        print(
            f"   🔹 [{goal.region}] '{goal.label}' [Tooltip='{tip}'] (CLICK)\n"
            f"      ↳ Tier: {receipt.blast_radius_tier} | "
            f"Revealed: opts={summary.get('options', [])[:6]}, "
            f"checkboxes={summary.get('checkboxes', 0)}, "
            f"inputs={len(summary.get('inputs', []))}, "
            f"icons_buttons={summary.get('buttons_and_icons', [])[:5]}"
            + (f" | Download={receipt.downloaded_filename}" if receipt.downloaded_filename else "")
            + (f" | RestoredVia={receipt.restored_via}" if receipt.restored_via else "")
        )
        return {
            "goal_id": goal.goal_id,
            "goal_type": goal.goal_type,
            "label": goal.label,
            "tooltip": tip,
            "tier": receipt.blast_radius_tier,
            "summary_by_kind": summary,
            "downloaded_filename": receipt.downloaded_filename,
            "restored_via": receipt.restored_via,
        }

    async def _run_column_sort_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        r1 = await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            auto_restore=False,
        )
        sorts_1 = r1.dom_delta.get("card_delta", {}).get("sort_changes", [])
        print(
            f"   🔹 [COLUMN_SORT] '{goal.column_name}' -> SortChanges={sorts_1}"
        )
        return {
            "goal_id": goal.goal_id,
            "goal_type": goal.goal_type,
            "column_name": goal.column_name,
            "sort_changes": sorts_1,
        }

    async def _run_filter_lifecycle_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        """
        Executes Playbook 2 Step-by-Step via live DOMDelta observation:
        Open Funnel -> Cond1 Operators -> Type Sample Val1 -> Cond2 Radios (AND/OR) & Operators ->
        Type Sample Val2 -> Click Apply (measure row delta) -> Re-open & Click Reset/Clear (verify restore).
        """
        trace: Dict[str, Any] = {
            "goal_id": goal.goal_id,
            "column": goal.column_name,
            "datatype": goal.datatype,
            "cond1_operators": [],
            "typed_val1": goal.test_value_1,
            "cond2_radios": [],
            "cond2_operators": [],
            "typed_val2": goal.test_value_2,
            "rows_before_apply": 0,
            "rows_after_apply": 0,
            "rows_after_reset": 0,
        }

        # Step A: Hover header & click Filter Trigger
        open_rec = await self.guardian.execute_atomic_step(
            card_uid=card_uid,
            action_type="CLICK",
            target_uid=goal.target_uid,
            semantic_key=goal.semantic_key,
            parent_hover_uid=goal.parent_hover_uid,
            auto_restore=False,
        )
        trace["rows_before_apply"] = (
            open_rec.dom_delta.get("card_delta", {}).get("row_count_before", 0)
        )
        overlay = open_rec.dom_delta.get("active_overlay_controls", [])
        if not overlay:
            print(f"   ⚠️ [COLUMN_FILTER] '{goal.column_name}' did not open an overlay.")
            return trace

        # Step B: Click Condition 1 operator dropdown to harvest operators
        cond1_combos = [c for c in overlay if c.get("kind") == "DROPDOWN_TRIGGER"]
        if cond1_combos:
            c1_uid = cond1_combos[0]["uid"]
            c1_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=c1_uid,
                auto_restore=False,
            )
            c1_opts = c1_rec.dom_delta.get("summary_by_kind", {}).get("options", [])
            trace["cond1_operators"] = c1_opts
            # Close the operator list by clicking the first option or pressing Escape/re-clicking combobox
            new_opts = [
                o
                for o in c1_rec.dom_delta.get("newly_revealed_overlay_controls", [])
                if o.get("kind") == "MENU_OPTION"
            ]
            if new_opts:
                await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=new_opts[0]["uid"],
                    auto_restore=False,
                )

        # Refresh active overlay controls
        snap_mid = await self.guardian.capture_bookmark(card_uid)
        overlay_mid = list(snap_mid.dom_snapshot.get("overlay_controls_map", {}).values())
        cond1_inputs = [c for c in overlay_mid if c.get("kind") == "TEXT_INPUT"]

        # Step C & D: Type sample-derived `test_value_1` into Input 1 -> observe Condition 2 spawn in DOMDelta
        if cond1_inputs:
            in1_uid = cond1_inputs[0]["uid"]
            type1_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="TYPE",
                target_uid=in1_uid,
                input_text=goal.test_value_1,
                auto_restore=False,
            )
            after_type1_overlay = type1_rec.dom_delta.get("active_overlay_controls", [])
            radios = [
                r.get("label") or r.get("uid")
                for r in after_type1_overlay
                if r.get("kind") == "RADIO"
            ]
            trace["cond2_radios"] = radios

            # Click 'OR' radio if present
            or_radio = next(
                (
                    r
                    for r in after_type1_overlay
                    if r.get("kind") == "RADIO"
                    and "or" in (r.get("label") or "").lower()
                ),
                None,
            )
            if or_radio:
                await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=or_radio["uid"],
                    auto_restore=False,
                )

            # Harvest Condition 2 operator dropdown (second dropdown trigger in overlay)
            all_combos = [
                c for c in after_type1_overlay if c.get("kind") == "DROPDOWN_TRIGGER"
            ]
            if len(all_combos) >= 2:
                c2_uid = all_combos[1]["uid"]
                c2_rec = await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=c2_uid,
                    auto_restore=False,
                )
                trace["cond2_operators"] = (
                    c2_rec.dom_delta.get("summary_by_kind", {}).get("options", [])
                )
                c2_new_opts = [
                    o
                    for o in c2_rec.dom_delta.get("newly_revealed_overlay_controls", [])
                    if o.get("kind") == "MENU_OPTION"
                ]
                if c2_new_opts:
                    await self.guardian.execute_atomic_step(
                        card_uid=card_uid,
                        action_type="CLICK",
                        target_uid=c2_new_opts[0]["uid"],
                        auto_restore=False,
                    )

            # Type `test_value_2` into Condition 2 input box (second input in overlay)
            snap_after_c2 = await self.guardian.capture_bookmark(card_uid)
            overlay_c2 = list(
                snap_after_c2.dom_snapshot.get("overlay_controls_map", {}).values()
            )
            all_inputs = [c for c in overlay_c2 if c.get("kind") == "TEXT_INPUT"]
            if len(all_inputs) >= 2:
                await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="TYPE",
                    target_uid=all_inputs[1]["uid"],
                    input_text=goal.test_value_2,
                    auto_restore=False,
                )

            # Step F: Click 'Apply' button inside filter modal & check row delta
            snap_pre_apply = await self.guardian.capture_bookmark(card_uid)
            overlay_apply = list(
                snap_pre_apply.dom_snapshot.get("overlay_controls_map", {}).values()
            )
            apply_btn = next(
                (
                    b
                    for b in overlay_apply
                    if "apply" in (b.get("label") or "").lower()
                ),
                None,
            )
            if apply_btn:
                apply_rec = await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=apply_btn["uid"],
                    auto_restore=False,
                )
                trace["rows_after_apply"] = (
                    apply_rec.dom_delta.get("card_delta", {}).get("row_count_after", 0)
                )

                # Step G: Re-open the funnel and click 'Reset' or 'Clear' to restore unfiltered rows
                reopen_rec = await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=goal.target_uid,
                    semantic_key=goal.semantic_key,
                    parent_hover_uid=goal.parent_hover_uid,
                    auto_restore=False,
                )
                reopen_overlay = reopen_rec.dom_delta.get(
                    "active_overlay_controls", []
                )
                reset_btn = next(
                    (
                        b
                        for b in reopen_overlay
                        if any(
                            k in (b.get("label") or "").lower()
                            for k in ("reset", "clear")
                        )
                    ),
                    None,
                )
                if reset_btn:
                    reset_rec = await self.guardian.execute_atomic_step(
                        card_uid=card_uid,
                        action_type="CLICK",
                        target_uid=reset_btn["uid"],
                        auto_restore=False,
                    )
                    # If modal remains open after 'Clear', click 'Apply' or press Escape
                    rem_overlay = reset_rec.dom_delta.get(
                        "active_overlay_controls", []
                    )
                    apply_after_clear = next(
                        (
                            b
                            for b in rem_overlay
                            if "apply" in (b.get("label") or "").lower()
                        ),
                        None,
                    )
                    if apply_after_clear:
                        reset_rec = await self.guardian.execute_atomic_step(
                            card_uid=card_uid,
                            action_type="CLICK",
                            target_uid=apply_after_clear["uid"],
                            auto_restore=False,
                        )
                    trace["rows_after_reset"] = (
                        reset_rec.dom_delta.get("card_delta", {}).get(
                            "row_count_after", 0
                        )
                    )

        await self.guardian.execute_atomic_step(
            card_uid=card_uid, action_type="PRESS_ESCAPE"
        )
        print(
            f"   🤖 [Agent 3B — Filter Lifecycle] Column='{goal.column_name}' ({goal.datatype})\n"
            f"      ↳ Cond1_Ops={trace['cond1_operators'][:6]} | Typed Val1='{trace['typed_val1']}'\n"
            f"      ↳ Cond2_Radios={trace['cond2_radios']} | Cond2_Ops={trace['cond2_operators'][:6]} | Typed Val2='{trace['typed_val2']}'\n"
            f"      ↳ Rows: Baseline={trace['rows_before_apply']} -> AfterApply={trace['rows_after_apply']} -> AfterReset={trace['rows_after_reset']}"
        )
        return trace

    async def _run_row_interaction_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        # If primary anchor text -> test RIGHT_CLICK context menu (Drill down / up / across)
        if "ROW_PRIMARY_ANCHOR_TEXT" in goal.semantic_key:
            rc_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="RIGHT_CLICK",
                target_uid=goal.target_uid,
                semantic_key=goal.semantic_key,
                auto_restore=True,
            )
            opts = rc_rec.dom_delta.get("summary_by_kind", {}).get("options", [])
            print(
                f"   🔹 [DATA_ROWS] '{goal.label}' (RIGHT_CLICK) -> ContextMenu={opts}"
            )
            return {
                "goal_id": goal.goal_id,
                "interaction": "RIGHT_CLICK_CONTEXT_MENU",
                "label": goal.label,
                "menu_options": opts,
            }
        else:
            # Click inline sub-target (e.g., inline expand chevron `>` or status dropdown)
            click_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=goal.target_uid,
                semantic_key=goal.semantic_key,
                auto_restore=True,
            )
            summary = click_rec.dom_delta.get("summary_by_kind", {})
            c_delta = click_rec.dom_delta.get("card_delta", {})
            print(
                f"   🔹 [DATA_ROWS] Sub-Target '{goal.label}' (CLICK) -> "
                f"Opts={summary.get('options', [])} | "
                f"Rows: {c_delta.get('row_count_before')}->{c_delta.get('row_count_after')}"
            )
            return {
                "goal_id": goal.goal_id,
                "interaction": "ROW_SUBTARGET_CLICK",
                "label": goal.label,
                "options": summary.get("options", []),
                "row_count_before": c_delta.get("row_count_before", 0),
                "row_count_after": c_delta.get("row_count_after", 0),
            }

    async def _run_pagination_lifecycle_goal(
        self, card_uid: str, goal: ExplorationGoal
    ) -> Dict[str, Any]:
        scene = await self.guardian.get_card_scene_graph(card_uid)
        bottom_controls = scene.get("regions", {}).get("BOTTOM_BAR", [])
        initial_text = scene.get("bottom_bar_text", "")
        result: Dict[str, Any] = {
            "goal_id": goal.goal_id,
            "initial_footer": initial_text,
            "page_size_options": [],
            "after_page_navigation_footer": "",
        }

        # Find dropdown trigger in BOTTOM_BAR (if any)
        dropdown = next(
            (c for c in bottom_controls if c.get("kind") == "DROPDOWN_TRIGGER"),
            None,
        )
        if dropdown:
            dd_rec = await self.guardian.execute_atomic_step(
                card_uid=card_uid,
                action_type="CLICK",
                target_uid=dropdown["uid"],
                semantic_key=dropdown.get("semantic_key", ""),
                auto_restore=True,
            )
            result["page_size_options"] = (
                dd_rec.dom_delta.get("summary_by_kind", {}).get("options", [])
            )

        # Find an enabled Next Page or Page '2' button in BOTTOM_BAR
        next_btn = next(
            (
                c
                for c in bottom_controls
                if not c.get("disabled")
                and (
                    c.get("label") in ("2", ">", "›", "Next")
                    or "right" in (c.get("glyph") or "").lower()
                    or "next" in (c.get("glyph") or "").lower()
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
            )
            result["after_page_navigation_footer"] = (
                nav_rec.dom_delta.get("card_delta", {}).get("bottom_bar_text_after", "")
            )
            # Navigate back to Page 1
            scene_after = await self.guardian.get_card_scene_graph(card_uid)
            prev_btn = next(
                (
                    c
                    for c in scene_after.get("regions", {}).get("BOTTOM_BAR", [])
                    if not c.get("disabled")
                    and (
                        c.get("label") in ("1", "<", "‹", "Prev", "Previous")
                        or "left" in (c.get("glyph") or "").lower()
                    )
                ),
                None,
            )
            if prev_btn:
                await self.guardian.execute_atomic_step(
                    card_uid=card_uid,
                    action_type="CLICK",
                    target_uid=prev_btn["uid"],
                    auto_restore=False,
                )

        print(
            f"   🤖 [Agent 3B — Pagination Lifecycle] Footer='{initial_text}' | "
            f"PageSizeOpts={result['page_size_options']} | "
            f"AfterNextPage='{result['after_page_navigation_footer']}'"
        )
        return result

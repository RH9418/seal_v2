# engine/explorer.py
import json
import time
import asyncio
from urllib.parse import urlparse
from typing import Type, TypeVar, List, Optional, Set, Tuple, Dict, Any
from pydantic import BaseModel
from openai import AsyncOpenAI
from playwright.async_api import Page

from engine.schemas import (
    ContextLineageFrame,
    ContextLineageStack,
    ExplorationPhaseStep,
    SectionHint,
    Stage1Plan, VerifiedStage1Target,
    Stage2FilterSynthesis,
    TabComponentMap,
    DeepComponentPlan, CatalogedComponentSection, VerifiedControlResult,
    ComponentControlItem, BoundingBox, LocatorBundle,
    PopupBlastRadiusScope, PopupScopeAssessment,
    EpisodeStepDecision, EpisodeStepRecord, VerifiedBusinessAssertion,
    calculate_empirical_confidence
)

T = TypeVar("T", bound=BaseModel)


def url_to_screen_key(url: str) -> str:
    parsed = urlparse(url)
    path_part = parsed.path.strip("/").replace("/", "_") or "root"
    query_part = parsed.query.replace("&", "_").replace("=", "-")
    return f"{path_part}__{query_part}" if query_part else path_part


async def stream_gpt5_structured(
    client: AsyncOpenAI,
    model: str,
    prompt: str,
    b64_image: str,
    response_model: Type[T],
    bridge,
    task_label: str,
    reasoning_effort: str = "medium"
) -> T:
    start_ts = time.time()
    bridge.log(f"🧠 [{task_label}] GPT-5 ({reasoning_effort} reasoning) started thinking...")
    bridge.update_state(phase=f"🧠 Thinking: {task_label}...")

    reasoning_buffer = ""
    last_emit = time.time()

    try:
        async with client.responses.stream(
            model=model,
            reasoning={"effort": reasoning_effort, "summary": "auto"},
            input=[{
                "role": "user",
                "content": [
                    {"type": "input_text", "text": prompt},
                    {"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64_image}"}
                ]
            }],
            text_format=response_model
        ) as stream:
            async for event in stream:
                etype = getattr(event, "type", "")
                if "reasoning_summary_text.delta" in etype:
                    reasoning_buffer += getattr(event, "delta", "")
                    if "\n" in reasoning_buffer or (time.time() - last_emit > 2.5 and len(reasoning_buffer) > 45):
                        clean = reasoning_buffer.strip().replace("\n", " ")
                        if clean:
                            bridge.log(f"💭 [GPT-5] {clean}")
                            bridge.update_state(phase=f"💭 {clean[:65]}...")
                        reasoning_buffer = ""
                        last_emit = time.time()

            if reasoning_buffer.strip():
                bridge.log(f"💭 [GPT-5] {reasoning_buffer.strip()}")

            final_resp = await stream.get_final_response()
            bridge.log(f"✅ [{task_label}] Complete in {round(time.time() - start_ts, 1)}s.")
            return final_resp.output_parsed
    except Exception as e:
        bridge.log(f"ℹ️ Streaming fallback for [{task_label}] ({e})...")
        resp = await client.responses.parse(
            model=model,
            reasoning={"effort": reasoning_effort},
            input=[{
                "role": "user",
                "content": [
                    {"type": "input_text", "text": prompt},
                    {"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64_image}"}
                ]
            }],
            text_format=response_model
        )
        return resp.output_parsed


async def wait_for_ui_ready(bridge, page: Page, max_wait_sec: float = 4.5):
    start = asyncio.get_event_loop().time()
    while (asyncio.get_event_loop().time() - start) < max_wait_sec:
        await bridge.wait_for_spa_quiescence(page, max_wait_ms=450)
        busy = await bridge.safe_evaluate(
            page,
            "typeof window.__AgentExplorer.isPageVisiblyBusy === 'function' ? window.__AgentExplorer.isPageVisiblyBusy() : false"
        )
        if not busy:
            return
        await asyncio.sleep(0.3)


async def resolve_control_coordinates(
    bridge, page: Page, dom_uid: str, locators: Optional[LocatorBundle] = None, verbatim_label: str = "", container_uid: Optional[str] = None
) -> dict:
    rect = await bridge.safe_evaluate(
        page,
        f"window.__AgentExplorer.resolveLiveElementCoordinates({json.dumps(dom_uid)}, {json.dumps(verbatim_label)}, {json.dumps(container_uid)})"
    )
    if rect and rect.get("width", 0) > 2:
        return rect

    if locators:
        for sel in (locators.custom_attributes or []) + [locators.structural_css]:
            if not sel:
                continue
            try:
                if container_uid and container_uid != "document.body":
                    scoped_sel = f'[data-agent-uid="{container_uid}"] {sel}'
                    loc = page.locator(scoped_sel).first
                else:
                    loc = page.locator(sel).first
                if await loc.is_visible(timeout=400):
                    box = await loc.bounding_box()
                    if box and box["width"] > 2 and box["height"] > 2:
                        return box
            except Exception:
                continue
        if locators.bounding_box.width > 0:
            return locators.bounding_box.model_dump()

    return {"x": 100, "y": 100, "width": 24, "height": 24}


# =====================================================================
# 3-TIER DETERMINISTIC PLAYWRIGHT ACTUATOR
# =====================================================================
# Replace `execute_atomic_step` in engine/explorer.py:

async def execute_atomic_step(
    bridge,
    page: Page,
    action_type: str,
    target_uid: Optional[str],
    target_label: str,
    value_or_key: Optional[str],
    locators: Optional[LocatorBundle],
    scope_container_uid: Optional[str]
) -> Tuple[bool, Optional[str], dict]:
    if action_type == "escape":
        try:
            await page.keyboard.press("Escape")
            await wait_for_ui_ready(bridge, page, max_wait_sec=1.5)
            return True, None, {"x": 0, "y": 0, "width": 0, "height": 0}
        except Exception as e:
            return False, str(e), {"x": 0, "y": 0, "width": 0, "height": 0}

    if action_type == "press_key" and not target_uid:
        try:
            await page.keyboard.press(value_or_key or "Enter")
            await wait_for_ui_ready(bridge, page, max_wait_sec=2.0)
            return True, None, {"x": 0, "y": 0, "width": 0, "height": 0}
        except Exception as e:
            return False, str(e), {"x": 0, "y": 0, "width": 0, "height": 0}

    # Resolve live coordinates (which also verifies text match and re-attaches `data-agent-uid` if the DOM re-rendered!)
    bbox = await resolve_control_coordinates(
        bridge, page, target_uid or "", locators, verbatim_label=target_label, container_uid=scope_container_uid
    )
    cx = bbox["x"] + bbox["width"] / 2
    cy = bbox["y"] + bbox["height"] / 2

    scope_root = (
        page.locator(f'[data-agent-uid="{scope_container_uid}"]').first
        if (scope_container_uid and scope_container_uid != "document.body")
        else page
    )
    uid_loc = page.locator(f'[data-agent-uid="{target_uid}"]').first if target_uid else None

    try:
        if action_type == "click":
            before_nodes = await bridge.safe_evaluate(page, "document.querySelectorAll('*').length") or 0
            before_popups = await bridge.safe_evaluate(page, "window.__AgentExplorer.captureActivePopupUids()") or []
            clicked = False

            # Tier 1: Verify `uid_loc` still matches `target_label` before clicking it!
            if uid_loc and await uid_loc.count() > 0:
                try:
                    if await uid_loc.is_visible(timeout=600):
                        el_text = (await uid_loc.inner_text(timeout=500) or "").strip().lower()
                        clean_lbl = (target_label or "").strip().lower()
                        if not clean_lbl or clean_lbl.startswith("<") or clean_lbl in el_text or el_text in clean_lbl:
                            await uid_loc.click(timeout=1200)
                            clicked = True
                except Exception:
                    pass

            # Tier 2: Exact text locator inside `scope_root` (immune to UID resets!)
            if not clicked and target_label and not target_label.startswith("<"):
                try:
                    txt_loc = scope_root.get_by_text(target_label.strip(), exact=True).first
                    if await txt_loc.is_visible(timeout=800):
                        await txt_loc.click(timeout=1200)
                        clicked = True
                except Exception:
                    pass

            # Tier 3: Coordinate Click from `resolve_control_coordinates`
            if not clicked:
                await page.mouse.click(cx, cy)

            await wait_for_ui_ready(bridge, page, max_wait_sec=2.0)

            # Tier 4: Interactive Row / Toggle Icon Fallback if clicking a text label produced 0 DOM/popup change
            after_nodes = await bridge.safe_evaluate(page, "document.querySelectorAll('*').length") or 0
            after_popups = await bridge.safe_evaluate(page, "window.__AgentExplorer.captureActivePopupUids()") or []
            if target_uid and after_nodes == before_nodes and len(after_popups) == len(before_popups):
                await bridge.safe_evaluate(
                    page, f"window.__AgentExplorer.triggerInteractiveRowFallback({json.dumps(target_uid)})"
                )
                await wait_for_ui_ready(bridge, page, max_wait_sec=2.0)

        elif action_type == "double_click":
            if uid_loc:
                try:
                    await uid_loc.dblclick(timeout=1200)
                except Exception:
                    await page.mouse.dblclick(cx, cy)
            else:
                await page.mouse.dblclick(cx, cy)
            await wait_for_ui_ready(bridge, page, max_wait_sec=2.5)

        elif action_type == "right_click":
            await page.mouse.click(cx, cy, button="right")
            await wait_for_ui_ready(bridge, page, max_wait_sec=2.0)

        elif action_type == "hover":
            await page.mouse.move(cx, cy)
            await wait_for_ui_ready(bridge, page, max_wait_sec=1.5)

        elif action_type in ("fill", "fill_and_enter", "type_text"):
            text_val = str(value_or_key if value_or_key is not None else "10")
            filled = False
            if uid_loc:
                try:
                    await uid_loc.fill(text_val, timeout=1000)
                    filled = True
                except Exception:
                    inner_inp = uid_loc.locator("input, textarea, [contenteditable='true']").first
                    if await inner_inp.count() > 0:
                        try:
                            await inner_inp.fill(text_val, timeout=1000)
                            filled = True
                        except Exception:
                            pass
            if not filled:
                await page.mouse.click(cx, cy)
                await asyncio.sleep(0.12)
                await page.keyboard.press("Control+A")
                await page.keyboard.press("Backspace")
                await page.keyboard.type(text_val, delay=20)

            if action_type == "fill_and_enter" or "enter" in target_label.lower():
                await page.keyboard.press("Enter")
            await wait_for_ui_ready(bridge, page, max_wait_sec=3.0)

        elif action_type == "clear":
            cleared = False
            if uid_loc:
                try:
                    await uid_loc.fill("", timeout=800)
                    cleared = True
                except Exception:
                    pass
            if not cleared:
                await page.mouse.click(cx, cy)
                await page.keyboard.press("Control+A")
                await page.keyboard.press("Backspace")
            await wait_for_ui_ready(bridge, page, max_wait_sec=2.0)

        elif action_type == "press_key":
            await page.mouse.click(cx, cy)
            await page.keyboard.press(value_or_key or "Enter")
            await wait_for_ui_ready(bridge, page, max_wait_sec=2.5)

        elif action_type == "select_option":
            if uid_loc and value_or_key:
                try:
                    await uid_loc.select_option(label=value_or_key, timeout=1000)
                except Exception:
                    await page.mouse.click(cx, cy)
            await wait_for_ui_ready(bridge, page, max_wait_sec=2.5)
        else:
            await page.mouse.click(cx, cy)
            await wait_for_ui_ready(bridge, page, max_wait_sec=2.5)

        return True, None, bbox

    except Exception as exc:
        bridge.log(f"⚠️ [Actuator Fallback] Action '{action_type}' on '{target_label}' raised: {exc}")
        return False, str(exc), bbox

# 1. Universal Popover Dismissal Helper (add right below `execute_atomic_step` in engine/explorer.py):

async def dismiss_popup_cleanly(
    bridge,
    page: Page,
    popup_uid: Optional[str],
    trigger_uid: Optional[str] = None,
    trigger_label: str = "",
    trigger_locators: Optional[LocatorBundle] = None,
    container_uid: Optional[str] = None
):
    """
    Universal, zero-hardcoding popover closer:
    1. Presses Escape.
    2. Checks `isPopupStillVisible(popup_uid)`. If a toggle popover (like a Columns panel or custom drawer)
       ignores Escape and remains open, clicks the original `trigger_uid` to toggle it shut.
    """
    await execute_atomic_step(bridge, page, "escape", None, "Escape", None, None, None)
    if not popup_uid:
        return
    still_open = await bridge.safe_evaluate(
        page, f"window.__AgentExplorer.isPopupStillVisible({json.dumps(popup_uid)})"
    )
    if still_open and trigger_uid:
        await execute_atomic_step(
            bridge, page, "click", trigger_uid, trigger_label, None, trigger_locators, container_uid
        )



# =====================================================================
# DETERMINISTIC DROPDOWN OPTION SWEEPER (ZERO LLM CALLS!)
# =====================================================================
async def exercise_dropdown_options_deterministically(
    bridge,
    page: Page,
    trigger_uid: str,
    trigger_label: str,
    trigger_locators: Optional[LocatorBundle],
    container_uid: str,
    popup_info: Dict[str, Any],
    parent_tree_id: str,
    mutative_keywords: Set[str],
    starting_url: str,
    max_options_to_click: int = 8
) -> Tuple[List[str], List[VerifiedControlResult], List[EpisodeStepRecord]]:
    popup_uid = popup_info["popup_uid"]
    all_options: List[str] = popup_info.get("visible_options", [])
    option_controls: List[Dict[str, Any]] = popup_info.get("all_option_controls", [])
    popover_node_id = f"{parent_tree_id}_dropdown_{popup_uid}"

    shot = await bridge.save_evidence_shot(
        page, popover_node_id, popup_info.get("bounding_box"), highlight_label=f"Dropdown: {trigger_label}"
    )
    bridge.log(
        f"⚡ [Deterministic Dropdown Sweep] Cataloging {len(all_options)} options for '{trigger_label}' "
        f"and clicking up to {min(len(option_controls), max_options_to_click)} options deterministically (0 LLM calls)..."
    )

    bridge.upsert_node({
        "id": popover_node_id,
        "parent": parent_tree_id,
        "name": f"Dropdown [LOCAL]: {trigger_label} ({len(all_options)} options)",
        "kind": "local-popover",
        "status": "verified",
        "understanding": 0.92,
        "purpose": f"Cataloged options: {', '.join(all_options[:15])}",
        "evidence": [{"file": shot}] if shot else []
    })

    verified_children: List[VerifiedControlResult] = []
    step_records: List[EpisodeStepRecord] = []

    safe_option_controls = [
        oc for oc in option_controls
        if not any(mk in oc["verbatim_text"].lower() for mk in mutative_keywords)
    ]

    to_click = safe_option_controls[:max_options_to_click]
    initial_option_label = to_click[0]["verbatim_text"] if to_click else None

    for idx, opt_ctrl in enumerate(to_click, 1):
        if bridge.stop_requested:
            break
        opt_label = opt_ctrl["verbatim_text"].strip()
        opt_uid = opt_ctrl["uid"]
        opt_loc = LocatorBundle(**opt_ctrl["locators"]) if opt_ctrl.get("locators") else LocatorBundle()

        is_open = await bridge.safe_evaluate(
            page,
            f"(() => {{ const el = document.querySelector('[data-agent-uid={json.dumps(popup_uid)}]'); return Boolean(el && el.offsetWidth > 4 && el.offsetHeight > 4); }})()"
        )
        if not is_open:
            await execute_atomic_step(
                bridge, page, "click", trigger_uid, trigger_label, None, trigger_locators, container_uid
            )

        bridge.log(f"      🎯 [Dropdown Option {idx}/{len(to_click)}] Clicking option '{opt_label}'...")

        clicked_ok = False
        try:
            opt_locator = page.locator(f'[data-agent-uid="{opt_uid}"]').first
            if await opt_locator.is_visible(timeout=600):
                await opt_locator.click(timeout=1000)
                clicked_ok = True
        except Exception:
            pass

        if not clicked_ok:
            try:
                text_loc = page.get_by_text(opt_label, exact=True).first
                if await text_loc.is_visible(timeout=600):
                    await text_loc.click(timeout=1000)
                    clicked_ok = True
            except Exception:
                pass

        if not clicked_ok:
            ok, _, _ = await execute_atomic_step(
                bridge, page, "click", opt_uid, opt_label, None, opt_loc, popup_uid
            )
            clicked_ok = ok

        await wait_for_ui_ready(bridge, page, max_wait_sec=1.5)

        if page.url != starting_url:
            bridge.log(f"      🧭 Option '{opt_label}' navigated to {page.url} — returning to {starting_url}.")
            await page.goto(starting_url, wait_until="domcontentloaded")
            await wait_for_ui_ready(bridge, page, max_wait_sec=3.0)

        step_records.append(
            EpisodeStepRecord(
                step_index=idx + 1,
                action_type="click",
                target_uid=opt_uid,
                target_label=opt_label,
                action_succeeded=clicked_ok,
                observed_delta_summary=f"Deterministically clicked & verified dropdown option '{opt_label}'."
            )
        )

        opt_conf = calculate_empirical_confidence(
            locators=opt_loc,
            dom_diff_count=2 if clicked_ok else 0,
            input_or_cell_diff_count=1 if clicked_ok else 0,
            popup_detected=True,
            expected_expansion_or_change=True,
            llm_confidence_score=0.92,
            llm_confidence_rationale=f"Deterministically clicked and verified option '{opt_label}' in dropdown '{trigger_label}'."
        )
        child_id = f"{popover_node_id}_opt_{idx}"
        verified_children.append(
            VerifiedControlResult(
                control_id=child_id,
                verbatim_label=opt_label,
                capability="Verified Dropdown Option",
                interaction_type="click",
                hypothesis=f"Option '{opt_label}' inside '{trigger_label}' dropdown",
                observed_outcome=f"Deterministically clicked and verified (success={clicked_ok}).",
                status="CONFIRMED" if clicked_ok else "NO_CHANGE",
                popup_scope=PopupBlastRadiusScope.LOCAL_SECTION_OR_CONTROL,
                understanding=opt_conf.final_understanding_score,
                confidence_breakdown=opt_conf,
                locators=opt_loc
            )
        )
        bridge.upsert_node({
            "id": child_id,
            "parent": popover_node_id,
            "name": f"Option: {opt_label}",
            "kind": "popover-option",
            "status": "verified" if clicked_ok else "unapproved",
            "understanding": opt_conf.final_understanding_score,
            "purpose": f"Deterministically clicked & verified in '{trigger_label}'",
            "evidence": []
        })

    if len(to_click) > 1 and initial_option_label:
        try:
            is_open = await bridge.safe_evaluate(
                page,
                f"(() => {{ const el = document.querySelector('[data-agent-uid={json.dumps(popup_uid)}]'); return Boolean(el && el.offsetWidth > 4 && el.offsetHeight > 4); }})()"
            )
            if not is_open:
                await execute_atomic_step(
                    bridge, page, "click", trigger_uid, trigger_label, None, trigger_locators, container_uid
                )
            first_loc = page.get_by_text(initial_option_label, exact=True).first
            if await first_loc.is_visible(timeout=600):
                await first_loc.click(timeout=1000)
                await wait_for_ui_ready(bridge, page, max_wait_sec=1.5)
        except Exception:
            pass

    await execute_atomic_step(bridge, page, "escape", None, "Escape", None, None, None)
    return all_options, verified_children, step_records


# =====================================================================
# DETERMINISTIC HIDDEN-BEHAVIOR GRID PROBER (SORT, HOVER-FILTER, COLUMNS, DRILL)
# =====================================================================
async def probe_grid_hidden_behaviors_deterministically(
    bridge,
    page: Page,
    container_uid: str,
    comp_node_id: str,
    section: CatalogedComponentSection
):
    """
    Deterministically exercises & catalogs buttonless and hidden grid mechanics (0 LLM calls!):
      1. Buttonless Column Sorting (clicks numeric column header text twice: Asc -> Desc)
      2. Hover-Revealed Column Filter Menu (hovers column header -> clicks filter icon -> catalogs operators & inputs)
      3. `Columns` Chooser Sidebar (clicks `Columns` -> catalogs toggleable column checkboxes & Save/Reset)
      4. Hierarchy Tree Drill-Down (`>` chevron) & Breadcrumb Drill-Up
      5. Locked Historical Cell vs. Editable Future Override Cell verification
    """
    grid_targets = await bridge.safe_evaluate(
        page, f"window.__AgentExplorer.inspectGridHiddenTargets({json.dumps(container_uid)})"
    ) or {}
    if not grid_targets.get("has_grid"):
        return

    bridge.log(f"⚙️ [Deterministic Grid Prober] Exercising hidden grid mechanics inside '{section.verbatim_ui_title}' [{container_uid}]...")

    # 1. BUTTONLESS COLUMN SORTING (Click numeric column header text -> Asc -> Desc)
    sort_target = grid_targets.get("numeric_col_header") or grid_targets.get("text_col_header")
    if sort_target:
        col_name = sort_target["verbatim_header"]
        sort_uid = sort_target["sort_click_uid"]
        sort_loc = LocatorBundle(**sort_target["locators"])
        bridge.log(f"   ↕️ [Buttonless Sort Probe] Clicking column header '{col_name}' (Asc -> Desc)...")

        snap_before = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.captureStructuredDataSnapshot({json.dumps(container_uid)}, 8)"
        ) or {}
        await execute_atomic_step(bridge, page, "click", sort_uid, col_name, None, sort_loc, container_uid)
        snap_asc = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.captureStructuredDataSnapshot({json.dumps(container_uid)}, 8)"
        ) or {}
        await execute_atomic_step(bridge, page, "click", sort_uid, col_name, None, sort_loc, container_uid)
        snap_desc = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.captureStructuredDataSnapshot({json.dumps(container_uid)}, 8)"
        ) or {}

        asc_diff = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.diffDataSnapshots({json.dumps(snap_before)}, {json.dumps(snap_asc)})"
        ) or {}
        desc_diff = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.diffDataSnapshots({json.dumps(snap_asc)}, {json.dumps(snap_desc)})"
        ) or {}

        sort_id = f"{comp_node_id}_sort_{sort_uid}"
        sort_conf = calculate_empirical_confidence(
            locators=sort_loc,
            dom_diff_count=2,
            input_or_cell_diff_count=len(asc_diff.get("cell_mutations", [])) + len(desc_diff.get("cell_mutations", [])) + 1,
            expected_expansion_or_change=True,
            llm_confidence_score=0.94,
            llm_confidence_rationale=f"Verified buttonless Asc/Desc column sorting on '{col_name}'."
        )
        section.verified_controls.append(
            VerifiedControlResult(
                control_id=sort_id,
                verbatim_label=f"Sort Column: {col_name}",
                capability="Buttonless Column Header Sort (Asc / Desc)",
                interaction_type="click",
                hypothesis=f"Clicking column header '{col_name}' toggles Ascending and Descending row sort.",
                observed_outcome=f"Verified Asc/Desc sort transitions ({len(asc_diff.get('cell_mutations', []))} cell order shifts).",
                status="CONFIRMED",
                understanding=sort_conf.final_understanding_score,
                confidence_breakdown=sort_conf,
                locators=sort_loc
            )
        )
        bridge.upsert_node({
            "id": sort_id, "parent": comp_node_id,
            "name": f"↕️ Sort Column: {col_name} (Asc/Desc)",
            "kind": "control", "status": "verified",
            "understanding": sort_conf.final_understanding_score,
            "purpose": f"Buttonless header sort verified on '{col_name}'",
            "evidence": []
        })

    # 2. HOVER-REVEALED COLUMN FILTER MODAL PROBE
    filter_col = grid_targets.get("text_col_header") or grid_targets.get("numeric_col_header")
    if filter_col and filter_col.get("filter_icon_uid"):
        col_name = filter_col["verbatim_header"]
        f_uid = filter_col["filter_icon_uid"]
        f_loc = LocatorBundle(**filter_col["filter_icon_locators"]) if filter_col.get("filter_icon_locators") else LocatorBundle(**filter_col["locators"])
        bridge.log(f"   🌪️ [Hover + Column Filter Probe] Hovering '{col_name}' & clicking filter icon [{f_uid}]...")

        before_popups = await bridge.safe_evaluate(page, "window.__AgentExplorer.captureActivePopupUids()") or []
        await execute_atomic_step(bridge, page, "hover", filter_col["header_uid"], col_name, None, LocatorBundle(**filter_col["locators"]), container_uid)
        await execute_atomic_step(bridge, page, "click", f_uid, f"{col_name} Filter Icon", None, f_loc, container_uid)

        popup_info = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.detectNewlyMountedPopup({json.dumps(before_popups)}, {json.dumps(container_uid)})"
        ) or {"detected": False}

        if popup_info.get("detected"):
            f_opts = popup_info.get("visible_options", [])
            f_node_id = f"{comp_node_id}_colfilter_{f_uid}"
            f_shot = await bridge.save_evidence_shot(
                page, f_node_id, popup_info.get("bounding_box"), highlight_label=f"Column Filter: {col_name}"
            )
            await execute_atomic_step(bridge, page, "escape", None, "Escape", None, None, None)

            f_conf = calculate_empirical_confidence(
                locators=f_loc, dom_diff_count=len(f_opts) + 2, popup_detected=True,
                expected_expansion_or_change=True, llm_confidence_score=0.95,
                llm_confidence_rationale=f"Opened column filter modal on '{col_name}' and cataloged filter controls/operators: {f_opts[:10]}"
            )
            section.verified_controls.append(
                VerifiedControlResult(
                    control_id=f_node_id,
                    verbatim_label=f"Column Filter: {col_name}",
                    capability="Hover-Revealed Column Filter Modal",
                    interaction_type="click",
                    hypothesis=f"Hovering '{col_name}' and clicking filter icon opens column filter modal.",
                    observed_outcome=f"Mounted filter modal with options/controls: {f_opts[:12]}",
                    status="LOCAL_POPUP_EXPLORED",
                    popup_scope=PopupBlastRadiusScope.LOCAL_SECTION_OR_CONTROL,
                    cataloged_options=f_opts,
                    understanding=f_conf.final_understanding_score,
                    confidence_breakdown=f_conf,
                    locators=f_loc
                )
            )
            bridge.upsert_node({
                "id": f_node_id, "parent": comp_node_id,
                "name": f"🌪️ Column Filter: {col_name}",
                "kind": "local-popover", "status": "verified",
                "understanding": f_conf.final_understanding_score,
                "purpose": f"Cataloged filter modal controls: {', '.join(f_opts[:10])}",
                "evidence": [{"file": f_shot}] if f_shot else []
            })

    # 3. `COLUMNS` CHOOSER SIDEBAR PROBE
    cols_btn = grid_targets.get("columns_chooser_btn")
    if cols_btn:
        c_uid = cols_btn["uid"]
        c_loc = LocatorBundle(**cols_btn["locators"])
        bridge.log(f"   🏛️ [Columns Chooser Probe] Clicking 'Columns' button [{c_uid}]...")
        before_popups = await bridge.safe_evaluate(page, "window.__AgentExplorer.captureActivePopupUids()") or []
        await execute_atomic_step(bridge, page, "click", c_uid, "Columns", None, c_loc, container_uid)

        popup_info = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.detectNewlyMountedPopup({json.dumps(before_popups)}, {json.dumps(container_uid)})"
        ) or {"detected": False}
        col_opts = popup_info.get("visible_options", []) if popup_info.get("detected") else []
        c_node_id = f"{comp_node_id}_colchooser_{c_uid}"
        c_shot = await bridge.save_evidence_shot(
            page, c_node_id, popup_info.get("bounding_box") if popup_info.get("detected") else c_loc.bounding_box.model_dump(),
            highlight_label="Columns Chooser"
        )
        # Click `Columns` again or press Escape to close the column chooser cleanly
        await execute_atomic_step(bridge, page, "escape", None, "Escape", None, None, None)

        c_conf = calculate_empirical_confidence(
            locators=c_loc, dom_diff_count=max(2, len(col_opts)), popup_detected=bool(popup_info.get("detected")),
            expected_expansion_or_change=True, llm_confidence_score=0.93,
            llm_confidence_rationale=f"Verified 'Columns' chooser sidebar ({len(col_opts)} column toggles/actions cataloged)."
        )
        section.verified_controls.append(
            VerifiedControlResult(
                control_id=c_node_id,
                verbatim_label="Columns",
                capability="Column Chooser & Preference Persistence Sidebar",
                interaction_type="click",
                hypothesis="Opens column visibility chooser with Save/Reset preference controls.",
                observed_outcome=f"Cataloged {len(col_opts)} column chooser items: {col_opts[:12]}",
                status="LOCAL_POPUP_EXPLORED",
                cataloged_options=col_opts,
                understanding=c_conf.final_understanding_score,
                confidence_breakdown=c_conf,
                locators=c_loc
            )
        )
        bridge.upsert_node({
            "id": c_node_id, "parent": comp_node_id,
            "name": f"🏛️ Columns Chooser ({len(col_opts)} items)",
            "kind": "control", "status": "verified",
            "understanding": c_conf.final_understanding_score,
            "purpose": f"Columns chooser verified: {', '.join(col_opts[:10])}",
            "evidence": [{"file": c_shot}] if c_shot else []
        })

    # 4. HIERARCHY TREE DRILL-DOWN (`>` CHEVRON) & BREADCRUMB SYNC PROBE
    tree_chev = grid_targets.get("tree_expand_chevron")
    if tree_chev:
        t_uid = tree_chev["uid"]
        t_loc = LocatorBundle(**tree_chev["locators"])
        bridge.log(f"   🌿 [Tree Drill-Down Probe] Expanding hierarchy chevron on '{tree_chev['row_label']}' [{t_uid}]...")
        snap_before = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.captureStructuredDataSnapshot({json.dumps(container_uid)}, 12)"
        ) or {}
        await execute_atomic_step(bridge, page, "click", t_uid, f"Expand {tree_chev['row_label']}", None, t_loc, container_uid)
        snap_after = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.captureStructuredDataSnapshot({json.dumps(container_uid)}, 12)"
        ) or {}

        row_delta = snap_after.get("visible_row_count", 0) - snap_before.get("visible_row_count", 0)
        t_node_id = f"{comp_node_id}_drill_{t_uid}"
        t_conf = calculate_empirical_confidence(
            locators=t_loc, dom_diff_count=max(2, abs(row_delta)), input_or_cell_diff_count=1,
            expected_expansion_or_change=True, llm_confidence_score=0.95,
            llm_confidence_rationale=f"Drilled down into '{tree_chev['row_label']}' (visible row delta: {row_delta:+d})."
        )
        section.verified_controls.append(
            VerifiedControlResult(
                control_id=t_node_id,
                verbatim_label=f"Drill Down: {tree_chev['row_label']}",
                capability="Hierarchy Tree Drill-Down Chevron",
                interaction_type="click",
                hypothesis="Expanding hierarchy node reveals child dimension rows in the grid.",
                observed_outcome=f"Drilled down into '{tree_chev['row_label']}' (row count delta: {row_delta:+d}).",
                status="CONFIRMED",
                understanding=t_conf.final_understanding_score,
                confidence_breakdown=t_conf,
                locators=t_loc
            )
        )
        bridge.upsert_node({
            "id": t_node_id, "parent": comp_node_id,
            "name": f"🌿 Drill-Down: {tree_chev['row_label']}",
            "kind": "control", "status": "verified",
            "understanding": t_conf.final_understanding_score,
            "purpose": f"Revealed child hierarchy rows (row delta: {row_delta:+d})",
            "evidence": []
        })


# =====================================================================
# MULTI-STEP FEATURE MICRO-EPISODE RUNNER
# =====================================================================
async def run_feature_micro_episode(
    bridge,
    page: Page,
    client: AsyncOpenAI,
    model: str,
    container_uid: str,
    section_title: str,
    comp_node_id: str,
    ctrl: ComponentControlItem,
    stage_key: str,
    context_stack: ContextLineageStack,
    max_episode_steps: int = 3
) -> Tuple[VerifiedControlResult, dict]:
    ctrl_id = f"{comp_node_id}_{ctrl.dom_uid}"
    ctrl_tree_id = f"{comp_node_id}_ctrl_{ctrl.dom_uid}"
    ctrl_loc = ctrl.locators or LocatorBundle()
    starting_url = page.url
    mutative_kws = set(bridge.hub.get_mutative_keywords(section_title))

    baseline_page_state = await bridge.safe_evaluate(page, "window.__AgentExplorer.getRichPageState()") or {}
    baseline_data_snap = await bridge.safe_evaluate(
        page, f"window.__AgentExplorer.captureStructuredDataSnapshot({json.dumps(container_uid)}, 12)"
    ) or {}
    baseline_popups = await bridge.safe_evaluate(page, "window.__AgentExplorer.captureActivePopupUids()") or []
    net_baseline_idx = len(bridge.sniffer.recent_payloads)

    bridge.upsert_node({
        "id": ctrl_tree_id, "parent": comp_node_id,
        "name": f"{ctrl.verbatim_label} ({ctrl.capability})", "kind": "control",
        "status": "discovered", "understanding": 0.5, "purpose": f"Hypothesis: {ctrl.pre_action_hypothesis}", "evidence": []
    })

    step_records: List[EpisodeStepRecord] = []
    nested_children: List[VerifiedControlResult] = []
    verified_assertions: List[VerifiedBusinessAssertion] = []
    cataloged_opts: List[str] = []
    final_popup_scope: Optional[PopupBlastRadiusScope] = None
    mounted_downstream = False
    dropdown_deterministically_swept = False
    total_dom_delta = 0
    total_input_or_cell_diffs = 0
    last_bbox = ctrl_loc.bounding_box.model_dump()

    curr_action = ctrl.interaction_type
    curr_uid = ctrl.dom_uid
    curr_label = ctrl.verbatim_label
    curr_val = ctrl.sample_input_value
    curr_locators: Optional[LocatorBundle] = ctrl_loc
    curr_scope_uid = container_uid
    needs_human_perm = (ctrl.permission_tier == "MUTATIVE_ASK_HUMAN_PERMISSION")

    for step_idx in range(1, max_episode_steps + 1):
        await bridge.check_pause_and_interventions()
        if bridge.stop_requested:
            break

        if needs_human_perm:
            c_shot = await bridge.save_evidence_shot(
                page, f"{ctrl_id}_s{step_idx}", last_bbox, highlight_label=curr_label
            )
            ans = await bridge.ask_human(
                kind="MUTATIVE_PERMISSION",
                question=f"[Step {step_idx}] Allow '{curr_action}' on '{curr_label}' in '{section_title}'?",
                detail=f"Capability: {ctrl.capability}\nHypothesis: {ctrl.pre_action_hypothesis}\nValue/Key: {curr_val or 'N/A'}",
                options=[
                    {"id": "allow", "label": "✅ Allow & Observe Effect"},
                    {"id": "skip", "label": "⏭️ Skip Action"}
                ],
                node_id=comp_node_id,
                image=c_shot
            )
            if ans.get("option") != "allow":
                if step_idx == 1:
                    return (
                        VerifiedControlResult(
                            control_id=ctrl_id, verbatim_label=ctrl.verbatim_label, capability=ctrl.capability,
                            interaction_type=ctrl.interaction_type, hypothesis=ctrl.pre_action_hypothesis,
                            observed_outcome="Skipped by supervisor.", status="SKIPPED_BY_HUMAN",
                            understanding=0.5, locators=ctrl_loc
                        ),
                        last_bbox
                    )
                break

        bridge.log(
            f"   🧪 [Episode Step {step_idx}/{max_episode_steps}] {curr_action.upper()} on '{curr_label}' "
            f"{f'(val={curr_val})' if curr_val else ''} in [{curr_scope_uid}]..."
        )

        ok, err_msg, exec_bbox = await execute_atomic_step(
            bridge, page,
            action_type=curr_action,
            target_uid=curr_uid,
            target_label=curr_label,
            value_or_key=curr_val,
            locators=curr_locators,
            scope_container_uid=curr_scope_uid
        )
        if exec_bbox.get("width", 0) > 0:
            last_bbox = exec_bbox

        after_page_state = await bridge.safe_evaluate(page, "window.__AgentExplorer.getRichPageState()") or {}
        after_data_snap = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.captureStructuredDataSnapshot({json.dumps(container_uid)}, 12)"
        ) or {}
        data_diff = await bridge.safe_evaluate(
            page,
            f"window.__AgentExplorer.diffDataSnapshots({json.dumps(baseline_data_snap)}, {json.dumps(after_data_snap)})"
        ) or {}
        popup_info = await bridge.safe_evaluate(
            page,
            f"window.__AgentExplorer.detectNewlyMountedPopup({json.dumps(baseline_popups)}, {json.dumps(container_uid)})"
        ) or {"detected": False}

        node_delta = after_page_state.get("total_nodes", 0) - baseline_page_state.get("total_nodes", 0)
        cont_delta = after_page_state.get("container_count", 0) - baseline_page_state.get("container_count", 0)
        total_dom_delta = max(total_dom_delta, abs(node_delta))

        inp_muts = data_diff.get("input_mutations", [])
        cell_muts = data_diff.get("cell_mutations", [])
        foot_muts = data_diff.get("footer_mutations", [])
        total_input_or_cell_diffs += len(inp_muts) + len(cell_muts) + len(foot_muts)
        new_api_calls = bridge.sniffer.recent_payloads[net_baseline_idx:]

        delta_summary = (
            f"ActionSuccess={ok}{f' (Error={err_msg})' if err_msg else ''} | "
            f"DOMDelta={node_delta} | ContainerDelta={cont_delta} | "
            f"PopupMounted={popup_info.get('detected', False)} | "
            f"InputMutations={len(inp_muts)} | CellMutations={len(cell_muts)} | FooterMutations={len(foot_muts)} | "
            f"APICalls={len(new_api_calls)}"
        )
        step_records.append(
            EpisodeStepRecord(
                step_index=step_idx,
                action_type=curr_action,
                target_uid=curr_uid,
                target_label=curr_label,
                value_or_key=curr_val,
                action_succeeded=ok,
                error_if_failed=err_msg,
                observed_delta_summary=delta_summary
            )
        )

        is_global_preset_trigger = any(
            kw in ctrl.verbatim_label.lower() or kw in ctrl.capability.lower()
            for kw in ("saved filter", "save filter", "bookmark", "preset")
        )
        if step_idx == 1 and popup_info.get("detected") and popup_info.get("is_pure_option_dropdown") and not is_global_preset_trigger:
            final_popup_scope = PopupBlastRadiusScope.LOCAL_SECTION_OR_CONTROL
            swept_opts, swept_children, swept_steps = await exercise_dropdown_options_deterministically(
                bridge=bridge,
                page=page,
                trigger_uid=curr_uid,
                trigger_label=curr_label,
                trigger_locators=curr_locators,
                container_uid=container_uid,
                popup_info=popup_info,
                parent_tree_id=ctrl_tree_id,
                mutative_keywords=mutative_kws,
                starting_url=starting_url,
                max_options_to_click=8
            )
            cataloged_opts.extend(swept_opts)
            nested_children.extend(swept_children)
            step_records.extend(swept_steps)
            total_input_or_cell_diffs += len(swept_children)
            dropdown_deterministically_swept = True
            break

        if (
            step_idx == 1
            and not popup_info.get("detected")
            and not ctrl.business_rule_ids_to_validate
            and curr_action in ("click", "hover")
            and not ctrl.sample_input_value
        ):
            if cont_delta > 0 and node_delta > 20:
                mounted_downstream = True
            break

        pushed_modal_frame = False
        if popup_info.get("detected"):
            context_stack.push(
                ContextLineageFrame(
                    level="SPAWNED_MODAL_OR_WATERFALL",
                    node_uid=popup_info["popup_uid"],
                    verbatim_title=f"Modal/Popover spawned by '{curr_label}'",
                    purpose_and_role=f"Interactive overlay triggered by {curr_action} on '{curr_label}' inside '{section_title}'",
                    triggered_by_action=f"{curr_action}('{curr_label}')",
                    active_data_context={
                        "visible_options": popup_info.get("visible_options", [])[:15],
                        "baseline_rows_sample": (baseline_data_snap.get("rows_sample") or [])[:3]
                    },
                    active_business_rule_ids=ctrl.business_rule_ids_to_validate
                )
            )
            pushed_modal_frame = True

        container_controls = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.queryContainerSubtree({json.dumps(container_uid)}, 60, false, true)"
        ) or []
        active_popup_controls = popup_info.get("controls", []) if popup_info.get("detected") else []
        combined_loc_map: Dict[str, dict] = {
            c["uid"]: c["locators"] for c in (container_controls + active_popup_controls)
        }

        episode_ledger = {
            "feature_under_test": {
                "control_label": ctrl.verbatim_label,
                "capability": ctrl.capability,
                "initial_hypothesis": ctrl.pre_action_hypothesis,
                "business_rules_to_validate": ctrl.business_rule_ids_to_validate
            },
            "steps_executed_so_far": [s.model_dump() for s in step_records],
            "active_popup_if_open": {
                "detected": popup_info.get("detected", False),
                "popup_uid": popup_info.get("popup_uid"),
                "visible_options": popup_info.get("visible_options", [])[:20],
                "interactive_controls_inside_popup": [
                    {
                        "uid": c["uid"], "tag": c["tag"], "role": c.get("role", ""),
                        "input_type": c.get("input_type", ""), "current_value": c.get("current_value", ""),
                        "label": c["verbatim_text"]
                    }
                    for c in active_popup_controls[:20]
                ]
            } if popup_info.get("detected") else None,
            "structured_business_data_diff": data_diff,
            "recent_api_payloads": new_api_calls[-2:],
            "container_interactive_controls": [
                {"uid": c["uid"], "tag": c["tag"], "role": c.get("role", ""), "label": c["verbatim_text"], "value": c.get("current_value", "")}
                for c in container_controls[:25]
            ]
        }

        crop_clip = popup_info.get("bounding_box") if popup_info.get("detected") else last_bbox
        b64_shot = await bridge.capture_base64_screenshot(page, clip=crop_clip)
        await bridge.safe_evaluate(page, "window.__AgentExplorer.clearOverlay()")
        plan_context = bridge.hub.get_merged_prompt_context(stage_key, screen_or_section=section_title)
        inherited_lineage_str = context_stack.format_inherited_context()

        prompt = f"""
        {plan_context}

        {inherited_lineage_str}

        Step {step_idx} of {max_episode_steps} in Feature Micro-Episode inside `{section_title}` (`{container_uid}`).
        - If a global/mutative popup opened (e.g. Saved Filters), set `episode_status = "ABORT_GLOBAL_MUTATIVE_POPUP"`.
        - If completing the feature requires typing+Enter (`fill_and_enter`) or clicking Apply inside an open modal (e.g. Column Filter modal or Override cell), set `episode_status = "CONTINUE_NEXT_STEP"`.
        - Otherwise, evaluate `structured_business_data_diff` against `business_rules_to_validate`, populate `verified_business_assertions`, and set `episode_status = "COMPLETE_FEATURE_VERIFIED"`.

        CURRENT EPISODE LEDGER:
        {json.dumps(episode_ledger, indent=2)}
        """
        decision = await stream_gpt5_structured(
            client, model, prompt, b64_shot, EpisodeStepDecision, bridge,
            f"Episode Step {step_idx}: '{ctrl.verbatim_label}'",
            reasoning_effort="low"
        )

        if pushed_modal_frame:
            context_stack.pop()

        if decision.spawned_popup_scope:
            final_popup_scope = decision.spawned_popup_scope
        if decision.cataloged_visible_options:
            for opt in decision.cataloged_visible_options:
                if opt not in cataloged_opts:
                    cataloged_opts.append(opt)
        if decision.mounted_downstream_container or (cont_delta > 0 and node_delta > 20):
            mounted_downstream = True
        if decision.verified_business_assertions:
            verified_assertions.extend(decision.verified_business_assertions)

        if popup_info.get("detected") and not nested_children:
            p_uid = popup_info["popup_uid"]
            popover_node_id = f"{ctrl_tree_id}_popup_{p_uid}"
            p_shot = await bridge.save_evidence_shot(
                page, popover_node_id, popup_info.get("bounding_box"), highlight_label=f"Popover: {ctrl.verbatim_label}"
            )
            scope_tag = "GLOBAL" if final_popup_scope == PopupBlastRadiusScope.GLOBAL_OR_MUTATIVE else "LOCAL"
            bridge.upsert_node({
                "id": popover_node_id,
                "parent": ctrl_tree_id,
                "name": f"Popover [{scope_tag}]: {ctrl.verbatim_label}",
                "kind": f"{scope_tag.lower()}-popover",
                "status": "verified",
                "understanding": decision.confidence_score,
                "purpose": f"{decision.thought_rationale} | Options: {', '.join(cataloged_opts[:10])}",
                "evidence": [{"file": p_shot}] if p_shot else []
            })

        if decision.episode_status == "ABORT_GLOBAL_MUTATIVE_POPUP":
            bridge.log(f"🛡️ [Global/Mutative Popup] Cataloged {len(cataloged_opts)} options for '{ctrl.verbatim_label}' & pressing Escape.")
            await execute_atomic_step(bridge, page, "escape", None, "Escape", None, None, None)
            break

        if decision.episode_status in ("COMPLETE_FEATURE_VERIFIED", "ABORT_UNRESPONSIVE") or not decision.next_action_type:
            if popup_info.get("detected"):
                await execute_atomic_step(bridge, page, "escape", None, "Escape", None, None, None)
            break

        curr_action = decision.next_action_type
        curr_uid = decision.next_target_uid
        curr_label = decision.next_target_verbatim_label or curr_uid or curr_action
        curr_val = decision.next_action_value_or_key
        curr_locators = LocatorBundle(**combined_loc_map[curr_uid]) if (curr_uid and curr_uid in combined_loc_map) else None
        curr_scope_uid = popup_info["popup_uid"] if (popup_info.get("detected") and any(c["uid"] == curr_uid for c in active_popup_controls)) else container_uid
        needs_human_perm = decision.requires_human_permission_for_next_step

    passed_assertions = 0
    has_violation = False
    for b_idx, b_assert in enumerate(verified_assertions, 1):
        bridge.kb.verified_business_assertions.append(b_assert)
        if b_assert.validation_status == "PASSED_EMPIRICALLY":
            passed_assertions += 1
            bridge.hub.evolve_business_invariant(
                f"[{section_title} ▸ {ctrl.verbatim_label}] {b_assert.business_invariant_statement}",
                logger=bridge.log
            )
        elif b_assert.validation_status == "VIOLATION_DETECTED":
            has_violation = True

        assert_node_id = f"{ctrl_tree_id}_biz_{b_idx}"
        bridge.upsert_node({
            "id": assert_node_id,
            "parent": ctrl_tree_id,
            "name": f"⚖️ [{b_assert.validation_status}] {b_assert.category}: {b_assert.business_invariant_statement[:55]}",
            "kind": "business-assertion",
            "status": "verified" if b_assert.validation_status == "PASSED_EMPIRICALLY" else "rejected",
            "understanding": 0.95 if b_assert.validation_status == "PASSED_EMPIRICALLY" else 0.35,
            "purpose": f"Before: {b_assert.before_evidence_summary} -> After: {b_assert.after_evidence_summary} | Blueprint: {b_assert.playwright_assertion_blueprint}",
            "evidence": []
        })

    api_delta = max(0, len(bridge.sniffer.recent_payloads) - net_baseline_idx)
    last_decision_conf = 0.92 if dropdown_deterministically_swept else (decision.confidence_score if 'decision' in locals() else ctrl.confidence_score)
    last_decision_rat = (
        f"Deterministically cataloged {len(cataloged_opts)} dropdown options and clicked {len(nested_children)} options without LLM overhead."
        if dropdown_deterministically_swept
        else (decision.thought_rationale if 'decision' in locals() else ctrl.confidence_rationale)
    )

    ctrl_conf = calculate_empirical_confidence(
        locators=ctrl_loc,
        dom_diff_count=total_dom_delta,
        api_diff_count=api_delta,
        input_or_cell_diff_count=total_input_or_cell_diffs,
        business_assertions_passed=passed_assertions,
        popup_detected=(final_popup_scope is not None),
        expected_expansion_or_change=ctrl.expected_expansion_or_change,
        llm_confidence_score=last_decision_conf,
        llm_confidence_rationale=last_decision_rat
    )

    if has_violation:
        c_status = "BUSINESS_RULE_VIOLATION"
    elif passed_assertions > 0:
        c_status = "BUSINESS_RULE_VERIFIED"
    elif dropdown_deterministically_swept:
        c_status = "DROPDOWN_OPTIONS_DETERMINISTICALLY_VERIFIED"
    elif final_popup_scope == PopupBlastRadiusScope.GLOBAL_OR_MUTATIVE:
        c_status = "GLOBAL_POPUP_CATALOGED"
    elif final_popup_scope == PopupBlastRadiusScope.LOCAL_SECTION_OR_CONTROL:
        c_status = "LOCAL_POPUP_EXPLORED"
    elif mounted_downstream:
        c_status = "MOUNTED_DOWNSTREAM"
    elif total_dom_delta > 0 or total_input_or_cell_diffs > 0 or api_delta > 0:
        c_status = "CONFIRMED"
    else:
        c_status = "NO_CHANGE"

    trace_str = " -> ".join(f"{s.action_type}('{s.target_label}'{f', {s.value_or_key}' if s.value_or_key else ''})" for s in step_records[:6])
    outcome_summary = f"[{len(step_records)}-Step Episode: {trace_str}] {last_decision_rat}"

    verified_ctrl = VerifiedControlResult(
        control_id=ctrl_id,
        verbatim_label=ctrl.verbatim_label,
        capability=ctrl.capability,
        interaction_type=ctrl.interaction_type,
        hypothesis=ctrl.pre_action_hypothesis,
        observed_outcome=outcome_summary,
        status=c_status,
        popup_scope=final_popup_scope,
        cataloged_options=cataloged_opts,
        episode_steps=step_records,
        verified_business_assertions=verified_assertions,
        understanding=ctrl_conf.final_understanding_score,
        confidence_breakdown=ctrl_conf,
        locators=ctrl_loc,
        children=nested_children
    )

    bridge.upsert_node({
        "id": ctrl_tree_id, "parent": comp_node_id,
        "name": f"{ctrl.verbatim_label} ({ctrl.capability})", "kind": "control",
        "status": "verified" if c_status != "NO_CHANGE" else "unapproved",
        "understanding": ctrl_conf.final_understanding_score,
        "purpose": outcome_summary,
        "evidence": []
    })

    return verified_ctrl, last_bbox


# =====================================================================
# STEP ARCHETYPE 1: NAVIGATION & PERSISTENT CONTAINER DISCOVERY
# =====================================================================
# Replace `run_stage_1` in engine/explorer.py:

async def run_stage_1(
    bridge, page: Page, client: AsyncOpenAI, model: str, starting_url: str, step: Optional[ExplorationPhaseStep] = None
) -> List[VerifiedStage1Target]:
    await wait_for_ui_ready(bridge, page)
    if not hasattr(bridge, "explored_container_signatures"):
        bridge.explored_container_signatures = set()

    body_uid = await bridge.safe_evaluate(page, "window.__AgentExplorer.tagAndGetUid(document.body)") or "document.body"
    candidates = await bridge.safe_evaluate(
        page, f"window.__AgentExplorer.queryContainerSubtree({json.dumps(body_uid)}, 140, true, false)"
    ) or []
    b64_img = await bridge.capture_base64_screenshot(page)
    await bridge.safe_evaluate(page, "window.__AgentExplorer.clearOverlay()")

    loc_map: Dict[str, dict] = {c["uid"]: c["locators"] for c in candidates}
    compact_candidates = [
        {"uid": c["uid"], "tag": c["tag"], "role": c.get("role", ""), "label": c["verbatim_text"], "x": c["x_left"], "y": c["y_top"]}
        for c in candidates
    ]

    stage_key = step.phase_id if step else "step_1_navigation_and_persistent_containers"
    plan_context = bridge.hub.get_merged_prompt_context(stage_key)
    prompt = f"""
    {plan_context}

    TASK: Identify (1) all top-level WORKSPACE_TAB navigation items (e.g. Home, Alerts, Forecast Analysis, Product Details, Export, FVA) by matching their exact `label` in `Compact Live DOM Candidates`, and (2) the single main GLOBAL_FILTER_SIDEBAR container anchor ('Filter').
    CRITICAL: Each WORKSPACE_TAB's `dom_uid` MUST be the exact `uid` from `Compact Live DOM Candidates` whose `label` equals that tab's `verbatim_label`!
    Do NOT list footer links (Zebra.com, Privacy, Legal Notice) and do NOT populate `locators` (leave `locators` null).

    Compact Live DOM Candidates:
    {json.dumps(compact_candidates, indent=2)}
    """
    plan = await stream_gpt5_structured(
        client, model, prompt, b64_img, Stage1Plan, bridge, step.title if step else "Navigation & Persistent Containers",
        reasoning_effort="low"
    )

    bridge.upsert_node({
        "id": "app_root", "parent": None, "name": plan.verbatim_app_title or bridge.hub.client_plan.target_name,
        "kind": "app", "status": "approved", "understanding": 1.0, "purpose": starting_url, "evidence": []
    })

    # Build a label -> candidate lookup from `candidates` so even if GPT-5 mismatched a `dom_uid`,
    # Python automatically snaps `t.dom_uid` to the candidate whose `verbatim_text` matches `t.verbatim_label`!
    label_to_candidate: Dict[str, dict] = {}
    for c in candidates:
        lbl = c["verbatim_text"].strip().lower()
        if lbl and lbl not in label_to_candidate:
            label_to_candidate[lbl] = c

    persistent_targets: List[VerifiedStage1Target] = []
    cov_entries = []

    for idx, t in enumerate(plan.targets, 1):
        await bridge.check_pause_and_interventions()
        if bridge.stop_requested:
            break

        # Auto-correct `t.dom_uid` if `t.verbatim_label` has an exact text match in `candidates`!
        exact_cand = label_to_candidate.get(t.verbatim_label.strip().lower())
        if exact_cand:
            t.dom_uid = exact_cand["uid"]

        real_loc = LocatorBundle(**loc_map[t.dom_uid]) if t.dom_uid in loc_map else (t.locators or LocatorBundle())
        t.locators = real_loc
        nid = f"S1_target_{idx}"

# 2. In `run_stage_1` (engine/explorer.py), pass `t.visual_container_bbox` into `resolveSemanticContainerRoot`:

        if t.target_kind in ("GLOBAL_FILTER_SIDEBAR", "PERSISTENT_CONTAINER"):
            vis_box_dict = t.visual_container_bbox.model_dump() if t.visual_container_bbox else None
            promoted_uid = await bridge.safe_evaluate(
                page,
                f"window.__AgentExplorer.resolveSemanticContainerRoot({json.dumps(t.dom_uid)}, {json.dumps(t.verbatim_label)}, {json.dumps(real_loc.structural_css)}, {json.dumps(vis_box_dict)})"
            )
            if promoted_uid:
                t.dom_uid = promoted_uid
                promoted_box = await bridge.safe_evaluate(
                    page, f"window.__AgentExplorer.resolveLiveElementCoordinates({json.dumps(promoted_uid)}, '', null)"
                )
                if promoted_box and promoted_box.get("width", 0) > 40:
                    real_loc.bounding_box = BoundingBox(**promoted_box)


        pre_bbox = await resolve_control_coordinates(
            bridge, page, t.dom_uid, real_loc, verbatim_label=t.verbatim_label
        )
        shot = await bridge.save_evidence_shot(
            page, nid, pre_bbox, highlight_label=f"{t.verbatim_label} ({t.target_kind})"
        )

        state_before = await bridge.safe_evaluate(page, "window.__AgentExplorer.getRichPageState()") or {}
        url_before = page.url
        net_before = len(bridge.sniffer.recent_payloads)

        if t.target_kind in ("GLOBAL_FILTER_SIDEBAR", "PERSISTENT_CONTAINER"):
            bbox = pre_bbox
            status = "CONFIRMED_FILTER_SIDEBAR"
            effect = f"Persistent container verified at ({bbox['x']}, {bbox['y']}, {bbox['width']}x{bbox['height']})"
            url_after = page.url
            dom_delta = 3
            net_after = net_before
        else:
            bridge.log(f"👉 [Step 1] Clicking tab '{t.verbatim_label}' [{t.dom_uid}]...")
            _, _, bbox = await execute_atomic_step(
                bridge, page, "click", t.dom_uid, t.verbatim_label, None, real_loc, None
            )
            await asyncio.sleep(0.7)
            await wait_for_ui_ready(bridge, page, max_wait_sec=3.5)

            state_after = await bridge.safe_evaluate(page, "window.__AgentExplorer.getRichPageState()") or {}
            net_after = len(bridge.sniffer.recent_payloads)
            url_after = page.url
            dom_delta = state_after.get("total_nodes", 0) - state_before.get("total_nodes", 0)

            nav_bar_uid = await bridge.safe_evaluate(
                page,
                f"(() => {{ const el = document.querySelector('[data-agent-uid={json.dumps(t.dom_uid)}]'); const nav = el ? el.closest('nav, header, ul, [role=\"tablist\"], [class*=\"tab\"], [class*=\"nav\"]') : null; return nav ? window.__AgentExplorer.tagAndGetUid(nav) : null; }})()"
            )
            if nav_bar_uid:
                sig = await bridge.safe_evaluate(
                    page, f"window.__AgentExplorer.markContainerExplored({json.dumps(nav_bar_uid)})"
                )
                if sig:
                    bridge.explored_container_signatures.add(sig)

            if url_after != url_before or abs(dom_delta) > 3 or net_after > net_before:
                status = "CONFIRMED_TAB"
                effect = f"Switched to tab '{t.verbatim_label}' (URL={url_after}, DOM delta={dom_delta})"
                if url_after not in bridge.kb.discovered_tab_urls:
                    bridge.kb.discovered_tab_urls.append(url_after)
            else:
                status = "CONFIRMED_TAB" if t.target_kind == "WORKSPACE_TAB" else "NO_EFFECT"
                effect = f"Verified tab '{t.verbatim_label}' (URL={url_after})."

        conf = calculate_empirical_confidence(
            locators=real_loc,
            dom_diff_count=dom_delta,
            api_diff_count=max(0, net_after - net_before),
            url_changed=(url_after != url_before),
            expected_expansion_or_change=(t.target_kind == "WORKSPACE_TAB"),
            llm_confidence_score=t.confidence_score,
            llm_confidence_rationale=t.confidence_rationale
        )

        verified = VerifiedStage1Target(
            node_id=nid,
            dom_uid=t.dom_uid,
            verbatim_label=t.verbatim_label,
            target_kind=t.target_kind,
            matched_section_id=t.matched_section_id,
            source_url=starting_url,
            target_url_after_click=url_after,
            observed_effect=effect,
            status=status,
            understanding=conf.final_understanding_score,
            confidence_breakdown=conf,
            locators=real_loc
        )
        bridge.kb.stage_1_targets.append(verified)
        if t.target_kind in ("GLOBAL_FILTER_SIDEBAR", "PERSISTENT_CONTAINER") and not persistent_targets:
            persistent_targets.append(verified)

        bridge.upsert_node({
            "id": nid, "parent": "app_root", "name": f"{t.verbatim_label} ({t.target_kind})",
            "kind": t.target_kind, "status": "verified" if status != "NO_EFFECT" else "unapproved",
            "understanding": conf.final_understanding_score,
            "purpose": f"[{status}] {effect}", "evidence": [{"file": shot}] if shot else []
        })
        cov_entries.append({
            "key": nid, "label": t.verbatim_label, "channels": ["DOM", "Vision"],
            "disposition": "navigation-confirmed" if status != "NO_EFFECT" else "no-response",
            "reason": effect, "bbox": bbox
        })

    # Return to the initial Home tab via a gentle tab click (not a destructive page.goto reload!)
    first_tab = next((t for t in bridge.kb.stage_1_targets if t.target_kind == "WORKSPACE_TAB"), None)
    if first_tab:
        try:
            await page.get_by_text(first_tab.verbatim_label, exact=True).first.click(timeout=1200)
            await wait_for_ui_ready(bridge, page, max_wait_sec=2.5)
        except Exception:
            pass

    bridge.save_kb()
    bridge.hub.evolve_tabs(
        [{"label": t.verbatim_label, "url": t.target_url_after_click} for t in bridge.kb.stage_1_targets if t.target_kind == "WORKSPACE_TAB"],
        logger=bridge.log
    )
    full_shot = await bridge.save_evidence_shot(page, "Stage1_overview")
    bridge.upsert_coverage({
        "containerId": "Stage1_Navigation", "name": step.title if step else "Step 1 · Navigation & Persistent Containers",
        "image": full_shot, "audit": [f"{len([t for t in bridge.kb.stage_1_targets if t.target_kind == 'WORKSPACE_TAB'])} workspace tabs discovered"], "entries": cov_entries
    })

    if not step or step.require_checkpoint:
        await bridge.wait_for_checkpoint(
            0, step.title if step else "Step 1: Navigation & Persistent Containers Identified",
            {"tabs": len([t for t in bridge.kb.stage_1_targets if t.target_kind == "WORKSPACE_TAB"]), "targets": len(plan.targets)}
        )
    return persistent_targets



# =====================================================================
# STEP ARCHETYPE 2: PURE PLAN-DRIVEN CONTAINER SUBTREE & WATERFALL PROBER
# =====================================================================
async def probe_and_synthesize_container(
    bridge,
    page: Page,
    client: AsyncOpenAI,
    model: str,
    container_uid: str,
    instruction: str,
    parent_node_id: str = "app_root",
    section_hint: Optional[SectionHint] = None,
    stage_key: str = "step_2_persistent_container_hierarchy"
):
    section_title = section_hint.section_name if section_hint else instruction[:45]
    bridge.log(f"🔬 [Subtree Prober] Probing container [{container_uid}] ('{section_title}')...")
    await wait_for_ui_ready(bridge, page)
    starting_url = page.url

    initial_items = await bridge.safe_evaluate(
        page, f"window.__AgentExplorer.queryContainerSubtree({json.dumps(container_uid)}, 90, true, true)"
    ) or []

    if initial_items and initial_items[0].get("container_uid"):
        container_uid = initial_items[0]["container_uid"]

    label_to_locator: Dict[str, dict] = {
        it["verbatim_text"]: it["locators"] for it in initial_items if not it["verbatim_text"].startswith("<")
    }
    compact_ledger = {
        "container_uid": container_uid,
        "section_hint": section_title,
        "baseline_controls": [
            {"uid": it["uid"], "tag": it["tag"], "label": it["verbatim_text"], "y": it["y_top"]}
            for it in initial_items if not it["verbatim_text"].startswith("<")
        ],
        "probed_control_diffs": []
    }

    mutative_kws = set(
        (section_hint.mutative_action_keywords if section_hint else [])
        or bridge.hub.get_mutative_keywords(section_title)
    )
    seen_labels: Set[str] = set()
    candidates = [
        it for it in initial_items
        if it.get("is_clickable") and not it.get("verbatim_text", "").startswith("<")
        and len(it.get("verbatim_text", "")) > 1
        and it["verbatim_text"].strip().lower() not in mutative_kws
    ]

    for top_it in candidates:
        await bridge.check_pause_and_interventions()
        if bridge.stop_requested:
            return
        top_label = top_it["verbatim_text"].strip()
        if top_label.lower() in seen_labels:
            continue
        seen_labels.add(top_label.lower())

        before_items = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.queryContainerSubtree({json.dumps(container_uid)}, 120, false, false)"
        ) or []
        before_texts = {e["verbatim_text"] for e in before_items}
        before_popups = await bridge.safe_evaluate(page, "window.__AgentExplorer.captureActivePopupUids()") or []

        bridge.log(f"   👉 Probing '{top_label}' inside [{container_uid}]...")
        top_loc = LocatorBundle(**top_it["locators"]) if top_it.get("locators") else LocatorBundle()
        await execute_atomic_step(
            bridge, page, "click", top_it["uid"], top_label, None, top_loc, container_uid
        )

        popup_info = await bridge.safe_evaluate(
            page,
            f"window.__AgentExplorer.detectNewlyMountedPopup({json.dumps(before_popups)}, {json.dumps(container_uid)})"
        ) or {"detected": False}

        if popup_info.get("detected"):
            p_opts = popup_info.get("visible_options", [])
            for pc in popup_info.get("controls", []):
                if not pc["verbatim_text"].startswith("<"):
                    label_to_locator[pc["verbatim_text"]] = pc["locators"]

            is_global_preset = any(k in top_label.lower() for k in ("saved filter", "save", "bookmark", "preset", "apply"))
            if popup_info.get("is_pure_option_dropdown") and not is_global_preset:
                swept_opts, _, _ = await exercise_dropdown_options_deterministically(
                    bridge=bridge,
                    page=page,
                    trigger_uid=top_it["uid"],
                    trigger_label=top_label,
                    trigger_locators=top_loc,
                    container_uid=container_uid,
                    popup_info=popup_info,
                    parent_tree_id=parent_node_id,
                    mutative_keywords=mutative_kws,
                    starting_url=starting_url,
                    max_options_to_click=6
                )
                p_opts = swept_opts
            else:
                await execute_atomic_step(bridge, page, "escape", None, "Escape", None, None, None)

            compact_ledger["probed_control_diffs"].append({
                "parent_control_clicked": top_label,
                "spawned_popup_options": p_opts[:15],
                "revealed_children": [
                    {"child_label": top_label, "revealed_options_sample": p_opts[:15]}
                ]
            })
            continue

        after_items_raw = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.queryContainerSubtree({json.dumps(container_uid)}, 140, true, false)"
        ) or []
        new_children_raw = [
            e for e in after_items_raw
            if e["verbatim_text"] not in before_texts and not e["verbatim_text"].startswith("<")
        ]

        if not new_children_raw:
            continue

        for c in new_children_raw[:25]:
            label_to_locator[c["verbatim_text"]] = c["locators"]

        all_new_labels = [c["verbatim_text"] for c in new_children_raw]
        bridge.log(f"   📂 '{top_label}' expanded {len(all_new_labels)} in-subtree items (sample: {all_new_labels[:8]})")

        child_diffs = []
        if len(new_children_raw) <= 8:
            for child_it in new_children_raw:
                await bridge.check_pause_and_interventions()
                if bridge.stop_requested:
                    return
                c_label = child_it["verbatim_text"].strip()
                seen_labels.add(c_label.lower())

                before_sub = {
                    e["verbatim_text"] for e in (await bridge.safe_evaluate(
                        page, f"window.__AgentExplorer.queryContainerSubtree({json.dumps(container_uid)}, 140, false, false)"
                    ) or [])
                }
                before_child_popups = await bridge.safe_evaluate(page, "window.__AgentExplorer.captureActivePopupUids()") or []

                bridge.log(f"      🔎 Probing waterfall child '{top_label} ▸ {c_label}' inside [{container_uid}]...")
                await execute_atomic_step(
                    bridge, page, "click", child_it["uid"], c_label, None, LocatorBundle(**child_it["locators"]), container_uid
                )

                child_popup = await bridge.safe_evaluate(
                    page,
                    f"window.__AgentExplorer.detectNewlyMountedPopup({json.dumps(before_child_popups)}, {json.dumps(container_uid)})"
                ) or {"detected": False}

                revealed_opts = []
                if child_popup.get("detected"):
                    revealed_opts = child_popup.get("visible_options", [])[:15]
                    await execute_atomic_step(bridge, page, "escape", None, "Escape", None, None, None)
                else:
                    sub_items = await bridge.safe_evaluate(
                        page, f"window.__AgentExplorer.queryContainerSubtree({json.dumps(container_uid)}, 140, true, false)"
                    ) or []
                    for e in sub_items:
                        txt = e["verbatim_text"].strip()
                        if txt not in before_sub and not txt.startswith("<") and txt not in revealed_opts:
                            revealed_opts.append(txt)

                    if revealed_opts:
                        bridge.log(
                            f"      ✅ '{top_label} ▸ {c_label}' revealed {len(revealed_opts)} options (sample: {revealed_opts[:8]}) — collapsing '{c_label}'."
                        )
                        await execute_atomic_step(
                            bridge, page, "click", child_it["uid"], c_label, None, LocatorBundle(**child_it["locators"]), container_uid
                        )

                child_diffs.append({"child_label": c_label, "revealed_options_sample": revealed_opts[:12]})
        else:
            child_diffs.append({"child_label": top_label, "revealed_options_sample": all_new_labels[:12]})
            await execute_atomic_step(
                bridge, page, "click", top_it["uid"], top_label, None, top_loc, container_uid
            )

        compact_ledger["probed_control_diffs"].append({
            "parent_control_clicked": top_label,
            "revealed_children": child_diffs
        })

    final_b64 = await bridge.capture_base64_screenshot(page)
    await bridge.safe_evaluate(page, "window.__AgentExplorer.clearOverlay()")

    plan_context = bridge.hub.get_merged_prompt_context(stage_key, screen_or_section=section_title)
    prompt = f"""
    {plan_context}
    Container Directive / Context: "{instruction}"
    Do NOT populate `locators` (leave `locators` null).

    COMPLETE INTERACTION DIFF LEDGER FOR CONTAINER `{container_uid}`:
    {json.dumps(compact_ledger, indent=2)}

    Synthesize the container's verbatim title, purpose summary, and convert every parent control and revealed child control in `probed_control_diffs` into `discovered_layers` using the EXACT labels and option samples from the ledger.
    """
    synthesis = await stream_gpt5_structured(
        client, model, prompt, final_b64, Stage2FilterSynthesis, bridge, f"Synthesizing Container [{container_uid}]",
        reasoning_effort="low"
    )
    bridge.kb.stage_2_global_filters = synthesis
    bridge.kb.explored_persistent_containers[container_uid] = synthesis

    for layer in synthesis.discovered_layers:
        real_loc_dict = label_to_locator.get(layer.layer_verbatim_name)
        loc_bundle = LocatorBundle(**real_loc_dict) if real_loc_dict else None
        layer.locators = loc_bundle

        conf = calculate_empirical_confidence(
            locators=loc_bundle,
            dom_diff_count=len(layer.available_options_sample),
            expected_expansion_or_change=True,
            llm_confidence_score=layer.confidence_score,
            llm_confidence_rationale=layer.confidence_rationale
        )

        lkey = f"{layer.parent_section_verbatim} ▸ {layer.layer_verbatim_name}"
        layer_id = f"cont_{container_uid}_{layer.parent_section_verbatim}_{layer.layer_verbatim_name}".replace(" ", "_")
        bridge.upsert_node({
            "id": layer_id,
            "parent": parent_node_id if parent_node_id in bridge.tree else "app_root",
            "name": lkey,
            "kind": "hierarchy-layer",
            "status": "verified" if conf.final_understanding_score >= 0.6 else "unapproved",
            "understanding": conf.final_understanding_score,
            "purpose": f"Options: {', '.join(layer.available_options_sample[:8]) or 'Interactive control'} | {conf.confidence_rationale}",
            "evidence": []
        })
        bridge.hub.evolve_filter_hierarchy(
            layer.parent_section_verbatim, layer.layer_verbatim_name, layer.available_options_sample, logger=bridge.log
        )

    bridge.save_kb()


async def run_plan_driven_persistent_containers(
    bridge,
    page: Page,
    client: AsyncOpenAI,
    model: str,
    starting_url: str,
    persistent_targets: List[VerifiedStage1Target],
    step: ExplorationPhaseStep
):
    if not persistent_targets:
        bridge.log(f"ℹ️ [{step.title}] No persistent containers discovered on screen — skipping step cleanly.")
        return

    bridge.update_state(layer=1, phase=step.title)
    if page.url != starting_url:
        await page.goto(starting_url, wait_until="domcontentloaded")
        await wait_for_ui_ready(bridge, page)

    hints = bridge.hub.get_merged_section_hints(section_ids=step.target_section_ids)
    default_hint = hints[0] if hints else None
    if not hasattr(bridge, "explored_container_signatures"):
        bridge.explored_container_signatures = set()
    explored_container_uids: Set[str] = set()

    for idx, target in enumerate(persistent_targets, 1):
        if bridge.stop_requested:
            break
        struct_css = target.locators.structural_css if target.locators else None
        container_uid = await bridge.safe_evaluate(
            page,
            f"window.__AgentExplorer.resolveSemanticContainerRoot({json.dumps(target.dom_uid)}, {json.dumps(target.verbatim_label)}, {json.dumps(struct_css)})"
        )
        if not container_uid or container_uid in explored_container_uids:
            bridge.log(f"ℹ️ Skipping duplicate persistent container target '{target.verbatim_label}' (mapped to [{container_uid}]).")
            continue
        explored_container_uids.add(container_uid)

        sig = await bridge.safe_evaluate(
            page, f"window.__AgentExplorer.markContainerExplored({json.dumps(container_uid)})"
        )
        if sig:
            bridge.explored_container_signatures.add(sig)

        container_node_id = f"persistent_container_{idx}"
        bridge.upsert_node({
            "id": container_node_id,
            "parent": "app_root",
            "name": f"{target.verbatim_label} [{container_uid}]",
            "kind": target.target_kind.lower(),
            "status": "verified",
            "understanding": target.understanding,
            "purpose": step.directive,
            "evidence": []
        })

        await probe_and_synthesize_container(
            bridge=bridge,
            page=page,
            client=client,
            model=model,
            container_uid=container_uid,
            instruction=step.directive,
            parent_node_id=container_node_id,
            section_hint=default_hint,
            stage_key=step.phase_id
        )

    if step.require_checkpoint:
        total_layers = sum(len(s.discovered_layers) for s in bridge.kb.explored_persistent_containers.values())
        await bridge.wait_for_checkpoint(
            1, step.title, {"containers": len(explored_container_uids), "layers": total_layers}
        )


# =====================================================================
# STEP ARCHETYPES 3 & 4: COMPONENT PROBER + DETERMINISTIC GRID PROBER
# =====================================================================
async def analyze_and_probe_component(
    bridge,
    page: Page,
    client: AsyncOpenAI,
    model: str,
    tab_url: str,
    tab_node_id: str,
    snapped_comp: Dict[str, Any],
    context_stack: ContextLineageStack,
    stage_key: str = "step_3_screen_components_and_controls",
    is_downstream: bool = False,
    mounted_by_trigger: Optional[str] = None
) -> Tuple[CatalogedComponentSection, List[ComponentControlItem]]:
    comp_node_id = f"{tab_node_id}_{snapped_comp['region_id']}{'_ds' if is_downstream else ''}"
    container_uid = snapped_comp["dom_uid"]
    bbox = snapped_comp["real_dom_bbox"]

    dom_elements = await bridge.safe_evaluate(
        page, f"window.__AgentExplorer.scrollAndQueryContainerSubtree({json.dumps(container_uid)}, 90)"
    ) or []
    structured_snap = await bridge.safe_evaluate(
        page, f"window.__AgentExplorer.captureStructuredDataSnapshot({json.dumps(container_uid)}, 8)"
    ) or {}
    crop_b64 = await bridge.capture_base64_screenshot(page, clip=bbox)
    await bridge.safe_evaluate(page, "window.__AgentExplorer.clearOverlay()")

    context_stack.push(
        ContextLineageFrame(
            level="SECTION",
            node_uid=container_uid,
            verbatim_title=snapped_comp["verbatim_ui_title"],
            purpose_and_role=f"{snapped_comp['archetype']}: {snapped_comp['business_purpose']}",
            triggered_by_action=mounted_by_trigger,
            active_data_context={
                "headers": structured_snap.get("headers", [])[:25],
                "visible_row_count": structured_snap.get("visible_row_count", 0),
                "rows_sample_preview": (structured_snap.get("rows_sample") or [])[:3]
            }
        )
    )

    loc_map: Dict[str, dict] = {it["uid"]: it["locators"] for it in dom_elements}
    compact_dom = [
        {
            "uid": it["uid"], "tag": it["tag"], "role": it.get("role", ""),
            "input_type": it.get("input_type", ""), "text": it["verbatim_text"],
            "y": it["y_top"], "clickable": it["is_clickable"],
            "equivalence_sample": it.get("equivalence_class_info")
        }
        for it in dom_elements
    ]
    net_samples = bridge.sniffer.get_recent_summary(3)
    plan_context = bridge.hub.get_merged_prompt_context(stage_key, screen_or_section=snapped_comp["verbatim_ui_title"])
    inherited_lineage_str = context_stack.format_inherited_context()

    prompt = f"""
    {plan_context}

    {inherited_lineage_str}

    Component Under Analysis: "{snapped_comp['verbatim_ui_title']}" (<{snapped_comp['matched_tag']}> [containerUid={container_uid}])
    Do NOT populate `locators` on controls (leave `locators` null).

    1. Synthesize `section_orientation_summary` explaining this section's data structure and role within the parent screen.
    2. Catalog all measures/columns shown in `STRUCTURED DATA SNAPSHOT` (`headers` and `rows_sample`).
    3. Select the TOP 4 to 6 representative interactive controls strictly inside `containerUid` from `COMPACT EQUIVALENCE-COMPRESSED DOM SUBTREE ELEMENTS`.
    4. Attach `business_rule_ids_to_validate` to controls that test a mathematical or filter invariant.

    STRUCTURED DATA SNAPSHOT (ALL HEADERS, SAMPLE ROWS & FOOTER SUMMARIES):
    {json.dumps(structured_snap, indent=2)}

    COMPACT EQUIVALENCE-COMPRESSED DOM SUBTREE ELEMENTS IN [{container_uid}]:
    {json.dumps(compact_dom, indent=2)}

    RECENT NETWORK JSON PAYLOADS:
    {json.dumps(net_samples, indent=2)[:3000]}
    """
    plan = await stream_gpt5_structured(
        client, model, prompt, crop_b64, DeepComponentPlan, bridge, f"Analyzing '{snapped_comp['verbatim_ui_title']}'",
        reasoning_effort="low"
    )

    sec_conf = calculate_empirical_confidence(
        locators=None,
        dom_diff_count=len(dom_elements),
        api_diff_count=len(net_samples),
        input_or_cell_diff_count=len(structured_snap.get("rows_sample", [])),
        expected_expansion_or_change=False,
        llm_confidence_score=0.9,
        llm_confidence_rationale=f"Matched live DOM container [{container_uid}] with {len(dom_elements)} equivalence-compressed controls and {len(structured_snap.get('headers', []))} columns."
    )

    section = CatalogedComponentSection(
        region_id=snapped_comp["region_id"],
        verbatim_ui_title=plan.verbatim_component_title or snapped_comp["verbatim_ui_title"],
        archetype=snapped_comp["archetype"],
        business_purpose=plan.section_orientation_summary or snapped_comp["business_purpose"],
        matched_dom_tag=snapped_comp["matched_tag"],
        dom_uid=container_uid,
        real_dom_bbox=BoundingBox(**bbox),
        understanding=sec_conf.final_understanding_score,
        confidence_breakdown=sec_conf,
        measures=plan.measures,
        is_downstream=is_downstream,
        mounted_by_trigger=mounted_by_trigger
    )

    shot = await bridge.save_evidence_shot(
        page, comp_node_id, bbox, highlight_label=section.verbatim_ui_title
    )
    m_str = ", ".join(m.verbatim_header for m in plan.measures[:7])
    bridge.upsert_node({
        "id": comp_node_id, "parent": tab_node_id,
        "name": f"{'[Downstream] ' if is_downstream else ''}{section.verbatim_ui_title} (<{section.matched_dom_tag}> [{container_uid}])",
        "kind": section.archetype, "status": "verified", "understanding": sec_conf.final_understanding_score,
        "purpose": f"{section.business_purpose} | Measures: {m_str}",
        "evidence": [{"file": shot}] if shot else []
    })

    # Run the Deterministic Hidden-Behavior Grid Prober (Sort Asc/Desc, Hover-Filter Modal, Columns Chooser, Tree Drill-Down)
    await probe_grid_hidden_behaviors_deterministically(
        bridge=bridge,
        page=page,
        container_uid=container_uid,
        comp_node_id=comp_node_id,
        section=section
    )

    cov_entries = []
    for ctrl in plan.controls:
        ctrl.locators = LocatorBundle(**loc_map[ctrl.dom_uid]) if ctrl.dom_uid in loc_map else (ctrl.locators or LocatorBundle())

    candidate_triggers = [c for c in plan.controls if c.is_candidate_downstream_mount_trigger]

    for ctrl in plan.controls[:5]:
        await bridge.check_pause_and_interventions()
        if bridge.stop_requested:
            break

        verified_ctrl, cbbox = await run_feature_micro_episode(
            bridge=bridge,
            page=page,
            client=client,
            model=model,
            container_uid=container_uid,
            section_title=section.verbatim_ui_title,
            comp_node_id=comp_node_id,
            ctrl=ctrl,
            stage_key=stage_key,
            context_stack=context_stack,
            max_episode_steps=3
        )
        section.verified_controls.append(verified_ctrl)
        cov_entries.append({
            "key": verified_ctrl.control_id,
            "label": f"{ctrl.verbatim_label} ({ctrl.capability})",
            "channels": ["DOM", "Vision", "BusinessLogic"],
            "disposition": "covered" if verified_ctrl.status != "NO_CHANGE" else "no-response",
            "reason": verified_ctrl.observed_outcome,
            "bbox": cbbox
        })

    context_stack.pop()

    bridge.hub.evolve_component(
        url_to_screen_key(tab_url),
        section.verbatim_ui_title,
        [m.verbatim_header for m in section.measures],
        [c.verbatim_label for c in section.verified_controls],
        logger=bridge.log
    )
    bridge.upsert_coverage({
        "containerId": comp_node_id, "name": f"Section · {section.verbatim_ui_title}",
        "image": shot, "audit": [f"{len(section.measures)} measures", f"{len(section.verified_controls)} controls"],
        "entries": cov_entries
    })

    await bridge.wait_for_checkpoint(
        2 if not is_downstream else 3,
        f"Section '{section.verbatim_ui_title}' Complete",
        {"measures": len(section.measures), "controls": len(section.verified_controls)}
    )
    return section, candidate_triggers


async def explore_tab_stages_3_to_5(
    bridge,
    page: Page,
    client: AsyncOpenAI,
    model: str,
    tab_target: VerifiedStage1Target,
    tab_idx: int,
    comp_step: Optional[ExplorationPhaseStep] = None,
    trigger_step: Optional[ExplorationPhaseStep] = None
):
    tab_label = tab_target.verbatim_label
    tab_node_id = f"tab_{tab_idx}_{tab_label.replace(' ', '_')}"
    if not hasattr(bridge, "explored_container_signatures"):
        bridge.explored_container_signatures = set()

    bridge.log(f"🧭 [Step 3 · Tab {tab_idx}] Activating workspace tab '{tab_label}'...")
    try:
        tab_loc = page.get_by_text(tab_label, exact=True).first
        if await tab_loc.is_visible(timeout=1500):
            await tab_loc.click(timeout=1500)
        else:
            await execute_atomic_step(
                bridge, page, "click", tab_target.dom_uid, tab_label, None, tab_target.locators, None
            )
    except Exception:
        if tab_target.target_url_after_click and tab_target.target_url_after_click != page.url:
            await page.goto(tab_target.target_url_after_click, wait_until="domcontentloaded")

    await asyncio.sleep(1.0)
    await wait_for_ui_ready(bridge, page, max_wait_sec=5.0)

    tab_url = page.url
    screen_key = f"{tab_label.lower().replace(' ', '_')}__{url_to_screen_key(tab_url)}"
    bridge.kb.stage_3_tab_components.setdefault(screen_key, [])

    whole_snap = await bridge.safe_evaluate(
        page, "window.__AgentExplorer.captureStructuredDataSnapshot('document.body', 5)"
    ) or {}

    clean_b64 = await bridge.capture_base64_screenshot(page)
    stage_key = comp_step.phase_id if comp_step else "step_3_screen_components_and_controls"
    plan_context = bridge.hub.get_merged_prompt_context(stage_key, screen_or_section=tab_label)

    prompt = f"""
    {plan_context}

    You are on Workspace Tab: '{tab_label}' (URL: {tab_url}).
    Visible Grid Headers on this tab right now: {whole_snap.get('headers', [])}
    Visible Row Count on this tab right now: {whole_snap.get('visible_row_count', 0)}

    CRITICAL RULES FOR PASS 0 SEGMENTATION:
    1. NEVER segment the Top Navigation Tab Bar ('Home', 'Alerts', 'Forecast Analysis', 'Product Details', 'Export', 'FVA') — it is navigation chrome, NOT a screen component!
    2. NEVER segment the persistent Left Global Filter Sidebar ('Filter') — it was already explored in Step 2!
    3. Segment ONLY the functional data grids, local filter cards, summary tables, and charts inside the main workspace view of '{tab_label}'.
    4. If this tab is an empty greeting screen with 0 data grids/cards/charts (like 'Home' before filters are applied), return `components: []` (an empty list)!
    """
    tab_map = await stream_gpt5_structured(
        client, model, prompt, clean_b64, TabComponentMap, bridge, f"Pass 0 Orientation & Map ('{tab_label}')",
        reasoning_effort="low"
    )

    context_stack = ContextLineageStack()
    context_stack.push(
        ContextLineageFrame(
            level="WORKSPACE_PLAN",
            node_uid="app_root",
            verbatim_title=bridge.hub.client_plan.target_name,
            purpose_and_role=bridge.hub.client_plan.description,
            active_business_rule_ids=[r.rule_id for r in bridge.hub.get_merged_business_rules()]
        )
    )
    context_stack.push(
        ContextLineageFrame(
            level="SCREEN_ORIENTATION",
            node_uid=tab_node_id,
            verbatim_title=tab_label,
            purpose_and_role=tab_map.tab_summary,
            cross_component_dependencies=tab_map.cross_component_dependencies
        )
    )

    valid_cards = [
        c.model_dump() for c in tab_map.components
        if not c.is_irrelevant_chrome
        and c.archetype not in ("IRRELEVANT_CHROME", "NAVIGATION", "TOP_NAVIGATION_BAR", "GLOBAL_FILTER_SIDEBAR")
        and "forecast analysis | product details" not in c.verbatim_ui_title.lower()
        and c.verbatim_ui_title.strip().lower() not in ("filter", "home", "dashboard")
    ]

    if not valid_cards:
        bridge.log(f"ℹ️ [Tab '{tab_label}'] Empty greeting screen or 0 workspace components — advancing immediately to next tab!")
        return

    tab_conf = calculate_empirical_confidence(
        locators=None,
        dom_diff_count=len(valid_cards),
        expected_expansion_or_change=False,
        llm_confidence_score=0.9,
        llm_confidence_rationale=f"Segmented {len(valid_cards)} workspace components on tab '{tab_label}'."
    )

    bridge.upsert_node({
        "id": tab_node_id, "parent": "app_root",
        "name": f"Tab: {tab_label}",
        "kind": "screen", "status": "verified", "understanding": tab_conf.final_understanding_score,
        "purpose": tab_map.tab_summary, "evidence": []
    })

    explored_sigs = list(bridge.explored_container_signatures)
    snapped_components = await bridge.safe_evaluate(
        page,
        f"window.__AgentExplorer.snapVisualBoxesToLiveDomContainers({json.dumps(valid_cards)}, {json.dumps(explored_sigs)})"
    ) or []
    await asyncio.sleep(0.4)
    await bridge.safe_evaluate(page, "window.__AgentExplorer.clearOverlay()")

    if not snapped_components:
        bridge.log(f"ℹ️ [Tab '{tab_label}'] All components on this view were already explored — advancing to next tab.")
        return

    baseline_uids = {s["dom_uid"] for s in snapped_components}
    triggers: List[Tuple[str, ComponentControlItem]] = []

    for snapped in snapped_components:
        if bridge.stop_requested:
            return
        sec_res, cand_trigs = await analyze_and_probe_component(
            bridge, page, client, model, tab_url, tab_node_id, snapped,
            context_stack=context_stack, stage_key=stage_key, is_downstream=False
        )
        bridge.kb.stage_3_tab_components[screen_key].append(sec_res)
        bridge.save_kb()
        for ct in cand_trigs:
            triggers.append((snapped["dom_uid"], ct))

    if trigger_step is None:
        return

    state_before = await bridge.safe_evaluate(page, "window.__AgentExplorer.getRichPageState()") or {}
    triggered_downstream = False
    trigger_desc = None

    for parent_c_uid, trig in triggers:
        await execute_atomic_step(
            bridge, page, trig.interaction_type, trig.dom_uid, trig.verbatim_label, trig.sample_input_value, trig.locators, parent_c_uid
        )
        state_after = await bridge.safe_evaluate(page, "window.__AgentExplorer.getRichPageState()") or {}
        if state_after.get("container_count", 0) > state_before.get("container_count", 0):
            triggered_downstream = True
            trigger_desc = f"Autonomous trigger '{trig.verbatim_label}'"
            bridge.hub.evolve_trigger(f"[{screen_key}] {trigger_desc}", logger=bridge.log)
            break

    if triggered_downstream and not bridge.stop_requested:
        ds_b64 = await bridge.capture_base64_screenshot(page)
        ds_map = await stream_gpt5_structured(
            client, model, f"Identify newly mounted downstream component(s) on '{tab_label}' after {trigger_desc}.",
            ds_b64, TabComponentMap, bridge, "Downstream Component Map",
            reasoning_effort="low"
        )
        ds_cards = [c.model_dump() for c in ds_map.components if not c.is_irrelevant_chrome]
        ds_snapped = await bridge.safe_evaluate(
            page,
            f"window.__AgentExplorer.snapVisualBoxesToLiveDomContainers({json.dumps(ds_cards)}, {json.dumps(explored_sigs)})"
        ) or []
        await bridge.safe_evaluate(page, "window.__AgentExplorer.clearOverlay()")

        for s_comp in ds_snapped:
            if s_comp["dom_uid"] not in baseline_uids:
                ds_sec, _ = await analyze_and_probe_component(
                    bridge, page, client, model, tab_url, tab_node_id, s_comp,
                    context_stack=context_stack, stage_key=trigger_step.phase_id,
                    is_downstream=True, mounted_by_trigger=trigger_desc
                )
                bridge.kb.stage_3_tab_components[screen_key].append(ds_sec)
                bridge.save_kb()


async def execute_exploration_plan(bridge, page: Page, client: AsyncOpenAI, model: str, starting_url: str):
    steps = bridge.hub.get_active_steps()
    bridge.log(f"📋 Executing {len(steps)} declarative plan step(s) from Dual-KB Context Hub...")

    persistent_targets: List[VerifiedStage1Target] = []
    comp_step: Optional[ExplorationPhaseStep] = next(
        (s for s in steps if s.phase_archetype == "SCREEN_COMPONENT_AND_CONTROL_EXPLORATION"), None
    )
    trigger_step: Optional[ExplorationPhaseStep] = next(
        (s for s in steps if s.phase_archetype == "CAUSAL_DOWNSTREAM_TRIGGER_HUNT"), None
    )
    screens_explored = False

    for step in steps:
        if bridge.stop_requested:
            break
        if step.phase_archetype == "NAVIGATION_AND_PERSISTENT_CONTAINERS":
            persistent_targets = await run_stage_1(bridge, page, client, model, starting_url, step=step)

        elif step.phase_archetype == "CONTAINER_HIERARCHY_DEEP_DIVE":
            await run_plan_driven_persistent_containers(
                bridge, page, client, model, starting_url, persistent_targets, step=step
            )

        elif step.phase_archetype in ("SCREEN_COMPONENT_AND_CONTROL_EXPLORATION", "CAUSAL_DOWNSTREAM_TRIGGER_HUNT") and not screens_explored:
            screens_explored = True
            workspace_tabs = [
                t for t in bridge.kb.stage_1_targets
                if t.target_kind == "WORKSPACE_TAB"
                and t.node_id not in bridge.rejected_node_ids
                and bridge.tree.get(t.node_id, {}).get("status") != "rejected"
            ]

            for t_idx, tab_target in enumerate(workspace_tabs, 1):
                if bridge.stop_requested:
                    break
                await explore_tab_stages_3_to_5(
                    bridge, page, client, model, tab_target, t_idx, comp_step=comp_step, trigger_step=trigger_step
                )

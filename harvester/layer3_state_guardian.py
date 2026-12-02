import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ApplicationStateBookmark(BaseModel):
    url: str = ""
    card_uid: str = ""
    card_title: str = ""
    dom_snapshot: Dict[str, Any] = Field(default_factory=dict)


class AtomicActionReceipt(BaseModel):
    action_type: str = "CLICK"
    target_uid: str = ""
    target_label: str = ""
    hovered_tooltip: str = ""
    blast_radius_tier: str = "TIER_0_NO_OP"
    downloaded_filename: str = ""
    opened_new_tab_url: str = ""
    dom_delta: Dict[str, Any] = Field(default_factory=dict)
    restored_via: str = ""


class Layer3StateGuardian:
    """
    100% Feature-Blind Atomic Actuator & 5-Tier State Guardian.
    Executes single atomic browser actions (CLICK, RIGHT_CLICK, HOVER, TYPE, PRESS_ESCAPE),
    returns universal DOMDelta receipts, and restores state when requested.
    """

    def __init__(self, page: Any, engine_js_path: str = "harvester/layer3_dom_delta_engine.js"):
        self.page = page
        self.engine_js_path = Path(engine_js_path)
        self._engine_source = self.engine_js_path.read_text(encoding="utf-8")

    async def ensure_engine_injected(self) -> None:
        is_ready = await self.page.evaluate("() => Boolean(window.__DALayer3Engine)")
        if not is_ready:
            await self.page.evaluate(self._engine_source)

    async def discover_cards(self) -> List[Dict[str, Any]]:
        await self.ensure_engine_injected()
        return await self.page.evaluate("() => window.__DALayer3Engine.discoverComponentCards()")

    async def get_card_scene_graph(self, card_uid: str) -> Dict[str, Any]:
        await self.ensure_engine_injected()
        return await self.page.evaluate(
            "(uid) => window.__DALayer3Engine.discoverAtomicSceneGraph(uid)", card_uid
        )

    async def sweep_top_bar_tooltips(self, card_uid: str) -> Dict[str, str]:
        scene = await self.get_card_scene_graph(card_uid)
        top_controls = scene.get("regions", {}).get("TOP_BAR", [])
        tooltips: Dict[str, str] = {}
        for ctrl in top_controls:
            uid = ctrl.get("uid", "")
            bbox = await self._resolve_center(uid, ctrl.get("semantic_key", ""), card_uid)
            if not bbox:
                continue
            await self.page.mouse.move(bbox["cx"], bbox["cy"])
            await asyncio.sleep(0.16)
            tip = await self.page.evaluate(
                "() => window.__DALayer3Engine.inspectActiveHoverTooltip()"
            )
            if tip:
                tooltips[uid] = tip
        await self.page.mouse.move(10, 10)
        await asyncio.sleep(0.08)
        return tooltips

    async def capture_bookmark(self, card_uid: str, card_title: str = "") -> ApplicationStateBookmark:
        await self.ensure_engine_injected()
        snap = await self.page.evaluate(
            "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)", card_uid
        )
        return ApplicationStateBookmark(
            url=self.page.url,
            card_uid=card_uid,
            card_title=card_title,
            dom_snapshot=snap,
        )

    async def _resolve_center(
        self, uid: str, semantic_key: str = "", card_uid: str = ""
    ) -> Optional[Dict[str, int]]:
        await self.ensure_engine_injected()
        return await self.page.evaluate(
            "({uid, sem, cUid}) => window.__DALayer3Engine.resolveLiveElementCenter(uid, sem, cUid)",
            {"uid": uid, "sem": semantic_key, "cUid": card_uid},
        )

    async def execute_atomic_step(
        self,
        card_uid: str,
        action_type: str,
        target_uid: str = "",
        semantic_key: str = "",
        parent_hover_uid: str = "",
        input_text: str = "",
        auto_restore: bool = False,
    ) -> AtomicActionReceipt:
        """
        Executes a single atomic action (`CLICK`, `RIGHT_CLICK`, `HOVER`, `TYPE`, `PRESS_ESCAPE`)
        and computes the exact pre- vs. post-step DOMDelta.
        """
        bookmark = await self.capture_bookmark(card_uid)
        receipt = AtomicActionReceipt(action_type=action_type, target_uid=target_uid)

        downloaded_files: List[str] = []
        opened_tabs: List[Any] = []

        def _on_download(dl: Any) -> None:
            downloaded_files.append(dl.suggested_filename)

        def _on_popup(new_p: Any) -> None:
            opened_tabs.append(new_p)

        self.page.on("download", _on_download)
        self.page.context.on("page", _on_popup)

        try:
            if action_type == "PRESS_ESCAPE":
                await self.page.keyboard.press("Escape")
                await asyncio.sleep(0.25)
            else:
                if parent_hover_uid:
                    p_box = await self._resolve_center(parent_hover_uid, "", card_uid)
                    if p_box:
                        await self.page.mouse.move(p_box["cx"], p_box["cy"])
                        await asyncio.sleep(0.18)

                bbox = await self._resolve_center(target_uid, semantic_key, card_uid)
                if not bbox:
                    return receipt

                await self.page.mouse.move(bbox["cx"], bbox["cy"])
                await asyncio.sleep(0.15)
                receipt.hovered_tooltip = await self.page.evaluate(
                    "() => window.__DALayer3Engine.inspectActiveHoverTooltip()"
                )

                if action_type == "HOVER":
                    await asyncio.sleep(0.20)
                elif action_type == "CLICK":
                    await self.page.mouse.click(bbox["cx"], bbox["cy"])
                    await asyncio.sleep(0.42)
                elif action_type == "RIGHT_CLICK":
                    await self.page.mouse.click(bbox["cx"], bbox["cy"], button="right")
                    await asyncio.sleep(0.42)
                elif action_type == "TYPE":
                    await self.page.mouse.click(bbox["cx"], bbox["cy"])
                    await asyncio.sleep(0.10)
                    await self.page.keyboard.press("Control+A")
                    await self.page.keyboard.press("Backspace")
                    if input_text:
                        await self.page.keyboard.type(str(input_text), delay=25)
                    await asyncio.sleep(0.38)

                # Move mouse to neutral corner so hover tooltips don't pollute overlay diff
                await self.page.mouse.move(10, 10)
                await asyncio.sleep(0.10)

            if opened_tabs:
                popup = opened_tabs[-1]
                receipt.opened_new_tab_url = popup.url
                receipt.blast_radius_tier = "TIER_4_EXTERNAL_TAB_OPENED"
                await popup.close()
                return receipt

            if downloaded_files:
                receipt.downloaded_filename = downloaded_files[-1]

            await self.ensure_engine_injected()
            after_snap = await self.page.evaluate(
                "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)", card_uid
            )
            delta = await self.page.evaluate(
                "({b, a, cUid}) => window.__DALayer3Engine.diffDOMStates(b, a, cUid)",
                {"b": bookmark.dom_snapshot, "a": after_snap, "cUid": target_uid},
            )
            receipt.dom_delta = delta

            card_delta = delta.get("card_delta", {})
            if self.page.url != bookmark.url:
                receipt.blast_radius_tier = "TIER_3_NAVIGATION_CHANGE"
            elif card_delta.get("major_state_or_geometry_shift"):
                receipt.blast_radius_tier = "TIER_2_LOCAL_COMPONENT_MUTATION"
            elif delta.get("newly_revealed_overlay_count", 0) > 0 or receipt.downloaded_filename:
                receipt.blast_radius_tier = "TIER_1_EPHEMERAL_OVERLAY"
            else:
                receipt.blast_radius_tier = "TIER_0_NO_OP"

            if auto_restore:
                receipt.restored_via = await self.restore_to_bookmark(bookmark, receipt)

            return receipt
        finally:
            try:
                self.page.remove_listener("download", _on_download)
                self.page.context.remove_listener("page", _on_popup)
            except Exception:
                pass

    async def restore_to_bookmark(
        self, bookmark: ApplicationStateBookmark, receipt: AtomicActionReceipt
    ) -> str:
        tier = receipt.blast_radius_tier
        if tier == "TIER_0_NO_OP":
            return ""

        if tier == "TIER_3_NAVIGATION_CHANGE":
            await self.page.goto(bookmark.url, wait_until="domcontentloaded")
            await asyncio.sleep(1.5)
            return "URL_BOOKMARK_NAVIGATION"

        card_delta = receipt.dom_delta.get("card_delta", {})
        restorers = card_delta.get("restorer_candidates", [])

        # Priority 1: Self-toggle or replacement restorer in TOP_BAR (e.g. Fullscreen close, Multi-Select off)
        if restorers:
            cand = restorers[0]
            r_box = await self._resolve_center(cand.get("uid", ""), "", bookmark.card_uid)
            if not r_box and cand.get("bbox"):
                r_box = cand["bbox"]
            if r_box:
                await self.page.mouse.click(r_box["cx"], r_box["cy"])
                await asyncio.sleep(0.40)
                await self.page.mouse.move(10, 10)
                return f"{cand.get('label', '')} ({cand.get('reason', '')})"

        # Priority 2: Dismiss any floating overlay via Escape + neutral click
        if receipt.dom_delta.get("active_overlay_controls"):
            await self.page.keyboard.press("Escape")
            await asyncio.sleep(0.22)
            # Check if overlay still open; if so, click neutral top-left coordinate
            await self.ensure_engine_injected()
            snap_check = await self.page.evaluate(
                "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)", bookmark.card_uid
            )
            if snap_check.get("overlay_controls_map"):
                await self.page.mouse.click(15, 15)
                await asyncio.sleep(0.22)
            return "ESCAPE_OVERLAY_DISMISS"

        return ""



# # FILE: harvester/layer3_state_guardian.py
# import asyncio
# from pathlib import Path
# from typing import Any, Dict, List, Optional
# from pydantic import BaseModel, Field


# class ApplicationStateBookmark(BaseModel):
#     url: str = ""
#     active_tab_label: str = ""
#     card_uid: str = ""
#     card_title: str = ""
#     dom_snapshot: Dict[str, Any] = Field(default_factory=dict)


# class AtomicActionReceipt(BaseModel):
#     action_type: str = "CLICK"
#     target_uid: str = ""
#     target_label: str = ""
#     hovered_tooltip: str = ""
#     blast_radius_tier: str = "TIER_0_NO_OP"
#     downloaded_filename: str = ""
#     opened_new_tab_url: str = ""
#     dom_delta: Dict[str, Any] = Field(default_factory=dict)
#     restored_via: str = ""


# class Layer3StateGuardian:
#     """
#     100% Feature-Blind Atomic Actuator, Peer-Relative Tab Coordinator,
#     Exact Origin-Tab Recovery Guardian, and Layer-1 Reachability Self-Healer (v11.0).
#     """

#     def __init__(
#         self,
#         page: Any,
#         known_tabs: Optional[List[str]] = None,
#         engine_js_path: str = "harvester/layer3_dom_delta_engine.js",
#     ):
#         self.page = page
#         self.known_tabs: List[str] = known_tabs or []
#         self.engine_js_path = Path(engine_js_path)
#         self._engine_source = self.engine_js_path.read_text(encoding="utf-8")

#     async def wait_for_navigation_stability(self, settle_seconds: float = 0.6) -> None:
#         for _ in range(5):
#             url_before = self.page.url
#             try:
#                 await self.page.wait_for_load_state("domcontentloaded", timeout=5000)
#             except Exception:
#                 pass
#             await asyncio.sleep(settle_seconds)
#             if self.page.url == url_before:
#                 break

#     async def safe_evaluate(
#         self, expression: str, arg: Any = None, retries: int = 4
#     ) -> Any:
#         last_err: Optional[Exception] = None
#         for attempt in range(retries):
#             try:
#                 if arg is None:
#                     return await self.page.evaluate(expression)
#                 return await self.page.evaluate(expression, arg)
#             except Exception as err:
#                 last_err = err
#                 msg = str(err).lower()
#                 if (
#                     "execution context was destroyed" in msg
#                     or "navigation" in msg
#                     or "target closed" in msg
#                 ):
#                     await self.wait_for_navigation_stability(
#                         settle_seconds=0.8 + 0.4 * attempt
#                     )
#                     try:
#                         await self.page.evaluate(self._engine_source)
#                     except Exception:
#                         pass
#                     continue
#                 raise
#         raise RuntimeError(
#             f"safe_evaluate failed after {retries} attempts: {last_err}"
#         )

#     async def ensure_engine_injected(self) -> None:
#         is_ready = await self.safe_evaluate("() => Boolean(window.__DALayer3Engine)")
#         if not is_ready:
#             await self.safe_evaluate(self._engine_source)

#     async def discover_workspace_tabs(self) -> List[Dict[str, Any]]:
#         await self.ensure_engine_injected()
#         nav_info = await self.safe_evaluate(
#             "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#             self.known_tabs,
#         )
#         return nav_info.get("tabs", [])

#     async def get_active_workspace_tab(self) -> str:
#         tabs = await self.discover_workspace_tabs()
#         for t in tabs:
#             if t.get("is_active"):
#                 return t.get("label", "")
#         return ""

#     async def switch_to_workspace_tab(self, target_tab_label: str) -> bool:
#         """
#         Switches the workspace to `target_tab_label` using peer-clustered DOM tab items
#         (and Playwright text locator fallback if needed) without URL tabIndex assumptions.
#         """
#         await self.ensure_engine_injected()
#         await self.enforce_clean_card_state()
#         await self.safe_evaluate("() => window.scrollTo(0, 0)")
#         await asyncio.sleep(0.25)

#         target_norm = target_tab_label.lower().strip()

#         for attempt in range(3):
#             tabs = await self.discover_workspace_tabs()
#             current_active = next(
#                 (t.get("label", "") for t in tabs if t.get("is_active")), ""
#             )
#             if current_active.lower().strip() == target_norm:
#                 await self._collapse_global_filter_if_open()
#                 return True

#             match = next(
#                 (
#                     t
#                     for t in tabs
#                     if t.get("label", "").lower().strip() == target_norm
#                 ),
#                 None,
#             ) or next(
#                 (
#                     t
#                     for t in tabs
#                     if target_norm in t.get("label", "").lower().strip()
#                 ),
#                 None,
#             )

#             if match and match.get("bbox"):
#                 box = match["bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#             else:
#                 try:
#                     loc = self.page.get_by_text(target_tab_label, exact=True).first
#                     await loc.click(timeout=3000)
#                 except Exception:
#                     return False

#             await asyncio.sleep(1.50 + 0.30 * attempt)
#             await self.wait_for_navigation_stability(settle_seconds=0.6)

#             tabs_after = await self.discover_workspace_tabs()
#             active_after = next(
#                 (t.get("label", "") for t in tabs_after if t.get("is_active")), ""
#             )
#             if active_after.lower().strip() == target_norm:
#                 await self._collapse_global_filter_if_open()
#                 return True

#         await self._collapse_global_filter_if_open()
#         return True

#     async def _collapse_global_filter_if_open(self) -> None:
#         gf_state = await self.safe_evaluate(
#             "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#             self.known_tabs,
#         )
#         if gf_state.get("global_filter_expanded"):
#             toggle = gf_state.get("global_filter_toggle")
#             if toggle and toggle.get("bbox"):
#                 await self.page.mouse.click(
#                     toggle["bbox"]["cx"], toggle["bbox"]["cy"]
#                 )
#                 await asyncio.sleep(0.55)

#     async def scroll_grid_horizontally(
#         self, card_uid: str, direction: str = "LEFT_ORIGIN", pixel_offset: int = 0
#     ) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         res = await self.safe_evaluate(
#             "({uid, dir, px}) => window.__DALayer3Engine.scrollGridHorizontally(uid, dir, px)",
#             {"uid": card_uid, "dir": direction, "px": pixel_offset},
#         )
#         await asyncio.sleep(0.25)
#         return res

#     async def classify_grid_and_find_anchor(self, card_uid: str) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "(uid) => window.__DALayer3Engine.classifyGridArchetypeAndAnchor(uid)",
#             card_uid,
#         )

#     async def inspect_context_menu(self) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "() => window.__DALayer3Engine.inspectOpenContextMenu()"
#         )

#     async def reset_and_collapse_global_filters(self) -> List[str]:
#         await self.ensure_engine_injected()
#         recovery_log: List[str] = []

#         gf_info = await self.safe_evaluate(
#             "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#             self.known_tabs,
#         )
#         opened_toggle_bbox = None
#         if not gf_info.get("global_filter_expanded"):
#             for toggle_cand in gf_info.get("global_filter_toggles", []):
#                 t_box = toggle_cand.get("bbox")
#                 if not t_box:
#                     continue
#                 await self.page.mouse.click(t_box["cx"], t_box["cy"])
#                 await asyncio.sleep(0.80)
#                 gf_check = await self.safe_evaluate(
#                     "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#                     self.known_tabs,
#                 )
#                 if gf_check.get("global_filter_expanded"):
#                     gf_info = gf_check
#                     opened_toggle_bbox = t_box
#                     recovery_log.append(
#                         f"OPENED_GLOBAL_FILTERS('{toggle_cand.get('label', '')}')"
#                     )
#                     break

#         reset_btn = gf_info.get("global_filter_reset_btn")
#         if reset_btn and reset_btn.get("bbox"):
#             r_box = reset_btn["bbox"]
#             await self.page.mouse.click(r_box["cx"], r_box["cy"])
#             await asyncio.sleep(0.85)
#             recovery_log.append(
#                 f"CLICKED_GLOBAL_FILTER_RESET('{reset_btn.get('label', 'Reset')}')"
#             )

#             gf_after_reset = await self.safe_evaluate(
#                 "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#                 self.known_tabs,
#             )
#             apply_btn = gf_after_reset.get(
#                 "global_filter_apply_btn"
#             ) or gf_after_reset.get("global_filter_reapply_btn")
#             if apply_btn and apply_btn.get("bbox") and not apply_btn.get("disabled"):
#                 a_box = apply_btn["bbox"]
#                 await self.page.mouse.click(a_box["cx"], a_box["cy"])
#                 await asyncio.sleep(1.50)
#                 recovery_log.append(
#                     f"CLICKED_GLOBAL_FILTER_APPLY('{apply_btn.get('label', 'Apply Filters')}')"
#                 )

#         gf_final = await self.safe_evaluate(
#             "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#             self.known_tabs,
#         )
#         if gf_final.get("global_filter_expanded"):
#             collapse_box = opened_toggle_bbox or (
#                 gf_final.get("global_filter_toggle", {}) or {}
#             ).get("bbox")
#             if collapse_box:
#                 await self.page.mouse.click(
#                     collapse_box["cx"], collapse_box["cy"]
#                 )
#                 await asyncio.sleep(0.60)
#                 recovery_log.append("COLLAPSED_GLOBAL_FILTERS")

#         return recovery_log

#     async def recover_from_drill_across_and_reset_global_filters(
#         self, origin_tab_label: str, origin_url: str, target_card_title: str
#     ) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         recovery_log: List[str] = []

#         switched_back = await self.switch_to_workspace_tab(origin_tab_label)
#         if switched_back:
#             recovery_log.append(f"CLICKED_ORIGIN_TAB('{origin_tab_label}')")
#         elif self.page.url != origin_url and origin_url:
#             await self.page.goto(origin_url, wait_until="domcontentloaded")
#             await self.wait_for_navigation_stability(settle_seconds=1.2)
#             recovery_log.append("RESTORED_ORIGIN_URL")

#         gf_steps = await self.reset_and_collapse_global_filters()
#         recovery_log.extend(gf_steps)

#         cards = await self.discover_cards()
#         rebound_card_uid = ""
#         for c in cards:
#             if (
#                 c.get("title", "").lower() == target_card_title.lower()
#                 or target_card_title.lower() in c.get("title", "").lower()
#             ):
#                 rebound_card_uid = c["card_uid"]
#                 break
#         if not rebound_card_uid and cards:
#             grid_cards = [c for c in cards if c.get("has_grid")]
#             if grid_cards:
#                 rebound_card_uid = grid_cards[0]["card_uid"]

#         return {
#             "recovery_steps": recovery_log,
#             "rebound_card_uid": rebound_card_uid,
#         }

#     async def ensure_driver_card_selection_committed(
#         self, card_uid: str
#     ) -> List[str]:
#         await self.ensure_engine_injected()
#         actions: List[str] = []
#         arch = await self.classify_grid_and_find_anchor(card_uid)
#         if arch.get("row_selector_bbox") and not arch.get("row_selector_checked"):
#             s_box = arch["row_selector_bbox"]
#             await self.page.mouse.click(s_box["cx"], s_box["cy"])
#             await asyncio.sleep(0.65)
#             actions.append("RECHECKED_DRIVER_ROW_0")
#             arch = await self.classify_grid_and_find_anchor(card_uid)

#         if arch.get("card_apply_bbox") and not arch.get("card_apply_disabled"):
#             a_box = arch["card_apply_bbox"]
#             await self.page.mouse.click(a_box["cx"], a_box["cy"])
#             await asyncio.sleep(1.40)
#             actions.append("CLICKED_DRIVER_CARD_APPLY")

#         return actions

#     async def enforce_clean_card_state(
#         self, card_uid: str = "", keep_unfolded: bool = False
#     ) -> List[str]:
#         await self.ensure_engine_injected()
#         cleanup_actions: List[str] = []

#         for _ in range(3):
#             state = await self.safe_evaluate(
#                 "(uid) => window.__DALayer3Engine.inspectResidualOpenStates(uid)",
#                 card_uid,
#             )
#             acted = False

#             if state.get("fullscreen_active") and state.get("fullscreen_close_bbox"):
#                 box = state["fullscreen_close_bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#                 await asyncio.sleep(0.45)
#                 cleanup_actions.append("EXITED_FULLSCREEN")
#                 acted = True

#             if state.get("columns_panel_open") and state.get("columns_toggle_bbox"):
#                 box = state["columns_toggle_bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#                 await asyncio.sleep(0.35)
#                 cleanup_actions.append("TOGGLED_COLUMNS_PANEL_CLOSED")
#                 acted = True

#             if state.get("multi_select_active") and state.get("multi_select_bbox"):
#                 box = state["multi_select_bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#                 await asyncio.sleep(0.35)
#                 cleanup_actions.append("TOGGLED_MULTI_SELECT_OFF")
#                 acted = True

#             if keep_unfolded and state.get("collapsed_show_trigger_bbox"):
#                 box = state["collapsed_show_trigger_bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#                 await asyncio.sleep(0.75)
#                 cleanup_actions.append("RE_UNFOLDED_COLLAPSED_CARD")
#                 acted = True

#             if state.get("open_popup_count", 0) > 0:
#                 await self.page.keyboard.press("Escape")
#                 await asyncio.sleep(0.20)
#                 await self.page.mouse.click(12, 12)
#                 await asyncio.sleep(0.20)
#                 cleanup_actions.append("DISMISSED_FLOATING_POPUP")
#                 acted = True

#             if not acted:
#                 break

#         await self.page.mouse.move(10, 10)
#         return cleanup_actions

#     async def inspect_filter_modal(self) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "() => window.__DALayer3Engine.inspectOpenFilterModal()"
#         )

#     async def discover_cards(self) -> List[Dict[str, Any]]:
#         await self.ensure_engine_injected()
#         await self.enforce_clean_card_state()
#         return await self.safe_evaluate(
#             "() => window.__DALayer3Engine.discoverComponentCards()"
#         )

#     async def get_card_scene_graph(self, card_uid: str) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "(uid) => window.__DALayer3Engine.discoverAtomicSceneGraph(uid)", card_uid
#         )

#     async def sweep_top_bar_tooltips(self, card_uid: str) -> Dict[str, str]:
#         scene = await self.get_card_scene_graph(card_uid)
#         top_controls = scene.get("regions", {}).get("TOP_BAR", [])
#         tooltips: Dict[str, str] = {}
#         for ctrl in top_controls:
#             uid = ctrl.get("uid", "")
#             bbox = await self._resolve_center(
#                 uid, ctrl.get("semantic_key", ""), card_uid
#             )
#             if not bbox:
#                 continue
#             await self.page.mouse.move(bbox["cx"], bbox["cy"])
#             await asyncio.sleep(0.16)
#             tip = await self.safe_evaluate(
#                 "() => window.__DALayer3Engine.inspectActiveHoverTooltip()"
#             )
#             if tip:
#                 tooltips[uid] = tip
#         await self.page.mouse.move(10, 10)
#         await asyncio.sleep(0.08)
#         return tooltips

#     async def capture_bookmark(
#         self, card_uid: str, card_title: str = "", explicit_tab: str = ""
#     ) -> ApplicationStateBookmark:
#         await self.ensure_engine_injected()
#         active_tab = explicit_tab or await self.get_active_workspace_tab()
#         snap = await self.safe_evaluate(
#             "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)", card_uid
#         )
#         return ApplicationStateBookmark(
#             url=self.page.url,
#             active_tab_label=active_tab,
#             card_uid=card_uid,
#             card_title=card_title,
#             dom_snapshot=snap,
#         )

#     async def _resolve_center(
#         self, uid: str, semantic_key: str = "", card_uid: str = ""
#     ) -> Optional[Dict[str, int]]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "({uid, sem, cUid}) => window.__DALayer3Engine.resolveLiveElementCenter(uid, sem, cUid)",
#             {"uid": uid, "sem": semantic_key, "cUid": card_uid},
#         )

#     async def execute_atomic_step(
#         self,
#         card_uid: str,
#         action_type: str,
#         target_uid: str = "",
#         semantic_key: str = "",
#         parent_hover_uid: str = "",
#         input_text: str = "",
#         auto_restore: bool = False,
#         wait_after_ms: int = 450,
#     ) -> AtomicActionReceipt:
#         bookmark = await self.capture_bookmark(card_uid)
#         receipt = AtomicActionReceipt(action_type=action_type, target_uid=target_uid)

#         downloaded_files: List[str] = []
#         opened_tabs: List[Any] = []

#         def _on_download(dl: Any) -> None:
#             downloaded_files.append(dl.suggested_filename)

#         def _on_popup(new_p: Any) -> None:
#             opened_tabs.append(new_p)

#         self.page.on("download", _on_download)
#         self.page.context.on("page", _on_popup)

#         try:
#             if action_type == "PRESS_ESCAPE":
#                 await self.page.keyboard.press("Escape")
#                 await asyncio.sleep(0.25)
#             else:
#                 if parent_hover_uid:
#                     p_box = await self._resolve_center(parent_hover_uid, "", card_uid)
#                     if p_box:
#                         await self.page.mouse.move(p_box["cx"], p_box["cy"])
#                         await asyncio.sleep(0.24)

#                 bbox = await self._resolve_center(target_uid, semantic_key, card_uid)
#                 if not bbox:
#                     return receipt

#                 await self.page.mouse.move(bbox["cx"], bbox["cy"])
#                 await asyncio.sleep(0.15)
#                 receipt.hovered_tooltip = await self.safe_evaluate(
#                     "() => window.__DALayer3Engine.inspectActiveHoverTooltip()"
#                 )

#                 if action_type == "HOVER":
#                     await asyncio.sleep(0.24)
#                 elif action_type == "CLICK":
#                     await self.page.mouse.click(bbox["cx"], bbox["cy"])
#                     await asyncio.sleep(wait_after_ms / 1000.0)
#                 elif action_type == "RIGHT_CLICK":
#                     await self.page.mouse.click(
#                         bbox["cx"], bbox["cy"], button="right"
#                     )
#                     await asyncio.sleep(wait_after_ms / 1000.0)
#                 elif action_type == "TYPE":
#                     await self.page.mouse.click(bbox["cx"], bbox["cy"])
#                     await asyncio.sleep(0.10)
#                     await self.page.keyboard.press("Control+A")
#                     await self.page.keyboard.press("Backspace")
#                     if input_text:
#                         await self.page.keyboard.type(str(input_text), delay=25)
#                     await self.safe_evaluate(
#                         """(uid) => {
#                             const el = document.querySelector(`[data-seal-uid="${uid}"]`);
#                             if (el) {
#                                 el.dispatchEvent(new Event('input', { bubbles: true }));
#                                 el.dispatchEvent(new Event('change', { bubbles: true }));
#                             }
#                         }""",
#                         target_uid,
#                     )
#                     await asyncio.sleep(0.42)

#                 await self.page.mouse.move(10, 10)
#                 await asyncio.sleep(0.12)

#             if opened_tabs:
#                 popup = opened_tabs[-1]
#                 receipt.opened_new_tab_url = popup.url
#                 receipt.blast_radius_tier = "TIER_4_EXTERNAL_TAB_OPENED"
#                 await popup.close()
#                 return receipt

#             if downloaded_files:
#                 receipt.downloaded_filename = downloaded_files[-1]

#             await self.ensure_engine_injected()
#             after_snap = await self.safe_evaluate(
#                 "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)", card_uid
#             )
#             delta = await self.safe_evaluate(
#                 "({b, a, cUid}) => window.__DALayer3Engine.diffDOMStates(b, a, cUid)",
#                 {"b": bookmark.dom_snapshot, "a": after_snap, "cUid": target_uid},
#             )
#             receipt.dom_delta = delta

#             card_delta = delta.get("card_delta", {})
#             if self.page.url != bookmark.url:
#                 receipt.blast_radius_tier = "TIER_3_NAVIGATION_CHANGE"
#             elif card_delta.get("major_state_or_geometry_shift"):
#                 receipt.blast_radius_tier = "TIER_2_LOCAL_COMPONENT_MUTATION"
#             elif (
#                 delta.get("newly_revealed_overlay_count", 0) > 0
#                 or receipt.downloaded_filename
#             ):
#                 receipt.blast_radius_tier = "TIER_1_EPHEMERAL_OVERLAY"
#             else:
#                 receipt.blast_radius_tier = "TIER_0_NO_OP"

#             if auto_restore:
#                 receipt.restored_via = await self.restore_to_bookmark(bookmark, receipt)

#             return receipt
#         finally:
#             try:
#                 self.page.remove_listener("download", _on_download)
#                 self.page.context.remove_listener("page", _on_popup)
#             except Exception:
#                 pass

#     async def restore_to_bookmark(
#         self, bookmark: ApplicationStateBookmark, receipt: AtomicActionReceipt
#     ) -> str:
#         tier = receipt.blast_radius_tier
#         if tier == "TIER_3_NAVIGATION_CHANGE":
#             await self.page.goto(bookmark.url, wait_until="domcontentloaded")
#             await self.wait_for_navigation_stability(settle_seconds=1.2)
#             return "URL_BOOKMARK_NAVIGATION"

#         cleanups = await self.enforce_clean_card_state(
#             bookmark.card_uid, keep_unfolded=True
#         )
#         if cleanups:
#             return "+".join(cleanups)

#         card_delta = receipt.dom_delta.get("card_delta", {})
#         restorers = card_delta.get("restorer_candidates", [])
#         if restorers:
#             cand = restorers[0]
#             r_box = await self._resolve_center(
#                 cand.get("uid", ""), "", bookmark.card_uid
#             )
#             if not r_box and cand.get("bbox"):
#                 r_box = cand["bbox"]
#             if r_box:
#                 await self.page.mouse.click(r_box["cx"], r_box["cy"])
#                 await asyncio.sleep(0.40)
#                 await self.page.mouse.move(10, 10)
#                 return f"{cand.get('label', '')} ({cand.get('reason', '')})"

#         return ""




# FILE: harvester/layer3_state_guardian.py
# import asyncio
# from pathlib import Path
# from typing import Any, Dict, List, Optional
# from pydantic import BaseModel, Field


# class ApplicationStateBookmark(BaseModel):
#     url: str = ""
#     active_tab_label: str = ""
#     card_uid: str = ""
#     card_title: str = ""
#     dom_snapshot: Dict[str, Any] = Field(default_factory=dict)


# class AtomicActionReceipt(BaseModel):
#     action_type: str = "CLICK"
#     target_uid: str = ""
#     target_label: str = ""
#     hovered_tooltip: str = ""
#     blast_radius_tier: str = "TIER_0_NO_OP"
#     downloaded_filename: str = ""
#     opened_new_tab_url: str = ""
#     dom_delta: Dict[str, Any] = Field(default_factory=dict)
#     restored_via: str = ""


# class Layer3StateGuardian:
#     """
#     100% Feature-Blind Atomic Actuator, Peer-Relative Tab Coordinator,
#     Card-Header Accordion Protector, and Multi-Wave Layer-1 Self-Healer (v11.1).
#     """

#     def __init__(
#         self,
#         page: Any,
#         known_tabs: Optional[List[str]] = None,
#         engine_js_path: str = "harvester/layer3_dom_delta_engine.js",
#     ):
#         self.page = page
#         self.known_tabs: List[str] = known_tabs or []
#         self.engine_js_path = Path(engine_js_path)
#         self._engine_source = self.engine_js_path.read_text(encoding="utf-8")

#     async def wait_for_navigation_stability(self, settle_seconds: float = 0.6) -> None:
#         for _ in range(5):
#             url_before = self.page.url
#             try:
#                 await self.page.wait_for_load_state("domcontentloaded", timeout=5000)
#             except Exception:
#                 pass
#             await asyncio.sleep(settle_seconds)
#             if self.page.url == url_before:
#                 break

#     async def safe_evaluate(
#         self, expression: str, arg: Any = None, retries: int = 4
#     ) -> Any:
#         last_err: Optional[Exception] = None
#         for attempt in range(retries):
#             try:
#                 if arg is None:
#                     return await self.page.evaluate(expression)
#                 return await self.page.evaluate(expression, arg)
#             except Exception as err:
#                 last_err = err
#                 msg = str(err).lower()
#                 if (
#                     "execution context was destroyed" in msg
#                     or "navigation" in msg
#                     or "target closed" in msg
#                 ):
#                     await self.wait_for_navigation_stability(
#                         settle_seconds=0.8 + 0.4 * attempt
#                     )
#                     try:
#                         await self.page.evaluate(self._engine_source)
#                     except Exception:
#                         pass
#                     continue
#                 raise
#         raise RuntimeError(
#             f"safe_evaluate failed after {retries} attempts: {last_err}"
#         )

#     async def ensure_engine_injected(self) -> None:
#         is_ready = await self.safe_evaluate("() => Boolean(window.__DALayer3Engine)")
#         if not is_ready:
#             await self.safe_evaluate(self._engine_source)

#     async def discover_workspace_tabs(self) -> List[Dict[str, Any]]:
#         await self.ensure_engine_injected()
#         nav_info = await self.safe_evaluate(
#             "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#             self.known_tabs,
#         )
#         return nav_info.get("tabs", [])

#     async def get_active_workspace_tab(self) -> str:
#         tabs = await self.discover_workspace_tabs()
#         for t in tabs:
#             if t.get("is_active"):
#                 return t.get("label", "")
#         return ""

#     async def switch_to_workspace_tab(self, target_tab_label: str) -> bool:
#         await self.ensure_engine_injected()
#         await self.enforce_clean_card_state()
#         await self.safe_evaluate("() => window.scrollTo(0, 0)")
#         await asyncio.sleep(0.25)

#         target_norm = target_tab_label.lower().strip()

#         for attempt in range(3):
#             tabs = await self.discover_workspace_tabs()
#             current_active = next(
#                 (t.get("label", "") for t in tabs if t.get("is_active")), ""
#             )
#             if current_active.lower().strip() == target_norm:
#                 await self._collapse_global_filter_if_open()
#                 return True

#             match = next(
#                 (
#                     t
#                     for t in tabs
#                     if t.get("label", "").lower().strip() == target_norm
#                 ),
#                 None,
#             ) or next(
#                 (
#                     t
#                     for t in tabs
#                     if target_norm in t.get("label", "").lower().strip()
#                 ),
#                 None,
#             )

#             if match and match.get("bbox"):
#                 box = match["bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#             else:
#                 try:
#                     loc = self.page.get_by_text(target_tab_label, exact=True).first
#                     await loc.click(timeout=3000)
#                 except Exception:
#                     return False

#             await asyncio.sleep(1.50 + 0.30 * attempt)
#             await self.wait_for_navigation_stability(settle_seconds=0.6)

#             tabs_after = await self.discover_workspace_tabs()
#             active_after = next(
#                 (t.get("label", "") for t in tabs_after if t.get("is_active")), ""
#             )
#             if active_after.lower().strip() == target_norm:
#                 await self._collapse_global_filter_if_open()
#                 return True

#         await self._collapse_global_filter_if_open()
#         return True

#     async def _collapse_global_filter_if_open(self) -> None:
#         gf_state = await self.safe_evaluate(
#             "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#             self.known_tabs,
#         )
#         if gf_state.get("global_filter_expanded"):
#             toggle = gf_state.get("global_filter_toggle")
#             if toggle and toggle.get("bbox"):
#                 await self.page.mouse.click(
#                     toggle["bbox"]["cx"], toggle["bbox"]["cy"]
#                 )
#                 await asyncio.sleep(0.55)

#     async def scroll_grid_horizontally(
#         self, card_uid: str, direction: str = "LEFT_ORIGIN", pixel_offset: int = 0
#     ) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         res = await self.safe_evaluate(
#             "({uid, dir, px}) => window.__DALayer3Engine.scrollGridHorizontally(uid, dir, px)",
#             {"uid": card_uid, "dir": direction, "px": pixel_offset},
#         )
#         await asyncio.sleep(0.25)
#         return res

#     async def classify_grid_and_find_anchor(self, card_uid: str) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "(uid) => window.__DALayer3Engine.classifyGridArchetypeAndAnchor(uid)",
#             card_uid,
#         )

#     async def find_promo_flag_in_card(self, card_uid: str) -> Optional[Dict[str, Any]]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "(uid) => window.__DALayer3Engine.findPromoFlagTargetInCard(uid)",
#             card_uid,
#         )

#     async def inspect_context_menu(self) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "() => window.__DALayer3Engine.inspectOpenContextMenu()"
#         )

#     async def reset_and_collapse_global_filters(self) -> List[str]:
#         await self.ensure_engine_injected()
#         recovery_log: List[str] = []

#         gf_info = await self.safe_evaluate(
#             "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#             self.known_tabs,
#         )
#         opened_toggle_bbox = None
#         if not gf_info.get("global_filter_expanded"):
#             for toggle_cand in gf_info.get("global_filter_toggles", []):
#                 t_box = toggle_cand.get("bbox")
#                 if not t_box:
#                     continue
#                 await self.page.mouse.click(t_box["cx"], t_box["cy"])
#                 await asyncio.sleep(0.80)
#                 gf_check = await self.safe_evaluate(
#                     "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#                     self.known_tabs,
#                 )
#                 if gf_check.get("global_filter_expanded"):
#                     gf_info = gf_check
#                     opened_toggle_bbox = t_box
#                     recovery_log.append(
#                         f"OPENED_GLOBAL_FILTERS('{toggle_cand.get('label', '')}')"
#                     )
#                     break

#         reset_btn = gf_info.get("global_filter_reset_btn")
#         if reset_btn and reset_btn.get("bbox"):
#             r_box = reset_btn["bbox"]
#             await self.page.mouse.click(r_box["cx"], r_box["cy"])
#             await asyncio.sleep(0.85)
#             recovery_log.append(
#                 f"CLICKED_GLOBAL_FILTER_RESET('{reset_btn.get('label', 'Reset')}')"
#             )

#             gf_after_reset = await self.safe_evaluate(
#                 "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#                 self.known_tabs,
#             )
#             apply_btn = gf_after_reset.get(
#                 "global_filter_apply_btn"
#             ) or gf_after_reset.get("global_filter_reapply_btn")
#             if apply_btn and apply_btn.get("bbox") and not apply_btn.get("disabled"):
#                 a_box = apply_btn["bbox"]
#                 await self.page.mouse.click(a_box["cx"], a_box["cy"])
#                 await asyncio.sleep(1.50)
#                 recovery_log.append(
#                     f"CLICKED_GLOBAL_FILTER_APPLY('{apply_btn.get('label', 'Apply Filters')}')"
#                 )

#         gf_final = await self.safe_evaluate(
#             "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
#             self.known_tabs,
#         )
#         if gf_final.get("global_filter_expanded"):
#             collapse_box = opened_toggle_bbox or (
#                 gf_final.get("global_filter_toggle", {}) or {}
#             ).get("bbox")
#             if collapse_box:
#                 await self.page.mouse.click(
#                     collapse_box["cx"], collapse_box["cy"]
#                 )
#                 await asyncio.sleep(0.60)
#                 recovery_log.append("COLLAPSED_GLOBAL_FILTERS")

#         return recovery_log

#     async def recover_from_drill_across_and_reset_global_filters(
#         self, origin_tab_label: str, origin_url: str, target_card_title: str
#     ) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         recovery_log: List[str] = []

#         switched_back = await self.switch_to_workspace_tab(origin_tab_label)
#         if switched_back:
#             recovery_log.append(f"CLICKED_ORIGIN_TAB('{origin_tab_label}')")
#         elif self.page.url != origin_url and origin_url:
#             await self.page.goto(origin_url, wait_until="domcontentloaded")
#             await self.wait_for_navigation_stability(settle_seconds=1.2)
#             recovery_log.append("RESTORED_ORIGIN_URL")

#         gf_steps = await self.reset_and_collapse_global_filters()
#         recovery_log.extend(gf_steps)

#         cards = await self.discover_cards()
#         rebound_card_uid = ""
#         for c in cards:
#             if (
#                 c.get("title", "").lower() == target_card_title.lower()
#                 or target_card_title.lower() in c.get("title", "").lower()
#             ):
#                 rebound_card_uid = c["card_uid"]
#                 break
#         if not rebound_card_uid and cards:
#             grid_cards = [c for c in cards if c.get("has_grid")]
#             if grid_cards:
#                 rebound_card_uid = grid_cards[0]["card_uid"]

#         return {
#             "recovery_steps": recovery_log,
#             "rebound_card_uid": rebound_card_uid,
#         }

#     async def ensure_driver_card_selection_committed(
#         self, card_uid: str
#     ) -> List[str]:
#         await self.ensure_engine_injected()
#         actions: List[str] = []
#         arch = await self.classify_grid_and_find_anchor(card_uid)
#         if arch.get("row_selector_bbox") and not arch.get("row_selector_checked"):
#             s_box = arch["row_selector_bbox"]
#             await self.page.mouse.click(s_box["cx"], s_box["cy"])
#             await asyncio.sleep(0.65)
#             actions.append("RECHECKED_DRIVER_ROW_0")
#             arch = await self.classify_grid_and_find_anchor(card_uid)

#         if arch.get("card_apply_bbox") and not arch.get("card_apply_disabled"):
#             a_box = arch["card_apply_bbox"]
#             await self.page.mouse.click(a_box["cx"], a_box["cy"])
#             await asyncio.sleep(1.40)
#             actions.append("CLICKED_DRIVER_CARD_APPLY")

#         return actions

#     async def enforce_clean_card_state(
#         self, card_uid: str = "", keep_unfolded: bool = True
#     ) -> List[str]:
#         """
#         Enforces a clean baseline card state and automatically re-unfolds the card
#         if any action accidentally collapsed the card body (`keep_unfolded=True`).
#         """
#         await self.ensure_engine_injected()
#         cleanup_actions: List[str] = []

#         for _ in range(3):
#             state = await self.safe_evaluate(
#                 "(uid) => window.__DALayer3Engine.inspectResidualOpenStates(uid)",
#                 card_uid,
#             )
#             acted = False

#             if state.get("fullscreen_active") and state.get("fullscreen_close_bbox"):
#                 box = state["fullscreen_close_bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#                 await asyncio.sleep(0.45)
#                 cleanup_actions.append("EXITED_FULLSCREEN")
#                 acted = True

#             if state.get("columns_panel_open") and state.get("columns_toggle_bbox"):
#                 box = state["columns_toggle_bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#                 await asyncio.sleep(0.35)
#                 cleanup_actions.append("TOGGLED_COLUMNS_PANEL_CLOSED")
#                 acted = True

#             if state.get("multi_select_active") and state.get("multi_select_bbox"):
#                 box = state["multi_select_bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#                 await asyncio.sleep(0.35)
#                 cleanup_actions.append("TOGGLED_MULTI_SELECT_OFF")
#                 acted = True

#             if (
#                 keep_unfolded
#                 and card_uid
#                 and state.get("collapsed_show_trigger_bbox")
#             ):
#                 box = state["collapsed_show_trigger_bbox"]
#                 await self.page.mouse.click(box["cx"], box["cy"])
#                 await asyncio.sleep(0.75)
#                 cleanup_actions.append("RE_UNFOLDED_COLLAPSED_CARD")
#                 acted = True

#             if state.get("open_popup_count", 0) > 0:
#                 await self.page.keyboard.press("Escape")
#                 await asyncio.sleep(0.20)
#                 await self.page.mouse.click(12, 12)
#                 await asyncio.sleep(0.20)
#                 cleanup_actions.append("DISMISSED_FLOATING_POPUP")
#                 acted = True

#             if not acted:
#                 break

#         await self.page.mouse.move(10, 10)
#         return cleanup_actions

#     async def inspect_filter_modal(self) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "() => window.__DALayer3Engine.inspectOpenFilterModal()"
#         )

#     async def discover_cards(self) -> List[Dict[str, Any]]:
#         await self.ensure_engine_injected()
#         await self.enforce_clean_card_state(keep_unfolded=False)
#         return await self.safe_evaluate(
#             "() => window.__DALayer3Engine.discoverComponentCards()"
#         )

#     async def get_card_scene_graph(self, card_uid: str) -> Dict[str, Any]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "(uid) => window.__DALayer3Engine.discoverAtomicSceneGraph(uid)", card_uid
#         )

#     async def sweep_top_bar_tooltips(self, card_uid: str) -> Dict[str, str]:
#         scene = await self.get_card_scene_graph(card_uid)
#         top_controls = scene.get("regions", {}).get("TOP_BAR", [])
#         tooltips: Dict[str, str] = {}
#         for ctrl in top_controls:
#             if ctrl.get("sub_role") == "CARD_HEADER_ACCORDION_TOGGLE":
#                 continue
#             uid = ctrl.get("uid", "")
#             bbox = await self._resolve_center(
#                 uid, ctrl.get("semantic_key", ""), card_uid
#             )
#             if not bbox:
#                 continue
#             await self.page.mouse.move(bbox["cx"], bbox["cy"])
#             await asyncio.sleep(0.16)
#             tip = await self.safe_evaluate(
#                 "() => window.__DALayer3Engine.inspectActiveHoverTooltip()"
#             )
#             if tip:
#                 tooltips[uid] = tip
#         await self.page.mouse.move(10, 10)
#         await asyncio.sleep(0.08)
#         return tooltips

#     async def capture_bookmark(
#         self, card_uid: str, card_title: str = "", explicit_tab: str = ""
#     ) -> ApplicationStateBookmark:
#         await self.ensure_engine_injected()
#         active_tab = explicit_tab or await self.get_active_workspace_tab()
#         snap = await self.safe_evaluate(
#             "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)", card_uid
#         )
#         return ApplicationStateBookmark(
#             url=self.page.url,
#             active_tab_label=active_tab,
#             card_uid=card_uid,
#             card_title=card_title,
#             dom_snapshot=snap,
#         )

#     async def _resolve_center(
#         self, uid: str, semantic_key: str = "", card_uid: str = ""
#     ) -> Optional[Dict[str, int]]:
#         await self.ensure_engine_injected()
#         return await self.safe_evaluate(
#             "({uid, sem, cUid}) => window.__DALayer3Engine.resolveLiveElementCenter(uid, sem, cUid)",
#             {"uid": uid, "sem": semantic_key, "cUid": card_uid},
#         )

#     async def execute_atomic_step(
#         self,
#         card_uid: str,
#         action_type: str,
#         target_uid: str = "",
#         semantic_key: str = "",
#         parent_hover_uid: str = "",
#         input_text: str = "",
#         auto_restore: bool = False,
#         wait_after_ms: int = 450,
#     ) -> AtomicActionReceipt:
#         bookmark = await self.capture_bookmark(card_uid)
#         receipt = AtomicActionReceipt(action_type=action_type, target_uid=target_uid)

#         downloaded_files: List[str] = []
#         opened_tabs: List[Any] = []

#         def _on_download(dl: Any) -> None:
#             downloaded_files.append(dl.suggested_filename)

#         def _on_popup(new_p: Any) -> None:
#             opened_tabs.append(new_p)

#         self.page.on("download", _on_download)
#         self.page.context.on("page", _on_popup)

#         try:
#             if action_type == "PRESS_ESCAPE":
#                 await self.page.keyboard.press("Escape")
#                 await asyncio.sleep(0.25)
#             else:
#                 if parent_hover_uid:
#                     p_box = await self._resolve_center(parent_hover_uid, "", card_uid)
#                     if p_box:
#                         await self.page.mouse.move(p_box["cx"], p_box["cy"])
#                         await asyncio.sleep(0.24)

#                 bbox = await self._resolve_center(target_uid, semantic_key, card_uid)
#                 if not bbox:
#                     return receipt

#                 await self.page.mouse.move(bbox["cx"], bbox["cy"])
#                 await asyncio.sleep(0.15)
#                 receipt.hovered_tooltip = await self.safe_evaluate(
#                     "() => window.__DALayer3Engine.inspectActiveHoverTooltip()"
#                 )

#                 if action_type == "HOVER":
#                     await asyncio.sleep(0.24)
#                 elif action_type == "CLICK":
#                     await self.page.mouse.click(bbox["cx"], bbox["cy"])
#                     await asyncio.sleep(wait_after_ms / 1000.0)
#                 elif action_type == "RIGHT_CLICK":
#                     await self.page.mouse.click(
#                         bbox["cx"], bbox["cy"], button="right"
#                     )
#                     await asyncio.sleep(wait_after_ms / 1000.0)
#                 elif action_type == "TYPE":
#                     await self.page.mouse.click(bbox["cx"], bbox["cy"])
#                     await asyncio.sleep(0.10)
#                     await self.page.keyboard.press("Control+A")
#                     await self.page.keyboard.press("Backspace")
#                     if input_text:
#                         await self.page.keyboard.type(str(input_text), delay=25)
#                     await self.safe_evaluate(
#                         """(uid) => {
#                             const el = document.querySelector(`[data-seal-uid="${uid}"]`);
#                             if (el) {
#                                 el.dispatchEvent(new Event('input', { bubbles: true }));
#                                 el.dispatchEvent(new Event('change', { bubbles: true }));
#                             }
#                         }""",
#                         target_uid,
#                     )
#                     await asyncio.sleep(0.42)

#                 await self.page.mouse.move(10, 10)
#                 await asyncio.sleep(0.12)

#             if opened_tabs:
#                 popup = opened_tabs[-1]
#                 receipt.opened_new_tab_url = popup.url
#                 receipt.blast_radius_tier = "TIER_4_EXTERNAL_TAB_OPENED"
#                 await popup.close()
#                 return receipt

#             if downloaded_files:
#                 receipt.downloaded_filename = downloaded_files[-1]

#             await self.ensure_engine_injected()
#             after_snap = await self.safe_evaluate(
#                 "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)", card_uid
#             )
#             delta = await self.safe_evaluate(
#                 "({b, a, cUid}) => window.__DALayer3Engine.diffDOMStates(b, a, cUid)",
#                 {"b": bookmark.dom_snapshot, "a": after_snap, "cUid": target_uid},
#             )
#             receipt.dom_delta = delta

#             card_delta = delta.get("card_delta", {})
#             if self.page.url != bookmark.url:
#                 receipt.blast_radius_tier = "TIER_3_NAVIGATION_CHANGE"
#             elif card_delta.get("major_state_or_geometry_shift"):
#                 receipt.blast_radius_tier = "TIER_2_LOCAL_COMPONENT_MUTATION"
#             elif (
#                 delta.get("newly_revealed_overlay_count", 0) > 0
#                 or receipt.downloaded_filename
#             ):
#                 receipt.blast_radius_tier = "TIER_1_EPHEMERAL_OVERLAY"
#             else:
#                 receipt.blast_radius_tier = "TIER_0_NO_OP"

#             if auto_restore:
#                 receipt.restored_via = await self.restore_to_bookmark(bookmark, receipt)

#             return receipt
#         finally:
#             try:
#                 self.page.remove_listener("download", _on_download)
#                 self.page.context.remove_listener("page", _on_popup)
#             except Exception:
#                 pass

#     async def restore_to_bookmark(
#         self, bookmark: ApplicationStateBookmark, receipt: AtomicActionReceipt
#     ) -> str:
#         tier = receipt.blast_radius_tier
#         if tier == "TIER_3_NAVIGATION_CHANGE":
#             await self.page.goto(bookmark.url, wait_until="domcontentloaded")
#             await self.wait_for_navigation_stability(settle_seconds=1.2)
#             return "URL_BOOKMARK_NAVIGATION"

#         cleanups = await self.enforce_clean_card_state(
#             bookmark.card_uid, keep_unfolded=True
#         )
#         if cleanups:
#             return "+".join(cleanups)

#         card_delta = receipt.dom_delta.get("card_delta", {})
#         restorers = card_delta.get("restorer_candidates", [])
#         if restorers:
#             cand = restorers[0]
#             r_box = await self._resolve_center(
#                 cand.get("uid", ""), "", bookmark.card_uid
#             )
#             if not r_box and cand.get("bbox"):
#                 r_box = cand["bbox"]
#             if r_box:
#                 await self.page.mouse.click(r_box["cx"], r_box["cy"])
#                 await asyncio.sleep(0.40)
#                 await self.page.mouse.move(10, 10)
#                 return f"{cand.get('label', '')} ({cand.get('reason', '')})"

#         return ""





# FILE: harvester/layer3_state_guardian.py
import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ApplicationStateBookmark(BaseModel):
    url: str = ""
    active_tab_label: str = ""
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
    100% Feature-Blind Atomic Actuator, Peer-Relative Tab Coordinator,
    Card-Header Accordion Protector, and Multi-Wave Layer-1 Self-Healer (v11.2).
    """

    def __init__(
        self,
        page: Any,
        known_tabs: Optional[List[str]] = None,
        engine_js_path: str = "harvester/layer3_dom_delta_engine.js",
    ):
        self.page = page
        self.known_tabs: List[str] = known_tabs or []
        self.engine_js_path = Path(engine_js_path)
        self._engine_source = self.engine_js_path.read_text(encoding="utf-8")

    async def wait_for_navigation_stability(self, settle_seconds: float = 0.6) -> None:
        for _ in range(5):
            url_before = self.page.url
            try:
                await self.page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
            await asyncio.sleep(settle_seconds)
            if self.page.url == url_before:
                break

    async def safe_evaluate(
        self, expression: str, arg: Any = None, retries: int = 4
    ) -> Any:
        last_err: Optional[Exception] = None
        for attempt in range(retries):
            try:
                if arg is None:
                    return await self.page.evaluate(expression)
                return await self.page.evaluate(expression, arg)
            except Exception as err:
                last_err = err
                msg = str(err).lower()
                if (
                    "execution context was destroyed" in msg
                    or "navigation" in msg
                    or "target closed" in msg
                ):
                    await self.wait_for_navigation_stability(
                        settle_seconds=0.8 + 0.4 * attempt
                    )
                    try:
                        await self.page.evaluate(self._engine_source)
                    except Exception:
                        pass
                    continue
                raise
        raise RuntimeError(
            f"safe_evaluate failed after {retries} attempts: {last_err}"
        )

    async def ensure_engine_injected(self) -> None:
        is_ready = await self.safe_evaluate("() => Boolean(window.__DALayer3Engine)")
        if not is_ready:
            await self.safe_evaluate(self._engine_source)

    async def scroll_card_into_view(
        self, card_uid: str, align_block: str = "center"
    ) -> None:
        await self.ensure_engine_injected()
        await self.safe_evaluate(
            """({uid, block}) => {
                const el = document.querySelector(`[data-seal-uid="${uid}"]`);
                if (el) {
                    try { el.scrollIntoView({ block: block, inline: 'nearest' }); } catch (e) {}
                }
            }""",
            {"uid": card_uid, "block": align_block},
        )
        await asyncio.sleep(0.20)

    async def discover_workspace_tabs(self) -> List[Dict[str, Any]]:
        await self.ensure_engine_injected()
        nav_info = await self.safe_evaluate(
            "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
            self.known_tabs,
        )
        return nav_info.get("tabs", [])

    async def get_active_workspace_tab(self) -> str:
        tabs = await self.discover_workspace_tabs()
        for t in tabs:
            if t.get("is_active"):
                return t.get("label", "")
        return ""

    async def switch_to_workspace_tab(self, target_tab_label: str) -> bool:
        await self.ensure_engine_injected()
        await self.enforce_clean_card_state()
        target_norm = target_tab_label.lower().strip()

        tabs_now = await self.discover_workspace_tabs()
        current_active = next(
            (t.get("label", "") for t in tabs_now if t.get("is_active")), ""
        )
        if current_active.lower().strip() == target_norm:
            await self._collapse_global_filter_if_open()
            return True

        await self.safe_evaluate("() => window.scrollTo(0, 0)")
        await asyncio.sleep(0.25)

        for attempt in range(3):
            tabs = await self.discover_workspace_tabs()
            current_active = next(
                (t.get("label", "") for t in tabs if t.get("is_active")), ""
            )
            if current_active.lower().strip() == target_norm:
                await self._collapse_global_filter_if_open()
                return True

            match = next(
                (
                    t
                    for t in tabs
                    if t.get("label", "").lower().strip() == target_norm
                ),
                None,
            ) or next(
                (
                    t
                    for t in tabs
                    if target_norm in t.get("label", "").lower().strip()
                ),
                None,
            )

            if match and match.get("bbox"):
                box = match["bbox"]
                await self.page.mouse.click(box["cx"], box["cy"])
            else:
                try:
                    loc = self.page.get_by_text(target_tab_label, exact=True).first
                    await loc.click(timeout=3000)
                except Exception:
                    return False

            await asyncio.sleep(1.50 + 0.30 * attempt)
            await self.wait_for_navigation_stability(settle_seconds=0.6)

            tabs_after = await self.discover_workspace_tabs()
            active_after = next(
                (t.get("label", "") for t in tabs_after if t.get("is_active")), ""
            )
            if active_after.lower().strip() == target_norm:
                await self._collapse_global_filter_if_open()
                return True

        await self._collapse_global_filter_if_open()
        return True

    async def _collapse_global_filter_if_open(self) -> None:
        gf_state = await self.safe_evaluate(
            "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
            self.known_tabs,
        )
        if gf_state.get("global_filter_expanded"):
            toggle = gf_state.get("global_filter_toggle")
            if toggle and toggle.get("bbox"):
                await self.page.mouse.click(
                    toggle["bbox"]["cx"], toggle["bbox"]["cy"]
                )
                await asyncio.sleep(0.55)

    async def scroll_grid_horizontally(
        self, card_uid: str, direction: str = "LEFT_ORIGIN", pixel_offset: int = 0
    ) -> Dict[str, Any]:
        await self.ensure_engine_injected()
        res = await self.safe_evaluate(
            "({uid, dir, px}) => window.__DALayer3Engine.scrollGridHorizontally(uid, dir, px)",
            {"uid": card_uid, "dir": direction, "px": pixel_offset},
        )
        await asyncio.sleep(0.25)
        return res

    async def classify_grid_and_find_anchor(self, card_uid: str) -> Dict[str, Any]:
        await self.ensure_engine_injected()
        return await self.safe_evaluate(
            "(uid) => window.__DALayer3Engine.classifyGridArchetypeAndAnchor(uid)",
            card_uid,
        )

    async def find_promo_flag_in_card(self, card_uid: str) -> Optional[Dict[str, Any]]:
        await self.ensure_engine_injected()
        return await self.safe_evaluate(
            "(uid) => window.__DALayer3Engine.findPromoFlagTargetInCard(uid)",
            card_uid,
        )

    async def inspect_context_menu(self) -> Dict[str, Any]:
        await self.ensure_engine_injected()
        return await self.safe_evaluate(
            "() => window.__DALayer3Engine.inspectOpenContextMenu()"
        )

    async def reset_and_collapse_global_filters(self) -> List[str]:
        await self.ensure_engine_injected()
        recovery_log: List[str] = []

        gf_info = await self.safe_evaluate(
            "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
            self.known_tabs,
        )
        opened_toggle_bbox = None
        if not gf_info.get("global_filter_expanded"):
            for toggle_cand in gf_info.get("global_filter_toggles", []):
                t_box = toggle_cand.get("bbox")
                if not t_box:
                    continue
                await self.page.mouse.click(t_box["cx"], t_box["cy"])
                await asyncio.sleep(0.80)
                gf_check = await self.safe_evaluate(
                    "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
                    self.known_tabs,
                )
                if gf_check.get("global_filter_expanded"):
                    gf_info = gf_check
                    opened_toggle_bbox = t_box
                    recovery_log.append(
                        f"OPENED_GLOBAL_FILTERS('{toggle_cand.get('label', '')}')"
                    )
                    break

        reset_btn = gf_info.get("global_filter_reset_btn")
        if reset_btn and reset_btn.get("bbox"):
            r_box = reset_btn["bbox"]
            await self.page.mouse.click(r_box["cx"], r_box["cy"])
            await asyncio.sleep(0.85)
            recovery_log.append(
                f"CLICKED_GLOBAL_FILTER_RESET('{reset_btn.get('label', 'Reset')}')"
            )

            gf_after_reset = await self.safe_evaluate(
                "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
                self.known_tabs,
            )
            apply_btn = gf_after_reset.get(
                "global_filter_apply_btn"
            ) or gf_after_reset.get("global_filter_reapply_btn")
            if apply_btn and apply_btn.get("bbox") and not apply_btn.get("disabled"):
                a_box = apply_btn["bbox"]
                await self.page.mouse.click(a_box["cx"], a_box["cy"])
                await asyncio.sleep(1.50)
                recovery_log.append(
                    f"CLICKED_GLOBAL_FILTER_APPLY('{apply_btn.get('label', 'Apply Filters')}')"
                )

        gf_final = await self.safe_evaluate(
            "(known) => window.__DALayer3Engine.inspectWorkspaceTabsAndGlobalFilter(known)",
            self.known_tabs,
        )
        if gf_final.get("global_filter_expanded"):
            collapse_box = opened_toggle_bbox or (
                gf_final.get("global_filter_toggle", {}) or {}
            ).get("bbox")
            if collapse_box:
                await self.page.mouse.click(
                    collapse_box["cx"], collapse_box["cy"]
                )
                await asyncio.sleep(0.60)
                recovery_log.append("COLLAPSED_GLOBAL_FILTERS")

        return recovery_log

    async def recover_from_drill_across_and_reset_global_filters(
        self, origin_tab_label: str, origin_url: str, target_card_title: str
    ) -> Dict[str, Any]:
        await self.ensure_engine_injected()
        recovery_log: List[str] = []

        switched_back = await self.switch_to_workspace_tab(origin_tab_label)
        if switched_back:
            recovery_log.append(f"CLICKED_ORIGIN_TAB('{origin_tab_label}')")
        elif self.page.url != origin_url and origin_url:
            await self.page.goto(origin_url, wait_until="domcontentloaded")
            await self.wait_for_navigation_stability(settle_seconds=1.2)
            recovery_log.append("RESTORED_ORIGIN_URL")

        gf_steps = await self.reset_and_collapse_global_filters()
        recovery_log.extend(gf_steps)

        cards = await self.discover_cards()
        rebound_card_uid = ""
        for c in cards:
            if (
                c.get("title", "").lower() == target_card_title.lower()
                or target_card_title.lower() in c.get("title", "").lower()
            ):
                rebound_card_uid = c["card_uid"]
                break
        if not rebound_card_uid and cards:
            grid_cards = [c for c in cards if c.get("has_grid")]
            if grid_cards:
                rebound_card_uid = grid_cards[0]["card_uid"]

        return {
            "recovery_steps": recovery_log,
            "rebound_card_uid": rebound_card_uid,
        }

    async def ensure_driver_card_selection_committed(
        self, card_uid: str
    ) -> List[str]:
        await self.ensure_engine_injected()
        actions: List[str] = []
        arch = await self.classify_grid_and_find_anchor(card_uid)
        if arch.get("row_selector_bbox") and not arch.get("row_selector_checked"):
            s_box = arch["row_selector_bbox"]
            await self.page.mouse.click(s_box["cx"], s_box["cy"])
            await asyncio.sleep(0.65)
            actions.append("RECHECKED_DRIVER_ROW_0")
            arch = await self.classify_grid_and_find_anchor(card_uid)

        if arch.get("card_apply_bbox") and not arch.get("card_apply_disabled"):
            a_box = arch["card_apply_bbox"]
            await self.page.mouse.click(a_box["cx"], a_box["cy"])
            await asyncio.sleep(1.40)
            actions.append("CLICKED_DRIVER_CARD_APPLY")

        return actions

    async def enforce_clean_card_state(
        self, card_uid: str = "", keep_unfolded: bool = True
    ) -> List[str]:
        await self.ensure_engine_injected()
        cleanup_actions: List[str] = []

        for _ in range(3):
            state = await self.safe_evaluate(
                "(uid) => window.__DALayer3Engine.inspectResidualOpenStates(uid)",
                card_uid,
            )
            acted = False

            if state.get("fullscreen_active") and state.get("fullscreen_close_bbox"):
                box = state["fullscreen_close_bbox"]
                await self.page.mouse.click(box["cx"], box["cy"])
                await asyncio.sleep(0.45)
                cleanup_actions.append("EXITED_FULLSCREEN")
                acted = True

            if state.get("columns_panel_open") and state.get("columns_toggle_bbox"):
                box = state["columns_toggle_bbox"]
                await self.page.mouse.click(box["cx"], box["cy"])
                await asyncio.sleep(0.35)
                cleanup_actions.append("TOGGLED_COLUMNS_PANEL_CLOSED")
                acted = True

            if state.get("multi_select_active") and state.get("multi_select_bbox"):
                box = state["multi_select_bbox"]
                await self.page.mouse.click(box["cx"], box["cy"])
                await asyncio.sleep(0.35)
                cleanup_actions.append("TOGGLED_MULTI_SELECT_OFF")
                acted = True

            if (
                keep_unfolded
                and card_uid
                and state.get("collapsed_show_trigger_bbox")
            ):
                box = state["collapsed_show_trigger_bbox"]
                await self.page.mouse.click(box["cx"], box["cy"])
                await asyncio.sleep(0.75)
                cleanup_actions.append("RE_UNFOLDED_COLLAPSED_CARD")
                acted = True

            if state.get("open_popup_count", 0) > 0:
                await self.page.keyboard.press("Escape")
                await asyncio.sleep(0.20)
                await self.page.mouse.click(12, 12)
                await asyncio.sleep(0.20)
                cleanup_actions.append("DISMISSED_FLOATING_POPUP")
                acted = True

            if not acted:
                break

        await self.page.mouse.move(10, 10)
        return cleanup_actions

    async def inspect_filter_modal(self) -> Dict[str, Any]:
        await self.ensure_engine_injected()
        return await self.safe_evaluate(
            "() => window.__DALayer3Engine.inspectOpenFilterModal()"
        )

    async def discover_cards(self) -> List[Dict[str, Any]]:
        await self.ensure_engine_injected()
        await self.enforce_clean_card_state(keep_unfolded=False)
        return await self.safe_evaluate(
            "() => window.__DALayer3Engine.discoverComponentCards()"
        )

    async def get_card_scene_graph(self, card_uid: str) -> Dict[str, Any]:
        await self.ensure_engine_injected()
        return await self.safe_evaluate(
            "(uid) => window.__DALayer3Engine.discoverAtomicSceneGraph(uid)", card_uid
        )

    async def sweep_top_bar_tooltips(self, card_uid: str) -> Dict[str, str]:
        scene = await self.get_card_scene_graph(card_uid)
        top_controls = scene.get("regions", {}).get("TOP_BAR", [])
        tooltips: Dict[str, str] = {}
        for ctrl in top_controls:
            if ctrl.get("sub_role") == "CARD_HEADER_ACCORDION_TOGGLE":
                continue
            uid = ctrl.get("uid", "")
            bbox = await self._resolve_center(
                uid, ctrl.get("semantic_key", ""), card_uid
            )
            if not bbox:
                continue
            await self.page.mouse.move(bbox["cx"], bbox["cy"])
            await asyncio.sleep(0.16)
            tip = await self.safe_evaluate(
                "() => window.__DALayer3Engine.inspectActiveHoverTooltip()"
            )
            if tip:
                tooltips[uid] = tip
        await self.page.mouse.move(10, 10)
        await asyncio.sleep(0.08)
        return tooltips

    async def capture_bookmark(
        self, card_uid: str, card_title: str = "", explicit_tab: str = ""
    ) -> ApplicationStateBookmark:
        await self.ensure_engine_injected()
        active_tab = explicit_tab or await self.get_active_workspace_tab()
        snap = await self.safe_evaluate(
            "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)", card_uid
        )
        return ApplicationStateBookmark(
            url=self.page.url,
            active_tab_label=active_tab,
            card_uid=card_uid,
            card_title=card_title,
            dom_snapshot=snap,
        )

    async def _resolve_center(
        self, uid: str, semantic_key: str = "", card_uid: str = ""
    ) -> Optional[Dict[str, int]]:
        await self.ensure_engine_injected()
        return await self.safe_evaluate(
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
        wait_after_ms: int = 450,
    ) -> AtomicActionReceipt:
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
                        await asyncio.sleep(0.24)

                bbox = await self._resolve_center(target_uid, semantic_key, card_uid)
                if not bbox:
                    return receipt

                await self.page.mouse.move(bbox["cx"], bbox["cy"])
                await asyncio.sleep(0.15)
                receipt.hovered_tooltip = await self.safe_evaluate(
                    "() => window.__DALayer3Engine.inspectActiveHoverTooltip()"
                )

                if action_type == "HOVER":
                    await asyncio.sleep(0.24)
                elif action_type == "CLICK":
                    await self.page.mouse.click(bbox["cx"], bbox["cy"])
                    await asyncio.sleep(wait_after_ms / 1000.0)
                elif action_type == "RIGHT_CLICK":
                    await self.page.mouse.click(
                        bbox["cx"], bbox["cy"], button="right"
                    )
                    await asyncio.sleep(wait_after_ms / 1000.0)
                elif action_type == "TYPE":
                    await self.page.mouse.click(bbox["cx"], bbox["cy"])
                    await asyncio.sleep(0.10)
                    await self.page.keyboard.press("Control+A")
                    await self.page.keyboard.press("Backspace")
                    if input_text:
                        await self.page.keyboard.type(str(input_text), delay=25)
                    await self.safe_evaluate(
                        """(uid) => {
                            const el = document.querySelector(`[data-seal-uid="${uid}"]`);
                            if (el) {
                                el.dispatchEvent(new Event('input', { bubbles: true }));
                                el.dispatchEvent(new Event('change', { bubbles: true }));
                            }
                        }""",
                        target_uid,
                    )
                    await asyncio.sleep(0.42)

                await self.page.mouse.move(10, 10)
                await asyncio.sleep(0.12)

            if opened_tabs:
                popup = opened_tabs[-1]
                receipt.opened_new_tab_url = popup.url
                receipt.blast_radius_tier = "TIER_4_EXTERNAL_TAB_OPENED"
                await popup.close()
                return receipt

            if downloaded_files:
                receipt.downloaded_filename = downloaded_files[-1]

            await self.ensure_engine_injected()
            after_snap = await self.safe_evaluate(
                "(uid) => window.__DALayer3Engine.snapshotDOMState(uid)", card_uid
            )
            delta = await self.safe_evaluate(
                "({b, a, cUid}) => window.__DALayer3Engine.diffDOMStates(b, a, cUid)",
                {"b": bookmark.dom_snapshot, "a": after_snap, "cUid": target_uid},
            )
            receipt.dom_delta = delta

            card_delta = delta.get("card_delta", {})
            if self.page.url != bookmark.url:
                receipt.blast_radius_tier = "TIER_3_NAVIGATION_CHANGE"
            elif card_delta.get("major_state_or_geometry_shift"):
                receipt.blast_radius_tier = "TIER_2_LOCAL_COMPONENT_MUTATION"
            elif (
                delta.get("newly_revealed_overlay_count", 0) > 0
                or receipt.downloaded_filename
            ):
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
        if tier == "TIER_3_NAVIGATION_CHANGE":
            await self.page.goto(bookmark.url, wait_until="domcontentloaded")
            await self.wait_for_navigation_stability(settle_seconds=1.2)
            return "URL_BOOKMARK_NAVIGATION"

        cleanups = await self.enforce_clean_card_state(
            bookmark.card_uid, keep_unfolded=True
        )
        if cleanups:
            return "+".join(cleanups)

        card_delta = receipt.dom_delta.get("card_delta", {})
        restorers = card_delta.get("restorer_candidates", [])
        if restorers:
            cand = restorers[0]
            r_box = await self._resolve_center(
                cand.get("uid", ""), "", bookmark.card_uid
            )
            if not r_box and cand.get("bbox"):
                r_box = cand["bbox"]
            if r_box:
                await self.page.mouse.click(r_box["cx"], r_box["cy"])
                await asyncio.sleep(0.40)
                await self.page.mouse.move(10, 10)
                return f"{cand.get('label', '')} ({cand.get('reason', '')})"

        return ""

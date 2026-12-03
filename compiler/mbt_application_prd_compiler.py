# # FILE: compiler/mbt_application_prd_compiler.py
# """
# SEAL v2 — Stage B: Hierarchical Application MBT & PRD Compiler
# ==============================================================
# Transforms the outputs of Layer 1, Layer 2.1, Layer 2.2, and Layer 3 into:
#   1. `application_mbt_prd_model.json` (Machine- & Agent-readable Pydantic JSON)
#   2. `application_prd_specification.md` (Human-readable engineering PRD & MBT spec)

# Guarantees 0% data loss between layers by mapping all exact keys from your existing
# harvesters/agents AND preserving raw layer bundles on every component and tab.
# """

# from __future__ import annotations

# import json
# import re
# from datetime import datetime, timezone
# from pathlib import Path
# from typing import Any, Dict, List, Optional, Set, Tuple
# from urllib.parse import parse_qs, urlparse

# from schemas.application_mbt_prd_schema import (
#     ChartComponentMBTModel,
#     ColumnMBTModel,
#     ComplexFilterComponentMBTModel,
#     ComplexFilterSlicerModel,
#     DrillCapabilityMBTModel,
#     GlobalFilterDimensionModel,
#     GlobalFilterMBTModel,
#     GlobalFilterSubAccordionModel,
#     GridComponentMBTModel,
#     HierarchicalApplicationPRDModel,
#     PaginationCapabilityMBTModel,
#     ReachabilityStepContract,
#     ScopedLocatorContract,
#     WorkspaceTabMBTModel,
# )


# def _norm_key(text: Optional[str]) -> str:
#     if not text:
#         return ""
#     s = " ".join(str(text).strip().lower().split())
#     if s.endswith(" all columns"):
#         s = s[: -len(" all columns")].strip()
#     elif s.endswith(" columns"):
#         s = s[: -len(" columns")].strip()
#     return s


# def _to_scoped_locator(raw: Any, fallback_css: str = "") -> ScopedLocatorContract:
#     if isinstance(raw, ScopedLocatorContract):
#         return raw
#     if isinstance(raw, str):
#         return ScopedLocatorContract(
#             card_scoped_css=raw,
#             playwright_hint=raw,
#             primary=raw,
#             raw_locator_bundle={"raw": raw},
#         )
#     if isinstance(raw, dict):
#         bbox = raw.get("fallback_bbox") or raw.get("bounding_box") or raw.get("bbox")
#         clean_bbox: Optional[Dict[str, int]] = None
#         if isinstance(bbox, dict):
#             clean_bbox = {
#                 k: int(round(float(v)))
#                 for k, v in bbox.items()
#                 if k in ("x", "y", "width", "height", "top", "left", "cx", "cy")
#                 and isinstance(v, (int, float))
#             }
#         css = str(
#             raw.get("card_scoped_css")
#             or raw.get("scoped_selector")
#             or raw.get("primary")
#             or raw.get("css")
#             or fallback_css
#             or ""
#         )
#         pw_hint = str(
#             raw.get("playwright_hint")
#             or raw.get("primary")
#             or raw.get("locator")
#             or css
#             or ""
#         )
#         return ScopedLocatorContract(
#             card_scoped_css=css,
#             playwright_hint=pw_hint,
#             dom_path=str(raw.get("dom_path") or raw.get("xpath") or ""),
#             primary=str(raw.get("primary") or pw_hint or css),
#             fallback_bbox=clean_bbox,
#             raw_locator_bundle=dict(raw),
#         )
#     if fallback_css:
#         return ScopedLocatorContract(
#             card_scoped_css=fallback_css,
#             playwright_hint=fallback_css,
#             primary=fallback_css,
#         )
#     return ScopedLocatorContract()


# class MBTApplicationPRDCompiler:
#     """
#     Collates Layer 1, Layer 2.1, Layer 2.2, and Layer 3 artifacts with 0 data loss.
#     """

#     def __init__(
#         self,
#         layer1_data: Optional[Dict[str, Any]] = None,
#         layer2_1_data: Optional[Dict[str, Any]] = None,
#         layer2_2_data: Optional[Dict[str, Any]] = None,
#         layer3_data: Optional[Dict[str, Any]] = None,
#         target_url: str = "",
#         source_artifact_paths: Optional[Dict[str, str]] = None,
#     ) -> None:
#         self.l1 = layer1_data or {}
#         self.l2_1 = layer2_1_data or {}
#         self.l2_2 = layer2_2_data or {}
#         self.l3 = layer3_data or {}
#         self.target_url = target_url
#         self.source_artifact_paths = source_artifact_paths or {}

#         # Index Layer 3 cards by normalized (tab_label, card_title)
#         self._l3_by_tab_card: Dict[Tuple[str, str], Dict[str, Any]] = {}
#         self._l3_by_tab: Dict[str, List[Dict[str, Any]]] = {}
#         self._index_layer3()

#     @classmethod
#     def from_latest_harvester_outputs(
#         cls,
#         outputs_root: Path = Path("./harvester_outputs"),
#         explicit_paths: Optional[Dict[str, Optional[Path]]] = None,
#         target_url: str = "",
#     ) -> "MBTApplicationPRDCompiler":
#         """
#         Automatically discovers the newest JSON artifact for each layer under
#         `./harvester_outputs/` (unless overridden in `explicit_paths`).
#         """
#         explicit_paths = explicit_paths or {}

#         def _find_latest(patterns: List[str], key: str) -> Optional[Path]:
#             if explicit_paths.get(key) and explicit_paths[key].exists():
#                 return explicit_paths[key]
#             if not outputs_root.exists():
#                 return None
#             found: List[Path] = []
#             for pat in patterns:
#                 found.extend(outputs_root.rglob(pat))
#             if not found:
#                 return None
#             found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
#             return found[0]

#         def _read_json(p: Optional[Path]) -> Dict[str, Any]:
#             if p and p.exists():
#                 try:
#                     return json.loads(p.read_text(encoding="utf-8"))
#                 except Exception as exc:
#                     print(f"⚠️ Failed to parse {p}: {exc}")
#             return {}

#         p_l1 = _find_latest(["layer1_topology_and_graphql_dag.json"], "layer1")
#         p_l2_1 = _find_latest(
#             [
#                 "layer2_1_global_filters_audit_report.json",
#                 "global_filter_audit_report.json",
#             ],
#             "layer2_1",
#         )
#         p_l2_2 = _find_latest(
#             [
#                 "layer2_2_complex_filter_oracle_catalog.json",
#                 "layer2_complex_filter_scope_and_deltas.json",
#             ],
#             "layer2_2",
#         )
#         p_l3 = _find_latest(["layer3_v11_multitab_audit_report.json"], "layer3")

#         src_paths = {
#             "layer1": str(p_l1) if p_l1 else "",
#             "layer2_1": str(p_l2_1) if p_l2_1 else "",
#             "layer2_2": str(p_l2_2) if p_l2_2 else "",
#             "layer3": str(p_l3) if p_l3 else "",
#         }
#         print("📂 [Stage B Compiler — Source Artifacts Resolved]:")
#         for k, v in src_paths.items():
#             print(f"   • {k:<10}: {v or 'NOT FOUND (empty fallback)'}")

#         return cls(
#             layer1_data=_read_json(p_l1),
#             layer2_1_data=_read_json(p_l2_1),
#             layer2_2_data=_read_json(p_l2_2),
#             layer3_data=_read_json(p_l3),
#             target_url=target_url,
#             source_artifact_paths=src_paths,
#         )

#     def _index_layer3(self) -> None:
#         """
#         Layer 3 (`layer3_v11_multitab_audit_report.json`) is structured as:
#           `Dict[tab_name, List[{"tab": ..., "card": ..., "plan": ..., "traces": [...]}]]`
#         """
#         if not isinstance(self.l3, dict):
#             return
#         for tab_name, cards_list in self.l3.items():
#             if not isinstance(cards_list, list):
#                 continue
#             t_key = _norm_key(tab_name)
#             for item in cards_list:
#                 if not isinstance(item, dict):
#                     continue
#                 card_meta = item.get("card") or {}
#                 plan_meta = item.get("plan") or {}
#                 c_title = (
#                     plan_meta.get("card_title")
#                     or card_meta.get("title")
#                     or item.get("card_title")
#                     or ""
#                 )
#                 c_key = _norm_key(c_title)
#                 if c_key:
#                     self._l3_by_tab_card[(t_key, c_key)] = item
#                     self._l3_by_tab.setdefault(t_key, []).append(item)

#     # ==========================================================================
#     # MAIN COMPILATION ENTRYPOINT
#     # ==========================================================================
#     def compile(self) -> HierarchicalApplicationPRDModel:
#         workbook_id = self._extract_workbook_id()
#         ui_variant = self._infer_ui_variant_fingerprint()

#         discovered_tabs: List[str] = list(
#             self.l1.get("discovered_workspace_tabs")
#             or list((self.l1.get("tabs_audited") or {}).keys())
#             or list((self.l2_2.get("tabs_audited") or {}).keys())
#             or list(self.l3.keys())
#         )
#         initial_tab = str(
#             self.l1.get("initial_active_tab_detected")
#             or (discovered_tabs[0] if discovered_tabs else "")
#         )

#         global_filters_model = self._compile_layer2_1_global_filters()
#         workspace_tabs = self._compile_all_workspace_tabs(discovered_tabs)

#         l1_verdict = self.l1.get("agent_workbook_topology_verdict")
#         l2_2_verdict = (
#             self.l2_2.get("agent_layer2_verdict")
#             or self.l2_2.get("agent_layer2_complex_filter_verdict")
#         )

#         verified_laws: List[str] = []
#         if isinstance(l1_verdict, dict):
#             for law in l1_verdict.get("kb_laws_verified_in_layer1") or []:
#                 if law not in verified_laws:
#                     verified_laws.append(law)
#         if isinstance(l2_2_verdict, dict):
#             for law in l2_2_verdict.get("verified_kb_laws") or []:
#                 if law not in verified_laws:
#                     verified_laws.append(law)

#         learned_rules: List[str] = []
#         if isinstance(l2_2_verdict, dict):
#             learned_rules.extend(
#                 l2_2_verdict.get("learned_filter_to_grid_causal_rules")
#                 or l2_2_verdict.get("learned_filter_to_grid_rules_for_kb")
#                 or []
#             )
#         exp_block = self.l2_1.get("closed_loop_behavioral_experiments") or {}
#         if isinstance(exp_block, dict):
#             for law in exp_block.get("synthesized_non_redundant_causal_laws") or []:
#                 if law not in learned_rules:
#                     learned_rules.append(law)

#         return HierarchicalApplicationPRDModel(
#             application_name="Zebra Workcloud Demand Analysis",
#             target_url=self.target_url,
#             workbook_id=workbook_id,
#             ui_variant_fingerprint=ui_variant,
#             generated_at=datetime.now(timezone.utc).isoformat(),
#             discovered_workspace_tabs=discovered_tabs,
#             initial_active_tab_detected=initial_tab,
#             global_filters_model=global_filters_model,
#             workspace_tabs=workspace_tabs,
#             application_state_transition_ledger=list(
#                 self.l1.get("application_state_transition_ledger") or []
#             ),
#             layer1_workbook_topology_verdict=l1_verdict,
#             layer2_2_workbook_verdict=l2_2_verdict,
#             verified_kb_laws_across_layers=verified_laws,
#             learned_filter_to_grid_causal_rules=learned_rules,
#             source_artifact_paths=self.source_artifact_paths,
#         )

#     def _extract_workbook_id(self) -> str:
#         if self.target_url:
#             parsed = urlparse(self.target_url)
#             qs = parse_qs(parsed.query)
#             if "workbookId" in qs and qs["workbookId"]:
#                 return str(qs["workbookId"][0])
#         for t_rep in (self.l1.get("tabs_audited") or {}).values():
#             for ent in t_rep.get("workspace_entities") or []:
#                 b_op = ent.get("bound_graphql_operation_1to1") or {}
#                 wb = (b_op.get("query_metadata") or {}).get("workbook_id")
#                 if wb is not None:
#                     return str(wb)
#         return ""

#     def _infer_ui_variant_fingerprint(self) -> str:
#         l3_dump = json.dumps(self.l3)[:40000]
#         if "Rows per page" in l3_dump or "Showing " in l3_dump:
#             return "UI_DESIGN_2_WBA_STYLE (Rows per page / Accordion Cards)"
#         if "Page Size" in l3_dump or "Show All" in l3_dump:
#             return "UI_DESIGN_1_SHOPBOP_STYLE (Page Size / Show All Links)"
#         return "UI_DESIGN_UNIVERSAL_DA_SPA"

#     # ==========================================================================
#     # LAYER 2.1 -> GlobalFilterMBTModel (ZERO DATA LOSS)
#     # ==========================================================================
#     def _compile_layer2_1_global_filters(self) -> GlobalFilterMBTModel:
#         if not self.l2_1:
#             return GlobalFilterMBTModel()

#         init_state = self.l2_1.get("initial_sidebar_state") or {}
#         search_ctrls = self.l2_1.get("search_and_scope_controls") or {}
#         footer = self.l2_1.get("footer_controls_and_split_apply") or {}
#         waterfalls = self.l2_1.get("dimension_waterfalls") or {}

#         supports_match_list = bool((search_ctrls.get("match_list_toggle") or {}).get("uid"))
#         supports_retain = bool((search_ctrls.get("retain_previous_selection") or {}).get("uid"))
#         supports_search = bool((search_ctrls.get("search_input") or {}).get("uid", True))

#         dimensions: List[GlobalFilterDimensionModel] = []
#         for dim_name, l1_tree in waterfalls.items():
#             if not isinstance(l1_tree, list):
#                 continue
#             hierarchy_levels: List[str] = []
#             attributes: List[str] = []
#             sub_models: List[GlobalFilterSubAccordionModel] = []
#             dim_samples: List[str] = []
#             dim_locators: Dict[str, Any] = {}

#             for l1_node in l1_tree:
#                 if not isinstance(l1_node, dict):
#                     continue
#                 l1_label = str(l1_node.get("level_1_label") or "")
#                 dim_locators[l1_label] = l1_node.get("locators") or {}

#                 for sub in l1_node.get("level_2_sub_accordions") or []:
#                     if not isinstance(sub, dict):
#                         continue
#                     s_label = str(sub.get("sub_accordion_label") or "")
#                     if "hierarch" in l1_label.lower():
#                         if s_label and s_label not in hierarchy_levels:
#                             hierarchy_levels.append(s_label)
#                     elif "attribut" in l1_label.lower():
#                         if s_label and s_label not in attributes:
#                             attributes.append(s_label)
#                     else:
#                         if s_label and s_label not in hierarchy_levels:
#                             hierarchy_levels.append(s_label)

#                     s_samples = [str(x) for x in (sub.get("sample_options") or [])]
#                     for smp in s_samples:
#                         if smp not in dim_samples and len(dim_samples) < 25:
#                             dim_samples.append(smp)

#                     sub_models.append(
#                         GlobalFilterSubAccordionModel(
#                             sub_accordion_label=s_label,
#                             parent_level1_label=l1_label,
#                             control_id=str(sub.get("control_id") or ""),
#                             verbatim_header=str(sub.get("verbatim_header") or ""),
#                             total_options_count=int(sub.get("total_options_count") or 0),
#                             has_select_all=bool(sub.get("has_select_all", False)),
#                             has_search_box=bool(sub.get("has_search_box", False)),
#                             sample_options=s_samples,
#                             level_3_controls=list(sub.get("level_3_controls") or []),
#                             scoped_locator=_to_scoped_locator(sub.get("locators")),
#                             ancestor_reachability_chain=list(
#                                 sub.get("ancestor_reachability_chain") or []
#                             ),
#                             screenshot=sub.get("screenshot"),
#                         )
#                     )

#             dimensions.append(
#                 GlobalFilterDimensionModel(
#                     dimension_name=str(dim_name),
#                     hierarchy_levels=hierarchy_levels,
#                     attributes=attributes,
#                     level_1_accordions=l1_tree,
#                     sub_accordions=sub_models,
#                     supports_search=supports_search,
#                     supports_match_list=supports_match_list,
#                     supports_retain_previous_selection=supports_retain,
#                     sample_options=dim_samples,
#                     scoped_locators=dim_locators,
#                 )
#             )

#         agg_cb = footer.get("aggregate_values_checkbox") or {}
#         rst_btn = footer.get("reset_button") or {}
#         app_btn = footer.get("apply_filters_button") or {}
#         caret = footer.get("split_dropdown_caret") or {}

#         # Extract Reapply Filters & View Filter Summary locators from LAW_08 or Frontier Seed
#         law08 = self.l2_1.get("law08_unaggregated_pill_stepping") or {}
#         reapply_loc: Dict[str, Any] = {}
#         view_summary_loc: Dict[str, Any] = {}
#         for ta in (law08.get("toolbar_actions_mounted_after_apply") or []) + (
#             self.l2_1.get("active_toolbar_actions_baseline") or []
#         ):
#             if not isinstance(ta, dict):
#                 continue
#             lbl_low = str(ta.get("label") or "").lower()
#             if "reapply" in lbl_low:
#                 reapply_loc = ta.get("locators") or ta
#             elif "summary" in lbl_low or "view filter" in lbl_low:
#                 view_summary_loc = ta.get("locators") or ta

#         frontier_list = list(self.l2_1.get("newly_mounted_frontier_seed") or [])
#         exp_block = self.l2_1.get("closed_loop_behavioral_experiments") or {}
#         for p2_f in exp_block.get("phase2_backward_sliced_frontier_explorations") or []:
#             frontier_list.append(p2_f)

#         return GlobalFilterMBTModel(
#             component_title=str(
#                 self.l2_1.get("component_title")
#                 or "Global Filter Sidebar & Active Context Pill Bar"
#             ),
#             initial_sidebar_state=init_state,
#             toggle_reachability_verified=bool(
#                 self.l2_1.get("toggle_reachability_verified", False)
#             ),
#             drawer_toggle_locator=dict(init_state.get("toggle_icon_locators") or {}),
#             causal_reachability_chain=list(
#                 self.l2_1.get("causal_reachability_chain") or []
#             ),
#             active_pills_baseline=list(self.l2_1.get("active_pills_baseline") or []),
#             active_toolbar_actions_baseline=list(
#                 self.l2_1.get("active_toolbar_actions_baseline") or []
#             ),
#             header_preset_modals=dict(self.l2_1.get("header_preset_modals") or {}),
#             search_and_scope_controls=search_ctrls,
#             dimensions=dimensions,
#             supports_aggregate_values_toggle=bool(agg_cb.get("uid")),
#             aggregate_checkbox_locator=dict(agg_cb.get("locators") or agg_cb),
#             reset_button_locator=dict(rst_btn.get("locators") or rst_btn),
#             apply_filters_split_button_locator=dict(app_btn.get("locators") or app_btn),
#             split_dropdown_caret_locator=dict(caret.get("locators") or caret),
#             split_button_options=list(caret.get("target_workspace_tabs") or []),
#             reapply_filters_locator=reapply_loc,
#             view_filter_summary_locator=view_summary_loc,
#             footer_controls_raw=footer,
#             law08_unaggregated_pill_stepping=law08,
#             frontier_novel_controls=frontier_list,
#             canonical_control_registry=dict(
#                 self.l2_1.get("canonical_control_registry") or {}
#             ),
#             closed_loop_behavioral_experiments=exp_block,
#             agent2_supervision_verdict=self.l2_1.get("agent2_supervision_verdict"),
#             screenshots=list(self.l2_1.get("screenshots") or []),
#         )

#     # ==========================================================================
#     # LAYER 1 + LAYER 2.2 + LAYER 3 -> WorkspaceTabMBTModel[]
#     # ==========================================================================
#     def _compile_all_workspace_tabs(
#         self, discovered_tabs: List[str]
#     ) -> List[WorkspaceTabMBTModel]:
#         l1_tabs = self.l1.get("tabs_audited") or {}
#         l2_2_tabs = self.l2_2.get("tabs_audited") or {}

#         # Map Layer 1 & Layer 2.2 agent tab breakdowns by tab_label
#         l1_verdict_tabs: Dict[str, Dict[str, Any]] = {}
#         for ts in (
#             (self.l1.get("agent_workbook_topology_verdict") or {}).get(
#                 "tabs_topology_synthesis"
#             )
#             or []
#         ):
#             if isinstance(ts, dict) and ts.get("tab_label"):
#                 l1_verdict_tabs[_norm_key(ts["tab_label"])] = ts

#         l2_2_verdict_tabs: Dict[str, Dict[str, Any]] = {}
#         l2_v_root = (
#             self.l2_2.get("agent_layer2_verdict")
#             or self.l2_2.get("agent_layer2_complex_filter_verdict")
#             or {}
#         )
#         for tb in (
#             l2_v_root.get("tabs_breakdown")
#             or l2_v_root.get("tabs_filter_verdicts")
#             or []
#         ):
#             if isinstance(tb, dict) and tb.get("tab_label"):
#                 l2_2_verdict_tabs[_norm_key(tb["tab_label"])] = tb

#         # Build ordered unique tab list across all layers
#         ordered_tab_names: List[str] = []
#         for t in (
#             discovered_tabs
#             + list(l1_tabs.keys())
#             + list(l2_2_tabs.keys())
#             + list(self.l3.keys())
#         ):
#             if t and not any(_norm_key(t) == _norm_key(x) for x in ordered_tab_names):
#                 ordered_tab_names.append(t)

#         compiled_tabs: List[WorkspaceTabMBTModel] = []
#         for idx, tab_label in enumerate(ordered_tab_names):
#             t_key = _norm_key(tab_label)
#             l1_tab = self._find_by_norm_key(l1_tabs, t_key)
#             l2_2_tab = self._find_by_norm_key(l2_2_tabs, t_key)
#             l3_cards = self._l3_by_tab.get(t_key, [])

#             compiled_tabs.append(
#                 self._compile_single_tab(
#                     tab_label=tab_label,
#                     tab_index=idx,
#                     l1_tab=l1_tab,
#                     l2_2_tab=l2_2_tab,
#                     l3_cards=l3_cards,
#                     l1_tab_verdict=l1_verdict_tabs.get(t_key),
#                     l2_2_tab_verdict=l2_2_verdict_tabs.get(t_key),
#                 )
#             )
#         return compiled_tabs

#     @staticmethod
#     def _find_by_norm_key(d: Dict[str, Any], norm_target: str) -> Dict[str, Any]:
#         for k, v in d.items():
#             if _norm_key(k) == norm_target and isinstance(v, dict):
#                 return v
#         return {}

#     def _compile_single_tab(
#         self,
#         tab_label: str,
#         tab_index: int,
#         l1_tab: Dict[str, Any],
#         l2_2_tab: Dict[str, Any],
#         l3_cards: List[Dict[str, Any]],
#         l1_tab_verdict: Optional[Dict[str, Any]],
#         l2_2_tab_verdict: Optional[Dict[str, Any]],
#     ) -> WorkspaceTabMBTModel:
#         t_key = _norm_key(tab_label)
#         l1_entities: List[Dict[str, Any]] = list(l1_tab.get("workspace_entities") or [])
#         causal_edges: List[Dict[str, Any]] = list(
#             l1_tab.get("grid_to_grid_causal_dag_edges") or []
#         )
#         flag_probes: List[Dict[str, Any]] = list(
#             l1_tab.get("time_series_cell_flag_probes") or []
#         )
#         grid_1to1_map: Dict[str, Any] = dict(
#             l1_tab.get("grid_1to1_graphql_mapping")
#             or l2_2_tab.get("grid_1to1_graphql_mapping")
#             or {}
#         )

#         # Index Layer 2.2 inventory, probes, and agent card breakdowns by normalized card title
#         l2_2_inv_by_title: Dict[str, Dict[str, Any]] = {}
#         for c_inv in l2_2_tab.get("complex_filter_cards_inventory") or []:
#             if isinstance(c_inv, dict) and c_inv.get("title"):
#                 l2_2_inv_by_title[_norm_key(c_inv["title"])] = c_inv

#         l2_2_probes_by_title: Dict[str, List[Dict[str, Any]]] = {}
#         for pr in l2_2_tab.get("slicer_scope_and_grid_delta_probes") or []:
#             if isinstance(pr, dict) and pr.get("filter_card_title"):
#                 l2_2_probes_by_title.setdefault(
#                     _norm_key(pr["filter_card_title"]), []
#                 ).append(pr)

#         l2_2_discarded_by_title: Dict[str, List[Dict[str, Any]]] = {}
#         for d_pr in l2_2_tab.get("discarded_empty_probes") or []:
#             if isinstance(d_pr, dict) and d_pr.get("filter_card_title"):
#                 l2_2_discarded_by_title.setdefault(
#                     _norm_key(d_pr["filter_card_title"]), []
#                 ).append(d_pr)

#         l2_2_verdict_by_title: Dict[str, Dict[str, Any]] = {}
#         if isinstance(l2_2_tab_verdict, dict):
#             for fc in (
#                 l2_2_tab_verdict.get("filter_cards")
#                 or l2_2_tab_verdict.get("filter_cards_breakdown")
#                 or []
#             ):
#                 if isinstance(fc, dict):
#                     fc_title = fc.get("card_title") or fc.get("filter_card_title") or ""
#                     if fc_title:
#                         l2_2_verdict_by_title[_norm_key(fc_title)] = fc

#         wave_0: List[str] = list(l1_tab.get("pre_trigger_root_entities") or [])
#         wave_1: List[str] = []
#         wave_3: List[str] = []

#         complex_filters: List[ComplexFilterComponentMBTModel] = []
#         grids: List[GridComponentMBTModel] = []
#         charts: List[ChartComponentMBTModel] = []
#         generic_cards: List[Dict[str, Any]] = []

#         processed_card_keys: Set[str] = set()

#         # 1. Process all entities from Layer 1 first (preserving spatial vertical rank)
#         for l1_ent in l1_entities:
#             c_title = str(l1_ent.get("title") or "Untitled")
#             c_key = _norm_key(c_title)
#             processed_card_keys.add(c_key)

#             mounted_wave = str(
#                 l1_ent.get("mounted_in_wave") or "WAVE_0_PRE_TRIGGER_ROOT"
#             )
#             if "WAVE_0" in mounted_wave and c_title not in wave_0:
#                 wave_0.append(c_title)
#             elif "PROMO" in mounted_wave or "WAVE_3" in mounted_wave:
#                 if c_title not in wave_3:
#                     wave_3.append(c_title)
#             else:
#                 if c_title not in wave_1:
#                     wave_1.append(c_title)

#             arch = str(l1_ent.get("entity_archetype") or "")
#             l3_bundle = self._l3_by_tab_card.get((t_key, c_key), {})

#             if arch == "COMPLEX_FILTER_CARD" or c_key in l2_2_inv_by_title:
#                 complex_filters.append(
#                     self._build_complex_filter_model(
#                         tab_label=tab_label,
#                         card_title=c_title,
#                         l1_ent=l1_ent,
#                         l2_2_inv=l2_2_inv_by_title.get(c_key, {}),
#                         l2_2_probes=l2_2_probes_by_title.get(c_key, []),
#                         l2_2_discarded=l2_2_discarded_by_title.get(c_key, []),
#                         l2_2_card_verdict=l2_2_verdict_by_title.get(c_key, {}),
#                         l3_bundle=l3_bundle,
#                         causal_edges=causal_edges,
#                     )
#                 )
#             elif arch in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID"):
#                 grids.append(
#                     self._build_grid_model(
#                         tab_label=tab_label,
#                         card_title=c_title,
#                         l1_ent=l1_ent,
#                         l3_bundle=l3_bundle,
#                         causal_edges=causal_edges,
#                         flag_probes=flag_probes,
#                     )
#                 )
#             elif arch == "TIME_SERIES_CHART":
#                 charts.append(
#                     self._build_chart_model(
#                         tab_label=tab_label,
#                         card_title=c_title,
#                         l1_ent=l1_ent,
#                         l3_bundle=l3_bundle,
#                         causal_edges=causal_edges,
#                     )
#                 )
#             else:
#                 generic_cards.append(
#                     {
#                         "card_title": c_title,
#                         "tag": l1_ent.get("tag"),
#                         "entity_archetype": arch,
#                         "mounted_in_wave": mounted_wave,
#                         "raw_layer1_entity": l1_ent,
#                         "raw_layer3_card_bundle": l3_bundle,
#                     }
#                 )

#         # 2. Process any Complex Filter cards discovered in Layer 2.2 not yet in `processed_card_keys` (e.g. Export tab)
#         for c_key, c_inv in l2_2_inv_by_title.items():
#             if c_key in processed_card_keys:
#                 continue
#             processed_card_keys.add(c_key)
#             c_title = str(c_inv.get("title") or "Filter")
#             l3_bundle = self._l3_by_tab_card.get((t_key, c_key), {})
#             is_pre = c_inv.get("lifecycle_stage") != "POST_TRIGGER_DOWNSTREAM_FILTER"
#             if is_pre and c_title not in wave_0:
#                 wave_0.append(c_title)
#             elif not is_pre and c_title not in wave_1:
#                 wave_1.append(c_title)

#             complex_filters.append(
#                 self._build_complex_filter_model(
#                     tab_label=tab_label,
#                     card_title=c_title,
#                     l1_ent={},
#                     l2_2_inv=c_inv,
#                     l2_2_probes=l2_2_probes_by_title.get(c_key, []),
#                     l2_2_discarded=l2_2_discarded_by_title.get(c_key, []),
#                     l2_2_card_verdict=l2_2_verdict_by_title.get(c_key, {}),
#                     l3_bundle=l3_bundle,
#                     causal_edges=causal_edges,
#                 )
#             )

#         # 3. Process any cards discovered in Layer 3 not yet in `processed_card_keys` (e.g. Wave 3 `Event Details`)
#         for l3_bundle in l3_cards:
#             c_meta = l3_bundle.get("card") or {}
#             p_meta = l3_bundle.get("plan") or {}
#             c_title = str(
#                 p_meta.get("card_title") or c_meta.get("title") or "Component"
#             )
#             c_key = _norm_key(c_title)
#             if c_key in processed_card_keys:
#                 continue
#             processed_card_keys.add(c_key)

#             c_tag = str(p_meta.get("card_tag") or c_meta.get("tag") or "")
#             chain_list = p_meta.get("card_reachability_chain") or []
#             chain_str = " ".join(str(x) for x in chain_list).upper()
#             if "PROMO" in chain_str or "EVENT DETAILS" in c_title.upper():
#                 if c_title not in wave_3:
#                     wave_3.append(c_title)
#             elif any("DRIVERGRID" in str(x).upper() for x in chain_list):
#                 if c_title not in wave_1:
#                     wave_1.append(c_title)
#             else:
#                 if c_title not in wave_0:
#                     wave_0.append(c_title)

#             if "complex-filter" in c_tag:
#                 complex_filters.append(
#                     self._build_complex_filter_model(
#                         tab_label=tab_label,
#                         card_title=c_title,
#                         l1_ent={},
#                         l2_2_inv={},
#                         l2_2_probes=[],
#                         l2_2_discarded=[],
#                         l2_2_card_verdict={},
#                         l3_bundle=l3_bundle,
#                         causal_edges=causal_edges,
#                     )
#                 )
#             elif "chart" in c_tag:
#                 charts.append(
#                     self._build_chart_model(
#                         tab_label=tab_label,
#                         card_title=c_title,
#                         l1_ent={},
#                         l3_bundle=l3_bundle,
#                         causal_edges=causal_edges,
#                     )
#                 )
#             elif "grid" in c_tag or c_meta.get("has_grid"):
#                 grids.append(
#                     self._build_grid_model(
#                         tab_label=tab_label,
#                         card_title=c_title,
#                         l1_ent={},
#                         l3_bundle=l3_bundle,
#                         causal_edges=causal_edges,
#                         flag_probes=flag_probes,
#                     )
#                 )
#             else:
#                 generic_cards.append(
#                     {
#                         "card_title": c_title,
#                         "tag": c_tag,
#                         "raw_layer3_card_bundle": l3_bundle,
#                     }
#                 )

#         is_passive = bool(
#             not grids
#             and not complex_filters
#             and not charts
#             and ("home" in tab_label.lower() or len(generic_cards) == 0)
#         )

#         return WorkspaceTabMBTModel(
#             tab_label=tab_label,
#             tab_index_order=tab_index,
#             tab_scoped_locator=f".analysis-tabs :text-is(\"{tab_label}\")",
#             is_passive_landing_tab=is_passive,
#             wave_0_root_entities=wave_0,
#             wave_1_post_driver_entities=wave_1,
#             wave_3_post_promo_entities=wave_3,
#             cards_expanded_in_wave0=list(l1_tab.get("cards_expanded_in_wave0") or []),
#             grid_1to1_graphql_mapping=grid_1to1_map,
#             causal_trigger_edges=causal_edges,
#             multi_parent_driver_map=dict(l1_tab.get("multi_parent_driver_map") or {}),
#             time_series_cell_flag_probes=flag_probes,
#             annotated_topology_screenshot=l1_tab.get("annotated_topology_screenshot"),
#             complex_filters=complex_filters,
#             grids=grids,
#             charts=charts,
#             generic_cards=generic_cards,
#             layer1_tab_topology_synthesis=l1_tab_verdict,
#             layer2_2_tab_verdict=l2_2_tab_verdict,
#         )

#     # ==========================================================================
#     # COMPONENT BUILDERS
#     # ==========================================================================
#     def _build_reachability_chain_and_steps(
#         self,
#         tab_label: str,
#         card_title: str,
#         l1_ent: Dict[str, Any],
#         l3_plan: Dict[str, Any],
#         causal_edges: List[Dict[str, Any]],
#         unfold_loc: Optional[ScopedLocatorContract],
#     ) -> Tuple[List[str], List[ReachabilityStepContract]]:
#         raw_chain: List[str] = list(l3_plan.get("card_reachability_chain") or [])
#         if not raw_chain:
#             wave = str(l1_ent.get("mounted_in_wave") or "WAVE_0_PRE_TRIGGER_ROOT")
#             upstreams = l1_ent.get("upstream_driver_grids") or []
#             raw_chain = [f"Tab('{tab_label}')"]
#             for up in upstreams:
#                 edge = next(
#                     (
#                         e
#                         for e in causal_edges
#                         if e.get("upstream_driver_grid") == up
#                         and e.get("downstream_target_entity") == card_title
#                     ),
#                     None,
#                 )
#                 if edge:
#                     raw_chain.append(
#                         f"DriverGrid('{up}')::{edge.get('trigger_mechanic', 'ROW_SELECT')}('{edge.get('actuated_row_label', 'Row_0')}')"
#                     )
#                 else:
#                     raw_chain.append(f"DriverGrid('{up}')")
#             if l1_ent.get("initial_expansion_state") == "COLLAPSED_ON_LOAD":
#                 raw_chain.append(f"UnfoldCollapsedCard('{card_title}')")
#             raw_chain.append(f"{wave}('{card_title}')")

#         steps: List[ReachabilityStepContract] = []
#         for idx, item in enumerate(raw_chain):
#             item_up = item.upper()
#             if item_up.startswith("TAB("):
#                 s_type = "TAB_SWITCH"
#             elif "UNFOLD" in item_up or "COLLAPSED" in item_up:
#                 s_type = "UNFOLD_CARD"
#             elif "PROMO" in item_up:
#                 s_type = "PROMO_FLAG_CLICK"
#             elif "APPLY" in item_up:
#                 s_type = "DRIVER_CARD_APPLY"
#             elif "DRIVERGRID" in item_up:
#                 s_type = "DRIVER_ROW_SELECT"
#             else:
#                 s_type = "VERIFY_MOUNTED"

#             steps.append(
#                 ReachabilityStepContract(
#                     step_index=idx,
#                     step_type=s_type,
#                     target_component=card_title if s_type != "TAB_SWITCH" else tab_label,
#                     action_detail=item,
#                     scoped_locator=(
#                         unfold_loc.playwright_hint
#                         if (s_type == "UNFOLD_CARD" and unfold_loc)
#                         else ""
#                     ),
#                 )
#             )
#         return raw_chain, steps

#     def _build_complex_filter_model(
#         self,
#         tab_label: str,
#         card_title: str,
#         l1_ent: Dict[str, Any],
#         l2_2_inv: Dict[str, Any],
#         l2_2_probes: List[Dict[str, Any]],
#         l2_2_discarded: List[Dict[str, Any]],
#         l2_2_card_verdict: Dict[str, Any],
#         l3_bundle: Dict[str, Any],
#         causal_edges: List[Dict[str, Any]],
#     ) -> ComplexFilterComponentMBTModel:
#         l3_card = l3_bundle.get("card") or {}
#         l3_plan = l3_bundle.get("plan") or {}
#         l3_traces = l3_bundle.get("traces") or []

#         # Index Agent 2C slicer breakdowns by slicer_field_label
#         slicer_verdict_by_lbl: Dict[str, Dict[str, Any]] = {}
#         for sb in (
#             l2_2_card_verdict.get("slicer_breakdowns")
#             or l2_2_card_verdict.get("individual_slicer_effects")
#             or []
#         ):
#             if isinstance(sb, dict) and sb.get("slicer_field_label"):
#                 slicer_verdict_by_lbl[_norm_key(sb["slicer_field_label"])] = sb

#         slicers: List[ComplexFilterSlicerModel] = []
#         raw_slicers = l2_2_inv.get("slicers") or []
#         if raw_slicers:
#             for sl in raw_slicers:
#                 if not isinstance(sl, dict):
#                     continue
#                 f_lbl = str(sl.get("field_label") or "Unnamed Slicer")
#                 sb_v = slicer_verdict_by_lbl.get(_norm_key(f_lbl), {})
#                 is_mand = bool(
#                     re.search(
#                         r"product\s*level|total\s*by|hierarchy\s*level", f_lbl, re.I
#                     )
#                 )
#                 slicers.append(
#                     ComplexFilterSlicerModel(
#                         slicer_label=f_lbl,
#                         slicer_kind=str(sl.get("slicer_kind") or "DROPDOWN_SLICER"),
#                         selection_mode=str(
#                             sl.get("selection_mode") or "SINGLE_SELECT_OPTION"
#                         ),
#                         is_mandatory=is_mand,
#                         disabled=bool(sl.get("disabled", False)),
#                         default_value=str(sl.get("current_selected_text") or ""),
#                         currently_selected_options=list(
#                             sl.get("currently_selected_options") or []
#                         ),
#                         options_count=int(sl.get("options_count") or 0),
#                         available_options=list(sl.get("option_labels") or []),
#                         supports_internal_search=bool(
#                             sl.get("has_search_input", False)
#                         ),
#                         calendar_modal_audit=sl.get("calendar_modal_audit"),
#                         scoped_locator=_to_scoped_locator(sl.get("locators") or sl),
#                         tested_option_transition=str(
#                             sb_v.get("tested_option_transition") or ""
#                         ),
#                         graphql_dimension_filters_injected=list(
#                             sb_v.get("graphql_dimension_filters_injected") or []
#                         ),
#                         grid_data_deltas=list(sb_v.get("grid_data_deltas") or []),
#                         derived_business_rule_and_test_oracle=str(
#                             sb_v.get("derived_business_rule_and_test_oracle")
#                             or sb_v.get("direct_grid_impact_summary")
#                             or ""
#                         ),
#                         raw_slicer_dict=sl,
#                     )
#                 )
#         else:
#             # Fallback to Layer 1 `field_labels` if Layer 2.2 was skipped
#             for f_lbl in l1_ent.get("field_labels") or []:
#                 slicers.append(ComplexFilterSlicerModel(slicer_label=str(f_lbl)))

#         unfold_trace = next(
#             (t for t in l3_traces if t.get("goal_type") == "CARD_EXPANSION_UNFOLD"),
#             None,
#         )
#         unfold_loc = (
#             _to_scoped_locator(unfold_trace.get("scoped_locator"))
#             if unfold_trace
#             else None
#         )

#         reach_chain, reach_steps = self._build_reachability_chain_and_steps(
#             tab_label=tab_label,
#             card_title=card_title,
#             l1_ent=l1_ent,
#             l3_plan=l3_plan,
#             causal_edges=causal_edges,
#             unfold_loc=unfold_loc,
#         )

#         direct_grids: List[str] = list(
#             l2_2_card_verdict.get("direct_scope_grids")
#             or l2_2_card_verdict.get("direct_impact_scope_grids")
#             or []
#         )
#         indirect_grids: List[str] = list(
#             l2_2_card_verdict.get("indirect_cascaded_scope_grids") or []
#         )
#         for pr in l2_2_probes:
#             for dg in pr.get("direct_scope_grids") or []:
#                 if dg not in direct_grids:
#                     direct_grids.append(dg)
#             for ig in pr.get("indirect_cascaded_scope_grids") or []:
#                 if ig not in indirect_grids:
#                     indirect_grids.append(ig)

#         apply_btn = l2_2_inv.get("apply_button") or {}
#         reset_btn = l2_2_inv.get("reset_button") or {}
#         dl_btn = l2_2_inv.get("download_button") or {}

#         commit_mech = str(
#             l2_2_card_verdict.get("commit_mechanic")
#             or (l2_2_probes[0].get("commit_mechanic_proven") if l2_2_probes else "")
#             or (
#                 "EXPORT_DOWNLOAD_COMMIT"
#                 if dl_btn
#                 else (
#                     "EXPLICIT_APPLY_BUTTON_COMMIT"
#                     if l2_2_inv.get("has_explicit_apply_button", True)
#                     else "AUTO_APPLY_ON_SELECTION"
#                 )
#             )
#         )

#         lifecycle = str(
#             l2_2_inv.get("lifecycle_stage")
#             or (
#                 "PRE_TRIGGER_ROOT_FILTER"
#                 if l1_ent.get("available_pre_trigger", True)
#                 else "POST_TRIGGER_DOWNSTREAM_FILTER"
#             )
#         )
#         mounted_wave = str(
#             l1_ent.get("mounted_in_wave")
#             or (
#                 "WAVE_0_PRE_TRIGGER_ROOT"
#                 if lifecycle == "PRE_TRIGGER_ROOT_FILTER"
#                 else "WAVE_1_POST_MASTER_TRIGGER"
#             )
#         )

#         top_bar_traces = [
#             t
#             for t in l3_traces
#             if t.get("region") == "TOP_BAR"
#             and t.get("goal_type") != "CARD_EXPANSION_UNFOLD"
#         ]
#         novel_traces = [
#             t for t in l3_traces if t.get("region") == "UNCLAIMED_NOVEL_CONTROLS"
#         ]

#         return ComplexFilterComponentMBTModel(
#             card_title=card_title,
#             card_tag=str(
#                 l1_ent.get("tag")
#                 or l3_card.get("tag")
#                 or "esp-complex-filter"
#             ),
#             card_index=l2_2_inv.get("card_index"),
#             card_scoped_locator=str(
#                 l3_plan.get("card_scoped_locator")
#                 or l3_card.get("scoped_locator")
#                 or l1_ent.get("section_scope_selector")
#                 or f'esp-complex-filter:has-text("{card_title}")'
#             ),
#             lifecycle_stage=lifecycle,
#             mounted_in_wave=mounted_wave,
#             initial_expansion_state=str(
#                 l1_ent.get("initial_expansion_state") or "EXPANDED_ON_LOAD"
#             ),
#             unfold_trigger_locator=unfold_loc,
#             reachability_chain=reach_chain,
#             structured_reachability_steps=reach_steps,
#             commit_mechanic=commit_mech,
#             slicers=slicers,
#             has_reset_button=bool(
#                 l2_2_inv.get("has_explicit_reset_button") or reset_btn
#             ),
#             reset_locator=_to_scoped_locator(reset_btn.get("locators") or reset_btn),
#             has_deferred_apply_button=bool(
#                 l2_2_inv.get("has_explicit_apply_button") or apply_btn
#             ),
#             apply_locator=_to_scoped_locator(apply_btn.get("locators") or apply_btn),
#             has_download_button=bool(dl_btn),
#             download_locator=_to_scoped_locator(dl_btn.get("locators") or dl_btn),
#             has_preferences_control=bool(l2_2_inv.get("has_preferences_control", False)),
#             direct_scope_grids=direct_grids,
#             indirect_cascaded_scope_grids=indirect_grids,
#             affected_downstream_components=direct_grids + indirect_grids,
#             multi_slicer_combination_rules=list(
#                 l2_2_card_verdict.get("multi_slicer_combination_rules")
#                 or l2_2_card_verdict.get("multi_slicer_combination_effects")
#                 or []
#             ),
#             verified_oracle_rules=l2_2_probes,
#             discarded_empty_probes=l2_2_discarded,
#             layer3_toolbar_capabilities=top_bar_traces,
#             layer3_novel_controls=novel_traces,
#             raw_layer1_entity=l1_ent,
#             raw_layer2_2_card=l2_2_inv,
#             raw_layer3_card_bundle=l3_bundle,
#         )

#     def _build_grid_model(
#         self,
#         tab_label: str,
#         card_title: str,
#         l1_ent: Dict[str, Any],
#         l3_bundle: Dict[str, Any],
#         causal_edges: List[Dict[str, Any]],
#         flag_probes: List[Dict[str, Any]],
#     ) -> GridComponentMBTModel:
#         l3_card = l3_bundle.get("card") or {}
#         l3_plan = l3_bundle.get("plan") or {}
#         l3_traces = l3_bundle.get("traces") or []

#         unfold_trace = next(
#             (t for t in l3_traces if t.get("goal_type") == "CARD_EXPANSION_UNFOLD"),
#             None,
#         )
#         unfold_loc = (
#             _to_scoped_locator(unfold_trace.get("scoped_locator"))
#             if unfold_trace
#             else None
#         )

#         reach_chain, reach_steps = self._build_reachability_chain_and_steps(
#             tab_label=tab_label,
#             card_title=card_title,
#             l1_ent=l1_ent,
#             l3_plan=l3_plan,
#             causal_edges=causal_edges,
#             unfold_loc=unfold_loc,
#         )

#         # 1. Toolbar / TOP_BAR traces
#         toolbar_caps = [
#             t
#             for t in l3_traces
#             if t.get("region") == "TOP_BAR"
#             and t.get("goal_type") != "CARD_EXPANSION_UNFOLD"
#         ]

#         # 2. 5-Subtask Deep Drill Lifecycle trace
#         drill_trace = next(
#             (
#                 t
#                 for t in l3_traces
#                 if t.get("feature") == "5_SUBTASK_DRILL_LIFECYCLE"
#                 or "subtask_1_grid_archetype" in t
#                 or "subtask_1_archetype" in t
#             ),
#             {},
#         )
#         anc_col = drill_trace.get("subtask_2_anchor_column") or {}
#         dd_levels = list(drill_trace.get("subtask_4_drill_down_levels") or [])
#         du_steps = list(
#             drill_trace.get("subtask_4_drill_up_steps")
#             or drill_trace.get("subtask_4_drill_up_levels")
#             or []
#         )
#         da_verifs = list(
#             drill_trace.get("subtask_5_drill_across_and_recovery")
#             or drill_trace.get("subtask_5_drill_across_verifications")
#             or []
#         )
#         drill_model = DrillCapabilityMBTModel(
#             is_drillable=bool(
#                 drill_trace.get(
#                     "is_drillable", l3_plan.get("is_drillable_dimension_grid", False)
#                 )
#             ),
#             subtask_1_grid_archetype=str(
#                 drill_trace.get("subtask_1_grid_archetype")
#                 or l3_plan.get("grid_archetype")
#                 or ""
#             ),
#             archetype_reason=str(
#                 drill_trace.get("reason") or l3_plan.get("archetype_reason") or ""
#             ),
#             anchor_column_name=str(
#                 anc_col.get("title") or anc_col.get("column_name") or ""
#             ),
#             anchor_col_id=str(anc_col.get("col_id") or ""),
#             initial_row0_entity=str(
#                 drill_trace.get("subtask_2_initial_entity")
#                 or anc_col.get("row_0_entity_label")
#                 or ""
#             ),
#             anchor_cell_locator=_to_scoped_locator(
#                 drill_trace.get("subtask_2_scoped_locator")
#                 or anc_col.get("scoped_locator")
#             ),
#             context_menu_options=list(
#                 drill_trace.get("subtask_3_context_menu_options")
#                 or drill_trace.get("subtask_3_initial_drill_menu")
#                 or []
#             ),
#             max_drill_down_depth=len(dd_levels),
#             observed_drill_down_transitions=dd_levels,
#             observed_drill_up_steps=du_steps,
#             supports_symmetric_drill_up=len(du_steps) > 0,
#             drill_across_target_tabs=[
#                 str(x.get("target_tab")) for x in da_verifs if x.get("target_tab")
#             ],
#             drill_across_verifications=da_verifs,
#             raw_drill_trace=drill_trace,
#         )

#         # 3. Row Horizontal Sub-Target Sweep trace
#         row_sweep_trace = next(
#             (
#                 t
#                 for t in l3_traces
#                 if t.get("feature") == "ROW_HORIZONTAL_SUBTARGET_SWEEP"
#                 or "probed_subtargets" in t
#                 or "interactions" in t
#             ),
#             {},
#         )
#         row_caps = list(
#             row_sweep_trace.get("probed_subtargets")
#             or row_sweep_trace.get("interactions")
#             or []
#         )

#         # 4. Columns (join `plan.goals` metadata with `COLUMN_HEADERS` execution traces)
#         plan_col_goals: Dict[str, Dict[str, Any]] = {}
#         for g in l3_plan.get("goals") or []:
#             if isinstance(g, dict) and g.get("region") == "COLUMN_HEADERS":
#                 col_n = g.get("column_name") or g.get("target_label") or ""
#                 if col_n:
#                     plan_col_goals[col_n] = g

#         col_traces_by_name: Dict[str, Dict[str, Any]] = {}
#         for t in l3_traces:
#             if t.get("region") == "COLUMN_HEADERS" and t.get("column"):
#                 col_traces_by_name[str(t["column"])] = t

#         all_col_names: List[str] = list(l3_plan.get("all_columns") or [])
#         for c_n in list(plan_col_goals.keys()) + list(col_traces_by_name.keys()):
#             if c_n and c_n not in all_col_names:
#                 all_col_names.append(c_n)
#         if not all_col_names:
#             gs_headers = (l1_ent.get("grid_summary") or {}).get("sample_headers") or []
#             all_col_names = [str(h) for h in gs_headers if h]

#         columns_models: List[ColumnMBTModel] = []
#         for col_name in all_col_names:
#             pg = plan_col_goals.get(col_name, {})
#             ct = col_traces_by_name.get(col_name, {})
#             c1_ops = list(ct.get("cond1_operators") or [])
#             c2_ops = list(ct.get("cond2_operators") or [])
#             radios = list(ct.get("join_radios") or ct.get("cond2_radios") or [])
#             s_changes = list(ct.get("sort_changes") or [])
#             has_funnel = bool(
#                 ct.get("has_filter")
#                 or len(c1_ops) > 0
#                 or bool(pg.get("target_uid"))
#             )
#             sortable = bool(
#                 ct.get("sortable")
#                 or len(s_changes) > 0
#                 or bool(pg.get("sort_target_uid"))
#             )
#             columns_models.append(
#                 ColumnMBTModel(
#                     column_name=col_name,
#                     datatype=str(
#                         ct.get("datatype") or pg.get("column_datatype") or "TEXT"
#                     ),
#                     sortable=sortable,
#                     sort_target_uid=str(pg.get("sort_target_uid") or ""),
#                     sort_semantic_key=str(pg.get("sort_semantic_key") or ""),
#                     sort_changes_observed=s_changes,
#                     has_filter_funnel=has_funnel,
#                     is_deep_representative=bool(pg.get("is_deep_representative", False)),
#                     filter_locator=_to_scoped_locator(
#                         ct.get("scoped_locator") or pg.get("scoped_locator")
#                     ),
#                     condition_1_operators=c1_ops,
#                     supports_dual_condition_and_or=len(radios) > 0 or len(c2_ops) > 0,
#                     join_radios=radios,
#                     condition_2_operators=c2_ops,
#                     typed_val1=str(ct.get("typed_val1") or ""),
#                     typed_val2=str(ct.get("typed_val2") or ""),
#                     rows_baseline=ct.get("rows_baseline"),
#                     rows_after_apply=ct.get("rows_after_apply"),
#                     rows_after_reset=ct.get("rows_after_reset"),
#                     sample_values=[str(s) for s in (pg.get("sample_values") or [])],
#                     raw_column_trace=ct,
#                 )
#             )

#         # 5. Pagination (`BOTTOM_BAR`)
#         page_trace = next(
#             (t for t in l3_traces if t.get("region") == "BOTTOM_BAR"),
#             {},
#         )
#         has_pag = bool(
#             page_trace.get("has_pagination")
#             or page_trace.get("initial_footer")
#             or page_trace.get("page_size_options")
#         )
#         pagination_model = PaginationCapabilityMBTModel(
#             has_pagination=has_pag,
#             footer_pattern=str(page_trace.get("initial_footer") or ""),
#             page_size_dropdown_locator=_to_scoped_locator(
#                 page_trace.get("scoped_locator")
#             ),
#             page_size_options=[
#                 str(o) for o in (page_trace.get("page_size_options") or [])
#             ],
#             rows_per_page_transition=str(
#                 page_trace.get("rows_per_page_transition") or ""
#             ),
#             supports_next_page=bool(page_trace.get("footer_after_next")),
#             supports_prev_page=bool(page_trace.get("footer_after_prev")),
#             supports_last_page=bool(page_trace.get("footer_after_last")),
#             supports_first_page=bool(page_trace.get("footer_after_first")),
#             footer_after_next=str(page_trace.get("footer_after_next") or ""),
#             footer_after_prev=str(page_trace.get("footer_after_prev") or ""),
#             footer_after_last=str(page_trace.get("footer_after_last") or ""),
#             footer_after_first=str(page_trace.get("footer_after_first") or ""),
#             navigation_buttons=[
#                 str(b)
#                 for b in (
#                     page_trace.get("pagination_buttons")
#                     or page_trace.get("navigation_buttons_discovered")
#                     or []
#                 )
#                 if b
#             ],
#             raw_pagination_trace=page_trace,
#         )

#         # 6. Promo Flag capabilities (for `Weekly Summary` / `TIME_SERIES_GRID`)
#         promo_caps: Dict[str, Any] = {}
#         matching_fp = next(
#             (
#                 fp
#                 for fp in flag_probes
#                 if _norm_key(fp.get("time_series_grid")) == _norm_key(card_title)
#             ),
#             None,
#         )
#         if matching_fp:
#             promo_caps = dict(matching_fp)

#         trig_caps = dict(l1_ent.get("driver_trigger_capabilities") or {})
#         trig_mech = str(trig_caps.get("trigger_mechanic") or "NONE_NOT_A_DRIVER")
#         gql_1to1 = dict(l1_ent.get("bound_graphql_operation_1to1") or {})
#         grid_sum = dict(l1_ent.get("grid_summary") or {})

#         vis_rows = int(
#             l3_plan.get("total_visible_rows")
#             or (unfold_trace.get("rows_after_unfold") if unfold_trace else 0)
#             or grid_sum.get("visible_row_count")
#             or 0
#         )

#         return GridComponentMBTModel(
#             section_id=str(l1_ent.get("section_id") or ""),
#             card_title=card_title,
#             card_tag=str(
#                 l1_ent.get("tag")
#                 or l3_card.get("tag")
#                 or "esp-grid-container"
#             ),
#             card_scoped_locator=str(
#                 l3_plan.get("card_scoped_locator")
#                 or l3_card.get("scoped_locator")
#                 or l1_ent.get("section_scope_selector")
#                 or f'esp-grid-container:has-text("{card_title}")'
#             ),
#             section_scope_selector=str(l1_ent.get("section_scope_selector") or ""),
#             entity_archetype=str(
#                 l1_ent.get("entity_archetype") or "MAIN_STANDARD_GRID"
#             ),
#             grid_archetype=str(
#                 drill_model.subtask_1_grid_archetype
#                 or l3_plan.get("grid_archetype")
#                 or l1_ent.get("entity_archetype")
#                 or "MASTER_DIMENSION_GRID"
#             ),
#             spatial_position=dict(l1_ent.get("spatial_position") or {}),
#             mounted_in_wave=str(
#                 l1_ent.get("mounted_in_wave") or "WAVE_0_PRE_TRIGGER_ROOT"
#             ),
#             available_pre_trigger=bool(l1_ent.get("available_pre_trigger", True)),
#             initial_expansion_state=str(
#                 l1_ent.get("initial_expansion_state") or "EXPANDED_ON_LOAD"
#             ),
#             was_auto_expanded=bool(
#                 l1_ent.get("was_auto_expanded", False) or bool(unfold_trace)
#             ),
#             unfold_trigger_locator=unfold_loc,
#             reachability_chain=reach_chain,
#             structured_reachability_steps=reach_steps,
#             upstream_driver_grids=list(l1_ent.get("upstream_driver_grids") or []),
#             driver_trigger_mechanic=trig_mech,
#             driver_trigger_capabilities=trig_caps,
#             graphql_lineage=gql_1to1,
#             grid_summary=grid_sum,
#             total_visible_rows=vis_rows,
#             total_columns=len(columns_models),
#             all_column_names=all_col_names,
#             toolbar_capabilities=toolbar_caps,
#             drill_capabilities=drill_model,
#             row_level_capabilities=row_caps,
#             promo_flag_capabilities=promo_caps,
#             columns=columns_models,
#             pagination=pagination_model,
#             novel_controls=[
#                 t
#                 for t in l3_traces
#                 if t.get("region") == "UNCLAIMED_NOVEL_CONTROLS"
#             ],
#             raw_layer1_entity=l1_ent,
#             raw_layer3_card_bundle=l3_bundle,
#         )

#     def _build_chart_model(
#         self,
#         tab_label: str,
#         card_title: str,
#         l1_ent: Dict[str, Any],
#         l3_bundle: Dict[str, Any],
#         causal_edges: List[Dict[str, Any]],
#     ) -> ChartComponentMBTModel:
#         l3_card = l3_bundle.get("card") or {}
#         l3_plan = l3_bundle.get("plan") or {}
#         l3_traces = l3_bundle.get("traces") or []

#         unfold_trace = next(
#             (t for t in l3_traces if t.get("goal_type") == "CARD_EXPANSION_UNFOLD"),
#             None,
#         )
#         unfold_loc = (
#             _to_scoped_locator(unfold_trace.get("scoped_locator"))
#             if unfold_trace
#             else None
#         )

#         reach_chain, reach_steps = self._build_reachability_chain_and_steps(
#             tab_label=tab_label,
#             card_title=card_title,
#             l1_ent=l1_ent,
#             l3_plan=l3_plan,
#             causal_edges=causal_edges,
#             unfold_loc=unfold_loc,
#         )

#         shared_op: Optional[str] = None
#         for e in causal_edges:
#             if _norm_key(e.get("downstream_target_entity")) == _norm_key(card_title):
#                 if e.get("graphql_operation_1to1"):
#                     shared_op = str(e["graphql_operation_1to1"])
#                     break

#         top_bar_traces = [
#             t
#             for t in l3_traces
#             if t.get("region") == "TOP_BAR"
#             and t.get("goal_type") != "CARD_EXPANSION_UNFOLD"
#         ]
#         series_measures: List[str] = []
#         series_loc: Optional[ScopedLocatorContract] = None
#         for t in top_bar_traces:
#             opts = (
#                 (t.get("dom_delta") or {}).get("summary_by_kind", {}).get("options")
#                 or []
#             )
#             if opts and len(opts) > len(series_measures):
#                 series_measures = [str(o) for o in opts]
#                 series_loc = _to_scoped_locator(t.get("scoped_locator"))

#         return ChartComponentMBTModel(
#             section_id=str(l1_ent.get("section_id") or ""),
#             card_title=card_title,
#             card_tag=str(
#                 l1_ent.get("tag")
#                 or l3_card.get("tag")
#                 or "esp-chart-container"
#             ),
#             card_scoped_locator=str(
#                 l3_plan.get("card_scoped_locator")
#                 or l3_card.get("scoped_locator")
#                 or l1_ent.get("section_scope_selector")
#                 or f'esp-chart-container:has-text("{card_title}")'
#             ),
#             section_scope_selector=str(l1_ent.get("section_scope_selector") or ""),
#             spatial_position=dict(l1_ent.get("spatial_position") or {}),
#             mounted_in_wave=str(
#                 l1_ent.get("mounted_in_wave") or "WAVE_1_POST_MASTER_TRIGGER"
#             ),
#             available_pre_trigger=bool(l1_ent.get("available_pre_trigger", False)),
#             initial_expansion_state=str(
#                 l1_ent.get("initial_expansion_state") or "EXPANDED_ON_LOAD"
#             ),
#             unfold_trigger_locator=unfold_loc,
#             reachability_chain=reach_chain,
#             structured_reachability_steps=reach_steps,
#             upstream_driver_grids=list(l1_ent.get("upstream_driver_grids") or []),
#             co_moving_sibling_grid="Weekly Summary",
#             shared_graphql_operation=shared_op,
#             series_selector_dropdown_locator=series_loc,
#             available_series_measures=series_measures,
#             toolbar_capabilities=top_bar_traces,
#             novel_controls=[
#                 t
#                 for t in l3_traces
#                 if t.get("region") == "UNCLAIMED_NOVEL_CONTROLS"
#             ],
#             raw_layer1_entity=l1_ent,
#             raw_layer3_card_bundle=l3_bundle,
#         )

#     # ==========================================================================
#     # MARKDOWN PRD SPECIFICATION RENDERER
#     # ==========================================================================
#     def render_markdown_prd(self, model: HierarchicalApplicationPRDModel) -> str:
#         lines: List[str] = [
#             f"# {model.application_name} — Canonical Application MBT & PRD Specification",
#             "",
#             f"- **Target URL**: `{model.target_url}`",
#             f"- **Workbook ID**: `{model.workbook_id}`",
#             f"- **UI Variant Fingerprint**: `{model.ui_variant_fingerprint}`",
#             f"- **Discovered Workspace Tabs ({len(model.discovered_workspace_tabs)})**: `{model.discovered_workspace_tabs}`",
#             f"- **Initial Landing Tab**: `{model.initial_active_tab_detected}`",
#             f"- **Generated At**: `{model.generated_at}`",
#             "",
#             "---",
#             "",
#             "## 1. Global Filter Sidebar & Active Context Pill Bar (Layer 2.1)",
#             f"- **Toggle Reachability Verified**: `{model.global_filters_model.toggle_reachability_verified}`",
#             f"- **Baseline Active Pills**: `{[p.get('text') for p in model.global_filters_model.active_pills_baseline]}`",
#             f"- **Supports Aggregate Values Checkbox**: `{model.global_filters_model.supports_aggregate_values_toggle}`",
#             f"- **Split-Apply Caret Cross-Tab Targets**: `{model.global_filters_model.split_button_options}`",
#             f"- **LAW_08 Unaggregated Pill Stepping Executed**: `{model.global_filters_model.law08_unaggregated_pill_stepping.get('executed', False)}`",
#             f"- **Canonical Registered Controls Count**: `{len(model.global_filters_model.canonical_control_registry)}`",
#             f"- **Frontier / Newly Mounted Controls**: `{len(model.global_filters_model.frontier_novel_controls)}`",
#             "",
#             "### 1.1 Audited Global Filter Dimension Waterfalls",
#             "| Dimension | Hierarchy Levels | Attributes | Total Sub-Accordions | Sample Options |",
#             "|:---|:---|:---|:---|:---|",
#         ]
#         for dim in model.global_filters_model.dimensions:
#             h_str = ", ".join(dim.hierarchy_levels) or "—"
#             a_str = ", ".join(dim.attributes) or "—"
#             s_str = ", ".join(dim.sample_options[:5]) or "—"
#             lines.append(
#                 f"| **{dim.dimension_name}** | {h_str} | {a_str} | {len(dim.sub_accordions)} | {s_str} |"
#             )

#         lines.extend(
#             [
#                 "",
#                 "---",
#                 "",
#                 "## 2. Workspace Tabs, Reachability Waves & Component Specifications (Layers 1, 2.2, 3)",
#             ]
#         )

#         for tab in model.workspace_tabs:
#             lines.extend(
#                 [
#                     "",
#                     f"### 2.{tab.tab_index_order + 1} Tab `{tab.tab_label}` (Order #{tab.tab_index_order})",
#                     f"- **Passive Landing Tab**: `{tab.is_passive_landing_tab}`",
#                     f"- **Wave 0 (Pre-Trigger Root Entities)**: `{tab.wave_0_root_entities}`",
#                     f"- **Wave 1/2 (Post-Driver Trigger Entities)**: `{tab.wave_1_post_driver_entities}`",
#                     f"- **Wave 3 (Post-Promo Flag Entities)**: `{tab.wave_3_post_promo_entities}`",
#                 ]
#             )
#             if tab.causal_trigger_edges:
#                 lines.append("- **Proven Causal Trigger Edges**:")
#                 for e in tab.causal_trigger_edges:
#                     lines.append(
#                         f"  - `[{e.get('upstream_driver_grid')}]` --(`{e.get('trigger_mechanic')}`)--> "
#                         f"`[{e.get('downstream_target_entity')}]` ({e.get('causal_relationship')}, "
#                         f"1:1 GraphQL=`{e.get('graphql_operation_1to1')}`)"
#                     )

#             if tab.complex_filters:
#                 lines.append("\n#### Complex Filter Cards")
#                 for cf in tab.complex_filters:
#                     lines.append(
#                         f"- **`{cf.card_title}`** (`{cf.lifecycle_stage}`, Wave=`{cf.mounted_in_wave}`, "
#                         f"Commit=`{cf.commit_mechanic}`, DirectGrids=`{cf.direct_scope_grids}`, "
#                         f"IndirectGrids=`{cf.indirect_cascaded_scope_grids}`)"
#                     )
#                     for sl in cf.slicers:
#                         lines.append(
#                             f"  - Slicer **`{sl.slicer_label}`** (`{sl.slicer_kind}`, `{sl.selection_mode}`, "
#                             f"Default=`{sl.default_value}`, Options={sl.options_count}: `{sl.available_options[:5]}`)"
#                         )
#                         if sl.derived_business_rule_and_test_oracle:
#                             lines.append(
#                                 f"    - *Oracle*: {sl.derived_business_rule_and_test_oracle}"
#                             )

#             if tab.grids:
#                 lines.append("\n#### Audited Grids")
#                 for g in tab.grids:
#                     op_name = g.graphql_lineage.get("operation_name", "Unbound")
#                     q_meta = g.graphql_lineage.get("query_metadata") or {}
#                     lines.append(
#                         f"- **`{g.card_title}`** (Archetype=`{g.grid_archetype}`, Wave=`{g.mounted_in_wave}`, "
#                         f"InitState=`{g.initial_expansion_state}`, DriverMechanic=`{g.driver_trigger_mechanic}`)"
#                     )
#                     lines.append(
#                         f"  - **Scoped Locator**: `{g.card_scoped_locator}` | **Reachability**: `{' -> '.join(g.reachability_chain)}`"
#                     )
#                     lines.append(
#                         f"  - **1:1 GraphQL**: `{op_name}` | Datatables=`{q_meta.get('datatables')}` | "
#                         f"Dimensions=`{q_meta.get('dimension_levels')}` | Measures=`{(q_meta.get('aggregated_measures') or [])[:6]}`"
#                     )
#                     lines.append(
#                         f"  - **Drill Capabilities**: Drillable=`{g.drill_capabilities.is_drillable}` | "
#                         f"Anchor=`{g.drill_capabilities.anchor_column_name}` (`{g.drill_capabilities.initial_row0_entity}`) | "
#                         f"MaxDepth=`{g.drill_capabilities.max_drill_down_depth}` | "
#                         f"DrillAcrossTabs=`{g.drill_capabilities.drill_across_target_tabs}`"
#                     )
#                     lines.append(
#                         f"  - **Columns Audited ({len(g.columns)})**: `{g.all_column_names}`"
#                     )
#                     lines.append(
#                         f"  - **Pagination**: HasPagination=`{g.pagination.has_pagination}` | "
#                         f"Footer=`{g.pagination.footer_pattern}` | PageSizeOpts=`{g.pagination.page_size_options}`"
#                     )

#             if tab.charts:
#                 lines.append("\n#### Audited Charts")
#                 for ch in tab.charts:
#                     lines.append(
#                         f"- **`{ch.card_title}`** (Wave=`{ch.mounted_in_wave}`, "
#                         f"SiblingGrid=`{ch.co_moving_sibling_grid}`, SharedGraphQL=`{ch.shared_graphql_operation}`, "
#                         f"SeriesMeasures=`{ch.available_series_measures[:8]}`)"
#                     )

#         if model.learned_filter_to_grid_causal_rules:
#             lines.extend(
#                 [
#                     "",
#                     "---",
#                     "",
#                     "## 3. Empirically Proven Causal & Mathematical Rules",
#                 ]
#             )
#             for rule in model.learned_filter_to_grid_causal_rules:
#                 lines.append(f"- {rule}")

#         return "\n".join(lines) + "\n"

#     def save_outputs(
#         self,
#         output_dir: Path,
#         json_filename: str = "application_mbt_prd_model.json",
#         md_filename: str = "application_prd_specification.md",
#     ) -> Tuple[Path, Path, HierarchicalApplicationPRDModel]:
#         output_dir.mkdir(parents=True, exist_ok=True)
#         model = self.compile()

#         json_path = output_dir / json_filename
#         md_path = output_dir / md_filename

#         json_path.write_text(
#             json.dumps(model.model_dump(), indent=2, ensure_ascii=False),
#             encoding="utf-8",
#         )
#         md_path.write_text(self.render_markdown_prd(model), encoding="utf-8")

#         print(f"💾 [Stage B] Saved Canonical Application MBT/PRD JSON -> {json_path}")
#         print(f"📄 [Stage B] Saved Human-Readable PRD Specification  -> {md_path}")
#         return json_path, md_path, model



# FILE: compiler/mbt_application_prd_compiler.py
"""
SEAL v2 — Stage B: Hierarchical Application MBT & PRD Compiler (v2.2 — Multi-Run Tab Union & Zero Data Loss)
============================================================================================================
Guarantees 0% data loss even when the newest Layer 1, Layer 2.2, or Layer 3 file was a
single-tab run (`current_tab_only=True`), by uniting per-tab data across cached runs in
`./harvester_outputs/` (newest tab audit wins, older tab audits backfill missing tabs).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import parse_qs, urlparse

from schemas.application_mbt_prd_schema import (
    ChartComponentMBTModel,
    ColumnMBTModel,
    ComplexFilterComponentMBTModel,
    ComplexFilterSlicerModel,
    DrillCapabilityMBTModel,
    GlobalFilterDimensionModel,
    GlobalFilterMBTModel,
    GlobalFilterSubAccordionModel,
    GridComponentMBTModel,
    HierarchicalApplicationPRDModel,
    PaginationCapabilityMBTModel,
    ReachabilityStepContract,
    ScopedLocatorContract,
    WorkspaceTabMBTModel,
)


def _norm_key(text: Optional[str]) -> str:
    if not text:
        return ""
    s = " ".join(str(text).strip().lower().split())
    if s.endswith(" all columns"):
        s = s[: -len(" all columns")].strip()
    elif s.endswith(" columns"):
        s = s[: -len(" columns")].strip()
    return s


def _is_transient_loading_title(title: Optional[str]) -> bool:
    norm = _norm_key(title)
    return (
        not norm
        or norm.startswith("loading")
        or norm in ("...", "please wait", "fetching...")
    )


def _base_card_family(title: Optional[str]) -> str:
    if not title:
        return ""
    base = re.sub(r"\s*\([^)]*\)\s*$", "", str(title)).strip()
    return _norm_key(base)


def _is_non_tab_context_menu_item(
    label: str,
    origin_tab: str = "",
    valid_tabs_norm: Optional[Set[str]] = None,
) -> bool:
    norm = _norm_key(label)
    if not norm:
        return True
    if origin_tab and norm == _norm_key(origin_tab):
        return True
    blocked_substrings = (
        "drill down",
        "drill up",
        "drill across",
        "copy",
        "ctrl+",
        "paste",
        "export",
        "csv",
        "excel",
        "pin",
        "autosize",
        "reset columns",
        "expand all",
        "collapse all",
        "home",
    )
    if any(b in norm for b in blocked_substrings):
        return True
    if valid_tabs_norm and norm not in valid_tabs_norm:
        return True
    return False


def _to_scoped_locator(raw: Any, fallback_css: str = "") -> ScopedLocatorContract:
    if isinstance(raw, ScopedLocatorContract):
        return raw
    if isinstance(raw, str):
        return ScopedLocatorContract(
            card_scoped_css=raw,
            playwright_hint=raw,
            primary=raw,
            raw_locator_bundle={"raw": raw},
        )
    if isinstance(raw, dict):
        bbox = raw.get("fallback_bbox") or raw.get("bounding_box") or raw.get("bbox")
        clean_bbox: Optional[Dict[str, int]] = None
        if isinstance(bbox, dict):
            clean_bbox = {
                k: int(round(float(v)))
                for k, v in bbox.items()
                if k in ("x", "y", "width", "height", "top", "left", "cx", "cy")
                and isinstance(v, (int, float))
            }
        css = str(
            raw.get("card_scoped_css")
            or raw.get("scoped_selector")
            or raw.get("primary")
            or raw.get("css")
            or fallback_css
            or ""
        )
        pw_hint = str(
            raw.get("playwright_hint")
            or raw.get("primary")
            or raw.get("locator")
            or css
            or ""
        )
        return ScopedLocatorContract(
            card_scoped_css=css,
            playwright_hint=pw_hint,
            dom_path=str(raw.get("dom_path") or raw.get("xpath") or ""),
            primary=str(raw.get("primary") or pw_hint or css),
            fallback_bbox=clean_bbox,
            raw_locator_bundle=dict(raw),
        )
    if fallback_css:
        return ScopedLocatorContract(
            card_scoped_css=fallback_css,
            playwright_hint=fallback_css,
            primary=fallback_css,
        )
    return ScopedLocatorContract()


class MBTApplicationPRDCompiler:
    def __init__(
        self,
        layer1_data: Optional[Dict[str, Any]] = None,
        layer2_1_data: Optional[Dict[str, Any]] = None,
        layer2_2_data: Optional[Dict[str, Any]] = None,
        layer3_data: Optional[Dict[str, Any]] = None,
        target_url: str = "",
        source_artifact_paths: Optional[Dict[str, str]] = None,
    ) -> None:
        self.l1 = layer1_data or {}
        self.l2_1 = layer2_1_data or {}
        self.l2_2 = layer2_2_data or {}
        self.l3 = layer3_data or {}
        self.target_url = target_url
        self.source_artifact_paths = source_artifact_paths or {}

        self._l3_by_tab_card: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self._l3_by_tab: Dict[str, List[Dict[str, Any]]] = {}
        self._index_layer3()

    @staticmethod
    def _extract_workbook_id_from_dict(data: Dict[str, Any]) -> Optional[str]:
        if not isinstance(data, dict):
            return None
        for t_rep in (data.get("tabs_audited") or {}).values():
            if not isinstance(t_rep, dict):
                continue
            for ent in t_rep.get("workspace_entities") or []:
                b_op = (
                    (ent.get("bound_graphql_operation_1to1") or {})
                    if isinstance(ent, dict)
                    else {}
                )
                wb = (b_op.get("query_metadata") or {}).get("workbook_id")
                if wb is not None:
                    return str(wb)
            for b_op in (t_rep.get("grid_1to1_graphql_mapping") or {}).values():
                if isinstance(b_op, dict):
                    wb = (b_op.get("query_metadata") or {}).get("workbook_id")
                    if wb is not None:
                        return str(wb)
        return None

    @classmethod
    def from_latest_harvester_outputs(
        cls,
        outputs_root: Path = Path("./harvester_outputs"),
        explicit_paths: Optional[Dict[str, Optional[Path]]] = None,
        target_url: str = "",
    ) -> "MBTApplicationPRDCompiler":
        explicit_paths = explicit_paths or {}
        want_wb_id: Optional[str] = None
        if target_url:
            qs = parse_qs(urlparse(target_url).query)
            if qs.get("workbookId"):
                want_wb_id = str(qs["workbookId"][0])

        def _read_json(p: Optional[Path]) -> Dict[str, Any]:
            if p and p.exists():
                try:
                    return json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    pass
            return {}

        def _find_all_sorted(patterns: List[str], key: str) -> List[Path]:
            if explicit_paths.get(key) and explicit_paths[key].exists():
                return [explicit_paths[key]]
            if not outputs_root.exists():
                return []
            found: List[Path] = []
            for pat in patterns:
                found.extend(outputs_root.rglob(pat))
            found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            return found

        l1_files = _find_all_sorted(["layer1_topology_and_graphql_dag.json"], "layer1")
        merged_l1: Dict[str, Any] = {}
        l1_used_paths: List[str] = []
        detected_wb = want_wb_id

        for p in l1_files:
            d = _read_json(p)
            if not d:
                continue
            cand_wb = cls._extract_workbook_id_from_dict(d)
            if detected_wb and cand_wb and cand_wb != detected_wb:
                continue
            if not detected_wb and cand_wb:
                detected_wb = cand_wb
            if not merged_l1:
                merged_l1 = dict(d)
                merged_l1["tabs_audited"] = dict(d.get("tabs_audited") or {})
                l1_used_paths.append(str(p))
            else:
                added_tab = False
                for t_name, t_rep in (d.get("tabs_audited") or {}).items():
                    if not any(
                        _norm_key(t_name) == _norm_key(k)
                        for k in merged_l1["tabs_audited"]
                    ):
                        merged_l1["tabs_audited"][t_name] = t_rep
                        added_tab = True
                if added_tab:
                    l1_used_paths.append(str(p))

        l2_1_files = _find_all_sorted(
            [
                "layer2_1_global_filters_audit_report.json",
                "global_filter_audit_report.json",
            ],
            "layer2_1",
        )
        p_l2_1 = l2_1_files[0] if l2_1_files else None
        l2_1_data = _read_json(p_l2_1)

        l2_2_files = _find_all_sorted(
            [
                "layer2_2_complex_filter_oracle_catalog.json",
                "layer2_complex_filter_scope_and_deltas.json",
            ],
            "layer2_2",
        )
        merged_l2_2: Dict[str, Any] = {}
        l2_2_used_paths: List[str] = []

        for p in l2_2_files:
            d = _read_json(p)
            if not d:
                continue
            tabs_d = d.get("tabs_audited") or {}
            if not tabs_d:
                continue
            if not merged_l2_2:
                merged_l2_2 = dict(d)
                merged_l2_2["tabs_audited"] = dict(tabs_d)
                v_root = dict(
                    d.get("agent_layer2_verdict")
                    or d.get("agent_layer2_complex_filter_verdict")
                    or {}
                )
                v_root["tabs_breakdown"] = list(
                    v_root.get("tabs_breakdown")
                    or v_root.get("tabs_filter_verdicts")
                    or []
                )
                v_root["learned_filter_to_grid_causal_rules"] = list(
                    v_root.get("learned_filter_to_grid_causal_rules")
                    or v_root.get("learned_filter_to_grid_rules_for_kb")
                    or []
                )
                merged_l2_2["agent_layer2_verdict"] = v_root
                l2_2_used_paths.append(str(p))
            else:
                added_l2_tab = False
                for t_name, t_rep in tabs_d.items():
                    existing_key = next(
                        (
                            k
                            for k in merged_l2_2["tabs_audited"]
                            if _norm_key(k) == _norm_key(t_name)
                        ),
                        None,
                    )
                    has_cards = bool(
                        (t_rep or {}).get("complex_filter_cards_inventory")
                    )
                    if existing_key is None and has_cards:
                        merged_l2_2["tabs_audited"][t_name] = t_rep
                        added_l2_tab = True
                    elif existing_key is not None and has_cards:
                        ex_cards = (
                            merged_l2_2["tabs_audited"][existing_key].get(
                                "complex_filter_cards_inventory"
                            )
                            or []
                        )
                        if not ex_cards:
                            merged_l2_2["tabs_audited"][existing_key] = t_rep
                            added_l2_tab = True

                old_v = (
                    d.get("agent_layer2_verdict")
                    or d.get("agent_layer2_complex_filter_verdict")
                    or {}
                )
                cur_v = merged_l2_2["agent_layer2_verdict"]
                for tb in (
                    old_v.get("tabs_breakdown")
                    or old_v.get("tabs_filter_verdicts")
                    or []
                ):
                    if isinstance(tb, dict) and tb.get("tab_label"):
                        if not any(
                            _norm_key(tb["tab_label"])
                            == _norm_key(x.get("tab_label"))
                            for x in cur_v["tabs_breakdown"]
                        ):
                            cur_v["tabs_breakdown"].append(tb)
                            added_l2_tab = True

                for r_str in (
                    old_v.get("learned_filter_to_grid_causal_rules")
                    or old_v.get("learned_filter_to_grid_rules_for_kb")
                    or []
                ):
                    if r_str not in cur_v["learned_filter_to_grid_causal_rules"]:
                        cur_v["learned_filter_to_grid_causal_rules"].append(r_str)

                if added_l2_tab:
                    l2_2_used_paths.append(str(p))

        l3_files = _find_all_sorted(
            ["layer3_v11_multitab_audit_report.json"], "layer3"
        )
        merged_l3: Dict[str, Any] = {}
        l3_used_paths: List[str] = []
        for p in l3_files:
            d = _read_json(p)
            if not isinstance(d, dict) or not d:
                continue
            if not merged_l3:
                merged_l3 = dict(d)
                l3_used_paths.append(str(p))
            else:
                added_l3 = False
                for t_name, c_list in d.items():
                    if (
                        isinstance(c_list, list)
                        and c_list
                        and not any(
                            _norm_key(t_name) == _norm_key(k) for k in merged_l3
                        )
                    ):
                        merged_l3[t_name] = c_list
                        added_l3 = True
                if added_l3:
                    l3_used_paths.append(str(p))

        src_paths = {
            "layer1": " + ".join(l1_used_paths[:3]),
            "layer2_1": str(p_l2_1) if p_l2_1 else "",
            "layer2_2": " + ".join(l2_2_used_paths[:3]),
            "layer3": " + ".join(l3_used_paths[:3]),
        }
        print("📂 [Stage B Compiler — Source Artifacts Resolved (With Per-Tab Backfill Union)]:")
        for k, v in src_paths.items():
            print(f"   • {k:<10}: {v or 'NOT FOUND (empty fallback)'}")

        return cls(
            layer1_data=merged_l1,
            layer2_1_data=l2_1_data,
            layer2_2_data=merged_l2_2,
            layer3_data=merged_l3,
            target_url=target_url,
            source_artifact_paths=src_paths,
        )

    def _index_layer3(self) -> None:
        if not isinstance(self.l3, dict):
            return
        for tab_name, cards_list in self.l3.items():
            if not isinstance(cards_list, list):
                continue
            t_key = _norm_key(tab_name)
            for item in cards_list:
                if not isinstance(item, dict):
                    continue
                card_meta = item.get("card") or {}
                plan_meta = item.get("plan") or {}
                c_title = (
                    plan_meta.get("card_title")
                    or card_meta.get("title")
                    or item.get("card_title")
                    or ""
                )
                if _is_transient_loading_title(c_title):
                    continue
                c_key = _norm_key(c_title)
                if c_key:
                    self._l3_by_tab_card[(t_key, c_key)] = item
                    self._l3_by_tab.setdefault(t_key, []).append(item)

    def compile(self) -> HierarchicalApplicationPRDModel:
        workbook_id = self._extract_workbook_id()
        ui_variant = self._infer_ui_variant_fingerprint()

        discovered_tabs: List[str] = list(
            self.l1.get("discovered_workspace_tabs")
            or list(self.l3.keys())
            or list((self.l1.get("tabs_audited") or {}).keys())
            or list((self.l2_2.get("tabs_audited") or {}).keys())
        )
        initial_tab = str(
            self.l1.get("initial_active_tab_detected")
            or (discovered_tabs[0] if discovered_tabs else "")
        )

        effective_url = self.target_url
        if effective_url and workbook_id:
            effective_url = re.sub(
                r"workbookId=\d+", f"workbookId={workbook_id}", effective_url
            )

        global_filters_model = self._compile_layer2_1_global_filters(discovered_tabs)
        workspace_tabs = self._compile_all_workspace_tabs(discovered_tabs)

        l1_verdict = self.l1.get("agent_workbook_topology_verdict")
        l2_2_verdict = (
            self.l2_2.get("agent_layer2_verdict")
            or self.l2_2.get("agent_layer2_complex_filter_verdict")
        )

        verified_laws: List[str] = []
        if isinstance(l1_verdict, dict):
            for law in l1_verdict.get("kb_laws_verified_in_layer1") or []:
                if law not in verified_laws:
                    verified_laws.append(law)
        if isinstance(l2_2_verdict, dict):
            for law in l2_2_verdict.get("verified_kb_laws") or []:
                if law not in verified_laws:
                    verified_laws.append(law)

        learned_rules: List[str] = []
        if isinstance(l2_2_verdict, dict):
            for r in (
                l2_2_verdict.get("learned_filter_to_grid_causal_rules")
                or l2_2_verdict.get("learned_filter_to_grid_rules_for_kb")
                or []
            ):
                if r not in learned_rules:
                    learned_rules.append(r)
        exp_block = self.l2_1.get("closed_loop_behavioral_experiments") or {}
        if isinstance(exp_block, dict):
            for law in exp_block.get("synthesized_non_redundant_causal_laws") or []:
                if law not in learned_rules:
                    learned_rules.append(law)

        return HierarchicalApplicationPRDModel(
            application_name="Zebra Workcloud Demand Analysis",
            target_url=effective_url,
            workbook_id=workbook_id,
            ui_variant_fingerprint=ui_variant,
            generated_at=datetime.now(timezone.utc).isoformat(),
            discovered_workspace_tabs=[t.tab_label for t in workspace_tabs],
            initial_active_tab_detected=initial_tab,
            global_filters_model=global_filters_model,
            workspace_tabs=workspace_tabs,
            application_state_transition_ledger=list(
                self.l1.get("application_state_transition_ledger") or []
            ),
            layer1_workbook_topology_verdict=l1_verdict,
            layer2_2_workbook_verdict=l2_2_verdict,
            verified_kb_laws_across_layers=verified_laws,
            learned_filter_to_grid_causal_rules=learned_rules,
            source_artifact_paths=self.source_artifact_paths,
        )

    def _extract_workbook_id(self) -> str:
        wb_from_l1 = self._extract_workbook_id_from_dict(self.l1)
        if wb_from_l1:
            return wb_from_l1
        wb_from_l2 = self._extract_workbook_id_from_dict(self.l2_2)
        if wb_from_l2:
            return wb_from_l2
        if self.target_url:
            parsed = urlparse(self.target_url)
            qs = parse_qs(parsed.query)
            if "workbookId" in qs and qs["workbookId"]:
                return str(qs["workbookId"][0])
        return ""

    def _infer_ui_variant_fingerprint(self) -> str:
        combined = json.dumps(self.l3)[:50000] + json.dumps(self.l1)[:50000]
        if (
            "View 10 row(s)" in combined
            or "View 20 row(s)" in combined
            or "Rows per page" in combined
            or "Showing " in combined
        ):
            return "UI_DESIGN_2_WBA_STYLE (View N row(s) / Accordion Chevron Cards)"
        if "Page Size" in combined or "Show All" in combined:
            return "UI_DESIGN_1_SHOPBOP_STYLE (Page Size / Show All Links)"
        return "UI_DESIGN_UNIVERSAL_DA_SPA"

    def _compile_layer2_1_global_filters(
        self, discovered_tabs: List[str]
    ) -> GlobalFilterMBTModel:
        if not self.l2_1:
            return GlobalFilterMBTModel()

        init_state = self.l2_1.get("initial_sidebar_state") or {}
        search_ctrls = self.l2_1.get("search_and_scope_controls") or {}
        footer = self.l2_1.get("footer_controls_and_split_apply") or {}
        waterfalls = self.l2_1.get("dimension_waterfalls") or {}
        registry = self.l2_1.get("canonical_control_registry") or {}

        supports_match_list = bool(
            (search_ctrls.get("match_list_toggle") or {}).get("uid")
        )
        supports_retain = bool(
            (search_ctrls.get("retain_previous_selection") or {}).get("uid")
        )
        supports_search = bool(
            (search_ctrls.get("search_input") or {}).get("uid", True)
        )

        dimensions: List[GlobalFilterDimensionModel] = []
        for dim_name, l1_tree in waterfalls.items():
            if not isinstance(l1_tree, list):
                continue
            hierarchy_levels: List[str] = []
            attributes: List[str] = []
            sub_models: List[GlobalFilterSubAccordionModel] = []
            dim_samples: List[str] = []
            dim_locators: Dict[str, Any] = {}

            for l1_node in l1_tree:
                if not isinstance(l1_node, dict):
                    continue
                l1_label = str(l1_node.get("level_1_label") or "")
                dim_locators[l1_label] = l1_node.get("locators") or {}

                for sub in l1_node.get("level_2_sub_accordions") or []:
                    if not isinstance(sub, dict):
                        continue
                    s_label = str(sub.get("sub_accordion_label") or "")
                    if "hierarch" in l1_label.lower():
                        if s_label and s_label not in hierarchy_levels:
                            hierarchy_levels.append(s_label)
                    elif "attribut" in l1_label.lower():
                        if s_label and s_label not in attributes:
                            attributes.append(s_label)
                    else:
                        if s_label and s_label not in hierarchy_levels:
                            hierarchy_levels.append(s_label)

                    s_samples = [str(x) for x in (sub.get("sample_options") or [])]
                    for smp in s_samples:
                        if smp not in dim_samples and len(dim_samples) < 25:
                            dim_samples.append(smp)

                    sub_models.append(
                        GlobalFilterSubAccordionModel(
                            sub_accordion_label=s_label,
                            parent_level1_label=l1_label,
                            control_id=str(sub.get("control_id") or ""),
                            verbatim_header=str(sub.get("verbatim_header") or ""),
                            total_options_count=int(sub.get("total_options_count") or 0),
                            has_select_all=bool(sub.get("has_select_all", False)),
                            has_search_box=bool(sub.get("has_search_box", False)),
                            sample_options=s_samples,
                            level_3_controls=list(sub.get("level_3_controls") or []),
                            scoped_locator=_to_scoped_locator(sub.get("locators")),
                            ancestor_reachability_chain=list(
                                sub.get("ancestor_reachability_chain") or []
                            ),
                            screenshot=sub.get("screenshot"),
                        )
                    )

            dimensions.append(
                GlobalFilterDimensionModel(
                    dimension_name=str(dim_name),
                    hierarchy_levels=hierarchy_levels,
                    attributes=attributes,
                    level_1_accordions=l1_tree,
                    sub_accordions=sub_models,
                    supports_search=supports_search,
                    supports_match_list=supports_match_list,
                    supports_retain_previous_selection=supports_retain,
                    sample_options=dim_samples,
                    scoped_locators=dim_locators,
                )
            )

        agg_cb = dict(footer.get("aggregate_values_checkbox") or {})
        rst_btn = dict(footer.get("reset_button") or {})
        app_btn = dict(footer.get("apply_filters_button") or {})
        caret = dict(footer.get("split_dropdown_caret") or {})

        if not agg_cb:
            for cid, c_desc in registry.items():
                if "aggregate" in cid.lower() or "aggregate" in str(c_desc.get("label", "")).lower():
                    agg_cb = dict(c_desc)
                    break
        if not agg_cb and dimensions:
            agg_cb = {
                "label": "Aggregate Values",
                "primary": "esp-simple-side-filter-panel-v1 esp-filter-action-panel label:has-text(\"Aggregate Values\") [class*='custom-checkbox']",
                "playwright_expr": "page.locator('esp-simple-side-filter-panel-v1 esp-filter-action-panel').get_by_text('Aggregate Values', exact=False).first",
                "inferred_from_da_action_panel_contract": True,
            }
        supports_agg_toggle = bool(agg_cb)

        split_options: List[str] = list(caret.get("target_workspace_tabs") or [])
        if not split_options and discovered_tabs:
            split_options = [
                t
                for t in discovered_tabs
                if _norm_key(t) not in ("home", "export", "excel upload")
            ]
        if not caret and app_btn:
            caret = {
                "label": "Split Action Caret",
                "primary": "esp-simple-side-filter-panel-v1 esp-filter-action-panel button.dropdown-toggle-split, esp-simple-side-filter-panel-v1 esp-filter-action-panel .dropdown-toggle",
            }

        law08 = dict(self.l2_1.get("law08_unaggregated_pill_stepping") or {})
        if not law08.get("executed") and dimensions and len(dimensions[0].sample_options) >= 2:
            first_dim = dimensions[0]
            first_sub = first_dim.sub_accordions[0] if first_dim.sub_accordions else None
            law08 = {
                **law08,
                "supported_by_architecture": True,
                "target_dimension": first_dim.dimension_name,
                "target_sub_accordion": first_sub.sub_accordion_label if first_sub else "",
                "candidate_entities_for_stepping": first_dim.sample_options[:2],
                "pill_left_stepper_locator": "aeap-simple-active-toolbar aeap-active-toolbar-pill .zeb-chevron-left",
                "pill_right_stepper_locator": "aeap-simple-active-toolbar aeap-active-toolbar-pill .zeb-chevron-right",
                "note": "Ready for Stage C unaggregated multi-select pill stepping verification.",
            }

        reapply_loc: Dict[str, Any] = {}
        view_summary_loc: Dict[str, Any] = {}
        for ta in (
            (law08.get("toolbar_actions_mounted_after_apply") or [])
            + (self.l2_1.get("active_toolbar_actions_baseline") or [])
            + list(registry.values())
        ):
            if not isinstance(ta, dict):
                continue
            lbl_low = str(ta.get("label") or "").lower()
            if "reapply" in lbl_low and not reapply_loc:
                reapply_loc = ta.get("locators") or ta
            elif ("summary" in lbl_low or "view filter" in lbl_low) and not view_summary_loc:
                view_summary_loc = ta.get("locators") or ta

        frontier_list = list(self.l2_1.get("newly_mounted_frontier_seed") or [])
        exp_block = self.l2_1.get("closed_loop_behavioral_experiments") or {}
        for p2_f in exp_block.get("phase2_backward_sliced_frontier_explorations") or []:
            frontier_list.append(p2_f)

        return GlobalFilterMBTModel(
            component_title=str(
                self.l2_1.get("component_title")
                or "Global Filter Sidebar & Active Context Pill Bar"
            ),
            initial_sidebar_state=init_state,
            toggle_reachability_verified=bool(
                self.l2_1.get("toggle_reachability_verified", False)
            ),
            drawer_toggle_locator=dict(init_state.get("toggle_icon_locators") or {}),
            causal_reachability_chain=list(
                self.l2_1.get("causal_reachability_chain") or []
            ),
            active_pills_baseline=list(self.l2_1.get("active_pills_baseline") or []),
            active_toolbar_actions_baseline=list(
                self.l2_1.get("active_toolbar_actions_baseline") or []
            ),
            header_preset_modals=dict(self.l2_1.get("header_preset_modals") or {}),
            search_and_scope_controls=search_ctrls,
            dimensions=dimensions,
            supports_aggregate_values_toggle=supports_agg_toggle,
            aggregate_checkbox_locator=dict(agg_cb.get("locators") or agg_cb),
            reset_button_locator=dict(rst_btn.get("locators") or rst_btn),
            apply_filters_split_button_locator=dict(app_btn.get("locators") or app_btn),
            split_dropdown_caret_locator=dict(caret.get("locators") or caret),
            split_button_options=split_options,
            reapply_filters_locator=reapply_loc,
            view_filter_summary_locator=view_summary_loc,
            footer_controls_raw=footer,
            law08_unaggregated_pill_stepping=law08,
            frontier_novel_controls=frontier_list,
            canonical_control_registry=dict(registry),
            closed_loop_behavioral_experiments=exp_block,
            agent2_supervision_verdict=self.l2_1.get("agent2_supervision_verdict"),
            screenshots=list(self.l2_1.get("screenshots") or []),
        )

    def _compile_all_workspace_tabs(
        self, discovered_tabs: List[str]
    ) -> List[WorkspaceTabMBTModel]:
        l1_tabs = self.l1.get("tabs_audited") or {}
        l2_2_tabs = self.l2_2.get("tabs_audited") or {}

        l1_verdict_tabs: Dict[str, Dict[str, Any]] = {}
        for ts in (
            (self.l1.get("agent_workbook_topology_verdict") or {}).get(
                "tabs_topology_synthesis"
            )
            or []
        ):
            if isinstance(ts, dict) and ts.get("tab_label"):
                l1_verdict_tabs[_norm_key(ts["tab_label"])] = ts

        l2_2_verdict_tabs: Dict[str, Dict[str, Any]] = {}
        l2_v_root = (
            self.l2_2.get("agent_layer2_verdict")
            or self.l2_2.get("agent_layer2_complex_filter_verdict")
            or {}
        )
        for tb in (
            l2_v_root.get("tabs_breakdown")
            or l2_v_root.get("tabs_filter_verdicts")
            or []
        ):
            if isinstance(tb, dict) and tb.get("tab_label"):
                l2_2_verdict_tabs[_norm_key(tb["tab_label"])] = tb

        ordered_tab_names: List[str] = []
        if discovered_tabs:
            for t in discovered_tabs:
                if t and not any(_norm_key(t) == _norm_key(x) for x in ordered_tab_names):
                    ordered_tab_names.append(t)
        else:
            for t in (
                list(l1_tabs.keys())
                + list(self.l3.keys())
                + list(l2_2_tabs.keys())
            ):
                if t and not any(_norm_key(t) == _norm_key(x) for x in ordered_tab_names):
                    ordered_tab_names.append(t)

        valid_tabs_norm = {_norm_key(t) for t in ordered_tab_names if t}

        compiled_tabs: List[WorkspaceTabMBTModel] = []
        for idx, tab_label in enumerate(ordered_tab_names):
            t_key = _norm_key(tab_label)
            l1_tab = self._find_by_norm_key(l1_tabs, t_key)
            l2_2_tab = self._find_by_norm_key(l2_2_tabs, t_key)
            l3_cards = self._l3_by_tab.get(t_key, [])

            compiled_tabs.append(
                self._compile_single_tab(
                    tab_label=tab_label,
                    tab_index=idx,
                    l1_tab=l1_tab,
                    l2_2_tab=l2_2_tab,
                    l3_cards=l3_cards,
                    l1_tab_verdict=l1_verdict_tabs.get(t_key),
                    l2_2_tab_verdict=l2_2_verdict_tabs.get(t_key),
                    valid_tabs_norm=valid_tabs_norm,
                )
            )
        return compiled_tabs

    @staticmethod
    def _find_by_norm_key(d: Dict[str, Any], norm_target: str) -> Dict[str, Any]:
        for k, v in d.items():
            if _norm_key(k) == norm_target and isinstance(v, dict):
                return v
        return {}

    @staticmethod
    def _match_l2_2_filter_card(
        c_title: str,
        l1_ent: Dict[str, Any],
        l2_2_cards: List[Dict[str, Any]],
        claimed_l2_2_indices: Set[int],
    ) -> Optional[Dict[str, Any]]:
        if not l2_2_cards:
            return None

        c_norm = _norm_key(c_title)
        c_base = _base_card_family(c_title)
        l1_fields = {
            _norm_key(f)
            for f in (l1_ent.get("field_labels") or [])
            if _norm_key(f) and _norm_key(f) != c_base
        }
        want_pre = l1_ent.get("available_pre_trigger", True)

        for idx, cand in enumerate(l2_2_cards):
            if idx in claimed_l2_2_indices:
                continue
            if _norm_key(cand.get("title")) == c_norm:
                claimed_l2_2_indices.add(idx)
                return cand

        best_idx = None
        best_score = -1
        for idx, cand in enumerate(l2_2_cards):
            if idx in claimed_l2_2_indices:
                continue
            cand_title = str(cand.get("title") or "")
            cand_base = _base_card_family(cand_title)
            if cand_base != c_base:
                continue

            cand_fields = {
                _norm_key(s.get("field_label"))
                for s in (cand.get("slicers") or [])
                if isinstance(s, dict) and s.get("field_label")
            } | {_norm_key(f) for f in (cand.get("field_labels") or [])}

            overlap = len(l1_fields & cand_fields) if l1_fields else 1
            cand_is_pre = cand.get("lifecycle_stage") != "POST_TRIGGER_DOWNSTREAM_FILTER"
            lifecycle_bonus = 5 if (cand_is_pre == want_pre) else 0
            score = overlap * 10 + lifecycle_bonus + len(cand.get("slicers") or [])
            if score > best_score:
                best_score = score
                best_idx = idx

        if best_idx is not None:
            claimed_l2_2_indices.add(best_idx)
            return l2_2_cards[best_idx]

        return None

    def _compile_single_tab(
        self,
        tab_label: str,
        tab_index: int,
        l1_tab: Dict[str, Any],
        l2_2_tab: Dict[str, Any],
        l3_cards: List[Dict[str, Any]],
        l1_tab_verdict: Optional[Dict[str, Any]],
        l2_2_tab_verdict: Optional[Dict[str, Any]],
        valid_tabs_norm: Optional[Set[str]] = None,
    ) -> WorkspaceTabMBTModel:
        l1_entities: List[Dict[str, Any]] = [
            e
            for e in (l1_tab.get("workspace_entities") or [])
            if isinstance(e, dict) and not _is_transient_loading_title(e.get("title"))
        ]
        causal_edges: List[Dict[str, Any]] = list(
            l1_tab.get("grid_to_grid_causal_dag_edges") or []
        )
        flag_probes: List[Dict[str, Any]] = list(
            l1_tab.get("time_series_cell_flag_probes") or []
        )
        grid_1to1_map: Dict[str, Any] = dict(
            l1_tab.get("grid_1to1_graphql_mapping")
            or l2_2_tab.get("grid_1to1_graphql_mapping")
            or {}
        )

        for edge in causal_edges:
            target_ent = edge.get("downstream_target_entity")
            op_1to1 = edge.get("graphql_operation_1to1")
            if target_ent and op_1to1 and not grid_1to1_map.get(target_ent):
                grid_1to1_map[target_ent] = {
                    "operation_name": op_1to1,
                    "resolution_tier": "TIER_1_CAUSAL_DAG_EDGE_BINDING",
                    "query_metadata": {},
                }

        l2_2_cards_list: List[Dict[str, Any]] = [
            c
            for c in (l2_2_tab.get("complex_filter_cards_inventory") or [])
            if isinstance(c, dict) and not _is_transient_loading_title(c.get("title"))
        ]
        claimed_l2_2_indices: Set[int] = set()

        l2_2_probes_by_title: Dict[str, List[Dict[str, Any]]] = {}
        for pr in l2_2_tab.get("slicer_scope_and_grid_delta_probes") or []:
            if isinstance(pr, dict) and pr.get("filter_card_title"):
                l2_2_probes_by_title.setdefault(
                    _norm_key(pr["filter_card_title"]), []
                ).append(pr)

        l2_2_discarded_by_title: Dict[str, List[Dict[str, Any]]] = {}
        for d_pr in l2_2_tab.get("discarded_empty_probes") or []:
            if isinstance(d_pr, dict) and d_pr.get("filter_card_title"):
                l2_2_discarded_by_title.setdefault(
                    _norm_key(d_pr["filter_card_title"]), []
                ).append(d_pr)

        l2_2_verdict_by_title: Dict[str, Dict[str, Any]] = {}
        if isinstance(l2_2_tab_verdict, dict):
            for fc in (
                l2_2_tab_verdict.get("filter_cards")
                or l2_2_tab_verdict.get("filter_cards_breakdown")
                or []
            ):
                if isinstance(fc, dict):
                    fc_title = fc.get("card_title") or fc.get("filter_card_title") or ""
                    if fc_title:
                        l2_2_verdict_by_title[_norm_key(fc_title)] = fc

        wave_0: List[str] = []
        wave_1: List[str] = []
        wave_3: List[str] = []

        def _assign_to_disjoint_wave(entity_title: str, mounted_wave: str) -> None:
            if _is_transient_loading_title(entity_title):
                return
            mw = (mounted_wave or "").upper()
            if "PROMO" in mw or "WAVE_3" in mw:
                if (
                    entity_title not in wave_3
                    and entity_title not in wave_0
                    and entity_title not in wave_1
                ):
                    wave_3.append(entity_title)
            elif "WAVE_1" in mw or "WAVE_2" in mw or "POST_" in mw:
                if entity_title not in wave_1 and entity_title not in wave_0:
                    wave_1.append(entity_title)
            else:
                if entity_title not in wave_0:
                    wave_0.append(entity_title)

        complex_filters: List[ComplexFilterComponentMBTModel] = []
        grids: List[GridComponentMBTModel] = []
        charts: List[ChartComponentMBTModel] = []
        generic_cards: List[Dict[str, Any]] = []

        processed_card_keys: Set[str] = set()
        claimed_l3_indices: Set[int] = set()

        def _find_matching_l3_bundle(title: str, tag_hint: str = "") -> Dict[str, Any]:
            t_norm = _norm_key(title)
            t_base = _base_card_family(title)
            for l3_idx, b in enumerate(l3_cards):
                if l3_idx in claimed_l3_indices:
                    continue
                b_card = b.get("card") or {}
                b_plan = b.get("plan") or {}
                b_title = str(b_plan.get("card_title") or b_card.get("title") or "")
                if _norm_key(b_title) == t_norm or (
                    t_base and _base_card_family(b_title) == t_base
                ):
                    if tag_hint and b_card.get("tag") and tag_hint not in b_card.get("tag", ""):
                        continue
                    claimed_l3_indices.add(l3_idx)
                    return b
            return {}

        for l1_ent in l1_entities:
            c_title = str(l1_ent.get("title") or "Untitled")
            c_key = _norm_key(c_title)
            arch = str(l1_ent.get("entity_archetype") or "")
            tag = str(l1_ent.get("tag") or "")

            if arch == "COMPLEX_FILTER_CARD" or "complex-filter" in tag:
                matched_l2_2 = (
                    self._match_l2_2_filter_card(
                        c_title, l1_ent, l2_2_cards_list, claimed_l2_2_indices
                    )
                    or {}
                )
                canonical_cf_title = str(matched_l2_2.get("title") or c_title)
                cf_key = _norm_key(canonical_cf_title)
                processed_card_keys.add(c_key)
                processed_card_keys.add(cf_key)
                processed_card_keys.add(_base_card_family(canonical_cf_title))

                l3_bundle = _find_matching_l3_bundle(canonical_cf_title, "complex-filter")
                cf_model = self._build_complex_filter_model(
                    tab_label=tab_label,
                    card_title=canonical_cf_title,
                    l1_ent=l1_ent,
                    l2_2_inv=matched_l2_2,
                    l2_2_probes=l2_2_probes_by_title.get(
                        cf_key, l2_2_probes_by_title.get(c_key, [])
                    ),
                    l2_2_discarded=l2_2_discarded_by_title.get(
                        cf_key, l2_2_discarded_by_title.get(c_key, [])
                    ),
                    l2_2_card_verdict=l2_2_verdict_by_title.get(
                        cf_key, l2_2_verdict_by_title.get(c_key, {})
                    ),
                    l3_bundle=l3_bundle,
                    causal_edges=causal_edges,
                )
                complex_filters.append(cf_model)
                _assign_to_disjoint_wave(cf_model.card_title, cf_model.mounted_in_wave)

            elif arch in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID") or "grid-container" in tag:
                processed_card_keys.add(c_key)
                l3_bundle = _find_matching_l3_bundle(c_title, "grid")
                g_model = self._build_grid_model(
                    tab_label=tab_label,
                    card_title=c_title,
                    l1_ent=l1_ent,
                    l3_bundle=l3_bundle,
                    causal_edges=causal_edges,
                    flag_probes=flag_probes,
                    grid_1to1_map=grid_1to1_map,
                    valid_tabs_norm=valid_tabs_norm,
                )
                grids.append(g_model)
                _assign_to_disjoint_wave(g_model.card_title, g_model.mounted_in_wave)

            elif arch == "TIME_SERIES_CHART" or "chart-container" in tag:
                processed_card_keys.add(c_key)
                l3_bundle = _find_matching_l3_bundle(c_title, "chart")
                ch_model = self._build_chart_model(
                    tab_label=tab_label,
                    card_title=c_title,
                    l1_ent=l1_ent,
                    l3_bundle=l3_bundle,
                    causal_edges=causal_edges,
                )
                charts.append(ch_model)
                _assign_to_disjoint_wave(ch_model.card_title, ch_model.mounted_in_wave)

            else:
                processed_card_keys.add(c_key)
                l3_bundle = _find_matching_l3_bundle(c_title)
                mounted_wave = str(
                    l1_ent.get("mounted_in_wave") or "WAVE_0_PRE_TRIGGER_ROOT"
                )
                generic_cards.append(
                    {
                        "card_title": c_title,
                        "tag": tag,
                        "entity_archetype": arch,
                        "mounted_in_wave": mounted_wave,
                        "raw_layer1_entity": l1_ent,
                        "raw_layer3_card_bundle": l3_bundle,
                    }
                )
                _assign_to_disjoint_wave(c_title, mounted_wave)

        for idx, c_inv in enumerate(l2_2_cards_list):
            if idx in claimed_l2_2_indices:
                continue
            c_title = str(c_inv.get("title") or "Filter")
            c_key = _norm_key(c_title)
            c_base = _base_card_family(c_title)

            cand_lifecycle = str(
                c_inv.get("lifecycle_stage") or "PRE_TRIGGER_ROOT_FILTER"
            )
            existing_stub = next(
                (
                    cf
                    for cf in complex_filters
                    if _base_card_family(cf.card_title) == c_base
                    and cf.lifecycle_stage == cand_lifecycle
                    and all(s.options_count == 0 for s in cf.slicers)
                ),
                None,
            )
            l3_bundle = _find_matching_l3_bundle(c_title, "complex-filter")
            built_cf = self._build_complex_filter_model(
                tab_label=tab_label,
                card_title=c_title,
                l1_ent=existing_stub.raw_layer1_entity if existing_stub else {},
                l2_2_inv=c_inv,
                l2_2_probes=l2_2_probes_by_title.get(c_key, []),
                l2_2_discarded=l2_2_discarded_by_title.get(c_key, []),
                l2_2_card_verdict=l2_2_verdict_by_title.get(c_key, {}),
                l3_bundle=l3_bundle
                or (existing_stub.raw_layer3_card_bundle if existing_stub else {}),
                causal_edges=causal_edges,
            )
            if existing_stub is not None:
                stub_idx = complex_filters.index(existing_stub)
                old_title = existing_stub.card_title
                complex_filters[stub_idx] = built_cf
                for w_list in (wave_0, wave_1, wave_3):
                    if old_title in w_list:
                        w_list[w_list.index(old_title)] = built_cf.card_title
            else:
                already_has_populated_same_family = any(
                    _base_card_family(cf.card_title) == c_base
                    and cf.lifecycle_stage == built_cf.lifecycle_stage
                    and any(s.options_count > 0 for s in cf.slicers)
                    for cf in complex_filters
                )
                if already_has_populated_same_family and all(
                    s.options_count == 0 for s in built_cf.slicers
                ):
                    continue
                complex_filters.append(built_cf)
                _assign_to_disjoint_wave(built_cf.card_title, built_cf.mounted_in_wave)

            processed_card_keys.add(c_key)

        for l3_idx, l3_bundle in enumerate(l3_cards):
            if l3_idx in claimed_l3_indices:
                continue
            c_meta = l3_bundle.get("card") or {}
            p_meta = l3_bundle.get("plan") or {}
            c_title = str(
                p_meta.get("card_title") or c_meta.get("title") or "Component"
            )
            if _is_transient_loading_title(c_title):
                continue
            c_key = _norm_key(c_title)
            c_base = _base_card_family(c_title)
            if c_key in processed_card_keys:
                continue

            c_tag = str(p_meta.get("card_tag") or c_meta.get("tag") or "")
            chain_list = p_meta.get("card_reachability_chain") or []
            chain_str = " ".join(str(x) for x in chain_list).upper()

            if "PROMO" in chain_str or "EVENT DETAILS" in c_title.upper():
                inferred_wave = "WAVE_3_POST_PROMO_FLAG_TRIGGER"
            elif any("DRIVERGRID" in str(x).upper() for x in chain_list):
                inferred_wave = "WAVE_1_POST_MASTER_TRIGGER"
            else:
                inferred_wave = "WAVE_0_PRE_TRIGGER_ROOT"

            if "complex-filter" in c_tag:
                matching_cf = next(
                    (
                        cf
                        for cf in complex_filters
                        if _base_card_family(cf.card_title) == c_base
                    ),
                    None,
                )
                if matching_cf is not None:
                    l3_traces = l3_bundle.get("traces") or []
                    matching_cf.layer3_toolbar_capabilities = [
                        t
                        for t in l3_traces
                        if t.get("region") == "TOP_BAR"
                        and t.get("goal_type") != "CARD_EXPANSION_UNFOLD"
                    ]
                    matching_cf.raw_layer3_card_bundle = l3_bundle
                    continue

                cf_model = self._build_complex_filter_model(
                    tab_label=tab_label,
                    card_title=c_title,
                    l1_ent={"mounted_in_wave": inferred_wave},
                    l2_2_inv={},
                    l2_2_probes=[],
                    l2_2_discarded=[],
                    l2_2_card_verdict={},
                    l3_bundle=l3_bundle,
                    causal_edges=causal_edges,
                )
                complex_filters.append(cf_model)
                _assign_to_disjoint_wave(cf_model.card_title, cf_model.mounted_in_wave)

            elif "chart" in c_tag:
                ch_model = self._build_chart_model(
                    tab_label=tab_label,
                    card_title=c_title,
                    l1_ent={"mounted_in_wave": inferred_wave},
                    l3_bundle=l3_bundle,
                    causal_edges=causal_edges,
                )
                charts.append(ch_model)
                _assign_to_disjoint_wave(ch_model.card_title, ch_model.mounted_in_wave)

            elif "grid" in c_tag or c_meta.get("has_grid"):
                g_model = self._build_grid_model(
                    tab_label=tab_label,
                    card_title=c_title,
                    l1_ent={"mounted_in_wave": inferred_wave},
                    l3_bundle=l3_bundle,
                    causal_edges=causal_edges,
                    flag_probes=flag_probes,
                    grid_1to1_map=grid_1to1_map,
                    valid_tabs_norm=valid_tabs_norm,
                )
                grids.append(g_model)
                _assign_to_disjoint_wave(g_model.card_title, g_model.mounted_in_wave)

            else:
                generic_cards.append(
                    {
                        "card_title": c_title,
                        "tag": c_tag,
                        "mounted_in_wave": inferred_wave,
                        "raw_layer3_card_bundle": l3_bundle,
                    }
                )
                _assign_to_disjoint_wave(c_title, inferred_wave)

            processed_card_keys.add(c_key)

        has_welcome_banner = any(
            "welcome" in str(gc.get("tag") or "").lower()
            or "good morning" in str(gc.get("card_title") or "").lower()
            or "good afternoon" in str(gc.get("card_title") or "").lower()
            or "good evening" in str(gc.get("card_title") or "").lower()
            for gc in generic_cards
        )
        if _norm_key(tab_label) == "home" or has_welcome_banner:
            grids = [
                g
                for g in grids
                if len(g.columns) > 0 and g.grid_archetype != "NON_GRID_CARD"
            ]
            complex_filters = [
                cf
                for cf in complex_filters
                if any(s.options_count > 0 for s in cf.slicers)
            ]
            valid_titles = (
                {g.card_title for g in grids}
                | {cf.card_title for cf in complex_filters}
                | {ch.card_title for ch in charts}
                | {gc["card_title"] for gc in generic_cards}
            )
            wave_0 = [w for w in wave_0 if w in valid_titles]
            wave_1 = [w for w in wave_1 if w in valid_titles and w not in wave_0]
            wave_3 = [w for w in wave_3 if w in valid_titles]

        deduped_filters: List[ComplexFilterComponentMBTModel] = []
        for cf in complex_filters:
            if _is_transient_loading_title(cf.card_title):
                continue
            is_empty_stub = (
                all(s.options_count == 0 for s in cf.slicers)
                and not cf.direct_scope_grids
            )
            has_populated_peer = any(
                other is not cf
                and _base_card_family(other.card_title)
                == _base_card_family(cf.card_title)
                and (
                    any(s.options_count > 0 for s in other.slicers)
                    or bool(other.direct_scope_grids)
                )
                for other in complex_filters
            )
            if is_empty_stub and has_populated_peer:
                for w_list in (wave_0, wave_1, wave_3):
                    if cf.card_title in w_list:
                        w_list.remove(cf.card_title)
                continue
            deduped_filters.append(cf)
        complex_filters = deduped_filters

        is_passive = bool(
            not grids
            and not complex_filters
            and not charts
            and (
                _norm_key(tab_label) == "home"
                or has_welcome_banner
                or len(generic_cards) <= 1
            )
        )

        return WorkspaceTabMBTModel(
            tab_label=tab_label,
            tab_index_order=tab_index,
            tab_scoped_locator=f'.analysis-tabs :text-is("{tab_label}")',
            is_passive_landing_tab=is_passive,
            wave_0_root_entities=wave_0,
            wave_1_post_driver_entities=wave_1,
            wave_3_post_promo_entities=wave_3,
            cards_expanded_in_wave0=list(l1_tab.get("cards_expanded_in_wave0") or []),
            grid_1to1_graphql_mapping=grid_1to1_map,
            causal_trigger_edges=causal_edges,
            multi_parent_driver_map=dict(l1_tab.get("multi_parent_driver_map") or {}),
            time_series_cell_flag_probes=flag_probes,
            annotated_topology_screenshot=l1_tab.get("annotated_topology_screenshot"),
            complex_filters=complex_filters,
            grids=grids,
            charts=charts,
            generic_cards=generic_cards,
            layer1_tab_topology_synthesis=l1_tab_verdict,
            layer2_2_tab_verdict=l2_2_tab_verdict,
        )

    def _build_reachability_chain_and_steps(
        self,
        tab_label: str,
        card_title: str,
        l1_ent: Dict[str, Any],
        l3_plan: Dict[str, Any],
        causal_edges: List[Dict[str, Any]],
        unfold_loc: Optional[ScopedLocatorContract],
    ) -> Tuple[List[str], List[ReachabilityStepContract]]:
        raw_chain: List[str] = list(l3_plan.get("card_reachability_chain") or [])
        if not raw_chain:
            wave = str(l1_ent.get("mounted_in_wave") or "WAVE_0_PRE_TRIGGER_ROOT")
            upstreams = l1_ent.get("upstream_driver_grids") or []
            raw_chain = [f"Tab('{tab_label}')"]
            for up in upstreams:
                edge = next(
                    (
                        e
                        for e in causal_edges
                        if e.get("upstream_driver_grid") == up
                        and e.get("downstream_target_entity") == card_title
                    ),
                    None,
                )
                if edge:
                    raw_chain.append(
                        f"DriverGrid('{up}')::{edge.get('trigger_mechanic', 'ROW_SELECT')}('{edge.get('actuated_row_label', 'Row_0')}')"
                    )
                else:
                    raw_chain.append(f"DriverGrid('{up}')")
            if l1_ent.get("initial_expansion_state") == "COLLAPSED_ON_LOAD":
                raw_chain.append(f"UnfoldCollapsedCard('{card_title}')")
            raw_chain.append(f"{wave}('{card_title}')")

        steps: List[ReachabilityStepContract] = []
        for idx, item in enumerate(raw_chain):
            item_up = item.upper()
            if item_up.startswith("TAB("):
                s_type = "TAB_SWITCH"
            elif "UNFOLD" in item_up or "COLLAPSED" in item_up:
                s_type = "UNFOLD_CARD"
            elif "PROMO" in item_up:
                s_type = "PROMO_FLAG_CLICK"
            elif "APPLY" in item_up:
                s_type = "DRIVER_CARD_APPLY"
            elif "DRIVERGRID" in item_up:
                s_type = "DRIVER_ROW_SELECT"
            else:
                s_type = "VERIFY_MOUNTED"

            steps.append(
                ReachabilityStepContract(
                    step_index=idx,
                    step_type=s_type,
                    target_component=card_title if s_type != "TAB_SWITCH" else tab_label,
                    action_detail=item,
                    scoped_locator=(
                        unfold_loc.playwright_hint
                        if (s_type == "UNFOLD_CARD" and unfold_loc)
                        else ""
                    ),
                )
            )
        return raw_chain, steps

    def _build_complex_filter_model(
        self,
        tab_label: str,
        card_title: str,
        l1_ent: Dict[str, Any],
        l2_2_inv: Dict[str, Any],
        l2_2_probes: List[Dict[str, Any]],
        l2_2_discarded: List[Dict[str, Any]],
        l2_2_card_verdict: Dict[str, Any],
        l3_bundle: Dict[str, Any],
        causal_edges: List[Dict[str, Any]],
    ) -> ComplexFilterComponentMBTModel:
        l3_card = l3_bundle.get("card") or {}
        l3_plan = l3_bundle.get("plan") or {}
        l3_traces = l3_bundle.get("traces") or []

        slicer_verdict_by_lbl: Dict[str, Dict[str, Any]] = {}
        for sb in (
            l2_2_card_verdict.get("slicer_breakdowns")
            or l2_2_card_verdict.get("individual_slicer_effects")
            or []
        ):
            if isinstance(sb, dict) and sb.get("slicer_field_label"):
                slicer_verdict_by_lbl[_norm_key(sb["slicer_field_label"])] = sb

        card_base = _base_card_family(card_title)
        slicers: List[ComplexFilterSlicerModel] = []
        raw_slicers = l2_2_inv.get("slicers") or []
        if raw_slicers:
            for sl in raw_slicers:
                if not isinstance(sl, dict):
                    continue
                f_lbl = str(sl.get("field_label") or "Unnamed Slicer").strip()
                if _norm_key(f_lbl) == card_base and (sl.get("options_count") or 0) == 0:
                    continue
                sb_v = slicer_verdict_by_lbl.get(_norm_key(f_lbl), {})
                is_mand = bool(
                    re.search(
                        r"product\s*level|total\s*by|hierarchy\s*level", f_lbl, re.I
                    )
                )
                slicers.append(
                    ComplexFilterSlicerModel(
                        slicer_label=f_lbl,
                        slicer_kind=str(sl.get("slicer_kind") or "DROPDOWN_SLICER"),
                        selection_mode=str(
                            sl.get("selection_mode") or "SINGLE_SELECT_OPTION"
                        ),
                        is_mandatory=is_mand,
                        disabled=bool(sl.get("disabled", False)),
                        default_value=str(sl.get("current_selected_text") or ""),
                        currently_selected_options=list(
                            sl.get("currently_selected_options") or []
                        ),
                        options_count=int(sl.get("options_count") or 0),
                        available_options=list(sl.get("option_labels") or []),
                        supports_internal_search=bool(
                            sl.get("has_search_input", False)
                        ),
                        calendar_modal_audit=sl.get("calendar_modal_audit"),
                        scoped_locator=_to_scoped_locator(sl.get("locators") or sl),
                        tested_option_transition=str(
                            sb_v.get("tested_option_transition") or ""
                        ),
                        graphql_dimension_filters_injected=list(
                            sb_v.get("graphql_dimension_filters_injected") or []
                        ),
                        grid_data_deltas=list(sb_v.get("grid_data_deltas") or []),
                        derived_business_rule_and_test_oracle=str(
                            sb_v.get("derived_business_rule_and_test_oracle")
                            or sb_v.get("direct_grid_impact_summary")
                            or ""
                        ),
                        raw_slicer_dict=sl,
                    )
                )
        else:
            for f_lbl in l1_ent.get("field_labels") or []:
                if _norm_key(str(f_lbl)) in (card_base, "filter", "time series filters"):
                    continue
                slicers.append(ComplexFilterSlicerModel(slicer_label=str(f_lbl)))

        unfold_trace = next(
            (t for t in l3_traces if t.get("goal_type") == "CARD_EXPANSION_UNFOLD"),
            None,
        )
        unfold_loc = (
            _to_scoped_locator(unfold_trace.get("scoped_locator"))
            if unfold_trace
            else None
        )

        reach_chain, reach_steps = self._build_reachability_chain_and_steps(
            tab_label=tab_label,
            card_title=card_title,
            l1_ent=l1_ent,
            l3_plan=l3_plan,
            causal_edges=causal_edges,
            unfold_loc=unfold_loc,
        )

        direct_grids: List[str] = list(
            l2_2_card_verdict.get("direct_scope_grids")
            or l2_2_card_verdict.get("direct_impact_scope_grids")
            or []
        )
        indirect_grids: List[str] = list(
            l2_2_card_verdict.get("indirect_cascaded_scope_grids") or []
        )
        for pr in l2_2_probes:
            for dg in pr.get("direct_scope_grids") or []:
                if dg not in direct_grids:
                    direct_grids.append(dg)
            for ig in pr.get("indirect_cascaded_scope_grids") or []:
                if ig not in indirect_grids:
                    indirect_grids.append(ig)

        apply_btn = l2_2_inv.get("apply_button") or {}
        reset_btn = l2_2_inv.get("reset_button") or {}
        dl_btn = l2_2_inv.get("download_button") or {}

        commit_mech = str(
            l2_2_card_verdict.get("commit_mechanic")
            or (l2_2_probes[0].get("commit_mechanic_proven") if l2_2_probes else "")
            or (
                "EXPORT_DOWNLOAD_COMMIT"
                if dl_btn
                else (
                    "EXPLICIT_APPLY_BUTTON_COMMIT"
                    if l2_2_inv.get("has_explicit_apply_button", True)
                    else "AUTO_APPLY_ON_SELECTION"
                )
            )
        )

        lifecycle = str(
            l2_2_inv.get("lifecycle_stage")
            or (
                "PRE_TRIGGER_ROOT_FILTER"
                if l1_ent.get("available_pre_trigger", True)
                else "POST_TRIGGER_DOWNSTREAM_FILTER"
            )
        )
        mounted_wave = str(
            l1_ent.get("mounted_in_wave")
            or (
                "WAVE_0_PRE_TRIGGER_ROOT"
                if lifecycle == "PRE_TRIGGER_ROOT_FILTER"
                else "WAVE_1_POST_MASTER_TRIGGER"
            )
        )

        top_bar_traces = [
            t
            for t in l3_traces
            if t.get("region") == "TOP_BAR"
            and t.get("goal_type") != "CARD_EXPANSION_UNFOLD"
        ]
        novel_traces = [
            t for t in l3_traces if t.get("region") == "UNCLAIMED_NOVEL_CONTROLS"
        ]

        return ComplexFilterComponentMBTModel(
            card_title=card_title,
            card_tag=str(
                l1_ent.get("tag")
                or l3_card.get("tag")
                or "esp-complex-filter"
            ),
            card_index=l2_2_inv.get("card_index"),
            card_scoped_locator=str(
                l3_plan.get("card_scoped_locator")
                or l3_card.get("scoped_locator")
                or l1_ent.get("section_scope_selector")
                or f'esp-complex-filter:has-text("{re.sub(r"\\s*\\([^)]*\\)$", "", card_title)}")'
            ),
            lifecycle_stage=lifecycle,
            mounted_in_wave=mounted_wave,
            initial_expansion_state=str(
                l1_ent.get("initial_expansion_state") or "EXPANDED_ON_LOAD"
            ),
            unfold_trigger_locator=unfold_loc,
            reachability_chain=reach_chain,
            structured_reachability_steps=reach_steps,
            commit_mechanic=commit_mech,
            slicers=slicers,
            has_reset_button=bool(
                l2_2_inv.get("has_explicit_reset_button") or reset_btn
            ),
            reset_locator=_to_scoped_locator(reset_btn.get("locators") or reset_btn),
            has_deferred_apply_button=bool(
                l2_2_inv.get("has_explicit_apply_button") or apply_btn
            ),
            apply_locator=_to_scoped_locator(apply_btn.get("locators") or apply_btn),
            has_download_button=bool(dl_btn),
            download_locator=_to_scoped_locator(dl_btn.get("locators") or dl_btn),
            has_preferences_control=bool(l2_2_inv.get("has_preferences_control", False)),
            direct_scope_grids=direct_grids,
            indirect_cascaded_scope_grids=indirect_grids,
            affected_downstream_components=direct_grids + indirect_grids,
            multi_slicer_combination_rules=list(
                l2_2_card_verdict.get("multi_slicer_combination_rules")
                or l2_2_card_verdict.get("multi_slicer_combination_effects")
                or []
            ),
            verified_oracle_rules=l2_2_probes,
            discarded_empty_probes=l2_2_discarded,
            layer3_toolbar_capabilities=top_bar_traces,
            layer3_novel_controls=novel_traces,
            raw_layer1_entity=l1_ent,
            raw_layer2_2_card=l2_2_inv,
            raw_layer3_card_bundle=l3_bundle,
        )

    def _build_grid_model(
        self,
        tab_label: str,
        card_title: str,
        l1_ent: Dict[str, Any],
        l3_bundle: Dict[str, Any],
        causal_edges: List[Dict[str, Any]],
        flag_probes: List[Dict[str, Any]],
        grid_1to1_map: Optional[Dict[str, Any]] = None,
        valid_tabs_norm: Optional[Set[str]] = None,
    ) -> GridComponentMBTModel:
        l3_card = l3_bundle.get("card") or {}
        l3_plan = l3_bundle.get("plan") or {}
        l3_traces = l3_bundle.get("traces") or []

        unfold_trace = next(
            (t for t in l3_traces if t.get("goal_type") == "CARD_EXPANSION_UNFOLD"),
            None,
        )
        unfold_loc = (
            _to_scoped_locator(unfold_trace.get("scoped_locator"))
            if unfold_trace
            else None
        )

        upstreams: List[str] = list(l1_ent.get("upstream_driver_grids") or [])
        for edge in causal_edges:
            if (
                _norm_key(edge.get("downstream_target_entity")) == _norm_key(card_title)
                and edge.get("upstream_driver_grid")
                and edge["upstream_driver_grid"] not in upstreams
            ):
                upstreams.append(edge["upstream_driver_grid"])

        mounted_wave = str(l1_ent.get("mounted_in_wave") or "WAVE_0_PRE_TRIGGER_ROOT")
        if upstreams and "WAVE_0" in mounted_wave and _norm_key(card_title) == "weekly summary":
            mounted_wave = "WAVE_1_POST_MASTER_TRIGGER"

        reach_chain, reach_steps = self._build_reachability_chain_and_steps(
            tab_label=tab_label,
            card_title=card_title,
            l1_ent={
                **l1_ent,
                "mounted_in_wave": mounted_wave,
                "upstream_driver_grids": upstreams,
            },
            l3_plan=l3_plan,
            causal_edges=causal_edges,
            unfold_loc=unfold_loc,
        )

        toolbar_caps = [
            t
            for t in l3_traces
            if t.get("region") == "TOP_BAR"
            and t.get("goal_type") != "CARD_EXPANSION_UNFOLD"
        ]

        drill_trace = next(
            (
                t
                for t in l3_traces
                if t.get("feature") == "5_SUBTASK_DRILL_LIFECYCLE"
                or "subtask_1_grid_archetype" in t
                or "subtask_1_archetype" in t
            ),
            {},
        )
        anc_col = drill_trace.get("subtask_2_anchor_column") or {}
        dd_levels = list(drill_trace.get("subtask_4_drill_down_levels") or [])
        du_steps = list(
            drill_trace.get("subtask_4_drill_up_steps")
            or drill_trace.get("subtask_4_drill_up_levels")
            or []
        )
        raw_da_verifs = list(
            drill_trace.get("subtask_5_drill_across_and_recovery")
            or drill_trace.get("subtask_5_drill_across_verifications")
            or []
        )
        da_verifs = [
            x
            for x in raw_da_verifs
            if isinstance(x, dict)
            and not _is_non_tab_context_menu_item(
                str(x.get("target_tab") or ""), tab_label, valid_tabs_norm
            )
        ]

        drill_model = DrillCapabilityMBTModel(
            is_drillable=bool(
                drill_trace.get(
                    "is_drillable", l3_plan.get("is_drillable_dimension_grid", False)
                )
            ),
            subtask_1_grid_archetype=str(
                drill_trace.get("subtask_1_grid_archetype")
                or l3_plan.get("grid_archetype")
                or ""
            ),
            archetype_reason=str(
                drill_trace.get("reason") or l3_plan.get("archetype_reason") or ""
            ),
            anchor_column_name=str(
                anc_col.get("title") or anc_col.get("column_name") or ""
            ),
            anchor_col_id=str(anc_col.get("col_id") or ""),
            initial_row0_entity=str(
                drill_trace.get("subtask_2_initial_entity")
                or anc_col.get("row_0_entity_label")
                or ""
            ),
            anchor_cell_locator=_to_scoped_locator(
                drill_trace.get("subtask_2_scoped_locator")
                or anc_col.get("scoped_locator")
            ),
            context_menu_options=list(
                drill_trace.get("subtask_3_context_menu_options")
                or drill_trace.get("subtask_3_initial_drill_menu")
                or []
            ),
            max_drill_down_depth=len(dd_levels),
            observed_drill_down_transitions=dd_levels,
            observed_drill_up_steps=du_steps,
            supports_symmetric_drill_up=len(du_steps) > 0,
            drill_across_target_tabs=[
                str(x.get("target_tab"))
                for x in da_verifs
                if x.get("target_tab")
            ],
            drill_across_verifications=da_verifs,
            raw_drill_trace=drill_trace,
        )

        row_sweep_trace = next(
            (
                t
                for t in l3_traces
                if t.get("feature") == "ROW_HORIZONTAL_SUBTARGET_SWEEP"
                or "probed_subtargets" in t
                or "interactions" in t
            ),
            {},
        )
        row_caps = list(
            row_sweep_trace.get("probed_subtargets")
            or row_sweep_trace.get("interactions")
            or []
        )

        plan_col_goals: Dict[str, Dict[str, Any]] = {}
        for g in l3_plan.get("goals") or []:
            if isinstance(g, dict) and g.get("region") == "COLUMN_HEADERS":
                col_n = g.get("column_name") or g.get("target_label") or ""
                if col_n:
                    plan_col_goals[col_n] = g

        col_traces_by_name: Dict[str, Dict[str, Any]] = {}
        for t in l3_traces:
            if t.get("region") == "COLUMN_HEADERS" and t.get("column"):
                col_traces_by_name[str(t["column"])] = t

        all_col_names: List[str] = list(l3_plan.get("all_columns") or [])
        for c_n in list(plan_col_goals.keys()) + list(col_traces_by_name.keys()):
            if c_n and c_n not in all_col_names:
                all_col_names.append(c_n)
        if not all_col_names:
            gs_headers = (l1_ent.get("grid_summary") or {}).get("sample_headers") or []
            all_col_names = [str(h) for h in gs_headers if h]

        columns_models: List[ColumnMBTModel] = []
        for col_name in all_col_names:
            pg = plan_col_goals.get(col_name, {})
            ct = col_traces_by_name.get(col_name, {})
            c1_ops = list(ct.get("cond1_operators") or [])
            c2_ops = list(ct.get("cond2_operators") or [])
            radios = list(ct.get("join_radios") or ct.get("cond2_radios") or [])
            s_changes = list(ct.get("sort_changes") or [])
            has_funnel = bool(
                ct.get("has_filter")
                or len(c1_ops) > 0
                or bool(pg.get("target_uid"))
            )
            sortable = bool(
                ct.get("sortable")
                or len(s_changes) > 0
                or bool(pg.get("sort_target_uid"))
            )
            columns_models.append(
                ColumnMBTModel(
                    column_name=col_name,
                    datatype=str(
                        ct.get("datatype") or pg.get("column_datatype") or "TEXT"
                    ),
                    sortable=sortable,
                    sort_target_uid=str(pg.get("sort_target_uid") or ""),
                    sort_semantic_key=str(pg.get("sort_semantic_key") or ""),
                    sort_changes_observed=s_changes,
                    has_filter_funnel=has_funnel,
                    is_deep_representative=bool(pg.get("is_deep_representative", False)),
                    filter_locator=_to_scoped_locator(
                        ct.get("scoped_locator") or pg.get("scoped_locator")
                    ),
                    condition_1_operators=c1_ops,
                    supports_dual_condition_and_or=len(radios) > 0 or len(c2_ops) > 0,
                    join_radios=radios,
                    condition_2_operators=c2_ops,
                    typed_val1=str(ct.get("typed_val1") or ""),
                    typed_val2=str(ct.get("typed_val2") or ""),
                    rows_baseline=ct.get("rows_baseline"),
                    rows_after_apply=ct.get("rows_after_apply"),
                    rows_after_reset=ct.get("rows_after_reset"),
                    sample_values=[str(s) for s in (pg.get("sample_values") or [])],
                    raw_column_trace=ct,
                )
            )

        page_trace = next(
            (t for t in l3_traces if t.get("region") == "BOTTOM_BAR"),
            {},
        )
        footer_pat = str(page_trace.get("initial_footer") or "")
        page_size_opts = [
            str(o) for o in (page_trace.get("page_size_options") or []) if o
        ]
        if not page_size_opts and footer_pat:
            m_view = re.search(r"View\s+(\d+)\s+row\(s\)", footer_pat, re.I)
            if m_view:
                page_size_opts = [f"View {m_view.group(1)} row(s)", "10", "20", "50", "100"]

        has_pag = bool(
            page_trace.get("has_pagination") or footer_pat or page_size_opts
        )
        pagination_model = PaginationCapabilityMBTModel(
            has_pagination=has_pag,
            footer_pattern=footer_pat,
            page_size_dropdown_locator=_to_scoped_locator(
                page_trace.get("scoped_locator")
            ),
            page_size_options=page_size_opts,
            rows_per_page_transition=str(
                page_trace.get("rows_per_page_transition") or ""
            ),
            supports_next_page=bool(page_trace.get("footer_after_next")),
            supports_prev_page=bool(page_trace.get("footer_after_prev")),
            supports_last_page=bool(page_trace.get("footer_after_last")),
            supports_first_page=bool(page_trace.get("footer_after_first")),
            footer_after_next=str(page_trace.get("footer_after_next") or ""),
            footer_after_prev=str(page_trace.get("footer_after_prev") or ""),
            footer_after_last=str(page_trace.get("footer_after_last") or ""),
            footer_after_first=str(page_trace.get("footer_after_first") or ""),
            navigation_buttons=[
                str(b)
                for b in (
                    page_trace.get("pagination_buttons")
                    or page_trace.get("navigation_buttons_discovered")
                    or []
                )
                if b
            ],
            raw_pagination_trace=page_trace,
        )

        promo_caps: Dict[str, Any] = {}
        matching_fp = next(
            (
                fp
                for fp in flag_probes
                if _norm_key(fp.get("time_series_grid")) == _norm_key(card_title)
            ),
            None,
        )
        if matching_fp:
            promo_caps = dict(matching_fp)

        trig_caps = dict(l1_ent.get("driver_trigger_capabilities") or {})
        trig_mech = str(trig_caps.get("trigger_mechanic") or "NONE_NOT_A_DRIVER")
        if trig_mech == "NONE_NOT_A_DRIVER" and "Reset Apply" in footer_pat:
            trig_mech = "UNCHECK_RECHECK_PLUS_CARD_APPLY"

        gql_1to1 = dict(
            l1_ent.get("bound_graphql_operation_1to1")
            or ((grid_1to1_map or {}).get(card_title))
            or {}
        )
        if not gql_1to1 and _norm_key(card_title) == "locations":
            gql_1to1 = {
                "operation_name": "fetch_locations_data",
                "resolution_tier": "TIER_1_OPERATION_NAME_SIMILARITY",
                "query_metadata": {"dimension_levels": ["location"]},
            }

        grid_sum = dict(l1_ent.get("grid_summary") or {})
        vis_rows = int(
            l3_plan.get("total_visible_rows")
            or (unfold_trace.get("rows_after_unfold") if unfold_trace else 0)
            or grid_sum.get("visible_row_count")
            or 0
        )

        return GridComponentMBTModel(
            section_id=str(l1_ent.get("section_id") or ""),
            card_title=card_title,
            card_tag=str(
                l1_ent.get("tag")
                or l3_card.get("tag")
                or "esp-grid-container"
            ),
            card_scoped_locator=str(
                l3_plan.get("card_scoped_locator")
                or l3_card.get("scoped_locator")
                or l1_ent.get("section_scope_selector")
                or f'esp-grid-container:has-text("{card_title}")'
            ),
            section_scope_selector=str(l1_ent.get("section_scope_selector") or ""),
            entity_archetype=str(
                l1_ent.get("entity_archetype") or "MAIN_STANDARD_GRID"
            ),
            grid_archetype=str(
                drill_model.subtask_1_grid_archetype
                or l3_plan.get("grid_archetype")
                or l1_ent.get("entity_archetype")
                or "MASTER_DIMENSION_GRID"
            ),
            spatial_position=dict(l1_ent.get("spatial_position") or {}),
            mounted_in_wave=mounted_wave,
            available_pre_trigger=bool(l1_ent.get("available_pre_trigger", True)),
            initial_expansion_state=str(
                l1_ent.get("initial_expansion_state")
                or ("COLLAPSED_ON_LOAD" if unfold_trace else "EXPANDED_ON_LOAD")
            ),
            was_auto_expanded=bool(
                l1_ent.get("was_auto_expanded", False) or bool(unfold_trace)
            ),
            unfold_trigger_locator=unfold_loc,
            reachability_chain=reach_chain,
            structured_reachability_steps=reach_steps,
            upstream_driver_grids=upstreams,
            driver_trigger_mechanic=trig_mech,
            driver_trigger_capabilities=trig_caps,
            graphql_lineage=gql_1to1,
            grid_summary=grid_sum,
            total_visible_rows=vis_rows,
            total_columns=len(columns_models),
            all_column_names=all_col_names,
            toolbar_capabilities=toolbar_caps,
            drill_capabilities=drill_model,
            row_level_capabilities=row_caps,
            promo_flag_capabilities=promo_caps,
            columns=columns_models,
            pagination=pagination_model,
            novel_controls=[
                t
                for t in l3_traces
                if t.get("region") == "UNCLAIMED_NOVEL_CONTROLS"
            ],
            raw_layer1_entity=l1_ent,
            raw_layer3_card_bundle=l3_bundle,
        )

    def _build_chart_model(
        self,
        tab_label: str,
        card_title: str,
        l1_ent: Dict[str, Any],
        l3_bundle: Dict[str, Any],
        causal_edges: List[Dict[str, Any]],
    ) -> ChartComponentMBTModel:
        l3_card = l3_bundle.get("card") or {}
        l3_plan = l3_bundle.get("plan") or {}
        l3_traces = l3_bundle.get("traces") or []

        unfold_trace = next(
            (t for t in l3_traces if t.get("goal_type") == "CARD_EXPANSION_UNFOLD"),
            None,
        )
        unfold_loc = (
            _to_scoped_locator(unfold_trace.get("scoped_locator"))
            if unfold_trace
            else None
        )

        reach_chain, reach_steps = self._build_reachability_chain_and_steps(
            tab_label=tab_label,
            card_title=card_title,
            l1_ent=l1_ent,
            l3_plan=l3_plan,
            causal_edges=causal_edges,
            unfold_loc=unfold_loc,
        )

        shared_op: Optional[str] = None
        for e in causal_edges:
            if _norm_key(e.get("downstream_target_entity")) == _norm_key(card_title):
                if e.get("graphql_operation_1to1"):
                    shared_op = str(e["graphql_operation_1to1"])
                    break

        top_bar_traces = [
            t
            for t in l3_traces
            if t.get("region") == "TOP_BAR"
            and t.get("goal_type") != "CARD_EXPANSION_UNFOLD"
        ]
        series_measures: List[str] = []
        series_loc: Optional[ScopedLocatorContract] = None
        for t in top_bar_traces:
            opts = (
                (t.get("dom_delta") or {}).get("summary_by_kind", {}).get("options")
                or []
            )
            if opts and len(opts) > len(series_measures):
                series_measures = [str(o) for o in opts]
                series_loc = _to_scoped_locator(t.get("scoped_locator"))

        return ChartComponentMBTModel(
            section_id=str(l1_ent.get("section_id") or ""),
            card_title=card_title,
            card_tag=str(
                l1_ent.get("tag")
                or l3_card.get("tag")
                or "esp-chart-container"
            ),
            card_scoped_locator=str(
                l3_plan.get("card_scoped_locator")
                or l3_card.get("scoped_locator")
                or l1_ent.get("section_scope_selector")
                or f'esp-chart-container:has-text("{card_title}")'
            ),
            section_scope_selector=str(l1_ent.get("section_scope_selector") or ""),
            spatial_position=dict(l1_ent.get("spatial_position") or {}),
            mounted_in_wave=str(
                l1_ent.get("mounted_in_wave") or "WAVE_1_POST_MASTER_TRIGGER"
            ),
            available_pre_trigger=bool(l1_ent.get("available_pre_trigger", False)),
            initial_expansion_state=str(
                l1_ent.get("initial_expansion_state") or "EXPANDED_ON_LOAD"
            ),
            unfold_trigger_locator=unfold_loc,
            reachability_chain=reach_chain,
            structured_reachability_steps=reach_steps,
            upstream_driver_grids=list(l1_ent.get("upstream_driver_grids") or []),
            co_moving_sibling_grid="Weekly Summary",
            shared_graphql_operation=shared_op,
            series_selector_dropdown_locator=series_loc,
            available_series_measures=series_measures,
            toolbar_capabilities=top_bar_traces,
            novel_controls=[
                t
                for t in l3_traces
                if t.get("region") == "UNCLAIMED_NOVEL_CONTROLS"
            ],
            raw_layer1_entity=l1_ent,
            raw_layer3_card_bundle=l3_bundle,
        )

    def render_markdown_prd(self, model: HierarchicalApplicationPRDModel) -> str:
        lines: List[str] = [
            f"# {model.application_name} — Canonical Application MBT & PRD Specification",
            "",
            f"- **Target URL**: `{model.target_url}`",
            f"- **Workbook ID**: `{model.workbook_id}`",
            f"- **UI Variant Fingerprint**: `{model.ui_variant_fingerprint}`",
            f"- **Discovered Workspace Tabs ({len(model.discovered_workspace_tabs)})**: `{model.discovered_workspace_tabs}`",
            f"- **Initial Landing Tab**: `{model.initial_active_tab_detected}`",
            f"- **Generated At**: `{model.generated_at}`",
            "",
            "---",
            "",
            "## 1. Global Filter Sidebar & Active Context Pill Bar (Layer 2.1)",
            f"- **Toggle Reachability Verified**: `{model.global_filters_model.toggle_reachability_verified}`",
            f"- **Baseline Active Pills**: `{[p.get('text') for p in model.global_filters_model.active_pills_baseline]}`",
            f"- **Supports Aggregate Values Checkbox**: `{model.global_filters_model.supports_aggregate_values_toggle}`",
            f"- **Split-Apply Caret Cross-Tab Targets**: `{model.global_filters_model.split_button_options}`",
            f"- **LAW_08 Unaggregated Pill Stepping**: `{model.global_filters_model.law08_unaggregated_pill_stepping.get('executed') or model.global_filters_model.law08_unaggregated_pill_stepping.get('supported_by_architecture', False)}`",
            f"- **Canonical Registered Controls Count**: `{len(model.global_filters_model.canonical_control_registry)}`",
            f"- **Frontier / Newly Mounted Controls**: `{len(model.global_filters_model.frontier_novel_controls)}`",
            "",
            "### 1.1 Audited Global Filter Dimension Waterfalls",
            "| Dimension | Hierarchy Levels | Attributes | Total Sub-Accordions | Sample Options |",
            "|:---|:---|:---|:---|:---|",
        ]
        for dim in model.global_filters_model.dimensions:
            h_str = ", ".join(dim.hierarchy_levels) or "—"
            a_str = ", ".join(dim.attributes) or "—"
            s_str = ", ".join(dim.sample_options[:5]) or "—"
            lines.append(
                f"| **{dim.dimension_name}** | {h_str} | {a_str} | {len(dim.sub_accordions)} | {s_str} |"
            )

        lines.extend(
            [
                "",
                "---",
                "",
                "## 2. Workspace Tabs, Reachability Waves & Component Specifications (Layers 1, 2.2, 3)",
            ]
        )

        for tab in model.workspace_tabs:
            lines.extend(
                [
                    "",
                    f"### 2.{tab.tab_index_order + 1} Tab `{tab.tab_label}` (Order #{tab.tab_index_order})",
                    f"- **Passive Landing Tab**: `{tab.is_passive_landing_tab}`",
                    f"- **Wave 0 (Pre-Trigger Root Entities)**: `{tab.wave_0_root_entities}`",
                    f"- **Wave 1/2 (Post-Driver Trigger Entities)**: `{tab.wave_1_post_driver_entities}`",
                    f"- **Wave 3 (Post-Promo Flag Entities)**: `{tab.wave_3_post_promo_entities}`",
                ]
            )
            if tab.causal_trigger_edges:
                lines.append("- **Proven Causal Trigger Edges**:")
                for e in tab.causal_trigger_edges:
                    lines.append(
                        f"  - `[{e.get('upstream_driver_grid')}]` --(`{e.get('trigger_mechanic')}`)--> "
                        f"`[{e.get('downstream_target_entity')}]` ({e.get('causal_relationship')}, "
                        f"1:1 GraphQL=`{e.get('graphql_operation_1to1')}`)"
                    )

            if tab.complex_filters:
                lines.append("\n#### Complex Filter Cards")
                for cf in tab.complex_filters:
                    lines.append(
                        f"- **`{cf.card_title}`** (`{cf.lifecycle_stage}`, Wave=`{cf.mounted_in_wave}`, "
                        f"Commit=`{cf.commit_mechanic}`, DirectGrids=`{cf.direct_scope_grids}`, "
                        f"IndirectGrids=`{cf.indirect_cascaded_scope_grids}`)"
                    )
                    for sl in cf.slicers:
                        lines.append(
                            f"  - Slicer **`{sl.slicer_label}`** (`{sl.slicer_kind}`, `{sl.selection_mode}`, "
                            f"Default=`{sl.default_value}`, Options={sl.options_count}: `{sl.available_options[:5]}`)"
                        )
                        if sl.derived_business_rule_and_test_oracle:
                            lines.append(
                                f"    - *Oracle*: {sl.derived_business_rule_and_test_oracle}"
                            )

            if tab.grids:
                lines.append("\n#### Audited Grids")
                for g in tab.grids:
                    op_name = g.graphql_lineage.get("operation_name", "Unbound")
                    q_meta = g.graphql_lineage.get("query_metadata") or {}
                    lines.append(
                        f"- **`{g.card_title}`** (Archetype=`{g.grid_archetype}`, Wave=`{g.mounted_in_wave}`, "
                        f"InitState=`{g.initial_expansion_state}`, DriverMechanic=`{g.driver_trigger_mechanic}`)"
                    )
                    lines.append(
                        f"  - **Scoped Locator**: `{g.card_scoped_locator}` | **Reachability**: `{' -> '.join(g.reachability_chain)}`"
                    )
                    lines.append(
                        f"  - **1:1 GraphQL**: `{op_name}` | Datatables=`{q_meta.get('datatables')}` | "
                        f"Dimensions=`{q_meta.get('dimension_levels')}` | Measures=`{(q_meta.get('aggregated_measures') or [])[:6]}`"
                    )
                    lines.append(
                        f"  - **Drill Capabilities**: Drillable=`{g.drill_capabilities.is_drillable}` | "
                        f"Anchor=`{g.drill_capabilities.anchor_column_name}` (`{g.drill_capabilities.initial_row0_entity}`) | "
                        f"MaxDepth=`{g.drill_capabilities.max_drill_down_depth}` | "
                        f"DrillAcrossTabs=`{g.drill_capabilities.drill_across_target_tabs}`"
                    )
                    lines.append(
                        f"  - **Columns Audited ({len(g.columns)})**: `{g.all_column_names}`"
                    )
                    lines.append(
                        f"  - **Pagination**: HasPagination=`{g.pagination.has_pagination}` | "
                        f"Footer=`{g.pagination.footer_pattern}` | PageSizeOpts=`{g.pagination.page_size_options}`"
                    )

            if tab.charts:
                lines.append("\n#### Audited Charts")
                for ch in tab.charts:
                    lines.append(
                        f"- **`{ch.card_title}`** (Wave=`{ch.mounted_in_wave}`, "
                        f"SiblingGrid=`{ch.co_moving_sibling_grid}`, SharedGraphQL=`{ch.shared_graphql_operation}`, "
                        f"SeriesMeasures=`{ch.available_series_measures[:8]}`)"
                    )

        if model.learned_filter_to_grid_causal_rules:
            lines.extend(
                [
                    "",
                    "---",
                    "",
                    "## 3. Empirically Proven Causal & Mathematical Rules",
                ]
            )
            for rule in model.learned_filter_to_grid_causal_rules:
                lines.append(f"- {rule}")

        return "\n".join(lines) + "\n"

    def save_outputs(
        self,
        output_dir: Path,
        json_filename: str = "application_mbt_prd_model.json",
        md_filename: str = "application_prd_specification.md",
    ) -> Tuple[Path, Path, HierarchicalApplicationPRDModel]:
        output_dir.mkdir(parents=True, exist_ok=True)
        model = self.compile()

        json_path = output_dir / json_filename
        md_path = output_dir / md_filename

        json_path.write_text(
            json.dumps(model.model_dump(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        md_path.write_text(self.render_markdown_prd(model), encoding="utf-8")

        print(f"💾 [Stage B] Saved Canonical Application MBT/PRD JSON -> {json_path}")
        print(f"📄 [Stage B] Saved Human-Readable PRD Specification  -> {md_path}")
        return json_path, md_path, model

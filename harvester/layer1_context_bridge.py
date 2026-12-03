# # FILE: harvester/layer1_context_bridge.py
# import json
# from pathlib import Path
# from typing import Any, Dict, List, Optional


# class Layer1ContextBridge:
#     """
#     Loads `layer1_topology_and_graphql_dag.json` to provide ground-truth workspace tabs,
#     card inventories, GraphQL `dimension_levels`, and multi-wave causal trigger chains.
#     """

#     def __init__(self, json_path: str = "layer1_topology_and_graphql_dag.json"):
#         self.data: Dict[str, Any] = {}
#         self._load(json_path)

#     def _load(self, json_path: str) -> None:
#         candidates = [
#             Path(json_path),
#             Path("harvester_outputs") / json_path,
#         ]
#         if Path("harvester_outputs").exists():
#             found = sorted(
#                 Path("harvester_outputs").rglob("layer1_topology_and_graphql_dag.json"),
#                 key=lambda p: p.stat().st_mtime,
#                 reverse=True,
#             )
#             candidates.extend(found)

#         for p in candidates:
#             if p.exists() and p.is_file():
#                 try:
#                     self.data = json.loads(p.read_text(encoding="utf-8"))
#                     print(f"📘 Loaded Layer 1 Topology Context from: {p}")
#                     return
#                 except Exception:
#                     pass

#     def get_discovered_tabs(self) -> List[str]:
#         tabs = self.data.get("discovered_workspace_tabs", [])
#         if tabs:
#             return [str(t) for t in tabs]
#         return list(self.data.get("tabs_audited", {}).keys())

#     def get_tab_context(self, tab_label: str) -> Dict[str, Any]:
#         tabs = self.data.get("tabs_audited", {})
#         if tab_label in tabs:
#             return tabs[tab_label]
#         for k, v in tabs.items():
#             if k.lower().strip() == (tab_label or "").lower().strip():
#                 return v
#         return {}

#     def match_entity_metadata(
#         self, tab_label: str, raw_card_title: str, sample_headers: List[str]
#     ) -> Dict[str, Any]:
#         tab_ctx = self.get_tab_context(tab_label)
#         entities = tab_ctx.get("workspace_entities", [])
#         raw_norm = (raw_card_title or "").lower().strip()

#         for ent in entities:
#             l1_title = ent.get("title", "")
#             if l1_title and (
#                 l1_title.lower() == raw_norm
#                 or l1_title.lower() in raw_norm
#                 or (
#                     not raw_norm.startswith("component_card")
#                     and raw_norm in l1_title.lower()
#                 )
#             ):
#                 return ent

#         if sample_headers:
#             live_set = {h.lower().strip() for h in sample_headers if h}
#             best_ent: Optional[Dict[str, Any]] = None
#             best_overlap = 0
#             for ent in entities:
#                 l1_headers = ent.get("grid_summary", {}).get("sample_headers", [])
#                 l1_set = {h.lower().strip() for h in l1_headers if h}
#                 overlap = len(live_set.intersection(l1_set))
#                 if overlap > best_overlap:
#                     best_overlap = overlap
#                     best_ent = ent
#             if best_ent and best_overlap >= 2:
#                 return best_ent

#         return {}

#     def build_reachability_chain(
#         self, tab_label: str, entity_meta: Dict[str, Any], fallback_title: str
#     ) -> List[str]:
#         if not entity_meta:
#             return [f"Tab('{tab_label}')", f"Wave0_InitialMount('{fallback_title}')"]

#         title = entity_meta.get("title", fallback_title)
#         wave = entity_meta.get("mounted_in_wave", "WAVE_0_PRE_TRIGGER_ROOT")
#         upstreams = entity_meta.get("upstream_driver_grids", [])
#         tab_ctx = self.get_tab_context(tab_label)
#         edges = tab_ctx.get("grid_to_grid_causal_dag_edges", [])

#         chain = [f"Tab('{tab_label}')"]
#         if wave == "WAVE_0_PRE_TRIGGER_ROOT" or not upstreams:
#             if entity_meta.get("initial_expansion_state") == "COLLAPSED_ON_LOAD":
#                 chain.append(f"UnfoldCollapsedCard('{title}')")
#             chain.append(f"Wave0_RootMount('{title}')")
#             return chain

#         for up in upstreams:
#             matching_edge = next(
#                 (
#                     e
#                     for e in edges
#                     if e.get("upstream_driver_grid") == up
#                     and e.get("downstream_target_entity") == title
#                 ),
#                 None,
#             )
#             if matching_edge:
#                 mech = matching_edge.get("trigger_mechanic", "ROW_SELECT")
#                 row_lbl = matching_edge.get("actuated_row_label", "Row_0")
#                 chain.append(f"DriverGrid('{up}')::{mech}('{row_lbl}')")
#             else:
#                 chain.append(f"DriverGrid('{up}')")

#         if entity_meta.get("initial_expansion_state") == "COLLAPSED_ON_LOAD":
#             chain.append(f"UnfoldCollapsedCard('{title}')")
#         chain.append(f"{wave}('{title}')")
#         return chain



# # FILE: harvester/layer1_context_bridge.py
# import json
# from pathlib import Path
# from typing import Any, Dict, List, Optional


# class Layer1ContextBridge:
#     """
#     Loads `layer1_topology_and_graphql_dag.json` to provide ground-truth workspace tabs,
#     card inventories, GraphQL `dimension_levels`, and multi-wave causal trigger chains (Wave 0 -> Wave 1 -> Wave 3 Promo).
#     """

#     def __init__(self, json_path: str = "layer1_topology_and_graphql_dag.json"):
#         self.data: Dict[str, Any] = {}
#         self._load(json_path)

#     def _load(self, json_path: str) -> None:
#         candidates = [
#             Path(json_path),
#             Path("harvester_outputs") / json_path,
#         ]
#         if Path("harvester_outputs").exists():
#             found = sorted(
#                 Path("harvester_outputs").rglob("layer1_topology_and_graphql_dag.json"),
#                 key=lambda p: p.stat().st_mtime,
#                 reverse=True,
#             )
#             candidates.extend(found)

#         for p in candidates:
#             if p.exists() and p.is_file():
#                 try:
#                     self.data = json.loads(p.read_text(encoding="utf-8"))
#                     print(f"📘 Loaded Layer 1 Topology Context from: {p}")
#                     return
#                 except Exception:
#                     pass

#     def get_discovered_tabs(self) -> List[str]:
#         tabs = self.data.get("discovered_workspace_tabs", [])
#         if tabs:
#             return [str(t) for t in tabs]
#         return list(self.data.get("tabs_audited", {}).keys())

#     def get_tab_context(self, tab_label: str) -> Dict[str, Any]:
#         tabs = self.data.get("tabs_audited", {})
#         if tab_label in tabs:
#             return tabs[tab_label]
#         for k, v in tabs.items():
#             if k.lower().strip() == (tab_label or "").lower().strip():
#                 return v
#         return {}

#     def match_entity_metadata(
#         self, tab_label: str, raw_card_title: str, sample_headers: List[str]
#     ) -> Dict[str, Any]:
#         tab_ctx = self.get_tab_context(tab_label)
#         entities = tab_ctx.get("workspace_entities", [])
#         raw_norm = (raw_card_title or "").lower().strip()

#         for ent in entities:
#             l1_title = ent.get("title", "")
#             if l1_title and (
#                 l1_title.lower() == raw_norm
#                 or l1_title.lower() in raw_norm
#                 or (
#                     not raw_norm.startswith("component_card")
#                     and raw_norm in l1_title.lower()
#                 )
#             ):
#                 return ent

#         if sample_headers:
#             live_set = {h.lower().strip() for h in sample_headers if h}
#             best_ent: Optional[Dict[str, Any]] = None
#             best_overlap = 0
#             for ent in entities:
#                 l1_headers = ent.get("grid_summary", {}).get("sample_headers", [])
#                 l1_set = {h.lower().strip() for h in l1_headers if h}
#                 overlap = len(live_set.intersection(l1_set))
#                 if overlap > best_overlap:
#                     best_overlap = overlap
#                     best_ent = ent
#             if best_ent and best_overlap >= 2:
#                 return best_ent

#         return {}

#     def build_reachability_chain(
#         self, tab_label: str, entity_meta: Dict[str, Any], fallback_title: str
#     ) -> List[str]:
#         if not entity_meta:
#             return [f"Tab('{tab_label}')", f"Wave0_InitialMount('{fallback_title}')"]

#         title = entity_meta.get("title", fallback_title)
#         wave = entity_meta.get("mounted_in_wave", "WAVE_0_PRE_TRIGGER_ROOT")
#         upstreams = entity_meta.get("upstream_driver_grids", [])
#         tab_ctx = self.get_tab_context(tab_label)
#         edges = tab_ctx.get("grid_to_grid_causal_dag_edges", [])

#         chain = [f"Tab('{tab_label}')"]
#         if wave == "WAVE_0_PRE_TRIGGER_ROOT" or not upstreams:
#             if entity_meta.get("initial_expansion_state") == "COLLAPSED_ON_LOAD":
#                 chain.append(f"UnfoldCollapsedCard('{title}')")
#             chain.append(f"Wave0_RootMount('{title}')")
#             return chain

#         for up in upstreams:
#             matching_edge = next(
#                 (
#                     e
#                     for e in edges
#                     if e.get("upstream_driver_grid") == up
#                     and e.get("downstream_target_entity") == title
#                 ),
#                 None,
#             )
#             if matching_edge:
#                 mech = matching_edge.get("trigger_mechanic", "ROW_SELECT")
#                 row_lbl = matching_edge.get("actuated_row_label", "Row_0")
#                 chain.append(f"DriverGrid('{up}')::{mech}('{row_lbl}')")
#             else:
#                 chain.append(f"DriverGrid('{up}')")

#         if entity_meta.get("initial_expansion_state") == "COLLAPSED_ON_LOAD":
#             chain.append(f"UnfoldCollapsedCard('{title}')")
#         chain.append(f"{wave}('{title}')")
#         return chain













# FILE: harvester/layer1_context_bridge.py
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


class Layer1ContextBridge:
    """
    Loads `layer1_topology_and_graphql_dag.json` to provide ground-truth workspace tabs,
    card inventories, GraphQL `dimension_levels`, and multi-wave causal trigger chains (Wave 0 -> Wave 1 -> Wave 3 Promo).
    """

    def __init__(self, json_path: str = "layer1_topology_and_graphql_dag.json"):
        self.data: Dict[str, Any] = {}
        self._load(json_path)

    def _load(self, json_path: str) -> None:
        candidates = [
            Path(json_path),
            Path("harvester_outputs") / json_path,
        ]
        if Path("harvester_outputs").exists():
            found = sorted(
                Path("harvester_outputs").rglob("layer1_topology_and_graphql_dag.json"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            candidates.extend(found)

        for p in candidates:
            if p.exists() and p.is_file():
                try:
                    self.data = json.loads(p.read_text(encoding="utf-8"))
                    print(f"📘 Loaded Layer 1 Topology Context from: {p}")
                    return
                except Exception:
                    pass

    def get_discovered_tabs(self) -> List[str]:
        tabs = self.data.get("discovered_workspace_tabs", [])
        if tabs:
            return [str(t) for t in tabs]
        return list(self.data.get("tabs_audited", {}).keys())

    def get_tab_context(self, tab_label: str) -> Dict[str, Any]:
        tabs = self.data.get("tabs_audited", {})
        if tab_label in tabs:
            return tabs[tab_label]
        for k, v in tabs.items():
            if k.lower().strip() == (tab_label or "").lower().strip():
                return v
        return {}

    def tab_has_promo_flag_wave(self, tab_label: str) -> bool:
        """
        Checks if Layer 1 recorded a Wave 3 Promo Flag edge or entity on `tab_label`,
        or if `Weekly Summary` is present on the tab.
        """
        tab_ctx = self.get_tab_context(tab_label)
        if not tab_ctx:
            return True
        for ent in tab_ctx.get("workspace_entities", []):
            if "PROMO" in str(ent.get("mounted_in_wave", "")).upper():
                return True
        for edge in tab_ctx.get("grid_to_grid_causal_dag_edges", []):
            if "PROMO" in str(edge.get("trigger_mechanic", "")).upper():
                return True
        return False

    def match_entity_metadata(
        self, tab_label: str, raw_card_title: str, sample_headers: List[str]
    ) -> Dict[str, Any]:
        tab_ctx = self.get_tab_context(tab_label)
        entities = tab_ctx.get("workspace_entities", [])
        raw_norm = (raw_card_title or "").lower().strip()
        # Strip trailing "columns" or "all columns" noise from collapsed card headers
        if raw_norm.endswith(" all columns"):
            raw_norm = raw_norm[: -len(" all columns")].strip()
        elif raw_norm.endswith(" columns"):
            raw_norm = raw_norm[: -len(" columns")].strip()

        for ent in entities:
            l1_title = ent.get("title", "")
            if l1_title and (
                l1_title.lower() == raw_norm
                or l1_title.lower() in raw_norm
                or (
                    not raw_norm.startswith("component_card")
                    and raw_norm in l1_title.lower()
                )
            ):
                return ent

        if sample_headers:
            live_set = {h.lower().strip() for h in sample_headers if h}
            best_ent: Optional[Dict[str, Any]] = None
            best_overlap = 0
            for ent in entities:
                l1_headers = ent.get("grid_summary", {}).get("sample_headers", [])
                l1_set = {h.lower().strip() for h in l1_headers if h}
                overlap = len(live_set.intersection(l1_set))
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_ent = ent
            if best_ent and best_overlap >= 2:
                return best_ent

        return {}

    def build_reachability_chain(
        self, tab_label: str, entity_meta: Dict[str, Any], fallback_title: str
    ) -> List[str]:
        if not entity_meta:
            return [f"Tab('{tab_label}')", f"Wave0_InitialMount('{fallback_title}')"]

        title = entity_meta.get("title", fallback_title)
        wave = entity_meta.get("mounted_in_wave", "WAVE_0_PRE_TRIGGER_ROOT")
        upstreams = entity_meta.get("upstream_driver_grids", [])
        tab_ctx = self.get_tab_context(tab_label)
        edges = tab_ctx.get("grid_to_grid_causal_dag_edges", [])

        chain = [f"Tab('{tab_label}')"]
        if wave == "WAVE_0_PRE_TRIGGER_ROOT" or not upstreams:
            if entity_meta.get("initial_expansion_state") == "COLLAPSED_ON_LOAD":
                chain.append(f"UnfoldCollapsedCard('{title}')")
            chain.append(f"Wave0_RootMount('{title}')")
            return chain

        for up in upstreams:
            matching_edge = next(
                (
                    e
                    for e in edges
                    if e.get("upstream_driver_grid") == up
                    and e.get("downstream_target_entity") == title
                ),
                None,
            )
            if matching_edge:
                mech = matching_edge.get("trigger_mechanic", "ROW_SELECT")
                row_lbl = matching_edge.get("actuated_row_label", "Row_0")
                chain.append(f"DriverGrid('{up}')::{mech}('{row_lbl}')")
            else:
                chain.append(f"DriverGrid('{up}')")

        if entity_meta.get("initial_expansion_state") == "COLLAPSED_ON_LOAD":
            chain.append(f"UnfoldCollapsedCard('{title}')")
        chain.append(f"{wave}('{title}')")
        return chain

"""
SEAL v2 — agents/kb_context_loader.py (v11.2.1 — Universal Knowledge Base Slicer)
=================================================================================
Loads `Config/Demand_Analysis/da_universal.json` (v5.0.0) and provides targeted,
token-efficient slices for Layer 0, Layer 1, Layer 2, and Layer 3 specialized agents.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


class UniversalKBContextLoader:
    """
    Centralized loader & slicer for `da_universal.json` (v5.0.0).
    Exposes:
      • `get_layer1_topology_context()`
      • `get_layer2_complex_filter_context()`
      • `get_layer3_dual_lens_context()`
      • `slice_for_domains_and_laws(...)`
    """

    def __init__(
        self,
        kb_path: Path = Path("./Config/Demand_Analysis/da_universal.json"),
    ) -> None:
        self.kb_path = Path(kb_path)
        self._raw_kb: Dict[str, Any] = self._load_kb()

    def _load_kb(self) -> Dict[str, Any]:
        if not self.kb_path.exists():
            # Fallback relative to repository root if invoked from a subdirectory
            alt_path = Path(__file__).resolve().parent.parent / "Config" / "Demand_Analysis" / "da_universal.json"
            if alt_path.exists():
                self.kb_path = alt_path
        if self.kb_path.exists():
            try:
                return json.loads(self.kb_path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    @property
    def raw_kb(self) -> Dict[str, Any]:
        return self._raw_kb

    def get_all_domains_map(self) -> Dict[str, Any]:
        return (
            self._raw_kb.get("2_exhaustive_behavioral_mechanics_by_domain")
            or self._raw_kb.get("1_exhaustive_behavioral_mechanics_by_domain")
            or {}
        )

    def get_all_laws_list(self) -> List[Dict[str, Any]]:
        return (
            self._raw_kb.get("3_universal_mathematical_and_reconciliation_laws")
            or self._raw_kb.get("2_universal_mathematical_and_reconciliation_laws")
            or []
        )

    def slice_for_domains_and_laws(
        self,
        domain_keys: Optional[Iterable[str]] = None,
        law_prefixes: Optional[Iterable[str]] = None,
        include_rings: bool = True,
        include_primitives: bool = False,
    ) -> Dict[str, Any]:
        all_domains = self.get_all_domains_map()
        if domain_keys is None:
            selected_domains = all_domains
        else:
            want_doms = set(domain_keys)
            selected_domains = {
                k: v for k, v in all_domains.items() if k in want_doms
            }

        all_laws = self.get_all_laws_list()
        if law_prefixes is None:
            selected_laws = all_laws
        else:
            prefixes = tuple(law_prefixes)
            selected_laws = [
                law for law in all_laws
                if str(law.get("law_id") or "").startswith(prefixes)
            ]

        sliced: Dict[str, Any] = {
            "kb_id": self._raw_kb.get("kb_id", "universal_workcloud_demand_analysis_knowledge_base"),
            "version": self._raw_kb.get("version", "5.0.0"),
            "design_principle": self._raw_kb.get("design_principle", ""),
        }
        if include_rings:
            sliced["spatial_and_network_delta_rings"] = (
                self._raw_kb.get("0_universal_spatial_and_network_delta_rings") or {}
            )
        if include_primitives:
            sliced["universal_browser_physics_primitives_dsl"] = (
                self._raw_kb.get("1_universal_browser_physics_primitives_dsl") or {}
            )
        sliced["applicable_domains"] = selected_domains
        sliced["applicable_mathematical_and_graphql_laws"] = selected_laws
        return sliced

    def get_layer1_topology_context(self) -> Dict[str, Any]:
        """
        Slices the exact KB domains, archetype catalogs, and GraphQL/Trigger laws
        needed by `Layer1WorkbookTopologyAgent`.
        """
        layer1_domains = [
            "DOMAIN_01_AUTH_LAUNCHER_AND_TOP_LEVEL_NAVIGATION",
            "DOMAIN_08_HIERARCHY_DRILL_UP_DOWN_ACROSS_AND_MULTI_SELECT",
            "DOMAIN_09_DOWNSTREAM_LOCATION_GRID_AND_SUMMARY_TOTALS_RECONCILIATION",
            "DOMAIN_10_LOCAL_AND_COMPLEX_FILTER_PANELS",
            "DOMAIN_11_TIME_SERIES_CHART_AND_BIDIRECTIONAL_GRID_SYNC",
            "DOMAIN_12_TEMPORAL_MATRIX_GRID_MATH_FLAGS_AND_TIMEZONE_GUARDS",
            "DOMAIN_14_SPECIALIZED_WORKBENCHES_EXPORT_FVA_AND_NEW_ITEM_CLONING",
            "DOMAIN_15_ARCHETYPE_CATALOG_MAIN_STANDARD_GRIDS",
            "DOMAIN_16_ARCHETYPE_CATALOG_COMPLEX_FILTERS_CARD",
            "DOMAIN_17_ARCHETYPE_CATALOG_TIME_SERIES_CHARTS",
            "DOMAIN_18_ARCHETYPE_CATALOG_TIME_SERIES_GRIDS",
        ]
        layer1_laws = [
            "LAW_01",
            "LAW_02",
            "LAW_05",
            "LAW_07",
            "LAW_11",
            "LAW_12",
            "LAW_13",
            "LAW_14",
            "LAW_15",
        ]
        return self.slice_for_domains_and_laws(
            domain_keys=layer1_domains,
            law_prefixes=layer1_laws,
            include_rings=True,
            include_primitives=False,
        )

    def get_layer2_complex_filter_context(self) -> Dict[str, Any]:
        """
        Slices the KB domains and laws needed for Layer 2 Complex Filter exploration.
        """
        layer2_domains = [
            "DOMAIN_09_DOWNSTREAM_LOCATION_GRID_AND_SUMMARY_TOTALS_RECONCILIATION",
            "DOMAIN_10_LOCAL_AND_COMPLEX_FILTER_PANELS",
            "DOMAIN_11_TIME_SERIES_CHART_AND_BIDIRECTIONAL_GRID_SYNC",
            "DOMAIN_12_TEMPORAL_MATRIX_GRID_MATH_FLAGS_AND_TIMEZONE_GUARDS",
            "DOMAIN_14_SPECIALIZED_WORKBENCHES_EXPORT_FVA_AND_NEW_ITEM_CLONING",
            "DOMAIN_16_ARCHETYPE_CATALOG_COMPLEX_FILTERS_CARD",
        ]
        layer2_laws = [
            "LAW_02",
            "LAW_06",
            "LAW_07",
            "LAW_11",
            "LAW_12",
            "LAW_13",
            "LAW_14",
        ]
        return self.slice_for_domains_and_laws(
            domain_keys=layer2_domains,
            law_prefixes=layer2_laws,
            include_rings=True,
            include_primitives=True,
        )

    def get_layer3_dual_lens_context(self) -> Dict[str, Any]:
        """
        Slices the complete domain and mathematical laws for Layer 3 Dual-Lens agents.
        """
        return self.slice_for_domains_and_laws(
            domain_keys=None,
            law_prefixes=None,
            include_rings=True,
            include_primitives=True,
        )

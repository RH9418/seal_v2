"""
SEAL v2 — agents/schemas/layer1_workbook_topology_schema.py (v11.2)
===================================================================
Strict Pydantic schemas for the standalone Layer 1 Workbook Topology & Trigger Agent.
Enforces exhaustive per-tab and per-entity architectural reporting.
"""

from __future__ import annotations

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


EntityArchetypeLiteral = Literal[
    "MAIN_STANDARD_GRID",
    "COMPLEX_FILTER_CARD",
    "TIME_SERIES_CHART",
    "TIME_SERIES_GRID",
    "GENERIC_WORKSPACE_CARD",
]


class EntitySpatialAndTriggerAudit(BaseModel):
    section_id: str = Field(description="Section identifier (e.g., S3, S4).")
    entity_title: str = Field(description="Exact UI card title.")
    archetype: EntityArchetypeLiteral = Field(description="Classified functional archetype.")
    vertical_rank: int = Field(description="1-based top-to-bottom spatial order on the tab.")
    viewport_zone: str = Field(
        description="Spatial position description including pixel coordinates (e.g. 'Top Root Zone (#1 of 5, y=142px, h=280px)')."
    )
    available_pre_trigger: bool = Field(
        description="True if present in Wave 0 root view before any grid row trigger; False if mounted post-trigger."
    )
    mounted_in_wave: str = Field(
        description="Exact wave in which the entity mounted (e.g., WAVE_0_PRE_TRIGGER_ROOT, WAVE_1_POST_MASTER_TRIGGER, WAVE_3_POST_PROMO_FLAG_TRIGGER)."
    )
    initial_expansion_state: str = Field(
        description="Whether the card was EXPANDED_ON_LOAD or COLLAPSED_ON_LOAD (and auto-expanded in Wave 0/1)."
    )
    upstream_driver_grids: List[str] = Field(
        default_factory=list,
        description="Upstream driver grids that causally mount or requery this entity. Empty list [] if independent pre-trigger root entity."
    )
    trigger_mechanic_observed: str = Field(
        description="Exact trigger mechanic if this entity is a driver grid or mounted by one (e.g., AUTO_ON_ROW_SELECT, UNCHECK_RECHECK_PLUS_CARD_APPLY, MULTI_SELECT_TOGGLE_PLUS_CARD_APPLY, PROMO_FLAG_CLICK, NONE_NOT_A_DRIVER)."
    )
    bound_graphql_operation_1to1: Optional[str] = Field(
        default=None,
        description="Exclusive 1:1 bound GraphQL operationName for grids, or shared time-series query for charts."
    )
    graphql_schema_and_scope_details: str = Field(
        description="Detailed breakdown of the bound GraphQL query's datatables, dimensionLevels, aggregatedMeasures, and active dimensionFilters (or Complex Filter slicer fields)."
    )
    architectural_role_explanation: str = Field(
        description="Thorough explanation of this entity's role in the tab workflow, how it interacts with upstream/downstream siblings, and what data grain it displays."
    )


class TabTopologySynthesis(BaseModel):
    tab_label: str
    pre_trigger_root_entities: List[str] = Field(
        description="Entities visible in Wave 0 before any grid row selection."
    )
    post_trigger_mounted_entities: List[str] = Field(
        description="Entities that mounted only after actuating an upstream driver grid or promo flag."
    )
    multi_hop_causal_chain_explanation: str = Field(
        description="Detailed step-by-step narrative of the causal trigger DAG on this tab (Wave 0 -> Wave 1 -> Wave 2 -> Wave 3 Promo Flag hunt/click), naming exact grids, rows, and GraphQL operations."
    )
    promo_flag_hunt_and_probe_summary: str = Field(
        description="Detailed report of Time-Series Promo Flag detection/hunting (whether found on initial row, via Select-All, or via Descending metric column sort sweep, and what clicking the Promo flag mounted or triggered)."
    )
    entities_spatial_and_trigger_inventory: List[EntitySpatialAndTriggerAudit]


class Layer1WorkbookTopologyVerdict(BaseModel):
    workbook_executive_summary: str = Field(
        description="Comprehensive multi-paragraph architectural synthesis of the entire Demand Analysis workbook across all audited tabs, contrasting tab patterns, master-to-secondary-to-timeseries chains, summary total cards, and GraphQL data lineage."
    )
    tabs_topology_synthesis: List[TabTopologySynthesis]
    kb_laws_verified_in_layer1: List[str] = Field(
        description="Specific universal laws from da_universal.json (e.g., LAW_01, LAW_02, LAW_11, LAW_13, LAW_14, LAW_15) empirically proven during Layer 1 with concrete evidence."
    )
    layer2_complex_filter_handoff_plan: List[str] = Field(
        description="Detailed, tab-specific execution plan for Layer 2 Complex Filter exploration, listing every discovered Complex Filter card, its field labels, whether it is Pre-Trigger Root or Post-Trigger Mounted, and which downstream grids/GraphQL operations are expected to reload."
    )

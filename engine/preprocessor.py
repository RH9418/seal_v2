# engine/preprocessor.py
"""
Offline Knowledge Preprocessor Slot:
Ingests raw client artifacts from `workspaces/<client_id>/raw_inputs/`:
  - `excel_test_cases/*.xlsx` (e.g., 2,000+ legacy test cases)
  - `screenshots/*.png`
  - `docs_and_scripts/*` (Confluence exports, Jira dumps, existing scripts)
And distills them into `workspaces/<client_id>/compiled_plan/exploration_plan.json`
BEFORE the live Explorer runs!
"""
from pathlib import Path
from typing import Dict, Any
from engine.context_hub import WorkspaceContextHub


class ArtifactPreprocessor:
    def __init__(self, hub: WorkspaceContextHub):
        self.hub = hub

    def has_raw_artifacts(self) -> bool:
        excel_files = list(self.hub.raw_excel_dir.glob("*.xls*"))
        screenshots = list(self.hub.raw_screenshots_dir.glob("*.*"))
        docs = list(self.hub.raw_docs_dir.glob("*.*"))
        return bool(excel_files or screenshots or docs)

    async def build_or_update_exploration_plan(self) -> Dict[str, Any]:
        """
        Placeholder hook for Stage 0 Offline Preprocessing:
        1. Chunks & summarizes 2,000+ Excel test rows by Tab/Module using openpyxl.
        2. Pairs Excel module summaries with uploaded application screenshots.
        3. Populates `hub.client_plan.section_hints`, `domain_keywords`, and `preprocessed_application_context`.
        """
        excel_files = [f.name for f in self.hub.raw_excel_dir.glob("*.xls*")]
        screenshots = [f.name for f in self.hub.raw_screenshots_dir.glob("*.*")]
        docs = [f.name for f in self.hub.raw_docs_dir.glob("*.*")]

        summary = {
            "detected_excel_sheets": excel_files,
            "detected_screenshots": screenshots,
            "detected_docs_or_scripts": docs,
            "status": "Ready for preprocessing pipeline when raw files are placed in raw_inputs/"
        }
        return summary

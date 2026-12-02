import os
from pathlib import Path
from typing import Any, Dict
import yaml


class Layer3PromptLoader:
    """Loads externalized YAML/Markdown prompts and playbooks so prompts never live in Python code."""

    def __init__(self, prompt_file: str = "prompts/layer3_agent_prompts.yaml"):
        self.prompt_path = Path(prompt_file)
        self._data: Dict[str, Any] = {}
        self.reload()

    def reload(self) -> None:
        if self.prompt_path.exists():
            with open(self.prompt_path, "r", encoding="utf-8") as f:
                self._data = yaml.safe_load(f) or {}
        else:
            self._data = {}

    @property
    def domain_playbooks(self) -> str:
        return str(self._data.get("domain_knowledge_playbooks", "")).strip()

    def get_agent_system_prompt(self, agent_key: str) -> str:
        section = self._data.get(agent_key, {})
        base = str(section.get("system_prompt", "")).strip()
        return f"{base}\n\n{self.domain_playbooks}".strip()
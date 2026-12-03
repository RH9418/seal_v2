# # FILE: prompts/prompt_loader.py
# from pathlib import Path
# from typing import Any, Dict
# import yaml


# class Layer3PromptLoader:
#     """
#     Loads externalized agent prompts and domain playbooks from `prompts/layer3_agent_prompts.yaml`.
#     """

#     def __init__(self, yaml_path: str = "prompts/layer3_agent_prompts.yaml"):
#         self.yaml_path = Path(yaml_path)
#         self._cache: Dict[str, Any] = {}
#         self.reload()

#     def reload(self) -> None:
#         if not self.yaml_path.exists():
#             self._cache = {}
#             return
#         with self.yaml_path.open("r", encoding="utf-8") as f:
#             self._cache = yaml.safe_load(f) or {}

#     def get_domain_playbooks(self) -> str:
#         return str(self._cache.get("domain_knowledge_playbooks", ""))

#     def get_agent_prompt(self, agent_key: str, field: str = "system_prompt") -> str:
#         section = self._cache.get(agent_key, {})
#         if isinstance(section, dict):
#             return str(section.get(field, ""))
#         return ""



# FILE: prompts/prompt_loader.py
from pathlib import Path
from typing import Any, Dict
import yaml


class Layer3PromptLoader:
    """
    Loads externalized agent prompts and domain playbooks from `prompts/layer3_agent_prompts.yaml`.
    """

    def __init__(self, yaml_path: str = "prompts/layer3_agent_prompts.yaml"):
        self.yaml_path = Path(yaml_path)
        self._cache: Dict[str, Any] = {}
        self.reload()

    def reload(self) -> None:
        if not self.yaml_path.exists():
            self._cache = {}
            return
        with self.yaml_path.open("r", encoding="utf-8") as f:
            self._cache = yaml.safe_load(f) or {}

    def get_domain_playbooks(self) -> str:
        return str(self._cache.get("domain_knowledge_playbooks", ""))

    def get_agent_prompt(self, agent_key: str, field: str = "system_prompt") -> str:
        section = self._cache.get(agent_key, {})
        if isinstance(section, dict):
            return str(section.get(field, ""))
        return ""
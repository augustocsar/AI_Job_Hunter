"""Carregamento e validação de variáveis de ambiente (.env) e arquivos YAML."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from ai_job_hunter.models.profile import ProfileConfig, SearchConfig


def get_project_root(start_dir: Path | None = None) -> Path:
    """Encontra a raiz do projeto procurando por pyproject.toml."""
    current = (start_dir or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").exists():
            return candidate
    return current


class EnvSettings(BaseSettings):
    """Variáveis de ambiente carregadas do .env (nunca logar segredos)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_fast: str = Field(default="gemini/gemini-3.5-flash-lite", alias="LLM_FAST")
    llm_smart: str = Field(default="gemini/gemini-3.5-flash", alias="LLM_SMART")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    apify_api_token: str | None = Field(default=None, alias="APIFY_API_TOKEN")
    adzuna_app_id: str | None = Field(default=None, alias="ADZUNA_APP_ID")
    adzuna_app_key: str | None = Field(default=None, alias="ADZUNA_APP_KEY")

    def credential_status(self) -> dict[str, bool]:
        """Retorna apenas se cada credencial está preenchida (sem expor segredos)."""
        return {
            "gemini": bool(self.gemini_api_key),
            "openai": bool(self.openai_api_key),
            "apify": bool(self.apify_api_token),
            "adzuna": bool(self.adzuna_app_id and self.adzuna_app_key),
        }

    def has_llm_key_for_model(self, model_name: str) -> bool:
        """Verifica se há chave configurada compatível com o prefixo do modelo LiteLLM."""
        lower = model_name.lower()
        if lower.startswith("gemini/") or lower.startswith("google/"):
            return bool(self.gemini_api_key)
        if lower.startswith("openai/") or lower.startswith("gpt-"):
            return bool(self.openai_api_key)
        return bool(self.gemini_api_key or self.openai_api_key)


class AppContext:
    """Agrupa caminhos do projeto, configurações validadas e variáveis de ambiente."""

    def __init__(
        self,
        root_dir: Path | None = None,
        search_config_path: Path | None = None,
        profile_config_path: Path | None = None,
        fallback_to_example: bool = True,
    ) -> None:
        self.root_dir = get_project_root(root_dir)
        env_path = self.root_dir / ".env"
        if env_path.exists():
            load_dotenv(env_path, override=True)

        self.env = EnvSettings()
        self.data_dir = self.root_dir / "data"
        self.outputs_dir = self.root_dir / "outputs"
        self.fixtures_dir = self.root_dir / "fixtures"
        self.templates_dir = self.root_dir / "templates"
        self.index_path = self.data_dir / "jobs_index.json"
        self.resume_cache_path = self.data_dir / "resume_cache.json"

        self.search_config_path = self._resolve_yaml_path(
            explicit=search_config_path,
            default_rel=Path("config") / "search.yaml",
            example_rel=Path("config") / "search.yaml.example",
            fallback_to_example=fallback_to_example,
        )
        self.profile_config_path = self._resolve_yaml_path(
            explicit=profile_config_path,
            default_rel=Path("config") / "profile.yaml",
            example_rel=Path("config") / "profile.yaml.example",
            fallback_to_example=fallback_to_example,
        )

        self.search_config = self._load_yaml_model(self.search_config_path, SearchConfig)
        self.profile_config = self._load_yaml_model(self.profile_config_path, ProfileConfig)

    def _resolve_yaml_path(
        self,
        explicit: Path | None,
        default_rel: Path,
        example_rel: Path,
        fallback_to_example: bool,
    ) -> Path:
        if explicit is not None:
            return explicit.resolve()
        default_path = self.root_dir / default_rel
        if default_path.exists():
            return default_path
        example_path = self.root_dir / example_rel
        if fallback_to_example and example_path.exists():
            return example_path
        raise FileNotFoundError(
            f"Arquivo de configuração não encontrado: {default_path}. "
            f"Copie {example_path} para {default_path} e personalize."
        )

    @staticmethod
    def _load_yaml_model(path: Path, model_cls: type[Any]) -> Any:
        raw_text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text) or {}
        return model_cls.model_validate(data)

    def resolve_resume_path(self) -> Path:
        """Resolve o caminho do currículo configurado (relativo à raiz ou absoluto)."""
        configured = Path(self.profile_config.resume_path)
        if configured.is_absolute():
            return configured
        return (self.root_dir / configured).resolve()

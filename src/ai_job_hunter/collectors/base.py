"""Interface base para coletores plugáveis de vagas."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ai_job_hunter.models.job import RawJob


class CollectorError(RuntimeError):
    """Erro encapsulado de coleta de uma fonte específica."""


class BaseCollector(ABC):
    """Contrato comum para todas as fontes de coleta."""

    source_name: str

    @abstractmethod
    def collect(self, limit: int | None = None) -> list[RawJob]:
        """Coleta vagas na fonte e retorna lista normalizada de RawJob."""

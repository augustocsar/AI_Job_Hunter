"""Camada de persistência local em JSON atômico."""

from ai_job_hunter.storage.index_store import IndexStore, atomic_write_json

__all__ = ["IndexStore", "atomic_write_json"]

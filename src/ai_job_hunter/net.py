"""Utilitários de rede (priorização segura de IPv4 para evitar timeouts de IPv6 no Windows)."""

from __future__ import annotations

import os
import socket
from typing import Any

_PATCHED = False
_ORIGINAL_GETADDRINFO = socket.getaddrinfo


def enable_ipv4_preference() -> None:
    """Prioriza/filtra endereços IPv4 (AF_INET) quando disponíveis para evitar stalls de IPv6.

    Pode ser desativado definindo AI_JOB_HUNTER_ALLOW_IPV6=1 no ambiente.
    Se o host possuir apenas registros IPv6, mantém o resultado original sem quebrar.
    """
    global _PATCHED
    if _PATCHED or os.getenv("AI_JOB_HUNTER_ALLOW_IPV6") == "1":
        return

    def _ipv4_preferred_getaddrinfo(
        host: Any,
        port: Any,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> list[Any]:
        results = _ORIGINAL_GETADDRINFO(host, port, family, type, proto, flags)
        if family == socket.AF_UNSPEC:
            ipv4_only = [res for res in results if res[0] == socket.AF_INET]
            if ipv4_only:
                return ipv4_only
        return results

    socket.getaddrinfo = _ipv4_preferred_getaddrinfo  # type: ignore[assignment]
    _PATCHED = True

"""Download das fontes públicas com tentativas e limite de taxa.

Toda ingestão recebe `fetch` por parâmetro; os testes passam um falso e nunca usam a rede.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

import httpx

USER_AGENT = "finrag-cvm/0.4 (+https://github.com/AbnerRidigolo/finrag-cvm)"
TENTATIVAS = 3

Fetch = Callable[[str], bytes]


def _retentavel(e: Exception) -> bool:
    if isinstance(e, httpx.HTTPStatusError):
        return e.response.status_code == 429 or e.response.status_code >= 500
    return isinstance(e, httpx.TransportError)


def fetch(url: str, *, timeout: float = 120, sleep: Callable[[float], None] = time.sleep) -> bytes:
    """GET com 3 tentativas e espera exponencial (1 s, 2 s) em erro de rede, 429 e 5xx.

    Erro 4xx que não é 429 sobe na hora: quem chama decide (o SGS usa 404 para "sem dados").
    """
    for tentativa in range(TENTATIVAS):
        try:
            r = httpx.get(
                url, timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT}
            )
            r.raise_for_status()
            return r.content
        except Exception as e:
            if tentativa == TENTATIVAS - 1 or not _retentavel(e):
                raise
            sleep(2**tentativa)
    raise AssertionError("inalcançável")


class Throttle:
    """No máximo `per_second` chamadas por segundo a `wait()` (2/s no rad.cvm.gov.br)."""

    def __init__(
        self,
        per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.intervalo = 1.0 / per_second
        self._clock, self._sleep = clock, sleep
        self._proxima = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            agora = self._clock()
            if agora < self._proxima:
                self._sleep(self._proxima - agora)
                agora = self._proxima
            self._proxima = agora + self.intervalo

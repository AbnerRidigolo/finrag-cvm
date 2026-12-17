"""Versão dos dados servidos: lê `ouro.meta_data_version` com cache curto (DAT-08).

O ouro é trocado inteiro, por `os.replace`, quando uma carga passa nos testes. Cada carga que
muda o conteúdo grava uma linha nova em `ouro.meta_data_version`. A API lê a mais recente e a
guarda por até 60 s, então uma resposta nunca mostra uma versão com mais de 60 s de atraso.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path

from finrag.ouro import conectar_ouro

# Qualificado pelo catálogo: um arquivo chamado ouro.duckdb vira o catálogo "ouro" e deixaria
# "ouro.meta_data_version" ambíguo entre o catálogo e o schema.
QUERY = (
    'SELECT data_version FROM "{catalogo}".ouro.meta_data_version ORDER BY criado_em DESC LIMIT 1'
)


class DataVersionReader:
    def __init__(
        self,
        ouro_path: str | Path,
        ttl_s: float = 60,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.ouro_path = Path(ouro_path)
        self.ttl_s = ttl_s
        self._clock = clock
        self._valor: str | None = None
        self._lido_em: float | None = None
        self._lock = threading.Lock()

    def _ler(self) -> str | None:
        if not self.ouro_path.is_file():
            return None
        import duckdb

        try:
            con = conectar_ouro(self.ouro_path)
        except duckdb.Error:
            return None
        try:
            catalogo = con.execute("SELECT current_database()").fetchone()[0]
            linha = con.execute(QUERY.format(catalogo=catalogo.replace('"', '""'))).fetchone()
        except duckdb.Error:  # arquivo sem a tabela (ainda não promovido)
            return None
        finally:
            con.close()
        return None if linha is None else str(linha[0])

    def atual(self) -> str | None:
        with self._lock:
            agora = self._clock()
            if self._lido_em is None or agora - self._lido_em >= self.ttl_s:
                self._valor = self._ler()
                # None (sem ouro ou erro transitório) não fica em cache: o ouro promovido logo
                # depois aparece na próxima resposta, e não 60 s depois.
                self._lido_em = agora if self._valor is not None else None
            return self._valor

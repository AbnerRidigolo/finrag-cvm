"""Conexão com o DuckDB do ouro: somente leitura e isolada (CTX-04, DAT-08).

Todo acesso ao ouro dentro da API passa por aqui. O DuckDB recusa duas conexões ao mesmo
arquivo, no mesmo processo, com configurações diferentes; com um ponto único, o leitor de
`data_version` e o text-to-SQL convivem.

A configuração é a segunda barreira do text-to-SQL, depois da validação da AST: mesmo que um
SQL malicioso passe, ele não lê arquivo, não acessa a rede, não carrega extensão, não escreve
e não consegue reverter essas opções.
"""

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import duckdb

CONFIGURACAO = {
    "enable_external_access": "false",
    "autoload_known_extensions": "false",
    "autoinstall_known_extensions": "false",
    "memory_limit": "512MB",
    "threads": "2",
    "lock_configuration": "true",
}


def conectar_ouro(path: str | Path) -> "duckdb.DuckDBPyConnection":
    """Abre o ouro. Levanta `duckdb.Error` se o arquivo não existe; quem chama fecha."""
    import duckdb

    return duckdb.connect(str(path), read_only=True, config=dict(CONFIGURACAO))

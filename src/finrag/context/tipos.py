"""Tipos comuns às fontes de contexto (CTX-05, CTX-06).

Cada fonte (documentos, grafo, SQL, cliente) devolve `Fragmento`s. O agente junta todos numa
lista única e numera na ordem de `ROTAS`, seja qual for a fonte que terminou primeiro.
"""

from dataclasses import dataclass
from typing import Literal

from finrag.schemas import Source

Rota = Literal["normas", "fundos", "financeiro", "macro", "cliente"]
ROTAS: tuple[Rota, ...] = ("normas", "fundos", "financeiro", "macro", "cliente")

Colecao = Literal["normas", "companhias", "fundos_docs"]
Dominio = Literal["companhias", "fundos", "macro"]


@dataclass(frozen=True)
class Fragmento:
    """Um trecho de contexto citável: `texto` vai ao LLM depois de `[n] `."""

    rota: Rota
    texto: str
    fonte: Source

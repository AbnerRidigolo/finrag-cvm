"""Relatório de uma execução de ingestão: vai para o XCom e para o log da DAG."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date


@dataclass
class IngestReport:
    fonte: str
    data_ref: date
    arquivos: int = 0
    bronze_novos: int = 0
    linhas: dict[str, int] = field(default_factory=dict)
    quarentena: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["data_ref"] = self.data_ref.isoformat()
        return d

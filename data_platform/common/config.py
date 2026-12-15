"""Recorte da ingestão: `universo.yaml` e `sgs_series.yaml` (DAT-01, DAT-02).

Mudar esses arquivos muda o recorte sem mudar código.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
UNIVERSO_PATH = CONFIG_DIR / "universo.yaml"
SGS_SERIES_PATH = CONFIG_DIR / "sgs_series.yaml"


@dataclass(frozen=True)
class Companhia:
    cnpj: str
    cd_cvm: int
    nome: str
    tickers: tuple[str, ...]
    peso: float


@dataclass(frozen=True)
class IpeConfig:
    categorias: tuple[str, ...]
    tipos_dados_economicos: tuple[str, ...]
    desde: date


@dataclass(frozen=True)
class Universo:
    data_referencia: date
    desde: date
    inf_diario_meses: int
    ipe: IpeConfig
    companhias: tuple[Companhia, ...]

    @property
    def cnpjs(self) -> frozenset[str]:
        return frozenset(c.cnpj for c in self.companhias)


@dataclass(frozen=True)
class Serie:
    codigo: int
    nome: str
    unidade: str
    periodicidade: Literal["diaria", "mensal"]


def _data(v: object) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def load_universo(path: Path = UNIVERSO_PATH) -> Universo:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    ipe = raw["ipe"]
    return Universo(
        data_referencia=_data(raw["data_referencia"]),
        desde=_data(raw["desde"]),
        inf_diario_meses=int(raw["inf_diario_meses"]),
        ipe=IpeConfig(
            categorias=tuple(ipe["categorias"]),
            tipos_dados_economicos=tuple(ipe["tipos_dados_economicos"]),
            desde=_data(ipe["desde"]),
        ),
        companhias=tuple(
            Companhia(
                cnpj=str(c["cnpj"]),
                cd_cvm=int(c["cd_cvm"]),
                nome=str(c["nome"]),
                tickers=tuple(c["tickers"]),
                peso=float(c["peso"]),
            )
            for c in raw["companhias"]
        ),
    )


def load_sgs_series(path: Path = SGS_SERIES_PATH) -> list[Serie]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return [
        Serie(
            codigo=int(s["codigo"]),
            nome=str(s["nome"]),
            unidade=str(s["unidade"]),
            periodicidade=s["periodicidade"],
        )
        for s in raw["series"]
    ]

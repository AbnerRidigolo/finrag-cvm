"""Leitura do `registro_fundo_classe` da CVM para o grafo (DAT-11).

Com a Resolução CVM 175, o fundo passou a ter classes (e as classes, subclasses). O arquivo
`registro_fundo_classe.zip` traz `registro_fundo.csv`, `registro_classe.csv` e
`registro_subclasse.csv`, em latin-1 com `;`. Aqui a classe é ligada ao fundo pelo
`ID_Registro_Fundo`, e o fundo traz o administrador e o gestor.

Regras:
- dados pessoais (NFR-08): o nome do diretor não é lido, e o gestor só entra quando é pessoa
  jurídica. A mesma regra vale na prata (`data_platform/contracts/cvm_fundos.yaml`);
- cogestão: na fonte, um fundo com dois gestores aparece em duas linhas do `registro_fundo`
  com o mesmo `ID_Registro_Fundo`. Aqui sai um registro por classe e gestor, e o grafo liga o
  fundo aos dois.
"""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from finrag.graph.cadastro import only_digits, parse_float

ATIVA = "EM FUNCIONAMENTO NORMAL"

COLUNAS_FUNDO = {
    "ID_Registro_Fundo",
    "CNPJ_Fundo",
    "Denominacao_Social",
    "Patrimonio_Liquido",
    "CNPJ_Administrador",
    "Administrador",
    "Tipo_Pessoa_Gestor",
    "CPF_CNPJ_Gestor",
    "Gestor",
}
COLUNAS_CLASSE = {
    "ID_Registro_Fundo",
    "CNPJ_Classe",
    "Denominacao_Social",
    "Tipo_Classe",
    "Situacao",
    "Classificacao_Anbima",
    "Publico_Alvo",
    "Patrimonio_Liquido",
}


@dataclass(frozen=True)
class ClasseRecord:
    cnpj_classe: str
    cnpj_fundo: str
    denominacao: str
    tipo_classe: str
    situacao: str
    classificacao_anbima: str
    publico_alvo: str
    patrimonio_liquido: float | None
    cnpj_administrador: str
    administrador: str
    cnpj_gestor: str | None
    gestor: str | None
    denominacao_fundo: str = ""
    patrimonio_fundo: float | None = None


def _ler(data: bytes, nome: str, colunas: set[str]) -> Iterator[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(data.decode("latin-1"), newline=""), delimiter=";")
    faltam = colunas - set(reader.fieldnames or [])
    if faltam:
        raise ValueError(
            f"Colunas ausentes em {nome}: {sorted(faltam)}. "
            f"Colunas disponíveis: {reader.fieldnames}"
        )
    yield from reader


def _arquivos(path_or_zip: Path) -> dict[str, bytes]:
    nomes = ("registro_fundo.csv", "registro_classe.csv")
    path = Path(path_or_zip)
    if path.is_dir():
        return {n: (path / n).read_bytes() for n in nomes}
    with zipfile.ZipFile(path) as zf:
        return {n: zf.read(n) for n in nomes}


def _gestor(r: dict[str, str]) -> tuple[str | None, str | None]:
    if r["Tipo_Pessoa_Gestor"].strip().upper() != "PJ":
        return None, None
    documento = only_digits(r["CPF_CNPJ_Gestor"])
    if not documento or len(documento) > 14:
        # Sem documento, zfill daria 00000000000000: um gestor fantasma ligado a esses fundos.
        return None, None
    return documento.zfill(14), r["Gestor"].strip()


def read_registro(path_or_zip: str | Path, only_active: bool = True) -> list[ClasseRecord]:
    """Classes do registro (zip baixado da CVM ou diretório com os CSVs), já ligadas ao fundo."""
    arquivos = _arquivos(Path(path_or_zip))

    fundos: dict[str, dict[str, str]] = {}
    gestores: dict[str, list[tuple[str | None, str | None]]] = {}
    for r in _ler(arquivos["registro_fundo.csv"], "registro_fundo.csv", COLUNAS_FUNDO):
        fid = r["ID_Registro_Fundo"].strip()
        fundos.setdefault(fid, r)
        g = _gestor(r)
        lista = gestores.setdefault(fid, [])
        if g not in lista:
            lista.append(g)

    records = []
    for c in _ler(arquivos["registro_classe.csv"], "registro_classe.csv", COLUNAS_CLASSE):
        if only_active and c["Situacao"].strip().upper() != ATIVA:
            continue
        fid = c["ID_Registro_Fundo"].strip()
        fundo = fundos.get(fid)
        cnpj_classe = only_digits(c["CNPJ_Classe"])
        if fundo is None or not cnpj_classe or not only_digits(fundo["CNPJ_Fundo"]):
            continue
        # Um gestor PJ ao lado de um PF: fica só o PJ, sem um registro vazio a mais.
        lista = [g for g in gestores[fid] if g != (None, None)] or [(None, None)]
        for cnpj_gestor, gestor in lista:
            records.append(
                ClasseRecord(
                    cnpj_classe=cnpj_classe.zfill(14),
                    cnpj_fundo=only_digits(fundo["CNPJ_Fundo"]).zfill(14),
                    denominacao=c["Denominacao_Social"].strip(),
                    tipo_classe=c["Tipo_Classe"].strip(),
                    situacao=c["Situacao"].strip(),
                    classificacao_anbima=c["Classificacao_Anbima"].strip(),
                    publico_alvo=c["Publico_Alvo"].strip(),
                    patrimonio_liquido=parse_float(c["Patrimonio_Liquido"]),
                    cnpj_administrador=only_digits(fundo["CNPJ_Administrador"]),
                    administrador=fundo["Administrador"].strip(),
                    cnpj_gestor=cnpj_gestor,
                    gestor=gestor,
                    denominacao_fundo=fundo["Denominacao_Social"].strip(),
                    patrimonio_fundo=parse_float(fundo["Patrimonio_Liquido"]),
                )
            )
    return records

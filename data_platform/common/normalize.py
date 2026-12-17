"""Normalização dos campos das fontes (ver as regras em data_platform/contracts/README.md)."""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

_NAO_DIGITO = re.compile(r"\D")


def digitos14(s: str | None) -> str | None:
    """CNPJ só com os 14 dígitos, com zeros à esquerda. Vazio vira None."""
    if s is None:
        return None
    d = _NAO_DIGITO.sub("", s)
    if not d:
        return None
    if len(d) > 14:
        raise ValueError(f"CNPJ com mais de 14 dígitos: {s!r}")
    return d.zfill(14)


def cnpj_valido(cnpj: str) -> bool:
    """Confere os dígitos verificadores de um CNPJ de 14 dígitos."""
    if len(cnpj) != 14 or not cnpj.isdigit() or len(set(cnpj)) == 1:
        return False

    def dv(base: str) -> str:
        pesos = list(range(len(base) - 7, 1, -1)) + list(range(9, 1, -1))
        soma = sum(int(n) * p for n, p in zip(base, pesos, strict=True))
        r = soma % 11
        return "0" if r < 2 else str(11 - r)

    d1 = dv(cnpj[:12])
    return cnpj[12:] == d1 + dv(cnpj[:12] + d1)


def texto(s: str | None) -> str | None:
    """Tira os espaços das pontas; string vazia vira None."""
    if s is None:
        return None
    s = s.strip()
    return s or None


def parse_date(s: str | None, fmt: str = "%Y-%m-%d") -> date | None:
    s = texto(s)
    return None if s is None else datetime.strptime(s, fmt).date()


def parse_decimal(s: str | None) -> Decimal | None:
    s = texto(s)
    if s is None:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError(f"número inválido: {s!r}") from None


def parse_int(s: str | None) -> int | None:
    s = texto(s)
    return None if s is None else int(s)


def sim_nao(s: str | None) -> bool | None:
    s = texto(s)
    if s is None:
        return None
    if s.upper() in {"S", "SIM"}:
        return True
    if s.upper() in {"N", "NAO", "NÃO"}:
        return False
    raise ValueError(f"valor S/N inválido: {s!r}")


def _read_csv(data: bytes, encoding: str) -> list[dict[str, str]]:
    texto_csv = data.decode(encoding)
    if texto_csv.startswith("﻿"):
        texto_csv = texto_csv[1:]
    return list(csv.DictReader(io.StringIO(texto_csv, newline=""), delimiter=";"))


def read_csv_latin1(data: bytes) -> list[dict[str, str]]:
    """CSV da CVM em latin-1 (DFP, ITR, IPE, registro_*, cad_cia_aberta, cad_fi), separador `;`."""
    return _read_csv(data, "latin-1")


def read_csv_utf8(data: bytes) -> list[dict[str, str]]:
    """CSV da CVM em UTF-8 (informe diário), separador `;`."""
    return _read_csv(data, "utf-8")

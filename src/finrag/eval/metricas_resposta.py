"""Métricas determinísticas da resposta, sem LLM (EVL-06).

- `numeros_ptbr` lê números no formato brasileiro: ponto de milhar, vírgula decimal e escala
  por extenso (`R$ 3,5 bilhões` = 3.500.000.000). `1.234` é mil duzentos e trinta e quatro,
  nunca 1,234. `%` e `p.p.` mantêm o valor percentual (`1,2%` = 1,2).
- `precisao_numerica`: fração dos números do gabarito que aparecem na resposta, com tolerância
  relativa. Pega o erro que o juiz deixa passar: o número quase igual.
- `citacoes_validas`: todo marcador `[n]` aponta para uma fonte devolvida, e quanto das fontes
  esperadas o agente trouxe.
- `abstencao_correta`: no conjunto difícil, abster-se é o certo só em `sem_resposta`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath

from finrag.eval.datasets import EvalCase
from finrag.schemas import Answer

CITACAO_RE = re.compile(r"\[(\d+)\]")

ESCALAS = {
    "mil": Decimal(10) ** 3,
    "milhão": Decimal(10) ** 6,
    "milhao": Decimal(10) ** 6,
    "milhões": Decimal(10) ** 6,
    "milhoes": Decimal(10) ** 6,
    "mi": Decimal(10) ** 6,
    "bilhão": Decimal(10) ** 9,
    "bilhao": Decimal(10) ** 9,
    "bilhões": Decimal(10) ** 9,
    "bilhoes": Decimal(10) ** 9,
    "bi": Decimal(10) ** 9,
    "trilhão": Decimal(10) ** 12,
    "trilhao": Decimal(10) ** 12,
    "trilhões": Decimal(10) ** 12,
    "trilhoes": Decimal(10) ** 12,
    "tri": Decimal(10) ** 12,
}
_ESCALAS_RE = "|".join(sorted(ESCALAS, key=len, reverse=True))

# Sinal só quando o "-" não vem colado a uma palavra ou número ("2019-2020" são dois anos).
NUMERO_RE = re.compile(
    r"(?P<sinal>(?<![\w.,])[-−])?"
    r"(?<![\w.,])(?P<num>\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)(?![\d])"
    rf"(?:\s*(?P<escala>{_ESCALAS_RE})\b)?",
    re.IGNORECASE,
)


def numeros_ptbr(texto: str) -> list[Decimal]:
    """Números do texto em formato brasileiro, na ordem em que aparecem. Ignora `[n]`."""
    texto = CITACAO_RE.sub(" ", texto)
    numeros = []
    for m in NUMERO_RE.finditer(texto):
        bruto = m.group("num").replace(".", "").replace(",", ".")
        try:
            valor = Decimal(bruto)
        except InvalidOperation:  # pragma: no cover - o regex só deixa passar dígitos
            continue
        if m.group("escala"):
            valor *= ESCALAS[m.group("escala").lower()]
        if m.group("sinal"):
            valor = -valor
        numeros.append(valor)
    return numeros


def _perto(valor: Decimal, alvo: Decimal, tol_rel: Decimal) -> bool:
    if alvo == 0:
        return valor == 0
    return abs(valor - alvo) <= tol_rel * abs(alvo)


def precisao_numerica(
    resposta: str, esperados: Sequence[Decimal | float], tol_rel: float = 0.005
) -> float | None:
    """Fração dos números esperados presentes na resposta (tolerância relativa). None sem
    números esperados, para o caso não entrar na média."""
    if not esperados:
        return None
    achados = numeros_ptbr(resposta)
    tol = Decimal(str(tol_rel))
    alvos = [Decimal(str(e)) for e in esperados]
    acertos = sum(any(_perto(v, alvo, tol) for v in achados) for alvo in alvos)
    return acertos / len(alvos)


def _casa_fonte(fonte: str, esperada: str) -> bool:
    if fonte == esperada or fonte.startswith(esperada.rstrip("/") + "/"):
        return True
    if esperada.startswith("ipe/"):
        return fonte.startswith(esperada)
    return PurePosixPath(fonte.replace("\\", "/")).name == PurePosixPath(esperada).name


def citacoes_validas(answer: Answer, fontes_esperadas: Sequence[str]) -> dict:
    """`marcadores_validos`: todo `[n]` da resposta aponta para uma das fontes devolvidas
    (verdadeiro quando não há marcador). `cobertura_fontes`: fração das fontes esperadas entre
    as devolvidas, casando pelo nome do arquivo ou pelo prefixo `ipe/...`; None sem esperadas."""
    marcadores = [int(n) for n in CITACAO_RE.findall(answer.answer)]
    validos = all(1 <= n <= len(answer.sources) for n in marcadores)
    fontes = [s.source for s in answer.sources]
    cobertura = (
        sum(any(_casa_fonte(f, e) for f in fontes) for e in fontes_esperadas)
        / len(fontes_esperadas)
        if fontes_esperadas
        else None
    )
    return {
        "marcadores_validos": validos,
        "n_marcadores": len(marcadores),
        "cobertura_fontes": cobertura,
    }


def abstencao_correta(case: EvalCase, answer: Answer) -> bool | None:
    """No conjunto difícil: abster-se em `sem_resposta`, responder nos demais. Fora dele, None."""
    if case.dataset != "hard":
        return None
    if case.category == "sem_resposta" or case.expected.get("abster") is True:
        return answer.abstained
    return not answer.abstained

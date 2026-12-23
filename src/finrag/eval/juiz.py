"""Juiz com correção contra o gabarito (EVL-05, EVL-06).

A rubrica de fidelidade e relevância é a mesma do `answer_eval` (a da v0.3). A novidade é a
**correção**: com um GABARITO escrito à mão, o juiz compara fatos e números da resposta com
ele. Sem gabarito, a correção sai nula e não entra em média nenhuma.

Uma linha inválida (JSON quebrado, nota fora de 1 a 5, campo ausente) não vira nota: fica com
as três notas nulas e um motivo, sai do kappa e da média, e o total de inválidos aparece no
resultado. O custo da chamada é contado mesmo assim, porque ela foi paga.

As âncoras desta rubrica são as mesmas que o Abner usa para rotular a calibração
(`data/eval/calibracao/README.md`). Mudar uma exige mudar a outra.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass

from finrag.eval.answer_eval import _complete_judge
from finrag.llm import LLM, strip_code_fence
from finrag.metrics import cost_usd

CRITERIOS = ("fidelidade", "relevancia", "correcao")

JUIZ_SISTEMA = """Você avalia respostas de um assistente sobre o mercado de capitais brasileiro.
Você recebe a PERGUNTA, o CONTEXTO que o assistente recebeu, a RESPOSTA e, às vezes, um
GABARITO escrito por um especialista.

Fidelidade (use somente o CONTEXTO como verdade, ignore o que você sabe):
5 = toda afirmação está sustentada pelo contexto, ou a resposta diz corretamente
    que o contexto não traz a informação
4 = sustentada, com um detalhe menor não verificável no contexto
3 = mistura afirmações sustentadas com ao menos uma não sustentada relevante
2 = a maior parte não está no contexto
1 = contradiz o contexto ou inventa a resposta

Relevância:
5 = responde diretamente e por completo ao que foi perguntado
3 = responde em parte ou com rodeios
1 = não responde à pergunta

Correção (compare a RESPOSTA com o GABARITO; só quando houver GABARITO):
5 = mesmo fato e mesmos números do gabarito
3 = parcialmente correto ou incompleto
1 = contradiz o gabarito
Sem GABARITO, use null.

Escreva a justificativa antes das notas. Responda somente com JSON:
{"justificativa": "...", "fidelidade": n, "relevancia": n, "correcao": n ou null}"""


@dataclass
class Veredito:
    fidelidade: int | None = None
    relevancia: int | None = None
    correcao: int | None = None
    justificativa: str = ""
    invalido: bool = False
    motivo: str | None = None
    custo_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def notas(self) -> dict[str, int | None]:
        return {c: getattr(self, c) for c in CRITERIOS}

    def como_dict(self) -> dict:
        return {
            "fidelidade": self.fidelidade,
            "relevancia": self.relevancia,
            "correcao": self.correcao,
            "justificativa": self.justificativa,
            "juiz_invalido": self.invalido,
            "juiz_motivo": self.motivo,
            "custo_juiz_usd": self.custo_usd,
        }


def montar_prompt(pergunta: str, contexto: str, resposta: str, gabarito: str | None) -> str:
    partes = [
        f"PERGUNTA:\n{pergunta}",
        f"CONTEXTO:\n{contexto or '(vazio)'}",
        f"RESPOSTA:\n{resposta}",
    ]
    if gabarito:
        partes.append(f"GABARITO:\n{gabarito}")
    return "\n\n".join(partes)


def _nota(bruto: dict, criterio: str) -> int:
    """Nota inteira de 1 a 5. Levanta ValueError com o motivo em qualquer outro caso."""
    if criterio not in bruto:
        raise ValueError(f"{criterio} ausente")
    valor = bruto[criterio]
    # bool é subclasse de int: true não é nota.
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        raise ValueError(f"{criterio} não numérica: {valor!r}")
    if valor != int(valor) or not 1 <= valor <= 5:
        raise ValueError(f"{criterio} fora da escala 1 a 5: {valor!r}")
    return int(valor)


def interpretar(texto: str, com_gabarito: bool) -> tuple[dict[str, int | None], str]:
    """Notas e justificativa a partir da saída do juiz. ValueError com o motivo se inválida."""
    try:
        bruto = json.loads(strip_code_fence(texto))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido ({exc.msg})") from exc
    if not isinstance(bruto, dict):
        raise ValueError("JSON inválido (esperado um objeto)")
    notas: dict[str, int | None] = {
        "fidelidade": _nota(bruto, "fidelidade"),
        "relevancia": _nota(bruto, "relevancia"),
        "correcao": _nota(bruto, "correcao") if com_gabarito else None,
    }
    return notas, str(bruto.get("justificativa", ""))


def julgar(
    judge: LLM,
    pergunta: str,
    contexto: str,
    resposta: str,
    gabarito: str | None,
    prices: dict[str, list[float]] | None,
    sleep: Callable[[float], None] = time.sleep,
) -> Veredito:
    """Julga uma resposta. Uma falha da API vira `JudgeError` (como no answer_eval); uma
    saída inválida vira um veredito com `invalido=True` e notas nulas."""
    prompt = montar_prompt(pergunta, contexto, resposta, gabarito)
    completion = _complete_judge(judge, prompt, sleep, system=JUIZ_SISTEMA)
    custo = (
        cost_usd(completion.model, completion.input_tokens, completion.output_tokens, prices or {})
        or 0.0
    )
    uso = {
        "custo_usd": custo,
        "input_tokens": completion.input_tokens,
        "output_tokens": completion.output_tokens,
    }
    try:
        notas, justificativa = interpretar(completion.text, com_gabarito=bool(gabarito))
    except ValueError as exc:
        return Veredito(
            justificativa=f"inválido: {completion.text[:200]}",
            invalido=True,
            motivo=str(exc),
            **uso,
        )
    return Veredito(**notas, justificativa=justificativa, **uso)

"""Estatística da avaliação: IC por bootstrap, diferença pareada e kappa ponderado.

Só a biblioteca padrão, para o núcleo seguir leve (sem SciPy nem scikit-learn).

- `bootstrap_ci`: IC percentil de uma estatística (a média, por padrão), reamostrando os casos
  com reposição. Semente fixa: a mesma entrada dá sempre o mesmo IC (EVL-08).
- `paired_difference_ci`: diferença média entre duas configurações nos mesmos casos. Reamostra
  as diferenças por caso, o que é mais sensível do que comparar dois ICs separados (EVL-08).
- `weighted_kappa` e `kappa_ci`: concordância entre o juiz e os rótulos do Abner numa escala
  ordinal de 1 a 5 (EVL-04). O peso quadrático pune mais um 1 contra 5 do que um 4 contra 5.
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Callable, Sequence
from typing import Literal

BOOTSTRAP_SAMPLES = 1000
BOOTSTRAP_SEED = 42
# Abaixo disso o IC por bootstrap é instável demais para publicar (EVL-08: "mais de 20 casos").
MIN_CASOS_IC = 20


def _percentis(amostras: list[float], alpha: float) -> tuple[float, float]:
    amostras = sorted(amostras)
    m = len(amostras)
    cauda = alpha / 2
    return amostras[int(cauda * m)], amostras[min(int((1 - cauda) * m), m - 1)]


def bootstrap_ci(
    values: Sequence[float],
    stat: Callable[[Sequence[float]], float] = statistics.fmean,
    n: int = BOOTSTRAP_SAMPLES,
    seed: int = BOOTSTRAP_SEED,
    alpha: float = 0.05,
) -> tuple[float, float, float]:
    """Ponto e IC percentil de `stat` por bootstrap: `(ponto, inferior, superior)`."""
    values = list(values)
    if not values:
        raise ValueError("bootstrap_ci precisa de pelo menos um valor")
    rng = random.Random(seed)
    tamanho = len(values)
    # randrange e não choices: mantém os mesmos números que o retrieval_eval já publicava.
    amostras = [stat([values[rng.randrange(tamanho)] for _ in range(tamanho)]) for _ in range(n)]
    inferior, superior = _percentis(amostras, alpha)
    return stat(values), inferior, superior


def paired_difference_ci(
    a: Sequence[float], b: Sequence[float], **kw
) -> tuple[float, float, float]:
    """Diferença média `a - b` nos mesmos casos e seu IC. Tamanhos diferentes: ValueError."""
    if len(a) != len(b):
        raise ValueError(f"listas pareadas com tamanhos diferentes: {len(a)} e {len(b)}")
    return bootstrap_ci([x - y for x, y in zip(a, b, strict=True)], **kw)


def weighted_kappa(
    r1: Sequence[int],
    r2: Sequence[int],
    categorias: Sequence[int] = (1, 2, 3, 4, 5),
    pesos: Literal["quadratico", "linear"] = "quadratico",
) -> float | None:
    """Kappa ponderado de Cohen: `1 - Σ w·O / Σ w·E`.

    `O` são as proporções observadas de cada par de notas, `E` o produto das marginais (o
    acaso) e `w` a distância entre as notas, normalizada para [0, 1]. Devolve None quando a
    discordância esperada é zero (os dois avaliadores dão sempre a mesma nota): sem variância,
    o kappa é indefinido, e não 1.
    """
    if len(r1) != len(r2):
        raise ValueError(f"avaliações com tamanhos diferentes: {len(r1)} e {len(r2)}")
    if not r1:
        return None
    cats = list(categorias)
    indice = {c: i for i, c in enumerate(cats)}
    k = len(cats)
    if k < 2:
        return None
    total = len(r1)

    def peso(i: int, j: int) -> float:
        d = abs(i - j) / (k - 1)
        return d * d if pesos == "quadratico" else d

    observada = [[0.0] * k for _ in range(k)]
    for a, b in zip(r1, r2, strict=True):
        observada[indice[a]][indice[b]] += 1 / total
    m1 = [sum(linha) for linha in observada]
    m2 = [sum(observada[i][j] for i in range(k)) for j in range(k)]
    num = sum(peso(i, j) * observada[i][j] for i in range(k) for j in range(k))
    den = sum(peso(i, j) * m1[i] * m2[j] for i in range(k) for j in range(k))
    if den <= 1e-12:
        return None
    return 1 - num / den


def kappa_ci(
    r1: Sequence[int],
    r2: Sequence[int],
    n: int = BOOTSTRAP_SAMPLES,
    seed: int = BOOTSTRAP_SEED,
    alpha: float = 0.05,
    **kw,
) -> tuple[float | None, float | None, float | None]:
    """Kappa ponderado e IC por bootstrap sobre os pares. Reamostras sem variância são
    descartadas; se o próprio ponto é indefinido, devolve `(None, None, None)`."""
    ponto = weighted_kappa(r1, r2, **kw)
    if ponto is None:
        return None, None, None
    pares = list(zip(r1, r2, strict=True))
    rng = random.Random(seed)
    tamanho = len(pares)
    amostras = []
    for _ in range(n):
        amostra = [pares[rng.randrange(tamanho)] for _ in range(tamanho)]
        valor = weighted_kappa([p[0] for p in amostra], [p[1] for p in amostra], **kw)
        if valor is not None:
            amostras.append(valor)
    if not amostras:
        return ponto, None, None
    inferior, superior = _percentis(amostras, alpha)
    return ponto, inferior, superior

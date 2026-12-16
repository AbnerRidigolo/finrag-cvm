"""Estatística da avaliação: bootstrap, diferença pareada e kappa ponderado (EVL-04, EVL-08)."""

import pytest

from finrag.eval.stats import (
    MIN_CASOS_IC,
    bootstrap_ci,
    kappa_ci,
    paired_difference_ci,
    weighted_kappa,
)


def test_bootstrap_reprodutivel_com_seed():
    valores = [0.0, 1.0, 1.0, 0.5, 0.0, 1.0, 0.25, 0.75] * 4
    assert bootstrap_ci(valores) == bootstrap_ci(valores)
    assert bootstrap_ci(valores, seed=7) != bootstrap_ci(valores, seed=42)


def test_ic_contem_o_ponto():
    valores = [float(i % 3 == 0) for i in range(40)]
    ponto, inferior, superior = bootstrap_ci(valores)
    assert ponto == pytest.approx(sum(valores) / len(valores))
    assert inferior <= ponto <= superior
    assert inferior < superior


def test_bootstrap_vazio_levanta():
    with pytest.raises(ValueError):
        bootstrap_ci([])


def test_diferenca_pareada_zero_para_listas_iguais():
    a = [0.0, 1.0, 0.5, 1.0, 0.0] * 5
    assert paired_difference_ci(a, a) == (0.0, 0.0, 0.0)


def test_diferenca_pareada_tamanhos_diferentes():
    with pytest.raises(ValueError):
        paired_difference_ci([1.0, 0.0], [1.0])


def test_kappa_perfeito_e_1():
    r = [1, 2, 3, 4, 5, 3, 2]
    assert weighted_kappa(r, r) == pytest.approx(1.0)
    assert weighted_kappa(r, r, pesos="linear") == pytest.approx(1.0)


def test_kappa_quadratico_exemplo_conhecido():
    r1 = [1, 2, 3, 4, 5, 1, 2, 3, 4, 5]
    r2 = [1, 2, 3, 4, 5, 2, 3, 4, 5, 4]
    cats = [1, 2, 3, 4, 5]
    n = len(r1)
    # Cálculo à mão: 1 - Σ w·O / Σ w·E, com w = (i - j)² / (k - 1)².
    obs = {(i, j): 0.0 for i in cats for j in cats}
    for a, b in zip(r1, r2, strict=True):
        obs[(a, b)] += 1 / n
    m1 = {c: r1.count(c) / n for c in cats}
    m2 = {c: r2.count(c) / n for c in cats}
    w = {(i, j): (i - j) ** 2 / 16 for i in cats for j in cats}
    num = sum(w[k] * obs[k] for k in obs)
    den = sum(w[(i, j)] * m1[i] * m2[j] for i in cats for j in cats)
    esperado = 1 - num / den
    assert weighted_kappa(r1, r2) == pytest.approx(esperado)
    assert 0 < esperado < 1


def test_kappa_sem_variancia_e_none():
    assert weighted_kappa([3, 3, 3, 3], [3, 3, 3, 3]) is None
    assert kappa_ci([3] * 30, [3] * 30) == (None, None, None)


def test_kappa_discordancia_maxima_negativo():
    assert weighted_kappa([1, 5, 1, 5], [5, 1, 5, 1]) < 0


def test_kappa_tamanhos_diferentes():
    with pytest.raises(ValueError):
        weighted_kappa([1, 2], [1])


def test_kappa_ci_contem_o_ponto():
    r1 = [1, 2, 3, 4, 5] * 6
    r2 = [1, 2, 3, 5, 4] * 6
    ponto, inferior, superior = kappa_ci(r1, r2)
    assert ponto == pytest.approx(weighted_kappa(r1, r2))
    assert inferior <= ponto <= superior


def test_min_casos_ic():
    assert MIN_CASOS_IC == 20

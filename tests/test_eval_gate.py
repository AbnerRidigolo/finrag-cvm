"""Gate de regressão offline com métricas determinísticas (EVL-09)."""

import json

from finrag.eval import gate


def _gates(**metricas):
    return {
        nome: {"valor": valor, "direcao": direcao, "tolerancia": tol}
        for nome, (valor, direcao, tol) in metricas.items()
    }


def test_queda_alem_da_tolerancia_falha():
    gates = _gates(hit1=(0.8, "maior_melhor", 0.0))
    msgs = gate.verificar(gates, {"hit1": 0.7})
    assert len(msgs) == 1 and "hit1" in msgs[0]


def test_queda_dentro_da_tolerancia_passa():
    gates = _gates(hit1=(0.8, "maior_melhor", 0.15))
    assert gate.verificar(gates, {"hit1": 0.7}) == []


def test_melhora_passa():
    gates = _gates(hit1=(0.8, "maior_melhor", 0.0), indevidas=(0.25, "menor_melhor", 0.0))
    assert gate.verificar(gates, {"hit1": 0.9, "indevidas": 0.0}) == []


def test_igual_passa_sem_ruido_de_ponto_flutuante():
    gates = _gates(mrr=(0.8833333, "maior_melhor", 0.0))
    assert gate.verificar(gates, {"mrr": 0.88333330000001}) == []
    assert gate.verificar(gates, {"mrr": 0.8833332999}) == []


def test_metrica_ausente_falha():
    gates = _gates(hit1=(0.8, "maior_melhor", 0.0))
    msgs = gate.verificar(gates, {})
    assert len(msgs) == 1 and "ausente" in msgs[0]


def test_menor_melhor_invertido():
    gates = _gates(indevidas=(0.0, "menor_melhor", 0.0))
    assert gate.verificar(gates, {"indevidas": 0.25})
    assert gate.verificar(gates, {"indevidas": 0.0}) == []


def test_coletor_recuperacao_deterministico():
    a = gate.COLETORES["recuperacao_ficticia"]()
    b = gate.COLETORES["recuperacao_ficticia"]()
    assert a == b
    assert {"hibrido.hit1", "hibrido.hit5", "hibrido.mrr5"} <= set(a)
    assert all(0.0 <= v <= 1.0 for v in a.values())


def test_coletor_abstencao():
    r = gate.COLETORES["abstencao_desafio"]()
    assert set(r) == {"corretas", "indevidas", "cobertura"}
    assert r["corretas"] == 1.0 and r["indevidas"] == 0.0


def test_update_preserva_direcao_e_tolerancia_e_check_passa(tmp_path, monkeypatch):
    path = tmp_path / "gates.json"
    path.write_text(
        json.dumps({"x.a": {"valor": 0.1, "direcao": "maior_melhor", "tolerancia": 0.05}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(gate, "COLETORES", {"x": lambda: {"a": 0.5, "indevidas": 0.0}})
    monkeypatch.setattr(gate, "MENOR_MELHOR", {"x.indevidas"})
    assert gate.main(["update", "--gates", str(path)]) == 0
    gravado = json.loads(path.read_text(encoding="utf-8"))
    assert gravado["x.a"] == {"valor": 0.5, "direcao": "maior_melhor", "tolerancia": 0.05}
    assert gravado["x.indevidas"]["direcao"] == "menor_melhor"
    assert gate.main(["check", "--gates", str(path)]) == 0
    monkeypatch.setattr(gate, "COLETORES", {"x": lambda: {"a": 0.3, "indevidas": 0.0}})
    assert gate.main(["check", "--gates", str(path)]) == 1


def test_gates_versionado_passa():
    assert gate.main(["check"]) == 0


def test_coletor_ouro_amostra():
    """O data_version gravado na amostra bate com o conteúdo e as tabelas do ouro estão lá."""
    m = gate.ouro_amostra()
    assert m["em_dia"] == 1.0
    assert m["tabelas"] >= 6

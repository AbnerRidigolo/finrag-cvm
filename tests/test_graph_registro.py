"""Grafo com o `registro_fundo_classe` (DAT-11, NFR-08).

Usa as fixtures fictícias da ingestão (`tests/data_platform/fixtures/cvm_fundos/`). O Neo4j é
testado com um driver falso, que só grava as consultas: nenhum servidor é necessário.
"""

import zipfile
from pathlib import Path

import pytest

from finrag.graph.registro import ClasseRecord, read_registro
from finrag.graph.store import Neo4jGraphStore

FIXTURES = Path(__file__).parent / "data_platform" / "fixtures" / "cvm_fundos"
CSVS = ("registro_fundo.csv", "registro_classe.csv", "registro_subclasse.csv")


@pytest.fixture
def zip_registro(tmp_path) -> Path:
    path = tmp_path / "registro_fundo_classe.zip"
    with zipfile.ZipFile(path, "w") as zf:
        for nome in CSVS:
            zf.writestr(
                zipfile.ZipInfo(nome, (2026, 12, 1, 0, 0, 0)), (FIXTURES / nome).read_bytes()
            )
    return path


def _por_classe(records: list[ClasseRecord]) -> dict[str, list[ClasseRecord]]:
    saida: dict[str, list[ClasseRecord]] = {}
    for r in records:
        saida.setdefault(r.cnpj_classe, []).append(r)
    return saida


def test_read_registro_junta_classe_e_fundo(zip_registro):
    classes = _por_classe(read_registro(zip_registro))
    (alfa,) = classes["11111111000111"]
    assert alfa.cnpj_fundo == "11111111000111"
    assert alfa.denominacao == "FUNDO ALFA AÇÕES FIF - CLASSE ÚNICA"
    assert alfa.denominacao_fundo == "FUNDO ALFA AÇÕES FIF"
    assert alfa.tipo_classe == "Classes de Cotas de Fundos FIF"
    assert alfa.classificacao_anbima == "Ações Livre"
    assert alfa.publico_alvo == "Público Geral"
    assert alfa.patrimonio_liquido == pytest.approx(125000000.50)
    assert alfa.cnpj_administrador == "22222222000122"
    assert alfa.administrador == "ADMINISTRADORA BETA S.A."
    assert (alfa.cnpj_gestor, alfa.gestor) == ("33333333000133", "GESTORA ALFA CAPITAL LTDA")


def test_read_registro_le_diretorio_igual_ao_zip(zip_registro):
    assert read_registro(FIXTURES) == read_registro(zip_registro)


def test_read_registro_so_ativos(zip_registro):
    ativos = _por_classe(read_registro(zip_registro))
    assert "55555555000155" not in ativos
    todos = _por_classe(read_registro(zip_registro, only_active=False))
    assert todos["55555555000155"][0].situacao == "Cancelado"


def test_cogestao_gera_um_registro_por_gestor(zip_registro):
    epsilon = _por_classe(read_registro(zip_registro))["12121212000112"]
    assert {r.cnpj_fundo for r in epsilon} == {"66666666000166"}
    assert sorted(r.cnpj_gestor for r in epsilon) == ["33333333000133", "77777777000177"]


def test_gestor_pf_sem_documento(zip_registro):
    (gama,) = _por_classe(read_registro(zip_registro))["44444444000144"]
    assert gama.cnpj_gestor is None and gama.gestor is None
    texto = repr(read_registro(zip_registro, only_active=False))
    for pessoal in ("12345678909", "PESSOA GESTORA", "DIRETOR"):
        assert pessoal not in texto


def test_coluna_ausente_gera_erro_claro(tmp_path):
    for nome in CSVS:
        (tmp_path / nome).write_bytes((FIXTURES / nome).read_bytes())
    (tmp_path / "registro_classe.csv").write_text("ID_Registro_Classe;X\n1;2\n", encoding="latin-1")
    with pytest.raises(ValueError, match="Colunas ausentes"):
        read_registro(tmp_path)


class FakeSession:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def run(self, query, **params):
        self.log.append((query, params))


class FakeDriver:
    def __init__(self):
        self.log: list[tuple[str, dict]] = []

    def session(self):
        return FakeSession(self.log)


def test_load_registro_gera_cypher_com_merge(zip_registro):
    graph = Neo4jGraphStore.__new__(Neo4jGraphStore)  # sem conectar a um servidor
    graph.driver = FakeDriver()
    records = read_registro(zip_registro)
    assert graph.load_registro(records, batch_size=2) == len(records) == 4

    consultas = [q for q, _ in graph.driver.log]
    assert any("CONSTRAINT classe_cnpj" in q for q in consultas)
    cargas = [(q, p) for q, p in graph.driver.log if "UNWIND" in q]
    assert len(cargas) == 2  # 4 registros em lotes de 2
    query = cargas[0][0]
    assert "MERGE (c:Classe {cnpj: row.cnpj_classe})" in query
    assert "MERGE (f:Fundo {cnpj: row.cnpj_fundo})" in query
    assert "MERGE (c)-[:CLASSE_DE]->(f)" in query
    assert "MERGE (f)-[:GERIDO_POR]->(g)" in query
    assert "MERGE (f)-[:ADMINISTRADO_POR]->(a)" in query
    linhas = [row for _, p in cargas for row in p["rows"]]
    assert {r["cnpj_classe"] for r in linhas} == {
        "11111111000111",
        "44444444000144",
        "12121212000112",
    }
    assert all(isinstance(r["patrimonio_liquido"], float | None) for r in linhas)


def test_cli_graph_load_registro(zip_registro, monkeypatch, capsys):
    import finrag.factory
    from finrag.pipeline import cmd_graph_load_registro

    class Grafo:
        def load_registro(self, records):
            self.records = records
            return len(records)

        def close(self):
            self.fechado = True

    grafo = Grafo()
    monkeypatch.setattr(finrag.factory, "build_graph", lambda s: grafo)
    cmd_graph_load_registro(str(zip_registro))
    assert len(grafo.records) == 4 and grafo.fechado
    assert "4 classes carregadas" in capsys.readouterr().out


def test_gestor_pj_sem_documento_nao_vira_no_fantasma():
    """Sem documento, `zfill` daria 00000000000000 e ligaria esses fundos todos a um gestor só."""
    from finrag.graph.registro import _gestor

    assert _gestor({"Tipo_Pessoa_Gestor": "PJ", "CPF_CNPJ_Gestor": " ", "Gestor": "X"}) == (
        None,
        None,
    )
    assert _gestor(
        {"Tipo_Pessoa_Gestor": "PJ", "CPF_CNPJ_Gestor": "1.234.567/0001-89", "Gestor": " Y "}
    ) == ("01234567000189", "Y")

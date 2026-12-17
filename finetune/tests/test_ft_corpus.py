"""Corpus de treino separado do benchmark (FT-01)."""

import json
import random
from datetime import date
from pathlib import Path

import pytest

from finetune.benchmark import Benchmark, DocBenchmark, carregar_benchmark
from finetune.corpus import (
    FONTES,
    MANIFESTO,
    Documento,
    agrupar,
    carregar_corpus,
    dividir,
    gravar_corpus,
    hash_benchmark,
    ler_ipe,
    ler_pasta,
    limites,
    montar,
)
from finetune.impressao import amostrar_blocos, compactar, sha_texto


def prosa(semente: int, palavras: int = 900) -> str:
    rng = random.Random(semente)
    vocab = [
        "".join(rng.choice("bcdfglmnprstv") + rng.choice("aeiou") for _ in range(rng.randint(2, 4)))
        for _ in range(400)
    ]
    return " ".join(rng.choice(vocab) for _ in range(palavras))


def artigos(semente: int, n: int = 6) -> str:
    return "\n".join(f"Art. {i} {prosa(semente * 100 + i, 120)}." for i in range(1, n + 1))


def doc(arquivo: str, texto: str, **kw) -> Documento:
    base = dict(titulo=arquivo, assunto=arquivo, tipo="norma", grupo=arquivo, sha256=arquivo)
    return Documento(arquivo=arquivo, texto=texto, **{**base, **kw})


TESTE = artigos(1)


@pytest.fixture()
def bench() -> Benchmark:
    blocos = frozenset(amostrar_blocos(TESTE))
    return Benchmark(
        "gpt-6-sol", [DocBenchmark("teste.pdf", [r"\bcroma\b"], "total", "a", "b", blocos)]
    )


def test_documento_do_benchmark_e_recusado_com_o_motivo(bench):
    trechos, m = montar([doc("limpo.pdf", artigos(2)), doc("renomeado.pdf", TESTE)], bench)
    assert {t["source"] for t in trechos} == {"limpo.pdf"}
    assert [r["arquivo"] for r in m["recusados"]] == ["renomeado.pdf"]
    assert m["recusados"][0]["motivos"] == ["quase_copia"]


def test_clausula_copiada_do_benchmark_sai_mas_o_documento_fica(bench):
    clausula = TESTE.split("\n")[2].replace("Art. 3", "Art. 99")
    trechos, m = montar([doc("misto.pdf", artigos(3) + "\n" + clausula)], bench)
    assert "Art.99" not in {t["article"] for t in trechos}
    assert len(trechos) == 6
    assert m["documentos"][0]["descartados"] == {"quase_copia": 1}


def test_documento_repetido_no_corpus_entra_uma_vez(bench):
    trechos, m = montar([doc("a.pdf", artigos(4)), doc("b.pdf", artigos(4).upper())], bench)
    assert {t["source"] for t in trechos} == {"a.pdf"}
    assert m["recusados"][0]["motivos"] == ["duplicado_no_corpus"]


def test_trecho_repetido_entre_documentos_entra_uma_vez(bench):
    comum = "Art. 50 " + prosa(77, 120)
    a, b = artigos(5) + "\n" + comum, artigos(6) + "\n" + comum
    trechos, _ = montar([doc("a.pdf", a), doc("b.pdf", b)], bench)
    compactos = [compactar(t["text"]) for t in trechos]
    assert len(compactos) == len(set(compactos)) == 13


def test_trecho_leva_assunto_tipo_e_texto_indexado(bench):
    trechos, _ = montar([doc("a.pdf", artigos(7), titulo="Norma X", assunto="tema X")], bench)
    assert trechos[0]["search_text"].startswith("Norma X | Art.1\n")
    assert (trechos[0]["assunto"], trechos[0]["tipo"]) == ("tema X", "norma")
    assert trechos[0]["split"] in {"treino", "validacao"}


def test_versoes_do_mesmo_documento_ficam_no_mesmo_grupo():
    a = prosa(8, 900)
    b = " ".join(a.split()[:800]) + " " + prosa(9, 100)
    blocos = {"a": amostrar_blocos(a), "b": amostrar_blocos(b), "c": amostrar_blocos(prosa(10))}
    g = agrupar(blocos, {"a": "ga", "b": "gb", "c": "gc"})
    assert g["a"] == g["b"] != g["c"]


def test_documentos_do_mesmo_grupo_declarado_continuam_juntos():
    blocos = {"a": amostrar_blocos(prosa(1)), "b": amostrar_blocos(prosa(2))}
    g = agrupar(blocos, {"a": "cia", "b": "cia"})
    assert g["a"] == g["b"]


def test_divisao_por_grupo_tem_validacao_em_cada_tipo_e_e_deterministica():
    grupos = {f"n{i}": "norma" for i in range(20)} | {f"r{i}": "regulamento" for i in range(5)}
    d = dividir(grupos)
    assert d == dividir(dict(reversed(grupos.items())))
    assert sum(d[g] == "validacao" for g in d if g.startswith("n")) == 2
    assert sum(d[g] == "validacao" for g in d if g.startswith("r")) == 1


def test_grupo_unico_fica_no_treino():
    assert dividir({"so": "ipe"}) == {"so": "treino"}


def test_grava_e_le_de_volta(tmp_path, bench):
    trechos, _ = montar([doc("a.pdf", artigos(7))], bench)
    gravar_corpus(tmp_path / "c.jsonl", trechos)
    assert carregar_corpus(tmp_path / "c.jsonl") == trechos


def test_pasta_sem_um_arquivo_da_lista_e_erro(tmp_path):
    fonte = {"arquivo": "x.txt", "url": "u", "titulo": "t", "assunto": "a", "tipo": "norma"}
    with pytest.raises(FileNotFoundError, match="x.txt"):
        list(ler_pasta(tmp_path, [fonte]))


def test_arquivo_fora_da_lista_de_fontes_e_erro(tmp_path):
    (tmp_path / "intruso.txt").write_text("oi", encoding="utf-8")
    with pytest.raises(ValueError, match="intruso.txt"):
        list(ler_pasta(tmp_path, []))


def test_le_documentos_do_ipe_da_prata(tmp_path):
    pa = pytest.importorskip("pyarrow")
    from data_platform.common.contracts import load_contract
    from data_platform.common.storage import LocalObjectStore, write_prata

    tabela = load_contract("cvm_companhias").tabela("ipe_texto")

    def linha(seq, status):
        return {
            **dict.fromkeys(tabela.schema.names),
            "num_sequencia": seq,
            "versao": 1,
            "protocolo_entrega": str(seq),
            "cnpj_cia": "00000000000191",
            "nome_cia": "CIA FICTICIA S.A.",
            "categoria": "Fato Relevante",
            "assunto": "Dividendos",
            "data_entrega": date(2026, 1, 2),
            "sha256": f"{seq:064d}" if status == "ok" else None,
            "formato": "pdf",
            "texto": "texto" if status == "ok" else None,
            "status": status,
            "_data_ref": date(2026, 1, 3),
        }

    store = LocalObjectStore(tmp_path)
    linhas = [linha(1, "ok"), linha(2, "sem_texto"), linha(3, "ok"), linha(4, "ok")]
    write_prata(store, tabela, pa.Table.from_pylist(linhas, schema=tabela.schema))

    docs = list(ler_ipe(store, max_docs=2))
    assert len(docs) == 2
    assert all(d.arquivo.startswith("ipe/00000000000191/") for d in docs)
    assert docs[0].grupo == "00000000000191"
    assert docs[0].tipo == "ipe"
    assert "CIA FICTICIA" in docs[0].titulo and "Fato Relevante" in docs[0].assunto
    assert [d.arquivo for d in docs] == [d.arquivo for d in ler_ipe(store, max_docs=2)]


def test_prata_do_ipe_ausente_e_erro(tmp_path):
    pytest.importorskip("pyarrow")
    from data_platform.common.storage import LocalObjectStore

    with pytest.raises(FileNotFoundError, match="ipe_texto"):
        list(ler_ipe(LocalObjectStore(tmp_path), max_docs=2))


# --- interseção vazia sobre o corpus real versionado (FT-01)


@pytest.fixture(scope="module")
def manifesto() -> dict:
    return json.loads(MANIFESTO.read_text(encoding="utf-8"))


def test_intersecao_vazia_por_nome(manifesto):
    nomes = {compactar(Path(d.arquivo).stem) for d in carregar_benchmark().docs}
    treino = {compactar(Path(d["arquivo"]).stem) for d in manifesto["documentos"]}
    assert len(treino) >= 40
    assert not nomes & treino


def test_intersecao_vazia_por_hash_de_conteudo(manifesto):
    b = carregar_benchmark()
    do_teste = {h for d in b.docs for h in (d.sha256, d.sha256_texto) if h}
    assert len(do_teste) == 30  # 15 documentos com texto completo; o Croma é parcial
    do_treino = {h for d in manifesto["documentos"] for h in (d["sha256"], d["sha256_texto"])}
    assert len(do_treino) >= 80
    assert not do_teste & do_treino


def test_nenhum_documento_do_treino_e_quase_copia(manifesto):
    for d in manifesto["documentos"]:
        assert d["contencao"] < 0.5 and d["embutido"] < 0.5, d["arquivo"]


def test_manifesto_esta_em_dia_com_o_benchmark_os_limites_e_as_fontes(manifesto):
    assert manifesto["meta"]["benchmark_sha256"] == hash_benchmark()
    assert manifesto["meta"]["limites"] == limites()
    fontes = {f["arquivo"] for f in json.loads(FONTES.read_text(encoding="utf-8"))}
    processados = manifesto["documentos"] + manifesto["recusados"]
    assert fontes == {d["arquivo"] for d in processados if d["tipo"] != "ipe"}


def test_nenhum_grupo_aparece_no_treino_e_na_validacao(manifesto):
    por_grupo: dict[str, set[str]] = {}
    for d in manifesto["documentos"]:
        por_grupo.setdefault(d["grupo"], set()).add(d["split"])
    assert all(len(s) == 1 for s in por_grupo.values())
    assert {s for v in por_grupo.values() for s in v} == {"treino", "validacao"}


def test_sha_texto_do_manifesto_usa_a_mesma_normalizacao(bench):
    _, m = montar([doc("a.pdf", artigos(7))], bench)
    assert m["documentos"][0]["sha256_texto"] == sha_texto(artigos(7))

"""Mineração de negativos difíceis com BM25 e denso (FT-02)."""

import json

import pytest

from finetune.negativos import (
    EmbedderComPrefixo,
    IndiceDenso,
    criar_embedder,
    minerar,
    minerar_arquivo,
)
from finrag.retrieval.embeddings import HashingEmbedder
from finrag.schemas import Chunk


def trecho(id_, texto, source="a.pdf", article="Art.1", split="treino"):
    c = Chunk(id=id_, text=texto, source=source, article=article, context=source)
    return {
        **c.model_dump(),
        "search_text": c.search_text,
        "split": split,
        "tipo": "norma",
        "assunto": source,
    }


def pergunta(texto, chunk_id, status="ok", split="treino"):
    return {"pergunta": texto, "chunk_id": chunk_id, "status": status, "split": split}


POSITIVO = "A taxa de administração do fundo é de dois por cento ao ano sobre o patrimônio."
CORPUS = [
    trecho("pos", POSITIVO),
    trecho("irmao", "A taxa de administração é paga todo mês ao administrador do fundo."),
    trecho(
        "outro_artigo",
        "A taxa de performance do fundo é cobrada por semestre sobre o ganho.",
        article="Art.2",
    ),
    trecho("copia", POSITIVO.upper(), source="b.pdf"),
    trecho("outro_fundo", "A taxa de administração deste fundo é de um por cento.", source="c.pdf"),
    trecho("longe", "O auditor independente emite relatório de revisão.", source="d.pdf"),
    trecho(
        "validacao",
        "A taxa de administração do fundo de validação é de três por cento.",
        source="v.pdf",
        split="validacao",
    ),
]
P = pergunta("Qual é a taxa de administração do fundo?", "pos")


def ids(linhas):
    return [n["id"] for n in linhas[0]["negativos"]]


def test_negativos_vem_de_outro_artigo_ou_outro_fundo():
    linhas = list(minerar(CORPUS, [P], HashingEmbedder(), por_metodo=2))
    assert linhas[0]["positivo"]["id"] == "pos"
    assert {"outro_artigo", "outro_fundo"} <= set(ids(linhas))


@pytest.mark.parametrize(
    ("proibido", "motivo"),
    [
        ("pos", "é o próprio positivo"),
        ("irmao", "mesmo artigo do mesmo documento pode responder à pergunta"),
        ("copia", "quase cópia do positivo em outro fundo é falso negativo"),
        ("validacao", "a validação não pode vazar para o treino"),
    ],
)
def test_nunca_usa_como_negativo(proibido, motivo):
    linhas = list(minerar(CORPUS, [P], HashingEmbedder(), por_metodo=5))
    assert proibido not in ids(linhas), motivo


def test_cada_negativo_registra_os_metodos_e_as_posicoes():
    linhas = list(minerar(CORPUS, [P], HashingEmbedder(), por_metodo=1))
    for n in linhas[0]["negativos"]:
        assert n["posicoes"] and set(n["posicoes"]) <= {"bm25", "denso"}
        assert all(p >= 1 for p in n["posicoes"].values())
    assert {m for n in linhas[0]["negativos"] for m in n["posicoes"]} == {"bm25", "denso"}


def test_denso_acha_negativo_que_o_bm25_nao_ve():
    class Semantico:
        """Aproxima a pergunta do trecho do auditor, que não divide palavra com ela."""

        def embed(self, textos):
            return [[1.0, 0.0] if "auditor" in t or "Quem" in t else [0.0, 1.0] for t in textos]

    linhas = list(minerar(CORPUS, [pergunta("Quem cobra?", "pos")], Semantico(), por_metodo=1))
    (neg,) = [n for n in linhas[0]["negativos"] if n["id"] == "longe"]
    assert neg["posicoes"] == {"denso": 1}


def test_registra_a_posicao_do_positivo_em_cada_metodo():
    linhas = list(minerar(CORPUS, [P], HashingEmbedder(), por_metodo=1))
    assert set(linhas[0]["posicao_do_positivo"]) == {"bm25", "denso"}


def test_textos_sao_os_indexados_com_cabecalho():
    linhas = list(minerar(CORPUS, [P], HashingEmbedder(), por_metodo=1))
    assert linhas[0]["positivo"]["texto"].startswith("a.pdf | Art.1\n")
    assert all("\n" in n["texto"] for n in linhas[0]["negativos"])


def test_so_perguntas_ok_entram():
    ps = [P, pergunta("x", "pos", "contaminada"), pergunta("y", "pos", "skip")]
    assert len(list(minerar(CORPUS, ps, HashingEmbedder()))) == 1


def test_pergunta_de_trecho_fora_do_corpus_e_erro():
    with pytest.raises(KeyError, match="sumiu"):
        list(minerar(CORPUS, [pergunta("x", "sumiu")], HashingEmbedder()))


def test_indice_denso_ordena_por_cosseno():
    class E:
        def embed(self, textos):
            return [{"a": [10.0, 0.0], "b": [1.0, 1.0], "c": [0.0, 1.0]}[t] for t in textos]

    assert IndiceDenso(["a", "b", "c"], E()).buscar(["a"], 3) == [[0, 1, 2]]


def test_prefixos_do_e5_diferem_entre_pergunta_e_trecho():
    vistos = []

    class Espiao:
        def embed(self, textos):
            vistos.extend(textos)
            return [[1.0]] * len(textos)

    indice = IndiceDenso(["t"], EmbedderComPrefixo(Espiao(), "query: ", "passage: "))
    indice.buscar(["q"], 1)
    assert vistos == ["passage: t", "query: q"]


def test_embedder_pago_e_recusado():
    with pytest.raises(ValueError, match="pago"):
        criar_embedder("text-embedding-3-small")


def test_grava_o_arquivo_de_triplas_com_meta(tmp_path):
    corpus, ps, saida = (tmp_path / n for n in ("c.jsonl", "p.jsonl", "t.jsonl"))
    corpus.write_text("\n".join(json.dumps(t) for t in CORPUS), encoding="utf-8")
    ps.write_text(json.dumps(P), encoding="utf-8")
    resumo = minerar_arquivo(corpus, ps, saida, "hashing", por_metodo=2)
    (linha,) = [json.loads(x) for x in saida.read_text(encoding="utf-8").splitlines()]
    assert linha["split"] == "treino"
    meta = json.loads(saida.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["denso"] == "hashing"
    assert meta["perguntas"] == resumo["perguntas"] == 1

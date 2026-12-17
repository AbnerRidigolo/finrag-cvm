"""Checagem de contaminação entre o corpus de treino e o benchmark (FT-01)."""

import json
import random
from pathlib import Path

import pytest

from finetune.benchmark import (
    Benchmark,
    DocBenchmark,
    carregar_benchmark,
    impressao_parcial,
    trechos_da_baseline,
)
from finetune.contaminacao import (
    checar_documento,
    checar_perguntas,
    checar_trecho,
    conter,
)
from finetune.impressao import amostrar_blocos, compactar, sha_texto

ROOT = Path(__file__).resolve().parents[2]


def prosa(semente: int, palavras: int = 900) -> str:
    rng = random.Random(semente)
    vocab = [
        "".join(rng.choice("bcdfglmnprstv") + rng.choice("aeiou") for _ in range(rng.randint(2, 4)))
        for _ in range(400)
    ]
    return " ".join(rng.choice(vocab) for _ in range(palavras))


DOC_TESTE = prosa(1)


@pytest.fixture()
def bench() -> Benchmark:
    return Benchmark(
        gerador_perguntas="gpt-6-sol",
        docs=[
            DocBenchmark(
                arquivo="regulamento_fidc_croma_2025-09.pdf",
                termos=[r"\bcroma\b"],
                cobertura="total",
                sha256="a" * 64,
                sha256_texto=sha_texto(DOC_TESTE),
                blocos=frozenset(amostrar_blocos(DOC_TESTE)),
            )
        ],
    )


# --- normalização e impressões


def test_hash_do_texto_ignora_espacos_acentos_e_caixa():
    # O pypdf de uma versão extrai "seme stralmente" onde outra extrai "semestralmente".
    assert sha_texto("Divulgação seme stralmente,\nao público") == sha_texto(
        "DIVULGACAO semestralmente ao publico"
    )


def test_hash_do_texto_muda_com_o_conteudo():
    assert sha_texto("taxa de 1%") != sha_texto("taxa de 2%")


def test_amostra_de_blocos_nao_depende_da_posicao():
    meio = prosa(2, 300)
    blocos = amostrar_blocos(meio)
    assert blocos
    assert blocos <= amostrar_blocos(prosa(3, 50) + " " + meio + " " + prosa(4, 70))


def test_amostra_de_blocos_fica_perto_de_um_em_32():
    texto = prosa(5, 6000)
    proporcao = len(amostrar_blocos(texto)) / len(compactar(texto))
    assert 1 / 45 < proporcao < 1 / 22


def test_contencao_de_conjunto_vazio_nao_e_medivel():
    assert conter(frozenset(), frozenset({"x"})) is None


# --- documento


def test_documento_limpo_passa(bench):
    r = checar_documento("resol030consolid.pdf", "Resolução CVM nº 30", "f" * 64, prosa(9), bench)
    assert r.motivos == []
    assert r.contencao == 0.0


def test_recusa_pelo_nome_do_arquivo_mesmo_com_caixa_e_separador_diferentes(bench):
    r = checar_documento("Regulamento-FIDC-Croma-2025-09.PDF", "x", "f" * 64, prosa(9), bench)
    assert "nome_do_arquivo" in r.motivos


def test_recusa_pelo_termo_de_identidade_no_titulo(bench):
    r = checar_documento("doc_123.pdf", "Regulamento do CROMA Fundo", "f" * 64, prosa(9), bench)
    assert r.motivos == ["termo_de_identidade"]


def test_recusa_pelos_bytes(bench):
    r = checar_documento("doc.pdf", "x", "a" * 64, prosa(9), bench)
    assert r.motivos == ["sha256_bytes"]


def test_recusa_arquivo_renomeado_com_outra_extracao(bench):
    texto = DOC_TESTE.replace("a", "a ").upper()
    r = checar_documento("doc.pdf", "x", "f" * 64, texto, bench)
    assert {"sha256_texto", "quase_copia"} <= set(r.motivos)


def test_recusa_outra_versao_do_documento(bench):
    palavras = DOC_TESTE.split()
    nova = " ".join(palavras[:700]) + " " + prosa(11, 200)
    r = checar_documento("doc.pdf", "x", "f" * 64, nova, bench)
    assert r.motivos == ["quase_copia"]


def test_recusa_compilacao_que_embute_o_documento(bench):
    # O documento de teste é uma fração pequena do arquivo: só a direção inversa enxerga.
    compilacao = prosa(12, 5000) + " " + DOC_TESTE
    r = checar_documento("compilacao.pdf", "x", "f" * 64, compilacao, bench)
    assert r.contencao < 0.5
    assert r.motivos == ["embute_documento"]


# --- trecho


def test_trecho_copiado_do_benchmark_e_descartado(bench):
    assert checar_trecho(" ".join(DOC_TESTE.split()[100:300]), bench) == "quase_copia"


def test_trecho_limpo_fica(bench):
    assert checar_trecho(prosa(13, 200), bench) is None


def test_trecho_curto_demais_para_medir_e_descartado(bench):
    assert checar_trecho("Art. 1º Fica revogado.", bench) == "nao_medivel"


# --- perguntas


def test_pergunta_igual_ou_quase_igual_a_do_teste_e_acusada():
    avaliacao = ["No Croma FIDC, quem aprova o aumento da taxa de administração do fundo?"]
    assert checar_perguntas(
        "no croma fidc quem aprova o aumento da taxa de administracao", avaliacao
    )
    assert not checar_perguntas(
        "Qual o prazo para o intermediário atualizar o cadastro?", avaliacao
    )


# --- benchmark versionado


def test_benchmark_versionado_cobre_os_16_documentos():
    titulos = json.loads((ROOT / "data/doc_titles.json").read_text(encoding="utf-8"))
    ficticios = {p.name for p in (ROOT / "data/sample/docs").iterdir()}
    b = carregar_benchmark()
    assert {d.arquivo for d in b.docs} == set(titulos) - ficticios
    assert len(b.docs) == 16
    perguntas = (ROOT / "data/eval/cvm_questions.jsonl").read_text(encoding="utf-8").splitlines()
    fontes = {r["source"] for p in perguntas if p.strip() for r in json.loads(p)["relevant"]}
    assert fontes <= {d.arquivo for d in b.docs}


def test_gerador_das_43_perguntas_vem_do_manifesto_da_baseline():
    manifesto = json.loads(
        (ROOT / "data/eval/baselines/v0.3/manifest.json").read_text(encoding="utf-8")
    )
    # As 43 perguntas foram escritas pelo modelo do juiz (README, "O mesmo modelo gera...").
    assert carregar_benchmark().gerador_perguntas == manifesto["config"]["judge"]


def test_so_documento_parcial_fica_sem_hash_e_todos_tem_blocos():
    for d in carregar_benchmark().docs:
        assert d.blocos, d.arquivo
        assert d.termos, d.arquivo
        assert (d.cobertura == "parcial") == (d.sha256_texto is None), d.arquivo
    parciais = [d.arquivo for d in carregar_benchmark().docs if d.cobertura == "parcial"]
    assert parciais == ["regulamento_fidc_croma_2025-09.pdf"]


def test_impressoes_versionadas_reconhecem_os_trechos_da_baseline():
    """Elo com o benchmark publicado: os trechos gravados na v0.3 têm de ser reconhecidos."""
    b = carregar_benchmark()
    por_doc = trechos_da_baseline()
    assert set(por_doc) <= {d.arquivo for d in b.docs}
    for d in b.docs:
        blocos = impressao_parcial(por_doc.get(d.arquivo, []))
        if blocos:
            assert conter(blocos, d.blocos) >= 0.9, d.arquivo


@pytest.mark.parametrize(
    ("titulo", "recusa"),
    [
        ("Resolução CVM nº 175, de 23 de dezembro de 2022", True),
        ("resol175.pdf", True),
        ("Altera a Resolução CVM n° 175", True),
        ("Resolução CVM 17 - agente fiduciário", False),
        ("Resolução CVM nº 30", False),
        ("VQS FIDC", True),
        ("Fundo de Investimento em Direitos Creditórios Special Situations", True),
        ("Kuará Special Situations Fundo de Investimento em Direitos Creditórios", False),
    ],
)
def test_termos_de_identidade_versionados(titulo, recusa):
    r = checar_documento("doc.pdf", titulo, "f" * 64, prosa(20), carregar_benchmark())
    assert ("termo_de_identidade" in r.motivos) is recusa


# --- timbre: o rodapé da CVM se repete em toda norma e não é conteúdo do benchmark


@pytest.fixture()
def bench_com_timbre() -> tuple[Benchmark, str]:
    timbre = prosa(500, 60)
    docs = []
    for i in range(8):
        blocos = frozenset(amostrar_blocos(f"{prosa(600 + i, 300)} {timbre} {prosa(700 + i, 300)}"))
        docs.append(DocBenchmark(f"norma{i}.pdf", [r"\bxyz\b"], "total", f"{i}", f"t{i}", blocos))
    return Benchmark("gpt-6-sol", docs), timbre


def test_trecho_que_so_tem_o_timbre_em_comum_fica(bench_com_timbre):
    b, timbre = bench_com_timbre
    assert checar_trecho(f"{prosa(800, 40)} {timbre}", b) is None


def test_timbre_nao_esconde_conteudo_copiado(bench_com_timbre):
    b, timbre = bench_com_timbre
    copiado = " ".join(prosa(603, 300).split()[50:200])
    assert checar_trecho(f"{timbre} {copiado}", b) == "quase_copia"


def test_trecho_so_de_timbre_nao_e_medivel(bench_com_timbre):
    b, timbre = bench_com_timbre
    assert checar_trecho(timbre, b) == "nao_medivel"


def test_timbre_do_benchmark_versionado_e_pequeno():
    b = carregar_benchmark()
    assert 0 < len(b.timbre) < 0.01 * len(b.todos_os_blocos)

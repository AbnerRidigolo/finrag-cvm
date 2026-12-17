"""Gerador de perguntas de treino (FT-02, NFR-03). O LLM é sempre falso: nada é pago."""

import json

import pytest

from finetune import perguntas as mod
from finetune.perguntas import (
    FamiliaProibidaError,
    Teto,
    exigir_familia_diferente,
    familia,
    gerar_arquivo,
    perguntas_de_avaliacao,
    sortear,
)
from finrag.llm import Completion

PRECO = [1.0, 5.0]  # US$ por milhão de tokens


class LLMFalso:
    name = "anthropic"
    model = "claude-falso"

    def __init__(self, respostas=None, tokens=(1000, 100)):
        self.respostas = respostas
        self.tokens = tokens
        self.prompts: list[str] = []

    def complete(self, system, prompt):
        self.prompts.append(prompt)
        n = len(self.prompts)
        r = self.respostas[n - 1] if self.respostas else f"Qual a regra número {n * 7919} do tema?"
        if isinstance(r, Exception):
            raise r
        texto = r if r.startswith("{") else json.dumps({"question": r})
        return Completion(texto, self.name, self.model, *self.tokens)


def trecho(i, source="a.pdf", tipo="norma", split="treino", tamanho=300):
    return {
        "id": f"{source}:{i}",
        "text": f"trecho {i} " + "x" * tamanho,
        "source": source,
        "tipo": tipo,
        "split": split,
        "assunto": f"assunto de {source}",
    }


def ler(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


# --- família do modelo


@pytest.mark.parametrize(
    ("modelo", "esperada"),
    [
        ("gpt-6-sol", "openai"),
        ("o3-mini", "openai"),
        ("openai/gpt-4o", "openai"),
        ("claude-haiku-5-5", "anthropic"),
        ("us.anthropic.claude-sonnet-5-5", "anthropic"),
        ("gemini-3-flash", "google"),
    ],
)
def test_familia_pelo_nome_do_modelo(modelo, esperada):
    assert familia(modelo) == esperada


def test_recusa_a_familia_que_gerou_as_43_perguntas():
    with pytest.raises(FamiliaProibidaError, match="gpt-6-sol"):
        exigir_familia_diferente("gpt-6-luna", "gpt-6-sol")


def test_recusa_modelo_de_familia_desconhecida():
    with pytest.raises(FamiliaProibidaError, match="desconhecida"):
        exigir_familia_diferente("modelo-misterioso", "gpt-6-sol")


def test_aceita_outra_familia():
    assert exigir_familia_diferente("claude-haiku-5-5", "gpt-6-sol") == "anthropic"


# --- teto de custo


def test_teto_conta_o_pior_caso_da_proxima_chamada():
    # Um token tem pelo menos um caractere: 2.000 caracteres são no máximo 2.000 tokens.
    pior = (2000 * 1.0 + 1024 * 5.0) / 1e6
    assert Teto(pior, PRECO).cabe("s" * 1000, "p" * 1000)
    assert not Teto(pior * 0.99, PRECO).cabe("s" * 1000, "p" * 1000)


def test_teto_soma_o_que_ja_foi_gasto():
    teto = Teto(0.01, PRECO)
    teto.somar(1000, 1000)
    assert teto.gasto == pytest.approx(0.006)
    assert not teto.cabe("", "")


# --- sorteio


def test_sorteio_equilibra_tipos_e_documentos():
    trechos = [trecho(i, "ipe1", "ipe") for i in range(50)]
    trechos += [trecho(i, "n1") for i in range(50)] + [trecho(i, "n2") for i in range(50)]
    sorteio = sortear(trechos, 12, seed=1)
    assert sum(t["tipo"] == "ipe" for t in sorteio) == 6
    assert sum(t["source"] == "n1" for t in sorteio) == 3
    assert sorteio == sortear(trechos, 12, seed=1)
    assert sorteio[:6] == sortear(trechos, 6, seed=1)


def test_sorteio_ignora_trecho_curto():
    assert sortear([trecho(1, tamanho=10)], 5, seed=1) == []


# --- geração


def test_grava_pergunta_com_procedencia_e_custo(tmp_path):
    saida = tmp_path / "p.jsonl"
    llm = LLMFalso(["Qual o prazo para atualizar o cadastro?"])
    r = gerar_arquivo(llm, [trecho(1)], 1, saida, Teto(1.0, PRECO))
    (linha,) = ler(saida)
    assert linha["status"] == "ok"
    assert linha["pergunta"] == "Qual o prazo para atualizar o cadastro?"
    assert (linha["chunk_id"], linha["split"]) == ("a.pdf:1", "treino")
    assert (linha["modelo"], linha["familia"]) == ("claude-falso", "anthropic")
    assert linha["sintetica"] is True
    assert linha["custo_usd"] == pytest.approx(0.0015)
    assert r.parada == "completo"
    assert "assunto de a.pdf" in llm.prompts[0]


def test_para_antes_de_passar_do_teto(tmp_path):
    saida = tmp_path / "p.jsonl"
    llm = LLMFalso()
    teto = Teto(0.01, PRECO)
    r = gerar_arquivo(llm, [trecho(i) for i in range(50)], 50, saida, teto)
    assert r.parada == "custo"
    assert 0 < len(llm.prompts) < 50
    assert sum(x["custo_usd"] for x in ler(saida)) <= 0.01


def test_retoma_sem_repetir_trecho_e_somando_o_gasto_anterior(tmp_path):
    saida = tmp_path / "p.jsonl"
    trechos = [trecho(i) for i in range(6)]
    gerar_arquivo(LLMFalso(), trechos, 3, saida, Teto(1.0, PRECO))
    teto = Teto(1.0, PRECO)
    segunda = LLMFalso([f"Outra dúvida sobre o item {i * 31}?" for i in range(3)])
    gerar_arquivo(segunda, trechos, 6, saida, teto)
    linhas = ler(saida)
    assert len(segunda.prompts) == 3
    assert len({x["chunk_id"] for x in linhas}) == 6
    assert teto.gasto == pytest.approx(sum(x["custo_usd"] for x in linhas))


def test_skip_e_resposta_invalida_contam_custo_e_nao_sao_refeitos(tmp_path):
    saida = tmp_path / "p.jsonl"
    trechos = [trecho(1), trecho(2)]
    gerar_arquivo(LLMFalso(["SKIP", "{isto nao e json"]), trechos, 2, saida, Teto(1.0, PRECO))
    linhas = ler(saida)
    assert [x["status"] for x in linhas] == ["skip", "invalida"]
    assert all(x["custo_usd"] > 0 and x["pergunta"] is None for x in linhas)
    llm = LLMFalso()
    gerar_arquivo(llm, trechos, 2, saida, Teto(1.0, PRECO))
    assert llm.prompts == []


def test_pergunta_parecida_com_a_do_benchmark_e_marcada_contaminada(tmp_path):
    saida = tmp_path / "p.jsonl"
    avaliacao = ["No FII, quem pode convocar a assembleia geral de cotistas?"]
    llm = LLMFalso(["No FII quem pode convocar a assembleia geral de cotistas"])
    gerar_arquivo(llm, [trecho(1)], 1, saida, Teto(1.0, PRECO), avaliacao=avaliacao)
    assert ler(saida)[0]["status"] == "contaminada"


def test_pergunta_repetida_no_treino_e_marcada(tmp_path):
    saida = tmp_path / "p.jsonl"
    llm = LLMFalso(["Qual o prazo de resgate?", "qual o prazo de RESGATE"])
    gerar_arquivo(llm, [trecho(1), trecho(2)], 2, saida, Teto(1.0, PRECO))
    assert [x["status"] for x in ler(saida)] == ["ok", "repetida"]


def test_tres_falhas_seguidas_param_a_rodada_sem_perder_o_que_foi_pago(tmp_path):
    saida = tmp_path / "p.jsonl"
    llm = LLMFalso(["Primeira pergunta boa?"] + [RuntimeError("429")] * 5)
    r = gerar_arquivo(llm, [trecho(i) for i in range(9)], 9, saida, Teto(1.0, PRECO))
    assert r.parada == "falhas"
    assert len(llm.prompts) == 4
    assert len(ler(saida)) == 1


def test_perguntas_de_avaliacao_incluem_as_43_e_as_de_desafio():
    textos = perguntas_de_avaliacao()
    assert len(textos) >= 43 + 3
    assert any("Croma FIDC" in t for t in textos)


def test_conjunto_dificil_entra_na_lista_quando_existir(tmp_path):
    (tmp_path / "sets").mkdir()
    caso = {"id": "h1", "question": "Pergunta difícil do Abner?"}
    (tmp_path / "sets/hard.jsonl").write_text(json.dumps(caso), encoding="utf-8")
    assert perguntas_de_avaliacao(tmp_path) == ["Pergunta difícil do Abner?"]


def test_caso_de_avaliacao_sem_pergunta_e_erro(tmp_path):
    (tmp_path / "x.jsonl").write_text('{"id": "h1"}', encoding="utf-8")
    with pytest.raises(ValueError, match="x.jsonl"):
        perguntas_de_avaliacao(tmp_path)


# --- linha de comando


@pytest.fixture()
def cli(tmp_path, monkeypatch):
    criados = []

    def falso(provedor, modelo):
        criados.append((provedor, modelo))
        return LLMFalso()

    monkeypatch.setattr(mod, "make_llm", falso)
    monkeypatch.setattr(mod, "load_api_keys", lambda: None)
    corpus = tmp_path / "corpus.jsonl"
    corpus.write_text("\n".join(json.dumps(trecho(i)) for i in range(5)), encoding="utf-8")
    base = ["--corpus", str(corpus), "--saida", str(tmp_path / "p.jsonl"), "-n", "3"]
    return lambda *a: mod.main([*base, *a]), criados, tmp_path / "p.jsonl"


def test_max_cost_e_obrigatorio(cli):
    rodar, criados, _ = cli
    with pytest.raises(SystemExit):
        rodar("--modelo", "claude-haiku-5-5")
    assert criados == []


def test_cli_recusa_modelo_openai_antes_de_criar_o_cliente(cli, capsys):
    rodar, criados, _ = cli
    assert rodar("--provedor", "openai", "--modelo", "gpt-6-luna", "--max-cost", "1") == 1
    assert criados == []
    assert "gpt-6-sol" in capsys.readouterr().out


def test_cli_recusa_modelo_sem_preco(cli, capsys):
    rodar, criados, _ = cli
    assert rodar("--modelo", "claude-haiku-5-5", "--max-cost", "1") == 1
    assert criados == []
    assert "LLM_PRICES" in capsys.readouterr().out


def test_cli_estimar_nao_cria_cliente(cli, monkeypatch, capsys):
    rodar, criados, saida = cli
    monkeypatch.setenv("LLM_PRICES", '{"claude-haiku-5-5": [0.1, 0.5]}')
    assert rodar("--modelo", "claude-haiku-5-5", "--max-cost", "1", "--estimar") == 0
    assert criados == []
    assert not saida.exists()
    assert "US$" in capsys.readouterr().out


def test_cli_gera(cli, monkeypatch):
    rodar, criados, saida = cli
    monkeypatch.setenv("LLM_PRICES", '{"claude-haiku-5-5": [0.1, 0.5]}')
    assert rodar("--modelo", "claude-haiku-5-5", "--max-cost", "1") == 0
    assert criados == [("anthropic", "claude-haiku-5-5")]
    assert len(ler(saida)) == 3

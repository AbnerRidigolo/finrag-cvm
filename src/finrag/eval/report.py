"""`make report`: gera `docs/results.md` a partir de `data/eval/results/` (EVL-10).

O relatório é determinístico: a mesma entrada dá os mesmos bytes, sem data de geração no corpo
(as datas vêm do `meta` de cada resultado). Assim o CI regera o arquivo e falha com
`git diff --exit-code` se alguém mudou um resultado sem regerar o relatório.

Regras:
- Toda tabela diz de onde veio: arquivo, commit e `data_version`. Arquivo sem `meta` (os da
  v0.3) aparece como "v0.3 (baseline congelada)", com o commit do manifesto.
- Nota de juiz só vira número quando o critério passou na calibração (kappa >= 0,6, EVL-04).
  Até lá aparece "pendente: calibração (EVL-04)".
- IC de 95% por bootstrap quando há mais de 20 casos (EVL-08); abaixo disso, "sem IC".

Uso:
    python -m finrag.eval.report [--saida docs/results.md]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

from finrag.eval.calibracao import criterios_publicaveis
from finrag.eval.datasets import (
    HARD_CATEGORIES,
    HARD_MIN_TOTAL,
    DatasetError,
    check_hard_minimums,
    hard_coverage,
    load_cases,
)
from finrag.eval.gate import GATES_PATH
from finrag.eval.hard_eval import DETERMINISTICAS, HARD_PATH, resumir
from finrag.eval.juiz import CRITERIOS
from finrag.eval.resultado import ResultMeta, ler_json, ler_jsonl, ler_markdown
from finrag.eval.stats import MIN_CASOS_IC, bootstrap_ci

RESULTS_DIR = Path("data/eval/results")
BASELINES_DIR = Path("data/eval/baselines")
SAIDA = Path("docs/results.md")
BASELINE = "v0.3"
ROTULO_BASELINE = "v0.3 (baseline congelada)"
PENDENTE_CALIBRACAO = "pendente: calibração (EVL-04)"

NOMES = {
    "fidelidade": "Fidelidade",
    "relevancia": "Relevância",
    "correcao": "Correção",
    "abstencao_correta": "Abstenção correta",
    "precisao_numerica": "Precisão numérica",
    "marcadores_validos": "Marcadores [n] válidos",
    "cobertura_fontes": "Cobertura das fontes",
}

LINHA_TABELA_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(\d+\.\d+)\s*\[.*?\]\s*\|")
PERGUNTAS_RE = re.compile(r"(\d+) perguntas")


# --------------------------------------------------------------------------- utilitários


def _baseline_commit(baselines_dir: Path) -> str:
    manifesto = baselines_dir / BASELINE / "manifest.json"
    if not manifesto.exists():
        return "?"
    return json.loads(manifesto.read_text(encoding="utf-8")).get("commit", "?")


def _fonte(arquivo: str, meta: ResultMeta | None, commit_baseline: str) -> str:
    if meta is None:
        return f"Fonte: `{arquivo}` · {ROTULO_BASELINE} · commit `{commit_baseline}`"
    dv = meta.data_version or "nenhum (ouro ainda não existe)"
    return f"Fonte: `{arquivo}` · commit `{meta.commit}` · data_version `{dv}`"


def _tabela(cabecalho: list[str], linhas: Iterable[list[str]], alinhamento: str = "") -> str:
    alin = alinhamento or ":--" + " --:" * (len(cabecalho) - 1)
    partes = ["| " + " | ".join(cabecalho) + " |", "| " + " | ".join(alin.split()) + " |"]
    partes += ["| " + " | ".join(linha) + " |" for linha in linhas]
    return "\n".join(partes)


def _media_ic(valores: list[float]) -> str:
    if not valores:
        return "sem dados"
    ponto, inferior, superior = bootstrap_ci(valores)
    if len(valores) > MIN_CASOS_IC:
        return f"{ponto:.2f} [{inferior:.2f}–{superior:.2f}]"
    return f"{ponto:.2f} (n={len(valores)}, sem IC)"


def _ler_resultado(path: Path) -> tuple[ResultMeta | None, object]:
    if path.suffix == ".jsonl":
        return ler_jsonl(path)
    if path.suffix == ".json":
        return ler_json(path)
    return ler_markdown(path)


def _custo_linhas(linhas: list[dict]) -> float:
    return sum(
        float(x.get("custo_agente_usd", 0.0) or 0.0) + float(x.get("custo_juiz_usd", 0.0) or 0.0)
        for x in linhas
    )


# --------------------------------------------------------------------------- seções


def _secao_resumo(arquivos: dict[str, tuple[ResultMeta | None, object]]) -> str:
    novos = {nome: meta for nome, (meta, _) in arquivos.items() if meta is not None}
    total = sum(meta.custo_usd for meta in novos.values())
    linhas = [
        "## 1. Resumo e custo total",
        "",
        f"- Resultados com envelope (EVL-11): {len(novos)}.",
        f"- Resultados sem envelope, lidos como {ROTULO_BASELINE}: {len(arquivos) - len(novos)}.",
        f"- Custo total registrado nos envelopes: US$ {total:.4f}.",
        "- Notas do juiz só aparecem como número depois da calibração (EVL-04).",
    ]
    return "\n".join(linhas)


def _tabela_recuperacao(texto: str) -> dict[str, list[float]]:
    linhas = {}
    for linha in texto.splitlines():
        if not LINHA_TABELA_RE.match(linha):
            continue
        celulas = [c.strip() for c in linha.strip().strip("|").split("|")]
        if celulas[0].startswith(("Configuração", "Comparação", ":--")) or "−" in celulas[0]:
            continue
        pontos = []
        for celula in celulas[1:4]:
            m = re.match(r"([+-]?\d+\.\d+)", celula)
            pontos.append(float(m.group(1)) if m else float("nan"))
        linhas[celulas[0]] = pontos
    return linhas


def _perguntas(texto: str) -> int | None:
    m = PERGUNTAS_RE.search(texto)
    return int(m.group(1)) if m else None


def _secao_recuperacao(
    results_dir: Path, baselines_dir: Path, commit_baseline: str, arquivos: dict
) -> str:
    partes = ["## 2. Recuperação", ""]
    base_path = baselines_dir / BASELINE / "retrieval.md"
    base_texto = base_path.read_text(encoding="utf-8") if base_path.exists() else ""
    base = _tabela_recuperacao(base_texto)
    partes.append(f"### {ROTULO_BASELINE}")
    partes.append("")
    if base:
        partes.append(
            _tabela(
                ["Configuração", "Hit@1", "Hit@5", "MRR@5"],
                ([nome, *(f"{v:.2f}" for v in vals)] for nome, vals in base.items()),
            )
        )
        partes += ["", _fonte(f"baselines/{BASELINE}/retrieval.md", None, commit_baseline)]
    else:
        partes.append("Baseline de recuperação ausente.")

    atual = arquivos.get("retrieval.md")
    if atual is None or atual[0] is None:
        partes += ["", "Sem resultado novo de recuperação com envelope: só a baseline acima."]
        return "\n".join(partes)
    meta, texto = atual
    novo = _tabela_recuperacao(texto)
    partes += ["", "### Atual", ""]
    partes.append(
        _tabela(
            ["Configuração", "Hit@1", "Hit@5", "MRR@5"],
            ([nome, *(f"{v:.2f}" for v in vals)] for nome, vals in novo.items()),
        )
    )
    partes += ["", _fonte("retrieval.md", meta, commit_baseline), ""]
    n_base, n_novo = _perguntas(base_texto), _perguntas(texto)
    if n_base != n_novo:
        partes.append(
            f"Diferença para a v0.3: não comparável (conjunto diferente: {n_novo} perguntas "
            f"contra {n_base})."
        )
        return "\n".join(partes)
    comuns = [nome for nome in novo if nome in base]
    partes += ["### Diferença para a v0.3 (atual − v0.3)", ""]
    partes.append(
        _tabela(
            ["Configuração", "Δ Hit@1", "Δ Hit@5", "Δ MRR@5"],
            (
                [nome, *(f"{a - b:+.2f}" for a, b in zip(novo[nome], base[nome], strict=True))]
                for nome in comuns
            ),
        )
    )
    partes += [
        "",
        "Diferença dos pontos. O IC pareado (EVL-08) exige o valor por pergunta, que o "
        "`retrieval.md` não guarda; o `retrieval_eval` imprime a diferença pareada entre "
        "configurações da mesma rodada.",
    ]
    return "\n".join(partes)


Publicaveis = Callable[[ResultMeta | None], set[str]]


def _celula_juiz(criterio: str, valores: list[float], publicaveis: set[str]) -> str:
    if criterio not in publicaveis:
        return PENDENTE_CALIBRACAO
    return _media_ic(valores)


def _secao_respostas(
    arquivos: dict, baselines_dir: Path, commit_baseline: str, publicaveis_de: Publicaveis
) -> str:
    partes = ["## 3. Respostas", ""]
    fontes = []
    base_path = baselines_dir / BASELINE / "answer_eval.jsonl"
    if base_path.exists():
        fontes.append(
            (ROTULO_BASELINE, f"baselines/{BASELINE}/answer_eval.jsonl", *ler_jsonl(base_path))
        )
    atual = arquivos.get("answer_eval.jsonl")
    if atual is not None and atual[0] is not None:
        fontes.append(("Atual", "answer_eval.jsonl", atual[0], atual[1]))
    if not fontes:
        partes.append("Sem avaliação de respostas.")
        return "\n".join(partes)
    linhas_tabela = []
    rodapes = []
    calibrados: set[str] = set()
    for rotulo, arquivo, meta, linhas in fontes:
        publicaveis = publicaveis_de(meta)
        calibrados |= publicaveis
        validas = [x for x in linhas if x.get("fidelidade") is not None]
        celulas = [rotulo, str(len(linhas)), str(len(validas))]
        for criterio in CRITERIOS:
            valores = [float(x[criterio]) for x in validas if x.get(criterio) is not None]
            celulas.append(_celula_juiz(criterio, valores, publicaveis))
        linhas_tabela.append(celulas)
        rodapes.append(f"- {_fonte(arquivo, meta, commit_baseline)}")
    partes.append(
        _tabela(
            ["Rodada", "Casos", "Julgados", "Fidelidade", "Relevância", "Correção"],
            linhas_tabela,
        )
    )
    partes += ["", *rodapes, ""]
    if calibrados:
        partes.append(
            "Critérios calibrados (kappa >= 0,6, com o mesmo juiz da rodada): "
            + ", ".join(sorted(calibrados))
            + "."
        )
    else:
        partes.append(
            "Nenhum critério do juiz foi calibrado ainda. A calibração usa 100 respostas "
            "rotuladas à mão pelo Abner (`data/eval/calibracao/README.md`)."
        )
    return "\n".join(partes)


def _secao_dificil(
    hard_path: Path, arquivos: dict, commit_baseline: str, publicaveis_de: Publicaveis
) -> str:
    partes = ["## 4. Conjunto difícil", ""]
    try:
        casos = load_cases(hard_path) if hard_path.exists() else []
    except DatasetError as exc:
        casos = []
        partes += [f"Conjunto inválido ({len(exc.messages)} erro(s)); rode o validador.", ""]
    cob = hard_coverage(casos)
    partes.append(f"Cobertura de EVL-02: {cob['total']} casos (meta: {HARD_MIN_TOTAL}).")
    partes.append("")
    partes.append(
        _tabela(
            [*HARD_CATEGORIES, "analista", "assessor"],
            [[str(cob[c]) for c in (*HARD_CATEGORIES, "analista", "assessor")]],
            " ".join(["--:"] * (len(HARD_CATEGORIES) + 2)),
        )
    )
    faltas = check_hard_minimums(casos)
    if faltas:
        partes += ["", "pendente: o conjunto difícil é escrito à mão pelo Abner (EVL-02)."]

    atual = arquivos.get("hard_eval.jsonl")
    if atual is None or atual[0] is None:
        partes += ["", "Sem avaliação do conjunto difícil ainda."]
        return "\n".join(partes)
    meta, linhas = atual
    publicaveis = publicaveis_de(meta)
    resumo = resumir(linhas)
    cabecalho = ["Grupo", "n", *(NOMES[m] for m in DETERMINISTICAS), *(NOMES[c] for c in CRITERIOS)]
    grupos = [("Geral", linhas)]
    for categoria in sorted({x["category"] for x in linhas}):
        grupos.append((categoria, [x for x in linhas if x["category"] == categoria]))
    for persona in sorted({x["persona"] for x in linhas}):
        grupos.append((f"persona {persona}", [x for x in linhas if x["persona"] == persona]))
    tabela = []
    for nome, grupo in grupos:
        celulas = [nome, str(len(grupo))]
        for metrica in DETERMINISTICAS:
            celulas.append(
                _media_ic([float(x[metrica]) for x in grupo if x.get(metrica) is not None])
            )
        for criterio in CRITERIOS:
            valores = [float(x[criterio]) for x in grupo if x.get(criterio) is not None]
            celulas.append(_celula_juiz(criterio, valores, publicaveis))
        tabela.append(celulas)
    partes += ["", _tabela(cabecalho, tabela), ""]
    partes.append(_fonte("hard_eval.jsonl", meta, commit_baseline))
    partes.append(f"Saídas inválidas do juiz: {resumo['juiz_invalidos']}.")
    return "\n".join(partes)


def _secao_gate(gates_path: Path) -> str:
    partes = ["## 5. Gate offline", ""]
    if not gates_path.exists():
        partes.append("pendente: `data/eval/gates.json` ainda não existe.")
        return "\n".join(partes)
    gates = json.loads(gates_path.read_text(encoding="utf-8"))
    partes.append(
        _tabela(
            ["Métrica", "Valor gravado", "Direção", "Tolerância"],
            (
                [f"`{nome}`", f"{g['valor']:.4f}", g["direcao"], f"{g.get('tolerancia', 0.0)}"]
                for nome, g in sorted(gates.items())
            ),
            ":-- --: :-- --:",
        )
    )
    partes += [
        "",
        "Fonte: `data/eval/gates.json`. Métricas determinísticas, offline (corpus fictício, "
        "hashing, sem re-ranking, gerador extrativo). O CI falha se alguma cair (EVL-09).",
    ]
    return "\n".join(partes)


def _secao_dados(arquivos: dict, commit_baseline: str) -> str:
    partes = ["## 6. Plataforma de dados", ""]
    atual = arquivos.get("dados.json")
    if atual is None:
        partes.append("pendente: `data/eval/results/dados.json` ainda não existe (Fase 2).")
        return "\n".join(partes)
    meta, dados = atual
    planos = sorted(
        (k, v) for k, v in dados.items() if isinstance(v, str | int | float | bool) or v is None
    )
    partes.append(
        _tabela(
            ["Indicador", "Valor"],
            ([f"`{k}`", json.dumps(v, ensure_ascii=False)] for k, v in planos),
        )
    )
    partes += ["", _fonte("dados.json", meta, commit_baseline)]
    return "\n".join(partes)


def _secao_custo(arquivos: dict, baselines_dir: Path, commit_baseline: str) -> str:
    partes = ["## 7. Custo por avaliação", ""]
    linhas = []
    for nome, (meta, _dados) in sorted(arquivos.items()):
        if meta is None:
            continue
        teto = f"{meta.max_cost_usd:.2f}" if meta.max_cost_usd is not None else "—"
        dv = meta.data_version or "—"
        linhas.append(
            [
                meta.script,
                f"`{nome}`",
                f"{meta.custo_usd:.4f}",
                teto,
                meta.parada,
                f"`{meta.commit}`",
                f"`{dv}`",
                meta.criado_em.date().isoformat(),
            ]
        )
    for nome in ("answer_eval.jsonl", "judge_control.jsonl"):
        path = baselines_dir / BASELINE / nome
        if path.exists():
            _, dados = ler_jsonl(path)
            linhas.append(
                [
                    ROTULO_BASELINE,
                    f"`baselines/{BASELINE}/{nome}`",
                    f"{_custo_linhas(dados):.4f}",
                    "—",
                    "—",
                    f"`{commit_baseline}`",
                    "—",
                    "—",
                ]
            )
    if not linhas:
        partes.append("Nenhuma avaliação com custo registrado.")
        return "\n".join(partes)
    partes.append(
        _tabela(
            [
                "Avaliação",
                "Arquivo",
                "Custo (US$)",
                "Teto (US$)",
                "Parada",
                "Commit",
                "data_version",
                "Data",
            ],
            linhas,
            ":-- :-- --: --: :-- :-- :-- :--",
        )
    )
    partes += ["", "Custo da v0.3 somado das linhas (agente + juiz)."]
    return "\n".join(partes)


# --------------------------------------------------------------------------- relatório


def _arquivos(results_dir: Path) -> dict[str, tuple[ResultMeta | None, object]]:
    arquivos = {}
    if not results_dir.exists():
        return arquivos
    for path in sorted(results_dir.iterdir()):
        if path.is_file() and path.suffix in {".jsonl", ".json", ".md"}:
            try:
                arquivos[path.name] = _ler_resultado(path)
            except (ValueError, json.JSONDecodeError):
                continue
    return arquivos


def gerar_relatorio(
    results_dir: Path,
    baselines_dir: Path,
    saida: Path,
    hard_path: Path = HARD_PATH,
    gates_path: Path = GATES_PATH,
    calibracao_path: Path | None = None,
) -> str:
    results_dir, baselines_dir = Path(results_dir), Path(baselines_dir)
    arquivos = _arquivos(results_dir)
    commit_baseline = _baseline_commit(baselines_dir)
    cal_path = calibracao_path or results_dir / "calibracao_juiz.json"

    def publicaveis(meta: ResultMeta | None) -> set[str]:
        # Rodada sem envelope (a v0.3) não diz qual juiz usou: nada dela é publicável.
        if meta is None:
            return set()
        return criterios_publicaveis(cal_path, juiz=meta.modelos.get("juiz", ""))

    secoes = [
        "# Resultados da avaliação",
        "<!-- Gerado por `make report` (python -m finrag.eval.report). Não edite à mão. -->",
        _secao_resumo(arquivos),
        _secao_recuperacao(results_dir, baselines_dir, commit_baseline, arquivos),
        _secao_respostas(arquivos, baselines_dir, commit_baseline, publicaveis),
        _secao_dificil(Path(hard_path), arquivos, commit_baseline, publicaveis),
        _secao_gate(Path(gates_path)),
        _secao_dados(arquivos, commit_baseline),
        _secao_custo(arquivos, baselines_dir, commit_baseline),
    ]
    texto = "\n\n".join(secoes) + "\n"
    saida = Path(saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(texto, encoding="utf-8", newline="\n")
    return texto


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m finrag.eval.report")
    parser.add_argument("--saida", type=Path, default=SAIDA)
    parser.add_argument("--results", type=Path, default=RESULTS_DIR)
    parser.add_argument("--baselines", type=Path, default=BASELINES_DIR)
    args = parser.parse_args(argv)
    gerar_relatorio(args.results, args.baselines, args.saida)
    print(f"Relatório gravado em {args.saida}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())

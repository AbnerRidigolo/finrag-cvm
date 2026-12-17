"""Impressões dos 16 documentos do benchmark, que o treino não pode conter (FT-01).

`benchmark.json` é versionado e não traz texto, só nomes, termos de identidade e hashes. Assim o
teste de interseção roda no CI, onde os PDFs não existem.

O Croma FIDC tem cobertura parcial: o PDF usado na v0.3 não está no repositório e o regulamento
não foi encontrado no fnet. A impressão dele vem dos trechos gravados na baseline v0.3.

Uso (só para regerar, com os PDFs em mãos):
    python -m finetune.benchmark data/raw/finetune/benchmark
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from finetune.impressao import amostrar_blocos, sha_texto
from finrag.ingestion.loaders import load_file

RAIZ = Path(__file__).resolve().parents[1]
ARQUIVO = Path(__file__).with_name("benchmark.json")
BASELINE = RAIZ / "data/eval/baselines/v0.3"

# Trechos no contexto enviado ao gerador: "[1] (arquivo.pdf, Art.5)\ntexto".
_TRECHO = re.compile(r"\[\d+\] \((\S+?\.pdf), [^\n]*\)\n(.*?)(?=\n\n\[\d+\] \(|\Z)", re.DOTALL)

# Casam com o nome do arquivo e o título, em minúsculas, sem acento e com um espaço entre palavras.
_RES_175 = [r"\bresol(ucao)?( cvm)?( no?)?( o)? ?175"]
TERMOS_FIDC = {
    "regulamento_fidc_croma_2025-09.pdf": [r"\bcroma\b"],
    "regulamento_fidc_vqs_2025-12.pdf": [r"\bvqs\b"],
    # "Special situations" é nome comum no mercado: só o fundo sem outro nome é o do benchmark.
    "regulamento_fidc_special_situations_2025-11.pdf": [
        r"\b(direitos creditorios|fidc) special situations\b",
        r"^(regulamento (do )?)?special situations (fidc|fundo de investimento em direitos)",
    ],
}


# Um bloco presente em tantos dos 16 documentos é o rodapé da CVM (endereço e telefones), que
# toda norma repete. Contá-lo como conteúdo acusava trechos limpos de outras resoluções.
DOCS_DO_TIMBRE = 8


@dataclass
class DocBenchmark:
    arquivo: str
    termos: list[str]
    cobertura: Literal["total", "parcial"]
    sha256: str | None
    sha256_texto: str | None
    blocos: frozenset[str]


@dataclass
class Benchmark:
    gerador_perguntas: str
    docs: list[DocBenchmark]
    timbre: frozenset[str] = field(init=False)
    todos_os_blocos: frozenset[str] = field(init=False)  # sem o timbre

    def __post_init__(self) -> None:
        frequencia = Counter(b for d in self.docs for b in d.blocos)
        self.timbre = frozenset(b for b, n in frequencia.items() if n >= DOCS_DO_TIMBRE)
        self.todos_os_blocos = frozenset(frequencia) - self.timbre


def trechos_da_baseline(caminho: Path = BASELINE / "answer_eval.jsonl") -> dict[str, list[str]]:
    """Trechos de cada documento gravados no contexto das respostas da v0.3."""
    por_doc: dict[str, set[str]] = {}
    for linha in caminho.read_text(encoding="utf-8").split("\n"):
        if linha.strip():
            for arquivo, texto in _TRECHO.findall(json.loads(linha)["context"]):
                por_doc.setdefault(arquivo, set()).add(texto)
    return {arquivo: sorted(textos) for arquivo, textos in por_doc.items()}


def impressao_parcial(trechos: Iterable[str]) -> frozenset[str]:
    """Blocos de cada trecho em separado, para não criar blocos na emenda entre trechos."""
    return frozenset(b for t in trechos for b in amostrar_blocos(t))


def gerar(pasta: Path) -> Benchmark:
    titulos = json.loads((RAIZ / "data/doc_titles.json").read_text(encoding="utf-8"))
    ficticios = {p.name for p in (RAIZ / "data/sample/docs").iterdir()}
    manifesto = json.loads((BASELINE / "manifest.json").read_text(encoding="utf-8"))
    baseline = trechos_da_baseline()
    docs = []
    for arquivo in sorted(set(titulos) - ficticios):
        caminho = pasta / arquivo
        termos = TERMOS_FIDC.get(arquivo, _RES_175)
        if caminho.exists():
            texto = load_file(caminho).text
            sha, sha_t = hashlib.sha256(caminho.read_bytes()).hexdigest(), sha_texto(texto)
            docs.append(
                DocBenchmark(
                    arquivo, termos, "total", sha, sha_t, frozenset(amostrar_blocos(texto))
                )
            )
        else:
            blocos = impressao_parcial(baseline.get(arquivo, []))
            docs.append(DocBenchmark(arquivo, termos, "parcial", None, None, blocos))
    return Benchmark(manifesto["config"]["judge"], docs)


def gravar(b: Benchmark, caminho: Path = ARQUIVO) -> None:
    dados = {
        "gerador_perguntas": b.gerador_perguntas,
        "documentos": [
            {
                "arquivo": d.arquivo,
                "termos": d.termos,
                "cobertura": d.cobertura,
                "sha256": d.sha256,
                "sha256_texto": d.sha256_texto,
                "blocos": " ".join(sorted(d.blocos)),
            }
            for d in b.docs
        ],
    }
    texto = json.dumps(dados, ensure_ascii=False, indent=1) + "\n"
    caminho.write_text(texto, encoding="utf-8", newline="\n")


def carregar_benchmark(caminho: Path = ARQUIVO) -> Benchmark:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    docs = [
        DocBenchmark(**{**d, "blocos": frozenset(d["blocos"].split())}) for d in dados["documentos"]
    ]
    return Benchmark(dados["gerador_perguntas"], docs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pasta", type=Path, help="PDFs do benchmark, com os nomes originais")
    args = parser.parse_args()
    b = gerar(args.pasta)
    gravar(b)
    for d in b.docs:
        print(f"{d.cobertura:8} {len(d.blocos):6} blocos  {d.arquivo}")


if __name__ == "__main__":
    main()

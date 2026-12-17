"""Corpus de treino dos embeddings, separado dos 16 documentos do benchmark (FT-01).

Fontes: outras resoluções da CVM e regulamentos de outros fundos (`fontes.json`) e, se a prata
estiver disponível, documentos do IPE. Cada documento passa pela checagem de contaminação, e
cada trecho também. O texto fica em `data/processed/finetune/` (fora do git); o que se versiona
é o `corpus_manifesto.json`, com hashes e contenções, sobre o qual o CI testa a interseção.

Os trechos vêm do mesmo chunker da produção e guardam o mesmo texto indexado (título e artigo no
cabeçalho), para o modelo treinar no formato em que será usado.

Uso:
    python -m finetune.baixar
    python -m finetune.corpus                      # normas e regulamentos
    python -m finetune.corpus --ipe --max-ipe 300  # mais o IPE (prata de S3_ENDPOINT_URL ou
                                                   # DATA_LOCAL_ROOT)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Set
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from finetune import benchmark, contaminacao, impressao
from finetune.benchmark import RAIZ, Benchmark, carregar_benchmark
from finetune.contaminacao import LIMITE_CONTENCAO, checar_documento, checar_trecho
from finetune.impressao import amostrar_blocos, sha_texto
from finrag.eval.resultado import commit_atual
from finrag.ingestion.chunking import chunk_document
from finrag.ingestion.loaders import SUPPORTED, RawDocument, load_file

logger = logging.getLogger(__name__)

PASTA_BRUTA = RAIZ / "data/raw/finetune/corpus"
CORPUS = RAIZ / "data/processed/finetune/corpus.jsonl"
FONTES = Path(__file__).with_name("fontes.json")
MANIFESTO = Path(__file__).with_name("corpus_manifesto.json")

FRACAO_VALIDACAO = 0.1
# Um bloco presente em mais documentos que isto é texto padrão e não liga versões entre si.
MAX_DOCS_POR_BLOCO = 50


@dataclass(frozen=True)
class Documento:
    arquivo: str
    titulo: str
    assunto: str  # o que a pergunta sintética cita
    tipo: str  # norma, regulamento ou ipe
    grupo: str  # documentos do mesmo grupo ficam no mesmo lado da divisão
    sha256: str
    texto: str


def limites() -> dict[str, float | int]:
    return {
        "bloco_caracteres": impressao.TAMANHO_BLOCO,
        "amostra": impressao.AMOSTRA,
        "contencao": contaminacao.LIMITE_CONTENCAO,
        "docs_do_timbre": benchmark.DOCS_DO_TIMBRE,
        "fracao_validacao": FRACAO_VALIDACAO,
    }


def hash_benchmark() -> str:
    """Hash do `benchmark.json` em LF, para dar o mesmo valor no Windows e no CI."""
    return hashlib.sha256(benchmark.ARQUIVO.read_text(encoding="utf-8").encode()).hexdigest()


def ler_pasta(pasta: Path, fontes: list[dict]) -> Iterator[Documento]:
    """Documentos de `fontes`. Falta ou sobra de arquivo é erro: o corpus é a lista versionada."""
    nomes = {f["arquivo"] for f in fontes}
    presentes = {p.name for p in pasta.iterdir() if p.suffix.lower() in SUPPORTED}
    if faltam := sorted(nomes - presentes):
        raise FileNotFoundError(f"faltam em {pasta}: {faltam}; rode python -m finetune.baixar")
    if sobram := sorted(presentes - nomes):
        raise ValueError(f"arquivos de {pasta} fora de fontes.json: {sobram}")
    for f in fontes:
        caminho = pasta / f["arquivo"]
        yield Documento(
            arquivo=f["arquivo"],
            titulo=f["titulo"],
            assunto=f["assunto"],
            tipo=f["tipo"],
            grupo=f["arquivo"],
            sha256=hashlib.sha256(caminho.read_bytes()).hexdigest(),
            texto=load_file(caminho).text,
        )


def ler_ipe(store, max_docs: int) -> Iterator[Documento]:
    """Até `max_docs` documentos da prata `ipe_texto`, sorteados pelo hash da chave.

    Lê em lotes e em duas passadas (escolhe, depois carrega), para não montar em memória o texto
    de milhares de PDFs. O grupo é a companhia: releases seguidos repetem quase todo o texto.
    """
    from data_platform.common.storage import BUCKET_PRATA
    from data_platform.ingest.cvm_companhias.documentos import (
        IPE_TEXTO,
        fonte_documento,
        ler_textos_em_lotes,
    )

    if not store.exists(BUCKET_PRATA, IPE_TEXTO.caminho()):
        raise FileNotFoundError(f"{BUCKET_PRATA}/{IPE_TEXTO.caminho()}: rode a carga do IPE antes")

    def fonte(r: dict) -> str:
        return fonte_documento(r["cnpj_cia"], r["num_sequencia"], r["versao"])

    chaves = ["cnpj_cia", "num_sequencia", "versao", "status"]
    candidatos = [
        fonte(r)
        for lote in ler_textos_em_lotes(store)
        for r in lote.select(chaves).to_pylist()
        if r["status"] == "ok"
    ]
    escolhidos = set(sorted(candidatos, key=_ordem)[:max_docs])
    for lote in ler_textos_em_lotes(store):
        for r in lote.to_pylist():
            if r["status"] != "ok" or fonte(r) not in escolhidos:
                continue
            partes = (r["nome_cia"], r["categoria"], r["assunto"], r["data_entrega"].isoformat())
            yield Documento(
                arquivo=fonte(r),
                titulo=" · ".join(p for p in partes if p),
                assunto=" – ".join(p for p in partes if p),
                tipo="ipe",
                grupo=r["cnpj_cia"],
                sha256=r["sha256"],
                texto=r["texto"],
            )


def _ordem(chave: str) -> str:
    """Ordem pseudoaleatória que não depende da ordem de leitura nem de semente global."""
    return hashlib.sha256(chave.encode()).hexdigest()


def agrupar(blocos: Mapping[str, Set[str]], declarados: Mapping[str, str]) -> dict[str, str]:
    """Grupo de cada documento: o declarado, unido ao de outra versão do mesmo texto."""
    pai = {d: d for d in blocos}

    def raiz(d: str) -> str:
        while pai[d] != d:
            d = pai[d]
        return d

    def unir(a: str, b: str) -> None:
        ra, rb = sorted((raiz(a), raiz(b)))
        pai[rb] = ra

    primeiro: dict[str, str] = {}
    for d in sorted(blocos):
        unir(primeiro.setdefault(declarados[d], d), d)

    docs_do_bloco: dict[str, list[str]] = defaultdict(list)
    for d in sorted(blocos):
        for b in blocos[d]:
            docs_do_bloco[b].append(d)
    comuns: Counter[tuple[str, str]] = Counter()
    for docs in docs_do_bloco.values():
        if len(docs) <= MAX_DOCS_POR_BLOCO:
            comuns.update((a, b) for i, a in enumerate(docs) for b in docs[i + 1 :])
    for (a, b), n in comuns.items():
        if n / min(len(blocos[a]), len(blocos[b])) >= LIMITE_CONTENCAO:
            unir(a, b)
    return {d: declarados[raiz(d)] for d in blocos}


def dividir(grupos: Mapping[str, str]) -> dict[str, str]:
    """`{grupo: tipo}` para `{grupo: treino|validacao}`, com cerca de 10% dos grupos de cada tipo
    na validação. A divisão é por grupo, e não por trecho, para a validação não ter vizinhos do
    treino. Os hiperparâmetros se escolhem nela; o benchmark é medido uma vez só."""
    divisao = {}
    for tipo in sorted(set(grupos.values())):
        do_tipo = sorted((g for g in grupos if grupos[g] == tipo), key=_ordem)
        n = math.ceil(len(do_tipo) * FRACAO_VALIDACAO) if len(do_tipo) > 1 else 0
        divisao |= {g: "validacao" if i < n else "treino" for i, g in enumerate(do_tipo)}
    return divisao


def montar(documentos: Iterable[Documento], bench: Benchmark) -> tuple[list[dict], dict]:
    """Trechos aceitos e o corpo do manifesto (documentos, recusados e motivos)."""
    trechos: list[dict] = []
    aceitos: list[dict] = []
    recusados: list[dict] = []
    blocos: dict[str, set[str]] = {}
    declarados: dict[str, str] = {}
    textos_vistos: set[str] = set()
    trechos_vistos: set[str] = set()

    for d in documentos:
        r = checar_documento(d.arquivo, d.titulo, d.sha256, d.texto, bench)
        registro = {
            "arquivo": d.arquivo,
            "tipo": d.tipo,
            "sha256": d.sha256,
            "sha256_texto": r.sha256_texto,
            "contencao": round(r.contencao, 4),
            "embutido": round(r.embutido, 4),
            "mais_parecido": r.mais_parecido,
        }
        motivos = r.motivos or (["duplicado_no_corpus"] if r.sha256_texto in textos_vistos else [])
        if motivos:
            logger.warning("recusado: %s (%s)", d.arquivo, ", ".join(motivos))
            recusados.append({**registro, "motivos": motivos})
            continue
        textos_vistos.add(r.sha256_texto)
        blocos[d.arquivo], declarados[d.arquivo] = amostrar_blocos(d.texto), d.grupo

        descartados: Counter[str] = Counter()
        n = 0
        for c in chunk_document(RawDocument(d.arquivo, d.texto), title=d.titulo):
            sha = sha_texto(c.text)
            motivo = checar_trecho(c.text, bench) or ("repetido" if sha in trechos_vistos else None)
            if motivo:
                descartados[motivo] += 1
                continue
            trechos_vistos.add(sha)
            n += 1
            trechos.append(
                {
                    **c.model_dump(),
                    "search_text": c.search_text,
                    "assunto": d.assunto,
                    "tipo": d.tipo,
                }
            )
        aceitos.append({**registro, "trechos": n, "descartados": dict(descartados)})

    grupo = agrupar(blocos, declarados)
    tipo_do_grupo: dict[str, str] = {}
    for a in aceitos:
        tipo_do_grupo.setdefault(grupo[a["arquivo"]], a["tipo"])
    divisao = dividir(tipo_do_grupo)
    for a in aceitos:
        a["grupo"] = grupo[a["arquivo"]]
        a["split"] = divisao[a["grupo"]]
    for t in trechos:
        t["split"] = divisao[grupo[t["source"]]]
    return trechos, {"documentos": aceitos, "recusados": recusados}


def gravar_corpus(caminho: Path, trechos: Iterable[dict]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(t, ensure_ascii=False) + "\n" for t in trechos)


def carregar_corpus(caminho: Path = CORPUS) -> list[dict]:
    # split("\n") e não splitlines(): o texto dos PDFs traz U+2028 e afins.
    return [json.loads(x) for x in caminho.read_text(encoding="utf-8").split("\n") if x.strip()]


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--pasta", type=Path, default=PASTA_BRUTA)
    parser.add_argument("--ipe", action="store_true", help="Inclui o IPE da prata")
    parser.add_argument("--max-ipe", type=int, default=300, help="Teto de documentos do IPE")
    args = parser.parse_args()

    fontes = json.loads(FONTES.read_text(encoding="utf-8"))

    def documentos() -> Iterator[Documento]:
        yield from ler_pasta(args.pasta, fontes)
        if args.ipe:
            from data_platform.common.storage import store_from_env

            yield from ler_ipe(store_from_env(), args.max_ipe)

    trechos, corpo = montar(documentos(), carregar_benchmark())
    gravar_corpus(CORPUS, trechos)
    meta = {
        "commit": commit_atual(),
        "criado_em": datetime.now(UTC).isoformat(timespec="seconds"),
        "benchmark_sha256": hash_benchmark(),
        "limites": limites(),
        "trechos": len(trechos),
        "trechos_por_split": dict(Counter(t["split"] for t in trechos)),
    }
    MANIFESTO.write_text(
        json.dumps({"meta": meta, **corpo}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    descartes = sum((Counter(d["descartados"]) for d in corpo["documentos"]), Counter())
    print(
        f"{len(corpo['documentos'])} documentos aceitos, {len(corpo['recusados'])} recusados; "
        f"{len(trechos)} trechos {meta['trechos_por_split']}; descartados {dict(descartes)}"
    )


if __name__ == "__main__":
    main()

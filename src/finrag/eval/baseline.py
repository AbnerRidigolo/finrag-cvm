"""Congela e verifica a baseline publicada da avaliação (NFR-04).

Uma baseline é uma cópia dos arquivos de `data/eval/results/` num momento conhecido, em
`data/eval/baselines/<versão>/`, com um `manifest.json` que guarda o commit, a configuração
que gerou os números, a data (UTC) e o SHA-256 de cada arquivo. Todo relatório novo é
comparado com ela, então ela não pode mudar: `freeze` se recusa a sobrescrever uma versão
existente, e `verify` aponta qualquer arquivo alterado ou ausente (o CI falha nesse caso).

O hash é calculado sobre os bytes. Por isso o `.gitattributes` fixa LF em `data/eval/**`:
sem isso, um checkout no Windows com CRLF mudaria o hash.

Uso:
    python -m finrag.eval.baseline freeze --version v0.3 --commit 5f7b614 \\
        --files retrieval.md answer_eval.jsonl judge_control.jsonl \\
        --config embeddings=text-embedding-3-small questions=43
    python -m finrag.eval.baseline verify --version v0.3
"""

import argparse
import hashlib
import shutil
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

RESULTS_DIR = Path("data/eval/results")
BASELINES_DIR = Path("data/eval/baselines")
MANIFEST = "manifest.json"


class BaselineFile(BaseModel):
    path: str
    sha256: str


class Manifest(BaseModel):
    version: str
    commit: str
    created_at: datetime
    config: dict[str, str | int]
    files: list[BaselineFile]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_baseline(
    results_dir: Path,
    dest_root: Path,
    version: str,
    commit: str,
    config: dict[str, str | int],
    files: Sequence[str],
) -> Manifest:
    """Copia `files` de `results_dir` para `dest_root / version` e grava o manifesto."""
    dest = dest_root / version
    if dest.exists():
        raise FileExistsError(
            f"A baseline {version} já existe em {dest}. Baselines congeladas não são "
            "sobrescritas: use outra versão."
        )
    # Confere tudo antes de criar o diretório, para não deixar uma baseline pela metade.
    missing = [name for name in files if not (results_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"Arquivo(s) de origem ausente(s) em {results_dir}: {', '.join(missing)}"
        )

    dest.mkdir(parents=True)
    entries = []
    for name in files:
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(results_dir / name, target)
        entries.append(BaselineFile(path=name, sha256=_sha256(target)))

    manifest = Manifest(
        version=version,
        commit=commit,
        created_at=datetime.now(UTC),
        config=dict(config),
        files=entries,
    )
    (dest / MANIFEST).write_text(
        manifest.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def load_baseline(dest_root: Path, version: str) -> Manifest:
    """Lê o manifesto da versão. Levanta FileNotFoundError se ela não foi congelada."""
    path = dest_root / version / MANIFEST
    if not path.is_file():
        raise FileNotFoundError(f"A baseline {version} não existe: {path} não encontrado.")
    try:
        return Manifest.model_validate_json(path.read_text(encoding="utf-8-sig"))
    except ValidationError as exc:
        raise ValueError(f"{path.name} inválido em {path.parent}: {exc}") from exc


def verify_baseline(dest_root: Path, version: str) -> list[str]:
    """Confere os hashes do manifesto. Devolve as divergências (lista vazia se íntegra)."""
    manifest = load_baseline(dest_root, version)
    problems = []
    for entry in manifest.files:
        path = dest_root / version / entry.path
        if not path.is_file():
            problems.append(f"{entry.path}: arquivo ausente")
        elif _sha256(path) != entry.sha256:
            problems.append(f"{entry.path}: hash diferente do manifesto")
    # Um arquivo novo dentro da baseline também é alteração depois do congelamento.
    known = {Path(entry.path).as_posix() for entry in manifest.files} | {MANIFEST}
    root = dest_root / version
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        if rel not in known:
            problems.append(f"{rel}: arquivo fora do manifesto")
    return problems


def _parse_config(pairs: Sequence[str]) -> dict[str, str | int]:
    config: dict[str, str | int] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise ValueError(f"Configuração inválida '{pair}': use chave=valor.")
        # Só vira int o que volta igual como texto: "0123" (um commit curto) fica string.
        config[key] = int(value) if value.isdigit() and str(int(value)) == value else value
    return config


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m finrag.eval.baseline",
        description="Congela e verifica a baseline da avaliação (NFR-04).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    freeze = sub.add_parser("freeze", help="copia os resultados e grava o manifesto")
    freeze.add_argument("--version", required=True)
    freeze.add_argument("--commit", required=True, help="commit que gerou os resultados")
    freeze.add_argument("--files", nargs="+", required=True, help="relativos a --results-dir")
    freeze.add_argument("--config", nargs="*", default=[], metavar="CHAVE=VALOR")
    freeze.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    freeze.add_argument("--baselines-dir", type=Path, default=BASELINES_DIR)

    verify = sub.add_parser("verify", help="confere os hashes do manifesto")
    verify.add_argument("--version", required=True)
    verify.add_argument("--baselines-dir", type=Path, default=BASELINES_DIR)

    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            manifest = freeze_baseline(
                args.results_dir,
                args.baselines_dir,
                args.version,
                args.commit,
                _parse_config(args.config),
                args.files,
            )
            print(
                f"{manifest.version} congelada em {args.baselines_dir / manifest.version} "
                f"({len(manifest.files)} arquivos)"
            )
            return 0

        problems = verify_baseline(args.baselines_dir, args.version)
    except (FileExistsError, FileNotFoundError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    if problems:
        print(f"{args.version} divergente do manifesto:")
        for problem in problems:
            print(f"  {problem}")
        return 1
    count = len(load_baseline(args.baselines_dir, args.version).files)
    print(f"{args.version} íntegra ({count} arquivos)")
    return 0


if __name__ == "__main__":
    # Mensagens com acento saem legíveis no Git Bash e em pipes no Windows.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())

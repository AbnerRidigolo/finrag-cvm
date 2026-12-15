"""Perfis do compose que sobem sem chave e sem .env (INF-01, NFR-01).

Os testes leem o docker-compose.yml da raiz. A variável FINRAG_COMPOSE_FILE aponta para
outro arquivo, o que permite validar uma proposta antes de aplicá-la.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = Path(os.environ.get("FINRAG_COMPOSE_FILE", ROOT / "docker-compose.yml"))
COMPOSE = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))
ENTRYPOINT = ROOT / "scripts" / "entrypoint.sh"


def test_perfis_dos_servicos():
    perfis = {nome: set(s.get("profiles", [])) for nome, s in COMPOSE["services"].items()}
    assert perfis["api"] == {"core", "obs", "full"}
    assert perfis["prometheus"] == {"obs", "full"} and perfis["grafana"] == {"obs", "full"}
    assert perfis["neo4j"] == {"full"}


def test_api_nao_exige_env():
    assert COMPOSE["services"]["api"]["env_file"] == [{"path": ".env", "required": False}]


def test_api_so_depende_do_neo4j_no_perfil_full():
    # depends_on do neo4j com "required: false", para o core subir sem ele
    dep = COMPOSE["services"]["api"]["depends_on"]["neo4j"]
    assert dep["required"] is False


def test_portas_publicadas_so_em_localhost():
    for s in COMPOSE["services"].values():
        for p in s.get("ports", []):
            assert p.startswith("127.0.0.1:")


def test_dockerfile_usa_o_entrypoint():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "scripts/entrypoint.sh" in dockerfile
    cmd = [linha for linha in dockerfile.splitlines() if linha.startswith("CMD")]
    assert cmd and "entrypoint.sh" in cmd[-1]


def test_entrypoint_e_posix_com_lf():
    conteudo = ENTRYPOINT.read_bytes()
    assert b"\r\n" not in conteudo, "entrypoint.sh precisa de LF (ver .gitattributes)"
    linhas = conteudo.decode("utf-8").splitlines()
    assert linhas[0] == "#!/bin/sh"
    assert "set -e" in linhas


SH = shutil.which("sh")


def _roda_entrypoint(tmp_path: Path, chroma: Path) -> list[str]:
    """Roda o entrypoint com python e uvicorn falsos que só registram a chamada."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "chamadas.log"
    for prog in ("python", "uvicorn"):
        stub = bin_dir / prog
        stub.write_bytes(f'#!/bin/sh\necho "{prog} $*" >> "$LOG"\n'.encode())
        stub.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "LOG": str(log),
        "CHROMA_PATH": str(chroma),
    }
    script = ENTRYPOINT.read_bytes().decode("utf-8")
    subprocess.run([SH, "-c", script], env=env, check=True, cwd=tmp_path)
    return log.read_text(encoding="utf-8").splitlines()


@pytest.mark.skipif(SH is None, reason="sem shell POSIX")
def test_entrypoint_indexa_quando_o_chroma_esta_vazio(tmp_path):
    chroma = tmp_path / "chroma"
    chroma.mkdir()
    chamadas = _roda_entrypoint(tmp_path, chroma)
    assert chamadas == [
        "python -m finrag.pipeline index data/sample/docs",
        "uvicorn finrag.api:app --host 0.0.0.0 --port 8000",
    ]


@pytest.mark.skipif(SH is None, reason="sem shell POSIX")
def test_entrypoint_indexa_quando_o_chroma_nao_existe(tmp_path):
    chamadas = _roda_entrypoint(tmp_path, tmp_path / "nao-existe")
    assert chamadas[0] == "python -m finrag.pipeline index data/sample/docs"


@pytest.mark.skipif(SH is None, reason="sem shell POSIX")
def test_entrypoint_nao_reindexa_um_chroma_existente(tmp_path):
    chroma = tmp_path / "chroma"
    chroma.mkdir()
    (chroma / "chroma.sqlite3").write_bytes(b"x")
    chamadas = _roda_entrypoint(tmp_path, chroma)
    assert chamadas == ["uvicorn finrag.api:app --host 0.0.0.0 --port 8000"]

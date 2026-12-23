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


DADOS = {
    "airflow-volumes",
    "seaweedfs",
    "postgres",
    "airflow-init",
    "airflow-api-server",
    "airflow-scheduler",
    "airflow-dag-processor",
}


def test_perfil_data_tem_s3_postgres_e_airflow_e_o_full_contem_o_data():
    """INF-01, DAT-04: o perfil data traz a plataforma; o full é tudo, incluindo ela."""
    for nome in DADOS:
        perfis = set(COMPOSE["services"][nome].get("profiles", []))
        assert perfis == {"data", "full"}, nome


def test_volumes_compartilhados_sao_do_usuario_do_airflow():
    """DAT-09: a api grava o Chroma como root; o Airflow (uid 50000) precisa escrever nele.

    Achado na carga real de 2026-12-16: o índice criado pela api deixou o chroma.sqlite3 de
    root, e a DAG do ouro falhou com "attempt to write a readonly database".
    """
    s = COMPOSE["services"]
    vol = s["airflow-volumes"]
    assert str(vol["user"]) == "0:0"
    comando = " ".join(vol["command"])
    for caminho in ("/opt/finrag/.chroma", "/opt/finrag/data/gold"):
        assert caminho in comando
    assert "50000" in comando
    assert s["airflow-init"]["depends_on"]["airflow-volumes"] == {
        "condition": "service_completed_successfully"
    }


def test_core_nao_depende_de_nada_do_perfil_data():
    """NFR-01: o core sobe sozinho; a API lê o ouro de amostra se o volume do ouro não existe."""
    api = COMPOSE["services"]["api"]
    obrigatorios = {
        nome
        for nome, d in (api.get("depends_on") or {}).items()
        if not isinstance(d, dict) or d.get("required", True)
    }
    assert not obrigatorios & DADOS
    assert "ouro_amostra" in str(api["environment"]["OURO_PATH"])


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


def _roda_entrypoint(
    tmp_path: Path, chroma: Path, extra_env: dict[str, str] | None = None, check: bool = True
) -> list[str]:
    """Roda o entrypoint com python e uvicorn falsos que só registram a chamada.

    Com `FALHA_INDEX=1` no ambiente, o python falso sai com 1, como uma indexação que quebra.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / "chamadas.log"
    corpo = {
        "python": 'echo "python $*" >> "$LOG"\n[ "$FALHA_INDEX" = 1 ] && exit 1\nexit 0\n',
        "uvicorn": 'echo "uvicorn $*" >> "$LOG"\n',
    }
    for prog, cmd in corpo.items():
        stub = bin_dir / prog
        stub.write_bytes(f"#!/bin/sh\n{cmd}".encode())
        stub.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "LOG": str(log),
        "CHROMA_PATH": str(chroma),
        **(extra_env or {}),
    }
    for var in ("EMBEDDING_PROVIDER", "EMBEDDING_MODEL"):
        if extra_env is None or var not in extra_env:
            env.pop(var, None)
    script = ENTRYPOINT.read_bytes().decode("utf-8")
    subprocess.run([SH, "-c", script], env=env, check=check, cwd=tmp_path)
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


INDEX = "python -m finrag.pipeline index data/sample/docs"
UVICORN = "uvicorn finrag.api:app --host 0.0.0.0 --port 8000"
MARCADOR = ".finrag-indexed"
needs_sh = pytest.mark.skipif(SH is None, reason="sem shell POSIX")


@needs_sh
def test_entrypoint_indexa_quando_o_chroma_esta_vazio(tmp_path):
    chroma = tmp_path / "chroma"
    chroma.mkdir()
    assert _roda_entrypoint(tmp_path, chroma) == [INDEX, UVICORN]
    # O marcador registra com que embeddings o índice foi feito (padrões do config.py).
    marcador = (chroma / MARCADOR).read_text(encoding="utf-8").strip()
    assert marcador == "hashing:text-embedding-3-small"


@needs_sh
def test_entrypoint_indexa_quando_o_chroma_nao_existe(tmp_path):
    chamadas = _roda_entrypoint(tmp_path, tmp_path / "nao-existe")
    assert chamadas == [INDEX, UVICORN]


@needs_sh
def test_entrypoint_nao_reindexa_com_marcador_da_mesma_config(tmp_path):
    chroma = tmp_path / "chroma"
    chroma.mkdir()
    (chroma / "chroma.sqlite3").write_bytes(b"x")
    (chroma / MARCADOR).write_text("hashing:text-embedding-3-small\n", encoding="utf-8")
    assert _roda_entrypoint(tmp_path, chroma) == [UVICORN]
    assert (chroma / "chroma.sqlite3").exists()


@needs_sh
def test_entrypoint_reindexa_indice_parcial_sem_marcador(tmp_path):
    # Uma indexação que quebrou no meio deixa o sqlite mas não o marcador.
    chroma = tmp_path / "chroma"
    chroma.mkdir()
    (chroma / "chroma.sqlite3").write_bytes(b"parcial")
    assert _roda_entrypoint(tmp_path, chroma) == [INDEX, UVICORN]
    assert not (chroma / "chroma.sqlite3").exists()
    assert (chroma / MARCADOR).exists()


@needs_sh
def test_entrypoint_reindexa_quando_o_provedor_muda(tmp_path):
    chroma = tmp_path / "chroma"
    chroma.mkdir()
    (chroma / "velho.bin").write_bytes(b"512 dimensoes")
    (chroma / MARCADOR).write_text("hashing:text-embedding-3-small\n", encoding="utf-8")
    env = {"EMBEDDING_PROVIDER": "openai", "EMBEDDING_MODEL": "text-embedding-3-small"}
    assert _roda_entrypoint(tmp_path, chroma, env) == [INDEX, UVICORN]
    assert not (chroma / "velho.bin").exists()
    marcador = (chroma / MARCADOR).read_text(encoding="utf-8").strip()
    assert marcador == "openai:text-embedding-3-small"


@needs_sh
def test_entrypoint_falha_sem_marcador_quando_a_indexacao_quebra(tmp_path):
    chroma = tmp_path / "chroma"
    chroma.mkdir()
    chamadas = _roda_entrypoint(tmp_path, chroma, {"FALHA_INDEX": "1"}, check=False)
    assert chamadas == [INDEX]  # não sobe a API sobre um índice quebrado
    assert not (chroma / MARCADOR).exists()


def test_scheduler_tem_limite_de_memoria():
    """DAT-09: a carga dos documentos derrubou o Docker inteiro por falta de memória.

    As tasks rodam no contêiner do scheduler (LocalExecutor e `airflow dags test` via exec);
    com o limite, o kernel mata a task e o resto do Docker segue de pé. O dbt do ouro tem
    teto próprio no DuckDB (profiles.yml), abaixo deste.
    """
    limite = str(COMPOSE["services"]["airflow-scheduler"]["mem_limit"])
    assert limite == "${AIRFLOW_SCHEDULER_MEM_LIMIT:-6g}"


def test_duckdb_do_ouro_tem_teto_de_memoria():
    perfil = yaml.safe_load(
        (ROOT / "data_platform" / "dbt" / "profiles.yml").read_text(encoding="utf-8")
    )
    data = perfil["finrag_ouro"]["outputs"]["data"]
    assert "DUCKDB_MEMORY_LIMIT" in data["settings"]["memory_limit"]
    assert "'3GB'" in data["settings"]["memory_limit"]


def test_imagem_do_airflow_traz_o_script_de_medicao():
    """DAT-01 a DAT-08: os números da carga são medidos dentro do contêiner do Airflow, que tem
    o S3 e o ouro. Na carga de 2026-12-16 o script não estava na imagem."""
    dockerfile = (ROOT / "data_platform" / "airflow" / "Dockerfile").read_text(encoding="utf-8")
    assert "scripts/medir_dados.py" in dockerfile


def test_api_roda_com_o_uid_do_airflow():
    """DAT-09: a api e o Airflow dividem o volume do Chroma. Como root, a api deixava arquivos
    novos de root depois do chown do airflow-volumes, e a próxima DAG falharia com "attempt to
    write a readonly database". Com o mesmo uid (50000, grupo 0), a ordem de subida não importa.
    """
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "USER 50000:0" in dockerfile
    assert "chown -R 50000:0 /app" in dockerfile

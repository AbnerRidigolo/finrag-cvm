"""Testes do congelamento e da verificação da baseline (NFR-04)."""

import hashlib

import pytest

from finrag.eval.baseline import freeze_baseline, load_baseline, main, verify_baseline

CONFIG = {"embeddings": "text-embedding-3-small", "questions": 43}


def _results(tmp_path):
    results = tmp_path / "results"
    results.mkdir()
    (results / "retrieval.md").write_text("| Hit@1 |\n", encoding="utf-8")
    return results


def _freeze(tmp_path):
    return freeze_baseline(
        _results(tmp_path), tmp_path / "baselines", "v0.3", "5f7b614", CONFIG, ["retrieval.md"]
    )


def test_freeze_copia_arquivos_e_grava_hashes(tmp_path):
    m = _freeze(tmp_path)
    copied = tmp_path / "baselines" / "v0.3" / "retrieval.md"
    assert copied.read_text(encoding="utf-8") == "| Hit@1 |\n"
    assert m.files[0].sha256 == hashlib.sha256(copied.read_bytes()).hexdigest()
    assert m.created_at.utcoffset().total_seconds() == 0
    # LF em qualquer sistema, como o resto de data/eval (.gitattributes).
    assert b"\r" not in (tmp_path / "baselines" / "v0.3" / "manifest.json").read_bytes()
    assert load_baseline(tmp_path / "baselines", "v0.3") == m


def test_freeze_recusa_sobrescrever(tmp_path):
    _freeze(tmp_path)
    copied = tmp_path / "baselines" / "v0.3" / "retrieval.md"
    with pytest.raises(FileExistsError, match="v0.3"):
        freeze_baseline(
            tmp_path / "results", tmp_path / "baselines", "v0.3", "outro", CONFIG, ["retrieval.md"]
        )
    assert load_baseline(tmp_path / "baselines", "v0.3").commit == "5f7b614"
    assert copied.read_text(encoding="utf-8") == "| Hit@1 |\n"


def test_freeze_falha_se_arquivo_ausente(tmp_path):
    results = _results(tmp_path)
    with pytest.raises(FileNotFoundError, match="nao_existe.md"):
        freeze_baseline(
            results,
            tmp_path / "baselines",
            "v0.3",
            "5f7b614",
            CONFIG,
            ["retrieval.md", "nao_existe.md"],
        )
    # Nada pela metade: o diretório da versão nem chega a ser criado.
    assert not (tmp_path / "baselines" / "v0.3").exists()


def test_verify_aponta_arquivo_alterado(tmp_path):
    _freeze(tmp_path)
    assert verify_baseline(tmp_path / "baselines", "v0.3") == []
    copied = tmp_path / "baselines" / "v0.3" / "retrieval.md"
    copied.write_text("| Hit@1 | 0.99 |\n", encoding="utf-8")
    assert verify_baseline(tmp_path / "baselines", "v0.3") == [
        "retrieval.md: hash diferente do manifesto"
    ]


def test_verify_aponta_arquivo_faltando(tmp_path):
    _freeze(tmp_path)
    (tmp_path / "baselines" / "v0.3" / "retrieval.md").unlink()
    assert verify_baseline(tmp_path / "baselines", "v0.3") == ["retrieval.md: arquivo ausente"]


def test_cli_verify_sai_com_1_quando_diverge(tmp_path, capsys):
    results = _results(tmp_path)
    baselines = tmp_path / "baselines"
    common = ["--version", "v0.3", "--baselines-dir", str(baselines)]
    freeze_args = ["freeze", *common, "--commit", "5f7b614", "--results-dir", str(results)]
    freeze_args += ["--files", "retrieval.md", "--config", "questions=43", "generator=gpt-6-luna"]
    assert main(freeze_args) == 0
    assert load_baseline(baselines, "v0.3").config == {"questions": 43, "generator": "gpt-6-luna"}

    assert main(["verify", *common]) == 0
    assert "v0.3 íntegra (1 arquivos)" in capsys.readouterr().out

    (baselines / "v0.3" / "retrieval.md").write_text("alterado\n", encoding="utf-8")
    assert main(["verify", *common]) == 1
    assert "retrieval.md: hash diferente do manifesto" in capsys.readouterr().out


def test_verify_aponta_arquivo_extra(tmp_path):
    _freeze(tmp_path)
    (tmp_path / "baselines" / "v0.3" / "novo.md").write_text("x", encoding="utf-8")
    assert verify_baseline(tmp_path / "baselines", "v0.3") == ["novo.md: arquivo fora do manifesto"]


def test_cli_verify_com_manifesto_corrompido_sem_traceback(tmp_path, capsys):
    _freeze(tmp_path)
    (tmp_path / "baselines" / "v0.3" / "manifest.json").write_text("{", encoding="utf-8")
    code = main(["verify", "--version", "v0.3", "--baselines-dir", str(tmp_path / "baselines")])
    err = capsys.readouterr().err
    assert code == 1
    assert "manifest.json inválido" in err and "Traceback" not in err


def test_config_preserva_zeros_a_esquerda():
    from finrag.eval.baseline import _parse_config

    assert _parse_config(["commit=0123", "n=43"]) == {"commit": "0123", "n": 43}

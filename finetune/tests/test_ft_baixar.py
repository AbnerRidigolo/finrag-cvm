"""Download das fontes do corpus (FT-01), sem rede."""

import base64
import json

import pytest

from finetune.baixar import baixar, decodificar
from finetune.corpus import FONTES


def test_fnet_devolve_o_pdf_em_base64_entre_aspas():
    assert decodificar(b'"' + base64.b64encode(b"%PDF-1.7 x") + b'"') == b"%PDF-1.7 x"


def test_pdf_direto_passa_sem_mudanca():
    assert decodificar(b"%PDF-1.5 y") == b"%PDF-1.5 y"


def test_pagina_de_erro_nao_e_aceita_como_pdf():
    with pytest.raises(ValueError, match="PDF"):
        decodificar(b"<html>Documento removido</html>")


def test_baixa_so_o_que_falta(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"%PDF ja existe")
    pedidos = []

    def buscar(url):
        pedidos.append(url)
        return b"%PDF novo"

    fontes = [{"arquivo": "a.pdf", "url": "u/a"}, {"arquivo": "b.pdf", "url": "u/b"}]
    assert baixar(fontes, tmp_path, buscar, pausa=0) == ["b.pdf"]
    assert pedidos == ["u/b"]
    assert (tmp_path / "a.pdf").read_bytes() == b"%PDF ja existe"


def test_fontes_tem_campos_completos_e_nomes_unicos():
    fontes = json.loads(FONTES.read_text(encoding="utf-8"))
    nomes = [f["arquivo"] for f in fontes]
    assert len(nomes) == len(set(nomes))
    for f in fontes:
        assert set(f) == {"arquivo", "url", "titulo", "assunto", "tipo"}, f
        assert all(f.values()), f
        assert f["url"].startswith(("https://conteudo.cvm.gov.br/", "https://fnet.bmfbovespa"))

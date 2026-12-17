"""Isolamento dos testes do finetune: sem `.env`, sem chave e sem rede (nenhuma chamada paga)."""

import socket

import pytest

from finrag.config import Settings, get_settings


@pytest.fixture(autouse=True)
def sem_rede_nem_chave(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for chave in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "PINECONE_API_KEY"):
        monkeypatch.delenv(chave, raising=False)

    def recusar(*_a, **_k):
        raise RuntimeError("teste do finetune tentou abrir conexão de rede")

    monkeypatch.setattr(socket.socket, "connect", recusar)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()

"""Gera data_platform/config/universo.yaml a partir da carteira do Ibovespa do dia (DAT-02).

Uso: python scripts/build_universo.py --data 2026-12-15 [-n 30]

1. Baixa a carteira do dia do IBOV na B3 (GetPortfolioDay, segmento 2) e grava o JSON como
   veio em data_platform/config/ibov_<data>.json, para provar a origem do recorte.
2. Soma o peso das classes de ação por emissor (os 4 primeiros caracteres do ticker).
3. Resolve o CNPJ do emissor na B3 (GetInitialCompanies) e confere contra o cad_cia_aberta.csv
   da CVM, de onde vêm o código CVM e a razão social. Emissor sem cadastro ativo é pulado.
4. Grava os N maiores emissores em universo.yaml, por peso decrescente.

O universo é um recorte de portfólio, fixado na data de referência. Rodar de novo em outro dia
gera outro arquivo; a mudança entra por commit, com o novo snapshot.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data_platform.common.config import CONFIG_DIR  # noqa: E402
from data_platform.common.http import fetch  # noqa: E402
from data_platform.common.normalize import cnpj_valido, digitos14, read_csv_latin1  # noqa: E402

B3 = "https://sistemaswebb3-listados.b3.com.br"
URL_CARTEIRA = B3 + "/indexProxy/indexCall/GetPortfolioDay/{payload}"
URL_EMPRESAS = B3 + "/listedCompaniesProxy/CompanyCall/GetInitialCompanies/{payload}"
URL_CAD_CIA = "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv"

IPE_CATEGORIAS = ["Fato Relevante", "Comunicado ao Mercado", "Dados Econômico-Financeiros"]
IPE_TIPOS_DADOS_ECONOMICOS = ["Press-release"]


def _payload(d: dict) -> str:
    return base64.b64encode(json.dumps(d, separators=(",", ":")).encode()).decode()


def _json(data: bytes) -> dict:
    """A B3 declara UTF-8 mas às vezes manda latin-1."""
    try:
        return json.loads(data.decode("utf-8"))
    except UnicodeDecodeError:
        return json.loads(data.decode("latin-1"))


def _peso(s: str) -> float:
    return float(s.replace(".", "").replace(",", "."))


def carteira() -> dict:
    payload = {
        "language": "pt-br",
        "pageNumber": 1,
        "pageSize": 120,
        "index": "IBOV",
        "segment": "2",
    }
    return _json(fetch(URL_CARTEIRA.format(payload=_payload(payload))))


def cnpj_do_emissor(prefixo: str) -> str | None:
    payload = {"language": "pt-br", "pageNumber": 1, "pageSize": 50, "company": prefixo}
    resultado = _json(fetch(URL_EMPRESAS.format(payload=_payload(payload))))
    for r in resultado.get("results", []):
        if r.get("issuingCompany") == prefixo and r.get("cnpj"):
            return digitos14(r["cnpj"])
    return None


def emissores(dados: dict) -> list[dict]:
    por_emissor: dict[str, dict] = defaultdict(lambda: {"peso": 0.0, "tickers": []})
    for linha in dados["results"]:
        prefixo = linha["cod"][:4]
        e = por_emissor[prefixo]
        e["peso"] += _peso(linha["part"])
        e["tickers"].append(linha["cod"])
        e["nome_b3"] = linha["asset"]
    lista = [{"prefixo": p, **e} for p, e in por_emissor.items()]
    return sorted(lista, key=lambda e: (-e["peso"], e["prefixo"]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=date.fromisoformat, required=True)
    ap.add_argument("-n", type=int, default=30)
    ap.add_argument("--desde", default="2019-01-01")
    ap.add_argument("--ipe-desde", default="2024-01-01")
    ap.add_argument("--meses-inf-diario", type=int, default=24)
    args = ap.parse_args()

    dados = carteira()
    snapshot = CONFIG_DIR / f"ibov_{args.data.isoformat()}.json"
    snapshot.write_text(json.dumps(dados, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    cad = {
        digitos14(r["CNPJ_CIA"]): r
        for r in read_csv_latin1(fetch(URL_CAD_CIA))
        if r.get("SIT", "").strip().upper() == "ATIVO"
    }

    companhias, pulados = [], []
    for e in emissores(dados):
        if len(companhias) == args.n:
            break
        cnpj = cnpj_do_emissor(e["prefixo"])
        if not cnpj or not cnpj_valido(cnpj) or cnpj not in cad:
            pulados.append(f"{e['prefixo']} ({cnpj or 'sem CNPJ na B3'})")
            continue
        companhias.append(
            {
                "cnpj": cnpj,
                "cd_cvm": int(cad[cnpj]["CD_CVM"]),
                "nome": cad[cnpj]["DENOM_SOCIAL"].strip(),
                "tickers": sorted(e["tickers"]),
                "peso": round(e["peso"], 3),
            }
        )
    if len(companhias) < args.n:
        raise SystemExit(f"só {len(companhias)} emissores resolvidos; pulados: {pulados}")

    linhas = [
        "# Universo da ingestão (DAT-02). Gerado por scripts/build_universo.py; não edite à mão.",
        f"# Origem: carteira do dia do IBOV na B3 em {args.data.isoformat()} ({snapshot.name}),",
        "# peso somado por emissor, CNPJ conferido no cad_cia_aberta.csv da CVM (situação ATIVO).",
        f"# Emissores pulados por falta de cadastro ativo: {', '.join(pulados) or 'nenhum'}.",
        "# ipe.desde: PDFs do IPE só a partir desta data (decisão D3 do plano da Fase 2);",
        "# o índice do IPE na prata cobre desde `desde`.",
        f"data_referencia: {args.data.isoformat()}",
        f"desde: {args.desde}",
        f"inf_diario_meses: {args.meses_inf_diario}",
        "ipe:",
        f"  desde: {args.ipe_desde}",
        f"  categorias: {json.dumps(IPE_CATEGORIAS, ensure_ascii=False)}",
        f"  tipos_dados_economicos: {json.dumps(IPE_TIPOS_DADOS_ECONOMICOS, ensure_ascii=False)}",
        "companhias:",
    ]
    for c in companhias:
        linhas.append(
            f'  - {{cnpj: "{c["cnpj"]}", cd_cvm: {c["cd_cvm"]}, '
            f"nome: {json.dumps(c['nome'], ensure_ascii=False)}, "
            f"tickers: {json.dumps(c['tickers'])}, peso: {c['peso']}}}"
        )
    (CONFIG_DIR / "universo.yaml").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(f"{len(companhias)} companhias; pulados: {pulados or 'nenhum'}")


if __name__ == "__main__":
    main()

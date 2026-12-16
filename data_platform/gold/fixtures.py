"""Prata fictícia gerada do contrato, para testar o ouro sem esperar a ingestão (DAT-06, DAT-10).

Nada aqui é dado real. Os CNPJs começam com 99 e têm dígitos verificadores válidos; os nomes
levam "Exemplo". As demonstrações seguem fórmulas simples, para que os testes possam conferir
os indicadores à mão:

- trimestre `i` vai de 0 (1º trimestre de 2024) a 7 (4º trimestre de 2025);
- receita isolada do trimestre = `base * (10 + i) / 10`, custo = -60%, EBIT = 20%,
  lucro líquido = 10% da receita (no banco: despesa de intermediação -50% e lucro 15%);
- depreciação isolada = `base * (10 + i) / 200`;
- saldos do balanço crescem linearmente com `i` (ver `_balanco`).

Como na CVM, a DRE do ITR traz o acumulado no ano e o trimestre isolado, a DFC traz só o
acumulado no ano, a DFP traz o ano inteiro, e cada documento repete o exercício anterior
(`PENULTIMO`), que o ouro precisa ignorar.

Quatro companhias exercitam os casos do ouro:

1. Industrial: escala MIL, consolidado e individual, DFC pelo método indireto (o caso base);
2. Energia: só individual, DFC pelo método direto (EBITDA nulo, `sem_dfc_indireto`);
3. Banco: plano de contas de instituição financeira (EBITDA nulo, `instituicao_financeira`);
4. Varejo: sem o ITR de 03/2024 (2º trimestre de 2024 nulo, `acumulado_anterior_ausente`).

Uso: `gerar_prata_ficticia(LocalObjectStore(raiz))` grava em `raiz/finrag-prata`, que serve
de `prata_root` para o target `amostra` do dbt.
"""

from __future__ import annotations

import csv
import hashlib
import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow as pa

from data_platform.common.contracts import TabelaContrato, load_contract
from data_platform.common.normalize import cnpj_valido
from data_platform.common.storage import ObjectStore, write_prata

FONTES = ("cvm_companhias", "cvm_fundos", "bcb")
DATA_REF = date(2025, 12, 31)
ANOS = (2024, 2025)
SEEDS_DIR = Path(__file__).resolve().parents[1] / "dbt" / "seeds"
SEED_UNIVERSO = SEEDS_DIR / "universo_tickers.csv"
SEED_FICTICIO = SEEDS_DIR / "universo_ficticio.csv"


def cnpj_ficticio(n: int) -> str:
    """CNPJ fictício `99` + `n` (6 dígitos) + `0001` + dígitos verificadores válidos."""
    base = f"99{n:06d}0001"

    def dv(s: str) -> str:
        pesos = list(range(len(s) - 7, 1, -1)) + list(range(9, 1, -1))
        r = sum(int(a) * p for a, p in zip(s, pesos, strict=True)) % 11
        return "0" if r < 2 else str(11 - r)

    d1 = dv(base)
    cnpj = base + d1 + dv(base + d1)
    assert cnpj_valido(cnpj)
    return cnpj


@dataclass(frozen=True)
class CompanhiaFicticia:
    n: int
    nome: str
    denom_comerc: str
    setor: str
    tickers: tuple[str, ...]
    plano: str  # geral ou financeiro
    base: int  # receita do 1º trimestre de 2024, na escala publicada
    escala: str  # MIL ou UNIDADE
    consolidado: bool
    individual: bool
    dfc: str  # DFC_MI ou DFC_MD
    sem_itr: tuple[date, ...] = ()

    @property
    def cnpj(self) -> str:
        return cnpj_ficticio(self.n)

    @property
    def cd_cvm(self) -> int:
        return 90000 + self.n


COMPANHIAS = (
    CompanhiaFicticia(
        1,
        "COMPANHIA EXEMPLO INDUSTRIAL S.A.",
        "Exemplo Industrial",
        "Máquinas, Equipamentos, Veículos e Peças",
        ("EXPL3", "EXPL4"),
        "geral",
        1000,
        "MIL",
        True,
        True,
        "DFC_MI",
    ),
    CompanhiaFicticia(
        2,
        "EXEMPLO ENERGIA S.A.",
        "Exemplo Energia",
        "Energia Elétrica",
        ("EXEN3",),
        "geral",
        500000,
        "UNIDADE",
        False,
        True,
        "DFC_MD",
    ),
    CompanhiaFicticia(
        3,
        "BANCO EXEMPLO S.A.",
        "Banco Exemplo",
        "Bancos",
        ("BEXP4",),
        "financeiro",
        2000,
        "MIL",
        True,
        True,
        "DFC_MI",
    ),
    CompanhiaFicticia(
        4,
        "EXEMPLO VAREJO S.A.",
        "Exemplo Varejo",
        "Comércio (Atacado e Varejo)",
        ("EXVA3",),
        "geral",
        800,
        "MIL",
        True,
        True,
        "DFC_MI",
        sem_itr=(date(2024, 3, 31),),
    ),
)

# --- Demonstrações ---------------------------------------------------------------------------

D = Decimal


def _indice(fim: date) -> int:
    """Índice do trimestre que termina em `fim` (0 = 1º trimestre de 2024)."""
    return (fim.year - 2024) * 4 + (fim.month - 1) // 3


def _fluxo_isolado(c: CompanhiaFicticia, i: int) -> dict[str, Decimal]:
    r = D(c.base) * (10 + i) / 10
    dep = D(c.base) * (10 + i) / 200
    if c.plano == "financeiro":
        return {"r": r, "c": r * D("-0.5"), "ebit": r * D("0.2"), "ll": r * D("0.15"), "dep": dep}
    return {"r": r, "c": r * D("-0.6"), "ebit": r * D("0.2"), "ll": r * D("0.1"), "dep": dep}


def _fluxo(c: CompanhiaFicticia, ini: date, fim: date) -> dict[str, Decimal]:
    """Soma dos trimestres isolados de `ini` a `fim` (os dois no mesmo ano)."""
    total = dict.fromkeys(("r", "c", "ebit", "ll", "dep"), D(0))
    for i in range(_indice(ini), _indice(fim) + 1):
        for k, v in _fluxo_isolado(c, i).items():
            total[k] += v
    return total


def _dre(c: CompanhiaFicticia, f: dict[str, Decimal]) -> list[tuple[str, str, Decimal]]:
    r, custo, ebit, ll = f["r"], f["c"], f["ebit"], f["ll"]
    if c.plano == "financeiro":
        return [
            ("3.01", "Receitas da Intermediação Financeira", r),
            ("3.02", "Despesas da Intermediação Financeira", custo),
            ("3.03", "Resultado Bruto de Intermediação Financeira", r + custo),
            ("3.04", "Outras Despesas e Receitas Operacionais", ebit - (r + custo)),
            ("3.05", "Resultado antes dos Tributos sobre o Lucro", ebit),
            ("3.06", "Imposto de Renda e Contribuição Social sobre o Lucro", ll - ebit),
            ("3.07", "Lucro ou Prejuízo das Operações Continuadas", ll),
            ("3.09", "Lucro ou Prejuízo Líquido do Período", ll),
        ]
    fin = r * D("-0.05")
    return [
        ("3.01", "Receita de Venda de Bens e/ou Serviços", r),
        ("3.02", "Custo dos Bens e/ou Serviços Vendidos", custo),
        ("3.03", "Resultado Bruto", r + custo),
        ("3.04", "Despesas/Receitas Operacionais", ebit - (r + custo)),
        ("3.05", "Resultado Antes do Resultado Financeiro e dos Tributos", ebit),
        ("3.06", "Resultado Financeiro", fin),
        ("3.07", "Resultado Antes dos Tributos sobre o Lucro", ebit + fin),
        ("3.08", "Imposto de Renda e Contribuição Social sobre o Lucro", ll - (ebit + fin)),
        ("3.09", "Resultado Líquido das Operações Continuadas", ll),
        ("3.11", "Lucro/Prejuízo Consolidado do Período", ll),
    ]


def _dfc(c: CompanhiaFicticia, f: dict[str, Decimal]) -> list[tuple[str, str, Decimal]]:
    r, ll, dep = f["r"], f["ll"], f["dep"]
    if c.dfc == "DFC_MD":
        return [
            ("6.01", "Caixa Líquido Atividades Operacionais", r * D("0.15")),
            ("6.01.01", "Recebimentos de Clientes", r * D("0.95")),
            ("6.01.02", "Pagamentos a Fornecedores e Empregados", r * D("-0.8")),
        ]
    return [
        ("6.01", "Caixa Líquido Atividades Operacionais", ll + dep),
        ("6.01.01", "Caixa Gerado nas Operações", ll + dep),
        ("6.01.01.01", "Lucro Líquido do Período", ll),
        ("6.01.01.02", "Depreciação, Amortização e Exaustão", dep),
    ]


def _balanco(c: CompanhiaFicticia, i: int) -> dict[str, list[tuple[str, str, Decimal]]]:
    b = D(c.base)
    if c.plano == "financeiro":
        caixa, ativos_fin = b * D("0.5"), b * 20 + b * D("0.2") * i
        total = caixa + ativos_fin
        pl, vj = b * 2 + b * D("0.05") * i, b * 2
        return {
            "BPA": [
                ("1", "Ativo Total", total),
                ("1.01", "Caixa e Equivalentes de Caixa", caixa),
                ("1.02", "Ativos Financeiros", ativos_fin),
            ],
            "BPP": [
                ("2", "Passivo Total", total),
                ("2.01", "Passivos Financeiros ao Valor Justo através do Resultado", vj),
                ("2.02", "Passivos Financeiros ao Custo Amortizado", total - vj - pl),
                ("2.03", "Patrimônio Líquido Consolidado", pl),
            ],
        }
    caixa = b * D("0.3") + b * D("0.005") * i
    aplic = b * D("0.2") + b * D("0.005") * i
    receber = b * D("0.6")
    fornec, emp_cp = b * D("0.4"), b * D("0.8") + b * D("0.01") * i
    emp_lp = b * D("1.5") + b * D("0.02") * i
    pl = b * 5 + b * D("0.1") * i
    passivo_total = fornec + emp_cp + emp_lp + pl
    circulante = caixa + aplic + receber
    return {
        "BPA": [
            ("1", "Ativo Total", passivo_total),
            ("1.01", "Ativo Circulante", circulante),
            ("1.01.01", "Caixa e Equivalentes de Caixa", caixa),
            ("1.01.02", "Aplicações Financeiras", aplic),
            ("1.01.03", "Contas a Receber", receber),
            ("1.02", "Ativo Não Circulante", passivo_total - circulante),
        ],
        "BPP": [
            ("2", "Passivo Total", passivo_total),
            ("2.01", "Passivo Circulante", fornec + emp_cp),
            ("2.01.02", "Fornecedores", fornec),
            ("2.01.04", "Empréstimos e Financiamentos", emp_cp),
            ("2.02", "Passivo Não Circulante", emp_lp),
            ("2.02.01", "Empréstimos e Financiamentos", emp_lp),
            ("2.03", "Patrimônio Líquido Consolidado", pl),
        ],
    }


def _inicio_trimestre(fim: date) -> date:
    return date(fim.year, fim.month - 2, 1)


def _mesmo_dia_ano_anterior(d: date) -> date:
    return date(d.year - 1, d.month, d.day)


def _documentos(c: CompanhiaFicticia) -> list[tuple[str, date]]:
    docs = []
    for ano in ANOS:
        for mes, dia in ((3, 31), (6, 30), (9, 30)):
            dt = date(ano, mes, dia)
            if dt not in c.sem_itr:
                docs.append(("ITR", dt))
        docs.append(("DFP", date(ano, 12, 31)))
    return docs


def _versao(c: CompanhiaFicticia, doc: str, dt_refer: date) -> int:
    # Uma reapresentação: a prata só guarda a última versão (DAT-05).
    return 2 if (c.n, doc, dt_refer) == (1, "ITR", date(2025, 6, 30)) else 1


def _linhas_demonstracao(c: CompanhiaFicticia) -> list[dict]:
    linhas: list[dict] = []
    fator_escala = D(1000) if c.escala == "MIL" else D(1)
    visoes = [v for v, tem in ((True, c.consolidado), (False, c.individual)) if tem]
    for doc, dt_refer in _documentos(c):
        inicio_ano = date(dt_refer.year, 1, 1)
        ant_fim = _mesmo_dia_ano_anterior(dt_refer)
        ant_ini = date(ant_fim.year, 1, 1)
        blocos: list[tuple[str, str, date | None, date, list[tuple[str, str, Decimal]]]] = []
        # DRE: acumulado no ano; no ITR depois do 1º trimestre, também o trimestre isolado.
        blocos.append(
            ("DRE", "ULTIMO", inicio_ano, dt_refer, _dre(c, _fluxo(c, inicio_ano, dt_refer)))
        )
        if doc == "ITR" and dt_refer.month > 3:
            ini = _inicio_trimestre(dt_refer)
            blocos.append(("DRE", "ULTIMO", ini, dt_refer, _dre(c, _fluxo(c, ini, dt_refer))))
        blocos.append(("DRE", "PENULTIMO", ant_ini, ant_fim, _dre(c, _fluxo(c, ant_ini, ant_fim))))
        # DFC: só o acumulado no ano, como no ITR real.
        blocos.append(
            (c.dfc, "ULTIMO", inicio_ano, dt_refer, _dfc(c, _fluxo(c, inicio_ano, dt_refer)))
        )
        blocos.append((c.dfc, "PENULTIMO", ant_ini, ant_fim, _dfc(c, _fluxo(c, ant_ini, ant_fim))))
        # Balanço: saldo no fim do período e, como exercício anterior, o último 31/12.
        dez_anterior = date(dt_refer.year - 1, 12, 31)
        for ordem, fim in (("ULTIMO", dt_refer), ("PENULTIMO", dez_anterior)):
            for dem, contas in _balanco(c, _indice(fim)).items():
                blocos.append((dem, ordem, None, fim, contas))
        versao = _versao(c, doc, dt_refer)
        for consolidado in visoes:
            fator_visao = D(1) if consolidado or not c.consolidado else D("0.8")
            for dem, ordem, ini, fim, contas in blocos:
                for cd_conta, ds_conta, valor in contas:
                    vl = (valor * fator_visao).quantize(D("1e-10"))
                    linhas.append(
                        {
                            "cnpj_cia": c.cnpj,
                            "cd_cvm": c.cd_cvm,
                            "doc": doc,
                            "dt_refer": dt_refer,
                            "versao": versao,
                            "demonstracao": dem,
                            "consolidado": consolidado,
                            "moeda": "REAL",
                            "escala": c.escala,
                            "ordem_exerc": ordem,
                            "dt_ini_exerc": ini,
                            "dt_fim_exerc": fim,
                            "cd_conta": cd_conta,
                            "ds_conta": ds_conta,
                            "vl_conta": vl,
                            "valor": (vl * fator_escala).quantize(D("1e-4")),
                            "conta_fixa": True,
                            "_data_ref": DATA_REF,
                            "_bronze_key": _bronze_cia(doc, dt_refer.year),
                        }
                    )
    return linhas


def _bronze_cia(doc: str, ano: int) -> str:
    return f"cvm_companhias/{DATA_REF.isoformat()}/{doc.lower()}_cia_aberta_{ano}.zip"


def _linhas_documento() -> list[dict]:
    linhas, id_doc = [], 100000
    for c in COMPANHIAS:
        for doc, dt_refer in _documentos(c):
            id_doc += 1
            linhas.append(
                {
                    "cnpj_cia": c.cnpj,
                    "cd_cvm": c.cd_cvm,
                    "denom_cia": c.nome,
                    "doc": doc,
                    "dt_refer": dt_refer,
                    "versao": _versao(c, doc, dt_refer),
                    "id_doc": id_doc,
                    "dt_receb": dt_refer + timedelta(days=80 if doc == "DFP" else 40),
                    "link_doc": f"https://exemplo.invalid/documento/{id_doc}",
                    "_data_ref": DATA_REF,
                    "_bronze_key": _bronze_cia(doc, dt_refer.year),
                }
            )
    return linhas


def _linhas_companhia() -> list[dict]:
    return [
        {
            "cnpj_cia": c.cnpj,
            "cd_cvm": c.cd_cvm,
            "denom_social": c.nome,
            "denom_comerc": c.denom_comerc,
            "setor_ativ": c.setor,
            "situacao": "ATIVO",
            "categ_reg": "Categoria A",
            "controle_acionario": "PRIVADO",
            "_data_ref": DATA_REF,
            "_bronze_key": f"cvm_companhias/{DATA_REF.isoformat()}/cad_cia_aberta.csv",
        }
        for c in COMPANHIAS
    ]


def _linhas_ipe() -> tuple[list[dict], list[dict]]:
    ipe, textos = [], []
    for c in COMPANHIAS:
        for k, (categoria, assunto) in enumerate(
            (
                ("Fato Relevante", "Aquisição de controle de empresa fictícia"),
                ("Comunicado ao Mercado", "Esclarecimento sobre notícia de exemplo"),
            )
        ):
            protocolo = f"99{c.n:03d}{k:03d}"
            num_sequencia = 990000 + c.n * 10 + k
            entrega = date(2025, 11, 3 + 7 * k + c.n)
            bronze = f"cvm_companhias/{DATA_REF.isoformat()}/ipe_cia_aberta_2025.zip"
            ipe.append(
                {
                    "cnpj_cia": c.cnpj,
                    "nome_cia": c.nome,
                    "cd_cvm": c.cd_cvm,
                    "data_referencia": entrega,
                    "categoria": categoria,
                    "tipo": None,
                    "especie": None,
                    "assunto": assunto,
                    "data_entrega": entrega,
                    "tipo_apresentacao": "AP - Apresentação",
                    "protocolo_entrega": protocolo,
                    "versao": 1,
                    "link_download": f"https://exemplo.invalid/ipe?numSequencia={num_sequencia}",
                    "num_sequencia": num_sequencia,
                    "_data_ref": DATA_REF,
                    "_bronze_key": bronze,
                }
            )
            escaneado = k == 1 and c.n == 2
            texto = None if escaneado else f"{c.denom_comerc}: {assunto}. Documento fictício."
            textos.append(
                {
                    "num_sequencia": num_sequencia,
                    "protocolo_entrega": protocolo,
                    "versao": 1,
                    "cnpj_cia": c.cnpj,
                    "nome_cia": c.nome,
                    "categoria": categoria,
                    "tipo": None,
                    "assunto": assunto,
                    "data_entrega": entrega,
                    "sha256": hashlib.sha256(protocolo.encode()).hexdigest(),
                    "formato": "pdf",
                    "paginas": 1,
                    "texto": texto,
                    "status": "sem_texto" if escaneado else "ok",
                    "_data_ref": DATA_REF,
                    "_bronze_key": f"cvm_companhias/{DATA_REF}/ipe/{num_sequencia}_v1.pdf",
                }
            )
    return ipe, textos


# --- Fundos ----------------------------------------------------------------------------------

ADMIN = ("Administradora Exemplo DTVM S.A.", cnpj_ficticio(201))
GESTORA = ("Gestora Exemplo Ltda.", cnpj_ficticio(202))
AUDITOR = ("Auditoria Exemplo S.S.", cnpj_ficticio(203))
CUSTODIANTE = ("Custodiante Exemplo S.A.", cnpj_ficticio(204))


@dataclass(frozen=True)
class FundoFicticio:
    n: int
    nome: str
    classificacao: str
    indicador: str
    gestor_pf: bool
    classe_propria: bool  # CNPJ da classe diferente do CNPJ do fundo
    subclasse: str | None

    @property
    def cnpj(self) -> str:
        return cnpj_ficticio(100 + self.n)

    @property
    def cnpj_classe(self) -> str:
        return cnpj_ficticio(110 + self.n) if self.classe_propria else self.cnpj


FUNDOS = (
    FundoFicticio(1, "FUNDO EXEMPLO RENDA FIXA FIF", "Renda Fixa", "CDI", False, False, None),
    FundoFicticio(2, "FUNDO EXEMPLO AÇÕES FIF", "Ações", "Ibovespa", True, True, None),
    FundoFicticio(
        3, "FUNDO EXEMPLO MULTIMERCADO FIF", "Multimercado", "CDI", False, True, "990301"
    ),
)


def dias_uteis(fim: date, n: int) -> list[date]:
    """Os `n` dias de semana que terminam em `fim`, em ordem crescente (sem feriados)."""
    dias, d = [], fim
    while len(dias) < n:
        if d.weekday() < 5:
            dias.append(d)
        d -= timedelta(days=1)
    return sorted(dias)


DIAS = dias_uteis(DATA_REF, 60)


def _gestor(f: FundoFicticio) -> tuple[str, str | None, str | None]:
    # NFR-08: gestor pessoa física fica sem documento e sem nome.
    return ("PF", None, None) if f.gestor_pf else ("PJ", GESTORA[1], GESTORA[0])


def _linhas_fundos(rng: random.Random) -> dict[str, list[dict]]:
    bronze_reg = f"cvm_fundos/{DATA_REF.isoformat()}/registro_fundo_classe.zip"
    bronze_cad = f"cvm_fundos/{DATA_REF.isoformat()}/cad_fi.csv"
    inf: list[dict] = []
    pl_final: dict[int, Decimal] = {}
    for f in FUNDOS:
        cota = D(1) + D(rng.randint(0, 5000)) / 1000
        cotas = D(rng.randint(1_000_000, 5_000_000))
        cotistas = rng.randint(100, 5000)
        for dia in DIAS:
            cota = (cota * (1 + D(str(round(rng.gauss(0.0004, 0.004), 6))))).quantize(D("1e-12"))
            capt = D(rng.randint(0, 2_000_000)) / 100
            resg = D(rng.randint(0, 2_000_000)) / 100
            cotas += (capt - resg) / cota
            cotistas = max(1, cotistas + rng.randint(-3, 3))
            pl = (cota * cotas).quantize(D("0.01"))
            pl_final[f.n] = pl
            inf.append(
                {
                    "ano_mes": dia.year * 100 + dia.month,
                    "tp_fundo_classe": "CLASSES - FIF",
                    "cnpj_fundo_classe": f.cnpj_classe,
                    "id_subclasse": f.subclasse or "",
                    "dt_comptc": dia,
                    "vl_total": (pl * D("1.01")).quantize(D("0.01")),
                    "vl_quota": cota,
                    "vl_patrim_liq": pl,
                    "captc_dia": capt.quantize(D("0.01")),
                    "resg_dia": resg.quantize(D("0.01")),
                    "nr_cotst": cotistas,
                    "_data_ref": DATA_REF,
                    "_bronze_key": f"cvm_fundos/{DATA_REF.isoformat()}/inf_diario_fi_"
                    f"{dia.year}{dia.month:02d}.zip",
                }
            )
    registro_fundo, registro_classe, registro_subclasse, cad_fi = [], [], [], []
    for f in FUNDOS:
        tipo, cnpj_gestor, gestor = _gestor(f)
        registro_fundo.append(
            {
                "id_registro_fundo": f.n,
                "cnpj_fundo": f.cnpj,
                "cd_cvm": 990000 + f.n,
                "dt_registro": date(2020, 1, 2),
                "dt_constituicao": date(2019, 12, 2),
                "tipo_fundo": "FIF",
                "denominacao_social": f.nome,
                "dt_cancelamento": None,
                "situacao": "Em Funcionamento Normal",
                "dt_adaptacao_rcvm175": date(2025, 6, 30),
                "patrimonio_liquido": pl_final[f.n],
                "dt_patrimonio_liquido": DATA_REF,
                "cnpj_administrador": ADMIN[1],
                "administrador": ADMIN[0],
                "tipo_pessoa_gestor": tipo,
                "cnpj_gestor": cnpj_gestor,
                "gestor": gestor,
                "_data_ref": DATA_REF,
                "_bronze_key": bronze_reg,
            }
        )
        registro_classe.append(
            {
                "id_registro_classe": 10 + f.n,
                "id_registro_fundo": f.n,
                "cnpj_classe": f.cnpj_classe,
                "cd_cvm": 991000 + f.n,
                "dt_registro": date(2025, 6, 30),
                "dt_inicio": date(2025, 7, 1),
                "tipo_classe": "Classe de Investimento Financeiro",
                "denominacao_social": f"CLASSE ÚNICA DO {f.nome}",
                "situacao": "Em Funcionamento Normal",
                "classificacao": f.classificacao,
                "indicador_desempenho": f.indicador,
                "classificacao_anbima": f"{f.classificacao} Livre",
                "forma_condominio": "Aberto",
                "exclusivo": False,
                "publico_alvo": "Geral",
                "patrimonio_liquido": pl_final[f.n],
                "dt_patrimonio_liquido": DATA_REF,
                "cnpj_auditor": AUDITOR[1],
                "auditor": AUDITOR[0],
                "cnpj_custodiante": CUSTODIANTE[1],
                "custodiante": CUSTODIANTE[0],
                "_data_ref": DATA_REF,
                "_bronze_key": bronze_reg,
            }
        )
        if f.subclasse:
            registro_subclasse.append(
                {
                    "id_subclasse": f.subclasse,
                    "id_registro_classe": 10 + f.n,
                    "cd_cvm": 992000 + f.n,
                    "denominacao_social": f"SUBCLASSE A DO {f.nome}",
                    "situacao": "Em Funcionamento Normal",
                    "forma_condominio": "Aberto",
                    "exclusivo": False,
                    "publico_alvo": "Geral",
                    "previdenciario": False,
                    "_data_ref": DATA_REF,
                    "_bronze_key": bronze_reg,
                }
            )
        cad_fi.append(
            {
                "tp_fundo": "FI",
                "cnpj_fundo": f.cnpj,
                "denom_social": f.nome,
                "dt_reg": date(2020, 1, 2),
                "situacao": "EM FUNCIONAMENTO NORMAL",
                "classe": f.classificacao,
                "classe_anbima": f"{f.classificacao} Livre",
                "taxa_adm": D("0.5") + D(f.n) / 10,
                "taxa_perfm": D(20) if f.classificacao != "Renda Fixa" else None,
                "vl_patrim_liq": pl_final[f.n],
                "cnpj_admin": ADMIN[1],
                "admin": ADMIN[0],
                "pf_pj_gestor": tipo,
                "cnpj_gestor": cnpj_gestor,
                "gestor": gestor,
                "_data_ref": DATA_REF,
                "_bronze_key": bronze_cad,
            }
        )
    return {
        "inf_diario": inf,
        "registro_fundo": registro_fundo,
        "registro_classe": registro_classe,
        "registro_subclasse": registro_subclasse,
        "cad_fi": cad_fi,
    }


# --- Banco Central ---------------------------------------------------------------------------

SERIES = (
    (11, "selic", "% a.d.", "diaria"),
    (12, "cdi", "% a.d.", "diaria"),
    (432, "selic_meta", "% a.a.", "diaria"),
    (433, "ipca", "% a.m.", "mensal"),
    (1, "dolar_venda", "R$/US$", "diaria"),
)


def _linhas_sgs(rng: random.Random) -> list[dict]:
    linhas = []
    dolar = D("5.40")
    for codigo, serie, unidade, periodicidade in SERIES:
        datas = sorted({d.replace(day=1) for d in DIAS}) if periodicidade == "mensal" else DIAS
        for d in datas:
            if serie in ("selic", "cdi"):
                valor = D("0.055131") - (D("0.0001") if serie == "cdi" else D(0))
            elif serie == "selic_meta":
                valor = D(15)
            elif serie == "ipca":
                valor = D(rng.randint(10, 60)) / 100
            else:
                dolar = (dolar * (1 + D(str(round(rng.gauss(0, 0.006), 6))))).quantize(D("1e-4"))
                valor = dolar
            linhas.append(
                {
                    "codigo": codigo,
                    "serie": serie,
                    "data": d,
                    "valor": valor.quantize(D("1e-8")),
                    "unidade": unidade,
                    "periodicidade": periodicidade,
                    "_data_ref": DATA_REF,
                    "_bronze_key": f"bcb/{DATA_REF.isoformat()}/sgs_{codigo}.json",
                }
            )
    return linhas


# --- Gravação --------------------------------------------------------------------------------


def _tabela(tabela: TabelaContrato, linhas: Iterable[dict]) -> pa.Table:
    return pa.Table.from_pylist(list(linhas), schema=tabela.schema)


def gerar_prata_ficticia(store: ObjectStore, seed: int = 42) -> dict[str, int]:
    """Grava Parquets fictícios em todas as tabelas do contrato. Devolve linhas por tabela.

    A mesma `seed` gera os mesmos bytes (DAT-03). A seed só muda os fundos e o câmbio; as
    demonstrações seguem fórmulas fixas para os testes poderem conferir os valores à mão.
    """
    rng = random.Random(seed)
    contagem: dict[str, int] = {}

    def gravar(fonte: str, nome: str, linhas: list[dict]) -> None:
        tabela = load_contract(fonte).tabela(nome)
        if tabela.particao:
            grupos: dict[object, list[dict]] = {}
            for linha in linhas:
                grupos.setdefault(linha[tabela.particao], []).append(linha)
            for valor in sorted(grupos):
                write_prata(
                    store, tabela, _tabela(tabela, grupos[valor]), **{tabela.particao: valor}
                )
        else:
            write_prata(store, tabela, _tabela(tabela, linhas))
        contagem[f"{fonte}.{nome}"] = len(linhas)

    demonstracoes = [linha for c in COMPANHIAS for linha in _linhas_demonstracao(c)]
    ipe, ipe_texto = _linhas_ipe()
    gravar("cvm_companhias", "documento", _linhas_documento())
    gravar("cvm_companhias", "demonstracao", demonstracoes)
    gravar("cvm_companhias", "ipe", ipe)
    gravar("cvm_companhias", "ipe_texto", ipe_texto)
    gravar("cvm_companhias", "companhia", _linhas_companhia())
    for nome, linhas in _linhas_fundos(rng).items():
        gravar("cvm_fundos", nome, linhas)
    gravar("bcb", "sgs", _linhas_sgs(rng))
    return contagem


def escrever_seeds_universo() -> None:
    """Regrava os seeds de tickers: o universo real (de `universo.yaml`) e o fictício.

    Rode `python -m data_platform.gold.fixtures` depois de mudar `universo.yaml`; um teste
    confere que o seed está em dia.
    """
    from data_platform.common.config import load_universo

    def escrever(path: Path, linhas: Iterable[tuple[str, str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["cnpj", "tickers"])
            w.writerows(linhas)

    escrever(SEED_UNIVERSO, ((c.cnpj, " ".join(c.tickers)) for c in load_universo().companhias))
    escrever(SEED_FICTICIO, ((c.cnpj, " ".join(c.tickers)) for c in COMPANHIAS))


if __name__ == "__main__":
    escrever_seeds_universo()

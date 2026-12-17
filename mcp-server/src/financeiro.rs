//! Ferramenta `consultar_financeiro`: companhias, indicadores e demonstrações do ouro (MCP-03).
//!
//! O agente escolhe uma das três consultas prontas e preenche os filtros. Todo valor entra como
//! parâmetro do comando preparado.

use chrono::NaiveDate;
use duckdb::{Connection, OptionalExt, Row, params};
use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

use crate::{
    entrada::{ErroFerramenta, Janela, Pagina},
    ouro::{Ouro, data_version},
};

/// Colunas de `Companhia::da_linha`, na ordem.
macro_rules! colunas_companhia {
    () => {
        "cnpj_cia, cd_cvm, nome, denom_comerc, setor, situacao, \
         instituicao_financeira, coalesce(array_to_string(tickers, ' '), '')"
    };
}

const SQL_TOTAL_COMPANHIAS: &str = "SELECT count(*)::UINTEGER FROM dim_companhia";

const SQL_COMPANHIAS: &str = concat!(
    "SELECT ",
    colunas_companhia!(),
    " FROM dim_companhia ORDER BY nome, cnpj_cia LIMIT $1 OFFSET $2"
);

const SQL_COMPANHIA: &str = concat!(
    "SELECT ",
    colunas_companhia!(),
    " FROM dim_companhia
      WHERE cnpj_cia = $1 OR cd_cvm = TRY_CAST($1 AS INTEGER) OR list_contains(tickers, $1)
      ORDER BY cnpj_cia LIMIT 1"
);

// contains, e não LIKE: o texto do agente não pode trazer curingas.
const SQL_SUGESTOES: &str = concat!(
    "SELECT ",
    colunas_companhia!(),
    " FROM dim_companhia
      WHERE contains(lower(strip_accents(nome)), lower(strip_accents($1)))
         OR contains(lower(strip_accents(coalesce(denom_comerc, ''))), lower(strip_accents($1)))
      ORDER BY nome LIMIT 5"
);

const SQL_TOTAL_INDICADORES: &str = "
    SELECT count(*)::UINTEGER FROM fato_indicador_trimestral
    WHERE cnpj_cia = $1
      AND ($2::DATE IS NULL OR trimestre >= $2::DATE)
      AND ($3::DATE IS NULL OR trimestre <= $3::DATE)";

const SQL_INDICADORES: &str = "
    SELECT trimestre, receita::DOUBLE, custo::DOUBLE, ebit::DOUBLE,
           depreciacao_amortizacao::DOUBLE, ebitda::DOUBLE, lucro_liquido::DOUBLE,
           margem_bruta, margem_ebitda, margem_liquida, pl::DOUBLE, divida_bruta::DOUBLE,
           caixa::DOUBLE, divida_liquida::DOUBLE, roe, coalesce(motivo_nulo, '')
    FROM fato_indicador_trimestral
    WHERE cnpj_cia = $1
      AND ($2::DATE IS NULL OR trimestre >= $2::DATE)
      AND ($3::DATE IS NULL OR trimestre <= $3::DATE)
    ORDER BY trimestre DESC LIMIT $4 OFFSET $5";

const SQL_COBERTURA_INDICADORES: &str = "
    SELECT min(trimestre), max(trimestre) FROM fato_indicador_trimestral WHERE cnpj_cia = ?";

const SQL_TOTAL_CONTAS: &str = "
    SELECT count(*)::UINTEGER FROM fato_demonstracao
    WHERE cnpj_cia = $1 AND demonstracao = $2
      AND ($3::DATE IS NULL OR dt_refer >= $3::DATE)
      AND ($4::DATE IS NULL OR dt_refer <= $4::DATE)
      AND ($5::VARCHAR IS NULL OR cd_conta = $5 OR starts_with(cd_conta, $5 || '.'))
      AND ($6::BOOLEAN OR ordem_exerc = 'ULTIMO')";

const SQL_CONTAS: &str = "
    SELECT doc, dt_refer, consolidado, ordem_exerc, dt_ini_exerc, dt_fim_exerc,
           date_diff('month', dt_ini_exerc, dt_fim_exerc + INTERVAL 1 DAY)::BIGINT,
           cd_conta, ds_conta, valor::DOUBLE
    FROM fato_demonstracao
    WHERE cnpj_cia = $1 AND demonstracao = $2
      AND ($3::DATE IS NULL OR dt_refer >= $3::DATE)
      AND ($4::DATE IS NULL OR dt_refer <= $4::DATE)
      AND ($5::VARCHAR IS NULL OR cd_conta = $5 OR starts_with(cd_conta, $5 || '.'))
      AND ($6::BOOLEAN OR ordem_exerc = 'ULTIMO')
    ORDER BY dt_refer DESC, doc, ordem_exerc DESC, dt_ini_exerc, dt_fim_exerc, cd_conta
    LIMIT $7 OFFSET $8";

const SQL_COBERTURA_DEMONSTRACOES: &str = "
    SELECT demonstracao, min(dt_refer), max(dt_refer) FROM fato_demonstracao
    WHERE cnpj_cia = ? GROUP BY demonstracao ORDER BY demonstracao";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum Consulta {
    /// Lista as companhias disponíveis, com CNPJ, código CVM e tickers.
    Companhias,
    /// Receita, EBITDA, lucro, margens, dívida líquida e ROE por trimestre.
    Indicadores,
    /// Contas de uma demonstração, como publicadas na DFP ou no ITR.
    Demonstracao,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, JsonSchema)]
#[allow(non_camel_case_types, clippy::upper_case_acronyms)]
pub enum Demonstracao {
    /// Balanço patrimonial, ativo.
    BPA,
    /// Balanço patrimonial, passivo e patrimônio líquido.
    BPP,
    /// Demonstração do resultado.
    DRE,
    /// Demonstração do resultado abrangente.
    DRA,
    /// Fluxo de caixa, método direto.
    DFC_MD,
    /// Fluxo de caixa, método indireto.
    DFC_MI,
    /// Demonstração do valor adicionado.
    DVA,
}

impl Demonstracao {
    fn sigla(self) -> &'static str {
        match self {
            Self::BPA => "BPA",
            Self::BPP => "BPP",
            Self::DRE => "DRE",
            Self::DRA => "DRA",
            Self::DFC_MD => "DFC_MD",
            Self::DFC_MI => "DFC_MI",
            Self::DVA => "DVA",
        }
    }
}

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct FinanceiroParams {
    /// Qual consulta fazer.
    pub consulta: Consulta,
    /// Ticker (PETR4), CNPJ ou código CVM. Obrigatório em indicadores e demonstracao.
    pub companhia: Option<String>,
    /// Primeira data de referência (fim de trimestre), incluída, no formato AAAA-MM-DD.
    #[schemars(extend("format" = "date"))]
    pub inicio: Option<String>,
    /// Última data de referência (fim de trimestre), incluída, no formato AAAA-MM-DD.
    #[schemars(extend("format" = "date"))]
    pub fim: Option<String>,
    /// Qual demonstração. Obrigatório em demonstracao, e só vale nela.
    pub demonstracao: Option<Demonstracao>,
    /// Código da conta, como 3.01. Traz a conta e as filhas dela. Só vale em demonstracao.
    pub conta: Option<String>,
    /// Com true, inclui a coluna do exercício anterior (PENULTIMO). Só vale em demonstracao.
    pub comparativo: Option<bool>,
    /// Máximo de linhas na resposta. Padrão 50.
    #[schemars(range(min = 1, max = 500))]
    pub limite: Option<u32>,
    /// Quantas linhas pular. Use o proximo_deslocamento da resposta anterior.
    pub deslocamento: Option<u32>,
}

#[derive(Debug, Serialize, JsonSchema)]
pub struct Companhia {
    pub cnpj: String,
    pub cd_cvm: i32,
    pub nome: String,
    pub nome_comercial: Option<String>,
    pub setor: Option<String>,
    pub situacao: Option<String>,
    /// Bancos não têm EBITDA nem dívida líquida nos indicadores.
    pub instituicao_financeira: bool,
    pub tickers: Vec<String>,
}

impl Companhia {
    fn da_linha(l: &Row<'_>) -> duckdb::Result<Self> {
        Ok(Self {
            cnpj: l.get(0)?,
            cd_cvm: l.get(1)?,
            nome: l.get(2)?,
            nome_comercial: l.get(3)?,
            setor: l.get(4)?,
            situacao: l.get(5)?,
            instituicao_financeira: l.get(6)?,
            tickers: separar(&l.get::<_, String>(7)?, ' '),
        })
    }
}

/// Indicadores de um trimestre isolado. Dinheiro em reais; margens e ROE em fração (0,25 = 25%).
#[derive(Debug, Serialize, JsonSchema)]
pub struct Indicador {
    /// Último dia do trimestre.
    pub trimestre: String,
    pub receita: Option<f64>,
    pub custo: Option<f64>,
    pub ebit: Option<f64>,
    pub depreciacao_amortizacao: Option<f64>,
    pub ebitda: Option<f64>,
    pub lucro_liquido: Option<f64>,
    pub margem_bruta: Option<f64>,
    pub margem_ebitda: Option<f64>,
    pub margem_liquida: Option<f64>,
    pub pl: Option<f64>,
    pub divida_bruta: Option<f64>,
    pub caixa: Option<f64>,
    pub divida_liquida: Option<f64>,
    /// Lucro dos últimos 4 trimestres sobre a média do patrimônio líquido.
    pub roe: Option<f64>,
    /// Por que há indicadores nulos neste trimestre. Nulo não é zero.
    pub motivo_nulo: Vec<String>,
}

impl Indicador {
    fn da_linha(l: &Row<'_>) -> duckdb::Result<Self> {
        Ok(Self {
            trimestre: l.get::<_, NaiveDate>(0)?.to_string(),
            receita: l.get(1)?,
            custo: l.get(2)?,
            ebit: l.get(3)?,
            depreciacao_amortizacao: l.get(4)?,
            ebitda: l.get(5)?,
            lucro_liquido: l.get(6)?,
            margem_bruta: l.get(7)?,
            margem_ebitda: l.get(8)?,
            margem_liquida: l.get(9)?,
            pl: l.get(10)?,
            divida_bruta: l.get(11)?,
            caixa: l.get(12)?,
            divida_liquida: l.get(13)?,
            roe: l.get(14)?,
            motivo_nulo: separar(&l.get::<_, String>(15)?, ';'),
        })
    }
}

#[derive(Debug, Serialize, JsonSchema)]
pub struct Conta {
    /// DFP (anual) ou ITR (trimestral).
    pub documento: String,
    pub data_referencia: String,
    pub consolidado: bool,
    /// ULTIMO é o exercício do documento; PENULTIMO, o anterior, para comparação.
    pub exercicio: String,
    /// Começo do período. Ausente nas contas de saldo (BPA e BPP).
    pub inicio: Option<String>,
    pub fim: String,
    /// Meses do período. No ITR, a mesma conta aparece com 3 (trimestre isolado) e com 6 ou 9
    /// (acumulado do ano).
    pub meses: Option<i64>,
    pub conta: String,
    pub descricao: Option<String>,
    /// Em reais, já convertido da escala do documento.
    pub valor: f64,
}

impl Conta {
    fn da_linha(l: &Row<'_>) -> duckdb::Result<Self> {
        Ok(Self {
            documento: l.get(0)?,
            data_referencia: l.get::<_, NaiveDate>(1)?.to_string(),
            consolidado: l.get(2)?,
            exercicio: l.get(3)?,
            inicio: l.get::<_, Option<NaiveDate>>(4)?.map(|d| d.to_string()),
            fim: l.get::<_, NaiveDate>(5)?.to_string(),
            meses: l.get(6)?,
            conta: l.get(7)?,
            descricao: l.get(8)?,
            valor: l.get(9)?,
        })
    }
}

/// Só vem preenchida a lista da consulta pedida: companhias, indicadores ou contas.
#[derive(Debug, Serialize, JsonSchema)]
pub struct FinanceiroSaida {
    pub consulta: Consulta,
    /// A companhia encontrada a partir do identificador pedido.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub companhia: Option<Companhia>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub companhias: Option<Vec<Companhia>>,
    /// Do trimestre mais recente para o mais antigo.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub indicadores: Option<Vec<Indicador>>,
    /// Da data de referência mais recente para a mais antiga.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub contas: Option<Vec<Conta>>,
    /// Quando nada foi encontrado, o que existe para esta companhia.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub aviso: Option<String>,
    /// Linhas que atendem aos filtros, em todas as páginas.
    pub total: u32,
    /// Valor de deslocamento da próxima página; ausente na última.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub proximo_deslocamento: Option<u32>,
    /// Versão dos dados servidos.
    pub data_version: Option<String>,
}

pub fn consultar_financeiro(
    ouro: &Ouro,
    p: FinanceiroParams,
) -> Result<FinanceiroSaida, ErroFerramenta> {
    recusar_filtros_sem_efeito(&p)?;
    let janela = Janela::validar(p.inicio.as_deref(), p.fim.as_deref())?;
    let pagina = Pagina::validar(p.limite, p.deslocamento)?;
    match p.consulta {
        Consulta::Companhias => companhias(&ouro.abrir()?, pagina),
        Consulta::Indicadores => {
            let id = companhia_pedida(&p)?;
            let con = ouro.abrir()?;
            indicadores(&con, localizar(&con, id)?, janela, pagina)
        }
        Consulta::Demonstracao => {
            let id = companhia_pedida(&p)?;
            let filtro = FiltroContas {
                demonstracao: p.demonstracao.ok_or_else(|| {
                    ErroFerramenta::Entrada(
                        "a consulta demonstracao exige o campo demonstracao: BPA, BPP, DRE, DRA, \
                         DFC_MD, DFC_MI ou DVA"
                            .into(),
                    )
                })?,
                conta: p.conta.as_deref().map(codigo_de_conta).transpose()?,
                comparativo: p.comparativo.unwrap_or(false),
            };
            let con = ouro.abrir()?;
            contas(&con, localizar(&con, id)?, &filtro, janela, pagina)
        }
    }
}

struct FiltroContas<'a> {
    demonstracao: Demonstracao,
    conta: Option<&'a str>,
    comparativo: bool,
}

/// Um filtro ignorado em silêncio faria o agente ler a resposta como se estivesse filtrada.
fn recusar_filtros_sem_efeito(p: &FinanceiroParams) -> Result<(), ErroFerramenta> {
    let (nome, so_vale_em) = match p.consulta {
        Consulta::Demonstracao => return Ok(()),
        _ if p.demonstracao.is_some() => ("demonstracao", "demonstracao"),
        _ if p.conta.is_some() => ("conta", "demonstracao"),
        _ if p.comparativo.is_some() => ("comparativo", "demonstracao"),
        Consulta::Indicadores => return Ok(()),
        _ if p.companhia.is_some() => ("companhia", "indicadores ou demonstracao"),
        _ if p.inicio.is_some() => ("inicio", "indicadores ou demonstracao"),
        _ if p.fim.is_some() => ("fim", "indicadores ou demonstracao"),
        Consulta::Companhias => return Ok(()),
    };
    Err(ErroFerramenta::Entrada(format!(
        "o campo {nome} só vale com consulta = {so_vale_em}: tire o campo ou troque a consulta"
    )))
}

fn companhia_pedida(p: &FinanceiroParams) -> Result<&str, ErroFerramenta> {
    p.companhia
        .as_deref()
        .map(str::trim)
        .filter(|c| !c.is_empty())
        .ok_or_else(|| {
            ErroFerramenta::Entrada(
                "falta o campo companhia: informe ticker, CNPJ ou código CVM. A consulta \
                 companhias lista os disponíveis"
                    .into(),
            )
        })
}

fn codigo_de_conta(conta: &str) -> Result<&str, ErroFerramenta> {
    let valido = conta
        .split('.')
        .all(|n| !n.is_empty() && n.bytes().all(|b| b.is_ascii_digit()));
    valido.then_some(conta).ok_or_else(|| {
        ErroFerramenta::Entrada(format!(
            "conta inválida: {conta:?}. Use o código numérico do plano de contas da CVM, como 3 \
             ou 3.01"
        ))
    })
}

fn localizar(con: &Connection, id: &str) -> Result<Companhia, ErroFerramenta> {
    let normalizado: String = id
        .chars()
        .filter(|c| !matches!(c, '.' | '/' | '-') && !c.is_whitespace())
        .collect::<String>()
        .to_uppercase();
    if let Some(c) = con
        .query_row(SQL_COMPANHIA, params![normalizado], Companhia::da_linha)
        .optional()?
    {
        return Ok(c);
    }
    let parecidas = con
        .prepare(SQL_SUGESTOES)?
        .query_map(params![id], Companhia::da_linha)?
        .collect::<duckdb::Result<Vec<_>>>()?;
    let orientacao = if parecidas.is_empty() {
        "Use ticker, CNPJ ou código CVM. A consulta companhias lista os disponíveis".to_string()
    } else {
        let lista: Vec<_> = parecidas
            .iter()
            .map(|c| {
                let id = c.tickers.first().unwrap_or(&c.cnpj);
                format!("{id} ({})", c.nome)
            })
            .collect();
        format!(
            "Nomes parecidos, pelo identificador a usar: {}",
            lista.join(", ")
        )
    };
    Err(ErroFerramenta::Entrada(format!(
        "companhia não encontrada: {id:?}. {orientacao}"
    )))
}

fn companhias(con: &Connection, pagina: Pagina) -> Result<FinanceiroSaida, ErroFerramenta> {
    let total: u32 = con.query_row(SQL_TOTAL_COMPANHIAS, [], |l| l.get(0))?;
    let linhas = con
        .prepare(SQL_COMPANHIAS)?
        .query_map(
            params![pagina.limite, pagina.deslocamento],
            Companhia::da_linha,
        )?
        .collect::<duckdb::Result<Vec<_>>>()?;
    Ok(FinanceiroSaida {
        consulta: Consulta::Companhias,
        companhia: None,
        proximo_deslocamento: pagina.proximo(linhas.len(), total),
        companhias: Some(linhas),
        indicadores: None,
        contas: None,
        aviso: None,
        total,
        data_version: data_version(con)?,
    })
}

fn indicadores(
    con: &Connection,
    cia: Companhia,
    janela: Janela,
    pagina: Pagina,
) -> Result<FinanceiroSaida, ErroFerramenta> {
    let total: u32 = con.query_row(
        SQL_TOTAL_INDICADORES,
        params![cia.cnpj, janela.inicio, janela.fim],
        |l| l.get(0),
    )?;
    let linhas = con
        .prepare(SQL_INDICADORES)?
        .query_map(
            params![
                cia.cnpj,
                janela.inicio,
                janela.fim,
                pagina.limite,
                pagina.deslocamento
            ],
            Indicador::da_linha,
        )?
        .collect::<duckdb::Result<Vec<_>>>()?;
    let aviso = if total == 0 {
        let (de, ate): (Option<NaiveDate>, Option<NaiveDate>) =
            con.query_row(SQL_COBERTURA_INDICADORES, params![cia.cnpj], |l| {
                Ok((l.get(0)?, l.get(1)?))
            })?;
        Some(match de.zip(ate) {
            Some((de, ate)) => {
                format!("Nada na janela pedida. Há indicadores de {de} a {ate}")
            }
            None => "Não há indicadores desta companhia".into(),
        })
    } else {
        None
    };
    Ok(FinanceiroSaida {
        consulta: Consulta::Indicadores,
        companhia: Some(cia),
        companhias: None,
        proximo_deslocamento: pagina.proximo(linhas.len(), total),
        indicadores: Some(linhas),
        contas: None,
        aviso,
        total,
        data_version: data_version(con)?,
    })
}

fn contas(
    con: &Connection,
    cia: Companhia,
    filtro: &FiltroContas<'_>,
    janela: Janela,
    pagina: Pagina,
) -> Result<FinanceiroSaida, ErroFerramenta> {
    let sigla = filtro.demonstracao.sigla();
    let total: u32 = con.query_row(
        SQL_TOTAL_CONTAS,
        params![
            cia.cnpj,
            sigla,
            janela.inicio,
            janela.fim,
            filtro.conta,
            filtro.comparativo
        ],
        |l| l.get(0),
    )?;
    let linhas = con
        .prepare(SQL_CONTAS)?
        .query_map(
            params![
                cia.cnpj,
                sigla,
                janela.inicio,
                janela.fim,
                filtro.conta,
                filtro.comparativo,
                pagina.limite,
                pagina.deslocamento
            ],
            Conta::da_linha,
        )?
        .collect::<duckdb::Result<Vec<_>>>()?;
    let aviso = if total == 0 {
        let existentes = con
            .prepare(SQL_COBERTURA_DEMONSTRACOES)?
            .query_map(params![cia.cnpj], |l| {
                let (sigla, de, ate): (String, NaiveDate, NaiveDate) =
                    (l.get(0)?, l.get(1)?, l.get(2)?);
                Ok(format!("{sigla} ({de} a {ate})"))
            })?
            .collect::<duckdb::Result<Vec<_>>>()?;
        Some(if existentes.is_empty() {
            "Não há demonstrações desta companhia".into()
        } else {
            format!(
                "Nada com estes filtros. Demonstrações desta companhia: {}",
                existentes.join(", ")
            )
        })
    } else {
        None
    };
    Ok(FinanceiroSaida {
        consulta: Consulta::Demonstracao,
        companhia: Some(cia),
        companhias: None,
        indicadores: None,
        proximo_deslocamento: pagina.proximo(linhas.len(), total),
        contas: Some(linhas),
        aviso,
        total,
        data_version: data_version(con)?,
    })
}

fn separar(texto: &str, separador: char) -> Vec<String> {
    texto
        .split(separador)
        .filter(|t| !t.is_empty())
        .map(str::to_string)
        .collect()
}

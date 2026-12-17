//! Ferramenta `serie_macro`: séries do SGS do Banco Central, direto do ouro (MCP-03).

use chrono::NaiveDate;
use duckdb::{Connection, OptionalExt, params};
use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

use crate::{
    entrada::{ErroFerramenta, Janela, Pagina},
    ouro::{Ouro, data_version},
};

const SQL_SERIE: &str = "
    SELECT codigo, unidade, periodicidade, min(data), max(data)
    FROM fato_macro WHERE serie = ? GROUP BY ALL";

const SQL_DISPONIVEIS: &str = "SELECT DISTINCT serie FROM fato_macro ORDER BY serie";

const SQL_TOTAL: &str = "
    SELECT count(*)::UINTEGER FROM fato_macro
    WHERE serie = $1
      AND ($2::DATE IS NULL OR data >= $2::DATE)
      AND ($3::DATE IS NULL OR data <= $3::DATE)";

const SQL_PONTOS: &str = "
    SELECT data, valor::DOUBLE FROM fato_macro
    WHERE serie = $1
      AND ($2::DATE IS NULL OR data >= $2::DATE)
      AND ($3::DATE IS NULL OR data <= $3::DATE)
    ORDER BY data DESC LIMIT $4 OFFSET $5";

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct SerieMacroParams {
    /// Nome da série: cdi, selic (taxa diária), selic_meta (% ao ano), ipca (% ao mês) ou
    /// dolar_venda (R$ por US$).
    pub serie: String,
    /// Primeira data, incluída, no formato AAAA-MM-DD. Sem ela, desde o começo da série.
    #[schemars(extend("format" = "date"))]
    pub inicio: Option<String>,
    /// Última data, incluída, no formato AAAA-MM-DD. Sem ela, até o fim da série.
    #[schemars(extend("format" = "date"))]
    pub fim: Option<String>,
    /// Máximo de pontos na resposta. Padrão 50. Com 1, vem só o valor mais recente.
    #[schemars(range(min = 1, max = 500))]
    pub limite: Option<u32>,
    /// Quantos pontos pular. Use o proximo_deslocamento da resposta anterior.
    pub deslocamento: Option<u32>,
}

#[derive(Debug, Serialize, JsonSchema)]
pub struct Ponto {
    /// AAAA-MM-DD. Nas séries mensais, é o primeiro dia do mês de referência.
    pub data: String,
    pub valor: f64,
}

#[derive(Debug, Serialize, JsonSchema)]
pub struct SerieMacroSaida {
    pub serie: String,
    /// Código da série no SGS do Banco Central.
    pub codigo: i32,
    pub unidade: String,
    pub periodicidade: String,
    /// Primeira data que o servidor tem desta série, fora da janela pedida.
    pub cobertura_inicio: String,
    /// Última data que o servidor tem desta série, fora da janela pedida.
    pub cobertura_fim: String,
    /// Do mais recente para o mais antigo.
    pub pontos: Vec<Ponto>,
    /// Pontos na janela pedida, em todas as páginas.
    pub total: u32,
    /// Valor de deslocamento da próxima página; ausente na última.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub proximo_deslocamento: Option<u32>,
    /// Versão dos dados servidos.
    pub data_version: Option<String>,
}

pub fn serie_macro(ouro: &Ouro, p: SerieMacroParams) -> Result<SerieMacroSaida, ErroFerramenta> {
    let janela = Janela::validar(p.inicio.as_deref(), p.fim.as_deref())?;
    let pagina = Pagina::validar(p.limite, p.deslocamento)?;
    let serie = p.serie.trim().to_lowercase();
    let con = ouro.abrir()?;

    let cabecalho = con
        .query_row(SQL_SERIE, params![serie], |l| {
            Ok((
                l.get::<_, i32>(0)?,
                l.get::<_, String>(1)?,
                l.get::<_, String>(2)?,
                l.get::<_, NaiveDate>(3)?,
                l.get::<_, NaiveDate>(4)?,
            ))
        })
        .optional()?;
    let Some((codigo, unidade, periodicidade, de, ate)) = cabecalho else {
        return Err(ErroFerramenta::Entrada(format!(
            "a série {serie:?} não existe. Séries disponíveis: {}",
            disponiveis(&con)?.join(", ")
        )));
    };

    let total: u32 = con.query_row(SQL_TOTAL, params![serie, janela.inicio, janela.fim], |l| {
        l.get(0)
    })?;
    let pontos = con
        .prepare(SQL_PONTOS)?
        .query_map(
            params![
                serie,
                janela.inicio,
                janela.fim,
                pagina.limite,
                pagina.deslocamento
            ],
            |l| {
                Ok(Ponto {
                    data: l.get::<_, NaiveDate>(0)?.to_string(),
                    valor: l.get(1)?,
                })
            },
        )?
        .collect::<duckdb::Result<Vec<_>>>()?;

    Ok(SerieMacroSaida {
        serie,
        codigo,
        unidade,
        periodicidade,
        cobertura_inicio: de.to_string(),
        cobertura_fim: ate.to_string(),
        proximo_deslocamento: pagina.proximo(pontos.len(), total),
        pontos,
        total,
        data_version: data_version(&con)?,
    })
}

fn disponiveis(con: &Connection) -> duckdb::Result<Vec<String>> {
    con.prepare(SQL_DISPONIVEIS)?
        .query_map([], |l| l.get(0))?
        .collect()
}

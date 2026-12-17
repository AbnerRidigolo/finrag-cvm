//! Leitura e validação dos argumentos. Todo erro diz o campo, o que veio e o que serve (MCP-05).

use chrono::NaiveDate;
use serde::de::DeserializeOwned;
use serde_json::{Map, Value};

use crate::ouro::ErroOuro;

pub const LIMITE_PADRAO: u32 = 50;
pub const LIMITE_MAXIMO: u32 = 500;

#[derive(Debug, thiserror::Error)]
pub enum ErroFerramenta {
    /// O agente consegue corrigir a chamada a partir da mensagem.
    #[error("{0}")]
    Entrada(String),
    /// Falha do servidor. A mensagem completa vai só para o log.
    #[error(transparent)]
    Ouro(#[from] ErroOuro),
}

impl From<duckdb::Error> for ErroFerramenta {
    fn from(e: duckdb::Error) -> Self {
        Self::Ouro(e.into())
    }
}

/// Desserializa os argumentos, com o nome do campo na mensagem de erro.
pub fn ler<T: DeserializeOwned>(args: Map<String, Value>) -> Result<T, ErroFerramenta> {
    serde_path_to_error::deserialize(Value::Object(args)).map_err(|e| {
        let campo = e.path().to_string();
        let motivo = e.into_inner();
        ErroFerramenta::Entrada(if campo == "." {
            format!("argumentos inválidos: {motivo}")
        } else {
            format!("argumento {campo} inválido: {motivo}")
        })
    })
}

/// Janela de datas, com os dois extremos incluídos. Um extremo ausente não limita.
#[derive(Debug, Clone, Copy)]
pub struct Janela {
    pub inicio: Option<NaiveDate>,
    pub fim: Option<NaiveDate>,
}

impl Janela {
    pub fn validar(inicio: Option<&str>, fim: Option<&str>) -> Result<Self, ErroFerramenta> {
        let janela = Self {
            inicio: inicio.map(|v| data("inicio", v)).transpose()?,
            fim: fim.map(|v| data("fim", v)).transpose()?,
        };
        match (janela.inicio, janela.fim) {
            (Some(i), Some(f)) if i > f => Err(ErroFerramenta::Entrada(format!(
                "inicio ({i}) é depois de fim ({f}): troque as datas"
            ))),
            _ => Ok(janela),
        }
    }
}

fn data(campo: &str, valor: &str) -> Result<NaiveDate, ErroFerramenta> {
    NaiveDate::parse_from_str(valor, "%Y-%m-%d")
        .ok()
        // O chrono aceita 2025-1-1; a volta para texto garante o formato pedido.
        .filter(|d| d.to_string() == valor)
        .ok_or_else(|| {
            ErroFerramenta::Entrada(format!(
                "{campo} inválido: {valor:?}. Use uma data que exista, no formato AAAA-MM-DD \
                 (por exemplo, 2025-12-31)"
            ))
        })
}

#[derive(Debug, Clone, Copy)]
pub struct Pagina {
    pub limite: u32,
    pub deslocamento: u32,
}

impl Pagina {
    pub fn validar(limite: Option<u32>, deslocamento: Option<u32>) -> Result<Self, ErroFerramenta> {
        let limite = limite.unwrap_or(LIMITE_PADRAO);
        if !(1..=LIMITE_MAXIMO).contains(&limite) {
            return Err(ErroFerramenta::Entrada(format!(
                "limite inválido: {limite}. Use de 1 a {LIMITE_MAXIMO} e siga com deslocamento \
                 para ver o resto"
            )));
        }
        Ok(Self {
            limite,
            deslocamento: deslocamento.unwrap_or(0),
        })
    }

    /// `deslocamento` da próxima página, ou `None` quando esta é a última.
    pub fn proximo(&self, devolvidos: usize, total: u32) -> Option<u32> {
        let fim = self
            .deslocamento
            .saturating_add(u32::try_from(devolvidos).unwrap_or(u32::MAX));
        (devolvidos > 0 && fim < total).then_some(fim)
    }
}

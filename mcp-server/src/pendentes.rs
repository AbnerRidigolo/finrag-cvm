//! Ferramentas que ainda não funcionam: `perguntar`, `buscar_normas` e `consultar_fundos`.
//!
//! Aparecem em `tools/list` com o schema (MCP-02) e sempre devolvem erro. O que falta em cada uma:
//!
//! - `perguntar` chama o `/ask` da API, para herdar cache e guardrails (Fases 6 e 8), e repassa a
//!   chave do agente (MCP-04). Depende da autenticação da API (AUT-01).
//! - `buscar_normas` precisa de uma rota da API só com a recuperação, que ainda não existe.
//! - `consultar_fundos` lê `dim_fundo_classe` e `fato_cota_diaria`. A consulta pode ser local, como
//!   a de `serie_macro`, mas os documentos e o grafo do fundo dependem da API.
//!
//! Os schemas são uma proposta e podem mudar quando as rotas da API forem definidas.

use schemars::JsonSchema;
use serde::Deserialize;

use crate::entrada::ErroFerramenta;

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
#[allow(dead_code, reason = "lidos quando a ferramenta existir")]
pub struct PerguntarParams {
    /// Pergunta em português sobre normas da CVM, fundos ou companhias.
    pub pergunta: String,
}

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
#[allow(dead_code, reason = "lidos quando a ferramenta existir")]
pub struct BuscarNormasParams {
    /// Texto a procurar nas normas da CVM.
    pub consulta: String,
    /// Máximo de trechos na resposta.
    #[schemars(range(min = 1, max = 20))]
    pub limite: Option<u32>,
}

#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
#[allow(dead_code, reason = "lidos quando a ferramenta existir")]
pub struct ConsultarFundosParams {
    /// CNPJ do fundo ou da classe.
    pub fundo: String,
    /// Primeira data do informe diário, incluída, no formato AAAA-MM-DD.
    #[schemars(extend("format" = "date"))]
    pub inicio: Option<String>,
    /// Última data do informe diário, incluída, no formato AAAA-MM-DD.
    #[schemars(extend("format" = "date"))]
    pub fim: Option<String>,
}

pub fn indisponivel(nome: &str) -> ErroFerramenta {
    ErroFerramenta::Entrada(format!(
        "{nome} ainda não funciona neste servidor, e nada foi consultado. Não repita a chamada. \
         Estão prontas consultar_financeiro (companhias) e serie_macro (Banco Central)"
    ))
}

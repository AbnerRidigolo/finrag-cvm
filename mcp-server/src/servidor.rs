//! As cinco ferramentas do MCP-02 e a tradução dos erros para o agente (MCP-05).

use std::{sync::Arc, time::Instant};

use rmcp::{
    ServerHandler,
    handler::server::tool::{schema_for_input, schema_for_output},
    model::{
        CallToolResult, ContentBlock, Implementation, JsonObject, ServerCapabilities, ServerConfig,
    },
    tool, tool_handler, tool_router,
};
use schemars::JsonSchema;
use serde::{Serialize, de::DeserializeOwned};

use crate::{
    auth::Identidade,
    entrada::{ErroFerramenta, ler},
    financeiro::{FinanceiroParams, FinanceiroSaida, consultar_financeiro},
    macro_bcb::{SerieMacroParams, SerieMacroSaida, serie_macro},
    ouro::Ouro,
    pendentes::{BuscarNormasParams, ConsultarFundosParams, PerguntarParams, indisponivel},
};

const INSTRUCOES: &str = "Dados do mercado brasileiro, só para leitura. \
    consultar_financeiro traz companhias abertas (CVM), e serie_macro, séries do Banco Central. \
    Comece por consultar_financeiro com consulta = companhias para ver quais existem. \
    As listas vêm do mais recente para o mais antigo. Nulo não é zero: veja motivo_nulo. \
    Cite data_version ao usar os números. \
    perguntar, buscar_normas e consultar_fundos ainda não funcionam.";

#[derive(Debug, Clone)]
pub struct Servidor {
    ouro: Ouro,
    identidade: Identidade,
}

/// O schema de entrada sai do tipo, mas a leitura é do `ler`, que nomeia o campo errado.
fn entrada<T: JsonSchema + 'static>() -> Arc<JsonObject> {
    schema_for_input::<T>().expect("os parâmetros são sempre uma struct")
}

#[tool_router]
impl Servidor {
    pub fn novo(ouro: Ouro, identidade: Identidade) -> Self {
        Self { ouro, identidade }
    }

    #[tool(
        name = "consultar_financeiro",
        description = "Dados financeiros de companhias abertas brasileiras, em reais, direto da \
            base (DFP e ITR da CVM). consulta = companhias lista as disponíveis; indicadores traz \
            receita, EBITDA, lucro, margens, dívida líquida e ROE de cada trimestre; demonstracao \
            traz as contas da DRE, do balanço ou do fluxo de caixa. No ITR, a mesma conta aparece \
            no trimestre isolado e no acumulado do ano: confira o campo meses.",
        input_schema = entrada::<FinanceiroParams>(),
        output_schema = schema_for_output::<FinanceiroSaida>(),
        annotations(
            title = "Consultar dados financeiros",
            read_only_hint = true,
            destructive_hint = false,
            idempotent_hint = true,
            open_world_hint = false
        )
    )]
    async fn consultar_financeiro(&self, args: JsonObject) -> CallToolResult {
        self.ler_do_ouro("consultar_financeiro", args, consultar_financeiro)
            .await
    }

    #[tool(
        name = "serie_macro",
        description = "Séries do Banco Central (SGS): cdi, selic, selic_meta, ipca e dolar_venda. \
            Devolve data e valor, do mais recente para o mais antigo, com a unidade. cdi e selic \
            são taxas ao dia; para a taxa anual, use selic_meta. Para o último valor, use \
            limite = 1.",
        input_schema = entrada::<SerieMacroParams>(),
        output_schema = schema_for_output::<SerieMacroSaida>(),
        annotations(
            title = "Série macroeconômica",
            read_only_hint = true,
            destructive_hint = false,
            idempotent_hint = true,
            open_world_hint = false
        )
    )]
    async fn serie_macro(&self, args: JsonObject) -> CallToolResult {
        self.ler_do_ouro("serie_macro", args, serie_macro).await
    }

    #[tool(
        name = "perguntar",
        description = "INDISPONÍVEL nesta versão, sempre devolve erro. Vai responder perguntas em \
            português com fontes, pelo pipeline completo do FinRAG.",
        input_schema = entrada::<PerguntarParams>(),
        annotations(title = "Perguntar ao FinRAG", read_only_hint = true, open_world_hint = false)
    )]
    async fn perguntar(&self, args: JsonObject) -> CallToolResult {
        self.pendente::<PerguntarParams>("perguntar", args)
    }

    #[tool(
        name = "buscar_normas",
        description = "INDISPONÍVEL nesta versão, sempre devolve erro. Vai buscar trechos das \
            normas da CVM, sem gerar resposta.",
        input_schema = entrada::<BuscarNormasParams>(),
        annotations(title = "Buscar normas da CVM", read_only_hint = true, open_world_hint = false)
    )]
    async fn buscar_normas(&self, args: JsonObject) -> CallToolResult {
        self.pendente::<BuscarNormasParams>("buscar_normas", args)
    }

    #[tool(
        name = "consultar_fundos",
        description = "INDISPONÍVEL nesta versão, sempre devolve erro. Vai trazer cadastro, cotas e \
            patrimônio de fundos de investimento.",
        input_schema = entrada::<ConsultarFundosParams>(),
        annotations(title = "Consultar fundos", read_only_hint = true, open_world_hint = false)
    )]
    async fn consultar_fundos(&self, args: JsonObject) -> CallToolResult {
        self.pendente::<ConsultarFundosParams>("consultar_fundos", args)
    }
}

impl Servidor {
    /// Lê os argumentos e roda a consulta fora das threads do tokio: o DuckDB é síncrono.
    async fn ler_do_ouro<P, S>(
        &self,
        nome: &'static str,
        args: JsonObject,
        consulta: fn(&Ouro, P) -> Result<S, ErroFerramenta>,
    ) -> CallToolResult
    where
        P: DeserializeOwned + Send + 'static,
        S: Serialize + Send + 'static,
    {
        let inicio = Instant::now();
        let ouro = self.ouro.clone();
        let resultado = tokio::task::spawn_blocking(move || consulta(&ouro, ler(args)?)).await;
        let resposta = match resultado {
            Ok(Ok(saida)) => match serde_json::to_value(saida) {
                Ok(valor) => CallToolResult::structured(valor),
                Err(e) => falha_interna(nome, &e),
            },
            Ok(Err(e)) => erro(nome, &e),
            Err(e) => falha_interna(nome, &e),
        };
        tracing::info!(
            ferramenta = nome,
            chave = self.identidade.nome,
            ms = inicio.elapsed().as_secs_f64() * 1000.0,
            erro = resposta.is_error.unwrap_or(false),
            "chamada"
        );
        resposta
    }

    fn pendente<P: DeserializeOwned>(&self, nome: &str, args: JsonObject) -> CallToolResult {
        match ler::<P>(args) {
            Ok(_) => erro(nome, &indisponivel(nome)),
            Err(e) => erro(nome, &e),
        }
    }
}

fn erro(nome: &str, e: &ErroFerramenta) -> CallToolResult {
    match e {
        ErroFerramenta::Entrada(mensagem) => {
            CallToolResult::error(vec![ContentBlock::text(mensagem.clone())])
        }
        ErroFerramenta::Ouro(e) => falha_interna(nome, e),
    }
}

/// O detalhe vai para o log: pode ter caminho de arquivo, e o agente não tem o que fazer com ele.
fn falha_interna(nome: &str, e: &dyn std::error::Error) -> CallToolResult {
    tracing::error!(ferramenta = nome, "{e}");
    CallToolResult::error(vec![ContentBlock::text(
        "falha do servidor ao ler os dados. Os argumentos não são o problema: tente de novo uma \
         vez e, se repetir, avise o usuário",
    )])
}

#[tool_handler]
impl ServerHandler for Servidor {
    fn get_info(&self) -> ServerConfig {
        ServerConfig::new(ServerCapabilities::builder().enable_tools().build())
            .with_server_info(Implementation::new(
                env!("CARGO_PKG_NAME"),
                env!("CARGO_PKG_VERSION"),
            ))
            .with_instructions(INSTRUCOES)
    }
}

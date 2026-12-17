//! Servidor MCP do FinRAG por stdio (MCP-01). O stdout é só do protocolo; o log vai para o stderr.

use std::{
    env::{self, VarError},
    error::Error,
    fs,
    process::ExitCode,
};

use finrag_mcp_server::{auth::Chaveiro, ouro::Ouro, servidor::Servidor};
use rmcp::{ServiceExt, transport::stdio};

const OURO_PADRAO: &str = "data/sample/ouro_amostra.duckdb";

#[tokio::main]
async fn main() -> ExitCode {
    tracing_subscriber::fmt()
        .with_writer(std::io::stderr)
        .with_ansi(false)
        .init();
    match rodar().await {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            tracing::error!("{e}");
            ExitCode::FAILURE
        }
    }
}

async fn rodar() -> Result<(), Box<dyn Error>> {
    let servidor = preparar()?;
    servidor.serve(stdio()).await?.waiting().await?;
    Ok(())
}

/// Chave e ouro são conferidos antes de responder a qualquer mensagem (MCP-04).
fn preparar() -> Result<Servidor, Box<dyn Error>> {
    let arquivo = var("FINRAG_API_KEYS_FILE")?
        .map(|c| fs::read_to_string(&c).map_err(|e| format!("FINRAG_API_KEYS_FILE ({c}): {e}")))
        .transpose()?;
    let chaveiro = Chaveiro::carregar(arquivo.as_deref(), var("FINRAG_ENV")?.as_deref())?;
    let identidade = chaveiro.autenticar(var("FINRAG_API_KEY")?.as_deref())?;
    let ouro = Ouro::novo(var("OURO_PATH")?.unwrap_or_else(|| OURO_PADRAO.into()))?;
    tracing::info!(chave = identidade.nome, "servidor MCP no ar por stdio");
    Ok(Servidor::novo(ouro, identidade))
}

/// Vazia conta como ausente. Ilegível é erro: como ausente, um `FINRAG_ENV` corrompido viraria
/// desenvolvimento. O valor não entra na mensagem, porque pode ser a chave.
fn var(nome: &str) -> Result<Option<String>, String> {
    match env::var(nome) {
        Ok(v) => Ok(Some(v).filter(|v| !v.is_empty())),
        Err(VarError::NotPresent) => Ok(None),
        Err(VarError::NotUnicode(_)) => Err(format!("{nome} não é um texto UTF-8 válido")),
    }
}

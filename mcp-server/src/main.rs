//! Servidor MCP do FinRAG por stdio (MCP-01). O stdout é só do protocolo; o log vai para o stderr.

use std::{env, error::Error, fs, process::ExitCode};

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
    let arquivo = var("FINRAG_API_KEYS_FILE")
        .map(|c| fs::read_to_string(&c).map_err(|e| format!("FINRAG_API_KEYS_FILE ({c}): {e}")))
        .transpose()?;
    let chaveiro = Chaveiro::carregar(arquivo.as_deref(), var("FINRAG_ENV").as_deref())?;
    let identidade = chaveiro.autenticar(var("FINRAG_API_KEY").as_deref())?;
    let ouro = Ouro::novo(var("OURO_PATH").unwrap_or_else(|| OURO_PADRAO.into()))?;
    tracing::info!(chave = identidade.nome, "servidor MCP no ar por stdio");
    Ok(Servidor::novo(ouro, identidade))
}

fn var(nome: &str) -> Option<String> {
    env::var(nome).ok().filter(|v| !v.is_empty())
}

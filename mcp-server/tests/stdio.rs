//! O binário de verdade, por stdin e stdout (MCP-01, MCP-04).

mod comum;

use std::{
    io::{BufRead, BufReader, Write},
    process::{Command, Output, Stdio},
};

use serde_json::{Value, json};

fn comando() -> Command {
    let mut c = Command::new(env!("CARGO_BIN_EXE_finrag-mcp-server"));
    for v in [
        "FINRAG_API_KEY",
        "FINRAG_API_KEYS_FILE",
        "FINRAG_ENV",
        "OURO_PATH",
    ] {
        c.env_remove(v);
    }
    c.env("OURO_PATH", comum::caminho_amostra())
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    c
}

fn recusa(mut c: Command) -> (Output, String) {
    let saida = c.stdin(Stdio::null()).output().unwrap();
    let erro = String::from_utf8_lossy(&saida.stderr).into_owned();
    (saida, erro)
}

#[test]
fn conversa_por_stdio_e_stdout_so_tem_json_rpc() {
    let mut filho = comando().env("FINRAG_API_KEY", "demo-mcp").spawn().unwrap();
    let mut entrada = filho.stdin.take().unwrap();
    let mut linhas = BufReader::new(filho.stdout.take().unwrap()).lines();
    let mut enviar = |m: Value| writeln!(entrada, "{m}").unwrap();

    enviar(
        json!({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "teste", "version": "0"}}}),
    );
    let r: Value = serde_json::from_str(&linhas.next().unwrap().unwrap()).unwrap();
    assert_eq!(r["result"]["serverInfo"]["name"], "finrag-mcp-server");
    assert!(
        r["result"]["instructions"]
            .as_str()
            .unwrap()
            .contains("consultar_financeiro")
    );

    enviar(json!({"jsonrpc": "2.0", "method": "notifications/initialized"}));
    enviar(
        json!({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "serie_macro", "arguments": {"serie": "selic_meta", "limite": 1}}}),
    );
    let r: Value = serde_json::from_str(&linhas.next().unwrap().unwrap()).unwrap();
    assert_eq!(r["id"], 2);
    assert_eq!(
        r["result"]["structuredContent"]["pontos"][0]["data"],
        "2025-12-31"
    );

    drop(entrada);
    assert!(linhas.next().is_none(), "nada além das respostas");
    assert!(filho.wait().unwrap().success());
}

#[test]
fn sem_chave_o_processo_nao_sobe() {
    let (saida, erro) = recusa(comando());
    assert_eq!(saida.status.code(), Some(1));
    assert!(saida.stdout.is_empty());
    assert!(erro.contains("FINRAG_API_KEY"), "{erro}");
}

#[test]
fn chave_errada_nao_sobe_nem_aparece_no_log() {
    let mut c = comando();
    c.env("FINRAG_API_KEY", "segredo-errado");
    let (saida, erro) = recusa(c);
    assert_eq!(saida.status.code(), Some(1));
    assert!(
        erro.contains("recusada") && !erro.contains("segredo-errado"),
        "{erro}"
    );
}

#[test]
fn chave_de_demo_em_producao_nao_sobe() {
    let dir = tempfile::tempdir().unwrap();
    let chaves = dir.path().join("chaves.json");
    let sha256 = "a".repeat(64);
    let conteudo =
        json!({"chaves": [{"nome": "agente-x", "sha256": sha256, "persona": "mcp"}]}).to_string();
    std::fs::write(&chaves, conteudo).unwrap();
    let mut c = comando();
    c.env("FINRAG_API_KEY", "demo-mcp")
        .env("FINRAG_ENV", "production")
        .env("FINRAG_API_KEYS_FILE", &chaves);
    let (saida, erro) = recusa(c);
    assert_eq!(saida.status.code(), Some(1));
    assert!(erro.contains("recusada"), "{erro}");
}

#[test]
fn ambiente_prod_nao_vira_desenvolvimento() {
    let mut c = comando();
    c.env("FINRAG_API_KEY", "demo-mcp")
        .env("FINRAG_ENV", "prod");
    let (saida, erro) = recusa(c);
    assert_eq!(saida.status.code(), Some(1));
    assert!(erro.contains("FINRAG_ENV"), "{erro}");
}

/// Um valor ilegível não pode contar como variável ausente: cairia em desenvolvimento.
#[test]
fn ambiente_ilegivel_nao_vira_desenvolvimento() {
    #[cfg(windows)]
    let valor: std::ffi::OsString = std::os::windows::ffi::OsStringExt::from_wide(&[0x70, 0xD800]);
    #[cfg(unix)]
    let valor: std::ffi::OsString = std::os::unix::ffi::OsStringExt::from_vec(vec![0x70, 0xFF]);
    let mut c = comando();
    c.env("FINRAG_API_KEY", "demo-mcp").env("FINRAG_ENV", valor);
    let (saida, erro) = recusa(c);
    assert_eq!(saida.status.code(), Some(1));
    assert!(erro.contains("FINRAG_ENV"), "{erro}");
}

#[test]
fn ouro_ausente_nao_sobe() {
    let mut c = comando();
    c.env("FINRAG_API_KEY", "demo-mcp")
        .env("OURO_PATH", "nao/existe.duckdb");
    let (saida, erro) = recusa(c);
    assert_eq!(saida.status.code(), Some(1));
    assert!(erro.contains("OURO_PATH"), "{erro}");
}

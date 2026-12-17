//! Chave com escopo `mcp:read` (MCP-04), com a regra das chaves de demo do AUT-01.

use finrag_mcp_server::auth::{Chaveiro, ErroAuth};

/// sha256 de "chave-de-teste".
const HASH: &str = "f957e85f6eccfd653d8e8d7e20513a49ae07a34423d8d991b12b03d27a479318";

fn arquivo(escopos: &str) -> String {
    format!(r#"{{"chaves": [{{"nome": "agente-x", "sha256": "{HASH}", "escopos": {escopos}}}]}}"#)
}

#[test]
fn chave_de_demo_vale_fora_de_producao() {
    let c = Chaveiro::carregar(None, None).unwrap();
    assert_eq!(c.autenticar(Some("demo-mcp")).unwrap().nome, "demo-mcp");
}

#[test]
fn chave_de_demo_e_recusada_em_producao() {
    let c = Chaveiro::carregar(Some(&arquivo(r#"["mcp:read"]"#)), Some("production")).unwrap();
    assert!(matches!(
        c.autenticar(Some("demo-mcp")),
        Err(ErroAuth::Desconhecida)
    ));
}

#[test]
fn producao_sem_arquivo_de_chaves_nao_sobe() {
    let erro = Chaveiro::carregar(None, Some("production")).unwrap_err();
    assert!(erro.to_string().contains("FINRAG_API_KEYS_FILE"), "{erro}");
}

#[test]
fn chave_ausente_ou_vazia_diz_qual_variavel_definir() {
    let c = Chaveiro::carregar(None, None).unwrap();
    for chave in [None, Some(""), Some("  ")] {
        let erro = c.autenticar(chave).unwrap_err();
        assert!(matches!(erro, ErroAuth::Ausente));
        assert!(erro.to_string().contains("FINRAG_API_KEY"), "{erro}");
    }
}

#[test]
fn chave_desconhecida_nao_aparece_no_erro() {
    let c = Chaveiro::carregar(None, None).unwrap();
    let erro = c.autenticar(Some("segredo-errado")).unwrap_err();
    assert!(matches!(erro, ErroAuth::Desconhecida));
    assert!(!erro.to_string().contains("segredo-errado"));
}

#[test]
fn chave_do_arquivo_com_o_escopo_passa() {
    let c = Chaveiro::carregar(Some(&arquivo(r#"["mcp:read"]"#)), Some("production")).unwrap();
    assert_eq!(
        c.autenticar(Some("chave-de-teste")).unwrap().nome,
        "agente-x"
    );
}

#[test]
fn chave_sem_o_escopo_mcp_read_e_recusada() {
    let c = Chaveiro::carregar(Some(&arquivo(r#"["research:read"]"#)), None).unwrap();
    let erro = c.autenticar(Some("chave-de-teste")).unwrap_err();
    assert!(matches!(erro, ErroAuth::SemEscopo { .. }));
    assert!(erro.to_string().contains("mcp:read"), "{erro}");
}

#[test]
fn arquivo_de_chaves_invalido_nao_vira_chaveiro_vazio() {
    let ruim = r#"{"chaves": [{"nome": "x", "sha256": "abc", "escopos": ["mcp:read"]}]}"#;
    for conteudo in ["{", ruim] {
        let erro = Chaveiro::carregar(Some(conteudo), None).unwrap_err();
        assert!(matches!(erro, ErroAuth::Arquivo(_)), "{erro}");
    }
}

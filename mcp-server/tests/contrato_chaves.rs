//! Contrato do ADR 0012: a API em Python confere este mesmo arquivo (AUT-01, AUT-02, MCP-04).
//!
//! Os valores esperados são literais de propósito. Quem mudar um escopo muda o contrato dos dois
//! lados.

use finrag_mcp_server::auth::{Chaveiro, ler_registros};

fn exemplo() -> String {
    let caminho = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../config/api_keys.example.json"
    );
    std::fs::read_to_string(caminho).expect("o exemplo versionado existe")
}

/// Confere os registros lidos do arquivo, e não o resultado da autenticação: as chaves de demo
/// também estão no código, e um arquivo ignorado passaria despercebido.
#[test]
fn exemplo_traz_as_tres_personas_com_os_escopos_do_contrato() {
    let registros = ler_registros(&exemplo()).unwrap();
    let lidos: Vec<_> = registros
        .iter()
        .map(|r| (r.nome(), r.persona().nome(), r.persona().escopos().to_vec()))
        .collect();
    assert_eq!(
        lidos,
        [
            (
                "demo-analista",
                "analista",
                vec!["research:read", "actions:report"]
            ),
            (
                "demo-assessor",
                "assessor",
                vec!["funds:read", "clients:read", "actions:log"]
            ),
            ("demo-mcp", "mcp", vec!["mcp:read"]),
        ]
    );
}

/// Os hashes do exemplo são os das chaves fixas no código: senão, o arquivo seria recusado.
#[test]
fn exemplo_sobe_em_desenvolvimento_e_e_recusado_em_producao() {
    let c = Chaveiro::carregar(Some(&exemplo()), None).unwrap();
    assert_eq!(c.autenticar(Some("demo-mcp")).unwrap().nome, "demo-mcp");
    let erro = Chaveiro::carregar(Some(&exemplo()), Some("production")).unwrap_err();
    assert!(erro.to_string().contains("demo"), "{erro}");
}

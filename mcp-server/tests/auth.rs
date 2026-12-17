//! Arquivo único de chaves e escopos por persona (ADR 0012: AUT-01, AUT-02, MCP-04).

use finrag_mcp_server::auth::{Chaveiro, ErroAuth, Persona};

/// sha256 de "chave-de-teste".
const HASH: &str = "f957e85f6eccfd653d8e8d7e20513a49ae07a34423d8d991b12b03d27a479318";
/// sha256 de "outra-chave".
const OUTRO: &str = "789105c3cfd9ec814ec034c2e96bfbecb289d93c761ec6b84a110ff74fcb8fde";
/// sha256 de "demo-mcp".
const HASH_DEMO_MCP: &str = "1d657e5db92bf3962ad1865a87335c0d4e8d4c2a1e79a542f2dcc53cb02782ac";

const PRODUCAO: Option<&str> = Some("production");

fn registro(nome: &str, sha256: &str, persona: &str) -> String {
    format!(r#"{{"nome": "{nome}", "sha256": "{sha256}", "persona": "{persona}"}}"#)
}

fn arquivo(registros: &[String]) -> String {
    format!(r#"{{"chaves": [{}]}}"#, registros.join(", "))
}

fn agente(persona: &str) -> String {
    arquivo(&[registro("agente-x", HASH, persona)])
}

/// Mensagem do arquivo recusado, que nunca pode trazer um hash (regra 1).
fn recusa(conteudo: &str, ambiente: Option<&str>) -> String {
    let erro = Chaveiro::carregar(Some(conteudo), ambiente).unwrap_err();
    assert!(matches!(erro, ErroAuth::Arquivo(_)), "{erro}");
    let erro = erro.to_string();
    for hash in [HASH, OUTRO, HASH_DEMO_MCP] {
        assert!(!erro.to_lowercase().contains(hash), "{erro}");
    }
    erro
}

// Persona e escopo

#[test]
fn escopos_saem_da_persona() {
    assert_eq!(
        Persona::Analista.escopos(),
        ["research:read", "actions:report"]
    );
    assert_eq!(
        Persona::Assessor.escopos(),
        ["funds:read", "clients:read", "actions:log"]
    );
    assert_eq!(Persona::Mcp.escopos(), ["mcp:read"]);
}

#[test]
fn so_a_persona_mcp_entra() {
    let c = Chaveiro::carregar(Some(&agente("mcp")), PRODUCAO).unwrap();
    let identidade = c.autenticar(Some("chave-de-teste")).unwrap();
    assert_eq!(
        (identidade.nome.as_str(), identidade.persona),
        ("agente-x", Persona::Mcp)
    );
    for persona in ["analista", "assessor"] {
        let c = Chaveiro::carregar(Some(&agente(persona)), PRODUCAO).unwrap();
        let erro = c.autenticar(Some("chave-de-teste")).unwrap_err();
        assert!(matches!(erro, ErroAuth::SemEscopo { .. }));
        let erro = erro.to_string();
        assert!(
            erro.contains("mcp:read") && erro.contains(persona),
            "{erro}"
        );
    }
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

// Regra 1: o arquivo é validado inteiro

#[test]
fn campo_a_mais_ou_a_menos_e_erro_e_cita_o_nome() {
    for campos in [
        format!(r#""sha256": "{HASH}", "persona": "mcp", "escopos": ["mcp:read"]"#),
        format!(r#""sha256": "{HASH}""#),
        r#""persona": "mcp""#.to_string(),
        format!(r#""sha256": "{HASH}", "persona": "mcp", "persona": "analista""#),
        format!(r#""sha256": "{HASH}", "persona": "mcp", "{OUTRO}": 1"#),
    ] {
        let erro = recusa(
            &format!(r#"{{"chaves": [{{"nome": "agente-x", {campos}}}]}}"#),
            None,
        );
        for parte in ["agente-x", "nome, sha256 e persona"] {
            assert!(erro.contains(parte), "{erro}");
        }
    }
}

#[test]
fn estrutura_errada_e_erro_sem_mostrar_hash() {
    for conteudo in [
        "{".to_string(),
        "{}".to_string(),
        "[]".to_string(),
        format!(r#"{{"{HASH}": {{"persona": "mcp", "id": "x"}}}}"#),
        format!(r#"{{"chaves": [], "{HASH}": 1}}"#),
        format!(r#"{{"chaves": "{HASH}"}}"#),
        format!(r#"{{"chaves": ["{HASH}"]}}"#),
    ] {
        recusa(&conteudo, None);
    }
}

#[test]
fn registro_sem_nome_e_apontado_pela_posicao() {
    let erro = recusa(
        &arquivo(&[
            registro("agente-x", HASH, "mcp"),
            format!(r#"{{"sha256": "{OUTRO}", "persona": "mcp"}}"#),
        ]),
        None,
    );
    assert!(erro.contains("posição 2"), "{erro}");
}

#[test]
fn nome_vazio_e_erro() {
    for nome in ["", "  "] {
        let erro = recusa(&arquivo(&[registro(nome, HASH, "mcp")]), None);
        assert!(
            erro.contains("nome") && erro.contains("posição 1"),
            "{erro}"
        );
    }
}

#[test]
fn nome_repetido_e_erro() {
    let a = arquivo(&[
        registro("agente-x", HASH, "mcp"),
        registro("agente-x", OUTRO, "mcp"),
    ]);
    let erro = recusa(&a, None);
    assert!(
        erro.contains("agente-x") && erro.contains("repetido"),
        "{erro}"
    );
}

/// A mesma chave em duas personas deixaria a ordem do arquivo decidir o acesso.
#[test]
fn sha256_repetido_e_erro_mesmo_com_outra_caixa() {
    let a = arquivo(&[
        registro("agente-x", HASH, "analista"),
        registro("agente-y", &HASH.to_uppercase(), "mcp"),
    ]);
    let erro = recusa(&a, None);
    assert!(
        erro.contains("agente-y") && erro.contains("repetido"),
        "{erro}"
    );
}

#[test]
fn sha256_em_maiusculas_e_aceito() {
    let a = arquivo(&[registro("agente-x", &HASH.to_uppercase(), "mcp")]);
    let c = Chaveiro::carregar(Some(&a), PRODUCAO).unwrap();
    assert!(c.autenticar(Some("chave-de-teste")).is_ok());
}

#[test]
fn sha256_fora_do_formato_e_erro() {
    let sem_hex = "g".repeat(64);
    for sha in ["", "abc", &HASH[1..], &sem_hex] {
        let erro = recusa(&arquivo(&[registro("agente-x", sha, "mcp")]), None);
        assert!(erro.contains("agente-x") && erro.contains("64"), "{erro}");
    }
}

#[test]
fn persona_desconhecida_e_erro() {
    for persona in ["admin", "MCP", "", OUTRO] {
        let erro = recusa(&agente(persona), None);
        for parte in ["agente-x", "analista", "assessor", "mcp"] {
            assert!(erro.contains(parte), "{erro}");
        }
    }
}

// Regra 2: chaves de demo

#[test]
fn chaves_de_demo_valem_fora_de_producao_com_ou_sem_arquivo() {
    let com_arquivo = agente("mcp");
    for conteudo in [None, Some(com_arquivo.as_str())] {
        for ambiente in [None, Some(""), Some("development")] {
            let c = Chaveiro::carregar(conteudo, ambiente).unwrap();
            assert_eq!(c.autenticar(Some("demo-mcp")).unwrap().nome, "demo-mcp");
            for demo in ["demo-analista", "demo-assessor"] {
                match c.autenticar(Some(demo)).unwrap_err() {
                    ErroAuth::SemEscopo { nome, .. } => assert_eq!(nome, demo),
                    outro => panic!("{demo} deveria ser reconhecida: {outro}"),
                }
            }
        }
    }
}

#[test]
fn arquivo_pode_repetir_uma_chave_de_demo_identica() {
    let a = arquivo(&[registro("demo-mcp", HASH_DEMO_MCP, "mcp")]);
    let c = Chaveiro::carregar(Some(&a), None).unwrap();
    assert!(c.autenticar(Some("demo-mcp")).is_ok());
}

#[test]
fn hash_de_demo_com_outro_nome_ou_persona_e_erro_em_qualquer_ambiente() {
    for ambiente in [None, PRODUCAO] {
        for (nome, persona) in [("outro-nome", "mcp"), ("demo-mcp", "analista")] {
            let erro = recusa(
                &arquivo(&[registro(nome, HASH_DEMO_MCP, persona)]),
                ambiente,
            );
            assert!(erro.contains(nome) && erro.contains("demo"), "{erro}");
        }
    }
}

/// No log, uma chave real com nome de demo passaria por uso da demo.
#[test]
fn nome_de_demo_com_outro_hash_e_erro_em_qualquer_ambiente() {
    for ambiente in [None, PRODUCAO] {
        for (nome, persona) in [
            ("demo-analista", "analista"),
            ("demo-assessor", "assessor"),
            ("demo-mcp", "mcp"),
        ] {
            let erro = recusa(&arquivo(&[registro(nome, HASH, persona)]), ambiente);
            assert!(erro.contains(nome) && erro.contains("reservad"), "{erro}");
        }
    }
}

// Regra 3: produção

#[test]
fn producao_sem_arquivo_nao_sobe() {
    let erro = Chaveiro::carregar(None, PRODUCAO).unwrap_err();
    assert!(erro.to_string().contains("FINRAG_API_KEYS_FILE"), "{erro}");
}

#[test]
fn producao_com_arquivo_sem_chaves_nao_sobe() {
    recusa(r#"{"chaves": []}"#, PRODUCAO);
    assert!(Chaveiro::carregar(Some(r#"{"chaves": []}"#), None).is_ok());
}

#[test]
fn producao_recusa_ate_a_repeticao_exata_de_uma_chave_de_demo() {
    for sha in [HASH_DEMO_MCP.to_string(), HASH_DEMO_MCP.to_uppercase()] {
        let a = arquivo(&[
            registro("agente-x", HASH, "mcp"),
            registro("demo-mcp", &sha, "mcp"),
        ]);
        let erro = recusa(&a, PRODUCAO);
        assert!(
            erro.contains("demo-mcp") && erro.contains("produção"),
            "{erro}"
        );
    }
}

#[test]
fn producao_nao_reconhece_as_chaves_de_demo() {
    let c = Chaveiro::carregar(Some(&agente("mcp")), PRODUCAO).unwrap();
    for demo in ["demo-analista", "demo-assessor", "demo-mcp"] {
        let erro = c.autenticar(Some(demo)).unwrap_err();
        assert!(matches!(erro, ErroAuth::Desconhecida), "{demo}: {erro}");
    }
}

// Regra 4: FINRAG_ENV

#[test]
fn ambiente_desconhecido_nao_sobe() {
    for ambiente in ["prod", "Production", "production ", "staging", "dev"] {
        let erro = Chaveiro::carregar(Some(&agente("mcp")), Some(ambiente)).unwrap_err();
        assert!(matches!(erro, ErroAuth::Ambiente(_)), "{ambiente}: {erro}");
        let erro = erro.to_string();
        for parte in ["FINRAG_ENV", ambiente, "development", "production"] {
            assert!(erro.contains(parte), "{erro}");
        }
    }
}

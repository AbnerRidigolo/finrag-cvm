//! O servidor visto por um cliente MCP (MCP-02, MCP-04, MCP-05).

mod comum;

use comum::amostra;
use finrag_mcp_server::{auth::Chaveiro, servidor::Servidor};
use rmcp::{
    RoleClient, ServiceExt,
    model::{CallToolRequestParams, CallToolResult},
    service::RunningService,
};
use serde_json::{Value, json};

type Cliente = RunningService<RoleClient, ()>;

async fn conectar() -> Cliente {
    let identidade = Chaveiro::carregar(None, None)
        .unwrap()
        .autenticar(Some("demo-mcp"))
        .unwrap();
    let (do_servidor, do_cliente) = tokio::io::duplex(64 * 1024);
    tokio::spawn(async move {
        let servidor = Servidor::novo(amostra(), identidade);
        servidor.serve(do_servidor).await?.waiting().await?;
        Ok::<_, Box<dyn std::error::Error + Send + Sync>>(())
    });
    ().serve(do_cliente).await.unwrap()
}

async fn chamar(c: &Cliente, nome: &'static str, args: Value) -> CallToolResult {
    let Value::Object(args) = args else {
        panic!("os argumentos são um objeto")
    };
    c.call_tool(CallToolRequestParams::new(nome).with_arguments(args))
        .await
        .unwrap()
}

fn texto(r: &CallToolResult) -> String {
    r.content[0].as_text().unwrap().text.clone()
}

#[tokio::test]
async fn expoe_as_cinco_ferramentas_com_campos_documentados() {
    let c = conectar().await;
    let mut ferramentas = c.list_all_tools().await.unwrap();
    ferramentas.sort_by(|a, b| a.name.cmp(&b.name));
    let nomes: Vec<_> = ferramentas.iter().map(|t| t.name.as_ref()).collect();
    assert_eq!(
        nomes,
        [
            "buscar_normas",
            "consultar_financeiro",
            "consultar_fundos",
            "perguntar",
            "serie_macro"
        ]
    );
    for t in &ferramentas {
        assert!(t.description.as_ref().is_some_and(|d| d.len() > 40));
        let notas = t.annotations.as_ref().unwrap();
        assert_eq!(notas.read_only_hint, Some(true), "{}", t.name);
        let campos = t.input_schema["properties"].as_object().unwrap();
        assert!(!campos.is_empty());
        for (campo, schema) in campos {
            assert!(
                schema.get("description").is_some(),
                "{}.{campo} sem descrição",
                t.name
            );
        }
    }
}

#[tokio::test]
async fn so_as_ferramentas_prontas_anunciam_saida() {
    let c = conectar().await;
    for t in c.list_all_tools().await.unwrap() {
        let pronta = matches!(t.name.as_ref(), "consultar_financeiro" | "serie_macro");
        assert_eq!(t.output_schema.is_some(), pronta, "{}", t.name);
        let avisa = t.description.unwrap().contains("INDISPONÍVEL");
        assert_eq!(avisa, !pronta, "{}", t.name);
    }
}

#[tokio::test]
async fn resposta_vem_estruturada_e_em_texto() {
    let c = conectar().await;
    let r = chamar(&c, "serie_macro", json!({"serie": "ipca", "limite": 1})).await;
    assert_ne!(r.is_error, Some(true));
    let estruturado = r.structured_content.clone().unwrap();
    assert_eq!(estruturado["pontos"][0]["data"], "2025-12-01");
    let do_texto: Value = serde_json::from_str(&texto(&r)).unwrap();
    assert_eq!(do_texto, estruturado);
}

#[tokio::test]
async fn consultar_financeiro_responde() {
    let c = conectar().await;
    let args = json!({"consulta": "indicadores", "companhia": "EXPL3", "limite": 1});
    let r = chamar(&c, "consultar_financeiro", args).await;
    let s = r.structured_content.unwrap();
    assert_eq!(s["indicadores"][0]["receita"], 1_700_000.0);
}

#[tokio::test]
async fn entrada_invalida_chega_ao_agente_como_resultado_de_erro() {
    let c = conectar().await;
    for args in [
        json!({"serie": "igpm"}),
        json!({"serie": "cdi", "limite": "dez"}),
    ] {
        let r = chamar(&c, "serie_macro", args).await;
        assert_eq!(r.is_error, Some(true));
        assert!(r.structured_content.is_none());
        assert!(texto(&r).contains("cdi") || texto(&r).contains("limite"));
    }
}

/// Um stub nunca pode parecer uma busca que não achou nada.
#[tokio::test]
async fn stubs_devolvem_erro_que_diz_o_que_usar() {
    let c = conectar().await;
    for (nome, args) in [
        (
            "perguntar",
            json!({"pergunta": "Qual o prazo do informe diário?"}),
        ),
        ("buscar_normas", json!({"consulta": "taxa de performance"})),
        ("consultar_fundos", json!({"fundo": "99000101000120"})),
    ] {
        let r = chamar(&c, nome, args).await;
        assert_eq!(r.is_error, Some(true), "{nome}");
        let t = texto(&r);
        assert!(t.contains(nome) && t.contains("ainda não"), "{t}");
        assert!(t.contains("consultar_financeiro"), "{t}");
    }
}

#[tokio::test]
async fn stub_valida_a_entrada_antes() {
    let c = conectar().await;
    let r = chamar(&c, "perguntar", json!({"question": "?"})).await;
    assert!(texto(&r).contains("`pergunta`"), "{}", texto(&r));
}

/// Falha do servidor não vaza caminho nem mensagem interna do DuckDB.
#[tokio::test]
async fn falha_do_ouro_vira_mensagem_generica() {
    let dir = tempfile::tempdir().unwrap();
    let caminho = dir.path().join("some.duckdb");
    std::fs::copy(comum::caminho_amostra(), &caminho).unwrap();
    let ouro = finrag_mcp_server::ouro::Ouro::novo(&caminho).unwrap();
    std::fs::remove_file(&caminho).unwrap();

    let identidade = Chaveiro::carregar(None, None)
        .unwrap()
        .autenticar(Some("demo-mcp"))
        .unwrap();
    let (a, b) = tokio::io::duplex(64 * 1024);
    tokio::spawn(async move {
        let s = Servidor::novo(ouro, identidade).serve(a).await.unwrap();
        s.waiting().await.unwrap();
    });
    let c: Cliente = ().serve(b).await.unwrap();
    let r = chamar(&c, "serie_macro", json!({"serie": "cdi"})).await;
    assert_eq!(r.is_error, Some(true));
    let t = texto(&r);
    assert!(t.contains("servidor") && !t.contains("some.duckdb"), "{t}");
}

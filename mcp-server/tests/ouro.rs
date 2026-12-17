//! Acesso ao ouro em somente leitura (MCP-03).

mod comum;

use comum::{amostra, caminho_amostra};
use finrag_mcp_server::ouro::{Ouro, data_version};

#[test]
fn le_o_data_version_mais_recente() {
    let con = amostra().abrir().unwrap();
    let esperado: String = con
        .query_row(
            "SELECT max_by(data_version, criado_em) FROM meta_data_version",
            [],
            |l| l.get(0),
        )
        .unwrap();
    assert_eq!(data_version(&con).unwrap().as_deref(), Some(&*esperado));
}

#[test]
fn recusa_escrita() {
    let con = amostra().abrir().unwrap();
    let erro = con
        .execute("DELETE FROM fato_macro", [])
        .unwrap_err()
        .to_string();
    assert!(erro.contains("read-only"), "{erro}");
}

#[test]
fn recusa_ler_outros_arquivos_do_disco() {
    let con = amostra().abrir().unwrap();
    let alvo = concat!(env!("CARGO_MANIFEST_DIR"), "/Cargo.toml");
    let erro = con
        .query_row("SELECT content FROM read_text(?)", [alvo], |l| {
            l.get::<_, String>(0)
        })
        .unwrap_err()
        .to_string();
    assert!(erro.contains("disabled"), "{erro}");
}

#[test]
fn arquivo_inexistente_diz_o_caminho_e_a_variavel() {
    let erro = Ouro::novo("nao/existe.duckdb").unwrap_err().to_string();
    assert!(
        erro.contains("existe.duckdb") && erro.contains("OURO_PATH"),
        "{erro}"
    );
}

#[test]
fn arquivo_sem_o_schema_ouro_e_recusado_na_partida() {
    let dir = tempfile::tempdir().unwrap();
    let caminho = dir.path().join("vazio.duckdb");
    drop(duckdb::Connection::open(&caminho).unwrap());
    let erro = Ouro::novo(&caminho).unwrap_err().to_string();
    assert!(erro.contains("schema ouro"), "{erro}");
}

/// Com o catálogo também chamado `ouro`, o nome `ouro.tabela` fica ambíguo no DuckDB.
#[test]
fn abre_arquivo_chamado_ouro() {
    let dir = tempfile::tempdir().unwrap();
    let caminho = dir.path().join("ouro.duckdb");
    std::fs::copy(caminho_amostra(), &caminho).unwrap();
    let con = Ouro::novo(&caminho).unwrap().abrir().unwrap();
    assert!(data_version(&con).unwrap().is_some());
}

/// A promoção troca o arquivo com o servidor no ar (ADR-0007).
#[test]
fn le_o_arquivo_novo_depois_da_promocao() {
    let dir = tempfile::tempdir().unwrap();
    let caminho = dir.path().join("finrag.duckdb");
    std::fs::copy(caminho_amostra(), &caminho).unwrap();
    let ouro = Ouro::novo(&caminho).unwrap();
    let antes = data_version(&ouro.abrir().unwrap()).unwrap();

    let candidato = dir.path().join("candidato.duckdb");
    std::fs::copy(caminho_amostra(), &candidato).unwrap();
    duckdb::Connection::open(&candidato)
        .unwrap()
        .execute_batch("UPDATE candidato.ouro.meta_data_version SET data_version = 'nova'")
        .unwrap();
    std::fs::rename(&candidato, &caminho).unwrap();

    let depois = data_version(&ouro.abrir().unwrap()).unwrap();
    assert_ne!(antes, depois);
    assert_eq!(depois.as_deref(), Some("nova"));
}

//! Apoio aos testes: o ouro de amostra versionado no repositório (DAT-10).
#![allow(dead_code)]

use std::path::PathBuf;

use finrag_mcp_server::ouro::Ouro;

pub fn caminho_amostra() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../data/sample/ouro_amostra.duckdb")
}

pub fn amostra() -> Ouro {
    Ouro::novo(caminho_amostra()).expect("a amostra versionada abre")
}

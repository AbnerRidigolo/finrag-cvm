//! Acesso ao DuckDB ouro, só para leitura (MCP-03).
//!
//! Cada chamada abre a própria conexão e a fecha no fim, como o `DataVersionReader` da API. A
//! promoção troca o arquivo com `os.replace` (ADR-0007): uma conexão mantida aberta serviria o
//! dado antigo no Linux e impediria a troca no Windows.

use std::path::{Path, PathBuf};

use duckdb::{AccessMode, Config, Connection, OptionalExt};

#[derive(Debug, thiserror::Error)]
pub enum ErroOuro {
    #[error(
        "o DuckDB ouro não existe em {0}. Aponte a variável OURO_PATH para o arquivo \
         (de preferência com caminho absoluto)"
    )]
    Ausente(PathBuf),
    #[error("{0} não tem o schema ouro: não parece um arquivo gerado pela promoção")]
    SemSchema(PathBuf),
    #[error("falha ao ler o ouro: {0}")]
    DuckDb(#[from] duckdb::Error),
}

/// Caminho de um ouro que existia e tinha o schema esperado na partida do servidor.
#[derive(Debug, Clone)]
pub struct Ouro {
    caminho: PathBuf,
}

impl Ouro {
    pub fn novo(caminho: impl Into<PathBuf>) -> Result<Self, ErroOuro> {
        let caminho = caminho.into();
        if !caminho.is_file() {
            let absoluto = std::path::absolute(&caminho).unwrap_or(caminho);
            return Err(ErroOuro::Ausente(absoluto));
        }
        let ouro = Self { caminho };
        ouro.abrir()?;
        Ok(ouro)
    }

    /// Conexão somente leitura, sem acesso a outros arquivos nem à rede, já no schema `ouro`.
    pub fn abrir(&self) -> Result<Connection, ErroOuro> {
        let con = conectar(&self.caminho)?;
        let tem_schema: bool = con.query_row(
            "SELECT count(*) > 0 FROM information_schema.schemata \
             WHERE catalog_name = current_database() AND schema_name = 'ouro'",
            [],
            |l| l.get(0),
        )?;
        if !tem_schema {
            return Err(ErroOuro::SemSchema(self.caminho.clone()));
        }
        // O catálogo leva o nome do arquivo. O USE com os dois nomes evita a ambiguidade de
        // `ouro.tabela` quando o arquivo também se chama ouro.duckdb.
        let catalogo: String = con.query_row("SELECT current_database()", [], |l| l.get(0))?;
        con.execute_batch(&format!("USE \"{}\".ouro", catalogo.replace('"', "\"\"")))?;
        Ok(con)
    }
}

fn conectar(caminho: &Path) -> duckdb::Result<Connection> {
    let config = Config::default()
        .access_mode(AccessMode::ReadOnly)?
        .enable_external_access(false)?
        .enable_autoload_extension(false)?
        .threads(2)?;
    Connection::open_with_flags(caminho, config)
}

/// Versão dos dados servidos (DAT-08), a mesma que a API informa.
pub fn data_version(con: &Connection) -> Result<Option<String>, ErroOuro> {
    let versao = con
        .query_row(
            "SELECT data_version FROM meta_data_version ORDER BY criado_em DESC LIMIT 1",
            [],
            |l| l.get(0),
        )
        .optional()?;
    Ok(versao)
}

//! Chave de API com o escopo `mcp:read` (MCP-04).
//!
//! No stdio não há cabeçalho HTTP: o cliente MCP abre o processo e entrega a chave no ambiente,
//! em `FINRAG_API_KEY`. O servidor só guarda o sha256 das chaves aceitas. Fora de produção vale
//! uma chave de demo fixa, recusada com `FINRAG_ENV=production` (AUT-01).

use serde::Deserialize;
use sha2::{Digest, Sha256};

pub const ESCOPO: &str = "mcp:read";
const CHAVE_DEMO: &str = "demo-mcp";

#[derive(Debug, thiserror::Error)]
pub enum ErroAuth {
    #[error(
        "chave ausente: defina FINRAG_API_KEY no bloco env da configuração do cliente MCP \
         (fora de produção, a chave de demo é demo-mcp)"
    )]
    Ausente,
    #[error("chave recusada: FINRAG_API_KEY não corresponde a nenhuma chave cadastrada")]
    Desconhecida,
    #[error("a chave {nome} não tem o escopo {ESCOPO}, exigido por este servidor")]
    SemEscopo { nome: String },
    #[error("arquivo de chaves inválido: {0}")]
    Arquivo(String),
    #[error("com FINRAG_ENV=production, FINRAG_API_KEYS_FILE é obrigatório")]
    ProducaoSemArquivo,
}

/// Quem está usando o servidor. Não guarda a chave.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Identidade {
    pub nome: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Registro {
    nome: String,
    sha256: String,
    escopos: Vec<String>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Chaveiro {
    chaves: Vec<Registro>,
}

impl Chaveiro {
    /// `arquivo` é o conteúdo de `FINRAG_API_KEYS_FILE`, e `ambiente`, o valor de `FINRAG_ENV`.
    pub fn carregar(arquivo: Option<&str>, ambiente: Option<&str>) -> Result<Self, ErroAuth> {
        let producao = ambiente == Some("production");
        let mut chaveiro = match arquivo {
            Some(json) => {
                serde_json::from_str(json).map_err(|e| ErroAuth::Arquivo(e.to_string()))?
            }
            None if producao => return Err(ErroAuth::ProducaoSemArquivo),
            None => Self { chaves: Vec::new() },
        };
        for r in &mut chaveiro.chaves {
            if r.sha256.len() != 64 || !r.sha256.bytes().all(|b| b.is_ascii_hexdigit()) {
                let motivo = format!("o sha256 de {} precisa ter 64 dígitos hexadecimais", r.nome);
                return Err(ErroAuth::Arquivo(motivo));
            }
            r.sha256.make_ascii_lowercase();
        }
        if !producao {
            chaveiro.chaves.push(Registro {
                nome: CHAVE_DEMO.into(),
                sha256: hash(CHAVE_DEMO),
                escopos: vec![ESCOPO.into()],
            });
        }
        Ok(chaveiro)
    }

    pub fn autenticar(&self, chave: Option<&str>) -> Result<Identidade, ErroAuth> {
        let chave = chave
            .map(str::trim)
            .filter(|c| !c.is_empty())
            .ok_or(ErroAuth::Ausente)?;
        let hash = hash(chave);
        let registro = self
            .chaves
            .iter()
            .find(|r| r.sha256 == hash)
            .ok_or(ErroAuth::Desconhecida)?;
        let nome = registro.nome.clone();
        if registro.escopos.iter().any(|e| e == ESCOPO) {
            Ok(Identidade { nome })
        } else {
            Err(ErroAuth::SemEscopo { nome })
        }
    }
}

fn hash(chave: &str) -> String {
    Sha256::digest(chave.as_bytes())
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

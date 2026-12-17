//! Chaves de API no arquivo único do ADR 0012 (AUT-01, AUT-02, MCP-04).
//!
//! O arquivo diz quem é a chave, e os escopos saem da persona, por uma tabela fixa aqui. A API em
//! Python lê o mesmo arquivo. Este servidor exige `mcp:read`, então só a persona `mcp` entra.
//!
//! No stdio não há cabeçalho HTTP: o cliente MCP abre o processo e entrega a chave no ambiente,
//! em `FINRAG_API_KEY`.

use std::collections::HashSet;

use serde::Deserialize;
use serde_json::value::RawValue;
use sha2::{Digest, Sha256};

pub const ESCOPO: &str = "mcp:read";

/// Valem fora de produção, com ou sem arquivo. O nome de cada uma é a própria chave.
const DEMOS: [(&str, Persona); 3] = [
    ("demo-analista", Persona::Analista),
    ("demo-assessor", Persona::Assessor),
    ("demo-mcp", Persona::Mcp),
];

#[derive(Debug, thiserror::Error)]
pub enum ErroAuth {
    #[error(
        "chave ausente: defina FINRAG_API_KEY no bloco env da configuração do cliente MCP \
         (fora de produção, a chave de demo é demo-mcp)"
    )]
    Ausente,
    #[error("chave recusada: FINRAG_API_KEY não corresponde a nenhuma chave cadastrada")]
    Desconhecida,
    #[error(
        "a chave {nome} é da persona {}, que não tem o escopo {ESCOPO}, exigido por este servidor",
        persona.nome()
    )]
    SemEscopo { nome: String, persona: Persona },
    /// A mensagem cita o nome do registro, e nunca a chave nem o hash.
    #[error("arquivo de chaves inválido: {0}")]
    Arquivo(String),
    #[error("com FINRAG_ENV=production, FINRAG_API_KEYS_FILE é obrigatório")]
    ProducaoSemArquivo,
    #[error("FINRAG_ENV inválido: {0:?}. Use development (o padrão) ou production")]
    Ambiente(String),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Persona {
    Analista,
    Assessor,
    Mcp,
}

impl Persona {
    pub fn nome(self) -> &'static str {
        match self {
            Self::Analista => "analista",
            Self::Assessor => "assessor",
            Self::Mcp => "mcp",
        }
    }

    /// Tabela do ADR 0012. A mesma tabela existe na API: mude as duas e o teste de contrato.
    pub fn escopos(self) -> &'static [&'static str] {
        match self {
            Self::Analista => &["research:read", "actions:report"],
            Self::Assessor => &["funds:read", "clients:read", "actions:log"],
            Self::Mcp => &[ESCOPO],
        }
    }

    fn do_nome(nome: &str) -> Option<Self> {
        [Self::Analista, Self::Assessor, Self::Mcp]
            .into_iter()
            .find(|p| p.nome() == nome)
    }
}

/// Quem está usando o servidor. Não guarda a chave.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Identidade {
    pub nome: String,
    pub persona: Persona,
}

/// Uma chave cadastrada, já validada. O hash fica em minúsculas.
#[derive(Clone, PartialEq, Eq)]
pub struct Registro {
    nome: String,
    sha256: String,
    persona: Persona,
}

impl Registro {
    pub fn nome(&self) -> &str {
        &self.nome
    }

    pub fn persona(&self) -> Persona {
        self.persona
    }

    /// Usa o nome ou o hash da chave de demo sem ser a repetição exata dela.
    fn conflita_com(&self, demo: &Self) -> bool {
        (self.nome == demo.nome || self.sha256 == demo.sha256) && self != demo
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ArquivoBruto {
    chaves: Vec<Box<RawValue>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RegistroBruto {
    nome: String,
    sha256: String,
    persona: String,
}

/// Lê e valida o arquivo inteiro: a regra 1 do ADR 0012 e os nomes e hashes reservados da regra 2.
///
/// As mensagens do serde não são repassadas: elas repetem nomes de campo e valores, e um arquivo
/// no formato errado pode ter um hash em qualquer um dos dois.
pub fn ler_registros(json: &str) -> Result<Vec<Registro>, ErroAuth> {
    let bruto: ArquivoBruto = serde_json::from_str(json).map_err(|e| {
        ErroAuth::Arquivo(format!(
            "o conteúdo precisa ser um JSON {{\"chaves\": [...]}}, sem outros campos \
             (linha {}, coluna {})",
            e.line(),
            e.column()
        ))
    })?;
    let mut registros = Vec::with_capacity(bruto.chaves.len());
    let (mut nomes, mut hashes) = (HashSet::new(), HashSet::new());
    let demos = demos();
    for (i, item) in bruto.chaves.iter().enumerate() {
        let registro = ler_registro(item.get(), i + 1)?;
        let nome = &registro.nome;
        if !nomes.insert(nome.clone()) {
            return Err(ErroAuth::Arquivo(format!("o nome {nome} está repetido")));
        }
        if !hashes.insert(registro.sha256.clone()) {
            return Err(ErroAuth::Arquivo(format!(
                "o sha256 da chave {nome} está repetido em outra chave"
            )));
        }
        if demos.iter().any(|d| registro.conflita_com(d)) {
            return Err(ErroAuth::Arquivo(format!(
                "a chave {nome} usa o nome ou o sha256 reservado de uma chave de demo. Use outro \
                 nome e outra chave"
            )));
        }
        registros.push(registro);
    }
    Ok(registros)
}

fn ler_registro(json: &str, posicao: usize) -> Result<Registro, ErroAuth> {
    let bruto: RegistroBruto = serde_json::from_str(json).map_err(|_| {
        ErroAuth::Arquivo(format!(
            "{} precisa ter só os campos nome, sha256 e persona, uma vez cada e em texto (os \
             escopos saem da persona)",
            identificar_registro(json, posicao)
        ))
    })?;
    let nome = bruto.nome;
    if nome.trim().is_empty() {
        return Err(ErroAuth::Arquivo(format!(
            "a chave na posição {posicao} está com o nome vazio"
        )));
    }
    if bruto.sha256.len() != 64 || !bruto.sha256.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(ErroAuth::Arquivo(format!(
            "o sha256 da chave {nome} precisa ter 64 dígitos hexadecimais"
        )));
    }
    let persona = Persona::do_nome(&bruto.persona).ok_or_else(|| {
        ErroAuth::Arquivo(format!(
            "a persona da chave {nome} não existe. Use analista, assessor ou mcp"
        ))
    })?;
    Ok(Registro {
        sha256: bruto.sha256.to_ascii_lowercase(),
        nome,
        persona,
    })
}

/// O nome do registro malformado, quando dá para ler, ou a posição dele na lista.
fn identificar_registro(json: &str, posicao: usize) -> String {
    serde_json::from_str::<serde_json::Value>(json)
        .ok()
        .and_then(|v| Some(format!("a chave {}", v.get("nome")?.as_str()?)))
        .unwrap_or_else(|| format!("a chave na posição {posicao}"))
}

#[derive(Clone)]
pub struct Chaveiro {
    registros: Vec<Registro>,
}

impl std::fmt::Debug for Chaveiro {
    /// Sem os hashes, que não podem ir para o log.
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_list()
            .entries(self.registros.iter().map(Registro::nome))
            .finish()
    }
}

impl Chaveiro {
    /// `arquivo` é o conteúdo de `FINRAG_API_KEYS_FILE`, e `ambiente`, o valor de `FINRAG_ENV`.
    pub fn carregar(arquivo: Option<&str>, ambiente: Option<&str>) -> Result<Self, ErroAuth> {
        let producao = match ambiente {
            None | Some("" | "development") => false,
            Some("production") => true,
            Some(outro) => return Err(ErroAuth::Ambiente(outro.into())),
        };
        let registros = match arquivo {
            Some(json) => ler_registros(json)?,
            None if producao => return Err(ErroAuth::ProducaoSemArquivo),
            None => Vec::new(),
        };
        if producao {
            so_chaves_de_producao(registros)
        } else {
            Ok(com_chaves_de_demo(registros))
        }
    }

    /// A chave precisa existir e ter o escopo `mcp:read`.
    pub fn autenticar(&self, chave: Option<&str>) -> Result<Identidade, ErroAuth> {
        let chave = chave
            .map(str::trim)
            .filter(|c| !c.is_empty())
            .ok_or(ErroAuth::Ausente)?;
        let hash = hash(chave);
        let registro = self
            .registros
            .iter()
            .find(|r| r.sha256 == hash)
            .ok_or(ErroAuth::Desconhecida)?;
        let (nome, persona) = (registro.nome.clone(), registro.persona);
        if persona.escopos().contains(&ESCOPO) {
            Ok(Identidade { nome, persona })
        } else {
            Err(ErroAuth::SemEscopo { nome, persona })
        }
    }
}

/// Regra 3: pelo menos uma chave, e nenhuma com o hash de uma chave de demo.
fn so_chaves_de_producao(registros: Vec<Registro>) -> Result<Chaveiro, ErroAuth> {
    if registros.is_empty() {
        return Err(ErroAuth::Arquivo(
            "em produção, é preciso pelo menos uma chave".into(),
        ));
    }
    let demos = demos();
    match registros
        .iter()
        .find(|r| demos.iter().any(|d| d.sha256 == r.sha256))
    {
        Some(r) => Err(ErroAuth::Arquivo(format!(
            "a chave {} é uma chave de demo, recusada em produção",
            r.nome
        ))),
        None => Ok(Chaveiro { registros }),
    }
}

/// Regra 2: as chaves de demo valem fora de produção, com ou sem arquivo. O `ler_registros` já
/// recusou os conflitos, então o que está no arquivo com o hash de uma demo é a própria demo.
fn com_chaves_de_demo(mut registros: Vec<Registro>) -> Chaveiro {
    for demo in demos() {
        if !registros.contains(&demo) {
            registros.push(demo);
        }
    }
    Chaveiro { registros }
}

fn demos() -> [Registro; 3] {
    DEMOS.map(|(chave, persona)| Registro {
        nome: chave.into(),
        sha256: hash(chave),
        persona,
    })
}

fn hash(chave: &str) -> String {
    Sha256::digest(chave.as_bytes())
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

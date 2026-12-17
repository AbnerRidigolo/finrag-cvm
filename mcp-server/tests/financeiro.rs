//! Companhias, indicadores e demonstrações lidos do ouro (MCP-03, MCP-05).

mod comum;

use comum::amostra;
use finrag_mcp_server::{
    entrada::{ErroFerramenta, ler},
    financeiro::{FinanceiroSaida, consultar_financeiro},
};
use serde_json::{Value, json};

fn chamar(args: Value) -> Result<FinanceiroSaida, ErroFerramenta> {
    let Value::Object(args) = args else {
        panic!("os argumentos são um objeto")
    };
    consultar_financeiro(&amostra(), ler(args)?)
}

fn erro(args: Value) -> String {
    chamar(args).unwrap_err().to_string()
}

#[test]
fn companhias_traz_os_identificadores() {
    let s = chamar(json!({"consulta": "companhias"})).unwrap();
    let cias = s.companhias.unwrap();
    assert_eq!((cias.len(), s.total, s.proximo_deslocamento), (4, 4, None));
    let energia = cias.iter().find(|c| c.cd_cvm == 90002).unwrap();
    assert_eq!(energia.cnpj, "99000002000148");
    assert_eq!(energia.tickers, ["EXEN3"]);
    assert!(s.data_version.is_some());
}

#[test]
fn companhia_por_ticker_cnpj_ou_codigo_cvm() {
    for id in [
        "EXPL4",
        "expl3",
        "99000001000101",
        "99.000.001/0001-01",
        "90001",
        "090001",
    ] {
        let s = chamar(json!({"consulta": "indicadores", "companhia": id, "limite": 1})).unwrap();
        assert_eq!(s.companhia.unwrap().cd_cvm, 90001, "{id}");
    }
}

#[test]
fn indicadores_do_trimestre_batem_com_o_ouro() {
    let s = chamar(json!({
        "consulta": "indicadores", "companhia": "EXPL3",
        "inicio": "2025-09-30", "fim": "2025-12-31"
    }))
    .unwrap();
    let i = s.indicadores.unwrap();
    assert_eq!((i.len(), s.total), (2, 2));
    assert_eq!(i[0].trimestre, "2025-12-31");
    assert_eq!(i[0].receita, Some(1_700_000.0));
    assert_eq!(i[0].ebitda, Some(425_000.0));
    assert!((i[0].roe.unwrap() - 0.112_727).abs() < 1e-6);
    assert!(i[0].motivo_nulo.is_empty());
}

/// Um nulo sem explicação viraria "não tem dívida" ou zero na resposta do agente.
#[test]
fn indicador_nulo_vem_com_o_motivo() {
    let s = chamar(json!({"consulta": "indicadores", "companhia": "BEXP4", "fim": "2024-03-31"}))
        .unwrap();
    let i = &s.indicadores.unwrap()[0];
    assert_eq!(i.ebitda, None);
    assert_eq!(
        i.motivo_nulo,
        ["instituicao_financeira", "janela_roe_incompleta"]
    );
}

/// A DRE do ITR traz o trimestre isolado e o acumulado com a mesma data final.
#[test]
fn dre_separa_o_trimestre_do_acumulado() {
    let s = chamar(json!({
        "consulta": "demonstracao", "companhia": "EXPL3", "demonstracao": "DRE",
        "conta": "3.01", "inicio": "2025-09-30", "fim": "2025-09-30"
    }))
    .unwrap();
    let mut linhas: Vec<_> = s
        .contas
        .unwrap()
        .into_iter()
        .map(|c| (c.meses, c.valor))
        .collect();
    linhas.sort_by_key(|l| l.0);
    assert_eq!(linhas, [(Some(3), 1_600_000.0), (Some(9), 4_500_000.0)]);
}

#[test]
fn comparativo_inclui_o_exercicio_anterior() {
    let base = json!({
        "consulta": "demonstracao", "companhia": "EXPL3", "demonstracao": "DRE",
        "conta": "3.01", "inicio": "2025-09-30", "fim": "2025-09-30", "comparativo": true
    });
    let contas = chamar(base).unwrap().contas.unwrap();
    assert_eq!(contas.len(), 3);
    assert!(
        contas
            .iter()
            .any(|c| c.exercicio == "PENULTIMO" && c.valor == 3_300_000.0)
    );
}

#[test]
fn saldo_do_balanco_nao_tem_meses() {
    let s = chamar(json!({
        "consulta": "demonstracao", "companhia": "EXPL3", "demonstracao": "BPA",
        "conta": "1", "fim": "2024-03-31"
    }))
    .unwrap();
    assert!(s.contas.unwrap().iter().all(|c| c.meses.is_none()));
}

#[test]
fn conta_filtra_a_propria_e_as_filhas() {
    let s = chamar(json!({
        "consulta": "demonstracao", "companhia": "EXPL3", "demonstracao": "BPA",
        "conta": "1.01", "fim": "2024-03-31"
    }))
    .unwrap();
    let codigos: Vec<_> = s.contas.unwrap().into_iter().map(|c| c.conta).collect();
    assert!(codigos.contains(&"1.01".to_string()) && codigos.len() > 1);
    assert!(
        codigos
            .iter()
            .all(|c| c == "1.01" || c.starts_with("1.01.")),
        "{codigos:?}"
    );
}

#[test]
fn paginas_da_demonstracao_nao_repetem_linha() {
    let (mut vistas, mut total) = (std::collections::HashSet::new(), 0);
    let mut proximo = Some(0);
    while let Some(d) = proximo {
        let s = chamar(json!({
            "consulta": "demonstracao", "companhia": "EXPL3", "demonstracao": "DRE",
            "comparativo": true, "limite": 40, "deslocamento": d
        }))
        .unwrap();
        for c in s.contas.unwrap() {
            let chave = (
                c.data_referencia,
                c.documento,
                c.exercicio,
                c.inicio,
                c.fim,
                c.conta,
            );
            assert!(vistas.insert(chave), "linha repetida");
        }
        (proximo, total) = (s.proximo_deslocamento, s.total);
    }
    assert!(total > 40);
    assert_eq!(vistas.len(), total as usize);
}

#[test]
fn nome_no_lugar_do_ticker_sugere_o_identificador() {
    let e = erro(json!({"consulta": "indicadores", "companhia": "exemplo energia"}));
    assert!(e.contains("EXEN3") && !e.contains("EXPL3"), "{e}");
}

#[test]
fn companhia_desconhecida_manda_listar() {
    let e = erro(json!({"consulta": "indicadores", "companhia": "XXXX3"}));
    assert!(e.contains("XXXX3") && e.contains("companhias"), "{e}");
}

/// O `%` e o `_` não podem virar curinga na busca por nome.
#[test]
fn curinga_na_companhia_nao_casa_com_nada() {
    for id in ["%", "_", "' OR 1=1 --", ""] {
        let e = erro(json!({"consulta": "indicadores", "companhia": id}));
        assert!(e.contains("companhia") && !e.contains("EXPL3"), "{id}: {e}");
    }
}

#[test]
fn consulta_desconhecida_lista_as_opcoes() {
    let e = erro(json!({"consulta": "balanco"}));
    assert!(
        e.contains("consulta") && e.contains("companhias") && e.contains("demonstracao"),
        "{e}"
    );
}

#[test]
fn falta_de_companhia_ou_demonstracao_e_nomeada() {
    let e = erro(json!({"consulta": "indicadores"}));
    assert!(e.contains("companhia"), "{e}");
    let e = erro(json!({"consulta": "demonstracao", "companhia": "EXPL3"}));
    assert!(e.contains("demonstracao") && e.contains("DRE"), "{e}");
}

/// Ignorar um filtro em silêncio faria o agente ler a resposta errada como filtrada.
#[test]
fn filtro_que_nao_se_aplica_e_erro() {
    let e = erro(json!({"consulta": "indicadores", "companhia": "EXPL3", "conta": "3.01"}));
    assert!(e.contains("conta") && e.contains("demonstracao"), "{e}");
    let e = erro(json!({"consulta": "companhias", "companhia": "EXPL3"}));
    assert!(e.contains("companhia"), "{e}");
}

#[test]
fn codigo_de_conta_invalido_mostra_o_formato() {
    for conta in ["receita", "3.", "3.01%"] {
        let e = erro(json!({
            "consulta": "demonstracao", "companhia": "EXPL3", "demonstracao": "DRE", "conta": conta
        }));
        assert!(e.contains(conta) && e.contains("3.01"), "{e}");
    }
}

/// Vazio tem duas causas possíveis, e o agente precisa saber qual é.
#[test]
fn demonstracao_sem_linhas_diz_o_que_a_companhia_tem() {
    let s = chamar(json!({
        "consulta": "demonstracao", "companhia": "EXEN3", "demonstracao": "DFC_MI"
    }))
    .unwrap();
    assert_eq!(s.total, 0);
    let aviso = s.aviso.unwrap();
    assert!(aviso.contains("DFC_MD"), "{aviso}");
}

//! Séries do Banco Central lidas do ouro (MCP-03, MCP-05).

mod comum;

use comum::amostra;
use finrag_mcp_server::{
    entrada::{ErroFerramenta, ler},
    macro_bcb::{SerieMacroSaida, serie_macro},
};
use serde_json::{Value, json};

fn chamar(args: Value) -> Result<SerieMacroSaida, ErroFerramenta> {
    let Value::Object(args) = args else {
        panic!("os argumentos são um objeto")
    };
    serie_macro(&amostra(), ler(args)?)
}

fn erro(args: Value) -> String {
    chamar(args).unwrap_err().to_string()
}

#[test]
fn ultimo_valor_com_limite_1() {
    let s = chamar(json!({"serie": "ipca", "limite": 1})).unwrap();
    assert_eq!((s.codigo, s.unidade.as_str()), (433, "% a.m."));
    assert_eq!(s.pontos.len(), 1);
    assert_eq!(s.pontos[0].data, "2025-12-01");
    assert_eq!((s.total, s.proximo_deslocamento), (3, Some(1)));
    assert!(s.data_version.is_some());
}

#[test]
fn valores_batem_com_os_do_ouro() {
    let s = chamar(json!({"serie": "cdi", "inicio": "2025-10-09", "fim": "2025-10-10"})).unwrap();
    let pontos: Vec<_> = s
        .pontos
        .iter()
        .map(|p| (p.data.as_str(), p.valor))
        .collect();
    assert_eq!(pontos, [("2025-10-10", 0.055031), ("2025-10-09", 0.055031)]);
    assert_eq!((s.total, s.proximo_deslocamento), (2, None));
}

#[test]
fn paginas_cobrem_a_serie_sem_repetir() {
    let mut datas = Vec::new();
    let mut deslocamento = Some(0);
    while let Some(d) = deslocamento {
        let s = chamar(json!({"serie": "selic", "limite": 25, "deslocamento": d})).unwrap();
        datas.extend(s.pontos.into_iter().map(|p| p.data));
        deslocamento = s.proximo_deslocamento;
    }
    assert_eq!(datas.len(), 60);
    assert!(
        datas.windows(2).all(|p| p[0] > p[1]),
        "do mais recente ao mais antigo"
    );
}

#[test]
fn nome_da_serie_aceita_maiusculas_e_espacos() {
    assert_eq!(chamar(json!({"serie": " CDI "})).unwrap().serie, "cdi");
}

#[test]
fn janela_sem_dados_informa_a_cobertura() {
    let s = chamar(json!({"serie": "ipca", "inicio": "2030-01-01"})).unwrap();
    assert!(s.pontos.is_empty());
    assert_eq!(
        (s.cobertura_inicio.as_str(), s.cobertura_fim.as_str()),
        ("2025-10-01", "2025-12-01")
    );
}

#[test]
fn serie_desconhecida_lista_as_disponiveis() {
    let e = erro(json!({"serie": "igpm"}));
    assert!(e.contains("igpm"), "{e}");
    for s in ["cdi", "dolar_venda", "ipca", "selic", "selic_meta"] {
        assert!(e.contains(s), "{e}");
    }
}

/// A entrada é valor de parâmetro, nunca SQL.
#[test]
fn sql_na_entrada_e_so_um_nome_desconhecido() {
    let e = erro(json!({"serie": "cdi' OR '1'='1"}));
    assert!(e.contains("não existe"), "{e}");
}

#[test]
fn data_invalida_diz_o_campo_e_o_formato() {
    for data in ["31/12/2025", "2025-02-30", "2025-1-1"] {
        let e = erro(json!({"serie": "cdi", "inicio": data}));
        assert!(
            e.contains("inicio") && e.contains(data) && e.contains("AAAA-MM-DD"),
            "{e}"
        );
    }
}

#[test]
fn janela_invertida_e_erro() {
    let e = erro(json!({"serie": "cdi", "inicio": "2025-12-31", "fim": "2025-01-01"}));
    assert!(e.contains("inicio") && e.contains("fim"), "{e}");
}

#[test]
fn limite_fora_da_faixa_diz_a_faixa() {
    for limite in [0, 501] {
        let e = erro(json!({"serie": "cdi", "limite": limite}));
        assert!(e.contains("limite") && e.contains("1 a 500"), "{e}");
    }
}

#[test]
fn tipo_errado_diz_o_campo() {
    let e = erro(json!({"serie": "cdi", "limite": "dez"}));
    assert!(e.contains("limite"), "{e}");
}

#[test]
fn campo_desconhecido_lista_os_aceitos() {
    let e = erro(json!({"serie": "cdi", "data_inicial": "2025-01-01"}));
    assert!(e.contains("data_inicial") && e.contains("`inicio`"), "{e}");
}

#[test]
fn campo_obrigatorio_ausente_e_nomeado() {
    let e = erro(json!({}));
    assert!(e.contains("serie"), "{e}");
}

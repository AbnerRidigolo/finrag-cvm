# 0008 · Indicadores por mapa de contas, trimestre por diferença de acumulados e bancos

## Status

Aceito (2026-12-15). Decisão D2 do plano da Fase 2, com a correção do Abner sobre o trimestre isolado.

## Contexto

DAT-06 pede um `fato_indicador_trimestral` com receita, EBITDA, lucro líquido, margens, dívida líquida e ROE. Três fatos das fontes reais pesam:
- **O plano de contas não é o mesmo para todos.** Conferido no ITR real de 2019: na Vale, a DRE 3.01 é receita, a 3.05 é EBIT e a 3.11 é o lucro. No Itaú, a 3.01 é "Receitas da Intermediação Financeira", o lucro está na 3.09 e não existe EBIT. O universo tem quatro bancos (Itaú, Bradesco, BTG e Banco do Brasil).
- **A DFC no ITR vem só acumulada no ano.** A depreciação e a amortização, que entram no EBITDA, estão na DFC pelo método indireto (6.01.01.*), com descrição livre.
- **A DFP é anual.** Não existe ITR do 4º trimestre.

## Decisão

- **Mapa de contas como seed** (`mapa_contas.csv`), com indicador, plano (`geral` ou `financeiro`), `natureza` (`fluxo` ou `saldo`), demonstração, código e regex da descrição. Instituição financeira é a companhia cuja DRE 3.01 contém "Intermediação Financeira".
- **Contas de fluxo (DRE e DFC):** o trimestre isolado sai da diferença de acumulados no ano. Q1 = 3M, Q2 = 6M − 3M, Q3 = 9M − 6M, Q4 = DFP − 9M. Se falta o acumulado anterior, o trimestre fica nulo, com `motivo_nulo = 'acumulado_anterior_ausente'`.
- **Contas de saldo (BPA e BPP):** valem o saldo no fim do período, sem subtração. O Q4 do balanço é o saldo da DFP em 31/12.
- **EBITDA = EBIT + |D&A|**, com a D&A da DFC indireta. Sem DFC indireta, o EBITDA fica nulo (`sem_dfc_indireto`).
- **Bancos:** EBITDA, margem bruta, margem EBITDA e dívida líquida ficam nulos, com `motivo_nulo = 'instituicao_financeira'`. Receita, lucro e ROE continuam.

## Alternativas consideradas

- **Códigos de conta fixos.** Dariam números errados em silêncio para os bancos.
- **EBITDA divulgado pela companhia.** Não está nos dados estruturados da CVM. Viria do press-release em PDF, sem padrão.
- **Trimestre isolado pelas linhas da DRE do próprio ITR.** A DRE traz o trimestre isolado, mas a DFC não. Usar a mesma regra nas duas mantém o EBITDA coerente.

## Consequências

- Os indicadores são reproduzíveis a partir da prata e testados contra valores calculados à mão nas fixtures. Estão cobertos o Q4 por diferença, a depreciação trimestral e o balanço do Q4 sem subtração.
- **Ressalva:** é uma aproximação. O EBITDA aqui não é o "EBITDA ajustado" que as companhias divulgam, e a regex da D&A pode deixar de fora uma conta com descrição incomum. Um número que diverge do release deve ser explicado por essa diferença, não escondido.

## Requisitos

- `DAT-06`: indicadores trimestrais no ouro.
- `DAT-07`: checagem ativo = passivo + PL, com tolerância de 0,5%.

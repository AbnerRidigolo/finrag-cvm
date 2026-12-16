# 0011 · Fundos sem classe na dimensão e quarentena de cota no ouro

## Status

Aceito (2026-12-16). Decidido pelo Abner depois do diagnóstico da primeira carga real do ouro.

## Contexto

A primeira carga real (data de referência 2026-12-15, 12.360.305 linhas do informe diário de 2025-01 a 2026-12) chegou ao `dbt build` e teve a promoção bloqueada por dois testes (DAT-07). Os dois refletiam a realidade da CVM, não um erro de ingestão:

- **`relationships` de `fato_cota_diaria` para `dim_fundo_classe`: 1.085.741 linhas.** Eram 5.201 CNPJs do informe sem classe em `registro_classe`. Desses, 5.198 são fundos de `registro_fundo` sem nenhuma classe registrada, quase todos com situação `Cancelado`: fundos encerrados antes de se adaptar à Resolução 175, que seguem no histórico do informe pelo CNPJ do fundo. Só 3 não aparecem em cadastro nenhum.
- **`cota_positiva`: 56.879 linhas com cota ≤ 0.** 45.230 são cota zero, quase sempre com PL zero e zero cotistas (informe de fundo inativo); 11.605 são cota negativa com PL negativo (fundo com patrimônio negativo). O teste supunha que toda cota informada é positiva.

A dimensão tinha uma linha por CNPJ de classe e nada para o fundo sem classe; o teste de cota não distinguia dado real estranho de dado incoerente.

## Decisão

Ajustar o modelo e os testes ao que a fonte publica, mantendo o gate para o que de fato não fecha.

- **`dim_fundo_classe` ganha a coluna `origem`.** `classe` para as classes da Resolução 175, como antes; `fundo_sem_classe` para o fundo de `registro_fundo` sem nenhuma classe, com o CNPJ do fundo em `cnpj_classe` e os campos de classe nulos. Segue uma linha por `cnpj_classe` (teste `unique`).
- **Regra de coerência da cota** (macro `cota_incoerente`): `cota × cotas = PL` com cotas ≥ 0. PL positivo exige cota positiva; PL negativo exige cota negativa; com PL zero, qualquer cota publicada é coerente (nenhuma cota em circulação). Linha incoerente sai de `fato_cota_diaria` e vai para `ouro.quarentena_cota_diaria`, com `motivo = 'sinal_da_cota_diverge_do_pl'`. O teste `cota_coerente_com_pl` confere que nenhuma chegou ao fato.
- **CNPJ desconhecido** (teste `cota_classe_conhecida`, no lugar do `relationships`): conta os CNPJs distintos do fato fora da dimensão. Até 10 é aviso, acima disso a promoção para.

Na carga real a regra põe 269 linhas na quarentena: 225 com cota positiva e PL negativo, 39 com cota negativa e PL positivo, 4 com cota zero e PL positivo e 1 com cota zero e PL negativo.

## Alternativas consideradas

- **Rebaixar os dois testes para `warn`.** É mais rápido, mas o ouro ficaria com chave estrangeira órfã e o gate deixaria de pegar uma regressão real (por exemplo, uma carga que perde o `registro_classe` inteiro).
- **Quarentena na prata, no contrato de `cvm_fundos`.** A quarentena da prata trata de contrato (nulo, tipo, chave divergente), não de regra de domínio. E tirar da prata o informe dos fundos cancelados apagaria um histórico que a CVM publica e que pode ser perguntado.
- **Exigir cota estritamente positiva e mandar o resto para a quarentena.** Mandaria 56.879 linhas reais (fundo inativo, PL negativo) para fora do fato e esconderia a situação desses fundos.

## Consequências

- O gate volta a valer na carga real e continua parando o que não fecha. O limite de 10 CNPJs desconhecidos é arbitrário. A carga de 2026-12-15 tem 3, e a contagem aparece no log do `dbt build` como aviso.
- A dimensão mistura duas granularidades (classe e fundo). Quem agrega por classe precisa filtrar `origem = 'classe'` quando quiser só as classes da Resolução 175.
- `quarentena_cota_diaria` entra no `data_version` (é uma tabela do schema `ouro`) e na contagem de `scripts/medir_dados.py`, publicada em `data/eval/results/dados.md`.
- A amostra versionada foi regerada: `data_version` `399291834d40ebc1` (antes `ad2024fe9fe28dcf`). Os resultados já publicados guardam no envelope o `data_version` com que rodaram.

## Requisitos

`DAT-06` (modelos do ouro), `DAT-07` (testes e checagens de domínio bloqueiam a promoção), `DAT-10` (amostra versionada). Origem: seção do ouro do design e ADR 0007.

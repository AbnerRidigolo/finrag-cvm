-- Versão dos dados servidos (DAT-08). O dbt cria a tabela vazia; promover() grava a linha
-- depois que todos os testes passam, com o histórico das versões anteriores.
select
    cast(null as varchar) as data_version,
    cast(null as timestamp) as criado_em,
    cast(null as varchar) as "commit",
    cast(null as json) as fontes
where false

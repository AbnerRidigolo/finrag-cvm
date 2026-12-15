-- Demonstrações das companhias do universo, uma linha por conta (DAT-06).
-- Só a última versão (DAT-05). Por documento e demonstração, só o consolidado quando ele
-- existe; o individual quando não existe.
with dem as (
    select *
    from {{ ref('stg_demonstracao') }}
    where cnpj_cia in (select cnpj_cia from {{ ref('stg_companhia') }})
),

visao as (
    select cnpj_cia, doc, dt_refer, demonstracao, bool_or(consolidado) as usa_consolidado
    from dem
    group by all
)

select
    md5(concat_ws('|',
        d.cnpj_cia, d.doc, d.dt_refer, d.demonstracao, d.ordem_exerc,
        coalesce(cast(d.dt_ini_exerc as varchar), ''), d.dt_fim_exerc, d.cd_conta
    )) as id_linha,
    d.cnpj_cia,
    d.cd_cvm,
    d.doc,
    d.dt_refer,
    d.versao,
    d.demonstracao,
    d.consolidado,
    d.ordem_exerc,
    d.dt_ini_exerc,
    d.dt_fim_exerc,
    d.cd_conta,
    d.ds_conta,
    d.escala,
    d.vl_conta,
    d.valor
from dem as d
inner join visao as v using (cnpj_cia, doc, dt_refer, demonstracao)
where d.consolidado = v.usa_consolidado
order by d.cnpj_cia, d.dt_refer, d.doc, d.demonstracao, d.ordem_exerc, d.dt_ini_exerc, d.cd_conta

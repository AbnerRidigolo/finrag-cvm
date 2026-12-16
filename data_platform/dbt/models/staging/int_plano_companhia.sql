-- Plano de contas de cada companhia (decisão D2). Instituição financeira é quem tem
-- "Intermediação Financeira" na descrição da conta 3.01 da DRE.
select
    cnpj_cia,
    coalesce(
        bool_or(
            demonstracao = 'DRE'
            and cd_conta = '3.01'
            and strip_accents(lower(ds_conta)) like '%intermediacao financeira%'
        ),
        false
    ) as instituicao_financeira
from {{ ref('stg_demonstracao') }}
group by cnpj_cia

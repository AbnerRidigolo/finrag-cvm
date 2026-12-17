-- DAT-07: ativo total (BPA 1) = passivo total + PL (BPP 2), com tolerância relativa de 0,5%
-- (var tolerancia_balanco), por companhia e período. Devolve as linhas que violam.
with saldos as (
    select
        cnpj_cia,
        doc,
        dt_refer,
        sum(valor) filter (where demonstracao = 'BPA' and cd_conta = '1') as ativo,
        sum(valor) filter (where demonstracao = 'BPP' and cd_conta = '2') as passivo_pl
    from {{ ref('fato_demonstracao') }}
    where demonstracao in ('BPA', 'BPP')
        and cd_conta in ('1', '2')
        and ordem_exerc = 'ULTIMO'
        and dt_fim_exerc = dt_refer
    group by all
)

select *
from saldos
where abs(ativo - passivo_pl)
    > {{ var('tolerancia_balanco') }} * greatest(abs(ativo), abs(passivo_pl))

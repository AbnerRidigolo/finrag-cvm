-- Indicadores por companhia e trimestre (DAT-06, decisão D2).
--
-- Contas de fluxo (DRE e DFC): o trimestre isolado sai por diferença de acumulados no ano.
-- Q1 = 3M, Q2 = 6M - 3M, Q3 = 9M - 6M, Q4 = DFP - 9M. A DFC do ITR só vem acumulada; a DRE
-- também traz o isolado, mas as duas usam a mesma regra. Sem o acumulado anterior, o
-- trimestre fica nulo (motivo acumulado_anterior_ausente).
-- Contas de saldo (BPA e BPP): o saldo no fim do período, sem subtração. O Q4 é a DFP.
-- A natureza de cada indicador vem do seed mapa_contas.
with dem as (
    select *
    from {{ ref('fato_demonstracao') }}
    where ordem_exerc = 'ULTIMO' and dt_fim_exerc = dt_refer
),

plano as (
    select * from {{ ref('int_plano_companhia') }}
),

periodos as (
    select
        cnpj_cia,
        dt_refer as trimestre,
        bool_or(demonstracao = 'DFC_MI') as tem_dfc_mi
    from dem
    group by all
),

linhas as (
    select d.cnpj_cia, d.dt_ini_exerc, d.dt_fim_exerc, m.indicador, m.natureza, d.valor
    from dem as d
    inner join plano as p using (cnpj_cia)
    inner join {{ ref('mapa_contas') }} as m
        on m.plano = case when p.instituicao_financeira then 'financeiro' else 'geral' end
        and m.demonstracao = d.demonstracao
        and d.cd_conta like replace(m.cd_conta, '*', '%')
        and (m.ds_conta_regex is null or regexp_matches(d.ds_conta, m.ds_conta_regex, 'i'))
),

acumulado as (
    select cnpj_cia, indicador, dt_fim_exerc as trimestre, sum(valor) as valor
    from linhas
    where natureza = 'fluxo' and dt_ini_exerc = make_date(year(dt_fim_exerc), 1, 1)
    group by all
),

fluxo as (
    select
        a.cnpj_cia,
        a.indicador,
        a.trimestre,
        case when month(a.trimestre) = 3 then a.valor else a.valor - ant.valor end as valor,
        month(a.trimestre) > 3 and ant.valor is null as falta_anterior
    from acumulado as a
    left join acumulado as ant
        on ant.cnpj_cia = a.cnpj_cia
        and ant.indicador = a.indicador
        and ant.trimestre = last_day(a.trimestre - interval 3 month)
),

saldo as (
    select cnpj_cia, indicador, dt_fim_exerc as trimestre, sum(valor) as valor, false as falta_anterior
    from linhas
    where natureza = 'saldo'
    group by all
),

valores as (
    select * from fluxo
    union all by name
    select * from saldo
),

pivo as (
    select
        p.cnpj_cia,
        p.trimestre,
        p.tem_dfc_mi,
        max(v.valor) filter (where v.indicador = 'receita') as receita,
        max(v.valor) filter (where v.indicador = 'custo') as custo,
        max(v.valor) filter (where v.indicador = 'ebit') as ebit,
        max(v.valor) filter (where v.indicador = 'depreciacao_amortizacao') as depreciacao_amortizacao,
        max(v.valor) filter (where v.indicador = 'lucro_liquido') as lucro_liquido,
        max(v.valor) filter (where v.indicador = 'pl') as pl,
        max(v.valor) filter (where v.indicador = 'divida_bruta') as divida_bruta,
        max(v.valor) filter (where v.indicador = 'caixa') as caixa,
        coalesce(bool_or(v.falta_anterior), false) as falta_anterior
    from periodos as p
    left join valores as v using (cnpj_cia, trimestre)
    group by all
),

janela as (
    select
        *,
        sum(lucro_liquido) over w as lucro_4t,
        count(lucro_liquido) over w as n_lucro,
        min(trimestre) over w as inicio_janela
    from pivo
    window w as (partition by cnpj_cia order by trimestre rows between 3 preceding and current row)
),

calc as (
    select
        j.*,
        pl.instituicao_financeira as financeira,
        case
            when j.n_lucro = 4
                and j.inicio_janela = last_day(j.trimestre - interval 9 month)
                and (ini.pl + j.pl) <> 0
                then cast(j.lucro_4t as double) / ((cast(ini.pl as double) + cast(j.pl as double)) / 2)
        end as roe
    from janela as j
    inner join plano as pl using (cnpj_cia)
    left join pivo as ini
        on ini.cnpj_cia = j.cnpj_cia
        and ini.trimestre = last_day(j.trimestre - interval 12 month)
),

final as (
    select
        *,
        case
            when not financeira and tem_dfc_mi
                then ebit + abs(depreciacao_amortizacao)
        end as ebitda
    from calc
)

select
    cnpj_cia,
    trimestre,
    receita,
    custo,
    ebit,
    depreciacao_amortizacao,
    ebitda,
    lucro_liquido,
    case
        when not financeira and receita <> 0
            then (cast(receita as double) - abs(cast(custo as double))) / cast(receita as double)
    end as margem_bruta,
    case when receita <> 0 then cast(ebitda as double) / cast(receita as double) end as margem_ebitda,
    case when receita <> 0 then cast(lucro_liquido as double) / cast(receita as double) end as margem_liquida,
    pl,
    divida_bruta,
    caixa,
    case when not financeira then divida_bruta - caixa end as divida_liquida,
    roe,
    nullif(concat_ws(';',
        case when financeira then 'instituicao_financeira' end,
        case when falta_anterior then 'acumulado_anterior_ausente' end,
        case when not financeira and not tem_dfc_mi then 'sem_dfc_indireto' end,
        case
            when not financeira and tem_dfc_mi and not falta_anterior
                and depreciacao_amortizacao is null
                then 'depreciacao_nao_encontrada'
        end,
        case when roe is null then 'janela_roe_incompleta' end
    ), '') as motivo_nulo
from final
order by cnpj_cia, trimestre

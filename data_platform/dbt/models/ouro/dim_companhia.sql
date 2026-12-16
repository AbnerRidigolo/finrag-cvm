-- Companhias do universo (DAT-06). Tickers vêm dos seeds: o universo real (universo.yaml)
-- e as companhias fictícias da amostra.
with tickers as (
    select cnpj, string_split(tickers, ' ') as tickers from {{ ref('universo_tickers') }}
    union all
    select cnpj, string_split(tickers, ' ') as tickers from {{ ref('universo_ficticio') }}
)

select
    c.cnpj_cia,
    c.cd_cvm,
    c.denom_social as nome,
    c.denom_comerc,
    c.setor_ativ as setor,
    c.situacao,
    coalesce(p.instituicao_financeira, false) as instituicao_financeira,
    t.tickers
from {{ ref('stg_companhia') }} as c
left join {{ ref('int_plano_companhia') }} as p using (cnpj_cia)
left join tickers as t on t.cnpj = c.cnpj_cia
order by c.cnpj_cia

-- Séries do SGS do Banco Central (DAT-06).
select
    serie || '|' || cast(data as varchar) as id_ponto,
    codigo,
    serie,
    data,
    valor,
    unidade,
    periodicidade
from {{ ref('stg_sgs') }}
order by serie, data

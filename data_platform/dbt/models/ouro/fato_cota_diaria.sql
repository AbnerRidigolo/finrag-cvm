-- Informe diário por classe e subclasse (DAT-06).
select
    md5(concat_ws('|', cnpj_fundo_classe, id_subclasse, dt_comptc)) as id_cota,
    cnpj_fundo_classe,
    id_subclasse,
    dt_comptc,
    tp_fundo_classe,
    vl_quota,
    vl_patrim_liq,
    captc_dia,
    resg_dia,
    nr_cotst,
    vl_total
from {{ ref('stg_inf_diario') }}
order by cnpj_fundo_classe, id_subclasse, dt_comptc

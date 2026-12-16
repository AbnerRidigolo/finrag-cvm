-- Informe diário por classe e subclasse (DAT-06). A linha em que o sinal da cota contradiz o
-- do PL não fecha (cota x cotas = PL, cotas >= 0) e vai para `quarentena_cota_diaria`
-- (DAT-07). PL zero (nenhuma cota) e cota negativa com PL negativo são dados reais e ficam.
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
where not {{ cota_incoerente('vl_quota', 'vl_patrim_liq') }}
order by cnpj_fundo_classe, id_subclasse, dt_comptc

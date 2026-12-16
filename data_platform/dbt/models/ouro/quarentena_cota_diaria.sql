-- Linhas do informe diário fora de `fato_cota_diaria` por regra de domínio (DAT-07). Ficam
-- aqui com o motivo, para contagem no relatório da carga, em vez de sumirem.
select
    *,
    'sinal_da_cota_diverge_do_pl' as motivo
from {{ ref('stg_inf_diario') }}
where {{ cota_incoerente('vl_quota', 'vl_patrim_liq') }}
order by cnpj_fundo_classe, id_subclasse, dt_comptc

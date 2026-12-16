-- DAT-07: no fato, o sinal da cota bate com o do PL (macro cota_incoerente). PL zero e PL
-- negativo com cota negativa são dados reais da CVM; o resto vai para a quarentena.
select *
from {{ ref('fato_cota_diaria') }}
where {{ cota_incoerente('vl_quota', 'vl_patrim_liq') }}

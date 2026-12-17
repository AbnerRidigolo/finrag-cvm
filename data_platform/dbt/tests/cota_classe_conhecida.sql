-- DAT-07: todo CNPJ do informe diário está em dim_fundo_classe (como classe ou como fundo sem
-- classe). Na carga de 2026-12-15, 3 CNPJs não estavam em cadastro nenhum: até 10 é aviso
-- (a CVM publica o informe antes do cadastro); acima disso a promoção para.
{{ config(warn_if='>0', error_if='>10') }}
select distinct f.cnpj_fundo_classe
from {{ ref('fato_cota_diaria') }} as f
left join {{ ref('dim_fundo_classe') }} as d on d.cnpj_classe = f.cnpj_fundo_classe
where d.cnpj_classe is null

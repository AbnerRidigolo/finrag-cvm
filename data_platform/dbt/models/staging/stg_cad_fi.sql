-- cad_fi (anterior à Resolução 175): o registro mais recente de cada fundo.
select *
from {{ source('cvm_fundos', 'cad_fi') }}
qualify row_number() over (partition by cnpj_fundo order by dt_reg desc nulls last) = 1

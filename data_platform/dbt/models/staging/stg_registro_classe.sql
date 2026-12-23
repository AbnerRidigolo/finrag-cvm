-- Uma linha por CNPJ de classe: o registro mais recente.
select *
from {{ source('cvm_fundos', 'registro_classe') }}
qualify row_number() over (partition by cnpj_classe order by id_registro_classe desc) = 1

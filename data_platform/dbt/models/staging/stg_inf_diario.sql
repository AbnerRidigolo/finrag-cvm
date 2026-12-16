-- O hive_partitioning devolve ano_mes como BIGINT; o contrato diz int32.
select * replace (cast(ano_mes as integer) as ano_mes)
from {{ source('cvm_fundos', 'inf_diario') }}

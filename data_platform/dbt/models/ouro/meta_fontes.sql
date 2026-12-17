-- Maior _data_ref de cada fonte: base do teste de frescor e do campo fontes do data_version.
select 'cvm_companhias' as fonte, max(_data_ref) as data_ref
from {{ source('cvm_companhias', 'demonstracao') }}
union all
select 'cvm_fundos' as fonte, max(_data_ref) as data_ref
from {{ source('cvm_fundos', 'inf_diario') }}
union all
select 'bcb' as fonte, max(_data_ref) as data_ref
from {{ source('bcb', 'sgs') }}

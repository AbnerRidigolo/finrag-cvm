-- registro_fundo tem uma linha por fundo e gestor (contrato cvm_fundos v2: fundo cogerido).
-- O ouro guarda uma linha por fundo: o gestor de menor CNPJ e quantos gestores o fundo tem.
-- O grafo (DAT-11) liga o fundo a todos os gestores, lendo o registro direto.
select
    *,
    count(*) over (partition by id_registro_fundo) as n_gestores
from {{ source('cvm_fundos', 'registro_fundo') }}
qualify row_number() over (
    partition by id_registro_fundo order by cnpj_gestor nulls last
) = 1

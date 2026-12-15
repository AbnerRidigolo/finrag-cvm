-- Demonstrações da prata, só a última versão por companhia, documento e data (DAT-05).
-- A ingestão já descarta as versões antigas; o filtro aqui é uma segunda garantia.
with fonte as (
    select * from {{ source('cvm_companhias', 'demonstracao') }}
),

ultima as (
    select cnpj_cia, doc, dt_refer, max(versao) as versao
    from fonte
    group by all
)

select fonte.*
from fonte
inner join ultima using (cnpj_cia, doc, dt_refer, versao)

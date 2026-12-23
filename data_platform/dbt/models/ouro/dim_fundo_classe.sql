-- Classes de fundos da Resolução 175, juntadas ao fundo, com o cad_fi como complemento
-- (taxas e classificação antiga). Uma linha por CNPJ de classe (DAT-06).
--
-- Fundo sem nenhuma classe no registro (origem = 'fundo_sem_classe') também entra, com o CNPJ
-- do fundo no lugar do CNPJ da classe: são fundos cancelados antes de se adaptar à Resolução
-- 175, que seguem no histórico do informe diário pelo CNPJ do fundo. Na carga de 2026-12-15
-- foram 5.198 dos 5.201 CNPJs do informe sem classe (DAT-07).
with classes as (
    select
        c.cnpj_classe,
        'classe' as origem,
        c.id_registro_classe,
        c.denominacao_social as nome_classe,
        c.tipo_classe,
        c.classificacao,
        c.classificacao_anbima,
        c.indicador_desempenho,
        c.situacao,
        c.forma_condominio,
        c.exclusivo,
        c.publico_alvo,
        c.patrimonio_liquido,
        c.dt_patrimonio_liquido,
        c.id_registro_fundo
    from {{ ref('stg_registro_classe') }} as c
),

fundos_sem_classe as (
    select
        f.cnpj_fundo as cnpj_classe,
        'fundo_sem_classe' as origem,
        null::bigint as id_registro_classe,
        null::varchar as nome_classe,
        null::varchar as tipo_classe,
        null::varchar as classificacao,
        null::varchar as classificacao_anbima,
        null::varchar as indicador_desempenho,
        f.situacao,
        null::varchar as forma_condominio,
        null::boolean as exclusivo,
        null::varchar as publico_alvo,
        f.patrimonio_liquido,
        f.dt_patrimonio_liquido,
        f.id_registro_fundo
    from {{ ref('stg_registro_fundo') }} as f
    where not exists (
        select 1 from {{ ref('stg_registro_classe') }} as c
        where c.id_registro_fundo = f.id_registro_fundo
    )
    and f.cnpj_fundo not in (select cnpj_classe from classes)
    -- O mesmo CNPJ pode ter mais de um registro de fundo: fica o mais recente.
    qualify row_number() over (
        partition by f.cnpj_fundo order by f.id_registro_fundo desc
    ) = 1
)

select
    u.cnpj_classe,
    u.origem,
    u.id_registro_classe,
    u.nome_classe,
    u.tipo_classe,
    u.classificacao,
    u.classificacao_anbima,
    u.indicador_desempenho,
    u.situacao,
    u.forma_condominio,
    u.exclusivo,
    u.publico_alvo,
    u.patrimonio_liquido,
    u.dt_patrimonio_liquido,
    f.id_registro_fundo,
    f.cnpj_fundo,
    f.denominacao_social as nome_fundo,
    f.tipo_fundo,
    f.cnpj_administrador,
    f.administrador,
    f.tipo_pessoa_gestor,
    f.cnpj_gestor,
    f.gestor,
    f.n_gestores,
    cad.classe as classe_cad_fi,
    cad.classe_anbima as classe_anbima_cad_fi,
    cad.taxa_adm,
    cad.taxa_perfm
from (select * from classes union all select * from fundos_sem_classe) as u
left join {{ ref('stg_registro_fundo') }} as f using (id_registro_fundo)
left join {{ ref('stg_cad_fi') }} as cad on cad.cnpj_fundo = f.cnpj_fundo
order by u.cnpj_classe

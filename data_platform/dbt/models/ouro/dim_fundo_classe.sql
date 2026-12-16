-- Classes de fundos da Resolução 175, juntadas ao fundo, com o cad_fi como complemento
-- (taxas e classificação antiga). Uma linha por CNPJ de classe (DAT-06).
select
    c.cnpj_classe,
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
from {{ ref('stg_registro_classe') }} as c
left join {{ ref('stg_registro_fundo') }} as f using (id_registro_fundo)
left join {{ ref('stg_cad_fi') }} as cad on cad.cnpj_fundo = f.cnpj_fundo
order by c.cnpj_classe

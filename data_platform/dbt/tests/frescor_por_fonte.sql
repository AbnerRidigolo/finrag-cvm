-- DAT-07: o maior _data_ref de cada fonte está dentro do limite de frescor_dias.
-- No target amostra a data de referência é fixa (frescor_ref_amostra), para o teste não
-- envelhecer; nos outros, é a data do dia. A var frescor_ref sobrepõe as duas.
{% set limites = var('frescor_dias') %}
{% set base = var('frescor_ref', none) %}
{% if base is none and target.name == 'amostra' %}
    {% set base = var('frescor_ref_amostra') %}
{% endif %}

with limites (fonte, dias) as (
    values
    {% for fonte, dias in limites.items() %}
        ('{{ fonte }}', {{ dias }}){% if not loop.last %},{% endif %}
    {% endfor %}
)

select l.fonte, l.dias, f.data_ref
from limites as l
left join {{ ref('meta_fontes') }} as f on f.fonte = l.fonte
where f.data_ref is null
    or f.data_ref < {% if base %}date '{{ base }}'{% else %}current_date{% endif %} - l.dias

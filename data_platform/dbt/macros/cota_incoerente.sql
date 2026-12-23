{#- DAT-07: cota x cotas = PL, com cotas >= 0. PL positivo exige cota positiva e PL negativo
    exige cota negativa; com PL zero (nenhuma cota) qualquer cota publicada é coerente. -#}
{% macro cota_incoerente(quota, pl) -%}
    coalesce(({{ pl }} > 0 and {{ quota }} <= 0) or ({{ pl }} < 0 and {{ quota }} >= 0), false)
{%- endmacro %}

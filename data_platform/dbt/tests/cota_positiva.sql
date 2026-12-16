-- DAT-07: a cota, quando informada, é positiva.
select *
from {{ ref('fato_cota_diaria') }}
where vl_quota is not null and vl_quota <= 0

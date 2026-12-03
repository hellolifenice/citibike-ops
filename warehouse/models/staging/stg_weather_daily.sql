-- One row per city per day: Central Park weather for NYC stations, Newark for New Jersey stations.
select
    case when weather_station = 'USW00014734' then 'Jersey City / Hoboken' else 'New York City' end as city,
    cast(day as date) as day,
    tmax_f,
    tmin_f,
    coalesce(precip_in, 0) as precip_in,
    coalesce(snow_in, 0)   as snow_in,
    wind_mph,
    coalesce(precip_in, 0) >= 0.1 as is_rainy
from {{ source('raw', 'weather_daily') }}

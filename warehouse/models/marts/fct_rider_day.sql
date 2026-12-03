select r.*, isodow(r.day) in (6, 7) as is_weekend, w.tmax_f, w.precip_in, w.is_rainy
from {{ ref('stg_trip_rider_day') }} r
left join {{ ref('stg_weather_daily') }} w on w.city = 'New York City' and w.day = r.day

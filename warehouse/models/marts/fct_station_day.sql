select
    d.station_key,
    d.day,
    dayname(d.day)                              as weekday,
    isodow(d.day) in (6, 7)                     as is_weekend,
    s.city,
    s.station_type,
    d.departures,
    d.arrivals,
    d.net_flow,
    d.member_departures,
    d.ebike_departures,
    d.avg_duration_min,
    w.tmax_f,
    w.precip_in,
    w.is_rainy
from {{ ref('stg_trip_station_day') }} d
left join {{ ref('dim_station') }} s using (station_key)
left join {{ ref('stg_weather_daily') }} w on w.city = s.city and w.day = d.day

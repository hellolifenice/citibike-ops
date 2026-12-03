-- Whole system, one row per day, with weather and a 7-day moving average.
with day as (
    select
        day,
        sum(trips)                                         as trips,
        sum(member_trips)                                  as member_trips,
        sum(jc_trips)                                      as jc_trips,
        sum(avg_duration_min * trips) / sum(trips)         as avg_duration_min
    from {{ ref('stg_trip_system_hour') }}
    group by 1
)
select
    day.*,
    dayname(day.day)                                       as weekday,
    isodow(day.day) in (6, 7)                              as is_weekend,
    round(100.0 * member_trips / trips, 1)                 as member_share_pct,
    avg(trips) over (order by day.day rows between 6 preceding and current row) as trips_7d_avg,
    w.tmax_f, w.tmin_f, w.precip_in, w.snow_in, w.wind_mph, w.is_rainy
from day
left join {{ ref('stg_weather_daily') }} w on w.city = 'New York City' and w.day = day.day

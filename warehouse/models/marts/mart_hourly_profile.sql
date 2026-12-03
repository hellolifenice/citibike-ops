-- Average system-wide trips per hour, weekday vs weekend.
select
    isodow(day) in (6, 7) as is_weekend,
    hour,
    round(avg(trips), 1)  as avg_trips,
    round(avg(100.0 * member_trips / trips), 1) as member_share_pct
from {{ ref('stg_trip_system_hour') }}
group by 1, 2
order by 1, 2

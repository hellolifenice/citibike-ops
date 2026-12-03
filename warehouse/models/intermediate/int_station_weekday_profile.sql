-- Typical weekday hour-by-hour flow per station, averaged over the 3 most recent months.
with recent as (
    select * from {{ ref('stg_trip_station_profile') }}
    where month in (select distinct month from {{ ref('stg_trip_station_profile') }} order by month desc limit 3)
)
select
    station_key,
    is_weekend,
    hour,
    avg(avg_departures) as avg_departures,
    avg(avg_arrivals)   as avg_arrivals,
    avg(avg_net_flow)   as avg_net_flow
from recent
group by 1, 2, 3

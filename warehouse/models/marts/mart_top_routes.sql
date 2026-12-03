with od as (
    select start_station_key, end_station_key, sum(trips) as trips,
           median(median_duration_min) as median_duration_min
    from {{ ref('stg_trip_od_top') }}
    group by 1, 2
)
select
    od.*,
    a.name as start_name, b.name as end_name, a.city as start_city, b.city as end_city,
    a.lat as start_lat, a.lon as start_lon, b.lat as end_lat, b.lon as end_lon,
    round({{ haversine_km('a.lat', 'a.lon', 'b.lat', 'b.lon') }}, 2) as distance_km,
    start_station_key = end_station_key as is_round_trip
from od
join {{ ref('dim_station') }} a on a.station_key = od.start_station_key
join {{ ref('dim_station') }} b on b.station_key = od.end_station_key
order by trips desc
limit 100

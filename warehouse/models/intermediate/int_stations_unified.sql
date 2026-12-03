-- Trip files identify stations by short id; the live feed has its own id plus capacity.
-- Every station seen anywhere (live feed, trip starts, or trip ends only) gets one row.
with gbfs  as (select * from {{ ref('stg_station_information') }}),
     trips as (select * from {{ ref('stg_trip_stations') }}),
     keys  as (
        select station_key from gbfs
        union select station_key from trips
        union select distinct station_key from {{ ref('stg_trip_station_day') }}
     )
select
    k.station_key,
    g.gbfs_station_id,
    coalesce(g.name, t.name, 'Station ' || k.station_key) as name,
    coalesce(g.lat, t.lat)                          as lat,
    coalesce(g.lon, t.lon)                          as lon,
    g.capacity,
    coalesce(
        g.city,
        case when t.seen_in_jc_file
               or (t.lon < -74.02 and t.lat >= 40.70) or (t.lon < -74.03 and t.lat >= 40.66) then 'Jersey City / Hoboken'
             else 'New York City' end)              as city,
    g.gbfs_station_id is not null                   as is_live_now,
    coalesce(t.departures_in_window, 0)             as departures_in_window
from keys k
left join gbfs g  on g.station_key = k.station_key
left join trips t on t.station_key = k.station_key

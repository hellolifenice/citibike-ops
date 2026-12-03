-- Trip files identify stations by short id; the live feed has its own id plus capacity.
-- Join both so every station seen in either source gets one row.
with gbfs as (select * from {{ ref('stg_station_information') }}),
     trips as (select * from {{ ref('stg_trip_stations') }})
select
    coalesce(g.station_key, t.station_key)          as station_key,
    g.gbfs_station_id,
    coalesce(g.name, t.name)                        as name,
    coalesce(g.lat, t.lat)                          as lat,
    coalesce(g.lon, t.lon)                          as lon,
    g.capacity,
    coalesce(
        g.city,
        case when t.seen_in_jc_file or (t.lon < -74.02 and t.lat < 40.76) then 'Jersey City / Hoboken'
             else 'New York City' end)              as city,
    g.gbfs_station_id is not null                   as is_live_now,
    coalesce(t.departures_in_window, 0)             as departures_in_window
from gbfs g
full outer join trips t on g.station_key = t.station_key

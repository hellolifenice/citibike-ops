-- One row per station key: the most recent month's name/coordinates win.
select
    {{ station_key('station_id') }} as station_key,
    arg_max(name, filename)            as name,
    arg_max(lat, filename)             as lat,
    arg_max(lon, filename)             as lon,
    bool_or(seen_in_jc_file)           as seen_in_jc_file,
    sum(departures)                    as departures_in_window
from {{ source('raw', 'trip_stations') }}
group by 1

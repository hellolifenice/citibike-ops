select
    regexp_extract(filename, 'month=(\d{4}-\d{2})', 1)   as month,
    {{ station_key('start_id') }}                        as start_station_key,
    {{ station_key('end_id') }}                          as end_station_key,
    sum(trips)                                           as trips,
    arg_max(median_duration_min, trips)                  as median_duration_min
from {{ source('raw', 'trip_od_top') }}
group by 1, 2, 3

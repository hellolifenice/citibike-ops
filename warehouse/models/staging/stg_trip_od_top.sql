select
    regexp_extract(filename, 'month=(\d{4}-\d{2})', 1)   as month,
    start_id as start_station_key,
    end_id   as end_station_key,
    trips,
    median_duration_min
from {{ source('raw', 'trip_od_top') }}

select
    station_id                    as gbfs_station_id,
    cast(short_name as varchar)   as station_key,      -- matches start_station_id in trip files
    name,
    lat,
    lon,
    capacity,
    city
from {{ source('raw', 'station_information') }}

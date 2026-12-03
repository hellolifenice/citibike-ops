select
    station_id                    as gbfs_station_id,
    {{ station_key('short_name') }} as station_key,   -- matches the station ids in trip files
    name,
    lat,
    lon,
    nullif(capacity, 0)           as capacity,         -- the feed reports 0 for closed or temporary stations
    city
from {{ source('raw', 'station_information') }}

select
    station_id                                       as gbfs_station_id,
    snapshot_at,
    cast(snapshot_at as date)                        as day,
    hour(snapshot_at)                                as hour,
    num_bikes_available                              as bikes_available,
    num_ebikes_available                             as ebikes_available,
    num_docks_available                              as docks_available,
    num_bikes_disabled                               as bikes_disabled,
    num_docks_disabled                               as docks_disabled,
    -- a station reporting no bikes and no docks at all is offline, not "empty and full"
    is_renting = 1 and is_returning = 1
        and num_bikes_available + num_docks_available > 0 as is_in_service
from {{ source('raw', 'station_status') }}

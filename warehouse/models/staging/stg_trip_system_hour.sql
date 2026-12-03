select
    hour_ts,
    cast(hour_ts as date)  as day,
    hour(hour_ts)          as hour,
    trips,
    member_trips,
    jc_trips,
    avg_duration_min
from {{ source('raw', 'trip_system_hour') }}

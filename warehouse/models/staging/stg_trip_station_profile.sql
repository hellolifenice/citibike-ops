select
    station_id                                           as station_key,
    regexp_extract(filename, 'month=(\d{4}-\d{2})', 1)   as month,
    is_weekend,
    hour,
    avg_departures,
    avg_arrivals,
    avg_arrivals - avg_departures                        as avg_net_flow
from {{ source('raw', 'trip_station_profile') }}

select
    {{ station_key('station_id') }}                      as station_key,
    regexp_extract(filename, 'month=(\d{4}-\d{2})', 1)   as month,
    is_weekend,
    hour,
    sum(avg_departures)                                  as avg_departures,
    sum(avg_arrivals)                                    as avg_arrivals,
    sum(avg_arrivals) - sum(avg_departures)              as avg_net_flow
from {{ source('raw', 'trip_station_profile') }}
group by 1, 2, 3, 4

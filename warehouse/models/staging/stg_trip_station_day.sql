-- A trip that starts on the last day of a month and ends after midnight lands in two monthly files
-- (departure in one, arrival in the next), so station-days are summed across files.
select
    {{ station_key('station_id') }}              as station_key,
    cast(day as date)                            as day,
    sum(departures)                              as departures,
    sum(arrivals)                                as arrivals,
    sum(member_departures)                       as member_departures,
    sum(ebike_departures)                        as ebike_departures,
    sum(avg_duration_min * departures) / nullif(sum(departures), 0) as avg_duration_min,
    sum(arrivals) - sum(departures)              as net_flow   -- > 0: station gains bikes
from {{ source('raw', 'trip_station_day') }}
group by 1, 2

select
    cast(day as date) as day, member_type, bike_type,
    sum(trips) as trips,
    sum(avg_duration_min * trips) / sum(trips) as avg_duration_min,
    -- medians can't be re-combined exactly across files; month-boundary rows are tiny, so take the bigger file's value
    arg_max(median_duration_min, trips) as median_duration_min,
    arg_max(p90_duration_min, trips)    as p90_duration_min,
    sum(trips_under_10) as trips_under_10, sum(trips_10_20) as trips_10_20, sum(trips_20_30) as trips_20_30,
    sum(trips_30_45) as trips_30_45, sum(trips_45_plus) as trips_45_plus
from {{ source('raw', 'trip_rider_day') }}
group by 1, 2, 3

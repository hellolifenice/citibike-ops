select
    month,
    rows_total,
    rows_clean,
    bad_timestamps,
    missing_start_station,
    missing_end_station,
    under_1_min,
    over_24h,
    duplicate_ride_ids,
    round(100.0 * rows_clean / nullif(rows_total, 0), 2) as pct_kept
from {{ source('raw', 'trip_quality') }}

-- How often each station was empty (no bikes) or full (no docks) in the live snapshots.
with x as (
    select
        station_key, any_value(name) as name, any_value(city) as city, any_value(station_type) as station_type,
        any_value(capacity) as capacity,
        count(*)                                                                   as snapshots,
        avg(is_empty::int)                                                         as pct_time_empty,
        avg(is_full::int)                                                          as pct_time_full,
        avg(case when not is_weekend and hour between 7 and 10  then is_empty::int end) as pct_empty_am_peak,
        avg(case when not is_weekend and hour between 7 and 10  then is_full::int  end) as pct_full_am_peak,
        avg(case when not is_weekend and hour between 16 and 19 then is_empty::int end) as pct_empty_pm_peak,
        avg(case when not is_weekend and hour between 16 and 19 then is_full::int  end) as pct_full_pm_peak
    from {{ ref('fct_station_status') }}
    where is_in_service and station_key is not null
    group by 1
)
select
    *,
    pct_time_empty + pct_time_full                                     as pct_time_unusable,
    rank() over (order by pct_time_empty + pct_time_full desc)         as problem_rank
from x

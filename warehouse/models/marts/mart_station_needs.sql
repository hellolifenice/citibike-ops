/*
Rebalancing need per station for the weekday morning (6-10h) and evening (15-19h) peaks.

For each peak window we walk the station's typical hourly net flow (cumulative sum):
  - the deepest point of the cumulative curve = bikes the station must HOLD at the start so it never empties
  - the highest point                        = free DOCKS it must have so it never fills
That gives a safe range of bikes to hold at the start of the peak (plus a safety buffer).
Comparing with the bikes it typically holds at that hour (from live snapshots) tells operations
whether to bring bikes in (+) or take bikes away (-) before the rush.
*/
{% set buffer = var('buffer_share') %}
with prof as (
    select
        p.station_key,
        case when hour between 6 and 10 then 'AM peak (6-10h)' when hour between 15 and 19 then 'PM peak (15-19h)' end as peak,
        hour,
        avg_net_flow
    from {{ ref('int_station_weekday_profile') }} p
    where not is_weekend and (hour between 6 and 10 or hour between 15 and 19)
),
cum as (
    select *, sum(avg_net_flow) over (partition by station_key, peak order by hour) as cum_net
    from prof
),
need as (
    select station_key, peak, min(hour) as start_hour,
           greatest(0, -min(cum_net)) as bikes_to_hold,
           greatest(0,  max(cum_net)) as docks_to_keep_free,
           sum(avg_net_flow)          as peak_net_flow
    from cum group by 1, 2
),
typical as (
    select station_key, hour, avg(bikes_available) as typical_bikes
    from {{ ref('fct_station_status') }}
    where not is_weekend and is_in_service
    group by 1, 2
)
select
    n.station_key, s.name, s.city, s.station_type, s.lat, s.lon, s.capacity,
    n.peak, n.start_hour,
    round(n.peak_net_flow, 1)                                                   as peak_net_flow,
    ceil(n.bikes_to_hold + {{ buffer }} * s.capacity)                           as min_bikes_target,
    floor(s.capacity - n.docks_to_keep_free - {{ buffer }} * s.capacity)        as max_bikes_target,
    round(coalesce(t.typical_bikes, s.capacity / 2.0), 1)                        as typical_bikes_at_start,
    t.typical_bikes is null                                                     as typical_is_estimated,
    case
        when ceil(n.bikes_to_hold + {{ buffer }} * s.capacity)
           > floor(s.capacity - n.docks_to_keep_free - {{ buffer }} * s.capacity) then 'Capacity too small'
        when coalesce(t.typical_bikes, s.capacity / 2.0) < n.bikes_to_hold + {{ buffer }} * s.capacity then 'Needs bikes'
        when coalesce(t.typical_bikes, s.capacity / 2.0) > s.capacity - n.docks_to_keep_free - {{ buffer }} * s.capacity then 'Too many bikes'
        else 'OK'
    end as status,
    case
        when coalesce(t.typical_bikes, s.capacity / 2.0) < n.bikes_to_hold + {{ buffer }} * s.capacity
            then ceil(n.bikes_to_hold + {{ buffer }} * s.capacity - coalesce(t.typical_bikes, s.capacity / 2.0))
        when coalesce(t.typical_bikes, s.capacity / 2.0) > s.capacity - n.docks_to_keep_free - {{ buffer }} * s.capacity
            then -ceil(coalesce(t.typical_bikes, s.capacity / 2.0) - (s.capacity - n.docks_to_keep_free - {{ buffer }} * s.capacity))
        else 0
    end as bikes_to_move   -- + deliver, - pick up
from need n
join {{ ref('dim_station') }} s using (station_key)
left join typical t on t.station_key = n.station_key and t.hour = n.start_hour
where s.capacity is not null and s.is_live_now

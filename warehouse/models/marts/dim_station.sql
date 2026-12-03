-- One row per station, with a behavioural type derived from its weekday flow pattern.
with s as (select * from {{ ref('int_stations_unified') }}),
p as (
    select
        station_key,
        sum(case when not is_weekend and hour between 7 and 10  then avg_net_flow end)                 as am_net_flow,
        sum(case when not is_weekend and hour between 16 and 19 then avg_net_flow end)                 as pm_net_flow,
        sum(case when not is_weekend and hour between 7 and 10  then avg_departures + avg_arrivals end) as am_activity,
        sum(case when not is_weekend and hour between 16 and 19 then avg_departures + avg_arrivals end) as pm_activity,
        sum(case when not is_weekend then avg_departures end)                                         as weekday_departures,
        sum(case when is_weekend     then avg_departures end)                                         as weekend_departures
    from {{ ref('int_station_weekday_profile') }}
    group by 1
)
select
    s.*,
    round(p.weekday_departures, 1)  as avg_weekday_departures,
    round(p.weekend_departures, 1)  as avg_weekend_departures,
    round(p.am_net_flow, 1)         as am_peak_net_flow,
    round(p.pm_net_flow, 1)         as pm_peak_net_flow,
    case
        when p.weekday_departures is null                                       then 'Not enough trips'
        when p.am_net_flow / nullif(p.am_activity, 0) > 0.15
         and p.pm_net_flow / nullif(p.pm_activity, 0) < -0.15                  then 'Commuter destination'
        when p.am_net_flow / nullif(p.am_activity, 0) < -0.15
         and p.pm_net_flow / nullif(p.pm_activity, 0) > 0.15                   then 'Commuter origin'
        when p.weekend_departures > 1.1 * p.weekday_departures                  then 'Leisure'
        else 'Balanced'
    end as station_type
from s
left join p using (station_key)

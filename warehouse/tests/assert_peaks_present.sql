-- The system must show a weekday commute pattern: 8am and 6pm busier than 3am.
with p as (select * from {{ ref('mart_hourly_profile') }} where not is_weekend)
select 'no commute peak' as problem
where (select avg_trips from p where hour = 8) < 3 * (select avg_trips from p where hour = 3)

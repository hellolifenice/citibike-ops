{{ config(severity='warn') }}
-- A station should not report more bikes + docks than its capacity (small tolerance for docks being serviced).
select * from {{ ref('fct_station_status') }}
where capacity is not null and bikes_available + docks_available > capacity + 5

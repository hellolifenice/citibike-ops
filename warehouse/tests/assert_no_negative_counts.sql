-- Departures and arrivals can never be negative.
select * from {{ ref('fct_station_day') }} where departures < 0 or arrivals < 0

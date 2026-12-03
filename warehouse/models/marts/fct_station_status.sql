-- One row per station per live snapshot, with empty / full flags.
select
    st.gbfs_station_id,
    s.station_key,
    s.name,
    s.city,
    s.station_type,
    s.capacity,
    st.snapshot_at,
    st.day,
    st.hour,
    isodow(st.day) in (6, 7)                                  as is_weekend,
    st.bikes_available,
    st.ebikes_available,
    st.docks_available,
    st.bikes_disabled,
    st.docks_disabled,
    st.is_in_service,
    st.is_in_service and st.bikes_available = 0               as is_empty,
    st.is_in_service and st.docks_available = 0               as is_full,
    round(st.bikes_available / nullif(s.capacity, 0), 3)      as fill_ratio
from {{ ref('stg_station_status') }} st
left join {{ ref('dim_station') }} s using (gbfs_station_id)

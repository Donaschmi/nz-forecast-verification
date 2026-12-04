-- Lead time here is nominal: "previous_dayN" is the run that was current
-- N*24 hours before the valid hour, so lead = 24 * N.
select
    station_id,
    model,
    'previous_runs'                              as forecast_source,
    valid_at - to_hours(previous_day * 24)       as issued_at,
    valid_at,
    previous_day * 24                            as lead_hours,
    temperature_2m                               as temp_c,
    dew_point_2m                                 as dewpoint_c,
    wind_speed_10m                               as wind_speed_kt,
    wind_direction_10m                           as wind_dir_deg,
    wind_gusts_10m                               as wind_gust_kt,
    pressure_msl                                 as pressure_hpa,
    -- Hourly totals come from differencing accumulated model output, which
    -- can leave tiny negative values (seen in CI); they mean "no rain".
    case when precipitation < 0 then 0 else precipitation end as precip_mm,
    precipitation_probability                    as precip_probability_pct,
    _loaded_at
from {{ source('raw', 'openmeteo_previous_runs') }}

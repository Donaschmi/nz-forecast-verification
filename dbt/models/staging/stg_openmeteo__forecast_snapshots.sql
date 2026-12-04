-- Lead time is measured from the hour the snapshot was taken: what a user
-- of the forecast would have seen that many hours ahead.
select
    station_id,
    model,
    'live_snapshot'                                    as forecast_source,
    issued_at,
    valid_at,
    date_diff('hour', issued_at, valid_at)             as lead_hours,
    temperature_2m                                     as temp_c,
    dew_point_2m                                       as dewpoint_c,
    wind_speed_10m                                     as wind_speed_kt,
    wind_direction_10m                                 as wind_dir_deg,
    wind_gusts_10m                                     as wind_gust_kt,
    pressure_msl                                       as pressure_hpa,
    -- Hourly totals come from differencing accumulated model output, which
    -- can leave tiny negative values (seen in CI); they mean "no rain".
    case when precipitation < 0 then 0 else precipitation end as precip_mm,
    precipitation_probability                    as precip_probability_pct,
    _loaded_at
from {{ source('raw', 'openmeteo_forecast_snapshots') }}

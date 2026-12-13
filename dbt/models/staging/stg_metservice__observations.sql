-- MetService AWS readings are already in deg C, kt and hPa. Private source:
-- no published mart reads this model (see the source description).
select
    station_id,
    metservice_station_id,
    observed_at,
    temp_c,
    dewpoint_c,
    relative_humidity_pct,
    wind_dir_deg,
    wind_speed_kt,
    wind_gust_kt,
    wind_gust_1h_max_kt,
    msl_pressure_hpa                   as pressure_hpa,
    rain_1h_mm,
    rain_1h_mm > 0                     as is_raining,
    present_weather,
    'metservice'                       as observation_source,
    _loaded_at
from {{ source('raw', 'metservice_obs_hourly') }}

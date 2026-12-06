-- aviationweather.gov already reports metric/aviation units (deg C, kt, hPa).
select
    station_id,
    observed_at,
    upper(report_type)                 as report_type,
    temp_c,
    dewpoint_c,
    wind_dir_deg,
    wind_speed_kt,
    wind_gust_kt,
    altimeter_hpa                      as pressure_hpa,
    raw_text,
    {{ metar_is_precipitating('raw_text') }} as is_precipitating,
    {{ metar_recent_precipitation('raw_text') }} as had_recent_precipitation,
    'aviationweather.gov'              as observation_source,
    _loaded_at
from {{ source('raw', 'awc_metar') }}

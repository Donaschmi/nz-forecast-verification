-- IEM serves US units derived from the original METAR. Converting back and
-- rounding recovers the reported values (whole deg C, whole hPa).
select
    station_id,
    observed_at,
    -- IEM does not label report type. NZ airports issue routine METARs on
    -- the hour and half hour; anything else is a SPECI.
    case when minute(observed_at) in (0, 30) then 'METAR' else 'SPECI' end as report_type,
    round((tmpf - 32) * 5 / 9, 1)      as temp_c,
    round((dwpf - 32) * 5 / 9, 1)      as dewpoint_c,
    drct                               as wind_dir_deg,
    sknt                               as wind_speed_kt,
    gust                               as wind_gust_kt,
    round(alti_inhg * 33.8639, 0)      as pressure_hpa,
    raw_text,
    {{ metar_is_precipitating('raw_text') }} as is_precipitating,
    {{ metar_recent_precipitation('raw_text') }} as had_recent_precipitation,
    'mesonet.agron.iastate.edu'        as observation_source,
    _loaded_at
from {{ source('raw', 'iem_asos') }}

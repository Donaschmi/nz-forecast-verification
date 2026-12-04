-- One observation per station per UTC hour: the routine METAR issued on the
-- hour, which is what the forecast's hourly valid time refers to.
-- The same report often exists in both sources; aviationweather.gov wins.
with unioned as (
    select *, 1 as source_priority from {{ ref('stg_metar__awc') }}
    union all by name
    select *, 2 as source_priority from {{ ref('stg_metar__iem') }}
)

select
    station_id,
    observed_at,
    temp_c,
    dewpoint_c,
    wind_speed_kt,
    wind_dir_deg,
    pressure_hpa,
    is_precipitating,
    observation_source,
    raw_text
from unioned
where minute(observed_at) = 0
  and report_type = 'METAR'
qualify row_number() over (
    partition by station_id, observed_at
    order by source_priority, _loaded_at desc
) = 1

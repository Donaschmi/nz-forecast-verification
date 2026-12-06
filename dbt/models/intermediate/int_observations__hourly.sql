-- One observation per station per UTC hour: the routine METAR issued on the
-- hour, which is what the forecast's hourly valid time refers to.
-- The same report often exists in both sources; aviationweather.gov wins.
--
-- precipitated_in_hour answers "did it rain at any point in the hour ending
-- at observed_at?", which is what an hourly precipitation forecast predicts.
-- It is true when any report in (observed_at - 1 h, observed_at] shows
-- precipitation falling, or reports recent precipitation (RE) that ended
-- before the report. NZ airports report every 30 minutes, so the :30 and :00
-- reports with their RE groups cover the whole hour.
with unioned as (
    select *, 1 as source_priority from {{ ref('stg_metar__awc') }}
    union all by name
    select *, 2 as source_priority from {{ ref('stg_metar__iem') }}
),

hourly_precipitation as (
    select
        station_id,
        -- 00:30 and 01:00 both belong to the hour ending 01:00.
        date_trunc('hour', observed_at + interval 59 minute) as observed_at,
        bool_or(is_precipitating or had_recent_precipitation) as precipitated_in_hour
    from unioned
    group by all
)

select
    u.station_id,
    u.observed_at,
    u.temp_c,
    u.dewpoint_c,
    u.wind_speed_kt,
    u.wind_dir_deg,
    u.pressure_hpa,
    u.is_precipitating,
    p.precipitated_in_hour,
    u.observation_source,
    u.raw_text
from unioned as u
left join hourly_precipitation as p
    on  p.station_id = u.station_id
    and p.observed_at = u.observed_at
where minute(u.observed_at) = 0
  and u.report_type = 'METAR'
qualify row_number() over (
    partition by u.station_id, u.observed_at
    order by u.source_priority, u._loaded_at desc
) = 1

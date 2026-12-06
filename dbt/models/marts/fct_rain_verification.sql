{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='rain_verification_id',
        on_schema_change='append_new_columns',
    )
}}

-- Rain is scored as yes/no, because METARs report whether precipitation is
-- falling (or fell recently) but not how much fell.
-- Grain: station x model x forecast_source x issued_at x valid_at.
--
-- Open-Meteo's hourly precipitation is the total over the preceding hour, so
-- it is compared with whether any report during that same hour showed
-- precipitation (int_observations__hourly.precipitated_in_hour). Comparing
-- with the single report on the hour instead would count every shower that
-- ended before :00 as a false alarm.

with forecasts as (
    select station_id, model, forecast_source, issued_at, valid_at, lead_hours,
           precip_mm, precip_probability_pct
    from {{ ref('stg_openmeteo__previous_runs') }}
    union all
    select station_id, model, forecast_source, issued_at, valid_at, lead_hours,
           precip_mm, precip_probability_pct
    from {{ ref('stg_openmeteo__forecast_snapshots') }}
)

select
    md5(concat_ws('|', f.station_id, f.model, f.forecast_source, f.issued_at, f.valid_at)) as rain_verification_id,
    f.station_id,
    s.city,
    f.model,
    f.forecast_source,
    f.issued_at,
    f.valid_at,
    f.lead_hours,
    f.precip_mm                                            as forecast_precip_mm,
    f.precip_probability_pct                               as forecast_probability_pct,
    f.precip_mm >= {{ var('rain_threshold_mm') }}          as forecast_wet,
    o.precipitated_in_hour                                  as observed_wet
from forecasts as f
inner join {{ ref('int_observations__hourly') }} as o
    on  o.station_id = f.station_id
    and o.observed_at = f.valid_at
inner join {{ ref('stations') }} as s
    on s.station_id = f.station_id
where f.precip_mm is not null
  and o.precipitated_in_hour is not null
{% if is_incremental() %}
  and f.valid_at >= (select coalesce(max(valid_at), '1900-01-01'::timestamp) from {{ this }}) - to_days({{ var('lookback_days') }})
{% endif %}

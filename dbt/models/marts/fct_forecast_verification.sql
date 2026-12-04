{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='verification_id',
        on_schema_change='append_new_columns',
    )
}}

-- Grain: one forecast value matched to the observation at its valid hour.
-- station x model x forecast_source x issued_at x valid_at x variable.

with forecasts as (
    select * from {{ ref('int_forecasts__long') }}
    {% if is_incremental() %}
    -- Re-process a trailing window: new lead days and late observations
    -- both land on valid hours we have already seen.
    where valid_at >= (select coalesce(max(valid_at), '1900-01-01'::timestamp) from {{ this }}) - to_days({{ var('lookback_days') }})
    {% endif %}
),

observations as (
    unpivot (
        select station_id, observed_at, temp_c, dewpoint_c, wind_speed_kt, wind_dir_deg, pressure_hpa
        from {{ ref('int_observations__hourly') }}
    )
    on temp_c, dewpoint_c, wind_speed_kt, wind_dir_deg, pressure_hpa
    into name variable value observed_value
),

obs_wind as (
    select station_id, observed_at, wind_speed_kt as observed_wind_speed_kt, wind_dir_deg as observed_wind_dir_deg
    from {{ ref('int_observations__hourly') }}
),

joined as (
    select
        f.station_id,
        s.city,
        f.model,
        f.forecast_source,
        f.issued_at,
        f.valid_at,
        f.lead_hours,
        f.variable,
        f.forecast_value,
        o.observed_value,
        w.observed_wind_speed_kt,
        w.observed_wind_dir_deg
    from forecasts as f
    inner join observations as o
        on  o.station_id = f.station_id
        and o.observed_at = f.valid_at
        and o.variable = f.variable
    inner join {{ ref('stations') }} as s
        on s.station_id = f.station_id
    left join obs_wind as w
        on  w.station_id = f.station_id
        and w.observed_at = f.valid_at
)

select
    md5(concat_ws('|', station_id, model, forecast_source, issued_at, valid_at, variable)) as verification_id,
    *,
    case
        when variable = 'wind_dir_deg' then {{ angular_difference('forecast_value', 'observed_value') }}
        else forecast_value - observed_value
    end as error,
    abs(error) as abs_error,
    -- Compass sector of the observed wind, for "worse in westerlies"-type questions.
    case
        when observed_wind_speed_kt < {{ var('min_wind_speed_for_direction_kt') }} or observed_wind_dir_deg is null then 'calm/variable'
        else ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][(cast(floor(((observed_wind_dir_deg + 22.5) % 360) / 45) as integer)) + 1]
    end as observed_wind_sector
from joined
where forecast_value is not null
  and observed_value is not null
  -- Direction is undefined in calm or variable winds.
  and not (
      variable = 'wind_dir_deg'
      and (observed_wind_speed_kt < {{ var('min_wind_speed_for_direction_kt') }} or observed_wind_dir_deg is null)
  )

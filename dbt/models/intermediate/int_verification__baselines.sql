-- Each day-ahead forecast next to two forecasts that need no weather model,
-- all scored against the same observation:
--
--   persistence  "it will be like it is now": the observation at the hour the
--                forecast was issued. For lead day N that is the same hour of
--                day, N days earlier, so the daily cycle is kept.
--   climatology  "it will be a normal day": the 2011-2025 average for this
--                airport, calendar month and hour (seed station_climatology).
--
-- Only lead days 1 to 7 (day 0 is effectively a nowcast: persistence would be
-- the answer itself) and the four variables that can be averaged. Wind
-- direction is left out: an average direction is not a meaningful forecast.

with forecasts as (
    select
        station_id, model, issued_at, valid_at, lead_hours, variable,
        forecast_value, observed_value, error
    from {{ ref('fct_forecast_verification') }}
    where forecast_source = 'previous_runs'
      and lead_hours between 24 and 168
      and variable in ('temp_c', 'dewpoint_c', 'wind_speed_kt', 'pressure_hpa')
),

observations as (
    unpivot (
        select station_id, observed_at, temp_c, dewpoint_c, wind_speed_kt, pressure_hpa
        from {{ ref('int_observations__hourly') }}
    )
    on temp_c, dewpoint_c, wind_speed_kt, pressure_hpa
    into name variable value value
),

climatology as (
    unpivot (
        select station_id, month, hour_utc, temp_c, dewpoint_c, wind_speed_kt, pressure_hpa
        from {{ ref('station_climatology') }}
        where n_obs >= {{ var('min_climatology_obs') }}
    )
    on temp_c, dewpoint_c, wind_speed_kt, pressure_hpa
    into name variable value value
)

select
    f.*,
    p.value                         as persistence_value,
    p.value - f.observed_value      as persistence_error,
    c.value                         as climatology_value,
    c.value - f.observed_value      as climatology_error
from forecasts as f
left join observations as p
    on  p.station_id = f.station_id
    and p.observed_at = f.issued_at
    and p.variable = f.variable
left join climatology as c
    on  c.station_id = f.station_id
    and c.month = month(f.valid_at)
    and c.hour_utc = hour(f.valid_at)
    and c.variable = f.variable

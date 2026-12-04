-- Both forecast sources stacked, then unpivoted to one row per variable so
-- every metric is verified by the same SQL downstream.
--
-- Wind gusts are dropped on purpose: METAR only reports a gust when it
-- exceeds the mean wind by 10 kt or more, so "no gust reported" is not an
-- observation of zero and comparing against it would bias the result.
with forecasts as (
    select * from {{ ref('stg_openmeteo__previous_runs') }}
    union all by name
    select * from {{ ref('stg_openmeteo__forecast_snapshots') }}
)

unpivot (
    select station_id, model, forecast_source, issued_at, valid_at, lead_hours,
           temp_c, dewpoint_c, wind_speed_kt, wind_dir_deg, pressure_hpa
    from forecasts
)
on temp_c, dewpoint_c, wind_speed_kt, wind_dir_deg, pressure_hpa
into
    name variable
    value forecast_value

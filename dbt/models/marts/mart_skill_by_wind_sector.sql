-- Wind speed error split by the observed wind direction. Answers questions
-- like "are Wellington forecasts worse in northerlies?".
select
    city,
    model,
    lead_hours,
    observed_wind_sector,
    count(*)                            as n_pairs,
    round(avg(error), 2)                as bias_kt,
    round(avg(abs_error), 2)            as mae_kt
from {{ ref('fct_forecast_verification') }}
where variable = 'wind_speed_kt'
  and forecast_source = 'previous_runs'
group by all

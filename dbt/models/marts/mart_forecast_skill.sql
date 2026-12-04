-- Headline accuracy metrics by city, model, forecast source, lead time and
-- variable. bias > 0 means the forecast runs high (too warm, too windy...).
select
    station_id,
    city,
    model,
    forecast_source,
    lead_hours,
    variable,
    count(*)                                  as n_pairs,
    min(valid_at)                             as first_valid_at,
    max(valid_at)                             as last_valid_at,
    round(avg(error), 2)                      as bias,
    round(avg(abs_error), 2)                  as mae,
    round(sqrt(avg(error * error)), 2)        as rmse,
    round(quantile_cont(abs_error, 0.9), 2)   as p90_abs_error
from {{ ref('fct_forecast_verification') }}
group by all

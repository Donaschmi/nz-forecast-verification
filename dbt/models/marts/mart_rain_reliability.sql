-- Reliability of rain probabilities: when a model says "X% chance", how
-- often does it actually rain? A reliable model sits on the diagonal.
select
    station_id,
    city,
    model,
    forecast_source,
    lead_hours,
    cast(round(forecast_probability_pct / 10) * 10 as integer)  as probability_bucket_pct,
    count(*)                                                    as n_hours,
    count(*) filter (where observed_wet)                        as n_rainy_hours
from {{ ref('fct_rain_verification') }}
where forecast_probability_pct is not null
group by all

-- Contingency table and the standard yes/no scores per place, model,
-- forecast source and lead time.
--   pod  probability of detection: share of rainy hours that were forecast
--   far  false alarm ratio: share of "rain" forecasts that stayed dry
--   csi  critical success index: hits / (hits + misses + false alarms)
--   frequency_bias  > 1 means rain is forecast more often than it happens
--   brier  mean squared error of the probability (0 is perfect), where given
with counts as (
    select
        station_id,
        city,
        model,
        forecast_source,
        lead_hours,
        count(*)                                                     as n_hours,
        count(*) filter (where forecast_wet and observed_wet)        as hits,
        count(*) filter (where not forecast_wet and observed_wet)    as misses,
        count(*) filter (where forecast_wet and not observed_wet)    as false_alarms,
        count(*) filter (where not forecast_wet and not observed_wet) as correct_negatives,
        count(forecast_probability_pct)                              as n_with_probability,
        avg(power(forecast_probability_pct / 100 - observed_wet::int, 2)) as brier
    from {{ ref('fct_rain_verification') }}
    group by all
)

select
    *,
    round((hits + misses) / n_hours, 3)                              as observed_rain_rate,
    round(hits / nullif(hits + misses, 0), 3)                        as pod,
    round(false_alarms / nullif(hits + false_alarms, 0), 3)          as far,
    round(hits / nullif(hits + misses + false_alarms, 0), 3)         as csi,
    round((hits + false_alarms) / nullif(hits + misses, 0), 2)       as frequency_bias
from counts

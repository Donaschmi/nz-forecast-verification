-- Is each model better than a forecast that needs no model at all?
--
--   skill_score = 1 - MSE(model) / MSE(baseline)
--
-- 1 is a perfect forecast, 0 is no better than the baseline, and below 0 is
-- worse than it. Model and baseline are always scored on exactly the same
-- hours: those where the baseline exists.
--
-- Sums of squared errors are kept alongside, so places can be pooled
-- correctly (sum the sums, then divide) instead of averaging scores.

with long as (
    select station_id, model, lead_hours, variable, 'persistence' as baseline,
           error, persistence_error as baseline_error
    from {{ ref('int_verification__baselines') }}
    where persistence_error is not null
    union all
    select station_id, model, lead_hours, variable, 'climatology' as baseline,
           error, climatology_error as baseline_error
    from {{ ref('int_verification__baselines') }}
    where climatology_error is not null
)

select
    station_id,
    model,
    lead_hours,
    lead_hours // 24                                   as lead_days,
    variable,
    baseline,
    count(*)                                           as n_pairs,
    sum(error * error)                                 as sse_model,
    sum(baseline_error * baseline_error)               as sse_baseline,
    round(avg(abs(error)), 2)                          as mae_model,
    round(avg(abs(baseline_error)), 2)                 as mae_baseline,
    round(sqrt(avg(error * error)), 2)                 as rmse_model,
    round(sqrt(avg(baseline_error * baseline_error)), 2) as rmse_baseline,
    round(1 - sum(error * error) / nullif(sum(baseline_error * baseline_error), 0), 3) as skill_score
from long
group by all

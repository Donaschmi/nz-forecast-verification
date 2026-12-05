-- The classic verification curve: how fast each model's accuracy falls off
-- from the latest run (day 0) to a week ahead. Pooled over all airports and
-- weighted by pairs, from the day-step previous-runs archive.
--
-- mae_vs_day1 says how many times bigger the error is than one day ahead:
-- 2.0 at day 7 means a week-ahead forecast misses by twice as much.

with by_day as (
    select
        model,
        variable,
        lead_hours // 24                     as lead_days,
        count(*)                             as n_pairs,
        avg(error)                           as bias,
        avg(abs_error)                       as mae,
        sqrt(avg(error * error))             as rmse
    from {{ ref('fct_forecast_verification') }}
    where forecast_source = 'previous_runs'
    group by all
)

select
    model,
    variable,
    lead_days,
    n_pairs,
    round(bias, 2)                                                  as bias,
    round(mae, 2)                                                   as mae,
    round(rmse, 2)                                                  as rmse,
    round(mae / nullif(max(case when lead_days = 1 then mae end) over w, 0), 2) as mae_vs_day1
from by_day
window w as (partition by model, variable)

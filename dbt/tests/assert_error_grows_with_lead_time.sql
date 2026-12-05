-- Sanity check on the whole pipeline: a week-ahead forecast should miss by
-- more than a day-ahead one. If it does not, lead times are probably mixed
-- up somewhere. A warning, not an error: with very little data (a fresh CI
-- backfill) noise can flip it for one model and variable.
{{ config(severity='warn') }}

select model, variable, mae_vs_day1
from {{ ref('mart_lead_time_decay') }}
where lead_days = 7
  and mae_vs_day1 <= 1

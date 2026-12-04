-- How fast does each model's error grow with lead time? Pair-weighted
-- across all four airports.
select
    model,
    variable,
    lead_hours,
    round(sum(mae * n_pairs) / sum(n_pairs), 2)  as mae,
    round(sum(bias * n_pairs) / sum(n_pairs), 2) as bias,
    sum(n_pairs)                                 as n_pairs
from {{ ref('mart_forecast_skill') }}
where forecast_source = 'previous_runs'
group by all
order by variable, model, lead_hours

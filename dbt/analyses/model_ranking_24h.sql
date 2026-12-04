-- Which model is best at each airport, one day ahead? (Compile with
-- `dbt compile -s model_ranking_24h` and run the SQL in target/.)
select
    city,
    variable,
    model,
    mae,
    bias,
    rank() over (partition by city, variable order by mae) as rank_by_mae
from {{ ref('mart_forecast_skill') }}
where forecast_source = 'previous_runs'
  and lead_hours = 24
order by city, variable, rank_by_mae

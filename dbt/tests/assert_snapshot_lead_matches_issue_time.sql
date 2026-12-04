-- Guards the lead-time definition: issued_at + lead_hours must equal valid_at.
select *
from {{ ref('fct_forecast_verification') }}
where issued_at + to_hours(lead_hours) <> valid_at

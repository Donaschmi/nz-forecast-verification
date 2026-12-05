-- At lead day 1 the persistence forecast is the observation 24 hours before
-- the valid hour. Checks the join on issued_at did what it says.
select b.*
from {{ ref('int_verification__baselines') }} as b
inner join {{ ref('int_observations__hourly') }} as o
    on  o.station_id = b.station_id
    and o.observed_at = b.valid_at - interval 24 hour
where b.lead_hours = 24
  and b.variable = 'temp_c'
  and b.persistence_value is distinct from o.temp_c

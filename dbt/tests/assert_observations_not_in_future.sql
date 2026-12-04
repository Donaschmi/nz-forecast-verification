-- An observation timestamped in the future means a timezone bug upstream.
select *
from {{ ref('int_observations__hourly') }}
where observed_at > now()::timestamp + interval 1 hour

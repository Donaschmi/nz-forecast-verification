{#
  Generic test: non-null values of a column fall inside [min_value, max_value].
  Used as a physical plausibility check on observations and forecasts.
#}
{% test within_range(model, column_name, min_value, max_value) %}
select {{ column_name }}
from {{ model }}
where {{ column_name }} < {{ min_value }} or {{ column_name }} > {{ max_value }}
{% endtest %}

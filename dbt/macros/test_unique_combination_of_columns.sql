{#
  Generic test: the given columns form a unique key. (A small stand-in for
  dbt_utils.unique_combination_of_columns, to keep the project free of
  package dependencies.)
#}
{% test unique_combination_of_columns(model, combination_of_columns) %}
select {{ combination_of_columns | join(', ') }}, count(*) as n
from {{ model }}
group by all
having count(*) > 1
{% endtest %}

{#
  Use the custom schema name as-is (staging, marts, ...) instead of dbt's
  default "<target_schema>_<custom>" so the warehouse reads cleanly for
  the dashboard and ad-hoc queries.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name | trim if custom_schema_name else target.schema }}
{%- endmacro %}

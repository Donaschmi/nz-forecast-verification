{#
  Signed difference a - b between two compass bearings, in degrees, wrapped
  to (-180, 180]. A forecast of 350 deg against an observed 10 deg is an
  error of -20 deg, not 340 deg.
#}
{% macro angular_difference(a, b) -%}
    (180 - (((180 - (({{ a }}) - ({{ b }}))) % 360 + 360) % 360))
{%- endmacro %}

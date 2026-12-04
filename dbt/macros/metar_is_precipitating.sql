{#
  True when the present-weather group of a METAR reports precipitation
  falling at the station: drizzle, rain, snow, hail and the like, with any
  intensity (-/+) or descriptor (SH showers, TS thunderstorm, FZ freezing).

  Not counted: VC (in the vicinity, not at the station), RE (recent, ended
  before the report) and anything in the RMK section. NULL when an automatic
  station's weather sensor reported "//" (not available).
#}
{% macro metar_is_precipitating(raw_text) -%}
    case
        when regexp_matches(split_part({{ raw_text }}, ' RMK', 1), '(^| )//( |$)') then null
        else regexp_matches(
            split_part({{ raw_text }}, ' RMK', 1),
            '(^| )[-+]?(SH|TS|FZ)?(DZ|RA|SN|SG|PL|GR|GS|UP)+( |$)'
        )
    end
{%- endmacro %}

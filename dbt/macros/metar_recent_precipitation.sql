{#
  True when a METAR reports recent precipitation (RERA, REDZ, RESHRA...):
  precipitation that fell since the previous routine report but had ended by
  report time. Used to tell whether it rained at any point during an hour,
  not only at the moment of the report. Remarks (RMK) are ignored.
#}
{% macro metar_recent_precipitation(raw_text) -%}
    regexp_matches(
        split_part({{ raw_text }}, ' RMK', 1),
        '(^| )RE(SH|TS|FZ)?(DZ|RA|SN|SG|PL|GR|GS|UP)+( |$)'
    )
{%- endmacro %}

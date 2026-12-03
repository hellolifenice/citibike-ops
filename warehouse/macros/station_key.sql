{#- Citi Bike station ids look like 5980.10. Some source rows drop the trailing zero
    (5980.1), which would split one station into two. Restore it so every source matches. -#}
{% macro station_key(col) -%}
    case when regexp_matches(cast({{ col }} as varchar), '^[0-9]+\.[0-9]$')
         then cast({{ col }} as varchar) || '0'
         else cast({{ col }} as varchar) end
{%- endmacro %}

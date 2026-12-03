{# Use the folder schema names as-is (staging / intermediate / marts) instead of main_staging etc. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name if custom_schema_name else target.schema }}
{%- endmacro %}

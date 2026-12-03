{% test unique_combination(model, columns) %}
select {{ columns | join(', ') }}, count(*) as n
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}

{% test min_value(model, column_name, threshold) %}
select * from {{ model }} where {{ column_name }} < {{ threshold }}
{% endtest %}

{% test dbt_utils_free_positive_or_null(model, column_name) %}
select * from {{ model }} where {{ column_name }} is not null and {{ column_name }} <= 0
{% endtest %}

from django import template

register = template.Library()


@register.filter
def get_item(mapping, key):
    """Dict lookup with a dynamic key: {{ my_dict|get_item:key }}."""
    if hasattr(mapping, 'get'):
        return mapping.get(key)
    return None
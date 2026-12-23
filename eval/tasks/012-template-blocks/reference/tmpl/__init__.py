"""작은 템플릿 엔진. render(template, context) -> str"""

from tmpl.errors import TemplateError
from tmpl.render import render

__all__ = ["TemplateError", "render"]

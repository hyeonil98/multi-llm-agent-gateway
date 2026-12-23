import pytest
from tmpl import TemplateError, render


def test_variables_and_escape():
    assert render("Hi {{ name }}!", {"name": "<b>Kim</b>"}) == "Hi &lt;b&gt;Kim&lt;/b&gt;!"
    assert render("{{name|raw}}", {"name": "<b>"}) == "<b>"


def test_dotted_lookup_and_missing():
    ctx = {"user": {"tags": ["a", "b"]}}
    assert render("{{ user.tags.1 }}", ctx) == "b"
    assert render("[{{ nope }}][{{ user.x.y }}]", ctx) == "[][]"


def test_errors():
    with pytest.raises(TemplateError) as e:
        render("ok\n{{ a", {})
    assert e.value.line == 2
    with pytest.raises(TemplateError):
        render("{{ a|upper }}", {})

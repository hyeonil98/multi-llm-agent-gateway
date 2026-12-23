import pytest
from tmpl import TemplateError, render


def err_line(template, ctx=None):
    with pytest.raises(TemplateError) as e:
        render(template, ctx or {})
    assert isinstance(e.value, ValueError)
    return e.value.line


# ---- 기존 동작 유지
def test_existing_behavior():
    assert render("Hi {{ name }}!", {"name": "<b>\"K\" & 'J'</b>"}) == \
        "Hi &lt;b&gt;&quot;K&quot; &amp; &#x27;J&#x27;&lt;/b&gt;!"
    assert render("{{ name | raw }}", {"name": "<b>"}) == "<b>"
    assert render("{{ a.0.b }}|{{ none }}|{{ zero }}", {"a": [{"b": 1}], "none": None, "zero": 0}) == "1||0"
    assert render("no tags\n", {}) == "no tags\n"
    assert err_line("x\n\n{{ 1bad }}") == 3
    assert err_line("{{ a|upper }}") == 1
    assert err_line("{{ a\n}}") == 1


def test_example_from_spec():
    t = ("<ul>\n  {% for u in users %}\n  <li>{{ loop.index }}. {{ u.name }}"
         "{% if u.admin %} (admin){% endif %}</li>\n  {% endfor %}\n</ul>\n")
    ctx = {"users": [{"name": "A", "admin": True}, {"name": "B"}]}
    assert render(t, ctx) == "<ul>\n  <li>1. A (admin)</li>\n  <li>2. B</li>\n</ul>\n"


# ---- if
@pytest.mark.parametrize("ctx,want", [
    ({"x": True}, "Y"), ({"x": 1}, "Y"), ({"x": "s"}, "Y"), ({"x": [0]}, "Y"),
    ({"x": False}, "N"), ({"x": 0}, "N"), ({"x": ""}, "N"), ({"x": []}, "N"), ({"x": None}, "N"), ({}, "N"),
])
def test_if_truthiness(ctx, want):
    assert render("{% if x %}Y{% else %}N{% endif %}", ctx) == want


def test_if_not_and_no_else():
    assert render("[{% if not x %}empty{% endif %}]", {}) == "[empty]"
    assert render("[{% if not x %}empty{% endif %}]", {"x": 1}) == "[]"
    assert render("[{%if x%}a{%endif%}]", {"x": 1}) == "[a]"
    assert render("{% if a.b.c %}deep{% endif %}", {"a": {"b": {"c": 1}}}) == "deep"


# ---- for
def test_for_basic_and_loop_vars():
    t = ("{% for x in xs %}{{ loop.index }}:{{ x }}{% if loop.first %}F{% endif %}"
         "{% if loop.last %}L{% endif %},{% endfor %}")
    assert render(t, {"xs": ["a", "b", "c"]}) == "1:aF,2:b,3:cL,"
    assert render(t, {"xs": ["only"]}) == "1:onlyFL,"
    assert render(t, {"xs": []}) == ""
    assert render(t, {"xs": None}) == ""
    assert render(t, {}) == ""
    assert render("{% for c in s %}{{ c }}-{% endfor %}", {"s": "ab"}) == "a-b-"
    assert render("{% for k in d %}{{ k }}{% endfor %}", {"d": {"p": 1, "q": 2}}) == "pq"


def test_for_escapes_items():
    assert render("{% for x in xs %}{{ x }}{{ x|raw }}{% endfor %}", {"xs": ["<"]}) == "&lt;<"


def test_nested_loops_and_inner_loop_vars():
    t = "{% for r in rows %}{% for c in r %}{{ loop.index }}{{ c }} {% endfor %}/{{ loop.index }};{% endfor %}"
    assert render(t, {"rows": [["a", "b"], ["c"]]}) == "1a 2b /1;1c /2;"


def test_shadowing_and_restore():
    t = "{{ x }}|{% for x in xs %}{{ x }}{% endfor %}|{{ x }}|{{ loop }}"
    assert render(t, {"x": "outer", "xs": [1, 2], "loop": "L"}) == "outer|12|outer|L"


def test_outer_loop_var_visible_inside_inner():
    t = "{% for a in xs %}{% for b in ys %}{{ a }}{{ b }} {% endfor %}{% endfor %}"
    assert render(t, {"xs": [1, 2], "ys": ["x", "y"]}) == "1x 1y 2x 2y "


def test_attribute_paths_on_loop_items():
    class U:
        def __init__(self, n):
            self.name = n
    assert render("{% for u in us %}{{ u.name }}{% endfor %}", {"us": [U("a"), U("b")]}) == "ab"


def test_if_inside_for_with_else():
    t = "{% for n in ns %}{% if n %}{{ n }}{% else %}zero{% endif %} {% endfor %}"
    assert render(t, {"ns": [1, 0, 2]}) == "1 zero 2 "


def test_not_iterable():
    assert err_line("a\n{% for x in n %}{% endfor %}", {"n": 5}) == 2


# ---- 줄 정리
def test_standalone_tag_lines_removed():
    t = "a\n{% if x %}\nb\n   {% else %}  \nc\n\t{% endif %}\nd\n"
    assert render(t, {"x": 1}) == "a\nb\nd\n"
    assert render(t, {}) == "a\nc\nd\n"


def test_standalone_last_line_without_newline():
    assert render("a\n{% if x %}\nb\n{% endif %}", {"x": 1}) == "a\nb\n"


def test_crlf_standalone():
    assert render("a\r\n{% if x %}\r\nb\r\n{% endif %}\r\n", {"x": 1}) == "a\r\nb\r\n"


def test_non_standalone_lines_kept():
    assert render("x {% if a %}y{% endif %}\n", {"a": 1}) == "x y\n"
    assert render("{% if a %}y{% endif %}\n", {}) == "\n"
    assert render("  {{ v }}  \n", {}) == "    \n"
    assert render("{% if a %}{% endif %}\n", {}) == "\n"


def test_for_lines():
    t = "start\n{% for i in xs %}\n- {{ i }}\n{% endfor %}\nend\n"
    assert render(t, {"xs": [1, 2]}) == "start\n- 1\n- 2\nend\n"
    assert render(t, {"xs": []}) == "start\nend\n"


# ---- 오류
@pytest.mark.parametrize("t,line", [
    ("{% %}", 1),
    ("a\n{% foo %}", 2),
    ("{% if %}{% endif %}", 1),
    ("{% if a b %}{% endif %}", 1),
    ("{% if 1x %}{% endif %}", 1),
    ("{% for x xs %}{% endfor %}", 1),
    ("{% for x in %}{% endfor %}", 1),
    ("{% for 1x in xs %}{% endfor %}", 1),
    ("{% for loop in xs %}{% endfor %}", 1),
    ("{% for x in xs ys %}{% endfor %}", 1),
    ("ok\n{% else %}", 2),
    ("{% endif %}", 1),
    ("{% endfor %}", 1),
    ("{% if a %}\n{% else %}\n{% else %}\n{% endif %}", 3),
    ("{% for x in xs %}\n{% endif %}", 2),
    ("{% if a %}\n{% endfor %}", 2),
    ("{% else x %}", 1),
    ("{% endif x %}", 1),
    ("a {% if x", 1),
    ("a\nb {% if x\n%}", 2),
])
def test_syntax_errors(t, line):
    assert err_line(t) == line


def test_unclosed_reports_innermost():
    assert err_line("{% if a %}\n x\n{% for i in xs %}\n") == 3
    assert err_line("{% for i in xs %}\n{% if a %}\n{% endif %}\n") == 1


def test_errors_raised_even_if_branch_not_taken():
    assert err_line("{% if no %}{{ 1bad }}{% endif %}") == 1
    assert err_line("{% for x in none %}{% bogus %}{% endfor %}") == 1

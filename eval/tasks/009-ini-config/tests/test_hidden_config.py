import pytest
from config import ConfigError, parse


def err_line(text):
    with pytest.raises(ConfigError) as e:
        parse(text)
    assert isinstance(e.value, ValueError)
    return e.value.line


def test_example_from_spec():
    text = "[DEFAULT]\nhome = /srv\n\n[app]\nName = demo  # 설명\nlog = ${home}/${name}.log\ncost = $$5\n"
    assert parse(text)["app"] == {"name": "demo  # 설명", "log": "/srv/demo  # 설명.log", "cost": "$5",
                                  "home": "/srv"}


def test_basic_order_case_and_separators():
    text = "[B]\nZ=1\na : x=y\nurl = http://h:80\n[a]\nk=\n"
    r = parse(text)
    assert list(r) == ["B", "a"]
    assert r["B"] == {"z": "1", "a": "x=y", "url": "http://h:80"}
    assert list(r["B"]) == ["z", "a", "url"]
    assert r["a"] == {"k": ""}


def test_comments_and_crlf():
    text = "# top\r\n; also\r\n[s]\r\n  # indented comment\r\nk = v ; not comment\r\n"
    assert parse(text) == {"s": {"k": "v ; not comment"}}


def test_continuation_lines():
    text = "[s]\nk = first\n   second\n\t third  \n# comment keeps going\n  fourth\n\nj=2\n"
    assert parse(text)["s"] == {"k": "first\nsecond\nthird\nfourth", "j": "2"}


def test_continuation_of_empty_value():
    assert parse("[s]\nk =\n  a\n  b\n")["s"]["k"] == "\na\nb"


@pytest.mark.parametrize("text,line", [
    ("  x = 1\n", 1),
    ("[s]\n  x\n", 2),
    ("[s]\nk=1\n\n  more\n", 4),
    ("k = 1\n[s]\n", 1),
    ("[s]\njust words\n", 2),
    ("[s]\n= 1\n", 2),
    ("[s]\n[]\n", 2),
    ("[s]\n[ \t]\n", 2),
    ("[s\n", 1),
    ("[s] # c\n", 1),
    ("[s]\nk=1\nK=2\n", 3),
    ("[s]\nk=1\n[t]\n[s]\nk=2\n", 5),
])
def test_syntax_errors(text, line):
    assert err_line(text) == line


def test_repeated_section_merges():
    r = parse("[s]\na=1\n[t]\nb=2\n[s]\nc=3\n")
    assert r == {"s": {"a": "1", "c": "3"}, "t": {"b": "2"}}
    assert list(r) == ["s", "t"]


def test_section_names_case_sensitive():
    r = parse("[S]\na=1\n[s]\na=2\n")
    assert r == {"S": {"a": "1"}, "s": {"a": "2"}}


def test_default_inheritance_order():
    r = parse("[DEFAULT]\nx=1\ny=2\n[a]\ny=override\nz=3\n[b]\n")
    assert r["DEFAULT"] == {"x": "1", "y": "2"}
    assert list(r["a"].items()) == [("y", "override"), ("z", "3"), ("x", "1")]
    assert r["b"] == {"x": "1", "y": "2"}
    assert list(r) == ["DEFAULT", "a", "b"]


def test_default_after_sections_still_applies():
    r = parse("[a]\nk=${base}/x\n[DEFAULT]\nbase=/d\n")
    assert r["a"] == {"k": "/d/x", "base": "/d"}


def test_interpolation_cross_section_nested_and_case():
    text = "[paths]\nRoot = /opt\nbin = ${root}/bin\n[app]\nexe = ${paths:BIN}/run\nalias = ${ exe }\n"
    r = parse(text)
    assert r["app"]["exe"] == "/opt/bin/run"
    assert r["app"]["alias"] == "/opt/bin/run"


def test_inherited_value_resolved_in_inheriting_section():
    text = "[DEFAULT]\nbase=/default\npath=${base}/x\n[a]\nbase=/a\n[b]\n"
    r = parse(text)
    assert r["a"]["path"] == "/a/x"
    assert r["b"]["path"] == "/default/x"
    assert r["DEFAULT"]["path"] == "/default/x"


def test_cross_section_reference_falls_back_to_that_sections_default():
    text = "[DEFAULT]\nport=80\n[web]\n[app]\nurl=h:${web:port}\n"
    assert parse(text)["app"]["url"] == "h:80"


def test_dollar_escape_not_double_unescaped():
    text = "[s]\nprice = $$$$5\nref = ${price}!\nmix = a$$b${price}\n"
    r = parse(text)["s"]
    assert r["price"] == "$$5"
    assert r["ref"] == "$$5!"
    assert r["mix"] == "a$b$$5"


def test_multiline_value_interpolated():
    r = parse("[s]\na = x\n  ${b}\nb = y\n")["s"]
    assert r["a"] == "x\ny"


@pytest.mark.parametrize("text,line", [
    ("[s]\nk = ${missing}\n", 2),
    ("[s]\nk = ${nosuch:k}\n", 2),
    ("[s]\na=1\nk = ${s:}\n", 3),
    ("[s]\nk = ${a\n", 2),
    ("[s]\nk = 5$\n", 2),
    ("[s]\nk = $x\n", 2),
    ("[s]\nok=1\n\nk = x\n  ${nope}\n", 4),
])
def test_interpolation_errors_line(text, line):
    assert err_line(text) == line


def test_cycles():
    for text in ("[s]\na=${a}\n", "[s]\na=${b}\nb=${a}\n", "[s]\na=${t:x}\n[t]\nx=${s:a}\n"):
        with pytest.raises(ConfigError):
            parse(text)


def test_default_key_not_found_via_other_missing_section():
    with pytest.raises(ConfigError):
        parse("[DEFAULT]\nk=1\n[a]\nx=${b:k}\n")


def test_empty_text():
    assert parse("") == {}
    assert parse("\n  \n# only comments\n") == {}

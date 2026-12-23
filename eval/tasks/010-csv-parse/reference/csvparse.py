class CsvError(ValueError):
    def __init__(self, msg: str, line: int):
        super().__init__(f"line {line}: {msg}")
        self.line = line


def parse_csv(text: str, delimiter: str = ",", strict_columns: bool = False) -> list[list[str]]:
    if not isinstance(delimiter, str) or len(delimiter) != 1 or delimiter in '"\r\n':
        raise ValueError(f"bad delimiter: {delimiter!r}")
    rows: list[list[str]] = []
    if not text:
        return rows
    n, i, line = len(text), 0, 1
    record: list[str] = []
    record_line = 1
    ends = (delimiter, "\r", "\n")

    def finish():
        if strict_columns and rows and len(record) != len(rows[0]):
            raise CsvError(f"expected {len(rows[0])} fields, got {len(record)}", record_line)
        rows.append(record)

    while True:
        if i < n and text[i] == '"':
            start, i, buf = line, i + 1, []
            while True:
                if i >= n:
                    raise CsvError("unterminated quote", start)
                c = text[i]
                if c == '"':
                    if text[i + 1:i + 2] == '"':
                        buf.append('"')
                        i += 2
                        continue
                    i += 1
                    break
                if c == "\r":
                    line += 1
                    if text[i + 1:i + 2] == "\n":
                        buf.append("\r\n")
                        i += 2
                        continue
                elif c == "\n":
                    line += 1
                buf.append(c)
                i += 1
            if i < n and text[i] not in ends:
                raise CsvError("unexpected character after closing quote", line)
            record.append("".join(buf))
        else:
            j = i
            while j < n and text[j] not in ends:
                j += 1
            record.append(text[i:j])
            i = j
        if i >= n:
            finish()
            return rows
        if text[i] == delimiter:
            i += 1
            continue
        i += 2 if text[i:i + 2] == "\r\n" else 1
        line += 1
        finish()
        record, record_line = [], line
        if i >= n:
            return rows

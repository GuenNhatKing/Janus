def contains_whitespace(value: str) -> bool:
    return any(char.isspace() for char in value)


def contains_special_characters(value: str) -> bool:
    return any(not char.isalnum() and not char.isspace() for char in value)


def contains_digit(value: str) -> bool:
    return any(char.isdigit() for char in value)


def contains_uppercase(value: str) -> bool:
    return any(char.isupper() for char in value)


def contains_lowercase(value: str) -> bool:
    return any(char.islower() for char in value)


def contains_tab_or_line_breaks(value: str) -> bool:
    """
    Kiểm tra các ký tự tab và xuống dòng:
    - \\t: Tab ngang
    - \\n: Xuống dòng (LF)
    - \\r: Về đầu dòng (CR)
    - \\v: Tab dọc
    - \\f: Ngắt trang
    - \\u0085: Ký tự xuống dòng Unicode (NEL)
    - \\u2028: Dấu phân tách dòng Unicode
    - \\u2029: Dấu phân tách đoạn Unicode
    """
    return any(char in "\t\n\r\v\f\u0085\u2028\u2029" for char in value)

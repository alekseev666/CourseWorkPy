SCHEMES = {
    "1": ("Замена букв", [
        ("а", "я"),
        ("б", "ю"),
        ("в", "э"),
    ]),
    "2": ("Убрать лишние пробелы", [
        ("  ", " "),
        (" ,", ","),
        (" .", "."),
        (" !", "!"),
        (" ?", "?"),
    ]),
    "3": ("Раскрыть сокращения", [
        ("т. е.", "то есть"),
        ("и т. д.", "и так далее"),
        ("и т. п.", "и тому подобное"),
    ]),
}


def parse_scheme(rules_text):
    """Читает правила вида «левая часть->правая часть» по строкам."""
    scheme = []
    for number, line in enumerate(rules_text.splitlines(), start=1):
        if not line.strip():
            continue

        # Пробелы могут быть частью поиска и замены.
        pattern, arrow, replacement = line.partition("->")
        if not arrow:
            raise ValueError(f"Строка {number}: между частями правила нужен знак ->.")
        scheme.append((pattern, replacement))

    if not scheme:
        raise ValueError("Введите хотя бы одно правило.")

    return scheme

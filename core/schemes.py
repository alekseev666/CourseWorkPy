import json
from pathlib import Path


def encode_part(value):
    """Экранирует служебные символы для записи правила в одну строку"""
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")


def decode_part(value):
    """Восстанавливает пробельные символы и обратные косые черты"""
    # Неизвестные сочетания с обратной косой чертой оставляем как есть
    symbols = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\"}
    result = []
    index = 0
    while index < len(value):
        symbol = value[index]
        if symbol == "\\" and index + 1 < len(value) and value[index + 1] in symbols:
            index += 1
            symbol = symbols[value[index]]
        result.append(symbol)
        index += 1
    return "".join(result)


def parse_scheme(rules_text):
    """Читает по одному правилу с каждой строки"""
    scheme = []
    for number, line in enumerate(rules_text.splitlines(), start=1):
        if not line.strip():
            continue
        pattern, arrow, replacement = line.partition("=")
        if not arrow:
            # В ранних версиях проекта разделителем была стрелка
            pattern, arrow, replacement = line.partition("->")
        if not arrow:
            raise ValueError(f"Строка {number}: между частями правила нужен знак =")
        if not pattern and arrow == "=":
            raise ValueError(f"Строка {number}: левая часть правила не может быть пустой")
        scheme.append((decode_part(pattern), decode_part(replacement)))
    if not scheme:
        raise ValueError("Введите хотя бы одно правило")
    return scheme


def read_scheme(path):
    """Читает JSON и проверяет формат правил"""
    try:
        with path.open(encoding="utf-8-sig") as file:
            document = json.load(file)
    except json.JSONDecodeError as error:
        raise ValueError(f"Некорректный JSON, строка {error.lineno}") from error
    except UnicodeError as error:
        raise ValueError("Файл схемы должен быть в кодировке UTF-8") from error
    return validate_document(document)


def validate_document(document):
    """Проверяет содержимое JSON перед открытием или сохранением"""
    if not isinstance(document, dict):
        raise ValueError("В JSON нужен объект с полем rules")
    rules = document.get("rules")
    if not isinstance(rules, list):
        raise ValueError("В поле rules нужен список строк")
    for rule in rules:
        if not isinstance(rule, str) or "\n" in rule or "\r" in rule:
            raise ValueError("Каждое правило должно занимать одну строку")
    parse_scheme("\n".join(rules))
    return document


EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"
SCHEMES = {}
for key, name in enumerate(("Преобразование заглавных букв в строчные",
                            "Убрать лишние пробелы", "Раскрыть сокращения"), start=1):
    document = read_scheme(EXAMPLES_DIR / (name + ".json"))
    SCHEMES[str(key)] = (name, parse_scheme("\n".join(document["rules"])))

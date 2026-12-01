from argparse import ArgumentParser

from markov import MAX_STEPS, count_rule_uses, normal_algorithm, run_with_steps
from schemes import SCHEMES, parse_scheme

STOP_MESSAGES = {
    "no_match": "Подходящих правил больше нет.",
    "final_rule": "Сработало заключительное правило.",
    "limit": f"Достигнут лимит замен ({MAX_STEPS}).",
}


def read_scheme():
    """Предлагает выбрать готовую схему или ввести свои правила."""
    print("Выберите схему подстановок:")
    for number, (name, _) in SCHEMES.items():
        print(f"{number}. {name}")
    print("0. Свои правила")

    choice = input("Номер схемы [1]: ").strip() or "1"
    if choice in SCHEMES:
        return SCHEMES[choice][1]
    if choice != "0":
        raise ValueError("Нет схемы с таким номером.")

    print("Введите правила по одному на строку, например кот->пёс.")
    print("Для удаления оставьте правую часть пустой, например кот->.")
    print("Для остановки после замены поставьте * в конце, например кот->пёс*.")
    print("Пробелы входят в правило. Пустая строка завершает ввод.")
    lines = []
    while True:
        line = input()
        if not line:
            break
        lines.append(line)

    return parse_scheme("\n".join(lines))


def print_steps(scheme, history):
    """Печатает подстановки, а затем число срабатываний правил."""
    if not history:
        print("Подстановок не было.")
    for number, (rule_number, before, after) in enumerate(history, start=1):
        print(f"Шаг {number}, правило {rule_number}: {before!r} → {after!r}")

    print("Число срабатываний:")
    counts = count_rule_uses(scheme, history)
    for number, (pattern, replacement) in enumerate(scheme, start=1):
        print(f"{number}. {pattern!r} -> {replacement!r}: {counts[number - 1]}")


def main(show_steps=False):
    """Читает текст и схему, затем показывает результат подстановок."""
    try:
        text = input("Введите текст: ")
        scheme = read_scheme()
        if show_steps:
            result, history, reason = run_with_steps(text, scheme)
            print_steps(scheme, history)
            print(STOP_MESSAGES[reason])
            if reason == "limit":
                print("Текст на момент остановки:", result)
                return
        else:
            result = normal_algorithm(text, scheme)
    except (ValueError, RuntimeError) as error:
        print(error)
        return
    except EOFError:
        print("Ввод завершён.")
        return

    print("Результат:", result)


if __name__ == '__main__':
    parser = ArgumentParser(description="Обработка текста по схеме Маркова")
    parser.add_argument("--steps", action="store_true", help="показать подстановки")
    args = parser.parse_args()
    main(args.steps)

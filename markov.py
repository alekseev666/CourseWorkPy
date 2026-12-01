MAX_STEPS = 1000


def normal_algorithm(text, scheme, max_steps=MAX_STEPS):
    """Выполняет схему и возвращает итоговый текст."""
    result, reason = _apply_rules(text, scheme, max_steps)
    if reason == "limit":
        raise RuntimeError(f"Достигнут лимит замен ({max_steps}).")
    return result


def run_with_steps(text, scheme, max_steps=MAX_STEPS):
    """Возвращает текст, список подстановок и причину остановки."""
    history = []
    result, reason = _apply_rules(text, scheme, max_steps, history)
    return result, history, reason


def count_rule_uses(scheme, history):
    """Считает число подстановок для каждого правила по порядку."""
    counts = [0] * len(scheme)
    for rule_number, _, _ in history:
        counts[rule_number - 1] += 1
    return counts


def _apply_rules(text, scheme, max_steps, history=None):
    """На каждом шаге выполняет первое подходящее правило."""
    steps = 0
    while True:
        for rule_number, (pattern, replacement) in enumerate(scheme, start=1):
            if pattern not in text:
                continue

            if steps >= max_steps:
                return text, "limit"

            # Звёздочка обозначает остановку и не входит в текст замены.
            final_rule = replacement.endswith('*')
            if final_rule:
                replacement = replacement[:-1]

            new_text = text.replace(pattern, replacement, 1)
            if history is not None:
                history.append((rule_number, text, new_text))

            text = new_text
            steps += 1
            if final_rule:
                return text, "final_rule"

            # После замены снова проверяем схему с первого правила.
            break
        else:
            return text, "no_match"

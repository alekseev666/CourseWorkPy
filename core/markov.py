MAX_STEPS = 100_000
MAX_TEXT_LENGTH = 1_000_000


class StepHistory:
    """Хранит только номер правила и позицию каждой замены"""

    def __init__(self, source, rules):
        """Запоминает исходный текст и готовит списки для истории"""
        self.source = source
        self.result = source
        self.rules = rules
        self.numbers = []
        self.positions = []
        self.row = 0
        self.text = source

    def __len__(self):
        """Возвращает количество выполненных подстановок"""
        return len(self.numbers)

    def changed_range(self, row):
        """Возвращает начало изменения и две длины для текстов до и после"""
        old, new = self.rules[self.numbers[row] - 1]
        new = new.removesuffix("*")
        start = 0
        end_old = len(old)
        end_new = len(new)
        # Общие начало и конец не нужно подсвечивать
        while start < min(end_old, end_new) and old[start] == new[start]:
            start += 1
        while min(end_old, end_new) > start and old[end_old - 1] == new[end_new - 1]:
            end_old -= 1
            end_new -= 1
        return self.positions[row] + start, end_old - start, end_new - start

    def change(self, row, text, backwards=False):
        """Выполняет или отменяет замену по указанному шагу"""
        position = self.positions[row]
        pattern, replacement = self.rules[self.numbers[row] - 1]
        replacement = replacement.removesuffix("*")
        if backwards:
            pattern, replacement = replacement, pattern
        return text[:position] + replacement + text[position + len(pattern):]

    def __getitem__(self, row):
        """Восстанавливает номер правила и тексты до и после шага"""
        if isinstance(row, slice):
            return [self[index] for index in range(*row.indices(len(self)))]
        if row < 0:
            row += len(self)
        if not 0 <= row < len(self):
            raise IndexError("Такого шага нет")

        # Начало и конец уже известны, поэтому до крайних строк легко перейти
        if row < abs(self.row - row):
            self.row = 0
            self.text = self.source
        if len(self) - row < abs(self.row - row):
            self.row = len(self)
            self.text = self.result
        while self.row < row:
            self.text = self.change(self.row, self.text)
            self.row += 1
        while self.row > row:
            self.row -= 1
            self.text = self.change(self.row, self.text, backwards=True)
        return self.numbers[row], self.text, self.change(row, self.text)

    def __eq__(self, other):
        """Сравнивает историю с другой последовательностью шагов"""
        if not isinstance(other, (StepHistory, list, tuple)):
            return NotImplemented
        if len(self) != len(other):
            return False
        for row in range(len(self)):
            if self[row] != other[row]:
                return False
        return True


def normal_algorithm(text, scheme, max_steps=MAX_STEPS):
    """Выполняет схему и возвращает итоговый текст без истории"""
    result, reason = _apply_rules(text, scheme, max_steps)
    if reason == "limit":
        raise RuntimeError(f"Достигнут лимит замен ({max_steps})")
    return result


def run_with_steps(text, scheme, max_steps=MAX_STEPS):
    """Возвращает текст, историю подстановок и причину остановки"""
    history = StepHistory(text, scheme)
    result, reason = _apply_rules(text, scheme, max_steps, history)
    history.result = result
    return result, history, reason


def count_rule_uses(scheme, history):
    """Считает, сколько раз сработало каждое правило"""
    counts = [0] * len(scheme)
    if isinstance(history, StepHistory):
        for number in history.numbers:
            counts[number - 1] += 1
    else:
        for number, before, after in history:
            counts[number - 1] += 1
    return counts


def apply_rule(text, rule):
    """Заменяет первое вхождение без звёздочки в конце правой части"""
    pattern, replacement = rule
    return text.replace(pattern, replacement.removesuffix("*"), 1)


def restore_steps(text, scheme, numbers):
    """Восстанавливает историю по номерам правил из базы"""
    history = StepHistory(text, scheme)
    for number in numbers:
        if type(number) is not int or not 1 <= number <= len(scheme):
            raise ValueError("Некорректный номер правила в истории")
        rule = scheme[number - 1]
        position = text.find(rule[0])
        if position < 0:
            raise ValueError("Правило в истории неприменимо к тексту")
        history.numbers.append(number)
        history.positions.append(position)
        text = apply_rule(text, rule)
    history.result = text
    return history


def _apply_rules(text, scheme, max_steps, history=None):
    """Проверяет правила по порядку до остановки или лимита шагов"""
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError("Исходный текст слишком длинный")
    steps = 0
    while True:
        for number, rule in enumerate(scheme, start=1):
            pattern, replacement = rule
            position = text.find(pattern)
            if position < 0:
                continue
            if steps >= max_steps:
                return text, "limit"
            if len(text) - len(pattern) + len(replacement.removesuffix("*")) > MAX_TEXT_LENGTH:
                raise ValueError("Размер текста превысил допустимый предел")
            # Запоминаем позицию вместо копии всего текста
            if history is not None:
                history.numbers.append(number)
                history.positions.append(position)
            text = apply_rule(text, rule)
            steps += 1
            if replacement.endswith("*"):
                return text, "final_rule"
            # После замены начинаем проверку с первого правила
            break
        else:
            return text, "no_match"


ALPHABET = [
    'а', 'б', 'в', 'г', 'д', 'е', 'ё', 'ж', 'з', 'и',
    'й', 'к', 'л', 'м', 'н', 'о', 'п', 'р', 'с', 'т',
    'у', 'ф', 'х', 'ц', 'ч', 'ш', 'щ', 'ъ', 'ы', 'ь',
    'э', 'ю', 'я', ' '
]

SCHEME = [
    ('а', 'я'),
    ('б', 'ю'),
    ('в', 'э')
]

text = "Мама мыла раму"


def chek_alp(text):
    for i in text:
        if i.lower() not in ALPHABET:
            return 0
    return 1


def NormalAlgorithm(text, scheme):
    while True:
        for pattern, replacement in scheme:
            if pattern in text:

                # Заключительное правило
                if replacement.endswith('*'):
                    text = text.replace(
                        pattern, replacement[:-1], 1
                    )
                    return text

                # Обычное правило
                text = text.replace(pattern, replacement, 1)

                # Начинаем проверку правил заново
                break
        else:
            # Ни одно правило не подошло
            return text


if chek_alp(text) == 0:
    print("Текст не совпадает с алфавитом")
else:
    print("Текст совпадает с алфавитом")
    print(NormalAlgorithm(text, SCHEME))

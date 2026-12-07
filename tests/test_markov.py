import tracemalloc
import pytest

from core.markov import count_rule_uses, normal_algorithm, run_with_steps
from core.schemes import SCHEMES, parse_scheme


class TestMarkov:
    """Проверки выполнения подстановок и истории"""
    def test_rules_are_checked_in_order_from_the_start(self):
        """Проверяет возврат к первому правилу после замены"""
        scheme = [("б", "в"), ("а", "б")]

        result, history, reason = run_with_steps("аб", scheme)

        assert result == "вв"
        assert history == [
            (1, "аб", "ав"),
            (2, "ав", "бв"),
            (1, "бв", "вв"),
        ]
        assert reason == "no_match"

    def test_only_leftmost_match_is_replaced_at_each_step(self):
        """Проверяет замену только первого вхождения"""
        result, history, _ = run_with_steps("ааа", [("а", "б")])

        assert history[0] == (1, "ааа", "баа")
        assert result == "ббб"

    def test_final_rule_stops_processing(self):
        """Проверяет остановку на заключительном правиле"""
        scheme = [("кот", "пёс*"), ("пёс", "лиса")]

        result, history, reason = run_with_steps("кот и кот", scheme)

        assert result == "пёс и кот"
        assert history == [(1, "кот и кот", "пёс и кот")]
        assert reason == "final_rule"

    def test_no_matching_rule(self):
        """Проверяет отсутствие подходящих правил"""
        assert run_with_steps("мир", [("кот", "пёс")]) == ("мир", [], "no_match")

    def test_empty_replacement_deletes_match(self):
        """Проверяет удаление фрагмента пустой правой частью"""
        assert normal_algorithm("кот", [("о", "")]) == "кт"

    def test_empty_pattern_can_insert_text(self):
        """Проверяет вставку по пустому образцу"""
        assert normal_algorithm("", [("", "начало*")]) == "начало"

    def test_cycle_stops_and_keeps_history(self):
        """Проверяет остановку цикла по лимиту и сохранение шагов"""
        scheme = [("а", "б"), ("б", "а")]

        result, history, reason = run_with_steps("а", scheme, max_steps=3)

        assert result == "б"
        assert history == [(1, "а", "б"), (2, "б", "а"), (1, "а", "б")]
        assert reason == "limit"
        with pytest.raises(RuntimeError):
            normal_algorithm("а", scheme, max_steps=3)

    def test_last_allowed_replacement_can_finish_processing(self):
        """Проверяет завершение на последней разрешённой замене"""
        assert run_with_steps("а", [("а", "б")], max_steps=1) == ("б", [(1, "а", "б")], "no_match")

    def test_readme_example_and_rule_counts(self):
        """Проверяет пример из README и подсчёт правил"""
        scheme = SCHEMES["2"][1]

        result, history, _ = run_with_steps("Привет  , мир !", scheme)

        assert result == "Привет, мир!"
        assert len(history) == 3
        assert count_rule_uses(scheme, history) == [0, 0, 0, 1, 1, 0, 1, 0]

    def test_long_history_memory_and_reverse_playback(self):
        """Проверяет память и обратный просмотр длинной истории"""
        tracemalloc.start()
        try:
            result, history, reason = run_with_steps("а" * 6000, [("а", "б")])
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert peak < 8 * 1024 * 1024
        assert len(history) == 6000
        assert reason == "no_match"
        assert history[-1][2] == result
        assert history[-2][1] == "б" * 5998 + "аа"
        assert history[0][1] == "а" * 6000

    def test_deletion_and_longer_replacement_play_back_in_both_directions(self):
        """Проверяет восстановление удалений и вставок в обе стороны"""
        _, history, _ = run_with_steps("xyx", [("x", ""), ("y", "ab*")])
        assert history[2] == (2, "y", "ab")
        assert history[1] == (1, "yx", "y")
        assert history[0] == (1, "xyx", "yx")


class TestScheme:
    """Проверки разбора текстовых правил"""
    def test_spaces_and_empty_replacement_are_preserved(self):
        """Проверяет сохранение пробелов и пустой правой части"""
        assert parse_scheme("  -> \r\n\r\nкот->\r\nпёс->лиса*") == [("  ", " "), ("кот", ""), ("пёс", "лиса*")]

    def test_missing_arrow_reports_line_number(self):
        """Проверяет номер строки в сообщении об ошибке"""
        with pytest.raises(ValueError, match="Строка 3"):
            parse_scheme("кот->пёс\n\nлиса")

    def test_empty_scheme_is_rejected(self):
        """Проверяет отказ от пустой схемы"""
        with pytest.raises(ValueError):
            parse_scheme(" \n\t")



def test_text_growth_is_limited(monkeypatch):
    """Проверяет защиту от слишком длинной строки"""
    monkeypatch.setattr("core.markov.MAX_TEXT_LENGTH", 10)
    with pytest.raises(ValueError, match="Размер текста"):
        run_with_steps("a", [("a", "aa")])

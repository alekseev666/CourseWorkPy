import tracemalloc
import unittest

from core.markov import count_rule_uses, normal_algorithm, run_with_steps
from core.schemes import SCHEMES, parse_scheme


class MarkovTests(unittest.TestCase):
    """Проверки выполнения подстановок и истории"""
    def test_rules_are_checked_in_order_from_the_start(self):
        """Проверяет возврат к первому правилу после замены"""
        scheme = [("б", "в"), ("а", "б")]

        result, history, reason = run_with_steps("аб", scheme)

        self.assertEqual(result, "вв")
        self.assertEqual(history, [
            (1, "аб", "ав"),
            (2, "ав", "бв"),
            (1, "бв", "вв"),
        ])
        self.assertEqual(reason, "no_match")

    def test_only_leftmost_match_is_replaced_at_each_step(self):
        """Проверяет замену только первого вхождения"""
        result, history, _ = run_with_steps("ааа", [("а", "б")])

        self.assertEqual(history[0], (1, "ааа", "баа"))
        self.assertEqual(result, "ббб")

    def test_final_rule_stops_processing(self):
        """Проверяет остановку на заключительном правиле"""
        scheme = [("кот", "пёс*"), ("пёс", "лиса")]

        result, history, reason = run_with_steps("кот и кот", scheme)

        self.assertEqual(result, "пёс и кот")
        self.assertEqual(history, [(1, "кот и кот", "пёс и кот")])
        self.assertEqual(reason, "final_rule")

    def test_no_matching_rule(self):
        """Проверяет отсутствие подходящих правил"""
        self.assertEqual(run_with_steps("мир", [("кот", "пёс")]), ("мир", [], "no_match"))

    def test_empty_replacement_deletes_match(self):
        """Проверяет удаление фрагмента пустой правой частью"""
        self.assertEqual(normal_algorithm("кот", [("о", "")]), "кт")

    def test_empty_pattern_can_insert_text(self):
        """Проверяет вставку по пустому образцу"""
        self.assertEqual(normal_algorithm("", [("", "начало*")]), "начало")

    def test_cycle_stops_and_keeps_history(self):
        """Проверяет остановку цикла по лимиту и сохранение шагов"""
        scheme = [("а", "б"), ("б", "а")]

        result, history, reason = run_with_steps("а", scheme, max_steps=3)

        self.assertEqual(result, "б")
        self.assertEqual(history, [(1, "а", "б"), (2, "б", "а"), (1, "а", "б")])
        self.assertEqual(reason, "limit")
        with self.assertRaises(RuntimeError):
            normal_algorithm("а", scheme, max_steps=3)

    def test_last_allowed_replacement_can_finish_processing(self):
        """Проверяет завершение на последней разрешённой замене"""
        self.assertEqual(
            run_with_steps("а", [("а", "б")], max_steps=1),
            ("б", [(1, "а", "б")], "no_match"),
        )

    def test_readme_example_and_rule_counts(self):
        """Проверяет пример из README и подсчёт правил"""
        scheme = SCHEMES["2"][1]

        result, history, _ = run_with_steps("Привет  , мир !", scheme)

        self.assertEqual(result, "Привет, мир!")
        self.assertEqual(len(history), 3)
        self.assertEqual(count_rule_uses(scheme, history), [0, 0, 0, 1, 1, 0, 1, 0])

    def test_long_history_memory_and_reverse_playback(self):
        """Проверяет память и обратный просмотр длинной истории"""
        tracemalloc.start()
        try:
            result, history, reason = run_with_steps("а" * 6000, [("а", "б")])
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 8 * 1024 * 1024)
        self.assertEqual(len(history), 6000)
        self.assertEqual(reason, "no_match")
        self.assertEqual(history[-1][2], result)
        self.assertEqual(history[-2][1], "б" * 5998 + "аа")
        self.assertEqual(history[0][1], "а" * 6000)

    def test_deletion_and_longer_replacement_play_back_in_both_directions(self):
        """Проверяет восстановление удалений и вставок в обе стороны"""
        _, history, _ = run_with_steps("xyx", [("x", ""), ("y", "ab*")])
        self.assertEqual(history[2], (2, "y", "ab"))
        self.assertEqual(history[1], (1, "yx", "y"))
        self.assertEqual(history[0], (1, "xyx", "yx"))


class SchemeTests(unittest.TestCase):
    """Проверки разбора текстовых правил"""
    def test_spaces_and_empty_replacement_are_preserved(self):
        """Проверяет сохранение пробелов и пустой правой части"""
        self.assertEqual(
            parse_scheme("  -> \r\n\r\nкот->\r\nпёс->лиса*"),
            [("  ", " "), ("кот", ""), ("пёс", "лиса*")],
        )

    def test_missing_arrow_reports_line_number(self):
        """Проверяет номер строки в сообщении об ошибке"""
        with self.assertRaisesRegex(ValueError, "Строка 3"):
            parse_scheme("кот->пёс\n\nлиса")

    def test_empty_scheme_is_rejected(self):
        """Проверяет отказ от пустой схемы"""
        with self.assertRaises(ValueError):
            parse_scheme(" \n\t")


if __name__ == "__main__":
    unittest.main()

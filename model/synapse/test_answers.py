import unittest

from answers import exact_answer


class ExactAnswersTests(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(exact_answer("Чему равно 2 × (14 - 8)?"), "12")
        self.assertEqual(exact_answer("Вычисли 0,1 плюс 0,2."), "0.3")
        self.assertEqual(exact_answer("33 000 + 9 500"), "42500")
        self.assertEqual(exact_answer("8 / 3"), "8/3")
        self.assertEqual(exact_answer("3 ÷ 0"), "На ноль делить нельзя.")

    def test_invalid_input(self):
        self.assertIsNone(exact_answer("1 2"))
        self.assertIsNone(exact_answer("9 ** 99999"))
        self.assertIsNone(exact_answer("объясни, как работает Python"))
        self.assertIsNone(exact_answer('__import__("os")'))

    def test_calendar_and_reference(self):
        self.assertEqual(exact_answer("Сколько дней в феврале 1900 года?"), "28 дней.")
        self.assertEqual(exact_answer("Сколько дней в 2024 году?"), "366 дней.")
        self.assertEqual(exact_answer("Назови столицу Аргентины."), "Буэнос-Айрес.")


if __name__ == "__main__":
    unittest.main()

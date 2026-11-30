import unittest
from copy import deepcopy

from board_reader import answer_from_board, learning_rate_factor, named_people, small_layer_map
from reader_phrases import training_questions


def board():
    return {
        "cards": [
            {"id": "ivan", "type": "person", "label": "Иван Корнеев"},
            {"id": "elena", "type": "person", "label": "Елена Корнеева"},
            {"id": "pay-a", "type": "income", "label": "54000 RUB / месяц", "status": "unreviewed"},
            {"id": "pay-b", "type": "income", "label": "720000 RUB / год", "status": "confirmed"},
            {"id": "job-a", "type": "employment", "label": "Инженер", "source": "справка.txt"},
            {"id": "job-b", "type": "employment", "label": "Логист"},
        ],
        "links": [
            {"from": "ivan", "to": "pay-a"}, {"from": "pay-b", "to": "elena"},
            {"from": "ivan", "to": "job-a"}, {"from": "elena", "to": "job-b"},
        ],
        "materials": [{"name": "справка.txt", "position": 12}],
    }


class TestReader(unittest.TestCase):
    def test_case_forms(self):
        cards = board()["cards"]
        self.assertEqual(named_people(cards, "О доходах Ивана Корнеева"), {"ivan"})
        self.assertEqual(named_people(cards, "Сведения о Елене Корнеевой"), {"elena"})
        self.assertEqual(named_people(cards, "Иван Корнеевский"), set())
        self.assertEqual(named_people(cards, "У Ивана Корнеева и Елены Корнеевой"), {"ivan", "elena"})
        self.assertEqual(named_people([{"id": "e", "type": "person", "label": "Евгений Лунёв"}],
                                     "Трудовой стаж Евгения Лунёва"), {"e"})

    def test_evidence_and_period(self):
        context = {**board(), "question": "Откуда узнали должность Ивана Корнеева?"}
        self.assertEqual(answer_from_board("source", context), "справка.txt, строка 12.")
        first = {**context, "question": "Каков доход Ивана Корнеева?"}
        second = {**context, "question": "Сколько получает Елена Корнеева?"}
        self.assertEqual(answer_from_board("income", first), "54000 RUB / месяц. Не проверено.")
        self.assertEqual(answer_from_board("income", second), "720000 RUB / год. Подтверждено.")
        context["links"] = [link for link in context["links"] if link["from"] != "ivan"]
        context["cards"] = [card for card in context["cards"] if card["id"] != "job-a"]
        self.assertEqual(answer_from_board("source", context), "В материалах доски этих сведений нет.")

    def test_updated_context_and_follow_up(self):
        context = {**board(), "question": "А у неё какой доход?", "subjectId": "elena"}
        self.assertEqual(answer_from_board("income", context), "720000 RUB / год. Подтверждено.")
        fresh = deepcopy(context)
        fresh["cards"][3].update(label="770000 RUB / год", status="doubtful")
        self.assertEqual(answer_from_board("income", fresh), "770000 RUB / год. Сомнительно.")
        context["subjectId"] = "deleted"
        self.assertIn("несколько вариантов", answer_from_board("income", context))

    def test_ambiguity_and_exclusions(self):
        context = {**board(), "question": "Доход Ивана Корнеева и Елены Корнеевой"}
        self.assertIn("Уточни", answer_from_board("income", context))
        context["question"] = "Какая выплата у Елены Корнеевой?"
        context["links"][1]["status"] = "error"
        context["sampledFiles"] = True
        self.assertEqual(answer_from_board("income", context), "В просмотренных материалах не найдено.")

    def test_training_settings(self):
        self.assertEqual(len(small_layer_map(30, 14)), 14)
        self.assertEqual(learning_rate_factor(1, 56, 4), 0.25)
        self.assertEqual(learning_rate_factor(4, 56, 4), 1)
        self.assertAlmostEqual(learning_rate_factor(56, 56, 4), 0.05)
        groups = dict(training_questions())
        self.assertEqual(len(groups), 7)
        self.assertTrue(all(len(set(questions)) >= 40 for questions in groups.values()))


if __name__ == "__main__":
    unittest.main()

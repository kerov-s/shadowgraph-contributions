import ast
import calendar
import operator
import re
from decimal import Decimal, localcontext
from fractions import Fraction


# A small offline reference for common geography questions.
CAPITALS = {
    "россия|россии|российская федерация|рф": "Москва",
    "япония|японии": "Токио",
    "китай|китая|кнр": "Пекин",
    "индия|индии": "Нью-Дели",
    "германия|германии": "Берлин",
    "франция|франции": "Париж",
    "италия|италии": "Рим",
    "испания|испании": "Мадрид",
    "великобритания|великобритании|соединенное королевство": "Лондон",
    "канада|канады": "Оттава",
    "сша|соединенные штаты|соединенных штатов": "Вашингтон",
    "австралия|австралии": "Канберра",
    "бразилия|бразилии": "Бразилиа",
    "аргентина|аргентины": "Буэнос-Айрес",
    "египет|египта": "Каир",
    "турция|турции": "Анкара",
    "южная корея|южной кореи|республика корея": "Сеул",
    "новая зеландия|новой зеландии": "Веллингтон",
}
CAPITAL_BY_COUNTRY = {name: city for names, city in CAPITALS.items() for name in names.split("|")}
MONTHS = {
    variant: number
    for number, variants in enumerate((
        "январь январе января", "февраль феврале февраля", "март марте марта",
        "апрель апреле апреля", "май мае мая", "июнь июне июня", "июль июле июля",
        "август августе августа", "сентябрь сентябре сентября", "октябрь октябре октября",
        "ноябрь ноябре ноября", "декабрь декабре декабря",
    ), 1)
    for variant in variants.split()
}
OPERATIONS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def arithmetic(text):
    expression = re.sub(r"^(?:сколько будет|чему равно|посчитай|вычисли|реши)\s+", "", text)
    for phrase, symbol in (("умножить на", "*"), ("разделить на", "/"), ("плюс", "+"), ("минус", "-")):
        expression = expression.replace(phrase, symbol)
    expression = expression.replace("−", "-").replace("×", "*").replace("÷", "/").replace(",", ".")
    expression = expression.replace("^", "**").removesuffix("=").strip()
    if len(expression) > 96 or not re.fullmatch(r"[0-9 .()+*/-]+", expression):
        return None
    expression = re.sub(r"(?<!\d)\d{1,3}(?: \d{3})+(?!\d)", lambda match: match[0].replace(" ", ""), expression)

    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = Fraction(ast.get_source_segment(expression, node))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = evaluate(node.operand)
            value = -value if isinstance(node.op, ast.USub) else value
        elif isinstance(node, ast.BinOp):
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Pow) and right.denominator == 1 and abs(right) <= 12:
                value = left ** int(right)
            elif type(node.op) in OPERATIONS:
                value = OPERATIONS[type(node.op)](left, right)
            else:
                raise ValueError("unsupported arithmetic")
        else:
            raise ValueError("unsupported arithmetic")
        if max(abs(value.numerator).bit_length(), value.denominator.bit_length()) > 256:
            raise ValueError("result out of range")
        return value

    try:
        result = evaluate(ast.parse(expression, mode="eval").body)
    except ZeroDivisionError:
        return "На ноль делить нельзя."
    except (SyntaxError, ValueError, OverflowError):
        return None
    denominator = result.denominator
    for factor in (2, 5):
        while denominator % factor == 0:
            denominator //= factor
    if denominator != 1:
        return str(result)
    with localcontext() as context:
        context.prec = 340
        return format(Decimal(result.numerator) / Decimal(result.denominator), "f")


def exact_answer(question):
    text = " ".join(question.casefold().replace("ё", "е").split()).rstrip("?!.").strip()
    result = arithmetic(text)
    if result is not None:
        return result
    if re.fullmatch(r"сколько дней (?:в|у|содержит) (?:недел[еиьяю])", text):
        return f"В неделе {len(calendar.day_name)} дней."
    year = re.fullmatch(r"сколько дней в (\d{1,4}) году", text)
    if year and int(year[1]) > 0:
        return f"{365 + int(calendar.isleap(int(year[1])))} дней."
    month = re.fullmatch(r"сколько дней (?:в|во) ([а-я]+)(?:\s+(\d{1,4})(?:\s+год[ау]?)?)?", text)
    if month and month[1] in MONTHS:
        number = MONTHS[month[1]]
        if number == 2 and not month[2]:
            return "В феврале 28 дней, в високосном году — 29."
        year = int(month[2] or 2001)
        if year > 0:
            return f"{calendar.monthrange(year, number)[1]} дней."
    capital = re.fullmatch(r"(?:(?:какая |какой город |назови |назовите )?столиц[ауы]) (?:у |страны |государства )?(.+)", text)
    if capital:
        city = CAPITAL_BY_COUNTRY.get(capital[1])
        if city:
            return city + "."
    return None

"""أشياء أساسية يعرفها دردوف بدون تعليم: الوقت والتاريخ والحساب."""
import ast
import operator
import re
from datetime import datetime, timedelta, timezone

from brain import normalize

RIYADH = timezone(timedelta(hours=3))
DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
OPS = {ast.Add: operator.add, ast.Sub: operator.sub,
       ast.Mult: operator.mul, ast.Div: operator.truediv}


def _calc(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](_calc(node.left), _calc(node.right))
    raise ValueError


def answer(text: str, now: datetime | None = None):
    now = now or datetime.now(RIYADH)
    q = normalize(text)
    clock = f"{now.hour % 12 or 12}:{now.minute:02d} {'الصبح' if now.hour < 12 else 'بالليل' if now.hour >= 18 else 'العصر' if now.hour >= 15 else 'الظهر'}"
    if re.search(r"(كم|وش) (صارت )?الساعه|الساعه كم|وش الوقت|كم الوقت", q):
        return f"الساعة {clock} بتوقيت السعودية"
    if re.search(r"(وش|كم|ايش) (هو )?(التاريخ|تاريخ اليوم)|التاريخ كم", q):
        return f"اليوم {DAYS[now.weekday()]} {now.day}/{now.month}/{now.year}"
    if re.search(r"(وش|ايش) (هو )?اليوم$|اليوم (وش|ايش)( هو)?$|احنا (في )?(وش|اي) يوم", q):
        return f"اليوم {DAYS[now.weekday()]} يا ذكي"
    if re.search(r"(بكره|باكر) (وش|ايش)|(وش|ايش) (يوم )?(بكره|باكر)", q):
        return f"بكرة {DAYS[(now.weekday() + 1) % 7]}"

    digits = str.maketrans("٠١٢٣٤٥٦٧٨٩×÷", "0123456789*/")
    math_text = re.sub(r"<[^>]*>", "", text).translate(digits)
    found = re.search(r"\d[\d.]*(?:\s*[-+*/]\s*\d[\d.]*)+", math_text)
    if found and len(found[0]) <= 40:
        try:
            result = _calc(ast.parse(found[0], mode="eval").body)
            return f"الناتج {round(result, 4):g}"
        except ZeroDivisionError:
            return "تقسم على صفر؟ ارجع ابتدائي"
        except (ValueError, SyntaxError):
            return None
    return None

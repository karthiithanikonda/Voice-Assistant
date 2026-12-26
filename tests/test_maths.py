import pytest

from nova.maths import answer


@pytest.mark.parametrize(
    ("question", "part"),
    [
        ("what is 25 plus 17", "42"),
        ("what is 2 + 3 * 4", "14"),
        ("twenty five times four", "100"),
        ("two lakh plus fifty thousand", "250,000"),
        ("15 percent of 200", "30"),
        ("square root of 144", "12"),
        ("sin 30 degrees", "0.5"),
        ("log of 1000", "3"),
        ("5 factorial", "120"),
        ("0.1 + 0.2", "0.3"),
        ("solve x squared plus 5 x plus 6 equals 0", "minus 3 or x equals minus 2"),
        ("solve x + y = 10 and x - y = 2", "x equals 6, y equals 4"),
        ("2x + 3 = 11", "X equals 4"),
        ("derivative of x cubed", "3x squared"),
        ("integrate x squared from 0 to 3", "9"),
        ("limit of sin x / x as x approaches 0", "1"),
        ("hcf of 12 and 18", "6"),
        ("lcm of 4, 6 and 8", "24"),
        ("average of 10, 20 and 30", "20"),
        ("convert 10 km to miles", "6.2137"),
        ("100 degrees fahrenheit to celsius", "37.7778"),
        ("simple interest on 10000 at 8 percent for 3 years", "2,400.00"),
        ("compound interest on 5000 at 10 percent for 2 years", "1,050.00"),
        ("profit if cost price is 500 and selling price is 650", "30 percent"),
        ("determinant of [[1,2],[3,4]]", "-2"),
        ("table of 7", "70"),
        ("10 divided by 0", "divide by zero"),
        ("9^9^9", "too large"),
    ],
)
def test_answers(question, part):
    assert part in answer(question).say


@pytest.mark.parametrize("text", ["what is python", "what is c plus plus", "open youtube", "how are you", "what is a", "__import__('os')", "x.__class__", "lambda: 1"])
def test_leaves_other_questions_alone(text):
    assert answer(text) is None


def test_graph_has_gaps_where_the_function_is_undefined():
    points = answer("plot 1/x").data["points"]
    assert len(points) == 601
    assert points[300] == [0, None]

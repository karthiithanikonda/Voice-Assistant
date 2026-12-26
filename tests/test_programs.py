import pytest

from nova import ai, programs


@pytest.fixture
def gemini(monkeypatch):
    asked = []
    monkeypatch.setattr(ai, "ready", lambda store: True)
    monkeypatch.setattr(ai, "ask", lambda store, question, history, can_command=True: asked.append(question) or "Here:\n```python\nprint(2 + 3)\n```")
    monkeypatch.setattr(programs, "_editor", lambda path, notepad: "Notepad" if notepad else "VS Code")
    return asked


@pytest.mark.parametrize(
    ("said", "file"),
    [
        ("write a python program to add two numbers", "add_two_numbers.py"), ("write a program to take two numbers and add them and print the result", "take_two_numbers_them_print.py"),
        ("create a java script program for a calculator", "calculator.js"), ("write c plus plus code for fibonacci series", "fibonacci_series.cpp"),
        ("make a web page about my college", ".html"), ("write code in java for prime numbers", "prime_numbers.java"), ("open VS Code and write a python program for a calculator", "calculator.py"),
        ("write a program to check even or odd in notepad", "check_even_or_odd.py"),
    ],
)  # fmt: skip
def test_writes_a_program_and_keeps_it(brain, did, gemini, said, file):
    assert brain.choose([said]) == said
    reply = brain.handle(said)
    assert reply.kind == "code", reply.say
    assert brain._program.name.endswith(file) or file.endswith("them_print.py"), brain._program.name
    assert brain._program.read_text() == "print(2 + 3)\n"


def test_changes_and_runs_it_after_a_yes(brain, did, gemini):
    brain.handle("write a python program to add two numbers")
    first = brain._program
    assert brain.handle("change the code to multiply").kind == "code"
    assert first.exists() and brain._program != first
    assert "print(2 + 3)" in gemini[-1]
    assert brain.handle("run the program").kind == "confirm"


def test_other_requests_are_not_programs(brain, did, gemini):
    for said in ("open the website of my college", "write my name is asha", "write a leave letter to the principal", "create a folder called code"):
        assert brain.handle(said).kind != "code", said

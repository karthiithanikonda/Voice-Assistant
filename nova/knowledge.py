"""Answers that work without the internet: web development topics, basic questions and film ideas."""

import random
import re

# (names, spoken answer, example language, example)
TOPICS = [
    ("html", "HTML is the language that gives a web page its structure: headings, paragraphs, links, images and forms.", "html",
     '<!DOCTYPE html>\n<html lang="en">\n  <head><title>My page</title></head>\n  <body>\n    <h1>Hello</h1>\n    <p>My first <a href="https://example.com">link</a>.</p>\n  </body>\n</html>'),
    ("html tag|html tags|html element", "An HTML tag marks where an element starts and ends. Most elements have an opening tag, some content and a closing tag.", "html",
     "<p>This is a paragraph.</p>\n<img src=\"cat.jpg\" alt=\"A sleeping cat\">  <!-- no closing tag -->"),
    ("semantic html|semantic tags|semantic elements", "Semantic HTML uses elements that describe their meaning, such as header, nav, main, article and footer. It helps screen readers and search engines.", "html",
     "<header>…</header>\n<nav>…</nav>\n<main>\n  <article>…</article>\n</main>\n<footer>…</footer>"),
    ("html form|html forms|form in html", "An HTML form collects what a visitor types and sends it to a server.", "html",
     '<form action="/signup" method="post">\n  <label>Email <input type="email" name="email" required></label>\n  <button>Sign up</button>\n</form>'),
    ("html table|table in html", "An HTML table shows rows and columns. tr is a row, th is a heading cell and td is a data cell.", "html",
     "<table>\n  <tr><th>Subject</th><th>Marks</th></tr>\n  <tr><td>Maths</td><td>92</td></tr>\n</table>"),
    ("css", "CSS controls how a web page looks: colours, fonts, spacing and layout.", "css",
     "h1 {\n  color: navy;\n  font-size: 2rem;\n}\n.card {\n  padding: 1rem;\n  border-radius: 12px;\n}"),
    ("css selector|css selectors|selectors", "A CSS selector chooses which elements a rule applies to. You can select by element, class, id or attribute.", "css",
     "p { }            /* every paragraph */\n.card { }        /* class=\"card\" */\n#menu { }        /* id=\"menu\" */\nnav a:hover { }  /* links in nav, under the mouse */"),
    ("flexbox|css flexbox|flex", "Flexbox places items in one row or one column and shares out the space between them.", "css",
     ".row {\n  display: flex;\n  justify-content: space-between; /* along the row */\n  align-items: center;            /* across the row */\n  gap: 1rem;\n}"),
    ("css grid|grid layout|grid", "CSS Grid places items in rows and columns at the same time, which suits whole page layouts.", "css",
     ".cards {\n  display: grid;\n  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));\n  gap: 1rem;\n}"),
    ("box model|css box model", "In the CSS box model every element is a box made of content, padding, border and margin, from the inside out.", "css",
     "* { box-sizing: border-box; }  /* width now includes padding and border */\n.box { padding: 16px; border: 1px solid; margin: 8px; }"),
    ("css position|position in css", "The position property decides how an element is placed: static, relative, absolute, fixed or sticky.", "css",
     ".parent { position: relative; }\n.badge  { position: absolute; top: 0; right: 0; }  /* measured from .parent */"),
    ("media query|media queries|responsive design|responsive web design", "Responsive design makes a page fit phones and computers. Media queries apply CSS only at certain screen sizes.", "css",
     ".menu { flex-direction: column; }\n@media (min-width: 700px) {\n  .menu { flex-direction: row; }\n}"),
    ("css animation|keyframes|css animations", "A CSS animation moves an element through steps that you define with keyframes.", "css",
     "@keyframes pop {\n  from { transform: scale(.9); opacity: 0; }\n  to   { transform: scale(1);  opacity: 1; }\n}\n.card { animation: pop .3s ease-out; }"),
    ("javascript|js", "JavaScript is the programming language of the web. It makes pages respond to clicks, change content and talk to servers.", "javascript",
     "const button = document.querySelector('button');\nbutton.addEventListener('click', () => {\n  button.textContent = 'Clicked!';\n});"),
    ("var let and const|let and const|let const var|difference between let and const|difference between var and let|let vs const|var vs let", "Use const for values you never reassign and let for values that change. Avoid var, because it ignores block scope.", "javascript",
     "const name = 'Asha';\nlet score = 0;\nscore += 10;     // fine\n// name = 'Ravi'; // TypeError"),
    ("javascript function|function in javascript|arrow function|arrow functions", "A function is a named piece of code that you can run many times with different inputs. Arrow functions are a shorter way to write one.", "javascript",
     "function add(a, b) {\n  return a + b;\n}\nconst multiply = (a, b) => a * b;\nconsole.log(add(2, 3), multiply(2, 3)); // 5 6"),
    ("closure|closures|javascript closure", "A closure is a function that remembers the variables from the place where it was created.", "javascript",
     "function counter() {\n  let count = 0;\n  return () => ++count;\n}\nconst next = counter();\nnext(); // 1\nnext(); // 2"),
    ("promise|promises|javascript promise", "A promise stands for a result that will arrive later. It is pending, then fulfilled or rejected.", "javascript",
     "fetch('/api/marks')\n  .then(response => response.json())\n  .then(marks => console.log(marks))\n  .catch(error => console.error(error));"),
    ("async await|async and await|async", "async and await let you write code that waits for promises as if it ran line by line.", "javascript",
     "async function loadMarks() {\n  try {\n    const response = await fetch('/api/marks');\n    return await response.json();\n  } catch (error) {\n    console.error('Could not load', error);\n  }\n}"),
    ("dom|document object model", "The DOM is the browser's live tree of the page. JavaScript reads and changes the page through it.", "javascript",
     "const item = document.createElement('li');\nitem.textContent = 'New task';\ndocument.querySelector('ul').append(item);"),
    ("event loop|javascript event loop", "JavaScript does one thing at a time. The event loop runs waiting callbacks when the current code has finished, promises first and timers after.", "javascript",
     "console.log(1);\nsetTimeout(() => console.log(4));\nPromise.resolve().then(() => console.log(3));\nconsole.log(2);\n// 1 2 3 4"),
    ("array methods|map filter reduce|javascript array methods|map filter and reduce", "map changes every item, filter keeps some items, and reduce combines all items into one value.", "javascript",
     "const marks = [45, 82, 67];\nmarks.map(m => m + 5);              // [50, 87, 72]\nmarks.filter(m => m > 60);          // [82, 67]\nmarks.reduce((sum, m) => sum + m, 0); // 194"),
    ("double equals and triple equals|== and ===|triple equals|difference between == and ===", "Triple equals compares value and type. Double equals converts the types first, which causes surprises, so prefer triple equals.", "javascript",
     "0 == '0'   // true\n0 === '0'  // false"),
    ("json", "JSON is a text format for sending data between programs. It looks like a JavaScript object with double-quoted names.", "javascript",
     "const text = JSON.stringify({ name: 'Asha', marks: 91 });\nconst data = JSON.parse(text);\nconsole.log(data.marks); // 91"),
    ("node js|nodejs|node", "Node.js runs JavaScript outside the browser. It is used for servers, command line tools and build tools.", "javascript",
     "import { createServer } from 'node:http';\n\ncreateServer((request, response) => {\n  response.end('Hello from Node.js');\n}).listen(3000);"),
    ("npm|node package manager", "npm is the package manager of Node.js. It installs libraries and runs the scripts in package.json.", "bash",
     "npm init -y\nnpm install express\nnpm run dev"),
    ("express|express js|expressjs", "Express is a small Node.js framework for building web servers and APIs.", "javascript",
     "import express from 'express';\nconst app = express();\napp.get('/hello/:name', (req, res) => {\n  res.json({ message: `Hello ${req.params.name}` });\n});\napp.listen(3000);"),
    ("middleware|express middleware", "Middleware is a function that runs between the request and the answer, for example to check a sign-in or write a log.", "javascript",
     "app.use((req, res, next) => {\n  console.log(req.method, req.url);\n  next(); // continue to the next step\n});"),
    ("package json|package.json", "package.json describes a Node.js project: its name, its libraries and its scripts.", "json",
     '{\n  "name": "my-app",\n  "type": "module",\n  "scripts": { "dev": "node --watch server.js" },\n  "dependencies": { "express": "^5.0.0" }\n}'),
    ("react|react js|reactjs", "React is a JavaScript library for building pages from reusable components that update when their state changes.", "javascript",
     "function Counter() {\n  const [count, setCount] = useState(0);\n  return <button onClick={() => setCount(count + 1)}>{count}</button>;\n}"),
    ("api|rest api|rest", "An API is a set of rules that lets one program use another. A REST API uses web addresses with GET, POST, PUT and DELETE.", "javascript",
     "// GET    /students      list\n// POST   /students      add\n// PUT    /students/7    change\n// DELETE /students/7    remove"),
    ("http status codes|status codes|http status code", "Status codes tell you how a request went. 2xx means success, 3xx means moved, 4xx is the client's mistake and 5xx is the server's.", "text",
     "200 OK            201 Created\n301 Moved         304 Not modified\n400 Bad request   401 Not signed in\n403 Forbidden     404 Not found\n500 Server error  503 Busy"),
    ("local storage|localstorage", "localStorage keeps small pieces of text in the browser, even after it is closed. Never keep passwords there.", "javascript",
     "localStorage.setItem('theme', 'dark');\nlocalStorage.getItem('theme'); // 'dark'"),
    ("cors", "CORS is a browser rule. A page may only read another website's answer when that website allows it with a header.", "text",
     "Access-Control-Allow-Origin: https://my-site.com"),
    ("git", "Git records the history of your code, so you can go back, work on branches and share your project.", "bash",
     "git init\ngit add .\ngit commit -m \"First version\"\ngit push"),
    ("sql", "SQL is the language for asking questions to a database.", "sql",
     "SELECT name, marks\nFROM students\nWHERE marks > 80\nORDER BY marks DESC;"),
    ("sql join|join in sql|joins", "A join combines rows from two tables that share a value. An inner join keeps only the matches.", "sql",
     "SELECT s.name, m.score\nFROM students s\nJOIN marks m ON m.student_id = s.id;"),
    ("python", "Python is an easy-to-read programming language used for web servers, data, automation and artificial intelligence.", "python",
     "def grade(marks):\n    return 'pass' if marks >= 35 else 'fail'\n\nprint(grade(72))"),
    ("list comprehension|python list comprehension", "A list comprehension builds a list in one line.", "python", "squares = [n * n for n in range(1, 6)]  # [1, 4, 9, 16, 25]"),
    ("variable|variables", "A variable is a name for a value that a program can use and change.", "javascript", "let age = 19;\nage = age + 1; // 20"),
    ("loop|loops|for loop|while loop", "A loop repeats code. Use a for loop when you know how many times, and a while loop when you wait for a condition.", "javascript",
     "for (let i = 1; i <= 3; i++) console.log(i);\n\nlet n = 8;\nwhile (n > 1) n = n / 2;"),
    ("recursion", "Recursion is when a function calls itself on a smaller problem until it reaches a simple case.", "javascript", "const factorial = n => (n <= 1 ? 1 : n * factorial(n - 1));\nfactorial(5); // 120"),
    ("oop|object oriented programming|object-oriented programming", "Object-oriented programming groups data and the functions that use it into objects. Its four ideas are encapsulation, inheritance, polymorphism and abstraction.", "javascript",
     "class Student {\n  constructor(name) { this.name = name; }\n  greet() { return `Hi, I am ${this.name}`; }\n}\nnew Student('Asha').greet();"),
    ("time complexity|big o|big o notation", "Big O describes how the work grows when the input grows. Searching a list is O of n, binary search is O of log n, and two nested loops are O of n squared.", "text",
     "O(1) < O(log n) < O(n) < O(n log n) < O(n²) < O(2ⁿ)"),
    ("binary search", "Binary search finds a value in a sorted list by halving the search area each time, so it takes about log n steps.", "javascript",
     "function search(list, wanted) {\n  let low = 0, high = list.length - 1;\n  while (low <= high) {\n    const mid = (low + high) >> 1;\n    if (list[mid] === wanted) return mid;\n    if (list[mid] < wanted) low = mid + 1; else high = mid - 1;\n  }\n  return -1;\n}"),
    ("database", "A database stores data so that programs can search and change it safely and quickly.", "", ""),
    ("algorithm", "An algorithm is a clear list of steps that solves a problem.", "", ""),
    ("frontend and backend|front end and back end|backend|frontend|front end|back end", "The front end is what people see and use in the browser. The back end is the server and the database behind it.", "", ""),
    ("artificial intelligence|ai", "Artificial intelligence is software that does tasks which normally need human thinking, such as understanding speech or recognising pictures.", "", ""),
    ("machine learning", "Machine learning is a part of artificial intelligence where a program learns patterns from examples instead of following fixed rules.", "", ""),
]  # fmt: skip

FACTS = {
    r"how many days (?:are )?in a (?:leap )?year": "A year has 365 days, and a leap year has 366.",
    r"how many (?:continents|continent)\b.*": "There are seven continents: Asia, Africa, North America, South America, Antarctica, Europe and Australia.",
    r"how many planets\b.*": "There are eight planets: Mercury, Venus, Earth, Mars, Jupiter, Saturn, Uranus and Neptune.",
    r"(?:what(?:'s| is) )?(?:the )?capital of india": "The capital of India is New Delhi.",
    r"how many states (?:are )?(?:there )?in india": "India has 28 states and 8 union territories.",
    r"(?:what(?:'s| is) )?(?:the )?speed of light": "Light travels about 300,000 kilometres per second in a vacuum.",
    r"(?:what(?:'s| is) )?(?:the )?(?:formula of water|chemical formula (?:of|for) water)": "The formula of water is H2O: two hydrogen atoms and one oxygen atom.",
    r"(?:what is |state |explain )?newton'?s first law.*": "Newton's first law: an object stays at rest, or keeps moving at the same speed in a straight line, unless a force acts on it.",
    r"(?:what is |state |explain )?newton'?s second law.*": "Newton's second law: force equals mass times acceleration.",
    r"(?:what is |state |explain )?newton'?s third law.*": "Newton's third law: every action has an equal and opposite reaction.",
    r"(?:what is |state |explain )?ohm'?s law": "Ohm's law: voltage equals current times resistance.",
    r"(?:what is |state |explain )?(?:the )?pythagoras theorem|(?:what is )?(?:the )?pythagorean theorem": "In a right-angled triangle, the square of the longest side equals the sum of the squares of the other two sides.",
    r"(?:what is )?(?:the )?quadratic formula": "x equals minus b, plus or minus the square root of b squared minus 4 a c, all divided by 2 a. Say an equation and I will solve it.",
}  # fmt: skip

JOKES = [
    "Why did the computer go to the doctor? Because it had a virus.",
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "Why was the maths book sad? It had too many problems.",
    "There are 10 kinds of people: those who understand binary and those who don't.",
    "Why did the student eat the homework? The teacher said it was a piece of cake.",
    "I told my computer I needed a break, and it said: no problem, I will go to sleep.",
]
TIPS = [
    "Study for 25 minutes, then rest for 5. Say: start a study session.",
    "Close the book and write down what you remember. Testing yourself works better than reading again.",
    "Study the hardest topic first, while your mind is fresh.",
    "Review a new topic after one day, after three days and after a week.",
    "Explain the topic aloud to a friend. If you get stuck, that is the part to study.",
]

FILMS = {
    "comedy": ["3 Idiots", "Hera Pheri", "Jathi Ratnalu", "Ee Nagaraniki Emaindhi", "Munna Bhai M.B.B.S.", "Paddington 2"],
    "action": ["Baahubali: The Beginning", "RRR", "Vikram", "Mad Max: Fury Road", "Pokiri", "The Dark Knight"],
    "science fiction": ["Interstellar", "Inception", "The Martian", "Aditya 369", "24", "WALL-E"],
    "thriller": ["Drishyam", "Andhadhun", "Kahaani", "Evaru", "Karthik Calling Karthik", "Agent Sai Srinivasa Athreya"],
    "inspiring": ["Dangal", "Taare Zameen Par", "Jersey", "Chak De! India", "Super 30", "12th Fail"],
    "family": ["Coco", "Bommarillu", "Inside Out", "Sita Ramam", "Mahanati", "Finding Nemo"],
    "telugu": ["Baahubali: The Beginning", "RRR", "Jersey", "Mahanati", "Sita Ramam", "Jathi Ratnalu", "Evaru"],
    "hindi": ["3 Idiots", "Dangal", "12th Fail", "Andhadhun", "Taare Zameen Par", "Swades"],
    "tamil": ["Vikram", "24", "Soorarai Pottru", "96", "Super Deluxe"],
    "english": ["Interstellar", "Inception", "The Martian", "Coco", "The Dark Knight", "Hidden Figures"],
    "student": ["3 Idiots", "12th Fail", "Hidden Figures", "Super 30", "The Man Who Knew Infinity", "Swades"],
}  # fmt: skip
FILM_WORDS = {"sci-fi": "science fiction", "sci fi": "science fiction", "scifi": "science fiction", "funny": "comedy", "motivational": "inspiring", "motivation": "inspiring", "inspirational": "inspiring", "kids": "family", "suspense": "thriller", "students": "student", "bollywood": "hindi", "tollywood": "telugu", "hollywood": "english"}  # fmt: skip

_index = {name: topic for topic in TOPICS for name in topic[0].split("|")}


def _simple(text: str) -> str:
    text = re.sub(r"\b(?:in )?(?:web development|programming|coding|computer science)$", "", text.lower().strip(" ?.")).strip()
    text = re.sub(r"(?<=\w) (?:in|of) (?:html|css|javascript|js|node ?js|react|python)$", "", text)
    return re.sub(r"[.\-]", " ", re.sub(r"^(?:an?|the|some) ", "", text)).strip()


def topic(question: str) -> tuple[str, str] | None:
    """The spoken and written answer about a coding topic."""
    name = _simple(question)
    found = _index.get(question.lower().strip(" ?.")) or _index.get(name) or _index.get(re.sub(r"^difference between ", "", name))
    if not found:
        return None
    _, said, language, example = found
    return said, said + (f"\n\n```{language}\n{example}\n```" if example else "")


def fact(question: str) -> str | None:
    question = question.lower().strip(" ?.")
    return next((answer for pattern, answer in FACTS.items() if re.fullmatch(pattern, question)), None)


def joke() -> str:
    return random.choice(JOKES)


def tip() -> str:
    return random.choice(TIPS)


def films(request: str) -> tuple[str, list[str]]:
    """Film ideas for the kind that was asked for."""
    text = request.lower()
    for word, kind in FILM_WORDS.items():
        text = re.sub(rf"\b{word}\b", kind, text)
    kind = next((kind for kind in FILMS if kind in text), "student")
    return kind, random.sample(FILMS[kind], min(4, len(FILMS[kind])))

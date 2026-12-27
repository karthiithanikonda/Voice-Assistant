# Voice Assistant

[![Tests](https://github.com/karthiithanikonda/Voice-Assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/karthiithanikonda/Voice-Assistant/actions)

A voice assistant for students, for Windows laptops. Talk to it in the browser, or click the blue circle that stays at the top of the screen above every program. It opens and closes websites and apps, plays songs and movies, arranges folders, solves mathematics with the working, runs and checks code, and keeps reminders.

![What it does: opens websites, solves mathematics and sets reminders by voice](docs/overview.svg)

## Start

1. Install [Python 3.12](https://www.python.org/downloads/) and tick **Add python.exe to PATH**.
2. Double-click `start.bat`. The first start installs everything and takes a few minutes.
3. The page opens at <http://127.0.0.1:8020>. Use Chrome or Edge, click the circle and allow the microphone.

Close the page whenever you like: the blue circle stays at the top of the screen. **Click it once and it keeps listening**, also while YouTube, Notepad or any other program is in front. Just say one command after the other.

| Circle | Meaning |
|---|---|
| Grey with a line through it | The microphone is off |
| Blue | Listening |
| Red | It hears you |
| Violet | Thinking |
| Green | Speaking |

Click it again, or say "stop listening", to pause. To stop everything, say "close Nova" or right-click the circle and choose **Quit**. You can drag the circle.

### Turn it on and off

| | How |
|---|---|
| Disable | Say "disable", or press **Ctrl+Alt+N**, or right-click the circle and choose **Disable**, or click **On** at the bottom left of the page |
| Enable | Press **Ctrl+Alt+N** again, or click **Turn on** on the page |

**Ctrl+Alt+N** also works while the assistant is closed: it starts with only the small circle and listens at once. For this, the first start puts the shortcut "Nova on and off" in the Start menu. Delete that shortcut if you do not want the keys.

While it is disabled the circle is hidden, the microphone is closed and no command is carried out. It cannot hear "enable" then, so use the keys or the page. It stays disabled after a restart until you enable it. Reminders wait, and come when you enable it. When it is enabled, the circle comes back and it listens at once.

While it is off it needs almost nothing from the laptop.

While a song or video plays, start with the name: "Nova, pause". Other sounds get very low while you speak and while the assistant answers, and then come back. In a noisy room, turn on **Answer only to its name** in Settings.

## What you can say

| To do | Say |
|---|---|
| Websites | open YouTube · open bbc dot com · search Amazon for shoes · google how to make tea |
| One after the other | open YouTube, then: play the Mahesh Babu song, then: next song · open Amazon and search for shoes |
| Write what I say | open Notepad, then speak: "my name is Asha full stop new line" · delete that · save the file · stop typing |
| Close | close every window · close YouTube · close this tab · close Notepad · close all websites |
| Apps | open Notepad and calculator · open VS Code · open WhatsApp |
| Songs | play Naatu Naatu · next song · pause · volume up · set volume to 40 |
| Movies | play movie Interstellar · watch Leo movie on Netflix · play the trailer of RRR · suggest a comedy movie |
| Folders | open downloads · arrange my files by type · arrange downloads by name · undo · create a folder called Maths in documents · find file notes |
| Maths | solve x squared minus 5x plus 6 equals 0 · derivative of sin x · plot x cubed · EMI on 500000 at 9 percent for 5 years |
| Coding | what is flexbox · explain closures · difference between let and const |
| Planning | remind me to study at 6 pm · set a timer for 10 minutes · add buy a notebook to my tasks · take a note |
| Work in any program | type hello · scroll down · new tab · go back · refresh the page · save the file · switch to Chrome · maximise the window · move the window to the left · print this page · open a private window |
| WhatsApp | open WhatsApp, then: go to Shiva Kumar · send message hello how are you · yes. Or at once: send a message to Mahesh saying I am late |
| Inside what is open | in a folder: open the physics notes · in Settings: search Bluetooth · on Flipkart: search shoes · on a page: click on Python tutorial |
| Videos | pause the video · skip 30 seconds · go back 10 seconds · next video · skip the ad · play at 1.5 speed · full screen |
| Tabs and windows | open YouTube, Flipkart and GitHub · open 3 new tabs · go to the YouTube tab · open a new window · minimise Chrome · restore Chrome |
| Doubts | I have a doubt, what is recursion · ask Google who invented Python · ask ChatGPT to explain pointers |
| Screenshots | take a screenshot · take a screenshot and save it in the projects folder as unit one |
| Files | move the notes to documents · copy the essay to desktop · rename this file to marks · save this file in college as unit one · undo |
| Delete | delete the notes file · delete all screenshots from downloads · yes · restore it |
| Reminders | schedule a meeting at 5 pm · notify me at 6 pm to submit the assignment · remind me every day at 7 am to exercise |
| Any website | open the first result · read the results · what can I click here · click Sign in · type Python in the search box · find recursion on this page · go to tab 2 |
| Gmail | check my mail · open the first mail · read this page · find mails from GitHub · reply to this mail saying thank you · send the mail · yes |
| GitHub | open my repositories · open my voice assistant repository · show my pull requests · create a new repository called notes |
| LinkedIn | analyse my LinkedIn profile · find AI engineers at Google on LinkedIn · write a connection note · show machine learning jobs on LinkedIn |
| Shopping | search Amazon for headphones · open the second one · what is the price of this · add it to my cart · yes · open my cart |
| Coding websites | read the problem · explain this problem · give me a hint · another hint · check my code · next problem |
| Files by topic | search the folder of my passport details · put all files related to deepfake in one folder |
| Email and languages | write an email about leave · translate good morning to Telugu |
| News and the day | brief me · what is the news · news about cricket · how is my laptop |
| Laptop | battery · take a screenshot · open the latest download · show desktop · lock the computer · shut down the computer |
| Programs | write a Python program to add two numbers · create a web page for my college · change the code to multiply · run the program |
| Every day | write a leave letter to the principal · book a train ticket · turn on Bluetooth · quiz me · tell me a story · speak slowly |
| Questions | who is A P J Abdul Kalam · weather in Guntur · time in London · how many days until Republic Day |

The window in front decides what a name means. With WhatsApp open, "open Shiva Kumar" is a person, also when it was heard as "Sivakumar". With a folder open it is a file. After you minimise or close that window, the next one counts. When several names fit, it asks which one. A WhatsApp message is written in the chat first, and it is only sent after your yes. The names and messages are not saved, and they are not given to Gemini.

Gmail, GitHub, LinkedIn and the shops open in your own browser, where you are signed in already. The assistant never asks for their passwords and does not type passwords, codes or card numbers. An email is sent only after your yes, and mail is read on this laptop and not given to Gemini. A product goes in the cart only after it said the name and price and you said yes. **It never orders and never pays.** On LinkedIn it opens people and prepares a note, and you press Connect yourself, because LinkedIn can block accounts that connect automatically. "Analyse my LinkedIn profile" sends the words of your own profile page to Gemini when you connected it.

Reminders are also given to Windows, so the notification comes on time when the assistant is closed or switched off.

Two commands can be joined: "open downloads and then play Despacito". Press **Ctrl+Alt+V** in any program to start or pause listening. Without a folder name, "arrange my files" arranges the folder that is open in File Explorer, or Downloads.

## Pages

- **Talk**: the voice circle and the conversation
- **Movies**: films on the computer, where to watch others, and ideas
- **Folders**: look through folders and arrange them, with a plan first and an undo
- **Maths**: sums, equations, calculus, statistics, matrices, interest, units and graphs
- **Code**: write HTML, CSS, JavaScript and Node.js, run it and see mistakes by line
- **Planner**: tasks, reminders and notes
- **Settings**: names, voice, language, bar, colours and the Gemini key

## Better answers with Gemini (optional)

Commands, maths and basic coding answers need no key. With a free key from [Google AI Studio](https://aistudio.google.com/apikey), pasted in **Settings**, the assistant can answer most questions, understand Telugu and Hindi commands, and explain your code. When one Gemini model is busy it tries another.

## Safety and privacy

- A WhatsApp message is sent only after your yes. Emails are only written for you, and you press Send yourself.
- Before it presses a button such as Pay, Delete, Post or Order, it asks.
- Arranging, running a program, shutting down and closing all websites ask for a yes first.
- Deleting asks for a yes and puts files in the Recycle Bin, where "restore it" gets them back. The main folders of Windows are never deleted. Nothing is overwritten, and moving, renaming and arranging can be undone.
- On coding websites it is a tutor: it reads, explains, gives hints and finds mistakes. It does not write or hand in the answers.
- The assistant only controls the computer it runs on. Somebody who downloads this code controls their own computer, never yours. Nothing on your computer is reachable from outside.
- The server only answers this computer, and only its own page. Other websites and other computers are refused.
- Tasks, notes, settings and the conversation stay on this computer, in `%LOCALAPPDATA%\NovaAssistant`. The Gemini key is locked with your Windows account.
- While the circle is on, what the microphone hears is sent to Google's speech service to become text. The sound is not saved. Questions go to Wikipedia, DuckDuckGo or Gemini, weather requests to Open-Meteo, and news requests to Google News.
- The microphone is off until you click the circle, unless you choose **Listen from the start** in Settings.
- What you dictate is only typed into the window you started in. When another window is in front, nothing is typed.

## How it works

```
voice_assistant.py     starts the server and the bar
text_mode_test.py      try commands by typing
nova/
  brain.py             turns a sentence into an action
  maths.py             mathematics with SymPy
  web.py               websites, YouTube, Wikipedia, weather
  windows.py           apps, windows, tabs, sound, power
  files.py             folders, search, arranging, undo
  programs.py          writes programs with Gemini, saves and runs them
  daily.py             letters, bookings, settings, stories and a quiz
  knowledge.py         answers that work offline
  coding.py            runs Node.js without access to files
  clock.py             times and dates in plain English
  ai.py                Gemini
  voice.py  bar.py     microphone, speech and the bar
  store.py             SQLite database
  server.py            FastAPI server
  static/              the pages: HTML, CSS and JavaScript
tests/                 automatic tests
```

Built with Python, FastAPI, SQLite, SymPy, Tkinter, HTML, CSS and JavaScript.

## Test

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

## Limits

- Opening and closing things works on Windows only.
- A tab is found by its title, so the assistant may switch through your tabs for a moment before it closes one.
- For a film that is not on your computer it opens the services that have it. You need your own account there.
- Many screens and laptops, but not all, let a program change their brightness.

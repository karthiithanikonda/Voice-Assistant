"""Try the assistant's commands by typing, without a microphone or a browser page.

    python text_mode_test.py                        type commands one by one
    python text_mode_test.py "what is 25 times 4"   run one command
"""

import sys

from nova.brain import Brain
from nova.store import Store, data_dir


def main() -> None:
    brain = Brain(Store(data_dir() / "nova.db"))
    if len(sys.argv) > 1:
        reply = brain.handle(" ".join(sys.argv[1:]))
        print(reply.show or reply.say)
        return
    print(f"{brain.name} is ready. Type a command, or bye to stop.")
    while True:
        try:
            reply = brain.handle(input("\nYou: "))
        except (EOFError, KeyboardInterrupt):
            return
        print(f"{brain.name}: {reply.show or reply.say}")
        if reply.kind == "exit":
            return


if __name__ == "__main__":
    main()

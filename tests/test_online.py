from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from nova import screen, windows


class Thing(SimpleNamespace):
    """A link, button or row on a pretended page."""

    def __init__(self, name, kind=screen.LINK, text=""):
        super().__init__(name=name, kind=kind, text=text, shown=True, id="", box=(0, 0, 9, 9), pressed=0)

    def press(self):
        self.pressed += 1
        return True

    click = press


@pytest.fixture
def page(brain, monkeypatch):
    """Shows a pretended page in the browser."""

    def show(title, address, *things, text=""):
        window = {"handle": 1, "title": f"{title} - Google Chrome", "class": "Chrome_WidgetWin_1", "program": "chrome.exe"}
        monkeypatch.setattr(windows, "front_window", lambda: window)
        monkeypatch.setattr(windows, "front_page", lambda: window["title"])
        monkeypatch.setattr(windows, "browser_windows", lambda: [window])
        monkeypatch.setattr(windows, "windows", lambda: [window])
        monkeypatch.setattr(windows, "find_tab", lambda name: True)
        monkeypatch.setattr(screen, "page_address", lambda handle: address)
        monkeypatch.setattr(screen, "page_text", lambda handle: text)
        monkeypatch.setattr(screen, "controls", lambda handle, *kinds, **more: [one for one in things if one.kind in kinds])

    return show


def test_results_are_counted_without_menus(brain, page):
    menu, first, picture, second = Thing("Today's deals and offers for you", text="https://www.amazon.in/deals"), Thing("Boat Rockerz 450", text="https://www.amazon.in/boat/dp/B07PR1CL3S/ref=x"), Thing("", text="https://www.amazon.in/sony/dp/B0863TXGM3"), Thing("Sony WH-1000XM4", text="https://www.amazon.in/sony/dp/B0863TXGM3?th=1")
    page("Amazon.in : headphones", "https://www.amazon.in/s?k=headphones", menu, first, picture, second)
    assert "Boat Rockerz 450" in brain.handle("read the results").say
    assert brain.handle("open the first one").say == "Opening Boat Rockerz 450."
    assert first.pressed == 1 and not menu.pressed
    assert "Sony" in brain.handle("open the last product").say
    assert not brain.handle("open the ninth result").ok


def test_the_cart_waits_for_yes_and_says_the_price(brain, page):
    cart, buy = Thing("Add to Cart", screen.BUTTON), Thing("Buy Now", screen.BUTTON)
    page("Buy boAt Rockerz 450 Headphones Online at Low Prices in India | Amazon.in", "https://www.amazon.in/dp/B07PR1CL3S", cart, buy, text="Offers under \u20b999\nboAt Rockerz 450 Headphones\n\u20b91,499\nAdd to Cart")
    asked = brain.handle("add it to my cart")
    assert asked.kind == "confirm" and "boAt Rockerz 450" in asked.say and "1,499 rupees" in asked.say and not cart.pressed
    brain.handle("no")
    assert not cart.pressed
    brain.handle("add this to cart")
    brain.handle("yes")
    assert cart.pressed == 1 and not buy.pressed


@pytest.mark.parametrize("said", ["click buy now", "click place order", "click proceed to pay", "click on pay", "place the order", "pay now", "check out", "buy it"])
def test_it_never_pays(brain, did, page, said):
    things = [Thing(name, screen.BUTTON) for name in ("Buy Now", "Place Order", "Proceed to Pay", "Pay", "Checkout")]
    page("Shopping Cart", "https://www.amazon.in/gp/cart", *things)
    brain.handle(said)
    brain.handle("yes")
    assert not any(one.pressed for one in things)


def test_mail_is_read_but_not_kept(brain, did, page):
    rows = [Thing("unread, Asha Rao, Project files, 9:12 AM, Please find", screen.DATA_ITEM), Thing("GitHub, New sign in, 26 Dec, Hello", screen.DATA_ITEM)]
    send = Thing("Send \u202a(Ctrl-Enter)\u202c", screen.BUTTON)
    page("Inbox (1) - me@example.com - Gmail", "https://mail.google.com/mail/u/0/#inbox", *rows, send)
    reply = brain.handle("check my mail")
    assert "1 unread" in reply.say and "Asha Rao: Project files" in reply.say
    assert not any("Asha" in str(row) for row in brain.store.recent(9))
    brain.handle("open the second mail")
    assert rows[1].pressed == 1
    assert brain.handle("send the mail").kind == "confirm" and not send.pressed
    brain.handle("yes")
    assert send.pressed == 1


@pytest.mark.parametrize(
    ("said", "part"),
    [
        ("open my repositories", "https://github.com/repos"), ("show my pull requests", "https://github.com/pulls"), ("create a new repository called student helper", "new?name=student-helper"),
        ("open my voice assistant repository", "%40me+voice+assistant"), ("find python jobs on linkedin", "jobs/search/?keywords=python"), ("open flipkart cart", "flipkart.com/viewcart"),
        ("make connections with the best profiles in ai ml in mnc companies", "people/?keywords=%22machine+learning%22+%28Google"), ("find ai engineers at google", "engineer+Google"),
        ("add wireless mouse to my flipkart cart", "flipkart.com/search?q=wireless+mouse"), ("find mails from github", "from%3A%28github%29"),
    ],
)  # fmt: skip
def test_pages_of_the_accounts(brain, did, said, part):
    assert brain.handle(brain.choose([said])).ok
    assert part in did[-1][1]


def test_secrets_are_never_typed(brain, did, page):
    box = Thing("Password", screen.EDIT)
    page("Sign in", "https://example.com", box)
    assert not brain.handle("type hello123 in the password box").ok
    assert not did


def test_the_note_is_short_and_has_the_name(brain, monkeypatch):
    monkeypatch.setattr(windows, "front_page", lambda: "(3) Asha Rao | LinkedIn - Google Chrome")
    note = brain.handle("write a connection note").show
    assert note.startswith("Hi Asha,") and len(note) <= 200


@pytest.mark.parametrize(
    ("said", "text", "kind"),
    [
        ("schedule a meeting with Ravi at 5 pm and give me the notification", "Meeting with Ravi", "reminder"), ("notify me at 5 pm to call mom", "Call mom", "reminder"),
        ("remind me every day at 7 am to exercise", "Exercise", "daily"), ("set an alarm every day at 6 am", "Time to wake up!", "daily alarm"),
    ],
)  # fmt: skip
def test_schedules(brain, said, text, kind):
    assert brain.handle(said).ok
    row = brain.store.rows("SELECT * FROM reminders")[-1]
    assert (row["text"], row["kind"]) == (text, kind)
    assert datetime.now() < datetime.fromisoformat(row["due"]) <= datetime.now() + timedelta(days=1)




def test_a_product_leaves_the_cart_after_yes(brain, page):
    mouse, book = Thing("Delete Logitech M185 Wireless Mouse", screen.BUTTON), Thing("Delete Data Structures in C, Paperback", screen.BUTTON)
    page("Amazon.in Shopping Cart", "https://www.amazon.in/gp/cart/view.html", mouse, book)
    asked = brain.handle("remove the wireless mouse from my cart")
    assert asked.kind == "confirm" and "Logitech M185 Wireless Mouse" in asked.say and not mouse.pressed
    brain.handle("no")
    assert not mouse.pressed
    brain.handle("delete the second one from the cart")
    brain.handle("yes")
    assert (mouse.pressed, book.pressed) == (0, 1)
    assert not brain.handle("remove the laptop from my cart").ok
    brain.handle("remove everything from my cart")
    brain.handle("yes")
    assert (mouse.pressed, book.pressed) == (0, 1)


def test_flipkart_buttons_belong_to_the_product_above(brain, page):
    shoes, watch = Thing("Bruton Running Shoes For Men", text="https://www.flipkart.com/bruton/p/itm1"), Thing("Titan Analog Watch For Women", text="https://www.flipkart.com/titan/p/itm2")
    first, second = Thing("REMOVE", screen.TEXT), Thing("REMOVE", screen.TEXT)
    for at, one in enumerate((shoes, first, watch, second)):
        one.box = (0, at * 50, 9, at * 50 + 20)
    page("Shopping Cart | Flipkart.com", "https://www.flipkart.com/viewcart", shoes, first, watch, second)
    assert "Titan" in brain.handle("remove the watch from my flipkart cart").say
    brain.handle("yes")
    assert (first.pressed, second.pressed) == (0, 1)

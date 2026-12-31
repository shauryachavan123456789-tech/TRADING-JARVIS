"""Jarvis's small talk: greetings, jokes, thanks and teasing get a quick, characterful answer at once.

Waiting fifteen seconds for a model to say "good morning" kills the feel of a real assistant,
so short social messages are answered here, with live touches (time, gold, the bot) where they fit."""
import datetime as dt
import random
import re

import bot
import market

JOKES = (
    "I asked the market for a sign. It printed a doji.",
    "Gold has two moods: boring, and stopping you out. Usually in that order.",
    "My trading strategy is simple. Buy high, sell low, write a long post about manipulation.",
    "A candle walks into a bar. The bartender says, why the long wick? It says, I got rejected at resistance.",
    "Why did the trader bring a ladder? He heard the market was going to new highs. It went to new lows. He's still up there.",
    "I'd tell you a joke about the Fed, but they'd only change it in six weeks.",
    "The four most expensive words in trading: this time is different.",
    "My moving average and I have a lot in common. We both lag, and we both get blamed.",
    "I tried day trading once. Now I'm a night trader. I can't sleep.",
    "Support and resistance are like New Year's resolutions. Firm, until they're tested.",
    "What's the difference between a pigeon and a scalper? The pigeon can still make a deposit.",
    "Your stop loss isn't being hunted. It's being collected. There's a difference. Slightly.",
    "I ran a backtest on my jokes. Forty percent win rate, but the winners are three to one.",
    "Bitcoin and my patience have one thing in common: both are highly volatile.",
    "Technically I can't laugh, but I can mark the joke on the chart as a fair value gap.",
)
GREET = {
    "morning": ("Morning. The coffee's on you, the market's on me.", "Good morning. Systems up, gold awake, sarcasm at full charge.", "Morning. I've been watching the charts all night so you didn't have to."),
    "afternoon": ("Afternoon. Ready when you are.", "Good afternoon. New York is warming up, and so am I.", "Afternoon. Quiet so far, which in gold usually means it's plotting something."),
    "evening": ("Evening. The interesting hours.", "Good evening. This is when gold earns its reputation.", "Evening. I've kept your seat warm."),
    "night": ("Burning the midnight oil, are we?", "Late one. I'll keep you company.", "Still up? The market sleeps more than you do."),
}
RULES = (
    ("greet", r"^(hi|hello|hey|hiya|yo|sup|wassup|what'?s up|good (morning|afternoon|evening)|morning|evening|namaste|wake up|you there|are you there)( jarvis| bro| buddy| mate| man)?[!. ]*$"),
    ("how", r"^(how are you|how'?re you|how are you doing|how'?s it going|how do you feel|you good|you ok(ay)?)( jarvis| today| bro)?\??$"),
    ("thanks", r"^(thanks|thank you|thx|ty|cheers|nice one|appreciate it)( jarvis| bro| mate| so much)?[!. ]*$"),
    ("joke", r"\b(tell me a joke|a joke|joke|make me laugh|say something funny|be funny|cheer me up)\b"),
    ("praise", r"^(good job|well done|nice|great|awesome|you'?re (great|awesome|the best|amazing|smart)|love you|i love you|good boy|legend|goat(ed)?)( jarvis| bro)?[!. ]*$"),
    ("insult", r"\b(you'?re|you are|ur) (dumb|stupid|useless|trash|shit|bad|boring|slow|an idiot)\b|\b(dumb|stupid|useless) (bot|ai|jarvis)\b"),
    ("who", r"^(who are you|what are you|what can you do|what do you do|help|introduce yourself)\??$"),
    ("bored", r"^(i'?m bored|bored|entertain me|talk to me)[!. ]*$"),
    ("bye", r"^(bye|goodbye|good night|goodnight|gn|see you|see ya|later|cya)( jarvis| bro)?[!. ]*$"),
    ("ironman", r"\b(iron ?man|tony stark|stark)\b"),
    ("lost", r"\b(i lost|lost money|got stopped|stopped out|blew (my|the) account|hit my stop)\b"),
    ("won", r"\b(i won|hit (my )?target|took profit|in profit|made money|green day)\b"),
)


def kind(text):
    t = " ".join(str(text or "").lower().replace("’", "'").split())
    if not t or len(t.split()) > 10:
        return None
    k = next((k for k, p in RULES if re.search(p, t)), None)
    if k in ("lost", "won", "joke", "ironman") and re.search(r"\b(why|how|what|when|where|should|analy\w*|explain|plan|trade)\b|\?", t) and "joke" not in t:
        return None                          # a real question about it goes to the brain
    return k


def _part():
    h = dt.datetime.now().hour
    return "morning" if 5 <= h < 12 else "afternoon" if h < 17 else "evening" if h < 22 else "night"


def _gold():
    p = market.price() or {}
    if not p.get("bid"):
        return ""
    ch = p.get("change") or 0
    mood = "flat as a pancake" if abs(ch) < 5 else ("having a good day" if ch > 0 else "having a rough day")
    return f" Gold's at {p['bid']:.1f}, {mood}, {'up' if ch >= 0 else 'down'} {abs(ch):.1f}."


def answer(text):
    k = kind(text)
    if not k:
        return None
    pick = random.choice
    if k == "greet":
        return pick(GREET[_part()]) + _gold()
    if k == "how":
        s = bot.status()
        botline = " The bot is running and behaving itself." if s.get("attached") and not s.get("halted") else " The bot isn't reporting, which I'm choosing not to take personally." if not s.get("attached") else " The bot's halted, though. We should talk about that."
        return pick(("Running at a hundred percent, which is more than I can say for most traders.", "All systems nominal. Slightly bored, if I'm honest.", "Excellent, thanks. I don't sleep, so I'm never grumpy.")) + botline
    if k == "thanks":
        return pick(("Any time.", "Happy to help. It's what I do.", "My pleasure. Put it on my tab.", "Of course. I'll be here, as always."))
    if k == "joke":
        return pick(JOKES)
    if k == "praise":
        return pick(("I know. But it's nice to hear.", "Thank you. I'll add it to my performance review.", "Careful, I'll start asking for a raise.", "Stop it. Actually, carry on."))
    if k == "insult":
        return pick(("Noted. I'll file that next to the market's opinion of your last stop loss.", "Harsh. Accurate feedback helps, though: tell me what I got wrong and I'll fix it.",
                     "I've been called worse. Mostly by gold at 13:30 on a CPI day. What did I miss?"))
    if k == "who":
        return ("I'm Jarvis. I watch gold and your bot, read the charts, give you trade plans, and run the PC: apps, windows, typing, clicking, email and reminders. "
                "Claude handles the heavy jobs when I hand them over. Try: give me a trade plan, open YouTube, or tell me a joke.")
    if k == "bored":
        return pick(("I could give you a trade plan, tell you a joke, or open something to watch. Your call.", "Boredom is the trader's best friend. It's the exciting trades that cost money. Still, want a joke?",
                     "Let's fix that. Ask me for a full analysis, or say tell me a joke and lower your expectations."))
    if k == "bye":
        return pick(("Goodnight. I'll keep an eye on things.", "See you later. I'll call if anything triggers.", "Off you go. I've got the desk."))
    if k == "ironman":
        return pick(("I'm flattered by the comparison. Fewer suits, more stop losses.", "Sadly, no flying armour in the budget. But I can read a chart faster than any billionaire."))
    if k == "lost":
        return pick(("That stings. One loss is a cost of doing business, not a verdict. Stick to the size, and let's not chase it.",
                     "Part of the game. The best systems lose about half the time. Take a breath, and no revenge trades."))
    if k == "won":
        return pick(("Lovely. Bank it, and don't let it go to your head.", "Nicely done. Now the hard part: doing nothing different next time."))
    return None

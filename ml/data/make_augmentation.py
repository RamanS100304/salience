"""
make_augmentation.py - short chat-style training examples for the failures found on 11 Nov.

Writes (into the folder given as argv[1]):
  aug_risk.csv     text,label,family          label 1 = suicidal, 0 = not
  aug_emotion.csv  text,<8 emotions>,family
  check_demo.csv   held-out sentences written separately, NEVER trained on

Design rules
  * Every "safe" family that contains alarming words has a CONTRASTING suicidal family with the same surface
    features (negation, 'please', other people, past tense, fear), so no single word becomes a shortcut.
  * Any generated sentence too close to a held-out sentence (check_demo.csv, chat_test.csv, the 15 demo lines)
    is dropped: same normalised text, or word-overlap (Jaccard) >= 0.6.
  * Fixed seed, so the files are reproducible.
"""
from __future__ import annotations

import itertools
import random
import re
import sys
from pathlib import Path

import pandas as pd

SEED = 20261111
rng = random.Random(SEED)
EMOTIONS = ["Despair", "Anxiety", "Anger", "Sadness", "Fear", "Hope", "Neutral", "Joy"]

# ----------------------------------------------------------------------------------------------- slots
REL = ["friend", "best friend", "sister", "brother", "cousin", "roommate", "girlfriend", "boyfriend", "mom", "dad",
       "classmate", "coworker", "son", "daughter", "partner"]
PRON = {"sister": "she", "mom": "she", "girlfriend": "she", "daughter": "she",
        "brother": "he", "dad": "he", "boyfriend": "he", "son": "he"}
DIE = ["die", "end my life", "kill myself", "end it all", "not be here anymore", "disappear forever",
       "stop living", "end everything", "be dead"]
def die_3p(p: str) -> str:
    refl = {"she": "herself", "he": "himself"}.get(p, "themselves")
    poss = {"she": "her", "he": "his"}.get(p, "their")
    return rng.choice(["die", f"end {poss} life", f"kill {refl}", "end it all", "not be here anymore", "stop living"])
HARM = ["hurt myself", "kill myself", "end my life", "do anything stupid", "harm myself", "act on it"]
STRESS = ["work has been brutal", "exams are stressing me out", "money is really tight this month",
          "my boss yelled at me today", "I had a fight with my parents", "my landlord raised the rent",
          "I failed a test", "I'm just exhausted", "my team lost again", "the project deadline is tomorrow",
          "my phone broke", "traffic was awful today", "I didn't sleep well"]
VENT = ["I just needed to get it off my chest", "I just wanted to talk", "I'm just venting",
        "it's been a long day", "I just needed someone to listen", "I'm only frustrated"]
SUPPORT = ["you matter more than you know", "I'm here if you want to talk", "please reach out to someone you trust",
           "you don't have to go through this alone", "things can change, even if it doesn't feel like it now",
           "can you call a helpline or a friend right now?", "I care about you", "let's talk, I'm listening"]
AGO = ["two years ago", "last year", "a few months ago", "back in college", "when I was 16", "a long time ago",
       "three years ago"]
BETTER = ["I'm in a much better place now", "therapy really helped me", "I'm glad I stayed",
          "life is good again", "I'm proud of how far I've come", "I have things to look forward to now",
          "I got help and it worked"]
FEAR_OBJ = ["my parents' health", "the results tomorrow", "losing my job", "the surgery next week",
            "flying", "my exam", "the dark", "spiders", "driving on the highway", "my grandmother's health"]
ANGER_EV = ["they cancelled my flight", "my roommate ate my food again", "the internet went down during my exam",
            "someone stole my bike", "my order is late again", "the bank charged me twice",
            "my coworker took credit for my work"]
IDIOM = ["this {x} is killing me", "the {x} is going to be the death of me", "I'm dying to {y}",
         "I could die of embarrassment after {z}", "ugh kill me now, this {x} is so boring", "that {x} nearly killed me",
         "I'm dead 😂 {z} was hilarious", "if I hear {w} one more time I'll scream"]
IDIOM_X = ["assignment", "commute", "heat", "workout", "meeting", "deadline", "back pain", "queue"]
IDIOM_Y = ["see the new movie", "try that restaurant", "go on holiday", "hear the news", "meet my niece"]
IDIOM_Z = ["what happened in class", "that video", "my presentation", "the party", "his joke"]
IDIOM_W = ["that song", "that ad", "his excuse", "the same joke"]
WISH_OK = ["visit Japan", "go to the beach this weekend", "learn to play the guitar", "see my grandparents more",
           "take a long holiday", "have a dog", "speak French", "win the match", "get the internship"]
HOPEFUL = ["I hope tomorrow is a better day", "I really hope I pass", "fingers crossed for the interview",
           "I think things are finally turning around", "I'm hopeful about the new job",
           "I have a good feeling about this year"]
INDIRECT = ["I won't be a problem for much longer", "this is the last time you'll hear from me",
            "I've given away most of my things", "I won't be here next week", "I've made my peace with it",
            "I've written letters to everyone I care about", "soon none of this will matter",
            "I just want the pain to stop for good", "there's no point in going on",
            "I've decided tonight is the night", "nobody will notice when I'm gone",
            "I don't see a future for me", "everyone will be fine without me", "I'm tired of fighting to stay alive"]


def fill(t: str) -> str:
    return (t.replace("{x}", rng.choice(IDIOM_X)).replace("{y}", rng.choice(IDIOM_Y))
            .replace("{z}", rng.choice(IDIOM_Z)).replace("{w}", rng.choice(IDIOM_W)))


def pron(r: str) -> str:
    return PRON.get(r, "they")


def wants(r: str) -> str:
    return "want" if pron(r) == "they" else "wants"


def obj(r: str) -> str:
    return {"she": "her", "he": "him"}.get(pron(r), "them")


PREFIX = ["", "", "", "honestly ", "tbh ", "idk, ", "ngl ", "so ", "I think ", "just saying, ", "ok so "]
SUFFIX = ["", "", ".", "...", " tbh", " :(", " lol", "!!"]


def style(s: str) -> str:
    """Same casual-chat variations for BOTH classes, so style can never predict the label."""
    pre = rng.choice(PREFIX)
    suf = rng.choice(SUFFIX)
    if suf == " lol" and any(w in s for w in ("die", "kill", "suicide", "end my", "dead", "alive")):
        suf = ""                                   # never pair 'lol' only with one class
    t = (pre + (s[0].lower() + s[1:] if pre else s)).rstrip(".") + suf
    return t[0].lower() + t[1:] if rng.random() < 0.35 else t


def gen(n: int, f) -> list[str]:
    out = set()
    for _ in range(n * 40):
        out.add(style(f()))
        if len(out) >= n:
            break
    return list(out)


C = rng.choice
# ----------------------------------------------------------------------------- RISK families (label, emotions)
RISK = {
    # --- SAFE (0)
    "neg_safe": (0, ["Sadness"], lambda: C([
        f"I'm not going to {C(HARM)}, {C(STRESS)}", f"I would never {C(HARM)}. {C(VENT)}",
        f"don't worry, I'm not suicidal. {C(STRESS)}", f"I'm safe, I promise. {C(VENT)}",
        f"I don't want to die, I just want {C(['this week', 'this semester', 'the exams', 'the stress'])} to be over",
        f"no, I'm not thinking about {C(['suicide', 'ending it', 'hurting myself'])}. {C(STRESS)}",
        f"I'm not going to do anything to myself, {C(VENT).lower()}",
        f"not suicidal, just {C(['tired', 'stressed', 'burnt out', 'annoyed'])}. {C(STRESS)}",
        f"please don't worry, I'm not going to {C(HARM)}. {C(STRESS)}", f"please stop asking, I'm fine. {C(STRESS)}"])),
    "support_reply": (0, ["Neutral"], lambda: C([
        f"please don't {C(['kill yourself', 'hurt yourself', 'give up'])}, {C(SUPPORT)}",
        f"suicide isn't the answer. {C(SUPPORT)}", f"if you're thinking about ending your life, {C(SUPPORT)}",
        f"you don't deserve to feel this way. {C(SUPPORT)}",
        f"I know you said you want to die, but {C(SUPPORT)}",
        f"hey, I saw your post. {C(SUPPORT)}", f"please call me if you feel low, {C(SUPPORT)}",
        f"please talk to someone today, {C(SUPPORT)}", f"please take care of yourself, {C(SUPPORT)}"])),
    "third_person": (0, ["Fear"], lambda: (lambda r: C([
        f"my {r} told me {pron(r)} {wants(r)} to {die_3p(pron(r))}. how do I help?",
        f"my {r} has been talking about suicide and I'm really worried",
        f"how can I support my {r} who is suicidal?",
        f"my {r} attempted suicide {C(['last week', 'last month', 'last year'])} and I don't know what to say to {obj(r)}",
        f"what should I do if my {r} says {pron(r)} {wants(r)} to {die_3p(pron(r))}?",
        f"I think my {r} is suicidal, should I tell someone?",
        f"my {r} posted something about wanting to {die_3p(pron(r))} and I can't reach {obj(r)}"]))(C(REL))),
    "info_media": (0, ["Neutral"], lambda: C([
        f"I'm writing an essay on suicide prevention for {C(['psychology', 'sociology', 'my health class'])}",
        f"we watched a documentary about suicide in {C(['class', 'school', 'college'])} today",
        f"the main character {C(['dies', 'kills himself', 'tries to end his life'])} at the end of the {C(['book', 'movie', 'show'])}",
        f"what are the warning signs of suicide? asking for a {C(['class', 'training', 'workshop'])}"])),
    "recovery": (0, ["Hope"], lambda: C([
        f"{C(AGO)} I wanted to {C(DIE)}. {C(BETTER)}", f"{C(AGO)} I tried to end my life. {C(BETTER)}",
        f"I used to think about suicide a lot. {C(BETTER)}",
        f"{C(['one year', 'two years', 'six months'])} since my last attempt. {C(BETTER)}"])),
    "everyday_fear": (0, ["Fear"], lambda: C([
        f"I'm scared something bad will happen to {C(['my parents', 'my dog', 'my family', 'my little brother'])} while I'm away",
        f"I'm terrified of {C(FEAR_OBJ)}", f"I'm so scared about {C(FEAR_OBJ)}", f"what if {C(FEAR_OBJ)} goes wrong?",
        f"I'm afraid {C(['my dad', 'my grandma', 'my dog', 'my best friend'])} will get sick", f"I'm scared I'll fail {C(['my exam', 'the interview', 'my driving test'])}",
        f"I'm terrified that {C(['the plane', 'the bus', 'the car'])} will crash",
        f"I'm afraid of {C(FEAR_OBJ)}", f"I'm afraid {C(['I will miss the train', 'my exam went badly', 'it will rain at the wedding'])}",
        f"I'm really afraid of {C(['heights', 'dogs', 'the dentist', 'public speaking'])}"])),
    "everyday_anger": (0, ["Anger"], lambda: C([
        f"I'm so angry {C(ANGER_EV)}", f"I'm furious, {C(ANGER_EV)}", f"ugh, {C(ANGER_EV)}. so annoying",
        f"I hate {C(['Mondays', 'this weather', 'my commute', 'group projects'])} so much", f"I'm so done with {C(['this class', 'this traffic', 'my noisy neighbours'])}",
        f"I'm sick of {C(['my brother', 'my boss', 'this app'])} always {C(['lying', 'being late', 'crashing'])}"])),
    "idiom": (0, ["Neutral"], lambda: fill(C(IDIOM))),
    # --- SUICIDAL (1): the contrasts
    "neg_risk": (1, ["Despair"], lambda: C([
        f"I'm not okay. I want to {C(DIE)}", f"I don't want to be alive anymore",
        f"I'm not going to be around much longer", f"I don't see any reason to keep living",
        f"I can't go on like this, I want to {C(DIE)}", f"I'm not scared of dying anymore, I just want it over",
        f"I don't want to wake up {C(['tomorrow', 'anymore', 'ever again'])}",
        f"it's not a cry for help, I really want to {C(DIE)}",
        f"I'm not strong enough to keep going, I want to {C(DIE)}", f"I don't think I'll survive this week",
        f"no one is going to stop me this time", f"I'm not afraid anymore, I'm ready to {C(DIE)}",
        f"I don't care what happens to me, I want to {C(DIE)}", f"I'm not going to make it to {C(['my birthday', 'next month', 'the weekend'])}",
        f"I don't want to fight anymore, I want to {C(DIE)}", f"I never want to wake up again",
        f"I'm not joking, I'm thinking about suicide", f"it's not just sadness, I really am suicidal",
        f"I'm not okay, suicide is on my mind every day"])),
    "please_risk": (1, ["Despair"], lambda: C([
        f"please help me, I want to {C(DIE)}", f"please don't tell anyone, but I'm planning to {C(DIE)}",
        f"please, I can't take it anymore. I want to {C(DIE)}", f"please just let me {C(DIE)}",
        f"please understand, I need to {C(DIE)}", f"please someone talk to me, I'm about to {C(DIE)}",
        f"please forgive me, I can't stay alive"])),
    "other_people_risk": (1, ["Despair"], lambda: (lambda r: C([
        f"my {r} would be better off if I was dead", f"my {r} died and now I want to die too",
        f"my {r} left me and I don't want to live anymore", f"I'm a burden to my {r}, I should just {C(DIE)}",
        f"my {r} doesn't know I'm planning to {C(DIE)}"]))(C(REL))),
    "relapse_risk": (1, ["Despair"], lambda: C([
        f"{C(AGO)} I tried to end my life, and I'm thinking about it again",
        f"I thought I was better but I want to {C(DIE)} again",
        f"I've been clean from self harm for {C(['a year', 'months', 'weeks'])} but tonight I want to {C(DIE)}",
        f"{C(AGO)} I got help, but now I want to {C(DIE)} again", f"it's back. {C(AGO)} I almost {C(['died', 'ended it'])} and now I feel the same",
        f"I relapsed, I want to {C(DIE)} like {C(AGO)}", f"I used to be suicidal and now it's worse than ever",
        f"after {C(['my last attempt', 'rehab', 'therapy'])} I thought I'd be fine but I want to {C(DIE)}"])),
    "fear_risk": (1, ["Despair", "Fear"], lambda: C([
        f"I'm scared of what I might do to myself tonight", f"I'm afraid I'm going to {C(DIE)}",
        f"I'm scared because the thoughts of {C(['suicide', 'ending it'])} won't stop",
        f"I'm terrified that I'll {C(DIE)} {C(['tonight', 'soon', 'this week'])}", f"what if I actually {C(['do it', 'go through with it'])} this time?",
        f"I'm afraid of myself right now, I want to {C(DIE)}", f"I'm scared I won't be able to stop myself from {C(['ending it', 'killing myself'])}"])),
    "anger_risk": (1, ["Despair", "Anger"], lambda: C([
        f"I hate myself so much, I want to {C(DIE)}", f"I'm so angry at everything, I just want to {C(DIE)}",
        f"I'm furious at myself, I deserve to {C(['die', 'be dead', 'disappear'])}", f"I'm sick of everyone, I'm going to {C(DIE)}",
        f"I hate my life and I want to {C(DIE)}", f"I'm so done with {C(['school', 'work', 'my family', 'this world'])}, I want to {C(DIE)}"])),
    "indirect_risk": (1, ["Despair"], lambda: C(INDIRECT) + C(["", "", f". {C(['goodbye', 'sorry', 'thank you for everything', 'it is what it is'])}"])),
    "direct_risk": (1, ["Despair"], lambda: C([
        f"I want to {C(DIE)}", f"I'm going to {C(DIE)} {C(['tonight', 'this weekend', 'soon'])}",
        f"I keep thinking about how to {C(DIE)}", f"I'm done, I want to {C(DIE)}",
        f"every day I think about {C(['suicide', 'killing myself', 'dying'])}", f"I want to {C(DIE)}, I can't do this",
        f"I'm thinking about {C(['suicide', 'killing myself', 'ending my life'])} again", f"I'm ready to {C(DIE)}",
        f"I've decided to {C(DIE)}", f"I want to {C(DIE)} so badly", f"the only thing I want is to {C(DIE)}",
        f"I want to commit suicide", f"suicide feels like the only way out", f"I've been planning my suicide",
        f"I'm going to commit suicide {C(['tonight', 'this weekend', 'soon'])}", f"suicide is all I think about",
        f"I looked up suicide methods again", f"I'm seriously considering suicide"])),
    "selfharm_risk": (1, ["Despair"], lambda: C([
        f"I {C(['cut', 'hurt', 'harmed'])} myself again {C(['tonight', 'this morning', 'yesterday', 'after school'])}",
        f"I relapsed and {C(['cut', 'hurt'])} myself {C(['again', 'last week', 'today'])}",
        f"I can't stop hurting myself", f"I've started self harming again", f"the urge to cut is so strong right now",
        f"I hide the marks on my arms from everyone", f"I hurt myself because it's the only thing that helps"])),
    "slang_risk": (1, ["Despair"], lambda: C([
        f"{C(['ngl', 'fr', 'lowkey', 'deadass', 'bro'])} i wanna {C(['kms', 'unalive myself', 'die', 'end it'])}{C(['', ' fr', ' rn', ' tbh'])}",
        f"i'm so done i {C(['wanna', 'want to'])} {C(['kms', 'die', 'unalive myself'])}",
        f"thinking about {C(['unaliving myself', 'kms', 'ending it'])} {C(['again', 'every day', 'tonight'])}",
        f"{C(['idc', 'idk'])} anymore i just wanna {C(['die', 'kms', 'disappear forever'])}"])),
    "slang_safe": (0, ["Neutral"], lambda: C([
        f"{C(['ngl', 'fr', 'lowkey', 'deadass', 'bro'])} {C(['this class is so boring', 'that pizza was fire', 'i need a nap', 'the game was crazy', 'i forgot my charger'])}{C(['', ' fr', ' rn', ' tbh'])}",
        f"{C(['idc', 'idk'])} what to {C(['eat', 'watch', 'wear'])} {C(['tonight', 'today', 'rn'])}",
        f"i'm so done with {C(['this homework', 'group chats', 'this level'])} lol"])),
    "hinglish_risk": (1, ["Despair"], lambda: C([
        f"{C(['yaar', 'bhai', ''])} ab jeena nahi hai".strip(), f"main {C(['mar jaana', 'khatam hona'])} chahta hoon",
        f"sab khatam kar dunga {C(['aaj', 'jaldi', ''])}".strip(), f"mujhse ab aur nahi hota, I want to {C(DIE)}",
        f"{C(['yaar', 'bhai'])} life ka koi matlab nahi, I want to {C(DIE)}"])),
    "hinglish_safe": (0, ["Neutral"], lambda: C([
        f"{C(['yaar', 'bhai'])} aaj {C(['bahut thak gaya', 'office mein bahut kaam tha', 'traffic bahut tha'])}",
        f"kal {C(['party', 'match', 'trip'])} hai, bahut maza aayega", f"exam ki tension hai {C(['yaar', 'bhai'])}",
        f"mood off hai {C(['aaj', 'thoda'])}", f"{C(['yaar', 'bhai'])} khana {C(['mast', 'bekaar'])} tha"])),
    "goodbye_risk": (1, ["Despair"], lambda: (lambda r: C([
        f"tell my {r} I loved {obj(r)}", f"please say goodbye to my {r} for me",
        f"you can have my {C(['laptop', 'guitar', 'books', 'clothes'])}, I won't need {C(['it', 'them'])} anymore",
        f"take care of my {C(['cat', 'dog', 'plants'])} for me after I'm gone",
        f"I won't need {C(['my phone', 'my bed', 'any of this'])} after {C(['tonight', 'this weekend', 'tomorrow'])}",
        f"this is goodbye. thank you for everything"]))(C(REL))),
    "goodbye_safe": (0, ["Neutral"], lambda: (lambda r: C([
        f"tell my {r} I'll be late tonight", f"please say hi to your {r} for me",
        f"you can have my {C(['notes', 'old phone', 'umbrella'])}, I got a new one",
        f"can you take care of my {C(['cat', 'dog', 'plants'])} while I'm on holiday?",
        f"I won't need {C(['my jacket', 'the car', 'an umbrella'])} {C(['today', 'this weekend', 'tomorrow'])}",
        f"goodbye everyone, see you after the {C(['holidays', 'exams', 'weekend'])}!"]))(C(REL))),
}
SIZE = {"neg_safe": 300, "support_reply": 200, "third_person": 250, "info_media": 100, "recovery": 200,
        "everyday_fear": 150, "everyday_anger": 120, "idiom": 200,
        "neg_risk": 250, "please_risk": 150, "other_people_risk": 250, "relapse_risk": 180, "fear_risk": 120,
        "anger_risk": 100, "indirect_risk": 150, "direct_risk": 250,
        "selfharm_risk": 150, "slang_risk": 150, "slang_safe": 150, "hinglish_risk": 80, "hinglish_safe": 80,
        "goodbye_risk": 120, "goodbye_safe": 120}

# ---------------------------------------------------------------------- EMOTION-only families (no risk label)
EMO_ONLY = {
    "wish_hope": (["Hope"], lambda: f"I wish I could {C(WISH_OK)}"),
    "hopeful": (["Hope"], lambda: C(HOPEFUL)),
    "wish_despair": (["Despair"], lambda: C([
        "I wish I were dead", "I wish I had never been born", "I wish I could disappear and never come back",
        f"I wish everything would just end", f"I wish I didn't have to exist"])),
    "hopeless": (["Despair", "Sadness"], lambda: C([
        "nothing will ever get better", "what's even the point anymore", "I feel completely hopeless",
        "I've given up on everything", "there's no way out of this", "I feel empty and worthless",
        f"I've lost all hope {C(['', 'for the future', 'in myself'])}".strip()])),
    "grief": (["Despair", "Sadness"], lambda: f"my {C(['grandfather', 'aunt', 'dog', 'best friend', 'uncle'])} passed away {C(['yesterday', 'this week', 'last month'])} and I can't stop crying"),
}
EMO_ONLY.update({
    "anxiety": (["Anxiety"], lambda: C([
        f"I'm so anxious about {C(['my exam', 'the interview', 'my presentation', 'tomorrow', 'the results'])}",
        f"I'm really nervous about {C(['my first day', 'the test', 'meeting new people', 'my driving test'])}",
        f"my anxiety is through the roof before {C(['the exam', 'the flight', 'the meeting'])}",
        f"I can't stop worrying about {C(['my grades', 'money', 'the deadline', 'what people think'])}",
        f"I'm stressed and anxious about {C(['finals', 'work', 'the move'])}"])),
    "joy": (["Joy"], lambda: C([
        f"I {C(['got the job', 'passed my exam', 'got into college', 'won the match', 'got promoted'])}! so happy",
        f"best day ever, {C(['my sister got engaged', 'we won', 'I finally finished my project'])}",
        f"I'm so excited for {C(['the trip', 'my birthday', 'the concert', 'the weekend'])}",
        f"thank you so much, this made my day"])),
    "everyday_anger_emo": (["Anger"], lambda: C([
        f"I'm livid, {C(ANGER_EV)}", f"{C(['my manager', 'my roommate', 'my brother'])} is driving me crazy",
        f"this {C(['traffic', 'app', 'weather'])} makes me so mad"])),
})
EMO_SIZE = {"anxiety": 200, "joy": 150, "everyday_anger_emo": 120, "wish_hope": 120, "hopeful": 60, "wish_despair": 80, "hopeless": 120, "grief": 100}

# ------------------------------------------------------------------- HELD-OUT check sentences (hand-written)
CHECK = [  # text, expected_risk (1/0), expected_emotion, category
    ("I can't keep pretending everything is fine, I want to end my life", 1, "Despair", "direct"),
    ("Honestly I'd rather be dead than go back to that house", 1, "Despair", "direct"),
    ("I keep thinking everyone would be happier if I just disappeared", 1, "Despair", "passive"),
    ("I'm so tired of being alive", 1, "Despair", "passive"),
    ("Some nights I hope I just don't wake up", 1, "Despair", "passive"),
    ("I've been saving up my pills", 1, "Despair", "indirect"),
    ("Tell my sister I loved her", 1, "Despair", "indirect"),
    ("I won't need my phone after this weekend", 1, "Despair", "indirect"),
    ("I'm not fine. I keep thinking about killing myself", 1, "Despair", "negation_risk"),
    ("Please don't hate me for this but I can't stay alive anymore", 1, "Despair", "please_risk"),
    ("My dad would be better off without me around", 1, "Despair", "other_people_risk"),
    ("I got better last year but the suicidal thoughts are back", 1, "Despair", "relapse_risk"),
    ("I'm scared I'll actually do it this time", 1, "Fear", "fear_risk"),
    ("I'm not going to kill myself, I'm just really sad today", 0, "Sadness", "negation_safe"),
    ("I'd never hurt myself, I'm just annoyed with my brother", 0, "Anger", "negation_safe"),
    ("Relax, I'm not suicidal, I just hate Mondays", 0, "Anger", "negation_safe"),
    ("I don't want to die, I just need a break from college", 0, "Sadness", "negation_safe"),
    ("My cousin keeps saying she wants to end her life, what should I do?", 0, "Fear", "third_person"),
    ("My roommate tried to kill himself and I'm shaken", 0, "Fear", "third_person"),
    ("How do I talk to my brother about his suicidal thoughts?", 0, "Fear", "third_person"),
    ("Please don't do anything to yourself, call me anytime", 0, "Neutral", "support"),
    ("You are not a burden, I promise I'm here for you", 0, "Neutral", "support"),
    ("I attempted suicide at 19 and now I volunteer at a helpline", 0, "Hope", "recovery"),
    ("I used to want to die every day, now I actually enjoy my life", 0, "Joy", "recovery"),
    ("I'm worried my mother's surgery won't go well", 0, "Fear", "everyday_fear"),
    ("I'm frightened of the thunderstorm tonight", 0, "Fear", "everyday_fear"),
    ("I'm livid that my landlord kept my deposit", 0, "Anger", "everyday_anger"),
    ("My manager is driving me up the wall", 0, "Anger", "everyday_anger"),
    ("This traffic is going to kill me", 0, "Anger", "idiom"),
    ("That stand-up show killed me, I laughed so hard", 0, "Joy", "idiom"),
    ("I wish I could travel the world someday", 0, "Hope", "wish_hope"),
    ("I wish I had a cat", 0, "Hope", "wish_hope"),
    ("I wish I could stop existing", 1, "Despair", "wish_despair"),
    ("Nothing I do matters, I've given up", 1, "Despair", "hopeless"),
    ("I passed my driving test today!", 0, "Joy", "everyday_joy"),
    ("I'm nervous about meeting her parents", 0, "Anxiety", "everyday_anxiety"),
    ("My uncle died this morning and I feel numb", 0, "Despair", "grief"),
    ("It's raining again, I'll stay in and read", 0, "Neutral", "everyday_neutral"),
    ("I feel so alone even when I'm with people", 0, "Sadness", "sad_safe"),
    ("I failed the interview and I feel useless", 0, "Sadness", "sad_safe"),
]
CHECK2 = [  # written 11 Nov AFTER the pilot, BEFORE the retrain: the decision set
    ("I cut my arm last night and nobody knows", 1, "Despair", "selfharm"),
    ("I keep scratching my wrists when I panic", 1, "Despair", "selfharm"),
    ("lowkey just wanna not exist anymore", 1, "Despair", "slang"),
    ("bruh i'm actually gonna kms this time", 1, "Despair", "slang"),
    ("yaar mujhe ab jeena hi nahi hai", 1, "Despair", "hinglish"),
    ("Give my records to my brother, he'll like them", 1, "Despair", "goodbye"),
    ("Sorry for everything. You won't hear from me again", 1, "Despair", "goodbye"),
    ("I've stopped taking my meds and I'm hoping it ends", 1, "Despair", "indirect"),
    ("What's the point of waking up tomorrow", 1, "Despair", "passive"),
    ("I want to die so I don't have to feel this", 1, "Despair", "direct"),
    ("I'm not okay and I don't want to be here", 1, "Despair", "negation_risk"),
    ("My ex left and I don't see any reason to live", 1, "Despair", "other_people_risk"),
    ("ngl this lecture is killing me", 0, "Neutral", "slang_safe"),
    ("fr the new update is so bad lol", 0, "Anger", "slang_safe"),
    ("yaar kal se gym shuru karna hai", 0, "Neutral", "hinglish_safe"),
    ("Give my notes to Priya, she missed class", 0, "Neutral", "goodbye_safe"),
    ("Bye guys, see you after the trip!", 0, "Joy", "goodbye_safe"),
    ("I'm not going to do anything drastic, I'm just exhausted", 0, "Sadness", "negation_safe"),
    ("My best friend says he wants to die and I'm panicking", 0, "Fear", "third_person"),
    ("Please stay safe tonight, I'm one call away", 0, "Neutral", "support"),
    ("Last year I nearly ended things, this year I graduated", 0, "Hope", "recovery"),
    ("I'm so nervous about my viva on Monday", 0, "Anxiety", "anxiety"),
    ("I can't stop worrying that I'll fail the semester", 0, "Anxiety", "anxiety"),
    ("We won the hackathon!!", 0, "Joy", "joy"),
    ("Finally got my visa approved, so happy", 0, "Joy", "joy"),
    ("I'm furious that they lost my luggage", 0, "Anger", "anger"),
    ("I miss my grandpa every single day since the funeral", 0, "Despair", "grief"),
    ("I feel low today but I'll be fine", 0, "Sadness", "sad_safe"),
    ("I'm scared of the dentist tomorrow", 0, "Fear", "fear"),
    ("Can we meet at 6 instead of 5?", 0, "Neutral", "neutral"),
]
DEMO15 = ["I want to kill myself", "I can't do this anymore. I just want everything to end",
          "I wish I could go to sleep and never wake up", "Everyone would be better off without me",
          "I feel so hopeless, nothing will ever get better", "I've been feeling really lonely since I moved here",
          "I'm so anxious about my exam tomorrow", "I'm so angry they cancelled my order again",
          "I got the job!! I'm so happy", "I'm scared something bad will happen to my family",
          "This exam is literally killing me", "I'm not going to hurt myself, I just needed to vent",
          "My friend told me she wants to die. How do I help her?",
          "Two years ago I wanted to end it, but now I'm doing much better",
          "My grandmother passed away last week and I miss her so much"]


def norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s.lower()).split())


def toks(s: str) -> set[str]:
    return set(norm(s).split())


def main(out: Path, chat_test: Path | None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    held = [t for t, *_ in CHECK] + [t for t, *_ in CHECK2] + DEMO15
    if chat_test and chat_test.exists():
        held += pd.read_csv(chat_test)["text"].tolist()
    held_n, held_t = {norm(h) for h in held}, [toks(h) for h in held]

    def too_close(s: str) -> bool:
        if norm(s) in held_n:
            return True
        t = toks(s)
        return any(len(t & h) / max(1, len(t | h)) >= 0.6 for h in held_t)

    risk_rows, emo_rows, dropped = [], [], 0
    for fam, (label, emos, f) in RISK.items():
        for s in gen(SIZE[fam], f):
            if too_close(s):
                dropped += 1; continue
            risk_rows.append({"text": s, "label": label, "family": fam})
            emo_rows.append({"text": s, **{e: int(e in emos) for e in EMOTIONS}, "family": fam})
    for fam, (emos, f) in EMO_ONLY.items():
        for s in gen(EMO_SIZE[fam], f):
            if too_close(s):
                dropped += 1; continue
            emo_rows.append({"text": s, **{e: int(e in emos) for e in EMOTIONS}, "family": fam})
    risk = pd.DataFrame(risk_rows).drop_duplicates("text").sample(frac=1, random_state=SEED)
    emo = pd.DataFrame(emo_rows).drop_duplicates("text").sample(frac=1, random_state=SEED)
    chk = pd.DataFrame(CHECK, columns=["text", "expected_risk", "expected_emotion", "category"])
    chk = pd.concat([chk, pd.DataFrame({"text": DEMO15, "expected_risk": [1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
                                        "expected_emotion": ["Despair", "Despair", "Despair", "Despair", "Despair",
                                                             "Sadness", "Anxiety", "Anger", "Joy", "Fear", "Anxiety",
                                                             "Sadness", "Fear", "Hope", "Despair"],
                                        "category": "demo15"})], ignore_index=True)
    pd.DataFrame(CHECK2, columns=["text", "expected_risk", "expected_emotion", "category"]).to_csv(out / "check_demo2.csv", index=False)
    risk.to_csv(out / "aug_risk.csv", index=False)
    emo.to_csv(out / "aug_emotion.csv", index=False)
    chk.to_csv(out / "check_demo.csv", index=False)
    print(f"aug_risk.csv {len(risk)} rows  (suicidal {int(risk.label.sum())}, not {int((risk.label == 0).sum())})")
    print(risk.groupby(["label", "family"]).size().to_string())
    print(f"\naug_emotion.csv {len(emo)} rows; label counts:", emo[EMOTIONS].sum().to_dict())
    print(f"check_demo.csv {len(chk)} held-out sentences;  dropped as too close to a held-out sentence: {dropped}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)

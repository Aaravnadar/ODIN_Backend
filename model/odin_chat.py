""" The ODIN website's chat: answers to questions about ODIN, from model/dataconfigs/odin_chat.json """
# Written with the help of an AI tool.
import json
import os
import re
import threading
import time
from collections import deque

SEED_FILE = os.path.join(os.path.dirname(__file__), 'dataconfigs', 'odin_chat.json')

# The longest question the chat takes, and the most keywords one answer may have
QUESTION_MAX = 300
KEYWORDS_MAX = 60

# Short common words that say nothing about what is asked, so they never count as a match
COMMON_WORDS = {
    'a', 'an', 'and', 'are', 'about', 'at', 'be', 'by', 'can', 'could', 'do', 'does', 'for', 'from', 'has',
    'have', 'how', 'i', 'if', 'in', 'is', 'it', 'its', 'me', 'my', 'of', 'on', 'or', 'our', 's', 'so', 'tell',
    'that', 'the', 'there', 'this', 'to', 'us', 'was', 'we', 'what', 'whats', 'when', 'which', 'will', 'with',
    'would', 'you', 'your',
}

# How many questions the chat takes from one visitor's address, and from everyone, in a window.
# Kept in this process, like the contact form's limit (model/odin_message.py).
PER_ADDRESS = (30, 600)    # 30 questions in 10 minutes from one address
TOTAL = (1000, 3600)       # 1000 questions an hour in all


def _checked(data):
    """The chat's words from the file, checked. A problem raises ValueError naming the field, so a
    typo in the file stops the app at startup, as the other data files do."""
    if not isinstance(data, dict):
        raise ValueError('odin_chat.json must be a JSON object')
    for key in ('greeting', 'fallback'):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f'odin_chat.json: {key} must be some text')
    suggestions = data.get('suggestions')
    if not isinstance(suggestions, list) or not suggestions or not all(isinstance(s, str) and s.strip() for s in suggestions):
        raise ValueError('odin_chat.json: suggestions must be a list of questions')
    answers = data.get('answers')
    if not isinstance(answers, list) or not answers:
        raise ValueError('odin_chat.json: answers must be a list')
    names = set()
    for index, answer in enumerate(answers):
        where = f'odin_chat.json: answers[{index}]'
        if not isinstance(answer, dict):
            raise ValueError(f'{where} must be an object')
        name = answer.get('name')
        if not isinstance(name, str) or not re.fullmatch(r'[a-z][a-z0-9_]*', name) or name in names:
            raise ValueError(f'{where}.name must be a lowercase name no other answer has')
        names.add(name)
        if not isinstance(answer.get('text'), str) or not answer['text'].strip():
            raise ValueError(f'{where}.text must be some text')
        keywords = answer.get('keywords')
        if (not isinstance(keywords, list) or not keywords or len(keywords) > KEYWORDS_MAX
                or not all(isinstance(k, str) and k == k.lower() and re.fullmatch(r'[a-z0-9]+', k) for k in keywords)):
            raise ValueError(f'{where}.keywords must be a list of up to {KEYWORDS_MAX} lowercase words')
        common = [k for k in keywords if k in COMMON_WORDS]
        if common:
            raise ValueError(f'{where}.keywords has {common[0]}, a common word that is never matched')
        if 'page' in answer and (not isinstance(answer['page'], str) or not answer['page']):
            raise ValueError(f'{where}.page must be the name of a page')
        unknown = sorted(set(answer) - {'name', 'keywords', 'text', 'page'})
        if unknown:
            raise ValueError(f'{where}.{unknown[0]} is not part of an answer')
    return data


def load_chat(path=SEED_FILE):
    with open(path, encoding='utf-8') as fh:
        return _checked(json.load(fh))


CHAT = load_chat()


def split_words(question):
    """The words of a question that can match a keyword: lower case, letters and numbers only, and
    without the common words. "Is ODIN FDA approved?" gives ['odin', 'fda', 'approved']."""
    words = []
    for word in re.findall(r'[a-z0-9]+', question.lower().replace("'", '')):
        if word not in COMMON_WORDS:
            words.append(word)
    return words


def find_answer(question, answers):
    """The answer whose keywords match the most words of the question. On a tie the one earlier in
    the list wins. None when no answer matches any word, so the caller sends the fallback."""
    words = split_words(question)
    best = None
    best_score = 0
    for answer in answers:
        score = 0
        for word in words:
            for keyword in answer['keywords']:
                if word == keyword:
                    score = score + 1
        if score > best_score:
            best = answer
            best_score = score
    return best


def filled(text, site):
    """The answer's text with the site's own contact details in place of {phone}, {email} and
    {address}, so the chat never says something the site's basics do not."""
    for key in ('phone', 'email', 'address'):
        text = text.replace('{' + key + '}', str(site.get(key) or ''))
    return text


_asked = {}
_asked_lock = threading.Lock()


def _within(times, limit, window, now):
    while times and now - times[0] >= window:
        times.popleft()
    return len(times) < limit


def chat_allowed(address, now=None):
    """True when the chat may take one more question from this address, and counts it."""
    now = time.monotonic() if now is None else now
    with _asked_lock:
        mine = _asked.setdefault(address, deque())
        everyone = _asked.setdefault(None, deque())
        if not (_within(mine, *PER_ADDRESS, now) and _within(everyone, *TOTAL, now)):
            return False
        mine.append(now)
        everyone.append(now)
        if len(_asked) > 1000:  # forget addresses that have gone quiet
            for key in [k for k, v in _asked.items() if k is not None and (not v or now - v[-1] >= PER_ADDRESS[1])]:
                del _asked[key]
    return True


def forget_chat_counts():
    """Clears the counts, for a test that asks many questions."""
    with _asked_lock:
        _asked.clear()

import re

passages = [
    "The redirect endpoint looks up a short code and returns a 302 response.",
    "During the cache outage, cache hit rate fell from 93% to 3%.",
    "The create endpoint stores the original URL and generates a short code.",
]


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def retrieve(question):
    question_words = words(question)
    scores = [len(question_words & words(passage)) for passage in passages]
    best_index = max(range(len(passages)), key=scores.__getitem__)

    if scores[best_index] == 0:
        return None

    return passages[best_index]


if __name__ == "__main__":
    question = input("Ask about the URL shortener: ")
    passage = retrieve(question)
    print(passage or "No matching passage found.")
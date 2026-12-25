"""A stand-in for OpenAI that is predictable but keeps the search honest.

Each text becomes a vector of the topics it mentions, so texts about the same topic are
close together and PostgreSQL does the real similarity search on them.
"""

from types import SimpleNamespace as Obj

TOPICS = ["refund", "holiday", "password", "invoice"]
DIMENSIONS = 1536


def embed(text):
    vector = [0.0] * DIMENSIONS
    for position, topic in enumerate(TOPICS):
        if topic in text.lower():
            vector[position] = 1.0
    if not any(vector):
        vector[-1] = 1.0
    return vector


class FakeOpenAI:
    def __init__(self):
        self.api_keys = []
        self.embedded = []
        self.chats = []
        self.answer = "You have 30 days."
        self.error = None

    def client(self, api_key=None, **_):
        self.api_keys.append(api_key)
        return Obj(
            embeddings=Obj(create=self._create_embeddings),
            chat=Obj(completions=Obj(create=self._create_chat)),
            models=Obj(list=lambda: []),
        )

    def _create_embeddings(self, model, input):
        if self.error:
            raise self.error
        texts = [input] if isinstance(input, str) else input
        self.embedded += texts
        return Obj(data=[Obj(embedding=embed(text)) for text in texts])

    def _create_chat(self, model, messages, **_):
        if self.error:
            raise self.error
        self.chats.append(messages)
        return Obj(choices=[Obj(message=Obj(content=self.answer))])

    @property
    def questions(self):
        """The conversations sent for an answer, without the ones that only name a chat."""
        return [chat for chat in self.chats if "Summarize" not in chat[0]["content"]]

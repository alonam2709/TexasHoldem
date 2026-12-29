"""Card, Rank, and Suit representations compatible with both poker notation and YOLO labels.

Card integer encoding (0..51):
    card_id = rank_index * 4 + suit_index
    where rank_index in 0..12 (2..A) and suit_index in 0..3 (c, d, h, s).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Iterable, List


class Rank(IntEnum):
    TWO = 0
    THREE = 1
    FOUR = 2
    FIVE = 3
    SIX = 4
    SEVEN = 5
    EIGHT = 6
    NINE = 7
    TEN = 8
    JACK = 9
    QUEEN = 10
    KING = 11
    ACE = 12


class Suit(IntEnum):
    CLUBS = 0
    DIAMONDS = 1
    HEARTS = 2
    SPADES = 3


RANK_CHARS = ("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")
RANK_SHORT_CHARS = ("2", "3", "4", "5", "6", "7", "8", "9", "T", "J", "Q", "K", "A")
RANK_NAMES = (
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Jack",
    "Queen",
    "King",
    "Ace",
)
LEGACY_IMAGE_RANK_NAMES = (
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "10",
    "jack",
    "queen",
    "king",
    "ace",
)

SUIT_CHARS = ("c", "d", "h", "s")
SUIT_NAMES = ("clubs", "diamonds", "hearts", "spades")
SUIT_SYMBOLS = ("♣", "♦", "♥", "♠")


@dataclass(frozen=True, slots=True)
class Card:
    rank: Rank
    suit: Suit

    @property
    def id(self) -> int:
        return int(self.rank) * 4 + int(self.suit)

    @property
    def code(self) -> str:
        """YOLO dataset class label format: 'Ah', '10s', '2c'."""
        return f"{RANK_CHARS[self.rank]}{SUIT_CHARS[self.suit]}"

    @property
    def short_code(self) -> str:
        """2-character poker shorthand: 'Ah', 'Ts', '2c'."""
        return f"{RANK_SHORT_CHARS[self.rank]}{SUIT_CHARS[self.suit]}"

    @property
    def pretty(self) -> str:
        return f"{RANK_CHARS[self.rank]}{SUIT_SYMBOLS[self.suit]}"

    @property
    def name(self) -> str:
        return f"{RANK_NAMES[self.rank]} of {SUIT_NAMES[self.suit].capitalize()}"

    @property
    def legacy_image_filename(self) -> str:
        """Filename matching original Java assets (e.g., 'aceofspades.gif', '10ofhearts.gif')."""
        return f"{LEGACY_IMAGE_RANK_NAMES[self.rank]}of{SUIT_NAMES[self.suit]}.gif"

    @classmethod
    def from_id(cls, card_id: int) -> "Card":
        if not 0 <= card_id < 52:
            raise ValueError(f"Invalid card_id: {card_id}")
        return ALL_CARDS[card_id]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "code": self.code,
            "short_code": self.short_code,
            "pretty": self.pretty,
            "name": self.name,
            "rank": RANK_CHARS[self.rank],
            "rank_value": int(self.rank) + 2,
            "suit": SUIT_CHARS[self.suit],
            "suit_name": SUIT_NAMES[self.suit],
            "suit_symbol": SUIT_SYMBOLS[self.suit],
            "image": self.legacy_image_filename,
        }

    def __str__(self) -> str:
        return self.code


ALL_CARDS: tuple[Card, ...] = tuple(
    Card(Rank(r), Suit(s)) for r in range(13) for s in range(4)
)

_RANK_LOOKUP = {
    "2": Rank.TWO,
    "3": Rank.THREE,
    "4": Rank.FOUR,
    "5": Rank.FIVE,
    "6": Rank.SIX,
    "7": Rank.SEVEN,
    "8": Rank.EIGHT,
    "9": Rank.NINE,
    "10": Rank.TEN,
    "t": Rank.TEN,
    "T": Rank.TEN,
    "j": Rank.JACK,
    "J": Rank.JACK,
    "jack": Rank.JACK,
    "q": Rank.QUEEN,
    "Q": Rank.QUEEN,
    "queen": Rank.QUEEN,
    "k": Rank.KING,
    "K": Rank.KING,
    "king": Rank.KING,
    "a": Rank.ACE,
    "A": Rank.ACE,
    "ace": Rank.ACE,
}

_SUIT_LOOKUP = {
    "c": Suit.CLUBS,
    "C": Suit.CLUBS,
    "♣": Suit.CLUBS,
    "clubs": Suit.CLUBS,
    "d": Suit.DIAMONDS,
    "D": Suit.DIAMONDS,
    "♦": Suit.DIAMONDS,
    "diamonds": Suit.DIAMONDS,
    "h": Suit.HEARTS,
    "H": Suit.HEARTS,
    "♥": Suit.HEARTS,
    "hearts": Suit.HEARTS,
    "s": Suit.SPADES,
    "S": Suit.SPADES,
    "♠": Suit.SPADES,
    "spades": Suit.SPADES,
}


def parse_card(token: str | int | Card) -> Card:
    """Parse a card from YOLO label ('10h', 'As'), shorthand ('Th'), pretty ('A♠'), or id."""
    if isinstance(token, Card):
        return token
    if isinstance(token, int):
        return Card.from_id(token)
    s = token.strip()
    if not s:
        raise ValueError("Empty card string")

    if "of" in s.lower():
        parts = s.lower().replace(".gif", "").split("of")
        if len(parts) == 2 and parts[0] in _RANK_LOOKUP and parts[1] in _SUIT_LOOKUP:
            return ALL_CARDS[int(_RANK_LOOKUP[parts[0]]) * 4 + int(_SUIT_LOOKUP[parts[1]])]

    suit_part = s[-1]
    rank_part = s[:-1]
    if rank_part not in _RANK_LOOKUP or suit_part not in _SUIT_LOOKUP:
        raise ValueError(f"Unrecognized card token: {token!r}")
    rank = _RANK_LOOKUP[rank_part]
    suit = _SUIT_LOOKUP[suit_part]
    return ALL_CARDS[int(rank) * 4 + int(suit)]


def parse_cards(tokens: Iterable[str | int | Card]) -> List[Card]:
    """Parse an iterable of card tokens and verify there are no duplicate cards."""
    result: List[Card] = []
    seen: set[int] = set()
    for tok in tokens:
        card = parse_card(tok)
        if card.id in seen:
            raise ValueError(f"Duplicate card in hand/board: {card.code}")
        seen.add(card.id)
        result.append(card)
    return result

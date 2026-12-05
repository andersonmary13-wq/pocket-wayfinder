"""Translate the current observed message, with no network calls."""

from collections import Counter, OrderedDict
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
import json
import logging
from pathlib import Path
import re

LOGGER = logging.getLogger(__name__)

_TERMS = {
    "absorb": "Absorver",
    "antidote": "Antídoto",
    "bide": "Paciência",
    "bind": "Amarrar",
    "bite": "Mordida",
    "bubble": "Bolhas",
    "bubblebeam": "Raio de Bolhas",
    "burn heal": "Cura de Queimadura",
    "cerulean city": "Cidade de Cerulean",
    "confusion": "Confusão",
    "cut": "Corte",
    "disable": "Desabilitar",
    "ember": "Brasa",
    "escape rope": "Corda de Fuga",
    "fury attack": "Ataque de Fúria",
    "fury swipes": "Arranhões Furiosos",
    "full restore": "Restauração Total",
    "growl": "Rosnado",
    "gust": "Rajada de Vento",
    "harden": "Endurecer",
    "hyper potion": "Hiperpoção",
    "home, ground floor": "Casa, térreo",
    "home, upstairs": "Casa, andar de cima",
    "leech life": "Drenar Vida",
    "leech seed": "Semente Drenadora",
    "max potion": "Poção Máxima",
    "moon stone": "Pedra da Lua",
    "mt. moon": "Monte Lua",
    "oak's lab": "Laboratório do Professor Oak",
    "oak's parcel": "Encomenda do Professor Oak",
    "pallet town": "Cidade de Pallet",
    "peck": "Bicada",
    "pewter city": "Cidade de Pewter",
    "pewter gym": "Ginásio de Pewter",
    "pewter poké mart": "Loja Pokémon de Pewter",
    "pewter pokémon center": "Centro Pokémon de Pewter",
    "poké ball": "Poké Bola",
    "poke ball": "Poké Bola",
    "pokémon center": "Centro Pokémon",
    "poison sting": "Ferrão Venenoso",
    "poisonpowder": "Pó Venenoso",
    "potion": "Poção",
    "quick attack": "Ataque Rápido",
    "rare candy": "Doce Raro",
    "rival's house": "Casa do rival",
    "route 2 gate": "Passagem da Rota 2",
    "rock throw": "Arremesso de Rocha",
    "sand attack": "Ataque de Areia",
    "scratch": "Arranhão",
    "screech": "Guincho",
    "string shot": "Tiro de Seda",
    "struggle": "Debater-se",
    "super potion": "Superpoção",
    "supersonic": "Supersônico",
    "tackle": "Investida",
    "tail whip": "Chicote de Cauda",
    "thunder shock": "Choque do Trovão",
    "thundershock": "Choque do Trovão",
    "thunder wave": "Onda de Trovão",
    "vine whip": "Chicote de Cipó",
    "viridian city": "Cidade de Viridian",
    "viridian forest": "Floresta de Viridian",
    "viridian forest north gate": "Entrada norte da Floresta de Viridian",
    "viridian forest south gate": "Entrada sul da Floresta de Viridian",
    "viridian poké mart": "Loja Pokémon de Viridian",
    "viridian pokémon center": "Centro Pokémon de Viridian",
    "water gun": "Jato d'Água",
}


def clean_message(message: str) -> str:
    return " ".join(message.split())


def translated_term(term: str) -> str:
    key = clean_message(term.replace("-", " ").replace("’", "'")).casefold()
    if route := re.fullmatch(r"route (\d+)", key):
        return f"Rota {route[1]}"
    return _TERMS.get(key, term)


def _actor_name(actor: str) -> str:
    prefix, separator, name = actor.partition(" ")
    if separator and prefix.casefold() == "enemy":
        return f"{name} inimigo"
    if separator and prefix.casefold() == "wild":
        return f"{name} selvagem"
    return actor


_MESSAGES = {
    "a critical hit": "Acerto crítico!",
    "critical hit": "Acerto crítico!",
    "it failed": "A ação falhou!",
    "it had no effect": "Não surtiu efeito!",
    "it's not very effective": "Não foi muito eficaz.",
    "it's super effective": "Foi supereficaz!",
    "would you like to save": "Quer salvar a partida?",
    "you can't run": "Você não pode fugir!",
}

_ACTIONS = {
    "fainted": "desmaiou",
    "fell asleep": "adormeceu",
    "is confused": "está confuso",
    "is fast asleep": "está dormindo profundamente",
    "is paralyzed": "está paralisado",
    "missed": "errou",
    "woke up": "acordou",
}
_USED = re.compile(r"(?P<actor>.+?) used (?P<move>.+)", re.IGNORECASE)
_EXPERIENCE = re.compile(r"(?P<actor>.+?) gained (?P<points>\d+) exp[. ]*(?:points?)?", re.IGNORECASE)
_ACTION = re.compile(rf"(?P<actor>.+?) (?P<action>{'|'.join(_ACTIONS)})", re.IGNORECASE)
_SENTENCE_BREAK = re.compile(r"(?<=[.!?…])\s+|(?<=[.!?…][\"'”’])\s+")
_ABBREVIATION = re.compile(r"\b(?:[A-Z]|Mr|Mrs|Ms|Dr|Mt|St|Prof|No|Lv)\.$", re.IGNORECASE)
_TRAINER_NAME = re.compile(r"\b(?:RED|BLUE)\b")
_TRAINER_ALIASES = {"RED": ("Riley", "Parker"), "BLUE": ("Blake", "Morgan")}


def rule_translation(message: str) -> str | None:
    phrase = clean_message(message).replace("’", "'").rstrip(".!?…").rstrip()
    fixed = _MESSAGES.get(phrase.casefold())
    if fixed is not None:
        return fixed
    if match := _USED.fullmatch(phrase):
        return f"{_actor_name(match['actor'])} usou {translated_term(match['move'])}!"
    if match := _EXPERIENCE.fullmatch(phrase):
        return f"{_actor_name(match['actor'])} ganhou {match['points']} pontos de experiência!"
    if match := _ACTION.fullmatch(phrase):
        return f"{_actor_name(match['actor'])} {_ACTIONS[match['action'].casefold()]}!"
    return None


def _sentences(text: str) -> list[str]:
    sentences = []
    for part in _SENTENCE_BREAK.split(text.strip()):
        if not part:
            continue
        if sentences and _ABBREVIATION.search(sentences[-1]):
            sentences[-1] = f"{sentences[-1]} {part}"
        else:
            sentences.append(part)
    return sentences


def offline_model_backend(model_dir: Path) -> Callable[[str], str]:
    """Load an extracted Argos English-to-Brazilian Portuguese package on CPU."""
    metadata_path = model_dir / "metadata.json"
    tokenizer_path = model_dir / "sentencepiece.model"
    weights = model_dir / "model"
    if not (metadata_path.is_file() and tokenizer_path.is_file() and weights.is_dir()):
        raise ValueError("Use the extracted package directory containing metadata.json, sentencepiece.model, and model/.")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict) or (metadata.get("from_code"), metadata.get("to_code")) != ("en", "pb"):
        raise ValueError("Use the English-to-Brazilian Portuguese package translate-en_pb.")

    from ctranslate2 import Translator as Model
    from sentencepiece import SentencePieceProcessor

    tokenizer = SentencePieceProcessor(model_file=str(tokenizer_path))
    model = Model(str(weights), device="cpu", compute_type="auto", intra_threads=1)
    prefix = metadata.get("target_prefix")

    def translate(text: str) -> str:
        names = Counter(_TRAINER_NAME.findall(text))
        # Use names the model leaves intact to distinguish trainer names from colors.
        words = set(re.findall(r"\w+", text.casefold())) if names else set()
        aliases = {}
        for name in names:
            alias = next((candidate for candidate in _TRAINER_ALIASES[name] if candidate.casefold() not in words), None)
            if alias is None:
                raise ValueError("No unused alias for a protected trainer name.")
            aliases[name] = alias
        if aliases:
            text = _TRAINER_NAME.sub(lambda match: aliases[match[0]], text)
        source = [tokenizer.encode(sentence, out_type=str) for sentence in _sentences(text)]
        if not source:
            return ""
        results = model.translate_batch(
            source,
            target_prefix=[[prefix]] * len(source) if prefix else None,
            beam_size=4,
            length_penalty=0.2,
            max_decoding_length=128,
            replace_unknowns=True,
        )
        parts = []
        for result in results:
            tokens = result.hypotheses[0]
            if prefix and tokens[:1] == [prefix]:
                tokens = tokens[1:]
            parts.append(tokenizer.decode(tokens).replace("▁", " "))
        answer = clean_message(" ".join(parts))
        for name, alias in aliases.items():
            answer, actual = re.subn(rf"\b{alias}\b", name, answer, flags=re.IGNORECASE)
            if actual != names[name]:
                raise ValueError("Offline translation did not preserve a protected trainer name.")
        return answer

    return translate


class Translator:
    """Look up exactly the message on screen and poll one optional offline job at a time.

    A None result means unavailable. An empty string means the current text is pending.
    """

    def __init__(
        self,
        phrases: Mapping[str, str] | None = None,
        backend: Callable[[str], str] | None = None,
    ) -> None:
        self._phrases = {
            clean_message(source).casefold(): clean_message(target)
            for source, target in (phrases or {}).items()
        }
        self._backend = backend
        self._worker = ThreadPoolExecutor(max_workers=1) if backend is not None else None
        self._pending: tuple[str, Future[str]] | None = None
        self._cache: OrderedDict[str, str | None] = OrderedDict()

    def _collect(self) -> None:
        if self._pending is None:
            return
        message, future = self._pending
        if not future.done():
            return
        try:
            answer = clean_message(future.result()) or None
        except Exception as error:
            LOGGER.warning("Offline translation failed: %s", type(error).__name__)
            answer = None
        self._cache[message] = answer
        if len(self._cache) > 256:
            self._cache.popitem(last=False)
        self._pending = None

    def translate(self, message: str) -> str | None:
        self._collect()
        text = clean_message(message)
        if not text:
            return None
        manual = self._phrases.get(text.casefold())
        if manual:
            return manual
        original = rule_translation(text)
        if original is not None:
            return original
        if text in self._cache:
            self._cache.move_to_end(text)
            return self._cache[text]
        if self._worker is None or self._backend is None:
            return None
        if self._pending is None:
            self._pending = (text, self._worker.submit(self._backend, text))
        return ""

    def close(self) -> None:
        if self._worker is not None:
            self._worker.shutdown(wait=False, cancel_futures=True)
            self._worker = None

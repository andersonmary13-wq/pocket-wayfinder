import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from pocket_wayfinder.translation import Translator, offline_model_backend, rule_translation, translated_term


class OfflineModelTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.package = Path(temporary.name)
        (self.package / "sentencepiece.model").touch()
        (self.package / "model").mkdir()

    def _metadata(self, target: str, **extra: str) -> None:
        metadata = {"from_code": "en", "to_code": target, **extra}
        (self.package / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")

    def test_uses_cpu_and_decodes_generated_pieces_without_the_language_prefix(self) -> None:
        self._metadata("pb", target_prefix="__pb__")
        tokenizer = Mock()
        tokenizer.encode.return_value = ["▁Come", "▁here", "."]
        tokenizer.decode.return_value = "▁Venha▁aqui. "
        model = Mock()
        model.translate_batch.return_value = [SimpleNamespace(hypotheses=[["__pb__", "▁Venha", "▁aqui", "."]])]
        tokenizer_factory, model_factory = Mock(return_value=tokenizer), Mock(return_value=model)
        modules = {
            "sentencepiece": SimpleNamespace(SentencePieceProcessor=tokenizer_factory),
            "ctranslate2": SimpleNamespace(Translator=model_factory),
        }
        with patch.dict(sys.modules, modules):
            translate = offline_model_backend(self.package)
            self.assertEqual(translate("Come here."), "Venha aqui.")
        tokenizer_factory.assert_called_once_with(model_file=str(self.package / "sentencepiece.model"))
        model_factory.assert_called_once_with(str(self.package / "model"), device="cpu", compute_type="auto", intra_threads=1)
        tokenizer.encode.assert_called_once_with("Come here.", out_type=str)
        model.translate_batch.assert_called_once_with(
            [["▁Come", "▁here", "."]], target_prefix=[["__pb__"]], beam_size=4,
            length_penalty=0.2, max_decoding_length=128, replace_unknowns=True,
        )
        tokenizer.decode.assert_called_once_with(["▁Venha", "▁aqui", "."])

    def test_translates_both_sentences_without_splitting_title_abbreviations(self) -> None:
        self._metadata("pb")
        tokenizer = Mock()
        tokenizer.encode.side_effect = [list("first"), list("second")]
        tokenizer.decode.side_effect = ["▁Fale com o Dr.▁Álvaro.", "▁Volte▁amanhã."]
        model = Mock()
        model.translate_batch.return_value = [
            SimpleNamespace(hypotheses=[["first"]]), SimpleNamespace(hypotheses=[["second"]]),
        ]
        modules = {
            "sentencepiece": SimpleNamespace(SentencePieceProcessor=Mock(return_value=tokenizer)),
            "ctranslate2": SimpleNamespace(Translator=Mock(return_value=model)),
        }
        with patch.dict(sys.modules, modules):
            translate = offline_model_backend(self.package)
            self.assertEqual(translate("Talk to Dr. Álvaro. Come back tomorrow."), "Fale com o Dr. Álvaro. Volte amanhã.")
        self.assertEqual(tokenizer.encode.call_args_list, [
            call("Talk to Dr. Álvaro.", out_type=str), call("Come back tomorrow.", out_type=str),
        ])
        self.assertEqual(model.translate_batch.call_args.args, ([list("first"), list("second")],))

    def test_preserves_trainer_names_while_translating_lowercase_colors(self) -> None:
        self._metadata("pb")
        tokenizer = Mock()
        tokenizer.encode.return_value = ["synthetic-source"]
        tokenizer.decode.return_value = "blake pegou a bolsa vermelha e riley pegou a azul."
        model = Mock()
        model.translate_batch.return_value = [SimpleNamespace(hypotheses=[["synthetic-target"]])]
        modules = {
            "sentencepiece": SimpleNamespace(SentencePieceProcessor=Mock(return_value=tokenizer)),
            "ctranslate2": SimpleNamespace(Translator=Mock(return_value=model)),
        }
        with patch.dict(sys.modules, modules):
            translate = offline_model_backend(self.package)
            answer = translate("BLUE took the red bag and RED took the blue bag.")
        self.assertEqual(answer, "BLUE pegou a bolsa vermelha e RED pegou a azul.")
        tokenizer.encode.assert_called_once_with("Blake took the red bag and Riley took the blue bag.", out_type=str)

    def test_rejects_incomplete_packages_before_model_loading(self) -> None:
        with self.assertRaisesRegex(ValueError, "metadata.json"):
            offline_model_backend(self.package)

    def test_rejects_a_package_for_generic_portuguese(self) -> None:
        self._metadata("pt")
        with self.assertRaisesRegex(ValueError, "translate-en_pb"):
            offline_model_backend(self.package)


class TranslationTests(unittest.TestCase):
    def test_common_battle_message_preserves_name_and_translates_move(self) -> None:
        self.assertEqual(rule_translation("Wild Lichen\nused SAND-ATTACK!"), "Lichen selvagem usou Ataque de Areia!")
        self.assertEqual(rule_translation("BIRCH gained 42 EXP. points!"), "BIRCH ganhou 42 pontos de experiência!")
        self.assertEqual(translated_term("Potion"), "Poção")
        self.assertEqual(translated_term("Viridian Forest"), "Floresta de Viridian")

    def test_manual_phrases_win_and_unmatched_text_has_no_fake_translation(self) -> None:
        translator = Translator({"SPRIG used TACKLE!": "Sprig usou Investida!"})
        self.addCleanup(translator.close)
        self.assertEqual(translator.translate("Sprig used\n TACKLE!"), "Sprig usou Investida!")
        self.assertIsNone(translator.translate("The river opens a path at low tide."))
        self.assertIsNone(translator.translate(""))

    def test_a_slow_previous_translation_never_substitutes_for_current_text(self) -> None:
        began = Event()
        release = Event()

        def backend(source: str) -> str:
            if source == "Cross the bridge.":
                began.set()
                if not release.wait(timeout=2):
                    raise TimeoutError("Test did not release its backend.")
                return "Atravesse a ponte."
            return "Vire à esquerda."

        translator = Translator(backend=backend)
        self.addCleanup(translator.close)
        self.addCleanup(release.set)
        self.assertEqual(translator.translate("Cross the bridge."), "")
        self.assertTrue(began.wait(timeout=2))
        self.assertEqual(translator.translate("Take the left turn."), "")
        self.assertIsNone(translator.translate(""))
        release.set()
        deadline = monotonic() + 2
        answer = translator.translate("Take the left turn.")
        while answer == "" and monotonic() < deadline:
            sleep(0.005)
            answer = translator.translate("Take the left turn.")
        self.assertEqual(answer, "Vire à esquerda.")
        self.assertEqual(translator.translate("Cross the bridge."), "Atravesse a ponte.")

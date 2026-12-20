#!/usr/bin/env python3
"""Generate the audio.cpp text-to-speech model recipes (recipes/audio-cpp-model-*)
from the table below.

Each recipe ships one model from huggingface.co/audio-cpp/audio.cpp-gguf, the
GGUF conversions audio.cpp's own model manager downloads: the .gguf file and,
for PocketTTS, its preset-voice embeddings.  They install under
share/audio-cpp/models/ with the repository's own paths
(share/audio-cpp/models/Kokoro-82M-GGUF/kokoro-82m-q8_0.gguf), the layout
audio.cpp's documentation uses, so any number of them can share a prefix.

The table pins every file to one repository commit, its size and its sha256
(the LFS object id Hugging Face lists).  The shared build/test logic is
recipes/_common/audio-cpp-model.sh; it reads each recipe's generated
model.txt.  Each model keeps the licence of the release it was converted
from (audio.cpp's docs/model_licenses.md); the texts are in
recipes/_common/audio-cpp-model-licenses/.  Edit the table or the templates
here, never the generated files, then run:

    python scripts/audio_cpp_models.py            # write the recipes
    python scripts/audio_cpp_models.py --check    # fail if they are stale
    python scripts/audio_cpp_models.py --verify-hf
        # compare the table with the Hugging Face API (network)
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECIPES = ROOT / "recipes"
GENERATOR = "scripts/audio_cpp_models.py"

HF_REPO = "audio-cpp/audio.cpp-gguf"
HF_COMMIT = "6cfb9fb92f11caa4c99665eff95f9ed44daad818"
HF_DATE = "2026-12-16"  # the commit's date, used as upstream_version

# PocketTTS English: the 26 preset voices (embeddings/<voice>.safetensors),
# which the GGUF needs beside it for --voice-id.  (size, sha256)
POCKET_VOICES = {
    "alba": (6194424, "69c32db63ca56843d994f81f343f62e0bf2d73f7e4c9bc73e44bb1110b1d8845"),
    "anna": (7816440, "5ea82f78db006c9fd34e32ddd5aae82674b5b32646097977436458d00af80dfa"),
    "azelma": (7963896, "9f3e69f29075f991fd47774566865ef0e0e637cb5a35992c9919761b5b84b1de"),
    "bill_boerst": (6735096, "75610127d44e0b05b442154f80f89f993df235aecc6cad7070f11000d006c188"),
    "caro_davy": (5260536, "a5961b63a2e7a5cfd7edc383aa9042fb70fd14a9dee6310cdc633881a7f2449a"),
    "charles": (6194424, "299edc20182eeccfbf94e308626f259da4fbf339daa8d5905218f2b1774639b8"),
    "cosette": (6194424, "c4fdc15f5a3a20c44dd0064a37e87d15d25562936e8dbad7e07b9832015a545d"),
    "eponine": (6931704, "bda3b76a384ff355fe0350736387765946304ae8ca16e59f60ea3296a1c99cc6"),
    "estelle": (8258808, "ccebef7f51762c7fc08870f5ecf268e8713551ae2c9f7984ddaec0c1e1c77153"),
    "eve": (6538488, "ea9c2faf862a6c9d2cb61910fdf02842ae56940382cc8c1000fdb1b43269692b"),
    "fantine": (6538488, "51a8a4355d7f912d4959e4b1918314fda85ad47eba0a33a1d78a4a505d3465f5"),
    "george": (6243576, "0c1c6c57c55a98d81254b33728150c7776f40647fe95258d1a6c1a02780b5d02"),
    "giovanni": (4621552, "a5ee718157ec1c6fd9c1e66a7733c7e6337d474a74a7da756455d27717885c59"),
    "jane": (7374072, "37386227ca8ec5bf1b8e516c13d132ce5ff5437a304fe90129a1c62f41d9a008"),
    "javert": (6194424, "0ae88e03ca4e76a0e16cbf321a807428febda9d9e9bc0358c02e7f9c9e2c263b"),
    "jean": (6194424, "90be4b8f50bb4d2dbe27e3fb4e31417cf6a57928931f0a60426a1748821a3d12"),
    "juergen": (6243576, "e74d67b38339fc01118e3bbe2c90d6d40e601b161dbf7be906421956ba80a532"),
    "lola": (5948664, "34972e86b07b17272a8061460054a08119399cace9454979052b9e2d96664e8c"),
    "marius": (6194424, "04f84efcb77a0547ba582c058db496f7ff4920891d49d37b9950d128422582a8"),
    "mary": (6194424, "a8f2adf260cab966fe0a113d6b549d6efdeaa79de544ae0ff34b5b6a41445a59"),
    "michael": (7275768, "8937f724ac4719b9aa51ea0ba1f18f9de0af7a663ad6263558266c1a53c9722d"),
    "paul": (6980856, "ed7a019168f94dfe77009f1b0de59387abc6fbb0db954d38ce722ecb77da61aa"),
    "peter_yearsley": (3736816, "dd977a6e15591e347c9a23fa7cc09e35a65b462917f5eeb162baff6dc9e3f685"),
    "rafael": (6194424, "ac19f099f6cd839875a629c3e2e91e0dfc2c197acf2875db168d0ae244fb58bd"),
    "stuart_bell": (5260536, "5a49da7ca5df05d02587ec4a0981c0d318e045f68e24423c4203ce474d9b33dc"),
    "vera": (6735096, "4bf50ddd957b5d218b264fdcf18efbbc7384d12da3eca98ca19b9e8dd6976acc"),
}


@dataclass(frozen=True)
class File:
    path: str  # in the Hugging Face repository
    size: int
    sha256: str


@dataclass(frozen=True)
class Model:
    slug: str  # recipe name: audio-cpp-model-<slug>
    family: str  # audio.cpp --family
    title: str  # what it is, for the description
    source: str  # the original release on Hugging Face
    license_id: str  # SPDX expression for the whole file (weights + anything embedded)
    license_file: str  # the weights' licence, in recipes/_common/audio-cpp-model-licenses/
    copyright: str  # licensor, for NOTICE
    about: str  # one or two sentences, from audio.cpp's model spec
    files: tuple[File, ...]
    task: str = "tts"
    # audiocpp_cli arguments for the test (after --task/--family/--model/
    # --backend/--text/--out).  @SAMPLE_WAV@ and @SAMPLE_TEXT@ become the
    # audio-cpp package's reference recording and its transcript.
    test_args: tuple[str, ...] = ()
    test_text: str = "The quick brown fox jumps over the lazy dog."
    usage: str = ""
    extra_notes: tuple[tuple[str, str], ...] = field(default=())
    # The weights' own licence, when the file embeds third-party data under
    # other terms (license_id then covers all of it); default license_id.
    weights_license: str = ""
    # Third-party data embedded in the GGUF beside the weights, for NOTICE.
    embedded: str = ""
    # (text in audio-cpp-model-licenses/, name it installs as) for that data.
    extra_licenses: tuple[tuple[str, str], ...] = field(default=())

    @property
    def name(self) -> str:
        return f"audio-cpp-model-{self.slug}"

    @property
    def primary(self) -> File:
        return self.files[0]

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)


def _f(path: str, size: int, sha: str) -> File:
    return File(path, size, sha)


VOICE_REF = ("--voice-ref", "@SAMPLE_WAV@", "--reference-text", "@SAMPLE_TEXT@")



APACHE = ("Apache-2.0", "Apache-2.0.txt")
KOKORO_G2P_LICENSES = (("MIT-jieba.txt", "jieba-LICENSE"), ("MIT-pypinyin.txt", "pypinyin-LICENSE"))
MIT_RESEMBLE = ("MIT", "MIT-ResembleAI.txt")

MODELS = [
    Model(
        slug="kokoro-82m-q8-0",
        family="kokoro_tts",
        title="Kokoro 82M (q8_0)",
        source="hexgrad/Kokoro-82M",
        license_id="Apache-2.0 AND MIT", license_file=APACHE[1],
        weights_license="Apache-2.0",
        copyright="hexgrad",
        embedded=(
            "The GGUF also embeds Chinese and Japanese grapheme-to-phoneme tables "
            "(g2p/zh.json, g2p/ja.json) that audio.cpp's converter generates with "
            "misaki (Apache-2.0, as LICENSE), jieba (MIT, jieba-LICENSE) and "
            "pypinyin (MIT, pypinyin-LICENSE)."
        ),
        extra_licenses=KOKORO_G2P_LICENSES,
        about=(
            "82M parameters, 54 preset voices, American and British English, "
            "Spanish, French, Hindi, Italian, Brazilian Portuguese and Mandarin "
            "(Japanese needs the multilingual package); fast on a CPU."
        ),
        files=(_f("Kokoro-82M-GGUF/kokoro-82m-q8_0.gguf", 189550976, "9a4ca6176460cdc8c7845b804c0bbe85a4791ee3ffff568a3fdadbb708c63f47"),),
        test_args=("--language", "en-us", "--voice-id", "af_heart"),
        usage=(
            "audiocpp_cli --task tts --family kokoro_tts --model "
            "<prefix>/share/audio-cpp/models/Kokoro-82M-GGUF/kokoro-82m-q8_0.gguf "
            "--language en-us --voice-id af_heart --text \"Hello.\" --out hello.wav "
            "(voices: af_heart, bf_emma, ef_dora, ff_siwis, hf_alpha, if_sara, "
            "pf_dora, zf_xiaobei and 46 more)"
        ),
    ),
    Model(
        slug="kokoro-82m-multilingual-q8-0",
        family="kokoro_tts",
        title="Kokoro 82M with its multilingual resources (q8_0)",
        source="hexgrad/Kokoro-82M",
        license_id="Apache-2.0 AND MIT AND GPL-3.0-or-later AND BSD-3-Clause",
        license_file=APACHE[1],
        weights_license="Apache-2.0",
        copyright="hexgrad",
        embedded=(
            "The GGUF also embeds, as its g2p/versions.json records: eSpeak NG's "
            "compiled language data (espeak-ng-data, from espeakng-loader 0.2.4; "
            "GPL-3.0-or-later, espeak-ng-COPYING; source at "
            "https://github.com/espeak-ng/espeak-ng); the UniDic dictionary for "
            "MeCab (unidic 1.1.0; the UniDic Consortium offers it under the GPL, "
            "the LGPL or the BSD licence, and this package takes the BSD licence, "
            "unidic-LICENSE); and Chinese and Japanese grapheme-to-phoneme tables "
            "generated with misaki 0.9.4 (Apache-2.0, as LICENSE), jieba 0.42.1 "
            "(MIT, jieba-LICENSE) and pypinyin 0.55.0 (MIT, pypinyin-LICENSE).  "
            "The GGUF carries its own copies of the UniDic, misaki, pypinyin and "
            "unidic notices under licenses/."
        ),
        extra_licenses=KOKORO_G2P_LICENSES + (
            ("GPL-3.0.txt", "espeak-ng-COPYING"),
            ("BSD-3-Clause-UniDic.txt", "unidic-LICENSE"),
        ),
        about=(
            "The kokoro-82m-q8-0 model with eSpeak-ng data and UniDic embedded "
            "(converted with --embed-multilingual-resources), so Japanese works "
            "too; 54 preset voices in nine languages."
        ),
        files=(_f("Kokoro-82M-GGUF/kokoro-82m-multilingual-q8_0.gguf", 932617696, "c6864b5b66e94c83b94c45ad71f6cd1a445f25db19cfc0e59de28c694424ab18"),),
        test_args=("--language", "en-us", "--voice-id", "af_heart"),
        usage=(
            "audiocpp_cli --task tts --family kokoro_tts --model "
            "<prefix>/share/audio-cpp/models/Kokoro-82M-GGUF/kokoro-82m-multilingual-q8_0.gguf "
            "--language ja --voice-id jf_alpha --text <text> --out out.wav"
        ),
    ),
    Model(
        slug="pocket-tts-english-q8-0",
        family="pocket_tts",
        title="Kyutai PocketTTS English (q8_0)",
        source="kyutai/pocket-tts",
        license_id="CC-BY-4.0", license_file="CC-BY-4.0.txt",
        copyright="Kyutai",
        about=(
            "100M parameters, English, real-time on a CPU, with 26 preset voices "
            "and voice cloning from a short reference recording (--voice-ref)."
        ),
        files=(_f("PocketTTS-GGUF/english/pocket-tts-english-q8_0.gguf", 127867968, "3f71cf6a51f93c2f2e554e98970a3f49fb9a98d0c64bed5a815e65be3d2ff588"),)
        + tuple(_f(f"PocketTTS-GGUF/english/embeddings/{v}.safetensors", s, h) for v, (s, h) in sorted(POCKET_VOICES.items())),
        test_args=("--voice-id", "alba"),
        usage=(
            "audiocpp_cli --task tts --family pocket_tts --model "
            "<prefix>/share/audio-cpp/models/PocketTTS-GGUF/english/pocket-tts-english-q8_0.gguf "
            "--voice-id alba --text \"Hello.\" --out hello.wav (voices: the names in "
            "the embeddings directory beside it), or --voice-ref <wav> instead of "
            "--voice-id to clone a voice"
        ),
    ),
    Model(
        slug="supertonic-3-f16",
        family="supertonic",
        title="Supertone Supertonic 3 (f16)",
        source="Supertone/supertonic-3",
        license_id="OpenRAIL-M", license_file="OpenRAIL-M-Supertone.txt",
        copyright="Supertone Inc.",
        about=(
            "Fast on-device synthesis in 31 languages with preset voices (F1-F5, "
            "M1-M5).  The OpenRAIL-M licence's use restrictions (Attachment A) "
            "apply to the model and must be passed on."
        ),
        files=(_f("Supertonic-3-GGUF/supertonic-3-f16.gguf", 312785732, "7a44c47d1f387e4fb163e2eed9615b58470c77e26ac8b2b1a6be49dfb8670899"),),
        test_args=("--language", "en", "--voice-id", "M1"),
        usage=(
            "audiocpp_cli --task tts --family supertonic --model "
            "<prefix>/share/audio-cpp/models/Supertonic-3-GGUF/supertonic-3-f16.gguf "
            "--language en --voice-id M1 --text \"Hello.\" --out hello.wav"
        ),
    ),
    Model(
        slug="kitten-tts-mini-0-8",
        family="kitten_tts",
        title="KittenTTS Mini 0.8",
        source="KittenML/kitten-tts-mini-0.8",
        license_id=APACHE[0], license_file="Apache-2.0-KittenML.txt",
        copyright="KittenML",
        about="A small English model with eight preset voices, in its original weights' types; fast on a CPU.",
        files=(_f("KittenTTS-GGUF/kitten-tts-mini-0.8-orig.gguf", 302167648, "485a50101b6c16e98c842f231780789d54136ffb07a6cacb33dc0735103274d7"),),
        test_args=("--voice-id", "Leo"),
        usage=(
            "audiocpp_cli --task tts --family kitten_tts --model "
            "<prefix>/share/audio-cpp/models/KittenTTS-GGUF/kitten-tts-mini-0.8-orig.gguf "
            "--voice-id Leo --text \"Hello.\" --out hello.wav (voices: Bella, Jasper, "
            "Luna, Bruno, Rosie, Hugo, Kiki, Leo)"
        ),
    ),
    Model(
        slug="qwen3-tts-12hz-0-6b-base-q8-0",
        family="qwen3_tts",
        title="Qwen3-TTS 12Hz 0.6B Base (q8_0)",
        source="Qwen/Qwen3-TTS-12Hz-0.6B-Base",
        license_id=APACHE[0], license_file=APACHE[1],
        copyright="Alibaba Cloud (Qwen team)",
        about=(
            "Voice cloning from a 3-second reference recording and its transcript "
            "in 10 languages (Chinese, English, Japanese, Korean, German, French, "
            "Russian, Portuguese, Spanish, Italian)."
        ),
        files=(_f("Qwen3-TTS-12Hz-0.6B-Base-GGUF/qwen3-tts-12hz-0.6b-base-q8_0.gguf", 1991217728, "c7d0e6c9485a25ae1f6a4c0796f0023230a0051c44cbd2bd05d73770f2cce637"),),
        task="clon",
        test_args=VOICE_REF,
        usage=(
            "audiocpp_cli --task clon --family qwen3_tts --model "
            "<prefix>/share/audio-cpp/models/Qwen3-TTS-12Hz-0.6B-Base-GGUF/qwen3-tts-12hz-0.6b-base-q8_0.gguf "
            "--voice-ref <reference.wav> --reference-text <its transcript> --text "
            "\"Hello.\" --out hello.wav"
        ),
    ),
    Model(
        slug="qwen3-tts-12hz-1-7b-base-q8-0",
        family="qwen3_tts",
        title="Qwen3-TTS 12Hz 1.7B Base (q8_0)",
        source="Qwen/Qwen3-TTS-12Hz-1.7B-Base",
        license_id=APACHE[0], license_file=APACHE[1],
        copyright="Alibaba Cloud (Qwen team)",
        about=(
            "The larger Base model: voice cloning from a 3-second reference "
            "recording and its transcript in 10 languages."
        ),
        files=(_f("Qwen3-TTS-12Hz-1.7B-Base-GGUF/qwen3-tts-12hz-1.7b-base-q8_0_v2.gguf", 2695186240, "92641a8022d521efd79a5db45e952589b3f2b781680f9abfcf26f075d37b86c6"),),
        task="clon",
        test_args=VOICE_REF,
        usage=(
            "audiocpp_cli --task clon --family qwen3_tts --model "
            "<prefix>/share/audio-cpp/models/Qwen3-TTS-12Hz-1.7B-Base-GGUF/qwen3-tts-12hz-1.7b-base-q8_0_v2.gguf "
            "--voice-ref <reference.wav> --reference-text <its transcript> --text "
            "\"Hello.\" --out hello.wav"
        ),
    ),
    Model(
        slug="qwen3-tts-12hz-1-7b-customvoice-q8-0",
        family="qwen3_tts",
        title="Qwen3-TTS 12Hz 1.7B CustomVoice (q8_0)",
        source="Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
        license_id=APACHE[0], license_file=APACHE[1],
        copyright="Alibaba Cloud (Qwen team)",
        about=(
            "Nine preset speakers whose delivery follows a spoken-style "
            "instruction (--instruct), in 10 languages."
        ),
        files=(_f("Qwen3-TTS-12Hz-1.7B-CustomVoice-GGUF/qwen3-tts-12hz-1.7b-customvoice-q8_0.gguf", 2817055200, "c8ac3f94b6e73f137c0e7ecc9270bc8faec7a476ff799b87e48844d1d0987ac3"),),
        test_args=("--speaker", "Vivian"),
        usage=(
            "audiocpp_cli --task tts --family qwen3_tts --model "
            "<prefix>/share/audio-cpp/models/Qwen3-TTS-12Hz-1.7B-CustomVoice-GGUF/qwen3-tts-12hz-1.7b-customvoice-q8_0.gguf "
            "--speaker Vivian --instruct \"Very happy.\" --text \"Hello.\" --out hello.wav"
        ),
    ),
    Model(
        slug="qwen3-tts-12hz-1-7b-voicedesign-q8-0",
        family="qwen3_tts",
        title="Qwen3-TTS 12Hz 1.7B VoiceDesign (q8_0)",
        source="Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        license_id=APACHE[0], license_file=APACHE[1],
        copyright="Alibaba Cloud (Qwen team)",
        about="Makes a new voice from a text description of it (--instruct), in 10 languages.",
        files=(_f("Qwen3-TTS-12Hz-1.7B-VoiceDesign-GGUF/qwen3-tts-12hz-1.7b-voicedesign-q8_0.gguf", 2817000064, "b86e03d1d2077bbaed157ab7a7fc646c3e309e69afa52c5e1c86b622b4715057"),),
        task="vdes",
        test_args=("--instruct", "A warm adult narrator"),
        usage=(
            "audiocpp_cli --task vdes --family qwen3_tts --model "
            "<prefix>/share/audio-cpp/models/Qwen3-TTS-12Hz-1.7B-VoiceDesign-GGUF/qwen3-tts-12hz-1.7b-voicedesign-q8_0.gguf "
            "--instruct \"A warm adult narrator\" --text \"Hello.\" --out hello.wav"
        ),
    ),
    Model(
        slug="chatterbox-q8-0",
        family="chatterbox",
        title="Resemble AI Chatterbox (q8_0)",
        source="ResembleAI/chatterbox",
        license_id=MIT_RESEMBLE[0], license_file=MIT_RESEMBLE[1],
        copyright="Copyright (c) 2025 Resemble AI",
        about=(
            "Expressive speech with emotion-exaggeration control, zero-shot voice "
            "cloning from a reference recording, voice conversion, and a "
            "multilingual path for 21 languages."
        ),
        files=(_f("Chatterbox-GGUF/chatterbox-q8_0.gguf", 2088399204, "45d71d8d248ba831014813bbbbba74c7d786dd9447c02090fe05c44344f69453"),),
        task="clon",
        test_args=("--voice-ref", "@SAMPLE_WAV@"),
        usage=(
            "audiocpp_cli --task clon --family chatterbox --model "
            "<prefix>/share/audio-cpp/models/Chatterbox-GGUF/chatterbox-q8_0.gguf "
            "--voice-ref <reference.wav> --text \"Hello.\" --out hello.wav"
        ),
    ),
    Model(
        slug="chatterbox-turbo-q8-0",
        family="chatterbox_turbo",
        title="Resemble AI Chatterbox Turbo (q8_0)",
        source="ResembleAI/chatterbox-turbo",
        license_id=MIT_RESEMBLE[0], license_file=MIT_RESEMBLE[1],
        copyright="Copyright (c) 2025 Resemble AI",
        about="The distilled 350M Chatterbox: fast English synthesis with a built-in voice.",
        files=(_f("Chatterbox-Turbo-GGUF/chatterbox-turbo-q8_0.gguf", 699102368, "acf02bed2b9ac94e271a01f556526818161a28009120f2337b9e8e10035c42b6"),),
        usage=(
            "audiocpp_cli --task tts --family chatterbox_turbo --model "
            "<prefix>/share/audio-cpp/models/Chatterbox-Turbo-GGUF/chatterbox-turbo-q8_0.gguf "
            "--text \"Hello.\" --out hello.wav"
        ),
    ),
    Model(
        slug="voxcpm2-q8-0",
        family="voxcpm2",
        title="OpenBMB VoxCPM2 (q8_0)",
        source="openbmb/VoxCPM2",
        license_id=APACHE[0], license_file=APACHE[1],
        copyright="OpenBMB",
        about=(
            "Tokenizer-free synthesis at 48 kHz in 30 languages and 9 Chinese "
            "dialects, with voice design from a description, voice cloning from a "
            "short reference and style guidance."
        ),
        files=(_f("VoxCPM2-GGUF/voxcpm2-q8_0.gguf", 2955007488, "8df1faf274e1bdeedef1fd9ddd6aba6632536f66f2e080991d2352af35ceef72"),),
        usage=(
            "audiocpp_cli --task tts --family voxcpm2 --model "
            "<prefix>/share/audio-cpp/models/VoxCPM2-GGUF/voxcpm2-q8_0.gguf "
            "--text \"Hello.\" --out hello.wav (--task clon with --voice-ref to clone)"
        ),
    ),
    Model(
        slug="cosyvoice3-q8-0",
        family="cosyvoice3",
        title="Fun-CosyVoice3 0.5B (q8_0)",
        source="FunAudioLLM/Fun-CosyVoice3-0.5B-2512",
        license_id=APACHE[0], license_file=APACHE[1],
        copyright="Alibaba Tongyi Lab (FunAudioLLM)",
        about=(
            "Voice cloning from a reference recording and speech-to-speech voice "
            "conversion in Chinese (and Cantonese), English, Japanese, Korean, "
            "German, Spanish, French, Italian and Russian."
        ),
        files=(_f("CosyVoice3-GGUF/cosyvoice3-q8_0.gguf", 2257658336, "d13bd731ead92d6d514d5749d9b59ea1b3ae735569fa46978250caaf5c983133"),),
        task="clon",
        test_args=VOICE_REF,
        usage=(
            "audiocpp_cli --task clon --family cosyvoice3 --model "
            "<prefix>/share/audio-cpp/models/CosyVoice3-GGUF/cosyvoice3-q8_0.gguf "
            "--voice-ref <reference.wav> --reference-text <its transcript> --text "
            "\"Hello.\" --out hello.wav"
        ),
    ),
    Model(
        slug="vibevoice-1-5b-q8-0",
        family="vibevoice",
        title="Microsoft VibeVoice 1.5B (q8_0)",
        source="microsoft/VibeVoice-1.5B",
        license_id="MIT", license_file="MIT-Microsoft.txt",
        copyright="Copyright (c) 2025 Microsoft",
        about=(
            "Long-form conversational speech, such as podcasts, up to 90 minutes "
            "with as many as four speakers, in English and Chinese; each speaker's "
            "voice comes from a reference recording."
        ),
        files=(_f("VibeVoice-1.5B-GGUF/vibevoice-1.5b-q8_0.gguf", 3224706114, "e9ca80a31ffe7e4726fcad9798ba10ba1e514d89174fd48ea548d21022e0e6f8"),),
        test_args=("--request-option", "voice_samples=@SAMPLE_WAV@"),
        test_text="Speaker 1: The quick brown fox jumps over the lazy dog.",
        usage=(
            "audiocpp_cli --task tts --family vibevoice --model "
            "<prefix>/share/audio-cpp/models/VibeVoice-1.5B-GGUF/vibevoice-1.5b-q8_0.gguf "
            "--text \"Speaker 1: Hello. Speaker 2: Hi.\" --request-option "
            "voice_samples=<speaker1.wav>,<speaker2.wav> --out talk.wav"
        ),
    ),
]


def gib(n: int) -> str:
    m = n / 2**20
    return f"{m / 1024:.2f} GiB" if m >= 1024 else f"{m:.0f} MiB"


def description(m: Model) -> str:
    where = (
        f"Installs share/audio-cpp/models/{m.primary.path}"
        + (f" and its {len(m.files) - 1} preset-voice embeddings" if len(m.files) > 1 else "")
        + f" ({gib(m.size)}), huggingface.co/{HF_REPO} at commit {HF_COMMIT[:8]}, "
        f"converted from huggingface.co/{m.source}."
    )
    return (
        f"{m.title} text-to-speech model in GGUF format for audio.cpp (package "
        f"audio-cpp, --family {m.family}).  {m.about}  Licensed {m.license_id}.  {where}"
    )


def _wrap(text: str, indent: str, width: int = 79) -> list[str]:
    out, line = [], ""
    for word in text.split():
        cand = f"{line} {word}" if line else word
        if len(indent) + len(cand) > width and line:
            out.append(indent + line)
            line = word
        else:
            line = cand
    if line:
        out.append(indent + line)
    return out


def recipe_yaml(m: Model) -> str:
    p = m.primary
    url = f"https://huggingface.co/{HF_REPO}/resolve/{HF_COMMIT}/{p.path}"
    usage = m.usage or (
        f"audiocpp_cli --task {m.task} --family {m.family} --model "
        f"<prefix>/share/audio-cpp/models/{p.path} --text \"Hello.\" --out hello.wav"
    )
    files = [f"    - share/audio-cpp/models/{p.path}"]
    if len(m.files) > 1:
        files.append(f"    - share/audio-cpp/models/{p.path.rsplit('/', 1)[0]}/embeddings/")
    lines = [
        f"# Generated by {GENERATOR}: edit that and re-run it, not this file.",
        "schema_version: 1",
        "",
        "recipe:",
        f"  name: {m.name}",
        f'  upstream_version: "{HF_DATE.replace("-", ".")}"',
        "  cvc_revision: 1",
        '  maintainer: "cvcpkg group"',
        '  maintainer_email: "info@cvcpkg.org"',
        '  maintainer_url: "https://cvcpkg.org"',
        f"  homepage: https://huggingface.co/{m.source}",
        f"  # The licence of the release it was converted from (huggingface.co/{m.source};",
        "  # audio.cpp's docs/model_licenses.md), and of any data the GGUF embeds",
        "  # beside the weights (NOTICE); share/licenses/<name> has the texts.",
        f"  license: {m.license_id}",
        "  tags: [data, audio, speech, tts, ml, models]",
        "  description: >-",
        *_wrap(description(m), "    "),
        "",
        "source:",
        "  # The model file, pinned to a Hugging Face commit and its sha256; the",
        "  # build script downloads it and any other files model.txt lists",
        "  # (recipes/_common/audio-cpp-model.sh).",
        "  type: prebuilt",
        f"  url: {url}",
        f'  sha256: "{p.sha256}"',
        "",
        "patches: []",
        "",
        "depends:",
        "  # audio-cpp is only for test.sh, which synthesizes a sentence with the",
        "  # model.  Noarch jobs build on the fleet's linux/x86_64 reference",
        "  # builder (platform.noarch_build_target).",
        "  build:",
        "    - name: audio-cpp",
        '      version: "^0.9.8"',
        "  runtime: []",
        "  host_tools: []",
        "",
        "build:",
        "  build_type_independent: true",
        "  matrix:",
        "    - platform: any",
        "      script: build.sh",
        "",
        "package:",
        "  files:",
        *files,
        f"    - share/licenses/{m.name}/",
        "",
        "test:",
        "  script: test.sh",
        "",
        "notes:",
        '  - title: "Using the model"',
        "    description: >-",
        *_wrap(f"With the audio-cpp (or audio-cpp-cuda) package: {usage}.", "      "),
    ]
    for title, text in m.extra_notes:
        lines += [f'  - title: "{title}"', "    description: >-", *_wrap(text, "      ")]
    lines.append("")
    return "\n".join(lines)


def model_txt(m: Model) -> str:
    out = [
        f"# Generated by {GENERATOR}: edit that and re-run it, not this file.",
        "# Read by recipes/_common/audio-cpp-model.sh: one key and value per line;",
        "# 'arg' lines are test.sh's audiocpp_cli arguments, one per line.",
        f"repo {HF_REPO}",
        f"commit {HF_COMMIT}",
        f"license {m.license_file}",
        *(f"extra_license {src} {dest}" for src, dest in m.extra_licenses),
        f"family {m.family}",
        f"task {m.task}",
        f"text {m.test_text}",
    ]
    out += [f"arg {a}" for a in m.test_args]
    out += [f"file {f.sha256} {f.size} {f.path}" for f in m.files]
    return "\n".join(out) + "\n"


def notice(m: Model) -> str:
    lines = [
        f"{m.title}",
        "",
        f"Model weights: huggingface.co/{m.source}, {m.copyright},",
        f"released under {m.weights_license or m.license_id} (LICENSE beside this file).",
        "",
        f"Converted to GGUF by the audio.cpp project (huggingface.co/{HF_REPO},",
        f"commit {HF_COMMIT}).  The cvcpkg package ships the converted",
        "files unchanged.",
        "",
    ]
    if m.embedded:
        lines += [*(ln.lstrip() for ln in _wrap(m.embedded, "", 76)), ""]
    return "\n".join(lines)


def script(kind: str) -> str:
    fn = "acm_build" if kind == "build" else "acm_test"
    return (
        "#!/usr/bin/env bash\n"
        f"# Generated by {GENERATOR}: edit that and re-run it, not this file.\n"
        "# The work is in recipes/_common/audio-cpp-model.sh.\n"
        "set -euo pipefail\n"
        "# shellcheck source=/dev/null\n"
        'source "$(cd "$(dirname "$0")" && pwd)/../_common/audio-cpp-model.sh"\n'
        f"{fn}\n"
    )


def expected() -> dict[Path, str]:
    files: dict[Path, str] = {}
    for m in MODELS:
        d = RECIPES / m.name
        files[d / "recipe.yaml"] = recipe_yaml(m)
        files[d / "model.txt"] = model_txt(m)
        files[d / "NOTICE"] = notice(m)
        files[d / "build.sh"] = script("build")
        files[d / "test.sh"] = script("test")
    return files


def verify_hf() -> int:
    url = f"https://huggingface.co/api/models/{HF_REPO}/tree/{HF_COMMIT}"
    bad = 0
    listing: dict[str, dict] = {}
    for d in sorted({f.path.rsplit("/", 1)[0] for m in MODELS for f in m.files}):
        req = urllib.request.Request(f"{url}/{d}", headers={"User-Agent": "cvcpkg-recipe-tool"})
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 (fixed https host)
            for e in json.load(resp):
                if e.get("type") == "file":
                    listing[e["path"]] = e
    for m in MODELS:
        for f in m.files:
            e = listing.get(f.path)
            lfs = (e or {}).get("lfs") or {}
            if not e or lfs.get("oid") != f.sha256 or lfs.get("size") != f.size:
                print(f"MISMATCH {HF_REPO}@{HF_COMMIT[:8]} {f.path}: table {f.size} {f.sha256}, hub {lfs}")
                bad += 1
    print("Hugging Face listing matches the table." if not bad else f"{bad} mismatch(es)")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="fail if a generated file is missing or stale")
    ap.add_argument("--verify-hf", action="store_true", help="compare the table with the Hugging Face API")
    a = ap.parse_args()
    if a.verify_hf:
        return verify_hf()
    lic_dir = RECIPES / "_common" / "audio-cpp-model-licenses"
    needed = {m.license_file for m in MODELS} | {src for m in MODELS for src, _ in m.extra_licenses}
    missing = sorted(needed - {f.name for f in lic_dir.iterdir()})
    if missing:
        print(f"no licence text in {lic_dir.relative_to(ROOT).as_posix()}: {', '.join(missing)}")
        return 1
    stale = []
    for path, text in expected().items():
        cur = path.read_text(encoding="utf-8") if path.is_file() else None
        if cur == text:
            continue
        if a.check:
            stale.append(path)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        if path.suffix == ".sh":
            path.chmod(0o755)
        print(f"wrote {path.relative_to(ROOT).as_posix()}")
    if stale:
        for p in stale:
            print(f"stale: {p.relative_to(ROOT).as_posix()}")
        print(f"run: python {GENERATOR}")
        return 1
    total = sum(m.size for m in MODELS)
    print(f"{len(MODELS)} recipes, {total / 2**30:.2f} GiB of model files")
    return 0


if __name__ == "__main__":
    sys.exit(main())

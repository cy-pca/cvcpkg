#!/usr/bin/env python3
"""Generate the whisper.cpp model recipes (recipes/whisper-cpp-model-*,
recipes/whisper-cpp-vad-silero-*) from the table below.

Each recipe ships one ggml model file from Hugging Face as
share/whisper-cpp/models/<file>, the name upstream gives it.  The table pins
each file to a repository commit, its size and its sha256 (the LFS object id
Hugging Face lists); the shared build/test logic is
recipes/_common/whisper-cpp-model.sh.  Edit the table or the templates here,
never the generated files, then run:

    python scripts/whisper_cpp_models.py            # write the recipes
    python scripts/whisper_cpp_models.py --check    # fail if they are stale
    python scripts/whisper_cpp_models.py --verify-hf
        # compare the table with the Hugging Face API (network)

Sources (the models whisper.cpp's own download scripts fetch,
models/download-ggml-model.sh and models/download-vad-model.sh, plus the
four English-only q8_0 files the same repository holds):

* huggingface.co/ggerganov/whisper.cpp: OpenAI's Whisper models converted to
  ggml, f16 and quantized (MIT, as OpenAI releases Whisper's weights).
* huggingface.co/akashmjn/tinydiarize-whisper.cpp: small.en fine-tuned by
  tinydiarize to mark speaker turns (whisper-cli -tdrz) (MIT).
* huggingface.co/ggml-org/whisper-vad: Silero VAD converted to ggml (MIT).
* huggingface.co/ggml-org/parakeet-GGUF: NVIDIA's Parakeet TDT 0.6B v3
  converted to ggml for parakeet-cli (whisper.cpp 1.9.6+).  The weights are
  NVIDIA's, under CC BY 4.0; the conversion's model card says MIT, which can
  cover the conversion at most.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECIPES = ROOT / "recipes"
GENERATOR = "scripts/whisper_cpp_models.py"


@dataclass(frozen=True)
class Repo:
    hf: str
    commit: str
    date: str  # the commit's date, used as upstream_version for Whisper models


REPOS = {
    "gg": Repo("ggerganov/whisper.cpp", "5359861c739e955e79d9a303bcbc70fb988958b1", "2024-10-29"),
    "td": Repo("akashmjn/tinydiarize-whisper.cpp", "d44ba793fc67e509623a88a409723311fa677744", "2023-06-19"),
    "vad": Repo("ggml-org/whisper-vad", "9ffd54a1e1ee413ddf265af9913beaf518d1639b", "2025-11-17"),
    "pk": Repo("ggml-org/parakeet-GGUF", "35156454d1a39de06863303dd209fd2bed6ee079", "2026-06-16"),
}

# (repo key, file, size in bytes, sha256)
MODELS = [
    ("gg", "ggml-tiny.bin", 77691713, "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21"),
    ("gg", "ggml-tiny-q5_1.bin", 32152673, "818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7"),
    ("gg", "ggml-tiny-q8_0.bin", 43537433, "c2085835d3f50733e2ff6e4b41ae8a2b8d8110461e18821b09a15c40c42d1cca"),
    ("gg", "ggml-tiny.en.bin", 77704715, "921e4cf8686fdd993dcd081a5da5b6c365bfde1162e72b08d75ac75289920b1f"),
    ("gg", "ggml-tiny.en-q5_1.bin", 32166155, "c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b"),
    ("gg", "ggml-tiny.en-q8_0.bin", 43550795, "5bc2b3860aa151a4c6e7bb095e1fcce7cf12c7b020ca08dcec0c6d018bb7dd94"),
    ("gg", "ggml-base.bin", 147951465, "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe"),
    ("gg", "ggml-base-q5_1.bin", 59707625, "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"),
    ("gg", "ggml-base-q8_0.bin", 81768585, "c577b9a86e7e048a0b7eada054f4dd79a56bbfa911fbdacf900ac5b567cbb7d9"),
    ("gg", "ggml-base.en.bin", 147964211, "a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002"),
    ("gg", "ggml-base.en-q5_1.bin", 59721011, "4baf70dd0d7c4247ba2b81fafd9c01005ac77c2f9ef064e00dcf195d0e2fdd2f"),
    ("gg", "ggml-base.en-q8_0.bin", 81781811, "a4d4a0768075e13cfd7e19df3ae2dbc4a68d37d36a7dad45e8410c9a34f8c87e"),
    ("gg", "ggml-small.bin", 487601967, "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"),
    ("gg", "ggml-small-q5_1.bin", 190085487, "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"),
    ("gg", "ggml-small-q8_0.bin", 264464607, "49c8fb02b65e6049d5fa6c04f81f53b867b5ec9540406812c643f177317f779f"),
    ("gg", "ggml-small.en.bin", 487614201, "c6138d6d58ecc8322097e0f987c32f1be8bb0a18532a3f88f734d1bbf9c41e5d"),
    ("gg", "ggml-small.en-q5_1.bin", 190098681, "bfdff4894dcb76bbf647d56263ea2a96645423f1669176f4844a1bf8e478ad30"),
    ("gg", "ggml-small.en-q8_0.bin", 264477561, "67a179f608ea6114bd3fdb9060e762b588a3fb3bd00c4387971be4d177958067"),
    ("td", "ggml-small.en-tdrz.bin", 487614184, "ceac3ec06d1d98ef71aec665283564631055fd6129b79d8e1be4f9cc33cc54b4"),
    ("gg", "ggml-medium.bin", 1533763059, "6c14d5adee5f86394037b4e4e8b59f1673b6cee10e3cf0b11bbdbee79c156208"),
    ("gg", "ggml-medium-q5_0.bin", 539212467, "19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f"),
    ("gg", "ggml-medium-q8_0.bin", 823369779, "42a1ffcbe4167d224232443396968db4d02d4e8e87e213d3ee2e03095dea6502"),
    ("gg", "ggml-medium.en.bin", 1533774781, "cc37e93478338ec7700281a7ac30a10128929eb8f427dda2e865faa8f6da4356"),
    ("gg", "ggml-medium.en-q5_0.bin", 539225533, "76733e26ad8fe1c7a5bf7531a9d41917b2adc0f20f2e4f5531688a8c6cd88eb0"),
    ("gg", "ggml-medium.en-q8_0.bin", 823382461, "43fa2cd084de5a04399a896a9a7a786064e221365c01700cea4666005218f11c"),
    ("gg", "ggml-large-v1.bin", 3094623691, "7d99f41a10525d0206bddadd86760181fa920438b6b33237e3118ff6c83bb53d"),
    ("gg", "ggml-large-v2.bin", 3094623691, "9a423fe4d40c82774b6af34115b8b935f34152246eb19e80e376071d3f999487"),
    ("gg", "ggml-large-v2-q5_0.bin", 1080732091, "3a214837221e4530dbc1fe8d734f302af393eb30bd0ed046042ebf4baf70f6f2"),
    ("gg", "ggml-large-v2-q8_0.bin", 1656129691, "fef54e6d898246a65c8285bfa83bd1807e27fadf54d5d4e81754c47634737e8c"),
    ("gg", "ggml-large-v3.bin", 3095033483, "64d182b440b98d5203c4f9bd541544d84c605196c4f7b845dfa11fb23594d1e2"),
    ("gg", "ggml-large-v3-q5_0.bin", 1081140203, "d75795ecff3f83b5faa89d1900604ad8c780abd5739fae406de19f23ecd98ad1"),
    ("gg", "ggml-large-v3-turbo.bin", 1624555275, "1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69"),
    ("gg", "ggml-large-v3-turbo-q5_0.bin", 574041195, "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"),
    ("gg", "ggml-large-v3-turbo-q8_0.bin", 874188075, "317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1"),
    ("vad", "ggml-silero-v5.1.2.bin", 885098, "29940d98d42b91fbd05ce489f3ecf7c72f0a42f027e4875919a28fb4c04ea2cf"),
    ("vad", "ggml-silero-v6.2.0.bin", 885098, "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987"),
    ("pk", "ggml-parakeet-tdt-0.6b-v3-f32.bin", 2508463079, "b17956ca991a7f084c978a8a9d4c9785864260b6dd9b72f884344759d913ae7f"),
    ("pk", "ggml-parakeet-tdt-0.6b-v3-f16.bin", 1255897319, "833bffc9513b2cae867ee9e51633cfd11e4d51aaa5597c8ac02159385a2b426f"),
    ("pk", "ggml-parakeet-tdt-0.6b-v3-q8_0.bin", 668757119, "4d64e9e96c2792186d072fde0034df0ad670cf680a2f53069052ead827fd600e"),
    ("pk", "ggml-parakeet-tdt-0.6b-v3-q4_k.bin", 415611879, "8b205b8b39c6535e153de6fb11c51db46125d45c4f16ba496fe41a0fe71b885e"),
    ("pk", "ggml-parakeet-tdt-0.6b-v3-q4_0.bin", 355615679, "aa7fe2f5fb47d863ca23e8b1d490632d63a2599f515268b6d6bd656158dad45e"),
]

PARAKEET_QUANT = {
    "f32": "32-bit float weights, as converted from NVIDIA's NeMo checkpoint",
    "f16": "16-bit float weights",
    "q8_0": "quantized to 8 bits (q8_0)",
    "q4_k": "quantized to 4 bits (q4_K)",
    "q4_0": "quantized to 4 bits (q4_0)",
}

SIZES = {
    "tiny": "39M parameters",
    "base": "74M parameters",
    "small": "244M parameters",
    "medium": "769M parameters",
    "large-v1": "1550M parameters, the first large release",
    "large-v2": "1550M parameters, large-v1 trained longer",
    "large-v3": "1550M parameters, 128 mel bins, trained on more data",
    "large-v3-turbo": "809M parameters: large-v3 with 4 decoder layers instead of 32, much faster",
}

QUANT = {
    "": "16-bit float weights, as converted from OpenAI's checkpoint",
    "q5_0": "quantized to 5 bits (q5_0)",
    "q5_1": "quantized to 5 bits (q5_1)",
    "q8_0": "quantized to 8 bits (q8_0)",
}


@dataclass(frozen=True)
class Model:
    repo: str
    file: str
    size: int
    sha256: str

    @property
    def stem(self) -> str:  # tiny.en-q5_1
        return self.file.removeprefix("ggml-").removesuffix(".bin")

    @property
    def is_vad(self) -> bool:
        return self.file.startswith("ggml-silero-")

    @property
    def is_parakeet(self) -> bool:
        return self.file.startswith("ggml-parakeet-")

    @property
    def name(self) -> str:
        slug = self.stem.replace(".", "-").replace("_", "-")
        return f"whisper-cpp-vad-{slug}" if self.is_vad else f"whisper-cpp-model-{slug}"

    @property
    def url(self) -> str:
        r = REPOS[self.repo]
        return f"https://huggingface.co/{r.hf}/resolve/{r.commit}/{self.file}"

    @property
    def version(self) -> str:
        if self.is_vad:  # ggml-silero-v6.2.0.bin -> 6.2.0
            return self.stem.removeprefix("silero-v")
        return REPOS[self.repo].date.replace("-", ".")

    def mib(self) -> str:
        m = self.size / 2**20
        return f"{m:.1f} MiB" if m < 10 else f"{m:.0f} MiB"


def _parse(stem: str) -> tuple[str, bool, str]:
    """tiny.en-q5_1 -> ("tiny", True, "q5_1"); large-v3-turbo -> ("large-v3-turbo", False, "")."""
    base, sep, rest = stem.partition(".en")
    english = bool(sep)
    if english:
        quant = rest.removeprefix("-")
    else:
        quant = ""
        for q in ("q5_0", "q5_1", "q8_0"):
            if base.endswith("-" + q):
                base, quant = base[: -len(q) - 1], q
    return base, english, quant


def description(m: Model) -> str:
    r = REPOS[m.repo]
    where = (
        f"Installs share/whisper-cpp/models/{m.file} ({m.mib()}), "
        f"huggingface.co/{r.hf} at commit {r.commit[:8]}."
    )
    if m.is_vad:
        v = m.version
        return (
            f"Silero VAD v{v} voice-activity-detection model in ggml format, for "
            f"whisper.cpp (package whisper-cpp): whisper-cli --vad --vad-model <file> "
            f"transcribes only the stretches with speech, and "
            f"whisper-vad-speech-segments lists them.  {where}"
        )
    if m.is_parakeet:  # parakeet-tdt-0.6b-v3-q8_0 -> q8_0
        quant = m.stem.removeprefix("parakeet-tdt-0.6b-v3-")
        return (
            "NVIDIA Parakeet TDT 0.6B v3 speech-recognition model (600M "
            "parameters; transcribes 25 European languages, detecting the "
            "language itself, with punctuation and capitals) in ggml format, "
            f"{PARAKEET_QUANT[quant]}, for parakeet-cli and libparakeet (package "
            f"whisper-cpp 1.9.6 or newer).  Licensed CC BY 4.0 by NVIDIA.  {where}"
        )
    base, english, quant = _parse(m.stem)
    if quant == "tdrz":
        return (
            "OpenAI Whisper small.en fine-tuned by the tinydiarize project to "
            "mark speaker turns, in ggml format, for whisper.cpp (package "
            "whisper-cpp): whisper-cli -tdrz writes [SPEAKER_TURN] where the "
            f"speaker changes.  English only.  {where}"
        )
    if english:
        lang = "English only"
    elif base == "large-v3-turbo":
        lang = "multilingual; not trained for translation (OpenAI's note on turbo)"
    else:
        lang = "multilingual, and translates to English (whisper-cli -tr)"
    return (
        f"OpenAI Whisper {base}{'.en' if english else ''} speech-recognition model "
        f"({SIZES[base]}) in ggml format, {QUANT[quant]}, for whisper.cpp (package "
        f"whisper-cpp).  {lang[0].upper() + lang[1:]}.  {where}"
    )


def recipe_yaml(m: Model) -> str:
    r = REPOS[m.repo]
    tags = "[data, audio, speech, ml, models]"
    if m.is_vad:
        lic_note = "  # Silero VAD is MIT (Silero Team); the ggml conversion's model card says MIT."
        license_id = "MIT"
        usage = (
            f"whisper-cli -m <whisper model> -f <audio> --vad --vad-model "
            f"<prefix>/share/whisper-cpp/models/{m.file}"
        )
    elif m.is_parakeet:
        lic_note = (
            "  # NVIDIA releases parakeet-tdt-0.6b-v3 under CC BY 4.0\n"
            "  # (huggingface.co/nvidia/parakeet-tdt-0.6b-v3).  The conversion's model\n"
            f"  # card (huggingface.co/{r.hf}) says MIT, which can cover the\n"
            "  # conversion at most; the weights stay CC BY 4.0, and the LICENSE this\n"
            "  # package installs gives the attribution that licence asks for."
        )
        license_id = "CC-BY-4.0"
        usage = f"parakeet-cli -m <prefix>/share/whisper-cpp/models/{m.file} -f <audio>"
    else:
        lic_note = (
            "  # OpenAI releases Whisper's code and weights under MIT; the model card of\n"
            f"  # huggingface.co/{r.hf} says MIT too."
        )
        license_id = "MIT"
        usage = f"whisper-cli -m <prefix>/share/whisper-cpp/models/{m.file} -f <audio>" + (
            " -tdrz" if m.stem.endswith("-tdrz") else ""
        )
    # parakeet-cli is new in whisper.cpp 1.9.6.
    engine_version = "^1.9.6" if m.is_parakeet else "^1.9"
    desc = description(m)
    lines = [
        f"# Generated by {GENERATOR}: edit that and re-run it, not this file.",
        "schema_version: 1",
        "",
        "recipe:",
        f"  name: {m.name}",
        f'  upstream_version: "{m.version}"',
        "  cvc_revision: 1",
        '  maintainer: "cvcpkg group"',
        '  maintainer_email: "info@cvcpkg.org"',
        '  maintainer_url: "https://cvcpkg.org"',
        f"  homepage: https://huggingface.co/{r.hf}",
        lic_note,
        f"  license: {license_id}",
        f"  tags: {tags}",
        "  description: >-",
        *_wrap(desc, "    "),
        "",
        "source:",
        "  # One file, pinned to a Hugging Face commit and its sha256; the build",
        "  # script downloads it (recipes/_common/whisper-cpp-model.sh reads these",
        "  # two keys).",
        "  type: prebuilt",
        f"  url: {m.url}",
        f'  sha256: "{m.sha256}"',
        "",
        "patches: []",
        "",
        "depends:",
        "  # whisper-cpp is only for test.sh, which runs the model on upstream's",
        "  # sample recording.  Noarch jobs build on the fleet's linux/x86_64",
        "  # reference builder (platform.noarch_build_target).",
        "  build:",
        "    - name: whisper-cpp",
        f'      version: "{engine_version}"',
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
        f"    - share/whisper-cpp/models/{m.file}",
        f"    - share/licenses/{m.name}/",
        "",
        "test:",
        "  script: test.sh",
        "",
        "notes:",
        '  - title: "Using the model"',
        "    description: >-",
        *_wrap(f"With the whisper-cpp (or whisper-cpp-cuda) package: {usage}.", "      "),
        "",
    ]
    return "\n".join(lines)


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


def script(kind: str) -> str:
    fn = "wcm_build" if kind == "build" else "wcm_test"
    return (
        "#!/usr/bin/env bash\n"
        f"# Generated by {GENERATOR}: edit that and re-run it, not this file.\n"
        "# The work is in recipes/_common/whisper-cpp-model.sh.\n"
        "set -euo pipefail\n"
        '# shellcheck source=/dev/null\n'
        'source "$(cd "$(dirname "$0")" && pwd)/../_common/whisper-cpp-model.sh"\n'
        f"{fn}\n"
    )


def expected() -> dict[Path, str]:
    files: dict[Path, str] = {}
    for row in MODELS:
        m = Model(*row)
        d = RECIPES / m.name
        files[d / "recipe.yaml"] = recipe_yaml(m)
        files[d / "build.sh"] = script("build")
        files[d / "test.sh"] = script("test")
    return files


def verify_hf() -> int:
    bad = 0
    for key, repo in REPOS.items():
        url = f"https://huggingface.co/api/models/{repo.hf}/tree/{repo.commit}?recursive=true"
        with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310 (fixed https host)
            listing = {e["path"]: e for e in json.load(resp) if e.get("type") == "file"}
        for row in MODELS:
            m = Model(*row)
            if m.repo != key:
                continue
            e = listing.get(m.file)
            lfs = (e or {}).get("lfs") or {}
            if not e or lfs.get("oid") != m.sha256 or lfs.get("size") != m.size:
                print(f"MISMATCH {repo.hf}@{repo.commit[:8]} {m.file}: table {m.size} {m.sha256}, hub {lfs}")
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
    total = sum(r[2] for r in MODELS)
    print(f"{len(MODELS)} recipes, {total / 2**30:.2f} GiB of model files")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""The page's look follows docs/design/tokens.json: same values, readable contrast in both modes, no stray colours."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKENS = json.loads((ROOT / "docs" / "design" / "tokens.json").read_text(encoding="utf-8"))
CSS = (ROOT / "opspane_demo" / "static" / "style.css").read_text(encoding="utf-8")
COLOUR = re.compile(r"#[0-9A-Fa-f]{3,8}\b|\brgba?\(|\bhsla?\(")


def block(name: str) -> str:
    start = CSS.index(f"/* tokens:{name} */")
    end = CSS.index("/* tokens:", start + 1) if name != "dark-system" else CSS.index("/* end tokens */")
    return CSS[start:end]


def values(text: str) -> dict:
    return {k: v.upper() for k, v in re.findall(r"--([a-z0-9-]+):\s*(#[0-9A-Fa-f]{6})", text)}


def luminance(hex_colour: str) -> float:
    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def mix(top: str, bottom: str, alpha: float) -> str:
    parts = [round(int(top[i : i + 2], 16) * alpha + int(bottom[i : i + 2], 16) * (1 - alpha)) for i in (1, 3, 5)]
    return "#" + "".join(f"{p:02X}" for p in parts)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class DesignTests(unittest.TestCase):
    def test_css_tokens_match_the_design_file(self):
        light = {k: v["light"].upper() for k, v in TOKENS["tokens"].items()}
        dark = {k: v["dark"].upper() for k, v in TOKENS["tokens"].items()}
        self.assertEqual(values(block("light")), light)
        self.assertEqual(values(block("dark")), dark)
        self.assertEqual(values(block("dark-system")), dark)

    def test_contrast_pairs_in_both_modes(self):
        for mode in ("light", "dark"):
            t = {k: v[mode] for k, v in TOKENS["tokens"].items()}
            glass = mix(t["surface"], t["background"], 0.74)  # frosted cards over the page
            for pair in TOKENS["pairs"]:
                bgs = [t[pair["bg"]]] + ([glass] if pair["bg"] == "surface" else [])
                for bg in bgs:
                    ratio = contrast(t[pair["fg"]], bg)
                    self.assertGreaterEqual(ratio, pair["min"], f"{mode}: {pair['fg']} on {bg} is {ratio:.2f}")

    def test_no_colour_outside_the_token_blocks(self):
        rest = CSS[: CSS.index("/* tokens:light */")] + CSS[CSS.index("/* end tokens */") :]
        self.assertEqual(COLOUR.findall(rest), [])

    def test_ornament_never_carries_text(self):
        self.assertIsNone(re.search(r"(?<![-\w])color:\s*var\(--ornament\)", CSS))

    def test_font_is_self_hosted_with_its_licence(self):
        fonts = ROOT / "opspane_demo" / "static" / "fonts"
        self.assertTrue((fonts / "josefin-sans-latin-wght.woff2").read_bytes().startswith(b"wOF2"))
        self.assertIn("SIL Open Font License", (fonts / "OFL.txt").read_text(encoding="utf-8"))
        self.assertNotRegex(CSS, r"url\(\s*[\"']?https?:")


if __name__ == "__main__":
    unittest.main()

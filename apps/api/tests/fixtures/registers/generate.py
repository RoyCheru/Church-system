# ruff: noqa: S311  (seeded test-data generator, not cryptography)
"""Make the synthetic register evaluation set (ADR-017). Every name and number is invented.

    cd apps/api && uv run python tests/fixtures/registers/generate.py

For each page NN it writes:
- ``NN.jpg``: a ruled register page, text drawn letter by letter with jitter, a tilt and noise
  (synthetic, not real handwriting: accuracy on real photos must be measured separately);
- ``NN.expected.json``: the truth, after normalisation (what the reviewed rows should be);
- ``NN.model.json``: a simulated model reading with realistic mistakes (smudged digits, a
  misread name, guessed genders), returned by the mock provider so the eval has something to
  measure offline.

``index.json`` maps each image's SHA-256 to its ``.model.json`` for the mock provider.
Real consented photos go in ``private/`` (git-ignored), never here.
"""

import hashlib
import json
import random
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
RNG = random.Random(20261205)

MEN = [
    "Peter",
    "James",
    "John",
    "Joseph",
    "Samuel",
    "David",
    "Daniel",
    "Kevin",
    "Brian",
    "George",
    "Paul",
    "Stephen",
    "Francis",
    "Moses",
    "Simon",
    "Patrick",
    "Dennis",
    "Collins",
    "Victor",
    "Isaac",
]
WOMEN = [
    "Grace",
    "Mary",
    "Faith",
    "Esther",
    "Lucy",
    "Ann",
    "Jane",
    "Mercy",
    "Agnes",
    "Ruth",
    "Diana",
    "Joyce",
    "Nancy",
    "Purity",
    "Winnie",
    "Caroline",
    "Beatrice",
    "Eunice",
    "Lydia",
    "Naomi",
]
BOYS = ["Baraka", "Ian", "Brian", "Ethan", "Liam", "Ryan", "Shawn", "Tony", "Allan", "Elvis"]
GIRLS = [
    "Neema",
    "Precious",
    "Joy",
    "Blessing",
    "Hope",
    "Imani",
    "Shanice",
    "Tracy",
    "Wendy",
    "Zawadi",
]
SURNAMES = [
    "Kamau",
    "Wanjiru",
    "Otieno",
    "Mwangi",
    "Njoroge",
    "Wambui",
    "Kariuki",
    "Achieng",
    "Kiptoo",
    "Chebet",
    "Mutua",
    "Ndungu",
    "Gitau",
    "Wairimu",
    "Ochieng",
    "Kiprono",
    "Nyambura",
    "Waweru",
    "Muthoni",
    "Karanja",
]
PLACES = [
    "Ruaka",
    "Banana",
    "Karuri",
    "Muchatha",
    "Ndenderu",
    "Gachie",
    "Kanunga",
    "Kiambu",
    "Wangige",
    "Ndumberi",
]

LAYOUTS: list[dict[str, Any]] = [
    {"lang": "en", "sections": ["MEN", "WOMEN", "CHILDREN"], "gender_col": False},
    {"lang": "sw", "sections": ["WANAUME", "WANAWAKE", "WATOTO"], "gender_col": False},
    {"lang": "en", "sections": [], "gender_col": True},
    {"lang": "en", "sections": [], "gender_col": False},  # no headings: genders guessed
]


def person(kind: str) -> dict[str, Any]:
    first = RNG.choice({"man": MEN, "woman": WOMEN, "boy": BOYS, "girl": GIRLS}[kind])
    child = kind in ("boy", "girl")
    phone = (
        None
        if child and RNG.random() < 0.6
        else f"07{RNG.randint(10, 99)}{RNG.randint(100000, 999999)}"
    )
    return {
        "full_name": f"{first} {RNG.choice(SURNAMES)}",
        "phone": phone,
        "location": RNG.choice(PLACES),
        "gender": "male" if kind in ("man", "boy") else "female",
        "age_group": "child" if child else "adult",
    }


def e164(phone: str | None) -> str | None:
    return f"+254{phone[1:]}" if phone else None


def spaced(phone: str) -> str:
    return f"{phone[:4]} {phone[4:7]} {phone[7:]}"


def draw_text(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str, size: int) -> None:
    """Letter by letter with small random offsets and sizes: messier than print."""
    x, y = xy
    for ch in text:
        font = ImageFont.load_default(size=size + RNG.randint(-2, 2))
        dy = RNG.uniform(-1.5, 1.5)
        ink = (RNG.randint(10, 40), RNG.randint(20, 50), RNG.randint(90, 140))
        draw.text((x, y + dy), ch, font=font, fill=ink)
        x += draw.textlength(ch, font=font) + RNG.uniform(-0.5, 1.2)


def page(
    n: int, layout: dict[str, Any]
) -> tuple[Image.Image, list[dict[str, Any]], dict[str, Any]]:
    sections = layout["sections"] or [None]
    kinds_for = {
        "MEN": ["man"], "WANAUME": ["man"], "WOMEN": ["woman"], "WANAWAKE": ["woman"],
        "CHILDREN": ["boy", "girl"], "WATOTO": ["boy", "girl"],
        None: ["man", "woman", "woman", "boy", "girl"],
    }  # fmt: skip
    img = Image.new("RGB", (1400, 1900), (250, 248, 238))
    d = ImageDraw.Draw(img)
    for yy in range(160, 1880, 52):
        d.line([(40, yy), (1360, yy)], fill=(170, 195, 220), width=2)
    d.line([(110, 0), (110, 1900)], fill=(220, 150, 150), width=2)
    headers = (
        ["Jina", "Simu", "Makazi"] if layout["lang"] == "sw" else ["Name", "Phone", "Residence"]
    )
    if layout["gender_col"]:
        headers.append("M/F")
    cols = [130, 640, 980, 1260]
    for i, h in enumerate(headers):
        draw_text(d, (cols[i], 108), h, 34)

    truth: list[dict[str, Any]] = []
    reading_rows: list[dict[str, Any]] = []
    line = 0
    previous_place: str | None = None
    for section in sections:
        if section:
            draw_text(d, (cols[0], 168 + line * 52), section, 36)
            line += 1
        for _ in range(RNG.randint(4, 7) if section else RNG.randint(12, 18)):
            if line >= 32:
                break
            p = person(RNG.choice(kinds_for[section]))
            y = 168 + line * 52
            draw_text(d, (cols[0], y), p["full_name"], 32)
            phone_text = spaced(p["phone"]) if p["phone"] else ""
            smudged = bool(p["phone"]) and RNG.random() < 0.12
            draw_text(d, (cols[1], y), phone_text, 30)
            if smudged:
                bx = cols[1] + RNG.randint(30, 140)
                d.ellipse([bx, y + 4, bx + 34, y + 36], fill=(60, 60, 90))
            ditto = previous_place == p["location"] or (previous_place and RNG.random() < 0.15)
            if ditto and previous_place:
                p["location"] = previous_place
                draw_text(d, (cols[2] + 40, y), '"', 34)
            else:
                draw_text(d, (cols[2], y), p["location"], 30)
            if layout["gender_col"]:
                draw_text(d, (cols[3], y), "M" if p["gender"] == "male" else "F", 32)
            previous_place = p["location"]
            line += 1
            truth.append({**p, "phone": e164(p["phone"])})

            # The simulated reading, with mistakes a real reader makes.
            name = p["full_name"]
            if RNG.random() < 0.08:
                name = name.replace("a", "o", 1)
            read_phone = phone_text or None
            if smudged and read_phone:
                k = RNG.randint(5, 9)
                read_phone = read_phone[:k] + "?" + read_phone[k + 1 :]
            source = "heading" if section else ("written" if layout["gender_col"] else "guessed")
            age_source = "heading" if section else "guessed"
            gender = p["gender"]
            if source == "guessed" and RNG.random() < 0.15:
                gender = "female" if gender == "male" else "male"
            age = p["age_group"]
            if age_source == "guessed" and p["age_group"] == "child" and RNG.random() < 0.5:
                age = "adult"
            reading_rows.append(
                {
                    "full_name": name,
                    "phone": read_phone,
                    "location": p["location"],
                    "gender": gender,
                    "gender_source": source,
                    "age_group": age,
                    "age_group_source": age_source,
                    "section_heading": section,
                    "confidence": {
                        "full_name": round(RNG.uniform(0.8, 0.99), 2),
                        "phone": round(
                            RNG.uniform(0.4, 0.7) if smudged else RNG.uniform(0.85, 0.99), 2
                        ),
                        "location": round(RNG.uniform(0.85, 0.99), 2),
                        "gender": round(
                            RNG.uniform(0.55, 0.75) if source == "guessed" else 0.97, 2
                        ),
                        "age_group": round(
                            RNG.uniform(0.5, 0.7) if age_source == "guessed" else 0.97, 2
                        ),
                    },
                    "notes": "Location written as a ditto mark." if ditto else None,
                }
            )
    img = img.rotate(RNG.uniform(-2.5, 2.5), expand=True, fillcolor=(90, 80, 70))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    noise = Image.effect_noise(img.size, 18).convert("RGB")
    img = Image.blend(img, noise, 0.06)
    reading = {"headings": [s for s in sections if s], "rows": reading_rows}
    return img, truth, reading


def main() -> None:
    index: dict[str, str] = {}
    for n in range(1, 13):
        img, truth, reading = page(n, LAYOUTS[(n - 1) % len(LAYOUTS)])
        stem = f"{n:02d}"
        img.save(HERE / f"{stem}.jpg", quality=72, optimize=True)
        (HERE / f"{stem}.expected.json").write_text(json.dumps({"rows": truth}, indent=1) + "\n")
        (HERE / f"{stem}.model.json").write_text(json.dumps(reading, indent=1) + "\n")
        index[hashlib.sha256((HERE / f"{stem}.jpg").read_bytes()).hexdigest()] = (
            f"{stem}.model.json"
        )
    (HERE / "index.json").write_text(json.dumps(index, indent=1, sort_keys=True) + "\n")
    print(f"Wrote {len(index)} pages to {HERE}")


if __name__ == "__main__":
    main()

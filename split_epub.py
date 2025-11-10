#!/usr/bin/env python3
import argparse
import os
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from typing import List, Optional, Sequence, Set, Tuple

ET.register_namespace("", "http://www.w3.org/1999/xhtml")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Split a bilingual (zh/ja) EPUB into single-language variants."
    )
    parser.add_argument("input", help="Path to the source EPUB file.")
    parser.add_argument(
        "--lang",
        choices=("zh", "ja"),
        required=True,
        help="Language to keep in the output EPUB.",
    )
    parser.add_argument(
        "--output",
        help="Destination path for the processed EPUB. Defaults to <input>-<lang>.epub",
    )
    return parser.parse_args()


def has_meaningful_text(element: ET.Element) -> bool:
    text = "".join(element.itertext()).strip()
    return bool(text)


def is_element(node) -> bool:
    return isinstance(getattr(node, "tag", None), str)


def is_japanese_node(element: ET.Element) -> bool:
    style = element.get("style")
    if not style:
        return False
    normalized = style.replace(" ", "").lower()
    return "opacity:0.4" in normalized


def clean_style(element: ET.Element) -> None:
    style = element.get("style")
    if not style:
        return
    pieces = [chunk.strip() for chunk in style.split(";")]
    filtered = [
        chunk
        for chunk in pieces
        if chunk and not chunk.lower().startswith("opacity:")
    ]
    if filtered:
        element.set("style", "; ".join(filtered))
    else:
        element.attrib.pop("style", None)


def find_previous_candidate(
    siblings: Sequence[ET.Element],
    index: int,
    removal_set: Set[ET.Element],
) -> Optional[ET.Element]:
    j = index - 1
    while j >= 0:
        candidate = siblings[j]
        if not is_element(candidate):
            j -= 1
            continue
        if candidate in removal_set:
            j -= 1
            continue
        if is_japanese_node(candidate):
            j -= 1
            continue
        if has_meaningful_text(candidate):
            return candidate
        j -= 1
    return None


def process_xhtml(path: str, target_lang: str) -> None:
    tree = ET.parse(path)
    root = tree.getroot()
    removals: List[Tuple[ET.Element, ET.Element]] = []
    removal_nodes: Set[ET.Element] = set()

    for parent in root.iter():
        children = list(parent)
        for idx, child in enumerate(children):
            if not is_element(child):
                continue
            if not is_japanese_node(child):
                continue

            counterpart = find_previous_candidate(children, idx, removal_nodes)
            if counterpart is None:
                continue

            if target_lang == "zh":
                removals.append((parent, child))
                removal_nodes.add(child)
            elif target_lang == "ja":
                removals.append((parent, counterpart))
                removal_nodes.add(counterpart)

    for parent, node in removals:
        parent.remove(node)

    for element in root.iter():
        if is_element(element):
            clean_style(element)

    tree.write(path, encoding="UTF-8", xml_declaration=True)


def rebuild_epub(source_dir: str, output_path: str) -> None:
    if os.path.exists(output_path):
        os.remove(output_path)

    with zipfile.ZipFile(output_path, "w") as archive:
        mimetype_path = os.path.join(source_dir, "mimetype")
        if not os.path.exists(mimetype_path):
            raise FileNotFoundError("mimetype file is missing in the EPUB structure.")
        archive.write(mimetype_path, "mimetype", compress_type=zipfile.ZIP_STORED)

        for root_dir, _, files in os.walk(source_dir):
            files.sort()
            for filename in files:
                abs_path = os.path.join(root_dir, filename)
                rel_path = os.path.relpath(abs_path, source_dir)
                if rel_path == "mimetype":
                    continue
                archive.write(abs_path, rel_path, compress_type=zipfile.ZIP_DEFLATED)


def process_epub(input_path: str, output_path: str, target_lang: str) -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        with zipfile.ZipFile(input_path, "r") as source:
            source.extractall(temp_dir)

        for root_dir, _, files in os.walk(temp_dir):
            for filename in files:
                if filename.lower().endswith((".xhtml", ".html")):
                    process_xhtml(os.path.join(root_dir, filename), target_lang)

        rebuild_epub(temp_dir, output_path)


def main() -> None:
    args = parse_args()
    input_path = os.path.abspath(args.input)
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input file not found: {input_path}")

    target_lang = args.lang.lower()

    if args.output:
        output_path = os.path.abspath(args.output)
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
    else:
        stem, _ = os.path.splitext(input_path)
        output_path = f"{stem}-{target_lang}.epub"

    process_epub(input_path, output_path, target_lang)
    print(f"Wrote {target_lang} edition to {output_path}")


if __name__ == "__main__":
    main()

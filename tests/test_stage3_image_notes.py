"""Stage 1 embedded image notes in the EPUB page renderer."""
import sys
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stage3_epub as s3


class ImageNoteTest(unittest.TestCase):
    def test_page_ranges_keep_notes_with_their_images(self):
        pages = {
            1: [{"type": "image", "img_path": "one.png", "image_caption": ["Existing caption"],
                 "image_footnote": ["First note", "", "Second & <third> note"]},
                {"type": "text", "text": "Following prose."}],
            2: [{"type": "image", "img_path": "two.png", "image_footnote": ["Other note"]}],
        }
        for start, end, merge, expected in (
            (1, 2, True, ["First note", "Second & <third> note", "Other note"]),
            (2, 2, False, ["Other note"]),
        ):
            with self.subTest(start=start, merge=merge):
                fragment = s3._render_pages_html(start, end, pages, "", set(), merge=merge)
                soup = BeautifulSoup(fragment, "html.parser")
                self.assertEqual([p.get_text() for p in soup.select("p.no_indent small")], expected)
                self.assertEqual(soup.find_all("img")[-1].find_next_sibling("p").get_text(), "Other note")
                if start == 1:
                    first = soup.find("img")
                    self.assertEqual(first.find_next_sibling("p").get_text(), "Existing caption")
                    self.assertEqual(first.find_next_sibling("p").find_next_sibling("p").get_text(), "First note")
                    self.assertIn("<p>Following prose.</p>", fragment)

    def test_geometric_caption_text_moves_after_image_with_nested_note(self):
        pages = {6: [
            {"type": "text", "text": "1993 年3 月4 日，国务院总理朱镕基在北京中南海会见美国贸易代表巴尔舍夫斯基。",
             "bbox": [112, 570, 673, 583]},
            {"type": "image", "img_path": "photo.jpg",
             "image_footnote": ["（新华社新闻中心提供图片，新华社记者刘少山摄）"],
             "bbox": [85, 143, 912, 560]},
        ]}
        fragment = s3._render_pages_html(6, 6, pages, "", set(), merge=False)
        soup = BeautifulSoup(fragment, "html.parser")
        items = [(node.name, node.get_text()) for node in soup.find_all(["p", "img"], recursive=False)]
        self.assertEqual([item[0] for item in items], ["img", "p", "p"])
        self.assertIn("1993 年3 月4 日", items[1][1])
        self.assertIn("刘少山摄", items[2][1])
        self.assertEqual(pages[6][0]["type"], "text")

    def test_caption_reorder_requires_complete_narrow_evidence(self):
        base_text = {"type": "text", "text": "Caption below", "bbox": [112, 570, 673, 583]}
        base_image = {"type": "image", "img_path": "photo.jpg", "bbox": [85, 143, 912, 560]}
        variants = [
            [base_text, base_image],
            [dict(base_text, bbox=[112, 130, 673, 150]), dict(base_image, image_footnote=["credit"])],
            [dict(base_text, bbox=None), dict(base_image, image_footnote=["credit"])],
            [dict(base_text, type="title", text_level=2), dict(base_image, image_footnote=["credit"])],
        ]
        for blocks in variants:
            with self.subTest(blocks=blocks):
                fragment = s3._render_pages_html(6, 6, {6: blocks}, "", set(), merge=False)
                soup = BeautifulSoup(fragment, "html.parser")
                items = soup.find_all(["p", "h1", "h2", "h3", "h4", "img"], recursive=False)
                self.assertEqual(items[0].get_text(), "Caption below")

    def test_popo_caption_role_preserves_image_caption_note_order(self):
        blocks = [
            {"id": 1, "type": "text", "content": "Caption below", "page": 6,
             "bbox": [0.112, 0.570, 0.673, 0.583], "source_id": "doc:1", "contd": -1},
            {"id": 2, "type": "image", "content": None, "page": 6,
             "bbox": [0.085, 0.143, 0.912, 0.560], "source_id": "doc:0", "contd": -1},
            {"id": 3, "type": "image_footnote", "content": "credit", "page": 6,
             "bbox": [0.085, 0.560, 0.912, 0.560], "source_id": "doc:0.fn0", "image": 2, "contd": -1},
        ]
        units = s3._render_popo_body(blocks, [{"img_path": "photo.jpg"}], 6, 6, False, "Book")
        soup = BeautifulSoup("".join(units[0]["parts"]), "html.parser")
        items = [(node.name, node.get("class"), node.get_text())
                 for node in soup.find_all(["p", "img"])]
        self.assertEqual([item[0] for item in items], ["img", "p", "p"])
        self.assertEqual(items[1][1], ["caption"])
        self.assertEqual(items[1][2], "Caption below")
        self.assertEqual(items[2][2], "credit")
        self.assertEqual(blocks[0]["type"], "text")

    def test_popo_caption_restore_never_crosses_page_boundary(self):
        blocks = [
            {"id": 13, "type": "text", "content": "Previous-page credit", "page": 5,
             "bbox": [0.569, 0.667, 0.909, 0.683], "source_id": "doc:16",
             "source_label": "text", "image": -1, "level": -1, "contd": -1},
            {"id": 15, "type": "image", "content": None, "page": 6,
             "bbox": [0.085, 0.143, 0.912, 0.560], "source_id": "doc:19",
             "source_label": "image", "image": -1, "level": -1, "contd": -1},
            {"id": 16, "type": "image_footnote", "content": "Current-page note", "page": 6,
             "bbox": [0.085, 0.560, 0.912, 0.560], "source_id": "doc:19.fn0",
             "source_label": "image", "image": 15, "level": -1, "contd": -1},
        ]
        restored = s3._restore_popo_caption_order(blocks)
        self.assertEqual(restored, blocks)
        self.assertEqual(restored[0]["type"], "text")
        self.assertEqual(restored[0]["image"], -1)

    def test_popo_caption_after_image_requires_source_order_and_geometry(self):
        image = {"id": 15, "type": "image", "content": None, "page": 6,
                 "bbox": [0.085, 0.143, 0.912, 0.560], "source_id": "doc:19",
                 "source_label": "image", "image": -1, "level": -1, "contd": -1}
        text = {"id": 1531, "type": "text", "content": "Restored caption", "page": 6,
                "bbox": [0.112, 0.570, 0.673, 0.583], "source_id": "doc:18",
                "source_label": "text", "image": -1, "level": -1, "contd": -1}
        note = {"id": 16, "type": "image_footnote", "content": "Photo credit", "page": 6,
                "bbox": [0.085, 0.560, 0.912, 0.560], "source_id": "doc:19.fn0",
                "source_label": "image", "image": 15, "level": -1, "contd": -1}
        restored = s3._restore_popo_caption_order([image, text, note])
        self.assertEqual(restored[1]["type"], "image_caption")
        self.assertEqual(restored[1]["image"], 15)
        self.assertEqual(text["type"], "text")
        self.assertEqual(text["image"], -1)

        rejected = [
            {"source_id": "doc:20"},
            {"source_id": "doc:bca_insert_image_caption:p6:c0"},
            {"source_id": None},
            {"page": 5},
            {"bbox": None},
        ]
        for changes in rejected:
            with self.subTest(changes=changes):
                candidate = dict(text, **changes)
                restored = s3._restore_popo_caption_order([image, candidate, note])
                self.assertEqual(restored[1], candidate)

    def test_bound_page_retains_existing_noteref_and_image_note(self):
        marker = {"id": 1, "type": "text", "page": 1, "content": "正文①。"}
        note = {"id": 2, "type": "page_footnote", "page": 1, "content": "①绑定注文。"}
        bindings = {"bindings": [{"marker_block_id": 1, "marker": "①", "marker_core": "1",
                                  "note_block_id": 2, "page": 1}]}
        state = s3._prepare_footnote_bindings(bindings, [marker, note])
        self.assertIsNotNone(state)
        pages = {1: [{"type": "text", "text": marker["content"], "_popo_id": 1},
                     {"type": "image", "img_path": "one.png", "image_footnote": ["图注文①。"]},
                     {"type": "page_footnote", "text": note["content"], "_popo_id": 2}]}
        fragment = s3._render_pages_html(1, 1, pages, "", set(), binding_state=state)
        soup = BeautifulSoup(fragment, "html.parser")
        self.assertEqual(soup.find("img").find_next_sibling("p").get_text(), "图注文①。")
        refs = soup.find_all("a", attrs={"epub:type": "noteref"})
        self.assertEqual(len(refs), 1)
        self.assertIsNotNone(soup.find(id=refs[0]["href"][1:]))
        self.assertEqual(fragment.count("绑定注文。"), 1)

    def test_unavailable_image_path_preserves_valid_note_text(self):
        fragment = s3._render_block_to_html(
            {"type": "image", "image_footnote": [None, {}, "", "Existing note"]}, "")
        self.assertEqual(fragment, '<p class="no_indent"><small>Existing note</small></p>')

    def test_invalid_note_field_and_nonimage_blocks_keep_previous_output(self):
        for notes in (None, "not an array", {"0": "not an array"}, [None, [], False]):
            with self.subTest(notes=notes):
                self.assertEqual(s3._render_block_to_html(
                    {"type": "image", "img_path": "one.png", "image_footnote": notes}, ""),
                    '<img src="images/one.png" alt=""/>')
        self.assertEqual(s3._render_block_to_html(
            {"type": "text", "text": "Plain prose", "image_footnote": ["Unrelated"]}, ""),
            "<p>Plain prose</p>")


if __name__ == "__main__":
    unittest.main()

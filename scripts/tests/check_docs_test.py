"""Regression tests for documentation checker Markdown parsing."""

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path, PurePosixPath

from scripts.check_docs import (
    DESIGN_INDEX,
    PRODUCT_INDEX,
    check_indexes,
    document_links,
    heading_anchors,
    markdown_lines,
    relative_target,
    tracked_files,
)


class TrackedFilesTest(unittest.TestCase):
    def test_reads_regular_files_from_nul_delimited_index(self) -> None:
        listing = (
            b"100644 abc 0\tdocs/a space.md\0"
            b"100755 def 0\tscripts/a\ttab.sh\0"
            b"120000 abc 0\tsymlink.md\0"
            b"160000 def 0\tsubmodule\0"
        )
        self.assertEqual(
            tracked_files(listing),
            {PurePosixPath("docs/a space.md"), PurePosixPath("scripts/a\ttab.sh")},
        )


class MarkdownLinksTest(unittest.TestCase):
    def test_indented_code_does_not_open_or_close_a_fence(self) -> None:
        markdown = (
            "    \x60\x60\x60\n    [ignored](code.md)\n\n"
            "~~~~\n    ~~~~\n~~~\n\x60\x60\x60\x60\n[ignored](fence.md)\n~~~~\n"
            "[checked](real.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))), [(10, "real.md")]
        )

    def test_quoted_fences_skip_examples_and_end_with_their_quote(self) -> None:
        markdown = (
            "> > ~~~\n> > [ignored](code.md)\n> > ~~~\n"
            "> [checked](quoted.md)\n"
            "> ~~~\n> [ignored](unclosed.md)\n"
            "[checked](outside.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [(4, "quoted.md"), (7, "outside.md")],
        )

    def test_list_fences_use_the_item_indentation(self) -> None:
        markdown = (
            "- Example\n    ~~~\n    [ignored](code.md)\n    ~~~\n"
            "- [checked](real.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))), [(5, "real.md")]
        )

    def test_quote_markers_inside_list_fences_are_literal(self) -> None:
        markdown = (
            "- Example\n  ~~~\n  > [ignored](code.md)\n  ~~~\n  [checked](real.md)\n"
        )
        for prefix in ("", "> "):
            with self.subTest(prefix=prefix):
                content = "\n".join(prefix + line for line in markdown.splitlines())
                self.assertEqual(
                    list(document_links(markdown_lines(content))), [(5, "real.md")]
                )

    def test_destinations_decode_markdown_escapes_and_entities(self) -> None:
        source = PurePosixPath("docs/index.md")
        cases = {
            r"guide\(v2\).md": "docs/guide(v2).md",
            "some%20guide&amp;notes.md": "docs/some guide&notes.md",
            r"guide\version.md": r"docs/guide\version.md",
            r"guide\&amp;.md": "docs/guide&amp;.md",
        }
        for destination, path in cases.items():
            with self.subTest(destination=destination):
                self.assertEqual(
                    relative_target(source, destination), (PurePosixPath(path), "")
                )

    def test_multiline_destinations_preserve_starting_lines(self) -> None:
        markdown = (
            "# Guide\n\n[rules]:\n    missing.md\n\n"
            '[An inline\nlink](\n    another.md\n    "Title (with parentheses)"\n)\n\n'
            "[A separate paragraph](\n\nnot-a-link.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [(3, "missing.md"), (6, "another.md")],
        )

    def test_multiline_destinations_do_not_cross_quote_boundaries(self) -> None:
        markdown = "[Not a link](\n> quote.md)\n\n> [Check](\n> valid.md)\n"
        self.assertEqual(
            list(document_links(markdown_lines(markdown))), [(4, "valid.md")]
        )

    def test_reference_titles_do_not_create_links(self) -> None:
        markdown = (
            '[first]: real.md "[Example](missing.md)"\n'
            '[second]: another.md\n  "[Example](also-missing.md)"\n\n'
            '[third]: third.md "a \x60 and a soft line\n[Example](ignored.md)"\n'
            "[Valid](with-code.md) \x60literal\x60\n"
            "[Valid](outside.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [
                (1, "real.md"),
                (2, "another.md"),
                (5, "third.md"),
                (7, "with-code.md"),
                (8, "outside.md"),
            ],
        )

    def test_multiline_code_masks_links_within_the_paragraph(self) -> None:
        markdown = (
            "\x60example\n[ignored](missing.md)\x60 [Valid](first.md)\n\n"
            "\x60unclosed\n\n[Valid](second.md)\x60\n\n"
            "\x60unclosed\n# [Heading](heading.md) with \x60code\x60\n\n"
            "\x60example\nliteral <!--\x60 [Valid](third.md)\n[Valid](fourth.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [
                (2, "first.md"),
                (6, "second.md"),
                (9, "heading.md"),
                (12, "third.md"),
                (13, "fourth.md"),
            ],
        )

    def test_multiline_code_protection_respects_other_blocks(self) -> None:
        cases = (
            ("> ~~~\n> \x60unclosed\n> ~~~\n", (5, "valid.md")),
            ("<!--\n\x60unclosed\n-->\n", (5, "valid.md")),
            ("\x60unclosed\n***\n", (4, "valid.md")),
        )
        for prefix, link in cases:
            with self.subTest(prefix=prefix):
                markdown = (
                    prefix
                    + "outside <!-- [Ignored](missing.md) \x60 -->\n"
                    + "[Visible](valid.md) with \x60code\x60\n"
                )
                self.assertEqual(list(document_links(markdown_lines(markdown))), [link])

    def test_escaped_backtick_does_not_open_code_span(self) -> None:
        markdown = "\\\x60literal\n[Visible](missing.md)\x60\n"
        self.assertEqual(
            list(document_links(markdown_lines(markdown))), [(2, "missing.md")]
        )

    def test_even_backslashes_allow_code_span_openers(self) -> None:
        markdown = "\\\\\x60[Ignored](missing.md)\\\x60 [Visible](real.md)\n"
        self.assertEqual(
            list(document_links(markdown_lines(markdown))), [(1, "real.md")]
        )

    def test_code_span_stops_at_heading_boundary(self) -> None:
        markdown = "# \x60literal\n[Visible](missing.md)\x60\n"
        for prefix in ("", "> ", "- "):
            with self.subTest(prefix=prefix):
                continuation = "  " if prefix == "- " else prefix
                heading, paragraph = markdown.splitlines()
                content = f"{prefix}{heading}\n{continuation}{paragraph}\n"
                self.assertEqual(
                    list(document_links(markdown_lines(content))), [(2, "missing.md")]
                )

    def test_comment_boundaries_follow_markdown_container(self) -> None:
        markdown = (
            "> <!-- unclosed\n"
            "`example\n"
            "literal <!--` [Visible](real.md)\n"
            "[Visible](next.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [(3, "real.md"), (4, "next.md")],
        )

    def test_reference_labels_are_resolved_from_original_text(self) -> None:
        markdown = (
            "[`Local`] [Label][`Local`] [`Local`][]\n\n"
            "`[\x60\x60Local\x60\x60]`\n\n"
            "[`Local`]: local.md\n[\x60\x60Local\x60\x60]: unused.md\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown), include_definitions=False)),
            [(1, "local.md"), (1, "local.md"), (1, "local.md")],
        )

    def test_fences_inside_html_comments_do_not_hide_later_links(self) -> None:
        markdown = "<!--\n~~~\n[Ignored](missing.md)\n-->\n[Visible](real.md)\n"
        self.assertEqual(
            list(document_links(markdown_lines(markdown))), [(5, "real.md")]
        )

    def test_list_comment_content_does_not_start_markdown_blocks(self) -> None:
        markdown = (
            "- <!--\n  > [Ignored](missing.md)\n  ~~~\n  -->\n  [Visible](real.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))), [(5, "real.md")]
        )

    def test_inline_comments_do_not_change_heading_anchor_spacing(self) -> None:
        self.assertEqual(heading_anchors(markdown_lines("# A<!--note-->B\n")), {"ab"})

    def test_unclosed_inline_comment_does_not_hide_links(self) -> None:
        markdown = "text <!-- [Visible](real.md)\n"
        self.assertEqual(
            list(document_links(markdown_lines(markdown))), [(1, "real.md")]
        )

    def test_inline_comments_cannot_cross_thematic_breaks(self) -> None:
        markdown = "text <!-- [Visible](first.md)\n***\n[Visible](second.md) -->\n"
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [(1, "first.md"), (3, "second.md")],
        )

    def test_inline_comment_openers_respect_backslash_parity(self) -> None:
        markdown = (
            "text \\<!-- [Visible](first.md) -->\n"
            "text \\\\<!-- [Ignored](missing.md) --> [Visible](second.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [(1, "first.md"), (2, "second.md")],
        )

    def test_inline_comments_do_not_create_links(self) -> None:
        markdown = (
            "[Example]<!--note-->(first.md)\n"
            "[Example](<!--note-->second.md)\n"
            "[Example](docs/<!--note-->third.md)\n"
            "[Example <!-- [Ignored](missing.md) --> continued](real.md)\n"
            "[Example](<!--note-->)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [(3, "docs/<!--note-->third.md"), (4, "real.md"), (5, "!--note--")],
        )
        self.assertEqual(
            heading_anchors(markdown_lines("# [Example]<!--note-->(first.md)\n")),
            {"examplefirstmd"},
        )

    def test_short_inline_comments_do_not_hide_following_links(self) -> None:
        for comment in ("<!-->", "<!--->"):
            with self.subTest(comment=comment):
                markdown = f"text {comment} [Visible](real.md) <!-- ordinary -->\n"
                self.assertEqual(
                    list(document_links(markdown_lines(markdown))), [(1, "real.md")]
                )

    def test_comment_like_destination_requires_visible_link_label(self) -> None:
        markdown = (
            "\x60[\x60label](<!--[Ignored](missing.md)-->) [Visible](first.md)\n"
            "[Example <!-- ] --> label](docs/<!--note-->second.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [(1, "first.md"), (2, "docs/<!--note-->second.md")],
        )

    def test_comment_like_destination_requires_visible_label_end(self) -> None:
        markdown = (
            "[a \x60b](docs/\x60<!--[Ignored](missing.md)-->)\n"
            "[a \x60b\x60](docs/<!--note-->real.md)\n"
        )
        self.assertEqual(
            list(document_links(markdown_lines(markdown))),
            [(2, "docs/<!--note-->real.md")],
        )

    def test_code_span_stops_after_setext_heading(self) -> None:
        markdown = "\x60heading\n===\n[Visible](real.md)\x60\n"
        self.assertEqual(
            list(document_links(markdown_lines(markdown))), [(3, "real.md")]
        )
        markdown = "\x60heading\n[Ignored](missing.md)\x60\n===\n"
        self.assertEqual(list(document_links(markdown_lines(markdown))), [])

    def test_index_checks_count_multiline_entries_and_report_omissions(self) -> None:
        product = PRODUCT_INDEX.parent / "local.md"
        design = PurePosixPath("docs/domains/game/design.md")
        documents = {
            DESIGN_INDEX: markdown_lines(
                "| [Design](/docs/domains/game/design.md) ||\n"
            ),
            PRODUCT_INDEX: markdown_lines("- [Local](\n    local.md\n  )\n"),
            product: markdown_lines("# Local"),
            design: markdown_lines("# Design"),
        }
        errors = check_indexes(documents)
        self.assertEqual(len(errors), 1)
        self.assertIn("missing or invalid verification status", errors[0])
        for reference_link in ("[Local name][local]", "[Local][]", "[Local]"):
            with self.subTest(reference_link=reference_link):
                documents[PRODUCT_INDEX] = markdown_lines(
                    f"- {reference_link}\n\n[local]: local.md\n"
                )
                self.assertEqual(check_indexes(documents), errors)
        for unused_reference in ("", "![Local image][local]\n\n"):
            with self.subTest(unused_reference=unused_reference):
                documents[PRODUCT_INDEX] = markdown_lines(
                    f"{unused_reference}[local]: local.md\n"
                )
                self.assertIn(
                    "docs/product-specs/index.md: missing index entry for "
                    "'docs/product-specs/local.md'",
                    check_indexes(documents),
                )


class RatchetGuideTest(unittest.TestCase):
    """Check the optional setup guide without touching the developer's hooks."""

    root = Path(__file__).resolve().parents[2]
    guide = root / "docs/codex/prerequisites.md"

    def example(self, pattern: str) -> list[str]:
        markdown = self.guide.read_text(encoding="utf-8")
        visible = re.sub(r"<!--.*?-->", "", markdown, flags=re.DOTALL)
        match = re.search(pattern, visible, re.MULTILINE)
        if match is None:
            self.fail(f"{self.guide.name}: missing example matching {pattern}")
        return shlex.split(match[1])

    def preview_command(self) -> list[str]:
        return self.example(r"^```bash[ \t]*\n(ratchet setup [^\n]+)\n```[ \t]*$")

    def test_preview_requires_explicit_dry_run(self) -> None:
        # A copy-pasted preview must be read-only even when Ratchet is not in CI.
        command = self.preview_command()
        self.assertIn("--dry-run", command)
        if "--harness=codex" not in command:
            self.assertIn("--harness", command)
            harness_index = command.index("--harness") + 1
            self.assertEqual(command[harness_index : harness_index + 1], ["codex"])

    def set_up_ratchet(self) -> None:
        binary = os.environ.get("RATCHET_TEST_BINARY")
        if not binary:
            self.skipTest("set RATCHET_TEST_BINARY to run with Ratchet (verified on 0.4.0)")
        executable = shutil.which(binary)
        if executable is None:
            self.fail("RATCHET_TEST_BINARY must point to an executable Ratchet CLI")
        self.executable = Path(executable).resolve()
        self.checkout = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {
            "PATH": os.defpath,
            "HOME": str(self.checkout / "home"),
            "XDG_CONFIG_HOME": str(self.checkout / "config"),
            "XDG_DATA_HOME": str(self.checkout / "data"),
            "XDG_STATE_HOME": str(self.checkout / "state"),
            "XDG_CACHE_HOME": str(self.checkout / "cache"),
            "CODEX_HOME": str(self.checkout / "codex-home"),
            "NO_COLOR": "1",
        }
        subprocess.run(
            ["git", "init", "--quiet", "--template="],
            cwd=self.checkout,
            env=self.env,
            stdin=subprocess.DEVNULL,
            timeout=10,
            check=True,
        )
        for name in (
            "AGENTS.md",
            ".agents/skills/fix-issue/SKILL.md",
            ".ratchet/checks.yaml",
        ):
            path = self.checkout / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.root / name, path)
        self.plan = self.checkout / ".ratchet/checks.yaml"
        self.hooks = self.checkout / ".codex/hooks.json"

    def run_example(self, command: list[str]) -> str:
        result = subprocess.run(
            [self.executable, *command[1:]],
            cwd=self.checkout,
            env=self.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        return result.stdout

    def test_preview_preserves_rules_and_does_not_register_hooks(self) -> None:
        self.set_up_ratchet()
        plan = self.plan.read_bytes()

        self.run_example(self.preview_command())

        self.assertEqual(self.plan.read_bytes(), plan)
        self.assertFalse(self.hooks.exists())

    def test_setup_installs_accepted_rules_and_registers_hooks(self) -> None:
        self.set_up_ratchet()
        self.plan.unlink()
        (self.checkout / "AGENTS.md").write_text(
            "# Project guidance\n\nRun the relevant tests before finishing.\n",
            encoding="utf-8",
        )
        (self.checkout / "package.json").write_text(
            '{"scripts": {"test": "node --test"}}', encoding="utf-8"
        )
        setup = self.example(r"`(ratchet setup [^`\n]+)`")

        self.run_example(self.preview_command())
        self.assertFalse(self.plan.exists())
        self.assertFalse(self.hooks.exists())

        # Accept the documented default without interacting with a terminal.
        output = self.run_example([*setup, "--yes"])

        self.assertTrue(self.plan.is_file(), output)
        self.assertIn("level: enforce", self.plan.read_text(encoding="utf-8"))
        self.assertTrue(self.hooks.is_file(), output)

    def test_sync_registers_codex_hooks_without_installing_rules(self) -> None:
        self.set_up_ratchet()
        plan = self.plan.read_bytes()
        sync = self.example(r"`(ratchet sync [^`\n]+)`")

        self.run_example(sync)
        self.assertEqual(self.plan.read_bytes(), plan)
        hooks = json.loads(self.hooks.read_text(encoding="utf-8"))["hooks"]
        self.assertTrue(hooks["PreToolUse"])
        self.assertTrue(any(entry["matcher"] == "Bash" for entry in hooks["PreToolUse"]))

    def test_rule_diagnostics_distinguish_matching_and_allowed_commands(self) -> None:
        self.set_up_ratchet()
        self.run_example(self.example(r"`(ratchet lint [^`\n]+)`"))
        self.run_example(self.example(r"`(ratchet test)`"))
        template = self.example(r"`(ratchet try [^`\n]+)`")
        self.assertEqual(template[2:], ["<command>"])
        for command, expected in (
            ("docker compose up --help", True),
            ("bash scripts/compose.sh up --help", False),
        ):
            with self.subTest(command=command):
                output = self.run_example([*template[:2], command])
                self.assertEqual("compose-worktree-wrapper" in output, expected, output)

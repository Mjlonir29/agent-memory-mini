"""Built-in note templates for ``remember --template``.

A template structures the note text the user supplies and carries default
tags, so recurring note shapes (a decision, a bug report, a meeting note)
stay consistent instead of being retyped every time. The user text fills
the first line; the remaining lines are headings to fill in later with
``edit``.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class NoteTemplate:
    """One built-in template: a body with a ``{text}`` slot and default tags."""

    name: str
    description: str
    body: str
    tags: tuple[str, ...]

    def render(self, text: str) -> str:
        """Return the note text structured by this template."""
        return self.body.format(text=text.strip())


NOTE_TEMPLATES: dict[str, NoteTemplate] = {
    "decision": NoteTemplate(
        name="decision",
        description="A decision and why it was made.",
        body="Decision: {text}\nContext:\nRationale:",
        tags=("decision",),
    ),
    "bug": NoteTemplate(
        name="bug",
        description="A bug report with reproduction details.",
        body="Bug: {text}\nSteps to reproduce:\nExpected:\nActual:",
        tags=("bug",),
    ),
    "meeting": NoteTemplate(
        name="meeting",
        description="A meeting note with decisions and action items.",
        body="Meeting: {text}\nAttendees:\nDecisions:\nAction items:",
        tags=("meeting",),
    ),
}


def valid_template_names() -> str:
    """The template names, comma-separated, for error messages."""
    return ", ".join(NOTE_TEMPLATES)


def format_template_list() -> str:
    """Human-readable listing of the templates for ``--template list``."""
    lines = []
    for template in NOTE_TEMPLATES.values():
        tags = ", ".join(template.tags)
        lines.append(f"{template.name} - {template.description} (default tags: {tags})")
        for body_line in template.body.splitlines():
            lines.append(f"  {body_line.format(text='<text>')}")
    return "\n".join(lines)
